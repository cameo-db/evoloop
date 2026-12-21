"""Auditing the agents, like reviewing a consulting group.

Three levels, each switchable while a run is going:

    records     every call is kept (always)
    scorecard   figures per role, computed by code from the records at no cost (`audit.scorecard`)
    review      an assessor reads each role's record and writes a review for the person, at the points
                `audit.reviews` gives (none, end, halfway, thirds, quarterly, a list of shares, on_demand)

A review goes to the person, not to the agents. Its suggestions take effect only if the person adopts
them, as notes in the steering ledger; the next review can then check whether they did what they were for.

The scorecard judges what a role stated against what happened. It does not show what the search would
have been without the role; that takes a stretch of the run with the role switched off."""
from __future__ import annotations

import hashlib
import json
import math
import os
from typing import Any, Dict, List, Optional

from . import space
from .agents import AgentError, Agents, call_totals, forecast_score
from .schedule import credit
from .store import SEARCH_PURPOSES, Store, View, cached_score, finite_number, order, read_json


def spearman(pairs: List[Any]) -> Optional[float]:
    if len(pairs) < 5:
        return None

    def ranks(values: List[float]) -> List[float]:
        order = sorted(range(len(values)), key=lambda i: values[i])
        out = [0.0] * len(values)
        start = 0
        while start < len(order):
            end = start + 1
            while end < len(order) and values[order[end]] == values[order[start]]:
                end += 1
            for i in range(start, end):
                out[order[i]] = (start + end - 1) / 2.0
            start = end
        return out
    a, b = ranks([p[0] for p in pairs]), ranks([p[1] for p in pairs])
    n = len(pairs)
    ma, mb = sum(a) / n, sum(b) / n
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return None if va <= 0 or vb <= 0 else round(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb) ** 0.5, 3)


def _forecast_rows(view: View) -> List[Dict[str, Any]]:
    """Each writer forecast beside what came about, in noise floors against the same reference."""
    rows = []
    for run in view.search_runs():
        forecast = run["history"].get("forecast")
        value = view.full_value(run)
        if not forecast or value is None:
            continue
        noise = view.noise  # older records did not save the writer's noise floor
        parent = run["history"].get("parent")
        reference = view.full_value(view.runs[parent]) if parent in view.runs else None
        if "forecast_reference" in run["history"]:
            shown = run["history"]["forecast_reference"]
            if not shown or shown.get("score") is None:
                continue
            reference = view.sign * float(shown["score"])
            if finite_number(shown.get("noise")) and shown["noise"] > 0:
                noise = shown["noise"]
        elif reference is None:
            earlier = [view.full_value(r) for r in view.runs.values() if r["id"] != run["id"] and view.full_value(r) is not None
                       and r.get("ended", 0) <= run.get("t", 0)]
            reference = max(earlier) if earlier else None
        if reference is None:
            continue
        rows.append({"run": run["id"], "move": run["history"].get("move"), "stated_gain": forecast["gain"],
                     "stated_probability": forecast["probability_better"],
                     "gain": (value - reference) / noise, "call": run["history"].get("call"),
                     "above_floor": value > reference + noise})
    return rows


def forecasts(view: View) -> List[Dict[str, Any]]:
    """Rounded rows for display. Classification and ranking use the unrounded measurements."""
    rows = _forecast_rows(view)
    for row in rows:
        row["gain"] = round(row["gain"], 2)
        del row["above_floor"]
    return rows


def scorecard(store: Store, view: View, founder_share: float = 0.5) -> Dict[str, Any]:
    return scorecard_from_calls(store.read("calls"), view, founder_share)


def scorecard_from_calls(calls: List[Dict[str, Any]], view: View, founder_share: float) -> Dict[str, Any]:
    card: Dict[str, Any] = {"spend": call_totals(calls)}
    rows = _forecast_rows(view)
    if rows:
        right = sum(1 for r in rows if (r["gain"] > 0) == (r["stated_gain"] > 0))
        better = [r for r in rows if r["above_floor"]]
        card["writer"] = {
            "forecasts": len(rows),
            "sign_right": "%d of %d" % (right, len(rows)),
            "mean_stated_gain": round(sum(r["stated_gain"] for r in rows) / len(rows), 2),
            "mean_gain": round(sum(r["gain"] for r in rows) / len(rows), 2),
            "rank_correlation": spearman([(forecast_score(r["stated_gain"], r["stated_probability"]), r["gain"])
                                          for r in rows]),
            "beat_reference_by_a_noise_floor": "%d of %d" % (len(better), len(rows)),
            "mean_stated_probability": round(sum(r["stated_probability"] for r in rows) / len(rows), 2)}
    by_move: Dict[str, Dict[str, Any]] = {}
    gains = view.gains()
    for run in view.search_runs():
        move = run["history"].get("move") or "?"
        row = by_move.setdefault(move, {"runs": 0, "scored": 0, "failed": 0, "raised_the_best": 0})
        row["runs"] += 1
        value = view.full_value(run)
        status = run["performance"].get("status")
        row["failed"] += 1 if status in ("failed", "invalid") else 0
        if value is None:
            continue
        row["scored"] += 1
        if gains.get(run["id"]):
            row["raised_the_best"] += 1
    card["by_move"] = by_move
    card["by_mode"] = {mode: {k: round(v, 2) for k, v in row.items()} for mode, row in credit(view, founder_share).items()}
    chosen = [r["history"]["coordinator"] for r in view.runs.values() if r["history"].get("coordinator")]
    if chosen:
        card["coordinator"] = {"choices": len(chosen),
                               "departed_from_the_schedule": sum(1 for c in chosen if c["chose"] != c["code_would_choose"])}
    notes = {}
    for call in calls:
        output = call.get("output")
        followed = output.get("followed_notes") if isinstance(output, dict) else None
        for note in call.get("notes_shown") or []:
            row = notes.setdefault(note, {"shown_to_calls": 0, "said_followed": 0})
            row["shown_to_calls"] += 1
            if isinstance(followed, list) and note in followed:
                row["said_followed"] += 1
    card["notes"] = notes
    return card


def family_counts(view: View) -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    for model in view.models.values():
        if model.get("family"):
            counts[str(model["family"])] = counts.get(str(model["family"]), 0) + 1
    return [{"family": f, "designs": n} for f, n in sorted(counts.items(), key=lambda item: -item[1])][:80]


def merge_families(store: Store, view: View, labels: List[str], keep: Any, by: Any, call: Any = None) -> Optional[str]:
    """Count several family labels as one. Every design under one of `labels` is moved to `keep`, and a design
    written later under a merged label goes there too. Returns why nothing was done, or None. Only labels in use
    are merged, so a mistaken name does nothing; the baseline's family is never merged away."""
    from .design import spelled
    used = {str(m["family"]) for m in view.models.values() if m.get("family")}
    mine = [l for l in dict.fromkeys(labels) if l in used and l != "baseline"]
    keep = keep if isinstance(keep, str) and keep.strip() else (mine[0] if mine else None)
    keep = keep if keep in used else spelled(keep)
    if len(set(mine) | {keep}) < 2 or not mine:
        return "name at least two family labels in use"
    for label in mine:
        if label == keep:
            continue
        store.append("families", {"id": label, "as": keep, "by": by, "call": call})
        for model in view.models.values():
            if model.get("family") == label:
                model["family"] = keep
                store.append("models", {"id": model["id"], "family": keep, "family_was": label})
    return None


def analyst_runs_shown(context: Dict[str, Any]) -> List[str]:
    """The same evidence IDs for citation checks and the call record."""
    ids = []
    for key in ("results", "leaderboard", "parent_results"):
        for item in context.get(key) or []:
            if isinstance(item, dict):
                if item.get("run"):
                    ids.append(item["run"])
                ids.extend(fit["run"] for fit in item.get("fits") or [] if isinstance(fit, dict) and fit.get("run"))
    for change in context.get("replicated_changes") or []:
        ids.extend(change["evidence"])
    return list(dict.fromkeys(ids))


def _parent_results(context: Dict[str, Any], runs: List[Dict[str, Any]], view: View) -> None:
    """Identify both contributors even when one falls below the leaderboard."""
    visible = set(analyst_runs_shown(context))
    for result, run in zip(context["results"], runs):
        history = run["history"]
        second = history.get("second_parent")
        if second:
            result["second_parent"] = second.get("run") if isinstance(second, dict) else second
        for key in ("parent", "second_parent"):
            rid = result.get(key)
            parent = view.runs.get(rid) if isinstance(rid, str) else None
            if not parent:
                continue
            cid = parent.get("candidate")
            result[key + "_candidate"] = cid
            parts = history.get("parts_from")
            if isinstance(parts, dict) and isinstance(parts.get(cid), str):
                result.setdefault("parts_from", {})[cid] = parts[cid]
            if rid not in visible and view.full_value(parent) is not None:
                summary = {"run": rid, "candidate": cid, "score": parent["performance"]["score"]}
                if cached_score(parent):
                    summary["cached"] = True
                context.setdefault("parent_results", []).append(summary)
                visible.add(rid)


def analysis_results(view: View) -> List[Dict[str, Any]]:
    """Keep the saved analyst cursor in completion order, including historical imports."""
    seen = (r for r in view.ended() if r["performance"].get("status") != "not_run")
    return sorted(seen, key=lambda r: r.get("ended", 0))


def label_summaries(rows: List[dict], shown: set) -> None:
    """Prefer the blocks in this prompt to a writer's description of a possibly discarded draft."""
    for row in rows:
        if row.get("change"):
            summary = row.pop("change")
            if row.get("candidate") not in shown:
                row["unverified_writer_summary"] = summary


def _show_designs(context: dict, designer: Any, settings: dict, view: View) -> None:
    """Show the committed open blocks once per candidate. Writer descriptions can refer to discarded drafts."""
    allowed = space.open_blocks(designer.table, settings)
    remaining = 12000
    saved: Dict[str, dict] = {}
    seen = set()
    recent = context["results"] + context.get("parent_results", [])
    rows = recent + context["leaderboard"]
    # A comparison can carry a score without a result row, even for a direct parent.
    present = {row.get("run") for row in rows}
    extra = {rid: view.runs[rid]["candidate"] for fact in context["replicated_changes"]
             for rid in fact["evidence"] if rid not in present}
    if extra:
        context["comparison_candidates"] = extra
    candidates = [r.get("candidate") for r in recent] + list(extra.values())
    candidates.extend(r.get("candidate") for r in context["leaderboard"])
    for cid in candidates:
        if isinstance(cid, str) and cid.isidentifier() and cid not in seen and remaining > 0:
            seen.add(cid)
            blocks = designer.blocks(cid)
            if allowed and isinstance(blocks, dict) and all(isinstance(blocks.get(k), str) for k in allowed):
                opened = {k: blocks[k] for k in allowed}
                size = len(json.dumps(opened))
                if size <= min(remaining, 1000):
                    saved[cid] = opened
                    remaining -= size
    label_summaries(rows, set(saved))
    if saved:
        context["recorded_blocks"] = saved
    for row in context["results"]:
        before = saved.get(row.get("parent_candidate"))
        after = saved.get(row.get("candidate"))
        if before and after and not row.get("second_parent"):
            changes = space.diff(before, after, limit=400)
            size = len(json.dumps(changes))
            if changes and size <= min(remaining, 400):
                row["parent_diff"] = changes
                remaining -= size


def _blocks(store: Store, run: dict) -> Optional[dict]:
    blocks = read_json(os.path.join(store.dir, "candidates", run["candidate"], "blocks.json"))
    if isinstance(blocks, dict) and all(isinstance(text, str) for text in blocks.values()):
        return blocks
    return None


def _design_shape(store: Store, run: dict) -> Optional[tuple]:
    """Reject lookalike backgrounds when whole blocks or settings recur across designs."""
    shapes = []
    for name, text in sorted((_blocks(store, run) or {}).items()):
        _, shape = space.edit_context(text, None, store.block_files.get(name, "").endswith(".py"))
        if shape is None:
            return None
        shapes.append((name, shape))
    return tuple(shapes) if shapes else None


def _change(store: Store, parent: dict, child: dict) -> Optional[tuple]:
    """Identify the edit from the saved designs, independently of the writer's account."""
    a, b = _blocks(store, parent), _blocks(store, child)
    if a is None or b is None or a.keys() != b.keys():
        return None
    changed = [name for name in a if a[name] != b[name]]
    if len(changed) != 1:
        return None
    name, = changed
    before, after = parent.get("settings"), child.get("settings")
    if before == after:
        return ("block", name, a[name], b[name])
    # Two designs can make the same setting change against different backgrounds.
    try:
        (var, old), (new_var, new) = (space.parse_params(block[name]) for block in (a, b))
    except space.SpaceError:
        return None
    if var != new_var or old.keys() != new.keys():
        return None
    keys = [k for k in old if repr(old[k]) != repr(new[k])]
    if len(keys) == 1 and isinstance(before, dict) and isinstance(after, dict):
        key, = keys
        field = name + "." + key
        if before.get(field) == old[key] and {**before, field: new[key]} == after:
            return ("setting", field, old[key], new[key])
    return None


def _replications(store: Store, view: View) -> List[dict]:
    """Consider every comparable pair, so an analyst cannot omit a contrary result."""
    def eligible(r: dict) -> bool:
        cid = r.get("candidate")
        sources = r.get("sources")
        return (r.get("purpose") in SEARCH_PURPOSES and view.full_value(r) is not None
                and isinstance(cid, str) and cid.isidentifier() and view.run_of(cid) is r
                and r.get("job") and finite_number(r.get("charge")) and r["charge"] > 0
                and r.get("inherited_checkpoint") is False and isinstance(r.get("variables"), dict)
                and all(finite_number(r.get(k)) for k in ("seed", "allowance", "data_fraction"))
                and isinstance(sources, dict) and all(sources.get(k) for k in ("frozen", "adapter", "command")))

    def protocol(r: dict) -> tuple:
        sources = r["sources"]
        return (r["seed"], r["allowance"], r["variables"], r["data_fraction"],
                sources["frozen"], sources["adapter"], sources["command"])

    groups: Dict[str, List[dict]] = {}
    fragments: Dict[str, list] = {}
    operands: Dict[str, set] = {}
    spellings: Dict[tuple, set] = {}

    def spelling(kind: str, name: str, parts: tuple, key: Optional[str]) -> None:
        tokens = frozenset(tuple(space.TOKEN.findall(text)) for text in parts)
        spellings.setdefault((kind, name, tokens), set()).add(key)

    def record(change: tuple, pair: dict) -> str:
        # Keep actual parent, child and gain. Only the comparison between alternatives is aligned.
        kind, name, before, after = change
        reverse = json.dumps((kind, name, after, before))
        if reverse in groups:
            groups[reverse].append(dict(pair, reversed=True))
            return reverse
        key = json.dumps(change)
        groups.setdefault(key, []).append(pair)
        return key

    # The first completed comparison fixes the orientation, even when a lower ID finishes later.
    for child in sorted(view.search_runs(), key=lambda r: r.get("ended") or 0):
        history = child["history"]
        rid = history.get("parent")
        parent = view.runs.get(rid) if isinstance(rid, str) else None
        lineage = history.get("lineage")
        if (not parent or not lineage or lineage != parent["history"].get("lineage")
                or history.get("mode") != "local" or history.get("second_parent") or order(parent) >= order(child)
                or not eligible(parent) or not eligible(child) or protocol(parent) != protocol(child)):
            continue
        change = _change(store, parent, child)
        if change:
            pair = {
                "lineage": lineage, "parent": parent["id"], "child": child["id"],
                "before": parent["performance"]["score"], "after": child["performance"]["score"],
                "gain": view.full_value(child) - view.full_value(parent)}
            block_key = record(change, pair)
            # Whole-block matches require distinct designs to differ in some other block.
            # A literal edit can also recur against different backgrounds within one block.
            if change[0] == "block":
                python = store.block_files.get(change[1], "").endswith(".py")
                spelling("block", change[1], change[2:], block_key)
                operation = space.expression_edit(change[2], change[3]) if python else None
                literal = space.local_edit(change[2], change[3])
                key = None
                if operation:
                    edit, original = operation
                    key = record(("assignment", change[1], *edit), pair)
                    operands.setdefault(key, set()).add(original)
                elif literal:
                    key = record(("fragment", change[1], *literal), pair)
                    fragments.setdefault(key, []).extend((text, part, python) for text, part in zip(change[2:], literal))
                # A simultaneous formatting change can defeat exact substitution. Include
                # even unmatched pairs in the veto, never as positive evidence.
                alias = literal or space.local_edit(*(space.comparison_text(text, python) for text in change[2:]))
                if alias:
                    spelling("fragment", change[1], alias, key)

    ambiguous = {key for variants in spellings.values() if len(variants) > 1 for key in variants}
    facts = []
    for edit, pairs in groups.items():
        if edit in ambiguous or len({p["lineage"] for p in pairs}) < 2:
            continue
        ids = [p[key] for p in pairs for key in ("parent", "child")]
        if edit in operands and len(operands[edit]) != len(pairs):
            continue
        if edit in fragments:
            sites, backgrounds = zip(*(space.edit_context(*item) for item in fragments[edit]))
            if len(set(sites)) != 1 or None in backgrounds or len(set(backgrounds)) != len(ids):
                continue
        runs = [view.runs[rid] for rid in ids]
        if edit not in fragments:
            shapes = {_design_shape(store, r) for r in runs}
            if None in shapes or len(shapes) != len(ids):
                continue
        if (len({r.get("key") or r["candidate"] for r in runs}) != len(ids)
                or any(protocol(r) != protocol(runs[0]) for r in runs)):
            continue
        sign = 1 if pairs[0]["gain"] > 0 else -1
        smallest = min(sign * (-p["gain"] if p.get("reversed") else p["gain"]) for p in pairs)
        if smallest <= view.noise or math.isclose(smallest, view.noise, rel_tol=1e-12):
            continue
        kind, name, old, new = json.loads(edit)
        digest = hashlib.sha256(edit.encode()).hexdigest()
        detail = "from %r to %r" % (old, new)
        if len(detail) > 150:
            detail = "(edit %s)" % digest[:12]
        effect = "improved" if sign > 0 else "worsened"
        what = {"fragment": "text in block", "assignment": "assignment in block"}.get(kind, kind)
        statement = "The objective %s in separate lineages after changing %s %r %s." % (effect, what, name, detail)
        if any(p.get("reversed") for p in pairs):
            better, worse = (new, old) if sign > 0 else (old, new)
            if len(repr(better)) + len(repr(worse)) > 150:
                better, worse = (ids[1], ids[0]) if sign > 0 else (ids[0], ids[1])
                detail = "the version in %s over the version in %s" % (better, worse)
            else:
                detail = "%r over %r" % (better, worse)
            statement = "Across separate lineages, the objective favored %s for %s %r." % (detail, what, name)
        facts.append(dict(statement=statement, evidence=ids, comparisons=pairs, edit=digest))
    return facts


def lessons(store: Store, view: View, facts: Optional[List[dict]] = None) -> List[dict]:
    """Recheck support against the current record without rewriting the historical judgement."""
    rows = store.read("knowledge")
    for row in rows:
        if row.get("status") != "supported" or not isinstance(row.get("comparisons"), list):
            row["status"] = "tentative"
            continue
        if facts is None:
            facts = _replications(store, view)
        fact = next((f for f in facts if f["edit"] == row.get("edit")), None)
        if (fact and row.get("statement") != fact["statement"] and isinstance(row.get("evidence"), list)
                and len(fact["comparisons"]) > len(row["comparisons"])):
            # A later reverse comparison can confirm the finding while changing its wording.
            original = view.subset(lambda r: r["id"] in row["evidence"])
            fact = next((f for f in _replications(store, original) if f["edit"] == row.get("edit")), None)
        if fact and row.get("statement") == fact["statement"]:
            cited = [p for p in fact["comparisons"] if p in row["comparisons"]]
            if cited != row["comparisons"]:
                # Older records listed comparisons in launch order.
                cited.sort(key=lambda p: order(view.runs[p["child"]]))
            if (len({p["lineage"] for p in cited}) >= 2 and cited == row["comparisons"]
                    and row.get("evidence") == [p[key] for p in cited for key in ("parent", "child")]):
                continue
        row["status"] = "tentative"
    # Keep the most recent verified evidence once per edit. The ledger retains every analyst turn.
    latest = {r["edit"]: r for r in rows if r["status"] == "supported"}
    return [r for r in rows if r["status"] != "supported" or latest[r["edit"]] is r]


def analyse(store: Store, agents: Agents, designer: Any, view: View, settings: Dict[str, Any], since: int) -> bool:
    """The analyst's turn: lessons from the results since its last call, and questions for the person."""
    runs = [r for r in analysis_results(view)[since:] if not cached_score(r)]
    if not runs:
        return True
    facts = _replications(store, view)
    new = {r["id"] for r in runs}
    context = {
        "objective": settings["objective"], "noise_floor": view.noise, "current_period": view.period,
        "results": [{"run": r["id"], "candidate": r.get("candidate"), "lineage": r["history"].get("lineage"),
                     "period": r.get("period", 0), "comparable": view.full_value(r) is not None,
                     "family": (view.models.get(r.get("model")) or {}).get("family"), "move": r["history"].get("move"),
                     "change": r["history"].get("change_summary"), "hypothesis": r["history"].get("hypothesis"),
                     "status": r["performance"].get("status"), "score": r["performance"].get("score"),
                     "valid": r["performance"].get("valid"), "reason": r["performance"].get("reason"),
                     "parent": r["history"].get("parent")} for r in runs],
        "leaderboard": [designer.summary(view, c["id"]) for c in view.scored()[:10]],
        "families": family_counts(view),
        "replicated_changes": [f for f in facts if new.intersection(f["evidence"])],
        "lessons_so_far": [{"id": l["id"], "statement": l["statement"], "status": l["status"]}
                           for l in lessons(store, view, facts)][-30:]}
    _parent_results(context, runs, view)
    _show_designs(context, designer, settings, view)
    if settings["variation"].get("approaches") == "evolve":
        from . import approaches
        context["approaches"] = [{k: row[k] for k in ("id", "text", "by", "status", "designs", "finished", "win_rate")}
                                 for row in approaches.record(store, view).values()]
    try:
        output = agents.call("analyst", context, about="%d new results" % len(runs))
    except AgentError:
        return False
    # A candidate ID is not a run ID. A refused proposal, a refit or a
    # recheck makes those sequences diverge. Only cite results actually shown.
    visible = set(analyst_runs_shown(context))
    for lesson in output.get("lessons") or []:
        if isinstance(lesson, dict) and lesson.get("statement"):
            cited = lesson.get("evidence")
            if not isinstance(cited, list) or not cited:
                continue
            if not all(isinstance(e, str) and e in visible and e in view.runs for e in cited):
                # Dropping one citation can change the meaning of the claim. Keep only the raw reply.
                continue
            record = dict(statement=str(lesson["statement"])[:600], status="tentative", evidence=cited)
            if lesson.get("status") == "supported":
                for fact in context["replicated_changes"]:
                    if lesson["statement"] == fact["statement"] and sorted(cited) == sorted(fact["evidence"]):
                        record.update(fact, status="supported")
                        break
            store.append("knowledge", dict(record, id="K%d" % (len(store.read("knowledge")) + 1), call=output.get("_call")))
    if output.get("new_approach"):
        from . import approaches
        approaches.add(store, view, settings, [output["new_approach"]], output.get("_call"))
    for merge in (output.get("same_family") or [])[:5] if isinstance(output.get("same_family"), list) else []:
        if isinstance(merge, dict) and isinstance(merge.get("labels"), list):
            merge_families(store, view, [str(l) for l in merge["labels"]], merge.get("keep"), "analyst", output.get("_call"))
    for question in output.get("questions") or []:
        if isinstance(question, dict) and question.get("question"):
            store.append("questions", {"id": "Q%d" % (len(store.read("questions")) + 1), "question": str(question["question"])[:600],
                                       "default": question.get("default"), "from": "analyst", "status": "open"})
    return True


def review(store: Store, agents: Agents, view: View, settings: Dict[str, Any], why: str, only: Any = None) -> None:
    """The assessor's review of each role, written for the person. `only` names the roles the person asked for."""
    calls = store.read("calls")
    card = scorecard_from_calls(calls, view, float(settings["schedule"]["founder_credit"]))
    wanted = only if isinstance(only, list) and only else settings["audit"]["review_roles"]
    roles = sorted({c["role"] for c in calls if c.get("role") not in ("assessor", "translator")})
    if isinstance(wanted, list):
        roles = [r for r in roles if r in wanted]
    outcomes = {r["history"].get("call"): r for r in view.runs.values() if r["history"].get("call")}
    adopted = [e for e in store.merged_list("ledger") if e.get("kind") == "note" and e.get("from_review")
               and e.get("status") == "active"]
    for role in roles:
        log = []
        for call in [c for c in calls if c.get("role") == role][-60:]:
            run = outcomes.get(call["id"])
            log.append({"call": call["id"], "about": call.get("about"), "note": (call.get("output") or {}).get("note"),
                        "error": call.get("error"), "shown": call.get("shown"), "notes_shown": call.get("notes_shown"),
                        "stated": (run or {}).get("history", {}).get("forecast") if run else None,
                        "outcome": {"run": run["id"], "status": run["performance"].get("status"),
                                    "score": run["performance"].get("score")} if run else None})
        context = {"role": role, "why_now": why, "noise_floor": view.noise, "scorecard": card.get(role),
                   "spend": card["spend"].get(role), "by_move": card["by_move"] if role == "writer" else None,
                   "calls": log, "changes_adopted_from_earlier_reviews": [
                       {"id": e["id"], "text": e["text"]} for e in adopted if role in (e.get("roles") or [role])]}
        try:
            output = agents.call("assessor", context, about=role)
        except AgentError:
            continue
        store.append("reviews", {"id": "V%d" % (len(store.read("reviews")) + 1), "role": role, "why": why,
                                 "assessment": output.get("assessment"), "strengths": output.get("strengths") or [],
                                 "weaknesses": output.get("weaknesses") or [], "suggestions": output.get("suggestions") or [],
                                 "call": output.get("_call"), "status": "for the person"})

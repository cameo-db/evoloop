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

from typing import Any, Dict, List, Optional

from .agents import AgentError, Agents, call_totals, forecast_score
from .schedule import credit
from .store import Store, View, cached_score, finite_number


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
                context.setdefault("parent_results", []).append(
                    {"run": rid, "candidate": cid, "score": parent["performance"]["score"]})
                visible.add(rid)


def analysis_results(view: View) -> List[Dict[str, Any]]:
    """Keep the saved analyst cursor in completion order, including historical imports."""
    seen = (r for r in view.ended() if r["performance"].get("status") != "not_run")
    return sorted(seen, key=lambda r: r.get("ended", 0))


def analyse(store: Store, agents: Agents, designer: Any, view: View, settings: Dict[str, Any], since: int) -> bool:
    """The analyst's turn: lessons from the results since its last call, and questions for the person."""
    runs = [r for r in analysis_results(view)[since:] if not cached_score(r)]
    if not runs:
        return True
    context = {
        "objective": settings["objective"], "noise_floor": view.noise,
        "results": [{"run": r["id"], "candidate": r.get("candidate"), "lineage": r["history"].get("lineage"),
                     "family": (view.models.get(r.get("model")) or {}).get("family"), "move": r["history"].get("move"),
                     "change": r["history"].get("change_summary"), "hypothesis": r["history"].get("hypothesis"),
                     "status": r["performance"].get("status"), "score": r["performance"].get("score"),
                     "valid": r["performance"].get("valid"), "reason": r["performance"].get("reason"),
                     "parent": r["history"].get("parent")} for r in runs],
        "leaderboard": [designer.summary(view, c["id"]) for c in view.scored()[:10]],
        "families": family_counts(view),
        "lessons_so_far": [{"id": l["id"], "statement": l["statement"], "status": l["status"]}
                           for l in store.read("knowledge")][-30:]}
    _parent_results(context, runs, view)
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
            if not isinstance(cited, list):
                continue
            evidence = [e for e in cited if isinstance(e, str) and e in visible and e in view.runs]
            if not evidence:  # Preserve the raw reply, but do not teach an ungrounded claim.
                continue
            # A shared baseline, failed job or older protocol cannot count as replication.
            lineages = {r["history"].get("lineage") for r in (view.runs[e] for e in evidence)
                        if r.get("purpose", "search") in ("search", "trial") and view.full_value(r) is not None}
            lineages.discard(None)
            supported = lesson.get("status") == "supported" and len(lineages) >= 2 and len(evidence) == len(cited)
            status = "supported" if supported else "tentative"
            store.append("knowledge", {"id": "K%d" % (len(store.read("knowledge")) + 1), "statement": str(lesson["statement"])[:600],
                                       "status": status, "evidence": evidence, "call": output.get("_call")})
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

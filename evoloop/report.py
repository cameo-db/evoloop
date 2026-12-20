"""What a person reads about a run: `status.json` while it goes, `report.md` when asked or at the end."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from . import approaches, audit, form, schedule, skill, strategies, strategist, study
from .store import ENDED, Store, View, cached_score, write_json


def untracked(settings: Dict[str, Any], view: Any) -> List[str]:
    """Metrics the brief says to track, and test evaluations it says to run, that no result has reported."""
    scored = view.scored()
    if len(scored) < 3:
        return []
    valid, test = set(), set()
    for cand in scored:
        perf = view.evaluation_of(cand["id"]).get("performance") or {}
        valid |= set(perf.get("valid") or {})
        test |= set(perf.get("test") or {})
    named, ev = settings["objective"].get("metric"), settings["evaluation"]
    out = ["the brief tracks the metric `%s` (evaluation.metrics) and no result reports it: the evaluator should write "
           "it under diagnostics, or under diagnostics.hidden for a test-set metric" % name
           for name in sorted(ev.get("metrics") or {}) if name not in valid | test and name != named]
    return out + ["the brief asks for the test evaluation `%s` (evaluation.test_metrics) and no result reports it: the "
                  "evaluator should write it under diagnostics.hidden" % name
                  for name in sorted(ev.get("test_metrics") or {}) if name not in test]


def leaderboard(view: View, limit: int = 15, columns: Optional[List[str]] = None,
                references: Optional[List[Dict[str, Any]]] = None, allowance: Any = None) -> List[Dict[str, Any]]:
    """The best designs by validation score, with the baseline always shown, and the reference rows the person
    added (other models to compare with: never part of the search, and marked as such). Every row says how its
    score was reached: `state` is `full` for a fit of the whole run length (`length`), or `stopped at N%` for one
    stopped part way. Designs with only part-way scores are listed after the ranked ones, as provisional: they
    are not ranked with full-length fits. `columns` names further figures: valid.<metric>, test.<metric>, speed,
    best_epoch, epochs_run."""
    def row_of(cand: Dict[str, Any], score: Any, kind: str) -> Dict[str, Any]:
        run = view.evaluation_of(cand["id"])
        perf = run["performance"]
        cut = run.get("screened") if isinstance(run.get("screened"), dict) else None
        length = run.get("allowance") or allowance
        if kind == "provisional":
            share = cut.get("share") if cut else None
            state = "stopped at %d%%" % round(100 * float(share)) if isinstance(share, (int, float)) else "stopped early"
            length = cut.get("at") if cut and cut.get("at") is not None else None
        else:
            cached = sum(cached_score(view.runs[r]) for r in cand["runs"] if view.counts(view.runs[r]))
            state = "full"
            if cached == len(cand["values"]):
                state = "cached"
                length = run.get("allowance")  # The current allowance did not produce this score.
            elif cached:
                state = "cached + fresh"
        row = {"kind": kind, "model": cand["id"], "lineage": cand["lineage"], "family": cand["family"],
               "score": view.display(score), "state": state, "length": length,
               "fits": len(cand["values"]) or len(cand.get("partial") or [])}
        for column in columns or []:
            part, _, name = column.partition(".")
            if part in ("valid", "test"):
                row[column] = (perf.get(part) or {}).get(name)
            elif column == "speed":
                row[column] = (perf.get("inference_speed") or {}).get("examples_per_s") if isinstance(perf.get("inference_speed"), dict) else None
            else:
                row[column] = perf.get(column)
        row.update(parameters=perf.get("parameters"), minutes=perf.get("training_minutes"))
        return row

    def by_score(row: Dict[str, Any]) -> float:
        return -view.sign * float(row["score"]) if isinstance(row.get("score"), (int, float)) else float("inf")
    ranked = view.scored()
    shown = ranked[:limit] + [c for c in ranked[limit:] if view.run_of(c["id"]).get("purpose") == "baseline"]
    rows = [row_of(c, c["value"], "baseline" if view.run_of(c["id"]).get("purpose") == "baseline" else "design") for c in shown]
    for ref in references or []:
        row = {"kind": "reference", "model": ref.get("label"), "lineage": None, "family": ref.get("note"), "score": ref.get("score"),
               "state": "as given", "length": None, "fits": None}
        for column in columns or []:
            part, _, name = column.partition(".")
            row[column] = (ref.get(part) or {}).get(name) if part in ("valid", "test") else None
        row.update(parameters=ref.get("parameters"), minutes=None)
        rows.append(row)
    rows = sorted(rows, key=by_score)
    stopped = [c for c in view.cands.values() if c.get("provisional") is not None]
    rows += sorted((row_of(c, c["provisional"], "provisional") for c in stopped), key=by_score)[:max(0, limit - len(shown)) or 5]
    return rows


def snapshot(controller: Any, view: View, reason: Optional[str] = None) -> Dict[str, Any]:
    settings = controller.settings
    best = view.best()
    counts: Dict[str, int] = {}
    for run in view.runs.values():
        status = run["performance"].get("status")
        counts[status] = counts.get(status, 0) + 1
    blocked = controller.blocked or controller.agents.available() or controller.agent_block
    if reason and not reason.startswith(("paused", "interrupted")):
        blocked = None
    warm = study.warm_start(view)
    return {
        "run": controller.name, "updated": time.strftime("%Y-%m-%d %H:%M:%S"), "updated_t": time.time(), "ended": reason,
        "controller": {"turn_seconds": controller.state.get("turn_seconds"), "poll_seconds": controller.poll_seconds,
                       "slow_turns": controller.state.get("slow_turns") or []},
        "budget": {"evaluations": settings["budget"]["evaluations"], "spent": round(controller.spent(view), 2),
                   "fraction": round(schedule.fraction_used(view, settings), 3)},
        "best": {"candidate": best["id"], "score": view.display(best["value"]), "family": best["family"]} if best else None,
        **({"warm_start": warm} if warm else {}),
        "runs": counts, "designing": len(controller.writers), "period": view.period,
        "strategy": {"mechanism": settings["strategy"]["mechanism"], "islands": settings["strategy"]["islands"],
                     "harness": settings["harness"]["level"], "coordinator": settings["harness"]["coordinator"],
                     "run_type": settings["run"]["type"], "space": settings["space"]["preset"]},
        "shares_now": {k: round(v, 3) for k, v in schedule.shares(view, settings).items()},
        "returns_by_mode": {m: {k: round(v, 2) for k, v in row.items()} for m, row in schedule.credit(view, float(settings["schedule"]["founder_credit"])).items()},
        "agents": {"backend": settings["agents"]["backend"],
                   "dollars": None if settings["agents"]["backend"] in form.CLI_BACKENDS else round(controller.agents.dollars, 4),
                   "calls": controller.agents.count, "cap_calls": settings["budget"]["model_calls"],
                   "cap_dollars": settings["budget"]["model_dollars"], "blocked": blocked,
                   "calls_without_a_cost": controller.agents.unpriced},
        "spend": strategist.spending(controller.store, controller.agents, view, settings),
        "decisions_waiting": [e["id"] for e in controller.store.merged_list("ledger")
                              if e.get("kind") == "decision" and e.get("status") == "proposed"],
        "forced_slots": controller.state.get("forced") or [],
        "open_questions": [q for q in controller.store.merged_list("questions") if q.get("status") == "open"][-5:],
        "notes_in_force": [{"id": n["id"], "text": n["text"]} for n in settings.get("notes") or []],
    }


def status(controller: Any, view: View, reason: Optional[str] = None) -> None:
    write_json(os.path.join(controller.run_dir, "status.json"), snapshot(controller, view, reason))


def headings(columns: Optional[List[str]]) -> Dict[str, str]:
    """How a tracked metric is headed in a table: a validation metric by its name, a test evaluation by its name
    when the name already says test and as `test.<name>` when it does not."""
    fixed = ("kind", "model", "lineage", "family", "score", "state", "length", "fits", "parameters", "minutes")
    out = {}
    for column in columns or []:
        part, _, name = column.partition(".")
        if part == "valid" and name not in fixed:
            out[column] = name
        elif part == "test" and name.lower().startswith("test"):
            out[column] = name
    return out


def table(rows: List[Dict[str, Any]], names: Optional[Dict[str, str]] = None) -> List[str]:
    if not rows:
        return ["(none)"]
    heads = list(rows[0])
    shown = [(names or {}).get(h, h) for h in heads]

    def cell(value: Any) -> str:
        if isinstance(value, float):
            return "%.5g" % value
        return "" if value is None else str(value)
    out = ["| " + " | ".join(shown) + " |", "|" + "|".join("---" for _ in heads) + "|"]
    out.extend("| " + " | ".join(cell(row.get(h)) for h in heads) + " |" for row in rows)
    return out


def lines(controller: Any, view: View, reason: Optional[str] = None) -> List[str]:
    settings, store = controller.settings, controller.store
    snap = snapshot(controller, view, reason)
    out = ["# Run %s" % controller.name, "", "Goal: %s" % settings["objective"]["goal"], ""]
    if settings.get("_skill"):       # the skill whose settings and advice this search runs with
        out += ["Skill: %s." % settings["_skill"]["name"], ""]
    state = (reason or "").rstrip()
    if state and not state.endswith((".", "!", "?")):
        state += "."
    out.append("State: %s Evaluations spent: %s of %s. Agent spend: $%.2f over %d calls." % (
        state or "running.", snap["budget"]["spent"], snap["budget"]["evaluations"], controller.agents.dollars,
        controller.agents.count))
    if settings["agents"]["backend"] in form.CLI_BACKENDS:
        out[-1] = "%s Evaluations used %s of %s. %s calls used %s of %s. Dollar cost unavailable." % (
            state or "Running.", snap["budget"]["spent"], snap["budget"]["evaluations"],
            form.CLI_NAMES[settings["agents"]["backend"]], controller.agents.count, settings["budget"]["model_calls"])
    if snap.get("warm_start"):
        out.append(study.warm_summary(snap["warm_start"]))
        if snap["best"]:
            out.append("Overall leader %s scored %.6g." % (snap["best"]["candidate"], snap["best"]["score"]))
    elif snap["best"]:
        out.append("Best: %s (%s), score %.6g." % (snap["best"]["candidate"], snap["best"]["family"], snap["best"]["score"]))
    out += ["", "## Leaderboard (ranked by validation score)", ""] + table(leaderboard(view, int(settings["report"]["top"]), form.tracked_columns(settings),
                                                                         store.read("references"),
                                                                         allowance=settings["evaluation"]["allowance"]),
                                                                           headings(form.tracked_columns(settings)))
    out += ["", "`state` says how a score was reached: `full` is a fit of the whole run length; a design stopped part way "
            "is listed last as provisional and is not ranked with full-length fits.", ""]
    out += ["", "## Population (%s)" % settings["strategy"]["mechanism"], ""]
    population = strategies.make(settings).population(view, settings)
    out += table([{k: v for k, v in row.items() if not isinstance(v, (list, dict)) or k in ("parents", "cell")}
                  for row in population][:30])
    out += ["", "## What each mode returned", "",
            "Gain counts improvements above the noise floor in completion order, measured in noise floors. "
            "A search move that founded the lineage receives %.0f%% of each gain." % (100 * float(settings["schedule"]["founder_credit"])), ""]
    out += table([dict(mode=m, **row) for m, row in snap["returns_by_mode"].items()])
    card = audit.scorecard(store, view, float(settings["schedule"]["founder_credit"]))
    out += ["", "## By kind of move", ""] + table([dict(move=m, **row) for m, row in card["by_move"].items()])
    out += ["", "## Agents", ""] + table([dict(role=r, calls=row["calls"], dollars="unknown" if settings["agents"]["backend"] in form.CLI_BACKENDS else round(row["dollars"], 4),
                                               seconds=round(row["seconds"], 1), failed=row["failed"])
                                          for r, row in card["spend"].items()])
    if card.get("writer"):
        out += ["", "Writer forecasts against outcomes: " + "; ".join("%s %s" % (k.replace("_", " "), v)
                                                                      for k, v in card["writer"].items() if v is not None) + "."]
    if card.get("coordinator"):
        out += ["", "Coordinator: %d choices, %d of them a departure from what the schedule alone would have chosen." % (
            card["coordinator"]["choices"], card["coordinator"]["departed_from_the_schedule"])]
    if controller.agents.unpriced and settings["agents"]["backend"] not in form.CLI_BACKENDS:
        out += ["", "WARNING: %d agent calls came back with no cost; the spend figure above leaves them out." %
                controller.agents.unpriced]
    ledger = [e for e in store.merged_list("ledger") if e.get("kind") in ("init", "set", "note", "stop", "period", "withdraw", "review", "skill",
                                                                           "lineage", "approve", "decline", "rehash", "force", "import", "reference")]
    decisions = [e for e in store.merged_list("ledger") if e.get("kind") == "decision"]
    if decisions:
        out += ["", "## The strategist", "",
                "The forecast starts with the results available when the meeting began. The starting count includes "
                "only full-length search designs in that period. A decision or approval can arrive later. "
                "Gain shows how far the best score rose through the indicated run, in noise floors. "
                "It does not establish what the decision caused.", ""]
        out += table([{"id": e["id"], "decision at evaluation": e.get("at_evaluations"),
                       "forecast after designs": (e.get("forecast_reference") or {}).get("designs"),
                       "through run": (e.get("outcome") or {}).get("through"), "action": e.get("action"),
                       "args": json.dumps(e.get("args"), default=str)[:70], "status": e.get("status"),
                       "expected gain": (e.get("expects") or {}).get("gain"),
                       "gain that followed": (e.get("outcome") or {}).get("gain"),
                       "why": (e.get("why") or e.get("reason") or "")[:90]} for e in decisions])
        waiting = [e for e in decisions if e.get("status") == "proposed"]
        if waiting:
            out += ["", "### Waiting for your yes or no", "",
                    "Answer with `evoloop approve` or `evoloop decline` and `--id`. A yes is checked against the run as it "
                    "is then; a decision left unanswered lapses.", ""]
            for e in waiting:
                out += ["- **%s** `%s` %s" % (e["id"], e.get("action"), json.dumps(e.get("args"), default=str)),
                        "  - its reason: %s" % (e.get("reason") or "(none given)"),
                        "  - it expects: %s" % json.dumps(e.get("expects"), default=str),
                        "  - it waits because: %s" % e.get("why")]
    if approaches.on(settings) or store.read("approaches"):
        out += ["", "## Approaches handed to the writers", "",
                "Beat reference: the share of finished designs that beat their parent (or, with no parent, the middle "
                "of all designs) by more than the noise. `none` is no approach.", ""] + table(approaches.table(store, view))
    by_model = writers_by_model(store, view)
    if len(by_model) > 1:
        out += ["", "## Writers by model", ""] + table(by_model)
    money = snap["spend"]
    if money.get("projected") is not None:
        out += ["", "## Agent spend", "", "$%.2f so far, $%.3f per design; at that rate the run ends at about $%.2f%s." % (
            money["dollars"], money["per_design"], money["projected"],
            " against a cap of $%.2f" % float(money["cap"]) if money.get("cap") is not None else "")]
    out += ["", "## Steering ledger", ""]
    for e in ledger:
        what = {"init": "started as %s, %s strategy, %s harness" % (e.get("run_type"), e.get("strategy"), e.get("harness")),
                "set": "%s: %r -> %r" % (e.get("key"), e.get("old"), e.get("value")),
                "note": "note to %s: %s%s" % (", ".join(e.get("roles") or []) or "all roles", e.get("text"),
                                              " [withdrawn]" if e.get("status") == "withdrawn" else ""),
                "stop": "stop %s" % (e.get("run") or "(drain)"), "withdraw": "withdrew %s" % e.get("target"),
                "period": "period %s began; leaders %s %s" % (e.get("period"), e.get("leaders"), e.get("how")),
                "review": "review asked for",
                "rehash": "the frozen code was changed on purpose%s" % ("; scores before and after are not compared" if e.get("new_period") else ""),
                "force": "ordered the next %s slot(s): %s%s%s" % (e.get("count"), e.get("mode"), " (%s)" % e["move"] if e.get("move") else "",
                                                                 "; instruction: %s" % e["instruction"] if e.get("instruction") else ""),
                "import": "imported %s from %s" % (", ".join(e.get("imported") or []) or "nothing", e.get("source")),
                "reference": "reference row %s (score %s)" % (e.get("label"), e.get("score")),
                "lineage": "lineage %s %s" % (e.get("lineage"), e.get("to")),
                "skill": "the skill file(s) %s changed (%s -> %s)" % (", ".join(e.get("skills") or []), e.get("before"), e.get("after")),
                "approve": "approved %s" % e.get("target"), "decline": "declined %s" % e.get("target")}[e["kind"]]
        if e.get("decision"):
            what += " [decision %s]" % e["decision"]
        if e.get("status") == "refused":
            what += " (REFUSED: %s)" % e.get("why")
        if e.get("also_changed"):   # a change of the budget or the run type moves the settings that follow from it
            what += "; with it changed: " + ", ".join("%s %r -> %r" % (k, v[0], v[1]) for k, v in sorted(e["also_changed"].items()))
        out.append("- %s, at %s evaluations, by %s: %s%s" % (e.get("id"), e.get("at_evaluations"), e.get("by") or "the loop",
                                                           what, " (%s)" % e["reason"] if e.get("reason") else ""))
    if card["notes"]:
        out += ["", "Notes as read by the agents: " + "; ".join(
            "%s shown to %d calls, cited by %d" % (n, row["shown_to_calls"], row["said_followed"])
            for n, row in card["notes"].items()) + "."]
    lessons = audit.lessons(store, view)
    if lessons:
        out += ["", "## Lessons", ""] + ["- %s (%s; %s)" % (l["statement"], l["status"], ", ".join(l.get("evidence") or []))
                                         for l in lessons[-20:]]
    reviews = store.read("reviews")
    if reviews:
        out += ["", "## Reviews of the agents", ""]
        for r in reviews:
            out += ["### %s, %s (%s)" % (r["role"], r["why"], r["id"]), "", str(r.get("assessment") or ""), ""]
            out += ["- suggestion: %s (figure: %s)" % (s.get("change"), s.get("figure")) for s in r.get("suggestions") or []
                    if isinstance(s, dict)]
    questions = [q for q in store.merged_list("questions") if q.get("status") == "open"]
    if questions:
        out += ["", "## Questions for you", "", "Answer one with `evoloop reply ... --id Q1 \"your answer\"`; with no text it is closed "
                "unanswered.", ""] + ["- %s: %s (default: %s)" % (q["id"], q["question"], q.get("default")) for q in questions]
    failed = [r for r in view.runs.values() if r["performance"].get("status") in ("failed", "invalid", "not_run")]
    if failed:
        out += ["", "## Runs without a score", ""]
        for r in failed[-20:]:
            out.append("- %s (%s): %s" % (r["id"], r["performance"]["status"], str(r["performance"].get("reason"))[:200]))
            if r["performance"].get("error"):     # the error (quick check or training crash), as the writers are shown it
                out += [""] + ["      " + line for line in str(r["performance"]["error"]).splitlines()] + [""]
    notes = form.warnings(settings) + skill.missing(settings.get("_skill"), view, store.read("references")) + untracked(settings, view)
    if notes:
        out += ["", "## Warnings", ""] + ["- " + n for n in notes]
    return out


def write(controller: Any, view: View, reason: Optional[str] = None) -> str:
    path = os.path.join(controller.run_dir, "report.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines(controller, view, reason)) + "\n")
    return path


def writers_by_model(store: Store, view: View) -> List[Dict[str, Any]]:
    """With several models writing (`agents.writer_mix`): what the designs of each came to."""
    drawn = {c["id"]: c["drawn_model"] for c in store.read("calls") if c.get("role") == "writer" and c.get("drawn_model")}
    rows: Dict[str, Dict[str, Any]] = {}
    for call, model in drawn.items():
        rows.setdefault(model, {"model": model, "calls": 0, "designs": 0, "scored": 0, "beat reference": 0, "best": None})["calls"] += 1
    for run in view.runs.values():
        model = drawn.get(run["history"].get("call"))
        if model is None or run.get("purpose", "search") not in ("search", "trial"):
            continue
        row = rows[model]
        row["designs"] += 1
        own = view.full_value(run)
        if own is not None:
            row["scored"] += 1
            row["best"] = view.display(own) if row["best"] is None else view.display(max(view.sign * row["best"], own))
        row["beat reference"] += int(approaches.reward(view, run) or 0)
    return sorted(rows.values(), key=lambda r: r["model"])

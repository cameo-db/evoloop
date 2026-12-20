"""The loop.

One controller per run. Each turn it reads the person's requests into the ledger, works out the settings
in force, follows the running jobs, and, when a job slot is free and the budget allows, has one more
design written: the schedule picks the kind of slot, the strategy picks the parents, a writer (or code)
makes the design, code checks it, and it is submitted. A design is written only when it can run.

Everything the controller knows is in the run's stores, so it can be stopped and started again at any
point, and a change of strategy, schedule, harness or search space takes effect at the next design."""
from __future__ import annotations

import concurrent.futures
import json
import math
import os
import random
import shutil
import signal
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from . import approaches, audit, form, jobs, report, schedule, site, skill, space, strategies, strategist, study
from .agents import AgentError, Agents, AgentsUnavailable
from .design import Designer
from .store import ENDED, SCORED, Store, View, cached_score, evaluation_count, finite_number, read_json, write_json

REPLACEMENTS = 2      # how often the design of one waiting job may be replaced
STOP_GRACE = 300.0    # seconds a run told to stop is given at the least
def _spread(values: List[float]) -> Optional[float]:
    """The sample standard deviation of a design's scores, to three figures; None when it cannot be told."""
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    spread = (sum((v - mean) ** 2 for v in values) / (len(values) - 1)) ** 0.5
    return float("%.3g" % spread) if spread > 0 else None


STALL = 8   # designs refused in a row, with nothing running, before the run stops as stalled
SLOW_TURN = 60.0   # seconds one turn may take before it is reported: nothing is started or collected during a turn


IDEA_CODE = 12000      # characters of an idea's code that are kept and shown


class Controller:
    def __init__(self, folder: str, name: str, backend: Any = None, agent_backend: Any = None, poll: Optional[float] = None):
        self.folder = os.path.abspath(folder)
        self.name = name
        self.run_dir = os.path.join(self.folder, "runs", name)
        self.store = Store(self.run_dir)
        self.brief = form.load_brief(self.folder)
        self.info = read_json(os.path.join(self.run_dir, "run.json"), {}) or {}
        if self.info.get("brief"):
            self.brief = self.info["brief"]   # a run keeps the brief it started with; changes go through the ledger
        self.settings, self.sources = form.resolve(self.brief, self.store.merged_list("ledger"), self.folder)
        self.agents = Agents(self.settings, self.folder, self.store, backend=agent_backend)
        self.designer = Designer(self.folder, self.run_dir, self.store, self.agents, seed=int(self.settings["evaluation"]["seed"]))
        self.backend = backend or jobs.make(self.settings)
        self.poll_seconds = poll if poll is not None else (20.0 if self.backend.name == "slurm" else 1.0)
        self.rng = random.Random(1000 + int(self.settings["evaluation"]["seed"]))
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=int(self.settings["agents"]["max_concurrent_calls"]))
        self.designing: List[Tuple[concurrent.futures.Future, str, Dict[str, Any]]] = []
        self.side: List[Tuple[str, concurrent.futures.Future, int]] = []
        self.pending: List[Dict[str, Any]] = []
        self.refused = 0
        self.blocked: Optional[str] = None          # a job could not be submitted
        self.unmeasured: List[str] = []              # figures a limit names that a result did not report
        self.agent_block: Optional[str] = None      # no agent call can be made
        self.submit_failures = 0
        self.retry_after = 0.0
        self.code_changed: Optional[str] = None     # the frozen code is not what the run started with
        self.code_checked = 0.0
        self.draining = False
        self.stop_now = False
        self.started = time.time()
        self.state = read_json(os.path.join(self.run_dir, "controller.json"), {}) or {}
        self.state.setdefault("analysed", 0)
        self.state.setdefault("reviewed", [])
        self.state.setdefault("rechecked", 0)
        self.state.setdefault("noise_queued", 0)       # further fits of the baseline queued to measure the noise
        self.state.setdefault("noise_measured", False)
        self.state.setdefault("final_queued", False)   # the re-fits of the best designs at the end
        self.state.setdefault("period", 0)
        self.state.setdefault("seats", [])      # jobs waiting in the queue whose design was withdrawn: the next design takes them
        self.state.setdefault("screen", {})
        self.state.setdefault("forced", [])
        self.state.setdefault("met_at", 0)
        self.state.setdefault("governed_at", 0)

    # --- starting --------------------------------------------------------------------------------
    def begin(self) -> None:
        """Start a new run: freeze the brief and the base, record the person's own words, queue the baseline."""
        if self.info:
            return
        if not form.confirmed(self.brief):
            raise form.BriefError("the brief is not confirmed (run `evoloop brief --confirm NAME` after reading `evoloop plan`)")
        if skill.checkout(form.given(self.brief).get("run.skill"), self.folder):
            self.refresh()
        if self.settings.get("_site_fault"):
            raise form.BriefError(self.settings["_site_fault"])
        if self.settings.get("_skill_fault"):
            raise form.BriefError(self.settings["_skill_fault"])
        moved = form.skills_changed(self.brief, self.folder)
        if moved:      # what was confirmed is what runs: an edit made after confirming is read and confirmed first
            raise form.BriefError("the skill file of %s changed after the brief was confirmed. Read `evoloop plan`, then "
                                  "confirm again (`evoloop brief --confirm NAME`)" % ", ".join(moved))
        self.info = {"name": self.name, "started": time.strftime("%Y-%m-%d %H:%M"), "brief": self.brief,
                     "frozen": space.frozen_hash(os.path.join(self.folder, "base"), os.path.join(self.folder, "adapter")),
                     "status": "running"}
        write_json(os.path.join(self.run_dir, "run.json"), self.info)
        by = (self.brief.get("status") or {}).get("confirmed_by")
        self.ledger({"kind": "init", "by": by, "run_type": self.settings["run"]["type"],
                     "strategy": self.settings["strategy"]["mechanism"], "harness": self.settings["harness"]["level"]})
        if self.settings["run"]["description"]:
            self.ledger({"kind": "note", "by": by, "text": self.settings["run"]["description"], "roles": [],
                         "status": "active", "reason": "the person's own description of the search"})
        view = self.view()
        mode = self.settings["baseline"]["mode"]
        if mode != "skip":
            run = self.designer.baseline(view, self.settings)
            if mode == "import":
                result = read_json(os.path.join(str(self.settings["baseline"]["import_from"]), "result.json"))
                if not isinstance(result, dict):
                    raise form.BriefError("baseline.import_from has no result.json")
                run["charge"] = 0.0
                self.store.append("runs", run)
                self.finish(run, {"state": "ended", "exit": 0}, result=result)
            else:
                self.queue(run)

    def frozen_now(self) -> str:
        return space.frozen_hash(os.path.join(self.folder, "base"), os.path.join(self.folder, "adapter"))

    def frozen_fault(self) -> Optional[str]:
        """Why nothing new may start: the frozen code (everything outside the marked blocks, and the adapter)
        is not what this run started with. Jobs already running are left alone. The person either restores the
        files or records the change with `evoloop rehash`, saying whether it moves scores."""
        self.code_checked = time.time()
        if self.info.get("frozen") and self.frozen_now() != self.info["frozen"]:
            return ("the frozen code (base/ outside the marked blocks, or adapter/) has changed since this run started. "
                    "Restore it, or record the change: evoloop rehash DIR --name %s --by NAME --reason WHY "
                    "(add --moves-scores if scores before and after are not comparable)" % self.name)
        return None

    def rehash(self, who: Any, why: Any, moves_scores: bool) -> None:
        """The person's word that a change to the frozen code is meant: recorded with what changed, and the run goes on."""
        old, new = self.info.get("frozen"), self.frozen_now()
        if old == new:
            self.ledger({"kind": "rehash", "by": who, "reason": why, "status": "refused", "why": "the frozen code has not changed"})
            return
        self.info["frozen"] = new
        write_json(os.path.join(self.run_dir, "run.json"), self.info)
        self.ledger({"kind": "rehash", "by": who, "reason": why, "status": "applied", "old": old, "new": new,
                     "new_period": bool(moves_scores)})
        self.code_changed = None
        self.refresh()

    # --- the stores ------------------------------------------------------------------------------
    def view(self) -> View:
        return View.load(self.store, self.settings)

    def ledger(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        entry = dict(entry, id="S%d" % (len(self.store.read("ledger")) + 1))
        entry.setdefault("at_evaluations", evaluation_count(self.store.merged("runs").values()))
        return self.store.append("ledger", entry)

    def update(self, run_id: str, **fields: Any) -> None:
        self.store.append("runs", dict(fields, id=run_id))

    def queue(self, run: Dict[str, Any]) -> None:
        """A run the loop makes itself (the baseline, a re-check, a reference for a new period): recorded at
        once under the next free id, so that no design written meanwhile can take the same id, then started
        when a slot is free."""
        run["id"] = "R%d" % (len(self.store.merged("runs")) + 1)
        self.store.append("runs", run)
        self.pending.append(run)

    def read_inbox(self) -> None:
        """The person's requests, written by `evoloop set`, `note`, `stop`, `review`. Each becomes a ledger
        entry, applied or refused with the reason. A refused request changes nothing and the run goes on."""
        folder = os.path.join(self.run_dir, "requests")
        if not os.path.isdir(folder):
            return
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if not name.endswith(".json") or not os.path.isfile(path):
                continue
            request = read_json(path, {}) or {}
            try:
                self.take(request)
            except Exception as exc:   # a request that cannot be carried out is refused on the record; the run goes on
                self.ledger({"kind": str(request.get("kind") or "request"), "by": request.get("by"), "status": "refused",
                             "why": "%s: %s" % (type(exc).__name__, exc), "request": request})
            os.makedirs(os.path.join(folder, "done"), exist_ok=True)
            os.replace(path, os.path.join(folder, "done", "%d_%s" % (int(time.time()), name)))

    def take(self, request: Dict[str, Any]) -> None:
        who, why = request.get("by"), request.get("reason")
        kind = request.get("kind")
        if kind == "set":
            for key, value in (request.get("changes") or {}).items():
                fault = form.check_change(key, value)
                if not fault:      # what this machine does not allow is refused, whoever asks
                    fault = site.forbidden(self.settings.get("_site"), key, value)
                if not fault and key == "run.skill":     # a skill that cannot be found or read is refused, not half-applied
                    fault = skill.combine(value, self.folder)[1]
                    if not fault:      # the search gets its own copy of each skill, to read and to edit
                        skill.checkout(value, self.folder)
                old = form.get(self.settings, key)
                entry = {"kind": "set", "key": key, "value": value, "old": old, "by": who, "reason": why,
                         "status": "refused" if fault else "applied", "why": fault}
                if not fault and form.starts_period(key) and self.settings["evaluation"]["on_length_change"] != "compare_anyway":
                    entry["new_period"] = True
                before = form.flatten({k: v for k, v in self.settings.items() if not k.startswith("_") and k != "notes"})
                entry = self.ledger(entry)
                self.refresh()   # so that the next change records the value this one left
                after = form.flatten({k: v for k, v in self.settings.items() if not k.startswith("_") and k != "notes"})
                also = {k: [before.get(k), v] for k, v in after.items() if k != key and before.get(k) != v}
                if also:   # a change of the budget or the run type moves the settings that follow from it: say which
                    self.store.append("ledger", {"id": entry["id"], "also_changed": also})
        elif kind == "note":
            self.ledger({"kind": "note", "text": str(request.get("text") or ""), "roles": request.get("roles") or [],
                         "by": who, "reason": why, "status": "active", "from_review": request.get("from_review")})
        elif kind == "withdraw":
            target = request.get("id")
            found = any(e.get("id") == target and e.get("kind") == "note" for e in self.store.read("ledger"))
            if found:
                self.store.append("ledger", {"id": target, "status": "withdrawn", "withdrawn_by": who})
            self.ledger({"kind": "withdraw", "target": target, "by": who, "reason": why,
                         "status": "applied" if found else "refused", "why": None if found else "no note has that id"})
        elif kind == "stop":
            if request.get("run"):
                self.stop_run(str(request["run"]), who, why)
            else:
                self.draining = True
                self.ledger({"kind": "stop", "drain": True, "by": who, "reason": why, "status": "applied"})
        elif kind in ("approve", "decline"):
            self.answer(str(request.get("id")), kind == "approve", who, why)
        elif kind == "lineage":
            self.set_lineage(str(request.get("lineage")), str(request.get("to")), who, why)
        elif kind == "decisions":      # what the conductor decided while talking with the person: checked like any other
            self.take_decisions([d for d in request.get("decisions") or [] if isinstance(d, dict)])
        elif kind == "rehash":
            self.rehash(who, why, bool(request.get("moves_scores")))
        elif kind == "rerun":
            self.rerun(str(request.get("run")), bool(request.get("keep_checkpoint")), who, why)
        elif kind == "reply":
            self.reply(str(request.get("id")), request.get("text"), who, why)
        elif kind == "force":
            self.order(request, who, why)
        elif kind == "import":
            top = request.get("top", 3)
            if not request.get("candidates") and (type(top) is not int or top < 1):
                raise ValueError("the number of designs to import must be a positive integer")
            (self.import_study if request.get("study") else self.import_designs)(request, who, why)
        elif kind == "reference":
            row = {k: request.get(k) for k in ("label", "score", "valid", "test", "parameters", "note", "source")}
            if not row["label"] or not finite_number(row["score"]):
                raise ValueError("a reference row needs a label and a score")
            self.store.append("references", dict(row, id="X%d" % (len(self.store.read("references")) + 1), by=who))
            self.ledger({"kind": "reference", "label": row["label"], "score": row["score"], "by": who, "reason": why, "status": "applied"})
        elif kind == "review":
            self.state["review_now"] = request.get("roles") or "all"
            self.ledger({"kind": "review", "by": who, "reason": why, "roles": request.get("roles") or "all", "status": "applied"})
        else:
            raise ValueError("unknown kind of request: %r" % kind)

    def refresh(self) -> None:
        self.settings, self.sources = form.resolve(self.brief, self.store.merged_list("ledger"), self.folder)
        self.agents.update(self.settings)

    def note_skill(self) -> None:
        """A skill's file is the person's to edit, during a run too. Each edit is put on the record: which skill,
        and the digest of the file before and after."""
        now = (self.settings.get("_skill") or {}).get("digests") or {}
        before = self.state.get("skill_digests")
        if before is not None and before != now and self.info:
            changed = sorted(n for n in before if n in now and before[n] != now[n])   # edits; a change of skills is a `set`
            if not changed:
                self.state["skill_digests"] = dict(now)
                return
            self.ledger({"kind": "skill", "skills": changed, "before": {n: before.get(n) for n in changed},
                         "after": {n: now.get(n) for n in changed}, "by": "an edit to the skill files", "status": "applied"})
        self.state["skill_digests"] = dict(now)

    # --- jobs ------------------------------------------------------------------------------------
    def out_dir(self, run: Dict[str, Any]) -> str:
        return os.path.join(self.run_dir, "out", run["id"])

    def checkpoint_dir(self, run: Dict[str, Any]) -> str:
        return os.path.join(self.run_dir, "checkpoints", "%s_s%s_p%s" % (run["candidate"], run["seed"], run.get("period", 0)))

    def submit(self, run: Dict[str, Any]) -> None:
        out, work = self.out_dir(run), os.path.join(self.run_dir, "work", run["id"])
        os.makedirs(out, exist_ok=True)
        os.makedirs(self.checkpoint_dir(run), exist_ok=True)
        if not os.path.isdir(work):
            space.materialize(os.path.join(self.folder, "base"), os.path.join(self.folder, "adapter"),
                              self.designer.blocks(run["candidate"]), work)
        env = jobs.environment(run, out, self.checkpoint_dir(run), self.settings)
        parent = self.store.merged("runs").get(run["history"].get("parent")) if self.settings["evaluation"].get("inherit_weights") else None
        if parent and run.get("purpose", "search") in ("search", "trial") and os.path.isdir(self.checkpoint_dir(parent)):
            # The child may start from what its parent learned; the adapter decides what fits and loads it.
            env["EVO_PARENT_CHECKPOINT_DIR"] = self.checkpoint_dir(parent)
        seat = next((s for s in self.state["seats"] if s.get("gpu_type") == jobs.gpu_type_for(run, self.settings["compute"])), None)
        try:
            if seat is not None:      # a job already in the queue is waiting for a design: this one takes its place there
                self.backend.assign(seat, run, work, env, self.settings)
                self.state["seats"].remove(seat)
                job = seat
            else:
                job = self.backend.submit(run, work, env, self.settings)
        except Exception as exc:
            # Tried again after a pause; after three failures in a row the run stops as paused, with the reason.
            self.update(run["id"], performance={"status": "designed"}, submit_error=str(exc)[:300])
            self.submit_failures += 1
            self.retry_after = time.time() + 60.0
            self.blocked = "a job could not be submitted: %s" % str(exc)[:200]
            return
        self.submit_failures, self.blocked = 0, None
        self.update(run["id"], job=job, variables=dict(self.settings["evaluation"].get("variables") or {}), allowance=float(run.get("allowance") or self.settings["evaluation"]["allowance"]),
                    performance={"status": "queued"})

    def stop_run(self, run_id: str, who: Any, why: Any) -> None:
        run = self.store.merged("runs").get(run_id)
        if run is None or run["performance"].get("status") in ENDED:
            self.ledger({"kind": "stop", "run": run_id, "by": who, "reason": why, "status": "refused",
                         "why": "no such run in flight"})
            return
        if not run.get("job"):   # recorded but not started: it is withdrawn, uncharged
            self.pending = [p for p in self.pending if p["id"] != run_id]
            self.update(run_id, charge=0.0, performance={"status": "not_run", "reason": "withdrawn by %s before it started" % who})
        else:
            jobs.tell(self.out_dir(run), "stop")
            self.update(run_id, stopped_by={"who": who, "why": why, "t": time.time()})
        self.ledger({"kind": "stop", "run": run_id, "by": who, "reason": why, "status": "applied"})

    def rerun(self, which: str, keep_checkpoint: bool, who: Any, why: Any) -> None:
        """Train again a design whose run ended without a score, for instance after the evaluator was repaired. It
        is the same design, with the same seed, and it is charged like any evaluation once it has a score."""
        view = self.view()
        cand = which if which in view.cands else (view.runs.get(which) or {}).get("candidate")
        runs_of = [view.runs[r] for r in (view.cands.get(cand) or {}).get("runs") or []] if cand else []
        fault = None
        if not runs_of or not runs_of[-1].get("candidate"):
            fault = "no such run or design"
        elif any(r["performance"].get("status") not in ENDED for r in runs_of):
            fault = "a run of this design is still going"
        elif runs_of[-1]["performance"].get("status") not in ("failed", "invalid", "not_run"):
            fault = "its last run has a score: a run is repeated only when it ended without one"
        if fault:
            self.ledger({"kind": "rerun", "run": which, "by": who, "reason": why, "status": "refused", "why": fault})
            return
        old = runs_of[-1]
        if not keep_checkpoint:      # a fresh start: whatever the broken run left behind is not continued
            shutil.rmtree(self.checkpoint_dir(dict(old, period=view.period)), ignore_errors=True)
        run = self.designer.again(view, old["candidate"], "rerun", int(old.get("seed") or 0), self.settings)
        run["history"]["rerun_of"] = old["id"]
        self.queue(run)
        self.ledger({"kind": "rerun", "run": old["id"], "as": run["id"], "design": old["candidate"], "by": who, "reason": why,
                     "status": "applied", "from_checkpoint": keep_checkpoint})

    def reply(self, which: str, text: Any, who: Any, why: Any) -> None:
        """The person's answer to a question an agent asked. The question is closed, and the answer becomes a
        note every agent reads. With no text the question is closed unanswered."""
        asked = self.store.merged("questions").get(which)
        if not asked or asked.get("status") != "open":
            self.ledger({"kind": "reply", "id": which, "by": who, "reason": why, "status": "refused",
                         "why": "no open question with that id"})
            return
        said = str(text or "").strip()
        self.store.append("questions", {"id": which, "status": "answered" if said else "dismissed", "answer": said or None, "by": who})
        if said:
            self.ledger({"kind": "note", "text": "A question the analyst asked (\"%s\") was answered by %s: %s" % (
                             asked["question"], who or "the person", said),
                         "roles": [], "by": who, "reason": why, "status": "active", "answers": which})
        else:
            self.ledger({"kind": "reply", "id": which, "by": who, "reason": why, "status": "applied", "dismissed": True})

    def superseded(self, run: Dict[str, Any], view: View) -> Optional[str]:
        """Why a design that has not started is no longer the one the search would write, or None. Only an edit
        or a cross can be overtaken: its parent was chosen as the one to build on, and since the design was
        written another design of the parent's lineage has beaten that parent by more than the noise floor."""
        hist = run.get("history") or {}
        parent = view.runs.get(hist.get("parent") or "")
        if run.get("purpose", "search") != "search" or hist.get("mode") not in ("local", "cross") or not parent:
            return None
        old = view.cands.get(parent.get("candidate"))
        if not old or old["value"] is None or not old.get("lineage"):
            return None
        for cand in view.scored():
            if cand["lineage"] != old["lineage"] or cand["id"] == old["id"] or cand["value"] - old["value"] <= view.noise:
                continue
            landed = max(float(view.runs[r].get("t") or 0) for r in cand["runs"])
            if landed > float(run.get("designed") or 0):
                return "%s, which it builds on, was beaten by %s of the same lineage after it was written" % (old["id"], cand["id"])
        return None

    def rejudge(self, run: Dict[str, Any], view: View) -> None:
        """A design waiting for its first start is replaced when newer results have overtaken it. The job keeps its
        place in the queue and the next design written takes it; the replaced design is recorded, uncharged."""
        job = run.get("job") or {}
        done = int(job.get("replaced") or 0)
        if not self.settings["compute"].get("refresh_waiting") or run.get("restarts") or run.get("running_since") \
                or done >= REPLACEMENTS or self.draining or self.agents.available() \
                or strategist.reserve_reached(self.agents, self.settings):
            return
        why, withdraw = self.superseded(run, view), getattr(self.backend, "withdraw", None)
        if why and withdraw and withdraw(job):
            self.update(run["id"], job=None, charge=0.0, replaced_in_queue={"why": why, "t": time.time()},
                        performance={"status": "not_run", "reason": "replaced while it waited in the queue: %s" % why})
            self.state["seats"].append(dict(job, replaced=done + 1))

    def tidy_seats(self, close: bool = False) -> None:
        """Jobs without a design: one that has ended is forgotten, and all are cancelled when no design will come."""
        for seat in list(self.state["seats"]):
            if close:
                self.backend.cancel({"job": seat})
            elif self.backend.state({"job": seat})["state"] in ("waiting", "running"):
                continue
            self.state["seats"].remove(seat)

    def stop_grace(self, run: Dict[str, Any]) -> float:
        """Seconds a run told to stop is given before its job is cancelled. The evaluator reads the request when it
        next reports, so it gets twice its usual time between reports, and five minutes at the least. A run cut
        off sooner would lose the score of its best step."""
        out = self.out_dir(run)
        try:
            last = os.path.getmtime(os.path.join(out, "progress.jsonl"))
            starts = [json.loads(line)["t"] for line in open(os.path.join(out, "starts.jsonl"), encoding="utf-8") if line.strip()]
        except (OSError, ValueError, KeyError):
            starts = []
        began = float(starts[-1]) if starts else float(run.get("running_since") or 0)
        reports = len(jobs.read_progress(out, every=True))
        if not reports or not began or last <= began:
            return STOP_GRACE
        return max(STOP_GRACE, 2.0 * (last - began) / max(1, reports - int(run.get("reports_at_start") or 0)))

    def follow(self, view: View) -> None:
        self.tidy_seats(close=self.draining)
        for run in view.in_flight():
            if not run.get("job"):
                if run["performance"].get("status") == "designed" and run["id"] not in [p["id"] for p in self.pending]:
                    self.pending.append(run)   # recorded but never submitted: a controller that stopped in between
                continue
            told = self.backend.state(run)
            status = run["performance"].get("status")
            stopped = run.get("stopped_by")
            if told["state"] == "waiting":
                if stopped:   # stopped before it ever started: taken out of the queue
                    self.backend.cancel(run)
                    self.update(run["id"], charge=0.0, performance={
                        "status": "not_run", "reason": "stopped by %s while waiting in the queue" % stopped.get("who")})
                else:
                    self.rejudge(run, view)
                continue
            if told["state"] == "running":
                if status != "running":
                    self.update(run["id"], performance={"status": "running"}, running_since=time.time(),
                                reports_at_start=len(jobs.read_progress(self.out_dir(run), every=True)))
                self.screen(run, view)
                self.watch_limits(run)
                if stopped and time.time() - stopped["t"] > self.stop_grace(run):
                    self.backend.cancel(run)
                continue
            if told["state"] == "larger":
                compute = self.settings["compute"]
                if not stopped and jobs.larger_available(run, compute):
                    # Too large for the GPU it got: submitted again on the larger type, uncharged. Only once, since the
                    # larger type is then the run's own and the adapter is no longer told it may ask.
                    larger, was = compute["larger_gpu_type"], jobs.gpu_type_for(run, compute)
                    self.update(run["id"], gpu_type=larger, job=None, performance={"status": "designed"},
                                moved_to_larger_gpu={"from": was, "to": larger, "t": time.time()})
                    self.pending.append(dict(run, job=None, gpu_type=larger))
                else:
                    self.finish(run, {"state": "ended", "exit": jobs.LARGER_EXIT}, reason=None if stopped else
                                "the adapter said the design needs a larger GPU (exit %d) and none is left to move it to"
                                % jobs.LARGER_EXIT)
                continue
            if told["state"] == "machine" and not stopped:
                # The machine, not the model: a time limit, a preemption, a failed node, or the run pausing by
                # itself. It is run again, uncharged, and continues from its checkpoint. A start that got further
                # than every start before it is free, so a long run can be a chain of short jobs; starts that got
                # no further are bounded, so nothing loops.
                restarts, got_to = int(run.get("restarts") or 0), jobs.reached(self.out_dir(run))
                stalled = 0 if got_to > float(run.get("reached") or 0.0) else int(run.get("stalled") or 0) + 1
                if stalled <= int(self.settings["compute"]["infrastructure_retries"]):
                    kept = {"restarts": restarts + 1, "stalled": stalled, "reached": got_to}
                    self.update(run["id"], job=None, performance={"status": "designed"},
                                machine_endings=((run.get("machine_endings") or []) + [told.get("why")])[-20:], **kept)
                    self.pending.append(dict(run, job=None, **kept))
                else:
                    self.finish(run, {"state": "ended", "exit": None}, reason=(
                        "the machine ended this run %d times in a row without it getting past step %g: %s. If a job's time "
                        "limit is shorter than a training run, the evaluator has to continue from its checkpoint"
                        % (stalled, got_to, told.get("why"))))
                continue
            self.finish(run, told)

    def finish(self, run: Dict[str, Any], told: Dict[str, Any], result: Any = None, reason: Optional[str] = None) -> None:
        out = self.out_dir(run)
        result_path = os.path.join(out, "result.json")
        if result is None:
            result = read_json(result_path)
        data = result if isinstance(result, dict) else {}
        perf: Dict[str, Any] = {}
        diag = data.get("diagnostics") if isinstance(data.get("diagnostics"), dict) else {}
        score = data.get("score")
        ok = data.get("valid") is True and finite_number(score)
        since = run.get("running_since") or (run.get("job") or {}).get("started")
        figures = self.measures(result)
        # Outside a limit (seen on a progress line, in the result, or said by the adapter): rejected, not broken.
        # A limit on a figure the result does not carry cannot be kept: the design is not scored, and the run comes to
        # rest until the adapter reports the figure or the limit is taken away. (Progress lines may lack it.)
        absent = [m for m in (self.settings.get("limits") or {}) if m not in figures] if ok else []
        if absent and not run.get("rejecting"):
            self.unmeasured = sorted(set(self.unmeasured) | set(absent))
            run = dict(run, rejecting="the limit on %s cannot be checked without a finite numeric measurement" % ", ".join(absent))
        rejected = run.get("rejecting") or (self.over_limit(figures) if ok else None) or (
            str(result.get("rejected")) if isinstance(result, dict) and not result.get("valid") and result.get("rejected") else None)
        if rejected:
            perf.update(status="invalid", rejected=True, reason="rejected: %s" % rejected, valid=figures,
                        parameters=figures.get("parameters"))
        elif ok:
            cut = run.get("screened") or run.get("stopped_by")
            perf.update(status="stopped_early" if cut else "done", score=float(score),
                        valid={k: v for k, v in diag.items() if k != "hidden" and finite_number(v)},
                        test=diag.get("hidden") if isinstance(diag.get("hidden"), dict) else None,
                        parameters=figures.get("parameters"),
                        best_epoch=result.get("best_epoch", diag.get("best_epoch")),
                        epochs_run=result.get("epochs_run", diag.get("epochs_run")),
                        signature=(result["signature"] if isinstance(result.get("signature"), list)
                                   and all(map(finite_number, result["signature"])) else None),
                        inference_speed=result.get("inference_speed"), resource_used=result.get("resource_used"))
        elif told.get("exit") == jobs.CHECK_EXIT:
            # The error goes with the record, so that the writers see it and do not make the same mistake again.
            perf.update(status="invalid", reason="the quick check failed; the design was not trained",
                        log=jobs.tail(out), error=jobs.excerpt(out, os.path.join(self.run_dir, "work", run["id"])))
        else:
            stopped = run.get("stopped_by")
            error = diag.get("error") or data.get("error")
            if not isinstance(result, dict):
                fallback = ("unreadable or malformed result.json" if os.path.exists(result_path) or result is not None
                            else "no result.json") + " (exit %s)" % told.get("exit")
            elif data.get("valid") is not True:
                fallback = "result.json did not report valid=true"
            else:
                fallback = "result.json did not contain a finite numeric score"
            stopped_reason = "stopped by %s before it gave a result" % stopped.get("who") if stopped else None
            perf.update(status="failed", reason=str(reason or stopped_reason or error or fallback)[:2000],
                        log=jobs.tail(out))
            if stopped:
                perf["status"] = "not_run"   # the person's stop, not the design's failure
            else:   # a crash in training goes to the writers too: the traceback, else the adapter's own error message
                perf["error"] = jobs.excerpt(out, os.path.join(self.run_dir, "work", run["id"])) or (
                    str(error)[:1500] if error else "")
        ended = time.time()
        try:   # a job can start and end between two looks at the queue: its own records give the times
            with open(os.path.join(out, "starts.jsonl"), "r", encoding="utf-8") as handle:
                since = json.loads(handle.readline())["t"]
            ended = os.path.getmtime(os.path.join(out, "result.json"))
        except (OSError, ValueError, KeyError):
            pass
        if since:
            perf["training_minutes"] = round(max(0.0, ended - float(since)) / 60.0, 3)
        fields: Dict[str, Any] = {"performance": perf, "ended": time.time()}
        if since and not run.get("running_since"):
            # A fast job can finish between polls. Its backend or start log still knows when it began.
            fields["running_since"] = since
        if isinstance(result, dict) and isinstance(result.get("captured"), dict):
            fields["captured"] = result["captured"]   # what the job read from the objects it built, and its environment
        if run.get("screened"):
            fields["charge"] = float(run["screened"].get("share") or self.settings["evaluation"]["screen_fraction"])
        if perf["status"] == "not_run":
            fields["charge"] = 0.0
        self.update(run["id"], **fields)

    def screen(self, run: Dict[str, Any], view: View) -> None:
        """A run is compared, part way, with the runs before it at the same point, and one clearly in the lower
        part is stopped there and charged for what it ran. By default one point, for the first run of a new
        design; with `evaluation.ladder`, several points and every design (successive halving inside a job)."""
        if int(run.get("period", 0)) != view.period:
            return  # A late result from an old protocol cannot set this period's cutoff.
        steps, everyone = form.rungs(self.settings)
        ev = self.settings["evaluation"]
        if run.get("screened") or run.get("purpose", "search") not in (("search", "trial") if everyone else ("search",)) \
                or not (everyone or run["history"].get("mode") in ("new", "novel")):
            return
        pools = self.state["screen"]
        if any(not isinstance(v, dict) for v in pools.values()):   # a record from before there were several points
            pools = self.state["screen"] = {"%g" % float(ev["screen_fraction"]): dict(pools)}
        rows = None
        for rung in steps:
            at, keep = rung["at"], rung["keep"]
            seen = pools.setdefault("%g" % at, {})
            if not 0 < at < 1 or run["id"] in seen:
                continue
            target = at * float(run.get("allowance") or ev["allowance"])
            rows = jobs.read_progress(self.out_dir(run)) if rows is None else rows
            reached = [r for r in rows if r["step"] >= target]
            if not reached:
                return   # not there yet, so not at any later point either
            mine = view.sign * float(reached[0]["metric"])
            pool = sorted(seen.values())
            seen[run["id"]] = mine
            if keep >= 1 or not pool or len(pool) < int(ev["screen_min_pool"]):
                continue
            cutoff = pool[min(len(pool) - 1, int(len(pool) * (1 - keep)))]   # the score that the kept share of earlier runs reached
            if mine < cutoff - view.noise:
                jobs.tell(self.out_dir(run), "stop")
                self.update(run["id"], screened={"at": target, "share": at, "metric": reached[0]["metric"],
                                                 "cutoff": view.sign * cutoff})
                return

    # --- designing -------------------------------------------------------------------------------
    def capacity(self) -> int:
        compute = self.settings["compute"]
        cap = int(compute["gpus"] or 1)
        return min(cap, int(compute["max_running"])) if compute.get("max_running") else cap

    def spent(self, view: View) -> float:
        return view.spent(self.settings)

    def funded_slots(self, view: View, *, include_reserved: bool = False) -> int:
        """Whole evaluations left after reserving the final refits. Early stops can free a slot."""
        remaining = float(self.settings["budget"]["evaluations"] or 0) - self.spent(view)
        slots = max(0, math.floor(remaining + 1e-10))
        reserved = int(self.reserve())
        if include_reserved or not reserved or not slots:
            return slots
        # A retry replacing a paid failure already owns its slot. A budget cut
        # cannot turn that reservation into a final fit of a different design.
        replacing = len(view.replacing_runs(self.settings))
        if not replacing and slots <= reserved and len(view.scored()) < slots:
            return 1  # First obtain enough distinct designs to fit again.
        return min(slots, max(replacing, slots - reserved))

    def unscored_streak(self, view: View) -> int:
        """How many of the most recent designs in a row ended without a score because they broke. A design
        rejected for a limit did not break: it neither adds to the streak nor ends it."""
        streak = 0
        for run in sorted(view.ended(), key=lambda r: r.get("ended", 0), reverse=True):
            if run.get("purpose", "search") not in ("search", "trial") or run["performance"].get("rejected"):
                continue
            if run["performance"].get("status") not in ("failed", "invalid"):
                break
            streak += 1
        return streak

    # --- limits ----------------------------------------------------------------------------------
    @staticmethod
    def measures(result: Any) -> Dict[str, float]:
        """The figures of a result that a limit can name: its visible diagnostics, `parameters`, and
        `examples_per_s` from its inference speed."""
        if not isinstance(result, dict):
            return {}
        diag = result.get("diagnostics") if isinstance(result.get("diagnostics"), dict) else {}
        out = {k: v for k, v in diag.items() if k != "hidden" and finite_number(v)}
        if finite_number(result.get("parameters")):
            out["parameters"] = result["parameters"]
        speed = result.get("inference_speed")
        if isinstance(speed, dict) and finite_number(speed.get("examples_per_s")):
            out["examples_per_s"] = speed["examples_per_s"]
        return out

    def over_limit(self, figures: Dict[str, Any]) -> Optional[str]:
        for metric, bound in (self.settings.get("limits") or {}).items():
            value = figures.get(metric)
            if metric not in figures:
                continue
            if not finite_number(value):
                return "%s needs a finite numeric measurement" % metric
            if "max" in bound and value > bound["max"]:
                return "%s is %g, above the limit of %g" % (metric, value, bound["max"])
            if "min" in bound and value < bound["min"]:
                return "%s is %g, below the limit of %g" % (metric, value, bound["min"])
        return None

    def watch_limits(self, run: Dict[str, Any]) -> None:
        """A run whose progress lines already show it outside a limit is stopped there, not trained to the end."""
        if not self.settings.get("limits") or run.get("rejecting"):
            return
        rows = jobs.read_progress(self.out_dir(run), every=True)
        fault = self.over_limit(rows[-1]) if rows else None
        if fault:
            jobs.tell(self.out_dir(run), "stop")
            self.update(run["id"], rejecting=fault)

    # --- what the person orders --------------------------------------------------------------------
    def order(self, request: Dict[str, Any], who: Any, why: Any) -> None:
        """The person's order for the next slots: a mode, optionally a kind of crossover or local move, and
        optionally an instruction the writers of those slots must follow. Honoured exactly, ahead of the schedule."""
        mode, kind, count = request.get("mode"), request.get("move"), request.get("count", 1)
        allowed = {"cross": form.CROSS_KINDS, "local": form.LOCAL_MOVES}.get(mode, ())
        if mode not in form.MODES or (kind is not None and kind not in allowed) or not isinstance(count, int) or not 1 <= count <= 50:
            raise ValueError("an order needs a mode (%s), a kind that goes with it if any, and a count from 1 to 50" % ", ".join(form.MODES))
        entry = self.ledger({"kind": "force", "mode": mode, "move": kind, "count": count, "instruction": request.get("instruction"),
                             "by": who, "reason": why, "status": "applied"})
        self.state["forced"].insert(0, {"mode": mode, "kind": kind, "left": count, "decision": entry["id"], "by_person": True,
                                        "instruction": request.get("instruction")})
        write_json(os.path.join(self.run_dir, "controller.json"), self.state)

    def import_designs(self, request: Dict[str, Any], who: Any, why: Any) -> None:
        """Designs from an earlier run, fitted here as designs of this run. Their old scores are not carried over
        (the earlier run may have trained differently); they are kept as a note of where each came from."""
        source = os.path.abspath(str(request.get("source")))
        theirs = Store(source)
        runs = theirs.merged("runs")
        if not runs:
            raise ValueError("%s holds no runs" % source)
        there = form.given((read_json(os.path.join(source, "run.json")) or {}).get("brief") or {})
        # Pick winners by the source objective. Only a new fit can rank them in this search.
        direction = there.get("objective.direction") or self.settings["objective"]["direction"]
        old = View(runs, theirs.merged("models"), theirs.merged("recipes"), direction,
                   there.get("evaluation.noise") or 0.0, period=max(int(r.get("period", 0)) for r in runs.values()))
        wanted = request.get("candidates") or [c["id"] for c in old.scored()[:int(request.get("top") or 3)]]
        metric, data = there.get("objective.metric"), there.get("data.name")
        done, refused = [], []
        for cand in wanted:
            blocks = read_json(os.path.join(source, "candidates", str(cand), "blocks.json")) if cand in old.cands else None
            if not isinstance(blocks, dict):
                refused.append("%s: not a design of that run" % cand)
                continue
            view = self.view()
            score = old.display(old.cands[cand]["value"])
            origin = "%s/%s" % (os.path.basename(source), cand)
            previous = (study.score_there(score, metric, data) if score is not None
                        else "The selected source design has no full score in its latest period.")
            ask = {"mode": "new", "move": "imported", "parents": [], "purpose": "import", "why": "imported: %s" % origin,
                   "allowed": {n: b["kind"] for n, b in self.designer.table.items()},
                   "source": space.full(self.designer.table, {}),
                   "proposals": [{"name": origin, "family": old.cands[cand]["family"], "hypothesis": "Test this earlier design here.",
                                  "change_summary": "Imported from %s. %s" % (origin, previous),
                                  "blocks": blocks}]}
            run, fault = self.designer.commit(ask, view, self.settings)
            if run is None:
                refused.append("%s: %s" % (cand, fault))
                continue
            run["history"].update(mode=None, imported_from={"run": source, "candidate": cand, "score_there": score,
                                                              "metric_there": metric, "data_there": data})
            self.queue(run)
            done.append("%s as %s" % (cand, run["candidate"]))
        self.ledger({"kind": "import", "source": source, "imported": done, "refused": refused, "by": who, "reason": why,
                     "status": "applied" if done else "refused", "why": None if done else "; ".join(refused) or "nothing to import"})

    def import_study(self, request: Dict[str, Any], who: Any, why: Any) -> None:
        """Designs from a study file (the CAMEO format this loop also writes). A design whose code carries this
        project's marked blocks is fitted here, as a design of this run. Any other (another project, other data)
        cannot be run here: it is kept as an idea, and writers of new designs are shown it to adapt."""
        source = os.path.abspath(str(request.get("study")))
        loaded = study.load(source)
        origin, models = study.about(loaded), study.ranked(loaded)
        if not models:
            raise ValueError("%s holds no model with a finished run and its code" % source)
        asked = request.get("candidates")
        chosen = [m for m in models if m["model"] in asked] if asked else models[:int(request.get("top") or 3)]
        done, ideas, refused = [], [], [("%s: not a model of that study" % c) for c in (asked or []) if c not in [m["model"] for m in models]]
        label = origin["study"] or os.path.basename(source)
        for model in chosen:
            blocks = {} if request.get("as_ideas") else study.blocks_in([model["code"], model["script"]], self.designer.table)
            where = {"study": label, "file": source, "model": model["model"], "score_there": model["score"],
                     "metric_there": origin["metric"], "data_there": origin["data"]}
            run, fault = None, None
            if blocks:
                ask = {"mode": "new", "move": "imported", "parents": [], "purpose": "import", "why": "imported: %s of %s" % (model["model"], label),
                       "allowed": {n: b["kind"] for n, b in self.designer.table.items()},
                       "source": space.full(self.designer.table, {}),
                       "proposals": [{"name": "%s of %s" % (model["name"], label), "family": model["family"] or "imported",
                                      "hypothesis": "It did well in the study %s." % label,
                                      "change_summary": "imported from the study %s. %s" % (label, study.score_there(model["score"], origin["metric"], origin["data"])),
                                      "blocks": space.full(self.designer.table, blocks)}]}
                run, fault = self.designer.commit(ask, self.view(), self.settings)
            if run is not None:
                run["history"].update(mode=None, imported_from=where)
                self.queue(run)
                done.append("%s as %s" % (model["model"], run["candidate"]))
                continue
            held = self.store.read("ideas")
            if any(i["study"] == label and i["model"] == model["model"] for i in held):
                refused.append("%s: already held as an idea" % model["model"])
                continue
            idea = self.store.append("ideas", dict(where, id="I%d" % (len(held) + 1), name=model["name"], family=model["family"],
                                                   parameters=model["parameters"], code=model["code"][:IDEA_CODE],
                                                   findings=origin["findings"], by=who,
                                                   why_not_fitted=fault or "its code does not carry this project's marked blocks"))
            ideas.append("%s as %s" % (model["model"], idea["id"]))
        self.ledger({"kind": "import", "source": source, "imported": done, "ideas": ideas, "refused": refused, "by": who,
                     "reason": why, "status": "applied" if done or ideas else "refused",
                     "why": None if done or ideas else "; ".join(refused) or "nothing to import"})

    def passed(self, view: View) -> bool:
        threshold = self.settings["objective"].get("success_threshold")
        best = view.best()
        return threshold is not None and best is not None and best["value"] >= view.sign * float(threshold)

    def start(self, view: View) -> None:
        if time.time() - self.code_checked > 60:   # the frozen code is looked at again every minute
            self.code_changed = self.frozen_fault()
        if self.code_changed:
            return
        if self.blocked and self.submit_failures < 3 and time.time() >= self.retry_after:
            self.blocked = None   # try the submission again
        in_flight = view.in_flight()
        # A run that is recorded but not yet submitted holds no slot: it is what the free slots are for.
        started = [r for r in in_flight if r.get("job")]
        funded = self.funded_slots(view)
        free = self.capacity() - len(started) - len(self.designing)
        if self.draining or self.blocked or self.unmeasured or self.passed(view) or self.stop_now:
            return
        # Pending includes imports, refits and jobs saved by an interrupted controller.
        # They reserve slots before any new proposals and obey the same dispatch cap.
        submitted = []
        if self.pending:
            # Keep a replacement's paid slot with that retry. Final fits also
            # take priority over ordinary saved designs after a budget cut.
            replacing = view.replacing_runs(self.settings)
            self.pending.sort(key=lambda r: (r["id"] not in replacing, r.get("purpose") != "final"))
        while self.pending and free > 0 and not self.blocked and len(started) + len(submitted) < funded:
            run = self.pending.pop(0)
            self.submit(run)
            free -= 1
            submitted.append(run)
        if free <= 0 or self.pending or self.blocked:
            return
        committed = len(in_flight) + len(self.designing)
        # Keep the forecast window that justified an active meeting available for
        # its direction. A finished future still needs strategy_turn to apply it
        # before a writer can see the note, even with a single worker.
        if self.settings["strategist"]["mode"] == "act" \
                and any(kind == "strategist" for kind, _, _ in self.side):
            # A sole worker would pick up a queued writer as soon as the
            # meeting returns, before the controller can apply its direction.
            if int(self.settings["agents"]["max_concurrent_calls"]) == 1:
                return
            funded -= int(self.settings["strategist"]["horizon"])
        # On a busy cluster nothing more is written while `compute.max_waiting` jobs await their first start.
        # Only queued jobs for the usual GPU type count, including submissions
        # made earlier in this turn that the input view has not seen yet.
        waiting = 0
        if self.backend.name == "slurm":
            usual = jobs.gpu_type_for({}, self.settings["compute"])
            waiting = sum(1 for r in started if r["performance"].get("status") == "queued"
                          and jobs.gpu_type_for(r, self.settings["compute"]) == usual)
            waiting += sum(1 for r in submitted if jobs.gpu_type_for(r, self.settings["compute"]) == usual)
        new_period = any(r.get("purpose") == "reference" for r in in_flight) and not view.scored()
        strategy = strategies.make(self.settings)
        while free > 0 and committed < funded and waiting < int(self.settings["compute"]["max_waiting"]) and not new_period \
                and not self.agents.available() and self.refused < STALL and self.unscored_streak(view) < STALL:
            planned = [mode for _, mode, _ in self.designing]
            # What is being written now is not in the results yet: the strategy is told, so that two slots
            # opened together do not go to the same lineage and parent.
            settings = dict(self.settings, _designing=[making for _, _, making in self.designing])
            mode = schedule.next_mode(view, settings, planned)
            # Slots the strategist ordered come first, when their mode is possible now.
            forced = self.state["forced"]
            while forced and not schedule.available(view, settings).get(forced[0]["mode"]):
                gone = forced.pop(0)   # it cannot be done now: given up, on the record
                self.store.append("ledger", {"id": gone.get("decision"), "force_given_up":
                                             "%d slot(s) of mode %s could not be filled" % (gone["left"], gone["mode"])})
            if forced and forced[0]["mode"] not in ("new", "novel") and not forced[0].get("by_person"):
                # Ordered slots do not starve exploration: they wait while new designs are below their floor.
                recent = [r["history"].get("mode") for r in view.search_runs()][-19:] + planned
                fresh = sum(1 for m in recent if m in ("new", "novel"))
                if len(recent) >= 9 and fresh / float(len(recent) + 1) < float(settings["strategist"]["min_new_share"]):
                    forced = []
            if forced:
                mode = forced[0]["mode"]
                settings = dict(settings, _forced=True)   # an ordered slot is not turned into a trial run
            if mode in ("new", "novel") and any(m in ("new", "novel") for m in planned) and self.one_new_at_a_time(view):
                break      # the one being written is recorded first, so that this one is shown it and differs from it
            options = None
            if settings["harness"]["coordinator"] == "agent" and not forced \
                    and not strategist.reserve_reached(self.agents, settings):
                can = schedule.available(view, settings)
                want = schedule.shares(view, settings)
                modes = [m for m in form.MODES if can[m] and want[m] > 0] or [mode]
                options = [strategy.choose(view, m, settings, self.rng) for m in modes]
                for option, m in zip(options, modes):
                    option["share_owed"] = round(want.get(m, 0.0), 3)
                request = options[modes.index(mode)] if mode in modes else options[0]
            else:
                request = strategy.choose(view, mode, settings, self.rng)
            if forced:
                request["forced_by"], request["force_kind"] = forced[0].get("decision"), forced[0].get("kind")
                request["instruction"] = forced[0].get("instruction")
                forced[0]["left"] -= 1
                if forced[0]["left"] <= 0:
                    forced.pop(0)
            future = self.pool.submit(self.write, request, options, view, settings)
            self.designing.append((future, request["mode"], {k: request.get(k) for k in (
                "mode", "lineage", "parents", "island", "purpose", "migrant")}))
            free -= 1
            committed += 1

    def one_new_at_a_time(self, view: View) -> bool:
        """Whether designs from new families are written one after another. Writers at work at the same moment
        cannot see each other's designs, and tend to arrive at the same one. Writing them in turn costs the
        time of a writer call per design, which is nothing next to a training run of hours and too much next to
        an evaluation of seconds: so it holds until the search has seen that a training run takes less than ten
        writer calls."""
        took = sorted(float(r["ended"]) - float(r["running_since"]) for r in view.runs.values()
                      if r["performance"].get("status") in SCORED and r.get("ended") and r.get("running_since"))
        wrote = sorted(self.state.get("write_seconds") or [])
        if not took or not wrote:
            return True
        return took[len(took) // 2] >= 10.0 * wrote[len(wrote) // 2]

    def write(self, request: Dict[str, Any], options: Any, view: View, settings: Dict[str, Any]) -> Dict[str, Any]:
        """In a worker: the coordinator's choice when there is one, then the design."""
        request["_began"] = time.time()
        if options and len(options) > 1:
            shadow = options.index(request)
            try:
                reply = self.agents.call("coordinator", {
                    "objective": settings["objective"], "budget_used": round(schedule.fraction_used(view, settings), 3),
                    "options": [{"index": i, "mode": o["mode"], "parents": o.get("parents"), "why": o.get("why"),
                                 "share_owed": o.get("share_owed")} for i, o in enumerate(options)],
                    "code_would_choose": shadow, "returns_so_far": schedule.credit(
                        view, float(settings["schedule"]["founder_credit"])),
                    "leaderboard": [self.designer.summary(view, c["id"]) for c in view.scored()[:8]]}, about="next slot")
                choice = reply.get("choice")
                if isinstance(choice, int) and 0 <= choice < len(options):
                    request = options[choice]
                    request["coordinator"] = {"call": reply.get("_call"), "chose": choice, "code_would_choose": shadow}
            except AgentError:
                pass   # the schedule's choice stands
        return self.designer.propose(self.designer.prepare(request, view, settings))

    def collect(self, view: View) -> View:
        still = []
        for future, mode, making in self.designing:
            if not future.done():
                still.append((future, mode, making))
                continue
            try:
                request = future.result()
            except Exception as exc:   # a fault in the loop's own code: recorded, never silent
                request = {"mode": mode, "move": None, "refuse": "the designer raised %s: %s" % (type(exc).__name__, exc)}
            if request.get("_began"):      # how long a design takes to write, for `one_new_at_a_time`
                self.state["write_seconds"] = (self.state.get("write_seconds") or [])[-19:] + [round(time.time() - request["_began"], 2)]
            try:
                run, why = self.designer.commit(request, view, self.settings)
            except Exception as exc:   # a reply of an unexpected shape must not end the run
                run, why = None, "the design could not be recorded (%s: %s)" % (type(exc).__name__, exc)
            if run is None:
                if request.get("agents_unavailable"):
                    self.agent_block = why
                else:
                    self.refused += 1
                    history = {"lineage": None, "mode": request.get("mode"), "move": request.get("move"),
                               "call": request.get("call")}
                    if request.get("_proposal_feedback"):
                        history["proposal_feedback"] = request["_proposal_feedback"]
                    self.store.append("runs", {
                        "id": "R%d" % (len(view.runs) + 1), "candidate": None, "purpose": "not_run", "charge": 0.0,
                        "period": view.period, "seed": None, "history": history,
                        "performance": {"status": "not_run", "reason": why[:600]}})
            else:
                self.refused = 0
                if request.get("coordinator"):
                    run["history"]["coordinator"] = request["coordinator"]
                self.store.append("runs", run)
                # All submissions go through start(), including after a budget change or stop.
                self.pending.append(run)
            view = self.view()
        self.designing = still
        return view

    # --- housekeeping ----------------------------------------------------------------------------
    @staticmethod
    def _analysis_succeeded(future: concurrent.futures.Future) -> bool:
        try:
            return bool(future.result(timeout=0))
        except Exception:
            return False

    def _retry_analysis(self, since: int) -> None:
        # Retry a failed or cancelled batch only after a fresh result arrives.
        self.state["analysis_failed_at"] = int(self.state["analysed"])
        self.state["analysed"] = min(int(self.state["analysed"]), since)

    def _finish_analysis(self, future: concurrent.futures.Future, since: int, timeout: Optional[float] = None) -> None:
        """Keep a failed batch available, even when the worker outlives the controller."""
        if timeout is not None and not future.done():
            _, pending = concurrent.futures.wait([future], timeout=timeout)
            if pending and not future.cancel() and not future.done():
                # Only the controller writes its cursor. A late worker records a receipt
                # so a restart can distinguish a failed call from already written lessons.
                token = str(time.time_ns())
                agent = self.settings["agents"]
                deadline = time.time() + float(agent["call_timeout_seconds"]) * (1 + int(agent["max_retries"])) + 60
                self.state["pending_analysis"] = {"id": token, "since": since, "deadline": deadline}
                future.add_done_callback(lambda done: self.store.append(
                    "analysis_receipts", {"id": token, "success": self._analysis_succeeded(done)}))
                return
        if not self._analysis_succeeded(future):
            self._retry_analysis(since)

    def _resume_analysis(self) -> None:
        pending = self.state.get("pending_analysis")
        if pending:
            receipt = self.store.merged("analysis_receipts").get(pending["id"])
            if not receipt and time.time() < pending["deadline"]:
                return  # A previous worker may still write its lessons. Other roles continue.
            del self.state["pending_analysis"]
            if not receipt or not receipt.get("success"):
                self._retry_analysis(pending["since"])

    def housekeeping(self, view: View) -> None:
        # Test each future once. A second done() check during filtering can
        # discard a reply that completed between those two observations.
        pending_side = []
        for kind, future, since in self.side:
            if kind == "strategist" or not future.done():
                pending_side.append((kind, future, since))
            elif kind == "analyst":
                self._finish_analysis(future, since)
        # A finished meeting of the strategist stays until its decisions are taken up, further down.
        self.side = pending_side
        scored = [r for r in view.runs.values() if r["performance"].get("status") in SCORED]
        designs = [r for r in scored if r.get("purpose", "search") in ("search", "trial", "baseline")]
        pending_before = len(self.pending)
        slots = max(0, self.funded_slots(view) - len(view.in_flight()) - len(self.designing))
        if self.draining or self.stop_now or self.passed(view):
            slots = 0
        # A change of the run's length begins a new period: the leaders are fitted again, or continued.
        period = int(self.settings["_period"])
        if period > int(self.state["period"]):
            old = View.load(self.store, dict(self.settings, _period=int(self.state["period"])))
            ev = self.settings["evaluation"]
            how = ev["on_length_change"]
            can_continue = not ev["schedule_depends_on_length"] and ev["keep_checkpoints"]
            leaders, seen = [], set()
            for cand in old.scored():
                if cand["lineage"] not in seen:
                    seen.add(cand["lineage"])
                    leaders.append(cand["id"])
            leaders = leaders[:min(slots, int(ev["leaders_refit"]))]
            for cand in leaders:
                # The reference is fitted with the seed in force now, and continues the candidate's latest checkpoint.
                latest = [old.runs[r] for r in old.cands[cand]["runs"] if old.full_value(old.runs[r]) is not None][-1]
                run = self.designer.again(view, cand, "reference", int(ev["seed"]), self.settings, period=period)
                if how == "continue" or (how == "auto" and can_continue):
                    run["continue_from"] = self.checkpoint_dir(latest)
                self.queue(run)
            self.ledger({"kind": "period", "period": period, "leaders": leaders,
                         "how": "continued from checkpoints" if (how == "continue" or (how == "auto" and can_continue))
                         else "fitted again"})
            self.state["screen"] = {}
            self.state["period"] = period
            slots -= len(leaders)
            write_json(os.path.join(self.run_dir, "controller.json"), self.state)   # so a restart does not queue them twice
        self.repeats(view, designs, slots)
        # Account for newly reserved evaluations before asking for another forecast.
        if len(self.pending) > pending_before:
            view = self.view()
        room = slots > 0 and self.funded_slots(view) > len(view.in_flight()) + len(self.designing)
        self.strategy_turn(view, room)
        level = self.settings["harness"]["level"]
        every = int(self.settings["harness"]["analyst_every"] or 0)
        # A cached parent remains on the leaderboard, but is not a new result for the analyst.
        self._resume_analysis()
        since = int(self.state["analysed"])
        seen = audit.analysis_results(view)
        failed_at = int(self.state.get("analysis_failed_at", 0))
        if not self.draining and not self.stop_now and level != "minimal" and every > 0 \
                and not self.state.get("pending_analysis") and sum(not cached_score(r) for r in seen[since:]) >= every \
                and (failed_at <= since or any(not cached_score(r) for r in seen[failed_at:])) \
                and not any(item[0] == "analyst" for item in self.side) and not self.agents.available() \
                and not strategist.reserve_reached(self.agents, self.settings):
            self.state["analysed"] = len(seen)
            self.side.append(("analyst", self.pool.submit(audit.analyse, self.store, self.agents, self.designer, view,
                                                          self.settings, since), since))
        # A review falls due when the evaluations spent pass its share of the budget. What is remembered is the
        # number spent at the last one, not the share: when the budget is raised, the shares that now lie ahead
        # are reviewed again.
        spent, total = self.spent(view), float(self.settings["budget"]["evaluations"] or 0)
        if "review_at" not in self.state:      # a run from before this was kept: nothing behind it is reviewed twice
            self.state["review_at"] = spent if self.state["reviewed"] else 0.0
        due = [p for p in form.review_points(self.settings)
               if p < 1.0 and total > 0 and float(self.state["review_at"]) < p * total <= spent]
        if due:
            self.state["review_at"] = spent
            self.state["reviewed"].append(max(due))
            self.review(view, "at %d%% of the budget" % round(100 * max(due)))
        asked = self.state.pop("review_now", None)
        if asked:
            self.review(view, "asked for by the person", asked if isinstance(asked, list) else None, asked=True)

    # --- fits of a design that already has one ---------------------------------------------------
    # By default a design is fitted once. Everything here is something the person chose, and every fit it
    # queues is charged to the budget like any other run.
    def reserve(self) -> float:
        """Evaluations held back for the re-fits at the end (`evaluation.final_refits`), until those are queued."""
        if self.state.get("final_queued"):
            return 0.0
        return float(int(self.settings["evaluation"].get("final_refits") or 0))

    def final_refits(self, view: View) -> bool:
        """When the search's own share of the budget is spent: queue one more fit, on a new seed, of each of the
        best designs. True if any were queued now."""
        count = int(self.settings["evaluation"].get("final_refits") or 0)
        if count <= 0 or self.state.get("final_queued"):
            return False
        # The person may have reduced the budget while earlier jobs were running.
        best = view.scored()[:min(count, self.funded_slots(view, include_reserved=True))]
        if not best:
            return False
        self.state["final_queued"] = True
        write_json(os.path.join(self.run_dir, "controller.json"), self.state)   # so a restart does not queue them twice
        seed = int(self.settings["evaluation"]["seed"])
        for cand in best:
            self.queue(self.designer.again(view, cand["id"], "final", seed + len(cand["runs"]), self.settings))
        self.ledger({"kind": "repeat", "what": "final", "designs": [c["id"] for c in best], "status": "applied",
                     "why": "evaluation.final_refits: the best designs are fitted again before the search ends"})
        return bool(best)

    def repeats(self, view: View, designs: List[Dict[str, Any]], slots: int) -> None:
        ev = self.settings["evaluation"]
        seed = int(ev["seed"])
        # The leader is partly the luckiest fit. Fitted again on a new seed, its score becomes the mean of its fits.
        every = int(ev["recheck_every"] or 0)
        if every > 0 and len(designs) // every > int(self.state["rechecked"]) and view.best() and slots > 0:
            self.state["rechecked"] = len(designs) // every
            leader = view.best()
            self.queue(self.designer.again(view, leader["id"], "recheck", seed + len(leader["runs"]), self.settings))
            slots -= 1
        # The noise, measured: the baseline is fitted `noise_fits` times in all, and the spread of its scores
        # replaces the value the person gave. Until then the search goes on with that value.
        fits = int(ev.get("noise_fits") or 0)
        base = next((r for r in view.runs.values() if r.get("purpose") == "baseline"), None)
        if fits >= 2 and not self.state["noise_measured"] and base is not None and float(base.get("charge", 1.0)) > 0:
            cand = view.cands[base.get("candidate") or base["id"]]
            queued = int(self.state["noise_queued"])
            until = min(fits - 1, queued + slots)
            for k in range(queued, until):
                self.queue(self.designer.again(view, cand["id"], "noise", seed + 1 + k, self.settings))
                slots -= 1
            if queued < until:
                self.state["noise_queued"] = until
                write_json(os.path.join(self.run_dir, "controller.json"), self.state)
            done = [view.runs[r] for r in cand["runs"] if view.runs[r]["performance"].get("status") in ENDED]
            if len(cand["runs"]) >= fits and len(done) == len(cand["runs"]):
                self.state["noise_measured"] = True
                write_json(os.path.join(self.run_dir, "controller.json"), self.state)
                scores = [view.display(v) for v in cand["values"]]
                spread = _spread(cand["values"])
                if spread:
                    self.ledger({"kind": "set", "key": "evaluation.noise", "value": spread, "old": ev["noise"], "by": "evoloop",
                                 "status": "applied", "why": None,
                                 "reason": "measured: the spread of %d fits of the baseline (%s)" % (
                                     len(scores), ", ".join("%.4g" % s for s in scores))})
                    self.refresh()
                else:
                    self.ledger({"kind": "repeat", "what": "noise", "scores": scores, "status": "refused",
                                 "why": "the fits of the baseline gave fewer than two scores, or the same score each time: "
                                        "the noise stays at the value given. If the scores are identical, check that the "
                                        "evaluator uses EVO_SEED"})
        # A lineage about to be dropped: its best design is fitted once more, and the lineage is judged again.
        if ev.get("retire_recheck") and slots > 0 and self.settings["strategy"]["mechanism"] == "lineage":
            from .strategies.lineage import state as lineage_state
            for lin in lineage_state(view, self.settings).values():
                due = lin.get("control_due")
                if due:
                    self.queue(self.designer.again(view, due, "control", seed + len(view.cands[due]["runs"]), self.settings))
                    break      # one a turn: the next view shows this one in flight

    # --- the strategist and the spend governor ---------------------------------------------------
    def strategy_turn(self, view: View, room: bool) -> None:
        s = self.settings["strategist"]
        # Decisions of a meeting that has ended are checked and applied here, on the controller's own thread.
        pending_side = []
        for kind, future, since in self.side:
            if kind != "strategist" or not future.done():
                pending_side.append((kind, future, since))
            else:
                try:
                    decisions = future.result()
                except Exception as exc:   # a fault in a meeting is on the record, never silent
                    decisions = []
                    self.ledger({"kind": "decision", "by": strategist.BY, "action": None, "status": "refused",
                                 "why": "the meeting failed: %s: %s" % (type(exc).__name__, exc)})
                self.take_decisions(decisions)
                view = self.view()
        self.side = pending_side
        scored = strategist.designs_ever(view)
        theirs = [o for o in self.state["forced"] if not o.get("by_person")]
        if s["mode"] == "off" and theirs:
            # Switched off: the slots the strategist had ordered are given up, and the record says so. Slots the
            # person ordered stand.
            for order in theirs:
                self.store.append("ledger", {"id": order.get("decision"), "force_given_up": "the strategist was switched off"})
            self.state["forced"] = [o for o in self.state["forced"] if o.get("by_person")]
        for entry in self.store.merged_list("ledger"):
            if entry.get("kind") != "decision":
                continue
            # Earlier decisions are scored once enough designs have followed them.
            if entry.get("status") in ("applied", "approved") and not entry.get("outcome") and entry.get("action"):
                outcome = strategist.score(view, entry, int(s["horizon"]))
                if outcome:
                    self.store.append("ledger", {"id": entry["id"], "outcome": outcome})
            # A decision that waited two horizons without an answer lapses: it was made for a search that has moved on.
            if entry.get("status") == "proposed" and scored - int(entry.get("at_designs") or 0) >= 2 * int(s["horizon"]):
                self.store.append("ledger", {"id": entry["id"], "status": "expired",
                                             "why": "no answer in %d designs" % (2 * int(s["horizon"]))})
        # The spend governor: when the run is heading past the cap, one step cheaper, at most every ten designs.
        if scored - int(self.state["governed_at"]) >= 10:
            step = strategist.govern(self.agents, view, self.settings, self.store)
            if step:
                self.state["governed_at"] = scored
                self.ledger({"kind": "set", "key": step["key"], "value": step["value"], "old": form.get(self.settings, step["key"]),
                             "by": strategist.GOVERNOR, "reason": step["reason"], "status": "applied"})
                self.refresh()
        if s["mode"] == "off" or not room or self.draining or self.stop_now or any(item[0] == "strategist" for item in self.side) \
                or self.agents.available() or strategist.reserve_reached(self.agents, self.settings):
            return
        since = scored - int(self.state["met_at"])
        stuck = strategist.since_gain(view)
        why = None
        if since >= int(s["every"]):
            why = "%d designs since the last meeting" % since
        elif stuck >= int(s["plateau"]) and since >= max(3, int(s["plateau"]) // 2):
            why = "no rise in the best score for %d designs" % stuck
        # Outstanding writers and submitted jobs cannot be steered retroactively.
        # Require a full window of unreserved evaluations at meeting dispatch.
        if s["mode"] == "act" or self.settings["agents"]["backend"] in form.CLI_BACKENDS:
            unreserved = self.funded_slots(view) - len(view.in_flight()) - len(self.designing)
            if unreserved < int(s["horizon"]):
                return
        if why and scored >= 3:
            before = int(self.state["met_at"])
            self.state["met_at"] = scored
            self.side.append(("strategist", self.pool.submit(strategist.meet, self.store, self.agents, view,
                                                             dict(self.settings), why), before))

    def take_decisions(self, decisions: List[Dict[str, Any]]) -> None:
        """The decisions of one meeting, each refused, applied, or held for the person. Always on the record."""
        seen: List[Any] = []
        for decision in decisions:
            action = decision.get("action")
            try:
                if self.settings["strategist"]["mode"] == "off":
                    self.record(decision, {}, status="refused", why="the strategist was switched off while it met")
                elif action in seen and action != "direction":
                    self.record(decision, {}, status="refused", why="one decision of a kind per meeting")
                else:
                    self.decide(decision)
            except Exception as exc:   # a decision of an unexpected shape is refused; it never ends the run
                self.record(decision, {}, status="refused", why="it could not be read (%s: %s)" % (type(exc).__name__, exc))
            seen.append(action)

    def anchor(self) -> Dict[str, Any]:
        """The settings without what the strategist changed by itself: where the person last left them."""
        entries = [e for e in self.store.merged_list("ledger")
                   if not (e.get("kind") == "set" and e.get("by") == strategist.BY and not e.get("approved"))]
        return form.resolve(self.brief, entries, self.folder)[0]

    def record(self, decision: Dict[str, Any], effects: Dict[str, Any], **fields: Any) -> Dict[str, Any]:
        view = self.view()
        best = view.best()
        args = decision.get("args") if isinstance(decision.get("args"), dict) else {}
        expects = decision.get("expects") if isinstance(decision.get("expects"), dict) else None
        entry = dict({
            "kind": "decision", "by": strategist.BY, "action": decision.get("action") if isinstance(decision.get("action"), str)
            else repr(decision.get("action"))[:60], "args": json.loads(json.dumps(args, default=str)),
            "reason": str(decision.get("reason") or "")[:600], "expects": expects, "call": decision.get("call"),
            "best_before": view.display(best["value"]) if best else None, "effects": effects, "period": view.period,
            "at_designs": strategist.designs_ever(view), "chat": decision.get("chat")}, **fields)
        # Chat actions have no meeting snapshot. Only meet() supplies this reference.
        if expects and not decision.get("chat") and decision.get("forecast_reference"):
            entry["forecast_reference"] = decision["forecast_reference"]
            if entry.get("status") == "applied":  # A late reply can arrive even after the final evaluation.
                outcome = strategist.score(view, entry, int(self.settings["strategist"]["horizon"]))
                if outcome:
                    entry["outcome"] = outcome
        return self.ledger(entry)

    def decide(self, decision: Dict[str, Any]) -> None:
        view = self.view()
        settings = dict(self.settings, _forced_queued=sum(int(o.get("left") or 0) for o in self.state["forced"]))
        fault, effects, wait = strategist.work_out(decision, view, settings, self.store.merged_list("ledger"), self.anchor())
        if fault:
            self.record(decision, effects, status="refused", why=fault)
        elif wait:
            self.record(decision, effects, status="proposed", why=wait)
        else:
            entry = self.record(decision, effects, status="applied")
            self.enact(entry["id"], effects)

    def enact(self, decision_id: str, effects: Dict[str, Any], approved: bool = False) -> None:
        for key, value in (effects.get("sets") or {}).items():
            self.ledger({"kind": "set", "key": key, "value": value, "old": form.get(self.settings, key), "by": strategist.BY,
                         "decision": decision_id, "status": "applied", "approved": approved})
            self.refresh()
        if effects.get("force"):
            self.state["forced"].append(dict(effects["force"], decision=decision_id))
            write_json(os.path.join(self.run_dir, "controller.json"), self.state)   # an order is not lost to a crash
        if effects.get("lineage"):
            self.ledger(dict(effects["lineage"], kind="lineage", by=strategist.BY, decision=decision_id, status="applied"))
        if effects.get("note"):
            standing = [e for e in self.store.merged_list("ledger") if e.get("kind") == "note" and e.get("by") == strategist.BY
                        and e.get("status") == "active"]
            for old in standing[:max(0, len(standing) - 2)]:   # at most three of its notes stand at once
                self.store.append("ledger", {"id": old["id"], "status": "withdrawn", "withdrawn_by": strategist.BY})
            self.ledger({"kind": "note", "text": effects["note"], "roles": ["writer"], "by": strategist.BY,
                         "decision": decision_id, "status": "active"})
        if effects.get("question"):
            self.store.append("questions", dict(effects["question"], id="Q%d" % (len(self.store.read("questions")) + 1),
                                                status="open", **{"from": strategist.BY}))
        self.refresh()

    def answer(self, decision_id: str, yes: bool, who: Any, why: Any) -> None:
        """The person's yes or no to a decision that was held for them. A yes is checked against the run as it
        is now, not as it was when the decision was made: the search may have moved on."""
        kind = "approve" if yes else "decline"
        held = [e for e in self.store.merged_list("ledger") if e.get("id") == decision_id and e.get("kind") == "decision"]
        if not held or held[0].get("status") != "proposed":
            state = held[0].get("status") if held else None
            self.ledger({"kind": kind, "target": decision_id, "by": who, "status": "refused",
                         "why": "that decision is %s, not waiting" % state if state else "no decision has that id"})
            return
        if not yes:
            self.store.append("ledger", {"id": decision_id, "status": "declined", "answered_by": who, "answer_reason": why})
            self.ledger({"kind": kind, "target": decision_id, "by": who, "reason": why, "status": "applied"})
            return
        view = self.view()
        settings = dict(self.settings, _forced_queued=sum(int(o.get("left") or 0) for o in self.state["forced"]))
        fault, effects, _ = strategist.work_out({"action": held[0].get("action"), "args": held[0].get("args")}, view, settings,
                                                self.store.merged_list("ledger"), self.anchor(), approving=True)
        if fault:
            self.store.append("ledger", {"id": decision_id, "status": "refused", "answered_by": who,
                                         "why": "approved by %s, but it can no longer be done: %s" % (who, fault)})
            self.ledger({"kind": kind, "target": decision_id, "by": who, "reason": why, "status": "refused", "why": fault})
            return
        best = view.best()
        # Recheck the action against today's leader. Approval cannot change what the agent predicted.
        update = {"id": decision_id, "status": "approved", "answered_by": who, "answer_reason": why,
                  "t": time.time(), "best_before": view.display(best["value"]) if best else None,
                  "at_evaluations": evaluation_count(view.runs.values()),
                  "period": view.period, "at_designs": strategist.designs_ever(view), "effects": effects}
        if held[0].get("forecast_reference"):
            outcome = strategist.score(view, held[0], int(self.settings["strategist"]["horizon"]))
            if outcome:
                update["outcome"] = outcome
        self.store.append("ledger", update)
        self.enact(decision_id, effects, approved=True)
        self.ledger({"kind": kind, "target": decision_id, "by": who, "reason": why, "status": "applied"})

    def set_lineage(self, lineage: str, to: str, who: Any, why: Any) -> None:
        """The person retires a lineage or brings one back: the same entry the strategist writes, in their name."""
        if lineage not in self.view().lineages() or to not in ("retired", "revived"):
            self.ledger({"kind": "lineage", "lineage": lineage, "to": to, "by": who, "reason": why, "status": "refused",
                         "why": "no lineage has that id" if to in ("retired", "revived") else "must be retired or revived"})
            return
        self.ledger({"kind": "lineage", "lineage": lineage, "to": to, "by": who, "reason": why, "status": "applied"})

    def review(self, view: View, why: str, roles: Any = None, asked: bool = False) -> None:
        """A review of the agents. Past the reserve of the spend cap only one the person asked for is made."""
        if self.draining or self.stop_now or self.agents.available() or (strategist.reserve_reached(self.agents, self.settings) and not asked):
            return
        self.side.append(("review", self.pool.submit(audit.review, self.store, self.agents, view, self.settings, why, roles), 0))

    # --- the loop --------------------------------------------------------------------------------
    def finished(self, view: View) -> Optional[str]:
        started = [r for r in view.in_flight() if r.get("job")]
        budget = float(self.settings["budget"]["evaluations"] or 0)
        funded = self.funded_slots(view)
        # A saved but unstarted job may be resumed if the budget is extended.
        waiting = (self.pending and not (self.draining or self.blocked or self.unmeasured or self.code_changed
                                        or not funded or self.passed(view)))
        idle = not started and not self.designing and not waiting
        if self.stop_now:
            return "interrupted"
        hours = self.settings["budget"].get("wall_clock_hours")
        if hours and time.time() - self.started > float(hours) * 3600:
            self.draining = True
        if not idle:
            return None
        if self.draining:
            return "stopped by the person" if any(e.get("kind") == "stop" and e.get("drain") for e in self.store.read("ledger")) \
                else "the wall-clock limit was reached"
        if self.code_changed:
            return "paused: %s" % self.code_changed
        self.unmeasured = [m for m in self.unmeasured if m in (self.settings.get("limits") or {})]
        if self.unmeasured:
            return ("paused: limits name %s, which need finite measurements. Have the adapter report them (in result.json: "
                    "under diagnostics, or as parameters or inference_speed.examples_per_s), or remove the limit with "
                    "`evoloop set ... limits=...`; then continue the run" % ", ".join(self.unmeasured))
        if self.passed(view):
            return "the success threshold was passed"
        if not funded:
            if self.final_refits(view):
                return None  # Their reserved slots become available to the final fits.
            remaining = budget - self.spent(view)
            if remaining > 1e-10:
                return "the budget has %g evaluation units left, too little to start another full evaluation" % remaining
            return "the budget of %g evaluations is spent" % budget
        if self.blocked and self.submit_failures < 3:
            return None   # a submission is tried again after a pause
        if self.blocked or self.agents.available():
            return "paused: %s" % (self.blocked or self.agents.available() or self.agent_block)
        if self.refused >= STALL:
            return "stalled: %d designs in a row could not be run" % self.refused
        if self.unscored_streak(view) >= STALL:
            return "stalled: the last %d designs all failed or failed the quick check" % self.unscored_streak(view)
        return None

    def note_turn(self, seconds: float, took: Dict[str, float]) -> None:
        """How long the turn took goes into the status. A turn is one thread: while it lasts no job is started and no
        result collected, and from outside the run looks healthy. So a long one is said, with the step it went on."""
        self.state["turn_seconds"] = round(seconds, 1)
        if seconds < SLOW_TURN:
            return
        slowest = max(took, key=lambda step: took[step])
        self.state["slow_turns"] = (self.state.get("slow_turns") or [])[-4:] + [{
            "t": time.time(), "seconds": round(seconds, 1), "slowest": slowest,
            "steps": {step: round(spent, 1) for step, spent in took.items() if spent >= 1.0}}]
        sys.stderr.write("evoloop: one controller turn took %d s, %d s of it in '%s'. Nothing is started or collected "
                         "during a turn.\n" % (seconds, took[slowest], slowest))
        sys.stderr.flush()

    def turn(self) -> Optional[str]:
        began, took = time.time(), {}     # seconds by step, for note_turn

        def timed(step: str, work: Any, *args: Any) -> Any:
            at = time.time()
            try:
                return work(*args)
            finally:
                took[step] = took.get(step, 0.0) + time.time() - at
        timed("requests", self.read_inbox)
        timed("requests", self.refresh)
        approaches.sync(self.store, self.settings)
        self.note_skill()
        hours = self.settings["budget"].get("wall_clock_hours")
        if hours and time.time() - self.started >= float(hours) * 3600:
            self.draining = True
        view = timed("reading the records", self.view)
        timed("checking jobs", self.follow, view)
        view = timed("collecting results", self.collect, timed("reading the records", self.view))
        timed("agents due", self.housekeeping, view)
        # Housekeeping can reserve refits or references in this very turn.
        if self.pending:
            view = timed("reading the records", self.view)
        timed("starting designs", self.start, view)
        view = timed("reading the records", self.view)
        self.note_turn(time.time() - began, took)
        write_json(os.path.join(self.run_dir, "controller.json"), self.state)
        report.status(self, view)
        return self.finished(view)

    def run(self, max_seconds: Optional[float] = None) -> str:
        if jobs.in_block(self.settings["compute"]) and not os.environ.get("SLURM_JOB_ID"):
            raise RuntimeError(
                "this search holds one block of GPUs (compute.allocation: block), so it runs inside a Slurm job: write the "
                "job script with `evoloop controller %s --name %s` and submit it with sbatch" % (self.folder, self.name))
        self.begin()
        self.blocked, self.agent_block, self.submit_failures, self.refused = None, None, 0, 0
        self.unmeasured = []
        self.read_inbox()      # a rehash asked for while the run was stopped is taken before the code is checked
        self.refresh()
        self.code_changed = self.frozen_fault()
        if self.info.get("status") in ("stopped", "ended"):
            # Reports and chat read run.json independently of the live status.
            self.info.update(status="running")
            self.info.pop("ended", None)
            self.info.pop("reason", None)
            write_json(os.path.join(self.run_dir, "run.json"), self.info)
        previous = {}
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                previous[sig] = signal.signal(sig, lambda *_: setattr(self, "stop_now", True))
            except ValueError:
                pass   # not in the main thread (a test)
        reason = None
        try:
            while reason is None:
                reason = self.turn()
                if reason is None:
                    if max_seconds is not None and time.time() - self.started > max_seconds:
                        reason = "interrupted"
                        break
                    time.sleep(self.poll_seconds)
        finally:
            timeout = 5 if reason == "interrupted" else 600
            for kind, future, before in self.side:
                if kind == "analyst":
                    self._finish_analysis(future, before, timeout)
                    continue
                try:
                    result = future.result(timeout=timeout)
                    if kind == "strategist":   # a meeting that was paid for is not thrown away at a stop
                        self.take_decisions(result)
                except Exception:
                    if kind == "strategist":   # it did not finish: it is held again when the run goes on
                        self.state["met_at"] = before
            self.backend.shutdown()
            self.pool.shutdown(wait=False)
            for sig, handler in previous.items():
                signal.signal(sig, handler)
        self.end(reason)
        return reason

    def end(self, reason: str) -> None:
        if not reason.startswith("interrupted"):      # an interrupted controller comes back to its jobs
            self.tidy_seats(close=True)
        view = self.view()
        ended = not reason.startswith(("interrupted", "paused"))
        if ended and not self.draining and 1.0 in form.review_points(self.settings) and "end" not in self.state["reviewed"] and not self.agents.available() \
                and not strategist.reserve_reached(self.agents, self.settings):
            self.state["reviewed"].append("end")
            try:
                audit.review(self.store, self.agents, view, self.settings, "at the end of the run")
            except Exception:
                pass
        self.info.update(status="ended" if ended else "stopped", reason=reason, ended=time.strftime("%Y-%m-%d %H:%M"))
        write_json(os.path.join(self.run_dir, "run.json"), self.info)
        write_json(os.path.join(self.run_dir, "controller.json"), self.state)
        report.status(self, view, reason=reason)
        report.write(self, view, reason)
        study.write(self, view)

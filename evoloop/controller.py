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
import shutil
import signal
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from . import approaches, audit, form, jobs, report, site, skill, space, strategist, study
from .agents import Agents, AgentsUnavailable
from .design import Designer
from .store import ENDED, SCORED, Store, View, cached_score, evaluation_count, finite_number, read_json, write_json
from .writers import WriterQueue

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
NOT_FINITE = 3   # results in a row with NaN or infinity for a limited figure before the search pauses over it
SLOW_TURN = 60.0   # seconds one turn may take before it is reported: nothing is started or collected during a turn


IDEA_CODE = 12000      # characters of an idea's code that are kept and shown


def _run_started(info: Dict[str, Any], ledger: List[Dict[str, Any]]) -> float:
    """Older runs recorded the exact start in the ledger and only local minutes in run.json."""
    if finite_number(info.get("started_t")):
        return info["started_t"]
    for entry in ledger:
        if entry.get("kind") == "init" and finite_number(entry.get("t")):
            return entry["t"]
    if info.get("started"):
        return time.mktime(time.strptime(info["started"], "%Y-%m-%d %H:%M"))
    return time.time()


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
        ledger = self.store.merged_list("ledger")
        self.settings, self.sources = form.resolve(self.brief, ledger, self.folder)
        self.agents = Agents(self.settings, self.folder, self.store, backend=agent_backend)
        self.designer = Designer(self.folder, self.run_dir, self.store, self.agents, seed=int(self.settings["evaluation"]["seed"]))
        self.backend = backend or jobs.make(self.settings)
        self.poll_seconds = poll if poll is not None else (20.0 if self.backend.name == "slurm" else 1.0)
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=int(self.settings["agents"]["max_concurrent_calls"]))
        self.side: List[Tuple[str, concurrent.futures.Future, int]] = []
        self.pending: List[Dict[str, Any]] = []
        self.refused = 0
        self.blocked: Optional[str] = None          # a job could not be submitted
        self.unmeasured: List[str] = []              # figures a limit names that a result did not report
        self.agent_block: Optional[str] = None      # no agent call can be made
        self._meeting_refused_at: Optional[int] = None
        self.submit_failures = 0
        self.retry_after = 0.0
        self.code_changed: Optional[str] = None     # the frozen code is not what the run started with
        self.code_checked = 0.0
        self.draining = False
        self.stop_now = False
        self.started = _run_started(self.info, ledger)
        self.state = read_json(os.path.join(self.run_dir, "controller.json"), {}) or {}
        for key in ("analysed", "rechecked", "noise_queued", "period", "met_at", "governed_at"):
            self.state.setdefault(key, 0)
        self.writers = WriterQueue(self.designer, self.state, int(self.settings["evaluation"]["seed"]))
        for key in ("reviewed", "seats"):
            self.state.setdefault(key, [])
        self.state.setdefault("screen", {})
        self.state.setdefault("noise_measured", False)
        self.state.setdefault("final_queued", False)

    # --- starting --------------------------------------------------------------------------------
    def begin(self) -> None:
        """Start a new run: freeze the brief and the base, record the person's own words, queue the baseline."""
        self.agents.client.stop_requested = self._must_drain
        if self.info:
            self.info["started_t"] = self.started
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
        self.started = time.time()
        self.info = {"name": self.name, "started": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.started)),
                     "started_t": self.started, "brief": self.brief,
                     "frozen": self.frozen_now(), "status": "running"}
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
    def _save_state(self) -> None:
        write_json(os.path.join(self.run_dir, "controller.json"), self.state)

    def view(self) -> View:
        return View.load(self.store, self.settings)

    def ledger(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        entry = dict(entry, id="S%d" % (len(self.store.read("ledger")) + 1))
        entry.setdefault("at_evaluations", evaluation_count(self.store.merged("runs").values()))
        return self.store.append("ledger", entry)

    def update(self, run_id: str, **fields: Any) -> None:
        self.store.append("runs", dict(fields, id=run_id))

    def queue(self, run: Dict[str, Any]) -> None:
        """Reserve the run's ID immediately. Submit it once a slot is free."""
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
        sources = run.get("sources")
        if not os.path.isdir(work):
            space.materialize(os.path.join(self.folder, "base"), os.path.join(self.folder, "adapter"),
                              self.designer.blocks(run["candidate"]), work)
            sources = None
        if not sources:  # Retries of a materialized job keep its original files, excluding job output.
            sources = study.capture(self, work)
        env = jobs.environment(run, out, self.checkpoint_dir(run), self.settings)
        parent = self.store.merged("runs").get(run["history"].get("parent")) if self.settings["evaluation"].get("inherit_weights") else None
        if parent and run.get("purpose", "search") in ("search", "trial") and os.path.isdir(self.checkpoint_dir(parent)):
            # The child may start from what its parent learned; the adapter decides what fits and loads it.
            env["EVO_PARENT_CHECKPOINT_DIR"] = self.checkpoint_dir(parent)
        seat = next((s for s in self.state["seats"] if s.get("gpu_type") == jobs.gpu_type_for(run, self.settings["compute"])), None)
        if self._must_drain():  # Preparing the work directory can take us past the deadline.
            return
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
        self.update(run["id"], job=job, sources=sources, variables=dict(self.settings["evaluation"].get("variables") or {}),
                    data_fraction=self.settings["data"]["fraction"], inherited_checkpoint="EVO_PARENT_CHECKPOINT_DIR" in env,
                    allowance=float(run.get("allowance") or self.settings["evaluation"]["allowance"]),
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
                or done >= REPLACEMENTS or self._must_drain() or self.agents.available() \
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
        self.tidy_seats(close=self._must_drain())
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
        limits = self.settings.get("limits") or {}
        # NaN or infinity for a limited figure is taken as this design's own failure (a degenerate fit) and rejects
        # it alone. NOT_FINITE such results in a row are taken as the adapter's fault, and pause the search as a
        # missing figure does: otherwise an adapter that always reports NaN would spend the budget on rejections.
        bad = self.not_finite(result) if ok else []
        broken = [m for m in limits if m in bad]
        streaks = self.state.setdefault("not_finite", {})
        for metric in (limits if ok else []):
            if metric in broken:
                streaks[metric] = int(streaks.get(metric) or 0) + 1
            elif metric in figures:
                streaks[metric] = 0          # a finite value: the adapter does measure it
        persistent = [m for m in broken if streaks[m] >= NOT_FINITE]
        for metric in persistent:
            streaks[metric] = 0          # counted afresh when the run goes on
        if persistent:   # whatever else is said of this design (a progress line may already have rejected it)
            self.unmeasured = sorted(set(self.unmeasured) | set(persistent))
        absent = [m for m in limits if m not in figures and m not in broken] if ok else []
        if not run.get("rejecting"):
            if absent:
                self.unmeasured = sorted(set(self.unmeasured) | set(absent))
            unchecked = [m for m in limits if m in absent or m in persistent]
            if unchecked:
                run = dict(run, rejecting="the limit on %s cannot be checked without a finite numeric measurement" % ", ".join(unchecked))
            elif broken:
                run = dict(run, rejecting="%s is not a finite number in this design's result" % ", ".join(broken))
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
        if self.settings["evaluation"].get("keep_weights", "none") != "none":
            weights = os.path.join(self.checkpoint_dir(run), "best.pt")
            if os.path.exists(weights):
                perf["weights"] = weights      # where the leaderboard tools find this design's trained weights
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
        self.prune_weights()

    def prune_weights(self) -> None:
        """With `evaluation.keep_weights` a number K, only the K best done designs keep their checkpoint folder (the
        adapter's best.pt); the folders of the other finished designs are cleared. A folder that a run still using it
        needs is left, and with `inherit_weights` nothing is cleared: a child starts from its parent's folder."""
        ev = self.settings["evaluation"]
        keep = ev.get("keep_weights", "none")
        if type(keep) is not int or ev.get("inherit_weights"):
            return
        sign = -1.0 if self.settings["objective"]["direction"] == "minimize" else 1.0
        runs = [r for r in self.store.merged("runs").values() if "candidate" in r and "seed" in r]   # not an imported result
        done = sorted((r for r in runs if (r.get("performance") or {}).get("status") == "done" and not cached_score(r)
                       and finite_number(r["performance"].get("score"))), key=lambda r: -sign * float(r["performance"]["score"]))
        wanted = {self.checkpoint_dir(r) for r in done[:keep]}
        for r in runs:
            folder = self.checkpoint_dir(r)
            status = (r.get("performance") or {}).get("status")
            if status not in ("done", "stopped_early", "invalid") or folder in wanted or not os.path.isdir(folder):
                continue
            if any((q.get("performance") or {}).get("status") not in ENDED and self.checkpoint_dir(q) == folder for q in runs):
                continue
            shutil.rmtree(folder, ignore_errors=True)
            if (r.get("performance") or {}).get("weights"):
                self.update(r["id"], performance={"weights": None})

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

    def _unreserved(self, view: View) -> int:
        """Evaluations still available to new designs, including advice about future slots."""
        return max(0, self.funded_slots(view) - len(view.in_flight()) - len(self.writers))

    def unscored_streak(self, view: View) -> int:
        """Count consecutive broken designs, ignoring rejections for a limit."""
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

    @classmethod
    def not_finite(cls, result: Any) -> List[str]:
        """The figures a limit can name for which a result gives no usable value (see `measures`) and does give a
        number that is not finite (NaN, infinity). A figure that is missing, or is not a number at all, is not
        listed: that is the adapter's fault at once."""
        if not isinstance(result, dict):
            return []
        usable = cls.measures(result)
        diag = result.get("diagnostics") if isinstance(result.get("diagnostics"), dict) else {}
        speed = result.get("inference_speed") if isinstance(result.get("inference_speed"), dict) else {}
        given = [(k, v) for k, v in diag.items() if k != "hidden"]
        given += [("parameters", result.get("parameters")), ("examples_per_s", speed.get("examples_per_s"))]
        return sorted({name for name, value in given
                       if name not in usable and type(value) in (int, float) and not finite_number(value)})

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
        self.writers.order({"mode": mode, "kind": kind, "left": count, "decision": entry["id"], "by_person": True,
                            "instruction": request.get("instruction")})
        self._save_state()

    def _import_candidate(self, label: str, proposal: Dict[str, Any], origin: Dict[str, Any]):
        """Both import formats go through the same proposal checks and provenance record."""
        table = self.designer.table
        ask = {"mode": "new", "move": "imported", "parents": [], "purpose": "import", "why": "imported: " + label,
               "allowed": {name: block["kind"] for name, block in table.items()}, "source": space.full(table, {}),
               "proposals": [proposal]}
        run, fault = self.designer.commit(ask, self.view(), self.settings)
        if run is not None:
            run["history"].update(mode=None, imported_from=origin)
            self.queue(run)
        return run, fault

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
            score = old.display(old.cands[cand]["value"])
            origin = "%s/%s" % (os.path.basename(source), cand)
            previous = (study.score_there(score, metric, data) if score is not None
                        else "The selected source design has no full score in its latest period.")
            proposal = {"name": origin, "family": old.cands[cand]["family"], "hypothesis": "Test this earlier design here.",
                        "change_summary": "Imported from %s. %s" % (origin, previous), "blocks": blocks}
            where = {"run": source, "candidate": cand, "score_there": score, "metric_there": metric, "data_there": data}
            run, fault = self._import_candidate(origin, proposal, where)
            if run is None:
                refused.append("%s: %s" % (cand, fault))
            else:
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
            fault = None
            if blocks:
                previous = study.score_there(model["score"], origin["metric"], origin["data"])
                proposal = {"name": "%s of %s" % (model["name"], label), "family": model["family"] or "imported",
                            "hypothesis": "It did well in the study %s." % label,
                            "change_summary": "imported from the study %s. %s" % (label, previous),
                            "blocks": space.full(self.designer.table, blocks)}
                run, fault = self._import_candidate("%s of %s" % (model["model"], label), proposal, where)
                if run is not None:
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

    def _must_drain(self) -> bool:
        """An edited limit still counts from the original start, including time spent paused."""
        hours = self.settings["budget"].get("wall_clock_hours")
        return self.draining or (hours not in form.EMPTY and time.time() - self.started >= float(hours) * 3600)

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
        free = self.capacity() - len(started) - len(self.writers)
        if self._must_drain() or self.blocked or self.unmeasured or self.passed(view) or self.stop_now:
            return
        # Imports, refits and jobs saved on interruption take priority over new designs.
        submitted = self._submit_pending(view, min(free, funded - len(started)))
        free -= len(submitted)
        if free <= 0 or self.pending or self.blocked:
            return
        slots = min(free, self._writer_slots(funded - len(in_flight) - len(self.writers)))
        if slots <= 0 or self.refused >= STALL or self.unscored_streak(view) >= STALL:
            return
        if any(r.get("purpose") == "reference" for r in in_flight) and not view.scored():
            return
        compute = self.settings["compute"]
        waiting = 0
        if self.backend.name == "slurm":
            # The input view does not include submissions made this turn.
            usual = jobs.gpu_type_for({}, compute)
            queued = [r for r in started if r["performance"].get("status") == "queued"]
            waiting = sum(jobs.gpu_type_for(r, compute) == usual for r in queued + submitted)
        if waiting >= int(compute["max_waiting"]) or self._must_drain():
            return
        self.writers.start(self.pool, view, self.settings, slots)

    def _submit_pending(self, view: View, slots: int) -> List[Dict[str, Any]]:
        """A retry keeps its paid slot. Final fits precede ordinary saved designs after a budget cut."""
        if not self.pending:
            return []
        replacing = view.replacing_runs(self.settings)
        self.pending.sort(key=lambda r: (r["id"] not in replacing, r.get("purpose") != "final"))
        submitted = []
        while self.pending and len(submitted) < slots and not self.blocked and not self._must_drain():
            run = self.pending.pop(0)
            self.submit(run)
            submitted.append(run)
        return submitted

    def _writer_slots(self, slots: int) -> int:
        """Protect an active meeting's horizon until the controller applies its decisions."""
        strategy = self.settings["strategist"]
        if strategy["mode"] != "act" or not any(kind == "strategist" for kind, _, _ in self.side):
            return slots
        if int(self.settings["agents"]["max_concurrent_calls"]) == 1:
            return 0  # A queued writer would start before the controller can apply the advice.
        return slots - int(strategy["horizon"])

    def collect(self, view: View, *, interrupt: bool = False) -> View:
        """Commit replies one at a time so each design sees the preceding results."""
        for request in self.writers.completed(interrupt=interrupt):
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
                               "call": request.get("call"), "forced_by": request.get("forced_by")}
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
                self.pending.append(run)  # Only start() can submit a job, including on resume.
            view = self.view()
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

    def _completed_side(self, *, meetings: bool):
        """Partition each future once. A second done() check could lose a just-completed reply."""
        ready, pending = [], []
        for item in self.side:
            kind, future, _ = item
            if (kind == "strategist") == meetings and future.done():
                ready.append(item)
            else:
                pending.append(item)
        self.side = pending
        return ready

    def _can_advise(self, role: str, *, asked: bool = False) -> bool:
        if self._must_drain() or self.stop_now or self.agents.available():
            return False
        if role != "review" and any(kind == role for kind, _, _ in self.side):
            return False
        return asked or not strategist.reserve_reached(self.agents, self.settings)

    def housekeeping(self, view: View) -> None:
        for kind, future, since in self._completed_side(meetings=False):
            if kind == "analyst":
                self._finish_analysis(future, since)
        pending_before = len(self.pending)
        slots = 0 if self._must_drain() or self.stop_now or self.passed(view) else self._unreserved(view)
        if int(self.settings["_period"]) > int(self.state["period"]):
            slots -= self._start_period(view, slots)
        designs = [r for r in view.runs.values() if r["performance"].get("status") in SCORED
                   and r.get("purpose", "search") in ("search", "trial", "baseline")]
        self.repeats(view, designs, slots)
        if len(self.pending) > pending_before:
            view = self.view()  # New references and refits already own their slots.
            slots = min(slots, self._unreserved(view))
        self.strategy_turn(view, slots > 0)
        self._analyse_if_due(view)
        self._review_if_due(view)

    def _start_period(self, view: View, slots: int) -> int:
        """After a length change, refit at most one leader from each lineage."""
        old = View.load(self.store, dict(self.settings, _period=int(self.state["period"])))
        period = int(self.settings["_period"])
        ev = self.settings["evaluation"]
        how = ev["on_length_change"]
        resume = how == "continue" or (how == "auto" and not ev["schedule_depends_on_length"] and ev["keep_checkpoints"])
        by_lineage = {}
        for cand in old.scored():
            by_lineage.setdefault(cand["lineage"], cand["id"])
        wanted = list(by_lineage.values())[:int(ev["leaders_refit"])]
        leaders = wanted[:max(0, slots)]
        if wanted and not leaders:
            # No slot is free for even one reference fit (the budget is spent, or the run is draining). Begun now,
            # the period would have nothing to compare its designs with and the old leaders would never be fitted
            # at the new length. It is tried again at every turn, with the leaders as they stand then.
            if self.state.get("screen_period") != period:   # the pools of the old length do not apply to the new one
                self.state.update(screen={}, screen_period=period)
                self._save_state()
            return 0
        for cand in leaders:
            run = self.designer.again(view, cand, "reference", int(ev["seed"]), self.settings, period=period)
            if resume:
                fits = (old.runs[r] for r in reversed(old.cands[cand]["runs"]))
                run["continue_from"] = self.checkpoint_dir(next(r for r in fits if old.full_value(r) is not None))
            self.queue(run)
        self.ledger({"kind": "period", "period": period, "leaders": leaders,
                     "how": "continued from checkpoints" if resume else "fitted again"})
        if self.state.get("screen_period") != period:   # already emptied if the period had to wait for a slot
            self.state["screen"] = {}
        self.state.update(period=period, screen_period=period)
        self._save_state()
        return len(leaders)

    def _analyse_if_due(self, view: View) -> None:
        self._resume_analysis()
        harness = self.settings["harness"]
        every = int(harness["analyst_every"] or 0)
        if harness["level"] == "minimal" or every <= 0 or self.state.get("pending_analysis"):
            return
        since = int(self.state["analysed"])
        failed_at = int(self.state.get("analysis_failed_at", 0))
        seen = audit.analysis_results(view)
        # Cached parents remain context. Only fresh results trigger a batch or retry.
        if sum(not cached_score(r) for r in seen[since:]) < every:
            return
        if failed_at > since and not any(not cached_score(r) for r in seen[failed_at:]):
            return
        if self._can_advise("analyst"):
            self.state["analysed"] = len(seen)
            future = self.pool.submit(audit.analyse, self.store, self.agents, self.designer, view, self.settings, since)
            self.side.append(("analyst", future, since))

    def _review_if_due(self, view: View) -> None:
        # Remember spend so raising the budget can make a review due again.
        spent, total = self.spent(view), float(self.settings["budget"]["evaluations"] or 0)
        self.state.setdefault("review_at", spent if self.state["reviewed"] else 0.0)
        due = [p for p in form.review_points(self.settings)
               if p < 1.0 and total > 0 and float(self.state["review_at"]) < p * total <= spent]
        if due:
            self.state["review_at"] = spent
            self.state["reviewed"].append(max(due))
            self.review(view, "at %d%% of the budget" % round(100 * max(due)))
        asked = self.state.get("review_now")
        if asked and self._can_advise("review", asked=True):
            # One that cannot be made now (the run is draining, calls are paused) is kept for when the run goes on.
            self.state.pop("review_now")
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
        count = int(self.reserve())
        if count <= 0:
            return False
        # The person may have reduced the budget while earlier jobs were running.
        best = view.scored()[:min(count, self.funded_slots(view, include_reserved=True))]
        if not best:
            return False
        self.state["final_queued"] = True
        self._save_state()   # so a restart does not queue them twice
        seed = int(self.settings["evaluation"]["seed"])
        for cand in best:
            self.queue(self.designer.again(view, cand["id"], "final", seed + len(cand["runs"]), self.settings))
        self.ledger({"kind": "repeat", "what": "final", "designs": [c["id"] for c in best], "status": "applied",
                     "why": "evaluation.final_refits: the best designs are fitted again before the search ends"})
        return True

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
                self._save_state()
            done = [view.runs[r] for r in cand["runs"] if view.runs[r]["performance"].get("status") in ENDED]
            if len(cand["runs"]) >= fits and len(done) == len(cand["runs"]):
                self.state["noise_measured"] = True
                self._save_state()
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
        for _, future, before in self._completed_side(meetings=True):
            try:
                decisions = future.result()
            except AgentsUnavailable:
                # Retry after another design or a restart. A call slot may still be held elsewhere.
                self._meeting_refused_at = self.state["met_at"]
                self.state["met_at"] = before
            except Exception as exc:
                self.ledger({"kind": "decision", "by": strategist.BY, "action": None, "status": "refused",
                             "why": "the meeting failed: %s: %s" % (type(exc).__name__, exc)})
            else:
                self.take_decisions(decisions)
            view = self.view()
        scored = strategist.designs_ever(view)
        if s["mode"] == "off":
            self.writers.drop_strategy_orders()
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
        if s["mode"] == "off" or not room or not self._can_advise("strategist"):
            return
        since = scored - int(self.state["met_at"])
        stuck = strategist.since_gain(view)
        if scored < 3 or scored == self._meeting_refused_at:
            return
        if since >= int(s["every"]):
            why = "%d designs since the last meeting" % since
        elif stuck >= int(s["plateau"]) and since >= max(3, int(s["plateau"]) // 2):
            why = "no rise in the best score for %d designs" % stuck
        else:
            return
        if s["mode"] == "act" or self.settings["agents"]["backend"] in form.CLI_BACKENDS:
            if self._unreserved(view) < int(s["horizon"]):
                return  # A forecast needs a full window of designs it can still influence.
        before = int(self.state["met_at"])
        self.state["met_at"] = scored
        future = self.pool.submit(strategist.meet, self.store, self.agents, view, dict(self.settings), why)
        self.side.append(("strategist", future, before))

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

    def _check_decision(self, decision: Dict[str, Any], view: View, *, approving: bool = False):
        settings = dict(self.settings, _forced_queued=self.writers.ordered_slots())
        return strategist.work_out(decision, view, settings, self.store.merged_list("ledger"), self.anchor(), approving=approving)

    def decide(self, decision: Dict[str, Any]) -> None:
        fault, effects, wait = self._check_decision(decision, self.view())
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
            self.writers.order(dict(effects["force"], decision=decision_id))
            self._save_state()   # an order is not lost to a crash
        if effects.get("lineage"):
            self.ledger(dict(effects["lineage"], kind="lineage", by=strategist.BY, decision=decision_id, status="applied"))
        if effects.get("note"):
            standing = [e for e in self.store.merged_list("ledger") if e.get("kind") == "note" and e.get("by") == strategist.BY
                        and e.get("status") == "active"]
            for old in standing[:-2]:   # at most three of its notes stand at once
                self.store.append("ledger", {"id": old["id"], "status": "withdrawn", "withdrawn_by": strategist.BY})
            self.ledger({"kind": "note", "text": effects["note"], "roles": ["writer"], "by": strategist.BY,
                         "decision": decision_id, "status": "active"})
        if effects.get("question"):
            self.store.append("questions", dict(effects["question"], id="Q%d" % (len(self.store.read("questions")) + 1),
                                                status="open", **{"from": strategist.BY}))
        self.refresh()

    def answer(self, decision_id: str, yes: bool, who: Any, why: Any) -> None:
        """Recheck a held decision against the current run before applying an approval."""
        kind = "approve" if yes else "decline"
        answer = {"kind": kind, "target": decision_id, "by": who}
        held = self.store.merged("ledger").get(decision_id, {})
        state = held.get("status") if held.get("kind") == "decision" else None
        if state != "proposed":
            fault = "that decision is %s, not waiting" % state if state else "no decision has that id"
            self.ledger(dict(answer, status="refused", why=fault))
            return
        answer["reason"] = why
        if not yes:
            self.store.append("ledger", {"id": decision_id, "status": "declined", "answered_by": who, "answer_reason": why})
            self.ledger(dict(answer, status="applied"))
            return
        view = self.view()
        fault, effects, _ = self._check_decision(held, view, approving=True)
        if fault:
            self.store.append("ledger", {"id": decision_id, "status": "refused", "answered_by": who,
                                         "why": "approved by %s, but it can no longer be done: %s" % (who, fault)})
            self.ledger(dict(answer, status="refused", why=fault))
            return
        best = view.best()
        # Recheck the action against today's leader. Approval cannot change what the agent predicted.
        update = {"id": decision_id, "status": "approved", "answered_by": who, "answer_reason": why,
                  "t": time.time(), "best_before": view.display(best["value"]) if best else None,
                  "at_evaluations": evaluation_count(view.runs.values()),
                  "period": view.period, "at_designs": strategist.designs_ever(view), "effects": effects}
        if held.get("forecast_reference"):
            outcome = strategist.score(view, held, int(self.settings["strategist"]["horizon"]))
            if outcome:
                update["outcome"] = outcome
        self.store.append("ledger", update)
        self.enact(decision_id, effects, approved=True)
        self.ledger(dict(answer, status="applied"))

    def set_lineage(self, lineage: str, to: str, who: Any, why: Any) -> None:
        """The person retires a lineage or brings one back: the same entry the strategist writes, in their name."""
        if lineage not in self.view().lineages() or to not in ("retired", "revived"):
            self.ledger({"kind": "lineage", "lineage": lineage, "to": to, "by": who, "reason": why, "status": "refused",
                         "why": "no lineage has that id" if to in ("retired", "revived") else "must be retired or revived"})
            return
        self.ledger({"kind": "lineage", "lineage": lineage, "to": to, "by": who, "reason": why, "status": "applied"})

    def review(self, view: View, why: str, roles: Any = None, asked: bool = False) -> None:
        """A review of the agents. Past the reserve of the spend cap only one the person asked for is made."""
        if not self._can_advise("review", asked=asked):
            return
        self.side.append(("review", self.pool.submit(audit.review, self.store, self.agents, view, self.settings, why, roles), 0))

    # --- the loop --------------------------------------------------------------------------------
    def finished(self, view: View) -> Optional[str]:
        started = [r for r in view.in_flight() if r.get("job")]
        budget = float(self.settings["budget"]["evaluations"] or 0)
        funded = self.funded_slots(view)
        # A saved but unstarted job may be resumed if the budget is extended.
        draining = self._must_drain()
        waiting = (self.pending and not (draining or self.blocked or self.unmeasured or self.code_changed
                                        or not funded or self.passed(view)))
        idle = not started and not self.writers and not waiting
        if self.stop_now:
            return "interrupted"
        if not idle:
            return None
        if draining:
            return "stopped by the person" if self.draining else "the wall-clock limit was reached"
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
        self._save_state()
        report.status(self, view)
        return self.finished(view)

    def run(self, max_seconds: Optional[float] = None) -> str:
        deadline = None if max_seconds is None else time.monotonic() + max_seconds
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
                if deadline is not None and time.monotonic() >= deadline:
                    reason = "interrupted"
                    break
                reason = self.turn()
                if reason is None:
                    delay = self.poll_seconds
                    if deadline is not None:
                        delay = min(delay, max(0.0, deadline - time.monotonic()))
                    time.sleep(delay)
            if reason == "interrupted" and self.writers:
                self.collect(self.view(), interrupt=True)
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
        if ended and 1.0 in form.review_points(self.settings) and "end" not in self.state["reviewed"] and self._can_advise("review"):
            self.state["reviewed"].append("end")
            try:
                audit.review(self.store, self.agents, view, self.settings, "at the end of the run")
            except Exception:
                pass
        self.info.update(status="ended" if ended else "stopped", reason=reason, ended=time.strftime("%Y-%m-%d %H:%M"))
        write_json(os.path.join(self.run_dir, "run.json"), self.info)
        self._save_state()
        report.status(self, view, reason=reason)
        report.write(self, view, reason)
        study.write(self, view)

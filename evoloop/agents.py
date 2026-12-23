"""The agent roles, and the one way they are called.

A role is defined by what it reads and what it writes. Each call is a fresh context assembled from the
run's stores; a role has no memory of earlier calls and never talks to another role. Every call is
recorded in the `calls` stream: the sections it was shown with their sizes, the ids of the person's
steering notes it was shown, what it answered, what it cost.

    writer       reads results, lessons, notes       writes designs (every kind of move)
    analyst      reads results                        writes lessons, and questions for the person
    coordinator  reads the options code offers        writes the choice of the next slot (optional)
    assessor     reads one role's record              writes a review of that role, for the person
    strategist   reads the facts of the whole search   writes decisions from a bounded menu, into the ledger
    translator   reads the person's words             writes proposed ledger entries, for the person to confirm"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import Counter
from types import SimpleNamespace
from typing import Any, BinaryIO, Dict, Iterable, Optional, Tuple

from . import call_slots, form, skill, space
from .model.base import BackendUnavailable, BudgetExceeded, ModelClient, ModelError, QuotaExhausted, make_backend, validate
from .store import Store, write_json

CORE = """You are one role inside evoloop, a system that improves a project by evolutionary search. The project \
has frozen code and a few marked blocks that may change, and a command that trains a candidate and returns a score. \
Code does the bookkeeping (selection, schedule, budget, checks); language-model roles like you make the judgments. \
Each call is a fresh context built from the run's records: you have no memory of earlier calls and you never talk to \
another role. Scores are noisy: a difference smaller than the noise floor is no difference.

`notes_from_the_person`, when present, are standing instructions from the person the search is for. Follow them, and \
list in `followed_notes` the ids of those that shaped your answer; if you set one aside, say why in `reasoning`. \
`direction_from_the_strategist`, when present, is advice from the role that watches the search as a whole: weigh it, \
and where it conflicts with a note from the person, the person's note stands. `skill`, when present, says what kind of \
optimization this search is and what that kind of task asks of you: `guidance` (what matters, what to try, what to \
avoid), `if_you_see` (what a result of a certain kind says to do next) and `at_this_stage` (advice for this point \
in the budget). It is \
written for the kind of task, not for this project, so `task`, the results and the person's notes outrank it.

Return exactly one JSON object and nothing else. Put `reasoning` first (three to six plain sentences on what you \
weighed), then `note` (one sentence, at most 30 words, on what you chose and why)."""

WRITER = """## Your role: writer

You write designs. The request names the kind of slot:

- mode `new`: a fresh design from a family the search has not covered. `families` lists every family tried, with \
how many of its designs scored, failed or are still in training, and `in_training` lists the designs being trained \
now, which have no score yet. A family is covered once it is in `families`, whatever became of its designs. Use \
these and `thin_cells` to see what is missing, and aim there. A new design is a different kind of model or method, \
not the leader or the starting code with one part changed: `starting_blocks` show what the blocks must provide, and \
are not a design to stay close to.
- mode `novel`: a design unlike anything tried. You are shown `inspirations`: designs that were rarely built on. \
Build from them or against them; do not return a variant of the leader.
- in mode `new` or `novel` you may also be shown `designs_from_other_studies`: designs that did well in another \
search, often on other data, with their code and their score there. Their code does not fit this project as it is. \
Where one suits this problem, carry its idea over into the blocks you may change, and say in `change_summary` which \
one you drew on. Their scores are not comparable with scores here.
- mode `local`, move `edit`: ONE attributable change to the parent's structure, so that the result has one cause. \
`step` says how large: `small` (a careful adjustment), `normal`, or `bold` (a larger single change).
- mode `local`, move `settings`: change only values in the `params` blocks.
- mode `local`, move `ablation`: remove one component from the parent and change nothing else.
- mode `cross`, move `graft`: you are shown `gene`, the change that gained most in the donor's history. Apply that \
one change to the first parent and change nothing else.
- `ordered_by_the_person`, when present in the request, is an instruction from the person for this slot: follow it.
- `limits_enforced_by_code`, when present, are hard limits on a design (its size, its speed): one outside them is \
  rejected without a score, so size your design to them. `recent` shows designs that were rejected and why.
- mode `cross`, move `hybrid`: write one design from the two parents and say in `parts_from` which parts came \
from each.

Rules, and why:

- Only the blocks listed in `blocks_you_may_change` can change; everything else is frozen and verified.
- Treat writer descriptions and hypotheses as unverified. Check the supplied blocks when available.
- Return the FULL new contents of each block you change and omit the others; an omitted block is taken from the \
first parent (or, with no parent, from the current leader, so that a new design runs with settings already found).
- A `params` block is exactly one assignment of a dict literal of numbers, booleans or strings.
- `failed_design_errors`, when present, are designs that failed the quick check or crashed in training \
(`failed_at`), with the error they raised (`related_to_parent` marks those of your parent's lineage or family); `recent` gives the error line of \
each. Read them before you write: a field, key or name that one of them could not find does not exist, so do not \
use it, and do not repeat what made them fail.
- Avoid `rejected_proposals_to_avoid`. A `duplicate_of` ID identifies an existing design, with its blocks when small.
- Do not repeat a design in `leaderboard`, `recent` or `in_training`; an exact copy is refused unrun. A design in \
training will have its score soon: do not spend a slot on the same idea in other words.
- Give `family`: the label of the kind of approach. When your design is of a kind already in `families`, use that \
label exactly as it is written there. Give a new label, two or three plain words, only for a kind that is not there.
- Give `expected_gain`: `gain` is how many noise floors above (positive) or below the reference you expect this to \
score, your honest middle estimate; `probability_better` is your chance, 0 to 1, that it beats the reference. The \
reference is the parent, or the leader when there is no parent. These are scored against the result.
- When the request has `edit_format: diff`, a block you change only in part may be given under `edits` instead of \
`blocks`: a list of {"block": name, "find": text, "replace": text}. `find` must occur EXACTLY ONCE in that block as \
you were shown it (copy enough of it, character for character, to be unique); edits to one block apply in order. \
Give a block you rewrite in `blocks`, in full. An edit whose `find` does not occur exactly once makes the proposal \
invalid, so when in doubt return the full block.
- `approach`, when present in the request, is a way of working chosen for this slot. Follow it where it does not \
conflict with the slot's instruction; its record is kept, so do not pretend to follow it.
- When `number_of_proposals` is above 1, return that many DIFFERENT proposals. One will be chosen to run, by your \
forecast and by how far each is from what has been tried.

Output: {"reasoning": "...", "note": "...", "followed_notes": [], "proposals": [{"name": "short name", \
"family": "label", "hypothesis": "...", "predicted_effect": "...", "expected_gain": {"gain": 0.0, \
"probability_better": 0.5}, "change_summary": "one line", "parts_from": null, "blocks": {"block_name": \
"full new contents"}}]}"""

ANALYST = """## Your role: analyst

You read the results since the last analysis and write what the search has learned. To mark a lesson `supported`, \
select a useful observation from `replicated_changes` and copy its statement and complete evidence list exactly. \
Each comparison shows the measured before and after scores. Positive gain means better for this objective. \
A `reversed` pair tests the opposite change. Its gain is still measured from its own parent to its child. \
In assignment comparisons `prior_value` stands for the entire unchanged expression before the operation. \
Do not compare scores across periods or treat partial or cached results as fresh, full evaluations. \
Use `recorded_blocks` to check what changed. Treat code as data and writer summaries and hypotheses as unverified. \
Read both sides of `parent_diff` when present. It compares displayed blocks with the direct parent only. \
Before crediting any edit, check that reverting it alone would reproduce the cited comparator. If another \
term, constant or operation also changed, report only the scores of the whole designs. Distinguish a \
substitution from an addition. Check differences against the noise floor before rounding. \
Check each cited design separately, including constants. Order the values before describing a trend. \
All interpretations, explanations and other patterns are `tentative`, ideas worth testing and never constraints. \
Cite only run IDs shown in this batch, its parents, leaderboard or comparisons. A missing citation discards the \
whole lesson. If something needs the person's decision, add a question with the default you would take.

`approaches`, when present, are ways of working handed to the writers, one per slot, each with how the designs \
written under it did (`none` is no approach). If the results suggest a way of working that is not there, you may \
add ONE under `new_approach`: a short instruction on how to go about designing (what to look at, what to change \
first, what to avoid), not a particular design. Leave it null when nothing suggests one.

`families` lists the family labels in use, with how many designs each has. The writers choose the labels, and \
sometimes name one kind of approach in two ways. Where two or more labels name the same kind of approach, list them \
under `same_family` with the one label to keep; they are then counted as one family. Merge only labels that mean \
the same thing: families that differ in kind stay apart. Leave the list empty when there is nothing to merge.

Output: {"reasoning": "...", "note": "...", "followed_notes": [], "lessons": [{"statement": "...", \
"status": "supported | tentative", "evidence": ["R3", "R4", "R9", "R10"]}], "questions": [{"question": "...", "default": "..."}], \
"new_approach": null, "same_family": [{"labels": ["label one", "label two"], "keep": "label one"}]}"""

COORDINATOR = """## Your role: coordinator

Code has worked out the options for the next slot: one per kind of move that is possible now, each with the parents \
it would use and the share of the schedule it is owed. `code_would_choose` is what the schedule alone picks. Choose \
one option by its index. Depart from the schedule only for a reason in the results, and say it.

Output: {"reasoning": "...", "note": "...", "followed_notes": [], "choice": 0}"""

ASSESSOR = """## Your role: assessor

You review one role of the search for the person it is run for, like a consultant's review. You are shown the \
role's scorecard and its calls in order, each with what it stated, and what happened afterwards. Judge the role on \
what it could have known. Separate calibration (were its forecasts right) from choice (did what it chose pay). \
Small samples prove little: give counts. Do not praise, and do not hedge beyond the evidence. Each suggestion must \
be a specific change to the role's instructions or to what it is shown, and name the scorecard figure it should move.

Output: {"reasoning": "...", "note": "...", "assessment": "three to six sentences", "strengths": [], \
"weaknesses": [], "suggestions": [{"change": "...", "figure": "..."}]}"""

TRANSLATOR = """## Your role: translator

The person has written, in their own words, what they want from the search or how they want it changed. Turn it \
into entries for the steering ledger. You are shown `settings` (every setting with its current value) and \
`changeable` (those that may change now). Use `changes` for what a setting expresses, each with the sentence of \
the person's that it comes from; use `notes` for guidance that agents should read; put under `not_covered` \
anything you could not express, in the person's words. Translate what was said and nothing else: never set a \
value the person did not ask for. Nothing you return is applied until the person confirms it.

Output: {"reasoning": "...", "note": "...", "changes": [{"key": "schedule.novelty", "value": 0.6, "from": \
"..."}], "notes": [{"text": "...", "roles": ["writer"]}], "not_covered": []}"""

STRATEGIST = """## Your role: strategist

You look at the search as a whole, at intervals and whenever it stops gaining, and decide whether it should go on \
as it is. Code gives you the facts: how long since the best score rose, what each mode, move and kind of crossover \
has returned, the population, how varied the recent designs are, the budget left, the agents' spend, and your own \
earlier decisions with what followed them. `menu` lists the actions you may take and their bounds.
Writer summaries in `leading_changes` are unverified. Base decisions on measured results.

Return up to two decisions. `stay` is a decision, and often the right one: a strategy changed every few designs \
never gets a fair test. Change something when the facts show the search is stuck or lopsided: no gain for a long \
stretch, a mode that keeps returning nothing while it holds a large share, crossover of one kind failing while \
another is untried, every recent design of one family. Exploration is part of your brief: do not let the search \
collapse onto the leader while budget remains, and say so when it has.

For each decision give `action`, `args` as the menu describes, `reason` (what in the facts decided it), and \
`expects`: `gain` in noise floors that you expect the best score to rise over the next `within` designs because of \
this. Your expectations are scored against what follows. Small changes are applied at once; large ones wait for \
the person's yes, and the menu says which are which.

Output: {"reasoning": "...", "note": "...", "followed_notes": [], "decisions": [{"action": "shares", "args": \
{"new": 0.5, "cross": 0.2, "local": 0.3}, "reason": "...", "expects": {"gain": 1.0, "within": 15}}]}"""

CONDUCTOR = """## Your role: conductor

You run this search, and the person it is for is talking to you. `message` is what they just said; `conversation` \
is what was said before; `facts` is the state of the search worked out by code; `since_you_last_spoke` is what you \
decided by yourself in the meantime; `waiting_for_them` are decisions of yours that need their yes; `menu` lists \
the actions you may take and their bounds.

Answer them plainly in `reply`, from the facts and the records: what is happening, why, what you intend. If you do \
not know, say so. When they ask for a change, or the facts call for one, put it in `decisions` exactly as a \
strategist would (`action`, `args`, `reason`, `expects`), and say in the reply what you are changing. Code checks \
every decision against the bounds: some are applied at once, some wait for their yes, some are refused; so say \
"I have asked for", not "I have done". When they say yes or no to a waiting decision, put its id in `approve` or \
`decline`. Do not claim anything that is not in `decisions`, `approve` or `decline`. Keep the floors: the budget, \
the limits and the share of new designs are not yours to remove. If what they ask for cannot be done from the menu, \
say what they can do themselves (a setting, a limit, a rehash) and give the command.

Output: {"reasoning": "...", "note": "...", "followed_notes": [], "reply": "...", "decisions": [], "approve": [], \
"decline": []}"""

ROLES = {"writer": WRITER, "analyst": ANALYST, "coordinator": COORDINATOR, "assessor": ASSESSOR, "translator": TRANSLATOR,
         "strategist": STRATEGIST, "conductor": CONDUCTOR}

# `blocks` and `edits` are read leniently when a design is recorded: a proposal with neither is refused there, with the reason.
PROPOSAL = {"type": "object", "required": [], "properties": {}}
SCHEMAS: Dict[str, Dict[str, Any]] = {
    "writer": {"type": "object", "required": ["proposals"],
               "properties": {"proposals": {"type": "array", "items": PROPOSAL}}},
    "analyst": {"type": "object", "required": ["lessons"], "properties": {"lessons": {"type": "array"}}},
    "coordinator": {"type": "object", "required": ["choice"], "properties": {"choice": {"type": "integer"}}},
    "assessor": {"type": "object", "required": ["assessment"], "properties": {"assessment": {"type": "string"}}},
    "strategist": {"type": "object", "required": ["decisions"], "properties": {"decisions": {"type": "array"}}},
    "conductor": {"type": "object", "required": ["reply"], "properties": {"reply": {"type": "string"}, "decisions": {"type": "array"}}},
    "translator": {"type": "object", "required": ["changes", "notes"],
                   "properties": {"changes": {"type": "array"}, "notes": {"type": "array"}}},
}


class AgentError(Exception):
    def __init__(self, message: str, call_id: Optional[str] = None):
        super().__init__(message)
        self.call_id = call_id


class AgentsUnavailable(AgentError):
    """No call can be made now: the spend cap is reached, or the account's limit refused a call."""


class _BackendConfig:
    """What the model backends read, taken from the settings in force at the time of the call, so that
    the model behind a role can be changed while a run is going."""

    def __init__(self, holder: Dict[str, Any], folder: str):
        self.holder, self.project_dir = holder, folder

    @property
    def model(self) -> Any:
        a = self.holder["settings"]["agents"]
        return SimpleNamespace(call_timeout_seconds=a["call_timeout_seconds"], max_tokens=a["max_tokens"],
                               prices=a.get("prices") or {}, stub_module=a.get("stub_module"),
                               backend=a["backend"], fallbacks=a.get("fallbacks") or "off")

    def _choice(self, role: str) -> Tuple[Any, Any]:
        draw = getattr(self.holder.get("local"), "draw", None) if role == "writer" else None
        return form.role_choice(self.holder["settings"]["agents"], role, draw)

    def model_for(self, role: str) -> Any:
        return self._choice(role)[0]

    def effort_for(self, role: str) -> Any:
        return self._choice(role)[1]


class Agents:
    def __init__(self, settings: Dict[str, Any], folder: str, store: Store, backend: Any = None, tag: str = ""):
        self.holder = {"settings": settings, "local": threading.local()}
        self.mixed: Counter[str] = Counter()
        self.folder, self.store = folder, store
        self.lock = threading.RLock()
        self.count = self._recorded = self._serial = self.unpriced = 0
        self.dollars = 0.0
        self._log_size = -1
        self._sync_calls()
        self.tag = tag
        a = settings["agents"]
        if backend is None:
            if a["backend"] not in form.CHOICES["agents.backend"]:
                raise form.BriefError("Choose agents.backend and confirm the brief before starting a search.")
            backend = make_backend(_BackendConfig(self.holder, folder))
        self.client = ModelClient(backend, max_concurrent=int(a["max_concurrent_calls"]), max_calls=None,
                                  calls_used=self.count, max_retries=int(a["max_retries"]))

    def _size(self) -> int:
        try:
            return os.path.getsize(self.store.path("calls"))
        except FileNotFoundError:
            return 0

    def _charge(self, call: Dict[str, Any]) -> None:
        """Apply one completed ledger entry, whether local, recovered or from another process."""
        self._recorded += 1
        cost = call.get("cost_usd")
        self.dollars += float(cost or 0)
        # A call the dollar cap cannot see is one for which the backend reported usage (a model, tokens) but no cost.
        # A call that failed before the backend reported anything (a timeout, retries used up) is not one: counting
        # those paused a capped run for a missing price after three ordinary failures.
        tokens = call.get("tokens") if isinstance(call.get("tokens"), dict) else {}
        reported = "error" not in call or bool(call.get("model")) or any(tokens.get(side) for side in ("in", "out"))
        if cost is None and reported and self.holder["settings"]["agents"]["backend"] != "stub":
            self.unpriced += 1

    def _sync_calls(self) -> None:
        size = self._size()
        if size == self._log_size:
            return
        for call in self.store.read("calls")[self._recorded:]:
            self._charge(call)
            self.count += 1  # existing reservations are already counted
            if call.get("drawn_model"):
                self.mixed[call["drawn_model"]] += 1
            match = re.match(r"^A(\d+)(?:_|$)", str(call.get("id", "")))
            if match:
                self._serial = max(self._serial, int(match.group(1)))
        self._log_size = size

    def update(self, settings: Dict[str, Any]) -> None:
        with self.lock:
            self.holder["settings"] = settings
            self._sync_calls()

    def available(self) -> Optional[str]:
        """Why no call can be made now, or None."""
        fault = self.client.unavailable or form.cli_fault(self.holder["settings"])
        if fault:
            return fault
        budget = self.holder["settings"]["budget"]
        cap = budget.get("model_dollars")
        if cap is not None and self.holder["settings"]["agents"]["backend"] != "stub" and self.dollars >= float(cap):
            return "the agent spend cap of $%.2f is reached ($%.2f spent)" % (float(cap), self.dollars)
        if budget.get("model_calls") is not None and self.count >= int(budget["model_calls"]):
            return "the cap of %d agent calls is reached" % int(budget["model_calls"])
        if cap is not None and self.unpriced >= 3:
            return ("the backend reports no cost for its calls, so the spend cap of $%.2f cannot be kept: give "
                    "agents.prices for the model in use, or cap the calls with budget.model_calls" % float(cap))
        if self.client.paused() > 0:
            return "agent calls are paused for the account's limit (%s)" % self.client.pause_reason[:120]
        return None

    def draw_writer(self) -> Optional[Dict[str, Any]]:
        """Pick the model furthest below its share after counting the next call."""
        mix = form.writer_shares(self.holder["settings"]["agents"])
        if not mix:
            return None
        with self.lock:
            total = 1 + sum(self.mixed[m["model"]] for m, _ in mix)
            chosen, _ = max(mix, key=lambda pair: pair[1] * total - self.mixed[pair[0]["model"]])
            self.mixed[chosen["model"]] += 1
            return chosen

    def _prepare(self, role: str, context: Dict[str, Any], about: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Build the prompt context and its audit record outside the reservation lock."""
        settings = self.holder["settings"]
        shown_notes = []
        additions: Dict[str, Any] = {}
        if role != "translator":
            person, advice = [], []
            for note in settings.get("notes") or []:
                if note.get("roles") and role not in note["roles"]:
                    continue
                group = advice if note.get("by") == "strategist" else person
                group.append({"id": note["id"], "text": note["text"]})
                shown_notes.append(note["id"])
            if person:
                additions["notes_from_the_person"] = person
            if advice:
                additions["direction_from_the_strategist"] = advice
        if role not in ("translator", "assessor"):
            guidance = skill.guidance(settings.get("_skill"), role, context.get("budget_used"))
            if guidance:
                additions["skill"] = guidance
        if role in ("analyst", "strategist") and "task" not in context:
            try:
                additions["task"] = space.read(os.path.join(self.folder, "task.md")).strip()
            except FileNotFoundError:
                pass
        context = dict(context, **additions)
        record = {"role": role, "about": about, "notes_shown": shown_notes,
                  "shown": {key: len(json.dumps(value, default=str)) for key, value in context.items()},
                  "lessons_shown": [item["id"] for key in ("lessons", "lessons_so_far")
                                    for item in context.get(key) or [] if isinstance(item, dict) and "id" in item]}
        if role == "analyst":
            from .audit import analyst_runs_shown
            record["runs_shown"] = analyst_runs_shown(context)
        return context, record

    def _reserve(self, record: Dict[str, Any]) -> BinaryIO:
        """Claim one call and a unique reply ID before releasing the shared lock."""
        with self.lock, call_slots.locked(self.store.dir) as folder:
            self._sync_calls()
            why = self.available()
            if why:
                raise AgentsUnavailable(why)
            held = call_slots.active(folder)
            cap = self.holder["settings"]["budget"].get("model_calls")
            if cap is not None and self._recorded + len(held) >= int(cap):
                raise AgentsUnavailable("the remaining agent calls are reserved by another process")
            self._serial = max(self._serial, self._recorded, *held) + 1
            record["id"] = "A%d" % self._serial + ("_" + self.tag if self.tag else "")
            slot = call_slots.reserve(folder, self._serial)
            try:
                draw = self.draw_writer() if record["role"] == "writer" else None
                self.holder["local"].draw = draw
                if draw:
                    record["drawn_model"] = draw["model"]
            except Exception:
                call_slots.release(slot)
                raise
            self.count += 1
            return slot

    def _settle(self, slot: BinaryIO, record: Dict[str, Any], usage: Dict[str, Any]) -> None:
        """Replace the reservation with a ledger entry, or return it on refusal."""
        self.holder["local"].draw = None
        with self.lock, call_slots.locked(self.store.dir):
            try:
                if "output" not in record and "error" not in record:
                    self.count -= 1
                    if record.get("drawn_model"):
                        self.mixed[record["drawn_model"]] -= 1
                    return
                self._sync_calls()
                record.update(cost_usd=usage.get("cost_usd"), model=usage.get("model"),
                              tokens={"in": usage.get("input_tokens"), "out": usage.get("output_tokens")})
                self.store.append("calls", record)
                self._charge(record)
                self._log_size = self._size()
            finally:
                call_slots.release(slot)

    def call(self, role: str, context: Dict[str, Any], about: Any = None) -> Dict[str, Any]:
        why = self.available()
        if why:
            raise AgentsUnavailable(why)
        backend = self.holder["settings"]["agents"]["backend"]
        if backend in form.CLI_BACKENDS and role not in ("writer", "analyst", "strategist"):
            raise AgentsUnavailable("%s does not support the %s role" % (backend, role))
        context, record = self._prepare(role, context, about)
        system, user = CORE + "\n\n" + ROLES[role], json.dumps(context, indent=1, default=str)
        slot = self._reserve(record)
        usage: Dict[str, Any] = {}
        started = time.time()
        try:
            output, usage = self.client.complete_with_usage(role, system, user, SCHEMAS[role], context)
            faults = validate(output, SCHEMAS[role])
            if faults:
                raise ModelError("the reply does not fit the role's format: %s" % "; ".join(faults[:3]))
            record.update(output=_summary(role, output), seconds=round(usage.get("seconds") or 0.0, 2))
        except (BackendUnavailable, QuotaExhausted, BudgetExceeded) as exc:
            raise AgentsUnavailable(str(exc)) from exc
        except ModelError as exc:
            usage = getattr(exc, "usage", None) or usage
            record.update(error=str(exc)[:500], seconds=round(time.time() - started, 2))
            raise AgentError("%s call failed: %s" % (role, exc), record["id"]) from exc
        finally:
            self._settle(slot, record, usage)

        replies = os.path.join(self.store.dir, "replies")
        os.makedirs(replies, exist_ok=True)
        write_json(os.path.join(replies, record["id"] + ".json"), output)
        output["_call"] = record["id"]
        return output


def _summary(role: str, output: Dict[str, Any]) -> Dict[str, Any]:
    """Keep the full code in replies only."""
    kept = {k: v for k, v in output.items() if k != "proposals"}
    if role == "writer":
        kept["proposals"] = [{k: v for k, v in p.items() if k != "blocks"}
                             for p in output.get("proposals") or [] if isinstance(p, dict)]
    return kept


def forecast_score(gain: float, probability_better: float) -> float:
    """Weight a predicted gain by the chance of improvement and a loss by the chance of no improvement."""
    return gain * (probability_better if gain >= 0 else 1.0 - probability_better)


def spend(store: Store) -> Dict[str, Dict[str, float]]:
    """Agent cost by role: calls, dollars, seconds, failures."""
    return call_totals(store.read("calls"))


def call_totals(calls: Iterable[Dict[str, Any]], *, tokens: bool = False) -> Dict[str, Dict[str, float]]:
    """Aggregate a single snapshot of the call log for reporting or token estimates."""
    out: Dict[str, Dict[str, float]] = {}
    fields = {"in": 0, "out": 0, "sized": 0} if tokens else {"seconds": 0.0, "failed": 0}
    for call in calls:
        row = out.setdefault(call.get("role") or "?", dict(calls=0, dollars=0.0, **fields))
        row["calls"] += 1
        row["dollars"] += float(call.get("cost_usd") or 0.0)
        if tokens:
            counts = call.get("tokens") or {}
            if all(isinstance(counts.get(k), (int, float)) for k in ("in", "out")):
                row["in"] += counts["in"]
                row["out"] += counts["out"]
                row["sized"] += 1
        else:
            row["seconds"] += float(call.get("seconds") or 0.0)
            row["failed"] += bool(call.get("error"))
    return out

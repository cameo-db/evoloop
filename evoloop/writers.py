"""Schedule writers and track their reservations until each reply is collected.

Only the controller thread changes the queue. An order's saved count includes its active
reservations, so cancelling a writer or restarting cannot silently spend an unused slot.
The controller owns evaluation budgets, recording designs and submitting jobs.
"""
from __future__ import annotations

import random
from concurrent.futures import Executor, Future
from dataclasses import dataclass
from time import monotonic
from typing import Any, Dict, Iterator, List, Optional

from . import form, schedule, strategies, strategist
from .agents import AgentError
from .design import Designer
from .store import SCORED, View


@dataclass(eq=False)
class _Reservation:
    future: Future
    plan: Dict[str, Any]  # The only fields visible to subsequent strategies and writers.
    order: Optional[Dict[str, Any]]


class WriterQueue:
    """Run design requests in the shared executor and return replies to the controller."""

    def __init__(self, designer: Designer, state: Dict[str, Any], seed: int):
        self.designer = designer
        self.agents = designer.agents
        self.state = state
        self.state.setdefault("forced", [])
        self.rng = random.Random(1000 + seed)
        self.active: List[_Reservation] = []

    def __len__(self) -> int:
        return len(self.active)

    def order(self, order: Dict[str, Any]) -> None:
        """Put a person's request first and a strategist's request last."""
        if order.get("by_person"):
            self.state["forced"].insert(0, order)
        else:
            self.state["forced"].append(order)

    def ordered_slots(self) -> int:
        return sum(int(o.get("left") or 0) for o in self.state["forced"])

    def drop_strategy_orders(self) -> None:
        """Release outstanding strategy orders when the strategist is switched off."""
        for order in self.state["forced"][:]:
            if not order.get("by_person"):
                self._consume(order, order["left"], "the strategist was switched off")

    def _consume(self, order: Dict[str, Any], count: int, reason: Optional[str] = None) -> None:
        # A strategy order can have been withdrawn while its writer was running.
        for index, queued in enumerate(self.state["forced"]):
            if queued is order:
                order["left"] -= count
                if not order["left"]:
                    self.state["forced"].pop(index)
                if reason:
                    self.designer.store.append("ledger", {"id": order.get("decision"), "force_given_up": reason})
                return

    def _next_order(self, view: View, planned: List[str], settings: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        for order in self.state["forced"][:]:
            left = order["left"] - sum(item.order is order for item in self.active)
            if left <= 0:
                continue
            if not schedule.available(view, settings).get(order["mode"]):
                self._consume(order, left, "%d slot(s) of mode %s could not be filled" % (left, order["mode"]))
                continue
            if order["mode"] not in ("new", "novel") and not order.get("by_person"):
                # Strategist orders wait while exploration is below its floor.
                recent = [r["history"].get("mode") for r in view.search_runs()][-19:] + planned
                fresh = sum(m in ("new", "novel") for m in recent)
                if len(recent) >= 9 and fresh / (len(recent) + 1) < float(settings["strategist"]["min_new_share"]):
                    return None
            return order
        return None

    def start(self, pool: Executor, view: View, settings: Dict[str, Any], slots: int) -> None:
        """Fill free slots, counting earlier requests in this batch when choosing parents."""
        strategy = strategies.make(settings)
        for _ in range(slots):
            if self.agents.available():
                break
            plans = [item.plan for item in self.active]
            planned = [plan["mode"] for plan in plans]
            current = dict(settings, _designing=plans)
            order = self._next_order(view, planned, current)
            mode = order["mode"] if order else schedule.next_mode(view, current, planned)
            if mode in ("new", "novel") and any(m in ("new", "novel") for m in planned) and self.one_new_at_a_time(view):
                break
            request, options = self._choose(strategy, view, current, mode, order)
            plan = {k: request.get(k) for k in ("mode", "lineage", "parents", "island", "purpose", "migrant")}
            future = pool.submit(self.write, request, options, view, current)
            self.active.append(_Reservation(future, plan, order))

    def _choose(self, strategy: Any, view: View, settings: Dict[str, Any], mode: str, order: Optional[Dict[str, Any]]):
        options = None
        if not order and settings["harness"]["coordinator"] == "agent" and not strategist.reserve_reached(self.agents, settings):
            can, want = schedule.available(view, settings), schedule.shares(view, settings)
            modes = [m for m in form.MODES if can[m] and want[m] > 0] or [mode]
            options = [strategy.choose(view, m, settings, self.rng) for m in modes]
            for option, m in zip(options, modes):
                option["share_owed"] = round(want.get(m, 0.0), 3)
            request = options[modes.index(mode)] if mode in modes else options[0]
        else:
            if order:
                settings["_forced"] = True
            request = strategy.choose(view, mode, settings, self.rng)
        if order:
            request.update(forced_by=order.get("decision"), force_kind=order.get("kind"), instruction=order.get("instruction"))
        return request, options

    def one_new_at_a_time(self, view: View) -> bool:
        """Serialize new families so they see each other until fits take less than ten writer calls."""
        took = sorted(float(r["ended"]) - float(r["running_since"]) for r in view.runs.values()
                      if r["performance"].get("status") in SCORED and r.get("ended") and r.get("running_since"))
        wrote = sorted(self.state.get("write_seconds") or [])
        return not took or not wrote or took[len(took) // 2] >= 10.0 * wrote[len(wrote) // 2]

    def write(self, request: Dict[str, Any], options: Any, view: View, settings: Dict[str, Any]) -> Dict[str, Any]:
        """In a worker: the coordinator's choice when there is one, then the design."""
        began = monotonic()
        if options and len(options) > 1:
            shadow = next(i for i, option in enumerate(options) if option is request)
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
        reply = self.designer.propose(self.designer.prepare(request, view, settings))
        reply["_write_seconds"] = round(monotonic() - began, 6)
        return reply

    def completed(self, *, interrupt: bool = False) -> Iterator[Dict[str, Any]]:
        """Collect each finished reply once. On interruption cancel queued work before waiting for active writers."""
        if interrupt:
            for item in self.active:
                item.future.cancel()
        for item in self.active[:]:
            if not interrupt and not item.future.done():
                continue
            self.active.remove(item)
            if item.future.cancelled():
                continue
            try:
                request = item.future.result()
            except Exception as exc:   # a fault in the loop's own code: recorded, never silent
                request = {"mode": item.plan["mode"], "move": None, "refuse": "the designer raised %s: %s" % (type(exc).__name__, exc)}
            if item.order and not request.get("agents_unavailable"):
                # Even a worker exception belongs to the order that reserved the slot.
                request["forced_by"] = item.order.get("decision")
                self._consume(item.order, 1)
            elapsed = request.pop("_write_seconds", None)
            if elapsed is not None:
                self.state["write_seconds"] = (self.state.get("write_seconds") or [])[-19:] + [elapsed]
            yield request

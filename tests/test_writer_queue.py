"""Writer reservations are local to one search and never part of another writer's input."""
from concurrent.futures import Future
from unittest.mock import patch

from test_core import Scratch, row, view_of


class WriterQueueTests(Scratch):
    def test_coordinator_override_keeps_the_duration_of_the_whole_call(self):
        c = self.controller()
        # Two different modes can yield the same trial plan. Preserve the scheduler's index.
        options = [{"mode": "local"}, {"mode": "local"}, {"mode": "new"}]
        with patch.object(c.agents, "call", return_value={"choice": 2, "_call": "A1"}), \
                patch.object(c.designer, "prepare", side_effect=lambda request, *_: request), \
                patch.object(c.designer, "propose", side_effect=lambda request: request), \
                patch("evoloop.writers.monotonic", side_effect=[12.5, 15.75]):
            reply = c.writers.write(options[1], options, c.view(), c.settings)
        self.assertEqual(reply["mode"], "new")
        self.assertEqual(reply["coordinator"]["code_would_choose"], 1)
        self.assertEqual(reply["_write_seconds"], 3.25)

    def test_unavailable_mode_gives_up_only_unreserved_slots(self):
        c = self.controller()
        c.order({"mode": "local", "count": 3}, "Ada", "test")
        first, second = Future(), Future()
        with patch.object(c.pool, "submit", side_effect=[first, second]) as submit:
            c.writers.start(c.pool, view_of(row(1, .5)), c.settings, 1)
            c.writers.start(c.pool, c.view(), c.settings, 1)
        self.assertEqual(c.writers.ordered_slots(), 1)
        self.assertIn("2 slot(s)", c.store.read("ledger")[-1]["force_given_up"])
        other_plan, = submit.call_args.args[-1]["_designing"]
        self.assertEqual(other_plan["mode"], "local")
        self.assertNotIn("order", other_plan)
        first.set_result({"refuse": "no call", "agents_unavailable": True})
        second.cancel()
        c.collect(c.view())
        self.assertFalse(c.writers)
        self.assertEqual(c.writers.ordered_slots(), 1)
        self.assertFalse(c.store.read("runs"))

    def test_withdrawn_order_cannot_spend_a_replacement_on_completion(self):
        c = self.controller()
        c.enact("S1", {"force": {"mode": "new", "left": 1}})
        reply = Future()
        with patch.object(c.pool, "submit", return_value=reply):
            c.writers.start(c.pool, c.view(), c.settings, 1)
        c.writers.drop_strategy_orders()
        c.enact("S2", {"force": {"mode": "new", "left": 1}})
        reply.set_exception(RuntimeError("writer failed"))
        c.collect(c.view())
        c.collect(c.view())
        self.assertEqual(c.writers.ordered_slots(), 1)
        self.assertEqual(c.refused, 1)
        failure, = c.store.read("runs")
        self.assertIn("writer failed", failure["performance"]["reason"])
        self.assertEqual(failure["history"]["forced_by"], "S1")

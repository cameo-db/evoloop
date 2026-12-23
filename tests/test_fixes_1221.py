"""Faults found by a review of main on 2026-12-21, each with the case that showed it.

1. Three failed calls that reported no usage paused a dollar-capped run for a missing price, for good.
2. A change of training length made when no slot was free began the new period with no reference fit.
3. One design reporting NaN for a limited figure paused the whole search.
4. A review asked for while the run was draining was consumed and never made.
"""
from unittest.mock import patch

from evoloop import controller as controller_module
from evoloop import form
from evoloop.agents import AgentError, Agents
from evoloop.controller import Controller
from evoloop.model.base import ModelError

from test_core import Scratch, row


# --- 1 -------------------------------------------------------------------------------------------
class CallsWithoutACost(Scratch):
    def settings(self):
        return form.resolve({"agents": {"backend": "claude_code"}, "budget": {"model_dollars": 2}})[0]

    def failing(self, backend, times):
        service = Agents(self.settings(), str(self.path), self.store, backend=backend)
        for _ in range(times):
            with self.assertRaises(AgentError):
                service.call("analyst", {})
        return service

    def test_calls_that_failed_before_any_usage_do_not_pause_a_capped_run(self):
        class TimesOut:
            def call(self, *args):
                raise ModelError("Claude Code timed out")
        service = self.failing(TimesOut(), 4)
        self.assertEqual((service.count, service.unpriced), (4, 0))      # counted as calls, not as calls without a price
        self.assertIsNone(service.available())
        resumed = Agents(self.settings(), str(self.path), self.store, backend=TimesOut())
        self.assertEqual((resumed.count, resumed.unpriced), (4, 0))      # and the same when read back from the log
        self.assertIsNone(resumed.available())

    def test_a_failed_call_that_used_tokens_without_a_cost_still_counts(self):
        class BilledThenFailed:
            def call(self, *args):
                error = ModelError("failed after generating")
                error.usage = {"input_tokens": 40, "output_tokens": 3, "cost_usd": None, "model": "unlisted"}
                raise error
        service = self.failing(BilledThenFailed(), 3)
        self.assertEqual(service.unpriced, 3)
        self.assertIn("reports no cost", service.available())

    def test_an_answer_that_did_not_fit_the_format_counts_when_the_backend_named_a_model(self):
        class AnsweredBadly:
            def call(self, *args):
                return {"not": "the analyst's format"}, {"cost_usd": None, "model": "unlisted"}
        service = self.failing(AnsweredBadly(), 3)
        self.assertEqual(service.unpriced, 3)                            # it was answered, so it was paid for
        self.assertIn("reports no cost", service.available())


# --- 2 -------------------------------------------------------------------------------------------
class PeriodStart(Scratch):
    def periods(self, c):
        return [e for e in c.store.read("ledger") if e.get("kind") == "period"]

    def test_a_period_is_not_begun_while_no_slot_is_free_for_a_reference_fit(self):
        c = self.controller()
        c.settings["_period"] = 1
        c.settings["evaluation"]["leaders_refit"] = 2
        c.state["screen"] = {"0.5": {"R1": .5}}
        for r in (row(1, .5, purpose="baseline"), row(2, .65), row(3, .6)):
            c.store.append("runs", r)

        c.settings["budget"]["evaluations"] = 3              # all spent: no slot for even one leader
        c.housekeeping(c.view())
        self.assertEqual((c.pending, c.state["period"], self.periods(c)), ([], 0, []))
        self.assertEqual(c.state["screen"], {})              # the pools of the old length are dropped at once

        c.store.append("runs", row(4, .9))                   # a design of the old length finishes meanwhile, the best
        c.state["screen"] = {"0.5": {"R9": .4}}              # and a design of the new length has been screened
        c.settings["budget"]["evaluations"] = 4
        c.housekeeping(c.view())
        self.assertEqual((c.pending, c.state["period"], self.periods(c)), ([], 0, []))
        self.assertEqual(c.state["screen"], {"0.5": {"R9": .4}})

        c.settings["budget"]["evaluations"] = 7              # the person raises the budget
        c.housekeeping(c.view())
        began, = self.periods(c)
        self.assertEqual(began["leaders"], ["C4", "C2"])     # the leaders as they stand now, not as they stood
        self.assertEqual([r["candidate"] for r in c.pending], ["C4", "C2"])
        self.assertEqual(c.state["period"], 1)
        self.assertEqual(c.state["screen"], {"0.5": {"R9": .4}})    # what the new length has gathered is kept
        c.housekeeping(c.view())
        self.assertEqual(len(self.periods(c)), 1)            # begun once

    def test_a_period_with_no_earlier_design_begins_at_once(self):
        c = self.controller()
        c.settings["_period"] = 1
        c.settings["budget"]["evaluations"] = 0
        c.housekeeping(c.view())
        began, = self.periods(c)
        self.assertEqual((began["leaders"], c.state["period"]), ([], 1))


# --- 3 -------------------------------------------------------------------------------------------
class LimitedFigures(Scratch):
    limits = {"latency": {"max": 10}}

    def setUp(self):
        super().setUp()
        self.c = self.controller()

    def result(self, latency):
        return self.finish({"valid": True, "score": .5, "diagnostics": {"latency": latency}}, self.limits)

    def test_a_non_finite_figure_rejects_its_design_and_does_not_pause_the_search(self):
        for value in (float("nan"), float("inf")):
            with self.subTest(value=value):
                p = self.result(value)
                self.assertEqual(p["status"], "invalid")
                self.assertTrue(p["rejected"] and "not a finite number in this design's result" in p["reason"])
                self.assertEqual(self.c.unmeasured, [])
        self.assertEqual(self.result(9)["status"], "done")

    def test_non_finite_figures_in_a_row_pause_the_search_as_an_adapter_fault(self):
        for _ in range(controller_module.NOT_FINITE - 1):
            self.result(float("nan"))
        self.assertEqual(self.c.unmeasured, [])
        self.result(9)                                       # a finite value in between: the adapter does measure it
        for _ in range(controller_module.NOT_FINITE - 1):
            self.result(float("nan"))
        self.assertEqual(self.c.unmeasured, [])
        p = self.result(float("nan"))                        # the third in a row
        self.assertEqual((p["status"], self.c.unmeasured), ("invalid", ["latency"]))
        self.assertIn("cannot be checked without a finite numeric measurement", p["reason"])

    def test_the_pause_holds_when_a_progress_line_had_already_rejected_the_design(self):
        c = self.c
        c.settings["limits"] = self.limits
        for i in range(controller_module.NOT_FINITE):
            r = row(len(c.view().runs) + 1, 0)
            r["performance"] = {"status": "queued"}
            r["rejecting"] = "latency needs a finite numeric measurement"      # as watch_limits leaves it
            c.store.append("runs", r)
            c.finish(r, {"state": "ended", "exit": 0},
                     result={"valid": True, "score": .5, "diagnostics": {"latency": float("nan")}})
            self.assertEqual(c.unmeasured, ["latency"] if i == controller_module.NOT_FINITE - 1 else [])

    def test_a_missing_figure_is_not_hidden_by_a_non_finite_one(self):
        limits = {"latency": {"max": 10}, "parameters": {"max": 100}}
        p = self.finish({"valid": True, "score": .5, "diagnostics": {"latency": float("nan")}}, limits)
        self.assertEqual((p["status"], self.c.unmeasured), ("invalid", ["parameters"]))
        self.assertIn("the limit on parameters cannot be checked", p["reason"])

    def test_non_finite_is_judged_on_the_value_the_limit_would_use(self):
        for result, broken in (
                ({"diagnostics": {"examples_per_s": float("nan")}}, ["examples_per_s"]),          # the only source
                ({"diagnostics": {"parameters": 5e6}, "parameters": float("nan")}, []),             # a usable one exists
                ({"inference_speed": {"examples_per_s": float("inf")}}, ["examples_per_s"]),
                ({"diagnostics": {"hidden": {"latency": float("nan")}, "latency": "fast"}}, [])):  # not a number at all
            with self.subTest(result=result):
                self.assertEqual(Controller.not_finite(result), broken)

    def test_a_figure_the_adapter_does_not_report_still_pauses_the_search_at_once(self):
        for diagnostics in ({}, {"latency": None}, {"latency": "fast"}, {"latency": True}):
            with self.subTest(diagnostics=diagnostics):
                self.c.unmeasured = []
                p = self.finish({"valid": True, "score": .5, "diagnostics": diagnostics}, self.limits)
                self.assertEqual((p["status"], self.c.unmeasured), ("invalid", ["latency"]))


# --- 4 -------------------------------------------------------------------------------------------
class AskedReview(Scratch):
    def test_a_review_asked_for_while_draining_is_kept_until_the_run_goes_on(self):
        c = self.controller()
        c.state["review_now"] = ["writer"]
        c.draining = True                                    # `evoloop stop`: no calls are started
        with patch.object(c, "review") as review:
            c._review_if_due(c.view())
            review.assert_not_called()
            self.assertEqual(c.state["review_now"], ["writer"])          # not dropped
            c.draining = False                               # the run goes on
            c._review_if_due(c.view())
        review.assert_called_once()
        self.assertEqual(review.call_args.args[1:], ("asked for by the person", ["writer"]))
        self.assertTrue(review.call_args.kwargs["asked"])
        self.assertNotIn("review_now", c.state)

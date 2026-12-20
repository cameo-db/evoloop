"""Offline regressions for forecasts made while other evaluations are running."""
from unittest.mock import patch

from evoloop import report, strategist
from test_core import Scratch, row, view_of


class StrategyForecasts(Scratch):
    def meeting(self, c, view, horizon=2):
        c.settings["strategist"].update(mode="act", horizon=horizon)
        decision = {"action": "stay", "args": {}, "expects": {"gain": 3, "within": horizon}}
        with patch.object(c.agents, "call", return_value={"_call": "A1", "decisions": [decision]}) as call:
            result, = strategist.meet(c.store, c.agents, view, c.settings, "fixture")
        context = call.call_args.args[1]
        self.assertEqual(context["forecast_horizon"], horizon)
        self.assertEqual(result["forecast_reference"]["score"], (context["facts"]["best"] or {}).get("score"))
        return result

    def test_delayed_reply_and_changed_horizon(self):
        c = self.controller()
        c.store.append("runs", row(1, .60, purpose="baseline"))
        c.store.append("runs", row(2, .64))
        decision = self.meeting(c, c.view())
        c.store.append("runs", row(3, .74))  # finished while the agent was thinking
        c.settings["strategist"]["horizon"] = 1
        entry = c.record(decision, {}, status="applied")
        self.assertEqual((entry["best_before"], entry["at_designs"]), (.74, 2))
        ref = entry["forecast_reference"]
        self.assertEqual((ref["score"], ref["designs"], ref["horizon"]), (.64, 1, 2))
        self.assertIsNone(strategist.score(c.view(), entry, 1))
        c.store.append("runs", row(4, .71))
        c.store.append("runs", row(5, .99))  # outside the original window
        c.strategy_turn(c.view(), room=False)
        outcome = c.store.merged("ledger")[entry["id"]]["outcome"]
        self.assertEqual((outcome["gain"], outcome["expected"], outcome["through"]), (10, 3, "R4"))
        self.assertEqual((outcome["designs"], outcome["basis"]), (2, "forecast"))
        text = "\n".join(report.lines(c, c.view()))
        self.assertIn("| decision at evaluation | forecast after designs | through run |", text)
        self.assertIn("| %s | 3 | 1 | R4 | stay |" % entry["id"], text)

    def test_late_approval_keeps_the_original_forecast(self):
        c = self.controller()
        c.store.append("runs", row(1, .60))
        decision = self.meeting(c, c.view())
        proposed = c.record(decision, {}, status="proposed")
        c.store.append("runs", row(2, .61))
        c.store.append("runs", row(3, .67))
        c.store.append("runs", row(4, .80))
        c.answer(proposed["id"], True, "reviewer", "proceed")
        approved = c.store.merged("ledger")[proposed["id"]]
        self.assertEqual(approved["status"], "approved")
        self.assertEqual((approved["best_before"], approved["at_designs"]), (.80, 4))
        self.assertEqual(approved["at_evaluations"], 4)
        self.assertEqual(approved["forecast_reference"], proposed["forecast_reference"])
        self.assertEqual(approved["outcome"]["gain"], 7)

    def test_cached_results_anchor_forecasts_without_advancing_the_evaluation_count(self):
        c = self.controller()
        c.store.append("runs", dict(row(1, .60, purpose="baseline"), charge=0.0))
        c.store.append("runs", dict(row(2, .65, purpose="import"), charge=0.0))
        decision = self.meeting(c, c.view())
        proposed = c.record(decision, {}, status="proposed")
        self.assertEqual(proposed["forecast_reference"]["score"], .65)
        self.assertEqual(proposed["at_evaluations"], 0)
        # An ordinary re-fitted import and a partial fit each advance the count once.
        c.store.append("runs", row(3, .66, purpose="import"))
        c.store.append("runs", dict(row(4, .62, status="stopped_early"), charge=.25))
        c.store.append("runs", row(5, None, status="failed"))
        c.answer(proposed["id"], True, "reviewer", "proceed")
        approved = c.store.merged("ledger")[proposed["id"]]
        self.assertEqual(approved["at_evaluations"], 2)
        self.assertEqual(c.store.read("ledger")[-1]["at_evaluations"], 2)
        self.assertEqual(c.view().charged(), 1.25)

    def test_last_reply_without_another_controller_turn(self):
        c = self.controller()
        c.store.append("runs", row(1, .60))
        decision = self.meeting(c, c.view(), horizon=1)
        c.store.append("runs", row(2, .66))
        entry = c.record(decision, {}, status="applied")
        self.assertEqual(entry["outcome"]["gain"], 6)

    def test_minimization_rechecks_and_noise_at_the_forecast_cutoff(self):
        c = self.controller()
        first = row(1, .60, purpose="baseline")
        decision = self.meeting(c, view_of(first, direction="minimize"))
        later = view_of(first, row(2, .48), row(3, .56, cand=2, purpose="recheck"),
                        row(4, .01, status="stopped_early"), row(5, .58),
                        row(6, .01, cand=2, purpose="recheck"), direction="minimize")
        later.noise = .02
        outcome = strategist.score(later, decision, 1)
        self.assertEqual((outcome["through"], outcome["gain"]), ("R5", 8))
        self.assertTrue(outcome["raised_the_best"])

    def test_different_protocol_cannot_complete_a_forecast(self):
        c = self.controller()
        first = row(1, .60)
        decision = self.meeting(c, view_of(first), horizon=1)
        later = view_of(first, row(2, .80, period=1), row(3, .90, period=1), period=1)
        self.assertIsNone(strategist.score(later, decision, 1))

    def test_missing_reference_does_not_count_as_zero_gain(self):
        c = self.controller()
        partial = row(1, .60, status="stopped_early")
        decision = self.meeting(c, view_of(partial), horizon=1)
        self.assertIsNone(strategist.score(view_of(partial, row(2, .75)), decision, 1))

    def test_old_logs_use_the_saved_window_or_the_configured_fallback(self):
        earlier = {"t": 1.5, "best_before": .6, "expects": {"gain": 3, "within": 2}}
        view = view_of(row(1, .6), row(2, .7))
        self.assertIsNone(strategist.score(view, earlier, 1))
        for invalid in (None, 0, False, -3, "many"):
            earlier["expects"]["within"] = invalid
            self.assertEqual(strategist.score(view, earlier, 1)["gain"], 10)

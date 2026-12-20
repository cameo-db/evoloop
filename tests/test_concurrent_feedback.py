"""Regressions for asynchronous analysis and forecasts. All calls are local fixtures."""
from concurrent.futures import Future
from unittest.mock import patch

from evoloop import audit
from test_core import Scratch, row, view_of


class Feedback(Scratch):
    def test_failure_waits_for_more_results(self):
        c = self.controller()
        c.settings["harness"].update(level="standard", analyst_every=5)
        c.settings["budget"]["evaluations"] = 20
        c.settings["strategist"]["mode"] = "off"
        batch = [row(i, i / 10) for i in range(1, 6)]
        attempts = []

        def fail(fn, *args):
            self.assertIs(fn, audit.analyse)
            attempts.append(args[-1])
            result = Future()
            result.set_result(False)
            return result

        with patch.object(c.pool, "submit", side_effect=fail):
            for _ in range(5):
                c.housekeeping(view_of(*batch))
            self.assertEqual(attempts, [0])
            c.housekeeping(view_of(*batch, row(6, .6)))
            self.assertEqual(attempts, [0, 0])  # retry includes the previous, unprocessed batch

    def test_cached_parents_are_context_without_triggering_an_analyst_call(self):
        c = self.controller()
        c.settings["harness"].update(level="standard", analyst_every=2)
        c.settings["strategy"].update(mechanism="lineage")
        c.settings["strategist"]["mode"] = "off"
        cached = [dict(row(1, .81, purpose="baseline"), charge=0.0),
                  dict(row(2, .82, purpose="import"), charge=0.0)]
        new = [row(3, .71, purpose="import"), row(4, .72)]
        with patch.object(c.pool, "submit") as submit:
            c.housekeeping(view_of(*cached))
            c.housekeeping(view_of(*cached, new[0]))
            submit.assert_not_called()
            c.housekeeping(view_of(*cached, *new))
            submit.assert_called_once()
            fn, *args = submit.call_args.args
            self.assertIs(fn, audit.analyse)
            with patch.object(c.agents, "call", return_value={"lessons": []}) as backend:
                self.assertTrue(fn(*args))
            context = backend.call_args.args[1]
            self.assertEqual([r["run"] for r in context["results"]], ["R3", "R4"])
            self.assertEqual([r["run"] for r in context["leaderboard"] if r.get("cached")], ["R2", "R1"])
            # The persisted cursor still indexes every ended result from the previous release.
            self.assertEqual(c.state["analysed"], 4)
            with patch.object(c.agents, "call", return_value={"lessons": []}) as backend:
                old = view_of(*cached, *new, row(5, .73))
                audit.analyse(c.store, c.agents, c.designer, old, c.settings, 4)
            self.assertEqual([r["run"] for r in backend.call_args.args[1]["results"]], ["R5"])

    def test_parallel_job_does_not_change_reference(self):
        baseline = row(1, .6, purpose="baseline")
        contender = row(2, .8)
        later = row(3, .65)
        later["history"].update(forecast={"gain": 5, "probability_better": .8},
                                forecast_reference={"candidate": "C1", "score": .6})
        self.assertEqual(audit.forecasts(view_of(baseline, contender, later))[0]["gain"], 5.)
        later["history"]["forecast_reference"] = None
        self.assertEqual(audit.forecasts(view_of(baseline, contender, later)), [])

    def test_reference_uses_display_units_for_minimization(self):
        later = row(2, .5)
        later["history"].update(forecast={"gain": 10, "probability_better": .8},
                                forecast_reference={"candidate": "C1", "score": .6})
        self.assertEqual(audit.forecasts(view_of(row(1, .6), later, direction="minimize"))[0]["gain"], 10.)

    def test_codex_meeting_requires_a_fundable_forecast(self):
        c = self.controller()
        c.settings["agents"].update(backend="codex_cli", default_model="codex-default", fallbacks="off")
        c.settings["budget"]["model_calls"] = 12
        c.settings["strategist"].update(mode="act", every=7, horizon=5)
        c.settings["budget"]["evaluations"] = 24
        c.state["met_at"] = 14
        v = view_of(row(1, .5, purpose="baseline"), *(row(i, .5) for i in range(2, 23)))
        with patch.object(c.pool, "submit") as submit:
            c.strategy_turn(v, room=True)
            submit.assert_not_called()
            c.settings["budget"]["evaluations"] = 27
            c.strategy_turn(v, room=True)
            submit.assert_called_once()

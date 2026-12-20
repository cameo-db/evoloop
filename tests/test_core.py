"""Local core regressions. The fake model never starts a CLI or contacts a service."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from evoloop import audit, form, jobs, report, schedule, strategist, study
from evoloop.agents import Agents, AgentsUnavailable
from evoloop.controller import Controller
from evoloop.design import Designer
from evoloop.model.base import ModelClient, QuotaExhausted, make_client, validate
from evoloop.store import Store, View
from evoloop.strategies import signature, specialist
from evoloop.strategies.pareto import fronts
from evoloop.strategies.lineage import Lineage


def row(i, score, *, period=0, cand=None, purpose="search", status="done", latency=20, ended=None):
    cand = cand or i
    return dict(id=f"R{i}", candidate=f"C{cand}", purpose=purpose, period=period, seed=0,
                history=dict(lineage=f"L{cand}", mode="local" if purpose == "search" else "new",
                             move="edit" if purpose == "search" else purpose),
                key=f"key{cand}", model=f"M{cand}", recipe="T1", settings={},
                t=i, ended=ended if ended is not None else i, allowance=10 + period,
                performance=dict(status=status, score=score, valid={"latency": latency},
                                 signature=[i, 0, -i]))


def view_of(*rows, period=0, direction="maximize"):
    return View({r["id"]: r for r in rows}, {}, {}, period=period, noise=.01, direction=direction)


class FakeWriter:
    def call(self, *args):
        return {"proposals": [{"name": "offline"}]}, {"model": "fake", "cost_usd": 0.0}


class Scratch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.store = Store(str(self.path / "scratch"))
        self.site = patch.dict("os.environ", {"EVOLOOP_SITE": "none"})
        self.site.start()
        self.addCleanup(self.site.stop)

    def controller(self):
        (self.path / "base").mkdir()
        (self.path / "base" / "model.py").write_text(
            "# EVOLVE-BLOCK-START name=compute kind=structure\nx=1\n# EVOLVE-BLOCK-END\n")
        brief = {"agents": {"backend": "stub"}, "harness": {"level": "minimal"},
                 "audit": {"reviews": "none"}, "objective": {"direction": "maximize"},
                 "evaluation": {"allowance": 1, "noise": .01}, "budget": {"evaluations": 4},
                 "compute": {"scheduler": "local", "gpus": 2, "gpus_per_job": 0}}
        (self.path / "brief.yaml").write_text(json.dumps(brief))
        c = Controller(str(self.path), "offline", agent_backend=FakeWriter())
        self.addCleanup(c.pool.shutdown)
        return c

    def finish(self, result, limits=None):
        c = self.c
        c.settings["limits"] = limits or {}
        r = row(len(c.view().runs) + 1, 0)
        r["performance"] = {"status": "queued"}
        c.store.append("runs", r)
        c.finish(r, {"state": "ended", "exit": 0}, result=result)
        return c.view().runs[r["id"]]["performance"]


class Selection(Scratch):
    def test_current_metrics_and_origin_are_distinct(self):
        v = view_of(row(1, .7, purpose="baseline", latency=100),
                    row(2, .9, period=1, cand=1, purpose="reference", latency=10),
                    row(3, .8, period=1, latency=20), period=1)
        s = {"strategy": {"second_metric": "latency", "second_direction": "minimize"},
             "evaluation": {"speciality_metrics": {"latency": "minimize"}}, "population": {"specialist_rate": 1}}
        self.assertEqual(v.run_of("C1")["id"], "R1")
        top = report.leaderboard(v, columns=["valid.latency"])[0]
        self.assertEqual((top["kind"], top["length"], top["valid.latency"]), ("baseline", 11, 10))
        self.assertEqual([x[0] for x in fronts(v, s)[0]], ["C1"])
        self.assertEqual(signature(v, "C1"), [2, 0, -2])
        self.assertEqual(specialist(v, ["C1", "C3"], s, random.Random(5)), "C1")
        self.assertEqual(Designer.summary(None, v, "C1")["valid"]["latency"], 10)
        self.assertEqual(study.build(self.controller(), v)["experiment"]["conclusions"]["best_run"], "R2")

    def test_tracking_warnings_use_current_measurements(self):
        baseline = row(1, .7, purpose="baseline")
        baseline["performance"]["valid"] = {"old": 1}
        v = view_of(baseline, row(2, .9, period=1, cand=1, purpose="reference"),
                    row(3, .8, period=1), row(4, .6, period=1), period=1)
        s = {"objective": {}, "evaluation": {"metrics": {"old": "old protocol", "latency": "current"}}}
        warnings = report.untracked(s, v)
        self.assertEqual(len(warnings), 1)
        self.assertIn("old", warnings[0])

    def test_provisional_then_full(self):
        v = view_of(row(1, .99, status="stopped_early", latency=1), row(2, .65, cand=1, latency=42))
        self.assertEqual(report.leaderboard(v, columns=["valid.latency"])[0]["valid.latency"], 42)
        self.assertEqual(v.best()["value"], .65)

    def test_partial_cannot_claim_a_win(self):
        v = view_of(row(1, .6, purpose="baseline"), row(2, .61), row(3, .99, status="stopped_early"),
                    row(4, .82), row(5, .9))
        self.assertEqual(v.best()["id"], "C5")
        self.assertEqual(schedule.credit(v)["local"]["raised"], 2)
        self.assertEqual(audit.scorecard(self.store, v)["by_move"]["edit"]["raised_the_best"], 2)
        self.assertEqual(strategist.since_gain(v), 0)
        self.assertEqual(v.charged(), 5.0)

    def test_first_improvement_counts_for_minimization(self):
        v = view_of(row(1, 50, purpose="baseline"), row(2, 30), row(3, 70), direction="minimize")
        self.assertEqual(schedule.credit(v)["local"]["raised"], 1)
        self.assertEqual(audit.scorecard(self.store, v)["by_move"]["edit"]["raised_the_best"], 1)

    def test_credit_follows_finish_order_and_noise(self):
        v = view_of(row(1, .5, purpose="baseline"), row(2, .8, ended=4),
                    row(3, .9, ended=2), row(4, .907, ended=3), row(5, .914, ended=5))
        credit = schedule.credit(v)["local"]
        self.assertEqual(credit["raised"], 1)
        self.assertAlmostEqual(credit["gain"], 40.)
        self.assertEqual(audit.scorecard(self.store, v)["by_move"]["edit"]["raised_the_best"], 1)

    def test_recheck_moves_the_score_to_beat(self):
        v = view_of(row(1, .50, purpose="baseline"), row(2, .8),
                    row(3, .4, purpose="recheck", cand=2), row(4, .7))
        self.assertEqual(schedule.credit(v)["local"]["raised"], 2)
        self.assertEqual(audit.scorecard(self.store, v)["by_move"]["edit"]["raised_the_best"], 2)

    def test_deserialized_bad_scores_are_ineligible(self):
        v = view_of(row(1, float("nan")), row(2, float("inf")), row(3, True), row(4, .3))
        self.assertEqual([x["id"] for x in v.scored()], ["C4"])

    def test_tied_forecasts(self):
        self.assertIsNone(audit.spearman([(1., i) for i in range(5)]))
        self.assertEqual(audit.spearman(list(zip([1, 1, 2, 3, 3], [1, 2, 3, 4, 5]))), .949)


    def test_only_search_moves_receive_gain(self):
        edit = row(2, .7)
        edit["history"].update(lineage="L1", parent="R1")
        v = view_of(row(1, .5, purpose="baseline"), edit)
        modes = schedule.credit(v)
        self.assertAlmostEqual(modes["local"]["gain"], 20)
        self.assertEqual(modes["new"]["gain"], 0)

    def test_manual_retirement_survives_an_empty_active_pool(self):
        v = view_of(row(1, .7))
        s = form.resolve({"budget": {"evaluations": 10}})[0]
        s["_lineages"] = {"L1": {"to": "retired", "t": 2}}
        decision = Lineage().choose(v, "local", s, random.Random(0))
        self.assertEqual(decision["parents"], [])
        self.assertEqual(decision["mode"], "new")

    def test_local_quota_restarts_each_phase(self):
        s = form.resolve({"budget": {"evaluations": 10}, "population": {"trial_runs": 1, "quota": .4},
                          "schedule": {"phases": [{"until": .5, "new": 1}, {"until": 1, "local": 1}]}})[0]
        runs = [row(i, .9 if i <= 4 else .8) for i in range(1, 7)]
        for i, r in enumerate(runs, 1):
            r["history"].update(lineage="L1" if i <= 4 else "L2", phase=0 if i <= 5 else 1)
        decision = Lineage().choose(view_of(*runs), "local", s, random.Random(0))
        self.assertEqual(decision["lineage"], "L1")

    def test_gain_replay_matches_prefix_leaderboards(self):
        rng = random.Random(567)
        for direction in ("maximize", "minimize"):
            runs = []
            previous = None
            expected = {}
            for i in range(1, 80):
                r = row(i, rng.uniform(-3, 3), cand=rng.randint(1, 8))
                runs.append(r)
                current = view_of(*runs, direction=direction).best()["value"]
                expected[r["id"]] = current - previous if previous is not None and current > previous + .01 else 0
                previous = current
            self.assertEqual(view_of(*runs, direction=direction).gains(), expected)


class BudgetAndRecovery(Scratch):
    def test_one_call_left_with_two_workers(self):
        gate = threading.Barrier(2, timeout=5)

        class Context(dict):
            def get(self, k, *args):
                if k == "budget_used":
                    gate.wait()  # Both workers have passed the initial availability check.
                return super().get(k, *args)

        s = form.resolve({"agents": {"backend": "stub", "max_concurrent_calls": 2,
                                     "writer_mix": [{"model": "foo", "share": 1}]},
                          "budget": {"model_calls": 1}})[0]
        a = Agents(s, str(self.path), self.store, backend=FakeWriter())

        def trial(_):
            try:
                return a.call("writer", Context())["_call"]
            except AgentsUnavailable:
                return None

        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(trial, range(2)))
        self.assertEqual(replies.count("A1"), 1)
        self.assertEqual(replies.count(None), 1)
        self.assertEqual((a.count, len(self.store.read("calls")), a.mixed["foo"]), (1, 1, 1))

    def test_restart_does_not_reuse_a_reply_id(self):
        self.store.append("calls", {"id": "A2", "cost_usd": 0})
        s = form.resolve({"agents": {"backend": "stub"}})[0]
        a = Agents(s, str(self.path), self.store, backend=FakeWriter())
        self.assertEqual(a.call("writer", {})["_call"], "A3")
        self.assertEqual(a.count, 2)

    def test_unpriced_guard_survives_resume(self):
        for i in range(3):
            self.store.append("calls", {"id": f"A{i+1}", "cost_usd": None, "model": "unknown"})
        s = form.resolve({"agents": {"backend": "claude_code"}, "budget": {"model_dollars": 2}})[0]
        a = Agents(s, str(self.path), self.store, backend=FakeWriter())
        self.assertIsNotNone(a.available())
        self.assertEqual(a.unpriced, 3)

    def test_quota_refusal_releases_reservation(self):
        class Refused:
            def call(self, *args):
                raise QuotaExhausted("test quota", time.time() + 10)

        s = form.resolve({"agents": {"backend": "stub", "writer_mix": [{"model": "foo", "share": 1}]},
                          "budget": {"model_calls": 1}})[0]
        a = Agents(s, str(self.path), self.store, backend=Refused())
        with self.assertRaises(AgentsUnavailable):
            a.call("writer", {})
        self.assertEqual((a.count, a.client.calls_used, sum(a.mixed.values())), (0, 0, 0))
        self.assertEqual(self.store.read("calls"), [])

    def test_truncated_json_and_utf8_are_isolated(self):
        for stream, tail in (("a", b'{"id":"R2","x":'), ("b", b'{"id":"R2","x":"\xf0\x9f')):
            self.store.append(stream, {"id": "R1"})
            with open(self.store.path(stream), "ab") as f:
                f.write(tail)
            reopened = Store(self.store.dir)
            reopened.append(stream, {"id": "R3"})
            self.assertEqual(list(reopened.merged(stream)), ["R1", "R3"])
            self.assertIn(tail, Path(reopened.path(stream)).read_bytes())

    def test_intact_record_without_newline_survives(self):
        Path(self.store.path("a")).write_text('{"id":"R1"}')
        self.store.append("a", {"id": "R2"})
        self.assertEqual(list(self.store.merged("a")), ["R1", "R2"])

    def test_last_slot_cannot_fund_a_refit_and_another_design(self):
        c = self.controller()
        c.settings["budget"]["evaluations"] = 3
        c.settings["_period"] = 1
        c.settings["evaluation"]["leaders_refit"] = 4
        c.state["screen"] = {"0.5": {"R1": .5}}
        for r in (row(1, .5, purpose="baseline"), row(2, .65)):
            c.store.append("runs", r)
        c.housekeeping(c.view())
        self.assertEqual(len(c.pending), 1)
        self.assertEqual(c.pending[0]["candidate"], "C2")
        self.assertEqual(c.state["screen"], {})
        self.assertEqual(c.store.read("ledger")[-1]["leaders"], ["C2"])

    def test_recheck_counts_before_dispatch(self):
        c = self.controller()
        c.settings["budget"]["evaluations"] = 2
        c.settings["evaluation"]["recheck_every"] = 1
        c.store.append("runs", row(1, .5, purpose="baseline"))
        with patch.object(c, "refresh"), patch.object(c, "submit") as submit, \
                patch.object(c.writers, "write", return_value={"refuse": "unexpected dispatch"}):
            c.turn()
        self.assertEqual(submit.call_count, 1)
        self.assertFalse(c.writers)

    def test_failed_evaluations_count_toward_phase(self):
        c = self.controller()
        c.settings["budget"].update(evaluations=4, max_uncounted_failures=1, max_uncounted_rejections=0)
        bad = row(4, None, status="invalid")
        bad["performance"]["rejected"] = True
        v = view_of(row(1, .1), row(2, None, status="failed"), row(3, None, status="failed"), bad)
        self.assertEqual(c.spent(v), 3)
        self.assertEqual(schedule.fraction_used(v, c.settings), .75)

    def test_terminal_call_cap_is_not_a_pause(self):
        c = self.controller()
        c.settings["budget"]["model_calls"] = 1
        c.agents.count = 1
        v = view_of(row(1, .1))
        self.assertIsNotNone(report.snapshot(c, v, "paused: no calls")["agents"]["blocked"])
        self.assertIsNone(report.snapshot(c, v, "the budget of 1 evaluations is spent")["agents"]["blocked"])


    def test_waiting_call_observes_quota_pause(self):
        # A waiting thread must check the pause *after* obtaining its slot.
        entered, release = threading.Event(), threading.Event()
        attempts = []

        class Gate:
            def __enter__(self):
                entered.set()
                if not release.wait(timeout=4):
                    raise TimeoutError("no release")

            def __exit__(self, *args):
                pass

        class Backend:
            def call(self, *args):
                attempts.append(1)
                return {}, {}

        client = ModelClient(Backend())
        with patch.object(client, "_slots", Gate()), ThreadPoolExecutor(1) as pool:
            queued = pool.submit(client.complete, "writer", "", "", {})
            self.assertTrue(entered.wait(timeout=4))
            client.pause(QuotaExhausted("test", time.time() + 10))
            release.set()
            with self.assertRaises(QuotaExhausted):
                queued.result(timeout=4)
        self.assertEqual((attempts, client.calls_used), ([], 0))

    def test_pending_jobs_obey_reduced_budget(self):
        c = self.controller()
        c.settings["budget"]["evaluations"] = 1
        c.code_checked = time.time()
        for i in (1, 2):
            c.queue(row(i, None, status="designed"))
        with patch.object(c, "submit") as submit:
            c.start(c.view())
        self.assertEqual(submit.call_count, 1)
        self.assertEqual(len(c.pending), 1)
        c.update("R1", performance={"status": "done", "score": .3})
        self.assertIn("budget", c.finished(c.view()))

    def test_fractional_remainder_cannot_fund_a_full_job(self):
        c = self.controller()
        c.settings["budget"]["evaluations"] = 2
        c.code_checked = time.time()
        v = view_of(row(1, .4), dict(row(2, .9, status="stopped_early"), charge=.5))
        with patch.object(c.writers, "write", return_value={"refuse": "unexpected dispatch"}):
            c.start(v)
        self.assertFalse(c.writers)
        self.assertIn("0.5", c.finished(v))
        self.assertEqual(c.spent(v), 1.5)

    def test_two_partial_savings_can_fund_a_full_job(self):
        c = self.controller()
        c.settings["budget"]["evaluations"] = 2
        c.code_checked = time.time()
        v = view_of(*(dict(row(i, .4, status="stopped_early"), charge=.5) for i in (1, 2)))
        with patch.object(c.writers, "write", return_value={"refuse": "test fixture"}):
            c.start(v)
        self.assertEqual(len(c.writers), 1)
        self.assertIsNone(c.finished(v))

    def test_no_dispatch_after_deadline(self):
        c = self.controller()
        c.settings["budget"]["wall_clock_hours"] = .001
        c.started -= 30
        c.queue(row(1, None, status="designed"))
        with patch.object(c, "refresh"), patch.object(c, "submit") as submit:
            reason = c.turn()
        submit.assert_not_called()
        self.assertIn("wall-clock", reason)

    def test_screening_ignores_other_periods_and_handles_an_empty_pool(self):
        c = self.controller()
        c.settings["evaluation"].update(screen_fraction=.5, screen_keep=.5, screen_min_pool=0)
        new = row(1, None, status="running", period=1)
        new["history"]["mode"] = "new"
        v = view_of(new, period=1)
        with patch.object(jobs, "read_progress", return_value=[{"step": 20, "metric": .5}]):
            c.screen(dict(new, period=0), v)
            self.assertEqual(c.state["screen"], {})
            c.screen(new, v)
            self.assertEqual(c.state["screen"]["0.5"], {"R1": .5})

    def test_builtin_stub_client_factory(self):
        cfg = SimpleNamespace(model=SimpleNamespace(backend="stub", stub_module=None,
                                                   max_concurrent_calls=1, max_retries=0),
                              budget=SimpleNamespace(max_model_calls=1))
        client = make_client(cfg)
        self.assertEqual(client.complete("analyst", "", "", {})["lessons"], [])
        self.assertTrue(client.exhausted())


class Validation(Scratch):
    def setUp(self):
        super().setUp()
        self.c = self.controller()

    def test_limits_require_finite_numbers(self):
        limits = {"latency": {"max": 10}}
        for value, expected in ((9, "done"), (11, "invalid"), (float("nan"), "invalid"),
                                (float("-inf"), "invalid"), (True, "invalid"), (None, "invalid")):
            with self.subTest(value=value):
                p = self.finish({"valid": True, "score": .5, "diagnostics": {"latency": value}}, limits)
                self.assertEqual(p["status"], expected)

    def test_numeric_score_and_boolean_validity(self):
        for valid, score in ((True, True), (True, float("nan")), (True, float("inf")), ("false", .5)):
            with self.subTest(valid=valid, score=score):
                p = self.finish({"valid": valid, "score": score})
                self.assertEqual(p["status"], "failed")
                self.assertNotIn("no result.json", p["reason"])

    def test_top_level_and_nested_adapter_errors(self):
        for result in ({"valid": False, "error": "bad input"}, {"valid": False, "diagnostics": {"error": "bad input"}}):
            self.assertEqual(self.finish(result)["reason"], "bad input")

    def test_progress_with_bad_step_or_metric_is_not_a_screen_result(self):
        rows = [{"step": "bad", "metric": 7}, {"step": 1, "metric": float("nan")}, {"step": 3, "metric": .92}]
        (self.path / "progress.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
        self.assertEqual(jobs.read_progress(str(self.path)), rows[-1:])

    def test_config_rejects_bad_values_without_crashing(self):
        for key, value in (("limits", {"latency": {"max": float("nan")}}), ("limits", {"size": {"min": 2, "max": 1}}),
                           ("budget.evaluations", float("inf")), ("compute.max_waiting", 0),
                           ("agents.max_concurrent_calls", 0), ("schedule.phases", [{"until": 1, "new": "oops"}])):
            with self.subTest(key=key):
                self.assertTrue(form.check_value(key, value))
        self.assertIsNone(form.check_value("audit.reviews", [.25, .5]))

    def test_bad_agent_json_cannot_pass_closed_schemas(self):
        self.assertTrue(validate({"unexpected": 1}, {"type": "object", "additionalProperties": False}))
        self.assertTrue(validate(float("nan"), {"type": "number"}))

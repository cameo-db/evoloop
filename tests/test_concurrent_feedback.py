"""Regressions for asynchronous analysis and forecasts. All calls are local fixtures."""
from concurrent.futures import Future, ThreadPoolExecutor
from unittest.mock import patch

from evoloop import audit, strategist
from evoloop.agents import AgentError, AgentsUnavailable
from evoloop.controller import Controller
from test_core import Scratch, row, view_of


class Feedback(Scratch):
    def test_all_providers_give_reviewing_agents_the_task_and_recent_evidence(self):
        c = self.controller()
        (self.path / "task.md").write_text("Use only the supplied inputs.", encoding="utf-8")
        c.store.append("runs", row(1, .5))
        c.store.append("knowledge", {"id": "K1", "statement": "The smaller model was faster."})
        c.settings["agents"]["fallbacks"] = "off"
        c.settings["budget"]["model_calls"] = 10
        for backend in ("claude_code", "anthropic_api", "codex_cli", "antigravity_cli"):
            c.settings["agents"]["backend"] = backend
            with patch.object(c.agents.client, "complete_with_usage",
                              side_effect=[({"lessons": []}, {}), ({"decisions": []}, {})]) as model:
                c.agents.call("analyst", {})
                strategist.meet(c.store, c.agents, c.view(), c.settings, "review")
                analyst, strategy = [call.args[-1] for call in model.call_args_list]
                self.assertEqual(analyst["task"], "Use only the supplied inputs.")
                self.assertEqual(strategy["task"], analyst["task"])
                self.assertEqual(strategy["leading_changes"][0]["candidate"], "C1")
                self.assertEqual(strategy["lessons"][0]["id"], "K1")

    def test_failed_final_analysis_is_retried_once_after_a_new_result(self):
        c = self.controller()
        batch = [dict(row(i, .8, purpose="import"), charge=0.) for i in range(1, 11)]
        batch.extend(row(i, .6) for i in range(11, 16))
        for run in batch:
            c.store.append("runs", run)
        c.state["analysed"] = len(batch)
        fault = Future()
        fault.set_result(False)
        c.side = [("analyst", fault, 0)]
        with patch.object(c, "begin"), patch.object(c, "turn", return_value="interrupted"):
            c.run()
        resumed = Controller(c.folder, c.name)
        self.addCleanup(resumed.pool.shutdown)
        self.assertEqual((resumed.state["analysed"], resumed.state["analysis_failed_at"]), (0, 15))
        resumed.settings["harness"].update(level="standard", analyst_every=5)
        resumed.settings["strategist"]["mode"] = "off"
        with patch.object(resumed.pool, "submit", return_value=Future()) as submit:
            resumed.housekeeping(resumed.view())
            submit.assert_not_called()
            resumed.store.append("runs", row(16, .65))
            resumed.housekeeping(resumed.view())
            resumed.housekeeping(resumed.view())
            submit.assert_called_once()
            self.assertIs(submit.call_args.args[0], audit.analyse)
            self.assertEqual(submit.call_args.args[-1], 0)

    def test_shutdown_distinguishes_cancelled_failed_and_still_running_analyses(self):
        c = self.controller()
        for state in ("queued", "raised", "running", "success"):
            with self.subTest(state=state):
                c.state["analysed"] = 15
                future = Future()
                if state == "running":
                    future.set_running_or_notify_cancel()
                elif state == "raised":
                    future.set_exception(RuntimeError("offline"))
                elif state == "success":
                    future.set_result(True)
                c._finish_analysis(future, 10, timeout=0)
                self.assertEqual(future.cancelled(), state == "queued")
                self.assertEqual(c.state["analysed"], 10 if state in ("queued", "raised") else 15)

    def test_late_analysis_finishes_after_shutdown_without_losing_or_duplicating_a_batch(self):
        c = self.controller()
        for success in (False, True):
            with self.subTest(success=success):
                c.state["analysed"] = 15
                future = Future()
                future.set_running_or_notify_cancel()
                c._finish_analysis(future, 10, timeout=0)
                # A resumed controller cannot assume that the previous worker failed.
                resumed = Controller(c.folder, c.name)
                self.addCleanup(resumed.pool.shutdown)
                resumed.state = dict(c.state)
                resumed.housekeeping(resumed.view())
                self.assertEqual(resumed.state["analysed"], 15)
                future.set_result(success)
                resumed.housekeeping(resumed.view())
                self.assertEqual(resumed.state["analysed"], 15 if success else 10)
                self.assertNotIn("pending_analysis", resumed.state)

    def test_dead_analyst_cannot_block_a_resumed_run(self):
        c = self.controller()
        c.state.update(analysed=15, pending_analysis={"id": "lost", "since": 10, "deadline": 0})
        c.store.append("analysis_receipts", {"id": "older", "success": True})
        c.housekeeping(c.view())
        self.assertNotIn("pending_analysis", c.state)
        self.assertEqual((c.state["analysed"], c.state["analysis_failed_at"]), (10, 15))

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

    def test_refused_meeting_is_due_on_resume_without_polling_the_provider(self):
        folder = self.controller().folder

        def controller(name):
            c = Controller(folder, name)
            self.addCleanup(c.pool.shutdown)
            c.settings["budget"]["evaluations"] = 20
            c.settings["strategist"].update(mode="act", every=4, horizon=3)
            return c

        for stage in ("collect", "shutdown"):
            with self.subTest(stage=stage):
                c = controller(stage)
                for i in range(1, 9):
                    c.store.append("runs", row(i, .5))
                c.state["met_at"] = 4
                with patch.object(c.agents, "call", side_effect=AgentsUnavailable("reserved elsewhere")) as call:
                    c.strategy_turn(c.view(), room=True)
                    c.side[0][1].exception(timeout=5)
                    if stage == "collect":
                        for _ in range(3):
                            c.strategy_turn(c.view(), room=True)
                        self.assertFalse(c.side)
                        c._save_state()
                    else:
                        with patch.object(c, "begin"), patch.object(c, "turn", return_value="interrupted"):
                            c.run()
                    call.assert_called_once()
                resumed = controller(stage)
                self.assertEqual(resumed.state["met_at"], 4)
                with patch.object(resumed.agents, "call", return_value={"decisions": []}) as call:
                    resumed.strategy_turn(resumed.view(), room=True)
                    resumed.side[0][1].result(timeout=5)
                    resumed.strategy_turn(resumed.view(), room=True)
                    self.assertFalse(resumed.side)
                    call.assert_called_once()
                    self.assertEqual(resumed.state["met_at"], 8)

    def test_charged_failure_and_empty_reply_consume_the_meeting(self):
        c = self.controller()
        for result in (AgentError("invalid reply", "A1"), {"decisions": []}):
            with self.subTest(result=result), patch.object(c.agents, "call", side_effect=[result]):
                self.assertEqual(strategist.meet(c.store, c.agents, c.view(), c.settings, "review"), [])

    def test_last_writer_waits_for_the_controller_to_apply_the_decision(self):
        c = self.controller()
        c.brief["agents"].update(backend="antigravity_cli", fallbacks="off")
        c.brief["budget"]["model_calls"] = 10
        c.brief["strategist"] = dict(mode="act", every=3, horizon=1)
        c.refresh()
        for i in range(1, 4):
            c.store.append("runs", row(i, .5))
        self._check_writer_waits(c, 3, ("claude_code", "anthropic_api", "codex_cli", "antigravity_cli"))

    def test_serial_writer_waits_for_a_direction_even_with_spare_evaluations(self):
        c = self.controller()
        c.brief["agents"]["max_concurrent_calls"] = 1
        c.brief["budget"]["evaluations"] = 12
        c.brief["strategist"] = dict(mode="act", every=4, horizon=3)
        c.brief["compute"]["max_running"] = 1
        c.refresh()
        for i in range(1, 5):
            c.store.append("runs", row(i, .5))
        self._check_writer_waits(c, 4, ("stub",))

    def _check_writer_waits(self, c, scored, backends):
        meeting = Future()
        c.side = [("strategist", meeting, 0)]
        c.state["met_at"] = scored
        view = c.view()
        with patch.object(c.pool, "submit") as write:
            for backend in backends:
                c.settings["agents"]["backend"] = backend
                self.assertIsNone(c.agents.available())
                c.start(view)
                write.assert_not_called()
                self.assertIsNone(c.finished(view))
            meeting.set_result([{"action": "direction", "args": {"text": "Try a smaller model."}}])
            c.start(view)  # The controller still has to apply the completed meeting.
            write.assert_not_called()
            self.assertIsNone(c.finished(view))
            c.strategy_turn(view, room=True)
            c.start(view)
            write.assert_called_once()
            self.assertIn("Try a smaller model.", [n["text"] for n in write.call_args.args[-1]["notes"]])

    def test_serial_writer_receives_lessons_written_by_the_preceding_analyst(self):
        c = self.controller()
        c.settings["agents"]["max_concurrent_calls"] = 1
        c.settings["compute"]["max_running"] = 1
        c.settings["harness"].update(level="standard", analyst_every=2)
        c.settings["strategist"]["mode"] = "off"
        view = view_of(row(1, .5, purpose="baseline"), row(2, .6))
        lesson = dict(statement="Smaller models ran faster.", status="tentative", evidence=["R2"])
        with ThreadPoolExecutor(max_workers=1) as pool, patch.object(c, "pool", pool), \
                patch.object(c.agents, "call", side_effect=[{"lessons": [lesson]}, {"proposals": []}]) as call:
            c.housekeeping(view)
            c.start(view)
            c.writers.active[0].future.result(timeout=5)
            analyst, writer = call.call_args_list
            self.assertEqual((analyst.args[0], writer.args[0]), ("analyst", "writer"))
            self.assertEqual(writer.args[1]["lessons"][0]["statement"], lesson["statement"])

    def test_cli_meeting_leaves_spare_capacity_and_releases_slots_on_failure(self):
        c = self.controller()
        c.settings["agents"].update(backend="antigravity_cli", fallbacks="off", max_concurrent_calls=2)
        c.settings["budget"].update(evaluations=4, model_calls=10)
        c.settings["strategist"].update(mode="act", horizon=2)
        c.store.append("runs", row(1, .5))
        meeting = Future()
        c.side = [("strategist", meeting, 0)]
        with patch.object(c.pool, "submit") as write:
            c.start(c.view())
            write.assert_called_once()
            meeting.set_exception(RuntimeError("offline"))
            c.strategy_turn(c.view(), room=False)
            self.assertFalse(c.side)
            c.start(c.view())
            self.assertEqual(write.call_count, 2)

    def test_active_meeting_requires_a_fundable_forecast(self):
        c = self.controller()
        c.settings["agents"].update(backend="codex_cli", default_model="codex-default", fallbacks="off")
        c.settings["budget"]["model_calls"] = 12
        c.settings["strategist"].update(mode="act", every=7, horizon=5)
        c.settings["budget"]["evaluations"] = 24
        c.state["met_at"] = 14
        v = view_of(row(1, .5, purpose="baseline"), *(row(i, .5) for i in range(2, 23)))
        with patch.object(c.pool, "submit") as submit:
            for backend in ("claude_code", "anthropic_api", "codex_cli", "antigravity_cli"):
                c.settings["agents"]["backend"] = backend
                c.strategy_turn(v, room=True)
                submit.assert_not_called()
            c.settings["budget"]["evaluations"] = 27
            c.strategy_turn(v, room=True)
            submit.assert_called_once()

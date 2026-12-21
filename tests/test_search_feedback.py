"""Offline regression cases for long searches, with no provider or CPU jobs."""
from concurrent.futures import Future
from unittest.mock import Mock, patch
from evoloop import audit
from evoloop.controller import Controller
from evoloop.model.codex_cli import role_schema
from evoloop.model.base import ModelError, QuotaExhausted
from test_core import Scratch, row, view_of


class SearchFeedback(Scratch):
    def test_analyst_sees_measured_run_ids_and_logs_previous_lessons(self):
        c = self.controller()
        v = view_of(row(1, .3, purpose="baseline"), row(3, .5, cand=2))
        c.store.append("knowledge", dict(id="K1", statement="example", status="tentative"))
        with patch.object(c.agents.client.backend, "call", return_value=({"lessons": []}, {})) as backend:
            audit.analyse(c.store, c.agents, c.designer, v, c.settings, 1)
        context = backend.call_args.args[-1]
        self.assertEqual(context["leaderboard"][0]["run"], "R3")
        self.assertEqual(context["leaderboard"][0]["candidate"], "C2")
        call, = c.store.read("calls")
        self.assertEqual(call["lessons_shown"], ["K1"])
        self.assertEqual(set(call["runs_shown"]), {"R3", "R1"})

    def test_support_requires_visible_scored_search_lineages(self):
        c = self.controller()
        v = view_of(row(1, .5, purpose="baseline"), row(2, .6), row(3, .7),
                    row(4, None, status="failed"), row(5, .8, period=1))
        examples = [["R1", "R2"], ["R2", "R4"], ["R2", "R5"], ["R2", "R3"],
                    ["R3", "R2", "R42"], ["R42"], [["R2"], "R2"]]
        reply = {"lessons": [dict(statement=str(i), status="supported", evidence=ids)
                             for i, ids in enumerate(examples)]}
        with patch.object(c.agents, "call", return_value=reply):
            audit.analyse(c.store, c.agents, c.designer, v, c.settings, 0)
        lessons = c.store.read("knowledge")
        self.assertTrue(all(l["status"] == "tentative" for l in lessons))
        self.assertTrue(all(l["evidence"] and "R42" not in l["evidence"] for l in lessons))
        self.assertEqual([l["evidence"] for l in lessons], examples[:4])

    def test_unknown_result_below_leaderboard_cannot_be_cited(self):
        c = self.controller()
        v = view_of(*(row(i, i/20) for i in range(1, 14)))
        lessons = [dict(statement="Unsupported", status="supported", evidence=["R1", "R2"]),
                   dict(statement="Mixed citations", status="tentative", evidence=["R1", "R13"])]
        with patch.object(c.agents, "call", return_value=dict(lessons=lessons)):
            audit.analyse(c.store, c.agents, c.designer, v, c.settings, 12)
        self.assertFalse(c.store.read("knowledge"))

    def test_hybrid_schema_asks_for_both_parents(self):
        schema = role_schema("writer", dict(request=dict(number_of_proposals=1, move="hybrid"),
                             blocks_you_may_change={"model": {}}, parents=[dict(candidate="C2"), dict(candidate="C9")]))
        proposal = schema["properties"]["proposals"]["items"]
        self.assertIn("parts_from", proposal["required"])
        self.assertEqual(proposal["properties"]["parts_from"]["required"], ["C2", "C9"])

    def test_writer_failure_has_a_traceable_id(self):
        c = self.controller()
        with patch.object(c.agents.client.backend, "call", side_effect=ModelError("offline")):
            req = c.designer.propose(dict(move="new_approach", context={}, by_code=False))
        self.assertEqual(req["call"], c.store.read("calls")[0]["id"])

    def test_refused_writer_preserves_the_order_on_resume(self):
        c = self.controller()
        c.order(dict(mode="new", instruction="Keep the intercept."), "Ada", "test")
        with patch.object(c.agents.client.backend, "call", side_effect=QuotaExhausted("offline")):
            c.start(c.view())
            c.writers.active[0].future.result(timeout=5)
            c.collect(c.view())
        self.assertEqual(c.agents.count, 0)
        c._save_state()
        resumed = Controller(c.folder, c.name, agent_backend=c.agents.client.backend)
        self.addCleanup(resumed.pool.shutdown)
        with patch.object(resumed.pool, "submit", return_value=Future()) as write:
            resumed.start(resumed.view())
            self.assertEqual(write.call_args.args[1]["instruction"], "Keep the intercept.")

    def test_concurrent_orders_only_consume_slots_that_were_used(self):
        c = self.controller()
        c.enact("S0", {"force": dict(mode="new", left=1)})
        c.order(dict(mode="new", count=2), "Ada", "test")
        first, second, third = Future(), Future(), Future()
        c.settings["compute"].update(gpus=3, max_running=3)
        with patch.object(c.writers, "one_new_at_a_time", return_value=False), \
                patch.object(c.pool, "submit", side_effect=[first, second, third]) as write:
            c.start(c.view())
            self.assertEqual([call.args[1]["forced_by"] for call in write.call_args_list], ["S1", "S1", "S0"])
        second.set_result(dict(refuse="charged failure", call="A1"))
        third.set_result(dict(refuse="no quota", agents_unavailable=True))
        c.collect(c.view())
        refused, = c.store.read("runs")
        self.assertEqual((refused["history"]["call"], refused["history"]["forced_by"]), ("A1", "S1"))
        c.order(dict(mode="new"), "Ada", "newer order")
        first.set_result(dict(refuse="no quota", agents_unavailable=True))
        c.collect(c.view())
        self.assertEqual([(o["decision"], o["left"]) for o in c.state["forced"]], [("S2", 1), ("S1", 1), ("S0", 1)])

    def test_finished_strategist_is_consumed_exactly_once(self):
        c = self.controller()
        future = Mock()
        future.done.side_effect = [False, True, True]
        future.result.return_value = [dict(action="stay")]
        c.side = [("strategist", future, 0)]
        with patch.object(c, "take_decisions") as take:
            c.strategy_turn(c.view(), False)
            c.strategy_turn(c.view(), False)
            take.assert_called_once_with([dict(action="stay")])
        self.assertFalse(c.side)

    def test_failed_analyst_completion_during_poll_is_not_lost(self):
        c = self.controller()
        c.state["analysed"] = 5
        future = Mock()
        future.done.side_effect = [False, True, True]
        future.result.return_value = False
        c.side = [("analyst", future, 0)]
        for _ in range(2):
            c.housekeeping(c.view())
        self.assertEqual(c.state["analysed"], 0)
        self.assertEqual(c.state["analysis_failed_at"], 5)

    def test_refusals_do_not_use_candidate_numbers_or_overwrite_old_gaps(self):
        c = self.controller()
        first = c.designer.baseline(c.view(), c.settings)
        c.store.append("runs", first)
        c.store.append("runs", dict(id="R2", candidate=None, purpose="not_run",
                                   history=dict(lineage=None), performance=dict(status="not_run")))
        def propose(x):
            request = dict(source={"compute": "x=1"}, allowed={"compute": "structure"}, mode="new",
                           move="new_approach", proposals=[dict(blocks={"compute": f"x={x}"})])
            return c.designer.commit(request, c.view(), c.settings)[0]
        self.assertEqual(propose(2)["candidate"], "C2")
        c.store.append("runs", row(3, .45, cand=3))
        self.assertEqual(propose(4)["candidate"], "C4")

    def test_concurrent_local_slots_prefer_different_parents(self):
        from evoloop.strategies.lineage import Lineage
        import random
        c = self.controller()
        c.settings["population"].update(trial_runs=1, lineages=3, quota=1.0)
        v = view_of(row(1, .8, purpose="baseline"), row(2, .7))
        making = [dict(mode="local", lineage="L1", parents=["C1"])]
        cfg = dict(c.settings, _designing=making)
        for seed in range(8):
            choice = Lineage().choose(v, "local", cfg, random.Random(seed))
            self.assertEqual(choice["parents"], ["C2"])
        # When every lineage is busy, selection must still make progress.
        making.append(dict(mode="local", lineage="L2", parents=["C2"]))
        self.assertTrue(Lineage().choose(v, "local", cfg, random.Random(0))["parents"])

    def test_codex_advisors_see_the_task_grammar(self):
        c = self.controller()
        (self.path / "task.md").write_text("Only input names a and c. No fitted parameters.")
        c.settings["agents"].update(backend="codex_cli", default_model="codex-default", fallbacks="off")
        c.settings["budget"]["model_calls"] = 12
        for role, key in (("strategist", "decisions"), ("analyst", "lessons")):
            with patch.object(c.agents.client.backend, "call", return_value=({key: []}, {})) as backend:
                c.agents.call(role, {})
                self.assertIn("Only input names", backend.call_args.args[-1]["task"])

    def test_reservations_reduce_free_strategy_window(self):
        c = self.controller()
        c.settings["agents"].update(backend="codex_cli", default_model="codex-default", fallbacks="off")
        c.settings["budget"]["model_calls"] = 12
        c.settings["strategist"].update(mode="act", every=7, horizon=5)
        c.settings["budget"]["evaluations"] = 100
        v = view_of(row(1, .5, purpose="baseline"), *(row(i, .5) for i in range(2, 96)),
                    row(96, None, status="running"))
        with patch.object(c.pool, "submit", return_value=Future()):
            c.writers.start(c.pool, v, c.settings, 1)
        with patch.object(c.pool, "submit") as submit:
            c.strategy_turn(v, room=True)
            submit.assert_not_called()
            c.settings["budget"]["evaluations"] = 102
            c.strategy_turn(v, room=True)
            submit.assert_called_once()

"""An imported candidate, its local runs and its children may all have different IDs."""
import json
from unittest.mock import patch

from evoloop import audit
from evoloop.design import Designer
from test_core import Scratch, row, view_of


class WarmFeedback(Scratch):
    def test_cached_parent_below_leaderboard_keeps_its_origin(self):
        c = self.controller()
        cached = dict(row(1, .1, purpose="import"), charge=0.)
        child = row(13, .8)
        child["history"]["parent"] = "R1"
        v = view_of(cached, *(row(i, .6) for i in range(2, 13)), child)
        with patch.object(c.agents, "call", return_value={"lessons": []}) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, v, c.settings, 12)
        context = backend.call_args.args[1]
        assert context["parent_results"] == [{"run": "R1", "candidate": "C1", "score": .1, "cached": True}]

    def test_batch_spanning_periods_identifies_comparable_scores(self):
        c = self.controller()
        v = view_of(row(1, .9), row(2, .5, period=1), row(3, .8, period=1, status="stopped_early"), period=1)
        with patch.object(c.agents, "call", return_value={"lessons": []}) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, v, c.settings, 0)
        context = backend.call_args.args[1]
        assert context["current_period"] == 1
        assert [(r["period"], r["score"], r["comparable"]) for r in context["results"]] == [
            (0, .9, False), (1, .5, True), (1, .8, False)]

    def test_hybrid_second_parent_alone_can_be_cited_below_the_leaderboard(self):
        c = self.controller()
        donor = row(17, .1, cand=16, purpose="import")
        donor["performance"].update(test={"private_metric": 123}, valid={"unneeded": 7})
        child = row(23, .8, cand=22)
        child["history"].update(move="hybrid", parent="R8", second_parent={"run": "R17"},
                                parts_from={"C8": "first feature", "C16": "second feature"})
        v = view_of(*(row(i, .6) for i in range(1, 13)), donor, child)
        lesson = dict(statement="The donor had a lower score.", evidence=["R17"], status="tentative")
        with patch.object(c.agents.client.backend, "call", return_value=({"lessons": [lesson]}, {})) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, v, c.settings, 13)
        context = backend.call_args.args[-1]
        result, = context["results"]
        assert (result["parent"], result["parent_candidate"]) == ("R8", "C8")
        assert (result["second_parent"], result["second_parent_candidate"]) == ("R17", "C16")
        assert result["parts_from"] == child["history"]["parts_from"]
        assert context["parent_results"] == [{"run": "R17", "candidate": "C16", "score": .1}]
        assert "private_metric" not in json.dumps(context) and "unneeded" not in json.dumps(context)
        assert c.store.read("knowledge")[0]["evidence"] == ["R17"]
        assert "R17" in c.store.read("calls")[0]["runs_shown"]

    def test_prior_period_parent_is_history_without_current_evidence(self):
        c = self.controller()
        child = row(5, .5, cand=3, period=1)
        child["history"].update(parent="R3", second_parent={"run": "R2"})
        v = view_of(row(2, .8, cand=1), row(3, .4, cand=2, period=1), child, period=1)
        lesson = dict(statement="Old protocol.", evidence=["R2"], status="tentative")
        with patch.object(c.agents.client.backend, "call", return_value=({"lessons": [lesson]}, {})) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, v, c.settings, 2)
        context = backend.call_args.args[-1]
        assert context["results"][0]["second_parent_candidate"] == "C1"
        assert "parent_results" not in context and "R2" not in c.store.read("calls")[0]["runs_shown"]
        assert not c.store.read("knowledge")

    def test_current_full_fit_mean_and_evidence_stay_distinct_from_one_measurement(self):
        c = self.controller()
        repeat = row(9, .6, cand=2, period=1, purpose="recheck", latency=60)
        repeat["performance"]["test"] = {"private_metric": 456}
        v = view_of(row(2, 8, period=0), row(5, .3, cand=2, period=1, status="stopped_early"),
                    row(7, .2, cand=2, period=1, purpose="reference", latency=20), repeat,
                    row(10, .7, period=1), period=1, direction="minimize")
        summary = Designer.summary(None, v, "C2")
        assert summary["score"] == summary["candidate_mean"] == .4
        assert summary["run"] == summary["valid_for_run"] == "R7"
        assert summary["run_score"] == .2 and summary["valid"] == {"latency": 20}
        assert summary["fits"] == [{"run": "R7", "score": .2}, {"run": "R9", "score": .6}]
        lesson = dict(statement="The repeat scored .6.", evidence=["R9"], status="tentative")
        with patch.object(c.agents.client.backend, "call", return_value=({"lessons": [lesson]}, {})) as backend:
            assert audit.analyse(c.store, c.agents, c.designer, v, c.settings, 4)
        context = backend.call_args.args[-1]
        assert context["leaderboard"][0] == summary and "private_metric" not in json.dumps(context)
        assert c.store.read("knowledge")[0]["evidence"] == ["R9"]
        assert set(c.store.read("calls")[0]["runs_shown"]) == {"R7", "R9", "R10"}

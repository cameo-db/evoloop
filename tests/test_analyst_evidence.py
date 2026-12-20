"""Only replicated, measured observations can become supported lessons."""
import json
from pathlib import Path
from unittest.mock import patch

from evoloop import audit, study
from test_core import Scratch, row, view_of


class AnalystEvidence(Scratch):
    def setUp(self):
        super().setUp()
        self.c = self.controller()

    def save(self, run, **blocks):
        directory = Path(self.c.store.dir) / "candidates" / run["candidate"]
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "blocks.json").write_text(json.dumps(blocks))

    def pair(self, first, before=.4, after=.6, *, setting=False):
        parent, child = row(first, before), row(first + 1, after)
        child["history"].update(lineage=parent["history"]["lineage"], parent=parent["id"],
                                change_summary="A claim from the writer")
        for run, value in ((parent, 1), (child, 2)):
            run.update(data_fraction=1, inherited_checkpoint=False, charge=1, job={"id": run["id"]}, variables={})
            run["sources"] = dict(frozen="v1", adapter="a", command="run", model=run["model"])
            if setting:
                run["settings"] = {"config.size": value, "config.offset": first}
                self.save(run, config="PARAMS = %r" % dict(size=value, offset=first))
            else:
                self.save(run, compute="x = %d" % value, other="y = %d" % first)
        return parent, child

    def analyse(self, view, since=0):
        def select(role, system, user, schema, context):
            fact, = context["replicated_changes"]
            selection = dict(status="supported", statement=fact["statement"], evidence=fact["evidence"])
            ids = selection["evidence"]
            return {"lessons": [selection, dict(selection, statement="An invented causal explanation"),
                                dict(selection, evidence=ids[1:]), dict(selection, evidence=ids + ["R999"]),
                                dict(selection, evidence=ids + ids[:1]), dict(selection, status="tentative")]}, {}

        c = self.c
        with patch.object(c.agents.client.backend, "call", side_effect=select):
            assert audit.analyse(c.store, c.agents, c.designer, view, c.settings, since)
        rows = audit.lessons(c.store, view)
        assert [r["status"] for r in rows] == ["supported"] + ["tentative"] * 5
        return rows[0]

    def test_cross_batch_pairs_shown_in_full_even_below_leaderboard(self):
        old = self.pair(1)
        old[0]["performance"]["test"] = {"private_metric": 200}
        others = [row(i, .9) for i in range(3, 15)]
        view = view_of(*old, *others, *self.pair(15))
        lesson = self.analyse(view, since=15)
        assert "improved" in lesson["statement"] and "x = 1" in lesson["statement"]
        assert "private_metric" not in json.dumps(lesson)
        assert lesson["evidence"] == ["R1", "R2", "R15", "R16"]
        assert set(lesson["evidence"]) <= set(self.c.store.read("calls")[0]["runs_shown"])
        assert [p["lineage"] for p in lesson["comparisons"]] == ["L1", "L15"]

    def test_replicated_losses_and_single_setting_changes_in_minimization(self):
        view = view_of(*self.pair(1, setting=True), *self.pair(3, setting=True), direction="minimize")
        lesson = self.analyse(view)
        assert "worsened" in lesson["statement"] and "config.size" in lesson["statement"]
        assert all(p["gain"] < 0 for p in lesson["comparisons"])

    def test_only_comparable_pairs_are_eligible(self):
        first = self.pair(1)
        for field, value in [("purpose", "baseline"), ("purpose", "import"), ("purpose", "recheck"),
                             ("purpose", "reference"), ("charge", 0), ("period", 1), ("allowance", 20),
                             ("seed", 1), ("variables", {"size": 3}), ("sources.frozen", "v2"),
                             ("sources.adapter", "v2"), ("sources.command", "run -x"), ("job", None),
                             ("data_fraction", .8), ("inherited_checkpoint", True),
                             ("key", "key1"), ("candidate", "C3"), ("history.lineage", "L1"),
                             ("history.mode", "cross"), ("history.second_parent", {"run": "R1"}),
                             ("performance.status", "stopped_early"), ("performance.status", "failed"),
                             ("performance.score", .41), ("performance.score", .3)]:
            with self.subTest(field=field, value=value):
                parent, child = self.pair(3)
                target, _, key = field.rpartition(".")
                (child[target] if target else child)[key] = value
                assert not audit._replications(self.c.store, view_of(*first, parent, child))

    def test_missing_protocol_cannot_verify_even_if_missing_from_every_fit(self):
        runs = [*self.pair(1), *self.pair(3)]
        for run in runs:
            run.pop("sources")
        assert not audit._replications(self.c.store, view_of(*runs))

    def test_matching_summaries_do_not_substitute_for_matching_edits(self):
        first, second = self.pair(1), self.pair(3)
        view = view_of(*first, *second)
        for edit in [dict(compute="x = 3", other="y = 3"), dict(compute="x = 2", other="y = 4"), {}]:
            self.save(second[1], **edit)
            assert not audit._replications(self.c.store, view)

    def test_legacy_or_contradicted_lessons_lose_support_without_rewriting_history(self):
        fits = [*self.pair(1), *self.pair(3)]
        record = self.analyse(view_of(*fits))
        store = self.c.store
        store.append("knowledge", dict(id="K7", status="supported", statement="Old claim", evidence=["R1", "R3"]))
        assert audit.lessons(store, view_of(*fits))[-1]["status"] == "tentative"
        assert study.build(self.c, view_of(*fits))["experiment"]["conclusions"]["findings"] == [record["statement"]]
        assert audit.lessons(store, view_of(*fits, *self.pair(5)))[0]["status"] == "supported"
        for newer in [view_of(*fits, *self.pair(5, after=.3)), view_of(*fits, *self.pair(5, after=.405)),
                      view_of(*fits, period=1)]:
            assert not audit._replications(store, newer)
            assert audit.lessons(store, newer)[0]["status"] == "tentative"
            assert not study.build(self.c, newer)["experiment"]["conclusions"]["findings"]
        assert store.read("knowledge")[0] == record
        assert store.read("knowledge")[-1]["status"] == "supported"

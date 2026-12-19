"""Local fit budgets and the source run's ranking are independent."""
import json

from evoloop.store import Store
from evoloop.strategies.lineage import state
from test_core import Scratch, row, view_of


class WarmStart(Scratch):
    def source(self):
        src = self.path / "previous"
        old = Store(str(src))
        for i, score in enumerate((1.5, .5), start=1):
            old.append("runs", row(i, score))
            folder = src / "candidates" / f"C{i}"
            folder.mkdir(parents=True)
            (folder / "blocks.json").write_text(json.dumps({"compute": f"x={i + 1}"}))
        (src / "run.json").write_text(json.dumps({"brief": {"objective": {"direction": "minimize", "metric": "loss"}}}))
        return str(src)

    def test_top_is_selected_by_the_source_objective(self):
        c = self.controller()
        c.take({"kind": "import", "source": self.source(), "top": 1})
        origin = c.pending[0]["history"]["imported_from"]
        self.assertEqual((origin["candidate"], origin["score_there"]), ("C2", .5))
        self.assertEqual(c.settings["objective"]["direction"], "maximize")
        self.assertIsNone(c.view().best())

    def test_explicit_unscored_import_does_not_claim_a_success(self):
        c, source = self.controller(), self.source()
        Store(source).append("runs", {"id": "R1", "performance": {"status": "failed"}})
        c.take({"kind": "import", "source": source, "candidates": ["C1"]})
        history = c.pending[0]["history"]
        self.assertIsNone(history["imported_from"]["score_there"])
        self.assertNotIn("did well", history["hypothesis"])
        self.assertIn("no full score", history["change_summary"])
        self.assertNotIn("None", history["change_summary"])

    def test_import_counts_once_towards_protected_trial(self):
        c = self.controller()
        c.settings["population"]["trial_runs"] = 2
        parent = row(1, .8, purpose="import")
        parent["history"]["mode"] = None
        refit = row(2, .82, cand=1, purpose="recheck")
        state_before = state(view_of(parent, refit), c.settings)["L1"]
        self.assertEqual((state_before["finished"], state_before["state"]), (1, "trial"))
        child = row(3, .79, purpose="trial")
        child["history"].update(lineage="L1", mode="local")
        state_after = state(view_of(parent, refit, child), c.settings)["L1"]
        self.assertEqual((state_after["finished"], state_after["state"]), (2, "active"))

    def test_trial_writer_obeys_proposal_count(self):
        c = self.controller()
        c.settings["variation"]["proposals_per_slot"] = 2
        v = view_of(row(1, .7, purpose="import"))
        request = {"mode": "local", "purpose": "trial", "move": "structural_change",
                   "allowed": {"compute": "structure"}, "source": {"compute": "x=1"}}
        context = c.designer.context(request, v, c.settings, ["C1"])
        self.assertEqual(context["request"]["number_of_proposals"], 2)

    def test_nonpositive_import_count_cannot_enqueue_extra_designs(self):
        c, source = self.controller(), self.source()
        for count in (0, -1):
            with self.assertRaisesRegex(ValueError, "positive"):
                c.take({"kind": "import", "source": source, "top": count})
        self.assertFalse(c.pending)

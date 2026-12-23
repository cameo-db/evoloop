"""`evaluation.keep_weights`: the adapter's best.pt is kept for all designs or the top K, and asked about at setup."""
import os

from evoloop import form, interview

from test_core import Scratch, row
from test_parts import settings


def put(c, i, score, **kw):
    """A finished run with a checkpoint folder holding a best.pt."""
    r = row(i, score, **kw)
    c.store.append("runs", r)
    folder = c.checkpoint_dir(r)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "best.pt"), "w") as handle:
        handle.write("weights")
    return r, folder


class KeepWeights(Scratch):
    def setUp(self):
        super().setUp()
        self.c = self.controller()

    def test_only_the_top_k_done_designs_keep_their_folder(self):
        c = self.c
        c.settings["evaluation"]["keep_weights"] = 2
        folders = {i: put(c, i, s)[1] for i, s in ((1, .5), (2, .9), (3, .7), (4, .8))}
        c.prune_weights()
        kept = {i for i, f in folders.items() if os.path.isdir(f)}
        self.assertEqual(kept, {2, 4})

    def test_a_minimised_score_keeps_the_lowest(self):
        c = self.c
        c.settings["evaluation"].update(keep_weights=1)
        c.settings["objective"]["direction"] = "minimize"
        folders = {i: put(c, i, s)[1] for i, s in ((1, .5), (2, .9), (3, .2))}
        c.prune_weights()
        self.assertEqual({i for i, f in folders.items() if os.path.isdir(f)}, {3})

    def test_a_folder_still_in_use_is_left(self):
        c = self.c
        c.settings["evaluation"]["keep_weights"] = 1
        _, best = put(c, 1, .9)
        _, worse = put(c, 2, .1)
        live = row(3, .0, cand=2, status="running")           # same candidate, seed and period as run 2
        live["performance"] = {"status": "running"}
        c.store.append("runs", live)
        c.prune_weights()
        self.assertTrue(os.path.isdir(best) and os.path.isdir(worse))

    def test_none_all_and_inherit_weights_clear_nothing(self):
        c = self.c
        folders = [put(c, i, s)[1] for i, s in ((1, .5), (2, .9), (3, .7))]
        for keep, inherit in (("none", False), ("all", False), (1, True)):
            c.settings["evaluation"].update(keep_weights=keep, inherit_weights=inherit)
            c.prune_weights()
            self.assertTrue(all(os.path.isdir(f) for f in folders), (keep, inherit))

    def test_an_imported_result_takes_no_place(self):
        c = self.c
        c.settings["evaluation"]["keep_weights"] = 1
        imported = dict(row(9, .99, purpose="import"), charge=0)
        imported.pop("seed")
        c.store.append("runs", imported)
        _, mine = put(c, 1, .5)
        c.prune_weights()
        self.assertTrue(os.path.isdir(mine))


def test_the_setting_is_none_all_or_a_whole_number_above_zero():
    assert form.DEFAULTS["evaluation"]["keep_weights"] == "all"
    for good in ("none", "all", 1, 10):
        assert form.check_value("evaluation.keep_weights", good) is None, good
    for bad in (0, -1, "foo", 2.5, True, None):
        assert form.check_value("evaluation.keep_weights", bad), bad
    assert not form.starts_period("evaluation.keep_weights")
    # It is independent of keep_checkpoints: a number does not ask for it
    assert not any("keep_checkpoints" in w for w in form.warnings(settings(evaluation__keep_weights=3)))
    assert any("inherit_weights" in w for w in form.warnings(
        settings(evaluation__keep_weights=3, evaluation__inherit_weights=True, evaluation__keep_checkpoints=True)))


def test_setup_asks_about_the_weights_and_takes_a_typed_number():
    question = next(q for q in interview.QUESTIONS if q["field"] == "evaluation.keep_weights")
    assert question["section"] == "Training runs" and question["other"] and "best.pt" in question["why"]
    assert [c["value"] for c in question["choices"]] == ["all", 10, "none"]
    brief = {}
    assert interview.record(brief, "evaluation.keep_weights", "5") is None
    assert form.get(brief, "evaluation.keep_weights") == 5
    assert interview.record(brief, "evaluation.keep_weights", "0")


def test_the_plan_says_whether_the_weights_are_kept():
    def said(**evaluation):
        lines = [line for line in form.at_a_glance(form.resolve({"evaluation": evaluation})[0]) if line.startswith("  Weights:")]
        assert len(lines) == 1
        return lines[0]
    assert form.DEFAULTS["evaluation"]["keep_weights"] == "all"
    assert "kept for every design" in said()                          # the default is said, not left to be found in the settings
    assert "kept for every design" in said(keep_weights="all")
    assert "top 5 done designs" in said(keep_weights=5)
    assert "NOT kept: scores only" in said(keep_weights="none")

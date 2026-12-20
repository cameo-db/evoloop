"""A reused score can lead the search without being a new evaluation."""

from types import SimpleNamespace
from unittest.mock import patch

from evoloop import cli, report, study
from test_core import Scratch, row, view_of


def imported(i, score, *, charge=0., **kwargs):
    result = row(i, score, purpose="import", **kwargs)
    result["history"]["move"] = "imported"
    result["charge"] = charge
    return result


class CachedReporting(Scratch):
    def test_cached_leader_and_paid_import_have_distinct_provenance(self):
        c = self.controller()
        seed, fresh = imported(1, .9), imported(2, .8, charge=1.)
        seed["captured"] = {"environment": {"device": "old"}, "training": {"loss": "old loss"}}
        fresh["captured"] = {"environment": {"device": "new"}, "training": {"loss": "fresh loss"}}
        seed["performance"]["inference_speed"] = {"examples_per_s": 999}
        v = view_of(seed, fresh)
        v.models["M1"] = {"id": "M1"}
        v.recipes["T1"] = {"id": "T1"}
        snap = report.snapshot(c, v)
        self.assertEqual(snap["budget"]["spent"], 1)
        self.assertEqual(snap["best"]["candidate"], "C1")
        self.assertEqual(snap["warm_start"], {"cached": 1, "fresh": 1,
                         "best_fresh": {"candidate": "C2", "run": "R2", "score": .8}})
        self.assertEqual([r["state"] for r in report.leaderboard(v)], ["cached", "full"])
        text = "\n".join(report.lines(c, v))
        self.assertIn("Overall leader C1", text)
        self.assertIn("best fresh design was C2 (R2)", text)

        export = study.build(c, v)
        exp = export["experiment"]
        self.assertEqual(exp["conclusions"]["best_run"], "R1")
        self.assertIn("1 fresh evaluation and 1 cached score", exp["search"]["method"])
        self.assertIn("C2 (R2)", exp["search"]["method"])
        self.assertEqual([r["history"]["move"] for r in export["runs"]], ["cached_import", "imported"])
        self.assertEqual([r["kind"] for r in export["runs"]], ["train", "train"])
        self.assertEqual(exp["environment"], {"device": "new"})
        self.assertEqual(export["training"]["T1"]["loss"], "fresh loss")
        self.assertEqual(export["models"][0]["inference_speed"], study.NOT)

    def test_cached_baseline_does_not_supply_the_new_environment(self):
        c = self.controller()
        seed = dict(row(1, .7, purpose="baseline"), charge=0., captured={"environment": {"device": "old"}})
        v = view_of(seed)
        export = study.build(c, v)
        self.assertEqual(export["experiment"]["environment"], study.NOT)
        self.assertEqual(export["runs"][0]["history"]["move"], "cached_baseline")
        self.assertIsNone(report.snapshot(c, v)["warm_start"]["best_fresh"])
        self.assertIn("No fresh fit", "\n".join(report.lines(c, v)))

    def test_current_period_fresh_mean_excludes_cached_and_partial_scores(self):
        c = self.controller()
        c.settings["objective"]["direction"] = "minimize"
        v = view_of(row(1, .01), imported(2, .1, period=1), row(3, .5, period=1),
                    row(4, .8, period=1, purpose="recheck", cand=2),
                    row(5, .02, period=1, status="stopped_early"), direction="minimize", period=1)
        snap = report.snapshot(c, v)
        self.assertEqual(snap["best"]["candidate"], "C2")
        self.assertAlmostEqual(snap["best"]["score"], .45)
        self.assertEqual(snap["warm_start"]["best_fresh"], {"candidate": "C3", "run": "R3", "score": .5})
        self.assertEqual(report.leaderboard(v)[0]["state"], "cached + fresh")
        self.assertIn("C3 (R3)", study.build(c, v)["experiment"]["search"]["method"])

    def test_status_attributes_the_fresh_mean_to_all_full_fits(self):
        c = self.controller()
        v = view_of(imported(1, .9), row(2, .8, purpose="recheck", cand=1),
                    row(3, .2, purpose="final", cand=1), row(4, .95, cand=1, status="stopped_early"))
        snap = report.snapshot(c, v)
        self.assertEqual(snap["warm_start"]["best_fresh"], {"candidate": "C1", "runs": ["R2", "R3"], "score": .5})
        with patch.object(cli, "run_dir", return_value=c.run_dir), patch.object(cli, "read_json", return_value=snap), \
                patch.object(cli, "out") as output:
            self.assertEqual(cli.cmd_status(SimpleNamespace(json=False)), 0)
        text = "\n".join(item.args[0] for item in output.call_args_list)
        self.assertIn("Overall leader C1", text)
        self.assertIn("mean score of 0.5 across 2 fresh fits (R2, R3)", text)
        self.assertIn("1 cached score", text)

    def test_ordinary_import_and_withdrawal_keep_existing_report(self):
        c = self.controller()
        v = view_of(imported(1, .8, charge=1.), imported(2, None, status="not_run"))
        self.assertNotIn("warm_start", report.snapshot(c, v))
        self.assertEqual(report.leaderboard(v)[0]["state"], "full")
        export = study.build(c, v)
        self.assertNotIn("cached", export["experiment"]["search"]["method"])
        self.assertEqual(export["runs"][0]["history"]["move"], "imported")

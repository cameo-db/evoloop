"""Interaction of the dispatch cap with automatic refits and the GPU queue."""
import time
from unittest.mock import patch

from test_core import Scratch, row


class Reservations(Scratch):
    def setUp(self):
        super().setUp()
        self.c = self.controller()
        self.c.code_checked = time.time()
        self.c.settings["budget"]["evaluations"] = 3
        self.c.settings["evaluation"]["final_refits"] = 1

    def test_partial_saving_does_not_consume_the_final_fit(self):
        c = self.c
        c.store.append("runs", row(1, .6))
        c.store.append("runs", dict(row(2, .9, status="stopped_early"), charge=.5))
        self.assertEqual(c.funded_slots(c.view()), 0)
        self.assertIsNone(c.finished(c.view()))
        self.assertEqual([(r["purpose"], r["candidate"]) for r in c.pending], [("final", "C1")])
        with patch.object(c, "submit") as submit:
            c.start(c.view())
            submit.assert_called_once()
        c.update("R3", performance={"status": "done", "score": .7})
        self.assertIn("0.5", c.finished(c.view()))
        self.assertEqual(c.spent(c.view()), 2.5)

    def test_budget_cut_leaves_saved_designs_behind_the_final_fit(self):
        c = self.c
        c.store.append("runs", row(1, .6))
        c.store.append("runs", row(2, .7))
        c.queue(row(3, None, status="designed"))
        c.queue(row(4, None, status="designed"))
        c.settings["evaluation"]["final_refits"] = 4  # only one fit is still affordable
        self.assertIsNone(c.finished(c.view()))
        with patch.object(c, "submit") as submit:
            c.start(c.view())
            submit.assert_called_once()
            self.assertEqual(submit.call_args.args[0]["purpose"], "final")
        self.assertEqual([r["id"] for r in c.pending], ["R3", "R4"])
        c.update("R5", performance={"status": "done", "score": .8})
        self.assertIn("budget", c.finished(c.view()))

    def test_recheck_and_noise_share_the_last_unreserved_slot(self):
        c = self.c
        c.settings["evaluation"].update(recheck_every=1, noise_fits=5)
        c.store.append("runs", row(1, .5, purpose="baseline"))
        c.housekeeping(c.view())
        self.assertEqual([r["purpose"] for r in c.pending], ["recheck"])
        self.assertEqual(c.state["noise_queued"], 0)
        with patch.object(c, "submit") as submit, patch.object(c.pool, "submit") as write:
            c.start(c.view())
            submit.assert_called_once()
            write.assert_not_called()

    def test_large_reserve_leaves_room_to_obtain_a_leader(self):
        c = self.c
        c.settings["evaluation"]["final_refits"] = 5
        self.assertEqual(c.funded_slots(c.view()), 1)
        c.store.append("runs", row(1, .5))
        self.assertEqual(c.funded_slots(c.view()), 1)
        c.store.append("runs", row(2, .7))
        self.assertIsNone(c.finished(c.view()))
        self.assertEqual([(r["purpose"], r["candidate"]) for r in c.pending], [("final", "C2")])

    def test_retry_can_only_reuse_its_own_charged_failure(self):
        c = self.c
        c.settings["budget"].update(evaluations=1, max_uncounted_failures=1)
        c.store.append("runs", row(1, None, status="failed"))
        c.store.append("runs", row(2, None, status="failed"))
        c.rerun("R1", True, "Ada", "fixed")
        self.assertEqual(c.funded_slots(c.view()), 0)  # R1 was inside the free allowance.
        c.rerun("R2", True, "Ada", "fixed")
        with patch.object(c, "submit") as submit:
            c.start(c.view())
            submit.assert_called_once()
            self.assertEqual(submit.call_args.args[0]["history"]["rerun_of"], "R2")
        c.update("R4", performance={"status": "done", "score": .75})
        self.assertEqual(c.spent(c.view()), 1)
        self.assertIn("budget", c.finished(c.view()))
        self.assertEqual([r["id"] for r in c.pending], ["R3"])

    def test_failed_and_withdrawn_retries_restore_the_penalty(self):
        c = self.c
        c.settings["budget"].update(evaluations=1, max_uncounted_failures=0)
        c.store.append("runs", row(1, None, status="failed"))
        c.rerun("R1", True, "Ada", "fixed")
        c.stop_run("R2", "Ada", "wait")
        self.assertEqual(c.spent(c.view()), 1)
        c.rerun("R2", True, "Ada", "ready")
        with patch.object(c, "submit") as submit:
            c.start(c.view())
            submit.assert_called_once()
        c.update("R3", performance={"status": "failed"})
        self.assertEqual(c.spent(c.view()), 1)
        c.rerun("R3", True, "Ada", "repaired")
        self.assertEqual(c.view().replacing_runs(c.settings), {"R4"})
        c.update("R4", performance={"status": "done", "score": .75})
        self.assertEqual(c.spent(c.view()), 1)

    def test_a_job_finishing_between_polls_keeps_its_start_time(self):
        c = self.c
        run = dict(row(1, None, status="queued"), job={"started": time.time() - 3})
        c.store.append("runs", run)
        c.finish(run, {"exit": 0}, result={"valid": True, "score": .6})
        self.assertEqual(c.view().runs["R1"]["running_since"], run["job"]["started"])

    def test_draining_does_not_queue_noise_fits(self):
        c = self.c
        c.settings["evaluation"]["noise_fits"] = 5
        c.store.append("runs", row(1, .5, purpose="baseline"))
        c.draining = True
        c.housekeeping(c.view())
        self.assertFalse(c.pending)
        self.assertEqual(c.state["noise_queued"], 0)

    def test_waiting_limit_counts_new_submissions_only_for_the_usual_gpu(self):
        c = self.c
        c.settings["compute"].update(gpus=3, gpu_type="usual", max_waiting=1)
        c.settings["budget"]["evaluations"] = 5
        c.backend.name = "slurm"
        c.queue(dict(row(1, None, status="designed"), gpu_type="usual"))
        with patch.object(c, "submit"), patch.object(c.pool, "submit") as write:
            c.start(c.view())
            write.assert_not_called()
        c.update("R1", job={"id": 1}, gpu_type="large", performance={"status": "queued"})
        with patch.object(c.pool, "submit") as write:
            c.start(c.view())
            write.assert_called_once()

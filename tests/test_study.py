"""Study exports describe the whole search, even after steering notes are retired."""

from evoloop import study
from test_core import Scratch, row


class StudySteering(Scratch):
    def test_rotating_strategist_notes_keep_their_history(self):
        c = self.controller()
        c.store.append("runs", row(1, .4))
        for i in range(5):
            c.enact("D%d" % i, {"note": "Direction %d" % i})
        self.assertEqual(len(c.settings["notes"]), 3)
        method = study.build(c, c.view())["experiment"]["search"]["method"]
        self.assertIn("5 steering entries during the run", method)

    def test_count_only_accepted_changes_after_the_start(self):
        c = self.controller()
        c.take({"kind": "note", "text": "Initial guidance"})
        c.store.append("runs", row(1, .4))
        c.take({"kind": "set", "changes": {"objective.direction": "minimize"}})  # refused
        c.ledger({"kind": "decision", "status": "proposed", "action": "direction"})
        self.assertIn("0 steering entries", study.build(c, c.view())["experiment"]["search"]["method"])
        c.take({"kind": "set", "changes": {"schedule.novelty": .6}})
        c.take({"kind": "note", "text": "Try simpler designs"})
        note = c.store.read("ledger")[-1]
        c.take({"kind": "withdraw", "id": note["id"]})
        method = study.build(c, c.view())["experiment"]["search"]["method"]
        self.assertIn("2 steering entries during the run", method)

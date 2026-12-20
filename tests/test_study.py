"""Study exports describe the whole search, including the code that produced each score."""
from pathlib import Path
from unittest.mock import Mock

from evoloop import study
from evoloop.controller import Controller
from helpers import search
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


def submit_fit(c, score):
    if not c.pending:
        c.queue(c.designer.again(c.view(), "C1", "reference", 17, c.settings))
    run = c.pending.pop()
    c.submit(run)
    c.update(run["id"], performance=dict(status="done", score=score, inference_speed=score * 10),
             captured={"training": {"loss": str(score)}})


def test_versions_follow_the_job_across_rehash_refit_and_cleanup(tmp_path):
    folder = Path(search(tmp_path))
    model, recipe, adapter = folder / "base/model.py", folder / "base/train.py", folder / "adapter/run.py"
    original = [p.read_text() for p in (model, recipe, adapter)]
    backend = Mock()
    backend.submit.return_value = {"id": "job"}
    c = Controller(str(folder), "test", backend=backend)
    c.begin()
    submit_fit(c, 1)
    old_command = c.settings["run_command"]
    for file in (model, recipe, adapter):
        file.write_text(file.read_text() + "\n# revision two\n")
    assert c.frozen_fault()
    assert study.build(c, c.view())["models"][0]["code"] == original[0]
    c.rehash("Tester", "Revised implementation", True)
    c.settings["run_command"] = "python -u adapter/run.py"
    submit_fit(c, 2)
    submit_fit(c, 3)
    c.pool.shutdown()
    # Old working copies may be removed, and the next edit might not move scores.
    (Path(c.run_dir) / "work").rename(tmp_path / "archived")
    adapter.write_text(adapter.read_text() + "# revision three\n")
    resumed = Controller(str(folder), "test", backend=backend)
    resumed.rehash("Tester", "Improve logging", False)
    submit_fit(resumed, 4)
    result = study.load(study.write(resumed, resumed.view()))
    resumed.pool.shutdown()
    runs, training = result["runs"], result["training"]
    assert [r["performance"]["score"] for r in runs] == [1, 2, 3, 4]
    assert [r["model"] for r in runs] == ["M1", "M2", "M2", "M2"]
    assert [r["training"] for r in runs] == ["T1", "T2", "T2", "T3"]
    models = {m["id"]: m for m in result["models"]}
    assert models["M1"]["code"] == original[0] and models["M2"]["code"] == model.read_text()
    assert models["M2"]["inference_speed"] == {"examples_per_s": 20}
    assert training["T1"]["code"]["script"] == original[1]
    assert training["T1"]["code"]["files"]["adapter/run.py"] == original[2]
    assert training["T1"]["code"]["command"] == old_command
    assert training["T2"]["code"]["command"] == "python -u adapter/run.py"
    assert training["T2"]["code"]["script"] == recipe.read_text()
    assert "revision three" not in training["T2"]["code"]["files"]["adapter/run.py"]
    assert training["T3"]["code"]["files"]["adapter/run.py"] == adapter.read_text()
    assert training["T2"]["loss"] == "2" and training["T3"]["loss"] == "4"
    assert [m["run"] for m in study.ranked(result)] == ["R1", "R2"]
    assert list(resumed.view().models) == ["M1"] and list(resumed.view().recipes) == ["T1"]


def test_missing_or_corrupt_snapshots_never_fall_back_to_current_code(tmp_path):
    folder = Path(search(tmp_path))
    backend = Mock()
    backend.submit.return_value = {"id": "job"}
    c = Controller(str(folder), "test", backend=backend)
    c.begin()
    submit_fit(c, 1)
    c.pool.shutdown()
    view = c.view()
    sources = view.runs["R1"]["sources"]
    directory = Path(c.run_dir) / "sources"
    (directory / (sources["model"] + ".json")).write_text('"replacement"')
    (directory / (sources["adapter"] + ".json")).unlink()
    result = study.build(c, view)
    assert result["models"][0]["code"] == result["training"]["T1"]["code"]["files"] == study.NOT
    assert not study.ranked(result)
    # A legacy job has no source references at all. The original frozen hash can still verify its project.
    del view.runs["R1"]["sources"]
    assert study.build(c, view)["models"][0]["code"] == (folder / "base/model.py").read_text()
    (folder / "adapter/extra.py").write_text("VERSION = 2\n")
    assert study.build(c, view)["training"]["T1"]["code"]["files"] == study.NOT
    c.rehash("Tester", "New adapter", False)
    assert study.build(c, view)["models"][0]["code"] == study.NOT


def test_retry_preserves_the_materialized_source_and_excludes_outputs(tmp_path):
    folder = Path(search(tmp_path))
    backend = Mock()
    backend.submit.return_value = {"id": "job"}
    c = Controller(str(folder), "test", backend=backend)
    c.begin()
    c.submit(c.pending.pop())
    original = c.view().runs["R1"]
    (Path(c.run_dir) / "work/R1/adapter/generated.json").write_text("{}")
    (folder / "adapter/extra.py").write_text("VERSION = 2\n")
    c.rehash("Tester", "New adapter", False)
    c.submit(dict(original, job=None, restarts=1))
    c.pool.shutdown()
    view = c.view()
    assert view.runs["R1"]["sources"] == original["sources"]
    assert view.runs["R1"]["data_fraction"] == 1 and view.runs["R1"]["inherited_checkpoint"] is False
    files = study.build(c, view)["training"]["T1"]["code"]["files"]
    assert "adapter/extra.py" not in files and "adapter/generated.json" not in files

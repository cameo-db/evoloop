"""Run the CPU example through the real Codex backend, replacing only its CLI process."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from evoloop.model import codex_cli
from helpers import run, search


def test_codex_writer_reaches_cpu_evaluation_and_final_report(tmp_path, monkeypatch):
    folder = search(tmp_path, agents__backend="codex_cli", budget__model_dollars=None, budget__model_calls=1,
                    budget__evaluations=2, compute__gpus=1, compute__gpus_per_job=0, evaluation__allowance=50,
                    harness__level="minimal", variation__proposals_per_slot=1, space__settings="fixed")

    def fake_codex(argv, **kwargs):
        assert argv[1] == "exec" and "--model" not in argv
        assert "blocks_you_may_change" in kwargs["input"]
        code = "N_CONSTANTS = 2\n\ndef predict(x, c):\n    return c[0] + c[1] * x[:, 1] ** 2\n"
        proposal = dict(name="Squared input", family="quadratic", hypothesis="Test curvature",
                        predicted_effect="Lower error", change_summary="Square the second input",
                        expected_gain=dict(gain=1, probability_better=.6), blocks={"model": code})
        reply = dict(note="Try a quadratic.", followed_notes=[], proposals=[proposal])
        Path(argv[argv.index("--output-last-message") + 1]).write_text(json.dumps(reply))
        event = dict(type="turn.completed", usage=dict(input_tokens=42, output_tokens=19))
        return subprocess.CompletedProcess(argv, 0, json.dumps(event), "")

    monkeypatch.setattr(codex_cli, "subprocess", SimpleNamespace(run=fake_codex))
    controller, reason = run(folder, seconds=30)
    assert reason == "the budget of 2 evaluations is spent"
    call, = controller.store.read("calls")
    design, = controller.view().search_runs()
    assert call["role"] == "writer" and call["tokens"] == {"in": 42, "out": 19}
    assert design["history"]["call"] == call["id"] and design["performance"]["status"] == "done"
    assert design["performance"]["valid"]["n_constants"] == 2
    root = Path(controller.run_dir)
    status = json.loads((root / "status.json").read_text())
    agents = status["agents"]
    assert status["ended"] == reason and agents["calls"] == agents["cap_calls"] == 1
    assert agents["blocked"] is None and agents["dollars"] is None and agents["cap_dollars"] is None
    report = (root / "report.md").read_text()
    assert "quadratic" in report and "Dollar cost unavailable" in report
    study = json.loads((root / "study.json").read_text())
    assert study["experiment"]["search"]["budget"]["agent_dollars"] == "not_reported"

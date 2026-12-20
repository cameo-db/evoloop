"""Exercise the native CLI process boundary and CPU evaluator without a login or a model call."""
import json
import os
from pathlib import Path
import shutil
import sys

from evoloop.cli import main
from helpers import run, search


FAKE_AGY = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
if args == ["login", "--status"]:
    sys.exit(0 if os.getenv("TEST_AGY_SIGNED_IN") == "yes" else 1)
schema = json.loads(Path(args[args.index("--json-schema") + 1]).read_text(encoding="utf-8"))
assert schema["properties"]["proposals"]["maxItems"] == 1
print(json.dumps({"event": "init", "init": {"tools": []}}), flush=True)
request = json.loads(sys.stdin.readline())
assert request["event"] == "user"
assert "blocks_you_may_change" in request["message"]["content"]
code = "N_CONSTANTS = 2\n\ndef predict(x, c):\n    return c[0] + c[1] * x[:, 1] ** 2\n"
proposal = dict(name="Squared input", family="quadratic", hypothesis="Test curvature",
                predicted_effect="Lower error", change_summary="Square the second input",
                expected_gain=dict(gain=1, probability_better=.6), blocks={"model": code})
reply = dict(note="Try a quadratic.", followed_notes=[], proposals=[proposal])
result = dict(status="SUCCESS", structured_output=reply, usage=dict(input_tokens=42, output_tokens=19))
print(json.dumps({"event": "result", "result": result}))
'''


def test_antigravity_writer_runs_cpu_evaluation_and_reports_call_cap(tmp_path, monkeypatch, capsys):
    # Exercise lookup on PATH and the JSON stream using a real child process.
    script = tmp_path / ("fake_agy.py" if os.name == "nt" else "agy")
    script.write_text(FAKE_AGY, encoding="utf-8")
    if os.name == "nt":
        (tmp_path / "agy.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n')
    else:
        script.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    assert Path(shutil.which("agy")).parent == tmp_path

    folder = search(tmp_path, agents__backend="antigravity_cli", budget__model_dollars=None, budget__model_calls=1,
                    budget__evaluations=2, compute__gpus=1, compute__gpus_per_job=0, evaluation__allowance=50,
                    harness__level="minimal", variation__proposals_per_slot=1, space__settings="fixed")
    # A missing login pauses the controller, preserving the slot for a later resume.
    monkeypatch.delenv("TEST_AGY_SIGNED_IN", raising=False)
    paused, reason = run(folder, seconds=30)
    assert reason.startswith("paused:") and "agy login" in reason
    assert reason + " Evaluations used" in (Path(paused.run_dir) / "report.md").read_text(encoding="utf-8")
    assert not paused.store.read("calls") and paused.agents.count == 0
    monkeypatch.setenv("TEST_AGY_SIGNED_IN", "yes")
    controller, reason = run(folder, seconds=30)
    assert reason == "the budget of 2 evaluations is spent"
    call, = controller.store.read("calls")
    design, = controller.view().search_runs()
    assert call["role"] == "writer" and call["tokens"] == {"in": 42, "out": 19} and call["cost_usd"] is None
    assert design["history"]["call"] == call["id"] and design["performance"]["status"] == "done"
    assert design["performance"]["valid"]["n_constants"] == 2

    root = Path(controller.run_dir)
    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    agents = status["agents"]
    assert status["ended"] == reason and agents["backend"] == "antigravity_cli"
    assert agents["calls"] == agents["cap_calls"] == 1 and agents["blocked"] is None
    assert agents["dollars"] is None and agents["cap_dollars"] is None
    assert status["spend"]["dollars"] is None and status["spend"]["by_role"] == {"writer": None}
    study = json.loads((root / "study.json").read_text(encoding="utf-8"))
    assert study["experiment"]["run_by"]["model"] == "antigravity-default"
    assert study["experiment"]["search"]["budget"]["agent_dollars"] == "not_reported"
    report = (root / "report.md").read_text(encoding="utf-8")
    assert reason + ". Evaluations used" in report
    assert "quadratic" in report and "Antigravity CLI calls used 1 of 1" in report

    capsys.readouterr()
    assert main(["status", folder, "--name", "t"]) == 0
    summary = capsys.readouterr().out
    assert "Antigravity CLI calls used 1 of 1" in summary
    assert main(["estimate", folder, "--name", "t"]) == 0
    estimate = capsys.readouterr().out
    assert "Remaining Antigravity CLI calls: 0" in estimate
    for output in (summary, report, estimate):
        assert "Dollar cost unavailable" in output and "Codex" not in output

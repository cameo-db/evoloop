"""Exercise each structured CLI as a child process, with a real CPU evaluation."""
import json
import os
from pathlib import Path
import shutil
import sys

import pytest

from evoloop.cli import main
from helpers import run, search


FAKE_CLI = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
signed_in = os.getenv("TEST_CLI_SIGNED_IN") == "yes"
codex = Path(sys.argv[0]).stem == "codex"
if not codex and args == ["login", "--status"]:
    sys.exit(0 if signed_in else 1)
if codex and not signed_in:
    sys.exit("Not signed in")

schema_flag = "--output-schema" if codex else "--json-schema"
schema = json.loads(Path(args[args.index(schema_flag) + 1]).read_text(encoding="utf-8"))
assert schema["properties"]["proposals"]["maxItems"] == 1
assert "--model" not in args
if codex:
    assert args[0] == "exec"
    prompt = sys.stdin.read()
else:
    print(json.dumps({"event": "init", "init": {"tools": []}}), flush=True)
    request = json.loads(sys.stdin.readline())
    assert request["event"] == "user"
    prompt = request["message"]["content"]
assert "blocks_you_may_change" in prompt

code = "N_CONSTANTS = 2\n\ndef predict(x, c):\n    return c[0] + c[1] * x[:, 1] ** 2\n"
proposal = dict(name="Squared input", family="quadratic", hypothesis="Test curvature",
                predicted_effect="Lower error", change_summary="Square the second input",
                expected_gain=dict(gain=1, probability_better=.6), blocks={"model": code})
reply = dict(note="Try a quadratic.", followed_notes=[], proposals=[proposal])
usage = dict(input_tokens=42, output_tokens=19)
if codex:
    Path(args[args.index("--output-last-message") + 1]).write_text(json.dumps(reply), encoding="utf-8")
    print(json.dumps(dict(type="turn.completed", usage=usage)))
else:
    result = dict(status="SUCCESS", structured_output=reply, usage=usage)
    print(json.dumps({"event": "result", "result": result}))
'''


@pytest.fixture
def fake_clis(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    for binary in ("codex", "agy"):
        script = tmp_path / (binary + ".py" if os.name == "nt" else binary)
        script.write_text(FAKE_CLI, encoding="utf-8")
        if os.name == "nt":
            (tmp_path / (binary + ".cmd")).write_text(f'@"{sys.executable}" "{script}" %*\n')
        else:
            script.chmod(0o755)
        assert Path(shutil.which(binary)).parent == tmp_path


@pytest.mark.parametrize("backend,binary,label,other", [
    ("codex_cli", "codex", "Codex", "Antigravity"),
    ("antigravity_cli", "agy", "Antigravity", "Codex"),
])
def test_cli_writer_resumes_and_reports_cpu_evaluation(tmp_path, monkeypatch, capsys, fake_clis,
                                                      backend, binary, label, other):
    folder = search(tmp_path, agents__backend=backend, budget__model_dollars=None, budget__model_calls=1,
                    budget__evaluations=2, compute__gpus=1, compute__gpus_per_job=0, evaluation__allowance=50,
                    harness__level="minimal", variation__proposals_per_slot=1, space__settings="fixed")
    monkeypatch.delenv("TEST_CLI_SIGNED_IN", raising=False)
    paused, reason = run(folder, seconds=30)
    assert reason.startswith("paused:") and f"{binary} login" in reason
    root = Path(paused.run_dir)
    assert reason + " Evaluations used" in (root / "report.md").read_text(encoding="utf-8")
    assert not paused.store.read("calls") and paused.agents.count == 0

    monkeypatch.setenv("TEST_CLI_SIGNED_IN", "yes")
    controller, reason = run(folder, seconds=30)
    assert reason == "the budget of 2 evaluations is spent"
    call, = controller.store.read("calls")
    design, = controller.view().search_runs()
    assert call["role"] == "writer" and call["tokens"] == {"in": 42, "out": 19} and call["cost_usd"] is None
    assert design["history"]["call"] == call["id"] and design["performance"]["status"] == "done"
    assert design["performance"]["valid"]["n_constants"] == 2

    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    agents = status["agents"]
    assert status["ended"] == reason and agents["backend"] == backend
    assert agents["calls"] == agents["cap_calls"] == 1 and agents["blocked"] is None
    assert agents["dollars"] is None and agents["cap_dollars"] is None
    assert status["spend"]["dollars"] is None and status["spend"]["by_role"] == {"writer": None}
    study = json.loads((root / "study.json").read_text(encoding="utf-8"))
    assert study["experiment"]["run_by"]["model"] == label.lower() + "-default"
    assert study["experiment"]["search"]["budget"]["agent_dollars"] == "not_reported"
    report = (root / "report.md").read_text(encoding="utf-8")
    assert reason + ". Evaluations used" in report and "quadratic" in report

    capsys.readouterr()
    assert main(["status", folder, "--name", "t"]) == 0
    summary = capsys.readouterr().out
    assert main(["estimate", folder, "--name", "t"]) == 0
    estimate = capsys.readouterr().out
    assert f"Remaining {label} CLI calls: 0" in estimate
    for output in (summary, report):
        assert f"{label} CLI calls used 1 of 1" in output
    for output in (summary, report, estimate):
        assert "Dollar cost unavailable" in output and other not in output

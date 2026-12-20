"""Offline contract tests. No Codex installation, credentials or requests are needed."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evoloop import agents
from evoloop.model import codex_cli
from evoloop.model.base import BackendUnavailable, ModelClient, ModelError, QuotaExhausted, validate


@pytest.fixture
def backend(monkeypatch):
    cfg = SimpleNamespace(model=SimpleNamespace(call_timeout_seconds=30),
                          model_for=lambda role: "codex-default", effort_for=lambda role: "model_default")
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=AssertionError("unexpected subprocess")))
    return codex_cli.CodexCLIBackend(cfg)


def call(backend, role, context):
    return backend.call(role, agents.CORE + "\n\n" + agents.ROLES[role], json.dumps(context),
                        agents.SCHEMAS[role], context)


def fake_cli(monkeypatch, answer):
    seen = {}

    def run(argv, *, cwd, input, **kwargs):
        seen.update(argv=argv, cwd=cwd, prompt=input,
                    schema=json.loads(Path(argv[argv.index("--output-schema") + 1]).read_text()))
        Path(argv[argv.index("--output-last-message") + 1]).write_text(json.dumps(answer))
        event = dict(type="turn.completed", model="test-model", usage=dict(input_tokens=100, output_tokens=20))
        return subprocess.CompletedProcess(argv, 0, "log\n" + json.dumps(event), "")

    monkeypatch.setattr(subprocess, "run", run)
    return seen


def test_multiple_proposals_inherit_unchanged_blocks(monkeypatch, backend):
    context = dict(task="Improve the sorting routine.", request=dict(number_of_proposals=2),
                   blocks_you_may_change={"sort": {}, "options": {}})
    proposal = dict(name="name", family="family", hypothesis="faster", predicted_effect="lower runtime",
                    expected_gain=dict(gain=2.0, probability_better=.65), change_summary="summary")
    answer = dict(note="done", followed_notes=[],
                  proposals=[dict(proposal, blocks=dict(sort="return sorted(xs)", options=None)),
                             dict(proposal, blocks=dict(sort=None, options="opts = {'n': 4}"))])
    seen = fake_cli(monkeypatch, answer)
    result, usage = call(backend, "writer", context)
    assert [p["blocks"] for p in result["proposals"]] == [{"sort": "return sorted(xs)"}, {"options": "opts = {'n': 4}"}]
    assert usage == dict(model="test-model", cost_usd=None, input_tokens=100, output_tokens=20)
    assert not validate(answer, seen["schema"])
    assert validate(dict(answer, proposals=answer["proposals"][:1]), seen["schema"])
    assert context["task"] in seen["prompt"] and "notes_from_the_person" in seen["prompt"]
    assert "noise floor" in seen["prompt"] and "skill guidance" in seen["prompt"]
    argv = seen["argv"]
    assert argv[-1] == "-" and context["task"] not in " ".join(argv)
    assert "--model" not in argv and "--ephemeral" in argv and "--ignore-user-config" in argv
    assert argv[argv.index("--sandbox") + 1] == "read-only" and 'web_search="disabled"' in argv
    assert {"shell_tool", "unified_exec", "apps", "plugins", "hooks", "multi_agent_v2"} <= {
        argv[i + 1] for i, flag in enumerate(argv) if flag == "--disable"}
    assert not seen["cwd"].exists()


def test_explicit_model_and_effort(tmp_path):
    args = codex_cli.build_argv("codex", tmp_path, "test-model", "high")
    assert args[args.index("--model") + 1] == "test-model"
    assert 'model_reasoning_effort="high"' in args


@pytest.mark.parametrize("context", [
    dict(request=dict(number_of_proposals=1), blocks_you_may_change={}),
    dict(request=dict(number_of_proposals=True), blocks_you_may_change={"sort": {}}),
    dict(request=dict(number_of_proposals=1, move="hybrid"), blocks_you_may_change={"sort": {}},
         parents=[dict(candidate="C1"), dict(candidate="C1")]),
])
def test_invalid_writer_request_does_not_start_cli(backend, context):
    with pytest.raises(ModelError):
        call(backend, "writer", context)


def test_analyst_keeps_family_aliases_and_only_suggests_approaches_when_enabled(monkeypatch, backend):
    answer = dict(note="done", followed_notes=[], lessons=[], questions=[], new_approach="Change the partition.",
                  same_family=[dict(labels=["partition", "partitioning"], keep="partition")])
    fake_cli(monkeypatch, answer)
    assert call(backend, "analyst", {"approaches": []})[0] == answer
    assert call(backend, "analyst", {})[0] == dict(answer, new_approach=None)


def test_strategist_cannot_change_budget_or_horizon(monkeypatch, backend):
    context = dict(forecast_horizon=4, menu=dict(actions=dict(stay="stay", direction="note", shares="change share")))
    decision = dict(action="stay", args={"text": ""}, reason="progress", expects=dict(gain=1.0, within=4))
    answer = dict(note="done", followed_notes=[], decisions=[decision])
    seen = fake_cli(monkeypatch, answer)
    result, _ = call(backend, "strategist", context)
    assert result["decisions"][0]["args"] == {}
    assert "change share" not in seen["prompt"] and "shares" in context["menu"]["actions"]
    for bad in [dict(decision, action="shares"), dict(decision, expects=dict(gain=1, within=5))]:
        assert validate(dict(answer, decisions=[bad]), seen["schema"])
    with pytest.raises(ModelError, match="horizon"):
        call(backend, "strategist", dict(context, forecast_horizon=0))
    with pytest.raises(ModelError, match="Unsupported Codex role"):
        call(backend, "assessor", {})


@pytest.mark.parametrize("code,stdout,stderr", [
    (1, "", "You've hit your usage limit. PRIVATE"),
    (1, json.dumps(dict(type="error", message="usage_limit_reached PRIVATE")), ""),
    (0, json.dumps(dict(type="turn.failed", error=dict(message="out of credits PRIVATE"))), ""),
])
def test_usage_refusal_pauses_calls_without_charging_or_logging_secrets(monkeypatch, backend, caplog, code, stdout, stderr):
    run = Mock(return_value=subprocess.CompletedProcess([], code, stdout, stderr))
    monkeypatch.setattr(subprocess, "run", run)
    client = ModelClient(backend, max_calls=1)
    for _ in range(2):
        with pytest.raises(QuotaExhausted) as error:
            client.complete("analyst", "", "{}", {}, {})
        assert "PRIVATE" not in str(error.value)
    assert client.calls_used == 0 and client.paused() > 0 and run.call_count == 1
    assert "PRIVATE" not in caplog.text


def test_regular_error_cannot_leak_diagnostics_or_become_quota_refusal(monkeypatch, backend):
    event = json.dumps(dict(type="item.completed", item=dict(text="quota PRIVATE")))
    monkeypatch.setattr(subprocess, "run", Mock(return_value=subprocess.CompletedProcess([], 2, event, "PRIVATE")))
    with pytest.raises(ModelError, match="status 2") as error:
        call(backend, "analyst", {})
    assert "PRIVATE" not in str(error.value)


def test_schema_failure_retains_usage_without_echoing_answer(monkeypatch, backend):
    fake_cli(monkeypatch, {"PRIVATE": "invalid answer"})
    with pytest.raises(ModelError, match="schema") as error:
        call(backend, "analyst", {})
    assert "PRIVATE" not in str(error.value)
    assert error.value.usage["output_tokens"] == 20


@pytest.mark.parametrize("failure, hint", [
    (FileNotFoundError("PRIVATE"), "PATH"),
    (PermissionError("PRIVATE"), "PATH"),
    (subprocess.CompletedProcess([], 1, "", "Not signed in. PRIVATE"), "codex login"),
    (subprocess.CompletedProcess([], 0, json.dumps(dict(type="turn.failed", error={"code": "UNAUTHENTICATED"},
                                                        usage={"input_tokens": 0})), "PRIVATE"), "codex login"),
])
def test_startup_or_sign_in_refusal_pauses_without_charging(backend, failure, hint, caplog):
    subprocess.run.side_effect = [failure]
    client = ModelClient(backend, max_calls=1)
    for _ in range(2):
        with pytest.raises(BackendUnavailable, match=hint) as error:
            client.complete("analyst", "", "{}", {}, {})
        assert "PRIVATE" not in str(error.value)
    assert client.calls_used == 0 and subprocess.run.call_count == 1
    assert "PRIVATE" not in caplog.text + client.unavailable


@pytest.mark.parametrize("events", [
    [dict(type="turn.failed", error="Not signed in PRIVATE", usage=dict(input_tokens=23, output_tokens=7))],
    [dict(type="turn.completed", usage=dict(input_tokens=23, output_tokens=7)),
     dict(type="turn.failed", error="usage_limit_reached PRIVATE", usage=dict(input_tokens=0, output_tokens=False))],
    [dict(type="turn.completed", usage=dict(input_tokens=23, output_tokens=-1)),
     dict(type="turn.failed", error="PRIVATE", usage=dict(input_tokens="unknown", output_tokens=7))],
])
def test_failed_turn_with_usage_keeps_its_charge_and_counts(backend, events):
    stream = "\n".join(map(json.dumps, events))
    subprocess.run.side_effect = [subprocess.CompletedProcess([], 1, stream, "quota PRIVATE")]
    client = ModelClient(backend, max_calls=1)
    with pytest.raises(ModelError) as error:
        client.complete("analyst", "", "{}", {}, {})
    assert error.value.usage == dict(input_tokens=23, output_tokens=7, model="codex-default", cost_usd=None)
    assert "PRIVATE" not in str(error.value)
    assert client.calls_used == 1 and not client.paused() and not client.unavailable


def test_other_os_errors_do_not_expose_paths(backend):
    subprocess.run.side_effect = OSError("PRIVATE")
    with pytest.raises(ModelError) as error:
        call(backend, "analyst", {})
    assert "PRIVATE" not in str(error.value) and error.value.usage["model"] == "codex-default"


def test_successful_answer_with_authentication_words_remains_data(monkeypatch, backend):
    answer = dict(note="Not signed in. Usage limit reached.", followed_notes=[], lessons=[],
                  questions=[], new_approach=None, same_family=[])
    fake_cli(monkeypatch, answer)
    assert call(backend, "analyst", {})[0] == answer

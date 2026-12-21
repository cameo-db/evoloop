"""Offline protocol and accounting checks for the native Antigravity CLI backend."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evoloop import form
from evoloop.agents import AgentError, Agents, AgentsUnavailable
from evoloop.model import antigravity_cli
from evoloop.model.base import ModelError, QUOTA_RETRY_SECONDS, make_client
from evoloop.store import Store


ANALYSIS = dict(note="No new evidence.", followed_notes=[], lessons=[], questions=[],
                new_approach="Try a different split.", same_family=[])


def completed(*events, code=0, stderr=""):
    lines = [e if isinstance(e, str) else json.dumps(e) for e in events]
    return subprocess.CompletedProcess(["agy"], code, "\n".join(lines), stderr)


def result(reply=ANALYSIS, **fields):
    body = dict(status="SUCCESS", structured_output=reply, usage=dict(input_tokens=31, output_tokens=7))
    return dict(event="result", result={**body, **fields})


@pytest.fixture
def service(tmp_path, monkeypatch):
    settings, _ = form.resolve({"agents": {"backend": "antigravity_cli"}, "budget": {"model_calls": 3}})
    monkeypatch.setattr(antigravity_cli, "subprocess",
                        SimpleNamespace(run=Mock(side_effect=AssertionError("unexpected CLI invocation")),
                                        TimeoutExpired=subprocess.TimeoutExpired, DEVNULL=subprocess.DEVNULL,
                                        PIPE=subprocess.PIPE))
    return Agents(settings, str(tmp_path), Store(str(tmp_path / "run")))


def process(*responses):
    run = Mock(side_effect=list(responses))
    antigravity_cli.subprocess.run = run
    return run


def test_login_once_stdin_schema_permissions_and_cleanup(service):
    calls = []
    prompt = "Compare two routines.\nDo not send this text in command arguments."

    def run(args, **kw):
        calls.append((args, kw))
        if len(calls) == 1:
            assert args[1:] == ["login", "--status"] and kw["stdin"] == subprocess.DEVNULL
            return completed()
        assert "--no-server" in args and "--disable-slash-commands" in args
        assert not {"--dangerously-skip-permissions", "--continue", "--conversation", "--model", "--effort"} & set(args)
        assert "--input-format" in args and "--output-format" in args and args.count("stream-json") == 2
        assert "Compare two routines" not in " ".join(args)
        policy = json.loads(args[args.index("--settings") + 1])
        assert policy["toolPermission"] == "strict" and not policy["allowNonWorkspaceAccess"]
        assert {"read_file(*)", "write_file(*)", "command(*)", "mcp(*)", "read_url(*)", "execute_url(*)"} <= set(
            policy["permissions"]["deny"])
        schema = Path(args[args.index("--json-schema") + 1])
        assert schema.parent == kw["cwd"] and "lessons" in json.loads(schema.read_text())["required"]
        assert len(kw["input"].splitlines()) == 1
        event = json.loads(kw["input"])
        assert event["event"] == "user" and json.dumps(prompt) in event["message"]["content"]
        return completed(dict(event="init", init=dict(model="example-model")),
                         dict(event="step_update", step_update={"response_delta": "quota PRIVATE"}), result())

    antigravity_cli.subprocess.run = run
    for _ in range(2):
        assert service.call("analyst", {"task": prompt})["new_approach"] is None
    assert len(calls) == 3 and calls[1][1]["cwd"] != calls[2][1]["cwd"]
    assert all(not kw["cwd"].exists() for _, kw in calls)
    records = service.store.read("calls")
    assert all(c["model"] == "example-model" and c["tokens"] == {"in": 31, "out": 7} for c in records)
    assert "PRIVATE" not in str(records) and service.unpriced == 2


def test_strategist_respects_menu_horizon_and_role_overrides(service):
    agents = service.holder["settings"]["agents"]
    agents.update(models={"strategist": "test-model"}, efforts={"strategist": "low"})
    decision = dict(action="stay", args={"text": ""}, reason="Recent progress", expects=dict(gain=1, within=3))
    reply = dict(note="No change", followed_notes=[], decisions=[decision])
    run = process(completed(), completed(result(reply)))
    ctx = dict(forecast_horizon=3, menu={"actions": {"stay": "stay", "shares": "NOT_ALLOWED"}})
    assert service.call("strategist", ctx)["decisions"][0]["args"] == {}
    argv = run.call_args.args[0]
    assert argv[argv.index("--model") + 1] == "test-model" and argv[argv.index("--effort") + 1] == "low"
    assert "NOT_ALLOWED" not in run.call_args.kwargs["input"]
    for bad in (dict(decision, action="shares"), dict(decision, expects=dict(gain=1, within=4))):
        process(completed(result(dict(reply, decisions=[bad]))))
        with pytest.raises(AgentError, match="schema"):
            service.call("strategist", ctx)


def test_multiple_writer_proposals_keep_only_changed_blocks(service):
    base = dict(name="Sort", family="sorting", hypothesis="Reduce comparisons", predicted_effect="Faster",
                change_summary="Change the sort", expected_gain={"gain": 1, "probability_better": .8})
    proposals = [dict(base, blocks=dict(sort="return sorted(rows)", options=None)),
                 dict(base, blocks=dict(sort=None, options="reverse = True"))]
    process(completed(), completed(result(dict(note="Two ideas", followed_notes=[], proposals=proposals))))
    ctx = dict(request=dict(number_of_proposals=2), blocks_you_may_change=dict(sort={}, options={}))
    assert [p["blocks"] for p in service.call("writer", ctx)["proposals"]] == [
        {"sort": "return sorted(rows)"}, {"options": "reverse = True"}]


@pytest.mark.parametrize("failure", [
    FileNotFoundError("PRIVATE"), subprocess.TimeoutExpired(["agy"], 15),
    completed(code=1, stderr="PRIVATE authentication URL"),
])
def test_missing_prerequisites_pause_without_spending_calls(service, failure):
    run = process(failure)
    for _ in range(2):
        with pytest.raises(AgentsUnavailable, match="Antigravity"):
            service.call("analyst", {})
    assert run.call_count == 1 and service.count == service.client.calls_used == 0
    assert not service.store.read("calls") and "PRIVATE" not in service.available()


@pytest.mark.parametrize("failure, reason", [
    (completed(code=1, stderr="Error: not signed in; run 'agy login' PRIVATE"), "login required"),
    (completed(code=1, stderr="Account verification is required for your personal Antigravity plan. PRIVATE"),
     "requires account verification"),
    (completed(result(status="ERROR", error="ACCOUNT_VERIFICATION_REQUIRED PRIVATE", usage={}), code=1),
     "requires account verification"),
    (completed(code=1, stderr="quota exceeded PRIVATE, resets 4:30pm (UTC)"), "limit"),
    (OSError("PRIVATE"), "PATH"),
])
def test_refusal_after_preflight_pauses_without_charge(service, failure, reason, caplog):
    run = process(completed(), failure)
    for _ in range(2):
        with pytest.raises(AgentsUnavailable, match=reason) as error:
            service.call("analyst", {})
        assert "PRIVATE" not in str(error.value)
    assert run.call_count == 2 and service.count == service.client.calls_used == 0
    assert not service.store.read("calls") and (service.client.paused() > 0) == (reason == "limit")
    assert "PRIVATE" not in caplog.text + service.available()


def test_uncharged_refusal_uses_one_read_only_usage_check_and_reports_utc(service, caplog):
    reset = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0)
    row = f"Gemini Models\tWeekly Limit Remaining\t0%\t{reset:%Y-%m-%dT%H:%M:%SZ}\n"
    failure = result(status="ERROR", error="RESOURCE_EXHAUSTED PRIVATE", usage=dict(input_tokens=0, output_tokens=0))
    run = process(completed(), completed(failure, code=1), completed(row, stderr="PRIVATE"))
    for _ in range(2):
        with pytest.raises(AgentsUnavailable, match=f"{reset:%Y-%m-%d %H:%M:%S} UTC"):
            service.call("analyst", {})
    assert run.call_count == 3
    probe = run.call_args
    assert probe.args[0] == [service.client.backend.binary, "usage"]
    assert probe.kwargs["stdin"] == probe.kwargs["stderr"] == subprocess.DEVNULL
    assert probe.kwargs["cwd"] == run.call_args_list[1].kwargs["cwd"] and 0 < probe.kwargs["timeout"] <= 5
    assert service.client.paused_until == reset.timestamp()
    assert "reset unknown" not in caplog.text
    assert service.count == service.client.calls_used == 0 and not service.store.read("calls")
    assert not any((Path(service.store.dir) / ".call-slots").glob("[0-9]*"))
    assert "PRIVATE" not in caplog.text + service.available()


@pytest.mark.parametrize("status", [
    completed("Gemini Models\tWeekly Limit Remaining\t1%\t2099-01-01T12:00:00Z"),
    completed("Gemini Models\tWeekly Limit Remaining\t0%\t2000-01-01T12:00:00Z"),
    completed("Gemini Models\tWeekly Limit Remaining\t0%\t2099-02-31T12:00:00Z"),
    completed("Gemini Models\tWeekly Limit Remaining\t0%\t2099-01-01T12:00:00Z",
              "Other Models\tDaily Limit Remaining\t0%\t2099-01-02T12:00:00Z"),
    completed("Gemini Models\tWeekly Limit Remaining\t0%\t2099-01-01T12:00:00Z",
              "Other Models\tWeekly Limit Remaining\t75%\t2099-01-01T12:00:00Z"),
    completed("Gemini Models\tWeekly Limit Remaining\t0%\t2099-01-01T12:00:00Z", code=1),
    completed("PRIVATE"), OSError("PRIVATE"), subprocess.TimeoutExpired(["agy", "usage"], 5, output="PRIVATE"),
])
def test_unclear_or_failed_usage_check_keeps_default_pause(service, status, caplog):
    run = process(completed(), completed(code=1, stderr="quota exceeded PRIVATE"), status)
    with pytest.raises(AgentsUnavailable, match="limit"):
        service.call("analyst", {})
    assert run.call_count == 3 and service.count == service.client.calls_used == 0
    assert service.client.paused() == pytest.approx(QUOTA_RETRY_SECONDS, abs=2)
    assert "retry time, quota reset unknown" in caplog.text
    assert not service.store.read("calls") and "PRIVATE" not in caplog.text + service.available()


def test_authentication_words_in_a_successful_reply_are_data(service):
    note = "Account verification is required when the user is not signed in."
    process(completed(), completed(result(dict(ANALYSIS, note=note))))
    assert service.call("analyst", {})["note"] == note
    assert service.count == service.client.calls_used == 1 and not service.available()


@pytest.mark.parametrize("detail, tokens", [
    ("RESOURCE_EXHAUSTED", {"input_tokens": 31, "output_tokens": 7}),
    ("not signed in", {"input_tokens": 11}),
    ("ACCOUNT_VERIFICATION_REQUIRED", {"output_tokens": 4}),
])
def test_failed_turn_with_usage_keeps_the_call_and_token_counts(service, detail, tokens):
    run = process(completed(), completed(result(status="ERROR", error=detail + " PRIVATE", usage=tokens), code=1))
    with pytest.raises(AgentError) as error:
        service.call("analyst", {})
    record, = service.store.read("calls")
    assert service.count == service.client.calls_used == 1 and run.call_count == 2
    assert record["tokens"] == {"in": tokens.get("input_tokens"), "out": tokens.get("output_tokens")}
    assert "PRIVATE" not in str(record) + str(error.value)


@pytest.mark.parametrize("failure", [
    completed(), completed("not JSON PRIVATE"), completed("[]"), completed(result(), result()),
    completed(dict(event="init", init={"permission_mode": "always-proceed"}), result()),
    completed(dict(event="step_update", step_update={"step_type": "tool"}), result()),
    completed(dict(event="unexpected"), result()),
    completed(dict(event="result", result=[])), completed(result(None, response="PRIVATE")),
    completed(result({"note": "PRIVATE quota"})), completed(result(status="CANCELED")),
    completed(result(status="ERROR", error="PRIVATE failure")), completed(result(), code=2, stderr="PRIVATE"),
    subprocess.TimeoutExpired(["agy"], 5, output="PRIVATE"),
])
def test_invalid_or_failed_turn_is_charged_once_and_redacted(service, failure):
    run = process(completed(), failure)
    with pytest.raises(AgentError) as error:
        service.call("analyst", {})
    record, = service.store.read("calls")
    assert record["model"] == "antigravity-default" and record["cost_usd"] is None
    assert service.count == service.client.calls_used == 1 and service.client.paused() == 0
    assert "PRIVATE" not in str(error.value) + str(record)
    assert not run.call_args.kwargs["cwd"].exists()


def test_standalone_factory_and_invalid_role_never_start_cli(service):
    cfg = SimpleNamespace(model=SimpleNamespace(backend="antigravity_cli", max_concurrent_calls=1, max_retries=0),
                          budget=SimpleNamespace(max_model_calls=1))
    client = make_client(cfg)
    assert isinstance(client.backend, antigravity_cli.AntigravityCLIBackend)
    with pytest.raises(ModelError, match="Unsupported Antigravity role"):
        client.complete("assessor", "", "", {})
    with pytest.raises(AgentsUnavailable, match="translator"):
        service.call("translator", {})
    assert not service.count

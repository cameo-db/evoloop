"""Claude Code process failures and call accounting, with no CLI or account required."""
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evoloop import form
from evoloop.agents import AgentError, Agents, AgentsUnavailable
from evoloop.model import claude_code
from evoloop.store import Store


def completed(stdout="", stderr=""):
    return subprocess.CompletedProcess(["claude"], 1, stdout, stderr)


def failure(message, **fields):
    # Claude can report is_error even when subtype is "success".
    return completed(json.dumps(dict(type="result", subtype="success", is_error=True, result=message, **fields)))


@pytest.fixture
def service(tmp_path, monkeypatch):
    settings, _ = form.resolve({"agents": {"backend": "claude_code", "max_retries": 0},
                                "budget": {"model_dollars": 2, "model_calls": 3}})
    monkeypatch.setattr(claude_code, "subprocess", SimpleNamespace(
        run=Mock(side_effect=AssertionError("unexpected CLI call")), TimeoutExpired=subprocess.TimeoutExpired))
    return Agents(settings, str(tmp_path), Store(str(tmp_path / "run")))


@pytest.mark.parametrize("response, reason", [
    (FileNotFoundError("PRIVATE"), "PATH"),
    (PermissionError("PRIVATE"), "PATH"),
    (failure("Failed to authenticate: this login reached its time limit and cannot be renewed. Run PRIVATE",
             usage={"input_tokens": 0, "output_tokens": 0}, total_cost_usd=0), "login required"),
    (failure("PRIVATE", api_error_status=401), "login required"),
    (completed(stderr="Not logged in. Please run /login. PRIVATE"), "login required"),
    (failure("PRIVATE", api_error_status=402), "usage limit"),
    (completed(stderr="Usage limit reached. PRIVATE"), "usage limit"),
])
def test_refusals_pause_once_without_charging_or_exposing_diagnostics(service, response, reason, caplog):
    run = claude_code.subprocess.run
    run.side_effect = [response]
    for _ in range(2):
        with pytest.raises(AgentsUnavailable, match=reason) as error:
            service.call("analyst", {})
        assert "PRIVATE" not in str(error.value)
    assert run.call_count == 1 and service.count == service.client.calls_used == service.unpriced == 0
    assert not service.store.read("calls") and "PRIVATE" not in caplog.text + service.available()
    assert (service.client.paused() > 0) == (reason == "usage limit")


@pytest.mark.parametrize("response", [
    completed("not JSON PRIVATE"), completed(stderr="PRIVATE"), failure("PRIVATE", api_error_status=403),
    failure("PRIVATE", api_error_status=500), failure("PRIVATE", usage={"input_tokens": "PRIVATE"}),
    subprocess.TimeoutExpired(["PRIVATE"], 5, output="PRIVATE"), OSError("PRIVATE"),
])
def test_failed_turn_is_charged_once_and_diagnostics_are_redacted(service, response, caplog):
    claude_code.subprocess.run.side_effect = [response]
    with pytest.raises(AgentError) as error:
        service.call("analyst", {})
    record, = service.store.read("calls")
    assert service.count == service.client.calls_used == 1 and not service.available()
    assert "PRIVATE" not in str(error.value) + str(record) + caplog.text


def test_usage_on_a_failed_turn_is_preserved_even_if_it_mentions_login(service):
    claude_code.subprocess.run.side_effect = [failure("not signed in PRIVATE", total_cost_usd=.04,
                                                    usage={"input_tokens": 17}, modelUsage={"model": {"costUSD": .04}})]
    with pytest.raises(AgentError):
        service.call("analyst", {})
    record, = service.store.read("calls")
    assert "reported usage" in record["error"] and "settings" not in record["error"]
    assert record["cost_usd"] == service.dollars == .04 and record["model"] == "model"
    assert record["tokens"] == {"in": 17, "out": None}
    assert service.count == service.client.calls_used == 1 and not service.available()
    assert "PRIVATE" not in str(record)


@pytest.mark.parametrize("fields", [
    {"api_error_status": 401},
    {"api_error_status": 402, "total_cost_usd": 0, "usage": {"input_tokens": 0, "output_tokens": 0}},
    {"api_error_status": 500},
])
def test_model_costs_keep_a_failed_turn_charged_without_retry_or_pause(service, fields, caplog):
    service.client.max_retries = 1
    service.client.backoff_seconds = 0
    run = claude_code.subprocess.run
    run.side_effect = [failure("PRIVATE", modelUsage={"small": {"costUSD": .01}, "large": {"costUSD": .04}},
                               **fields)]
    with pytest.raises(AgentError) as error:
        service.call("analyst", {})
    record, = service.store.read("calls")
    assert "HTTP %d" % fields["api_error_status"] in record["error"]
    assert record["cost_usd"] == service.dollars == .05 and record["model"] == "large"
    assert run.call_count == service.count == service.client.calls_used == 1
    assert not service.available() and "PRIVATE" not in str(record) + str(error.value) + caplog.text


def test_model_tokens_alone_keep_a_failed_turn_charged(service):
    models = {"one": {"inputTokens": 3, "cacheCreationInputTokens": 2},
              "two": {"cacheReadInputTokens": 4, "outputTokens": 1}}
    claude_code.subprocess.run.side_effect = [failure("quota PRIVATE", modelUsage=models)]
    with pytest.raises(AgentError):
        service.call("analyst", {})
    record, = service.store.read("calls")
    assert record["tokens"] == {"in": 9, "out": 1} and record["cost_usd"] is None
    assert service.count == service.unpriced == 1 and not service.available()


def test_model_usage_does_not_replace_or_add_to_reported_totals():
    data = dict(type="result", subtype="success", result="{}", usage={"input_tokens": 3, "output_tokens": 2},
                total_cost_usd=.05, modelUsage={"one": {"inputTokens": 5, "outputTokens": 4, "costUSD": .06}})
    _, usage = claude_code.parse_output(json.dumps(data))
    assert usage == {"input_tokens": 3, "output_tokens": 2, "cost_usd": .05, "model": "one"}


def test_transient_retry_then_success_preserves_usage_and_does_not_scan_reply_text(service):
    service.client.max_retries = 1
    service.client.backoff_seconds = 0
    reply = dict(note="Not logged in. Check the quota.", lessons=[])
    success = dict(type="result", subtype="success", result=json.dumps(reply), total_cost_usd=.02,
                   usage=dict(input_tokens=4, cache_read_input_tokens=5, cache_creation_input_tokens=2, output_tokens=3))
    run = claude_code.subprocess.run
    run.side_effect = [failure("PRIVATE", api_error_status=429),
                       subprocess.CompletedProcess(["claude"], 0, json.dumps([success]), "PRIVATE")]
    assert service.call("analyst", {})["note"] == reply["note"]
    record, = service.store.read("calls")
    assert record["tokens"] == {"in": 11, "out": 3} and record["cost_usd"] == .02
    assert run.call_count == 2 and service.count == service.client.calls_used == 1
    assert not service.available() and "PRIVATE" not in str(record)


def test_billed_failure_is_recorded_before_another_call_can_start(service):
    service.client.max_retries = 1
    service.client.backoff_seconds = 0
    run = claude_code.subprocess.run
    run.side_effect = [failure("PRIVATE", api_error_status=500, total_cost_usd=.07)]
    with pytest.raises(AgentError):
        service.call("analyst", {})
    record, = service.store.read("calls")
    assert record["cost_usd"] == service.dollars == .07
    assert run.call_count == service.count == service.client.calls_used == 1

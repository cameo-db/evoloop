"""Exercise setup and call limits without launching Codex."""
from unittest.mock import Mock

import pytest

from evoloop import form, interview
from evoloop.agents import Agents, AgentsUnavailable
from evoloop.store import Store


def brief():
    return {"agents": {"backend": "codex_cli"}, "budget": {"model_calls": 10, "evaluations": 6}}


def test_codex_defaults_leave_other_backends_alone():
    settings, _ = form.resolve(brief())
    assert not form.codex_fault(settings)
    assert settings["agents"]["default_model"] == "codex-default"
    assert not form.review_points(settings) and settings["agents"]["fallbacks"] == "off"
    for backend in ("anthropic_api", "claude_code"):
        other = form.resolve({"agents": {"backend": backend}})[0]
        assert other["agents"]["default_model"] == form.DEFAULTS["agents"]["default_model"]
        assert form.review_points(other)


def test_interview_requires_codex_cap_just_once():
    project = {"agents": {"backend": "codex_cli"}}
    fields = [q["field"] for q in form.questions(project, everything=True)]
    assert fields.count("budget.model_calls") == 1 and "budget.model_dollars" not in fields
    questions = {q["field"]: q for q in interview.state(project)["questions"]}
    assert questions["budget.model_calls"]["required"]
    assert not {"budget.model_dollars", "audit.reviews", "agents.default_model"} & questions.keys()
    assert interview.record(project, "budget.model_calls", interview.KEEP)
    assert not interview.record(project, "budget.model_calls", 3)
    assert "budget.model_calls" not in [q["field"] for q in form.questions(project)]


@pytest.mark.parametrize("field,value", [
    ("budget.model_calls", None), ("budget.model_calls", 0), ("budget.model_calls", True),
    ("budget.model_dollars", 5), ("harness.coordinator", "agent"), ("harness.conductor", "agent"),
    ("variation.edit_format", "diff"), ("audit.reviews", "end"), ("harness.autonomy", "agentic"),
])
def test_incompatible_settings_never_reserve_or_start_calls(field, value, tmp_path):
    project = brief()
    form.put(project, field, value)
    settings, _ = form.resolve(project)
    backend = Mock()
    service = Agents(settings, str(tmp_path), Store(str(tmp_path)), backend=backend)
    with pytest.raises(AgentsUnavailable, match="codex_cli"):
        service.call("writer", {})
    assert service.count == 0
    backend.call.assert_not_called()


def test_codex_unsupported_roles_and_unpriced_calls(tmp_path):
    settings, _ = form.resolve(brief())
    backend = Mock()
    backend.call.return_value = ({"lessons": []}, {"cost_usd": None})
    store = Store(str(tmp_path))
    service = Agents(settings, str(tmp_path), store, backend=backend)
    for role in ("translator", "assessor", "coordinator"):
        with pytest.raises(AgentsUnavailable, match=role):
            service.call(role, {})
    backend.call.assert_not_called()
    for _ in range(4):
        service.call("analyst", {})
    resumed = Agents(settings, str(tmp_path), store, backend=backend)
    assert resumed.count == resumed.unpriced == 4 and not resumed.available()
    resumed.update(form.resolve(brief(), [{"kind": "set", "key": "budget.model_calls", "value": 4}])[0])
    with pytest.raises(AgentsUnavailable, match="cap of 4"):
        resumed.call("analyst", {})
    assert backend.call.call_count == 4


def test_timeout_retains_model_and_call_charge_without_leaking_output(tmp_path, monkeypatch):
    import subprocess

    settings, _ = form.resolve(brief())
    settings["agents"]["call_timeout_seconds"] = 120
    store = Store(str(tmp_path))
    service = Agents(settings, str(tmp_path), store)
    run = Mock(side_effect=subprocess.TimeoutExpired(["codex"], 120, output=b"PRIVATE"))
    monkeypatch.setattr(subprocess, "run", run)
    from evoloop.agents import AgentError
    with pytest.raises(AgentError, match="timed out after 120 seconds") as failed:
        service.call("analyst", {})
    record, = store.read("calls")
    assert record["id"] == failed.value.call_id and record["model"] == "codex-default"
    assert "PRIVATE" not in str(record) and record["cost_usd"] is None
    assert service.count == run.call_count == 1

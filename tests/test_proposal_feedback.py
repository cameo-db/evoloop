"""Only trusted refusal summaries reach the next writer."""
from concurrent.futures import Future
from unittest.mock import patch
import json

from evoloop.design import PROPOSAL_FEEDBACK_LIMIT
from test_warm_import_checks import controller  # noqa: F401


def collect(c, *sources, **updates):
    request = dict(mode="new", move="new_approach", source={}, allowed={"model": "structure"},
                   call="A1", proposals=[dict(name="PRIVATE proposal name", blocks={"model": f}) for f in sources])
    future = Future()
    future.set_result(dict(request, **updates))
    with patch.object(c.pool, "submit", return_value=future):
        c.writers.start(c.pool, c.view(), c.settings, 1)
    return c.collect(c.view())


def next_writer(c):
    return c.designer.prepare({"mode": "new"}, c.view(), c.settings)["context"]


def test_all_refused_variants_reach_next_writer_without_provider_errors(controller):
    c = controller
    c.designer.proposal_check.previous.update({8, 16})
    collect(c, "width=8", "width = 16")
    collect(c, refuse="PRIVATE provider refusal", call="A2")
    context = next_writer(c)
    assert context["rejected_proposals_to_avoid"] == [
        {"reason": "duplicate width", "blocks": {"model": "width = 8"}},
        {"reason": "duplicate width", "blocks": {"model": "width = 16"}}]
    assert not context["recent"] and "PRIVATE" not in json.dumps(context)
    assert not c.pending and c.spent(c.view()) == 0
    assert all(r["charge"] == 0 and r["purpose"] == "not_run" for r in c.view().runs.values())


def test_sibling_feedback_precedes_evaluation_and_excludes_unrelated_errors(controller):
    c = controller
    view = collect(c, "width = 0", "width = 8", "width = (")
    assert len(c.pending) == 1 and view.runs["R1"]["charge"] == 1
    assert c.designer.blocks("C1") == {"model": "width = 8"}
    assert next_writer(c)["rejected_proposals_to_avoid"] == [
        {"reason": "Invalid width", "blocks": {"model": "width = 0"}}]
    collect(c, "width = 8")
    assert next_writer(c)["rejected_proposals_to_avoid"][0] == {
        "reason": "duplicate width", "blocks": {"model": "width = 8"}}


def test_feedback_is_bounded_deduplicated_revalidated_and_current(controller):
    c = controller
    for i in range(PROPOSAL_FEEDBACK_LIMIT + 1):
        collect(c, f"width = {-i}")
    collect(c, "width = -1")
    entries = next_writer(c)["rejected_proposals_to_avoid"]
    assert len(entries) == PROPOSAL_FEEDBACK_LIMIT and entries[0]["blocks"]["model"] == "width = -1"
    assert len({e["blocks"]["model"] for e in entries}) == len(entries)
    c.store.append("runs", dict(id="R90", candidate=None, period=0, purpose="not_run",
                                performance={"status": "not_run"}, history={"proposal_feedback": [
                                    {"reason": "duplicate width", "blocks": {"model": "width = PRIVATE()"}},
                                    {"reason": "PRIVATE", "blocks": {"model": "width = 8"}},
                                    {"reason": "Invalid width", "blocks": {"model": "width = 8 # PRIVATE"}}]}))
    assert "PRIVATE" not in json.dumps(next_writer(c))
    c.settings["_period"] = 1
    assert "rejected_proposals_to_avoid" not in next_writer(c)


def test_trials_and_searches_check_against_pending_designs(controller):
    c = controller
    collect(c, "width = 8")
    view = collect(c, "width=8", purpose="trial")
    assert "Same width as C1" in view.runs["R2"]["performance"]["reason"]
    view = collect(c, "width=8", "width = 16")
    assert c.designer.blocks("C2") == {"model": "width = 16"}
    assert "Same width as C1" in view.runs["R3"]["history"]["not_chosen"][0]
    c.backend.submit.assert_not_called()


def test_plain_checks_cannot_echo_raw_rejection_messages(controller):
    c = controller
    c.designer.proposal_check = lambda blocks, view: "PRIVATE validator error"
    collect(c, "width = 8")
    context = next_writer(c)
    assert "rejected_proposals_to_avoid" not in context and "PRIVATE" not in json.dumps(context)

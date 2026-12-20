"""Only trusted, project-specific refusal summaries reach the next writer."""
from concurrent.futures import Future
import json

from evoloop.design import PROPOSAL_FEEDBACK_LIMIT
from test_abc_guard import guard as abc_guard, saved_run  # noqa: F401
from test_warm_import_checks import controller  # noqa: F401


def collect(c, *formulas, **updates):
    request = dict(mode="new", move="new_approach", source={}, allowed={"numerator": "structure"},
                   call="A1", proposals=[dict(name="PRIVATE proposal name", blocks={"numerator": f}) for f in formulas])
    future = Future()
    future.set_result(dict(request, **updates))
    c.designing.append((future, "new", {}))
    return c.collect(c.view())


def next_writer(c):
    return c.designer.prepare({"mode": "new"}, c.view(), c.settings)["context"]


def test_all_refused_variants_reach_next_writer_without_provider_errors(controller, tmp_path):
    c = controller
    old = saved_run(tmp_path, [("num = a * c", "done", .5), ("num = a * c * dhs", "done", .6)])
    c.designer.proposal_check.add_history(old, tmp_path / "features.npz")
    collect(c, "num = 2 * a * c", "num = a * c * dhs")
    collect(c, refuse="PRIVATE provider refusal", call="A2")
    context = next_writer(c)
    assert context["rejected_proposals_to_avoid"] == [
        {"reason": "duplicate predictions", "blocks": {"numerator": "num = 2 * a * c"}},
        {"reason": "duplicate predictions", "blocks": {"numerator": "num = a * c * dhs"}}]
    assert not context["recent"] and "PRIVATE" not in json.dumps(context)
    assert not c.pending and c.spent(c.view()) == 0
    assert all(r["charge"] == 0 and r["purpose"] == "not_run" for r in c.view().runs.values())


def test_sibling_feedback_precedes_evaluation_and_excludes_unrelated_errors(controller):
    c = controller
    view = collect(c, "num = a / 0", "num = a * c", "num = (")
    assert len(c.pending) == 1 and view.runs["R1"]["charge"] == 1
    assert c.designer.blocks("C1") == {"numerator": "num = a * c"}
    assert next_writer(c)["rejected_proposals_to_avoid"] == [
        {"reason": "invalid formula", "blocks": {"numerator": "num = a / 0"}}]
    collect(c, "num = a * c")
    assert next_writer(c)["rejected_proposals_to_avoid"][0] == {
        "reason": "duplicate predictions", "blocks": {"numerator": "num = a * c"}}


def test_feedback_is_bounded_deduplicated_revalidated_and_current(controller):
    c = controller
    for i in range(PROPOSAL_FEEDBACK_LIMIT + 1):
        collect(c, f"num = a * c + {i}")
    collect(c, "num = a * c + 1")
    entries = next_writer(c)["rejected_proposals_to_avoid"]
    assert len(entries) == PROPOSAL_FEEDBACK_LIMIT and entries[0]["blocks"]["numerator"] == "num = a * c + 1"
    assert len({e["blocks"]["numerator"] for e in entries}) == len(entries)
    c.store.append("runs", dict(id="R90", candidate=None, period=0, purpose="not_run",
                                performance={"status": "not_run"}, history={"proposal_feedback": [
                                    {"reason": "duplicate predictions", "blocks": {"numerator": "num = PRIVATE()"}},
                                    {"reason": "PRIVATE", "blocks": {"numerator": "num = a * c"}},
                                    {"reason": "invalid formula", "blocks": {"numerator": "num = a * c # PRIVATE"}}]}))
    assert "PRIVATE" not in json.dumps(next_writer(c))
    c.settings["_period"] = 1
    assert "rejected_proposals_to_avoid" not in next_writer(c)


def test_plain_checks_cannot_echo_raw_rejection_messages(controller):
    c = controller
    c.designer.proposal_check = lambda blocks, view: "PRIVATE validator error"
    collect(c, "num = a * c")
    context = next_writer(c)
    assert "rejected_proposals_to_avoid" not in context and "PRIVATE" not in json.dumps(context)

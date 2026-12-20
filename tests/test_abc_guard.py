"""Synthetic checks for the optional, label-free ABC proposal guard."""

from pathlib import Path

import numpy as np
import pytest

from evoloop import form
from evoloop.design import Designer
from evoloop.store import Store, View, write_json


def parse_rule(source):
    # A closed set of test formulas. Proposed source is never executed.
    rules = {
        "num = a * c": lambda x, c: x["a"] * c,
        "num = 2 * a * c": lambda x, c: 2 * x["a"] * c,
        "num = a * hic": lambda x, c: x["a"] * x["hic"],
        "num = a * c * dhs": lambda x, c: x["a"] * c * x["dhs"],
        "num = a / 0": lambda x, c: x["a"] / 0,
    }
    if source.strip() not in rules:
        raise ValueError("Unknown formula")
    return rules[source.strip()]


def predict(inputs, rule, use_hic):
    pl = inputs["pl"]
    num = rule(inputs, np.where(np.isnan(inputs["hic"]), pl, inputs["hic"]) if use_hic else pl)
    groups = inputs["gene"]
    return num / np.bincount(groups, weights=num)[groups]


@pytest.fixture
def guard(tmp_path, monkeypatch):
    # The example lives outside the installed package.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "examples" / "abc"))
    from abc_guard import ABCGuard

    path = tmp_path / "features.npz"
    np.savez(path, a=[1., 2., 3., 2., 1., 4.], gene=[0, 0, 0, 1, 1, 1], d=np.arange(6),
             dhs=[1., 1., 1., 1., 2., 1.], pl=[3., 2., 1., 1., 1., 1.], hic=np.ones(6),
             labels=np.array([None], dtype=object))  # Loading this would require pickle.
    return ABCGuard(path, parse_rule, predict, lambda cid: {"numerator": "num = a * c"})


def previous(status="done", period=0):
    run = dict(id="R1", candidate="C1", period=period, history={}, performance={"status": status, "score": 0.5})
    return View({"R1": run}, {}, {})


@pytest.mark.parametrize("status", ["designed", "queued", "running", "done"])
def test_normalization_cancels_scale_for_pending_and_completed_designs(guard, status):
    assert "labels" not in guard.inputs
    assert "C1" in guard({"numerator": "num = 2 * a * c"}, previous(status))


def test_matching_sample_and_matching_one_condition_are_insufficient(guard):
    # Only the second group differs. Even a perfect sample match must be verified.
    guard.index = np.array([0, 1, 2])
    assert guard({"numerator": "num = a * c * dhs"}, previous()) is None
    # The Hi-C predictions agree everywhere, but the other condition differs.
    assert guard({"numerator": "num = a * hic"}, previous()) is None


@pytest.mark.parametrize("status,period", [("failed", 0), ("invalid", 0), ("not_run", 0),
                                            ("stopped_early", 0), ("done", 1)])
def test_ineligible_runs_do_not_block_a_new_design(guard, status, period):
    assert guard({"numerator": "num = 2 * a * c"}, previous(status, period)) is None


def test_invalid_rules_and_nonfinite_predictions_are_refused(guard):
    for blocks in ({}, {"numerator": "num = unknown()"}, {"numerator": "num = a / 0"}):
        assert guard(blocks, previous())
    guard.predict = lambda *_: np.full(6, np.nan)
    assert "finite" in guard({"numerator": "num = a * c"}, previous())


def test_feedback_retains_only_a_canonical_arithmetic_assignment(guard):
    fault = "Same normalized predictions as PRIVATE"
    source = "num = a*c*sqrt(dhs) / log1p(1+d) # PRIVATE"
    assert guard.refusal_feedback({"numerator": source}, fault) == {
        "reason": "duplicate predictions", "blocks": {"numerator": "num = a * c * sqrt(dhs) / log1p(1 + d)"}}
    for bad in ("num = a * c; x = 2", "num = unsafe(a)", "num = x.a", "num = a[0]", "num = 'text'",
                "num = a ** c", "num = sqrt(a, c)", "num = a + flag", "num = (", "num = a" + "* c" * 200):
        assert guard.refusal_feedback({"numerator": bad}, fault) is None


def test_a_missing_or_unreadable_old_formula_cannot_block_a_valid_proposal(guard):
    for old in ({}, {"numerator": "num = unknown()"}):
        guard.blocks = lambda cid: old
        assert guard({"numerator": "num = a * c"}, previous()) is None


def test_designer_can_select_an_alternative_without_launching_a_job(guard, tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "rule.py").write_text(
        "# EVOLVE-BLOCK-START name=numerator kind=structure\nnum = a * c\n# EVOLVE-BLOCK-END\n")
    settings, _ = form.resolve({"budget": {"evaluations": 3}, "evaluation": {"noise": 0.01}})
    store = Store(str(tmp_path / "run"))
    designer = Designer(str(tmp_path), store.dir, store, None)
    guard.blocks = designer.blocks
    designer.proposal_check = guard
    store.append("runs", designer.baseline(View.load(store, settings), settings))
    view = View.load(store, settings)
    duplicate = {"blocks": {"numerator": "num = 2 * a * c"}}
    unique = {"blocks": {"numerator": "num = a * c * dhs"}}
    request = dict(source=designer.blocks("C1"), allowed={"numerator": "structure"}, mode="new",
                   move="new_approach", purpose="trial", proposals=[duplicate])
    run, reason = designer.commit(request, view, settings)
    assert run is None and "C1" in reason
    request.update(purpose="search", proposals=[duplicate, unique])
    run, reason = designer.commit(request, view, settings)
    assert not reason and run["candidate"] == "C2"
    assert designer.blocks("C2") == unique["blocks"]
    assert "C1" in run["history"]["not_chosen"][0]


def saved_run(tmp_path, rows):
    folder = tmp_path / "earlier"
    store = Store(str(folder))
    for i, (source, status, score) in enumerate(rows, 1):
        cid, rid = f"C{i}", f"R{i}"
        store.append("runs", dict(id=rid, candidate=cid, performance={"status": "designed"}))
        store.append("runs", dict(id=rid, performance={"status": status, "score": score}))
        dest = folder / "candidates" / cid
        dest.mkdir(parents=True)
        write_json(str(dest / "blocks.json"), {"numerator": source})
    return folder


def test_history_is_opt_in_and_local_seeds_take_precedence(guard, tmp_path):
    folder = saved_run(tmp_path, [("num = a * c", "done", 0.5), ("num = a * c * dhs", "done", 0.6)])
    new = {"numerator": "num = a * c * dhs"}
    local = previous("queued")
    assert guard(new, local) is None
    assert guard.add_history(folder, tmp_path / "features.npz") == 2
    assert guard.add_history(folder, tmp_path / "features.npz") == 0
    assert "earlier/C2" in guard(new, local)
    assert "as C1 " in guard({"numerator": "num = 2 * a * c"}, local)
    assert "earlier/C1" in guard({"numerator": "num = 2 * a * c"}, View({}, {}, {}))
    assert len(local.runs) == 1 and not local.scored()


def test_history_confirms_sample_matches_on_every_row_and_both_conditions(guard, tmp_path):
    folder = saved_run(tmp_path, [("num = a * c", "done", 0.5)])
    guard.index = np.array([0, 1, 2])
    guard.add_history(folder, tmp_path / "features.npz")
    empty = View({}, {}, {})
    assert guard({"numerator": "num = a * c * dhs"}, empty) is None
    assert guard({"numerator": "num = a * hic"}, empty) is None
    assert "earlier/C1" in guard({"numerator": "num = 2 * a * c"}, empty)


def test_history_ignores_unfinished_failed_and_unscored_formulas(guard, tmp_path):
    rows = [("num = a * c", state, 0.6) for state in ("running", "failed", "invalid", "stopped_early")]
    rows += [("num = a * c", "done", score) for score in (None, True, float("nan"))]
    folder = saved_run(tmp_path, rows)
    assert guard.add_history(folder, tmp_path / "features.npz") == 0
    assert guard({"numerator": "num = a * c"}, View({}, {}, {})) is None


@pytest.mark.parametrize("name", ["a", "dhs", "d", "pl", "hic", "gene"])
def test_history_requires_matching_features_in_order(guard, tmp_path, name):
    folder = saved_run(tmp_path, [("num = a * c", "done", 0.5)])
    old = {key: value.copy() for key, value in guard.inputs.items()}
    old[name][0] += 1
    np.savez(tmp_path / "prior.npz", **old)
    with pytest.raises(ValueError, match=f"feature differs: {name}"):
        guard.add_history(folder, tmp_path / "prior.npz")
    assert guard({"numerator": "num = a * c"}, View({}, {}, {})) is None


def test_history_allows_the_same_missing_contacts_and_never_loads_labels(guard, tmp_path):
    folder = saved_run(tmp_path, [("num = a * c", "done", 0.5)])
    guard.inputs["hic"][2] = np.nan
    np.savez(tmp_path / "prior.npz", **guard.inputs, labels=np.array([None], dtype=object))
    assert guard.add_history(folder, tmp_path / "prior.npz") == 1
    assert "earlier/C1" in guard({"numerator": "num = 2 * a * c"}, View({}, {}, {}))


@pytest.mark.parametrize("include_proposals", [False, True])
def test_bad_prior_formula_cannot_leave_partial_history(guard, tmp_path, include_proposals):
    folder = saved_run(tmp_path, [("num = a * c", "done", 0.5), ("num = unknown()", "done", 0.4)])
    save_reply(folder, "A1", [proposal("num = a * hic")])
    with pytest.raises(ValueError, match="Unknown formula"):
        guard.add_history(folder, tmp_path / "features.npz", include_proposals=include_proposals)
    assert not guard.samples
    for source in ("num = a * c", "num = a * hic"):
        assert guard({"numerator": source}, View({}, {}, {})) is None


def proposal(source):
    return {"blocks": {"numerator": source}}


def save_reply(folder, aid, proposals, **fields):
    store = Store(str(folder))
    store.append("calls", dict({"id": aid, "role": "writer"}, **fields))
    replies = folder / "replies"
    replies.mkdir(exist_ok=True)
    write_json(str(replies / (aid + ".json")), {"proposals": proposals})


def test_proposal_history_is_opt_in_and_identifies_the_first_valid_reply(guard, tmp_path):
    folder = saved_run(tmp_path, [("num = a * hic", "done", .4)])
    save_reply(folder, "A7", [proposal("num = a * hic"), proposal("num = a * c")])
    save_reply(folder, "A9", [proposal("num = a * c")])
    empty, features = View({}, {}, {}), tmp_path / "features.npz"
    assert guard.add_history(folder, features) == 1
    assert guard({"numerator": "num = 2 * a * c"}, empty) is None
    assert guard.add_history(folder, features, include_proposals=True) == 1
    assert guard.add_history(folder, features, include_proposals=True) == 0
    assert "earlier/replies/A7.json#2" in guard({"numerator": "num = 2 * a * c"}, empty)
    assert "earlier/C1" in guard({"numerator": "num = a * hic"}, empty)
    assert "as C1 " in guard({"numerator": "num = 2 * a * c"}, previous())


def test_valid_writer_proposal_counts_even_if_the_old_job_failed(guard, tmp_path):
    folder = saved_run(tmp_path, [("num = a * c", "failed", None)])
    save_reply(folder, "A4", [proposal("num = a * c")])
    guard.index = np.array([0, 1, 2])
    assert guard.add_history(folder, tmp_path / "features.npz", include_proposals=True) == 1
    empty = View({}, {}, {})
    assert guard({"numerator": "num = a * c * dhs"}, empty) is None  # sample alone agrees
    assert guard({"numerator": "num = a * hic"}, empty) is None  # only one contact condition agrees
    assert "earlier/replies/A4.json#1" in guard({"numerator": "num = 2 * a * c"}, empty)


def test_invalid_replies_do_not_hide_valid_siblings_or_register_untrusted_text(guard, tmp_path):
    folder = saved_run(tmp_path, [("num = a * hic", "done", .4)])
    save_reply(folder, "A1", [proposal("num = a * c")], role="analyst")
    save_reply(folder, "A2", [proposal("num = a * c")], error="call failed")
    save_reply(folder, "A3", None)
    save_reply(folder, "A4", [])
    (folder / "replies" / "A4.json").write_text('{"proposals": [')
    store = Store(str(folder))
    store.append("calls", {"id": "A5", "role": "writer"})  # missing file
    store.append("calls", {"id": "../A6", "role": "writer"})
    write_json(str(folder / "A6.json"), {"proposals": [proposal("num = a * c")]})
    invalid = [None, {}, {"blocks": []}, proposal(None), proposal(3), proposal("  "),
               proposal("num = unknown()"), proposal("num = a / 0"),
               dict(proposal("num = a * c"), edits=[{"find": "a", "replace": "b"}])]
    save_reply(folder, "A7", invalid + [proposal("num = a * c * dhs")])
    assert guard.add_history(folder, tmp_path / "features.npz", include_proposals=True) == 2
    empty = View({}, {}, {})
    assert guard({"numerator": "num = a * c"}, empty) is None
    assert "earlier/replies/A7.json#10" in guard({"numerator": "num = a * c * dhs"}, empty)

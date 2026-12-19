"""Synthetic checks for the optional, label-free ABC proposal guard."""

from pathlib import Path

import numpy as np
import pytest

from evoloop import form
from evoloop.design import Designer
from evoloop.store import Store, View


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
    num = rule(inputs, inputs["hic" if use_hic else "pl"])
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

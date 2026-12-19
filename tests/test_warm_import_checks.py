"""Offline warm starts use the same trusted proposal check as writer designs."""
import json
from unittest.mock import Mock

import pytest

from evoloop.controller import Controller
from evoloop.store import Store
from test_abc_guard import guard as abc_guard  # noqa: F401  (shared pytest fixture)
from test_core import row


def marked(formula):
    return f"# EVOLVE-BLOCK-START name=numerator kind=structure\n{formula}\n# EVOLVE-BLOCK-END\n"


@pytest.fixture
def controller(tmp_path, abc_guard):
    base = tmp_path / "base"
    base.mkdir()
    (base / "rule.py").write_text(marked("num = a * hic"))
    (tmp_path / "brief.yaml").write_text(json.dumps({
        "agents": {"backend": "stub"}, "budget": {"evaluations": 3}, "evaluation": {"seed": 17},
        "objective": {"direction": "maximize"}, "compute": {"scheduler": "local", "gpus_per_job": 0},
    }))
    c = Controller(str(tmp_path), "target", backend=Mock(), agent_backend=Mock())
    abc_guard.blocks = c.designer.blocks
    c.designer.proposal_check = abc_guard
    try:
        yield c
    finally:
        c.pool.shutdown()


def import_request(tmp_path, kind, formulas):
    runs = [row(i, 1 / i) for i in range(1, len(formulas) + 1)]
    request = {"kind": "import", "top": len(runs)}
    if kind == "study":
        models = [{"id": r["model"], "code": marked(f)} for r, f in zip(runs, formulas)]
        study = tmp_path / "study.json"
        study.write_text(json.dumps({"models": models, "runs": runs}))
        return dict(request, study=str(study))
    source = tmp_path / "previous"
    store = Store(str(source))
    for run, formula in zip(runs, formulas):
        store.append("runs", run)
        folder = source / "candidates" / run["candidate"]
        folder.mkdir(parents=True)
        (folder / "blocks.json").write_text(json.dumps({"numerator": formula}))
    return dict(request, source=str(source))


@pytest.mark.parametrize("kind", ["run", "study"])
def test_import_checks_pending_seeds_and_keeps_distinct_designs(controller, tmp_path, kind):
    c = controller
    formulas = ["num = a * c", "num = 2 * a * c", "num = a * c", "num = a * c * dhs"]
    c.take(import_request(tmp_path, kind, formulas))
    assert [r["candidate"] for r in c.pending] == ["C1", "C2"]
    assert [c.designer.blocks(r["candidate"])["numerator"].strip() for r in c.pending] == [formulas[0], formulas[-1]]
    assert [r["history"]["lineage"] for r in c.pending] == ["L1", "L2"]
    assert all(r["purpose"] == "import" and r["seed"] == 17 for r in c.pending)
    assert not c.view().scored()  # Only a fresh evaluation can promote a seed.
    entry = c.store.read("ledger")[-1]
    reasons = entry["refused"] if kind == "run" else [idea["why_not_fitted"] for idea in c.store.read("ideas")]
    assert any("Same normalized predictions as C1" in reason for reason in reasons)
    assert any("an exact copy of C1" in reason for reason in reasons)


@pytest.mark.parametrize("kind", ["run", "study"])
def test_invalid_import_never_gets_an_evaluation(controller, tmp_path, kind):
    c = controller
    c.take(import_request(tmp_path, kind, ["num = unknown()"]))
    assert not c.pending and not c.view().runs
    assert not c.store.read("models") and not c.store.read("recipes")
    assert not c.store.read("calls") and not c.spent(c.view())
    c.backend.submit.assert_not_called()
    entry = c.store.read("ledger")[-1]
    assert not entry["imported"]
    reason = entry["refused"][0] if kind == "run" else c.store.read("ideas")[0]["why_not_fitted"]
    assert "Unknown formula" in reason


def test_baseline_and_deliberate_refits_bypass_proposal_check(controller):
    c = controller
    c.designer.proposal_check = Mock(return_value="would refuse the baseline")
    c.queue(c.designer.baseline(c.view(), c.settings))
    for purpose in ("recheck", "reference", "noise", "control", "final", "rerun"):
        repeat = c.designer.again(c.view(), "C1", purpose, 18, c.settings)
        assert repeat["candidate"] == "C1" and repeat["purpose"] == purpose
    c.designer.proposal_check.assert_not_called()

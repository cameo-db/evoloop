"""Offline warm starts use the same trusted proposal check as writer designs."""
import json
import re
from unittest.mock import Mock

import pytest

from evoloop.controller import Controller
from evoloop.store import Store
from test_core import row


def marked(source):
    return f"# EVOLVE-BLOCK-START name=model kind=structure\n{source}\n# EVOLVE-BLOCK-END\n"


def width(blocks):
    match = re.fullmatch(r"width\s*=\s*(-?\d+)", blocks.get("model", "").strip())
    return int(match[1]) if match else None


class WidthCheck:
    """A synthetic validator that treats different spellings of one width as duplicates."""

    def __init__(self, read_blocks):
        self.read_blocks = read_blocks
        self.previous = set()

    def __call__(self, blocks, view):
        value = width(blocks)
        if value is None or value <= 0:
            return "Invalid width"
        if value in self.previous:
            return "Same width as PRIVATE previous design"
        for cid in view.cands:
            if value == width(self.read_blocks(cid)):
                return f"Same width as {cid}"

    @staticmethod
    def refusal_feedback(blocks, reason):
        value = width(blocks)
        if value is None:
            return None
        if reason.startswith(("Same width as ", "an exact copy of ")):
            reason = "duplicate width"
        if reason in ("duplicate width", "Invalid width"):
            return {"reason": reason, "blocks": {"model": f"width = {value}"}}


@pytest.fixture
def controller(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "model.py").write_text(marked("width = 4"))
    (tmp_path / "brief.yaml").write_text(json.dumps({
        "agents": {"backend": "stub"}, "budget": {"evaluations": 3}, "evaluation": {"seed": 17},
        "objective": {"direction": "maximize"}, "compute": {"scheduler": "local", "gpus_per_job": 0},
    }))
    c = Controller(str(tmp_path), "target", backend=Mock(), agent_backend=Mock())
    c.designer.proposal_check = WidthCheck(c.designer.blocks)
    try:
        yield c
    finally:
        c.pool.shutdown()


def import_request(tmp_path, kind, sources):
    runs = [row(i, 1 / i) for i in range(1, len(sources) + 1)]
    request = {"kind": "import", "top": len(runs)}
    if kind == "study":
        models = [{"id": r["model"], "code": marked(f)} for r, f in zip(runs, sources)]
        study = tmp_path / "study.json"
        study.write_text(json.dumps({"models": models, "runs": runs}))
        return dict(request, study=str(study))
    previous = tmp_path / "previous"
    store = Store(str(previous))
    for run, source in zip(runs, sources):
        store.append("runs", run)
        folder = previous / "candidates" / run["candidate"]
        folder.mkdir(parents=True)
        (folder / "blocks.json").write_text(json.dumps({"model": source}))
    return dict(request, source=str(previous))


@pytest.mark.parametrize("kind", ["run", "study"])
def test_import_checks_pending_seeds_and_keeps_distinct_designs(controller, tmp_path, kind):
    c = controller
    sources = ["width = 8", "width=8", "width = 8", "width = 16"]
    c.take(import_request(tmp_path, kind, sources))
    assert [r["candidate"] for r in c.pending] == ["C1", "C2"]
    assert [c.designer.blocks(r["candidate"])["model"].strip() for r in c.pending] == [sources[0], sources[-1]]
    assert [r["history"]["lineage"] for r in c.pending] == ["L1", "L2"]
    assert all(r["purpose"] == "import" and r["seed"] == 17 for r in c.pending)
    assert not c.view().scored()  # Only a fresh evaluation can promote a seed.
    entry = c.store.read("ledger")[-1]
    reasons = entry["refused"] if kind == "run" else [idea["why_not_fitted"] for idea in c.store.read("ideas")]
    assert any("Same width as C1" in reason for reason in reasons)
    assert any("an exact copy of C1" in reason for reason in reasons)


@pytest.mark.parametrize("kind", ["run", "study"])
def test_invalid_import_never_gets_an_evaluation(controller, tmp_path, kind):
    c = controller
    c.take(import_request(tmp_path, kind, ["width = 0"]))
    assert not c.pending and not c.view().runs
    assert not c.store.read("models") and not c.store.read("recipes")
    assert not c.store.read("calls") and not c.spent(c.view())
    c.backend.submit.assert_not_called()
    entry = c.store.read("ledger")[-1]
    assert not entry["imported"]
    reason = entry["refused"][0] if kind == "run" else c.store.read("ideas")[0]["why_not_fitted"]
    assert "Invalid width" in reason


def test_baseline_and_deliberate_refits_bypass_proposal_check(controller):
    c = controller
    c.designer.proposal_check = Mock(return_value="would refuse the baseline")
    c.queue(c.designer.baseline(c.view(), c.settings))
    for purpose in ("recheck", "reference", "noise", "control", "final", "rerun"):
        repeat = c.designer.again(c.view(), "C1", purpose, 18, c.settings)
        assert repeat["candidate"] == "C1" and repeat["purpose"] == purpose
    c.designer.proposal_check.assert_not_called()

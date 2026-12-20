"""Offline reporting should account for reservations without charging them as completed calls."""
import time
from pathlib import Path

import pytest

from evoloop import cli, form, report
from evoloop.controller import Controller
from evoloop.store import write_json
from helpers import search
from test_core import row, view_of


@pytest.mark.parametrize("backend", ["codex_cli", "antigravity_cli"])
def test_estimate_tracks_live_reservations_only(tmp_path, capsys, backend):
    folder = search(tmp_path, agents__backend=backend, budget__model_dollars=None, budget__model_calls=4,
                    harness__level="minimal", variation__proposals_per_slot=1, space__settings="fixed")
    controller = Controller(folder, "t")
    controller.pool.shutdown()
    controller.begin()
    controller.store.append("calls", {"id": "A1", "role": "writer"})
    controller.agents.count = 2  # A2 is reserved but has no record yet.
    snap = report.snapshot(controller, controller.view())
    path = str(Path(controller.run_dir) / "status.json")

    def estimate(**changes):
        write_json(path, dict(snap, **changes))
        assert cli.main(["estimate", folder, "--name", "t"]) == 0
        return capsys.readouterr().out

    remaining = "Remaining %s calls: " % form.CLI_NAMES[backend]
    live = estimate()
    assert "over 2 calls (1 in progress)" in live and remaining + "2" in live
    assert remaining + "3" in estimate(ended="interrupted")
    assert remaining + "3" in estimate(updated_t=time.time() - cli.STALE_STATUS - 1)
    assert remaining + "3" in estimate(agents=dict(snap["agents"], backend="stub"))
    assert remaining + "3" in estimate(agents=dict(snap["agents"], cap_calls=10))
    assert remaining + "3" in estimate(agents=dict(snap["agents"], calls=None))
    # A newer ledger entry takes precedence over an older snapshot.
    for call in ("A2", "A3"):
        controller.store.append("calls", {"id": call, "role": "writer"})
    ahead = estimate()
    assert remaining + "1" in ahead and "in progress" not in ahead


def test_report_omits_unavailable_correlation_but_retains_zero(tmp_path):
    controller = Controller(search(tmp_path), "t")
    controller.pool.shutdown()
    rows = [row(i, score) for i, score in enumerate((1, 5, 4, 3, 2), start=1)]
    for i, result in enumerate(rows, start=1):
        result["history"].update(forecast={"gain": i, "probability_better": .5}, forecast_reference={"score": 0})
    short = "\n".join(report.lines(controller, view_of(*rows[:4])))
    assert "forecasts 4" in short and "rank correlation" not in short
    assert "rank correlation 0.0" in "\n".join(report.lines(controller, view_of(*rows)))

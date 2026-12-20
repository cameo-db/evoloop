"""A controller turn that takes long, or a controller that has stopped turning, is said: in the status file, by
`evoloop status`, and in the controller's log. From outside, a controller spinning inside one step looks like a healthy run."""
import json
import os
import time
from threading import Event
from unittest.mock import patch

import pytest

from evoloop import controller as controller_module
from evoloop.agents import AgentsUnavailable
from evoloop.cli import main
from evoloop.controller import Controller
from evoloop.model.base import TransientError

from helpers import search


def status_file(folder, name):
    return os.path.join(folder, "runs", name, "status.json")


def test_resumed_run_no_longer_reports_the_previous_stop(tmp_path, capsys, monkeypatch):
    folder = search(tmp_path, budget__evaluations=3, audit__reviews="none")
    first = Controller(folder, "t")
    monkeypatch.setattr(first, "turn", lambda: "paused: waiting for sign-in")
    first.run()
    resumed = Controller(folder, "t")
    assert resumed.info["status"] == "stopped"
    capsys.readouterr()

    def observe():
        with open(os.path.join(resumed.run_dir, "run.json"), encoding="utf-8") as handle:
            info = json.load(handle)
        assert info["status"] == "running" and "ended" not in info and "reason" not in info
        assert info["started"] == first.info["started"] and info["frozen"] == first.info["frozen"]
        assert main(["report", folder, "--name", "t"]) == 0
        assert "State: running." in capsys.readouterr().out
        return "interrupted"

    monkeypatch.setattr(resumed, "turn", observe)
    assert resumed.run() == "interrupted"
    assert resumed.info["status"] == "stopped" and resumed.info["reason"] == "interrupted"


def test_wall_clock_limit_includes_pauses_and_uses_the_original_start_after_edits(tmp_path, monkeypatch):
    folder = search(tmp_path, budget__evaluations=3, budget__wall_clock_hours=1, audit__reviews="none")
    now = 1_700_000_020.125
    monkeypatch.setattr(time, "time", lambda: now)
    first = Controller(folder, "t")
    first.begin()
    first.take({"kind": "stop"})
    assert first.run() == "stopped by the person"
    assert first.info["started_t"] == now

    now += 3600
    resumed = Controller(folder, "t")
    with patch.object(resumed, "submit") as submit, patch.object(resumed.pool, "submit") as agent:
        assert resumed.run(max_seconds=5) == "the wall-clock limit was reached"
        submit.assert_not_called()
        agent.assert_not_called()
    assert resumed.pending  # The unstarted baseline can run if the limit is raised.

    extended = Controller(folder, "t")
    extended.take({"kind": "set", "changes": {"budget.wall_clock_hours": 2}})
    assert extended.finished(extended.view()) is None
    now += 3600
    assert extended.run(max_seconds=5) == "the wall-clock limit was reached"


def test_wall_clock_expiring_during_submission_stops_the_batch(tmp_path, monkeypatch):
    folder = search(tmp_path, budget__wall_clock_hours=1, budget__evaluations=4, compute__gpus=3)
    now = 1_700_000_020.125
    monkeypatch.setattr(time, "time", lambda: now)
    c = Controller(folder, "t")
    c.begin()
    c.queue(dict(c.pending[0]))

    def submit(run):
        nonlocal now
        now += 3600

    with patch.object(c, "submit", side_effect=submit) as jobs, patch.object(c.writers, "start") as writers:
        c.start(c.view())
        jobs.assert_called_once()
        writers.assert_not_called()
    assert len(c.pending) == 1


def test_legacy_wall_clock_start_uses_init_time_or_local_minutes(tmp_path, monkeypatch):
    folder = search(tmp_path, budget__wall_clock_hours=1)
    path = tmp_path / "search" / "runs" / "t" / "run.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"started": "2023-01-10 12:00"}))
    start = time.mktime(time.strptime("2023-01-10 12:00", "%Y-%m-%d %H:%M"))
    monkeypatch.setattr(time, "time", lambda: start + 3600)
    legacy = Controller(folder, "t")
    assert legacy.finished(legacy.view()) == "the wall-clock limit was reached"
    legacy.ledger({"kind": "init", "t": start + 42})
    precise = Controller(folder, "t")
    assert precise.finished(precise.view()) is None
    assert precise.started == start + 42


def test_calls_waiting_for_a_worker_or_retry_do_not_start_after_expiry(tmp_path, monkeypatch):
    folder = search(tmp_path, budget__wall_clock_hours=1, agents__max_concurrent_calls=1)
    c = Controller(folder, "t")
    c.begin()
    client = c.agents.client
    now = c.started
    monkeypatch.setattr(time, "time", lambda: now)
    release = Event()
    try:
        with patch.object(client.backend, "call", side_effect=TransientError("try later")) as call:
            c.pool.submit(release.wait, 5)
            queued = c.pool.submit(c.agents.call, "analyst", {})
            now += 3600
            release.set()
            with pytest.raises(AgentsUnavailable):
                queued.result(timeout=5)
            call.assert_not_called()

            now -= 1
            def expire(delay):
                nonlocal now
                now += 1

            monkeypatch.setattr(time, "sleep", expire)
            with pytest.raises(AgentsUnavailable):
                c.agents.call("analyst", {})
            call.assert_called_once()
        assert c.agents.count == client.calls_used == 0 and not c.store.read("calls")
    finally:
        release.set()
        c.pool.shutdown()


def test_max_seconds_counts_only_the_current_invocation(tmp_path, monkeypatch):
    folder = search(tmp_path, budget__wall_clock_hours=2, audit__reviews="none")
    now = 1_700_000_020.125
    monkeypatch.setattr(time, "time", lambda: now)
    monkeypatch.setattr(time, "monotonic", lambda: now)
    first = Controller(folder, "t")
    monkeypatch.setattr(first, "turn", lambda: "interrupted")
    first.run()
    now += 3600
    resumed = Controller(folder, "t", poll=3)
    turns = []

    def sleep(seconds):
        nonlocal now
        assert seconds > 0 and len(turns) <= 2
        now += seconds

    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(resumed, "turn", lambda: turns.append(now))
    assert resumed.run(max_seconds=5) == "interrupted"
    assert turns == [first.started + 3600, first.started + 3603]
    assert now == first.started + 3605


def test_interruption_saves_the_active_writer_and_cancels_the_queue(tmp_path, monkeypatch):
    folder = search(tmp_path, baseline__mode="skip", budget__evaluations=1, budget__model_calls=2,
                    agents__max_concurrent_calls=1, harness__level="minimal", audit__reviews="none",
                    strategist__mode="off", evaluation__repeats="none", evaluation__allowance=20)
    c = Controller(folder, "t")
    started, release = Event(), Event()
    call, turn = c.agents.client.backend.call, c.turn

    def writer(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return call(*args, **kwargs)

    def interrupt():
        turn()
        assert started.wait(5)
        c.order({"mode": "new", "instruction": "Keep the intercept."}, "Ada", "test")
        with patch.object(c.writers, "one_new_at_a_time", return_value=False):
            c.writers.start(c.pool, c.view(), c.settings, 1)
        assert len(c.writers) == 2
        c.writers.active[1].future.add_done_callback(lambda _: release.set())
        return "interrupted"

    monkeypatch.setattr(c.agents.client.backend, "call", writer)
    monkeypatch.setattr(c, "turn", interrupt)
    try:
        assert c.run() == "interrupted"
        assert release.is_set() and not c.writers
    finally:
        release.set()
        c.pool.shutdown()
    saved, = c.view().runs.values()
    assert saved["performance"]["status"] == "designed" and not saved.get("job")
    assert saved["history"]["call"] == "A1"
    resumed = Controller(folder, "t", poll=.02)
    assert resumed.writers.ordered_slots() == 1
    assert resumed.state["forced"][0]["instruction"] == "Keep the intercept."
    assert "budget" in resumed.run(max_seconds=15)
    assert len(resumed.store.read("calls")) == 1 and len(resumed.view().scored()) == 1


def test_a_long_turn_is_recorded_with_the_step_it_went_on(tmp_path, capsys):
    folder = search(tmp_path, budget__evaluations=3)
    controller = Controller(folder, "t", poll=0.2)
    controller.note_turn(2.0, {"starting designs": 1.5, "requests": 0.1})
    assert controller.state["turn_seconds"] == 2.0 and not controller.state.get("slow_turns")     # an ordinary turn
    assert capsys.readouterr().err == ""
    controller.note_turn(312.4, {"starting designs": 300.2, "checking jobs": 9.0, "requests": 0.1})
    slow = controller.state["slow_turns"]
    assert len(slow) == 1 and slow[0]["slowest"] == "starting designs" and slow[0]["seconds"] == 312.4
    assert slow[0]["steps"] == {"starting designs": 300.2, "checking jobs": 9.0}                   # steps under a second are left out
    assert "one controller turn took 312 s, 300 s of it in 'starting designs'" in capsys.readouterr().err
    for _ in range(8):                                                                             # the last five are kept
        controller.note_turn(70.0, {"collecting results": 70.0})
    assert len(controller.state["slow_turns"]) == 5
    controller.pool.shutdown(wait=False)


def test_every_turn_of_a_real_run_is_timed_and_reaches_the_status(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(controller_module, "SLOW_TURN", 0.0)          # every turn counts as slow, to see the whole path
    folder = search(tmp_path, budget__evaluations=3)
    controller = Controller(folder, "t", poll=0.2)
    reason = controller.run(max_seconds=120)
    assert "budget" in reason
    with open(status_file(folder, "t"), encoding="utf-8") as handle:
        snap = json.load(handle)
    turning = snap["controller"]
    assert turning["turn_seconds"] is not None and turning["poll_seconds"] == 0.2 and turning["slow_turns"]
    steps = {"requests", "reading the records", "checking jobs", "collecting results", "agents due", "starting designs"}
    assert all(s["slowest"] in steps and set(s["steps"]) <= steps for s in turning["slow_turns"])
    assert abs(snap["updated_t"] - time.time()) < 60


def test_status_says_when_the_controller_is_slow_or_has_stopped_turning(tmp_path, capsys):
    folder = search(tmp_path, budget__evaluations=3)
    controller = Controller(folder, "t", poll=0.2)
    controller.run(max_seconds=120)
    capsys.readouterr()
    assert main(["status", folder, "--name", "t"]) == 0
    shown = capsys.readouterr().out
    assert "NO UPDATE" not in shown and "SLOW" not in shown           # a run that ended is not called stuck

    with open(status_file(folder, "t"), encoding="utf-8") as handle:
        snap = json.load(handle)
    snap["ended"] = None                                               # as left by a controller that was killed, or is spinning
    snap["updated_t"] = time.time() - 47 * 60
    snap["controller"]["slow_turns"] = [
        {"t": time.time() - 50 * 60, "seconds": 2700.0, "slowest": "starting designs", "steps": {"starting designs": 2699.0}},
        {"t": time.time() - 3 * 3600, "seconds": 90.0, "slowest": "collecting results", "steps": {}}]   # too old to mention
    with open(status_file(folder, "t"), "w", encoding="utf-8") as handle:
        json.dump(snap, handle)
    assert main(["status", folder, "--name", "t"]) == 0
    shown = capsys.readouterr().out
    assert "NO UPDATE for 47 minutes" in shown and "stopped or is stuck inside one turn" in shown
    assert "SLOW: 1 controller turn in the last hour took over a minute (the longest 2700 s, mostly in 'starting designs')" in shown

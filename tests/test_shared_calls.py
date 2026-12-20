"""Controllers and interactive commands share a run's call limits."""
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
from threading import Event

import pytest

from evoloop import form
from evoloop.agents import Agents, AgentsUnavailable, AgentError
from evoloop.model.base import BackendUnavailable
from evoloop.store import Store


class Example:
    def call(self, role, *args):
        return {"note": role, "lessons": [], "changes": [], "notes": []}, {"cost_usd": .1}


def service(path, backend=None, limit=1, dollars=None, tag=""):
    settings = form.resolve({"agents": {"backend": "claude_code", "max_retries": 0},
                             "budget": {"model_calls": limit, "model_dollars": dollars}})[0]
    return Agents(settings, str(path), Store(str(path)), backend=backend or Example(), tag=tag)


@pytest.mark.parametrize("limit,dollars", [(1, None), (10, .1)])
def test_steering_spend_reaches_an_existing_controller(tmp_path, limit, dollars):
    controller = service(tmp_path, limit=limit, dollars=dollars)
    outside = service(tmp_path, limit=limit, dollars=dollars, tag="steer")
    outside.call("translator", {})
    controller.update(controller.holder["settings"])
    assert controller.count == 1 and controller.dollars == .1
    with pytest.raises(AgentsUnavailable):
        controller.call("analyst", {})
    assert len(controller.store.read("calls")) == 1


@pytest.mark.parametrize("limit", [1, 2])
def test_resume_while_an_earlier_call_is_still_running(tmp_path, limit):
    started, finish = Event(), Event()

    class Waiting(Example):
        def call(self, *args):
            started.set()
            assert finish.wait(5)
            return super().call(*args)

    first = service(tmp_path, Waiting(), limit)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(first.call, "analyst", {})
        try:
            assert started.wait(3)
            other = service(tmp_path, limit=limit)
            if limit == 1:
                with pytest.raises(AgentsUnavailable):
                    other.call("translator", {})
            else:
                assert other.call("translator", {})["_call"] == "A2"
        finally:
            finish.set()
        assert task.result()["_call"] == "A1"
    other.update(other.holder["settings"])
    assert other.count == limit and other.dollars == pytest.approx(limit * .1)
    assert len({r["id"] for r in other.store.read("calls")}) == limit
    assert len(list((tmp_path / "replies").glob("*.json"))) == limit


def test_refusal_releases_the_slot_for_another_caller(tmp_path):
    class Refused:
        def call(self, *args):
            raise BackendUnavailable("sign in")

    other = service(tmp_path)
    with pytest.raises(AgentsUnavailable):
        service(tmp_path, Refused()).call("analyst", {})
    other.call("analyst", {})
    assert other.count == 1 and other.dollars == .1


def test_deeply_nested_reply_is_a_recorded_model_error(tmp_path):
    class Malformed:
        def call(self, *args):
            n = 50000
            return "[" * n + "0" + "]" * n, {"cost_usd": .1}

    agents = service(tmp_path, Malformed())
    with pytest.raises(AgentError):
        agents.call("analyst", {})
    assert agents.count == 1 and agents.dollars == .1
    assert agents.store.read("calls")[0]["error"]


def hold_slot(path, started, finish):
    # Simulate an exit between reserving a slot and receiving a reply.
    from evoloop import call_slots

    with call_slots.locked(str(path)) as folder:
        slot = call_slots.reserve(folder, 1)
    started.set()
    finish.wait(10)
    slot.close()


def test_other_process_reservation_expires_on_exit(tmp_path):
    context = multiprocessing.get_context("spawn")
    started, finish = context.Event(), context.Event()
    process = context.Process(target=hold_slot, args=(tmp_path, started, finish))
    search = service(tmp_path)
    process.start()
    try:
        assert started.wait(5)
        with pytest.raises(AgentsUnavailable):
            search.call("analyst", {})
    finally:
        finish.set()
        process.join(10)
    assert process.exitcode == 0
    search.call("analyst", {})
    assert search.count == 1 and len(search.store.read("calls")) == 1

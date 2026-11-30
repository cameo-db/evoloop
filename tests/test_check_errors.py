"""A design that fails the quick check leaves its error where the writers and the report show it, so that a later
design does not make the same mistake (seen 2026-11-29: four designs guessed data fields that did not exist)."""
import os

from evoloop import jobs, report
from evoloop.design import Designer
from evoloop.controller import Controller
from evoloop.model.base import StubBackend
from evoloop.store import View

from helpers import search

LOG = '''step 0 starting
Traceback (most recent call last):
  File "{work}/adapter/check.py", line 9, in <module>
    assert fit.logw(c, p) is not None
           ^^^^^^^^^^^^^^
  File "{work}/fit.py", line 63, in logw
    E = mechanism.energy(c, c, p)
        ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "{work}/mechanism.py", line 229, in energy
    f = _features(S, C)
  File "{work}/mechanism.py", line 192, in _features
    cov = S['nuc_cov']
          ~^^^^^^^^^^^
KeyError: 'nuc_cov'
'''

# A quick check that reads a field the data does not have, from a file of the working copy.
BAD_CHECK = '''
def features(S):
    return S["nuc_cov"]

features({"cov": 1.0, "nuc_start": 0})
'''


def write_log(out, text):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "job.log"), "w") as handle:
        handle.write(text)


def test_the_excerpt_keeps_the_last_frames_and_the_error_without_the_working_copys_path(tmp_path):
    work, out = str(tmp_path / "work" / "R43"), str(tmp_path / "out" / "R43")
    write_log(out, LOG.format(work=work))
    text = jobs.excerpt(out, work)
    lines = text.splitlines()
    assert lines[-1] == "KeyError: 'nuc_cov'" and jobs.error_line(text) == "KeyError: 'nuc_cov'"
    assert str(tmp_path) not in text and 'File "mechanism.py", line 192, in _features' in text
    assert 'File "fit.py"' in text and "check.py" not in text      # three frames, the oldest dropped
    assert "^^^" not in text and "step 0" not in text
    assert len(jobs.excerpt(out, work, cap=120)) <= 120


def test_the_excerpt_reads_the_last_traceback_and_falls_back_to_the_last_lines(tmp_path):
    out = str(tmp_path / "out")
    write_log(out, "Traceback (most recent call last):\n  File \"a.py\", line 1, in <module>\nValueError: first\n"
                   "restarted\nTraceback (most recent call last):\n  File \"b.py\", line 2, in <module>\n"
                   "    x = y\nNameError: name 'y' is not defined\n")
    assert jobs.error_line(jobs.excerpt(out)) == "NameError: name 'y' is not defined" and "a.py" not in jobs.excerpt(out)
    write_log(out, "\n".join("line %d" % i for i in range(20)) + "\nbash: model: command not found\n")
    text = jobs.excerpt(out)
    assert text.splitlines()[-1] == "bash: model: command not found" and "line 12" not in text
    assert jobs.error_line(text) == "bash: model: command not found"
    assert jobs.excerpt(str(tmp_path / "none")) == ""


def run_record(rid, lineage, model, error, status="invalid"):
    return {"id": rid, "candidate": "C" + rid[1:], "model": model, "history": {"lineage": lineage, "change_summary": rid},
            "performance": {"status": status, "error": error} if error else {"status": status, "score": 1.0}}


def test_the_writer_is_shown_its_parents_failures_first_one_per_error():
    runs = {r["id"]: r for r in [
        run_record("R1", "L1", "M1", None, status="done"),             # the parent
        run_record("R2", "L1", "M1", "Traceback (most recent call last):\n  File \"m.py\", line 1\nKeyError: 'a'"),
        run_record("R3", "L2", "M2", "Traceback (most recent call last):\n  File \"m.py\", line 2\nKeyError: 'b'"),
        run_record("R4", "L3", "M3", "Traceback (most recent call last):\n  File \"m.py\", line 9\nKeyError: 'b'"),
        run_record("R5", "L4", "M4", "Traceback (most recent call last):\n  File \"n.py\", line 3\nTypeError: c"),
        run_record("R6", "L5", "M1", "Traceback (most recent call last):\n  File \"n.py\", line 4\nKeyError: 'a'"),
    ]}
    models = {"M1": {"family": "nucleosome"}, "M2": {"family": "other"}, "M3": {"family": "other"}, "M4": {"family": "x"}}
    view = View(runs, models, {}, period=0)
    shown = Designer.check_failures(view, ["C1"], shown=5)
    # R6 (same family) and R2 (same lineage) share an error: the newer, R6, is kept; then the rest, newest first.
    assert [f["run"] for f in shown] == ["R6", "R5", "R4"]
    assert [f["related_to_parent"] for f in shown] == [True, False, False]
    assert Designer.check_failures(view, ["C1"], shown=2) == shown[:2]
    assert [f["run"] for f in Designer.check_failures(view, [], shown=5)] == ["R6", "R5", "R4"]


class Recording:
    """The example's stub agents, keeping what each writer was shown."""

    def __init__(self, folder):
        self.inner, self.shown = StubBackend(os.path.join(folder, "stub_agents.py")), []

    def call(self, role, system, user, schema, context):
        if role == "writer":
            self.shown.append(context)
        return self.inner.call(role, system, user, schema, context)


def test_a_failed_quick_check_reaches_the_writers_and_the_report(tmp_path):
    folder = search(tmp_path, budget__evaluations=30, evaluation__allowance=150, baseline__mode="skip",
                    evaluation__quick_check="python adapter/bad_check.py", audit__reviews="none")
    with open(os.path.join(folder, "adapter", "bad_check.py"), "w") as handle:
        handle.write(BAD_CHECK)
    agents = Recording(folder)
    controller = Controller(folder, "t", poll=0.2, agent_backend=agents)
    reason = controller.run(max_seconds=120)
    assert reason.startswith("stalled: the last"), reason
    view = controller.view()
    invalid = [r for r in view.runs.values() if r["performance"]["status"] == "invalid"]
    assert len(invalid) >= 2
    for r in invalid:
        error = r["performance"]["error"]
        assert jobs.error_line(error) == "KeyError: 'nuc_cov'", error
        assert 'File "adapter/bad_check.py"' in error and controller.run_dir not in error
    # The writers called after the first failure were shown it, once however many designs raised it.
    later = [c for c in agents.shown if c.get("failed_design_errors")]
    assert later and all(len(c["failed_design_errors"]) == 1 for c in later)
    assert jobs.error_line(later[-1]["failed_design_errors"][0]["error"]) == "KeyError: 'nuc_cov'"
    assert any(e.get("error") == "KeyError: 'nuc_cov'" for e in later[-1]["recent"])
    section = "\n".join(report.lines(controller, view, reason)).split("## Runs without a score", 1)[1]
    assert "KeyError: 'nuc_cov'" in section and 'File "adapter/bad_check.py"' in section


CRASH_RUN = '''
def features(S):
    return S["site_pos"]

features({"site_center": 1.0})
'''


def test_a_training_crash_reaches_the_writers_and_the_report(tmp_path):
    folder = search(tmp_path, budget__evaluations=30, evaluation__allowance=150, baseline__mode="skip", audit__reviews="none")
    with open(os.path.join(folder, "adapter", "run.py"), "w") as handle:
        handle.write(CRASH_RUN)
    agents = Recording(folder)
    controller = Controller(folder, "t", poll=0.2, agent_backend=agents)
    reason = controller.run(max_seconds=120)
    view = controller.view()
    failed = [r for r in view.runs.values() if r["performance"]["status"] == "failed"]
    assert len(failed) >= 2, reason
    for r in failed:
        error = r["performance"]["error"]
        assert jobs.error_line(error) == "KeyError: 'site_pos'", error
        assert controller.run_dir not in error
    later = [c for c in agents.shown if c.get("failed_design_errors")]
    assert later and all(len(c["failed_design_errors"]) == 1 for c in later)
    entry = later[-1]["failed_design_errors"][0]
    assert entry["failed_at"] == "training" and jobs.error_line(entry["error"]) == "KeyError: 'site_pos'"
    section = "\n".join(report.lines(controller, view, reason)).split("## Runs without a score", 1)[1]
    assert "KeyError: 'site_pos'" in section


def test_a_slot_without_a_design_is_not_shown_to_the_writers(tmp_path):
    """A failed writer call (no candidate) must not reach later writers' `recent`: a provider refusal message read as
    if it were about the writer's own slot made later writers refuse in turn."""
    folder = search(tmp_path, budget__evaluations=6, evaluation__allowance=150, baseline__mode="skip", audit__reviews="none")
    agents = Recording(folder)
    controller = Controller(folder, "t", poll=0.2, agent_backend=agents)
    controller.store.append("runs", {"id": "R1", "candidate": None, "purpose": "not_run", "charge": 0.0, "period": 0,
                                     "seed": None, "history": {"lineage": None, "mode": "new", "move": None, "call": None},
                                     "performance": {"status": "not_run", "reason": "writer call failed: safeguards flagged this session"}})
    controller.run(max_seconds=60)
    assert agents.shown, "no writer was called"
    for context in agents.shown:
        assert all("safeguards" not in str(e.get("reason")) for e in context["recent"])
        assert all(e.get("candidate") for e in context["recent"] if e.get("status") == "not_run")

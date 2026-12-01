"""Fits of a design that already has one: off by default, and each a choice with its cost."""
import copy

from evoloop import form, interview
from evoloop.controller import _spread
from evoloop.store import View, order
from evoloop.strategies import lineage as lineage_rules

from helpers import run, search
from test_loop import scored
from test_parts import make_view, settings

REPEATS = ("recheck", "noise", "control", "final")


def repeated(view):
    return [r for r in view.runs.values() if r.get("purpose") in REPEATS]


# --- the default ----------------------------------------------------------------------------------
def test_by_default_every_design_is_fitted_once(tmp_path):
    # The harness level is `full` by default, which used to fit the leader again every 20 designs.
    folder = search(tmp_path, budget__evaluations=24, evaluation__allowance=120, audit__reviews="none")
    controller, reason = run(folder, seconds=220)
    assert reason.startswith("the budget")
    view = controller.view()
    assert controller.settings["harness"]["level"] == "full"
    assert len(scored(view)) >= 20 and not repeated(view)
    assert all(len(c["values"]) <= 1 for c in view.cands.values())
    assert controller.reserve() == 0.0


def test_the_defaults_and_what_each_setting_accepts():
    defaults = form.flatten(form.DEFAULTS)
    assert defaults["evaluation.repeats"] == "none"
    assert [defaults[key] for key in interview.REPEATS] == [0, 0, False, 0]
    assert form.check_value("evaluation.noise_fits", 5) is None and form.check_value("evaluation.noise_fits", 0) is None
    assert form.check_value("evaluation.noise_fits", 1) is not None      # one fit has no spread
    assert form.check_value("evaluation.final_refits", 3) is None and form.check_value("evaluation.final_refits", -1) is not None
    assert form.check_value("evaluation.recheck_every", 2.5) is not None
    assert form.check_value("evaluation.repeats", "sometimes") is not None
    # During a run the person may turn the re-fits on or off, but not ask for the noise to be measured afresh.
    assert form.check_change("evaluation.recheck_every", 20) is None
    assert form.check_change("evaluation.retire_recheck", True) is None
    assert form.check_change("evaluation.final_refits", 3) is None
    assert form.check_change("evaluation.noise_fits", 5) is not None


# --- the questions --------------------------------------------------------------------------------
def test_the_person_is_asked_once_and_the_options_follow_only_a_yes():
    by_field = {q["field"]: q for q in interview.QUESTIONS}
    gate = by_field["evaluation.repeats"]
    assert [c["value"] for c in gate["choices"]] == ["none", "choose"]
    assert "charged to the budget" in gate["why"] and "fewer designs" in gate["why"]
    for field in interview.REPEATS:
        question = by_field[field]
        assert question["when"] == {"evaluation.repeats": ["choose"]}
        assert not interview.applies(question, {"evaluation.repeats": "none"})
        assert interview.applies(question, {"evaluation.repeats": "choose"})
        assert "evaluation" in question["why"]            # every option says what it costs
    assert "leave 96 for the search" in by_field["evaluation.noise_fits"]["why"]
    assert "leave 95 for the search" in by_field["evaluation.final_refits"]["why"]


def test_answering_no_switches_off_whatever_was_chosen_before():
    brief = copy.deepcopy(form.DEFAULTS)
    brief["status"] = {"asked": []}
    assert interview.record(brief, "evaluation.repeats", "choose") is None
    assert interview.record(brief, "evaluation.recheck_every", 20) is None
    assert interview.record(brief, "evaluation.final_refits", 5) is None
    assert interview.record(brief, "evaluation.retire_recheck", True) is None
    assert brief["evaluation"]["recheck_every"] == 20 and brief["evaluation"]["retire_recheck"] is True
    assert interview.record(brief, "evaluation.repeats", "none") is None
    assert [form.get(brief, key) for key in interview.REPEATS] == [0, 0, False, 0]
    yes = next(q for q in interview.QUESTIONS if q["field"] == "evaluation.retire_recheck")
    assert interview.parse(yes, "yes") is True and interview.parse(yes, "no") is False


# --- re-fits at the end ---------------------------------------------------------------------------
def test_refits_at_the_end_are_held_back_from_the_search_and_run_last(tmp_path):
    folder = search(tmp_path, budget__evaluations=10, evaluation__allowance=120, evaluation__final_refits=2,
                    audit__reviews="none")
    controller, reason = run(folder, seconds=200)
    assert reason.startswith("the budget of 10")
    view = controller.view()
    final = [r for r in view.runs.values() if r.get("purpose") == "final"]
    assert len(final) == 2 and all(r["performance"]["status"] == "done" for r in final)
    assert len({r["candidate"] for r in final}) == 2
    assert all(len(view.cands[r["candidate"]]["values"]) == 2 for r in final)       # the mean of two fits now
    assert all(r["history"]["mode"] is None for r in final)                           # not a move of the search
    designs = [r for r in scored(view) if r.get("purpose") in ("search", "trial", "baseline")]
    assert len(designs) <= 8 + controller.capacity()                                  # two evaluations were held back
    assert len(scored(view)) <= 10 + controller.capacity()
    started = sorted(view.runs.values(), key=order)
    assert {r["id"] for r in started[-2:]} == {r["id"] for r in final}               # nothing was designed after them
    entry = [e for e in controller.store.read("ledger") if e.get("kind") == "repeat" and e.get("what") == "final"]
    assert len(entry) == 1 and len(entry[0]["designs"]) == 2


# --- the noise, measured --------------------------------------------------------------------------
def test_the_noise_is_measured_from_fits_of_the_baseline(tmp_path):
    folder = search(tmp_path, budget__evaluations=8, evaluation__allowance=120, evaluation__noise_fits=3,
                    evaluation__noise=0.5, audit__reviews="none")
    controller, reason = run(folder, seconds=200)
    assert reason.startswith("the budget")
    view = controller.view()
    extra = [r for r in view.runs.values() if r.get("purpose") == "noise"]
    assert len(extra) == 2 and len({r["seed"] for r in extra}) == 2
    base = next(r for r in view.runs.values() if r.get("purpose") == "baseline")
    values = view.cands[base["candidate"]]["values"]
    assert len(values) == 3 and len(scored(view)) <= 8 + controller.capacity()        # the fits came out of the budget
    ledger = controller.store.read("ledger")
    if _spread(values):
        assert controller.settings["evaluation"]["noise"] == _spread(values)
        change = [e for e in ledger if e.get("kind") == "set" and e.get("key") == "evaluation.noise"]
        assert len(change) == 1 and change[0]["by"] == "evoloop" and change[0]["old"] == 0.5
        assert "3 fits of the baseline" in change[0]["reason"]
    else:      # an evaluator that ignores the seed: the value given stands, and the record says why
        assert controller.settings["evaluation"]["noise"] == 0.5
        assert any(e.get("kind") == "repeat" and e.get("what") == "noise" and e.get("status") == "refused" for e in ledger)


def test_spread_is_the_sample_standard_deviation():
    assert _spread([0.912, 0.907, 0.915, 0.909, 0.911]) == 0.00303
    assert _spread([0.5]) is None and _spread([0.5, 0.5, 0.5]) is None


# --- a re-fit before a lineage is dropped ---------------------------------------------------------
ROWS = [("R1", "L1", "new", None, 0.90, "a")] + [("R%d" % i, "L1", "local", "C1", 0.895, "a") for i in range(2, 8)]


def with_control(view, score):
    """The made-up view with one more fit of the lineage's best design: in flight (score None) or scored."""
    runs = copy.deepcopy(view.runs)
    runs["R8"] = dict(copy.deepcopy(runs["R1"]), id="R8", purpose="control", seed=1,
                      performance={"status": "done", "score": score} if score is not None else {"status": "running"})
    runs["R8"]["history"]["mode"] = None
    return View(runs, view.models, view.recipes, "maximize", view.noise, view.period)


def test_a_lineage_retires_on_single_fits_unless_the_person_asked_for_a_refit():
    view = make_view(ROWS)                    # a founder at 0.90, then six local moves that do not beat it
    plain = lineage_rules.state(view, settings())["L1"]
    assert plain["state"] == "retired" and "control_due" not in plain
    asked = lineage_rules.state(view, settings(evaluation__retire_recheck=True))["L1"]
    assert asked["state"] != "retired" and asked["control_due"] == "C1"


def test_the_refit_decides_whether_the_lineage_is_dropped():
    s = settings(evaluation__retire_recheck=True)
    waiting = lineage_rules.state(with_control(make_view(ROWS), None), s)["L1"]
    assert waiting["state"] != "retired" and "control_due" not in waiting              # one re-fit, and it is running
    # The founder's 0.90 was a lucky fit: at the mean of 0.90 and 0.86 the design after it was a gain.
    lucky = lineage_rules.state(with_control(make_view(ROWS), 0.86), s)["L1"]
    assert lucky["state"] != "retired" and lucky["flat"] == 5 and "control_due" not in lucky
    # The founder repeats its score: the lineage is retired, and is not fitted a third time.
    held = lineage_rules.state(with_control(make_view(ROWS), 0.90), s)["L1"]
    assert held["state"] == "retired" and "control_due" not in held


def test_a_design_with_one_fit_counts_as_it_did_before():
    rows = [("R1", "L1", "new", None, 0.80, "a"), ("R2", "L1", "local", "C1", 0.85, "a"),
            ("R3", "L1", "local", "C2", 0.851, "a"), ("R4", "L1", "local", "C2", 0.84, "a")]
    lin = lineage_rules.state(make_view(rows), settings())["L1"]
    assert lin["flat"] == 2 and lin["best"] == 0.851


def test_a_search_with_a_refit_before_retirement_runs_to_its_end(tmp_path):
    folder = search(tmp_path, budget__evaluations=16, evaluation__allowance=120, evaluation__retire_recheck=True,
                    population__retire_after=1, population__trial_runs=1, audit__reviews="none")
    controller, reason = run(folder, seconds=220)
    assert reason.startswith("the budget")
    view = controller.view()
    controls = [r for r in view.runs.values() if r.get("purpose") == "control"]
    per_lineage = {}
    for r in controls:
        per_lineage[r["history"]["lineage"]] = per_lineage.get(r["history"]["lineage"], 0) + 1
    assert all(count == 1 for count in per_lineage.values())                          # never more than one per lineage
    assert len(scored(view)) <= 16 + controller.capacity()

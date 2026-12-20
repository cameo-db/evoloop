"""The run as a study file, in the CAMEO entry format (version 0.4).

Four parts: `experiment`, `models`, `training`, `runs`. The run's own stores are already in that shape (a
model is the open model blocks, a recipe the open recipe blocks, a run names one of each with its
settings and seed), so this is an export, not a translation. What the run does not know is written as
"not_reported"; nothing is filled in. Steering, modes and agent spend have no field in the format: they
stay in the ledger beside the file and are summarised under `experiment.search.method`."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from . import audit, form, space
from .agents import spend
from .store import ENDED, View, cached_score, evaluation_count, finite_number, read_json, write_json

NOT = "not_reported"
FORMAT_VERSION = "0.4"
MOVES = {"new_approach": "new_approach", "structural_change": "structural_change", "settings_move": "settings_move",
         "baseline": "baseline"}   # the others (ablation, block_swap, graft, hybrid, recheck, reference) are this loop's own words


def or_not(value: Any) -> Any:
    return NOT if value in (None, "", [], {}) else value


def tracked(s: Dict[str, Any]) -> Dict[str, Any]:
    """Every metric the brief tracks, with how it is computed: the validation metrics, and the test evaluations
    marked as test."""
    out = dict(s["evaluation"].get("metrics") or {})
    for name, about in (s["evaluation"].get("test_metrics") or {}).items():
        out[name] = dict(about if isinstance(about, dict) else {"definition": about}, split="test")
    return out


def other_data(s: Dict[str, Any]) -> Dict[str, str]:
    """Test evaluations measured on data other than the search's own: {metric: the name of that data}."""
    return {name: about["dataset"] for name, about in (s["evaluation"].get("test_metrics") or {}).items()
            if isinstance(about, dict) and about.get("dataset")}


def warm_start(view: View) -> Optional[Dict[str, Any]]:
    """Count scored fits across the run and rank fresh full fits in the current period only."""
    cached = sum(cached_score(r) for r in view.runs.values())
    if not cached:
        return None
    # A cached parent may later have a fresh recheck. Recompute its mean without the cached fit.
    fresh = view.subset(lambda r: not cached_score(r))
    best = fresh.best()
    leader = None
    if best:
        fits = [rid for rid in best["runs"] if fresh.full_value(fresh.runs[rid]) is not None]
        leader = {"candidate": best["id"], "score": fresh.display(best["value"])}
        if len(fits) == 1:
            leader["run"] = fits[0]
        else:
            leader["runs"] = fits
    return {"cached": cached, "fresh": evaluation_count(view.runs.values()), "best_fresh": leader}


def warm_summary(warm: Dict[str, Any]) -> str:
    n, k, best = warm["fresh"], warm["cached"], warm["best_fresh"]
    text = ("The run includes %d fresh evaluation%s and %d cached score%s. Cached scores used no evaluation budget."
            % (n, "" if n == 1 else "s", k, "" if k == 1 else "s"))
    if not best:
        return text + " No fresh fit has a full score in the current period."
    if best.get("runs"):
        return text + " The best fresh design was %s with a mean score of %.8g across %d fresh fits (%s)." % (
            best["candidate"], best["score"], len(best["runs"]), ", ".join(best["runs"]))
    return text + " The best fresh design was %s (%s) with a score of %.8g." % (
        best["candidate"], best["run"], best["score"])


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def capture(controller: Any, work: str) -> Dict[str, Any]:
    """Pin the marked files and adapter before the job runs. Identical text is stored once per search."""
    directory = os.path.join(controller.run_dir, "sources")
    os.makedirs(directory, exist_ok=True)

    def save(value: Any) -> str:
        key = _digest(value)
        path = os.path.join(directory, key + ".json")
        if not os.path.exists(path):
            write_json(path, value)
        return key

    # The working copy already contains the candidate's blocks, including any settings in the same file.
    sources = {part: save(space.spliced_text(work, controller.designer.table, {}, part, controller.settings) or NOT)
               for part in ("model", "recipe")}
    return dict(sources, adapter=save(adapter_files(work)), command=controller.settings["run_command"],
                frozen=controller.info.get("frozen"))


def _read_source(directory: str, key: Optional[str]) -> Any:
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key):
        return NOT
    value = read_json(os.path.join(directory, "sources", key + ".json"))
    return value if value is not None and _digest(value) == key else NOT


def _export_sources(controller: Any, view: View) -> Tuple[List[dict], dict]:
    """Load each distinct source once. Reconstruct legacy jobs only against an unchanged original project."""
    runs = sorted(view.runs.values(), key=lambda r: int(r["id"][1:]))
    texts = {}
    legacy = []
    for i, run in enumerate(runs):
        if "sources" not in run and run.get("job") and run.get("candidate"):
            legacy.append(i)
        for part in ("model", "recipe", "adapter"):
            key = (run.get("sources") or {}).get(part)
            if key and key not in texts:
                texts[key] = _read_source(controller.run_dir, key)
    frozen = controller.info.get("frozen")
    if not legacy or not frozen or any(e.get("kind") == "rehash" and e.get("status") == "applied"
                                       for e in controller.store.read("ledger")) or controller.frozen_now() != frozen:
        return runs, texts

    def remember(value: Any) -> str:
        key = _digest(value)
        texts[key] = value
        return key

    base = os.path.join(controller.folder, "base")
    adapter = remember(adapter_files(controller.folder))
    for i in legacy:
        blocks = controller.designer.blocks(runs[i]["candidate"])
        if blocks:
            source = {part: remember(space.spliced_text(base, controller.designer.table, blocks, part, controller.settings) or NOT)
                      for part in ("model", "recipe")}
            runs[i] = dict(runs[i], sources=dict(source, adapter=adapter, command=controller.settings["run_command"]))
    return runs, texts


def _versions(records: Dict[str, Any], runs: List[Dict[str, Any]], part: str) -> Tuple[dict, dict]:
    """Split a shared model or recipe ID only when its exported source differs. Keep the search IDs intact."""
    versions, refs = {}, {}
    next_id = max((int(k[1:]) for k in records), default=0) + 1
    fields = ("model",) if part == "model" else ("recipe", "adapter", "command")
    groups: Dict[str, dict] = {key: {} for key in records}
    for run in runs:
        key = run.get(part)
        if key in groups:
            source = run.get("sources") or {}
            version = tuple(source.get(k) for k in fields)
            groups[key].setdefault(version, []).append(run)
    for key, group in groups.items():
        for i, fits in enumerate(group.values() or [[]]):
            label = key
            if i:
                label = key[0] + str(next_id)
                next_id += 1
            versions[label] = (records[key], fits)
            refs.update((r["id"], label) for r in fits)
    return versions, refs


def build(controller: Any, view: View) -> Dict[str, Any]:
    s, store = controller.settings, controller.store
    best = view.best()
    lineages = view.lineages()
    local = [r for r in view.runs.values() if not cached_score(r)]
    environment = next((r["captured"]["environment"] for r in local
                        if isinstance(r.get("captured"), dict) and r["captured"].get("environment")), NOT)
    # Count original entries once. Merging the ledger would hide notes withdrawn later.
    steered = {e["id"] for e in store.read("ledger") if e.get("id") is not None and e.get("at_evaluations", 0) > 0
               and (e.get("kind"), e.get("status")) in (("set", "applied"), ("note", "active"))}
    method = "evoloop: %s strategy%s, %s harness, run type %s, search space %s. %d steering %s during the run%s." % (
        s["strategy"]["mechanism"], " on %d islands" % s["strategy"]["islands"] if int(s["strategy"]["islands"]) > 1 else "",
        s["harness"]["level"], s["run"]["type"], s["space"]["preset"], len(steered),
        "entry" if len(steered) == 1 else "entries", " (a steered run: see ledger.jsonl)" if steered else "")
    warm = warm_start(view)
    if warm:
        method += " " + warm_summary(warm)
    data = s["data"]
    experiment = {
        "id": "%s-%s" % (os.path.basename(controller.folder), controller.name), "title": or_not(s["objective"]["goal"]),
        "summary": or_not(s["objective"]["goal"]), "license": s["license"], "created": time.strftime("%Y-%m-%d"),
        "depositor": {k: or_not(v) for k, v in s["depositor"].items()},
        "run_by": {"kind": "agent", "tool": "evoloop", "model": or_not(s["agents"].get("default_model") or s["agents"]["backend"])},
        "objective": {"goal": or_not(s["objective"]["goal"]),
                      "optimize": {"metric": s["objective"]["metric"], "split": "valid", "direction": s["objective"]["direction"]}},
        "data": {"name": or_not(data["name"]), "accession": or_not(data["accession"]), "input": or_not(data["input"]),
                 "output": or_not(data["output"]), "examples": or_not(data["examples"]),
                 "preprocessing": or_not(data["preprocessing"]), "splits": or_not(data["splits"])},
        "evaluation": {"primary_metric": s["objective"]["metric"], "direction": s["objective"]["direction"],
                       "selection_split": "valid", "test_policy": "held out; never shown to an agent or used to choose"
                       if s["evaluation"]["test_set"] == "held_out" else NOT, "noise_floor": or_not(s["evaluation"]["noise"]),
                       "metrics": tracked(s) or NOT},
        "environment": environment,
        "search": {"method": method, "budget": {"evaluations": s["budget"]["evaluations"], "spent": controller.spent(view),
                                                 "agent_dollars": NOT if s["agents"]["backend"] in form.CLI_BACKENDS else round(sum(r["dollars"] for r in spend(store).values()), 4)},
                   "lineages": [{"id": l["id"], "name": l["id"], "family": or_not(l["family"]), "parents": l["parents"]}
                                for l in lineages.values()]},
        "conclusions": {"best_run": view.evaluation_of(best["id"])["id"] if best else NOT,
                        "findings": [l["statement"] for l in audit.lessons(store, view) if l["status"] == "supported"],
                        "open_questions": [q["question"] for q in store.read("questions") if q.get("status") == "open"]},
    }
    ordered, texts = _export_sources(controller, view)
    model_versions, model_refs = _versions(view.models, ordered, "model")
    recipe_versions, recipe_refs = _versions(view.recipes, ordered, "recipe")
    models = []
    for label, (model, fits) in model_versions.items():
        source = (fits[0].get("sources") or {}) if fits else {}
        speed = next((r["performance"]["inference_speed"] for r in fits
                      if not cached_score(r) and r["performance"].get("inference_speed")), None)
        parent = model.get("parent")
        if fits and parent:
            parent_run = fits[0]["history"].get("parent")
            if view.runs.get(parent_run, {}).get("model") == parent:
                parent = model_refs.get(parent_run, parent)
        models.append({"id": label, "name": model.get("name") or label, "family": or_not(model.get("family")),
                       "parent": parent, "inputs": NOT, "outputs": NOT,
                       "code": texts.get(source.get("model"), NOT),
                       "inference_speed": speed if isinstance(speed, dict) else ({"examples_per_s": speed} if speed else NOT)})
    training = {}
    for label, (_, fits) in recipe_versions.items():
        first = fits[0] if fits else {}
        source = first.get("sources") or {}
        resolved = next((r["captured"].get("training") for r in fits
                         if not cached_score(r) and isinstance(r.get("captured"), dict)
                         and r["captured"].get("training")), None) or {}
        training[label] = {
            "settings": first.get("settings") or {}, "loss": resolved.get("loss", NOT),
            "schedules": resolved.get("schedules", NOT), "early_stopping": resolved.get("early_stopping", NOT),
            "checkpoint": resolved.get("checkpoint", NOT), "shuffle": resolved.get("shuffle", NOT),
            "augmentation": resolved.get("augmentation", NOT), "init": resolved.get("init", "random"),
            "code": {"entry_point": NOT, "command": source.get("command", NOT),
                     "script": texts.get(source.get("recipe"), NOT),
                     "files": texts.get(source.get("adapter"), NOT)}}
    runs = []
    for run in ordered:
        perf, h = run["performance"], run["history"]
        status = perf.get("status") if perf.get("status") in ENDED else "not_run"
        recipe = recipe_refs.get(run["id"], run.get("recipe") or NOT)
        recipe_settings = training.get(recipe, {}).get("settings") or {}
        entry: Dict[str, Any] = {
            "id": run["id"], "model": model_refs.get(run["id"], run.get("model") or NOT), "training": recipe, "seed": run.get("seed"),
            "kind": "finetune" if run.get("continue_from") else "train",
            "settings": {k: v for k, v in (run.get("settings") or {}).items() if recipe_settings.get(k) != v},
            "history": {"lineage": h.get("lineage"), "parent": h.get("parent"), "move": MOVES.get(h.get("move"), h.get("move")),
                        "hypothesis": or_not(h.get("hypothesis")), "predicted_effect": or_not(h.get("predicted_effect"))},
            "performance": {"status": status}}
        if cached_score(run):
            # Retain the original training kind. Move records how this score entered the search.
            entry["history"]["move"] = "cached_" + run["purpose"]
        if h.get("second_parent"):
            entry["history"]["second_parent"] = h["second_parent"]
        if run.get("allowance") is not None:
            entry["settings"]["allowance"] = run["allowance"]
        p = entry["performance"]
        if status in ("done", "stopped_early"):
            held, elsewhere = dict(perf.get("test") or {}), {}
            for name, data in other_data(s).items():      # a test evaluation on other data is listed with that data
                if name in held:
                    elsewhere.setdefault(data, {})[name] = held.pop(name)
            if elsewhere:
                p["evaluations"] = [{"dataset": data, "split": "test", "metrics": metrics}
                                    for data, metrics in sorted(elsewhere.items())]
            p.update(score=perf.get("score"), valid=perf.get("valid") or NOT, test=held or NOT,
                     parameters=or_not(perf.get("parameters")), training_minutes=or_not(perf.get("training_minutes")),
                     best_epoch=or_not(perf.get("best_epoch")), epochs_run=or_not(perf.get("epochs_run")))
        elif perf.get("reason"):
            p["reason"] = str(perf["reason"])[:400]
        if run.get("period"):
            p["period"] = run["period"]   # this loop's own field: which setting of the run length it was fitted under
        runs.append(entry)
    further = sorted(set(other_data(s).values()))
    if further:
        experiment["datasets"] = {data: {"name": data} for data in further}
    return {"format_version": FORMAT_VERSION, "experiment": experiment, "models": models, "training": training, "runs": runs}


def adapter_files(folder: str) -> Dict[str, str]:
    out = {}
    adapter = os.path.join(folder, "adapter")
    if os.path.isdir(adapter):
        for rel in space.files(adapter):
            if rel.endswith(space.TEXT):
                try:
                    out["adapter/" + rel] = space.read(os.path.join(adapter, rel))
                except (OSError, UnicodeDecodeError):
                    continue
    return out or NOT


def star(study: Dict[str, Any]) -> str:
    """The star this file is on course for, by the format's own rules, and what stands in the way of the next."""
    exp = study["experiment"]
    has_data = exp["data"]["accession"] != NOT
    has_code = bool(study["models"]) and all(m["code"] != NOT for m in study["models"])
    done = [r for r in study["runs"] if r["performance"]["status"] in ("done", "stopped_early")]
    if not has_data or not has_code:
        return "No star: " + ("data.accession is empty" if not has_data else "a model has no code")
    gaps: List[str] = []
    if exp["environment"] == NOT:
        gaps.append("the environment (package versions, devices) is not captured by the adapter")
    if any(m["inference_speed"] == NOT for m in study["models"]):
        gaps.append("inference speed is not measured")
    if any(t["loss"] == NOT for t in study["training"].values()):
        gaps.append("the recipe's loss, schedule and stopping rule are not captured from the objects the script built")
    if any(r["performance"].get("parameters") == NOT for r in done):
        gaps.append("parameter counts are missing")
    if exp["data"]["splits"] == NOT or exp["data"]["preprocessing"] == NOT:
        gaps.append("data.splits or data.preprocessing is empty")
    if not gaps:
        return "On course for Gold."
    return "On course for Silver. For Gold: " + "; ".join(gaps) + "."


def write(controller: Any, view: View) -> str:
    path = os.path.join(controller.run_dir, "study.json")
    write_json(path, build(controller, view))
    return path


# --- reading a study file: designs from another search, on this data or on other data -----------------------------

def load(path: str) -> Dict[str, Any]:
    """A study file (CAMEO format), from a path. Raises ValueError when it is not one."""
    with open(path, "r", encoding="utf-8") as handle:
        study = json.load(handle)
    if not isinstance(study, dict) or not isinstance(study.get("models"), list) or not isinstance(study.get("runs"), list):
        raise ValueError("%s is not a study file: it needs `models` and `runs`" % path)
    return study


def ranked(study: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The models of a study that have a finished run, best first by the study's own metric and direction."""
    experiment = study.get("experiment") or {}
    evaluation = experiment.get("evaluation") or {}
    lower = str(evaluation.get("direction") or "maximize").startswith("min")
    training = study.get("training") or {}
    best: Dict[str, Dict[str, Any]] = {}
    for run in study["runs"]:
        perf = run.get("performance") or {}
        score = perf.get("score")
        if perf.get("status") != "done" or not finite_number(score):
            continue
        held = best.get(run.get("model"))
        if held is None or (score < held["score"] if lower else score > held["score"]):
            best[run.get("model")] = {"score": score, "run": run.get("id"), "training": run.get("training"),
                                      "parameters": perf.get("parameters")}
    out = []
    for model in study["models"]:
        if model.get("id") in best and isinstance(model.get("code"), str) and model["code"] != NOT:
            mine = best[model["id"]]
            script = ((training.get(mine["training"]) or {}).get("code") or {}).get("script")
            out.append({"model": model["id"], "name": model.get("name") or model["id"], "family": model.get("family"),
                        "code": model["code"], "script": script if isinstance(script, str) else None,
                        "score": mine["score"], "run": mine["run"], "parameters": mine["parameters"]})
    return sorted(out, key=lambda m: m["score"], reverse=not lower)


def about(study: Dict[str, Any]) -> Dict[str, Any]:
    """Where a study's designs come from: its id, data, metric and what it concluded."""
    experiment = study.get("experiment") or {}
    evaluation = experiment.get("evaluation") or {}
    data = experiment.get("data") or {}
    return {"study": experiment.get("id"), "title": experiment.get("title"), "data": data.get("name"),
            "metric": evaluation.get("primary_metric"), "direction": evaluation.get("direction"),
            "findings": [f for f in ((experiment.get("conclusions") or {}).get("findings") or []) if isinstance(f, str)][:12]}


def blocks_in(texts: List[Optional[str]], table: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """The marked blocks of this project found by name in a study's code. A study of the same project (the same
    markers) yields them all; code from another project yields none."""
    found: Dict[str, str] = {}
    for text in texts:
        if not text:
            continue
        try:
            segments = space.parse(text)
        except space.SpaceError:
            continue
        for seg in segments:
            if "name" in seg and seg["name"] in table and seg["kind"] == table[seg["name"]]["kind"]:
                found.setdefault(seg["name"], seg["content"])
    return found


def score_there(score: Any, metric: Any, data: Any) -> str:
    """An imported design's earlier score, with what it measured. A score from another search was computed by
    that search's evaluator, on its data: the agents are told so, since a bare number reads as a score here."""
    what = "%s %s" % (score, metric) if metric else "%s, in a metric that search did not name" % score
    return "Its score there was %s%s, as that search's evaluator computed it: it is not a score of this search." % (
        what, " on %s" % data if data else "")

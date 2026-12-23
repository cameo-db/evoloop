"""The menu: every choice a run can make, the presets, and every field of the brief, each with a line
of explanation.

This is the one place the explanations live. `evoloop menu` prints them, and the reference pages of the
documentation (`docs/menu.md`, `docs/fields.md`) are written from them, so neither can drift from what
the brief accepts: a test fails when an option or a field has no entry here, or when a page is stale."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from . import form
from . import skill as skills

STRATEGIES = {
    "lineage": "Species kept alive side by side. A new lineage gets a protected trial, the best few are active, none "
               "takes more than its quota of the local slots, and one that stops gaining retires to the bench.",
    "archive": "The best of each kind of design on a grid (by family and size). Parents are drawn across the grid, "
               "the less visited cells favoured in proportion to `schedule.novelty`.",
    "tournament": "Draw a few of the most recent designs and build on the best of them. Older designs leave the "
                  "population however good they were, so one lucky score cannot dominate for long.",
    "pareto": "Build on the designs that are best on the score and a second figure at once (`strategy.second_metric`: "
              "size, speed, or a metric the runs report). Parents come from that trade-off front, the designs standing "
              "alone on it favoured; a crossover pairs designs from different parts of it.",
    "greedy": "Always build on the current best (or one tied with it within the noise). The right choice when the "
              "budget is too small for a population.",
}
ISLANDS_RESET = (" With `strategy.reset_every` above 0, every so many scored runs the weaker half of the islands start "
                 "again from the best design of an island that was kept (as in FunSearch); what they held stays in the "
                 "record.")
ISLANDS = ("Set `strategy.islands` above 1 to run that many separate populations of the chosen strategy. Each sees its "
           "own results only; every `strategy.migrate_every` scored runs the best design of another island is "
           "brought in as a parent.")
CROSSOVER = {
    "block_swap": "Code takes whole marked blocks from each parent: the trunk of one with the heads of the other, or "
                  "the model of one with the recipe of the other. No agent call. Needs two open blocks that differ.",
    "graft": "The one change that gained most in the donor's history, a recorded and measured difference, is applied "
             "to the recipient by an agent. The child stays in the recipient's lineage.",
    "hybrid": "An agent writes one design from the two parents and says which parts came from each. The child "
              "founds a new lineage with both parents on record.",
}
PARTNER = ("For every kind, the second parent is the candidate whose errors fall least like the first one's, when the "
           "adapter reports where a model's errors fall (`signature` in result.json); otherwise one of another family.")
LOCAL_MOVES = {
    "edit": "One attributable change to the parent's structure, so that the result has one cause. Recorded as "
            "`structural_change`.",
    "settings": "Only values in the params blocks change. Recorded as `settings_move`.",
    "ablation": "One component is removed and nothing else changes: shows what is dead weight.",
}
MODES = {
    "new": "A new family from the known design space (broad exploration). Founds a lineage.",
    "novel": "A design built from or against designs that were rarely built on. Founds a lineage.",
    "cross": "A crossover of two lineages, of one of the kinds in `crossover.kinds`.",
    "local": "A local move on an existing lineage (exploitation), of one of the kinds in `schedule.local_mix`.",
}
RUN_TYPES = {
    "explore_then_exploit": "Most searches. Mostly new designs for the first 60% of the budget, then mostly local "
                            "work and crossover on what was found.",
    "refine": "A known good model. Few lineages, mostly local moves, the overall shape of the model kept.",
    "survey": "A new problem. Mostly new designs throughout, kept on an archive so each kind stays in play.",
    "discovery": "Long runs with cheap evaluations, aiming for something unusual. Architecture and recipe both open, "
                 "novelty high, the lightest harness.",
    "settings_only": "A hyperparameter search. No structure changes; every slot is a settings move.",
    "custom": "Your own choices. Describe the search in `run.description`; where you set nothing, the guidance for "
              "the size of the budget and then the defaults apply.",
}
SPACES = {
    "settings_only": "Only params blocks are open.",
    "module": "Only the structure blocks whose role or name is listed in `space.modules`, and the params blocks.",
    "template": "Every model block is open, and writers are told to keep the overall shape of the baseline.",
    "open_architecture": "Every model block is open; the training recipe is fixed.",
    "architecture_and_recipe": "Every marked block is open: the model and the recipe (the roles in `space.recipe_roles`).",
    "custom": "Only what `space.roles` opens, role by role: {role: open | settings | fixed}.",
}
HARNESS = {
    "minimal": "A writer only: no analyst, a short context. For cheap evaluations and long runs.",
    "standard": "Adds the analyst, which writes lessons from the results every `harness.analyst_every` runs.",
    "full": "As standard. The re-check of the leader it used to add is a choice of its own now (`evaluation.recheck_every`), off unless you choose it.",
}
from .model import catalog as _catalog   # noqa: E402

MODELS = {model: "%s. $%g in, $%g out per million tokens. Effort: %s%s.%s" % (
    info["name"], info["input"], info["output"], ", ".join(info["efforts"]) or "none",
    " (its own default: %s)" % info["own_default"] if info["own_default"] else "",
    " " + info["note"][0].upper() + info["note"][1:] + "." if info["note"] else "")
    for model, info in _catalog.MODELS.items()}
MODELS_NOTE = ("Claude Code and the Anthropic API default to `claude-opus-5-5`. Codex CLI and Antigravity CLI "
               "choose their own model unless you set `agents.default_model` or `agents.models` for a role. "
               "Codex CLI and Antigravity CLI use a call cap and report no dollar price. The list gives Anthropic API rates as of %s. "
               "To override them or price an unlisted API model, set `agents.prices`." % _catalog.AS_OF)
EFFORT = {
    "low": "The least reasoning and the fewest tokens. For simple, high-volume calls.",
    "medium": "The default for every role but the writer: a cost-saving step where quality holds.",
    "high": "The default for the writer, whose designs are where judgment matters most.",
    "xhigh": "Between high and max. Not accepted by the 4.6 models.",
    "max": "The most reasoning, for when correctness matters more than cost.",
    "model_default": "Send no effort: the model uses its own default.",
}
EFFORT_NOTE = ("`agents.effort` is for every role and `agents.efforts` sets one per role, e.g. {writer: xhigh, analyst: low}. "
               "Reasoning is billed as output tokens, so higher effort costs more; the estimate does not count it, and a "
               "run's measured cost does.")
AUTONOMY = {
    "harnessed": "Code decides where the search goes: the schedule picks each slot, there is no strategist, settings "
                 "moves are drawn by code, one proposal per slot. Agents write the designs and the lessons. The fewest "
                 "agent calls of the three.",
    "guided": "Code runs the schedule and a strategist may change its course within the bounds you set. The middle.",
    "agentic": "Agents choose each slot and steer the search: an agent coordinator, a strategist that meets more often "
               "with wider bounds and asks first for nothing, three proposals per slot. Code still keeps the budget, the "
               "floor on new designs, the frozen problem and the records. The most agent calls of the three.",
}
AUTONOMY_NOTE = ("Left empty, the run type decides. What you set yourself in the brief is kept at every level. `evoloop plan` "
                 "and `evoloop estimate` show what the agents are likely to cost at each of the three.")
CONDUCTOR = {
    "code": "The deterministic option. The schedule and the strategy run the search exactly as set; nothing changes course unless you change it.",
    "agent": "An agent runs the search and you talk to it (`evoloop chat`). It answers from the records, changes course from a bounded menu when you ask or when the results call for it, and reports what it did. Code still enforces the budget, the limits and the share of new designs, and records every action.",
}
COORDINATOR = {
    "code": "The schedule picks the kind of slot and the strategy picks the parents.",
    "agent": "An agent picks each slot from options code prepares; what the schedule alone would have picked is "
             "recorded beside every choice.",
}
STRATEGIST_MODES = {
    "off": "No strategist. The schedule runs as set unless you change it.",
    "advise": "The strategist meets and decides, and every decision waits for your yes or no.",
    "act": "Small decisions are applied at once and recorded; large ones wait for your yes or no.",
}
STRATEGIST_ACTIONS = {
    "stay": "Change nothing. Often the right decision.",
    "shares": "The shares of new designs, crossover and local moves for the phase in force. New designs never "
              "below `strategist.min_new_share`; a share more than `strategist.max_share_shift` from where you left it waits.",
    "novelty": "The novelty dial, and the novel share of new designs.",
    "local_mix": "The shares of the local moves: edit, settings, ablation.",
    "crossover_kinds": "Which kinds of crossover are used; at least one.",
    "force": "The next few slots (at most `strategist.force_max` on order in all) go to one mode, and if named to one kind of "
             "crossover or local move.",
    "retire": "Take a lineage out of the active set. Never the one that holds the best design.",
    "revive": "Give a retired or benched lineage a second chance: active again until it has gone as long without a gain.",
    "direction": "A standing note to the writers, such as where new designs should look. At most three stand at once.",
    "strategy": "Change the evolution strategy. Waits for you by default (`strategist.ask_first`).",
    "question": "Ask you something. The run does not wait for the answer.",
}
SPEND_POLICIES = {
    "pace": "When the agents' cost per design puts the run on course to pass `budget.model_dollars`, the run is made "
            "cheaper one step at a time: one proposal fewer per slot; slots chosen by code; the analyst half as often; "
            "the strategist half as often; reviews at the end only; settings moves drawn by code.",
    "none": "Nothing is adjusted. The cap still stops agent calls when it is reached.",
}
REVIEWS = {
    "none": "No reviews; the scorecard only.", "end": "One review, when the run ends.",
    "halfway": "At 50% of the budget and at the end.", "thirds": "At 33%, 67% and the end.",
    "quarterly": "At 25%, 50%, 75% and the end.", "on_demand": "Only when asked for with `evoloop review`.",
}

FIELDS: Dict[str, str] = {
    "objective.goal": "What is being improved and why. Every agent reads it on every call.",
    "objective.metric": "The name of the metric your evaluator reports as its score, such as pearson_r or val_loss. Recorded in the study file as the metric that was optimized.",
    "objective.direction": "maximize or minimize.",
    "objective.constraints": "Limits on a solution, as text. Shown to the writers; not enforced by code.",
    "objective.success_threshold": "A score at which the search stops designing and ends.",
    "run.type": "The named bundle of settings to start from. See the run types.",
    "run.description": "Your own description of the search. Kept as the first note the agents read.",
    "run.skill": "What kind of optimization this is: a built-in skill (see the skills) or the path of a skill folder of your own. It sets what suits the task and gives the agents guidance for it; independent of the run type.",
    "space.preset": "Which marked blocks are open. See the search spaces.",
    "space.modules": "With preset `module`: the roles or block names that are open.",
    "space.roles": "Per role (or block name): open, settings or fixed. Overrides the preset for that role.",
    "space.settings": "The params blocks: open, fixed, or a list of block names that may move.",
    "space.recipe_roles": "The roles that make up the training recipe; other structure blocks make up the model.",
    "space.forbidden": "What must not be done, as text. Shown to the writers; not checked by code.",
    "space.must_keep": "What must be kept, as text. Shown to the writers; not checked by code.",
    "space.forbidden_terms": "Strings a block may not contain. Enforced by code: a design that has one is not run.",
    "space.ranges": "Bounds for the settings estimator (`variation.settings_by: tpe`): {\"block.key\": [low, high]}. Without one a setting may move a hundredfold either way.",
    "strategy.mechanism": "How parents are chosen and what stays in the population. See the strategies.",
    "strategy.islands": "Separate populations of the strategy; 1 for none.",
    "strategy.migrate_every": "With islands: scored runs of an island between migrations into it.",
    "strategy.tournament_size": "With `tournament`: how many are drawn for each parent.",
    "strategy.window": "With `tournament`: how many of the most recent designs make up the population.",
    "strategy.descriptors": "With `archive`: what makes a cell: `family`, `size`, `behaviour` (designs whose errors fall alike, from the `signature` the runs report), or the name of a metric the runs report.",
    "strategy.reset_every": "With islands: scored runs of the whole search between resets of the weaker half of the islands; 0 for never.",
    "strategy.second_metric": "With `pareto`: the second figure to do well on: `parameters`, `examples_per_s`, `training_minutes`, or a metric the runs report.",
    "strategy.second_direction": "With `pareto`: whether less (minimize) or more (maximize) of the second figure is better.",
    "strategy.behaviour_similarity": "How alike (correlation, 0 to 1) the errors of two designs must fall for them to count as the same behaviour.",
    "schedule.phases": "The shares of new designs, crossover and local moves, by phase: each phase holds until that "
                       "share of the budget is spent.",
    "schedule.novel_share": "The part of the `new` share that goes to `novel` slots.",
    "schedule.novelty": "0 to 1. How much a design far from everything tried is favoured: in the choice among several "
                        "proposals, and in the archive's draw of a parent.",
    "schedule.novelty_measure": "What a novel slot counts as different: `code` (rarely built on), `behaviour` (errors fall unlike the leader's), or `auto` (behaviour where the runs report a signature).",
    "schedule.adaptive": "0 to 1. 0 follows the phases exactly; above 0 blends in what each mode has returned.",
    "schedule.floor": "With an adaptive schedule: the least share any mode keeps.",
    "schedule.founder_credit": "With an adaptive schedule: the part of each gain credited to the slot that founded the "
                               "lineage, rather than to the move that made the gain.",
    "schedule.local_mix": "The shares of the local moves: edit, settings, ablation.",
    "population.lineages": "With `lineage`: how many lineages are active at once.",
    "population.quota": "With `lineage`: the largest share of the local slots one lineage may take.",
    "population.trial_runs": "With `lineage`: runs a new lineage gets before it is compared with others.",
    "population.retire_after": "With `lineage`: local moves in a row without a gain after which a lineage retires.",
    "population.tie_margin": "Candidates within this many noise floors of a lineage's best count as tied for parent.",
    "population.specialist_rate": "How often the parent is the candidate best on one of `evaluation.speciality_metrics`.",
    "crossover.kinds": "The kinds of crossover that may be used. Only these are used.",
    "variation.proposals_per_slot": "How many proposals the writer returns for a slot; one is chosen and trained.",
    "variation.step_adaptation": "Ask for bolder local edits when a lineage's recent ones gain often, smaller when rarely.",
    "variation.settings_by": "Who makes a settings move: an `agent`; a `sampler` in code that nudges one value (no call); or `tpe`, a Bayesian estimator in code that draws every setting from what the best designs used (no call).",
    "variation.edit_format": "How a writer returns a change to part of a block: `full` (the whole block) or `diff` (find-and-replace edits, fewer tokens on large blocks; an edit that does not apply exactly once is refused).",
    "variation.approaches": "Ways of working handed to the writers, one per slot, kept or dropped by how their designs did: `off`, `fixed` (only yours) or `evolve` (the analyst adds to them).",
    "variation.approach_pool": "With `evolve`: the most approaches kept at once; past it the worst proven one is retired.",
    "variation.approach_seeds": "Your own approaches: a list of short instructions on how to go about designing. Never retired.",
    "harness.autonomy": "How much of the search the agents decide: harnessed, guided or agentic. Sets the fields below it.",
    "harness.level": "How much oversight runs beside the writer. See the harness levels.",
    "harness.coordinator": "Who picks each slot: code or an agent.",
    "harness.conductor": "Who runs the search as a whole: code (the schedule, deterministic) or an agent you talk to with `evoloop chat`.",
    "harness.analyst_every": "Finished runs between two analyses.",
    "strategist.mode": "Whether an agent reviews the search as a whole and may change its course. See the strategist.",
    "strategist.every": "Scored designs between two meetings of the strategist.",
    "strategist.plateau": "Designs with no rise in the best score after which the strategist meets at once.",
    "strategist.horizon": "Designs after a decision at which what followed it is scored.",
    "strategist.min_new_share": "The least share of new designs the strategist may set: exploration is protected.",
    "strategist.max_share_shift": "How far a share may stand from where you last left it without your yes.",
    "strategist.force_max": "The most slots the strategist may have on order at once.",
    "strategist.ask_first": "The actions that always wait for your yes, whatever the mode.",
    "evaluation.allowance": "The length of one training run, in the project's own unit. Passed to every job.",
    "evaluation.allowance_unit": "The name of that unit (steps, epochs, seconds), for the records.",
    "evaluation.seed": "The seed of every design's first fit.",
    "evaluation.noise": "How much the score differs between two fits of one model. A smaller difference is no difference.",
    "evaluation.screen_fraction": "The point of a new design's first run at which it is compared with earlier new designs.",
    "evaluation.screen_keep": "The share of new designs that goes on past that point; 1 switches screening off.",
    "evaluation.screen_min_pool": "Earlier designs needed at a point before any is stopped there (the screen and every rung of the ladder).",
    "evaluation.ladder": "A promotion ladder: a list of rungs {at: share of a run, keep: share that goes on}. At each rung the weaker designs stop and are charged that share, so the budget covers more designs. Empty for the single screen.",
    "evaluation.ladder_applies": "With a ladder: `all` designs are subject to it, or only `new` ones (the first run of a new design).",
    "evaluation.repeats": "Whether any evaluations are spent on fitting a design a second time: none (each design once) or choose.",
    "evaluation.noise_fits": "Fits of the baseline the noise is measured from; 0 keeps the value given. Costs that many evaluations less one.",
    "evaluation.recheck_every": "Designs between two fits of the leader on a new seed; 0, the default, never. Each costs one evaluation.",
    "evaluation.retire_recheck": "Fit a lineage's best design once more before the lineage is retired. One evaluation per lineage.",
    "evaluation.final_refits": "The best designs fitted again on a new seed when the budget is spent; held back from the budget.",
    "evaluation.speciality_metrics": "Metrics a run reports, with their direction, by which a specialist parent is chosen.",
    "evaluation.metrics": "The validation metrics to track, each with how it is computed: {name: definition}. The names are those your evaluator reports under diagnostics. Shown to the agents, recorded in the study file, and listed on the leaderboard. The report warns when one is missing from the results.",
    "evaluation.test_metrics": "The held-out evaluations to run on every design, in the same form: {name: definition}, or {name: {definition, dataset}} for an evaluation on other data. The names are those your evaluator reports under diagnostics.hidden. Never shown to an agent or used for selection. Recorded in the study file and listed on the leaderboard.",
    "evaluation.schedule_depends_on_length": "Whether the learning-rate schedule depends on the run's length. If not, "
                                             "a longer run can continue a checkpoint.",
    "evaluation.keep_checkpoints": "Whether the adapter keeps checkpoints that a later run can continue.",
    "evaluation.inherit_weights": "A child is handed its parent's checkpoint folder (EVO_PARENT_CHECKPOINT_DIR) so the adapter can start from the weights that fit. Changing it begins a new period.",
    "evaluation.keep_weights": "Whether the trained weights of finished designs are kept: all (the default), a number K (the top K done designs by score; the checkpoint folders of the rest are cleared), or none (scores only). The adapter saves its best-epoch weights as best.pt in EVO_CHECKPOINT_DIR. Independent of keep_checkpoints.",
    "evaluation.on_length_change": "When the run length changes: auto, continue, rerun, or compare_anyway.",
    "evaluation.leaders_refit": "When a new period begins: how many lineages' leaders are fitted again.",
    "evaluation.test_set": "`held_out` when test scores are kept from the search. Recorded in the study file.",
    "evaluation.quick_check": "A command that tests a design in seconds. A design that fails it is not trained.",
    "evaluation.variables": "Environment variables passed to every job, e.g. {PATIENCE: 5}: the adapter's own knobs. A change begins a new period.",
    "budget.evaluations": "How many models may be trained in all.",
    "budget.model_dollars": "The maximum spend for the Anthropic API or Claude Code. Leave unset for Codex CLI and Antigravity CLI.",
    "budget.model_calls": "The maximum number of agent calls. Required for codex_cli and antigravity_cli. Neither reports a dollar cost.",
    "budget.wall_clock_hours": "After this long the search starts nothing more and ends when its jobs do.",
    "budget.max_uncounted_failures": "Failed or invalid designs that are not charged; beyond it each is charged.",
    "budget.max_uncounted_rejections": "Designs rejected for a limit that are not charged; beyond it each is charged.",
    "budget.spend_policy": "pace (make the run cheaper when it is heading past the spend cap) or none.",
    "budget.reserve_share": "The last part of the spend cap, kept for writing designs.",
    "baseline.mode": "train (fitted inside the search), import (a finished fit) or skip.",
    "baseline.import_from": "With import: the folder holding the fit's result.json.",
    "compute.gpus": "How many training jobs run at once.",
    "compute.scheduler": "local (processes on this machine, each given its own GPU) or slurm.",
    "compute.allocation": "On Slurm: per_design (each design its own job, submitted as GPUs come free) or block (one job holds every GPU and the designs run inside it; started with `evoloop controller`).",
    "compute.partition": "Slurm partition.",
    "compute.qos": "Slurm QoS: one name, or a list in order of preference, [{name: a, max_jobs: 8}, {name: b}].",
    "compute.gpu_type": "Slurm gres type, e.g. a100; empty for any free GPU.",
    "compute.larger_gpu_type": "Slurm gres type for designs too large for the GPU they got: the adapter exits 76 (it is told EVO_LARGER_GPU) and the run is submitted again on this type, uncharged. Empty for none.",
    "compute.gpus_per_job": "GPUs each job asks for; 0 for a CPU job.",
    "compute.cpus_per_job": "Processors each job asks for.",
    "compute.mem_gb": "Memory each job asks for.",
    "compute.time_limit": "Slurm time limit, per start of a job. A run that reaches it is submitted again and continues from its checkpoint, so a short limit, which starts sooner, is enough when the evaluator resumes.",
    "compute.setup": "Shell lines run first in each job, e.g. activating an environment.",
    "compute.extra_sbatch": "Further sbatch options.",
    "compute.infrastructure_retries": "How often in a row a run ended by the machine (time limit, preemption, failed node) is started again without having got further. A start that got further than the last is always followed by another.",
    "compute.max_running": "A cap on jobs at once, below `compute.gpus`, that can be moved during a run.",
    "compute.refresh_waiting": "On Slurm: a design still waiting for its first start is replaced when a design of its lineage has since beaten its parent by more than the noise floor. The job keeps its place in the queue; the replaced design is not charged. At most twice per job.",
    "compute.max_waiting": "On Slurm: no new design is written while this many jobs await their first start on the usual GPU type.",
    "run_command": "The command that trains one design, started in its working copy.",
    "audit.reviews": "When the assessor reviews the agents. See the review schedules, or give a list of shares.",
    "audit.review_roles": "`all`, or the list of roles to review.",
    "agents.backend": "stub (no cost), anthropic_api, claude_code, codex_cli, or antigravity_cli.",
    "agents.stub_module": "With stub: a Python file with respond(role, context); empty for the built-in stub.",
    "agents.default_model": "The model every role uses unless `agents.models` names another. The defaults codex-default and antigravity-default leave the choice to the respective CLI.",
    "agents.effort": "How hard the model reasons across roles. Choose low, medium, high, xhigh, max, or model_default. Antigravity CLI uses model_default unless overridden.",
    "agents.efforts": "Overrides `agents.effort` per role. Antigravity CLI starts with no overrides.",
    "agents.fallbacks": "default: where the model supports it, a request it declines is answered by another model in the same call. off: it is lost.",
    "agents.models": "A model per role: {writer: ..., analyst: ...}.",
    "agents.writer_mix": "Several models for the writers, by share of the calls: [{model: a, share: 0.8}, {model: b, share: 0.2}], each with an effort if wanted. The report compares their designs.",
    "agents.max_tokens": "The longest reply (anthropic_api only).",
    "agents.call_timeout_seconds": "How long one call may take.",
    "agents.max_concurrent_calls": "How many calls run side by side.",
    "agents.max_retries": "Retries of a call that failed for a passing reason; a refusal for the account's limit is never retried.",
    "agents.prices": "Dollars per million tokens, {model: {input: x, output: y}}, over the built-in list. Needed for a model "
                     "the list does not have: without a price the spend cap cannot count its calls.",
    "data.name": "The dataset's name.",
    "data.accession": "The dataset's DOI, accession or link. The study file earns no star without it.",
    "data.input": "What an input is.",
    "data.output": "What an output is.",
    "data.examples": "Counts: {train: n, valid: n, test: n}.",
    "data.preprocessing": "How the data was prepared.",
    "data.splits": "How the split was made, with its code or files.",
    "data.fraction": "The share of the training data a run uses. Passed to jobs as EVO_DATA_FRACTION.",
    "depositor.name": "Who deposits the study.", "depositor.orcid": "Their ORCID.",
    "depositor.lab": "Their lab.", "depositor.institution": "Their institution.",
    "license": "The licence of the study file.",
    "report.columns": "Further leaderboard columns: valid.<metric>, test.<metric>, speed, best_epoch, epochs_run.",
    "report.top": "How many designs the leaderboard shows; the baseline and reference rows are always shown.",
    "limits": "Hard limits on a design, enforced by code: {metric: {max: x}} or {min: x}, on any figure a result reports, `parameters` or `examples_per_s`.",
}

SKILLS = skills.summaries()
SKILLS_NOTE = ("A skill says what kind of problem the search is; the run type says how to search. Skills can be combined "
               "(`run.skill: [a, b]`), and a search gets its own editable copy of each in its `skills/` folder. "
               "`evoloop skills NAME` shows a skill in full, and `evoloop skills NAME --copy DIR` writes it out as a "
               "folder to edit and use as your own (`run.skill: DIR`).")

SECTIONS: List[Tuple[str, str, str, Dict[str, str], str]] = [
    ("run-types", "Run types", "run.type", RUN_TYPES, ""),
    ("skills", "Skills: the kind of optimization", "run.skill", SKILLS, SKILLS_NOTE),
    ("autonomy", "Autonomy: agentic first, or strongly harnessed", "harness.autonomy", AUTONOMY, AUTONOMY_NOTE),
    ("models", "Models", "agents.default_model", MODELS, MODELS_NOTE),
    ("effort", "Effort", "agents.effort", EFFORT, EFFORT_NOTE),
    ("strategies", "Evolution strategies", "strategy.mechanism", STRATEGIES, ISLANDS + ISLANDS_RESET),
    ("modes", "Slot modes", "schedule.phases", MODES, ""),
    ("crossover", "Crossover kinds", "crossover.kinds", CROSSOVER, PARTNER),
    ("moves", "Local moves", "schedule.local_mix", LOCAL_MOVES, ""),
    ("spaces", "Search spaces", "space.preset", SPACES, ""),
    ("harness", "Harness levels", "harness.level", HARNESS, ""),
    ("conductor", "Who runs the search", "harness.conductor", CONDUCTOR, ""),
    ("coordinator", "Who picks each slot", "harness.coordinator", COORDINATOR, ""),
    ("strategist", "The strategist", "strategist.mode", STRATEGIST_MODES, ""),
    ("strategist-actions", "What the strategist may do", "strategist.ask_first", STRATEGIST_ACTIONS,
     "Every decision is a ledger entry with the gain it expects, scored `strategist.horizon` designs later."),
    ("spend", "Spend policies", "budget.spend_policy", SPEND_POLICIES,
     "The last `budget.reserve_share` of the cap is kept for writing designs: the analyst, the strategist, the "
     "reviews and the coordinator agent stop when it is reached."),
    ("reviews", "Review schedules", "audit.reviews", REVIEWS, "Or a list of shares of the budget, such as [0.1, 0.4, 0.8]."),
]
PRESETS = {"run-types": form.RUN_TYPES, "autonomy": form.AUTONOMY,
           "skills": {name: (skills.load(name)[0] or {}).get("settings") or {} for name in skills.names()}}
TOPICS = [s[0] for s in SECTIONS] + ["guidance", "defaults", "fields", "all"]


def show(value: Any) -> str:
    return json.dumps(value, default=str)


def when(path: str) -> str:
    """Whether a setting can change during a run."""
    if form.starts_period(path):
        return "yes, and a new period begins"
    return "yes" if form.is_live(path) else "no"


def preset_lines(overlay: Dict[str, Any], indent: str) -> List[str]:
    return ["%s%s = %s" % (indent, key, show(value)) for key, value in sorted(form.flatten(overlay).items())]


def text(topic: str = "all") -> str:
    out: List[str] = []
    for key, title, field, entries, note in SECTIONS:
        if topic not in ("all", key):
            continue
        out += ["", "%s  (%s)" % (title.upper(), field)]
        for name, words in entries.items():
            out.append("  %-22s %s" % (name, words))
            if key in PRESETS:
                out += preset_lines(PRESETS[key][name], "      ") or ["      (sets nothing itself)"]
        if note:
            out.append("  " + note)
    if topic in ("all", "guidance"):
        out += ["", "BUDGET GUIDANCE  (budget.evaluations)",
                "  Applied below the run type and the brief: what you or the run type set wins."]
        for _, label, overlay in form.GUIDANCE:
            out.append("  %s evaluations" % label)
            out += preset_lines(overlay, "      ")
    if topic in ("all", "defaults", "fields"):
        out += ["", "FIELDS OF THE BRIEF  (field = default; changeable during a run?)"]
        for path, default in form.flatten(form.DEFAULTS).items():
            out.append("  %s = %s   [%s]" % (path, show(default), when(path)))
            if topic != "defaults":
                out.append("      " + FIELDS.get(path, ""))
    return "\n".join(out).strip() + "\n"


def cell(words: str) -> str:
    return words.replace("|", "\\|").replace("\n", " ")


def menu_markdown() -> str:
    out = ["# Options and presets", "",
           "Every option a search can be given, and what each preset sets. Written from the code (`evoloop menu --markdown`), so it "
           "lists exactly what the brief accepts.", ""]
    for key, title, field, entries, note in SECTIONS:
        out += ["## %s" % title, "", "Set with `%s`." % field, "", "| Option | What it does |", "|---|---|"]
        out += ["| `%s` | %s |" % (name, cell(words)) for name, words in entries.items()]
        out.append("")
        if note:
            out += [note, ""]
        if key in PRESETS:
            out += ["### Settings of each %s" % {"run-types": "run type", "autonomy": "level of autonomy", "skills": "skill"}[key], "",
                    "It is a bundle of settings. Anything you set yourself in the brief wins over it.", ""]
            for name in entries:
                lines = preset_lines(PRESETS[key][name], "")
                out += ["**`%s`**" % name, ""] + (["```", *lines, "```"] if lines else ["Sets nothing itself."]) + [""]
    out += ["## Budget guidance", "",
            "Applied below the run type and the brief, from `budget.evaluations`: under 45 is \"about 30\", under 180 "
            "\"about 100\", under 600 \"about 300\", otherwise \"1,000 or more\". When the guidance suggests a "
            "different strategy from the run type's, `evoloop plan` says so and the run type's stands.", ""]
    for _, label, overlay in form.GUIDANCE:
        out += ["**%s evaluations**" % label, "", "```", *preset_lines(overlay, ""), "```", ""]
    return "\n".join(out).rstrip() + "\n"


# Where each group of fields is explained.
CONCEPT = {"schedule": "schedule.md", "strategy": "parents.md", "population": "parents.md#lineage", "crossover": "moves.md#crossover",
           "variation": "moves.md", "harness": "agents.md", "strategist": "strategist.md", "evaluation": "comparable.md",
           "budget": "cost.md", "compute": "servers.md", "agents": "models.md", "space": "setting-up.md#1-mark-the-editable-code",
           "limits": "early-stopping.md#limits", "run": "which-search.md",
           "data": "study.md", "depositor": "study.md", "audit": "auditing.md", "report": "steering.md#monitoring"}


def anchor(path: str) -> str:
    """The id of a field on the fields page: `schedule.novelty` is `fields.md#schedule-novelty`."""
    return path.replace(".", "-")


def fields_markdown() -> str:
    out = ["# Brief fields", "",
           "Every field of `brief.yaml`: its default, the values it accepts, and whether it can change while a search "
           "is running. This page is written from the code (`evoloop menu fields --markdown`).", "",
           "A field you leave empty takes its value from the first of these that has one: a change made during the "
           "search, the brief, the skill, the level of autonomy, the run type, the guidance for the size of the "
           "budget, the default. `evoloop plan` shows which, for every field.", "",
           "Fields marked **asked** have no default and are asked during set-up. In the third column, *yes* means the "
           "field can be changed during a search; *yes, and a new period begins* that changing it also starts a new comparison period "
           "([why](comparable.md#periods)), and *no* that it is fixed once a search starts.", "",
           "Jump to: " + " · ".join("[%s](#%s)" % (g, g) for g in dict.fromkeys(p.split(".")[0] for p in form.flatten(form.DEFAULTS)))]
    group = None
    for path, default in form.flatten(form.DEFAULTS).items():
        head = path.split(".")[0]
        if head != group:
            group = head
            out += ["", "## %s" % head, ""]
            if head in CONCEPT:
                out += ["Explained in [%s](%s)." % (CONCEPT[head].split("#")[0].replace(".md", "").replace("-", " "), CONCEPT[head]), ""]
            out += ["| Field | Default | Changes in a search | What it is |", "|---|---|---|---|"]
        asked = " **asked**" if path in form.REQUIRED else ""
        choices = form.CHOICES.get(path)
        accepts = " Accepts: %s." % ", ".join("`%s`" % c for c in choices) if choices else ""
        out.append('| <a id="%s"></a>`%s`%s | `%s` | %s | %s%s |' % (anchor(path), path, asked, cell(show(default)), when(path),
                                                                 cell(FIELDS.get(path, "")), accepts))
    return "\n".join(out).rstrip() + "\n"


def missing() -> List[str]:
    """Options and fields with no explanation here: must be empty."""
    out = []
    for name, known, entries in (("strategy", form.MECHANISMS, STRATEGIES), ("crossover", form.CROSS_KINDS, CROSSOVER),
                                 ("local move", form.LOCAL_MOVES, LOCAL_MOVES), ("mode", form.MODES, MODES),
                                 ("run type", tuple(form.RUN_TYPES), RUN_TYPES), ("space", form.SPACES, SPACES),
                                 ("harness", form.HARNESS, HARNESS), ("review", tuple(form.REVIEW_PRESETS), REVIEWS),
                                 ("coordinator", form.CHOICES["harness.coordinator"], COORDINATOR),
                                 ("conductor", form.CHOICES["harness.conductor"], CONDUCTOR),
                                 ("autonomy", form.CHOICES["harness.autonomy"], AUTONOMY),
                                 ("effort", form.CHOICES["agents.effort"], EFFORT),
                                 ("strategist mode", form.CHOICES["strategist.mode"], STRATEGIST_MODES),
                                 ("strategist action", form.STRATEGIST_ACTIONS, STRATEGIST_ACTIONS),
                                 ("spend policy", form.CHOICES["budget.spend_policy"], SPEND_POLICIES)):
        out += ["%s %s" % (name, option) for option in known if option not in entries]
        out += ["%s %s (not an option)" % (name, option) for option in entries if option not in known]
    paths = form.flatten(form.DEFAULTS)
    out += ["field %s" % path for path in paths if not FIELDS.get(path)]
    out += ["field %s (not a field)" % path for path in FIELDS if path not in paths]
    return out


# --- the plan explorer of the documentation ---------------------------------------------------------
PLAN_BUDGETS = (30, 100, 300)


def plans() -> Dict[str, Any]:
    """What a search comes to for every combination of run type, skill, level of autonomy and size of budget:
    the data behind the documentation's plan explorer. Worked out by the same code that resolves a real brief,
    so the page cannot say something the tool does not do."""
    from . import estimate
    run_types = list(form.RUN_TYPES)
    names = [""] + skills.names() + list(PLAN_COMBOS)
    levels = [""] + list(form.CHOICES["harness.autonomy"])
    warnings: List[str] = []
    rows: Dict[str, Any] = {}
    for run_type in run_types:
        for name in names:
            for level in levels:
                for budget in PLAN_BUDGETS:
                    brief: Dict[str, Any] = {"objective": {"goal": "explore", "direction": "maximize"},
                                             "run": {"type": run_type}, "budget": {"evaluations": budget},
                                             "evaluation": {"allowance": 10, "noise": 0.01}, "agents": {"backend": "anthropic_api"}}
                    if name:
                        brief["run"]["skill"] = name
                    if level:
                        brief["harness"] = {"autonomy": level}
                    s, sources = form.resolve(brief)
                    steps, everyone = form.rungs(s)
                    calls = {role: int(round(n[1])) for role, n in estimate.calls(s).items() if n[1] >= 0.5}
                    marks = []
                    for note in form.warnings(s):
                        if note not in warnings:
                            warnings.append(note)
                        marks.append(warnings.index(note))
                    rows["|".join([run_type, name, level, str(budget)])] = {
                        "strategy": s["strategy"]["mechanism"], "islands": int(s["strategy"]["islands"]),
                        "second": s["strategy"].get("second_metric"), "descriptors": s["strategy"]["descriptors"],
                        "space": s["space"]["preset"], "novelty": s["schedule"]["novelty"],
                        "phases": [[p["until"], p.get("new", 0), p.get("cross", 0), p.get("local", 0)] for p in s["schedule"]["phases"]],
                        "novel_share": s["schedule"]["novel_share"], "local_mix": s["schedule"]["local_mix"],
                        "settings_by": s["variation"]["settings_by"], "proposals": int(s["variation"]["proposals_per_slot"]),
                        "level": s["harness"]["level"], "coordinator": s["harness"]["coordinator"],
                        "strategist": s["strategist"]["mode"], "lineages": int(s["population"]["lineages"]),
                        "stop": ("ladder" if everyone else ("screen" if steps[0]["keep"] < 1 else "none")),
                        "rungs": [[r["at"], r["keep"]] for r in steps],
                        "designs": int(round(budget / form.mean_charge(s))), "calls": calls, "warn": marks,
                        # Where each of the values shown came from, so that the page never states one without its source.
                        "from": {key: sources.get(path, "default") for key, path in (
                            ("strategy", "strategy.mechanism"), ("space", "space.preset"), ("phases", "schedule.phases"),
                            ("settings_by", "variation.settings_by"), ("level", "harness.level"),
                            ("strategist", "strategist.mode"), ("proposals", "variation.proposals_per_slot"))}}
    return {"run_types": run_types, "skills": names, "levels": levels, "budgets": list(PLAN_BUDGETS),
            "about": {"run_types": RUN_TYPES, "skills": dict({"": "No skill: the run type and the defaults decide."}, **{
                n: (skills.combine(n)[0] or {}).get("objective") or (skills.combine(n)[0] or {}).get("summary", "") for n in skills.names() + list(PLAN_COMBOS)}),
                "levels": dict({"": "Left to the run type."}, **AUTONOMY), "strategies": STRATEGIES, "spaces": SPACES,
                "goals": dict({n: (skills.load(n)[0] or {}).get("goal", n) for n in skills.names()}, **PLAN_COMBOS)},
            "warnings": warnings, "plans": rows}


# Combinations of skills the library recommends, offered in the plan explorer beside the single skills.
PLAN_COMBOS = {"model-distillation, model-size-frontier": "Distil students at several sizes",
               "model-distillation, model-efficiency": "Distil the smallest student that holds the score",
               "model-finetuning, model-training-recipe": "Fine-tune with the recipe open",
               "bioinformatics-algorithm, algorithm-runtime": "A method that is more accurate and faster"}


def plans_json() -> str:
    return json.dumps(plans(), sort_keys=True, separators=(",", ":")) + "\n"

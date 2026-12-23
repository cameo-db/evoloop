# Skill library

Every skill that comes with evoloop. This page is written from the skill files themselves (`evoloop skills --markdown`). Each is a template: a search copies the ones it names into its own `skills/` folder, and that copy is yours to edit. [Edit or write a skill](skills.md) explains how, and [Skill file format](skill-format.md) is the reference for the file.

| Skill | Domain | For |
|---|---|---|
| [`model-performance`](#model-performance) | model | the best score, nothing else weighed |
| [`model-distillation`](#model-distillation) | model | a smaller or faster model that matches a larger model or an ensemble |
| [`model-efficiency`](#model-efficiency) | model | a smaller or faster model that keeps the original's score |
| [`model-ensemble-members`](#model-ensemble-members) | model | a set of strong models whose errors do not coincide |
| [`model-finetuning`](#model-finetuning) | model | the best score on a task starting from a pretrained model |
| [`model-finetuning-replay`](#model-finetuning-replay) | model | a better score on the narrow task while the broad score is kept |
| [`model-mechanism-ensemble`](#model-mechanism-ensemble) | model | many mechanistically different models, each on par with the reference on held-out data |
| [`model-mechanistic`](#model-mechanistic) | model | a better fit without losing what the parameters mean |
| [`model-rule-formula`](#model-rule-formula) | model | a formula with few terms that predicts held-out data and transfers to unseen systems |
| [`model-size-frontier`](#model-size-frontier) | model | the best model at every size or speed across a broad range |
| [`model-training-recipe`](#model-training-recipe) | model | a better score from the same architecture, by training it better |
| [`algorithm-runtime`](#algorithm-runtime) | algorithm | the same results in less time or memory |
| [`bioinformatics-algorithm`](#bioinformatics-algorithm) | bioinformatics | better accuracy against a truth set, at an acceptable run time |
| [`data-pipeline`](#data-pipeline) | pipeline | the same output from a pipeline in less time, memory or cost |
| [`distillation-frontier`](#distillation-frontier) | model | the best student at every speed across a range, each judged against the teachers and a published reference |
| [`settings-tuning`](#settings-tuning) | settings | the best hyperparameters for a fixed model |
| [`settings-tuning-bayesian`](#settings-tuning-bayesian) | settings | the best hyperparameters for a fixed model, at no agent cost |

## Model

### model-performance

**Raise a model's score.** Raise the validation score by whatever the open blocks allow. Size and speed are not weighed unless you set limits.

*When to choose it.* The default for model development. Choose something more specific when the goal is a smaller model (model-efficiency), a family across sizes (model-size-frontier), a student of a teacher (model-distillation), or when only the training recipe or the settings may change.

| | |
|---|---|
| File | [`evoloop/skills/model-performance/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-performance/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-performance/skill.yaml)) |
| Tags | accuracy, performance, architecture, general |
| Sets | nothing: guidance only |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 6, in the guide |
| Needs from the evaluator | a search on a fixed random fraction of the training data is cheaper and often ranks designs much as the full data would; check that on a few designs retrained on all the data: the fraction, how it is drawn, and how many top designs are retrained on all the data afterwards are the person's choices; checkpoint every epoch (weights, optimizer, schedule, best state, random-generator states) and resume from it, so a preempted or time-limited job continues instead of restarting; save the best-epoch weights as best.pt in EVO_CHECKPOINT_DIR, and ask whether to keep them (evaluation.keep_weights: none, all, or the top K): a search keeps scores only, and a design's weights otherwise mean training it again; on mixed hardware, scores of the same design differ slightly between nodes; set the noise floor from that, not from a rerun on the same node |
| Goes well with | `model-training-recipe` |
| Not with | `settings-tuning` |

[The guide for this goal](guides/model-performance.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-distillation

**Distil a student from a teacher.** Train a smaller or faster student to match a teacher. The student's architecture and its training recipe (loss, optimizer, learning rate, regularization, augmentation) are both open.

*When to choose it.* You have a strong model or ensemble that is too large or slow to use, and want a student that keeps its accuracy. If the teacher is simply the model you want to shrink, and one cheaper model is the aim, use model-efficiency: it treats that model as the teacher. If no trained model's outputs are available, there is nothing to distil: use model-performance with limits on size.

| | |
|---|---|
| File | [`evoloop/skills/model-distillation/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-distillation/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-distillation/skill.yaml)) |
| Tags | distillation, student, teacher, compression, ensemble, augmentation |
| Sets | `report.columns`, `space.preset`, `variation.approach_seeds`, `variation.approaches` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 7, in the guide |
| Needs from the evaluator | the training script must produce the teacher's outputs (or read stored ones) and train the student against them; the loss and augmentation blocks should be marked as open recipe blocks; to rank on speed or size, report `parameters` and `inference_speed.examples_per_s` in result.json; then `strategy.mechanism: pareto` or `limits` can use them; if the teacher is an ensemble, add a reference row for the ensemble and one for its best single member, and one for the best member retrained on the same amount of data as the students; store the teacher's outputs (mean and, for an ensemble, variance across members) for every measured input once, before the search, rather than running the teacher inside each student's job; say in the task description which teacher-labelled augmentation is available (none, a stored pool, or live labelling) and what it costs per epoch; a search over many students is often run without it and the chosen students retrained with it; report agreement with the teacher under diagnostics (fidelity) but score on the measured validation targets |
| Goes well with | `model-size-frontier`, `model-efficiency` |
| Not with | `settings-tuning` |

[The guide for this goal](guides/model-distillation.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-efficiency

**Shrink a model by distilling it into an efficient student.** Design a smaller or faster student and train it to match the model you already have. The original model is the teacher. The student's architecture and its training against the teacher are both searched.

*When to choose it.* You have a model that scores well enough and costs too much to run. The aim is one cheaper model at about the same score. For a family across sizes use model-size-frontier; when the teacher is an ensemble or a different model, use model-distillation.

| | |
|---|---|
| File | [`evoloop/skills/model-efficiency/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-efficiency/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-efficiency/skill.yaml)) |
| Tags | efficiency, distillation, compression, student, teacher, size, speed, pareto |
| Sets | `report.columns`, `schedule.local_mix`, `space.preset`, `strategy.mechanism`, `strategy.second_direction`, `strategy.second_metric` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | produce the teacher's outputs (run the original model, or read stored predictions) and train each student against them; mark the student's architecture and the distillation loss as open blocks; report `parameters` in result.json, and `inference_speed.examples_per_s` to rank on speed (then set strategy.second_metric to examples_per_s and strategy.second_direction to maximize); measure speed on one GPU type, at a fixed batch and the precision the model will be used at, interleaved with a fixed reference network; time the reference in its own fastest precision; set `limits` for the largest size or lowest speed you accept, and put those figures in the first progress line so that a design outside them costs seconds |
| Goes well with | `model-distillation` |
| Not with | `settings-tuning`, `model-size-frontier` |

[The guide for this goal](guides/model-efficiency.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-ensemble-members

**Find models that fail differently, for an ensemble.** Find models that are each good and that make different errors from one another, so that averaging them gains more than averaging copies of the best one.

*When to choose it.* You will average several models (as a final predictor, or as the teacher for model-distillation) and want members that add to each other. Not for a single best model. Often unnecessary: averaging the top models of an ordinary search already gains most of what an ensemble gives. Use this search when such an average gains little because its members fail on the same examples.

| | |
|---|---|
| File | [`evoloop/skills/model-ensemble-members/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-ensemble-members/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-ensemble-members/skill.yaml)) |
| Tags | ensemble, diversity, behaviour, errors, averaging, teacher |
| Sets | `schedule.novelty`, `schedule.novelty_measure`, `schedule.phases`, `strategy.descriptors`, `strategy.mechanism` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 4, in the guide |
| Needs from the evaluator | report `signature` in result.json: a list of numbers saying where the model's errors fall (per class, per range of the target, or per held-out example); the groups are made from it; after the search, score the average of the best design of each group yourself; evoloop does not train or score ensembles; how many members, and how they are chosen (the best of each group, the top by score, all within the noise of the best), are the person's choices: show the average's gain at a few sizes before they choose; members retrained on more data than the search used should be retrained the same way, each with its own recipe; a member that fails or overflows in half precision is dropped or rerun at higher precision, not averaged in |
| Goes well with | `model-distillation` |
| Not with | `settings-tuning`, `model-efficiency` |

[The guide for this goal](guides/model-ensemble-members.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-finetuning

**Adapt a pretrained model to a task.** Start from a pretrained model and search over how to adapt it (what to freeze, what to add, the learning rates by layer, how long to train).

*When to choose it.* A pretrained model exists and the task has far less data than the model was trained on. Not for training from scratch.

| | |
|---|---|
| File | [`evoloop/skills/model-finetuning/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-finetuning/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-finetuning/skill.yaml)) |
| Tags | finetuning, pretrained, transfer, adapters, foundation model, freezing |
| Sets | `schedule.local_mix`, `schedule.novelty` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 4, in the guide |
| Needs from the evaluator | load the pretrained weights from a fixed path outside base/ (weights are not copied per design); mark as open the head, the choice of what is frozen, and the optimizer settings; leave the backbone's definition closed; add a reference row for the frozen backbone with a linear head |
| Goes well with | `model-training-recipe` |
| Not with | `settings-tuning` |

[The guide for this goal](guides/model-finetuning.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-finetuning-replay

**Specialise a trained model without losing what it knew.** Take a model trained on broad data and fine-tune it on a narrower part that matters most, with replay of the broad data so it keeps its general ability. Searches the recipe (what trains, the rates, what is replayed and how strongly), not the architecture.

*When to choose it.* You trained a model on all the data and want it better on a part of it that matters more (a subgroup of the inputs, a hard class, a new condition or task added to the model), without giving up what it does on the rest. The broad data is still available to replay. For adapting a foundation model to a small new task, use model-finetuning; for a fixed architecture trained from scratch, model-training-recipe.

| | |
|---|---|
| File | [`evoloop/skills/model-finetuning-replay/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-finetuning-replay/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-finetuning-replay/skill.yaml)) |
| Tags | finetuning, replay, forgetting, continual, two-stage, specialisation, distillation |
| Sets | `schedule.local_mix`, `schedule.novelty`, `space.preset`, `space.roles` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | load the starting weights from a fixed path outside base/, and keep a frozen copy for replay targets if the recipe may use one; give the training script the narrow set and access to the broad training data (or a fixed sample of it), plus a teacher's stored outputs if they exist; mark the replay set-up, the losses, what is frozen and the optimizer settings as open recipe blocks; leave the model's definition closed; report the narrow-task and broad-task validation scores separately under diagnostics, beside the combined score, and count the starting model as epoch 0 |
| Goes well with | `model-training-recipe`, `model-distillation` |
| Not with | `settings-tuning`, `model-finetuning` |

[The guide for this goal](guides/model-finetuning-replay.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-mechanism-ensemble

**Find many different mechanisms that fit as well as the reference.** Find mechanistic models (biophysical, kinetic, rule-based) that differ in mechanism and all fit the data as well as a published reference model. The result is the set of mechanisms the data allow, not one winner.

*When to choose it.* You have a reference mechanistic model and want to know which other mechanisms the same data allow, to narrow them later with a test or a new measurement. Not for making one model fit better (model-mechanistic), and not for members of a predictive ensemble to be averaged (model-ensemble-members).

| | |
|---|---|
| File | [`evoloop/skills/model-mechanism-ensemble/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-mechanism-ensemble/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-mechanism-ensemble/skill.yaml)) |
| Tags | mechanistic, biophysical, kinetic, ensemble, hypotheses, identifiability, model uncertainty, competing mechanisms |
| Sets | `schedule.local_mix`, `schedule.novelty`, `schedule.novelty_measure`, `schedule.phases`, `space.must_keep`, `space.preset`, `strategy.descriptors`, `strategy.mechanism` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 7, in the guide |
| Needs from the evaluator | the reference model is the unedited base code, so it is evaluated as the baseline; set the bar from it: on par means held-out loss no worse than the reference's plus a margin the person chose (campaign protocol observation-model, O3); report `gain_over_reference` and `on_par`; report `signature` in result.json: the design's predictions on a fixed panel of conditions, relative to the reference's, scaled by the measurement noise; include conditions that were never measured. Classes of equivalent designs are made from it; report every fitted parameter with a flag when it is at a bound, and `parameters` as the number of free parameters; where the units are true replicates, fit each separately and report each one's loss on the other's held-out data: membership of the final set is decided on losses the search did not optimise. Where units are different systems (subjects, cells), keep a membership-check split no agent sees; do not compute losses on the data held back for the narrowing test during the search; a frozen script computes them afterwards from the stored designs. If they are stored per design, keep them under diagnostics.hidden and out of evaluation.test_metrics; fix the fit protocol (starts, tolerances, bounds, seed) in the frozen evaluator, with at least two starts, and check that several starts of the reference reach one loss; make the evaluator resume per replicate or per sample; a fit that restarts from the beginning after each time limit can hold the search open; the membership rule, the classes and the test that narrows the set are decided after the search, by the person: see the campaign protocols mechanism-campaign, ensemble-membership and narrowing-test |
| Goes well with | any |
| Not with | `settings-tuning`, `model-mechanistic`, `model-ensemble-members` |

[The guide for this goal](guides/model-mechanism-ensemble.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-mechanistic

**Improve an interpretable or biophysical model.** Improve a model that is interpretable by design, where the parameters stand for something (motifs in filters, a graph of interactions, rates and affinities in a biophysical model). The structure that carries the meaning is kept.

*When to choose it.* The model is meant to be read, not only to predict: its parts stand for things. Not for making a black-box model explainable after the fact.

| | |
|---|---|
| File | [`evoloop/skills/model-mechanistic/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-mechanistic/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-mechanistic/skill.yaml)) |
| Tags | interpretable, mechanistic, biophysical, motifs, interactions, constraints |
| Sets | `schedule.local_mix`, `schedule.novelty`, `space.must_keep`, `space.preset` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 6, in the guide |
| Needs from the evaluator | optional, and worth doing: report a figure of how well the parts match what is known (the share of filters matching known motifs, recovered interactions, parameters within physical ranges) under diagnostics; it can then be a leaderboard column, a speciality metric, or the second figure of the pareto strategy; report `signature` (where the errors fall) so that designs with the same failure are told apart from ones that fail differently; mark as open only the blocks that define the interpretable parts and their combination; leave the data handling and the evaluation frozen |
| Goes well with | any |
| Not with | `settings-tuning`, `model-mechanism-ensemble`, `model-rule-formula` |

[The guide for this goal](guides/model-mechanistic.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-rule-formula

**Find a formula over measured inputs that carries to other systems.** Find a short rule or formula that predicts a measurement from other measured quantities (signal tracks, features, covariates), with a few fitted weights, and that still holds when applied unchanged to systems the search never saw.

*When to choose it.* What you want to keep at the end is a formula a person can write down, built on one system and expected to work on others (other cell types, tissues, sites, cohorts). Not for a network, and not for a mechanistic model with internal states (model-mechanistic, model-mechanism-ensemble).

| | |
|---|---|
| File | [`evoloop/skills/model-rule-formula/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-rule-formula/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-rule-formula/skill.yaml)) |
| Tags | formula, rules, symbolic, transfer, generalisation, interpretable, features, regression |
| Sets | `schedule.local_mix`, `schedule.novelty`, `space.must_keep`, `space.preset` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | provide the inputs on a common scale across systems (for instance, each input normalised to the fit system's distribution) and say so in the task; decide it before the search, because it can change transfer more than any formula does; report `parameters` as the number of terms, and enforce the task's limit on terms; report the scores on unseen systems under diagnostics.hidden; the search does not see them and nothing is chosen on them; carry reference rows: a plain regression on simple terms of the same inputs, the replicate ceiling, and any published formula; sample the fit data so that every range of the target counts, if the score is computed per range |
| Goes well with | `model-size-frontier` |
| Not with | `settings-tuning`, `model-mechanistic`, `model-mechanism-ensemble` |

[The guide for this goal](guides/model-rule-formula.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-size-frontier

**A family of models across sizes.** Find the best model at each size (or speed), from very small to large, so that the result is a whole trade-off curve to choose from and not one winner.

*When to choose it.* You need models for several budgets (a phone, a server, a screen of millions of inputs), or want to know what accuracy each size buys before choosing. For one cheaper model at a fixed score use model-efficiency; for students of a teacher or an ensemble across speeds, distillation-frontier.

| | |
|---|---|
| File | [`evoloop/skills/model-size-frontier/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-size-frontier/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-size-frontier/skill.yaml)) |
| Tags | pareto, frontier, trade-off, size, speed, family, scaling, coverage |
| Sets | `report.columns`, `schedule.novelty`, `schedule.phases`, `strategy.descriptors`, `strategy.mechanism` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 4, in the guide |
| Needs from the evaluator | report `parameters` in result.json for every design; the bands are made from it; to band by speed instead, report `inference_speed.examples_per_s` and set strategy.descriptors to the name of that metric under diagnostics; measure speed the same way for every design: one GPU type, a fixed batch, the precision the model will be used at, and interleaved with a fixed reference network so that a ratio to the reference cancels the machine's load; time the reference in its own fastest precision (a reference slowed by an unsuited precision makes every design look faster than it is); speeds measured during the search on mixed hardware are provisional: time the final designs together on one GPU type before drawing the curve; an alternative to one archive: one search per band, with the band's edges as limits and its own budget, so that slow bands are not starved by cheap ones; set `limits` for the smallest and largest size worth having, so that designs outside the range are not trained |
| Goes well with | `model-distillation` |
| Not with | `settings-tuning`, `model-efficiency` |

[The guide for this goal](guides/model-size-frontier.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### model-training-recipe

**Improve how a fixed model is trained.** The architecture is fixed; the training recipe is open (the loss, the optimizer, the learning-rate schedule, regularization, augmentation). Between tuning numbers and changing the model.

*When to choose it.* The architecture is settled (it is published, deployed, or the point of comparison) and the question is how well it can be trained. If only numbers change, settings-tuning is cheaper; if the model may change too, use model-performance with the recipe opened.

| | |
|---|---|
| File | [`evoloop/skills/model-training-recipe/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-training-recipe/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-training-recipe/skill.yaml)) |
| Tags | recipe, training, loss, optimizer, schedule, regularization, augmentation |
| Sets | `schedule.local_mix`, `space.preset`, `space.roles` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | mark the loss, optimizer, schedule and augmentation as blocks with those roles; the model blocks stay closed; report the training score beside the validation score under diagnostics, so that fitting and generalising can be told apart; report `best_epoch` and `epochs_run` in result.json |
| Goes well with | `model-performance`, `model-finetuning` |
| Not with | `settings-tuning` |

[The guide for this goal](guides/model-training-recipe.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### distillation-frontier

**Distil an ensemble into students across speeds.** Distil a teacher, usually an ensemble, into students spread from the teachers' own speed to many times faster, so that the result is a trade-off curve of accuracy against inference speed. One search per speed band; students are scored on the measured validation data.

*When to choose it.* You have an accurate but slow teacher (typically an ensemble of models retrained on all the data) and want to know what accuracy each inference budget buys: a student as accurate as the teachers, one as fast as a published model, and ones much faster. For one cheaper student at a fixed speed use model-distillation; for a family across sizes without a teacher, model-size-frontier.

| | |
|---|---|
| File | [`evoloop/skills/distillation-frontier/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/distillation-frontier/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/distillation-frontier/skill.yaml)) |
| Tags | distillation, ensemble, student, pareto, frontier, speed, trade-off, augmentation |
| Sets | `report.columns`, `space.preset`, `variation.approach_seeds`, `variation.approaches` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | store the ensemble's outputs (mean and variance across members) for every measured training input once, before the search; a student's job should not run the teachers unless live teacher-labelled augmentation is chosen; time every student's inference in its job: one GPU type, a fixed batch, the precision of use, interleaved with a fixed reference network (for example a published model's architecture), and report the ratio to the reference; time the reference in its own fastest precision; set each band's speed edges as limits, checked in the quick check, so a student outside the band costs seconds; how many bands, their edges, and the students per band are the person's choices; score on the measured validation targets; report agreement with the ensemble (fidelity) only under diagnostics; drop training rows whose stored teacher labels are not finite, and report the count; the data fraction the search uses, whether teacher-labelled augmentation is used in the search or only when retraining finalists (none, a stored pool labelled once, or live labelling by a few members per batch), and how finalists are chosen per band are the person's choices: state the measured cost of each option |
| Goes well with | `model-distillation`, `model-finetuning-replay` |
| Not with | `settings-tuning`, `model-efficiency` |

[The guide for this goal](guides/distillation-frontier.md) has the starting brief, the advice the agents are given and the diagnoses in full.

## Algorithm

### algorithm-runtime

**Make an algorithm faster at the same output.** Speed up a piece of code (or cut its memory) while its output stays correct. The score is a measured time; a design whose output is wrong is rejected, not scored.

*When to choose it.* The code is correct and too slow or too hungry. The search needs a benchmark that checks the output and times the run. Not for improving what the algorithm computes (see bioinformatics-algorithm for accuracy against a truth set).

| | |
|---|---|
| File | [`evoloop/skills/algorithm-runtime/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/algorithm-runtime/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/algorithm-runtime/skill.yaml)) |
| Tags | speed, runtime, performance, optimization, complexity, memory, benchmark |
| Sets | `evaluation.screen_keep`, `schedule.local_mix`, `schedule.novelty` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | compare every design's output with a stored reference output and write `valid: false` with `rejected: "output differs"` when it does not match (exactly, or within a stated tolerance); time the run several times on a quiet machine with a fixed number of threads, and report the median as the score with objective.direction minimize; set evaluation.noise from the spread of repeats; keep a second set of inputs the search never sees, and report its timing under diagnostics.hidden; report peak memory under diagnostics if it matters, and bound it with `limits` |
| Goes well with | `data-pipeline`, `bioinformatics-algorithm` |
| Not with | `settings-tuning` |

[The guide for this goal](guides/algorithm-runtime.md) has the starting brief, the advice the agents are given and the diagnoses in full.

## Bioinformatics

### bioinformatics-algorithm

**Improve a bioinformatics algorithm.** Improve a method that analyses biological data (an aligner, a caller, a peak finder, a quantifier, a scoring function) against a truth set, without breaking the conventions of the formats and coordinates it works in.

*When to choose it.* The method has a measurable right answer on some data (simulated, curated, or orthogonally validated) and the aim is to do better on it. If the method is right and only slow, use algorithm-runtime.

| | |
|---|---|
| File | [`evoloop/skills/bioinformatics-algorithm/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/bioinformatics-algorithm/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/bioinformatics-algorithm/skill.yaml)) |
| Tags | bioinformatics, genomics, sequence, alignment, variant calling, peak calling, benchmark, truth set |
| Sets | `schedule.local_mix`, `schedule.novelty` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | score against a truth set with a standard comparison for the task, and report precision, recall and their combination under diagnostics; the score should be one number that does not reward trading one for the other at a single threshold; use more than one dataset (another sample, depth or organism), and keep one the search never sees under diagnostics.hidden; check the output's format and coordinates before scoring, and write `valid: false` with the reason when they are wrong; report run time and peak memory under diagnostics, and bound them with `limits` if they matter |
| Goes well with | `algorithm-runtime` |
| Not with | `settings-tuning` |

[The guide for this goal](guides/bioinformatics-algorithm.md) has the starting brief, the advice the agents are given and the diagnoses in full.

## Pipeline

### data-pipeline

**Make a data processing pipeline faster or cheaper.** Speed up a multi-step data pipeline (reading, transforming, joining, writing) or cut its memory and cost, with its output unchanged.

*When to choose it.* A pipeline of several steps produces the right output too slowly or at too high a cost. For a single hot function use algorithm-runtime.

| | |
|---|---|
| File | [`evoloop/skills/data-pipeline/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/data-pipeline/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/data-pipeline/skill.yaml)) |
| Tags | pipeline, data processing, throughput, io, memory, etl, preprocessing, parallel |
| Sets | `evaluation.screen_keep`, `schedule.local_mix`, `schedule.novelty` |
| Guidance for | all, analyst, strategist, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | run the pipeline on fixed sample data and compare its output with a stored reference (a checksum of sorted records, or row counts with value checks); write `valid: false` with the reason when it differs; report the cost as the score with objective.direction minimize: wall time as a median of repeats, or a figure that combines time and memory if both matter; report time per step and peak memory under diagnostics, so that the agents can see where the cost is; use sample data large enough that input and output costs resemble the real run, and keep a second sample the search never sees under diagnostics.hidden |
| Goes well with | `algorithm-runtime` |
| Not with | `settings-tuning` |

[The guide for this goal](guides/data-pipeline.md) has the starting brief, the advice the agents are given and the diagnoses in full.

## Settings

### settings-tuning

**Tune a model's hyperparameters.** An agent tunes the hyperparameters of a fixed model, the architecture's (depth, widths, kernel sizes) and the training's (learning rate, weight decay, schedule), reading the results of earlier trials before choosing the next.

*When to choose it.* The code is right and its numbers are in question. Use it on its own, or after an architecture search, on the winner. To tune without any agent calls, use settings-tuning-bayesian (a built-in Bayesian optimizer).

| | |
|---|---|
| File | [`evoloop/skills/settings-tuning/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/settings-tuning/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/settings-tuning/skill.yaml)) |
| Tags | hyperparameters, tuning, architecture, learning rate, agent, bayesian, tpe |
| Sets | `audit.reviews`, `harness.conductor`, `harness.coordinator`, `harness.level`, `schedule.local_mix`, `schedule.novel_share`, `schedule.phases`, `space.preset`, `strategist.mode`, `strategy.mechanism`, `variation.proposals_per_slot`, `variation.settings_by`, `variation.step_adaptation` |
| Guidance for | all, analyst, writer |
| Diagnoses | 5, in the guide |
| Needs from the evaluator | every hyperparameter to tune must sit in a marked params block (one dict of numbers, true/false or text); report the parameter count, so that a change of width or depth shows its cost; for tuning with no agent calls, use the settings-tuning-bayesian skill |
| Goes well with | any |
| Not with | `settings-tuning-bayesian`, `model-performance`, `model-distillation`, `model-efficiency`, `model-size-frontier`, `model-mechanistic`, `model-mechanism-ensemble`, `model-rule-formula`, `model-training-recipe`, `model-ensemble-members`, `model-finetuning`, `algorithm-runtime`, `bioinformatics-algorithm`, `data-pipeline` |

[The guide for this goal](guides/settings-tuning.md) has the starting brief, the advice the agents are given and the diagnoses in full.

### settings-tuning-bayesian

**Tune hyperparameters with a Bayesian optimizer, no agents.** A built-in Bayesian optimizer (TPE) draws each set of hyperparameters from the results of earlier trials. No agent is called, so the search costs compute only.

*When to choose it.* You want hyperparameter tuning at no agent cost, or a baseline to compare an agent against. For tuning led by an agent that reads the trials, use settings-tuning.

| | |
|---|---|
| File | [`evoloop/skills/settings-tuning-bayesian/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/settings-tuning-bayesian/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/settings-tuning-bayesian/skill.yaml)) |
| Tags | hyperparameters, tuning, bayesian, tpe, learning rate, no agents |
| Sets | `audit.reviews`, `harness.conductor`, `harness.coordinator`, `harness.level`, `schedule.local_mix`, `schedule.novel_share`, `schedule.phases`, `space.preset`, `strategist.mode`, `strategy.mechanism`, `variation.proposals_per_slot`, `variation.settings_by`, `variation.step_adaptation` |
| Guidance for | all, analyst, writer |
| Diagnoses | 4, in the guide |
| Needs from the evaluator | every setting to tune must sit in a marked params block (one dict of numbers, true/false or text); give bounds for settings that must stay in a range with `space.ranges`, e.g. {"fit.lr": [0.00001, 0.1]}; without one a setting may move a hundredfold either way; to stop poor settings early, report progress and set `evaluation.ladder` |
| Goes well with | any |
| Not with | `settings-tuning`, `model-performance`, `model-distillation`, `model-efficiency`, `model-size-frontier`, `model-mechanistic`, `model-mechanism-ensemble`, `model-rule-formula`, `model-training-recipe`, `model-ensemble-members`, `model-finetuning`, `algorithm-runtime`, `bioinformatics-algorithm`, `data-pipeline` |

[The guide for this goal](guides/settings-tuning-bayesian.md) has the starting brief, the advice the agents are given and the diagnoses in full.

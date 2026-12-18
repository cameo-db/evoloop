# From a dataset to a final model: the full pipeline

## Purpose

This protocol takes a person from a dataset and a goal to a final model, a model under a hard limit, or a family
of models, through several evoloop searches and the work between them. It is a menu: the person keeps the stages
their goal needs and skips the rest. It owns the questions that span the campaign (the goal, the data, what may
be shared, the split, the metrics, the noise, the machines, the deployment target, the budget) and the final
evaluation; each stage's own questions are in its protocol or below.

## When to use it, and when not

Use it when the goal needs more than one search, or work after the search: retraining in full, an ensemble, a
distilled fast model, a fine-tuned specialist, a curve of models across speeds, or a benchmark against published
models.

When one search answers the goal (the best model, scored as searched), set up that search as `AGENTS.md`
describes and skip this protocol.

## The menu of stages

| Stage | What it does | Skip it when | Protocol or skill |
|---|---|---|---|
| (a) model search, on a cheaper proxy if needed | finds the best designs, within any hard limits | the person already has the models they want to start from | [downsample-model-search](downsample-model-search.md), with `model-performance` or another search skill |
| (b) retrain the top designs in full | turns the search's ranking into full models | the search trained designs in full | [downsample-model-search](downsample-model-search.md), D5 and D6 |
| (c) ensemble | combines the best models | one model is enough, or the ensemble gains less than the noise over the best | [ensemble-distill](ensemble-distill.md), stage 1 |
| (d) distil the ensemble, under a limit or across speeds | fast single models that keep the ensemble's accuracy | prediction speed and cost do not matter | [ensemble-distill](ensemble-distill.md), stages 2 to 6, with `model-distillation` or `distillation-frontier` |
| (e) fine-tune with replay | specialises a model on a narrower target without losing the broad one | there is no narrower target | `model-finetuning-replay`; questions F1 to F3 below |
| (f) final evaluation | the report, with a benchmark, reference rows and test scores revealed once | never: the report is always written; its parts are chosen in P13 | below |

```mermaid
flowchart LR
  Q[campaign questions] --> A["(a) model search"]
  Q --> C
  Q --> E
  Q --> F
  A --> B["(b) top-k in full"]
  A --> F
  B --> C["(c) ensemble"]
  C --> D["(d) distil"]
  B --> E["(e) fine-tune with replay"]
  D --> E
  B --> F["(f) final evaluation"]
  C --> F
  D --> F
  E --> F
```

The edges from the questions straight to (c), (e) and (f) are for a person who arrives with trained models. Any
path through the graph that ends at (f) is a valid campaign. Common ones:

| The person wants | Stages |
|---|---|
| the most accurate model, cost of prediction no object | (a), (b) if searched on a proxy, (c), (f) |
| the most accurate single model | (a), (b), (f) |
| the best model under a hard limit (speed, latency, memory, size) | (a) with the limit as `limits`, (b), (f); or, as the alternative, (a), (b), (c), (d) under the limit, (f) |
| a choice of models across speeds, to choose later | (a), (b), (c), (d) across speeds, (f) |
| a model good at one narrow target that keeps the rest | (a), (b), (e), (f), or after (d) |
| to improve on models they already have | (c) and (d), or (e), then (f) |
| several of these | the union of their stages |

## What to gather before asking

Read the person's code, data loader and notes; run `evoloop site`. Then measure, on the hardware the stage will use
(GPUs, CPUs or another accelerator; all costs below are compute-hours on it):

- the size of the training, validation and test sets; whether examples fall into groups, are ordered in time, or
  include rare classes; the output type and how many outputs per example;
- the baseline's full training cost, peak memory, and whether it fits the machines at hand (and remember that
  designs of an open search can cost several times more: downsample-model-search, D1);
- the baseline's validation score;
- prediction time per example of the baseline and of any published model.

## Campaign questions

Ask them first, one at a time, in this order. Then ask the questions of each stage the person keeps when that
stage starts. Record every answer in `campaign.yaml` with the prefix `campaign.`.

### P1. What should the campaign deliver, and through which stages?

Offer the rows of the path table as choices (several may be picked), plus "something else" in their words. Then
show the stages the choice implies, each with its skip condition, as the suggested stage list, and let them change
it.

- **Recommend** what their words describe. A speed, latency, memory or size threshold they name means one model under
  that limit: recommend the hard-limit row, and offer distillation under the limit as the alternative (it usually
  costs more and can reach more accuracy at the same speed). Recommend a curve across speeds only when they name no
  target and want to choose later.
- **Cost:** what each stage costs roughly, in multiples of the expected cost of one design (P12 refines this).
- **Record:** the goal in their words, and the stage list.

### P2. What is the data, and where does it come from?

Name, version or accession, input, output, preprocessing. These fill `data.name`, `data.accession`, `data.input`,
`data.output` and `data.preprocessing` in every search's brief.

- **Recommend** what you read from their loader and files; ask only for what you could not find.
- **Record:** as given.

### P3. What may the agents see?

evoloop's agents are language models run by a provider. They read `task.md`, the marked code, results and logs, and
may read examples if the evaluator prints them.

| Option | Means |
|---|---|
| code, scores and logs; no examples | the evaluator never prints examples or rows; `task.md` describes the data in summary |
| code, scores, logs and examples | allowed when the data's terms permit it |
| nothing beyond code and scores | logs are filtered before agents see them |

- **Recommend** the most restrictive option that still lets the agents work, unless the person confirms the data's
  terms (consent, privacy rules, agreements with the provider) allow more.
- **Record:** the choice, and the terms it rests on.

### P4. Do the licences of the data and of any published model allow what the campaign will do?

Some data and some model licences forbid training on a model's outputs (distillation), redistributing derived
models, or commercial use.

- Ask the person to confirm the licence of the data and of each published model the campaign uses as a member,
  a starting point or a teacher. If a licence forbids a planned stage, say so and re-open P1.
- **Record:** each licence and what it allows.

### P5. How is the data split into training, validation and test?

| Option | When it fits |
|---|---|
| the split of a published model or benchmark | the campaign will be compared with that model: the same split is the only fair comparison |
| a published train/test split, with validation carved from training (stratified, or by group) | the benchmark gives no validation set |
| forward in time | examples are ordered in time and the model will predict the future |
| by group (patients, sites, scaffolds, regions, users) | examples within a group are correlated and the model will meet new groups |
| random | examples are independent |
| cross-validation folds | below |

- **Recommend** the published split when there is a model to compare with. Otherwise choose the split that matches
  how the model will be used: if it will predict for new patients, split by patient; for the future, forward in
  time; when several groupings exist, ask which new things the model will meet and split by that. Random only when
  examples are independent.
- **Folds** multiply every stage's cost by the number of folds. Recommend them only when folds x the campaign's cost
  fits the budget, or when the score varies between splits by more than the noise.
- **Near-duplicates:** check for exact and near-duplicate examples across the split (hashes, or a similarity
  measure suited to the input), report how many, and ask whether to remove them.
- If a published model was trained on training and validation together, note it: its reference row is then not
  matched with models trained on training alone (P14).
- **Record:** the split, its code or files, their checksums, and the duplicate check. All stages use it unchanged.

### P6. What is optimized, what is tracked, and what is tested?

Ask in parts, one at a time:

1. **The score** every search optimizes on validation data, and whether higher or lower is better (record it as
   `objective.direction`). Use "better" and "worse" when reporting it, never "above" or "below". Recommend the score
   that matches how the model will be judged.
2. **If there are several outputs or tasks**: how they combine into one score (a mean over outputs, a weighted mean,
   the worst output), or which one leads with floors on the others. Recommend the form the person would use to
   compare two models by hand.
3. **The other validation metrics to track**: anything the person would not trade away.
4. **The test evaluations**: on the held-out split, and on any other datasets they name. Say that these are computed
   for every model, kept hidden (`diagnostics.hidden`) until the final evaluation, and that no choice uses them.

Say that a loss matched to the score (for example a per-output correlation term when the score is a per-output
correlation) is something a search can try; it is not chosen here.

- **Record:** the score and its direction, the combination, the three lists, with how each metric is computed.

### P7. Is there class imbalance, or do calibrated probabilities matter? (classification only)

| Part | Options |
|---|---|
| imbalance | score with a metric that weighs classes (balanced accuracy, macro-averaged scores, precision-recall area), or leave the score and track a per-class metric |
| calibration | track a calibration metric (expected calibration error, log loss) and calibrate delivered models on held-out data, or ignore calibration |

- **Recommend** a class-weighing score when rare classes matter to the person; calibration when downstream use
  reads the probabilities.
- **Record:** the choices.

### P8. How much does the score differ between two fits of the same model?

The noise floor of the full setting. Every "within the noise" rule uses the noise of its own setting: a search on a
fraction and a student search have their own (downsample-model-search, D4).

| Option | Cost |
|---|---|
| a value from evidence (earlier runs, the person's notes, two machines) | nothing |
| measure it: fit the baseline a few times on the machines the campaign will use | that many training runs |

- **Recommend** a value from evidence, stating it. Measuring is opt-in; give its cost. Also give the validation
  set's own sampling error (a bootstrap standard error of the baseline's score): if it is close to the noise or to
  the gaps the person cares about, offer a second held-out set for final choices.
- **Record:** the value, its source, and the bootstrap error.

### P9. What machines does the campaign run on?

- Which machines: GPU types and counts, CPU cores, or another accelerator; and how many jobs may run at once per
  stage.
- Time limits per job, and whether jobs can be interrupted (a cluster queue that preempts, cloud spot instances).
  Use `evoloop site`; ask only what it cannot report.
- **Recommend** short jobs that checkpoint and resume (they start sooner and survive interruptions), one job per
  design as evoloop does by default, and a cap on concurrent jobs that leaves room for the person's other work. Any
  setting that takes resources from other users is asked, never assumed.
- **Record:** machines, concurrency per stage, time limits, interruption policy.

### P10. Where will the delivered models run, and under what limits?

Ask whenever the goal names any limit, and before any speed or size is used to choose anything.

| Part | Options to offer |
|---|---|
| the limit | throughput (examples per second at a batch size), latency of one example, memory, model size on disk, energy per prediction |
| the target hardware | a GPU type, a CPU, a phone or other edge device, a browser |
| the runtime | the training framework as is, a compiled or exported form, a reduced precision |
| what counts | the model alone, or with preprocessing and data loading |

- **Recommend** what their deployment uses; if they do not know, the hardware at hand with the model alone, and say
  that it is a stand-in.
- **Transfer check:** speeds are measured during searches on the search's machines, which are often not the target.
  Time a few designs of different kinds on both; if their speed ratios to the reference agree, search limits can be
  set on search hardware with a safety margin the size of the disagreement; if not, every finalist must be timed on
  the target before it is chosen.
- **Record:** limit, hardware, runtime, what counts, the transfer check's result and the margin.

### P11. Published models and pretrained components

Two parts, one at a time.

1. **Retrain the published model on this split, or use its released weights?** Retraining costs one or more full
   training runs and gives a matched reference; released weights may have been trained on this test set.
   Recommend retraining when the budget allows and the code is available.
2. **Leakage through anything pretrained.** List every pretrained component the campaign may use: designs or
   weights imported to start a search, starting points of a fine-tune, pretrained backbones or embeddings, members
   from earlier work. For each, ask (or find out) what it was trained on, and check it against the test split. A
   component trained on test examples is excluded or its rows are marked.

Starting searches from earlier designs is asked in each search's brief (`docs/warm-start.md`); designs from the
literature can be given to the writers as ideas there too.

- **Record:** the choice for the published model; each component and its training data, and the leakage check.

### P12. What is the budget, and how is it split between stages?

Asked last, because every earlier answer changes it. Two parts, one at a time: the total (compute-hours or a date,
and agent dollars), then the split.

- **Recommend the split from estimates.** For each kept stage, estimate its cost: a search is N designs x the
  expected cost of a design at its proxy, with N the smaller of the compute-derived and the dollar-derived number
  (say which binds; downsample-model-search D1 and D2 refine it); retraining is k x the full cost of those designs;
  storing labels and labelling a pool are members x examples x prediction time; a student search is students x a
  student's cost; out-of-fold labels and published-model retraining as estimated in their questions; the final
  benchmark is small. Show the table and propose a split that leaves a reserve for reruns.
- The per-stage numbers become the suggestions for each stage's own questions.
- **Record:** the total, the split, and the estimates behind it.

## Stage notes

The stage protocols hold the details; these are the points that join them.

- **(a) and (b).** Follow [downsample-model-search](downsample-model-search.md) (instance `teachers` if an ensemble
  follows). If (c) or (d) follow, choose k with the ensemble in mind: k is at least the largest ensemble the person
  might choose. With a hard limit, set it as `limits` in the search and time finalists on the target (P10).
- **(c) and (d).** Follow [ensemble-distill](ensemble-distill.md). The noise floor decides the ensemble's size and the
  finalists' cut.
- **(e).** A fine-tune search with `model-finetuning-replay` needs a starting model, a narrow target, the broad data
  to replay, and a score that combines narrow and broad. Ask, one at a time:
  - **F1. What is the narrow target?** No recommendation without their words.
  - **F2. Which models are fine-tuned?** Recommend one first, searched, then its recipe applied to the others without
    new searches if it transfers.
  - **F3. How are the narrow and broad scores combined?** Options: a weighted sum (ask the weight); the narrow score
    with a floor on the broad one (ask the floor); the narrow score optimized with the broad one as a limit.
    Recommend the floor when the person can name a broad loss they would accept.
  - **Worked example:** in a genomic campaign that added a new output to a trained model, a two-phase fine-tune (body
    frozen first, then unfrozen at a low rate with replay of the original data) kept the original outputs nearly
    intact while adding the new one.

## (f) The final evaluation

Not skipped: the report is always written. Three questions, then the work.

### P13. What does the final table hold?

Offer the rows that apply to the kept stages, each with the question it answers:

| Row | Answers |
|---|---|
| a published model (as decided in P11) | where the campaign stands against the field |
| the baseline | what the search gained |
| the best single model in full | the strongest non-ensemble model |
| the ensemble | the accuracy ceiling the students aim at |
| the best single model at the students' data size | what distillation adds over a model trained on the same data |
| the student architecture trained from scratch | what the ensemble's labels add |
| the starting model of a fine-tune | what the fine-tune added and cost |

And the models: the retrained top designs, the ensemble, the finalists, the fine-tuned models. Columns: validation
score and metrics, test evaluations, model size, speed on the target hardware under the P10 limit and its ratio to
the reference, the hardware, best checkpoint and training length, compute-hours spent.

- **Recommend** every row that applies. Speed is measured in one benchmark job on the target hardware, all models
  interleaved with the reference, each at its precision and runtime of use.
- **Record:** the rows and columns.

### P14. Refit the delivered models on training and validation together?

| Option | Means |
|---|---|
| no | delivered models are the ones scored; validation chose their checkpoints |
| yes, with the training length each was chosen at | more data for the delivered model; no validation set left to choose a checkpoint, so the length is fixed from the earlier run |

- **Recommend** no when the reference rows were trained on training alone (the comparison stays matched); yes for a
  model to be used, when data is scarce, reported beside the scored version. Note any reference that was trained on
  training and validation (P5).
- **Cost:** one full training per delivered model.
- **Record:** the choice and the models.

### P15. When are test scores revealed?

- **Recommend** once, after every choice in the campaign is made and the table's rows are fixed. If the person wants
  to look earlier, record that they did and when, so the report can say which choices came after.
- **Record:** the date test scores were read.

### The work

1. Time every model in one benchmark job on the target hardware.
2. Collect every test evaluation from `diagnostics.hidden` and the reference rows.
3. Build the table (P13), sorted by validation score within each group of rows, with the test columns.
4. Write the report: the goal and the decisions (from `campaign.yaml`), each stage's outcome and checks, the table,
   what each reference row shows, and what was not done.
5. Write each search's study file (`evoloop study DIR --name N`) for deposit if the person wants it
   (`docs/study.md`).

## Failure modes and checks across the campaign

| Failure | Check |
|---|---|
| a stage chosen on test scores | every choice in `campaign.yaml` names the validation metric it used |
| stages that disagree about the data | every stage logs the split's and the subset's checksums; they match `campaign.yaml` |
| leakage through a pretrained component or a near-duplicate | P5's duplicate check and P11's leakage check are recorded before the first search |
| a budget overrun discovered late | after each stage, compare its spend with its share (P12) and tell the person; re-open the split if a stage ran over |
| jobs that restart from zero after a time limit or interruption | each evaluator is checked with `evoloop check` before its search; retraining and labelling jobs checkpoint too |
| speeds compared across machines, precisions or runtimes | only the final benchmark's speeds, on the target hardware, are reported |
| a decision filled in by the agent | each decision has an answer and a name; none is written without the person |

## Worked examples

Earlier campaigns, described without their numbers, and two hypothetical ones to show the questions on other data.

- **A genomic regression campaign (many outputs per input).** (a) on a fraction of the training data, (b) the best
  retrained in full (the fraction ranked them much as full training did), (c) an ensemble of the retrains, (d)
  across speed bands with a stored augmentation pool for the finalists, (e) fine-tuning with replay, (f) one speed
  benchmark. Students were better than every single member; the fastest matched a published model's main metric at
  many times its speed, but not a second metric, which only the second column of the table showed.
- **A second genomic regression campaign, in several cell types.** A teacher search, an ensemble and distilled
  students; one student architecture was the best in every cell type and clearly better than the published model.
- **Hypothetical: image classification, 100 classes, a limit of 5,000 images per second on one consumer GPU.**
  P1: the named limit makes the hard-limit row the recommendation, with distillation offered as the alternative.
  P5: the benchmark's train/test split with validation carved from training, stratified by class. P6: top-1
  accuracy, higher is better, with top-5 tracked. P10: throughput at the person's batch size, on their GPU, with the
  data loading excluded unless they say otherwise; the transfer check matters if the search runs on other GPUs.
  P12: designs under the limit are cheap, so agent dollars may bind N before compute does.
- **Hypothetical: tabular regression, 2 million rows, CPUs only, gradient-boosted trees and small neural networks.**
  P3: rows may describe people, so the recommended option shows the agents no rows. P5: if the model will predict
  next quarter, forward in time; if for new customers, by customer. P6: an error metric, lower is better, said as
  "better" and "worse". P8: tree models' scores vary little between fits, neural networks more; record a noise per
  model kind if they differ. P9: CPU cores and jobs at once, not GPUs. P10: batch-one latency on a server CPU, with
  feature preprocessing counted, if the model serves single requests.

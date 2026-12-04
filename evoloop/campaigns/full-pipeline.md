# From a dataset to a final model: the full pipeline

## Purpose

This recipe takes a person from a dataset and a goal to a final model, or a family of models, through several
evoloop searches and the work between them. It is a menu: the person keeps the stages their goal needs and
skips the rest. It owns the questions that span the campaign (the goal, the data, the split, the metrics, the
budget, the references, the final benchmark); each stage's own questions are in its recipe or below.

## When to use it, and when not

Use it when the goal needs more than one search, or work after the search: an ensemble, a distilled fast model,
a fine-tuned specialist, a curve of models across speeds, or a benchmark against published models.

When one search answers the goal (the best model at the data's full size, scored as searched), set up that search
as `AGENTS.md` describes and skip this recipe.

## The menu of stages

| Stage | What it does | Skip it when | Recipe or skill |
|---|---|---|---|
| (a) model search, on a fraction if needed | finds the best designs | the person already has the models they want to start from | [downsample-model-search](downsample-model-search.md), with `model-performance` or another search skill |
| (b) retrain the top designs on all the data | turns the search's ranking into full-data models | the search ran on all the data | [downsample-model-search](downsample-model-search.md), D5 and D6 |
| (c) ensemble | averages the best models | one model is enough, or the average gains less than the noise over the best | [ensemble-distill](ensemble-distill.md), stage 1 |
| (d) distil the ensemble, at one speed or across speeds | fast single models that keep the ensemble's accuracy | speed does not matter | [ensemble-distill](ensemble-distill.md), stages 2 to 6, with `model-distillation` or `distillation-frontier` |
| (e) fine-tune with replay | specialises a model on a narrower target without losing the broad one | there is no narrower target | `model-finetuning-replay`; [ensemble-distill](ensemble-distill.md), E13 |
| (f) final evaluation | one speed benchmark, a leaderboard with reference rows, test scores revealed once, a report | never skipped | below |

```mermaid
flowchart LR
  Q[campaign questions] --> A["(a) model search"]
  A --> B["(b) top-k at full data"]
  B --> C["(c) ensemble"]
  C --> D["(d) distil"]
  B --> E["(e) fine-tune with replay"]
  D --> E
  B --> F["(f) final evaluation"]
  C --> F
  D --> F
  E --> F
```

Any path through the graph that ends at (f) is a valid campaign. Common ones:

| The person wants | Stages |
|---|---|
| the most accurate model, cost no object | (a), (b) if searched on a fraction, (c), (f) |
| the most accurate single model | (a), (b), (f) |
| a fast model as accurate as possible | (a), (b), (c), (d) one speed, (f) |
| a choice of models across speeds | (a), (b), (c), (d) across speeds, (f) |
| a model good at one narrow target that keeps the rest | (a), (b), (e), (f), or after (d) |
| to improve on models they already have | (c) and (d), or (e), then (f) |

## What to gather before asking

Read the person's code, data loader and any notes; run `evoloop site`. Then measure:

- the size of the training, validation and test sets, and whether examples fall into groups or rare classes;
- C_full, the GPU-hours of one baseline training run on all the training data (see
  [downsample-model-search](downsample-model-search.md)); its peak memory, and whether it fits the GPUs at hand;
- the baseline's validation score, and if it can be had, the spread of that score between two seeds or two
  GPU types (the noise floor; measuring it is the person's choice, P6);
- inference time per example of the baseline and of any published model.

## Campaign questions

Ask them first, one at a time, in this order. Then ask the questions of each stage the person keeps, when that
stage starts. Record every answer in `campaign.yaml`.

### P1. What should the campaign deliver?

Offer the rows of the table above as choices, plus "something else" in their words.

- **Recommend** what their words describe; if they name both accuracy and speed, recommend the curve (they can
  choose a point later).
- **Cost:** say which stages it implies and what each costs roughly, in multiples of C_full (P7 refines this).
- **Record:** the goal in their words, and the stages it implies.

### P2. Which stages?

Show the stages P1 implies, with the skip condition of each, and ask them to confirm or change the list. Ask it
as one question, with the implied list as the suggested answer.

- **Record:** the stage list.

### P3. What is the data, and where does it come from?

Name, version or accession, input, output, preprocessing. These fill `data.name`, `data.accession`,
`data.input`, `data.output` and `data.preprocessing` in every search's brief.

- **Recommend** what you read from their loader and files; ask only for what you could not find.
- **Record:** as given.

### P4. How is the data split into training, validation and test?

| Option | When it fits |
|---|---|
| the split of a published model or benchmark | the campaign will be compared with that model: the same split is the only fair comparison |
| a split by group (patients, chromosomes, scaffolds, sites, time) | examples within a group are correlated; a random split would leak |
| a random split | examples are independent |
| cross-validation folds | the data is small and the variance between splits matters; every stage then runs per fold, multiplying its cost |

- **Recommend** the published split if there is a published model to compare with, else by group if groups
  exist, else random. Recommend one split over folds unless the data is small enough that folds are cheap, and say
  what folds multiply.
- **Record:** the split, its code or files, and their checksums. All stages use it unchanged.

### P5. What is optimized, what is tracked, and what is tested?

Three lists, as `AGENTS.md` describes for a brief: the score every search optimizes on validation data, the other
validation metrics to track, and the test evaluations (on the held-out split, and on any other datasets the
person names).

- **Recommend** the score that matches how the model will be judged (for instance, if outputs are compared per
  group, a per-group correlation rather than one pooled over groups); a second validation metric for anything the
  person would not trade away; and every test evaluation they would put in a paper or a decision.
- Mention that a loss matched to the score (a per-group correlation term when the score is a per-group correlation)
  is something a search can try; it is not chosen here.
- Say that test evaluations are computed for every model and kept hidden (`diagnostics.hidden`) until stage (f),
  and that no choice in the campaign uses them.
- **Record:** the three lists, with how each metric is computed.

### P6. How much does the score differ between two fits of the same model?

The noise floor. Every "within the noise" rule of the campaign (k, ensemble size, finalists) uses it.

| Option | Cost |
|---|---|
| a value from evidence (earlier runs, the person's notes, two GPU types) | nothing |
| measure it: fit the baseline a few times (on the GPU types the campaign will use) | that many training runs |

- **Recommend** a value from evidence if you have it, stating the evidence. Measuring is opt-in; give its cost.
- **Record:** the value and where it came from.

### P7. What is the budget, and how is it split between stages?

Ask in two parts, one at a time: the total (GPU-hours or a date, and agent dollars), then the split.

- **Recommend the split from estimates.** For each kept stage, estimate its cost from the measurements: a search
  is about evaluations x C(f); retraining is k x C_full; caching and pool labelling are members x examples x
  inference time; a student search is students x C_student; the final benchmark is small. Show the table and
  propose a split that leaves a reserve for reruns of failed jobs. Agent dollars come from `evoloop plan`'s
  estimate for each search.
- Then the per-stage numbers become the suggestions for each stage's questions (the number of designs per search,
  the fraction, k).
- **Record:** the total, the split, and the estimates behind it.

### P8. What compute is available, and how is it used?

The GPU types and how many at once, the job time limit, whether jobs can be preempted. Use `evoloop site`; ask
only what it cannot report.

- **Recommend** short jobs that checkpoint and resume (they start sooner and survive preemption), one job per
  design as evoloop does by default, and a cap on concurrent jobs that leaves room for the person's other work.
  Any setting that takes resources from other users (preempting their jobs, a privileged queue) is asked, never
  assumed.
- **Record:** GPU types, concurrency per stage, time limit.

### P9. Which reference rows should the final leaderboard carry?

| Row | What it shows | Ask about |
|---|---|---|
| a published model | where the campaign stands against the field | use its released weights, or retrain it on this split? Released weights may have been trained on this test set |
| the baseline | what the search improved on | |
| the best single model at full data | the strongest non-ensemble model | |
| the ensemble | the accuracy ceiling the students aim at | if (c) is kept |
| the best single model at the students' data size | what distillation adds over a model trained on the same data | if (d) ran on a fraction |
| the student architecture trained from scratch | what the ensemble's targets add | if (d) is kept |
| the starting model of a fine-tune | what the fine-tune added and cost | if (e) is kept |

- **Recommend** every row that applies to the kept stages: each one answers a question a reader will ask.
  Retraining a published model on the campaign's split costs one or more C_full; say so.
- **Record:** the rows, and for the published model, weights or retrain.

### P10. Should any search start from earlier designs?

An earlier run of theirs, or a study from CAMEO on the same or another dataset (`docs/warm-start.md`).

- **Recommend** importing when they have relevant earlier designs; say that imported designs are retrained here
  and scored afresh.
- **Record:** the source and how many designs.

## Stage notes

The stage recipes hold the details; these are the points that join them.

- **(a) and (b).** Follow [downsample-model-search](downsample-model-search.md). If (c) or (d) follow, choose k
  with the ensemble in mind: the members come from the retrained designs, so k is at least the largest ensemble the
  person might choose. Save the subset index: a student search on a fraction reuses it.
- **(c) and (d).** Follow [ensemble-distill](ensemble-distill.md). The noise floor (P6) decides the ensemble's
  size and the finalists' cut.
- **(e).** A fine-tune search with `model-finetuning-replay` needs a starting model, a narrow target, the broad
  data to replay, and a score that combines narrow and broad. Ask:
  - **F1.** What is the narrow target? (no recommendation without their words)
  - **F2.** Which models are fine-tuned? Recommend one first, searched, then its recipe applied to the others.
  - **F3.** How are narrow and broad combined in the score? Options: a weighted sum (ask the weight), the narrow
    score with a floor on the broad score (ask the floor), or both reported and the narrow one optimized with
    a limit. Recommend the floor form when the person can name a broad loss they would accept.
  - **Worked example:** in a brain chromatin model, a two-phase fine-tune (body frozen first, then unfrozen at a
    low rate with replay) kept accessibility within -0.016 while adding an expression output.

## (f) The final evaluation

Not skipped. Three questions, then the work.

### P11. On what hardware and with what settings is speed measured?

One GPU type, one batch size, the precision each model will be used at, all models timed in one job, interleaved
with the speed reference, which is timed in its own fastest suitable precision.

- **Recommend** the GPU type the models will be used on, else the most common one at hand; batch size the one of
  use, else the largest that fits every model.
- **Record:** GPU type, batch, precision per model, the reference.

### P12. Which models appear in the final table?

- **Recommend** the reference rows of P9, the retrained top designs, the ensemble, the finalists of every band,
  and the fine-tuned models, each with its validation score, test evaluations, parameters, measured speed and
  ratio to the reference, GPU type, best epoch and epochs run, and GPU-hours spent.
- **Record:** the list and the columns.

### P13. When are test scores revealed?

- **Recommend** once, after every choice in the campaign is made and the final table's rows are fixed. Before that,
  agents and the person choose on validation scores only. If the person wants to look earlier, record that they
  did and when, so the report can say which choices were made after seeing test scores.
- **Record:** the date test scores were read.

### The work

1. Time every model in one benchmark job (P11).
2. Compute or collect every test evaluation from `diagnostics.hidden` and the reference rows.
3. Build the table (P12), sorted by validation score within each group of rows, with the test columns.
4. Write the report: the goal and the decisions (from `campaign.yaml`), each stage's outcome and checks, the table,
   what each reference row shows (what the search gained over the baseline, the ensemble over its best member,
   distillation over the same data size and over from-scratch, the fine-tune's narrow gain and broad cost), and
   what was not done.
5. Write each search's study file (`evoloop study DIR --name N`) for deposit if the person wants it
   (`docs/study.md`).

## Failure modes and checks across the campaign

| Failure | Check |
|---|---|
| a stage chosen on test scores | every choice in `campaign.yaml` names the validation metric it used |
| stages that disagree about the data | every stage logs the split's and the subset's checksums; they match `campaign.yaml` |
| a budget overrun discovered late | after each stage, compare its spend with its share (P7) and tell the person; re-open the split if a stage ran over |
| jobs that restart from zero after a time limit or preemption | each evaluator is checked with `evoloop check` before its search; retraining and labelling jobs checkpoint too |
| speeds compared across GPU types or precisions | only the final benchmark's speeds are reported |
| a decision filled in by the agent | each decision in `campaign.yaml` has an answer and a name; none is written without the person |

## Worked examples

These are campaigns on genomic sequence-to-function data; they illustrate the rules, not their numbers.

- **Chromatin accessibility, 19 cell types (mouse cortex).** (a) on 40% of the training data, (b) the best designs
  retrained on all of it (rank correlation 0.95 to 0.99 between fraction and full data), (c) an 18-member ensemble,
  (d) across speed bands with a stored augmentation pool for the finalists, (e) fine-tuning with replay, (f) one
  speed benchmark. Students beat every single member; the fastest matched a published model's correlation at 11 to
  14 times its speed but not its in-vivo precision, which only the second metric in the table showed.
- **Promoter MPRA, six cell lines.** A teacher search, an ensemble and distilled students; one distilled
  architecture was the best student in all six cell lines, about 0.05 in correlation above the published model.
- **Brain chromatin with an added expression output.** (e) only, starting from a trained model: a two-phase fine-tune
  with replay kept accessibility within -0.016 while adding expression.

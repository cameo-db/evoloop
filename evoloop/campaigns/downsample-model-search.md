# Search on a fraction of the data, then retrain the best on all of it

## Purpose

An evoloop search trains many designs. When one training run on all the data is expensive, the search can train
every design on a fixed fraction of the training data instead, and only the best designs, chosen after the
search has ended, are trained again on all of it. The search ranks; the full-data retraining measures. This
recipe covers drawing the fraction, running the search on it, choosing which designs to retrain, retraining each
with its own code and recipe, and checking afterwards that the fraction ranked designs the way the full data
does.

It works with any search: a score search (`model-performance`), a search for ensemble members
(`model-ensemble-members`), a student search (`model-distillation`, `distillation-frontier`), a size family
(`model-size-frontier`). The [ensemble-distill](ensemble-distill.md) recipe uses it twice, once for teachers and
once for students.

## When to use it, and when not

| Use it when | Skip it when |
|---|---|
| the number of designs the person wants, times the cost of one full-data run, is well beyond the stage's compute budget | one full-data run is cheap enough that the whole search fits the budget at full data: then search on all of it and skip this recipe |
| the person accepts that the final scores come from a second round of training | the training set is so small that a fraction would leave too few examples to tell designs apart (the pilot below shows this) |
| designs can be retrained outside the search with the same code | the deliverable is the search's own leaderboard, scored as searched (then set `data.fraction` and nothing more) |

## Stages

```mermaid
flowchart LR
  A[measure one full-data run] --> B{fraction needed?}
  B -- no --> S1[search on all data]
  B -- yes --> C[draw the subset once, fixed seed]
  C --> D[pilot: baseline at the fraction and at full data]
  D --> E[evoloop search with data.fraction]
  E --> F[search ends]
  F --> G[choose top-k]
  G --> H[retrain each on all data, own code and recipe]
  H --> I[rank check: fraction vs full data]
  I --> J[hand the retrained models to the next stage]
```

The pilot (D) and the rank check (I) are optional and are questions below.

## What to measure before asking

- **C_full**: GPU-hours of one training run of the baseline on all the training data, on the GPU type the search
  will use, with its normal stopping rule. Take it from an earlier run, or time a few epochs and extrapolate.
- **C(f)**: the same at a candidate fraction. Training time scales roughly with examples seen, but not exactly:
  with early stopping on validation, a run on less data often needs more epochs before it stops, and fixed costs
  (loading data, evaluating on the full validation set every epoch) do not shrink. Time it if you can.
- **N**: the number of designs the person wants the search to try (their answer to the budget question of the
  search's brief, or of the [full-pipeline](full-pipeline.md) recipe).
- **The training set**: how many examples, and whether they fall into groups (patients, chromosomes, molecular
  scaffolds, sessions, sites) or into rare classes or target ranges.

## Questions

Ask them in this order, one at a time, and skip those that do not apply. Record each in `campaign.yaml`.

### D1. Should the search run on a fraction of the training data?

| Option | Means |
|---|---|
| a fraction | each design trains on a fixed subset; the best are retrained on all the data afterwards |
| all of it | no subset, no retraining stage |

- **Recommend from the cost rule.** Compare N x C_full with the compute the person gave this stage. If it fits,
  recommend all the data: the retraining stage, the rank check and the risk of a misranking all go away. If it
  does not, recommend a fraction.
- **Cost of a fraction:** about N x C(f) for the search, plus k x C_full for the retraining (D5), plus the
  person's time for a second round.
- **Record:** the answer, N, C_full and the budget you compared them with.

### D2. What fraction?

Offer two or three values around the recommendation, and all of the data as the last option.

- **Recommend from the budget, bounded by the data.** Take the largest fraction f for which
  N x C(f) + k x C_full fits the stage's compute, then check two lower bounds:
  - each class, group or target range the score depends on keeps enough examples for the baseline to be
    clearly above chance at f (look at the counts, or at the pilot in D4);
  - the gap between designs must stay larger than the noise: if the baseline's score at f is close to the noise
    floor of what designs can reach, the fraction is too small.
  If the two bounds and the budget disagree, say so: the person chooses between fewer designs at a larger
  fraction and more designs at a smaller one.
- **Worked example:** three genomic regression campaigns (chromatin accessibility, promoter activity,
  transcription initiation) searched on 40 to 50% of the training data; in the one where it was measured, the
  fraction ranked designs much as the full data did. That is a result for data of that size and kind, not a
  default.
- **Cost:** stated as GPU-hours for the search and for the retraining at each offered fraction.
- **Record:** the fraction, and the C(f) it was based on (measured or estimated).

### D3. How is the subset drawn?

| Option | When it fits |
|---|---|
| random over examples | examples are independent and no class or range is rare |
| stratified by class, target range or output group | a rare class or range would shrink to nothing under random sampling, or the score is computed per group |
| by group (whole groups kept or dropped) | examples within a group are near-duplicates or correlated (one patient, one genomic region, one scaffold), and especially when the validation and test split is itself by group |

- **Recommend** from the data: by group when the split is by group or examples cluster; stratified when a rare
  class or range carries the score; random otherwise.
- **Also ask, or state if obvious:** the seed (any fixed number; record it), and whether the validation and test
  sets stay whole. Recommend keeping them whole, so that scores at the fraction and at full data are measured on
  the same examples; offer a fixed validation subsample only if evaluating on the full validation set dominates
  a run's cost.
- **Cost:** none beyond writing the index file.
- **Record:** method, seed, the index file's path and a checksum, and the class or group counts it kept.

Draw the subset once and save the indices. Every later stage that uses a fraction of the same data (a student
search after a teacher search, a matched-data reference model) uses the same index file, so that their scores are
on the same examples. The evaluator reads `EVO_DATA_FRACTION` and loads the saved indices for that fraction;
it must not draw a new subset per run or per seed.

### D4. Run a pilot before the search?

| Option | Means |
|---|---|
| baseline at the fraction and at full data | two runs; shows the cost C(f) and how far the score drops |
| baseline and two or three different designs, at both | also shows whether the fraction keeps their order |
| no pilot | rely on the estimate and on the rank check afterwards |

- **Recommend** a pilot when C(f) is only estimated, or when the fraction is near the lower bounds of D2. Recommend
  the larger pilot when the person has designs of different kinds at hand (an earlier search, published models)
  and the budget allows, because the order of a few different designs is a better early check than one score.
- **Cost:** 2 runs, or 2 per design, of which the full-data ones dominate.
- **Record:** the pilot's scores and times; re-open D2 if they change the recommendation.

### D5. How many of the best designs are retrained on all the data (k)?

Ask after the search has ended, with its leaderboard in front of the person. Never take a top-k list while the
search is still running: designs finished late can lead, and a list taken early misses them.

- **Recommend** from three things, and show each:
  - the noise: every design whose fraction score is within the noise floor (`evaluation.noise`) of the k-th is
    as good a candidate as the k-th, so a cut inside a cluster of near-equal scores is arbitrary; suggest a k that
    ends at a gap in the scores;
  - the next stage: an ensemble needs as many members as the person will choose for it ([ensemble-distill](ensemble-distill.md),
    E1), and a student search's finalists are chosen per band;
  - the budget: k x C_full.
- **Optional extra (a question of its own):** retrain a few designs from lower in the ranking as well, so the rank
  check covers the whole range. Correlation measured only among the top k is weakened by their narrow spread
  of scores and can look poor even when the fraction ranked well. Cost: that many more full-data runs.
- **Record:** k, the list of design ids, the leaderboard snapshot it came from (copy it), and any extras.

### D6. How is each design retrained on all the data?

Questions that only matter if the evaluator's length is in epochs:

| Option | Means |
|---|---|
| same number of epochs (more steps) | each epoch sees all the data; a fixed schedule stretches with it |
| same number of steps | the schedule ends after as many updates as in the search |
| same stopping rule (early stopping on validation, best checkpoint kept) | each run trains until it stops improving |

- **Recommend** the rule the search used, if it was early stopping on validation: it adapts to more data by
  itself. If the search used a fixed schedule whose length was itself searched, recommend keeping epochs and say
  that the searched length was tuned at the fraction. If the person cares about training to convergence, say
  which option does it.
- **Also ask:** the seed for each retrained design (the search's seed, or a new one), and whether to fit any of
  them more than once (opt-in, with its cost: each extra fit is another C_full).
- **Record:** the rule, the seeds, and the time limit and resume set-up of the jobs.

## The glue work

1. **Write the subset** (D3) and point the evaluator at it. Add the fraction and the seed to `task.md` and to
   `data.fraction` and `data.preprocessing` in the brief.
2. **Run the search** as `AGENTS.md` describes, with `data.fraction` set. Its test evaluations
   (`diagnostics.hidden`) are computed but not used to choose anything.
3. **After the search ends**, copy its leaderboard (`evoloop leaderboard DIR --name N --top ...`) into the
   campaign folder, and choose k with the person (D5).
4. **Retrain each chosen design with its own code and recipe.** Each design's working copy is under
   `runs/NAME/work/RUN/` (`base/` with its blocks spliced in, and the adapter); its blocks are also in
   `runs/NAME/candidates/ID/blocks.json`. Run its adapter with `EVO_DATA_FRACTION=1.0`, a fresh
   `EVO_CHECKPOINT_DIR` and `EVO_OUT_DIR` per design, and the seed chosen in D6. Do not swap in the leader's
   recipe for every design: a design's recipe is part of what was ranked. Each job resumes from its checkpoint
   after a time limit or a preemption, as the search's jobs did.
   An alternative is a second evoloop run with `data.fraction: 1.0` that imports the chosen designs
   (`evoloop import DIR --name N2 --from-run DIR/runs/N --designs ...`) and has a budget equal to their number,
   which gives a leaderboard and a study file; check with `evoloop plan` and a dry run that it trains only the
   imports before paying for agents.
5. **Collect the results** in one table: design id, fraction score, full-data score, test evaluations (still
   unread by anyone choosing), parameters, measured speed, best epoch, GPU-hours.
6. **Rank check** (below), then hand the retrained weights and the table to the next stage, and record their
   paths under `artifacts` in `campaign.yaml`.

## Checks

| Check | How | If it fails |
|---|---|---|
| the subset is fixed | the evaluator logs a checksum of the indices it loaded; every run shows the same one | stop the search and fix the loader before more runs are spent |
| the subset keeps what the score needs | class, group or range counts at the fraction against the full set | re-open D3 |
| retraining reproduced the design | the full-data run's code hash matches the design's; its score at fraction 1.0 is not below its fraction score by more than the pilot's drop | look for a recipe or path that was not carried over |
| rank agreement | Spearman correlation between fraction scores and full-data scores over the retrained designs; also the share of the fraction's top few that stay in the full-data top few | below what the person needs: the fraction misranked; widen k, or search the next stage at a larger fraction |
| no test-set choice | the top-k and every later choice were made on validation scores only | rerun the choice on validation scores |

Report the rank agreement to the person with its caveat: over a narrow top-k it understates agreement, and with a
handful of designs it is itself noisy.

## Failure modes

- **A top-k taken before the search ended.** In one campaign the best design of the search finished after a top-k
  snapshot was taken and was missed. Choose k only after the search has stopped and its last jobs have scored.
- **A new subset per run.** Designs are then scored on different data, and the noise floor is larger than
  measured. The subset is drawn once.
- **One recipe for all retrained designs.** It changes what was ranked; the full-data scores then rank the shared
  recipe, not the designs.
- **Speed and size measured on mixed hardware during the search.** Re-time the retrained designs together on one
  GPU type before using speed for anything.
- **Retraining jobs that start over after a time limit.** Retraining is the most expensive stage per model; its
  jobs must resume from checkpoints (weights, optimizer, schedule, best state, random-generator states).
- **Validation leakage through the subset.** The subset is drawn from the training split only, never across the
  split boundary.

## Worked examples

- **Chromatin accessibility, 19 cell types (mouse cortex).** Searches on 40% of the training data. For students
  retrained on all the data, the rank correlation between the 40% score and the full-data score was 0.95 to 0.99;
  for the architecture search, validation and test rankings agreed at 0.994. Here the fraction was safe; it would
  need to be checked again on a smaller or noisier dataset. In the same campaign, the best design of one search
  was missed by a top-k snapshot taken before that search had ended.

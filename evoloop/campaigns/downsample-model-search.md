# Search on a cheaper proxy, then retrain the best in full

## Purpose

An evoloop search trains many designs. When one design's full training is expensive, the search can train every
design more cheaply (on a fixed fraction of the training data, on a shorter schedule, or with weak designs
stopped early) and only the best designs, chosen after the search has ended, are trained again in full. The
search ranks; the full retraining measures. This recipe covers the training-cost cap, the choice of proxy,
drawing the fraction, running the search, choosing which designs to retrain, retraining each with its own code
and recipe, and checking afterwards that the proxy ranked designs the way full training does.

It works with any search: a score search (`model-performance`), a search for ensemble members
(`model-ensemble-members`), a student search (`model-distillation`, `distillation-frontier`), a size family
(`model-size-frontier`). The [ensemble-distill](ensemble-distill.md) recipe uses it twice, once for teachers and
once for students; prefix its decisions by the instance (`teachers.D2`, `students.D2`).

## When to use it, and when not

| Use it when | Skip it when |
|---|---|
| the number of designs the person wants, times the expected cost of one design's full training, is well beyond the stage's compute budget | the whole search fits the budget at full cost: search in full and skip this recipe |
| the person accepts that the final scores come from a second round of training | the training set is so small that a fraction would leave too few examples to tell designs apart, and a shorter schedule would not rank them (the pilot below shows this) |
| designs can be retrained outside the search with the same code | the deliverable is the search's own leaderboard, scored as searched (then set the proxy and nothing more) |

## Stages

```mermaid
flowchart LR
  A[measure costs] --> B[D1 cost cap]
  B --> C[D2 proxy and its size]
  C -- fraction --> D[D3 draw the subset once, fixed seed]
  C -- shorter schedule or screening --> E
  D --> P[D4 pilot and noise at the proxy]
  P --> E[evoloop search]
  E --> F[search ends]
  F --> G[D5 choose top-k]
  G --> H[D6 retrain each in full, own code and recipe]
  H --> I[rank check: proxy vs full]
  I --> J[hand the retrained models to the next stage]
```

## What to measure before asking

All costs are compute-hours on the hardware the stage uses (GPUs of one type, CPU cores, or another
accelerator); say which.

- **The baseline's full training cost**: one training run of the baseline on all the training data, with its
  normal stopping rule. Take it from an earlier run, or time part of a run and extrapolate. It is a reference
  point, not the cost of a design: designs in an open search are often several times larger or slower.
- **The expected cost of an average design** (C_design): estimate it from the range of designs the search allows
  (the size limits, the kinds of model `task.md` invites), or train two or three plausible designs briefly. It is
  bounded above by the cap of D1.
- **C(proxy)**: the cost of one design at each candidate proxy. Training time scales roughly with examples seen,
  but not exactly: with early stopping, a run on less data often runs more epochs before it stops, and fixed
  costs (loading data, evaluating on the full validation set) do not shrink.
- **N**: the number of designs the search can afford, the smaller of two numbers: the compute budget divided by
  C(proxy), and the agent budget divided by the agent cost per design (from `evoloop plan`'s estimate). Say which
  one binds.
- **The training set**: how many examples, and whether they fall into groups (patients, sites, time periods,
  molecular scaffolds, regions of a genome) or into rare classes or target ranges.

## Questions

Ask them in this order, one at a time, and skip those that do not apply. Record each in `campaign.yaml`.

### D1. What is the most one design's training may cost?

A cap on the compute one design may use (a time limit per design, or a size limit that implies one). Designs that
would exceed it are rejected or stopped. It bounds C_design, and so the number of designs the budget buys.

| Option | Means |
|---|---|
| a multiple of the baseline's cost (offer two or three) | designs may be that much larger or slower than the baseline |
| a limit the deployment target already implies | a model that must run within a speed or size limit cannot be arbitrarily expensive to train |
| no cap | C_design is open-ended; N is uncertain and the budget may be spent on few designs |

- **Recommend** the smallest cap that still allows the kinds of design the person wants searched, and say how many
  designs the budget buys under each option.
- **Record:** the cap, how it is enforced (`limits`, the evaluator's own time check, the job time limit), and the
  C_design estimate it gives.

### D2. How should each design's training be made cheaper during the search, and by how much?

| Option | Means |
|---|---|
| all of it, in full | no proxy, no retraining stage, no rank check |
| a fraction of the training data (offer two or three values) | each design trains on a fixed subset; the best are retrained on all of it |
| a shorter schedule | each design trains for fewer steps or epochs (`evaluation.allowance`); the best are retrained for the full length |
| early screening | every design starts in full and the weaker part of new designs stops partway (`evaluation.screen_keep`, `evaluation.screen_fraction`) |
| a combination | for example a fraction and screening |

- **Recommend from the cost rule.** Compare N_full x C_design with the stage's compute, where N_full is the number
  of designs the person wants. If it fits, recommend all of it. If not, recommend the proxy that keeps the most
  of what decides the ranking: a fraction when the designs differ in how they use data and the data is large; a
  shorter schedule when designs converge early; screening when early scores already separate designs (it saves
  less but needs no retraining of survivors).
- **For a fraction**, take the largest fraction f for which N x C(f) + k x C_design fits, using a provisional k
  (the number you expect to retrain; it is decided in D5, and if D5 ends far from it, re-open D2 and D5 together).
  Then check two lower bounds:
  - the baseline at f is better than a trivial predictor (the mean, the majority class) by many times the noise;
  - designs at f still differ from each other by more than the noise (the pilot in D4 shows this).
  If the bounds and the budget disagree, say so: the person chooses between fewer designs at a larger proxy and
  more designs at a smaller one.
- **Worked example:** genomic regression campaigns searched on about half the training data or a little less;
  where it was measured, the fraction ranked designs much as full training did. That holds for data of that size
  and kind, not as a default.
- **Cost:** for each option, compute-hours for the search and for the retraining.
- **Record:** the proxy, its size, N and which budget bound it, the provisional k, and the costs used.

### D3. How is the subset drawn? (only for a fraction)

| Option | When it fits |
|---|---|
| random over examples | examples are independent and no class or range is rare |
| stratified by class, target range or output group | a rare class or range would shrink to nothing under random sampling, or the score is computed per group |
| by group (whole groups kept or dropped) | examples within a group are near-duplicates or correlated, and especially when the validation and test split is itself by group |

- **Recommend** from the data: by group when the split is by group or examples cluster; stratified when a rare
  class or range carries the score; random otherwise.
- **Also ask, or state if obvious:** the seed (record it), and whether the validation and test sets stay whole.
  Recommend keeping them whole, so that scores at the fraction and in full are measured on the same examples;
  offer a fixed validation subsample only if evaluating the full validation set dominates a run's cost.
- **Record:** method, seed, the index file's path and a checksum, and the class or group counts it kept.

Draw the subset once and save the indices. Every later stage that uses a fraction of the same data (a student
search after a teacher search, a matched-data reference model) uses the same index file, so their scores are on
the same examples. The evaluator reads `EVO_DATA_FRACTION` and loads the saved indices for that fraction; it must
not draw a new subset per run or per seed.

### D4. A pilot, and the noise at the proxy

The noise floor is a property of a setting: the spread of scores between two fits of one design in full is not the
spread at a fraction, nor for students. Every "within the noise" rule below uses the noise of the setting it
compares in.

| Option | Means | Cost |
|---|---|---|
| a pilot: the baseline and two or three different designs, at the proxy and in full, one fit each | shows C(proxy), the drop at the proxy, and whether the order holds | two runs per design |
| a pilot with the noise: also a second fit of the baseline at the proxy | the noise at the proxy, measured | one or two more runs |
| reuse the full-data noise for the proxy | no runs; usually understates the noise at a small fraction | nothing |
| no pilot | rely on the estimates and on the rank check afterwards | nothing |

- **Recommend** a pilot when C(proxy) is only estimated or when the proxy is near the lower bounds of D2. Measuring
  the noise is opt-in; recommend it when the proxy is small or the gaps between designs are close to the noise.
- **Validation sampling error.** A validation set of limited size has its own error: a bootstrap over validation
  examples gives a standard error of the score. If it is comparable with the gaps between designs, say so, and
  offer a second held-out set (carved from the training data) for the final choice among the top designs.
- **Record:** pilot scores and times, the noise at the proxy and how it was obtained; re-open D2 if they change the
  recommendation.

### D5. How many of the best designs are retrained in full (k)?

Ask after the search has ended, with its leaderboard in front of the person. Never take a top-k list while the
search is still running: designs finished late can lead, and a list taken early misses them.

- **Recommend** from three things, and show each:
  - the noise at the proxy: every design whose score is within the noise of the k-th is as good a candidate as the
    k-th, so a cut inside a cluster of near-equal scores is arbitrary; suggest a k that ends at a gap in the scores;
  - the next stage: an ensemble needs at least as many members as the person may choose ([ensemble-distill](ensemble-distill.md),
    E3), and a student search's finalists are chosen per band;
  - the budget: k x the full cost of those designs (their own costs, now known).
- **Optional extra:** retrain a few designs from lower in the ranking too, so the rank check covers the whole range.
  A correlation measured only among the top k is weakened by their narrow spread of scores and can look poor even
  when the proxy ranked well. Cost: that many more full runs.
- If k differs much from the provisional k of D2, say whether the budget still holds.
- **Record:** k, the design ids, a copy of the leaderboard it came from, and any extras.

### D6. How is each design retrained in full?

| Option | Means |
|---|---|
| keep every setting as searched | the design's code, recipe and settings unchanged; only the data fraction or the schedule length returns to full |
| rescale named data-dependent settings | settings tied to data size (epochs vs steps, a warm-up in steps, a schedule length that was itself searched, regularisation strength) are rescaled by a rule the person names |

- **Recommend** keeping every setting as searched: it retrains what was ranked. Offer rescaling only for settings
  the person can name, and say that it changes what was ranked.
- **Then, as separate short questions:** the stopping rule (recommend the search's own, especially early stopping
  on validation with the best checkpoint kept); the seed of each run (the search's seed, or a new one); whether to
  fit any design more than once (opt-in; each fit is another full run).
- **Underfitting check:** after retraining, look at each design's best checkpoint. A best checkpoint at the very end
  of the schedule means it was still improving: tell the person, and offer a longer schedule for that design.
- **Record:** the choice, the rule if rescaled, the stopping rule, the seeds.

## The glue work

1. **Write the subset** (D3) and point the evaluator at it, or set the shorter schedule or screening. Describe the
   proxy in `task.md` and in the brief (`data.fraction`, `data.preprocessing`, `evaluation.allowance`).
2. **Run the search** as `AGENTS.md` describes. Its test evaluations (`diagnostics.hidden`) are computed but not
   used to choose anything.
3. **After the search ends**, copy its leaderboard (`evoloop leaderboard DIR --name N --top ...`) into the
   campaign folder, and choose k with the person (D5).
4. **Retrain each chosen design with its own code and recipe.** Each design's working copy is under
   `runs/NAME/work/RUN/` (`base/` with its blocks spliced in, and the adapter); its blocks are also in
   `runs/NAME/candidates/ID/blocks.json`. Run its adapter with `EVO_DATA_FRACTION=1.0` (or the full
   `EVO_ALLOWANCE`), a fresh `EVO_CHECKPOINT_DIR` and `EVO_OUT_DIR` per design, and the seed chosen in D6. Do not
   swap in the leader's recipe for every design: a design's recipe is part of what was ranked. Each job resumes
   from its checkpoint after a time limit or an interruption, as the search's jobs did.
   An alternative is a second evoloop run in full that imports the chosen designs
   (`evoloop import DIR --name N2 --from-run DIR/runs/N --designs ...`) with a budget equal to their number, which
   gives a leaderboard and a study file; check with `evoloop plan` and a dry run that it trains only the imports
   before paying for agents.
5. **Collect the results** in one table: design id, proxy score, full score, test evaluations (still unread by
   anyone choosing), model size, measured speed, best checkpoint and training length, compute-hours.
6. **Rank check** (below), then hand the retrained weights and the table to the next stage, and record their paths
   under `artifacts` in `campaign.yaml`.

## Checks

| Check | How | If it fails |
|---|---|---|
| the subset is fixed | the evaluator logs a checksum of the indices it loaded; every run shows the same one | stop the search and fix the loader before more runs are spent |
| the subset keeps what the score needs | class, group or range counts at the fraction against the full set | re-open D3 |
| retraining reproduced the design | the code hash matches the design's; the full score minus the proxy score is close to the pilot's gain, within the noise | a full score no better than the proxy score is a failure: look for a recipe, path or setting that was not carried over |
| the retrained design converged | its best checkpoint is not at the very end of its schedule | offer a longer schedule (D6) |
| rank agreement | Spearman correlation between proxy and full scores over the retrained designs; also the share of the proxy's top few that stay in the full top few | the proxy misranked: widen k, or search the next stage with a larger proxy |
| no test-set choice | the top-k and every later choice were made on validation scores only | rerun the choice on validation scores |

Report the rank agreement with its caveat: over a narrow top-k it understates agreement, and with a handful of
designs it is itself noisy.

## Failure modes

- **A top-k taken before the search ended.** In one campaign the best design of a search finished after a top-k
  snapshot was taken and was missed.
- **A new subset per run.** Designs are scored on different data, and the noise is larger than measured.
- **One recipe for all retrained designs.** It changes what was ranked.
- **Speed and size measured on mixed hardware during the search.** Re-time the retrained designs together on the
  target hardware (see full-pipeline, P10) before using speed for anything.
- **Retraining jobs that start over after a time limit.** Retraining is the most expensive stage per model; its
  jobs must resume from checkpoints (weights, optimizer, schedule, best state, random-generator states).
- **Leakage through the subset.** The subset is drawn from the training split only.
- **Costing designs by the baseline.** An open search's designs are often much more expensive than the baseline;
  N computed from the baseline's cost overspends.

## Worked examples

- **A genomic regression campaign (several outputs per input).** Architecture and student searches ran on a
  fraction of the training data. For students retrained in full, the ranking at the fraction and in full agreed
  closely, and validation and test rankings agreed closely in the architecture search. The fraction was safe
  there; it would need checking again on a smaller or noisier dataset. In the same campaign, a top-k snapshot
  taken before a search ended missed that search's best design.
- **Hypothetical: image classification, 100 classes, 50,000 training images, one consumer GPU.** The baseline
  trains in about an hour, but open designs under the person's speed limit may take two or three times that. With a
  cap of three times the baseline (D1), a few hundred designs do not fit a week of one GPU; a fraction is
  stratified by class (D3), because each class has only a few hundred images and random sampling would leave some
  classes thin. A shorter schedule is the other option offered in D2: designs of this kind often rank early.
- **Hypothetical: tabular regression, 2 million rows, CPUs only, gradient-boosted trees and small neural networks.**
  A boosted-tree design costs minutes and a neural network design hours, so C_design depends on the mix the search
  allows (D1). Rows come in groups (one customer, one site): the fraction is drawn by group (D3) to match a split
  by group. Trees are often ranked well on a fraction; check it in the pilot for both kinds of model.

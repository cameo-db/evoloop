# The score: what level of the data, and what model of the measurement

## Purpose

A mechanistic model predicts a state of the system. The data are what an assay made of that state. The score
compares the two, and the choice of where to compare them (summary statistics, noise-scaled summaries, raw
observations through a model of the assay, derived features) decides which designs look alike and which
mechanisms look necessary. This protocol makes that choice explicit, sets the noise floor in the score's own units,
and keeps the fit affordable.

Conclusions can change with the level. A term that looks essential on summary statistics can fit to zero on raw
observations, and the reverse. Decide the level before the search, and treat a later change as a new round.

## When to use it, and when not

| Use it when | Skip it when |
|---|---|
| the assay perturbs what it measures (a probe that dissociates, bleaches, saturates or protects) | the measurement is direct and its error is small and well described: score the reported values with their errors (O1's time-series row), skip O2, and ask only O3 and O4 |
| the published analysis works on called or inferred states | |
| replicate noise is correlated across the points of a profile | |
| a fit at the most faithful level would take hours | |

## Stages

```mermaid
flowchart LR
  A[O1 level of the data] --> B[O2 measurement model: joint, calibrated, or two-stage]
  B --> C[O3 noise floor in the score's units]
  C --> D[O4 cost of one fit, and how to cut it]
  D --> E[reference rows refitted under the chosen score]
  E --> F[freeze the evaluator]
```

## Questions

### O1. At what level is the score computed?

| Level | Score | Fits when | Watch for |
|---|---|---|---|
| summary statistics (a mean profile, a fraction bound) | squared error | a first look; fits in seconds | plateaus that are artefacts of the summary; no account of correlated noise |
| noise-scaled summaries | a chi-square with the covariance between points | replicate noise is strongly correlated across a profile, so a few independent dimensions carry it | a noise model that overstates noise in the directions that matter (O3) |
| raw observations with a measurement model | log-likelihood per observation (per molecule, per trace, per count) | the assay distorts the state, or designs differ in the joint distribution and not in the mean | fit time; measurement parameters that trade off against mechanism parameters |
| a time series or curve per unit, with an error model | likelihood of the trajectory under a residual-error model (additive, proportional or both; correlated residuals; values below a detection limit treated as censored) | direct measurements over time: concentrations, currents, capacity, growth | independent-error scoring of strongly autocorrelated residuals, which makes every interval too narrow; dropping censored values |
| derived features | a noise-scaled mean of feature errors | single observations are noise-limited and features replicate ([headroom-check](headroom-check.md)) | a normalisation inside a feature that cancels the signal |
| the source's own statistic | whatever the paper reports (a rank correlation, a fitted fraction) | the claim must be comparable with the paper line by line | the paper may have no held-out split: add one beside it as a guard |
| a selection or enrichment likelihood | likelihood of counts after selection given the input pool | enrichment assays | the reference pool: enrichment against the wrong control hides the signal |

- **Recommend** the most faithful level whose fit time the budget allows, and never called or inferred states
  when the calls depend on a model that is itself in question.
- **Show the consequence** on the reference rows: fit the reference, its simplest nested form and one or two
  controls at two levels, and show the person whether the ordering changes. If it does, that is a finding and
  belongs in the report.
- **Cost:** the fit time at each level, measured.
- **Record:** the level, the comparison across levels, and the reason.

### O2. How are the measurement model's parameters set?

The measurement model has its own parameters (a labelling rate, a dissociation rate during the reaction, a
detection error, a fraction of unreadable molecules).

| Option | Means | Fits when |
|---|---|---|
| fitted jointly with every design | each design fits its own measurement parameters | they are identified by the fit data and cheap to fit |
| calibrated once on dedicated samples, then fixed | a calibration set (a series in the assay's own variable) fixes them for every design | most samples have one assay setting, so the fit data cannot identify them |
| two stages | screen with measurement parameters fixed from a good early design, leaving free only those that interact with the mechanism; refit the best designs in full | a full fit takes hours and the screen ranks similar designs correctly |

- **Recommend** calibration when a calibration series exists; joint fitting when every sample carries the
  information; two stages when cost forces it.
- **Fixed measurement parameters can penalise a design that needs different ones.** Check the reference model
  under its own best measurement parameters before fixing them from another design.
- **If calibration shows a parameter is not identifiable** (a reaction that is complete at the first time point),
  replace it with a simpler description the data do support (a mixture of accessibility classes, a saturated
  rate), and record the change.
- **Calibration samples leave the held-back pools** ([mechanism-campaign](mechanism-campaign.md), M3).
- **Record:** the option, the calibrated values, the samples used, and any parameter at a bound.

### O3. What is the noise floor in this score?

Three different numbers are all called noise. Name each one whenever it is used.

- **The measurement noise, in the score's own units**: score one replicate's data under a model fitted to
  another replicate (a cross-replicate score), or score replicate against replicate directly. Where there are no
  replicates, or the units are different systems whose variation is part of the model
  ([mechanism-campaign](mechanism-campaign.md), M3), it is the residual-error model's value.
- **State what a perfect model would score.** Do not call a design "within noise" by comparing it with the
  replicate-against-replicate value when a perfect model would do better than that (for squared error, about
  half of it; for other scores, simulate from the reference fit and score the simulation).
- **The fit noise** (`evaluation.noise` in the brief): the spread between two fits of one design with different
  starts or seeds. It is much smaller than the measurement noise and is what the search uses to call two scores
  equal.
- **The on-par margin**: how much worse than the reference a design's held-out loss may be and still count as on
  par during the search.

| Option for the margin | Means |
|---|---|
| one standard error of the reference's held-out loss, from resampling whole blocks | a design is on par when it is not clearly worse than the reference on these data; needs enough blocks to resample |
| a stated fraction of the gap between the reference and the perfect-model value | usable with few blocks; arbitrary, so say so |
| zero | on par means at least as good as the reference; strict, and excludes simpler designs that are only slightly worse |

- **Recommend** the first when there are roughly ten or more blocks, the second below that. The margin is only
  the search's working definition; the final set is decided afterwards
  ([ensemble-membership](ensemble-membership.md), E1).
- **Record:** all three values and how each was obtained.

### O4. What does one fit cost, and how is it cut?

Measure the reference model's fit time per replicate. Then, in order of how safe they are:

| Measure | Changes the arithmetic? |
|---|---|
| resume per replicate or per sample (save each finished unit) | no |
| evaluate the optimizer's finite-difference gradient points in parallel | no |
| compute once and cache whatever depends on the experimental item and not on the parameters (enumerated states, a solver's mesh, a design matrix) | no |
| restrict the modelled part of the system to where the mechanism acts | yes: check against the full model on the reference |
| fix measurement parameters (O2) | yes: see O2 |
| analytic gradients | no, if tested against finite differences |
| fewer observations per fit | yes: raises the noise; measure it |

- **Recommend** the measures that leave the arithmetic unchanged first, and time the result.
- **Set the time limit per design** from the measured time ([mechanism-campaign](mechanism-campaign.md), M8).
- **Record:** the times before and after, and a check that the score is unchanged where it should be.

### O5. Is anything else part of the measurement and closed to the search?

Whatever describes the experiment and not the mechanism: how the edges of the observed window are handled,
coordinate and unit conventions, which quantities are observable, baseline and drift corrections, the facts
about each experimental item (its composition, its geometry, its nominal settings). List them, fix them in the
frozen part of the evaluator, and say so in `task.md`.

- **Record:** the list.

## Checks

| Check | How | If it fails |
|---|---|---|
| the pipeline reproduces the source | reprocess one sample and compare with the source's reported summary for it | find the version or frame difference before fitting anything |
| the reference's conclusion under this score | reference against its simplest nested form | if the published term no longer helps, report it; it is a result about the level of analysis |
| a boundary artefact | does a design gain from a term that acts only at the edge of the observed window | treat the boundary in the measurement model and rule on the term (M6) |
| measurement parameters at bounds | read the calibrated or fitted values | widen, or replace the description (O2) |
| the cut-cost fit equals the full fit | same score on the reference to the stated tolerance | drop the measure, or say what it changes |
| the experimental items are described correctly | the evaluator's table of items (what each contains, what is observable in it) against the primary records | fix before the next round; designs that read a wrong field are rescored |

## Failure modes

- **Scoring inferred states.** The inference model's assumptions come back as support for the mechanism that
  shares them.
- **Changing the score inside a round.** Designs scored under different scores share one leaderboard and the bar
  no longer means anything. Start a new round.
- **Likelihood weights over the set.** With many observations they collapse onto one design; use a confidence set
  ([ensemble-membership](ensemble-membership.md), E1).
- **A fit that restarts after every interruption.** One slow design can then hold a search open for many hours.
- **Using a tool version other than the source's.** Actively developed pipelines change their calls; pin the
  version that reproduces the paper.

## Worked examples

- **A single-molecule footprinting assay.** Squared error on mean profiles gave a broad plateau. A chi-square
  with the replicate covariance separated designs but rested on a noise model that overstated the noise; the
  direct replicate value corrected the floor by a large factor. A per-molecule likelihood with a model of the
  labelling reaction (rate, probe dissociation during the reaction, detection error, a fraction of closed
  molecules) changed the ordering again, including which terms looked necessary. The search was rerun at that
  level with the measurement parameters fixed from a calibration and only the one that interacts with the
  mechanism left free.
- **The same assay on another system, one assay setting per sample.** The measurement parameters could not be
  identified from the fit data. A short series in the assay's own variable was used to calibrate them; it showed
  the labelling was already complete at the first time point, so the rate was replaced by a mixture of
  accessibility classes. Those calibration samples came from a held-back condition and were removed from it.
- **Hypothetical: patch-clamp currents.** The state is channel occupancy; the measurement model is leak,
  capacitance and series resistance. Calibrate these per cell from a step outside the activation range, fix
  them, and score the current trace point by point with a noise variance from the baseline.

# Headroom: is there anything for a mechanistic search to find?

## Purpose

Before a search over mechanistic models or formulas, find out how much of the data is reproducible signal, how
much of it the reference model already explains, and how much the model's inputs could explain at all. The
check costs a handful of fits and no agent calls. It ends in one decision: go, reshape the problem, or park it.

It is an early stage of [mechanism-campaign](mechanism-campaign.md), after the roles of the data and the score
are set, and is worth running before any search with `model-mechanistic`, `model-mechanism-ensemble` or
`model-rule-formula`. Run by itself before a score has been chosen, it uses the simplest score that could serve
and is repeated if the score changes.

**It uses fit and validation data only.** The narrowing pool and the sealed final stay unread
([mechanism-campaign](mechanism-campaign.md), M3). One thing may be computed on them without any model:
agreement between replicates, which says whether a condition is measurable at all. Anything else on held-back
data (an oracle, a reference fit) is a look, is the person's decision, and is recorded with its date.

## When to use it, and when not

| Use it when | Skip it when |
|---|---|
| the gap between the reference model and the noise is unknown | an earlier campaign on the same data and score already measured it |
| the data are noisy at the level the score would use | (never skip the replicate ceiling; it takes one calculation) |
| the model's inputs are a choice (which tracks, which features) | |

## Stages

```mermaid
flowchart LR
  A[reference model reproduced] --> B[H1 replicate ceiling, in the score's units]
  B --> C[H2 reference rows: trivial, flexible, matched control]
  C --> D[signal by level: where is it reproducible]
  D --> E[H3 go, reshape or park]
```

## What to measure

All in the units of the planned score, on held-out data.

- **The replicate ceiling.** Score one replicate as if it were a prediction of another. A perfect model would do
  better than that, because a replicate carries its own noise: for a squared-error score a perfect model scores
  about half of the replicate-against-replicate value. Say which is quoted.
- **The reference model**, fitted in the campaign's harness.
- **Trivial references:** no effect at all; the mean; for a perturbation, "no change"; for a model with one
  physical idea, that idea alone.
- **A flexible, mechanism-free reference:** a regression on the same inputs the mechanistic model reads. It shows
  what the inputs can explain, whatever the mechanism. Use a linear or regularised regression unless the person
  asks for another kind. For a model with no inputs beyond the experimental conditions (a time course at a few
  doses), the flexible reference is a smooth curve per condition (a spline or a per-condition mean): it shows
  how much of the data any model of those conditions could explain.
- **A parameter-matched generic control:** a model with as many free parameters as a typical design and no
  mechanism in it (random features, a generic composition term). A design that does no better than this has
  gained from flexibility, not from its mechanism.
- **An oracle with one free number** (where the fit or validation data contain a perturbation): the best that
  changing a single parameter could do, chosen with the answer in view. If the oracle is poor, no one-parameter
  rule can predict that perturbation. Not on held-back perturbations, unless the person approves it as a look.
- **Where the signal is reproducible.** Compute replicate agreement at several levels of the data: single
  observations, binned or pooled observations, derived features (a profile, a curve, a boundary strength, a rank
  order). Signal is often absent at the finest level and strong in a feature.

## Questions

### H1. Which noise estimate defines "as good as"?

This is the same decision as [observation-model](observation-model.md), O3. Inside a campaign it has been made
there: use it, and do not ask again. Standalone, ask it here.

| Option | Means |
|---|---|
| replicate against replicate, in the score's own units | direct; needs at least two replicates of the validation conditions |
| an error model (a variance per observation, a covariance between neighbouring points, a residual-error model fitted with the reference) | the usual route when there are no replicates, or when units are different systems; where replicates also exist, check it against the direct estimate, because an error model can overstate the noise in the directions that matter |
| resampling within one sample | measures sampling error only, not differences between preparations |

- **Recommend** the direct estimate whenever two replicates exist, with the error-model value beside it; the
  field's accepted error model otherwise.
- **Record:** the estimate, how it was made, and the perfect-model value it implies.

### H2. Which reference rows does every later table carry?

- **Recommend** the reference model, one trivial row, the flexible reference and the replicate ceiling. Add the
  parameter-matched control when designs will have many parameters relative to the number of independent
  observations.
- **Record:** the rows and their scores. Later tables carry them.

### H3. Go, reshape, or park?

Show the person one table (the rows above) and the reproducibility by level, then ask.

| What the numbers show | Recommend |
|---|---|
| the reference is well short of the ceiling, and the flexible reference is closer to it | go: there is signal the reference misses and the inputs carry it |
| the reference is at the ceiling | no headroom in fit. Go only for the set and its narrowing ("which other mechanisms fit as well"), and say that scores will not improve |
| nothing is reproducible at the planned level, but a derived feature is | reshape the score to that feature ([observation-model](observation-model.md), O1) |
| the flexible reference is far below the ceiling | the inputs are the limit: add inputs, change resolution, or accept that every design will share one unexplained part |
| the best designs would not beat a trivial covariate or the matched control | park, or narrow the scope to the part of the data where they do |
| a perturbation in the fit or validation data shows a reproducible change no one-number oracle captures | there is headroom for a new rule: conditions of that kind are good candidates for the narrowing pool |

- **Cost of each option:** say what reshaping costs (a new evaluator, a new reference fit) against what a search
  on the current shape would waste.
- **Record:** the decision and the table it was made on.

## Checks

| Check | How | If it fails |
|---|---|---|
| the ceiling is right | replicate-against-replicate and the noise model agree within a factor the person accepts | use the direct estimate; tell the agents the corrected value if a search is running |
| a "null" comparison is a true null | the two samples differ only in what is being tested (same line, same batch where possible) | say what else differs, and treat the comparison as an upper bound on noise |
| the planned test set is not explained by a trivial covariate | fit the trivial covariate (length, depth, total signal, distance) to the model's predictions on the test items | the test would measure the covariate: choose other test items |
| the regions or items scored are the intended ones | fixed coordinates or lists, not automatic detection | fix them and rerun |

## Failure modes

- **Calling designs "within noise" on an overstated noise estimate.** Every design then looks tied and the set
  cannot be built. The direct replicate estimate corrects it.
- **Judging headroom at a level where nothing is reproducible.** A per-observation score on noise-limited data
  rewards models of the noise.
- **A score that removes the signal.** A normalisation chosen for convenience can cancel the very change a
  perturbation produces; compare the reproducibility of the change before and after the normalisation.
- **Building data before proving the model.** Process one system far enough for a go or no-go; download and
  process the rest while the first search runs.
- **Skipping the matched control.** A mechanism family can look predictive on truncations or deletions purely
  because its output scales with length.

## Worked examples

- **Contact maps predicted from extrusion rules.** Single pixels were noise-limited (two control clones agreed
  less well than a fitted model agreed with either), while the insulation profile and the contact-against-distance
  curve replicated strongly. The per-diagonal normalisation had removed the main signature of one depletion. The
  score was rebuilt on features. A regression on the input tracks then showed that the inputs, not the rules,
  capped part of the score.
- **Binding affinities predicted from sequence.** One simple covariate matched the reference's fit; a
  composition regression overfitted; the leading designs' predictions for shortened variants followed length
  whatever was removed. The search was run, its classes were fragile, and the campaign was parked as unable to
  narrow anything. The headroom table had already pointed that way.
- **Hypothetical: a pharmacokinetic model across patients.** Replicate doses in one patient give the ceiling; a
  mixed-effects regression on covariates is the flexible reference; "one compartment, first-order" is the trivial
  row. If the flexible reference is at the ceiling and the compartment model is not, there is room for a
  mechanism; if neither is close, the covariates are the limit.

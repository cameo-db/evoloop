# An ensemble of mechanistic models, narrowed by a test

## Purpose

The usual way to build a mechanistic model (a biophysical, kinetic or rule-based model whose parameters stand for
things) is to write one, fit it, and show that its predictions hold. This protocol does something else. A search
writes many mechanistically different models that all fit the same data as well as the reference one. That set is
the model uncertainty the data leave open. The set is then narrowed by measurements on which its members
disagree, under a plan fixed before those measurements are read. The campaign delivers:

- the set of models the data allow, grouped by what they predict;
- the result of the narrowing test, read the way the authors of the source study would read it;
- the measurement that would separate what is left.

The search is not a race for the best score. A campaign that ends with one winner and no account of the
alternatives has answered a different question; for that, use the `model-mechanistic` skill alone.

"The source" in these protocols is whoever proposed the reference model: a published study and its authors, or the
person's own group. When the reference is the person's own model, they are the source, and the steps that say
"read the paper" mean "write down what your group has claimed and how it fitted".

The protocol calls four others, each usable by itself:

| Stage | Protocol | Decides |
|---|---|---|
| what the score is computed on | [observation-model](observation-model.md) | the level of the data, the measurement model, the noise floor, the on-par margin |
| is there anything to find | [headroom-check](headroom-check.md) | go, reshape or park, before any search |
| who is in the set | [ensemble-membership](ensemble-membership.md) | the membership rule, what makes two members different, classes |
| how the set is narrowed | [narrowing-test](narrowing-test.md) | the test, its frozen plan, the reading against the source, the next experiment |

## When to use it, and when not

| Use it when | Skip it when |
|---|---|
| a reference mechanistic model exists and the person suspects other mechanisms fit as well | only the fit matters and nobody will read the parameters: use `model-performance` |
| the data hold conditions or units that can be kept back (doses, time points, perturbations, variants, subjects, sites) | every measurement is needed for fitting and no new measurement can be made or proposed: the set can be built but not narrowed (say so, and stop after M10) |
| "fits as well" can be defined: there are replicates, or an error model the field accepts | there is no estimate of measurement error of any kind: do the headroom check first; it will probably say park |
| one fit of the reference model takes seconds to a few hours | one fit takes days: the search cannot afford enough designs (the observation-model protocol lists ways to cut the cost) |

## Stages

```mermaid
flowchart LR
  A[read the source, list its claims] --> B[M2 reproduce the reference model]
  B --> C[M3 roles of the data]
  C --> D[M4 observation-model: score, noise floor, margin]
  D --> E[M5 headroom-check]
  E -- park --> Z[stop, with the reason]
  E -- go --> F[M6 mechanism or nuisance]
  F --> G[M7 what the evaluator fits and reports]
  G --> H[M8 budget, from the measured fit time]
  H --> I[M9 evoloop search: model-mechanism-ensemble]
  I --> J[M10 ensemble-membership]
  J --> K[M11 narrowing-test: freeze, run, read]
  K --> L[M12 report and the deciding experiment]
```

The order matters at the start: the roles of the data are fixed before anything is measured on them, and the
headroom is measured in the score the search will use. If the headroom check sends the score back for reshaping,
M4 and M5 are repeated. Which stages can be dropped: the narrowing test (M11) when nothing can be held back; the
sealed final test when the held-back data are too few for two tests; calibration and the cost cuts of M4 when
the measurement is direct and fits are fast. The reference reproduction (M2), the roles (M3) and the replicate
ceiling of M5 are never dropped.

## What to read and measure before asking

- **The source's own claims.** Read the paper, its methods and its supplement, and list what it claims for
  each kind of measurement in the data: which model it fitted to which conditions, how it fitted (per condition or
  jointly, to raw observations or to derived quantities), and what it concluded. Keep the list; the narrowing
  test is read against it at the end ([narrowing-test](narrowing-test.md), N7).
- **The source's code**, if it is available: the model as written, not as described.
- **An inventory of the data**: every condition, the units measured in each (replicates, subjects, cells), which
  conditions are single measurements, which samples form a series (a dose series, a time course), and what was
  measured in each.
- **The cost of one fit** of the reference model in the campaign's own harness, on the hardware the search will
  use. The budget (M8) is set from it.

## Questions

Ask one at a time, as [the protocols' common rules](README.md) say, and record each in `campaign.yaml` with the
prefix of the stage instance (`mechanism.M2`).

### M1. What is the campaign for?

| Option | Means |
|---|---|
| the set of mechanisms the data allow, and a test that narrows it | this protocol in full |
| the set only | stop after M10; the report gives the set, its classes and the measurements that would separate them |
| one better readable model | not this protocol: one search with `model-mechanistic` |
| a formula over measured inputs that carries to other systems | one search with `model-rule-formula`; use [headroom-check](headroom-check.md) before it and [narrowing-test](narrowing-test.md) (transfer as the test) after it |

- **Recommend** the first when conditions or units can be kept back, the second when they cannot.
- **Record:** the purpose in the person's words.

### M2. What is the reference model, and does our copy of it match the source?

The reference model is the source's model, rebuilt in the campaign's harness. It is the code in the search's
`base/` folder, so it is the search's baseline design (design zero), and it sets the bar: a design is "on par"
when its held-out loss is no worse than the reference's plus the margin of
[observation-model](observation-model.md), O3.

- **Reproduce it first.** Fit it the way the source did and compare with numbers the source reports (a fitted
  parameter, a table of fitted values, a figure). Agree with the person beforehand what counts as reproduced:
  recommend "within the source's own reported uncertainty, or within the spread between replicates where the
  source gives none". Then fit it the way the campaign will (often jointly across conditions that the source
  fitted one at a time) and report both.
- **Check it condition by condition.** A source often uses a different form of its model in different conditions
  (a term that applies only when a component is present, a parameter fitted separately per group or per unit). A
  copy that applies one form everywhere is a different model, and any later statement that "the reference model
  is rejected" would be about the copy. List, per condition, which form the source used and which the copy uses.

| Option when it cannot be reproduced | Means |
|---|---|
| ask the source | delay; the only route to the real model |
| use the copy, labelled | every table says "the campaign's rebuild" and no statement is made about the source's model |
| park | |

- **Recommend** asking when the gap is larger than the agreed tolerance and the source is reachable; the labelled
  copy otherwise.
- **Record:** the tolerance, the comparison with the source's numbers, the per-condition list, and how the copy
  differs.

### M3. Which data play which role?

A sample has one role for the whole campaign.

| Role | Used for | Seen by |
|---|---|---|
| fit | fitting each design's parameters | the evaluator |
| on-par check (validation) | the search's score | the evaluator; scores go to the agents |
| membership check (optional) | deciding the final set on data the search never optimised ([ensemble-membership](ensemble-membership.md), E1) | the evaluator computes it; no agent sees it |
| narrowing pool | the primary test that narrows the set | nobody until the plan is frozen |
| sealed final (optional) | a second test on what survives | nobody until the primary test has been read |
| calibration | fitting the measurement model, if it is calibrated apart ([observation-model](observation-model.md), O2) | the evaluator, once |

- **Hold out whole conditions or whole units, not random observations.** The on-par check should be of the same
  kind as the fit data (a dose between fitted doses, a time between fitted times, or held-out subjects or cells
  under fitted conditions): it asks whether a design fits. The narrowing pool should be of a different kind (a
  perturbation, a removed component, a regime outside the fitted range, another system): it asks whether a
  mechanism carries.
- **Is unit-to-unit variation noise or part of the model?** Repeats of one preparation are replicates, and their
  spread is noise. Subjects, cells from different batches or sites are different systems, and the field may
  model their spread (random effects, per-unit parameters). Ask which it is here. If it is part of the model,
  say whether that structure is frozen in the evaluator or open to the search, and hold out whole units.
- **Recommend** as the narrowing pool the conditions where the kinds of mechanism the person cares about would
  plausibly predict different things, and say which contrast each condition tests. Check each candidate against
  the source's claims now: if the source says a condition changes nothing, and no design will model that
  condition, the test cannot separate the classes ([narrowing-test](narrowing-test.md), N2).
- **With few conditions**, say what each role costs the others. Recommend, in order: a fit set that can identify
  the mechanisms in scope; a narrowing pool; an on-par check (held-out units can serve when no condition can be
  spared); and only then a sealed final and a membership check.
- **A calibration sample is not unseen.** If samples from a held-back condition are used to calibrate the
  measurement model, take those samples out of the pool, and say in the report that no model was fitted to the
  condition, not that the condition was never seen.
- **Fit breadth changes what can be identified.** A mechanism that acts over time can only be identified if the
  fit data include a time course. Offer the broader fit set when the person wants time- or dose-dependent
  mechanisms in play, and say what it removes from the pool.
- **Record:** the role of every sample, in a file with a checksum.

### M4. What is the score computed on? → [observation-model](observation-model.md)

### M5. Is there headroom? → [headroom-check](headroom-check.md)

### M6. What counts as a mechanism, and what is shared background?

Early results usually show that much of the gain over the reference comes from terms that have nothing to do with
the mechanism in question (a boundary treatment, a baseline drift, a readout correction). Whether such a term is
a mechanism or a nuisance is the person's ruling, and it changes the ranking.

| Option | Means |
|---|---|
| nuisance | every design may use it; it is not counted as a difference between designs; gains are also reported over "reference plus nuisance" |
| mechanism | it competes with the others and is ranked like them |
| measurement | it belongs in the measurement model ([observation-model](observation-model.md)), is fixed there, and is closed to the search |

- **Ask when the first such term appears**, not in advance, and ask again when the score level changes: a term
  that helps on summary statistics can vanish on raw observations.
- **What a ruling changes.** "Nuisance" leaves the bar where it is and adds a second reference row (the reference
  plus the nuisance term, fitted by the same harness); the set is later judged against the best design, so no
  rerun is needed. "Measurement" changes the frozen evaluator, so it starts a new round (M9).
- **Also ask** which kinds of mechanism are in scope (equilibrium only, or kinetic and history-dependent ones;
  which inputs a mechanism may read) and state them in `task.md` as invitations, not as a list of allowed models.
- **The only filter on a design is physical plausibility**: consistent units, parameters inside stated physical
  ranges, every parameter with a stated meaning. A design that fits as well and cannot be told apart from another
  by the fit data is kept; that is what the campaign is looking for.
- **Record:** each ruling with the result that prompted it, as a steering note the agents see.

### M7. What does the evaluator fit and report, for the stages after the search?

These belong to later stages but must be built into the evaluator before it is frozen.

- **The fit protocol.** The optimizer, the number of starts, the tolerances, how bounds are handled, the seed. A
  design stuck in a poor local optimum is read as "this mechanism does not fit". Recommend at least two starts
  per fit, and check on the reference that several starts reach the same loss within the noise value. Each
  further start multiplies the cost of every design.
- **Separate fits per replicate**, where the units are replicates (M3): each replicate is fitted apart and scored
  on the other's held-out data. It about doubles the cost per design and gives membership a loss the fit never
  saw. Recommend it when two or more replicates exist. Where units are not replicates, recommend the
  membership-check role of M3 in its place.
- **The prediction panel or the contrast** by which members will be told apart
  ([ensemble-membership](ensemble-membership.md), E3): each design reports its predictions on a fixed panel of
  conditions, or under a stated pair of conditions (with and without a component). Choosing it now lets the
  search group designs by behaviour; thresholds are set later.
- **Held-back losses.** Recommend that the evaluator does not compute losses on the narrowing pool or the sealed
  final at all during the search; the frozen script of the narrowing test computes them from stored designs. If
  the person wants them stored per design, they go under `diagnostics.hidden`, are never listed in
  `evaluation.test_metrics` (so no leaderboard or report shows them), and nobody opens the result files before
  the freeze.
- **Record:** the fit protocol, the multi-start check, and each choice.

### M8. How much to spend?

- **Measure first:** the fit time of the reference model under the fit protocol of M7 and the score of M4. Open
  designs are usually slower than the reference (more parameters, more states).
- **The time limit per design:** offer two or three multiples of the reference's measured fit time, and say what
  each excludes. Recommend the smallest that still lets the kinds of mechanism in scope (M6) finish; a history-
  dependent or many-state design can cost several times the reference.
- **The number of designs** is the smaller of what the compute buys (budget divided by the expected cost per
  design) and what the agent budget buys (`evoloop plan` estimates the agent cost per design). Say which one
  binds: with fits of seconds it is the agents. The set is built from many families, so the search needs enough
  designs for the families to be found and each to be simplified; show the person two or three sizes with their
  costs and let the plateau decide whether to extend (a search can be given more evaluations later).
- **Record:** the measured times, the limit, the number of designs, which budget binds.

### M9. The search

Run one search with the `model-mechanism-ensemble` skill (`evoloop brief DIR --next`, passing campaign decisions
as suggestions). The reference model is the unedited `base/`, so it is evaluated as the baseline and appears as
the reference row.

Rules for the person helping, during the search:

- **Do not adjudicate.** It is tempting to spend the search on one question ("does any design with term X beat
  the background?") with stricter bars and ablations that crown or kill a design. That is the single-model habit.
  Steer toward distinct families on par; leave eliminating to the narrowing test.
- **Nothing from held-back data reaches the agents.** Not scores, not which designs predicted a held-back
  condition well, not which explanation it favours. A note that says so, however indirectly, ends the blindness
  of that data for every later design.
- **A ruling (M6) is the person's.** Record it under their name only after they have given it.
- **A change of score or of evaluator is a new round**, not an edit: start a new run, import nothing scored under
  the old one without re-scoring, and say in the report which round each number comes from.

### M10. Who is in the set? → [ensemble-membership](ensemble-membership.md)

### M11. How is the set narrowed? → [narrowing-test](narrowing-test.md)

### M12. The report

Write, in this order:

1. what the source claimed, and how the reference model was reproduced;
2. the headroom and the score;
3. the search and the set: how many designs, how many in the set, the classes, the simplest member of each;
4. the frozen decisions of the narrowing test, exactly as recorded;
5. the reading against the source's claims, with every analysis done after the hidden data were read labelled as
   such and dated;
6. what is not identified, stated plainly;
7. the measurement that would decide, with what each class predicts for it.

- **Translate scores into the field's own quantities** (an occupancy, an open probability, a half-time, a
  clearance) for at least the headline comparison. A difference in log-likelihood per observation does not tell a
  reader of the source study whether their model is off by a little or a lot.
- **Disclose what a critical author would look for**: calibration samples, parameters at their bounds in the
  leading designs, labels in the deposited data that disagree with the paper, every look at hidden data.

## The glue work

1. **Build the evaluator and freeze it**: data loading, the measurement model, the fit protocol (M7), the score.
   Only the mechanism block is open. Record checksums.
2. **Make the evaluator resume** per replicate, per unit or per sample: a fit that takes hours will be
   interrupted, and a design that is resubmitted from the start at every time limit can hold a search open for a
   day.
3. **Report from every design**: the validation score, the gain over the reference, the fitted parameters with a
   flag for each one at a bound, and the predictions of M7's panel or contrast as `signature`.
4. **Dry run** with a stub design through the real path, then `evoloop check`.
5. **Write `task.md`** from the problem, the data and what the score means. Name several kinds of mechanism; do
   not present the reference as the thing to edit. Give the data interface exactly.
6. **After the search**, build the set (M10), then freeze the plan before reading anything hidden (M11).

## Checks

| Check | How | If it fails |
|---|---|---|
| the reference is reproduced | its fitted values against the source's reported ones, to the tolerance of M2 | settle M2 before anything else |
| the copy matches the source per condition | the list of M2 | fix the copy, or carry a second reference that does |
| the evaluator is deterministic | two fits of the reference with one seed give one score | find the source of the difference; the noise value must cover what remains |
| the optimizer finds the fit | several starts of the reference, and of one deliberately different design, reach the same loss within the noise value | more starts, a better start, or a staged fit, before any design is judged |
| the evaluator resumes | `evoloop check` | fix before launch |
| a planted mechanism is recovered (optional) | simulate data from a known design with the measurement model and fit a few designs to it | the score or the fit protocol cannot tell mechanisms apart: revisit M4 |
| the agents saw nothing held back | read the steering notes and answers before the test | say so in the report; designs written after the leak are marked |
| parameters at bounds | count them in the leading designs | widen the range if it is not a physical limit, or report the design as its simpler equivalent |

## Failure modes

- **Solving it by hand.** The helper turns the search into a referendum on one term. The set stays small and the
  campaign's result is one more single model.
- **A reference that is not the source's model.** Every later comparison with "the published model" is then
  about something the authors never proposed.
- **A score too coarse to tell designs apart**, or a noise estimate that puts every design "within noise". See
  [observation-model](observation-model.md), O3.
- **Optimizer failure read as mechanism failure.** A family that never reaches the plateau may only be hard to
  fit.
- **A narrowing test that cannot discriminate under the source's own claim.** Found after freezing, it costs the
  test; found before, it costs one question (N2).
- **Writers guessing the names of data fields.** Quick-check failures that never reach the writers repeat; give
  `task.md` the exact interface and make sure errors are shown to the next writer.
- **Designs that improve only the background.** Late in a search, most gains can come from the shared
  background; the ruling of M6 and the report's "gain over reference plus nuisance" keep this visible.
- **Identifiability used as a filter.** Dropping a design because its parameters trade off removes exactly the
  alternatives the campaign exists to find. Record what is not identified
  ([ensemble-membership](ensemble-membership.md), E5); do not delete it.

## Worked examples

These describe what happened in earlier campaigns, or what would happen in a hypothetical one. They illustrate
the rules and are never starting values.

- **A binding assay read on single molecules.** The first round scored summary profiles by squared error; many
  families reached the same plateau and most of the gain came from a boundary term. A second round with a
  noise-scaled score ranked them differently, and a third on raw observations with a measurement model removed
  the boundary term's advantage and changed which terms looked necessary. The set was narrowed on a kind of
  construct never used in fitting, under a frozen plan; two regimes of one kinetic parameter survived and the
  report proposed the measurement that separates them.
- **An inducible system with a dose series and a time course.** Designs were classed by whether their own
  predictions changed when one component was removed. The primary test (samples without the component) agreed
  with the source's own conclusion, so the report presented it as a replication and gave as new only what was
  new: a design fitted without those samples predicted them. A second test on treated samples could not separate
  the classes, because the source claims the treatment changes nothing and no design modelled it.
- **Hypothetical: an ion channel under voltage protocols.** The reference is a published Markov scheme. The fit
  set is a group of standard protocols, the on-par check a protocol of the same kind, the narrowing pool a
  protocol built to stress inactivation and recordings at another temperature. Cells are different systems, so
  whole cells are held out and conductance is a per-cell parameter frozen in the evaluator. Classes are made from
  each design's own predicted recovery time course.
- **Hypothetical: a drug's disposition in two dozen subjects at three doses, with an interaction arm held back.**
  Subject-to-subject variation is part of the model, with the random-effects structure frozen. No dose can be
  spared, so the on-par check is held-out subjects; the interaction arm is the narrowing pool and there is no
  sealed final. Fits take seconds, so the agent budget sets the number of designs. Membership uses a subject-
  blocked confidence set.
- **Hypothetical: battery cells cycled at several temperatures and rates, two or three cells per condition.** The
  measurement is direct, so the score is the fade curve with an error model for correlated residuals and
  calibration is skipped. With a dozen conditions and few cells in each, a confidence set is too coarse, and
  membership falls back to the bar and margin with per-condition values shown.

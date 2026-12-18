# The set: which models the data allow, and which of them differ

## Purpose

After a search for mechanistic models ([mechanism-campaign](mechanism-campaign.md), `model-mechanism-ensemble`),
decide which designs belong to the set the data allow, which members are really different from one another, and
how the set is described. This is done offline on the search's stored designs, with the validation data only.

## When to use it, and when not

| Use it when | Skip it when |
|---|---|
| a search has ended with many designs near the reference's score | one design is far ahead of all others by many times the noise: there is no set to describe |
| the campaign will narrow the set with a test, or propose an experiment | the campaign wanted one readable model |

## Stages

```mermaid
flowchart LR
  A[search ended, designs stored] --> B[E1 membership rule]
  B --> C[E2 unit of resampling]
  C --> D[E3 what makes two members different]
  D --> E[E4 nested and null members]
  E --> F[E5 what the fit data do not identify]
  F --> G[E6 order within the set]
  G --> H[E7 robustness: the core]
```

## Questions

### E1. Which rule decides membership?

| Option | Means | Fits when |
|---|---|---|
| a bar and a margin | every design whose validation loss is no worse than the reference's plus a noise margin | during the search (it is the search's "on par"), and afterwards when designs are few |
| a model confidence set | designs are removed one at a time while the data can still show that one is worse than the rest; what remains contains the best design with a stated confidence. Built from paired loss differences resampled over blocks | afterwards, with many designs and roughly ten or more blocks; it handles many comparisons at once and does not depend on the reference |
| within a stated distance of the best | simple; the distance is arbitrary | only as a description beside one of the others |

- **Which losses.** The search optimised the validation score over hundreds of designs, and the reference was
  not adapted to it, so membership decided on that same score favours the searched designs. Use losses the
  search never optimised, in this order of preference: cross-replicate losses (each replicate's held-out data
  scored under the other replicate's fit); the membership-check role of
  [mechanism-campaign](mechanism-campaign.md), M3; and only failing both, the validation losses, with the bias
  stated beside every statement about the reference.
- **Recommend** the confidence set when there are enough blocks (E2). With fewer, it keeps nearly everything and
  its level means little: fall back to the bar and margin
  ([observation-model](observation-model.md), O3) and show the per-block losses.
- **Standardise paired differences by their own spread** (a relative-loss statistic) so that designs with noisy
  losses are not eliminated or kept for that reason alone.
- **The confidence level** is the person's choice, made before the set is computed. Recommend 90%; a lower level
  gives a smaller set and a higher chance that the best design has been dropped. Show the set at other levels
  afterwards as a robustness check (E7), not as a way to choose.
- **Do not weight members by likelihood.** With many observations the weights fall on one design.
- **Record:** the rule, the level and when it was chosen, the losses used and how they were kept apart from the
  fits and from the search.

### E2. What is resampled?

- **Resample whole blocks**: constructs, conditions, cells, chromosomes, patients. Observations within a block
  are not independent, and resampling them singly makes every interval too narrow.
- **Recommend** the block at which the held-back data will also be resampled, and compare two blockings if two
  are natural (by construct and by time point); if they give different sets, report both.
- **With fewer than about ten blocks** a resampled interval is unreliable: enumerate every resample if that is
  feasible, report the per-block values beside any interval, and use the fallback of E1 for membership.
- **Record:** the block, the number of blocks, the number of draws, the seed.

### E3. What makes two members different?

Family names from the search are labels the writers chose. They are not evidence that two designs differ.

| Option | Means | Fits when |
|---|---|---|
| a prediction signature | each design's predictions on a fixed panel of conditions, including ones never measured; designs are clustered by the largest noise-scaled difference between their signatures over the panel, with complete linkage, so that every pair inside a class agrees within the stated multiple of the noise | the campaign will choose new measurements, and the panel can be simulated |
| classes from a design's own predictions on a stated contrast | each design is run under two conditions (with and without a component, before and after a perturbation) and classed by how much its own predictions differ, with thresholds fixed in advance | the campaign asks one question of kind ("does the mechanism depend on X?") and designs answer it differently in many ways |
| structural classes | by the terms in the code | only as a description; structure and behaviour often disagree |

- **The panel or the contrast was chosen before the search** ([mechanism-campaign](mechanism-campaign.md), M7), so
  that every design reports it. Here the thresholds are set and the classes made.
- **Recommend** classes from each design's own predictions when the narrowing test asks one question; a signature
  panel when the campaign will design measurements.
- **Fix thresholds before reading held-back data**, and leave a middle class ("weak") between the two ends so
  that designs near a threshold do not decide the result.
- **The noise for a condition never measured** is taken from the measured condition nearest to it in kind and
  readout; say which. It is an assumption, and the stability check covers it.
- **Check that the classes are stable**: repeat with thresholds halved and doubled, and with the assumed noise
  halved and doubled. A grouping is a basis for narrowing only if at least nine designs in ten keep their class
  in every repeat; otherwise say so and fall back to the coarser grouping that does.
- **Check that the contrast is not a trivial covariate**: predictions that differ only because a construct is
  shorter, or a sample shallower, are not a mechanism class ([headroom-check](headroom-check.md)).
- **Record:** the panel or the contrast, the thresholds, the class of every design, the stability check.

### E4. How are nested designs and unused terms treated?

- **A design whose added term sits at its null value is its simpler parent.** Count the two as one, under the
  simpler one's name. This requires that every optional term's null value lies inside its parameter range, which
  the search skill asks of the writers. "At null" is tested, not eyeballed: refit the design with the term
  removed; if the loss changes by less than the fit noise, the term is unused.
- **A design with a parameter at a bound** is reported with that fact. If the bound is a physical limit, say what
  the limit means (a rate so fast it is effectively instant). If not, the design has not been fitted.
- **A nested variant counts as a different member only if** the extra term is away from null and changes a
  prediction on the panel or the contrast.
- **Record:** the equivalences.

### E5. What do the fit data fail to identify, in each member?

Non-identifiable designs stay in the set. But a prediction that rests on an unidentified parameter is arbitrary,
and the narrowing test must not be decided by it.

- **How to find it.** In order of cost:
  - compare the separate fits of each replicate: a parameter whose two fitted values differ widely while a
    combination of parameters agrees is not identified, and the combination is. Agreement between two fits from
    the same start proves nothing, and a real difference between preparations can look like non-identification;
  - the spread of each parameter over several starts on the same data, among fits within the fit noise of the
    best;
  - a profile of the loss along the parameter (fix it at several values, refit the rest): a flat profile is the
    direct evidence, and works without replicates.
- **Recommend** the first two for every member, and a profile for the parameters on which a held-back prediction
  depends.
- **For each member, state which held-back predictions depend on unidentified parameters.** A constant offset
  for a component that is present in every fitted sample cannot be identified from those samples, so the
  design's prediction for samples without the component is arbitrary. A term whose effect unfolds over a fitted
  time course is identified by it, and its prediction for the missing-component case is determined.
- **Record:** per member, the unidentified parameters and the predictions that depend on them. The narrowing
  protocol reads this ([narrowing-test](narrowing-test.md), N3).

### E6. How is the set ordered?

- **By simplicity**: the number of free parameters, with ties broken by the number of states or interaction
  terms. People usually publish the simplest model that fits; the report shows it for each class.
- **Not by validation score** within the set: by construction the scores are not distinguishable.
- **Record:** the order and the simplest member of each class.

### E7. How robust is the set?

- **Recompute it under the other reasonable settings**: another blocking, another confidence level, another
  shrinkage of a noise covariance. The designs present under all of them are the core.
- **Say where the reference model is**: in the set, out of it, or borderline. And say whether a design with no
  term specific to the system under study (a background-only design) is in the set; if it is, the data do not
  require the mechanism at all, which is a main result.
- **Record:** the sizes under each setting and the core.

## Checks

| Check | How | If it fails |
|---|---|---|
| membership used no held-back data | the losses come from validation conditions or cross-replicate scores only | recompute |
| the best design is not an artefact of one block | leave each block out in turn | report the range |
| classes are stable | E3's repeat | use the coarser grouping |
| equivalent designs are merged | E4 | the set's size overstates the diversity |
| the count of families is not the headline | report classes by prediction | readers will take family names as mechanisms |

## Failure modes

- **Counting families.** Forty family names can be three behaviours.
- **A behaviour descriptor that never separates designs** during the search (every design in one cell). Build the
  classes offline; do not trust the search's own grouping without looking at it.
- **Thresholds chosen after seeing the test.** The classes then follow the answer.
- **Deleting non-identifiable members.** The campaign exists to find them; record what is unidentified.
- **A set defined against the reference only.** When many designs beat the reference by a wide margin, "on par
  with the reference" admits designs far from the best; the confidence set does not.

## Worked examples

- **A binding assay with two biological replicates.** Each design was fitted to each replicate apart and scored
  on the other's observations. The confidence set held a sizeable minority of the designs, from many families,
  and was the same under two blockings. Where the reference fell, and whether a design with no term for the
  factor studied was inside, were reported as main results. Likelihood weights had collapsed onto one design and
  were not used.
- **An inducible activator.** Classes were made from each design's own predicted difference with and without the
  activation domain, with a weak class in between. Comparing the two replicate fits showed that designs with a
  fixed offset for the domain split the same total binding energy differently in each replicate, so their
  predictions without the domain were arbitrary, while a design whose domain effect built up over the fitted
  time course was identified.
- **Hypothetical: compartment models of an epidemic.** Designs are fitted to case counts in each region apart
  and scored on another region. Classes come from each design's own predicted response to a stated change in
  contact rate; a design whose reporting-rate parameter trades off against its transmission rate stays in the
  set, with its prediction for a change in testing marked as unidentified.

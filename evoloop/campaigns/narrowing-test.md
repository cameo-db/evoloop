# Narrowing: a frozen test of a set of models, read against the source

## Purpose

Take a set of models that fit equally well ([ensemble-membership](ensemble-membership.md)) and narrow it with
measurements its members disagree about. The test is planned and frozen before any held-back value is read,
run once, and then read the way the authors of the source study would read it. The protocol ends with the
measurement that would separate what is left.

It also serves a search with `model-rule-formula`, where the test is transfer to systems the search never saw.

## When to use it, and when not

| Use it when | Skip it when |
|---|---|
| held-back conditions exist, or new measurements can be made or proposed | every condition was used in fitting and no experiment will be proposed: report the set as it is |
| the result will be read by people who know the system better than you | |

## Stages

```mermaid
flowchart LR
  A[N1 kind of test] --> B[N2 can it discriminate under the source's claims]
  B --> C[N3 decisions fixed in advance]
  C --> D[N4 freeze: plan, code, checksums, dry runs]
  D --> E[N5 looks before the search ends]
  E --> E2[N6 nothing reaches the search]
  E2 --> F[run once on the final set]
  F --> G[N7 read against the source]
  G --> H[N8 analyses after the fact, each approved and dated]
  H --> I[N9 the deciding experiment]
```

## Questions

### N1. What kind of measurement narrows the set?

| Kind | Means | Fits when |
|---|---|---|
| held-back conditions already measured | conditions of a different kind from the fit data, kept out of the search | the dataset has perturbations, deletions, other doses or spacings |
| new measurements chosen for disagreement | from a menu of feasible measurements, pick those on which the classes' predictions differ most, relative to the noise and to how wrong all models are together | an experiment can be run or proposed |
| a perturbation predicted by changing one parameter | each design predicts the perturbed condition by setting the matching parameter (or input) to its perturbed value, with nothing refitted | depletion, knock-out or inhibitor data exist |
| transfer | the fitted model is applied unchanged to another system (cell type, organism, locus, patient group) | the model reads measured inputs that exist in the other system |

- **Recommend** held-back conditions when they exist; they cost nothing and can be frozen today. Offer a
  designed measurement as the campaign's last output either way (N9).
- **For chosen measurements**, rank candidates by expected pruning with an allowance for model discrepancy (the
  part of the data no member explains): without it, the ranking favours measurements where all models are wrong
  in the same way. Compare readouts as well as conditions; a distribution over molecules can separate designs
  that a mean cannot.
- **For transfer**, normalise the inputs the same way in every system (for instance to the fit system's
  distribution) and decide it before fitting: the choice can change transfer more than any design does.
- **Record:** the kind, the conditions, and for each the contrast it tests.

### N2. Can the test discriminate, given what the source claims?

Do this before freezing. For each test condition, write down:

- what the source study claims about it (with the figure or table);
- what each class of the set predicts for it;
- whether any design models the condition at all.

| Finding | Consequence |
|---|---|
| the classes predict different things and the source makes a claim | a real test |
| the source already concluded what one class predicts | the test can only replicate the source: say so in the plan; what can be new is that designs fitted without the condition predicted it |
| the source claims the condition changes nothing, and no design models it | the test cannot separate the classes: replace it, or keep it as descriptive only |
| the classes agree | no power: choose another condition |

- **Recommend** dropping or demoting any condition in the last two rows now.
- **Record:** the table.

### N3. Which decisions are fixed in advance?

Write them as rules that a script applies with no judgement:

- **the tested set**: the membership rule and level ([ensemble-membership](ensemble-membership.md), E1), applied
  to every valid design at the end of the search, with the reference model always included;
- **the classes** and their thresholds (E3);
- **the primary measurement**: one. Other test conditions are each given their own decision and named as
  secondary; the plan says which single result is the headline;
- **the comparison**: which classes are compared. With two end classes and a middle one (E3), the primary
  comparison is between the two ends and the middle class is reported beside it. With many signature classes,
  the plan names the pairs, or tests each class against the rest;
- **the statistic**: a class is represented by a member chosen in a way that cannot favour the larger class.
  Either the class's best member on the validation data (chosen before the test is read), or the best on the
  test data with the choice repeated inside every resample. The best on the test data chosen once, outside the
  resampling, is biased toward the class with more members;
- **the interval and the outcomes**: its level (recommend 95%), which blocks are resampled, how many draws, the
  seed; and the three outcomes: one class supported (the interval excludes zero on its side), the other
  supported, unresolved;
- **survivors** within each class: members whose paired loss difference from the class's representative has an
  interval that includes zero, at the same level;
- **the reference model**: compared with the best survivor;
- **what is refitted**: by default nothing. If any parameter is refitted on test data, name it;
- **secondary analyses, planned now**: leave-one-block-out; descriptive summaries of conditions that are not
  tests; and the reading analyses of N7 that can be foreseen from the table of N2 (the form the source used in
  the test condition, a cross-fit that puts the campaign on the source's footing, matched controls for treated
  samples). Planned, they are part of the frozen test; added afterwards, they are post hoc (N8);
- **the final test**, if there is a sealed set: run on the survivors only.

- **Exclude predictions that rest on unidentified parameters** (E5) from representing a class, or say in the plan
  that one member may be the only informative one in its class.
- **For a formula search** there is no set and no classes: the items tested are the leading formulas (chosen on
  validation, a number fixed in the plan) and the reference rows, and the decision per unseen system is whether
  the formula beats each reference, with its interval.
- **Record:** the plan as a file.

### N4. How is it frozen?

- **Checksums** of the plan, the scoring code, the search's fit code and the run scripts, recorded before any
  held-back value is read. The scripts verify the checksums when they run.
- **A time that someone else can vouch for**: commit the plan and the checksum file to a repository with a
  remote, or send the checksum file to the person, before the first run. A timestamp the helper wrote is not
  evidence.
- **A dry run with validation data in place of the held-back data**, through the whole path.
- **A second dry run that forces every branch**: all classes present, every outcome reachable, every secondary
  analysis producing output.
- **The plan's script is the first reader of held-back data.** It computes the test losses from the stored
  designs. If the evaluator stored such losses per design during the search
  ([mechanism-campaign](mechanism-campaign.md), M7), nobody has opened them and no table has shown them.
- **Record:** the checksum file and the dry-run outputs.

### N5. May the test be run before the search has ended?

| Option | Means |
|---|---|
| no | run once, when the budget is spent |
| yes, as dated looks | each look is run by the frozen scripts on the designs then complete, stored under its date, and counted in the report |

- **Recommend** no. If the person wants a look, it does not change the plan, and the final run on the complete
  set is the one reported.
- **If the search is ended early**, the plan's "every design at the end of the search" means the designs
  complete at that moment; say so in the report with the number.
- **A watcher that starts the test when the search ends** must tell "budget spent" from "stopped by hand"; after
  a manual stop the person starts the test.
- **Record:** every look, with its date and what it showed.

### N6. What reaches the search agents?

Nothing from held-back data, before or after a look ([mechanism-campaign](mechanism-campaign.md), M9). If the
search continues after a look, everything decided by someone who saw the look is data-dependent: a steering
note about mechanisms, a ruling on a term, a decision to stop the search. The helper writes no such note; the
person's rulings and any manual stop after a look are recorded with their time and listed in the report beside
the look.

- **Record:** who saw each look, and every decision about the search made after it.

### N7. How is the result read?

The frozen decisions are reported exactly as recorded. Then read them as the source's authors would, using the
table of N2:

- **Replication, contradiction, or no discrimination?** Say which, per measurement. A frozen label such as
  "class A supported" may be the source's own conclusion restated.
- **Is "the reference is rejected" about the source's model?** If the campaign's copy used a form the source did
  not use in that condition, the rejection is of the copy. Score the form the source did use.
- **Fit the comparison the way the source fitted it.** The source may have fitted the test condition directly;
  the campaign predicted it. A cross-fit (fit the few parameters the source fitted on one replicate of the test
  condition, score the other replicate) puts both on the same footing and shows whether the classes are still
  separated when each is allowed that fit.
- **Use matched controls.** A treated sample compared with the pooled fit data confounds the treatment with
  batch. Compare each treated sample with its own untreated control, and compare classes on the difference.
- **Translate into the source's quantities** and set them beside the source's own published values for the same
  samples.
- **Find why a class won**: which members beat the other class, and whether their advantage comes from an
  identified part of the model (E5). One design is not a class.
- **State what is not identified** by the test, even where the frozen label reads as a win.

Those foreseen in the plan (N3) are part of the frozen test. Any other that touches held-back data is an
analysis after the fact (N8).

When the reference is the person's own model, the same reading applies with their group as the source: what had
they claimed about this condition, and is the test telling them something they had not already concluded?

### N8. Which analyses after the fact are allowed?

Each one reads held-back data again, so each is the person's decision.

- **Ask for each analysis**, with what it would show and why the frozen plan did not include it.
- **Label every one** as post hoc, with its date, in the record and in the report. None replaces a frozen
  decision; they change how it is read.
- **Keep a single dated record** of them: the question, the script, the result, the checks on it.
- **Discard an estimate that proves biased**, and say that it was discarded and why.
- **Record:** the approvals.

### N9. Which measurement would decide what is left?

- **From the survivors and the unidentified parts**, name the measurement on which they differ most, give each
  class's prediction for it, and say why existing data do not contain it.
- **Recommend** the cheapest measurement of a kind already made with this system (by the source, or by the
  person's group), so that it can be run without new methods.
- **Record:** the proposal and the predictions, as numbers.

## Checks

| Check | How | If it fails |
|---|---|---|
| the freeze held | checksums verified by the scripts at run time | the run is not the frozen test; rerun from the frozen files |
| every job finished | count the unit files against the designs | rerun the missing units before deciding |
| the decision is not one block | leave each block out | report the range and the blocks that flip it |
| labels in the deposited data match the paper | compare sample names with the stored metadata for the test samples | list the mismatches in the report; use the stored values unless the person rules otherwise |
| a result near zero is called unresolved | the interval, not the sign | do not describe it as support |
| the final look and the earlier looks agree | compare decisions | report any decision that changed, and when |

## Failure modes

- **A test that could never discriminate**, discovered after it ran (N2).
- **Reporting the frozen label as the finding** when it restates the source.
- **Rejecting the campaign's copy of the published model** and reporting it as the authors' model.
- **An uncontrolled treatment comparison.** A difference against pooled data that disappears against the matched
  control.
- **A class decided by one member**, or by members whose predictions for the test are arbitrary.
- **Quiet extra looks.** Each one is a choice the reader is entitled to know about.
- **A dependent job that never starts** because the job before it was counted as failed or was requeued. Use a
  dependency that runs in either case, and check the count of outputs explicitly.

## Worked examples

- **An inducible system.** The primary test was samples lacking one component; the final test was treated
  samples. The frozen primary decision supported the class whose predictions depend on the component, and
  labelled the reference model rejected. Read against the source: the source had itself fitted those samples
  with a simpler form of its model, so the result was a replication; the campaign's copy had applied the fuller
  form to them, so the rejection was of the copy; and with a cross-fit, the source's simpler form was within
  noise of the best design, so where the component acts was not identified. What was new was narrower and
  survived: one design, fitted without those samples, predicted the values the source's own table reports for
  them, because its effect of the component built up over the fitted time course and was therefore identified.
  The final test could not discriminate (the source claims the treatment changes nothing; no design modelled
  it); against matched untreated controls there was no change, as the source says. Nothing changed between two
  dated looks and the final run. The proposed experiment was a time course without the component. The reading
  analyses were all done after the fact; they could have been planned at N2.
- **A binding assay with one kind of construct held back.** Constructs of a geometry never used in fitting were sealed.
  The final test left two regimes of one kinetic parameter unresolved. A term that looked decisive when removed
  with everything else held fixed lost about half its effect when the model was refitted without it, and the
  kinetic regime did not depend on it. The report gave both numbers.
- **Formulas over signal tracks, fitted in one cell type.** The test was the unchanged formula in other cell
  types. Normalising every input track to the fit cell type's distribution improved transfer more than any
  change of formula did. Baseline networks were compared only where the comparison was fair: on cell types
  unseen by everyone, with the fit cell type noted as unseen for the baselines and seen for the formulas.
- **Hypothetical: channel kinetics.** The frozen primary test is a voltage protocol built to stress one transition; the
  final test is recordings at another temperature, predicted by scaling rates with one stated rule and nothing
  refitted. The source fitted temperature per cell, so the reading includes a cross-fit of the scaling
  parameter.

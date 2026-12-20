# Comparing scores

Train the same model twice with different seeds and the scores differ. A search that ignores this
spends its budget chasing luck. Three mechanisms deal with it.

## Noise floor

When you set up a search you give a noise floor (`evaluation.noise`): the difference in score that
counts as no difference. You can set a small value or estimate it from a few runs
([Noise floor](noise.md)). Suppose it is 0.005.

From then on a difference smaller than 0.005 counts as no difference. A design at 0.912 does not
raise the bar of a lineage whose best is 0.910. Two designs within 0.005 of each other are tied when a parent is chosen. A lineage
that goes six local moves without gaining more than 0.005 is retired. A [supported lesson](auditing.md#evidence-for-lessons)
requires the same edit to move the objective in the same direction by more than the noise floor in
at least two different lineages. Repeated losses qualify too.

The floor is there so that one lucky score does not become a bar its lineage can never beat. It does
not decide whether a gain is real: a lineage that keeps improving has improved, and small gains count
once together they exceed the floor.

## Fitting a design again

By default every design is fitted once, and the whole budget goes to new designs. Fitting a design a
second time on a new seed shows how far its score can be trusted, but each such fit is charged like any
evaluation, so the search tries that many fewer designs. For that reason none of it happens unless you
choose it. The setup asks once, "Should any evaluations be spent on fitting a design a second time?",
and only a yes brings the four options below, each with its cost.

| Option | Setting | What it does | What it costs |
|---|---|---|---|
| Measure the noise | `evaluation.noise_fits` | The baseline is fitted this many times, and the [noise floor](noise.md) becomes the spread of its scores. | That many evaluations less one, at the start. |
| Re-fit the leader | `evaluation.recheck_every` | Every so many designs the leader is fitted again, and its score becomes the mean of its fits. | One evaluation each time: every 20 designs is about 5% of the budget. |
| Re-fit before a lineage is dropped | `evaluation.retire_recheck` | A lineage about to be retired has its best design fitted once more, and is judged again with that design at the mean of the two fits. | One evaluation for each lineage that reaches that point. |
| Re-fit the best at the end | `evaluation.final_refits` | When the budget is spent, this many of the best designs are fitted again. These are the scores to report. | That many evaluations, held back from the budget, so the search stops that much sooner. |

The first three spend evaluations during the search. The last spends them after it.

### Leader re-checks

The best of many single runs is partly the luckiest. With `evaluation.recheck_every` set, the leader is
trained again on a new seed at that interval, and its score becomes the mean of its runs. The built-in
demo sets it to 20: there a design reached 0.970, was trained again, scored 0.967, and dropped to second
place.

Earlier versions did this every 20 designs whenever `harness.level` was `full`. It is now off unless
`evaluation.recheck_every` is set.

## Periods

Some changes during a search alter what a score measures. If you lengthen training from 30 epochs to
50, a new design at 50 epochs is not comparable with an old one at 30.

So such a change starts a new *period*. The best design of each of the four leading lineages is run
again under the new setting, and those become the references. Earlier scores stay in the records and
still inform the agents' lessons, but they no longer decide which design is built on.

A new period starts when you change the training length (`evaluation.allowance`), the seed, the share
of the data used (`data.fraction`), the variables passed to your evaluator, or whether children inherit
weights. It also starts if you change the frozen code and say that the change moves scores.

Whether the references are trained again from scratch or continued from their checkpoints is set by
`evaluation.on_length_change`. Continuing is only right when the learning-rate schedule does not depend
on the length of training: a cosine schedule over 30 epochs has decayed to almost nothing by the end,
and 20 more epochs at that rate teach little.

## Stopped designs

A design stopped part way has a score for the part it ran. It is shown as provisional and is not ranked
against full-length runs ([Early stopping](early-stopping.md#stopped-designs)).

## Test set

Your evaluator can report held-out results under `diagnostics.hidden`. They are stored and written to
the study file, and never shown to an agent or used for selection. The search optimizes the validation
score; the held-out score tells you afterwards whether the gain was real.

## Settings

[`evaluation.noise`](fields.md#evaluation-noise), [`evaluation.recheck_every`](fields.md#evaluation-recheck_every), [`evaluation.allowance`](fields.md#evaluation-allowance), [`evaluation.on_length_change`](fields.md#evaluation-on_length_change),
[`evaluation.leaders_refit`](fields.md#evaluation-leaders_refit), [`evaluation.variables`](fields.md#evaluation-variables), [`data.fraction`](fields.md#data-fraction).


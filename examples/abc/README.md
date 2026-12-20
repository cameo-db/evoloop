# Rejecting duplicate Activity-by-Contact predictions

Two formulas can differ in source code yet produce identical predictions after
normalization. For example, multiplying every numerator by two cancels out when
each value is divided by its group total. This optional NumPy example checks
for that case before EvoLoop launches an evaluation.

From a source checkout, attach the guard to your configured controller before
calling `controller.run()`. Supply the same trusted parser and predictor that
your evaluator uses.

```python
from examples.abc.abc_guard import ABCGuard

guard = ABCGuard("features.npz", parse_rule, predict, controller.designer.blocks)
controller.designer.proposal_check = guard
```

The only evolving block should be `numerator`. The feature file supplies aligned
one-dimensional arrays for activity (`a`), accessibility (`dhs`), distance (`d`),
two contact estimates (`pl`, `hic`) and the normalization group (`gene`).
The guard reads only those arrays. Keep them fixed for the run.

`parse_rule(source)` should accept only a restricted formula grammar, raise
`ValueError` for invalid input and never execute proposed Python.
`predict(inputs, rule, use_hic)` returns one normalized prediction per row.
The guard compares both values of `use_hic` against pending and completed
designs in the current period. A sample match triggers a full comparison
with relative tolerance `1e-12` and zero absolute tolerance. The guard
returns a refusal reason or `None` to admit the proposal.

## Feedback after a refusal

With this guard installed, later writers can see up to six distinct rejected
variants from the current period in `rejected_proposals_to_avoid`. This also
covers a rejected alternative when a different proposal in the same reply
was evaluated. The guard reconstructs short arithmetic assignments, strips
comments and limits the explanation to duplicate predictions or an invalid
formula. Provider errors and raw replies stay out of this feedback. A slot
with no admissible option consumes no evaluation budget.

## Checking earlier runs

By default the guard checks only the current run. To prevent a new proposal
from reproducing an earlier result, first import any seeds you want to evaluate
again. Then register each earlier run with its original feature file before
asking writers for proposals.

```python
previous = "prior/runs/first"
controller.import_designs({"source": previous, "candidates": ["C3"]},
                          who="researcher", why="Evaluate the chosen seed again")
registered = guard.add_history(previous, "prior/adapter/features.npz")
```

Registration checks that all six feature arrays match in type, values and row
order. The guard recalculates predictions for completed, scored formulas with
the current parser and predictor. It stores their source and samples in memory.
Every refusal still requires a full match in both conditions. The reason
identifies the earlier run and candidate, or the local candidate for a seed
already present. Registration adds no designs or scores to the current run.
Register history again when resuming with a new controller.

### Including earlier proposals

To exclude formulas that earlier writers suggested, including alternatives
that were never selected or whose evaluation later failed, opt in when
registering a run.

```python
registered = guard.add_history(previous, "prior/adapter/features.npz", include_proposals=True)
```

The guard looks up successful writer calls in `calls.jsonl` and reads their
saved replies. It checks complete `numerator` blocks with the current parser
and predictor, skipping missing or malformed replies, edits that depend on
a parent, and invalid formulas. An invalid **scored** formula still aborts
registration of the whole run. No historical source code is executed.

The return value counts newly registered source texts. A refusal citing
`first/replies/A7.json#2` refers to the second proposal in writer reply
`A7` from run `first`. The same full comparison across both contact conditions
applies. To give scored candidates priority across multiple runs, register all
their scored histories first, then register each again with the option enabled.

Run `python -m pytest tests/test_abc_guard.py` for a synthetic example.

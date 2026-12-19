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

controller.designer.proposal_check = ABCGuard(
    "features.npz", parse_rule, predict, controller.designer.blocks
)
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

Run `python -m pytest tests/test_abc_guard.py` for a synthetic example.

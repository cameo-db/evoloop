# Start from earlier designs

A search does not have to start from your baseline alone. It can take designs from an earlier search of
your own, or from a study file in the [CAMEO](https://cameo-db.github.io) database, which holds models,
their code and their scores from other people's searches. The exchange goes both ways: every evoloop
search writes a `study.json` in the CAMEO format, so what you find can be [deposited](study.md) and used
to start someone else's search.

## Imported designs

It depends on whether its code can run in your project.

| The design comes from | What evoloop does |
|---|---|
| the same project: the same marked blocks, on the same data or on new data | Trains it here as a design of this search. Its old score is kept only as a note, because the earlier search may have trained differently. Later designs can build on it. |
| another project or dataset: its code does not have your marked blocks | Keeps it as an idea. Writers of new designs are shown its code, its score there, the data it was scored on, and that study's findings, and adapt what suits your problem into your blocks. Nothing is trained until a writer produces a design that passes the checks. |

Scores from another study are never compared with scores in yours.

## Import from a study file

Download a study's JSON from CAMEO, or use the `study.json` of any evoloop search. A link works in
place of a path.

```
evoloop import mysearch --name r1 --from-study downloads/study.json --top 5 --by "Your Name"
evoloop import mysearch --name r1 --from-study downloads/study.json --designs M12 M40 --by "Your Name"
evoloop import mysearch --name r1 --from-study downloads/study.json --top 5 --as-ideas --by "Your Name"
```

`--top N` takes the N best models of the study by its own metric. `--as-ideas` trains none of them and
shows them all to the writers. The command prints the study's data and metric, so you can see whether
its scores mean what yours do, and reports which designs were queued for training and which were kept
as ideas. The ledger records both.

## Import from an earlier run

```
evoloop import mysearch --name r2 --from-run mysearch/runs/r1 --top 5 --by "Your Name"
```

The earlier run's objective determines which designs rank highest for `--top`. A search that
minimized loss supplies its lowest-loss designs even when the new search maximizes a score.
To request particular designs, use `--designs C2 C7`. An explicitly chosen design can lack a
full score in the source run. Only its evaluation here can put it on the new leaderboard.

An imported design uses one evaluation when fitted in full. It also counts as the first attempt in
its lineage's protected trial. With a budget of 100, a trained baseline and five successful imports
leave 94 full evaluations. Rechecks of the same design do not count as additional trial attempts.
The writer uses `variation.proposals_per_slot` during protected trials too.

You can give `controller.designer.proposal_check` a callable that accepts `(blocks, view)`.
Return `None` to accept a design or a reason string to refuse it. EvoLoop applies the same check
to imports and writer proposals before queuing them. The baseline and deliberate refits bypass it.

A check can optionally implement `refusal_feedback(blocks, reason)` to share a safe summary with
later writers. Return `None` to omit feedback or a dictionary with `blocks` and `reason`. The check
receives its own summaries again when EvoLoop prepares a writer request, so it should accept its
sanitized output and discard malformed entries. Keep private diagnostics out of these summaries.

Without this hook, EvoLoop still reports exact copies to later writers. It saves only the
matching candidate ID and checks the recorded design again before showing its ID and any
small blocks open to the current request. If the current parent differs in fixed blocks, reusing
the editable blocks would make a new design and the warning is omitted. The prompt includes at
most six recent entries.

## Trained weights

Importing brings in a design's code, and it is trained from the start. To have each new design begin
from its parent's trained weights instead, set `evaluation.inherit_weights: true`; your evaluator then
receives the parent's checkpoint folder as `EVO_PARENT_CHECKPOINT_DIR`.
[Evaluator interface](project-contract.md).

## Limits

- An import is a request to a run, so the run must exist: start it, then import. Imported designs are
  trained ahead of the schedule's own.
- A study's code is used as it is written in the file. Read what you import, as you would any code you
  did not write.

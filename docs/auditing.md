# Audit the agents

Agents cost money, and it is fair to ask whether each one earns it. evoloop keeps what each agent said
and what happened afterwards, so you can check.

For example, a writer proposing an edit also states what it expects: a gain of 0.8 noise floors, with a
40% chance of beating the parent. The design is trained and scores 0.003 below its parent. Both the
forecast and the outcome are recorded. Over a hundred designs, the report can say how often the writer
called the direction right and whether its confident forecasts gained more than its doubtful ones.

There are three levels of checking. The first two cost nothing.

## Call records

`calls.jsonl` has one line for every agent call: which role, what it was shown, which of your notes it
saw, its reasoning in a few sentences, its cost and how long it took. The full reply, including the code
of proposals that were not chosen, is in `replies/`.

## Evidence for lessons

The analyst sees small saved designs from the current batch, its parents and comparisons,
then the leaderboard, within a shared size limit. Only open blocks are included.
When a design is too large or unavailable, the analyst sees any writer description marked as
unverified. A writer can describe a draft that differs from the design actually evaluated.
Writers see the supplied parent and inspiration blocks without a competing description.
For short single-parent comparisons, the analyst can also see a diff of the displayed blocks.
The prompt asks whether reverting the proposed edit alone would reproduce the cited comparator.
This prompt helps with interpretation. The code checks support independently.
The strategist sees leading scores with any writer descriptions marked as unverified.

The analyst can select an observation as `supported` when the same alternative scores better
in at least two lineages. The loop compares each child with its direct parent
using their saved designs and individual scores. It matches an exact replacement of one block,
a change to one setting, or the same literal edit within a block. All comparable pairs must
exceed the noise floor. A contrary result or a tie prevents support, even in an earlier batch.

For example, two different functions might both change `width = 4` to `width = 8`.
The loop checks that the text occurs once in each version and that replacing it reproduces
the entire child exactly. It includes nearby identifiers in the match. For Python files
it checks the assignment target, enclosing field, call and argument position. Differences in Python comments
or formatting alone cannot establish separate backgrounds. For other syntax it requires
matching tokens before the fragment. Competing spellings of an edit that differ only in
spacing leave the observation tentative. The loop also checks for conflicting edits after
normalizing the surrounding code. A match found only after normalization can veto support.

When a short Python block changes one top-level assignment, the loop can also recognize the same
operation applied to different expressions. Unchanged statements can surround the assignment.
For example, changing both `score = x + y` and `score = max(a, b)`
to divide their whole values by `cost` gives the comparison `score = prior_value / cost`.
The original expression must occur exactly once, unchanged, as a direct operand of a binary
operation or the sole argument of a call. The assignment target and the operation must match.

A gain going from 4 to 8 and a loss going from 8 to 4 both favor 8. For such comparisons,
`reversed` marks pairs that ran in the opposite direction to the first. The parent and child
IDs, scores and gain always describe the edit as it ran.

The comparisons use distinct designs evaluated in full here in the current period. The seed, budget,
data fraction, evaluation variables, frozen code, adapter and command must be recorded and match.
Runs with inherited checkpoints, baselines, imports, repeat fits and crossovers cannot count as replications.
The analyst sees older results and partial scores marked as noncomparable. Cached scores are labeled.
Each pair shows its scores and signed gain. A positive gain means better even for a metric being minimized.
For support it must copy the measured observation and cite every run in the comparisons.
If any citation is missing, malformed or outside the runs shown to the analyst, the entire
lesson stays in the raw reply and is withheld from subsequent agents.
When the analyst selects the same supported edit again with more evidence, agents and the
study see the latest verified version once. The original records remain in the log.
Explanations and broader claims stay `tentative`. Replication within a search cannot establish
causation or predict how the change will perform on new data.

`knowledge.jsonl` keeps the original judgement and the paired evidence. Agents, reports and study
exports recheck support as new results arrive. Older lessons without paired evidence count as
tentative, and only supported observations appear as study findings.

## Scorecard

Every report includes figures worked out from those records:

| For | The report shows |
|---|---|
| each role | calls, dollars, seconds, failed calls |
| the writer's forecasts | direction accuracy, mean predicted and observed gains, and rank correlation of the [forecast score](moves.md#multiple-proposals-per-slot) before the novelty bonus with observed gain |
| each kind of move | how many were made, how many failed, how often one raised the best score |
| new designs, crossover, local moves | how much of the rise in the best score each is credited with |
| the coordinator, if an agent chooses each move | how often it departed from what the schedule alone would have chosen |
| your notes | how many calls were shown each one, and how many said they followed it |

The scorecard compares what a role said with what happened. It cannot tell you what the search would
have done without that role. For that, run part of a search with the role switched off
(`harness.level`, `harness.coordinator`) and compare; at a small budget the comparison will be noisy.

## Reviews

A review is a written assessment of each role by another agent, the assessor. It costs one agent call
per role.

`audit.reviews` sets when reviews happen: `none`, `end`, `halfway` (at 50% of the budget and the end),
`thirds`, `quarterly`, `on_demand`, or a list of points such as `[0.1, 0.4]`. To ask for one now:

```
evoloop review mysearch --name r1 --by "Your Name"
evoloop review mysearch --name r1 --roles writer --by "Your Name"
```

Each review gives an assessment, strengths, weaknesses and suggestions. A suggestion is a specific
change to a role's instructions or to what it is shown, with the scorecard figure it is meant to move.
Reviews appear in the report and in `reviews.jsonl`.

A review does not change the search. To act on a suggestion, pass it to the agents as a note and say
which review it came from:

```
evoloop note mysearch --name r1 "State the parameter count of every proposal." --roles writer --from-review V3 --by "Your Name"
```

The next review of that role is shown the notes adopted from earlier reviews, so it can say whether
they worked.

## Changing a role's model

```
evoloop set mysearch --name r1 'agents.models={"writer": "claude-sonnet-5-5"}' --by "Your Name"
```

The change is recorded with the evaluation it took effect at, so the scorecard before and after can be
compared. [Models and prices](models.md) lists the models; [Budget and cost](cost.md) covers the spend
cap.

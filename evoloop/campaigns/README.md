# Campaign protocols

A skill (`evoloop/skills/`) guides the agents inside one search. A campaign protocol guides you, the agent helping a
person, through several searches and the work between them: making each training run cheaper during a search,
retraining the best designs in full, building an ensemble, storing its outputs, distilling students,
fine-tuning, and the final benchmark; or, for mechanistic models, measuring headroom, choosing the score, building
the set of models the data allow and narrowing it with a frozen test. evoloop runs each search; the protocol says
what happens before, between and after them, and which choices belong to the person.

| Protocol | Use it when the person wants | Calls |
|---|---|---|
| [full-pipeline](full-pipeline.md) | to go from a dataset to a final model, a model under a hard limit, or a family of models, in several stages | downsample-model-search, ensemble-distill, and the skills |
| [downsample-model-search](downsample-model-search.md) | a search that is too expensive at full cost per design: search on a fraction of the data or a shorter schedule, then retrain the best designs in full | any search skill |
| [ensemble-distill](ensemble-distill.md) | a fast model, or models at several speeds, that keep the accuracy of an ensemble | downsample-model-search, `model-distillation`, `distillation-frontier`, `model-finetuning-replay` |
| [mechanism-campaign](mechanism-campaign.md) | the set of mechanistic models (biophysical, kinetic, rule-based) that fit as well as a published one, narrowed by a test planned in advance | the four below, `model-mechanism-ensemble` |
| [headroom-check](headroom-check.md) | to know, before a mechanistic search, whether there is reproducible signal the reference model misses | no search |
| [observation-model](observation-model.md) | to choose what a mechanistic model is scored on: summaries, raw observations through a model of the assay, or features | no search |
| [ensemble-membership](ensemble-membership.md) | to decide, after such a search, which models the data allow and which of them differ | no search |
| [narrowing-test](narrowing-test.md) | to narrow a set of models with a test frozen in advance, read against the source study (after a search with `model-mechanism-ensemble` or `model-rule-formula`) | no search |

## A protocol is a menu

Every stage of a protocol is optional except the final evaluation of [full-pipeline](full-pipeline.md), whose
report is always written (its parts, such as a speed benchmark or a published model's row, are chosen in it).
Each stage says when to skip it. Nothing in a protocol is a default the person did not choose: the data fraction,
how many designs to retrain, the ensemble's size and how it is combined, the speed bands, the augmentation, the
finalists. Each is a question you put to the person, with your recommendation, the rule it comes from, and what
it costs in their compute and money. Worked examples describe what happened in earlier campaigns, or what would
happen in a hypothetical one; they illustrate the rules and are never starting values.

How many questions a campaign asks depends on the stages kept: a campaign of one search on a fraction of the data
asks the campaign questions and a few of the search's; one with an ensemble, students across speeds and a
fine-tune asks several times as many. Ask a stage's questions when the stage starts, not all at the beginning,
except the campaign questions, which shape the budget.

## How to work through a protocol

1. **Read the protocol and the person's material first**: their code, data loader, any published model, the
   machine (`evoloop site`). Measure what the rules need before asking: the time and memory of one training run
   of their baseline in full, the size of the training set, a prediction time per example.
2. **Ask the questions one at a time**, exactly as `AGENTS.md` says for a brief: say where they are ("Campaign
   question 3 of 11, Data"), give the options as choices with the recommended one first and its reason and cost,
   and record what they say. Ask only the questions of the stages they keep.
3. **Record every decision** in `campaign.yaml` at the campaign's root folder (below). Never write a decision
   the person has not seen.
4. **Each search in the campaign is still set up with `evoloop brief DIR --next`**. Where a campaign decision
   answers a brief question, pass it as a suggestion (`--suggest data.fraction=... --because "campaign decision
   teachers.D2"`); the person still sees the question, and usually answers it with one word.
5. **Between stages, do the glue work the protocol lists and run its checks** before starting the next stage. Tell
   the person what each check found. A failed check is a question for them, not something to repair silently.
6. **Ask again when the facts change.** A decision made on an estimate (a fraction, a pool size, a number of
   bands) is re-opened when the measured cost or result differs from the estimate enough to change the
   recommendation. Say what changed and put the question again.

## The campaign record

Keep one plain file, `campaign.yaml`, at the root of the campaign folder (the folder that holds the search
folders). It is for the person and for any agent that picks the campaign up later.

A protocol can be used more than once in a campaign (a downsampled search for teachers and another for students),
so every decision id is prefixed by the stage instance: `teachers.D2`, `students.D2`, `campaign.P5`.

```yaml
campaign: short name
goal: the person's words
stages: [teachers, ensemble, students, final]       # the stage instances they kept, in order
instances:                                          # which protocol each instance follows
  teachers: downsample-model-search
  ensemble: ensemble-distill
  students: downsample-model-search
  final: full-pipeline
decisions:
  - id: teachers.D2
    question: How should each design's training be made cheaper during the search?
    options: ["half of the training data", "a quarter of it", "all of it, full schedule"]
    suggested: "half of the training data"
    reason: an average design costs about 6 compute-hours in full; 120 designs would need 720 against a budget of 300
    answer: "half of the training data"
    by: Their Name
    date: 2026-12-04
artifacts:                     # what each stage produced and where, so the next stage can find it
  campaign:   {split: ..., split_checksum: ..., deployment_target: ...}
  teachers:   {subset_index: ..., subset_checksum: ..., search: ..., leaderboard_snapshot: ..., retrained: ..., results_table: ...}
  ensemble:   {members: ..., combination: ..., cache: ..., cache_manifest: ..., pool: ..., pool_manifest: ...}
  students:   {searches: ..., finalists: ..., retrained: ...}
  finetune:   {search: ..., models: ...}
  final:      {benchmark: ..., table: ..., report: ..., test_revealed: ...}
checks:                        # what each check found
  - {id: teachers.rank_check, result: "Spearman 0.91 over 12 designs"}
```

A mechanism campaign keeps the same file with its own stage instances (`headroom`, `score`, `mechanism`,
`set`, `narrowing`) and artifacts: the role of every sample with a checksum, the frozen evaluator's checksums,
the reference rows, the set and its classes, the frozen plan and its checksum file, each dated look, and the
record of analyses done after the test.

Site details (queue names, accounts, the rules of a particular cluster or cloud) do not belong in a protocol; they
live in the site file (`evoloop site`) and its rules.

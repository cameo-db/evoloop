# Campaign recipes

A skill (`evoloop/skills/`) guides the agents inside one search. A campaign recipe guides you, the agent helping a
person, through several searches and the work between them: drawing a subset of the data, retraining the best
designs on all of it, building an ensemble, caching its outputs, distilling students, fine-tuning, and the final
benchmark. evoloop runs each search; the recipe says what happens before, between and after them, and which
choices belong to the person.

| Recipe | Use it when the person wants | Calls |
|---|---|---|
| [full-pipeline](full-pipeline.md) | to go from a dataset to a final model, or a family of models, in several stages | the other two, and the skills |
| [downsample-model-search](downsample-model-search.md) | a search that is too expensive on all the data: search on a fraction, then retrain the best designs on all of it | any search skill |
| [ensemble-distill](ensemble-distill.md) | a fast model, or models at several speeds, that keep the accuracy of an ensemble | downsample-model-search, `model-distillation`, `distillation-frontier`, `model-finetuning-replay` |

## A recipe is a menu

Every stage of a recipe is optional, and each says when to skip it. Nothing in a recipe is a default the person
did not choose: the data fraction, how many designs to retrain, the ensemble's size, the speed bands, the
augmentation, the finalists. Each is a question you put to the person, with your recommendation, the rule it
comes from, and what it costs in their compute and money. The numbers quoted from earlier campaigns are worked
examples of the rules, from the kind of data named beside them; they are not starting values.

## How to work through a recipe

1. **Read the recipe and the person's material first**: their code, data loader, any published model, the
   machine (`evoloop site`). Measure what the rules need before asking: the time and memory of one training run
   of their baseline on all the data, the size of the training set, an inference time per example.
2. **Ask the campaign's questions one at a time**, exactly as `AGENTS.md` says for a brief: say where they are
   ("Campaign question 3 of 9, Data"), give the options as choices with the recommended one first and its reason
   and cost, and record what they say. Ask only the questions of the stages they keep.
3. **Record every decision** in `campaign.yaml` at the campaign's root folder (below). Never write a decision
   the person has not seen.
4. **Each search in the campaign is still set up with `evoloop brief DIR --next`**. Where a campaign decision
   answers a brief question, pass it as a suggestion (`--suggest data.fraction=... --because "campaign decision
   D2"`); the person still sees the question, and usually answers it with one word.
5. **Between stages, do the glue work the recipe lists and run its checks** before starting the next stage. Tell
   the person what each check found. A failed check is a question for them, not something to repair silently.
6. **Ask again when the facts change.** A decision made on a pilot estimate (a fraction, a pool size, a number
   of bands) is re-opened when the measured cost or result differs from the estimate enough to change the
   recommendation. Say what changed and put the question again.

## The campaign record

Keep one plain file, `campaign.yaml`, at the root of the campaign folder (the folder that holds the search
folders). It is for the person and for any agent that picks the campaign up later.

```yaml
campaign: short name
goal: the person's words
stages: [downsample-model-search, ensemble-distill, final-evaluation]   # the ones they kept, in order
decisions:
  - id: D2
    stage: downsample-model-search
    question: What share of the training data should the search use?
    options: ["0.25", "0.5", "all of it"]
    suggested: "0.5"
    reason: one full-data run is 6 GPU-h; 120 designs at full data would need 720 GPU-h against a budget of 300
    answer: "0.5"
    by: Their Name
    date: 2026-12-04
artifacts:          # what each stage produced and where, so the next stage can find it
  subset_index: data/subset_f0.5_seed1.npy
  search: teachers/runs/r1
  retrained: teachers/full/
checks:             # what each check found
  - {stage: downsample-model-search, check: rank agreement, result: "Spearman 0.91 over 12 designs"}
```

Site details (queue names, accounts, the rules of a particular cluster) do not belong in a recipe; they live in
the site file (`evoloop site`) and its rules.

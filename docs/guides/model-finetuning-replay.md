# Specialise a trained model without forgetting

Skill `model-finetuning-replay`. Take a model trained on broad data and fine-tune it on a narrower part that matters most, with replay of the broad data so it keeps its general ability. Searches the recipe (what trains, the rates, what is replayed and how strongly), not the architecture.

File: [`evoloop/skills/model-finetuning-replay/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-finetuning-replay/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-finetuning-replay/skill.yaml)). A search copies this file to `mysearch/skills/model-finetuning-replay/skill.yaml` when you choose the skill, and reads that copy. [Edit it during setup](../skills.md).

## When to use

You trained a model on all the data and want it better on a part of it that matters more (cell type-specific peaks, a hard class, a new condition or assay added to the model), without giving up what it does on the rest. The broad data is still available to replay. For adapting a foundation model to a small new task, use model-finetuning; for a fixed architecture trained from scratch, model-training-recipe.

## Usage

[Use this skill in setup](../setting-up.md#3-answer-the-setup-questions) · [Combine it with another skill](../skills.md#combining-skills) · <a href="../../which-search/?goal=model-finetuning-replay&run=refine#preview-a-search">Preview the resulting search</a>

In setup, name it at the skill question. Or put these lines in `brief.yaml`; the budget and any limits or ranges are placeholders.

```yaml
run:
  skill: model-finetuning-replay
  type: refine
budget:
  evaluations: 40
```

## Settings

A skill's settings override the run type's and the autonomy level's. Settings in your brief override the skill's.

| Setting | Value |
|---|---|
| [`schedule.local_mix`](../fields.md#schedule-local_mix) | `{ablation: 0.15, edit: 0.35, settings: 0.5}` |
| [`schedule.novelty`](../fields.md#schedule-novelty) | `0.25` |
| [`space.preset`](../fields.md#space-preset) | `custom` |
| [`space.roles`](../fields.md#space-roles) | `{augmentation: open, loss: open, optimizer: open, recipe: open, schedule: open, training: open}` |

## Agent guidance

This text is added to every call to the role named. It is taken from the skill's file.

=== "Every role"

    This search fine-tunes a model that was trained on broad data, on a narrower set that is a part of it or close
    to it. The danger is forgetting: fitting the narrow set pulls the model away from what it did well on the
    rest. The score combines the narrow task and the broad one, so a design that gains on the first and loses on
    the second may score no better than the model it started from. The model's architecture does not change; its
    training recipe does.

=== "Writer"

    What moves the result, roughly in order:

    - replay: mix broad examples into every step (in one campaign, 32 broad examples beside 64 narrow ones per
      batch). Fit them to their measured targets, or to the outputs of a frozen copy of the starting model
      (learning without forgetting), or to a teacher's stored outputs if one exists. Each anchors differently:
      the frozen copy keeps the model where it was, a teacher can pull it further.
    - the replay weight over time: a weight that starts high and decays to a floor (for example
      max(0.1, 1 - 0.3 x (epoch - 1))) lets the model move toward the narrow set early and keeps it anchored
      later. A floor of zero usually forgets by the end.
    - the loss on the narrow set: one that matches what is scored there (for example a per-class correlation
      loss when the score is a per-class correlation), added to the model's own loss.
    - what trains and at what rate: a low learning rate with a short warm-up; freezing the early layers, or
      training a new head first with the body frozen and then unfreezing at a lower rate (two phases).
    - augmentation of the narrow set, if labelled consistently with the rest of the training.
    - how long: keep the best checkpoint and count the starting model as epoch 0, so that a fine-tune that never
      beats it keeps the original weights.

    One change per design; the replay set-up and the learning rate interact, so re-set one when changing the other.

=== "Analyst"

    Report every design's change from the starting model on the narrow task and on the broad one separately, and
    say which recipe parts bought narrow gains and which cost broad accuracy. Name designs that gained by
    forgetting.

=== "Strategist"

    Once a recipe holds the broad score and gains on the narrow one, it often transfers to other models of the
    same family; say so, so it can be applied to them without a new search.

The writer and the analyst are also given these rules:

| If the results show | Then |
|---|---|
| the narrow-task score rises and the broad one falls | it is forgetting: add replay, raise its weight or its floor, or replay to a frozen copy of the starting model |
| the broad score holds and the narrow one does not move | the anchor is too strong: lower the replay floor or its weight early, or raise the learning rate a little |
| the best epoch is epoch 0 or 1 for most designs | the starting model is already near what this data can teach (common for students distilled from fine-tuned teachers, or models already trained on the narrow set): small gains are the ceiling; prefer the simplest recipe that holds the broad score |
| small models lose more broad accuracy than large ones under the same recipe | small models have less room to hold both: give them a higher replay floor or a lower learning rate |
| the score swings from epoch to epoch | the learning rate is too high for fine-tuning: lower it, lengthen the warm-up, or clip gradients harder |

And the writer is told, in the first half of the budget: "Establish the starting model as the reference, then compare plain fine-tuning with replay to measured targets and replay to a frozen copy of the starting model." In the second half: "Tune the replay weight schedule, the learning rate and what trains for the best set-up."

## Evaluator requirements

- load the starting weights from a fixed path outside base/, and keep a frozen copy for replay targets if the recipe may use one
- give the training script the narrow set and access to the broad training data (or a fixed sample of it), plus a teacher's stored outputs if they exist
- mark the replay set-up, the losses, what is frozen and the optimizer settings as open recipe blocks; leave the model's definition closed
- report the narrow-task and broad-task validation scores separately under diagnostics, beside the combined score, and count the starting model as epoch 0
- A leaderboard row for starting model, added with `evoloop reference`. The report warns if it is missing.
- A leaderboard row for plain fine-tuning without replay, added with `evoloop reference`. The report warns if it is missing.

[Write the evaluator](../evaluator.md) · [Evaluator interface](../project-contract.md)

## Reading the results

Compare every design with the starting model, on the narrow task and on the broad one separately: the narrow gain is what fine-tuning bought and a broad loss is what it cost. Compare with plain fine-tuning without replay to see what replay was worth. A recipe that never beats epoch 0 had nothing to add to that model.

## Rationale

Fine-tuning on the part of the data that matters most raises the score there, and on its own it trades away the broad ability the model was trained for. Replaying broad examples, fitted to their targets or to a frozen copy of the model, keeps that ability, and how much to replay and how it decays are the choices that decide the balance. So the architecture is fixed and the recipe, with replay at its centre, is searched.

## Related skills

| If | Use |
|---|---|
| you are adapting a foundation model to a small new task | [`model-finetuning`](model-finetuning.md) |
| there is no starting model to keep | [`model-training-recipe`](model-training-recipe.md) |

Can be combined with [`model-training-recipe`](model-training-recipe.md), [`model-distillation`](model-distillation.md): `run.skill: [model-finetuning-replay, model-training-recipe]`.

## Skill file

[`evoloop/skills/model-finetuning-replay/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-finetuning-replay/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-finetuning-replay/skill.yaml))

```yaml
name: model-finetuning-replay
title: Specialise a trained model without losing what it knew
summary: Take a model trained on broad data and fine-tune it on a narrower part that matters most, with replay of the broad data so it keeps its general ability. Searches the recipe (what trains, the rates, what is replayed and how strongly), not the architecture.
domain: model
objective: a better score on the narrow task while the broad score is kept
tags: [finetuning, replay, forgetting, continual, two-stage, specialisation, distillation]
version: 1
authors: [evoloop]
when: >
  You trained a model on all the data and want it better on a part of it that matters more (cell type-specific
  peaks, a hard class, a new condition or assay added to the model), without giving up what it does on the rest.
  The broad data is still available to replay. For adapting a foundation model to a small new task, use
  model-finetuning; for a fixed architecture trained from scratch, model-training-recipe.
settings:
  space:
    preset: custom
    roles: {loss: open, optimizer: open, schedule: open, augmentation: open, training: open, recipe: open}
  schedule:
    novelty: 0.25
    local_mix: {edit: 0.35, settings: 0.5, ablation: 0.15}
guidance:
  all: |
    This search fine-tunes a model that was trained on broad data, on a narrower set that is a part of it or close
    to it. The danger is forgetting: fitting the narrow set pulls the model away from what it did well on the
    rest. The score combines the narrow task and the broad one, so a design that gains on the first and loses on
    the second may score no better than the model it started from. The model's architecture does not change; its
    training recipe does.
  writer: |
    What moves the result, roughly in order:
    - replay: mix broad examples into every step (in one campaign, 32 broad examples beside 64 narrow ones per
      batch). Fit them to their measured targets, or to the outputs of a frozen copy of the starting model
      (learning without forgetting), or to a teacher's stored outputs if one exists. Each anchors differently:
      the frozen copy keeps the model where it was, a teacher can pull it further.
    - the replay weight over time: a weight that starts high and decays to a floor (for example
      max(0.1, 1 - 0.3 x (epoch - 1))) lets the model move toward the narrow set early and keeps it anchored
      later. A floor of zero usually forgets by the end.
    - the loss on the narrow set: one that matches what is scored there (for example a per-class correlation
      loss when the score is a per-class correlation), added to the model's own loss.
    - what trains and at what rate: a low learning rate with a short warm-up; freezing the early layers, or
      training a new head first with the body frozen and then unfreezing at a lower rate (two phases).
    - augmentation of the narrow set, if labelled consistently with the rest of the training.
    - how long: keep the best checkpoint and count the starting model as epoch 0, so that a fine-tune that never
      beats it keeps the original weights.
    One change per design; the replay set-up and the learning rate interact, so re-set one when changing the other.
  analyst: |
    Report every design's change from the starting model on the narrow task and on the broad one separately, and
    say which recipe parts bought narrow gains and which cost broad accuracy. Name designs that gained by
    forgetting.
  strategist: |
    Once a recipe holds the broad score and gains on the narrow one, it often transfers to other models of the
    same family; say so, so it can be applied to them without a new search.
diagnose:
  - see: "the narrow-task score rises and the broad one falls"
    do: "it is forgetting: add replay, raise its weight or its floor, or replay to a frozen copy of the starting model"
  - see: "the broad score holds and the narrow one does not move"
    do: "the anchor is too strong: lower the replay floor or its weight early, or raise the learning rate a little"
  - see: "the best epoch is epoch 0 or 1 for most designs"
    do: "the starting model is already near what this data can teach (common for students distilled from fine-tuned teachers, or models already trained on the narrow set): small gains are the ceiling; prefer the simplest recipe that holds the broad score"
  - see: "small models lose more broad accuracy than large ones under the same recipe"
    do: "small models have less room to hold both: give them a higher replay floor or a lower learning rate"
  - see: "the score swings from epoch to epoch"
    do: "the learning rate is too high for fine-tuning: lower it, lengthen the warm-up, or clip gradients harder"
stages:
  early: "Establish the starting model as the reference, then compare plain fine-tuning with replay to measured targets and replay to a frozen copy of the starting model."
  late: "Tune the replay weight schedule, the learning rate and what trains for the best set-up."
needs:
  adapter:
    - "load the starting weights from a fixed path outside base/, and keep a frozen copy for replay targets if the recipe may use one"
    - "give the training script the narrow set and access to the broad training data (or a fixed sample of it), plus a teacher's stored outputs if they exist"
    - "mark the replay set-up, the losses, what is frozen and the optimizer settings as open recipe blocks; leave the model's definition closed"
    - "report the narrow-task and broad-task validation scores separately under diagnostics, beside the combined score, and count the starting model as epoch 0"
  figures: []
  references: ["starting model", "plain fine-tuning without replay"]
combines: [model-training-recipe, model-distillation]
conflicts: [settings-tuning, model-finetuning]
goal: Specialise a trained model without forgetting
start:
  run_type: refine
  evaluations: 40
why: >
  Fine-tuning on the part of the data that matters most raises the score there, and on its own it trades away the
  broad ability the model was trained for. Replaying broad examples, fitted to their targets or to a frozen copy
  of the model, keeps that ability, and how much to replay and how it decays are the choices that decide the
  balance. So the architecture is fixed and the recipe, with replay at its centre, is searched.
reading: >
  Compare every design with the starting model, on the narrow task and on the broad one separately: the narrow
  gain is what fine-tuning bought and a broad loss is what it cost. Compare with plain fine-tuning without replay
  to see what replay was worth. A recipe that never beats epoch 0 had nothing to add to that model.
instead:
  - if: you are adapting a foundation model to a small new task
    use: model-finetuning
  - if: there is no starting model to keep
    use: model-training-recipe
```

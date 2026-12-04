# Distil an ensemble into students across speeds

Skill `distillation-frontier`. Distil a teacher, usually an ensemble, into students spread from the teachers' own speed to many times faster, so that the result is a trade-off curve of accuracy against inference speed. One search per speed band; students are scored on the measured validation data.

File: [`evoloop/skills/distillation-frontier/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/distillation-frontier/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/distillation-frontier/skill.yaml)). A search copies this file to `mysearch/skills/distillation-frontier/skill.yaml` when you choose the skill, and reads that copy. [Edit it during setup](../skills.md).

## When to use

You have an accurate but slow teacher (typically an ensemble of models retrained on all the data) and want to know what accuracy each inference budget buys: a student as accurate as the teachers, one as fast as a published model, and ones much faster. For one cheaper student at a fixed speed use model-distillation; for a family across sizes without a teacher, model-size-frontier.

## Usage

[Use this skill in setup](../setting-up.md#3-answer-the-setup-questions) · [Combine it with another skill](../skills.md#combining-skills) · <a href="../../which-search/?goal=distillation-frontier&run=explore_then_exploit#preview-a-search">Preview the resulting search</a>

In setup, name it at the skill question. Or put these lines in `brief.yaml`; the budget and any limits or ranges are placeholders.

```yaml
run:
  skill: distillation-frontier
  type: explore_then_exploit
budget:
  evaluations: 50
```

## Settings

A skill's settings override the run type's and the autonomy level's. Settings in your brief override the skill's.

| Setting | Value |
|---|---|
| [`report.columns`](../fields.md#report-columns) | `[speed]` |
| [`space.preset`](../fields.md#space-preset) | `architecture_and_recipe` |
| [`variation.approach_seeds`](../fields.md#variation-approach_seeds) | 1. Find a recipe that works for students of this band's speed before varying the architecture: the mix of measured and teacher targets, the use of the ensemble's spread, the schedule.<br>2. Use the band's whole range: a student at the slow edge of a band can be more accurate than one at the fast edge, and the band is judged by its best.<br>3. Choose operators for the hardware's speed, not for parameter count: measured time per input is what places a student in a band. |
| [`variation.approaches`](../fields.md#variation-approaches) | `fixed` |

## Agent guidance

This text is added to every call to the role named. It is taken from the skill's file.

=== "Every role"

    This search is one of several, one per band of inference speed, together mapping accuracy against speed. Each
    student is a single network trained against an ensemble's outputs and the measured targets, and must run
    inside its band's speed range, measured against a fixed reference network on one kind of GPU. The score is the
    student's accuracy on the measured validation data, not its agreement with the ensemble: the ensemble's
    outputs are a training signal. A student that beats every single member of the ensemble is expected, not
    suspicious; one that beats the ensemble itself should be checked for leakage.

=== "Writer"

    What moves a student, roughly in order:

    - the targets: the ensemble's mean in place of, or mixed with, the measured targets, and its spread (the
      variance across members) to weight or to predict. Mixing weights and annealing them are recipe choices.
    - fitting the band: decide the speed you aim for inside the band first, then spend it. At the fast end, cheap
      operators, early downsampling and shallow widths; at the slow end, depth and width where the errors say
      capacity is missing. A design outside the band is rejected before it trains.
    - the schedule: students want longer training and less regularization than their teachers had, because the
      ensemble's targets are smoother than the data.
    - augmentation: only in the form the task description provides. A search over many students is commonly run
      without teacher-labelled augmentation, which is costly to label, and the chosen students retrained with it
      on all the data; do not add live teacher calls the task does not provide.

    Do not shrink one teacher's architecture as the only idea: the best shape at one speed is often a different
    one at another. In `predicted_effect`, state the speed you expect in the band's units as well as the score.

=== "Analyst"

    Describe where in the band the best students sit and what speed buys within it. Separate recipe lessons from
    architecture lessons. Report each leader's gap to the best single teacher and to the ensemble, and its
    second metric if the task names one. Note students that lead on the score and fall on a second metric the
    task cares about.

=== "Strategist"

    Keep the recipe share high while recipe moves still gain. When designs crowd the cheap edge of the band, ask
    for designs at the slow edge, where the band's extra accuracy is.

The writer and the analyst are also given these rules:

| If the results show | Then |
|---|---|
| most designs are rejected for speed | the speed reference or its precision is off, or the writers misjudge cost: check the reference's timing, then aim designs at the band's middle |
| students plateau at the accuracy of a single teacher trained on the same amount of data | the ensemble's extra is not reaching the student: raise the weight of its targets, use its spread, or expect the gain only after retraining on all the data with teacher-labelled augmentation |
| a student leads on the score and falls well behind on a second metric the task names | it is exploiting the main metric; prefer designs that hold both, and flag it for the person's choice of finalists |
| students in the slowest band are no better than those in the band above | the extra capacity is not being used: lengthen training, or the data size is the limit at this fraction |
| some teacher labels are not finite | a member overflowed: drop those rows from the loss and report how many |

And the writer is told, in the first half of the budget: "Fit one or two student shapes to the band and find a recipe that works for them." In the second half: "Vary the shape around the best students, toward both edges of the band, keeping the recipe."

## Evaluator requirements

- store the ensemble's outputs (mean and variance across members) for every measured training input once, before the search; a student's job should not run the teachers unless live teacher-labelled augmentation is chosen
- time every student's inference in its job: one GPU type, a fixed batch, the precision of use, interleaved with a fixed reference network (for example a published model's architecture), and report the ratio to the reference; time the reference in its own fastest precision
- set each band's speed edges as limits, checked in the quick check, so a student outside the band costs seconds; how many bands, their edges, and the students per band are the person's choices
- score on the measured validation targets; report agreement with the ensemble (fidelity) only under diagnostics
- drop training rows whose stored teacher labels are not finite, and report the count
- the data fraction the search uses, whether teacher-labelled augmentation is used in the search or only when retraining finalists (none, a stored pool labelled once, or live labelling by a few members per batch), and how finalists are chosen per band are the person's choices: state the measured cost of each option
- A leaderboard row for ensemble, added with `evoloop reference`. The report warns if it is missing.
- A leaderboard row for best single teacher, added with `evoloop reference`. The report warns if it is missing.
- A leaderboard row for best teacher at the students' data size, added with `evoloop reference`. The report warns if it is missing.
- A leaderboard row for published reference model, added with `evoloop reference`. The report warns if it is missing.
- A leaderboard row for from scratch, added with `evoloop reference`. The report warns if it is missing.

[Write the evaluator](../evaluator.md) · [Evaluator interface](../project-contract.md)

## Reading the results

Plot each band's best students, after retraining on all the data, as test accuracy against speed measured together on one GPU type, beside the ensemble, the best single teacher, and the published reference. Read the curve for where speed stops costing accuracy. Check a second metric beside the main one before choosing a student, and do not trust speeds measured on mixed hardware during the search.

## Rationale

The useful answer to "how fast can a student be" is a curve, not one model: what accuracy each inference budget buys. Separate searches per speed band keep slow, accurate students from being crowded out by cheap ones, and scoring on the measured validation data keeps students from overfitting the teacher. Stored ensemble outputs make each student cheap to train, which is what lets a search afford many of them.

## Related skills

| If | Use |
|---|---|
| one cheaper student at a fixed speed is enough | [`model-distillation`](model-distillation.md) |
| there is no teacher and you want the best model at several sizes | [`model-size-frontier`](model-size-frontier.md) |

Can be combined with [`model-distillation`](model-distillation.md), [`model-finetuning-replay`](model-finetuning-replay.md): `run.skill: [distillation-frontier, model-distillation]`.

## Skill file

[`evoloop/skills/distillation-frontier/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/distillation-frontier/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/distillation-frontier/skill.yaml))

```yaml
name: distillation-frontier
title: Distil an ensemble into students across speeds
summary: Distil a teacher, usually an ensemble, into students spread from the teachers' own speed to many times faster, so that the result is a trade-off curve of accuracy against inference speed. One search per speed band; students are scored on the measured validation data.
domain: model
objective: the best student at every speed across a range, each judged against the teachers and a published reference
tags: [distillation, ensemble, student, pareto, frontier, speed, trade-off, augmentation]
version: 1
authors: [evoloop]
when: >
  You have an accurate but slow teacher (typically an ensemble of models retrained on all the data) and want to
  know what accuracy each inference budget buys: a student as accurate as the teachers, one as fast as a published
  model, and ones much faster. For one cheaper student at a fixed speed use model-distillation; for a family
  across sizes without a teacher, model-size-frontier.
settings:
  space:
    preset: architecture_and_recipe
  variation:
    approaches: fixed
    approach_seeds:
      - "Find a recipe that works for students of this band's speed before varying the architecture: the mix of measured and teacher targets, the use of the ensemble's spread, the schedule."
      - "Use the band's whole range: a student at the slow edge of a band can be more accurate than one at the fast edge, and the band is judged by its best."
      - "Choose operators for the hardware's speed, not for parameter count: measured time per input is what places a student in a band."
  report:
    columns: [speed]
guidance:
  all: |
    This search is one of several, one per band of inference speed, together mapping accuracy against speed. Each
    student is a single network trained against an ensemble's outputs and the measured targets, and must run
    inside its band's speed range, measured against a fixed reference network on one kind of GPU. The score is the
    student's accuracy on the measured validation data, not its agreement with the ensemble: the ensemble's
    outputs are a training signal. A student that beats every single member of the ensemble is expected, not
    suspicious; one that beats the ensemble itself should be checked for leakage.
  writer: |
    What moves a student, roughly in order:
    - the targets: the ensemble's mean in place of, or mixed with, the measured targets, and its spread (the
      variance across members) to weight or to predict. Mixing weights and annealing them are recipe choices.
    - fitting the band: decide the speed you aim for inside the band first, then spend it. At the fast end, cheap
      operators, early downsampling and shallow widths; at the slow end, depth and width where the errors say
      capacity is missing. A design outside the band is rejected before it trains.
    - the schedule: students want longer training and less regularization than their teachers had, because the
      ensemble's targets are smoother than the data.
    - augmentation: only in the form the task description provides. A search over many students is commonly run
      without teacher-labelled augmentation, which is costly to label, and the chosen students retrained with it
      on all the data; do not add live teacher calls the task does not provide.
    Do not shrink one teacher's architecture as the only idea: the best shape at one speed is often a different
    one at another. In `predicted_effect`, state the speed you expect in the band's units as well as the score.
  analyst: |
    Describe where in the band the best students sit and what speed buys within it. Separate recipe lessons from
    architecture lessons. Report each leader's gap to the best single teacher and to the ensemble, and its
    second metric if the task names one. Note students that lead on the score and fall on a second metric the
    task cares about.
  strategist: |
    Keep the recipe share high while recipe moves still gain. When designs crowd the cheap edge of the band, ask
    for designs at the slow edge, where the band's extra accuracy is.
diagnose:
  - see: "most designs are rejected for speed"
    do: "the speed reference or its precision is off, or the writers misjudge cost: check the reference's timing, then aim designs at the band's middle"
  - see: "students plateau at the accuracy of a single teacher trained on the same amount of data"
    do: "the ensemble's extra is not reaching the student: raise the weight of its targets, use its spread, or expect the gain only after retraining on all the data with teacher-labelled augmentation"
  - see: "a student leads on the score and falls well behind on a second metric the task names"
    do: "it is exploiting the main metric; prefer designs that hold both, and flag it for the person's choice of finalists"
  - see: "students in the slowest band are no better than those in the band above"
    do: "the extra capacity is not being used: lengthen training, or the data size is the limit at this fraction"
  - see: "some teacher labels are not finite"
    do: "a member overflowed: drop those rows from the loss and report how many"
stages:
  early: "Fit one or two student shapes to the band and find a recipe that works for them."
  late: "Vary the shape around the best students, toward both edges of the band, keeping the recipe."
needs:
  adapter:
    - "store the ensemble's outputs (mean and variance across members) for every measured training input once, before the search; a student's job should not run the teachers unless live teacher-labelled augmentation is chosen"
    - "time every student's inference in its job: one GPU type, a fixed batch, the precision of use, interleaved with a fixed reference network (for example a published model's architecture), and report the ratio to the reference; time the reference in its own fastest precision"
    - "set each band's speed edges as limits, checked in the quick check, so a student outside the band costs seconds; how many bands, their edges, and the students per band are the person's choices"
    - "score on the measured validation targets; report agreement with the ensemble (fidelity) only under diagnostics"
    - "drop training rows whose stored teacher labels are not finite, and report the count"
    - "the data fraction the search uses, whether teacher-labelled augmentation is used in the search or only when retraining finalists (none, a stored pool labelled once, or live labelling by a few members per batch), and how finalists are chosen per band are the person's choices: state the measured cost of each option"
  figures: []
  references: ["ensemble", "best single teacher", "best teacher at the students' data size", "published reference model", "from scratch"]
combines: [model-distillation, model-finetuning-replay]
conflicts: [settings-tuning, model-efficiency]
goal: Distil an ensemble into students across speeds
start:
  run_type: explore_then_exploit
  evaluations: 50
why: >
  The useful answer to "how fast can a student be" is a curve, not one model: what accuracy each inference budget
  buys. Separate searches per speed band keep slow, accurate students from being crowded out by cheap ones, and
  scoring on the measured validation data keeps students from overfitting the teacher. Stored ensemble outputs
  make each student cheap to train, which is what lets a search afford many of them.
reading: >
  Plot each band's best students, after retraining on all the data, as test accuracy against speed measured
  together on one GPU type, beside the ensemble, the best single teacher, and the published reference. Read the
  curve for where speed stops costing accuracy. Check a second metric beside the main one before choosing a
  student, and do not trust speeds measured on mixed hardware during the search.
instead:
  - if: one cheaper student at a fixed speed is enough
    use: model-distillation
  - if: there is no teacher and you want the best model at several sizes
    use: model-size-frontier
```

# Find the set of mechanisms the data allow

Skill `model-mechanism-ensemble`. Find mechanistic models (biophysical, kinetic, rule-based) that differ in mechanism and all fit the data as well as a published reference model. The result is the set of mechanisms the data allow, not one winner.

File: [`evoloop/skills/model-mechanism-ensemble/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-mechanism-ensemble/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-mechanism-ensemble/skill.yaml)). A search copies this file to `mysearch/skills/model-mechanism-ensemble/skill.yaml` when you choose the skill, and reads that copy. [Edit it during setup](../skills.md).

## When to use

You have a reference mechanistic model and want to know which other mechanisms the same data allow, to narrow them later with a test or a new measurement. Not for making one model fit better (model-mechanistic), and not for members of a predictive ensemble to be averaged (model-ensemble-members).

## Usage

[Use this skill in setup](../setting-up.md#3-answer-the-setup-questions) · [Combine it with another skill](../skills.md#combining-skills) · <a href="../../which-search/?goal=model-mechanism-ensemble&run=survey#preview-a-search">Preview the resulting search</a>

In setup, name it at the skill question. Or put these lines in `brief.yaml`; the budget and any limits or ranges are placeholders.

```yaml
run:
  skill: model-mechanism-ensemble
  type: survey
budget:
  evaluations: 300
```

## Settings

A skill's settings override the run type's and the autonomy level's. Settings in your brief override the skill's.

| Setting | Value |
|---|---|
| [`schedule.local_mix`](../fields.md#schedule-local_mix) | `{ablation: 0.5, edit: 0.4, settings: 0.1}` |
| [`schedule.novelty`](../fields.md#schedule-novelty) | `0.6` |
| [`schedule.novelty_measure`](../fields.md#schedule-novelty_measure) | `behaviour` |
| [`schedule.phases`](../fields.md#schedule-phases) | `[{cross: 0.1, local: 0.3, new: 0.6, until: 0.6}, {cross: 0.15, local: 0.5, new: 0.35, until: 1.0}]` |
| [`space.must_keep`](../fields.md#space-must_keep) | 1. Every parameter has a stated physical meaning and unit (an energy, a rate, an affinity, a concentration, a length), and a range that is physically possible.<br>2. Every optional term has its null value (zero energy, zero lag, an unlimited pool, no coupling) inside its parameter range, so that the fit can switch the term off.<br>3. The measurement model, the data handling and the fit protocol stay as they are: a design is a mechanism, not a correction of the assay. |
| [`space.preset`](../fields.md#space-preset) | `template` |
| [`strategy.descriptors`](../fields.md#strategy-descriptors) | `[family, size, behaviour]` |
| [`strategy.mechanism`](../fields.md#strategy-mechanism) | `archive` |

## Agent guidance

This text is added to every call to the role named. It is taken from the skill's file.

=== "Every role"

    This search is not a race for the best score. Its result is the set of mechanistically different models that
    fit held-out data as well as the reference model ("on par": no worse than the reference plus the noise
    margin). A design on par that works by a different mechanism is worth more than one that beats the leader by
    a small amount in the leader's own way. Among designs on par, fewer free parameters is better.
    A design is not rejected because its parameters cannot be told apart by the data: models that fit equally
    well and differ in mechanism are what is being looked for. The only requirements are physical plausibility
    and a stated meaning for every parameter.

=== "Writer"

    Write a mechanism, and say what it is.

    - Start from a physical idea of how the system works, not from the reference model's code with one more term.
      Kinds of difference, from strongest to weakest: what the states are; which interactions exist and what they
      depend on (distance, orientation, number bound, time since a change); what is in equilibrium and what is
      kinetic or history-dependent; what is shared across conditions and what is not; the functional form of one
      term.
    - Give every optional term a parameter range that contains its null value, and start it away from null.
    - Keep units consistent and ranges physical. Do not widen a range to rescue a fit.
    - Prefer forms that are cheap to compute: a design that cannot finish inside the time limit scores nothing.
    - Do not model the assay, the boundaries of the observed window or the readout unless the task says that part
      is open. Such terms can raise the score without being a mechanism.
    - Read the data interface in the task exactly; do not guess field names.

    In `hypothesis`, name the mechanism, say what each new parameter is, and say for which condition (one in the
    data or one that could be measured) this design should predict something different from the reference.

=== "Analyst"

    Report the set, not the leader:

    - which families are on par, and the simplest design of each;
    - for each leading design, any parameter at a bound or at its null value. A design whose added terms sit at
      null is the simpler model plus unused parameters: report it as equivalent to that model, and do not count
      its score as a gain;
    - whether a gain comes from the mechanism or from a term every design could share (a background, a boundary
      or a readout term). Ask the person to rule on such a term the first time it appears;
    - which designs make the same predictions despite different names, and which differ despite similar scores;
    - a plateau reached by many families is information about the data, not a failure of the search.

    Never ask for, or reason from, results on held-back data.

=== "Strategist"

    Keep the share of new families up while new behaviours are still appearing. When many families sit on one
    plateau, do not raise the bar or spend slots on proving one of them right: ask for families that reach the
    plateau by a different route, and for simpler members of the families already there. Ablations here check
    that a design's distinctive term does something; they are not used to eliminate members.

The writer and the analyst are also given these rules:

| If the results show | Then |
|---|---|
| an added term's parameter is at its null value or at a bound | report the design as equivalent to its simpler parent; if the bound is not a physical limit, the range is wrong, not the mechanism |
| many families reach the same score and none goes below it | the plateau is the data's floor for this model class: rank by parameter count and look for families that predict something different, not for a lower score |
| most of the gain over the reference comes from a term unrelated to the mechanism in question (a boundary, a positional background, a readout correction) | ask the person whether it is shared background, a mechanism or part of the measurement; until they rule, report gains with and without it |
| a design scores better on validation than on its own fit data | treat it as unconfirmed: it needs an ablation and a second fit before it counts |
| new designs fail the quick check with the same error | the data interface is being guessed: restate the exact fields and shapes from the task |
| designs time out | the form is too expensive (too many states, an inner numerical solve): use a cheaper form of the same idea |
| every new design lands in a behaviour group that already exists | the changes are variants of one mechanism: change what the states are or what is kinetic |

And the writer is told, in the first half of the budget: "Found as many physically different mechanisms as possible, each fitted well enough to judge whether it is on par." In the second half: "For each family on par, find its simplest member and confirm its distinctive term is away from null; keep looking for families that predict something different."

## Evaluator requirements

- the reference model is the unedited base code, so it is evaluated as the baseline; set the bar from it: on par means held-out loss no worse than the reference's plus a margin the person chose (campaign protocol observation-model, O3); report `gain_over_reference` and `on_par`
- report `signature` in result.json: the design's predictions on a fixed panel of conditions, relative to the reference's, scaled by the measurement noise; include conditions that were never measured. Classes of equivalent designs are made from it
- report every fitted parameter with a flag when it is at a bound, and `parameters` as the number of free parameters
- where the units are true replicates, fit each separately and report each one's loss on the other's held-out data: membership of the final set is decided on losses the search did not optimise. Where units are different systems (subjects, cells), keep a membership-check split no agent sees
- do not compute losses on the data held back for the narrowing test during the search; a frozen script computes them afterwards from the stored designs. If they are stored per design, keep them under diagnostics.hidden and out of evaluation.test_metrics
- fix the fit protocol (starts, tolerances, bounds, seed) in the frozen evaluator, with at least two starts, and check that several starts of the reference reach one loss
- make the evaluator resume per replicate or per sample; a fit that restarts from the beginning after each time limit can hold the search open
- the membership rule, the classes and the test that narrows the set are decided after the search, by the person: see the campaign protocols mechanism-campaign, ensemble-membership and narrowing-test
- `parameters` in every result. The report warns if no result has it.
- A leaderboard row for the reference model, added with `evoloop reference`. The report warns if it is missing.

[Write the evaluator](../evaluator.md) · [Evaluator interface](../project-contract.md)

## Reading the results

Do not read the top of the leaderboard as the answer. Read the population table: the families on par, the simplest design of each, and which parameters sit at bounds. The search's own behaviour groups are a first sketch; build the set and its classes afterwards from the stored designs (campaign protocol ensemble-membership), then narrow it with a frozen test (narrowing-test). The rules that parameters keep a meaning and that null values lie inside ranges are instructions to the writers, not checks in code.

## Rationale

The aim is a set of different mechanisms on par with the reference, so the search keeps the best design of each family, size and behaviour instead of one lineage, spends most early slots on new families, and tells every agent that a tie in score with a different mechanism is a result. Half of the local moves are ablations, which show whether a design's distinctive term is doing anything.

## Related skills

| If | Use |
|---|---|
| you want one readable model that fits better | [`model-mechanistic`](model-mechanistic.md) |
| you want members to average into a stronger predictor | [`model-ensemble-members`](model-ensemble-members.md) |
| the model is a formula over measured inputs that must carry to other systems | [`model-rule-formula`](model-rule-formula.md) |

## Skill file

[`evoloop/skills/model-mechanism-ensemble/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-mechanism-ensemble/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-mechanism-ensemble/skill.yaml))

```yaml
name: model-mechanism-ensemble
title: Find many different mechanisms that fit as well as the reference
summary: Find mechanistic models (biophysical, kinetic, rule-based) that differ in mechanism and all fit the data as well as a published reference model. The result is the set of mechanisms the data allow, not one winner.
domain: model
objective: many mechanistically different models, each on par with the reference on held-out data
tags: [mechanistic, biophysical, kinetic, ensemble, hypotheses, identifiability, model uncertainty, competing mechanisms]
version: 1
authors: [evoloop]
when: >
  You have a reference mechanistic model and want to know which other mechanisms the same data allow, to narrow
  them later with a test or a new measurement. Not for making one model fit better (model-mechanistic), and not
  for members of a predictive ensemble to be averaged (model-ensemble-members).
settings:
  space:
    preset: template
    must_keep:
      - "Every parameter has a stated physical meaning and unit (an energy, a rate, an affinity, a concentration, a length), and a range that is physically possible."
      - "Every optional term has its null value (zero energy, zero lag, an unlimited pool, no coupling) inside its parameter range, so that the fit can switch the term off."
      - "The measurement model, the data handling and the fit protocol stay as they are: a design is a mechanism, not a correction of the assay."
  strategy:
    mechanism: archive
    descriptors: [family, size, behaviour]
  schedule:
    novelty: 0.6
    novelty_measure: behaviour
    phases: [{until: 0.6, new: 0.6, cross: 0.1, local: 0.3}, {until: 1.0, new: 0.35, cross: 0.15, local: 0.5}]
    local_mix: {edit: 0.4, settings: 0.1, ablation: 0.5}
guidance:
  all: |
    This search is not a race for the best score. Its result is the set of mechanistically different models that
    fit held-out data as well as the reference model ("on par": no worse than the reference plus the noise
    margin). A design on par that works by a different mechanism is worth more than one that beats the leader by
    a small amount in the leader's own way. Among designs on par, fewer free parameters is better.
    A design is not rejected because its parameters cannot be told apart by the data: models that fit equally
    well and differ in mechanism are what is being looked for. The only requirements are physical plausibility
    and a stated meaning for every parameter.
  writer: |
    Write a mechanism, and say what it is.
    - Start from a physical idea of how the system works, not from the reference model's code with one more term.
      Kinds of difference, from strongest to weakest: what the states are; which interactions exist and what they
      depend on (distance, orientation, number bound, time since a change); what is in equilibrium and what is
      kinetic or history-dependent; what is shared across conditions and what is not; the functional form of one
      term.
    - Give every optional term a parameter range that contains its null value, and start it away from null.
    - Keep units consistent and ranges physical. Do not widen a range to rescue a fit.
    - Prefer forms that are cheap to compute: a design that cannot finish inside the time limit scores nothing.
    - Do not model the assay, the boundaries of the observed window or the readout unless the task says that part
      is open. Such terms can raise the score without being a mechanism.
    - Read the data interface in the task exactly; do not guess field names.
    In `hypothesis`, name the mechanism, say what each new parameter is, and say for which condition (one in the
    data or one that could be measured) this design should predict something different from the reference.
  analyst: |
    Report the set, not the leader:
    - which families are on par, and the simplest design of each;
    - for each leading design, any parameter at a bound or at its null value. A design whose added terms sit at
      null is the simpler model plus unused parameters: report it as equivalent to that model, and do not count
      its score as a gain;
    - whether a gain comes from the mechanism or from a term every design could share (a background, a boundary
      or a readout term). Ask the person to rule on such a term the first time it appears;
    - which designs make the same predictions despite different names, and which differ despite similar scores;
    - a plateau reached by many families is information about the data, not a failure of the search.
    Never ask for, or reason from, results on held-back data.
  strategist: |
    Keep the share of new families up while new behaviours are still appearing. When many families sit on one
    plateau, do not raise the bar or spend slots on proving one of them right: ask for families that reach the
    plateau by a different route, and for simpler members of the families already there. Ablations here check
    that a design's distinctive term does something; they are not used to eliminate members.
diagnose:
  - see: "an added term's parameter is at its null value or at a bound"
    do: "report the design as equivalent to its simpler parent; if the bound is not a physical limit, the range is wrong, not the mechanism"
  - see: "many families reach the same score and none goes below it"
    do: "the plateau is the data's floor for this model class: rank by parameter count and look for families that predict something different, not for a lower score"
  - see: "most of the gain over the reference comes from a term unrelated to the mechanism in question (a boundary, a positional background, a readout correction)"
    do: "ask the person whether it is shared background, a mechanism or part of the measurement; until they rule, report gains with and without it"
  - see: "a design scores better on validation than on its own fit data"
    do: "treat it as unconfirmed: it needs an ablation and a second fit before it counts"
  - see: "new designs fail the quick check with the same error"
    do: "the data interface is being guessed: restate the exact fields and shapes from the task"
  - see: "designs time out"
    do: "the form is too expensive (too many states, an inner numerical solve): use a cheaper form of the same idea"
  - see: "every new design lands in a behaviour group that already exists"
    do: "the changes are variants of one mechanism: change what the states are or what is kinetic"
stages:
  early: "Found as many physically different mechanisms as possible, each fitted well enough to judge whether it is on par."
  late: "For each family on par, find its simplest member and confirm its distinctive term is away from null; keep looking for families that predict something different."
needs:
  adapter:
    - "the reference model is the unedited base code, so it is evaluated as the baseline; set the bar from it: on par means held-out loss no worse than the reference's plus a margin the person chose (campaign protocol observation-model, O3); report `gain_over_reference` and `on_par`"
    - "report `signature` in result.json: the design's predictions on a fixed panel of conditions, relative to the reference's, scaled by the measurement noise; include conditions that were never measured. Classes of equivalent designs are made from it"
    - "report every fitted parameter with a flag when it is at a bound, and `parameters` as the number of free parameters"
    - "where the units are true replicates, fit each separately and report each one's loss on the other's held-out data: membership of the final set is decided on losses the search did not optimise. Where units are different systems (subjects, cells), keep a membership-check split no agent sees"
    - "do not compute losses on the data held back for the narrowing test during the search; a frozen script computes them afterwards from the stored designs. If they are stored per design, keep them under diagnostics.hidden and out of evaluation.test_metrics"
    - "fix the fit protocol (starts, tolerances, bounds, seed) in the frozen evaluator, with at least two starts, and check that several starts of the reference reach one loss"
    - "make the evaluator resume per replicate or per sample; a fit that restarts from the beginning after each time limit can hold the search open"
    - "the membership rule, the classes and the test that narrows the set are decided after the search, by the person: see the campaign protocols mechanism-campaign, ensemble-membership and narrowing-test"
  figures: [parameters]
  references: ["the reference model"]
combines: []
conflicts: [settings-tuning, model-mechanistic, model-ensemble-members]
goal: Find the set of mechanisms the data allow
start:
  run_type: survey
  evaluations: 300
why: >
  The aim is a set of different mechanisms on par with the reference, so the search keeps the best design of each
  family, size and behaviour instead of one lineage, spends most early slots on new families, and tells every
  agent that a tie in score with a different mechanism is a result. Half of the local moves are ablations, which
  show whether a design's distinctive term is doing anything.
reading: >
  Do not read the top of the leaderboard as the answer. Read the population table: the families on par, the
  simplest design of each, and which parameters sit at bounds. The search's own behaviour groups are a first
  sketch; build the set and its classes afterwards from the stored designs (campaign protocol ensemble-membership),
  then narrow it with a frozen test (narrowing-test). The rules that parameters keep a meaning and that null
  values lie inside ranges are instructions to the writers, not checks in code.
instead:
  - if: you want one readable model that fits better
    use: model-mechanistic
  - if: you want members to average into a stronger predictor
    use: model-ensemble-members
  - if: the model is a formula over measured inputs that must carry to other systems
    use: model-rule-formula
```

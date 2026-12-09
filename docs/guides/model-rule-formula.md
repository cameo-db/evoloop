# Find a formula that carries to other systems

Skill `model-rule-formula`. Find a short rule or formula that predicts a measurement from other measured quantities (signal tracks, features, covariates), with a few fitted weights, and that still holds when applied unchanged to systems the search never saw.

File: [`evoloop/skills/model-rule-formula/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-rule-formula/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-rule-formula/skill.yaml)). A search copies this file to `mysearch/skills/model-rule-formula/skill.yaml` when you choose the skill, and reads that copy. [Edit it during setup](../skills.md).

## When to use

What you want to keep at the end is a formula a person can write down, built on one system and expected to work on others (other cell types, tissues, sites, cohorts). Not for a network, and not for a mechanistic model with internal states (model-mechanistic, model-mechanism-ensemble).

## Usage

[Use this skill in setup](../setting-up.md#3-answer-the-setup-questions) · [Combine it with another skill](../skills.md#combining-skills) · <a href="../../which-search/?goal=model-rule-formula&run=explore_then_exploit#preview-a-search">Preview the resulting search</a>

In setup, name it at the skill question. Or put these lines in `brief.yaml`; the budget and any limits or ranges are placeholders.

```yaml
run:
  skill: model-rule-formula
  type: explore_then_exploit
budget:
  evaluations: 300
```

## Settings

A skill's settings override the run type's and the autonomy level's. Settings in your brief override the skill's.

| Setting | Value |
|---|---|
| [`schedule.local_mix`](../fields.md#schedule-local_mix) | `{ablation: 0.45, edit: 0.45, settings: 0.1}` |
| [`schedule.novelty`](../fields.md#schedule-novelty) | `0.4` |
| [`space.must_keep`](../fields.md#space-must_keep) | 1. The model is a list of named terms, each computed from the measured inputs by stated primitives, combined with fitted weights. No hidden layers, no per-example or per-item parameters.<br>2. The number of terms stays within the task's limit, and the constants tuned inside terms stay within theirs.<br>3. Inputs are used on the common scale the evaluator provides; a term must not depend on a property of the fit system that other systems lack. |
| [`space.preset`](../fields.md#space-preset) | `template` |

## Agent guidance

This text is added to every call to the role named. It is taken from the skill's file.

=== "Every role"

    The result of this search is a formula: named terms over measured inputs, with a few fitted weights. It is
    built on one system and will be applied unchanged to others, so a term is worth keeping only if it stands for
    something that should hold elsewhere. Regression finds the weights; the formula is what carries. Between two
    formulas within the noise of each other, the one with fewer terms is better.

=== "Writer"

    Where such formulas are improved:

    - the terms: what is combined (one input at one place, a product of two inputs, an input summed or averaged
      over what lies between two places, a count of events between them) and why that combination should matter;
    - dependence on distance, position or scale: one shape shared by many terms, in place of a separate weight
      per range;
    - competition and normalisation: a term divided by the total of its competitors often transfers better than
      the raw term;
    - saturation: a bounded form in place of a linear one for inputs with long tails;
    - removing terms: after any gain, try the formula without each of the older terms.

    Avoid a term that only describes the fit system (a constant per chromosome, per batch or per site), a product
    of many inputs with no stated reason, and anything that needs an input other systems do not have.
    In `hypothesis`, say what each new term stands for and why it should hold in another system.

=== "Analyst"

    Report, for the leading formulas: the number of terms, which terms carry the fit (from ablations), and how
    the score compares with the plain regression reference on the same inputs. A formula at the term limit that
    barely beats the regression has not found structure. Note which kinds of term recur across the leaders.
    If the leaders all sit at the term limit, say so: the limit, not the ideas, is deciding the ranking.

=== "Strategist"

    When scores rise only by adding terms, ask for the same score with fewer. When the leaders share most of
    their terms, give slots to formulas built on a different idea of what drives the measurement.

The writer and the analyst are also given these rules:

| If the results show | Then |
|---|---|
| every leading formula uses the maximum number of terms | the limit is binding: ablate, and credit designs that hold the score with fewer terms |
| a formula is no better than the plain regression on the same inputs | its terms add nothing beyond flexibility: change what the terms are, not how many |
| one part of the score improves and another does not move | the terms do not address that part: add a term aimed at it, or ask whether the inputs can explain it at all |
| removing a term costs nothing | remove it |
| a hand-written formula from the literature scores near zero | check the scale of its inputs and the range it was meant for before discarding the idea |

And the writer is told, in the first half of the budget: "Try different ideas of what drives the measurement, each as a short formula." In the second half: "Shorten the leading formulas term by term, and share shapes across terms."

## Evaluator requirements

- provide the inputs on a common scale across systems (for instance, each input normalised to the fit system's distribution) and say so in the task; decide it before the search, because it can change transfer more than any formula does
- report `parameters` as the number of terms, and enforce the task's limit on terms
- report the scores on unseen systems under diagnostics.hidden; the search does not see them and nothing is chosen on them
- carry reference rows: a plain regression on simple terms of the same inputs, the replicate ceiling, and any published formula
- sample the fit data so that every range of the target counts, if the score is computed per range
- `parameters` in every result. The report warns if no result has it.
- A leaderboard row for plain regression on the same inputs, added with `evoloop reference`. The report warns if it is missing.

[Write the evaluator](../evaluator.md) · [Evaluator interface](../project-contract.md)

## Reading the results

Read the leaders' terms, not only their scores, and compare each with the plain regression row: the gain over it is what the formula's structure adds. Then look at the scores on unseen systems, which the search never saw. For the shortest formula at each score, combine with model-size-frontier (the second figure is the number of terms).

## Rationale

What is kept is a formula, so the search space is a list of named terms with a limit on their number, the writers are told that a term must stand for something that holds elsewhere, and nearly half the local moves are ablations, which shorten formulas. Transfer to other systems is measured on every design and shown to no agent.

## Related skills

| If | Use |
|---|---|
| the model has internal states, rates or energies | [`model-mechanism-ensemble`](model-mechanism-ensemble.md) |
| only the score matters and a network is acceptable | [`model-performance`](model-performance.md) |

Can be combined with [`model-size-frontier`](model-size-frontier.md): `run.skill: [model-rule-formula, model-size-frontier]`.

## Skill file

[`evoloop/skills/model-rule-formula/skill.yaml`](https://github.com/cameo-db/evoloop/blob/main/evoloop/skills/model-rule-formula/skill.yaml) ([raw](https://raw.githubusercontent.com/cameo-db/evoloop/main/evoloop/skills/model-rule-formula/skill.yaml))

```yaml
name: model-rule-formula
title: Find a formula over measured inputs that carries to other systems
summary: Find a short rule or formula that predicts a measurement from other measured quantities (signal tracks, features, covariates), with a few fitted weights, and that still holds when applied unchanged to systems the search never saw.
domain: model
objective: a formula with few terms that predicts held-out data and transfers to unseen systems
tags: [formula, rules, symbolic, transfer, generalisation, interpretable, features, regression]
version: 1
authors: [evoloop]
when: >
  What you want to keep at the end is a formula a person can write down, built on one system and expected to work
  on others (other cell types, tissues, sites, cohorts). Not for a network, and not for a mechanistic model with
  internal states (model-mechanistic, model-mechanism-ensemble).
settings:
  space:
    preset: template
    must_keep:
      - "The model is a list of named terms, each computed from the measured inputs by stated primitives, combined with fitted weights. No hidden layers, no per-example or per-item parameters."
      - "The number of terms stays within the task's limit, and the constants tuned inside terms stay within theirs."
      - "Inputs are used on the common scale the evaluator provides; a term must not depend on a property of the fit system that other systems lack."
  schedule:
    novelty: 0.4
    local_mix: {edit: 0.45, settings: 0.1, ablation: 0.45}
guidance:
  all: |
    The result of this search is a formula: named terms over measured inputs, with a few fitted weights. It is
    built on one system and will be applied unchanged to others, so a term is worth keeping only if it stands for
    something that should hold elsewhere. Regression finds the weights; the formula is what carries. Between two
    formulas within the noise of each other, the one with fewer terms is better.
  writer: |
    Where such formulas are improved:
    - the terms: what is combined (one input at one place, a product of two inputs, an input summed or averaged
      over what lies between two places, a count of events between them) and why that combination should matter;
    - dependence on distance, position or scale: one shape shared by many terms, in place of a separate weight
      per range;
    - competition and normalisation: a term divided by the total of its competitors often transfers better than
      the raw term;
    - saturation: a bounded form in place of a linear one for inputs with long tails;
    - removing terms: after any gain, try the formula without each of the older terms.
    Avoid a term that only describes the fit system (a constant per chromosome, per batch or per site), a product
    of many inputs with no stated reason, and anything that needs an input other systems do not have.
    In `hypothesis`, say what each new term stands for and why it should hold in another system.
  analyst: |
    Report, for the leading formulas: the number of terms, which terms carry the fit (from ablations), and how
    the score compares with the plain regression reference on the same inputs. A formula at the term limit that
    barely beats the regression has not found structure. Note which kinds of term recur across the leaders.
    If the leaders all sit at the term limit, say so: the limit, not the ideas, is deciding the ranking.
  strategist: |
    When scores rise only by adding terms, ask for the same score with fewer. When the leaders share most of
    their terms, give slots to formulas built on a different idea of what drives the measurement.
diagnose:
  - see: "every leading formula uses the maximum number of terms"
    do: "the limit is binding: ablate, and credit designs that hold the score with fewer terms"
  - see: "a formula is no better than the plain regression on the same inputs"
    do: "its terms add nothing beyond flexibility: change what the terms are, not how many"
  - see: "one part of the score improves and another does not move"
    do: "the terms do not address that part: add a term aimed at it, or ask whether the inputs can explain it at all"
  - see: "removing a term costs nothing"
    do: "remove it"
  - see: "a hand-written formula from the literature scores near zero"
    do: "check the scale of its inputs and the range it was meant for before discarding the idea"
stages:
  early: "Try different ideas of what drives the measurement, each as a short formula."
  late: "Shorten the leading formulas term by term, and share shapes across terms."
needs:
  adapter:
    - "provide the inputs on a common scale across systems (for instance, each input normalised to the fit system's distribution) and say so in the task; decide it before the search, because it can change transfer more than any formula does"
    - "report `parameters` as the number of terms, and enforce the task's limit on terms"
    - "report the scores on unseen systems under diagnostics.hidden; the search does not see them and nothing is chosen on them"
    - "carry reference rows: a plain regression on simple terms of the same inputs, the replicate ceiling, and any published formula"
    - "sample the fit data so that every range of the target counts, if the score is computed per range"
  figures: [parameters]
  references: ["plain regression on the same inputs"]
combines: [model-size-frontier]
conflicts: [settings-tuning, model-mechanistic, model-mechanism-ensemble]
goal: Find a formula that carries to other systems
start:
  run_type: explore_then_exploit
  evaluations: 300
why: >
  What is kept is a formula, so the search space is a list of named terms with a limit on their number, the
  writers are told that a term must stand for something that holds elsewhere, and nearly half the local moves
  are ablations, which shorten formulas. Transfer to other systems is measured on every design and shown to no
  agent.
reading: >
  Read the leaders' terms, not only their scores, and compare each with the plain regression row: the gain over
  it is what the formula's structure adds. Then look at the scores on unseen systems, which the search never
  saw. For the shortest formula at each score, combine with model-size-frontier (the second figure is the number
  of terms).
instead:
  - if: the model has internal states, rates or energies
    use: model-mechanism-ensemble
  - if: only the score matters and a network is acceptable
    use: model-performance
```

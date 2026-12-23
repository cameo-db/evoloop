# Versions

evoloop is installed from its repository, so a version is a tag on
[GitHub](https://github.com/cameo-db/evoloop/tags). The package named `evoloop` on PyPI is a different
project.

## Which version you have

```
python -c "import evoloop; print(evoloop.__version__)"
git describe --tags
```

The first prints the version number. The second, run in your clone, also says how far the clone is
past that version: `v0.2.0-11-g20fceb7` is eleven commits after 0.2.0, at revision `20fceb7`.

A run folder does not record which version of evoloop wrote it. When you report a search, give the
output of `git describe --tags` with it.

## Install a given version

```
git clone https://github.com/cameo-db/evoloop.git
cd evoloop
git checkout v0.2.0
python -m pip install -e .
```

Leave out the `git checkout` line for the current development version.

## Documentation

| Address | Describes |
|---|---|
| [evoloop.readthedocs.io/en/stable](https://evoloop.readthedocs.io/en/stable/) | the newest tagged version |
| [evoloop.readthedocs.io/en/latest](https://evoloop.readthedocs.io/en/latest/) | the `main` branch, which can be ahead of any tag |

The pages for a version are also in its tag, under `docs/`.

## Changes

### Since 0.2.3

On `main`, not yet in a tagged version. Nothing yet.

### 0.2.3

23 December 2026.

- **Trained weights are kept by default.** Before 0.2.3 a search kept scores only: nothing asked about
  weights, and a design wanted later had to be trained again. The new setting `evaluation.keep_weights` is
  `all` (the default), a number K (the top K done designs by score; the folders of the rest are cleared) or
  `none` (scores only). The adapter saves its best-epoch weights as `best.pt` in `EVO_CHECKPOINT_DIR`, and
  each design's `performance.weights` records where. [Project contract](project-contract.md)
- **The plan says which it is.** The "At a glance" block of `evoloop plan` has a `Weights:` line, and setup
  asks the question, with "keep all" as the suggested answer and "No: scores only" as the explicit
  alternative. `evoloop check` advises when an evaluator leaves no `best.pt`.
- **Changed behaviour:** a brief written for an earlier version, which does not set `evaluation.keep_weights`,
  now means `all`. An adapter that saves no `best.pt` keeps working and is advised; set
  `evaluation.keep_weights: none` to keep scores only. The disk used is about the number of designs times the
  size of one model.

### 0.2.2

23 December 2026.

- **More coding agents can run the agents of a search.** Codex CLI and Antigravity CLI work as
  backends beside Claude Code and the Anthropic API. A Claude Code sign-in failure is handled, and the
  usage of a CLI call that failed is kept. [Models and prices](models.md)
- **A search that is stopped and resumed keeps more.** Agent guidance, call budgets, analyst feedback,
  strategy meetings that were refused, writer work and run deadlines are preserved across an
  interruption.
- **Analyst lessons are checked against the saved designs** and against edits that were replicated, and
  writers are given duplicate feedback that has been verified. Duplicate warnings are limited to their
  scope, and analyst evidence is checked across edits.
- **Spend forecasts are corrected,** calls still in flight are counted in the estimates, and a refused
  quota is reported with its reset.
- **Warm starts and evaluations are separate:** a cached warm start is no longer counted as a fresh
  evaluation, warm-start selection is fixed, and prior ABC proposals are checked.
- Writer scheduling and reservations moved out of the controller into their own module. No behaviour
  changed.
- The figure of the loop on the home page, in the README and on [How it works](how-it-works.md) is
  redrawn with the controller at the centre. No behaviour changed.
- Campaign recipes are now called [campaign protocols](campaigns/index.md), so that "recipe" means only a
  training recipe. The pages and their addresses are unchanged.
- A controller turn that takes over a minute is reported, with the step the time went on, in the
  controller's log, in `status.json` and by `evoloop status`. `evoloop status` also says when the
  status has not been rewritten for ten minutes. [A search that looks stuck](steering.md#a-search-that-looks-stuck)
- Fixed: three failed agent calls that reported no usage paused a dollar-capped run for a missing price.
- Fixed: a change of training length made with no slot free began the new period with no reference fit.
- Fixed: one design reporting NaN or infinity for a limited figure paused the whole search. It now
  rejects that design; three in a row pause the search.
- The built-in price list was checked against Anthropic's published rates on 2026-12-23. No price
  changed. Claude Opus 5.6 and Sonnet 5.6 (released 2026-12-21) were added so that their calls are
  priced; setup still offers the 5.5 models and the default is still Opus 5.5.
- Fixed: a review asked for while the run was stopping was dropped. It is kept until the run goes on.

### 0.2.1

December 2026.

- **Fitting a design a second time is a choice.** By default every design is fitted once and the whole
  budget goes to new designs. The setup asks one question, `evaluation.repeats`, and only a yes brings
  the four settings that spend evaluations on repeats: `evaluation.noise_fits`,
  `evaluation.recheck_every`, `evaluation.retire_recheck` and `evaluation.final_refits`.
  [Noise floor](noise.md)
- **Changed behaviour:** in 0.2.0 the leader was fitted again every 20 designs whenever
  `harness.level` was `full`. That no longer happens unless `evaluation.recheck_every` is set. A brief
  written for 0.2.0 that relied on it needs `evaluation.recheck_every: 20`.
- A lineage's count of moves without a gain takes a design fitted more than once at the mean of its
  fits.
- Four skills added, for seventeen in all: `distillation-frontier`, `model-finetuning-replay`,
  `model-mechanism-ensemble` and `model-rule-formula`. The guidance in the earlier skills was revised.
  [Skill library](skill-library.md)
- [Campaign recipes](campaigns/index.md): eight pages on work that takes more than one search.
- [Which coding agent](get-started.md#which-coding-agent): how Claude Code, Codex, Gemini and other
  coding agents find the setup instructions, and a `GEMINI.md` that points to them.

### 0.2.0

30 November 2026, revision `2cc5ec2`. The first tagged version.

# Get started

The way to use evoloop is through a coding agent. You say what you want to improve. The agent sets the
search up with you, and nothing is spent until you approve a plan. You do not need to read the code or
learn the commands.

## Requirements

- A project with code you want to improve and a way to tell whether a version is better. For a model,
  that is a training script and a validation metric.
- A coding agent that can read files and run commands: [Claude Code](https://claude.com/claude-code),
  Codex, Gemini or another. [Which coding agent](#which-coding-agent) says how each finds its
  instructions.
- For live calls, an Anthropic API key or a signed-in installation of Claude Code,
  [Codex CLI](models.md#codex-cli) or [Antigravity CLI](models.md#antigravity-cli)
  on the controller machine. The stub backend works offline.
- Somewhere to run it: a workstation or a Slurm cluster.

## Start

Clone evoloop and open the folder in your coding agent.

```
git clone https://github.com/cameo-db/evoloop.git
cd evoloop
```

Then say what you want, in your own words. For example:

> Set up an evoloop search for my project in ~/projects/mymodel. I want a higher validation accuracy
> without making the model larger.

The repository carries instructions for the agent, so it knows how to proceed from there.

## Which coding agent

Two kinds of agent are involved, and they are chosen separately.

| | What it does | What it can be |
|---|---|---|
| The coding agent you talk to | sets the search up with you, launches it, reports on it, applies your feedback | any coding agent that can read files and run commands |
| The agents inside the search | propose and analyze designs, with roles depending on the backend | [Antigravity CLI, Codex CLI, Claude Code or the Anthropic API](models.md#backends). Use the stub for offline tests. |

The instructions for the coding agent are one file, [`AGENTS.md`](https://github.com/cameo-db/evoloop/blob/main/AGENTS.md),
at the top of the repository. It tells the agent to put every setup question to you, to prove the
setup with a dry run, and to start nothing before you approve the plan.

| Coding agent | How it finds the instructions |
|---|---|
| Claude Code | reads `CLAUDE.md`, which points to `AGENTS.md` |
| Codex | reads `AGENTS.md` |
| Gemini | reads `GEMINI.md`, which points to `AGENTS.md` |
| any other | start by telling it: "Read AGENTS.md and follow it." |

The commands in these pages are the same whichever agent runs them. Select the
[backend](models.md#backends) separately. For [Antigravity](models.md#antigravity-cli), install
`agy` on the controller machine, run `agy login` and choose `agents.backend: antigravity_cli`.
For [Codex](models.md#codex-cli), choose `agents.backend: codex_cli`. Both require a positive
`budget.model_calls`.

## Your decisions

The agent reads your project and then asks you the setup questions one at a time. Each comes with a
suggested answer or a default, and the reason for it, so most take one word. Nothing in the setup is
filled in without being put to you, and a search cannot be confirmed while a question is unasked. These
are the questions that matter most:

1. What to optimize.
2. Which parts of the code may change.
3. Which metric is optimized, which other validation metrics are tracked, and which test evaluations
   are run on every design. Test results are recorded for you and never shown to the agents.
4. What the data is, and how it is split into training, validation and test sets.
5. How many evaluations to run and how to limit agent usage. Codex CLI and Antigravity CLI use a call cap.
6. Any hard limits, such as a largest model size.

The remaining questions cover the training run (its length, early stopping, the baseline), where the
jobs run, and which model the agents use. On a cluster the agent also asks which account to charge, how
your environment is activated, and whether there are queues it must not use.

## The agent's part

- It installs evoloop and copies your project into a search folder. Your original is not touched.
- It marks the code that may change and writes the evaluator, the script that scores one version. It
  shows you both.
- It proves the setup with a dry run that costs nothing.
- It shows you the plan: what will run, where, and what the agents are likely to cost.
- It starts the search only after you approve the plan, and records your approval under your name.
- It watches the search and reports on it.

## During the search

Talk to the agent. Ask how the search is going, or tell it what you think of the results: "too many
large models", "try more augmentation", "give it another hundred runs". The agent turns that into a
change to the running search, shows you what it will apply, and applies it. Every change is recorded.

## Demo

The [worked example](quickstart.md) is a complete search on a toy problem. It runs in about half a
minute, with no API key and no GPU.

## Manual setup

Everything the agent does is a command or a plain file, and all of it can be done or changed by hand.
[Manual setup](setting-up.md) documents each step. Read it to check an agent's work, or to do without
one.

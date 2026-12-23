# Models and prices

Which model the agents run on, and how hard it reasons, are settings with defaults. You can change
them when you set a search up and while it runs, for every role at once or role by role.

## Claude Code

Set `agents.backend` to `claude_code` and sign in with `claude auth login` on the controller.
If a session expires, sign in again and resume the same run. An explicit sign-in refusal without
reported usage pauses the search without consuming a call. A failed request that reports usage
counts toward the budget. EvoLoop keeps the reported cost and omits raw CLI error text from the log.

## Codex CLI

To use an authenticated `codex` executable on the controller's path, add these settings to the brief.

```yaml
agents:
  backend: codex_cli
budget:
  model_calls: 20
```

The default `codex-default` lets the CLI select the model. To choose a model, set
`agents.default_model` to its CLI name. Each call runs `codex exec` in an ephemeral, read-only
session with a JSON output schema. See [call limits and roles](#call-limits-and-roles).
If Codex requests sign-in, run `codex login` and resume the same search.

## Antigravity CLI

Install the [Antigravity CLI](https://antigravity.google/docs/cli/reference/) separately on the machine
running the controller. Make sure `agy` is on its `PATH`. Sign in with `agy login` and verify the
account with `agy login --status`. EvoLoop checks login before the first call. If Google requests
account verification during sign-in, complete it and sign in again. Resume with the same run name.
An explicit sign-in or verification refusal with no reported usage pauses the search without using a call.
If a quota refusal omits the reset time, EvoLoop checks `agy usage` once. It uses a future reset
reported for a single exhausted model pool. If the result is ambiguous or unavailable, the
running controller can try again after 30 minutes. The log identifies this as a retry time.

Select this backend explicitly in the brief. This example allows 20 calls across all roles.

```yaml
agents:
  backend: antigravity_cli
budget:
  model_calls: 20
```

The defaults `antigravity-default` and `model_default` let the CLI choose the model and reasoning
effort, including for the writer. To override them, check `agy models` and set `agents.default_model`
and `agents.effort` to a supported combination.

Each call uses [headless mode](https://antigravity.google/docs/cli/headless/) in a fresh temporary
directory. EvoLoop passes the prompt through standard input and validates the final structured reply.
It sets session permissions to deny file reads and writes, URL access, shell commands and MCP tools.
The prompt sent to the provider can include source code, results and notes. Use a trusted CLI profile
because global hooks may still run and conversation history may persist.

The command-line flags were checked with `agy` 1.6.1. The integration tests simulate model replies
and require no live account.

## Call limits and roles

For Codex CLI and Antigravity CLI, set a positive `budget.model_calls` for the whole search and
leave `budget.model_dollars` unset. Both report token usage without a dollar price. Sign-in and
quota refusals with no reported usage pause calls and release the reservation. Failed turns with
reported token usage count toward the cap, and the call log keeps the token counts.

Choose harnessed or guided autonomy. The writer returns full block replacements, the analyst records
lessons and the strategist can stay the course or suggest a direction. The controller schedules
work in code. These backends disable fallback models, diff edits, assessor reviews and free-form
steering commands. You can still steer a run with explicit settings and notes.

Both providers receive project context. The evaluator runs generated code separately under the
configured job runner. Use an isolated evaluation environment for untrusted code.

## Defaults

These defaults apply to Claude Code and the Anthropic API.

| Setting | Default | Meaning |
|---|---|---|
| `agents.default_model` | `claude-opus-5-5` | the model every role uses |
| `agents.models` | none | a model for one role, over the default: `{writer: claude-fable-5-2}` |
| `agents.effort` | `medium` | how hard the model reasons, for every role |
| `agents.efforts` | `{writer: high}` | an effort for one role, over the default |
| `agents.fallbacks` | `default` | a request the model declines is answered by another model, where the API offers that |

`evoloop plan` shows the model and effort of each role beside what it is likely to cost, and what the
same search would cost on each current model.

## Changing models

At setup, in `brief.yaml` or by answer:

```
evoloop brief mysearch --answer agents.default_model=claude-sonnet-5-5 --answer agents.effort=high
evoloop brief mysearch --answer 'agents.models={"writer": "claude-fable-5-2"}' --answer 'agents.efforts={"writer": "xhigh", "analyst": "low"}'
```

During a run; the change applies from the next call, and is in the ledger:

```
evoloop set mysearch --name r1 agents.default_model=claude-sonnet-5-5 --by "Your Name"
evoloop set mysearch --name r1 'agents.efforts={"writer": "max"}' --by "Your Name"
```

A common arrangement is a stronger model for the writer and a cheaper one for the roles that read and
summarise:

```yaml
agents:
  default_model: claude-sonnet-5-5
  models: {writer: claude-opus-5-5}
  effort: low
  efforts: {writer: high, strategist: medium}
```
To use several models for the writer, `agents.writer_mix` shares the writer calls between models, for instance a
fast one for most designs and a strong one for a fifth of them; see [the writers](moves.md#writer-model-mix).
The cost estimate prices an average writer call by the shares.


## Available models

`evoloop menu models` prints this list. Prices are Anthropic's first-party API rates in dollars per
million tokens as of 2026-12-23; they may have changed, and other platforms price separately.

| Model | Input | Output | Effort levels | Its own default |
|---|---|---|---|---|
| `claude-opus-5-5` | $4 | $20 | low, medium, high, xhigh, max | medium |
| `claude-sonnet-5-5` | $2 | $10 | low, medium, high, xhigh, max | high |
| `claude-haiku-5-5` | $0.10 | $0.50 | low, medium, high, xhigh, max | medium |
| `claude-fable-5-2` | $8 | $40 | low, medium, high, xhigh, max | high |

[The menu](menu.md#models) lists the other priced models too. That includes Claude Opus 5.6 and
Sonnet 5.6, released on 2026-12-21 at the prices of Opus 5.5 and Sonnet 5.5: they are on the list so that
their calls are priced, but setup does not offer them and neither is the default.

- Another model. Any model id can be given. One that is not on the list is priced only if you give
  `agents.prices`, and its effort is sent as you set it.
- Your own prices. `agents.prices: {model: {input: x, output: y}}` always wins over the list. Use
  it when prices have changed or you are on another platform's rates.
- Without a price the spend cap cannot count a model's calls: the plan warns, and a capped run
  pauses after three calls with no cost.

## Effort

| Level | Use |
|---|---|
| `low` | the least reasoning and the fewest tokens; simple, high-volume calls |
| `medium` | the default for every role but the writer |
| `high` | the default for the writer |
| `xhigh` | between high and max; not accepted by the 4.6 models |
| `max` | the most reasoning, when correctness matters more than cost |
| `model_default` | send no effort; the model uses its own default |

Effort decides how much the model reasons before it answers. That reasoning is billed as output
tokens, so higher effort costs more and takes longer; on the most capable models a single call at high
effort can take minutes (`agents.call_timeout_seconds`, 900 by default).

The plan warns when an effort does not suit a model on the list (`xhigh` on a 4.6 model, any effort on
`claude-haiku-4-5`), and such an effort is left out of the request rather than sent to fail.

Whether more effort finds better designs on your problem is not known in advance. The scorecard shows
the writer's forecasts against outcomes and what each move returned, before and after a change of
effort or model, since the ledger records when it changed.

## Effect on cost

The built-in formula example at 100 designs, with the defaults, as `evoloop plan` prints it:

```
What the agents will cost (an estimate, for 100 designs):
  writer       about 110 (100 to 130) calls, about 674,160 (534,610 to 898,476) tokens, about $5.45 ($3.39 to $8.48)   [claude-opus-5-5, effort high]
  analyst      about 12 (12 to 15) calls, about 50,975 (49,725 to 63,420) tokens, about $0.30 ($0.28 to $0.41)   [claude-opus-5-5, effort medium]
  strategist   about 10 (7 to 13) calls, about 33,128 (21,585 to 45,670) tokens, about $0.19 ($0.12 to $0.29)   [claude-opus-5-5, effort medium]
  assessor     about 6 (6 to 6) calls, about 45,644 (44,894 to 46,768) tokens, about $0.24 ($0.23 to $0.27)   [claude-opus-5-5, effort medium]
  in all       about 138 (125 to 164) calls, about 803,906 (650,814 to 1,054,334) tokens, about $6.18 ($4.02 to $9.45)

The same search with another model for every role (agents.default_model; yours is claude-opus-5-5):
  claude-opus-5-5      about $6.18 ($4.02 to $9.45)   ($4 in, $20 out per million tokens; the default Opus)
  claude-sonnet-5-5    about $3.10 ($2.01 to $4.71)   ($2 in, $10 out per million tokens; the default Sonnet: faster and cheaper)
  claude-haiku-5-5     about $0.16 ($0.10 to $0.24)   ($0.1 in, $0.5 out per million tokens; the cheapest; the price is for prompts up to 100K tokens)
  claude-fable-5-2     about $12.39 ($8.04 to $18.87)   ($8 in, $40 out per million tokens; the most capable; single calls can take minutes)
```

Two cautions on reading it:

- The estimate does not count the model's reasoning. The figures above are the same at every
  effort; the real cost rises with effort. Once a run has made a few calls, `evoloop estimate --name`
  uses its measured cost per call, which includes the reasoning.
- The example's code is a few lines long. A real model's blocks are far larger, and so is each call.

See [Budget and cost](cost.md) for how the estimate is made and how far
to trust it.

## Backends

Choose the search backend independently of the [coding agent](get-started.md#which-coding-agent)
you use for setup. [Extending evoloop](extending.md) explains how to add another provider.

| `agents.backend` | Model and effort are sent as | Cost comes from |
|---|---|---|
| `anthropic_api` | the Messages API's `model`, and `output_config.effort` | tokens in the reply, times your price or the list's |
| `claude_code` | `claude --print --model ... --effort ...` | the cost the command reports |
| `codex_cli` | `codex exec` with structured output | [call count only](#codex-cli) |
| `antigravity_cli` | `agy` with a JSON schema and streamed input and output | [call count only](#antigravity-cli) |
| `stub` | not used | nothing: no model call is made |

With `agents.fallbacks: default`, on the models where the API offers it, a request the model declines
is answered by another model in the same call instead of being lost; the reply says which model
answered, and the call is priced at that model's rates. `agents.fallbacks: off` switches it off. This
applies to `anthropic_api` only.

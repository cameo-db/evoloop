---
hide:
  - navigation
  - toc
---

<div class="evo-home" markdown>

# evoloop

**evoloop is an open-source, general-purpose AutoResearch loop driven by AI agents.** You give it code
and a way to score that code. AI agents propose changes, every change is evaluated automatically, and the results decide what
is tried next. A search runs for hundreds of experiments and keeps a record of every one. It is MIT
licensed, and the source is on [GitHub](https://github.com/cameo-db/evoloop).

It was built for machine-learning research, where it searches for better architectures, tunes training
recipes, distils large models into smaller ones, and maps the trade-off between accuracy and size. The
same loop works on any code that a script can score, such as an algorithm or a data pipeline.

You stay in charge of a search. You decide what may change and how much may be spent, you approve the
plan before anything runs, and you can redirect the search while it is running.

[Get started](get-started.md){ .md-button .md-button--primary }
[How it works](how-it-works.md){ .md-button }
[GitHub](https://github.com/cameo-db/evoloop){ .md-button }

## How it works

You mark the parts of your code that may change and provide an *evaluator*: a script that runs one
version of the code and reports its score. For a model, the marked parts might be the architecture, the
loss or the training recipe, and the evaluator trains the model and reports its validation score.
evoloop then runs an evolutionary search over the marked parts.

<figure class="evo-figure">
<svg class="evo-fig" viewBox="0 0 1040 592" role="img" aria-label="How a search runs. The controller, which is code, is at the centre. It sends the writer, an LLM call, a request with the kind of move, the parents' code, recent results and lessons, and the writer returns proposed code. The controller checks the edit and sends the design to the evaluator, your script, which runs as parallel jobs and returns a score or an error. The controller records every design and result in the run records and reads them for the next proposal. The researcher supplies the brief, can steer during the run, and reads the leaderboard. An optional analyst and strategist, also LLM calls, read the results every few designs and return lessons and schedule changes. A skill optionally supplies settings and guidance, and CAMEO optionally supplies earlier designs and receives the study file.">
  <defs>
    <marker id="evo-k" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#4a5059"/></marker>
    <marker id="evo-a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#8c95a1"/></marker>
  </defs>
  <g fill="none" stroke="#4a5059" stroke-width="2.5">
    <path d="M388 140 H254" marker-end="url(#evo-k)"/>
    <path d="M252 186 H386" marker-end="url(#evo-k)"/>
    <path d="M652 140 H786" marker-end="url(#evo-k)"/>
    <path d="M788 186 H654" marker-end="url(#evo-k)"/>
    <path d="M495 318 V224" marker-end="url(#evo-k)"/>
    <path d="M545 222 V316" marker-end="url(#evo-k)"/>
    <path d="M252 354 H386" marker-end="url(#evo-k)"/>
    <path d="M388 400 H254" marker-end="url(#evo-k)"/>
  </g>
  <g fill="none" stroke="#8c95a1" stroke-width="2.5" stroke-dasharray="7 6">
    <path d="M652 354 H786" marker-end="url(#evo-a)"/>
    <path d="M788 400 H654" marker-end="url(#evo-a)"/>
    <path d="M520 60 V96" marker-end="url(#evo-a)"/>
    <path d="M520 436 V474" marker-start="url(#evo-a)" marker-end="url(#evo-a)"/>
  </g>
  <g stroke-width="2.5">
    <rect x="20" y="100" width="230" height="120" rx="14" fill="#e6eefb" stroke="#2a5db0"/>
    <rect x="390" y="100" width="260" height="120" rx="14" fill="#e7f2ea" stroke="#3a7d4b"/>
    <rect x="802" y="88" width="230" height="120" rx="14" fill="#f1f3f5" stroke="#c3c9d0"/>
    <rect x="796" y="94" width="230" height="120" rx="14" fill="#f1f3f5" stroke="#b0b7bf"/>
    <rect x="790" y="100" width="230" height="120" rx="14" fill="#f1f3f5" stroke="#9aa3ad"/>
    <rect x="20" y="320" width="230" height="110" rx="14" fill="#f1f3f5" stroke="#9aa3ad"/>
    <rect x="390" y="320" width="260" height="110" rx="14" fill="#e7f2ea" stroke="#3a7d4b"/>
    <rect x="790" y="320" width="230" height="110" rx="14" fill="#e6eefb" stroke="#2a5db0" stroke-dasharray="7 6"/>
    <rect x="370" y="18" width="300" height="40" rx="12" fill="#ffffff" stroke="#9aa3ad" stroke-dasharray="7 6"/>
    <rect x="370" y="480" width="300" height="40" rx="12" fill="#ffffff" stroke="#9aa3ad" stroke-dasharray="7 6"/>
  </g>
  <g text-anchor="middle" font-weight="700" font-size="22">
    <text x="135" y="142" fill="#2a5db0">Writer</text>
    <text x="520" y="134" fill="#3a7d4b">Controller</text>
    <text x="905" y="142" fill="#1c1f23">Evaluator</text>
    <text x="135" y="358" fill="#1c1f23">Researcher</text>
    <text x="520" y="358" fill="#3a7d4b">Run records</text>
    <text x="905" y="358" fill="#2a5db0" font-size="20">Analyst · Strategist</text>
  </g>
  <g text-anchor="middle" font-size="15" fill="#1c1f23">
    <text x="135" y="170">writes or revises the code,</text>
    <text x="135" y="190">an LLM call with no tools</text>
    <text x="520" y="160">picks the move and the parents</text>
    <text x="520" y="180">checks every edit</text>
    <text x="520" y="200">holds the budget and limits</text>
    <text x="905" y="170">your script, run as jobs:</text>
    <text x="905" y="190">fits and scores each design</text>
    <text x="135" y="386">sets the task, the score</text>
    <text x="135" y="406">and what may change</text>
    <text x="520" y="386">designs, scores, lineages,</text>
    <text x="520" y="406">every call and every change</text>
    <text x="905" y="386">optional LLM calls,</text>
    <text x="905" y="406">every few designs</text>
    <text x="520" y="43"><tspan font-weight="700">Skill</tspan> · settings and guidance for a goal</text>
    <text x="520" y="505"><tspan font-weight="700">CAMEO</tspan> · earlier designs in, study file out</text>
  </g>
  <g font-size="14" font-style="italic" fill="currentColor" text-anchor="middle">
    <text x="320" y="113">move, parents' code,</text>
    <text x="320" y="130">results, lessons</text>
    <text x="320" y="207">proposed code</text>
    <text x="720" y="130">checked design</text>
    <text x="720" y="207">score or error</text>
    <text x="485" y="266" text-anchor="end">reads for the</text>
    <text x="485" y="284" text-anchor="end">next proposal</text>
    <text x="555" y="266" text-anchor="start">records design</text>
    <text x="555" y="284" text-anchor="start">and result</text>
    <text x="320" y="344">brief, steering</text>
    <text x="320" y="421">leaderboard</text>
    <text x="720" y="344">results</text>
    <text x="720" y="421">lessons, schedule</text>
  </g>
  <g font-size="14" fill="currentColor">
    <rect x="20" y="554" width="28" height="18" rx="5" fill="#e6eefb" stroke="#2a5db0" stroke-width="2"/>
    <text x="56" y="568">LLM calls</text>
    <rect x="146" y="554" width="28" height="18" rx="5" fill="#e7f2ea" stroke="#3a7d4b" stroke-width="2"/>
    <text x="182" y="568">evoloop code and files</text>
    <rect x="356" y="554" width="28" height="18" rx="5" fill="#f1f3f5" stroke="#9aa3ad" stroke-width="2"/>
    <text x="392" y="568">you and your script</text>
    <rect x="546" y="554" width="28" height="18" rx="5" fill="none" stroke="#9aa3ad" stroke-width="2" stroke-dasharray="5 4"/>
    <text x="582" y="568">optional</text>
  </g>
</svg>

</figure>

A search repeats the same steps until its budget of evaluations is spent. The *controller*, which is
code, picks the kind of change and the parents. The *writer*, an LLM call, returns the code: an edit to
a parent, a crossover of two parents, or something new. The controller checks the edit, and your
evaluator fits and scores the design as a job, alongside others. Every result goes into the run
records, and the next proposal is made from them. Every few designs an *analyst* agent summarizes what
has and has not worked, and the writer reads those lessons. A *strategist* agent can shift effort
between new designs and refinement.

The agents propose and advise. Everything else is deterministic code: choosing which designs become
parents, rejecting any proposal that edits code you did not mark, stopping weak training runs early,
keeping test-set results away from the agents, and enforcing the budget. The method follows
[FunSearch and AlphaEvolve](compared.md), adapted to searches in which every evaluation is a full
training run and the researcher wants to steer.

[How it works →](how-it-works.md)

## Lineages

Editing only the current best design tends to converge on the first idea that works. By default
evoloop keeps several *lineages* going. A lineage is one founding design and its descendants.

<figure class="evo-figure">
<svg class="evo-fig" viewBox="0 0 1000 410" role="img" aria-label="Schematic of lineages in one search, as validation score against evaluations. In the explore phase three lineages are founded: a CNN baseline, a dilated CNN and a transformer. The first runs of each are protected. The baseline stops improving and is retired. In the exploit phase a crossover of the dilated CNN and the transformer founds a hybrid lineage, which ends with the best score.">
  <rect x="70" y="50" width="534" height="290" fill="#3a7d4b" opacity="0.07"/>
  <path d="M604 50 V340" stroke="#8c95a1" stroke-width="1.5" stroke-dasharray="5 6"/>
  <path d="M70 44 V340 H966" stroke="#8c95a1" stroke-width="2" fill="none"/>
  <path d="M64 54 L70 42 L76 54 M954 334 L966 340 L954 346" stroke="#8c95a1" stroke-width="2" fill="none"/>
  <g font-size="17" font-weight="700" fill="currentColor"><text x="82" y="34">Explore</text><text x="616" y="34">Exploit</text></g>
  <path d="M90 313 L135 294 L180 286 L225 286 L270 286 L315 286 L360 286 L405 286 L450 286" stroke="#a3abb3" stroke-width="3" fill="none" stroke-linejoin="round"/>
  <circle cx="90" cy="313" r="6" fill="#ffffff" stroke="#a3abb3" stroke-width="2.5"/>
  <circle cx="135" cy="294" r="6" fill="#ffffff" stroke="#a3abb3" stroke-width="2.5"/>
  <circle cx="180" cy="286" r="6" fill="#a3abb3"/>
  <circle cx="225" cy="286" r="6" fill="#a3abb3"/>
  <circle cx="270" cy="286" r="6" fill="#a3abb3"/>
  <circle cx="315" cy="286" r="6" fill="#a3abb3"/>
  <circle cx="360" cy="286" r="6" fill="#a3abb3"/>
  <circle cx="405" cy="286" r="6" fill="#a3abb3"/>
  <circle cx="450" cy="286" r="6" fill="#a3abb3"/>
  <path d="M481 277 L499 295 M481 295 L499 277" stroke="#a3abb3" stroke-width="3" fill="none"/>
  <path d="M150 281 L200 251 L255 227 L315 205 L380 189 L445 178 L510 170 L570 165 L640 159 L710 159 L780 156 L850 156" stroke="#5f6b73" stroke-width="3" fill="none" stroke-linejoin="round"/>
  <circle cx="150" cy="281" r="6" fill="#ffffff" stroke="#5f6b73" stroke-width="2.5"/>
  <circle cx="200" cy="251" r="6" fill="#ffffff" stroke="#5f6b73" stroke-width="2.5"/>
  <circle cx="255" cy="227" r="6" fill="#5f6b73"/>
  <circle cx="315" cy="205" r="6" fill="#5f6b73"/>
  <circle cx="380" cy="189" r="6" fill="#5f6b73"/>
  <circle cx="445" cy="178" r="6" fill="#5f6b73"/>
  <circle cx="510" cy="170" r="6" fill="#5f6b73"/>
  <circle cx="570" cy="165" r="6" fill="#5f6b73"/>
  <circle cx="640" cy="159" r="6" fill="#5f6b73"/>
  <circle cx="710" cy="159" r="6" fill="#5f6b73"/>
  <circle cx="780" cy="156" r="6" fill="#5f6b73"/>
  <circle cx="850" cy="156" r="6" fill="#5f6b73"/>
  <path d="M430 332 L480 308 L535 259 L590 232 L645 213 L705 202 L765 200" stroke="#5f6b73" stroke-width="3" fill="none" stroke-linejoin="round"/>
  <circle cx="430" cy="332" r="6" fill="#ffffff" stroke="#5f6b73" stroke-width="2.5"/>
  <circle cx="480" cy="308" r="6" fill="#ffffff" stroke="#5f6b73" stroke-width="2.5"/>
  <circle cx="535" cy="259" r="6" fill="#5f6b73"/>
  <circle cx="590" cy="232" r="6" fill="#5f6b73"/>
  <circle cx="645" cy="213" r="6" fill="#5f6b73"/>
  <circle cx="705" cy="202" r="6" fill="#5f6b73"/>
  <circle cx="765" cy="200" r="6" fill="#5f6b73"/>
  <path d="M640 159 Q668 158 686 153 M645 213 Q682 200 688 156" stroke="#2a5db0" stroke-width="2.5" fill="none" stroke-dasharray="6 5"/>
  <path d="M690 151 L740 135 L795 119 L850 105 L905 94 L950 86" stroke="#2a5db0" stroke-width="3" fill="none" stroke-linejoin="round"/>
  <circle cx="690" cy="151" r="6" fill="#ffffff" stroke="#2a5db0" stroke-width="2.5"/>
  <circle cx="740" cy="135" r="6" fill="#ffffff" stroke="#2a5db0" stroke-width="2.5"/>
  <circle cx="795" cy="119" r="6" fill="#2a5db0"/>
  <circle cx="850" cy="105" r="6" fill="#2a5db0"/>
  <circle cx="905" cy="94" r="6" fill="#2a5db0"/>
  <circle cx="950" cy="86" r="6" fill="#2a5db0"/>
  <circle cx="950" cy="86" r="13" fill="none" stroke="#2a5db0" stroke-width="2.5"/>
  <g font-size="16" font-weight="700" fill="currentColor">
    <text x="196" y="310">CNN baseline</text>
    <text x="862" y="161">Dilated CNN</text>
    <text x="777" y="205">Transformer</text>
    <text x="748" y="100" fill="#2a5db0">Hybrid</text>
  </g>
  <text x="706" y="183" font-size="14" font-style="italic" fill="#2a5db0">crossover</text>
  <g font-size="14" fill="currentColor" opacity="0.85">
    <text x="70" y="366">evaluations</text>
    <text transform="translate(52 250) rotate(-90)">validation score</text>
    <circle cx="610" cy="361" r="6" fill="#ffffff" stroke="#5f6b73" stroke-width="2.5"/><text x="624" y="366">protected run</text>
    <path d="M740 355 l12 12 m-12 0 l12 -12" stroke="#a3abb3" stroke-width="3" fill="none"/><text x="762" y="366">retired</text>
    <path d="M836 361 h30" stroke="#2a5db0" stroke-width="2.5" stroke-dasharray="6 5"/><text x="874" y="366">crossover</text>
  </g>
</svg>
</figure>

In this schematic three lineages are founded while the search explores. A new lineage's first runs are
protected from comparison with the others, so the transformer survives a poor start. The baseline stops
improving and is retired. Later the search exploits what it has found: it refines the leading lineages
and crosses two of them, and the hybrid ends up best.

Lineages are one of five selection strategies. The others are a MAP-Elites archive, tournament
selection as in regularized evolution, a Pareto front over the score and a second measure such as model
size, and greedy hill climbing. Any of them can run as islands, as in FunSearch.

[Parent selection →](parents.md) · [Schedule →](schedule.md)

## Agents and autonomy

Only the writer is required. The analyst and the strategist run in the default configuration and can
be turned off. An assessor reviews, for you, how well the other agents are doing. A coordinator, which
chooses the kind of change for each proposal, is off unless you ask for more autonomy.

One setting controls how much the agents decide. At one end the controller plans every step and the
agents only write code. At the other, agents also choose what kind of change to make and adjust the
schedule. At every level the controller holds the budget, your limits, and the rule that only marked
code can change.

[Agents →](agents.md)

## Skills

A skill is a file of search settings and agent guidance for one goal: raising a score, distilling a
teacher into a student, mapping an accuracy-size frontier, fine-tuning, speeding up an algorithm.
evoloop runs without one. With one, you supply less yourself. The library has seventeen, and the one you
choose is copied into your search folder, where you can edit it. You can also write your own, for any
goal, without following the library.

[Choose a skill →](which-search.md) · [Edit or merge a skill →](skills.md) · [Write a skill →](custom-skills.md)

## Running a search

The simplest way is from a coding agent such as Claude Code. Open the repository there and say what
you want to optimize. The agent marks the code with you, writes the evaluator, asks the setup
questions, and shows you a plan with a cost estimate. Nothing is spent until you approve the plan. The
agent then launches the search, reports on it, and turns your feedback into changes to the running
search. Every step is also a command you can run yourself.

Training runs on a workstation or a Slurm cluster. You can choose the [agent backend](models.md#backends)
independently of the coding agent you use for setup. Choose the Anthropic API, Claude Code,
[Codex CLI](models.md#codex-cli) or [Antigravity CLI](models.md#antigravity-cli) for live calls.
The stub backend runs offline.

[Get started →](get-started.md) · [Monitor and steer a search →](steering.md) · [Budget and cost →](cost.md)

## CAMEO

[CAMEO](https://cameo-db.github.io) is a public database of trained models with their code and
scores, and it already holds searches run with evoloop. A search can start from designs in CAMEO, and
every search is saved in CAMEO's format so that it can be deposited there.

[Start from earlier designs →](warm-start.md) · [Save and deposit the study →](study.md)

## Extending

The library skills, run types and strategies are starting points. Without touching the code you can
write your own skill, schedule, metrics and limits, and replace the LLM with a proposer of your own. A
new strategy, scheduler or LLM backend is a short module.

[Extending evoloop →](extending.md)

## Disclaimer

Every AutoResearch method is a search, and how a search is run changes what it finds. No strategy,
preset or custom configuration is guaranteed to find the best design. evoloop is infrastructure for
running different kinds of search and recording what each one did. The agents add variability of
their own: an LLM does not return the same proposal twice, so two runs of the same search can end in
different places. Treat the result of a search as a candidate, and check it on held-out data.

[Limitations →](limitations.md)

</div>

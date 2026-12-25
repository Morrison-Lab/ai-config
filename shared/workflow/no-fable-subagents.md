# Fable: use it when it is the best fit, and say why

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#consider-fable-for-every-model-choice-say-why-when-you-use-it) to keep it out of the always-loaded context;
that section keeps the rule's core and a link here.

The rule is the user's, verbatim: "use fable without my approval when appropriate; just explain your reasoning" (Ezra, 2026-12-24).
It applies to subagents, `Workflow` `agent()` calls, threads and sessions.
It replaces the 2026-09-01 directive that every Fable launch needed explicit, specific permission ([ai-config#2927](https://github.com/Morrison-Lab/ai-config/issues/2927)).

"Appropriate" means Fable is the best fit for this task, such as hard reasoning, a large content pass or an adversarial review.
Bounded edits, lookups and mechanical work still go to a cheaper tier.

## Where the reason goes

- **Subagent:** pass `model: "fable"` and put a line `Fable-reason: <why Fable fits this task>` (four words or more) in the prompt.
- **Thread or session:** write `Fable: best fit because <why>` in the `Model-fit:` line.
- **The user:** say in your reply that you used Fable and why.
  A reason buried in a prompt is not one they were told.

## Nothing inherits Fable

An `Agent` call that omits `model` inherits the conductor's model.
In a Fable session that makes the cheapest thing to type the most expensive thing to run, and nothing reports the substitution: the call reads as "default", the transcript records `claude-fable-5-1`, and the account hits its usage limit.
Measured 2026-09-01: 10 launches in one session, 8 of them inherited Fable (six adversarial reviews, two sidecars), and only the two that set `model: sonnet` did not.
Nobody chose those launches, so there was no reasoning to explain.
`hooks/no-fable-subagent.py` denies an `Agent` launch that names Fable without a reason, or that omits `model` while the session's own model is Fable, and warns on a `Workflow` launch in a Fable session, whose `agent()` calls it cannot inspect.
The persona files under `.claude/agents/` and `.opencode/agents/` deliberately carry no `model:` (per `skills/agent-builder/SKILL.md`, the tier is pinned at the call site so one persona serves every tier), which is exactly why the call site has to name it.

## Workflow calls

A `Workflow` `agent()` call inherits the same way, so each one passes `model`, with the reason stated for Fable.

## Going back to ask-first

Set `AI_CONFIG_FABLE_ASK_FIRST=1` to require the user's yes for each launch again.
The launch hooks then deny a Fable subagent unless `FABLE_SUBAGENT_OK=1` is set for that one approved command, and require the yes in a thread's `Fable:` field.

## Do and don't

- **Do:** consider Fable on every model choice, and when it is the best fit, launch on it and tell the user why.
- **Do:** pass `model` on every `Agent` call, `sonnet` or `haiku` for bounded or mechanical work.
- **Don't:** ask permission for a Fable launch while ask-first is off.
- **Don't:** name Fable with a reason copied from another launch, or one that fits any task.
- **Don't:** omit `model` and let the launch inherit, which in a Fable session is a Fable launch nobody chose.

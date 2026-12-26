# Use Fable without asking, judiciously, and say why

Moved from [`CLAUDE.md`](../../CLAUDE.md#consider-fable-for-every-model-choice-and-use-it-judiciously-with-a-stated-reason) to keep it out of the always-loaded context;
that section keeps the rule's core and a link here.

The rule is the user's, verbatim: "you can use fable without my approval;
just be judicious and explain yourself" (Ezra, 2026-12-24).
Launching on Fable needs no decision card and no grant.

- **Judicious:** consider Fable on every model choice, and use it when the task needs it, such as hard reasoning, a large content pass or an adversarial review where a cheaper tier is likely to fall short.
  Bounded and mechanical work goes to `sonnet` or `haiku`.
- **Explain yourself:** put the reason in the launch, and tell the user in your reply that you used Fable and why.
  A subagent launch carries a `Fable: <why this task needs it>` line in its prompt;
  a thread start carries the reason in its `Model-fit:` line ([`select-model`](../../skills/select-model/SKILL.md)).

An `Agent` call that omits `model` inherits the conductor's model.
In a Fable session that makes the cheapest thing to type the most expensive thing to run, and nothing reports the substitution: the call reads as "default", the transcript records `claude-fable-5-1`, and the account hits its usage limit.
Measured 2026-09-01: 10 launches in one session, 8 of them inherited Fable (six adversarial reviews, two sidecars), and only the two that set `model: sonnet` did not (ai-config#2927).
The persona files under `.claude/agents/` and `.opencode/agents/` deliberately carry no `model:` (per `skills/agent-builder/SKILL.md`, the tier is pinned at the call site so one persona serves every tier), which is exactly why the call site has to name it: every `Agent()`, `Task`, or `Workflow` `agent()` invocation passes `model`.

`hooks/no-fable-subagent.py` is the mechanism: it denies an `Agent` launch that names Fable without a `Fable:` reason line, or that omits `model` while the session's own model is Fable, and warns on a `Workflow` launch in a Fable session, whose `agent()` calls it cannot inspect.
It checks that a reason is written, not that the reason is good or that the user was told.

- **Do:** name Fable when it is the best fit, with a reason about this task, and report it to the user.
- **Don't:** ask permission for a Fable launch.
- **Don't:** use Fable for a lookup, a bounded edit or another job a cheaper tier does well.
- **Don't:** omit `model` and let the launch inherit, which in a Fable session is a Fable launch nobody chose.

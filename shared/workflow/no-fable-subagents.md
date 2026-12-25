# Choose Fable with reasons, never by default

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#consider-fable-for-every-model-choice-explain-the-reasoning-when-you-pick-it) to keep it out of the always-loaded context;
that section keeps the rule's core and a link here.

Agents may launch a subagent, thread or session on Fable without asking when it is the best fit for the task, and must write down the reasoning (Ezra, 2026-12-24: "use fable without my approval when appropriate;
just explain your reasoning").
This replaces the rule that each Fable launch needed Ezra's explicit yes ([ai-config#2927](https://github.com/Morrison-Lab/ai-config/issues/2927), 2026-09-01, and [ai-config#5837](https://github.com/Morrison-Lab/ai-config/issues/5837), 2026-11-18).

"Appropriate" is a judgment about the task: hard reasoning, a large content pass, or an adversarial review of subtle work, where a lighter model would probably miss something that matters.
A lookup, a bounded edit or other mechanical work goes to a lighter tier ([`select-model`](../../skills/select-model/SKILL.md)).

What has not changed is that Fable must be chosen.
An `Agent` call that omits `model` inherits the conductor's model, so in a Fable session the shortest call to type runs on Fable, with no reasoning recorded anywhere.
Measured 2026-09-01: 10 launches in one session, 8 of them inherited Fable (six adversarial reviews, two sidecars), and the account then hit its usage limit.

Where the reasoning goes:

- **The user:** your next message to them says that you used Fable and why this task needed it, since they do not read launch prompts.
  No hook checks this, because a hook cannot tell which message explains which launch;
  the adversarial reviewer does.
- **A subagent:** a line in its prompt, `Model-fit: fable -- <why it fits this task>; Alternative: <model> -- <why it was rejected>`.
  `hooks/no-fable-subagent.py` denies a launch that names Fable without that line, and one that omits `model` while the session itself runs on Fable.
- **A thread or session:** the full `Model-fit:` line, ending in `Fable: chosen because <what this task needs from it>`, which `hooks/require-model-choice.py` checks.
- **A `Workflow`:** a comment beside each `agent()` call that sets `model` to Fable.
  The hook cannot read those calls, so in a Fable session it only warns.

The persona files under `.claude/agents/` and `.opencode/agents/` deliberately carry no `model:` (per `skills/agent-builder/SKILL.md`, the tier is pinned at the call site so one persona serves every tier), so every `Agent()`, `Task`, or `Workflow` `agent()` invocation passes `model`.

- **Do:** consider Fable on every model choice (Ezra, 2026-11-18: "you should always consider using it").
- **Do:** launch on it without a decision card when it is the best fit, with reasons about this task.
- **Do:** pass `model` on every `Agent` call, `sonnet` or `haiku` for bounded or mechanical work.
- **Don't:** omit `model` and let the launch inherit, which in a Fable session is a Fable launch nobody chose.
- **Don't:** give a reason that would fit any task ("it is the strongest model"), or reuse the last launch's reason.
- **Don't:** read this as leave to use a pay-per-use API, which is never allowed ([`manage-quota`](manage-quota.md)).

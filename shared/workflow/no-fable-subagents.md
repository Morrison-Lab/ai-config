# Pick Fable when it fits, and explain every Fable pick

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#consider-fable-for-every-model-choice-explain-every-fable-pick) to keep it out of the always-loaded context;
that section keeps the rule's one-sentence core and a link here.

An `Agent` call that omits `model` inherits the conductor's model.
In a Fable session that makes the cheapest thing to type the most expensive thing to run, and nothing reports the substitution: the call reads as "default", the transcript records `claude-fable-5-1`, and the account hits its usage limit.
Measured 2026-09-01: 10 launches in one session, 8 of them inherited Fable (six adversarial reviews, two sidecars), and only the two that set `model: sonnet` did not.

The rule now is the user's, verbatim: "use fable without my approval when appropriate;
just explain your reasoning" (Ezra, 2026-12-25).
It replaced the older rule that each Fable launch needed his explicit yes for that launch (2026-09-01, 2026-11-18).
So a Fable pick needs no approval, but it does need a reason about this task, such as the depth of reasoning it calls for or the cost of a wrong answer, written where a reader of the launch can see it, and repeated in the reply that reports the launch.
"Fable is the strongest model" is not a reason about the task.

`hooks/no-fable-subagent.py` is the mechanism.
It lets an `Agent` launch that names Fable through only when its prompt carries a `Fable-fit: <reason>` line of at least four words with no template placeholder, denies every launch that omits `model` while the session's own model is Fable, since nobody chose that one, and warns on a `Workflow` launch in a Fable session, whose `agent()` calls it cannot inspect.
`hooks/require-model-choice.py` does the same for a thread start: its `Fable:` field either says why Fable fits or says why it is not the best fit.
The persona files under `.claude/agents/` and `.opencode/agents/` deliberately carry no `model:` (per `skills/agent-builder/SKILL.md`, the tier is pinned at the call site so one persona serves every tier), which is exactly why the call site has to name it: every `Agent()`, `Task`, or `Workflow` `agent()` invocation passes `model`, and the hook denies the Claude Code launch that does not.

- **Do:** consider Fable on every model choice, and when it would be the best fit, pick it without asking.
- **Do:** give the pick a reason about this task, in a `Fable-fit:` line in the `Agent` prompt or the `Fable:` field of a thread's `Model-fit:` line, and say the same reason in your reply.
- **Do:** pass `model` on every `Agent` call, `sonnet` or `haiku` for bounded or mechanical work.
- **Don't:** pick Fable with a reason that would fit any task, or with no reason at all.
- **Don't:** omit `model` and let the launch inherit, which in a Fable session is a Fable launch nobody chose.
- **Don't:** ask Ezra on a decision card whether to use Fable: the 2026-12-25 rule hands that choice to you.

(Earlier directive, 2026-09-01: "have you been spawning subagents using fable?
don't ever do that without my explicit specific permission", tracked as ai-config#2927.
The 2026-12-25 directive above replaces its permission requirement and keeps its concern: no Fable launch that nobody chose.)

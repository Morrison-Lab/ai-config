---
name: select-model
description: "Select Claude model for task."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# select-model — Choose the right Claude model

Determine which Claude model (Fable, Haiku, Sonnet, or Opus) is
best for your task. Runs in **procedural mode** (decision tree reference) or
**executable mode** (analyze a task and recommend a model with optional config update).

## Procedure

### Model tiers at a glance

Name a family (`fable`, `opus`, `sonnet`, `haiku`), not a version.
Claude Code [resolves the alias to a recommended version of that family](https://code.claude.com/docs/en/model-config), so a setting with an alias does not go stale.
Pin a full model id only when a result must be reproduced.

**Fable / Opus** (Tier 1: Conductor & Deep Reasoning)
- Highest reasoning depth, strategic planning, adversarial review
- Handles ambiguous requirements, complex architectural refactors, multi-step dependencies
- Best for: Orchestrator session conductor, adversarial self-review, subtle debugging, security analysis
- Strategy: Use for high-leverage judgment, planning, and final auditing

**Sonnet** (Tier 2: High-Velocity Execution)
- Balanced: strong coding capability, fast execution, cost-effective
- Handles task execution, test generation, refactoring, boilerplate
- Best for: Subagent worker execution, feature implementation from clear specs, documentation
- Strategy: Delegate bounded implementation sub-tasks to maximize speed and token efficiency

**Haiku** (Tier 3: Fast Verification & Scans)
- Speed + lightweight focused reasoning
- Best for: Simple queries, single-file regex/syntax checks, triage, shallow unit tests
- Limitations: Not suited for cross-file architecture or deep review

### Orchestrator-Worker Delegation Pattern

When orchestrating complex or multi-step work:
1. **Conductor (Tier 1):** Breaks down the objective into modular, bounded sub-tasks with strict checklists and unambiguous acceptance criteria.
2. **Workers (Tier 2/3):** Subagents execute bounded tasks with tight stop conditions (preventing open-ended token burns or side quests).
3. **Verification (Tier 1):** Conductor audits worker diffs and runs adversarial review before committing.

### Decision tree: Pick your model

1. **Is the task trivial or a fast scan?** (single query, shallow check)
   - YES → **Haiku** (save cost)
   - NO → Continue

2. **Is the task bounded implementation from a clear spec?** (writing code, generating tests, refactoring)
   - YES → **Sonnet** (high-velocity executor)
   - NO → Continue

3. **Does the task require high-level orchestration, deep design, or adversarial review?** (architectural decisions, subtle bugs, security audit, orchestrator loop)
   - YES → **Fable / Opus** (most capable)

### Task → Model mapping

| Task Category | Complexity | Recommended Tier | Rationale |
|---|---|---|---|
| Simple query / scan | ⭐ | Tier 3 (Haiku) | Minimal reasoning; speed matters |
| Code snippet / boilerplate | ⭐ | Tier 2 (Sonnet) | Fast and accurate generation |
| Bug fix (clear pattern) | ⭐ | Tier 2 (Sonnet) | Clear problem, straightforward fix |
| Refactor (bounded) | ⭐⭐ | Tier 2 (Sonnet) | Follows established architecture |
| Subagent execution | ⭐⭐ | Tier 2 (Sonnet) | High throughput, token efficient |
| Multi-file architecture | ⭐⭐⭐ | Tier 1 (Fable / Opus) | Needs high reasoning; conductor tier |
| Subtle bug hunt | ⭐⭐⭐ | Tier 1 (Fable / Opus) | Deep lateral reasoning required |
| Adversarial review | ⭐⭐⭐ | Tier 1 (Fable / Opus) | Strict verification against subtle issues |
| Orchestration & planning | ⭐⭐⭐ | Tier 1 (Fable / Opus) | Decomposes task DAGs with stop criteria |

### Model selection factors

- **Reasoning depth:** Tier 3 < Tier 2 < Tier 1
- **Code generation:** Tier 2 provides optimal throughput/cost balance;
  Tier 1 handles architectural nuance
- **Code review:** Tier 1 recommended for adversarial passes
- **Token efficiency:** Use Tier 1 for judgment and Tier 2/3 for generation

### Choosing a model when you start a thread, session or subagent

Starting is the only moment the choice can be made: a message to a running thread cannot change its model.
Choose explicitly and consciously each time (Ezra, 2026-12-02: "what can ensure you actually choose explicitly and consciously each time?").

1. Name the task's category in the mapping table above.
   When another provider could do it, first list the ones this session can reach ([`recm`](../recm/SKILL.md), Step 0).
2. Take the lowest tier that does the job: Haiku for lookups and scans, Sonnet for bounded edits and implementation from a clear spec, Opus for large content passes, hard reasoning and adversarial review.
3. Name the strongest alternative and why it loses for this task.
4. When the pick is the project default, say what about this task makes the default right;
   "it is the default" is not a reason.
5. Consider Fable every time.
   Use it without asking when the task needs it (hard reasoning, a large content pass or an adversarial review where a cheaper tier is likely to fall short), and tell the user you did and why (Ezra, 2026-12-24).
   A subagent launched on Fable carries a `Fable: <why this task needs it>` line in its prompt ([`fable-subagents`](../../shared/workflow/fable-subagents.md)).
6. Pass `model`, and for a thread put this line in the instructions, with reasons written for this task: `Model-fit: <model> -- <why>; Alternative: <model> -- <why not>; Default-fit: <default picks only>; Fable: <why this task needs it | not the best fit because ...>`.

Four layers enforce this, each without the others ([psc, Defense in Depth](https://morrison-lab.github.io/psc/chapters/coding-practices.html#sec-defense-in-depth);
ai-config#6328):

- **Prevention:** `hooks/require-model-choice.py` denies a thread start that lacks `model`, a `Model-fit:` line naming the same model, an `Alternative:` with a reason, a `Default-fit:` for a default pick, or a `Fable:` field, or that reuses an earlier launch's reason word for word.
- **Detection:** `hooks/check-thread-launch-model.py` runs inside each spawned thread and tells it to flag a missing or incomplete note, or a running model that differs from the note.
- **Review:** the [`status`](../status/SKILL.md) skill's model-choice audit lists threads whose launch notes are missing, incomplete or copied.
- **Policy:** this text and AGENTS.md's "Consider Fable for every model choice" section, which hold when the hooks are off.

To decide whether the work belongs in a new thread at all, see [`choose-thread`](../choose-thread/SKILL.md).

### Executable mode (auto-recommend and config update)

Instead of consulting the decision tree manually, invoke the skill with a task
description. The script will analyze complexity, check your current settings,
recommend the right model, and optionally suggest a config update:

```
/select-model --task "I need to refactor a critical payment module with security implications"
```

The script outputs a recommendation and optionally suggests updating `~/.claude/settings.json`
to use the recommended model for future sessions.

## How to use

- **Procedural mode (manual decision tree):** Read this procedure, follow the
  decision tree or task mapping, choose your model.
- **Executable mode (auto-recommend):** Invoke `/select-model --task "<task description>"`
  and the script provides a personalized recommendation and config suggestion.
- **Chained from assess-model-fit:** If `/assess-model-fit` recommends escalation,
  it auto-invokes `select-model` with your task details.
- **Holistic stack recommendation ([recm](../recm/SKILL.md)):** Use `recm` when
  deciding across harnesses (Claude Code, agy, Codex, OpenCode), provider tiers,
  and review engines rather than only Claude model tiers.

## FAQ

**Q: I'm using Haiku but it keeps failing.
What now?**
A: Escalate to Sonnet (Tier 2) or Fable/Opus (Tier 1).
Use this skill to confirm the better tier for your task.

**Q: Opus is expensive.
Can I use Sonnet instead?**
A: Yes.
If your task doesn't need deep architectural design, use Sonnet for execution.
For orchestration or review, stay on Opus, or use Fable when the task needs more than Opus, at a higher cost.

**Q: Should I always use the highest model?**
A: No—higher models are costlier.
Match the model to task complexity.
Use Haiku for simple work, Sonnet for execution, and Fable or Opus for orchestration and adversarial review.

**Q: Can I pick a model manually without using this skill?**
A: Yes. This skill is advisory. You can always override and choose your own model.

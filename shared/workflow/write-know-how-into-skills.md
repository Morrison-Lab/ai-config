# Write every worked-out procedure into a skill

Ezra, 2026-12-03 ([ai-config#6434](https://github.com/Morrison-Lab/ai-config/issues/6434)):
"every time you or any agent figures out how to do something, they must immediately must write it into at least one skill".

A skill is what a later session loads when it starts the same task.
A memory note, a fragment no skill links, or a CLAUDE.md line reaches that session only if it happens to read them,
so know-how kept only there is found again by trial and error.

## What counts

Know-how is anything you figured out about how to do something:
the steps, command, call form, order or workaround that got a task done,
whether it came from a failed first attempt, from reading code or docs, or from a rule that turned out incomplete.
Examples: the API call that a CLI refused and the REST form that worked, the order of steps a render needs, the flag a check needs to run locally.
A plain fact with no steps (a date, a person's preference, a decision) is not know-how;
it goes where [`record-every-decision`](record-every-decision.md) and `ums` already send it.

## Where it goes

- **Do:** in the same turn the procedure works, write it into the skill a later session will load for that task,
  as a step, a Do/Don't pair, or a short example.
- **Do:** pick the skill by the task, not by where the discovery happened:
  a step of driving a PR goes in [`ardi`](../../skills/ardi/SKILL.md) or [`steward`](../../skills/steward/SKILL.md),
  a render step in the repo's render skill, and so on.
  A procedure that holds in one repo only goes in that repo's own skill (`.claude/skills/`, `.github/skills/`) when it has one.
- **Do:** when no skill covers the task, write the procedure into the closest existing skill now,
  and propose a new skill through [`spot-skill-opportunities`](../../skills/spot-skill-opportunities/SKILL.md) and [`skill-builder`](../../skills/skill-builder/SKILL.md).
  The proposal does not wait on recurrence for the write itself.
- **Do:** when a skill already holds a wrong or partial version, fix that skill rather than adding a second copy elsewhere.
- **Do:** name the skill file you changed in your reply (`Skill: <path or PR URL>`).
- **Don't:** leave a working procedure only in project memory, a memory file, a shared fragment no skill links, an issue, a PR description or a chat reply.
  Those may hold it too, in addition to the skill.
  A `memory only: <reason>` line, which satisfies `hooks/no-memory-only-learning.py` for a plain fact, does not excuse a procedure.
- **Don't:** wait for a UMS pass, a merge or the end of the task: "immediately" means the turn it worked.

## When the skill's repository refuses the push

Only after a push to the skill's repository was tried and denied (a PR needs a pushed branch, so the push is the step to try),
file an issue there holding the exact replacement text for the named skill file,
and link it on the `Skill:` line.
The rule is still unmet until that text lands in the skill, so the issue is a handoff, not a substitute.

## Enforcement

[ai-config#6435](https://github.com/Morrison-Lab/ai-config/issues/6435) tracks a `Stop` hook that blocks a turn that reports a worked-out procedure and writes no skill.
`hooks/no-memory-only-learning.py` counts a `SKILL.md` write as repo work, so following this rule satisfies that hook too.
The adversarial reviewer's "Procedures reported as working with no skill write" section is the audit.

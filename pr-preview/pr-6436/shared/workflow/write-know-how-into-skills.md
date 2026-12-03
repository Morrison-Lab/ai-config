# Write every worked-out procedure into a skill

Ezra, 2026-12-03 ([ai-config#6434](https://github.com/Morrison-Lab/ai-config/issues/6434)):
"every time you or any agent figures out how to do something, they must immediately must write it into at least one skill".

A skill is what a later session loads when it starts the same task.
A memory note, a fragment no skill links, or a CLAUDE.md line reaches that session only if it happens to read them,
so know-how kept only there is found again by trial and error.

## What counts

Know-how is a procedure that worked: the steps, command, call form, order or workaround that got a task done after a first attempt failed or before any rule said how.
Examples: the API call that a CLI refused and the REST form that worked, the order of steps a render needs, the flag a check needs to run locally.
A plain fact with no steps (a date, a person's preference, a decision) is not know-how;
it goes where [`record-every-decision`](record-every-decision.md) and `ums` already send it.

## Where it goes

- **Do:** in the same turn the procedure works, write it into the skill a later session will load for that task,
  as a step, a Do/Don't pair, or a short example.
- **Do:** pick the skill by the task, not by where the discovery happened:
  a step of driving a PR goes in [`ardi`](../../skills/ardi/SKILL.md) or [`steward`](../../skills/steward/SKILL.md),
  a render step in the repo's render skill, and so on.
- **Do:** when no skill covers the task, create one with [`skill-builder`](../../skills/skill-builder/SKILL.md),
  or, for a procedure that holds in one repo only, add it to that repo's own skill (`.claude/skills/`, `.github/skills/`).
- **Do:** when a skill already holds a wrong or partial version, fix that skill rather than adding a second copy elsewhere.
- **Do:** name the skill file you changed in your reply (`Skill: <path or PR URL>`).
- **Don't:** leave a working procedure only in project memory, a memory file, a shared fragment no skill links, an issue, a PR description or a chat reply.
  Those may hold it too, in addition to the skill.
- **Don't:** wait for a UMS pass, a merge or the end of the task: "immediately" means the turn it worked.
  When the skill's repo cannot take a push from this session, file the edit as an issue naming the skill file and the exact text, and say so.

## Enforcement

[ai-config#6435](https://github.com/Morrison-Lab/ai-config/issues/6435) tracks a `Stop` hook that blocks a turn that reports a worked-out procedure and writes no skill.
Until it lands, and in cloud coordinator sessions where hooks do not run, this fragment, `AGENTS.md` and the `ums` step that cites it are the mechanism.

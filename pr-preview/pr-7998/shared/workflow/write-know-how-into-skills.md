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

## When you add or edit a rule or a check

Ezra, 2026-12-09 ([ai-config#6583](https://github.com/Morrison-Lab/ai-config/issues/6583)):
"should we find ways to encourage or require agents to update relevant skills when they add or edit agent notes or checks?"

A rule or a check changes how some task is done.
The skill for that task is what a later session loads when it starts the task,
so a rule that lives only in a fragment, `AGENTS.md`, `CLAUDE.md` or a memory note, or only in a hook's deny text,
reaches the writer after the mistake, if at all.

- **Do:** in the PR that adds or edits a rule (a `shared/` fragment, `AGENTS.md`, `CLAUDE.md`, a `memories/` note) or a check (a hook, a `scripts/check-*.py`, or the ai-config layers of a `gha` check),
  find the skills that run the task it governs and update them in the same PR:
  add or fix the step, and link the rule.
  Search `skills/` for the fragment's or hook's file name and for the action itself (posting, merging, writing a PR body), not only for the rule's wording.
- **Do:** when no skill runs the task, or the edit cannot change any task (a typo, a link fix, a test), write `skill-impact: none - <reason>` in the PR body when you create the PR.
- **Don't:** treat a fragment, a hook's deny text or the always-on header as the skill update.
  Those are the rule and the gate;
  the skill is where the writer meets the rule before acting.
- **Don't:** update one skill that mentions the topic and skip the sibling skills that run the same action.

`scripts/check-skill-impact.py`, run by `validate.yml`, fails a PR that changes a rule or check file and no `skills/*/SKILL.md`, unless its body has the `skill-impact: none - <reason>` line.
Like [`check-check-has-instructions.py`](checks-need-writer-and-reviewer-instructions.md#the-check-for-this-rule), it reads the body from the push's event payload, so a line added after a red run takes effect only at the next push.
Rerunning the failed job replays the old payload and fails again.
Closing and reopening the PR (`gh pr close N && gh pr reopen N`) sends a fresh `reopened` event with the current body, with no new commit to review (ai-config#6672, 2026-12-11).
The reopen also re-runs the @claude review, which spends quota;
when that run hits a 429, post a separate-agent review naming the head's sha so `require-clean-verdict` can pass.
Writing the line into the body when you create the PR avoids both.
It cannot tell whether the skills changed are the right ones, or whether a `none` reason holds;
the adversarial reviewer's "Rule or check changed with no skill updated" section judges that.

## When the skill's repository refuses the push

Only after a push to the skill's repository was tried and denied (a PR needs a pushed branch, so the push is the step to try),
file an issue there holding the exact replacement text for the named skill file,
and link it on the `Skill:` line.
The rule is still unmet until that text lands in the skill, so the issue is a handoff, not a substitute.

## Enforcement

`hooks/no-procedure-only-in-memory.py` denies a project-memory write that adds a command to run and names no skill ([ai-config#6435](https://github.com/Morrison-Lab/ai-config/issues/6435)).
It knows a fixed list of programs, and when a write replaces an existing file it counts only lines dated within two days,
so a write that passes can still owe a skill.

- **Do:** write the step into the skill first, then name it in the same block of the memory text, as `skills/<name>/SKILL.md` or `Skill: <path or PR URL>`.
- **Do:** add `no skill: <reason>` when the line is a fact and not a step to repeat.
- **Don't:** reword the line to drop the backticks or the verb, which hides the step and leaves it in no skill.

The hook reads memory writes only.
A procedure kept in a chat reply, an issue or a PR description is the reviewer's to find.
`hooks/no-memory-only-learning.py` counts a `SKILL.md` write as repo work, so following this rule satisfies that hook too.
The adversarial reviewer's "Procedures reported as working with no skill write" section is the audit.

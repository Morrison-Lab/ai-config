---
name: automate-everything
description: "Turn work you keep doing by hand into a script, check, workflow or skill. Aliases: aa."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Grep
  - Edit
  - Write
---

# automate-everything -- stop doing this by hand

Ezra asked for this skill, with the short name `aa`, for an agent that keeps doing the same or very similar work by hand ([#3736](https://github.com/Morrison-Lab/ai-config/issues/3736)).
The rule behind it is [`deterministic-tools`](../../shared/principles/deterministic-tools.md): the third time is a tool.
This skill is the procedure for one case.

## When this fires

- The bare or slashed keyword `aa`, or "automate everything", "automate this" or "stop doing this by hand".
- You notice that you are about to do the same mechanical step a third time, with no keyword.

## Steps

1. **Name the repeated work.**
   Say in one sentence what goes in, what comes out, and which steps never change.
   When the user typed the keyword without naming the work, take it from what you just did, and say which work you chose.
2. **Count it from artifacts.**
   List the commits, comments, runs or commands that show each occurrence.
   Browser work leaves none of these, so count it from its [log](../../shared/principles/deterministic-tools.md#browser-work-leaves-no-artifact-so-keep-a-log-of-it).
   Two occurrences with a third in front of you are enough.
   When the user typed the keyword, build it whatever the count is.
3. **Look for a tool that already does it.**
   Search `scripts/`, `hooks/`, `skills/`, [gha](https://github.com/Morrison-Lab/gha) and the package or command you are already using ([`dont-reinvent-wheel`](../../shared/principles/dont-reinvent-wheel.md)).
   Widen a tool that almost fits instead of writing a second one.
4. **Pick the form.**
   - The same input always gives the same output: a script.
   - It must hold every time, whoever does the work: a check in CI or a hook.
   - It runs on a schedule or on a repository event: a workflow, in gha when more than one repository needs it.
   - It needs judgment at some step: a skill, with a script for every step that does not.
     When the user typed the keyword, build it with [`skill-builder`](../skill-builder/SKILL.md).
     When you noticed the repetition yourself, propose a new skill first, as [`spot-skill-opportunities`](../spot-skill-opportunities/SKILL.md) says.
     Write the scripts, and add to a skill that exists, without waiting.
   - None of these can reach it: add a line to that same log, naming what blocks it.
5. **Build it and replay it.**
   Run the tool on the occurrences from step 2 and compare its output with what was done by hand.
   A difference is a bug in one of the two, so find out which.
   A tool that posts, pushes, deletes or changes anything else gets a dry-run mode first, and the replay uses only that mode or a scratch copy.
6. **Replace the manual step.**
   Edit the instruction that told agents to do it by hand so that it names the tool.
   Open a pull request in the repository that owns the tool, and use the tool for the work in front of you.
7. **Report.**
   Give the tool, the occurrences it replayed, and what still needs a person.

When building the tool would hold up work that someone is waiting for, finish that work by hand first, file an issue with the list from step 2, and build the tool next.

- **Do:** automate the steps that never change, and leave the judgment to the agent.
- **Don't:** write a tool for work that happened once, unless the user asked for it.
- **Don't:** leave the old manual instruction in place beside the tool.

## Related skills

- [`spot-skill-opportunities`](../spot-skill-opportunities/SKILL.md) notices work that should become a skill and proposes it.
  This skill covers every form of automation and builds it, except that an unasked new skill is proposed first.
- [`generalize`](../generalize/SKILL.md) widens a rule, not a tool.
- [`tidy`](../tidy/SKILL.md) removes repeated code, not repeated work.

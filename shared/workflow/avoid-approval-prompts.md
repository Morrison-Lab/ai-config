# Avoid steps that ask the user for approval

The detail behind [`AGENTS.md`](../../AGENTS.md#cloud-sessions-use-mcp-tools-not-bash-wherever-one-exists)'s "Cloud sessions use MCP tools, not Bash, wherever one exists", which holds the rule itself.

## In a cloud session, prefer the MCP tool

Ezra, 2026-11-13: "cloud sessions should use mcp tools rather than bash commands wherever possible".
A cloud Bash call can prompt for approval, and an MCP call does not.
[`hooks/prefer-mcp-over-bash-in-cloud.py`](../../hooks/prefer-mcp-over-bash-in-cloud.py) denies `gh pr|issue|run|workflow|release` there, but not `gh api`, since the GitHub MCP server was retired on 2026-11-30.
[`tool-mappings.md`](../../tool-mappings.md) maps each command.
Beyond GitHub no hook can tell which Bash steps an MCP tool covers, so check the tool list before reaching for Bash.
The reviewer's checklist item is in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#bash-where-a-cloud-mcp-tool-exists).

- **Do:** merge, comment and read PRs with an MCP tool in a cloud session whose tool list has one.
- **Don't:** run `gh pr` or `gh api` in Bash there when an MCP tool does the same step.

## In any session, take the path that needs no prompt

The same holds beyond MCP and beyond cloud sessions (Ezra, 2026-11-15: "avoid asking for approvals when there's another idiomatic path forward", [#5687](https://github.com/Morrison-Lab/ai-config/issues/5687)).
Do file work with Read, Grep, Glob, Edit and Write, not `cat`, `grep`, `sed` or heredocs, keeping Bash for git and scripts (a hook denies these, [#6065](https://github.com/Morrison-Lab/ai-config/issues/6065)).
Run each step as its own short command, not one chain of edits, commits and checks.
Make this choice before the first attempt.

- **Do:** edit with the Edit tool, then commit and run checks as separate commands.
- **Don't:** chain `sed -i` edits, `git commit` and check scripts into one Bash command that raises a prompt the separate steps would not.

A command that only passes delete or removal commands to a program as test data can raise a prompt too.
A thread stopped on one while probing a guard hook with such strings (2026-12-27).

- **Do:** put a guard's test cases in its test file, and run the file.
- **Do:** tell a reviewing subagent to read the guard, and to keep delete commands out of its Bash calls.
- **Don't:** probe a guard by piping destructive command strings into it from a Bash command.

In a cloud session [`hooks/no-chained-edit-and-commit-in-cloud.py`](../../hooks/no-chained-edit-and-commit-in-cloud.py) denies a command that chains an in-place edit with `git commit` ([#5688](https://github.com/Morrison-Lab/ai-config/issues/5688)).
An in-place edit there is `sed -i`, `perl -i`, or a redirect into a file outside `/tmp/` and a scratchpad.

## After a classifier denial

[`ask-for-manual-approval`](ask-for-manual-approval.md) and [`difm`](../../skills/do-it-for-me/SKILL.md) still govern: retry the identical command, never a rephrasing that gets around the denial.

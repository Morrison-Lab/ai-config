# Review instructions

Claude Code's local `/code-review` command (version 2.1.333 or later) and the managed Code Review service read this file from the repository root
([documentation, read 2026-12-26](https://code.claude.com/docs/en/code-review-customize)).
This repository's own review workflow has its own prompt, in [`.github/workflows/claude-review.yml`](.github/workflows/claude-review.yml).
The full list of defects to look for is in [`.claude/agents/adversarial-reviewer.md`](.claude/agents/adversarial-reviewer.md).

## What Important means here

Most of this repository is instructions that agents follow, and hooks that stop them.
Mark a finding Important when the change would make an agent do the wrong thing:

- a hook that denies a correct action, or lets through the action it exists to stop;
- a hook or checker that fails without saying so, so that a crash reads as a pass;
- a rule that contradicts another rule still in force;
- a factual claim, command, path or flag that is wrong;
- a widened permission, an exposed secret, or a check that can be satisfied without doing what it asks.

Wording, naming and layout are Nit at most.

## Do not report

- Anything the checks in [`.github/workflows/validate.yml`](.github/workflows/validate.yml) already enforce, such as Markdown lint, broken links and text encoding.
- Generated copies, such as the hook lists under `plugins/`.
  Report the source file they are written from.
- Bad examples that a rule or a test quotes on purpose.

## Always check

- A changed hook has a test for an input it must deny and one for an input it must allow.
- A new hook or check says what the writer must do and what the reviewer must look for.
- A claim about how a hook or script behaves cites the `file:line` that shows it, not the name of the function.
- A finding quotes the passage it is about.

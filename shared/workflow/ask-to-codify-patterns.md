---
name: ask-to-codify-patterns
description: Ask Ezra whether a noticed content pattern no style guide states should be codified.
---

# Ask whether to codify a noticed pattern

Ezra, 2026-12-04, cai: "whenever you notice a pattern in existing content that isn't codified in psw, psc, etc, ask whether it should be codified."
Tracked in [ai-config#6522](https://github.com/Morrison-Lab/ai-config/issues/6522).

## The rule

When you notice a pattern across existing content that no style guide states, ask Ezra once whether to codify it.
A pattern is a repeated phrasing, a recurring structure, a notation choice, or a code-style choice, seen in two or more places.
Check first that the guides do not already state it.
For prose, run `scripts/find-psw-rule-overlap.py` and read psw's [Summary](https://morrison-lab.github.io/psw/chapters/summary.html).
For notation, read the macros repository's `notation-choices`.

The question names:

- the pattern, with two or more places it occurs, each linked;
- the guide that would hold it: psw for prose, psc for code, vds for visualization, the macros `notation-choices` for notation, or a notes repo's `AGENTS.md` or `CLAUDE.md` for that site's conventions;
- your recommendation, and why.

Ask it as a decision card when one is available.
Until Ezra answers, do not copy the pattern into new text and do not record it as a rule ([`ad-hoc-choices-are-not-conventions`](ad-hoc-choices-are-not-conventions.md)).
On a yes, route the rule to the named guide through [`config-ai`](../../skills/config-ai/SKILL.md): issue first, then the smallest PR.
On a no, say nothing more about that pattern.

## Limits

- Noticing is not a licence to sweep: apply a newly codified rule only to lines you are already editing ([`no-sweeps-by-default`](no-sweeps-by-default.md)).
- File the question, as an issue, if Ezra is not available to answer it this turn ([`issue-first`](issue-first.md)).
- Ask once per pattern.
  A pattern Ezra declined stays uncodified.

## Mechanism

No deny hook can see this: whether an agent noticed a pattern is not observable in a tool call.
A reminder hook would only add context a session reads past, so the gate is a Do-Confirm item at the pause points where patterns surface: [`polish-page`](../../skills/polish-page/SKILL.md) step 3, [`send-notes`](../../skills/send-notes/SKILL.md) step 3, and [`ums`](../../skills/ums/SKILL.md)'s checklist.
The audit is the "Pattern noticed, not asked about" section of `.claude/agents/adversarial-reviewer.md`.

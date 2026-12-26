---
name: generalize
description: "Find the general principle behind a specific case, then widen or add the rule."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
  - Agent
---

# generalize -- is there a general principle to learn?

"generalize" is Ezra's shorthand for "is there a general principle to learn?"
(2026-12-04).
It fires on the bare or slashed keyword, and on "generalize this" or "and generalize" after a specific edit, correction or review finding.

It asks one question of the specific case in front of you: what is the general rule this case is an instance of?

## Steps

1. **State the case.**
   Say in one sentence what the specific edit, correction or finding was.
2. **Name the candidate rule.**
   Write the widest true statement the case supports, stated for every repository and kind of content it applies to, not only the one where it came up.
   Then ask "where else?": other repositories, file types, routes to the same result, and roles (writer, subagent, reviewer) ([`layer-every-correction`](../../shared/workflow/layer-every-correction.md#questions-the-fix-has-to-answer)).
3. **Search for an existing rule.**
   Check each home that could already hold it, and report what you searched:
   - [psw](https://morrison-lab.github.io/psw/) for prose and notation rules (its Summary checklist too).
   - [psc](https://morrison-lab.github.io/psc/) for code and computing rules.
   - ai-config `shared/` and `AGENTS.md` for agent-workflow rules.
   A grep with no hits is not evidence of a gap ([`grep-is-not-coverage`](../../shared/workflow/grep-is-not-coverage.md)).
4. **Propose, do not sweep.**
   - A rule exists but is narrower than the case: propose widening it, with the exact new wording.
   - No rule exists: propose adding one in the home that fits best.
   - The case is a one-off: say so, and name what makes it one ([`ad-hoc-choices-are-not-conventions`](../../shared/workflow/ad-hoc-choices-are-not-conventions.md)).
   Applying the rule to other existing content is a separate request: file the sweep as an issue in the same turn, with each known instance as a sub-issue, and start none of it ([`no-sweeps-by-default`](../../shared/workflow/no-sweeps-by-default.md#file-every-sweep-you-identify-and-its-instances-as-sub-issues)).
5. **Ask before codifying a style rule.**
   Style decisions in psw and psc are Ezra's, so put the proposed rule in front of him once, with a recommendation, before editing either guide.
   A workflow rule for agents in ai-config needs no such ask: write it, with its gate and audit layers, and a `memories/past-mistakes.csv` row when a `gha` content check catches it in a public repository ([`layer-every-correction`](../../shared/workflow/layer-every-correction.md)).
6. **Report.**
   Lead with the verdict (existing rule widened, new rule added, or one-off), link the PR or issue, and name the case it came from.

- **Do:** answer with the rule, where it lives, and the link.
- **Don't:** treat "generalize" as permission to rewrite other pages that share the pattern.

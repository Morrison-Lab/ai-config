---
name: split-concerns
description: "Split multi-concern PRs. Aliases: split-pr."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# split-concerns

When a set of changes addresses multiple independent concerns, split them
into separate MRs/PRs rather than bundling everything together.

## When this fires

- You're about to commit changes that touch unrelated subsystems
- A reviewer flags "this MR does too many things"
- You notice your commit message needs "and" more than once
- The diff is large and contains logically separable chunks
- One part of the change is controversial but another is straightforward

## What counts as "independent concerns"

Two changes are independent if:
- They could be merged in either order without conflict
- They solve different problems / close different issues
- A revert of one wouldn't affect the other
- They'd have different reviewers in an ideal world

Examples:
- Refactor + substantive modification (behavior change, bug fix, feature) → split: always refactor before modifying substance in a dedicated behavior-preserving PR, and stack the substantive change on top ([refactor-before-modifying-substance](../../shared/principles/refactor-before-modifying-substance.md), [`stack-prs`](../stack-prs/SKILL.md))
- Bug fix + unrelated refactor → split
- Feature + the test for that feature → keep together
- CI template fix + documentation update for that fix → keep together
- CI template fix + unrelated linter config change → split
- CI/workflow change (`.github/workflows/`) + heavy simulation/validation dataset artifacts (`inst/extdata/*.rds`, `*.parquet`, `*.RData`) → split
- CI/workflow change (`.github/workflows/`) + HPC job array updates → split
- Heavy simulation/validation dataset artifacts (`inst/extdata/*.rds`, `*.parquet`, `*.RData`) + HPC job array updates → split
- Dependency update + code that uses the new dependency → keep together

## Process

1. **Identify the concerns** — list each logically independent change
2. **Assess dependencies** — can they be merged independently?
3. **Propose the split** to the user:
   ```
   This MR addresses 3 independent concerns:
   1. Fix the review job trigger (closes #32)
   2. Update stage naming convention
   3. Add shellcheck to CI

   Want me to split these into separate MRs? They can merge independently
   and won't block each other during review.
   ```
4. **If approved**, create the branches:
   - Start each from `main` (not from each other)
   - Cherry-pick or recreate the relevant commits on each branch
   - Open separate MRs with focused descriptions
   - Cross-reference them ("Related: #25, #26")

## Splitting an open PR into a stacked series

When one large PR is already open and its concerns depend on each other,
split it into a stack of narrower PRs rather than into independent ones
([ai-config#3598](https://github.com/Morrison-Lab/ai-config/issues/3598)).
Each PR in the stack is small enough to review on its own,
and earlier ones can merge while later ones are still in review.

The steps below are only for the pieces that need another piece.
Run the two tests in [`stack-prs`](../stack-prs/SKILL.md) (dependency and overlap) on each piece first.

- **Do:** base a piece on `main` when neither test passes for it,
  and open it as a PR of its own.
- **Don't:** stack a piece on another only because both came out of one PR.
  A split made for a size cap often adds separate files,
  and stacking those turns parallel PRs into a chain of rebuilds
  ([ai-config#5606](https://github.com/Morrison-Lab/ai-config/issues/5606)).

1. **Order the concerns** so that each one needs only the ones before it:
   refactors and renames first, then the substantive change,
   then docs that cover it
   ([refactor-before-modifying-substance](../../shared/principles/refactor-before-modifying-substance.md)).
   Keep each change's tests in the same layer as the change,
   so every layer passes CI on its own.
2. **Build each layer from the original branch's diff.**
   Start the first branch from the commit the original branch forked from,
   `git merge-base <base-branch> <original-branch>`, not from the base's current tip,
   so that step 3's comparison is not polluted by commits the base gained since.
   Start each later branch from the tip of the one before it.
   Bring in a layer's whole files with `git checkout <original-branch> -- <paths>`,
   or with `git cherry-pick` when the original commits already follow the split.
   When two layers change the same file, take only this layer's hunks
   with `git restore -p --source=<original-branch> -- <path>`.
3. **Prove nothing was lost or added:**
   `git diff <original-branch> <top-of-stack>` must be empty.
4. **Turn the original PR into the first layer.**
   Force-push the first layer's branch tip to the original PR's branch
   (`git push --force-with-lease origin <layer-1>:<original-branch>`),
   so the original PR, its review history and its number carry the first layer,
   and no layer gets two PRs.
   It targets the base branch, so it needs no merge-order alert.
   A force-push rewrites a shared branch, so confirm it with the user
   unless a standing grant covers it.
   If the user would rather not rewrite it, open the first layer as a new PR against the base,
   and close the original once step 5 has opened the rest,
   with a comment linking every PR in the stack.
5. **Open a PR for each later layer**, following
   [`stack-prs`](../stack-prs/SKILL.md),
   with a `> [!IMPORTANT]` alert naming the PR that has to merge first.
   The second layer's PR targets the branch that now carries the first layer:
   the force-pushed `<original-branch>`, or, if step 4 opened a new PR instead,
   that PR's branch (never the unrewritten `<original-branch>`).
   Each layer after that targets the layer below it.
   Then edit the first layer's PR description to cover only that layer
   and to link every later PR in merge order.

## Benefits to communicate

- **Faster review** — smaller diffs are easier to review thoroughly
- **Independent timelines** — a simple fix can merge while a complex change
  is still being discussed
- **Cleaner history** — each merge commit tells one story
- **Lower risk** — if one change causes a regression, the revert is surgical
- **Better CI signal** — failures are attributable to a specific change

## When NOT to split

- Changes are tightly coupled (splitting would break one or both)
- The total diff is small (<50 lines) and splitting adds more overhead than value
- User explicitly says "keep it in one MR"
- The concerns share significant context that would be lost if separated

## When unsure how finely to split, split finer

When the split could reasonably go either way,
take the finer one.
A split that turns out too fine costs bookkeeping:
one more PR to open,
and sometimes a temporary gap between the PRs,
such as a link to content that the later PR has not yet added,
which stays broken until that PR lands.
A split that is too coarse gives up the "Benefits to communicate" above,
most visibly faster review and independent timelines.

- **Do:** pick the finer split when both are defensible,
  and accept a temporary gap that a later PR closes.
  A gap makes the pieces dependent rather than independent in the sense above,
  so open them as stacked PRs (`stack-prs`) and state the merge order.
- **Don't:** settle on the coarser split just because it means fewer PRs to manage.
- **Don't:** stretch the judgment items in "When NOT to split" above into tiebreakers.
  The small-diff item applies to a diff that really is under 50 lines,
  and the shared-context item only when a reviewer of one PR
  could not follow it without reading the other's diff.
  Context that a cross-reference ("Related: #N") carries is not lost.

(Directive from the user, 2026-09-25:
"when uncertain, err on the side of more decomposition",
said about splitting a large lecture-notes consolidation into PRs.)

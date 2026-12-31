---
name: stack-prs
description: "Stack dependent PR on another."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# stack-prs

Create (or maintain) a PR that is **stacked** on another open, unmerged PR:
its branch starts from the base PR's tip instead of `main`, and its own PR's
`base` points at the base PR's branch instead of `main`. This is the
general-purpose entry point for stacking — other skills (`ardia`, `gii`/`gia`,
`stack-dont-pause`) each stack as a side effect of their own loop; this one
does it directly when you already know you want to branch off another PR.

## When this fires

- "stack this on #N", "stack-prs", "branch off that PR", "make this depend on
  PR #N".
- Substantive modification following a refactor: always refactor before modifying substance ([refactor-before-modifying-substance](../../shared/principles/refactor-before-modifying-substance.md)), stacking the substantive PR on top of the behavior-preserving refactor PR so reviewers see what actually changes.
- The decision question itself — "should I stack this?", "does this need to
  stack on #N?" — routes here too: the gate below is the answer.
- A follow-up depends on open PRs: open it now, stacked on them, instead of promising to open it after they merge.
  A PR has one base, so for two open parents, chain them when one can stack on the other.
  To put the follow-up off, give the reason it must wait
  ([ai-config#6969](https://github.com/Morrison-Lab/ai-config/issues/6969)).
- New work may need another open PR's code, or might conflict with it
  if branched from `main` in parallel — the gate below determines which.

It does **not** fire when the work is independent of every open PR — branch
from `main` as usual. Don't stack just because two PRs happen to be open at
the same time.

## When to stack vs. branch from `main` — the decision gate

Branching from `main` is the default; stacking needs **positive, verified
evidence**. A stack adds a real ordering constraint (the base PR must merge
first, or the stack must be re-pointed around it) and a per-push sync burden
(step 3 below), so run this gate before step 1, every time — including when
the instruction was "stack this on #N": confirm the dependency is real
rather than assumed. Stack only when at least one of the two tests passes.

### Test A — dependency: solving this issue depends on solving the other

Either kind of evidence counts, but check it — don't infer it from titles:

- **The issues declare it.** The new work's issue is marked blocked-by /
  "depends on" the base PR's issue, or the two are ordered sub-issues of one
  parent. Read the issue and its linked PRs
  (`gh issue view <N>` — VIEW_ISSUE; `ISSUE_LINKED_PRS` for the timeline).
- **The code requires it.** A function, file, or config key the new work
  must call or edit is added by the base PR and absent from `main`. Confirm
  both halves:

  ```bash
  gh pr diff <base-N> | grep -n "^+.*<needed-symbol-or-path>"   # DIFF_PR — the base PR adds it...
  git fetch origin main -q                                  # FETCH
  git grep -n "<needed-symbol-or-path>" origin/main         # ...and main does NOT already have it
  ```

  If the second grep finds it on `origin/main`, the dependency is on
  already-merged code — branch from `main`.

### Test B — overlap: both PRs will heavily modify the same passages

File-list overlap alone is **not** enough — two PRs editing disjoint regions
of the same file usually merge cleanly, and
[`sync-with-main`](../../shared/workflow/sync-with-main.md) absorbs that
drift. Check overlap at the passage level:

```bash
gh pr diff <base-N> --name-only        # DIFF_PR — the base PR's changed files
gh pr diff <base-N>                    # then read its hunks in any file you'll also touch
```

Stack when the planned work would rewrite the same function, block, or
section the base PR's hunks change — or append at the same insertion point
(e.g. the end of a growing numbered list, the append-collision case
`sync-with-main` documents). Branch from `main` when the shared file's edits
land in different regions.

When both branches already exist, test overlap mechanically first: merge the dependent branch's own changes onto `main` without its base.

```bash
git merge-tree --write-tree --merge-base=origin/<base-branch> origin/main origin/<dependent-branch>
```

`scripts/check-stack-need.py` runs that merge and the "needed symbol" half of Test A together, from fetched refs:

```bash
git fetch origin main <base-branch> <dependent-branch> -q
python3 scripts/check-stack-need.py origin/<base-branch> origin/<dependent-branch>
```

It exits 1 on `NOT NEEDED`, meaning that it found no link: read both diffs, then re-point the PR at `main` unless its issue, its prose or something the base deletes ties it to the base.
It exits 0 on `NEEDED`, and on `UNDECIDED`, which lists the shared files, or the words the base defines, to read.
It exits 2 when it cannot decide, such as on a ref that was not fetched.
It also reads as `NEEDED` when both branches use the same new word by chance, so check the names it prints.

An exit 1 from `git merge-tree` itself (a conflict) is evidence for Test B.
Its exit 0 is evidence against it, but not proof: a file with `merge=union`, or two appends git can order, merges silently.
So after exit 0, read the shared files' hunks for the same-insertion-point case above.
If they land in different regions and Test A shows no dependency, branch from `main` (or re-point an existing stack there).
In the [mds#728](https://github.com/Morrison-Lab/mds/issues/728) exercise stack (2026-11-12), a 6-PR chain was stacked on an unrelated 4-PR chain although this command exited 0 for it.
The stack held all 6 behind the 4 for no reason ([ai-config#5605](https://github.com/Morrison-Lab/ai-config/issues/5605)).

### Neither test passes → branch from `main`

Merely concurrent PRs stay independent; stacking should not be reached for
out of caution. See
[`stack-dont-pause`](../../shared/workflow/stack-dont-pause.md) for the same
decision made inline inside a sweep loop.

A PR split off another to meet a size cap is no exception: base each split on `main` unless it passes Test A or Test B against its parent ([ai-config#5606](https://github.com/Morrison-Lab/ai-config/issues/5606)).

- **Do:** run the gate for every split and every chain, and name the test that passed in the stacked PR's `> [!IMPORTANT]` alert.
- **Don't:** stack because the base is still in flight, or because the split came out of it.

Count the cost of a stack too.
A check whose `pull_request` trigger is filtered to `main` never runs on a stacked PR, and re-pointing a PR fires no CI, so each stacked PR needs a fresh push and a full rerun after its base merges.
Drop such a filter where the check does not depend on the base, as [mds#809](https://github.com/Morrison-Lab/mds/pull/809) does.

## Procedure

### 1. Create the dependent branch off the base PR's tip

```bash
git fetch origin <base-branch>                              # FETCH
git checkout -b <dependent-branch> "origin/<base-branch>"    # CREATE_BRANCH
```

Use the base PR's `headRefName` (`gh pr view <base-N> --json headRefName -q
.headRefName`, or `mcp__github__pull_request_read` method `get` in a remote
session) as `<base-branch>` — never guess the branch name from the PR title.

### 2. Open the dependent PR with `base` set to the base branch

```bash
gh pr create --draft --base <base-branch> --title "<title>" --body "> [!IMPORTANT]
> Merge #<base-N> first --- this PR is stacked on its branch.

Stacked on #<base-N>.

<description>"   # CREATE_PR
```

In a remote/web session without `gh`, use `mcp__github__create_pull_request`
with `base: "<base-branch>"` and `draft: true`.
Note the dependency explicitly in the body
(`Stacked on #<base-N>`) so anyone scanning the PR list sees the relationship
at a glance (`ardia`'s own stacking detection uses `baseRefName`, not the body
text — see below).

A stack is the archetypal merge-order constraint, which is why the body leads
with the `> [!IMPORTANT]` alert `CLAUDE.md`'s "Surface merge-order
constraints" section prescribes: the plain `Stacked on #<base-N>` line reads
as ordinary prose on a crowded PR page, and the alert does not. Report the
order in chat under that section's boxed `### 🔀 MERGE ORDER` marker too.
Use its third surface, draft-gating, by default:
the block above opens the dependent PR as a draft, and it stays one until the base merges.
Drop `--draft` (or `draft: true`) only when you, and no person, will merge the whole stack.
`hooks/warn-ready-stacked-pr.py` warns when a stacked PR is opened without it.
Setting `base` to the base branch keeps this PR from merging into `main` early,
but it does not stop anyone from merging it into the base branch after that branch has merged,
and then its commits never reach `main` (the case is at the end of step 4).
A draft does not start the review bot, so request each review yourself.

If the base PR also points forward to the stacked one, write "Merge this before #<N>", never "Merge #<N> right after this one":
the clean check reads the second form as a prerequisite and blocks the base PR
([`surface-merge-order`](../../shared/workflow/surface-merge-order.md)).

If the dependent work is being opened up front per
[`pr-on-claim`](../../shared/workflow/pr-on-claim.md), open it from an empty
commit exactly as that fragment describes, just with `--base <base-branch>`
instead of `main`.
It starts as a draft in that case even when you merge the stack yourself.

### 3. Keep the dependent branch in sync as the base branch moves

Whenever the base PR gets new commits (a review fix, a rebase, `main` merged
into it), merge that movement into the dependent branch before the next push
or review trigger — the same standing rule
[`sync-with-main`](../../shared/workflow/sync-with-main.md) applies to `main`,
here applied to the base branch instead:

```bash
git fetch origin <base-branch>     # FETCH
git merge "origin/<base-branch>"   # MERGE_BRANCH
```

Resolve any conflicts (see [`resolve-conflicts`](../resolve-conflicts/SKILL.md)),
run the repo's pre-commit checks, then push. Do this before every push and
before every fresh review request, exactly as `sync-pr-branch` does for `main`.

### 4. When the base PR merges, re-point the dependent PR at `main`

Once the base branch's commits land on `main` (the base PR merges), the
dependent PR no longer needs to target the base branch — retarget it so it
merges normally and the stacking note stops being misleading:

```bash
git fetch origin main            # FETCH
git merge origin/main            # MERGE_BRANCH -- see the ancestry test below before trusting this
gh pr edit <dependent-N> --base main   # EDIT_PR
```

In a remote/web session, use `mcp__github__update_pull_request` with `base:
"main"`.
GitHub's documentation promises it retargets the PR **on its own** when the
base branch is deleted on merge, and when that happens it changes nothing
below, because retargeting only moves a pointer and never rewrites the
branch.

**Do not rely on it.**
In practice `gh pr merge <base-N> --delete-branch` can **close** the dependent
PR instead of retargeting it, which
[`memories/git-branches.md`](../../memories/git-branches.md) records from a separate incident a
month earlier.
So run `gh pr list --base <base-branch>` before merging, and omit
`--delete-branch` whenever it returns anything.
Delete the branch by hand once the dependent PR has visibly retargeted.

**Run that query before every merge, not only a `--delete-branch` one, and do
not count on omitting the flag.**
A plain squash merge orphans a dependent with no branch deletion involved: the
dependent keeps its old merge base and re-shows the merged content as a
conflict.
And a repo configured to delete merged head branches does so whatever flag you
passed, so omitting it changes nothing there.
[`batch-merge-and-resolve`](../../shared/workflow/batch-merge-and-resolve.md)'s
"A stacked PR is the one conflict that intersection cannot attribute" section
carries the measurement and the attribution rule.

If it closes anyway, the head branch survives, and restoring the base is a
better recovery than opening a replacement PR --- it keeps the PR number, its
comment thread, and its review verdicts:

```bash
git push origin <merged-sha>:refs/heads/<deleted-base>   # restore the base
gh pr reopen <dependent-N>                               # REOPEN_PR -- only works now
gh pr edit <dependent-N> --base main                     # EDIT_PR -- retarget
git push origin --delete <deleted-base>                  # re-delete
```

The order is forced: `gh pr reopen` fails while the base is missing, and
`gh pr edit --base` fails on a closed PR (`Cannot change the base branch of a
closed pull request`).
Expect `reviewDecision: REVIEW_REQUIRED` afterward --- retargeting resets the
review state even though the head commit never moved.
(UCD-SERG/serocalculator #633/#635, 2026-08-07.
PR #635 closed two seconds after #633 merged, and that timing is what
establishes the cause.)

Retargeting also starts no new `pull_request` CI run,
unless the workflow lists `edited` among its `pull_request` types.
A run that began before the retarget still diffs against the old base,
and fails outright once that base branch is deleted
(ai-config#5900: `couldn't find remote ref` for the merged base).
So merge `main` into the dependent after retargeting, even when nothing
conflicts, to get CI that runs against `main`.

Keep an issue or PR reference off the start of a line when you break these
sentences: markdownlint reads a leading `#` as a malformed ATX heading and
fails `validate` with MD018.

After retargeting, GitHub recomputes the diff against `main`.
It should now show only the dependent PR's own changes, since the base PR's
commits are already on `main`.
**Check that it does, with an ancestry test rather than by eye** --- the two
ways it can go wrong have different causes and different fixes, and only one
of them is the merge's fault:

`git merge-base --is-ancestor` prints nothing and answers through its exit
status alone, so report the three outcomes rather than running it bare:

```bash
git fetch origin main                                             # FETCH
git merge-base --is-ancestor "origin/<base-branch>" origin/main   # ANCESTRY
case $? in
  0) echo "ancestor -- real merge commit" ;;
  1) echo "not an ancestor -- squash or rebase merge" ;;
  *) echo "cannot tell -- origin/<base-branch> is gone; treat as squash" ;;
esac
git diff --stat origin/main...HEAD                                # DIFF
```

Keep the third arm rather than collapsing it into the second with
`&& ... || ...`.
The command exits 2 or higher when `origin/<base-branch>` does not resolve,
which happens once the base branch is deleted on merge and something has run
`git fetch --prune` since --- and a two-branch form maps that error onto
"not an ancestor", so a broken check and a real squash print the same thing.
That is the [`fail-fast`](../../shared/principles/fail-fast.md) shape: a
check whose failure path is indistinguishable from one of its answers.
The *action* is the same either way, since both lead to the rebuild below, but
only the three-arm form tells you which one you are in.

- **Ancestor, diff still bloated** --- the base PR merged as a real merge
  commit and the `git merge` above was a no-op or missed something.
  Re-run it.
- **Not an ancestor** --- the base PR was **squash-merged**, so its commits
  are not on `main` at all; `main` carries one new commit with the same
  content under a different hash.
  The dependent PR's diff therefore re-shows the base PR's already-merged
  work, and **merging `main` cannot fix it**: the merge commit keeps those
  original commits in the branch's history, which is exactly what the diff is
  reporting.
  The same merge can also **silently undo the dependent PR's own work**.
  When the base PR adds a line and the dependent PR deletes it, the line is
  absent from the dependent's net diff, while `main` adds it relative to the
  old merge base, so the merge keeps it and reports no conflict.
  On 2026-11-17 merging `main` into
  [csci201#25](https://github.com/Morrison-Lab/csci201/pull/25) after its base
  [csci201#24](https://github.com/Morrison-Lab/csci201/pull/24) squash-merged brought back a render exclusion that #25 existed to remove,
  and only re-reading the diff against `main` caught it.
- **Cannot tell** --- the remote-tracking ref is gone, so the test has nothing
  to compare.
  Treat it as the squash case and rebuild; that is correct under a real merge
  too, just unnecessary.

The squash case is the one to know, because nothing warns you.
`CLAUDE.md` carries this ancestry check already, but under a trigger that
does not fire here --- it fires *before adding commits to a branch you did
not just create*, whereas a stacked PR is created and pushed while the base
is still open, and self-bloats later when the base lands.
No action of yours sits between the two.
So a stack in a squash-merging repo needs this check on the base PR's
**merge**, not on your next push.

Rebuild rather than merge, keeping only the dependent PR's own commits:

```bash
git checkout -B <dependent-branch> origin/main                        # start over from main
git cherry-pick <commit-1> [<commit-2> ...]                           # the PR's own commits
git push --force-with-lease origin <dependent-branch>                 # PUSH
```

Spell the commits out as separate arguments rather than as `<commit>...`.
A trailing `...` reads as git's own three-dot range syntax, which resolves
against `HEAD` and selects something quite different from "these commits".
For a contiguous run, name the range explicitly instead:
`git cherry-pick <oldest>^..<newest>`.

Get that list from the branch as it stood **before** the reset, not from
memory --- `git log --oneline --no-merges
"origin/<base-branch>..<dependent-branch>"` while both refs still exist, or
the PR's own commit list.

`--no-merges` is required rather than tidy.
Every step-3 sync left a merge commit on the dependent branch, reachable from
it and not from the base, so the range contains commits `cherry-pick` refuses
outright: *commit is a merge but no `-m` option was given*.
The same applies to the PR's commit list, which shows those merges too --- so
filter by hand when reading it, rather than assuming GitHub has already
dropped them.

Confirm the diff dropped to the dependent PR's own changes, and re-run the
repo's pre-push checks at the new head rather than carrying over the earlier
run's results --- the branch is a different commit now, so the old output
describes something else.
Say on the PR that you rebuilt and why, since a force-push with no
explanation reads as history being rewritten for no reason.

Update the PR body to drop the `Stacked on #<base-N>` note --- and the
`> [!IMPORTANT]` merge-order alert from step 2 --- once this step is done;
both describe a constraint that no longer exists, and a stale alert trains
readers to ignore the next real one.

When a human merges the stack, you cannot retarget the dependent in time,
so prevent a merge into the stale base mechanically.
Convert the dependent PR to a draft until the base merges
(`gh api -X POST repos/O/R/pulls/N/ccr/convert_to_draft` in a cloud session),
then retarget it to `main` and mark it ready.
Alternatively, ask the maintainer to merge only the bottom PR.
A message saying "merge the base first, then I will retarget" is not a guard:
nothing stops the maintainer from merging both.
On 2026-11-30 an agent handed over
[mds#926](https://github.com/Morrison-Lab/mds/pull/926) (base `main`) and
[mds#928](https://github.com/Morrison-Lab/mds/pull/928)
(base `claude/norm-axiom-definitions-v2`, the branch of mds#926), with that message.
The maintainer merged both within 13 seconds.
mds#928 merged into the already-merged base branch, which was not deleted,
so its commits never reached `main`,
and [mds#929](https://github.com/Morrison-Lab/mds/pull/929) had to carry them.

- **Do:** hand over a stack with the dependent PR in draft, and retarget it to `main` and mark it ready once the base merges.
- **Don't:** open a stacked PR as ready because its `base` keeps it out of `main`, or rely on a "merge this one first" message to keep it out of a stale base branch.

A closing keyword in the dependent PR's body works only when that PR merges into the default branch
([`github-closing-keywords`](../../memories/github-closing-keywords.md)).
Retargeting it to `main` before the merge is enough.
A dependent PR that merges into its base branch instead leaves its issues open, even after the base reaches `main`.
On 2026-12-03 [mlr#65](https://github.com/Morrison-Lab/mlr/pull/65) said "Closes #63" and merged into the branch of [mlr#64](https://github.com/Morrison-Lab/mlr/pull/64).
[mlr#63](https://github.com/Morrison-Lab/mlr/issues/63) stayed open after mlr#64 merged into `main`.

- **Do:** once the base branch reaches `main`, close each issue that the dependent PR's body names with a closing keyword, in a comment that links both PRs.
- **Don't:** assume that "Closes #N" on a stacked PR closed the issue.

### 5. If the base PR is abandoned or closed unmerged

Re-target the dependent branch onto `main` directly and drop the base PR's
unmerged commits from the dependent branch's history — don't leave a PR
silently based on a branch that will never land:

```bash
git fetch origin main    # FETCH
git rebase --onto origin/main "origin/<base-branch>" <dependent-branch>
gh pr edit <dependent-N> --base main   # EDIT_PR
```

This rewrites the dependent branch's history — **get explicit approval from
the user before running it**, and before force-pushing the result
(`git push --force-with-lease origin <dependent-branch>` — `PUSH`), since it
discards the abandoned base PR's commits from a published branch.

## Relationship to other skills

- **`ardia`** — detects stacked PRs via `baseRefName` and sequences them (base
  before derived) as part of sweeping the whole open-PR queue. This skill is
  the direct, single-PR counterpart: use it when you already know you want to
  stack, rather than letting a sweep discover the relationship.
- **`stack-dont-pause`** (`shared/workflow/stack-dont-pause.md`) — the rule
  that a clean-but-unmerged PR is not a reason to pause a sweep; stack new,
  dependent work on it instead of waiting. This skill is the mechanics that
  rule points to.
- **`sync-pr-branch`** / **`merge-main`** — the analogous "keep in sync"
  procedure for a branch and `main`. Step 3 here is that same procedure
  applied to a moving base branch instead of `main`.
- **`resolve-conflicts`** (`rc`) — used in step 3 when the base branch's
  movement conflicts with the dependent branch.
- **`pr-on-claim`** — step 2's draft-PR-up-front pattern, adapted to target
  the base branch instead of `main`.
- **`gii`** / **`gia`** — stack issues' PRs on a prior unmerged issue's branch
  as part of their serial loop
  ([#123](https://github.com/Morrison-Lab/ai-config/issues/123)); this skill is
  the reusable primitive they could each call instead of reimplementing the
  mechanics.

## Anti-patterns

- ❌ Guessing the base PR's branch name from its title instead of reading
  `headRefName` — a mismatch silently branches from the wrong ref.
- ❌ Stacking two PRs that are merely concurrent but not actually dependent —
  branch from `main` instead; stacking adds a real ordering constraint.
- ❌ Skipping the decision gate because the instruction already said "stack
  this" — the gate confirms the dependency is real; an assumed dependency
  that fails both tests should be surfaced back, not silently stacked.
- ❌ Treating file-list overlap alone as proof of a conflict (Test B) —
  disjoint regions of the same file merge cleanly from `main`; only
  same-passage edits (or a shared insertion point) justify the stack.
- ❌ Claiming a code dependency without checking `origin/main` — a symbol the
  base PR touches may already be merged, making the dependency moot.
- ❌ Letting the dependent branch drift after the base branch gets new commits
  — sync it before every push, not just once at creation.
- ❌ Leaving the dependent PR targeting the base branch after the base PR
  merges — retarget to `main` (step 4) so the diff and merge behave normally.
- ❌ Treating the retarget as the whole of step 4 --- run the ancestry test
  after it, since under a squash-merge the diff stays bloated while
  retargeting moves a pointer without touching the branch.
- ❌ Merging `main` again to shrink a diff that is bloated because the base
  PR was squash-merged, when the merge preserves the very commits the diff
  is reporting --- rebuild from `main` and cherry-pick instead.
- ❌ Force-pushing or rebasing a published dependent branch without telling
  the user, even when the base PR was abandoned (step 5).

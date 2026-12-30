---
name: sync-pr-branch
description: "Sync PR branch with main. Aliases: merge-main, resync-branch, sync."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# sync-pr-branch

Keep a PR branch current with **its own remote**, so commits that reached the remote from elsewhere (the `@claude` CI bot, another machine, a teammate, GitHub's web editor) are merged in rather than causing a rejected `git push`.
Merge the remote branch in whenever it has moved.
Being behind `main` is not a reason to sync: a PR that is only behind `main` merges on its current head.
Merge `main` in only when the branch conflicts with it, needs a named fix on it (`MERGE_MAIN_FOR=<sha|#PR>` on the merge command), the checker refuses the head as stale because `main` changed `.github/workflows/`, or its runs name a stacked base that merged and was deleted (`MERGE_MAIN_FOR=base:<branch>`, ai-config#6001) (Ezra, 2026-11-20, ai-config#5988;
`hooks/no-routine-main-merge.py` denies the rest).
GitHub can report a conflict that a local trial merge does not show: a submodule pin moved on both sides, or a branch with two merge bases.
Push the branch first, so its HEAD is the PR's head, and the hook then reads the PR's `mergeable` field ([ai-config#6463](https://github.com/Morrison-Lab/ai-config/issues/6463)).
A link target or anchor that a just-merged PR added counts as a named fix:
psw#767 linked an example anchor that psw#764 had added, and `MERGE_MAIN_FOR='#764' git merge --no-edit origin/main` went through where the bare merge was denied (2026-12-03).
Fetch `main` in an earlier command, and stash uncommitted edits around the merge.
Stash only when `git status` shows edits: on a clean tree the stash saves nothing, and `hooks/no-bare-stash-pop.py` denies it (ai-config#936).
See [`sync-with-main`](../../shared/workflow/sync-with-main.md).

Synonyms: `sync`, `resync-branch`, `merge-main` — all route here.

## When this fires

- Before pushing fixes to a PR branch, or before triggering a fresh review.
- "sync", "sync the branch", "resync the branch", "update the branch", "merge
  main in", "sync with main", "reconcile local and remote", "my branch and
  origin have diverged", "the branch is behind main", "resolve the conflicts
  with main".
- Any time you notice `main` is ahead of the branch, or suspect the remote copy
  of the branch has moved ahead of (or sideways from) your local copy — e.g.
  the `@claude` bot pushed a commit, or you worked on this branch from two
  machines.

## The procedure

1. **Fetch everything from origin** (gets both `origin/main` and the
   remote-tracking copy of the current branch in one shot):
   ```bash
   git fetch origin   # FETCH
   BR="$(git branch --show-current)"
   ```
   If `BR` is empty (detached HEAD) or `main`/`master`, stop and tell the user
   — this skill is for a feature/PR branch, not `main` itself.

2. **Verify the branch's PR is still active before changing or pushing it.**
   A branch may have been merged or closed while this checkout was stale;
   pushing it again can recreate a deleted head branch with no PR, or make a
   merged diff look like new work. Query every PR for the branch, including
   closed ones:
   ```bash
   gh pr list --head "$BR" --state all --json number,state,mergedAt,url   # LIST_PRS
   ```
   If its PR is `MERGED` (or has a non-null `mergedAt`), stop: do **not** merge
   or push the old branch. Update the local checkout from `origin/main` and
   start a new branch for any genuinely new work. If no PR exists, or its PR
   remains open, continue. A `CLOSED` (unmerged) PR is treated like no PR, but
   flag it to the user before proceeding because the branch may still carry
   genuine work.

3. **Merge `origin/main` into the branch.** A merge commit (not a rebase)
   matches GitHub's "Update branch" button and preserves PR history. **Never**
   rebase or squash-rewrite a *published* branch unless the user explicitly
   asks.
   ```bash
   git merge origin/main   # MERGE_BRANCH
   ```

4. **Merge `origin/<current-branch>` into local** — reconcile any commits that
   reached the remote from elsewhere:
   ```bash
   git merge "origin/$BR"   # MERGE_BRANCH
   ```
   "Already up to date" just means local was already ahead of or equal to the
   remote — fine, carry on.

5. **(As you see fit) re-merge `origin/main`.** If step 4 pulled in new
   commits, those may predate the `main` you merged in step 3. When that's the
   case, merge `main` once more so the final tree is current with both inputs:
   ```bash
   git merge origin/main   # MERGE_BRANCH
   ```
   Skip this when step 4 was a no-op — it would just be an empty merge.

6. **Resolve any conflicts fully** in the working tree (from any of steps 3–5)
   — consolidate the best of both sides, don't blind-pick `--ours`/`--theirs`.
   See the `resolve-conflicts` skill (alias `rc`) for the how-to. Don't push a
   half-resolved merge.

7. **Run the repo's pre-commit checks before committing a conflict
   resolution.** Run whatever the current repo's checks are — build, lint,
   test, spellcheck — and only proceed once they pass. If the repo ships
   `render` / `lint` / `spell` / `test` skills, use them. A clean,
   conflict-free merge auto-commits and needs no extra commit.

   <details><summary>Example: an R + Quarto package</summary>

   ```bash
   quarto render <chapter.qmd> --to html      # each parent chapter touched by the merge
   Rscript -e 'lintr::lint("path/to/file")'   # each changed .R / .qmd
   Rscript -e 'spelling::spell_check_package()'
   ```
   (Or use that repo's `quarto-preflight` / `render` / `lint` / `spell` skills.)
   </details>

8. **Push the branch back to origin:**
   ```bash
   git push origin HEAD   # PUSH
   ```
   Because step 4 already merged the remote tip, this is a fast-forward of the
   remote and won't be rejected. If it *is* rejected, the remote moved again
   between fetch and push — re-run from step 1.

## Notes

- If everything is already up to date (steps 3–5 all no-ops, clean tree), say
  so and stop — nothing to push.
- Order matters only loosely: merging `origin/main` first (step 3) then the
  remote branch (step 4) is the canonical flow, but the reverse converges to
  the same tree. Optional step 5 papers over whichever you did first.
- This skill is the sync-with-main step of an `ardi` round (step 4). When
  iterating, run it before each review trigger.
- Only merge **`origin/main`** and **`origin/<this branch>`** — never another
  open PR's branch. Cross-PR changes belong in their own branch.

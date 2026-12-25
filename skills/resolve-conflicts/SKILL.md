---
name: resolve-conflicts
description: "Resolve merge conflicts. Aliases: rc, rmc."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# resolve-conflicts — consolidate the best of both branches

A merge conflict means **both** branches edited the same region — and each side
changed it for a reason. The right resolution almost always keeps the *intent*
of **both** sides. The default failure mode is to grab one side wholesale
(`--ours` / `--theirs`) and silently throw the other branch's work on the
floor. Don't. **Consolidate, don't choose.**

## When this fires

- Any git operation stops on a conflict: `git merge`, `git rebase`,
  `git cherry-pick`, `git stash pop`, `git pull` (merge *or* rebase),
  `git revert`. The tell is
  `CONFLICT (content): Merge conflict in …` and `Unmerged paths:` in
  `git status`.
- "resolve the conflicts", "fix the merge conflicts", "I have a merge
  conflict", "consolidate the best of both branches", "help me merge these
  branches", "the branch won't merge cleanly".
- **Delegated from another skill**: `sync-pr-branch` step 5 ("resolve any
  conflicts fully"), `clean-branches`' rebase-onto-main step, or a stacked
  `gii` MR. When one of those stops on a conflict, run this.

## Verify before you act — don't trust `mergeable` alone

Before claiming and fixing a PR flagged by a cascade conflict scan
(`post-merge` step 1.5, `ardi`'s opportunistic sweeps, `wrap-up` step 1), get
ground truth locally instead of acting on the API field directly:

```bash
git fetch origin main <branch> -q   # FETCH
git merge-tree --write-tree origin/main origin/<branch>   # git >=2.38; no worktree/checkout needed
echo "exit: $?"   # 0 = clean merge (no action needed); 1 = real conflict exists
```

Two failure modes this catches:

- **`mergeable == "UNKNOWN"` is not "no conflict."** GitHub returns `UNKNOWN`
  right after a push or a sibling PR's merge, while it's still computing —
  sometimes for minutes. A cascade scan that filters only
  `mergeable == "CONFLICTING"` silently skips a PR stuck in `UNKNOWN` even
  when it's genuinely conflicting. Treat `UNKNOWN` the same as
  `CONFLICTING`: a candidate to verify, not a PR to skip.
- **`mergeable == "CONFLICTING"` (or a `dirty` mergeable_state) can itself be
  stale.** GitHub computes it against whatever `main` snapshot it last saw —
  if a sibling PR merged since, the flag may still say conflicting even
  though a fresh merge against current `main` is clean. Acting on a stale
  flag risks wasted resolution effort. (Seen on ai-config#372: flagged
  `dirty`, but `git merge-tree` against current `main` came back clean —
  no manual resolution was needed, just a `git merge` + push.)

If `git merge-tree` exits clean, there's nothing to resolve — skip the PR (or,
if you want the branch to reflect the now-current `main`, do a plain
`git merge origin/main && git push`, no conflict markers involved). Only
proceed to the consolidation procedure below when it reports a real conflict.

**Check `git --version` before trusting the exit code — on git <2.38 this
command fails a different way that a naive check misreads.** `--write-tree`
mode doesn't exist before 2.38; on an older install the command errors with
`fatal: unknown rev --write-tree` (a non-zero exit, same as a real conflict)
or, if scripted with a text-based check instead of the exit code, an error
message that a naive `grep -qi conflict` fails to match — silently
misclassifying every single PR in a batch scan as clean (a false negative
that defeats the whole scan; hit across a 5-PR cascade scan on ai-config,
2026-07-03). Confirm `git --version` is 2.38+ before relying on this
command's exit code at all. On an older git, use the legacy 3-arg form
instead (same read-only guarantee, no worktree/checkout):
```bash
base=$(git merge-base origin/main origin/<branch>)
git merge-tree "$base" origin/main origin/<branch>   # git <2.38 (any version)
# conflict markers ("<<<<<<<") in the output = real conflict; empty/clean = no conflict
```

## Core principle: consolidate the best of both branches

Each conflict hunk has three inputs — the common **base**, **our** side, and
**their** side. Picking a winner is right only when one side's change is
genuinely the *same* edit, or strictly subsumes the other. Otherwise the merge
should contain a **synthesis** that honors both:

- Two different features touching neighbouring lines → keep **both** edits.
- A refactor on one side + a bugfix on the other → apply the bugfix *to the
  refactored code*.
- A rename on one side + an edit to the old name on the other → carry the edit
  onto the new name.
- **A conflict over a string your branch turned into one shared definition**
  (several per-consumer copies of a text, now read from one variable or file)
  is not a one-hunk decision.
  Main's edit may have been meant for only some of the consumers.
  Before folding main's wording into the shared string,
  list every file or chunk that reads it (`grep` for the name),
  and read what main did to each consumer.
  If main treated them differently, split the string.
  (Morrison-Lab/lds#2208: main reworded the alt text of the interactive figures
  and deliberately kept the old wording for the static matplotlib figure;
  putting the new wording into the shared string changed both,
  and the review blocked the merge head, ai-config#5270.)
- **`CONFLICT (add/add)` on the same newly-added file** (common with sibling PRs)
  → compare `:2:` vs `:3:` first; keep the side that carries the newer
  baseline (often `main` after a sibling PR merged), then manually re-apply any
  newer deltas from the other side (review fixes, wording corrections, version
  pins) before staging.

If you can't see why a side changed the hunk, you're not ready to resolve it —
go read the history first (step 2).

## Procedure

1. **Survey the battlefield.** Know which operation you're in (the semantics of
   "ours"/"theirs" depend on it — see the warning below) and list the
   conflicted files:
   ```bash
   git status                                   # header names the operation
   git diff --name-only --diff-filter=U         # just the unmerged paths
   ```

2. **Understand BOTH sides before editing a single hunk.** For each conflicted
   file, look at the three-way picture and *why* each side diverged:
   ```bash
   git log --merge --oneline -- <file>   # commits from both sides (during a MERGE)
   git show :1:<file>                    # BASE (common ancestor)
   git show :2:<file>                    # OURS  (HEAD / current side)
   git show :3:<file>                    # THEIRS (incoming side)
   ```
   The `:1:`/`:2:`/`:3:` index stages work in any conflicted operation.
   `git log --merge` is merge-only; for the others, inspect the incoming side
   directly via the operation's ref — `git show MERGE_HEAD` (merge),
   `REBASE_HEAD` (rebase), `CHERRY_PICK_HEAD` (cherry-pick), `REVERT_HEAD`
   (revert), or the kept `stash@{0}` entry for a stash pop
   (`git stash show -p stash@{0}`).
   Ask: what problem was each side solving? Different features? One refactor +
   one fix? A move/rename vs an in-place edit? The answer dictates the merge.

3. **Consolidate.** Edit the working file into a version that keeps the valuable
   change from **both** sides, then delete every conflict marker
   (`<<<<<<<`, `=======`, `>>>>>>>`). Take one side wholesale only when you've
   confirmed the other side has nothing worth keeping — and note that you did.

   **Record a decision for every hunk.**
   Draft the table while you resolve, and finish it before you finish the
   operation.
   For each conflict hunk, write one row: what you kept from each side, what
   you dropped (from which side) and why, and what you modified and why.
   Write each side's real name, its branch, commit or stash entry, in place
   of `<side A>` and `<side B>`, never "ours" or "theirs", since those flip
   in a rebase (see the warning below).
   For a merge, put the table in the merge commit message.
   When the work is on a PR, also post it in the PR comment that announces
   the result, since a squash merge discards the merge message and a rebase,
   cherry-pick, revert or stash pop leaves none.
   With no PR, put it in your report to the user.
   A reviewer can then check each choice against both sides without redoing
   the operation.
   In the table, `<n>` is the hunk's number within the file, counted from 1,
   and `<lines>` is a line range (`12-18`), never the text itself, which
   would break the table row.
   The range is in the resolved file, except under "Dropped", where it is in
   the named side's version of the file.
   Write one row per dropped range, so a hunk that drops lines from both
   sides gets two rows; repeat `<path>`:`<n>` in each row, and put the Kept
   and Modified ranges on the first row only, with `none` in the others.
   Write `none` in any empty cell.
   For a conflict with no text hunks (delete/modify, rename, binary), write
   `whole file` for `<n>` and `<lines>`:

   | File:hunk | Kept from `<side A>` | Kept from `<side B>` | Dropped (side, why) | Modified (why) |
   | --- | --- | --- | --- | --- |
   | `<path>`:`<n>` | `<lines or "none">` | `<lines or "none">` | `<lines>` (`<side>`, `<reason>`) | `<lines>` (`<reason>`) |

   A row with something in "Dropped" and no reason is the defect this table
   exists to expose: content that either side added may be dropped only by a
   decision you can state (Ezra, 2026-10-23, ai-config#4716).

   **Also check whether the merged result duplicates content that already
   exists elsewhere in the file — a separate problem from the textual
   conflict itself.** This can arise two ways: a single incoming PR may
   internally copy a sentence into a new section (the merge is clean, but
   the result now says the same thing twice), or both branches may
   independently add equivalent sentences in different sections (a
   cross-branch variant with the same symptom). In both cases `git
   merge`/`merge-tree` reports zero conflicts even though the result
   contains duplication — sometimes with a pronoun or reference that only
   made sense in its original location. Grep the merged file for the
   distinctive phrase from each side's addition before finishing;
   if it already appears elsewhere, keep one copy (usually the version with
   the clearer standalone referent) and drop the redundant one. (ai-config#446:
   the merge itself was clean, but the incoming PR's own diff had separately
   duplicated a CLAUDE.md sentence verbatim into a different section, where
   "this policy" lost its antecedent — the intra-PR variant, caught by the
   `@claude` review bot as a distinct finding from the conflict resolution.)

   **Then read each resolved file whole, as one document.**
   Choosing the better side hunk by hunk can splice two self-consistent halves into an incoherent whole:
   each side is consistent with itself, so no per-hunk judgment sees that the combination is worse than either.
   On d-morrison/rme#1138, one side's opening and the other side's closing used one name for three different objects.
   The repair has its own trap: unifying the notation made one symbol stand for both sides of the inequality the sentence compared,
   a circular definition found two review rounds later.
   - **Do:** read the resolved file top to bottom, and check that every term and symbol means one thing throughout.
   - **Do:** after unifying notation, check that each comparison still has distinct symbols on its two sides.
   - **Don't:** treat a resolution as done because each hunk, judged alone, took the better side.

4. **Prove no markers (or whitespace damage) slipped through:**
   ```bash
   git diff --check                      # flags leftover markers + whitespace errors
   grep -rnE '^(<<<<<<< |======= *$|>>>>>>> )' . --exclude-dir=.git   # precise markers, portable -E
   ```

5. **Run the repo's pre-commit checks before committing the resolution.** A
   merge where each side compiled *separately* can still break *combined*.
   Build / lint / test / spellcheck per the current repo (use its `render` /
   `lint` / `spell` / `test` skills if it ships them). Don't commit a
   resolution that fails checks.

6. **Stage the resolved files, then finish the operation** — never `--abort` or
   `--skip` away a conflict you were asked to resolve. The finish command
   matches the operation `git status` names, **not** the command you typed
   (a `git pull` is a merge *or* a rebase underneath --- check which).
   Run any script that resolves the markers in a call of its own, before the call that commits:
   `hooks/no-commit-with-conflict-markers.py` reads the files before the command starts,
   so it refuses a chained `resolve && git add && git commit` whole, and the resolver never runs
   ([ai-config#5938](https://github.com/Morrison-Lab/ai-config/issues/5938)):
   ```bash
   git add <file> …
   git commit                 # merge (message prefilled from MERGE_MSG)
   git rebase --continue      # rebase (incl. `git pull --rebase`)
   git cherry-pick --continue # cherry-pick
   git revert --continue      # revert (message prefilled)
   # stash pop: no commit/continue — `git add` the resolution, then `git stash drop`.
   #   A conflicted pop does NOT auto-drop the stash, and dropping it is
   #   independent of committing: the resolved changes stay as working-tree edits.
   ```

## Post-resolution checklist (Do-Confirm)

**Pause point:** a merge whose conflicts you resolved has been committed, and nothing has been pushed yet.
After a rebase, cherry-pick, revert or stash pop there is no merge commit for these commands to read, so confirm steps 3 to 5 of the procedure instead.
This is a Do-Confirm list, per [`skill-checklists`](../../shared/workflow/skill-checklists.md): the procedure above is done from memory, and this list confirms its results before a push makes them public.
Each item names the observation that confirms it.
Record the merge commit's full SHA first (`git rev-parse HEAD`) and start each later command with `M=<that sha>;` (with the semicolon, so `$M` is set before the rest of the line expands), since a shell variable does not survive into a later tool call;
never re-derive it from `HEAD` after a fix commit, which would make `$M^1` the merge itself.
Recorded once, it keeps a later fix commit from moving the parents the items compare against: `$M^1` is the pre-merge head and `$M^2` the incoming side.
Items 1 to 3 read the merge commit `$M`;
items 4 to 9 read the current `HEAD` and working tree, so they see your fixes.
Confirm items 1 to 3 before you make any fix commit, since their remedies act on the merge commit while it is still `HEAD`: where item 1 or 3 fails, redo the merge (`git reset --keep "$M^1"`, then merge again), record `M` again and restart at item 1;
where item 2 fails, amend only the message (`git commit --amend --only`, which keeps both parents and leaves staged changes out).
Where any later item fails, fix it in a new commit, then confirm items 4 to 9 again.
Items 6 to 8 apply only when the repository has the thing they name.
The failures behind items 1 and 5 to 8 are recorded in [`sync-with-main`](../../shared/workflow/sync-with-main.md).

1. **Killer item:** `git show -s --format=%P "$M"` prints two hashes.
   One hash means no merge happened, whatever the message says, and the branch never took in the base it claims to have resolved against.
2. The decision table from step 3 has a row for every conflict hunk, and every "Dropped" cell states a reason.
3. **Killer item:** gha's `check-merge-drops`, run locally against `$M^1` as the section below shows, reports no dropped line.
   A drop found only in CI cannot be fixed without a force push, which is denied, so the PR has to be closed and replaced by a new one ([mds#913](https://github.com/Morrison-Lab/mds/pull/913)).
4. The marker grep from step 4 prints nothing, and `git diff --check "$M^1" HEAD -- <conflicted paths>` flags no line inside a hunk you resolved or added by a later fix commit.
5. For every path the incoming side deleted or renamed (`git diff --name-status -M "$M^1" HEAD | grep -E '^(D|R)'`), `git grep -n "<old-path>"` finds only historical citations of the removal.
6. Every extracted copy of logic in a conflicted file (a script pulled out of a workflow, a doc example) matches the incoming side's current version line for line once indentation is stripped.
7. For a changelog or other growing list the merge touched, the splice delta in [`batch-merge-and-resolve`](../../shared/workflow/batch-merge-and-resolve.md#the-instrument-lesson-which-is-the-transferable-part) prints neither `merge introduced splice(s)` nor `CHECK NOT RUN`.
   Run all of it except its `pre=` and `git merge` lines, which assume the merge has not run yet, with `"$pre"` replaced by `"$M^1"` and `origin/main` by `"$M^2"`.
   Every heading the markdown linter flags under MD022 in that file is also flagged in `$M^1`'s or `$M^2`'s version of it (lint `git show "$M^1:<path>"` and `git show "$M^2:<path>"` saved as temporary files in the same directory as `<path>`, so the repository's linter config applies to all three), and delete both copies before item 8, so no later lint or commit picks them up.
8. In an R package with a `version-check` job, the `Version:` in `DESCRIPTION` exceeds the base branch's, read after a fresh `git fetch` of the base.
9. The repository's build, lint, test and spellcheck commands from step 5 pass on the result.

## Keep every added line in the merge commit; make deliberate removals in a later commit

gha's `check-merge-drops` reports any line either parent added that the merge commit drops.
It cannot tell a deliberate removal from a lost line, so a merge that also rewords or deletes by hand goes red.
On [mds#913](https://github.com/Morrison-Lab/mds/pull/913) (2026-11-30), the merge commit dropped main's three-axiom sentence and four stale `check-term-links: allow` comments, all on purpose.
The PR failed in fail mode, and a force push to rebuild the history was denied,
so the only fix was to close mds#913 and its stacked PR and open [mds#926](https://github.com/Morrison-Lab/mds/pull/926) and [mds#928](https://github.com/Morrison-Lab/mds/pull/928).

- **Do:** keep every line both sides added in the merge commit, even if the result reads wrong for that one commit.
  Put each deliberate removal or rewording in a separate ordinary commit after the merge.
- **Do:** before pushing a merge, run the check locally against the pre-merge head:
  clone `Morrison-Lab/gha`, then run
  `PYTHONPATH=<gha>/check-common MERGE_DROPS_FAIL=true MERGE_DROPS_BASE_REF=<pre-merge head> MERGE_DROPS_HEAD_REF=HEAD python3 <gha>/check-merge-drops/check-merge-drops.py`.
- **Don't:** edit lines by hand inside the merge commit, however deliberate the edit.

When one side rewrote a line the other side added,
taking either side verbatim fails the check.
On lds#3504 (2026-12-03, a private repository the link checker cannot reach),
`main` had rewrapped two slider calls one argument per line,
so a merge that kept `main`'s calls dropped the branch's single-line ones.
The check reported them,
because a dropped line counts as superseded only by a line that is new in the merge, in neither parent, and at least 0.6 word-similar to it.
The check has no allow pragma.

- **Do:** in the merge, write each conflicting line in a new form close to the line the merge would otherwise drop,
  such as the kept side's content in the dropped side's layout,
  then restore the kept side's exact form in the next, ordinary commit, whose message says why.
- **Don't:** keep both sides' lines when that leaves duplicate definitions, or reach for `git checkout <ref> -- <path>` to pick a side (the safety net blocks it, and it drops the other side's additions).

## A submodule-pin conflict can be an uninitialized submodule

A fresh cloud clone leaves submodules unchecked-out,
so git cannot see whether the PR's pin is an ancestor of the base's,
and a PR whose only change against `main` is an older pin reads as `dirty`.
On sds#612 (2026-11-28), the PR pinned `latex-macros` at d3fca4b and `main` at ac93b7f;
after `git submodule update --init latex-macros`,
`git merge origin/main` fast-forwarded the pin with no conflict at all.

- **Do:** init the submodule and check `git -C <sub> merge-base --is-ancestor <pr-pin> <base-pin>` before resolving a gitlink by hand;
  if the PR pin is an ancestor, merging the base keeps the base's pin, and the PR body should drop its "bump" bullet.
- **Don't:** reach for `git checkout <ref> -- <submodule>` to pick a side;
  the Safety Net hook blocks it, and an initialized submodule usually makes the choice unnecessary.
- **Do:** when the pin is the PR's only change and the base's pin already contains it,
  close the PR as superseded, with a comment naming the PR that moved the base's pin.
  The merge would leave an empty diff against the base, and nothing would remain to review or merge.
  On lds#3588 (2026-12-04), its pin c29ed9b was an ancestor of the 08cb96f that lds#3646 had put on `main`.
- **Don't:** push such an empty-diff merge to "fix the conflict";
  it spends a CI and review round on a PR with nothing in it.

## ⚠️ "ours" and "theirs" flip between merge and rebase

- In a **merge** (`git merge X` on branch `B`): `ours`/`:2:` = `B` (where you
  are), `theirs`/`:3:` = `X` (being merged in).
- In a **rebase** (`git rebase X` on branch `B`): rebase replays *your* commits
  onto `X`, so `ours`/`:2:` = **`X`, the branch you're landing on**, and
  `theirs`/`:3:` = **your own commit being replayed**. The opposite of a merge.

Confirm which physical branch is "ours" before you reach for `--ours` /
`--theirs` — getting this backwards silently keeps the wrong side. (This is
*why* the skill defaults to consolidating both rather than picking a side.)

## Relationship to other skills

- **`sync-pr-branch`** (aliases `sync` / `merge-main` / `resync-branch`) — its
  step 5 says "resolve any conflicts fully"; **this** is that step's how-to.
  Run it when that sync stops on a conflict, then return to finish the sync.
- **`clean-branches`** — when rebasing a stale branch onto `main` hits a
  non-trivial conflict, resolve it here instead of skipping the branch.
- **`gii` / `split-concerns`** — stacked or parallel MRs are the usual source
  of conflicts; this is how you clear them once they collide.
- **`check-history`** — run *before* implementing to avoid creating avoidable
  conflicts/regressions in the first place; this skill cleans up the ones that
  still happen.
- **`session-lock`** — **not** this skill.
  It is
  about two AI *sessions* clobbering one local checkout (a locking concern),
  not git *content* conflicts. Different sense of "conflict."

## Anti-patterns

- ❌ Blind `git checkout --ours/--theirs <file>` (or `git merge -X ours/theirs`)
  without confirming the dropped side had nothing worth keeping — the classic
  silent-data-loss move.
  The hook `hooks/warn-one-sided-conflict-resolution.py` warns on these commands (and on `restore`, `merge-file`, `rebase`, `cherry-pick`, `revert` and `pull` with the same options).
  It also warns on `git merge -s ours`, which drops the other branch's changes entirely.
- ❌ Resolving a hunk before understanding *why* each side changed it.
- ❌ Finishing a merge, rebase, cherry-pick, revert or stash pop
  with no per-hunk keep/drop/modify record (step 3),
  so nobody can tell a deliberate drop from a lost line.
- ❌ Carrying the wording from one conflicting hunk into a string that several
  consumers share, without reading main's version of each consumer.
- ❌ Mixing up "ours"/"theirs" in a rebase (they're reversed vs a merge).
- ❌ Committing with conflict markers still in a file — always `git diff --check`.
- ❌ Resolving with a regex that does not anchor the markers at line start.
  A file can quote the marker strings in its own text: `hooks/hooks.json`
  carries them in a hook's `why` field, and on 2026-11-19 an unanchored
  `re.S` keep-both regex matched there and corrupted the JSON
  ([ai-config#5884](https://github.com/Morrison-Lab/ai-config/issues/5884)).
  `no-commit-with-conflict-markers.py` caught nothing, because the markers it
  looks for were gone.
  Anchor with `re.M` and `^`, or rebuild the file from `git show :2:<path>`
  plus the other side's hunk, and parse a JSON or YAML result before staging.
  To start over, `git show :2:<path>` and `:3:<path>` still hold both sides
  until `git add`; `git checkout -m` and `git restore --merge` are refused by
  the Safety Net hook.
- ❌ Committing the resolution without running the repo's build/lint/test checks.
- ❌ `git rebase --skip` / `git merge --abort` to dodge a conflict you were
  asked to resolve.
- ❌ Force-pushing a half-resolved merge/rebase.
- ❌ Restoring a whole file from a pre-merge commit
  (`git show <old>:<path> > <path>`) to recover one entry --- that reverts every
  other change the file has taken, including everything the merge just brought
  in.
  Rebuild the resolution from the conflict stages (`:1:`/`:2:`/`:3:`, above)
  and swap in only the hunk you came for.
  Note that `git show :<path>` is not a safe baseline here.
  While the path is conflicted it has no stage 0 and the command fails, and
  once you have staged a resolution stage 0 holds *your* content --- so if the
  bad restore is what you staged, that is what comes back.
  See
  [`batch-merge-and-resolve`](../../shared/workflow/batch-merge-and-resolve.md)'s
  "The recovery has a silent failure mode of its own, and no merge produces
  it", which is why the batch pass's per-merge re-check never surfaces this
  one.
- ❌ Rewriting a file from scratch with no conflict in sight,
  such as rebasing a repo's instruction files on another repo's.
  That is a one-sided merge of the old file, and it drops content the same way,
  with no markers to warn you.
  Before pushing, list what the old version had
  (`git diff <base> -- <path>`, removed lines),
  and confirm each substantive line either moved somewhere or was deliberately cut.
  On 2026-09-28 a rebuild of Morrison-Lab/mln's `CLAUDE.md` and `AUTHORING.md` on rme's layout
  dropped repository roles, a CI deadlock's symptoms, conversion history and rule links
  until that audit restored them.

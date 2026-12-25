# Git fetch

Fetch-specific behavior: what `git fetch` writes to `FETCH_HEAD`, which ref a later read resolves to, and how a fetch that fails or is dry-run differs from one that succeeds.
Split out of [`git.md`](git.md) (ai-config#694 pattern) at the 1250-line gate.

## `FETCH_HEAD` is a file git replaces, and `rev-parse` reads its FIRST line

Measured git 2.43.0.

A multi-ref fetch writes every ref, one per line, in the order named, and `git rev-parse FETCH_HEAD` returns the **first**.
So name the ref you want first; a multi-ref fetch is not itself the hazard.
A **later** fetch is, because it replaces the file.

Each line is `<sha>` TAB `[not-for-merge]` TAB `<description>`, so `cut -f2` reaches the middle field rather than the description.

A fetch naming a missing ref truncates `.git/FETCH_HEAD` to zero bytes, and `rev-parse --verify` then fails loudly rather than returning a stale value --- the safe direction, and where the routine `couldn't find remote ref` case after a squash-merge auto-delete lands.

`--dry-run` is the unsafe one: it prints `* branch <ref> -> FETCH_HEAD` and writes nothing, so a read afterwards answers the *previous* fetch while git has just said otherwise.
`--no-write-fetch-head` also preserves the prior value, but claims nothing.

Resolve and **print** the SHA in the same command as the fetch, then use the printed value: [`fully-clean`](../shared/workflow/fully-clean.md) records that a shell variable does not survive into a later tool call.

[`verify-the-right-artifact`](../shared/workflow/verify-the-right-artifact.md)'s "A ref that resolves to a different commit than it did a moment ago" carries the worked case and the pattern/anti-pattern pair (ai-config#3704).

## Untracked files in a checkout that is behind upstream may already exist upstream

A `git status` that reports `[behind N]` (`-sb` form) or `Your branch is behind` (long form) and also lists `??` entries shows files the checkout has not pulled, not necessarily files the repository lacks.
Measured 2026-10-07 (mlr): `git status -sb` printed `## main...origin/main [behind 23]` with `?? books/mcs.pdf` and `?? books/mml-book.pdf`, and the files were reported as new.
They were byte-identical to files already on origin/main, uploaded through the GitHub web interface.

- **Do:** run `git fetch`, then `git ls-tree -r --name-only origin/<branch> -- <paths>` (or `git cat-file -e origin/<branch>:<path>`) before calling untracked files in a behind checkout new or adding them.
- **Don't:** treat `??` in a stale checkout as proof that a file is absent from the repository.

`hooks/warn-untracked-in-behind-checkout.py` adds this as context after such a `git status` ([ai-config#4360](https://github.com/Morrison-Lab/ai-config/issues/4360)).

## Fetch again after your own PR merges, before branching the next one

A `origin/main` ref fetched before a merge does not contain the merge.
On 2026-11-05, in a run of Morrison-Lab/mds page moves (Morrison-Lab/mcs#60), a branch cut from such a stale ref missed the just-merged commit and conflicted when the stashed work came back.

- **Do:** run `git fetch origin main` after every merge of a PR you drove, then branch from `origin/main`, then check `git log --oneline -1 origin/main` names the merge.
- **Don't:** reuse the `origin/main` that an earlier fetch in the same session left behind.

## In a single-branch clone, `git fetch origin main` updates no `origin/main`

A `git clone --depth 1 -b <branch>` clone fetches only that branch's refspec.
A later `git fetch origin main` writes `FETCH_HEAD` but no `origin/main`,
so `git merge origin/main` fails with "not something we can merge"
(Morrison-Lab/rme#1515, 2026-12-01).

- **Do:** run `git fetch --depth=50 origin main`, then merge `FETCH_HEAD` in a separate command,
  adding the `MERGE_MAIN_FOR` prefix when the merge guard requires it ([`sync-with-main`](../shared/workflow/sync-with-main.md)).
  `FETCH_HEAD` writes no remote-tracking ref, so it also holds under `fetch.prune=true`,
  where an explicit `main:refs/remotes/origin/main` refspec was measured to delete the ref on its first run
  ([`fully-clean`](../shared/workflow/fully-clean.md)).
- **Don't:** chain the fetch and the merge in one command,
  because the merge guard refuses it.

## A merge in a partial clone can fail partway and delete tracked files

Measured 2026-11-20 in a cloud lds clone made with `--filter=blob:none`.
`git merge origin/main` had to fetch blobs it lacked from the promisor remote.
That fetch failed with `upload-pack: not our ref` and `could not fetch <sha> from promisor remote`.
The merge stopped without writing `MERGE_HEAD`, so `git merge --abort` had nothing to abort, and four tracked files were missing from the working tree.
Nothing in the merge's output says files were removed: the only sign is a ` D` line in `git status --porcelain`.
`hooks/warn-merge-left-deletions.py` names those files after such a merge or pull run through Bash ([ai-config#6007](https://github.com/Morrison-Lab/ai-config/issues/6007));
a merge run by a script or in a terminal gets no note.

- **Do:** after any failed merge in a partial clone, run `git status --porcelain` before anything else.
  Restore each ` D` path with `git show HEAD:<path> > <path>`, since the Safety Net hook blocks `git checkout <path>`.
  That restores content but not the file mode, so `chmod +x <path>` any path that `git ls-tree HEAD <path>` lists as `100755`.
  Confirm `git status --porcelain` prints nothing, then run the merge again.
  The retry succeeded once the tree was clean.
- **Don't:** read a merge that left no `MERGE_HEAD` as a merge that changed nothing, or commit on top of the deleted files.

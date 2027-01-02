---
name: clean-worktrees
description: "Clean stale git worktrees. Aliases: cw."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# Clean Worktrees (aka CW)

Sweep **dead git worktrees** out of the current repo. Agent isolation and the
`session-lock` skill spin up worktrees under `.claude/worktrees/<name>/` (or
`<repo>.worktrees/<name>/`); after a PR merges or a session ends, the worktree
lingers on disk with a merged or `[gone]` branch. This skill removes the dead
ones safely and leaves everything live untouched.

This is the **worktree** counterpart to `clean-branches` (which sweeps
*branches*). A worktree holds a branch checked out into its own directory, so
the two are complementary: remove the dead worktree here, then `clean-branches`
deletes the now-free branch (or this skill deletes it inline).

## When this fires

- "clean worktrees", "cw", "prune worktrees"
- "clean dead worktrees", "remove stale worktrees", "tidy up worktrees"
- "which worktrees can I delete?"
- After a batch of PRs merge and the `.claude/worktrees/` dir has grown.

## What a worktree is (and why they pile up)

`git worktree` checks a branch out into a *second* working directory that shares
the repo's `.git`. Sources in this setup:

- **Agent isolation** — the `Agent` tool's `isolation: "worktree"` and the
  harness's per-session worktrees (`.claude/worktrees/<name>/`). Auto-removed
  *if unchanged*, but a worktree that got any commit is left behind.
- **`session-lock`** — `ai-session.sh worktree <branch>` isolates a top-level
  session into its own worktree.
- **Manual** — `git worktree add`.

None of these self-clean once they have commits, so they accumulate.

## Definitions

| Category | Criteria | Action |
|----------|----------|--------|
| **Prunable stub** | Worktree *record* whose directory no longer exists on disk (removed manually) | `git worktree prune` |
| **Dead** | Linked worktree, **clean** tree, branch **merged into `origin/main`** OR upstream **`[gone]`** with no unique unpushed commits, **no live session**, not the current/main worktree | `git worktree remove` + delete its branch |
| **Dirty** | Uncommitted changes, or unique commits not on `origin/main` and not pushed | **Skip** — flag; only `--force` after explicit confirmation |
| **Active** | Live `session-lock` session registered, the **current** worktree, the **main** worktree, an open PR on its branch, or last commit < 7 days old **and its PR has not merged** | **Skip** --- never touch |
| **Locked** | `git worktree list` marks it `locked` | Check it with `scripts/check-unpushed-worktrees.py`, which reads locked worktrees too, and report any unpushed commits (ai-config#5902); otherwise **skip** unless the user confirms; then `git worktree unlock` before removing |

"Clean tree" and "branch landed" must **both** hold for **Dead** — a clean tree
whose commits never merged is **Dirty** (unpushed work), not dead.

## Procedure

### 1. List worktrees

```bash
git worktree list --porcelain
```

Each block gives `worktree <path>`, `HEAD <sha>`, and `branch <ref>` (or
`detached` / `locked` / `bare`). Note the **main** worktree (the repo root —
`dirname` of `git rev-parse --git-common-dir` when `.git` is a directory) and
the **current** worktree (`git rev-parse --show-toplevel`). Never remove either.

**Capture each linked worktree's directory mtime now, before any further `git` command touches it.**
Running `git -C <path> status` (step 3a below, and `git worktree prune`, and `git fetch`) writes to the index and bumps that worktree's own directory mtime as a side effect --- destroying it as a liveness signal before it is ever read.
The recency guard (step 3e) reads the last **commit** date, which this does not replace;
this is a *corroborating* signal for the case step 3d cannot answer (an unregistered harness- or `Agent`-created worktree), where mtime is sometimes the only evidence that a session is actively writing there:

```bash
MTIME_SNAPSHOT=$(mktemp)
for wt in <linked-worktree-paths>; do
  stat -f '%m %N' "$wt" 2>/dev/null || stat -c '%Y %n' "$wt"   # BSD vs GNU stat
done > "$MTIME_SNAPSHOT"
```

A worktree directory mtime newer than a few minutes ago, captured here before classification runs, is worth treating as a live-session signal even when step 3d reports nothing registered.

### 2. Prune admin stubs (safe)

`git worktree prune` only drops records for worktrees whose directory is already
gone — it never deletes a directory. Preview, then prune:

```bash
git worktree prune --dry-run -v
git worktree prune -v
```

### 3. Classify each linked worktree

Refresh remote-tracking state **once** up front so the merged / `[gone]` checks
below are accurate:

```bash
git fetch --prune origin
```

Then, for every worktree except the main and the current one:

#### a. Dirty check — uncommitted work

```bash
git -C <path> status --porcelain    # any output → DIRTY, skip (or --force only on confirmation)
```

#### b. Unpushed / unmerged check — unique work that lives nowhere else

```bash
git -C <path> rev-parse --abbrev-ref HEAD                 # the branch
gh pr list --head <branch> --state open --json number,url  # LIST_PRS — open PR? (glab mr list on GitLab)
git rev-list --count origin/main..<branch>                # commits ahead of main
git rev-list --count <branch>@{upstream}..<branch> 2>/dev/null \
  || echo "no-upstream"                                   # unpushed commits (or no remote)
```

Evaluate in this order so the label matches the Definitions table:

1. **Open PR** → **Active**, skip (short-circuits — takes precedence even if the
   branch also has unpushed commits).
2. Else ahead of main **and** (unpushed or no upstream) → **Dirty** (unpushed
   work), skip.
3. Else ahead of main but fully pushed → **Active**, skip.

#### c. Branch-landed check — is the work safely on main?

```bash
# --format gives plain names — plain `git branch --merged` prefixes a branch
# checked out in a linked worktree with `+` (not two spaces), so a fixed-column
# grep would miss every branch this skill evaluates. -Fxq: fixed string + whole
# line, so a branch name with regex metachars (`.`, `+`, `*`) can't match loosely.
git branch --merged origin/main --format='%(refname:short)' \
  | grep -Fxq "<branch>" && echo MERGED
# -Fx: fixed string + whole line, so a branch name with regex metachars
# (`.`, `+`, `*`) can't match loosely. for-each-ref emits exactly "<branch> [gone]".
git for-each-ref --format='%(refname:short) %(upstream:track)' refs/heads \
  | grep -Fxq "<branch> [gone]" && echo GONE
```

Merged into `origin/main`, or upstream `[gone]` with **no** unique commits (3b
returned 0) → the work has landed.

**Squash-merge repos break both checks above — verify via PR state instead.**
A squash merge rewrites the branch's commits into one new commit on `main`, so
the branch's own commits are never ancestors of `origin/main`: `git branch
--merged` won't show it as MERGED, and step 3b's ahead-of-main count won't be
0, so the `[gone]`-with-no-unique-commits path won't fire either — both landed
checks silently fail on every squash-merged branch, misclassifying it as
**Dirty** (unpushed work) instead of **Dead**. Don't trust local ancestry for
landed detection in a squash-merge repo (check `git log --oneline -5
origin/main` for single-commit messages — GitHub's default squash-commit
subject is `"<title> (#N)"`, though a repo can configure a different template
(e.g. `Lacaedemon/sparta` uses `"PR #N: ..."`) — or just try it, the false
positive is cheap to spot once you know to look). Use the PR's own merge
state as the authoritative signal instead:
```bash
gh pr list --head <branch> --state all --json number,state,mergedAt --jq '.[0]'   # LIST_PRS
```
A `"state": "MERGED"` entry means landed regardless of what the ahead/merged
checks above say. (Hit on `Lacaedemon/sparta`, 2026-07-02: ~40 of 48 worktrees
slated for cleanup showed `ahead=2` to `ahead=15` on the naive check — every
one had actually merged via squash minutes to hours earlier.)

**`git cherry origin/main <branch>` fails on the same squash-merged branches, for a different reason than `git branch --merged` does.**
`git cherry` compares by **patch content** (a patch-id computed per commit), not by ancestry --- so it is not simply "another ancestry check" and could in principle recognize a squashed commit whose diff matches.
In practice it did not: measured during a 2026-09-10 `clean-git` sweep over several squash-merged worktrees, `git cherry origin/main` reported `+` (not found upstream) for every commit, the same false-Dirty outcome `git branch --merged` and the ahead-of-main count produce.
Don't reach for it as a "more precise" alternative to those two on the strength of its different mechanism;
the mechanism differs, the failure mode measured here does not.

**A detached worktree has no branch, so the squash-merge escape hatch above
does not apply to it --- and the naive check it falls back to is the one that
is wrong in a squash-merge repo.**
Every landed-detection route in 3b and 3c keys on a branch name: `gh pr list
--head <branch>`, `git branch --merged`, `<branch>@{upstream}`.
A detached HEAD answers none of them, so classification silently drops to the
ahead-of-main count --- which the warning above already establishes is
meaningless here, since a squash merge guarantees it is nonzero.

The result reads as the *safe* answer while being the wrong one.
`ahead=5` with no branch and no upstream looks exactly like commits that exist
nowhere else, so the worktree is labelled **Dirty** and kept indefinitely,
when in fact its work merged hours earlier.

Diff the content instead, which needs no branch:

```bash
h=$(git -C <path> rev-parse HEAD)
git diff --name-only origin/main "$h" -- <files the unique commits touched>
```

Scope it to those files.
A bare `git diff origin/main <head>` reports every file `main` has gained
since the worktree was cut, which in an active repo is hundreds --- all of it
`main`'s drift rather than the worktree's work, and it buries the answer.
Get the file list from the worktree's own commits first, then diff only
those:

```bash
git log --name-only --format='' "origin/main..$h" | sort -u
```

Note the `$h` rather than `HEAD`.
A detached worktree's head is not the head of wherever you are running the
command, so a bare `HEAD` silently reports on the current checkout instead ---
and without `--name-only --format=''` the command prints commit messages
rather than the file names the next step needs.
An empty diff means the content is on `main` and the worktree is **Dead**.

(2026-07-29, the same ai-config sweep: two detached worktrees showed
`ahead=5` and `ahead=2` and were classified Dirty on that basis.
Narrowed to the files their own commits touched, both diffed **empty**
against `main` --- one was PR #804's review fixes, already squash-merged, and
the other's two commits were both present in `jules-review.yml` on `main`.
The whole-tree diff for the same pair reported 222 and 221 changed files,
which is why the narrowing matters.)

**A non-empty result here is not proof of non-landing --- only an empty one is proof of landing.**
The remedy above states this correctly (empty diff → Dead) and it is easy to read as the converse too, which is false: `main` in an active repo keeps changing, including files a landed worktree's own commits touched, so a file this worktree changed can differ from `main` for reasons that have nothing to do with whether the worktree's specific commits landed.
Measured on a 2026-09-10 `clean-git` sweep of 9 detached worktrees: the scoped content diff reported DIFFERS for every one of them, none of which this test could then resolve --- a drifting `main` had touched the same files again after each worktree's own change landed.
Treat a non-empty result here as **inconclusive**, not as Dirty, and fall back to the tip-vs-`mergedAt` epoch comparison in step 3e (via the PR found from the worktree's own commit subject, since a detached worktree carries no branch for `gh pr list --head` to key on) --- that is the one landed-detection test in this section that a drifting `main` does not defeat, because it compares two fixed points in time rather than current tree content.

#### d. Live-session check — is another session using it?

```bash
# Plain `list` (NOT `--all`) — it prunes stale records and shows only LIVE
# sessions, so a worktree whose session already died won't be flagged Active.
("${CLAUDE_PLUGIN_ROOT:+$CLAUDE_PLUGIN_ROOT/skills/session-lock/scripts/ai-session.sh}" list 2>/dev/null \
  || ~/.claude/skills/session-lock/scripts/ai-session.sh list 2>/dev/null \
  || skills/session-lock/scripts/ai-session.sh list 2>/dev/null) \
  | grep -F "<path>"        # a live record on this worktree → ACTIVE, skip
```

(If `session-lock` isn't installed, skip this check — fall back to the dirty and
recency guards.)

**An empty result here is not evidence of no live session --- it is only evidence of no *registered* one.**
`ai-session.sh list` sees exclusively worktrees created through `session-lock`'s own `worktree` subcommand.
The harness's own per-session worktrees and the `Agent` tool's `isolation: "worktree"` (see `CLAUDE.md`'s "Subagent worktrees are assigned") are never registered, so this check returns `(no live sessions registered)` for one of those whether or not a session is actively working in it --- the empty result reads as a passed check while answering a narrower question than the step's own heading asks.
Cross-check the mtime snapshot from step 1 and, before removing anything, re-run the dirty check (step 3a) immediately before `git worktree remove` in step 5 --- see that step's own re-check, which is what actually catches this case in practice.

- **Do:** read an empty `ai-session.sh list` result as "no *registered* session", not as "no live session".
- **Do:** treat a worktree directory mtime bumped since step 1's snapshot as a live-session signal this check cannot supply on its own.
- **Don't:** classify a harness- or `Agent`-created worktree Dead on 3d alone, without the step 5 re-check confirming the tree is still clean immediately before removal.

#### e. Recency check — too fresh to judge

```bash
git -C <path> log -1 --format='%ci'    # last commit < 7 days → Active, skip
```

A worktree is **Dead** when 3a is clean, 3c says landed, 3d finds no live
session, and 3e is older than 7 days.

**A merged PR overrides the recency guard: a branch whose PR merged can go
however recent it is, provided it carries no unpushed work.**
The guard exists to protect work that is still in progress, and a merged PR
is the definitive statement that it is not.
Holding a worktree for six more days on the strength of a date, when its own
PR closed hours ago, is the guard firing on the one case it was never
written for --- and it is the *common* case in an active session, where the
worktrees most worth sweeping are the ones created that week.

So the age check only decides worktrees whose landed status is unknown.
Once 3c has answered, age adds nothing.

**Verify the no-unpushed-work half rather than assuming it from the merge.**
The natural check --- does `origin/<branch>` still exist --- answers a
different question in a repo that deletes head branches on merge, since
every merged branch reports `remote=GONE` there.
That is equally consistent with "merged and cleaned up" and with "merged,
then you committed something else locally", and only the second is unsafe.

**A detached worktree has no `<branch>` to run `gh pr list --head` against, so find `<N>` from the commit instead.**
A squash merge writes one commit whose default subject ends in `(#N)`.
Under GitHub's default squash-title setting that subject is the commit's own when the branch had one commit, and the PR title when it had more.
The PR title need not match any single one of the branch's own commit messages --- so try each of the worktree's own unique commits, not just `HEAD`'s, since any one of them could be the match:

```bash
h=$(git -C <path> rev-parse HEAD)
git -C <path> log --format='%s' "origin/main..$h" | sort -u | while IFS= read -r subject; do
  git log origin/main --fixed-strings --grep="$subject" --format='%H %s'
done
```

A matching `origin/main` commit's subject carries the `(#N)` GitHub appends;
that `N` is the PR to pass to `gh pr view` below.
No match at all is inconclusive rather than proof of non-landing --- fall back to the whole-tree content diff two paragraphs up, or ask the user.

Ask whether the worktree's tip reached the PR, by comparing it with the merged head:

```bash
merged=$(gh pr view <N> --json headRefOid --jq .headRefOid)   # VIEW_PR
git fetch -q origin "refs/pull/<N>/head"                      # FETCH
git merge-base --is-ancestor "<branch-or-$h>" "$merged" \
  && echo "OK (the PR holds this tip)" || echo "not shown to be in the PR -- inspect"
```

`origin/main` cannot answer this in a repository that squash-merges, and the branch's remote ref may be gone, so the fetch of `refs/pull/<N>/head` is what makes the comparison possible.
On GitLab the head is the merge request's `sha`, and the ref is `refs/merge-requests/<N>/head`.

**A tip older than the merge proves nothing.**
This step used to compare the tip's date with `mergedAt`, and called an older tip safe.
A commit made before the merge and never pushed passes that test, and removing it loses the only copy ([#7629](https://github.com/Morrison-Lab/ai-config/issues/7629)).
A tip that is not in the PR is the case worth stopping for, whichever side of the merge its date is on.

- **Do:** treat a worktree as Dead when its tip is the merged PR's head or an ancestor of it, whatever the age.
- **Do:** compare commits, since `remote=GONE` is uninformative wherever
  head branches are auto-deleted.
- **Don't:** skip a worktree for recency alone once its PR has merged with its tip.
- **Don't:** read a deleted remote branch as proof nothing local was added
  after the merge.

(2026-07-29, an ai-config sweep: four worktrees, all clean, all four remotes
gone, and PRs #625/#643/#782/#810 all merged.
Two were 1 and 2 days old, so the recency guard alone would have kept them.
The maintainer's
standing rule is that branches from merged PRs can go unless they have
unpushed work.)

### 4. Present the plan (dry run) — wait for confirmation

```
## Worktree Cleanup Plan — <timestamp>

| Worktree | Branch | Status | Action |
|----------|--------|--------|--------|
| `.claude/worktrees/loving-bhabha-1051e7` | `ums-…-clobber` | Dead (PR #56 merged, clean) | 🗑️ Remove + delete branch |
| `.claude/worktrees/pedantic-shamir-b52cab` | `claude/pedantic-…` | Active (open PR) | ⏭️ Skip |
| `.claude/worktrees/tender-feistel-5c7311` | `claude/tender-…` | Current worktree | ⏭️ Skip |
| `(stub) old-scratch` | — | Prunable (dir gone) | 🧹 Pruned in step 2 |

Proceed? (or pick specific worktrees)
```

No silent removals. Wait for confirmation; "just go" / "do it" → proceed with
all proposed removals.

A standing [`daytb`](../daytb/SKILL.md) grant lifts this confirm step for the safe cases --- removing a stale worktree is one of the local-git housekeeping actions that grant explicitly covers.
The skill's own safety preconditions are unchanged, and anything carrying commits reachable from no remote still asks.

### 5. Remove dead worktrees

**Re-check `git status --porcelain` immediately before removing --- not the step 3a reading, which can be stale.**
Step 3's classification and this step can be separated by the time it takes to classify every other worktree in the sweep, during which another session (unregistered per step 3d's caveat above) can start writing into a worktree this step is about to delete.
This is the one check that actually catches that case, because it is the last thing that runs before the mutation:

```bash
git -C <path> status --porcelain    # any output NOW → re-classify as Dirty, skip; do not remove
git worktree remove <path>          # refuses on a dirty tree — a safety net; do NOT blindly --force
git branch -d <branch>              # -d refuses unless merged; the work landed, so this should pass
```

If `git worktree remove` reports the tree is dirty, that worktree was misclassified — re-inspect, don't reach for `--force`.
Only `--force` after the user explicitly OKs discarding that worktree's changes.

Run `pwd` on its own first.
Never remove the worktree the session started in.
Before removing any other worktree the shell is inside,
`cd` out in a separate call
([`shared-git-state`](../../shared/workflow/shared-git-state.md#the-sessions-own-working-folder); `hooks/no-remove-working-folder.py` denies it).

**This rules out a blanket fallback, written as either an explicit `||` retry or a loop that forces every iteration** --- `git worktree remove <path> || git worktree remove --force <path>` discards the refusal's own signal before anyone reads it, which is the same mistake as skipping the re-check above, just moved one line down. (`hooks/warn-blanket-worktree-force-remove.py` warns on exactly this shape in a Bash command.)

**Exception — a worktree containing a submodule:** the error `fatal: working
trees containing submodules cannot be moved or removed` is a *different*
refusal, triggered by the submodule's presence alone, not by dirty state. If
`git -C <path> status --short` is empty (genuinely clean) and every submodule's
commits are pushed, `--force` here is
correct and safe — it isn't the dirty-tree case above, so don't treat it as a
misclassification signal.

If `git branch -d` refuses (squash/rebase merge can hide the merge), confirm the
PR merged (`gh pr list --head <branch> --state merged`) before `git branch -D`.

**A branch that was ever pushed as a PR head is recoverable after deletion**,
so a `-D` here is far less consequential than it looks: GitHub retains
`refs/pull/N/head` permanently, and it still resolves once the branch is gone
(`git fetch origin refs/pull/<N>/head`).
See `memories/git-branches.md`, "GitHub keeps `refs/pull/N/head` forever".
The exception is the one that matters --- a branch **never pushed** has no such
ref, which is why an unpushed worktree branch still needs confirmation.

**A squash merge does not reliably force that refusal, so expect both outcomes
in one sweep.**
`git-branch(1)` checks the branch against its **upstream** --- "fully merged in
its upstream branch, or in HEAD if no upstream was set".
So a branch still tracking a live `origin/<name>` passes `-d` regardless of what
`main` contains, printing `warning: deleting branch 'X' that has been merged to
'refs/remotes/origin/X', but not yet merged to HEAD.`
Only once the remote ref is gone (auto-delete on merge, or
`gh pr merge --delete-branch`) does the check fall back to HEAD and refuse.
A sweep of 29 branches split 18 `-d` / 11 `-D` on that basis alone.
So don't read a needed `-D` as a red flag, and don't read a successful `-d` as
proof the work reached `main` --- step 3's classification is what establishes
that, not the deletion flag.

### 6. Final prune + report

```bash
git worktree prune -v               # clears any record left by the removals
```

```
## Worktree Cleanup Complete — <timestamp>

### Removed (dead)
- `.claude/worktrees/loving-bhabha-1051e7` (branch `ums-…-clobber` deleted; PR #56 merged)

### Pruned stubs (dir already gone)
- `old-scratch`

### Skipped (active / current / fresh)
- `.claude/worktrees/pedantic-shamir-b52cab` — open PR
- `.claude/worktrees/tender-feistel-5c7311` — current worktree

### Flagged — dirty / unpushed (left alone)
- `.claude/worktrees/wip-experiment` — 2 uncommitted files; your call
```

## Safety rules

- **Never remove the main working tree** (`git worktree remove` refuses anyway).
- **Never remove the folder this session stands in**, or one that holds it: every later tool call is then refused,
  until [a lone `pwd`](../../shared/workflow/shared-git-state.md#the-sessions-own-working-folder) moves the shell.
  Run `cd` to another folder in a call of its own first (`hooks/no-remove-working-folder.py`).
  Leave the folder the session started in where it is, even after a `cd`.
- **Never remove the current worktree** — the one you're running in
  (`git rev-parse --show-toplevel`).
- **Never `--force` a dirty worktree without explicit confirmation** —
  uncommitted or unpushed work exists nowhere else.
- **Never remove a worktree with a live `session-lock` session** — another
  agent is working there.
- **Always present the plan first** — no silent removals.
- **Don't remove worktrees newer than 7 days** — likely in-progress work.
  Unless the branch's PR has merged with this tip in it, in which
  case age is irrelevant (step 3e).
- **Before `git worktree prune`, read `git worktree list` for a detached record whose directory is gone.**
  The record can be the only thing that still names its commit, so put a branch on that commit first, or confirm that `origin/main` has it.
- `git worktree prune` is otherwise safe (records only, never directories) --- but still
  report what it pruned.

## Relationship to other skills

- **`session-lock`** — *creates* the worktrees this
  skill cleans up; consult its registry (step 3d) so you never remove one a
  live session holds. Its own teardown is `git worktree remove` at session end;
  this skill is the bulk sweep for the ones that slipped through.
- **`clean-branches` / `cb` / `prune`** — the **branch** counterpart. Run it
  after this skill (or let step 5 delete branches inline) so a removed
  worktree's branch doesn't linger. Same dry-run-then-confirm discipline.
- **`clean-git`** --- the combined sweep.
  It runs this skill and then `clean-branches`,
  behind one dry-run plan and one confirmation,
  and owns the ordering constraint that makes worktrees-first mandatory.
- **`post-merge`** — after a PR merges, removing its worktree is part of the
  tidy-up (step 2 there); that skill can hand off here for a repo-wide sweep.
- **`wrap-up`** — the session-level bookend surfaces leftover worktrees and
  offers to run this skill to sweep the dead ones.

## Anti-patterns

- ❌ `git worktree remove --force` on a dirty tree to "just clean it up" —
  silently destroys uncommitted work.
- ❌ Removing a worktree whose branch has unique unpushed commits (work lives
  only there).
- ❌ Removing a worktree another `session-lock` session is actively using.
- ❌ Removing worktrees without a dry-run plan and confirmation.
- ❌ Deleting the branch but leaving the worktree (or vice versa) — sweep both.

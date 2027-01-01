---
name: push
description: "Pre-push check for active sessions."
user-invocable: true
allowed-tools:
  - Bash
  - AskUserQuestion
---

# push

A guard you run **right before `git push`**. Other sessions, reviewers, and the
`@claude` CI bot can all be working the same branch. Pushing blind risks
clobbering their work or shoving commits onto a branch someone explicitly held.
This skill runs a short pre-push check, and if anything looks off it **stops and
asks you** rather than pushing.

## When this fires

- The user says "push", "push this", "push my changes", or `/push`.
- Any time you're about to push commits to a **shared** branch (one with an open
  PR, or one another session may be driving).

It does **not** need to fire for a brand-new branch that has never been pushed
and has no PR — there's nothing to collide with. Still run the protected-branch
check in that case.

## Pre-push checks

When the repository ships `.githooks/pre-push`, check first that git runs it
([how](../../shared/workflow/read-canonical-doc-before-starting.md#switch-on-the-repositorys-own-pre-push-hook)).

Run these in order. Stop at the first one that fires and ask the user (see
[Asking for guidance](#asking-for-guidance)).

### 0. A separate subagent reviewed this diff and cleared it

This step is required when the push starts an automated review.
For any other push, such as one to a branch with no pull request yet, skip this step here and push early and often.
Run it later, before opening a ready pull request or marking a draft ready.
See [when the review has to come before the push](../../shared/workflow/adversarial-self-review.md#when-the-review-has-to-come-before-the-push).

Before pushing, dispatch the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) subagent against `git diff origin/<default-branch>...HEAD` and wait for its verdict.
Dispatch it in the **foreground** --- a background dispatch returns an agent id rather than a report, and you are waiting on the answer anyway.
Brief it with the base ref, the paths, and the standards that apply.
Never brief it with your rationale for the change, per [`adversarial-self-review`](../../shared/workflow/adversarial-self-review.md).

Address, rebut, or defer every finding it returns, then re-dispatch it, so the clean verdict describes the tree you are about to push rather than an earlier one.

No hook enforces this step: `hooks/no-push-without-self-review.py` gated it until [#4177](https://github.com/Morrison-Lab/ai-config/issues/4177) unregistered it on 2026-10-01, and its `parse_report()` still reads a verdict.
On Cursor Cloud, when `Task` lists `adversarial-reviewer`,
call `parse_report()` from the worktree's
[`hooks/no-push-without-self-review.py`](../../hooks/no-push-without-self-review.py)
on the report recovered from the child's transcript
when the worktree hook script exists
(see [`memories/cursor.md`](../../memories/cursor.md)).
Do not import `~/.claude/hooks/`:
it is a different revision from the branch under review.
When the three-dot diff includes
`hooks/no-push-without-self-review.py`,
also parse with `origin/<default-branch>`'s copy, or obtain a CLI review.
If the worktree script is missing, obtain a CLI review
(see [`adversarial-self-review`](../../shared/workflow/adversarial-self-review.md)).
If the verdict is not `clean`, or there is no fingerprint,
or the fingerprint does not prefix-match HEAD, do not push.
If there is no fingerprint
(including a stale-registered persona),
obtain a CLI review, write that reviewer's report to a file
under `/tmp`, and call `parse_report()` on that file.
Count a verdict only when it is a verdict *line* rather than a sentence quoting one, and only when the report names the commit it read (`Reviewed-Commit: <sha>`, after the verdict) and that commit is what the push would actually ship --- `push origin some-other-branch` is not covered by a verdict for `HEAD`.
So an inline pass under a reviewer framing, a verdict quoted out of a file, and a verdict for an earlier commit do not count.
Review after committing, therefore, not before.

When no verdict can exist, push anyway and say in your reply which case applies:

- the initial empty PR branch under [`pr-on-claim`](../../shared/workflow/pr-on-claim.md), which carries nothing to review;
- an emergency.

The empty branch is one where `git rev-list --count origin/<default-branch>..HEAD` is 1 and `git diff --quiet HEAD^ HEAD` exits 0.
Exit 1 means a diff, and exit 128 means the command failed.
An empty `git diff origin/<default-branch>...HEAD` does not show it, since several commits can cancel out to the same tree.

`ALLOW_UNREVIEWED_PUSH=1` was that hook's override, so the prefix does nothing now.

**Then run the CI validators locally, and read the denominator line.**

```bash
python3 scripts/run-local-validation.py --changed --base origin/<default-branch>
```

It derives its step list from `.github/workflows/validate.yml` (so it cannot
drift from CI), runs each step in order after every edit, and reports
`N passed, M failed, K skipped, J not runnable locally, of T step(s)`.
It also fails when your branch or commit moved during the run (ai-config#6363), so do not commit in the checkout until the run ends.
Do not commit, or make a branch or tag, in a sister worktree either (`git worktree add` makes a branch by default): the worktrees share their branches, so the hook-test step fails although every test passes (2026-12-31).
A step listed as **not runnable locally** (a `uses:`-only job whose check is
not vendored here, or a step reading a `${{ github.* }}` expression) is a check
CI will run that this pass did not; say so when you report the push as
pre-validated.
A `uses:` job that has a local equivalent (listed in the script's own
table of them) runs here too; `new-line-breaks`, for one, runs the vendored
`scripts/vendor/gha-check-new-line-breaks.py`.
Running only the `validate` job's `run:` steps by hand skips those
([`derive-dont-enumerate`](../../shared/workflow/derive-dont-enumerate.md#which-local-checks-predict-ci-is-itself-a-derivable-set-not-a-remembered-one),
the ninth occurrence); `--only new-line-breaks` runs that one check alone.
`--changed` narrows the test suites, the slowest part of `validate`, to those that name or load a file the branch touched,
and runs every suite when the branch touches a shared input such as `scripts/lib/`.
It also skips a path-filtered job, such as `new-line-breaks`, when the branch touches none of its files.
`--only REGEX` runs a slice while iterating.
A hand-picked slice is not a pre-push run, so run the full `--changed` set before the push.
Never pass `--skip` for the test suites to save time:
a changed hook or script can break a test file the branch does not touch (ai-config#6413).
`hooks/warn-partial-validation-before-push.py` notes a push whose commit no clean run of `run-local-validation.py` covers (ai-config#3533).
It reads the stamp that script leaves in the worktree's Git directory, so a slice, a failed run, a run in another worktree and a run from before the last commit do not count (ai-config#3698, ai-config#5428).
`hooks/no-unvalidated-hook-push.py` denies a push of content on which a step failed and has not passed since (ai-config#7783).
When the cause was outside the commit, such as a missing package, a passing `--only REGEX` run of that step clears it.
Two such causes are common in a fresh container:

- the link checks need `markdown-it-py`, so install the version that `validate.yml` pins before the first run;
- the step for the `skill-impact:` line reads the pull request's description, so pass it as `PR_BODY="$(cat <body file>)"`.

In a clone made from another local clone, run `git -C <clone> remote set-head origin main` before the first push, since several push hooks read `origin/HEAD` to find the default branch.

Any non-zero row is a red CI job waiting to happen: fix it before pushing,
per [`fully-clean`](../../shared/workflow/fully-clean.md).
(ai-config#1940, #1262.)
`hooks/no-push-with-personal-identifiers.py` runs `scripts/check-personal-identifiers.py` on the push itself and denies it while a shared file names a lab machine, home path or maintainer account (ai-config#5187).

- **Do:** read the run's closing summary count, and account for every failed step by name before pushing (each step's rc is in the run's table).
- **Do:** make the run the last command of its call, so that the call's exit code is the run's.
- **Don't:** end the call in `; echo exit=$?` and take a background task's "exit code 0" as a pass.
  That 0 is `echo`'s, and [#7776](https://github.com/Morrison-Lab/ai-config/pull/7776) was pushed with a failed step that way (2026-12-30).
- **Don't:** grep the output for one marker such as `FAIL:` and treat its absence as a pass.
  Failures print in several shapes (`FAIL:`, `error:`, a nonzero rc), and a 6,000-line run hid a second failed step this way ([#4227](https://github.com/Morrison-Lab/ai-config/issues/4227)).

### 1. Protected branch

```bash
git rev-parse --abbrev-ref HEAD
```

If the current branch is `main` (or `master` / the repo's default branch),
**do not push.** Pushing to the default branch is almost never intended — surface
it and ask whether to branch first.

### 2. Remote HEAD advanced past your last commit

Another session or the author may have pushed since your last fetch.

**Take this reading immediately before the push**, not at the start of the round and not when you last synced.
A fetch from earlier in the session is a measurement of a moment that has passed, and it stopped being evidence the instant somebody else pushed --- see [`check-before-pushing`](../../shared/workflow/check-before-pushing.md).

```bash
BRANCH=$(git rev-parse --abbrev-ref HEAD)
git ls-remote --heads origin "$BRANCH"   # read-only; updates no ref
```

If the tip it reports is not an ancestor of the ref you are **pushing** (`git merge-base --is-ancestor <tip> <source>`), **back off** --- another session (or the author) is driving this branch right now.
`<source>` is `HEAD` only when the refspec says so: `git push origin feature-x` from `main` pushes local `feature-x`, and comparing against `HEAD` there reads a divergence as a fast-forward.
Do not push (a plain push will be rejected anyway, and you must not force-push over their work).
Ask the user.

Fetch to see *what* they pushed, once you already know something is there:

```bash
git fetch origin "$BRANCH" 2>/dev/null   # FETCH
git log --oneline HEAD.."origin/$BRANCH" 2>/dev/null
```

An object you cannot resolve locally is the **stronger** signal, not the milder one: the remote moved after your last fetch and you cannot see what is there.

### 3. Claim comment by someone else

Look at the open PR for this branch for a claim comment posted by **another**
session or person. (Your own most-recent "I'm working on this" comment is fine —
that's your claim.)

```bash
PR=$(gh pr view --json number,headRefName -q .number 2>/dev/null)   # VIEW_PR
gh pr view "$PR" --json comments \
  -q '.comments[] | select(.body | test("hold off|paws off|back off|unclaim|released|PR is free|now mergeable"; "i")) | "\(.author.login): \(.body)"'   # READ_PR_COMMENTS
```

The alternation is deliberate, and it covers RELEASES as well as claims.
Claims posted before 2026-08-24 say "paws off", and a claim stays live on activity rather than on age, so an old-wording claim can be live right now.
The release terms matter because the old wording made them free: `paws off released` contains `paws off`, so one grep surfaced both sides of the exchange.
`claim released` contains neither claim term, so a claim-only query returns the claim and not its release --- and this check asks whether the claim "hasn't been unclaimed", which a claim-only output cannot answer.
A released PR would read as live-claimed, and this skill would refuse a legitimate push.
Derive the release terms rather than copying this list, which is a snapshot of what the corpus posts today: `grep -rn "unclaim\|released\|PR is free\|now mergeable" skills/ commands/`.
A matcher narrowed to the new phrase returns nothing on such a thread, which reads exactly like an unclaimed one --- see [`claim-pr`](../../shared/workflow/claim-pr.md).

The query returns the whole claim/release exchange, newest last, so read its **last** member: if that is a *claim* rather than a release, and it is from someone **other than you**, and it is still live --- the PR shows a push or comment within the last 2 hours, per [`claim-pr`](../../shared/workflow/claim-pr.md)'s expiration rule --- **do not push.**
Ask the user.
An expired claim (over 2 idle hours) no longer blocks on its own, but take it over with a fresh claim comment and run this skill's other checks (branch-head advance, `@claude` run in flight) before pushing.

### 4. Hold / block labels

```bash
gh pr view "$PR" --json labels -q '.labels[].name'   # VIEW_PR
```

If any label signals a hold — case-insensitive matches on `do-not-merge`,
`do not merge`, `don't merge`, `WIP`, `hold`, `blocked`, `on hold`, `dont-merge` --- **do not
push.** Ask the user.
Each of these labels also stops the merge, and only the person who asked for the hold clears it ([`fully-clean`](../../shared/workflow/fully-clean.md#a-hold-label-blocks)).

### 5. `@claude` agent run in flight

Don't push while the bot is mid-session on the branch — your push can collide
with its commits or trigger a redundant re-run.

```bash
gh run list --branch "$BRANCH" --json status,name \
  -q '.[] | select(.status=="in_progress" or .status=="queued") | .name'   # LIST_WORKFLOW_RUNS
```

If a `@claude` / review workflow is `in_progress` or `queued`, wait for it to
finish, then re-check. If it's stuck, ask the user.

### 6. The push's own form

Never `git push --force` / `-f`.
It overwrites the remote tip unconditionally, including commits another agent pushed since you last looked.

```bash
git push --force-with-lease --force-if-includes   # PUSH
```

`--force-if-includes` (added in Git 2.30.0) is the half usually left off, and without it the lease is defeatable: `--force-with-lease` compares against your *remote-tracking ref*, so any background fetch --- a poller, another tool in the same checkout, a `--recurse-submodules` fetch --- silently refreshes that ref and the lease then passes over the very commits it existed to protect.
`--force-if-includes` closes that by checking the remote-tracking tip against the local branch's reflog.
It is an *ancillary* option, so it only does anything alongside a bare `--force-with-lease`.

A `stale info` refusal is **not** a reason to force, and reaching for one there is the reflex `memories/git-branches.md` exists to stop: the lease is unsatisfiable rather than violated, so `--force` is unnecessary.
Whether there is anything to *race* is a separate question the refusal does not answer --- a deleted branch leaves nothing to race, a peer's push leaves everything.
`git ls-remote --heads origin <branch>` settles existence --- empty output means the next push *creates* the branch.
Query `gh pr list --state all --head <branch>` first:
MERGED means auto-delete, not a first publish, so do not recreate
(see [`use-existing-pr-branch`](../../shared/workflow/use-existing-pr-branch.md)
and [`check-before-pushing`](../../shared/workflow/check-before-pushing.md)).
Otherwise a plain push is the fix (or `git fetch --prune` and a retry).
`ALLOW_FORCE_PUSH=1` is an escape valve for a case the guard did not foresee.
Say what the lease refused and why forcing is right when you use it.

`hooks/no-clobbering-push.py` enforces this half mechanically --- it refuses a bare force push and warns on a divergence --- so it fires whether or not this skill was invoked.

## Asking for guidance

When a check fires, **do not push.** Use `AskUserQuestion` to surface exactly
what fired and let the user decide. Give concrete options, e.g.:

- **Wait / re-check** — back off and re-run the checks shortly (HEAD-advanced or
  `@claude`-in-flight cases).
- **Push anyway** — the user knows the signal is stale (e.g. their own old hold
  label, a resolved claim).
- **Branch first** — for the protected-branch case, create a feature branch and
  push that instead.
- **Skip the push** — leave the commits local for now.

Include the specifics in the question (which label, whose claim, how many
commits ahead) so the user can answer without digging.

## Pushing (checks clean)

Once every check passes, push with the standard upstream + retry backoff:

```bash
git push -u origin HEAD   # PUSH
```

`HEAD` rather than `"$BRANCH"`, deliberately: a hook sees a shell variable unexpanded, so only `HEAD` tells it which commits the push would ship.
`-u origin HEAD` sets the upstream to the current branch just the same.

If the push fails on a **network** error, retry up to 4 times with exponential
backoff (2s, 4s, 8s, 16s). Do **not** retry — and do **not** force-push — if it
fails because the remote rejected a non-fast-forward (that's check #2 surfacing
late: fetch, reconcile, re-run the checks).

After a successful push, if the branch has no PR yet, run step 0 on
this head if it was skipped, then open one (ready for review, not a draft).
Immediately maintain an active monitoring loop or scheduled wake mechanism.
Actively query current-head CI/pipeline status (`gh pr checks` / `glab ci list` or `glab mr view`) and review verdicts (`gh pr view` / `glab mr view`) until that round reaches a terminal state, re-arming the poll while work remains.

## Relationship to other skills

- **`claim-pr`** — posts/removes the claim comment this skill reads in check #3.
  `push` is the read side; `claim-pr` is the write side.
- **`session-lock`** — the local-checkout counterpart: it keeps parallel sessions on one machine from sharing a working tree.
  `push` guards the *remote* branch; `session-lock` guards the *local* tree.
- **`sync-pr-branch` / `merge-main`** — when check #2 fires because `main` (not the branch) moved ahead, sync the branch first, then push.
  `sync-pr-branch` ends in a push and should itself honor these checks.
- **`ardi`** — its push step should run these checks; the "detect an active
  parallel session before pushing" note in `claim-pr` is the same guard.
- **[`check-before-pushing`](../../shared/workflow/check-before-pushing.md)** --- the standing rule these checks implement, and the home of the immediacy argument and the `--force-if-includes` mechanism.
  `hooks/no-clobbering-push.py` is its instrument, and it runs on the `git push` itself rather than waiting to be invoked --- so it covers the bare push in the middle of an ARDI round that never reaches this skill.

## Proactive hook compliance

- **`no-clobbering-push.py`**: Denies bare `git push -f`/`--force` and warns if remote tip has diverged.
  Always run `git ls-remote --heads origin <branch>` immediately before pushing,
  and use `--force-with-lease --force-if-includes`.
- **`no-unshipped-commit.py`**: Stop guard that blocks turn completion when unpushed commits remain on the branch.
- **`no-push-with-uncommitted-branch-files.py`**: denies a push that leaves out uncommitted edits belonging to the branch.

## Anti-patterns

- ❌ Force-pushing over commits another session added (check #2)
- ❌ Bare `git push --force` instead of `--force-with-lease --force-if-includes` (check #6)
- ❌ Reusing an earlier fetch as the check --- the reading has to be taken immediately before the push (check #2)
- ❌ Pushing past a fresh claim comment from someone else (check #3)
- ❌ Pushing onto a `do-not-merge` / `hold` PR without asking (check #4)
- ❌ Pushing while a `@claude` run is mid-session on the branch (check #5)
- ❌ Pushing directly to `main` / the default branch (check #1)
- ❌ Pushing and abandoning active monitoring without polling CI and review to completion
- ❌ Reporting "pushed" when a check stopped you — say what fired and that you're
  waiting on the user

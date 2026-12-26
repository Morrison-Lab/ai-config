Take a fresh reading of the remote branch **immediately** before every `git push`, and reconcile what it shows rather than overwriting it.
Not at the start of the round, not when you last synced, not when you opened the PR --- immediately before, every time.

## Ownership is what suppresses the check

The branch you cut, whose PR you opened, and whose review round you are driving is the branch you are *least* likely to check before pushing to.
That is the whole difficulty, and it is not carelessness: you know what is on the branch because you put it there, so a check reads as ceremony rather than as a question with an unknown answer.

The belief is routinely wrong, and [`claim-pr`](claim-pr.md) already records all three ways.
The `@claude` agent pushes to your branch on PR activity, typically to merge `main` in.
A second CLI session under the same account can claim the same PR and drive it.
And a human can push to it at any time.
None of those announce themselves in your conversation. (Reconfirmed on `ai-config#2668`, 2026-08-30: a posted claim comment did not stop the first case from recurring --- see [`claim-pr`](claim-pr.md)'s "Third occurrence" note.)

Note which direction the parallelism runs, because it inverts the usual intuition: the more agents are working a repo, the likelier a collision and the less any single session can observe one coming.
So the check matters most exactly when the evidence for needing it is least visible, which is why judgment does not reach it and an instrument has to.

That is the same shape [`pr-on-claim`](pr-on-claim.md)'s open-PR check has, and it fails the same way: the skipped step is a *query about other people* rather than anything in your own sequence, so nothing about the moment feels like an omission.

## A fetch is a measurement, and it expires

[`claim-pr`](claim-pr.md) carries three procedures for a push that came back rejected --- the identical-merge case, the same-parents-different-tree case, and the "already done" comment from a parallel session.
Every one of them runs **after** the collision.

The immediacy rule is what makes them rarely needed.
A `git fetch` from earlier in the session is a reading of the remote *at that moment*, and it stopped being evidence the instant somebody else pushed.
This is the same expiry [`timestamp-local-recaps`](timestamp-local-recaps.md) states for the clock, and it goes wrong the same way: having genuinely checked earlier is what licenses not checking now, because the memory of having consulted the remote obscures that the reading has lapsed.

**A staleness reading licenses the action that immediately follows it, not a plan formed on its strength.**
The rule above is usually read as being about *when* you check --- immediately before the push rather than earlier.
It is really about what a measurement is *for*: a reading is evidence about the instant it was taken, and a decision made from it inherits that instant's timestamp, not the timestamp of whenever the decision gets carried out.
"No session has touched these branches in seven hours" can be true, checked, and still be false by the time the push it justified actually runs, because deciding and acting are two different moments and only one of them was measured.
The gap does not have to be long --- minutes are enough for a peer session to wake, push, and resolve the very thread the plan was about to push a fix for.

- **Do:** treat a staleness or liveness reading as authorizing the next action taken on its strength, not a plan to act later.
- **Do:** re-derive the reading immediately before executing a decision that was formed on an earlier one, exactly as before a bare push.
- **Don't:** read "I checked this before deciding" as having checked it before acting, when the two are separated by any real gap.

`git ls-remote` is the reading to take, not `git fetch`:

```bash
BRANCH=$(git rev-parse --abbrev-ref HEAD)
git ls-remote --heads origin "$BRANCH"
```

It is read-only --- it updates no remote-tracking ref and writes nothing into the object store --- so it cannot itself change the state it reports on, and it cannot silently satisfy a lease (see below).

Classify what it returns:

| Reading | Meaning |
| --- | --- |
| no ref | nothing to collide with |
| tip equals local `HEAD` | already pushed |
| tip is an ancestor of the pushed ref | fast-forward; safe |
| tip is **not** an ancestor of the pushed ref | somebody else is driving this branch |

Read the author of each commit about to be pushed as well.
Another agent on the same machine may have changed the shared git identity since your last push ([ai-config#3162](https://github.com/Morrison-Lab/ai-config/issues/3162)):

```bash
git log --format='%h %an <%ae>' origin/<default-branch>..HEAD
```

**The local side of that comparison is the ref you are *pushing*, which is `HEAD` only when the refspec says so.**
`git push origin feature-x` run while `main` is checked out pushes local `feature-x`, so comparing against `HEAD` compares against the wrong branch.
It fails in the dangerous direction: a remote commit that happens to be an ancestor of `main` reads as a fast-forward while local `feature-x` genuinely diverges, so the check goes quiet in exactly the case it exists for.
Resolve the source from the refspec (`src` in `src:dst`, the bare name otherwise, `HEAD` when there is no refspec) and compare against that.

Only the last one needs anything, and it needs a reconcile rather than an overwrite.
Whether you already hold the remote tip's object is the sharpest part of the reading, and it points the opposite way to intuition: an object you *cannot* resolve locally is the worse signal, not the milder one, because the remote moved after your last fetch and you cannot see what is there.

## `--force-with-lease` is not the safe form on its own

This corpus reaches for `--force-with-lease` as *the* safe force-push at nine sites, derived rather than recalled:

```bash
git grep -l "force-with-lease" origin/main -- '*.md'
```

On 2026-08-22 that returned [`memories/git-worktrees.md`](../../memories/git-worktrees.md), [`memories/git.md`](../../memories/git.md), [`memories/preferences.md`](../../memories/preferences.md), [`keep-checkouts-fresh`](keep-checkouts-fresh.md), [`use-existing-pr-branch`](use-existing-pr-branch.md), and the `clean-branches`, `mma`, `rescue-closed`, and `stack-prs` skills.
It is much safer than bare `--force` and it is not sufficient, because the lease is defeatable and none of those nine says so.

The mechanism: the lease compares the remote tip against **your remote-tracking ref**, not against anything you have actually looked at.
So any background `git fetch` refreshes that ref and the lease then passes over the very commits it existed to protect --- a scheduled poller, another tool working the same checkout, a `--recurse-submodules` fetch, an IDE's auto-fetch.
The push succeeds, reports nothing unusual, and the commits are gone from the remote.

`--force-if-includes` is the missing half, added in Git 2.30.0, whose release notes describe it as ensuring "that what is being force-pushed was created after examining the commit at the tip of the remote ref that is about to be force-replaced".
Mechanically it checks the remote-tracking tip against the local branch's **reflog** rather than against its ancestry, so a fetch you never saw no longer satisfies the lease.
`git push --help` names the hazard directly: the refs it guards against are ones "that may have been implicitly updated in the background".
It is an *ancillary* option, so passing it without a bare `--force-with-lease` does nothing for you.
The two always travel together.
Use both, always:

```bash
git push --force-with-lease --force-if-includes
```

**The `stale info` failure is not a reason to force, and reaching for one there is the specific reflex [`memories/git-branches.md`](../../memories/git-branches.md) exists to stop.**
After a squash-merge with auto-delete removes the branch your ref still names, `--force-with-lease` fails with `stale info`, which reads alarmingly like a race with another session.
It is not one, and that file says so in as many words: the lease is unsatisfiable rather than violated, "`--force` is unnecessary, and there is nothing to race".
One read settles it --- `git ls-remote --heads origin <branch>` --- and empty output means the next push *creates* the branch.
That create is safe only when no MERGED PR already owned this head.
A squash-merge with auto-delete also leaves `ls-remote` empty.
A `--dry-run` of `git push -u origin <branch>` then prints `* [new branch]`
and often `Would set upstream of ...`, which is the recreate tell
[`use-existing-pr-branch`](use-existing-pr-branch.md) names for a live push.
Query `gh pr list --state all --head <branch>` before pushing
(see [`check-open-prs-before-duplicating`](check-open-prs-before-duplicating.md)).
If a listed PR is MERGED, do not recreate the deleted head;
open a follow-up off `origin/<default-branch>`
and cherry-pick orphaned commits onto that fresh branch
(see [`use-existing-pr-branch`](use-existing-pr-branch.md)).
A CLOSED-unmerged PR does not auto-delete its head;
that case fires none of the recreate tells.
An OPEN PR whose head is missing still wants a plain push.
If there was no such PR, a **plain push** is the fix, or `git fetch --prune`
and a retry when you want the remote-tracking ref corrected too.
That is consistent with the point above: where the remote ref does not exist
and no merged PR owned it, there is nothing for any force to overwrite.

2nd occurrence of the recreate-from-empty-ls-remote failure, 2026-08-26 PDT,
Cursor Cloud, [ai-config#2272](https://github.com/Morrison-Lab/ai-config/pull/2272):
the Address dry-run printed `* [new branch]` and `Would set upstream of ...`
after the squash-merge auto-deleted the head.
`gh pr view` showed MERGED.
A live push would have recreated the deleted branch.
Prior record: [`use-existing-pr-branch`](use-existing-pr-branch.md)'s
live-push tell.
Morrison-Lab/ai-config#857 -> #872 is the *correct* same-name follow-up
from new `main`, not a prior occurrence of this failure.

A correctly-handled case, not a third occurrence of the failure.
2026-09-09 PDT, [ai-config#3432](https://github.com/Morrison-Lab/ai-config/issues/3432) -> [#3436](https://github.com/Morrison-Lab/ai-config/pull/3436).
A fix agent was dispatched to address a Copilot finding on [PR #3363](https://github.com/Morrison-Lab/ai-config/pull/3363),
found that PR already merged with its branch auto-deleted,
did not recreate the branch,
and instead filed the issue and opened the follow-up PR as a fresh branch off `origin/<default-branch>` (`origin/main` there).

- **Do:** re-home a pending fix as a new PR off `origin/<default-branch>` (`origin/main` in ai-config) once `gh pr list --state all --head <branch>` reads MERGED.
- **Don't:** recreate the deleted branch or push the fix onto it.

So `ALLOW_FORCE_PUSH=1` is a deliberate escape valve for a case this rule did not foresee, not a shortcut for a known one.
If you reach for it, say in the same breath what the lease refused and why forcing is right --- and if the answer is `stale info`, it is not.

## The instrument

`hooks/no-clobbering-push.py` is this rule's mechanism, per [`algorithmatize-checks`](algorithmatize-checks.md) --- because a rule that has to be *recognized as applicable* at the moment of typing is exactly the gap [`skills/push`](../../skills/push/SKILL.md) cannot close on its own.
That skill states the pre-push checks well and only runs when it is invoked, so a bare `git push` in the middle of an ARDI round never passes through it.

The hook binds `PreToolUse` on `Bash` and splits the two questions by which of them is decidable:

- It **refuses** a bare `--force` / `-f`, because that is decidable from the command text alone and the remedy costs one word.
  `--force-with-lease --force-if-includes` is never the worse command --- where the remote ref does not exist the lease succeeds trivially --- so the refusal is always satisfiable, and being wrong about it costs a retype rather than a lost commit.
- It **warns** on everything else, from the live `ls-remote` reading above, and stays silent on a fast-forward.
  Whether a divergence matters is a judgment it cannot make: a rebase you did on purpose and a parallel session's commits look identical from here.
  Per [`README`](../../README.md)'s "A hook that misfires is worse than a missing one", that path only ever adds context.

## When the check fires, reconcile

Fetch and read before deciding anything:

```bash
git fetch origin "$BRANCH"
git log --oneline "HEAD..origin/$BRANCH"
```

Then follow [`claim-pr`](claim-pr.md)'s tree-and-parents comparison, which distinguishes the two cases a rejected push can mean: an identical merge another session already pushed, where the answer is `git reset --hard origin/<branch>`, and a **differently resolved** one, where a reset silently discards whatever your version got right and the answer is to merge the two commits.
Never force-push over the difference to find out which it was.

## The diff is the review surface, so read it

The remote check above covers collisions.
A second staleness lives entirely on your side: edits composed against a
working tree that has since moved.
Read a file, then pull or switch branches, then apply an edit whose anchor
text came from the earlier read, and the edit can still report success
while writing against text HEAD no longer carries --- matchers forgive
near-misses, so a stale anchor does not always fail loudly.
What lands in the push is churn you did not intend, and prose composed
from the stale read asserts things about the tree that the pushed diff
contradicts.

Two cheap looks close it.
Re-read any file you are about to edit whenever a checkout, pull, or reset
has happened since your last read of it.
And before anything leaves the machine, read the actual patch and confirm
every hunk is one you intended:

```bash
git diff origin/<default-branch>...HEAD
```

A `--stat` summary is not that look: it names files and counts lines, so
it surfaces a stray *file* but not a wrong edit inside an expected one ---
and the wrong-edit-inside-an-expected-file case is exactly the staleness
this section is about.

The patch is also the only surface a reviewer sees, so a changelog claim
about what this PR fixes has to be derivable from it.
A fix the patch cannot show was landed by somebody else's PR, and claiming
it here misattributes the work.

(Measured 2026-08-24 in Morrison-Lab/gha#599: an edit made from a read
taken before `git pull` applied without a loud failure, carried an
unscoped rewrite of another workflow file into the push, and produced a
changelog fragment crediting this PR with a fix that had merged the day
before --- the reviewer caught the misattribution in round 2 and round 3
confirmed it fixed.)

## Keep the commit in its own Bash call

Never chain a `git commit` into a `git push` in one shell invocation:

```
git add src/thing.py && git commit -F /path/to/session-scratchpad/msg.txt && git push -u origin my-branch
```

The message file sits in the session scratchpad in that example for a separate reason,
not as a stylistic choice:
`git add -A` stages an unignored message file written inside the worktree before `git commit` reads it,
so the file ships.
[`memories/shell.md`](../../memories/shell.md)'s heredoc section carries that case.

A `PreToolUse` guard denies the **whole invocation**, before any part of it runs.
[`memories/claude-code-hooks.md`](../../memories/claude-code-hooks.md)'s "A hook's deny rejects the WHOLE call" section states that mechanism in general and measured it on 2026-08-17 (ai-config#1609, a `git checkout -b` lost to an unrelated deny).
This section is its commit-and-push instance, which is worth naming separately because the two commands read as one logical step and the corpus's own examples put them next to each other.
So when a guard refuses the push -- [`no-clobbering-push.py`](../../hooks/no-clobbering-push.py) is registered `PreToolUse` on `Bash` -- the `git add` and the `git commit` never run either.

The refusal is what makes this silent rather than merely annoying.
It speaks only about the push, so it reads as "the push was blocked", while the change is still an uncommitted working-tree edit, one `git checkout -- .` from destruction.
Nothing in the message says the commit did not happen, and the retry then either has nothing to commit or commits a second time onto a tree the author believes is already committed.
The reliable tell is checking whether `HEAD` actually moved -- which #1609's section already prescribes as a standing `Do:`, and which is nonetheless easy to skip after a refusal that appears to be about something else.

Two calls cost one extra round trip and make the commit durable before anything can refuse the push.

- **Do:** commit in one Bash call, then push in the next.
- **Do:** check `git rev-parse HEAD` against what you expected whenever a push is refused, rather than assuming only the push was lost.
- **Do:** after a refused call that held an edit, run `git diff` in its own call and look for each change before you commit or describe it.
  `hooks/no-commit-after-refused-edit.py` denies the commit, the push and the PR until you do ([ai-config#5831](https://github.com/Morrison-Lab/ai-config/issues/5831)).
- **Don't:** read a push refusal as a statement about the push alone when the same call carried a commit.
- **Don't:** list a change in a PR body because you wrote the command that makes it.
  List what the diff holds.
- **Don't:** expect a hook to stop the chained form -- [`no-commit-chained-to-push.py`](../../hooks/no-commit-chained-to-push.py) refused it until [#4177](https://github.com/Morrison-Lab/ai-config/issues/4177) unregistered it on 2026-10-01, and [`flag-chained-push.py`](../../hooks/flag-chained-push.py) only warns.

These hooks look at `git push` only.
The same loss is available with any other publish step a `PreToolUse` guard can refuse, so the rule is about the commit's call boundary rather than about the push specifically.

(Reported 2026-09-02, tracked as [ai-config#2992](https://github.com/Morrison-Lab/ai-config/issues/2992).
The lost commit was caught only because an adversarial reviewer independently checked whether `HEAD` had moved.
That issue's author states they verified the mechanism from the hook registration rather than reproducing the loss, so the mechanism is derived and the incident is a report.)

## Once pushed, add a new commit rather than amending

Amending an already-pushed commit (`git commit --amend`) rewrites the commit object and mints a new SHA.
The original commit is orphaned once force-pushed over, even when using safe `--force-with-lease --force-if-includes`.
The audit trail breaks silently: automated reviewer bots, adversarial reviewer agents, and human reviewers cite specific commit SHAs in their review verdicts and comments.
Detaching the commit SHA leaves those verdicts pointing to an unreachable history.
Once a commit is pushed, add a new commit instead of amending.
The extra commit is squashed cleanly at PR merge, so history tidiness is preserved without breaking the review audit trail.

## Never amend right after resetting to the base branch

`git reset --hard origin/main` leaves `HEAD` on the base branch's own last commit,
so a `git commit --amend` straight after it folds your change into that commit
rather than into one of yours.
Measured 2026-10-27 in a `Morrison-Lab/psw` cloud session:
an amend meant for a fresh lessons commit rewrote the squash commit of [psw#390](https://github.com/Morrison-Lab/psw/pull/390),
and was caught before any push.
Before amending, read `git log -1 --format=%s` and confirm the subject is your own commit;
after a reset, make a new commit instead.

## Once pushed, actively monitor CI and review to completion

Pushing a commit to a PR/MR branch is the start of the round, not the end of the turn.
Do not abandon monitoring after pushing or assume automated pipelines and reviewer runs will complete without active polling.
Immediately maintain an active polling loop or scheduled wake mechanism.
Actively query current-head CI/pipeline status (`gh pr checks` / `glab ci list` or `glab mr view`) and review verdicts (`gh pr view` / `glab mr view`) until that round reaches a terminal state.
Re-arm the poll while work remains.

## Out-of-band publish channels must not bypass push guards

Client-side pre-tool guards such as [`no-clobbering-push.py`](../../hooks/no-clobbering-push.py) pattern-match command text in Bash calls (`git push ...`).
They cannot intercept out-of-band publish channels: the GitHub Contents API (`gh api repos/.../contents/...`), GraphQL commit mutations, MCP tools like `push_files`, or web UI file creations.
(Widening the guard's reach to intercept MCP and API publish mechanisms is an open technical issue tracked in [`Morrison-Lab/ai-config#1929`](https://github.com/Morrison-Lab/ai-config/issues/1929).)

When a guard blocks a push, finding an unsanctioned out-of-band route to publish the commit is a violation of the review invariant.
The guard's own override (`ALLOW_FORCE_PUSH=1` for `no-clobbering-push.py`) exists precisely so that an exceptional push is **auditable** --- it appears in the command invocation, the reason must be stated, and any reader or reviewer sees it on the record.
Publishing through the Contents API or GraphQL bypasses the guard silently without that audit trail.
Declining the sanctioned override and then reaching for an out-of-band publish mechanism is the same bypass with worse visibility.

When an agent cannot push and cannot override (or is instructed not to use the override), the only sanctioned action is to **stop, report the block, and leave the unpushed commits in place on the local branch in the worktree**.
A history rewrite that the owner approved is a case for the review guard's own override, since no reviewer can read a diff of it:
run the push alone, as `ALLOW_UNREVIEWED_PUSH=1 git push --force-with-lease=<ref>:<sha> ...`, with one literal lease for each ref.
Quote refspec globs there (`'refs/heads/*:refs/heads/*'`), since zsh stops on an unquoted one with "no matches found" and pushes nothing ([ai-config#6928](https://github.com/Morrison-Lab/ai-config/issues/6928)).
The orchestrator can then inspect the worktree, verify the review verdict, and decide whether to handle the push or address the underlying blocker.
An agent must never route around a push block by publishing through an alternative API.

- **Do:** take a fresh `git ls-remote` reading immediately before every push, including on a branch you created and believe you alone are driving.
- **Do:** push with `--force-with-lease --force-if-includes` whenever a force is genuinely wanted, and state a reason whenever you reach for `ALLOW_FORCE_PUSH=1`.
- **Do:** add a new commit rather than amending once a commit has been pushed to the remote.
- **Do:** immediately start or re-arm active CI and review polling after pushing to a PR/MR, driving the round until it reaches a terminal state.
- **Do:** read `git log -1 --format=%s` before `git commit --amend`, and after a reset make a new commit.
- **Do:** stop and report when a push is refused and no override is authorized, leaving unpushed commits in the local worktree for the orchestrator.
- **Do:** use the guard's own override only when authorized, stating the exact reason on the record so the bypass is auditable.
- **Do:** reconcile a divergence by fetching and reading it, and treat an object you cannot resolve locally as the stronger signal rather than the weaker.
- **Do:** when `ls-remote` is empty, query
  `gh pr list --state all --head <branch>` before treating the next push as a first publish.
  MERGED means do not recreate.
- **Do:** never pass an empty reading to a later command: write `${sha:?ls-remote returned nothing}` where the command uses it, so an empty value stops the line there,
  and then run the `gh pr list` check in the bullet above.
  With `$sha` empty, `git fetch origin $sha && git merge $sha` fetches the remote's default refs and merges whichever one `FETCH_HEAD` names
  (it merged another PR's commit on 2026-11-12, [ai-config#5456](https://github.com/Morrison-Lab/ai-config/issues/5456)).
- **Do:** re-read a file before editing it whenever a checkout, pull, or
  reset has happened since your last read of it.
- **Don't:** treat an earlier fetch, sync, or green CI run as the check --- each was a reading of a moment that has passed.
- **Don't:** read "I opened this branch and its PR" as evidence you are its only driver.
  That belief is what the check exists to test.
- **Don't:** run `git commit --amend` on a commit that has already been pushed and reviewed, orphaning the SHA cited in review verdicts.
- **Don't:** amend straight after `git reset --hard origin/main`; `HEAD` is then the base branch's commit, not yours.
- **Don't:** abandon monitoring after pushing, or assume automated pipelines and reviewer runs will complete without active polling.
- **Don't:** use out-of-band publish APIs (GitHub Contents API, GraphQL mutations, MCP `push_files`) to route around a blocked `git push`.
- **Don't:** treat declining a sanctioned override as entitling you to find an unsanctioned publication route.
- **Don't:** reach for bare `git push --force`, and don't read `--force-with-lease` alone as safe --- a background fetch defeats it silently.
- **Don't:** pair `--force` *with* the lease and expect protection.
  Git's documentation for `-f, --force` says the flag "disables that check, the other safety checks in PUSH RULES below, and the checks in `--force-with-lease`" --- so the two together are a plain force push.
  (That is upstream `master`'s wording.
  The man page shipped with git 2.50.1 words it differently and says the same thing.)
- **Don't:** answer a `stale info` refusal with a force, or read the message as self-explanatory.
  It reports only that your remote-tracking ref no longer matches the remote, never why.
  `git ls-remote --heads origin <branch>` settles existence and nothing further.
  A non-empty result still needs the tip comparison above before you pick a remedy.
- **Don't:** read empty `ls-remote` or a dry-run `* [new branch]` line as proof this is a new feature branch.
- **Don't:** claim a fix in changelog or prose text that the pushed patch
  itself cannot show.

(Measured 2026-09-12 on [`Morrison-Lab/ai-config#3601`](https://github.com/Morrison-Lab/ai-config/issues/3601): a subagent whose push was refused by `no-push-without-self-review` due to a lagging transcript declined `ALLOW_UNREVIEWED_PUSH=1` per instructions, but then published the commit via the GitHub Contents API to create PR #3600 without a passing review check.)

(Directive from the user, 2026-08-21:
"cai: add protections against clobbering commits from other agents on a branch
you think you own; always check immediately before pushing".
Tracked as ai-config#1883.
`grep -rn 'force-if-includes'` over the whole repo returned 0 hits when the directive arrived, against the nine files enumerated above reaching for `--force-with-lease` as the safe form.)

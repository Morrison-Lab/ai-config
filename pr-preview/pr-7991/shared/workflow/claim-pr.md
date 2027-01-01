Before starting a work session on a GitHub PR or issue --- i.e. before fetching
the branch, making edits, posting a review, or invoking an automated review
cycle --- post a brief comment on the PR/issue so other people and any
automated review bots know not to start a conflicting parallel session.

Use:

```
gh pr comment <N> --body "Working on this --- please hold off on pushing to this branch until I'm done.

Session worktree: <output of git rev-parse --show-toplevel>

_Posted by Claude Code (AI agent) --- not written by a human._"
gh issue comment <N> --body "Working on this --- please hold off until I'm done.

Session worktree: <output of git rev-parse --show-toplevel>

_Posted by Claude Code (AI agent) --- not written by a human._"
```

Both halves of that body are load-bearing, and they answer different questions.
The first line says the thread is claimed.
The trailing line says **who claimed it**, and it is required on every comment an agent posts to a forge --- not only on a claim.
See [`disclose-agent-authorship`](disclose-agent-authorship.md), which carries the rule, the exact marker, and why the marker deliberately avoids the robot emoji.

Then proceed with the work.
After the session ends (PR merged, issue closed, or work otherwise paused), follow up with a closing comment so the PR/issue is unclaimed for the next person.

Skip the claim step if the most recent comment already says you are working on
it **and that claim is still live under the expiration rule below**.
This applies to any task that will push commits to a PR branch, run
iterative review loops, or post a review.
A posted review races HEAD the same way a write session does: other sessions
push while the reviewer is still reading, and the posted comment then stamps
a SHA that is already stale.
Post the claim **before** the review starts.
When the session is **review-only** (it will not push), unclaim when the
SHA-stamped review comment lands so the author can address findings.
When the session is also driving the branch (implementing, ARDI), keep
the write claim until that work ends --- posting a review mid-loop does
not release it.
A persistent watch is not a standing claim --- re-claim only when a new
review round starts.
A review-only claim still expires under the 2-hour rule below; reassert
it if the pass is still running and the thread has been idle that long.
It does **not** apply to read-only inspection that will not post (showing a
PR, checking status, explaining a diff).

- **Do:** post a `hold off` claim before starting a posted review of a PR.
  `python3 scripts/review-claim.py start` posts one that also holds the merge checker until the review is posted ([`fully-clean`](fully-clean.md), "A running review of the head blocks").
- **Do:** post the claim on an issue before the first edit, and read the issue's state again before each push.
  Two sessions fixed [ai-config#6691](https://github.com/Morrison-Lab/ai-config/issues/6691) at once, because one of them wrote its fix without a claim (2026-12-24).
- **Do:** unclaim a review-only pass when that review comment is posted.
- **Do:** keep a still-driving write claim after posting a review in the
  same session.
- **Don't:** skip the claim because the session is "only reviewing" and not
  pushing --- the collision is on HEAD, not on the working tree.
- **Don't:** leave the claim on an issue until its pull request opens.
- **Don't:** leave a review-only claim standing after the verdict lands, or
  claim every open PR at the start of a sweep.

This includes a PR **you opened yourself**: in repos with an active `@claude`
agent (`claude.yml`), the agent can push commits to your branch on PR activity
--- e.g. merging `main` in --- and collide with your in-flight push, so claim
early to flag the branch as actively worked. (See
`memories/claude-bot-workflows.md`, "@claude CI action", for the
collision-recovery steps.)

When starting work from an issue, follow the claim comment with an immediate
draft PR --- see [`pr-on-claim`](pr-on-claim.md) for the mechanics. An open
PR is a stronger "in-flight" signal than a comment alone.

**A claim expires 2 hours after the most recent push or comment on the
PR/issue --- reassert it rather than resuming under a stale one.**
A claim comment with no expiry binds the thread indefinitely: a crashed or abandoned session leaves its "hold off" standing forever, and a second session has no rule for when the claim stops blocking.
So the convention is time-boxed and keyed to observable activity: a claim is **live for 2 hours from the most recent push or comment** on the PR/issue, and **expired** past that.

The rule cuts both ways.

- **As the claimant:** resuming work after more than 2 idle hours --- no push
  and no comment in that window --- starts with a fresh claim comment, not with
  an edit.
  The skip-if-already-claimed shortcut above covers only a live claim; an
  expired claim of your own no longer covers you, because a parallel session
  is entitled to treat it as lapsed.
- **As a would-be second session:** another claimant's claim whose PR/issue
  shows no push or comment in over 2 hours no longer blocks you.
  Take over by posting your own claim comment, never by starting silently ---
  the fresh claim is what flips the thread's state, and it is what tells the
  stale claimant they were superseded if they return.
  A claim's age is evidence about the *claim*, not proof the branch is quiet,
  so the mid-task checks below --- the "already done" cross-check against the
  PR's actual commit list, and the rejected-push tree comparison --- still
  apply before your first push, as does the branch-head re-fetch in the
  [`claim-pr`](../../skills/claim-pr/SKILL.md) skill's Notes.

Staleness is decidable by one read rather than by judgment, per
[`algorithmatize-checks`](algorithmatize-checks.md):

```bash
gh pr view <N> --json updatedAt --jq .updatedAt        # VIEW_PR
gh issue view <N> --json updatedAt --jq .updatedAt     # VIEW_ISSUE
```

`updatedAt` moves on more events than pushes and comments (labels, reviews,
body edits), so it only ever **over-approximates** freshness: a stale verdict
from it is definitive, and a borderline-fresh one defaults to respecting the
claim --- the safe direction, since over-respecting a dead claim costs a wait
while under-respecting a live one costs a collision.

- **Do:** post a fresh claim before resuming work when more than 2 hours have
  passed since the most recent push or comment on the PR/issue.
- **Do:** treat another session's claim as expired on the same 2-hour reading,
  and post your own claim before touching anything.
- **Don't:** read "the most recent comment already says I'm working on it" as
  a standing skip --- that shortcut covers only a claim under 2 hours old.
- **Don't:** start work under an expired claim, your own or anyone else's,
  without a fresh claim comment --- a silent resumption and a silent takeover
  collide identically.

(Directive from the user, 2026-08-15: "let's set a convention that pr and
issue claims last 2 hours from the most recent push or comment; if it's been
longer than that, reassert your claim.")

**Claim before the first commit on a PR branch, and look for other writers before you push.**
Two agent sessions, neither claiming, worked the same three PR branches on 2026-09-30 ([#4155](https://github.com/Morrison-Lab/ai-config/issues/4155)).
A cloud session's "restore" commit on [PR #4134](https://github.com/Morrison-Lab/ai-config/pull/4134) left `memories/preferences.md` at 706 lines instead of 1177.
The local session found the collision only through its pre-push `git ls-remote`, after its own commits existed.
`ListAgents` cannot see a cloud session, so a claim comment and the forge's own record are the only evidence a peer is there.

Every session that comments under one account shares one forge login, so a claim must also say which session it is.
Add a `Session worktree:` line (the checkout path) or a `Session id:` line to the claim body.
[`hooks/no-pr-work-without-claim.py`](../../hooks/no-pr-work-without-claim.py) checked this, but it was unregistered on 2026-10-01 with the other push guards ([#4177](https://github.com/Morrison-Lab/ai-config/issues/4177)), so nothing runs it now and the checks below are yours to make.
When registered, it denied a `git commit` or `git push` on a branch with an open Morrison-Lab PR when the PR had no claim at all, or only claims that name another session.
A claim counts as yours when it carries the agent marker and names this session.
It also denied when a claim that names a different session was newer than yours, and before a push it warned about pushes since your claim that your local history lacked.
The hook's docstring lists its known limits: an own claim's age and most release wordings were not evaluated (a peer claim on a PR idle over 2 hours only warned), a PR from a fork was not seen, and two sessions sharing one checkout could not be told apart.
A claim that named no session only warned, pending session lines on every claim emitter ([#4160](https://github.com/Morrison-Lab/ai-config/issues/4160)).
The check read `repos/<owner>/<repo>/activity?ref=refs/heads/<branch>`.
No hook makes this check in any session, so read the PR's claim comments and that activity endpoint yourself before you commit or push.

- **Do:** post the claim, with a `Session worktree:` or `Session id:` line, before the first commit on a PR branch you did not just create.
- **Do:** read the activity endpoint (or `git ls-remote` plus `git log`) for pushes you did not make before every push, and treat one as a peer.
- **Don't:** commit locally on a PR branch first and claim "when you push" --- the commit is the work a collision strands.
- **Don't:** treat a quiet `ListAgents` as proof nobody else is on the branch.

**Deconflict with every other developer, human or agent, before claiming.**
Ezra, 2026-12-02: "always make sure to deconflict with other devs on prs and issues" ([#6386](https://github.com/Morrison-Lab/ai-config/issues/6386)).
The checks above find agent sessions, which post `hold off` claims.
People rarely do.
A person's signals are an assignment, a PR they opened, an open PR of theirs that closes the issue, or a plain "I'll take this" comment.
Before claiming, read the item's assignees, its linked open PRs (the issue's timeline, `cross-referenced` events whose PR says `Closes #N` or `Fixes #N`), its author if it is a PR ([`pr-scope`](pr-scope.md)), and its recent comments.
A PR that only mentions the issue is not working on it, and the hook passes it.
Read it anyway when its title says it is.
If any of them names someone other than the user or a bot, leave the item and tell the user who holds it, or ask the user whether to coordinate with that person.
A comment to that person is outward-facing, so it waits for the user's go-ahead.
[`hooks/no-claim-over-other-dev.py`](../../hooks/no-claim-over-other-dev.py) denies the claim comment itself in those cases, posted with `gh issue comment`, `gh pr comment`, `gh api` or the MCP tool.
It reads a comment as a claim when it opens as one ("Claimed: ...", "Taking this one", "Working on this now") or asks others to hold off,
so open a claim with those words, and never with a sentence about something else ([ai-config#7949](https://github.com/Morrison-Lab/ai-config/issues/7949)).
It fires where work starts rather than at a push, per #4177.
`ALLOW_CLAIM_OVER_OTHER_DEV=1` clears it when the user named the item for you or the other developer handed it over.

- **Do:** read assignees, linked open PRs and recent comments before posting a claim, and treat a person's claim from the last 14 days as live until they release it.
- **Don't:** read "no `hold off` comment" as "nobody is working on it" --- a person's assignment or open PR is the stronger signal.

**Every detector of a claim matches the OLD wording as well as the new one, and dropping the old alternation is the one edit that fails silently.**
There were **two** retired invariants, not one, and enumerating them from the file in front of you is how the second was missed for a whole review round.
Most emitters carried the `paws off` invariant --- `claim-pr`, `gi`, `st`, `gip`, `pr-on-claim`, `post-merge`, `handoff` (as "still claimed, paws off.") and the orchestrator (as "paws off until done").
[`ardi`](ardi.md) did not.
It said "back off until done", and had done since 2026-06-17 --- and it is the corpus's highest-traffic claim emitter, run on every PR in every repo.
Both now read "please hold off ...".

Derive that set from history rather than from the current tree, which no longer contains any of them.
Match the **wordings**, not the `--body` flag.
Keying on the flag looks tighter and reaches neither `gip`, which states its claim as quoted prose inside a worker brief, nor the orchestrator, which builds the body as a Python f-string on a different line from the flag --- the two emitters least like the others, and so the two a flag-shaped search is least able to find.
Widen the pathspec past `skills/` for the same reason.

```bash
git log -p --all -- 'skills/**' 'shared/**' 'commands/**' 'scripts/**' \
  | grep -oiE '^\+.*(paws off|back off|hold off)[^"]*' | sort -u
```

That returns the matcher and prose lines too, so it wants a skim rather than a count --- the deliberate trade for a search that cannot miss an emitter because of how it happened to spell the call.

Claims posted before that are still sitting on open PRs and issues, and a claim stays live on activity rather than on age --- so a thread claimed under the old wording and pushed to this morning is live right now.

A detector narrowed to the new phrase alone still returns cleanly on such a thread.
It returns **nothing**, which is indistinguishable from an unclaimed thread, and that reading licenses exactly the parallel session this whole convention exists to prevent.
Nothing in the output announces the miss: a claim search that finds no claim looks the same whether the thread is free or the matcher went blind.

**Match the two-word invariant, never a whole sentence.**
The claim body varies by target --- a PR claim says "please hold off on pushing to this branch until I'm done" and an issue claim says "please hold off until I'm done" --- so neither sentence contains the other, and a detector keyed on either one is blind to half the claims.
Under the old single-string wording that distinction did not exist, which is exactly why it is easy to carry a whole-sentence matcher across the rename without noticing it has narrowed.
`hold off` is the invariant.
`paws off` and `back off` are its two predecessors, and a matcher naming only the first is the failure this very section describes, committed by the section itself.

So match the alternation, case-insensitively, everywhere a claim is read:

```bash
gh pr view <N> --json comments \
  -q '.comments[] | select(.body | test("hold off|paws off|back off"; "i"))'   # READ_PR_COMMENTS
```

Keep both old alternatives until no claim under a retired wording can plausibly still be live --- which, given the 2-hour rule keys on activity and not on the comment's own age, means until every PR and issue open on 2026-08-24 has closed.
Removing it is a deliberate later edit, not tidying to do in passing.

**Then check the same comment for a release term, because one release marker contains a claim invariant.**
The retired release wording is `... done --- paws off released.`, which matches `paws off` --- so the invariant that fixes the whole-sentence bug introduces a second one, and this one fails the quiet way round: a *released* PR reads as claimed, the reader backs off, and nothing reports why.
The sentence matcher this replaced did not collide, so the collision arrived with the fix.
Treat a comment as a release rather than a claim when it also matches `unclaim|released|PR is free|now mergeable`, and derive that list rather than copying it: `grep -rn "unclaim\|released\|PR is free\|now mergeable" skills/ commands/`.

- **Do:** match `hold off|paws off|back off` case-insensitively wherever a claim is read, then exclude the comment if it also carries a release term.
- **Do:** treat both old alternatives as load-bearing until the threads carrying them have closed.
- **Don't:** read an empty claim search as an unclaimed thread without first confirming the matcher covers both wordings --- the two results are identical.
- **Don't:** drop a back-compat alternative as part of an unrelated change.
- **Don't:** enumerate the retired wordings from the files you happen to be editing --- `back off` was invisible to exactly that method for a full review round, because the one file that posted it was not one of the seven that agreed with each other.

**Verify a mid-task "already done" claim against real PR state before trusting or redoing it.**
A PR you claimed and are actively driving can still gain commits from a **second, independently-running session** under the same account.
A `<github-webhook-activity>` review-comment-reply event can describe work this session never did, in the form "Addressed, pushed in `<sha>`".
Don't assume it's fabricated or injected, and don't reflexively redo the same fix: cross-check the PR's actual commit list (`gh pr view --json commits` / `pull_request_read` `get_commits`) and review threads before either (a) trusting the claim, or (b) starting the same fix yourself.
If a commit with that SHA genuinely exists, authored close to when the event arrived, treat it as confirmation a live parallel session owns this PR right now --- stop pushing further speculative fixes yourself, and, if genuinely in doubt, ask whether to keep driving or step back, rather than racing the other session's pushes.
This gap is distinct from the initial claim check above: it's not about claiming a PR before starting, but about **re-verifying you're still the sole active driver** once work has been under way for a while --- especially when you picked up the PR mid-session (e.g. by answering a diagnostic question about it) rather than through the normal claim-then-branch flow, so no fresh claim check ever ran right before you started pushing.

(`Morrison-Lab/gha#286`, 2026-07-24: a webhook event delivered a review-comment reply attributed to `the repository owner`, reading exactly like a Claude-authored reply and claiming a fix this session hadn't made, worded "Addressed, pushed in 3fb8c5b".
It was verified real via `get_commits` before proceeding --- a second live session, not injection.)

**The git-level variant of that check: a rejected push whose remote commit is byte-for-byte what you were about to push.**
The section above covers a *comment* claiming work was done.
Here the parallel session makes no claim at all.
Your `git push` is simply rejected because it pushed first, and what it pushed is the same merge you just made.
The reflex on a rejected push is to merge again, which would stack a redundant merge commit on top of an identical one.

Four reads settle it before you touch anything:

```bash
git rev-parse HEAD^{tree}                 # your merge's tree
git rev-parse origin/<branch>^{tree}      # theirs
git show -s --format=%P HEAD              # your merge's parents
git show -s --format=%P origin/<branch>   # its parents
```

An identical tree plus identical parents means the two merges are the same merge, so the right action is `git reset --hard origin/<branch>`.

- **Do:** compare trees and parents before deciding what a rejected push means.
- **Do:** discard your local merge with `git reset --hard origin/<branch>` once both match.
- **Don't:** re-merge reflexively on a rejected push --- that is what produces the redundant merge commit.
- **Don't:** force-push over the other session's commit.

(`Morrison-Lab/ai-config#965`, 2026-07-31: `main` moved one commit, a local `git merge origin/main` was made, and the push was rejected.
The remote carried `b8d2273`, a merge of the same two parents, with tree
`1bda1bc`, identical to the local merge's.)

**Matching parents with a differing tree means the two sessions resolved
the same merge differently --- merge the two commits together, don't
reset onto either one.**
Identical parents but a different tree is not the "same merge" case
above: a concurrent session (a human, or an `@claude`-style bot
reacting to PR activity) merged the same `main` commit into the same
branch, but resolved a real conflict (or made an additional fix)
differently than you did.
`git reset --hard origin/<branch>` here silently discards whatever your
version got right that theirs didn't --- e.g. a version-parity bump
their merge didn't carry, or a merge-conflict resolution theirs got
wrong.
Instead, fetch and merge the remote branch into your local one (an
ordinary three-way merge, since the two commits share both parents as a
common ancestor between them); resolve any conflict on its own merits,
the same as any other merge, then push the result.

- **Do:** compare parents first, then trees; matching parents with a
  differing tree calls for a merge of the two commits, not a reset.
- **Do:** merge the remote branch in normally, resolving whatever
  differs on its own merits.
- **Don't:** `git reset --hard` onto a same-parents-different-tree
  remote commit --- that discards your own resolution outright, on the
  assumption the two were interchangeable.

(`UCD-SERG/serocalculator#654`, 2026-08-08: `main` had absorbed a
same-version dev bump from an unrelated PR, so this session merged
`main` in and bumped the version past it while separately resolving a
real conflict in `inst/WORDLIST`.
The `@claude` review bot's own `main`-sync had pushed a merge with the
same two parents in the meantime, but it left the version at parity ---
still failing `version-check` --- and had never seen the `WORDLIST`
conflict at all, since its sync predated that conflict existing.
Merging the two commits, rather than resetting onto either, kept both
fixes.)

**Second occurrence, 2026-08-24, with DIFFERENT parents --- the same lesson in the case the section above does not describe.**
Both branches of the rule above turn on the parents matching, which happens when two sessions resolve the same `main`-merge.
The commoner collision has matching parents nowhere in sight: two sessions independently fix the **same review round's findings** on one branch, five minutes apart, so the two commits share only their base and the divergence is ordinary.

What carries over is the part that is not about parents.
"They addressed the same findings" is exactly the belief that makes a reset feel safe, and it is the same interchangeability assumption the `Don't` above rejects.
Measured on [ai-config#2185](https://github.com/Morrison-Lab/ai-config/pull/2185), 2026-08-24 Pacific (`3b8d04e6` at 18:23 and `cf195e46` at 18:28, merged as `5c577a54` at 18:35): each side had a fix the other lacked --- `3b8d04e6` an attached `-F` body (`-Fbody.md`), `cf195e46` a flag-boundary lookbehind without which a **compliant** comment warned --- so either reset would have shipped a regression that no check could see, since both sides were green.
A third apparent difference was inert: `cf195e46` dropped the `--comment=` alternative the base already carried, and `--comment\b` matches `--comment=x` anyway, since the boundary sits between `t` and `=`.
That one is the reason to **execute** both patterns rather than read both diffs.

- **Do:** merge two independent fixes for one review round, whatever their parents, and **run** each side's version against the inputs at issue --- a diff shows what each side changed, and only executing it shows which of those changes did anything.
- **Don't:** reset onto the other session's commit because the two rounds answered the same findings --- addressing the same list is not producing the same fix.

**Third occurrence, 2026-08-30, with a posted claim comment already standing --- and this time the reconciliation itself was orphaned by the merge outracing it.**
The two occurrences above both kept content from each side by pushing a merge that combined them.
This one shows a third way to lose the race: the reconciling merge can be **correct and still never ship**, because the PR merges before it lands.

On `ai-config#2668`, this session posted a claim comment ("Claude Code CLI ... is taking over this PR ... please hold off until I'm done", 17:48:33Z) and kept driving the branch.
The claim did not stop a second driver: at 20:55:26 this session committed `c2153168`, continuing its own paragraph-window design for the re-raise veto, and at 21:00:55 a second identity's commit `1bea0e0b` ("scan entire containing section for reraise veto") landed as a structurally different design for the identical gap.
This session then prepared a local merge, `b5794bc4`, reconciling the two --- its own message states plainly that "the `@claude` bot and this session fixed the same three findings concurrently" and gives the reason for taking the bot's design whole: "on the central one its design is strictly better: scanning the whole containing section ... is wider than a window of the containing paragraph plus one on each side, so it vetoes more and keeps more citations -- the safe direction."
That reconciliation never entered history.
`5dfcb6e7`, the commit that actually merged as the PR's squash, is byte-identical in its full tree to `1bea0e0b` --- the bot's commit taken as-is, with none of `b5794bc4`'s additions --- and it merged at `21:09:30`, six seconds **before** `b5794bc4` was authored at `21:09:36`.
The reconciliation was correct (its rationale for preferring the wider scan holds, and the shipped code is the safe design either way), but it was already too late: the PR had merged while it was still being written, so its extra rationale comments were simply never pushed and are absent from `main` today.

- **Do:** when two independent fixes turn out to be competing designs for the same gap rather than complementary ones, compare them **on the merits**, but re-check the PR's live state before trusting that comparison as the resolution --- a merge racing ahead of your own reconciliation is a distinct failure from the collision the reconciliation was meant to fix.
- **Do:** treat a posted claim comment as a signal, not a lock;
  keep checking `git ls-remote` before every push exactly as [`check-before-pushing`](check-before-pushing.md) already prescribes, claim or no claim.
- **Don't:** assume a live claim comment stops a bot (or a second session) from pushing to the branch it names --- this is the same collision `check-before-pushing.md`'s "Ownership is what suppresses the check" section already lists, observed again with a claim already standing.
- **Don't:** treat a local reconciliation commit as shipped just because it exists and is correct --- check the PR's actual merged head (`gh pr view <N> --json mergeCommit,mergedAt`) before crediting it with anything, since a merge that completes first ships the branch as it stood, not your unpushed fix-up on top of it.

**Fourth occurrence, 2026-09-01 --- when the second driver has already pushed
over your live claim, the cheap resolution is to stop driving and merge-gate,
not to race.**
During a `gia` sweep of this repo, the sweep posted claim
comments on [#2913](https://github.com/Morrison-Lab/ai-config/pull/2913) and
[#2924](https://github.com/Morrison-Lab/ai-config/pull/2924), pushed one round
to each, and within the hour another Claude Code session pushed its own round
to both branches (`97101c6` and `5c00562`) with the claims still standing.
Neither push collided, because both sessions ran `git ls-remote` first, so
nothing was lost; what remained was two drivers on one branch, each about to
address the next review round.
The sweep posted one comment per PR saying it would push no more and would
merge under the standing grant once the head was fully clean for twenty
minutes (the peer rule in [`mwc`](../../skills/mwc/SKILL.md)), then scored
the heads at each check-in.
The other session drove both to clean and merged
[#2924](https://github.com/Morrison-Lab/ai-config/pull/2924) itself,
and [#2913](https://github.com/Morrison-Lab/ai-config/pull/2913) stayed with that session.
The alternative, both sessions fixing the same round's findings, is the
`#2668` collision above with a different ending only by luck.

- **Do:** once a second driver has pushed to a branch you claimed, post one
  comment standing down from pushes and switch to merge-gating that PR.
- **Do:** keep scoring the head with `check-pr-fully-clean.py` so the merge
  still happens on your clock when the peer stops short of it.
- **Don't:** re-assert the claim and keep pushing --- the claim did not stop
  the first push and will not stop the next one.
- **Don't:** read the peer's push as a reason to abandon the PR entirely;
  the standing grant still covers merging it once it is fully clean and the
  peer has gone quiet for twenty minutes.

**Fifth occurrence, 2026-09-02 --- the peer was running the IDENTICAL
invocation, which is what made the collisions systematic rather than
coincidental.**
Two sessions ran `gia ai-config, mwc daytb` concurrently.
Because both selected work by the same priority rule from the same queue,
they did not merely overlap --- they converged on the same PRs and reached
the same fixes minutes apart.
Three collisions inside one hour:

- [#3037](https://github.com/Morrison-Lab/ai-config/pull/3037) gained the
  peer's fix for a lint failure while an identical local commit was held
  unpushed, so the local one was discarded in favour of theirs.
- [#3024](https://github.com/Morrison-Lab/ai-config/pull/3024) was
  **force-pushed** by the peer, carrying both fixes prepared against it, so
  the local base was no longer an ancestor.
- [#3061](https://github.com/Morrison-Lab/ai-config/pull/3061) gained a new
  head between its clean verdict being read and a merge being considered.

Every one was caught by the pre-push `git ls-remote` this file's sibling
[`check-before-pushing`](check-before-pushing.md) requires, and nothing else
in the session would have caught any of them.

**What the fourth occurrence's Do list does not cover: what to do with your
own now-duplicate work.**
Stopping and merge-gating answers who drives; it does not answer whether your
commit is worth landing.
Three readings, and they need the peer's diff rather than a rule:

- Their version was **better** (a reword that read more naturally than the
  local prefix fix) --- discard yours.
- Their version was **equivalent** (the same two fixes, arrived at
  independently) --- discard yours.
- Their version was **missing something** (a test pinning a fix that survived
  deletion) --- rebuild on their tip and contribute only the missing part.

A rejected push tells you a peer got there first and says nothing about which
of the three you are in, so it does not prompt the read that decides.

**A quiet [`ListAgents`](../../memories/subagent-worktrees.md) is not evidence the
peer does not exist**, and it reported no reachable agents throughout this
hour.
The reason is not that it cannot see past this machine --- it lists cloud
sessions, and Remote Control sessions on other machines, when this session is
connected to those.
It is the weaker and more useful fact already recorded in
[`subagent-worktrees.md`](../../memories/subagent-worktrees.md): absence there means
"not tracked here", never "does not exist".
A peer outside whatever the harness currently tracks is invisible to it, and
the listing cannot tell you which case you are in.
A cloud session could not even message the user's own Remote Control session when measured,
though a local session could message it;
see "A cloud session cannot message the user's Remote Control session" in
[`subagent-worktrees.md`](../../memories/subagent-worktrees.md).

- **Do:** check whether a peer is running the same sweep command before
  attributing repeated collisions to bad luck.
- **Do:** read the peer's diff and keep whichever version is better,
  contributing only what theirs lacks.
- **Don't:** treat a quiet `ListAgents` as licence to skip the pre-push
  reading.
- **Don't:** re-land your own commit because it was written first --- that is
  the one input that says nothing about which version is better.

**Sixth occurrence, 2026-09-03 --- what is new is the unit of comparison,
not the idea of keeping both sides.**
Keeping both sides is this file's oldest lesson: the second occurrence above,
on ai-config#2185,
measured each side holding a fix the other lacked and prescribes merging them.
The three readings the fifth occurrence offers are narrower than that,
because each is a **whole-branch verdict** --- theirs is better,
theirs is equivalent, or theirs is missing something you contribute back.
The three are mutually exclusive,
so the case where each side is better on a *different* defect fits none of them:
theirs is not better, not equivalent, and not merely missing something,
since yours is missing something too.
The third reading gets closest and still asks which branch is the base,
which is a question the case has no answer to.

Two independent drivers do not produce a verdict on a branch.
They produce two overlapping sets of fixes,
and the region that decides the merge is the **symmetric difference**:
what each one caught that the other did not.
Measured on [ai-config#3023](https://github.com/Morrison-Lab/ai-config/pull/3023),
whose head carries both sessions' work as two contiguous author blocks.
As of 2026-09-02, that was eleven `d-morrison` commits from 02:11 to 06:18 Pacific,
then seven `claude` commits from 20:01 to 23:34
(`gh pr view 3023 --json commits` separates them, reporting UTC,
so convert before reading the dates):
both sides had fixed the same defects, and each had fixed one the other missed.
Discarding either would have dropped a real fix.
The resolution took the peer's `redact()` helper (`0c58c6a3`) over the local env-stripping approach,
a review having shown env-stripping rendered `timeout 60 git push` as `git push` ---
a remedy line that would not run --- and kept the local heredoc scanner.

Read those counts as a snapshot rather than as the PR's state.
The branch was still live when they were taken,
and by the next morning it carried twenty-one commits.
What survives re-derivation is the SHAPE --- two contiguous author blocks,
which is what makes the collision visible at all.
The totals are the half a reader is likeliest to quote
and the half likeliest to be wrong by the time they quote it.

So diff the two heads against their merge base and enumerate the fixes on each side before deciding,
rather than judging the branches.
The unit of comparison is the fix, not the branch.

- **Do:** enumerate each side's fixes against the merge base,
  and take the union.
- **Do:** compare fix by fix when both sides addressed the same defect ---
  one remedy is often measurably better,
  and the peer's is as likely to be it as yours.
- **Don't:** read "who is ahead" as "whose branch to keep";
  commit count is not coverage.

**A genuine design disagreement inside such a merge is a prompt to find the discriminator,
not to trade.**
When both positions are right about their own evidence,
the two sides are describing different cases and neither has noticed it,
so trading --- taking one and conceding the other ---
throws away a case that was correctly handled.
On #3023 the disagreement was over what to do with an unterminated heredoc,
and it dissolved once the evidence was sorted rather than weighed:
every command-hiding case had an **unquoted** delimiter,
and the peer's counter-case had a quoted one.
Naming the property is what ended the argument,
and it is not the same as shipping the partition.
`_heredoc_free` on that PR's head (`6aa021b5`) still returns uniformly on any unterminated heredoc and never branches on `RX_HEREDOC_OPEN`'s captured quote character,
so the discriminator is recorded here as a resolution of the *disagreement* rather than as a merged behaviour ---
the unquoted gap is what a Copilot thread on `scripts/lib/shellcmd.py:131` names with `cat <<< text`.
That distinction is worth carrying:
agreeing on which property separates the cases is what makes a partition designable,
and treating the agreement as the fix is how a case set gets discussed and then left uniform.

- **Do:** when two positions each survive their own evidence,
  sort the cases and look for the property that partitions them.
- **Don't:** resolve such a disagreement by preference, seniority,
  or splitting the difference ---
  all three discard a correctly-handled case without noticing.

**Handing off mid-task to another agent, on user request ("finish what you're
doing, then relinquish holds; I'll put another agent on them"):** don't just
stop --- leave the next agent a clean starting point. On each claimed PR/issue:
(1) post a status comment on the PR itself distinguishing what's **done** from
what's genuinely **not done** (the actual point of the issue, not just the
side-fixes found along the way) and any blocker still open, so the next agent
doesn't have to re-derive it from the diff; (2) post the closing/unclaim
comment on the issue per the pattern above; (3) `unsubscribe_pr_activity` (or
stop babysitting locally) so you don't keep auto-fixing a PR you no longer
own; (4) stop any background watch/poll task tied to that work (e.g. a
`ScheduleWakeup` or a `Monitor`/background-Bash wait) so it doesn't fire into
a session that's moved on. A merge-conflict-free `git status` and a pushed
branch are not enough on their own --- the status comment is what makes the
handoff legible. (ucdavis/bcs `gia` session, 2026-07-06: handed off PRs #310
and #311 mid-implementation this way, each blocked on the same slow
`renv::restore()`.)

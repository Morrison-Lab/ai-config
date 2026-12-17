# Worked cases: reading the current head's checks and verdict

Split out of [`fully-clean.cases.md`](fully-clean.cases.md) (ai-config#6821).
Read that fragment first.
It holds the earlier case records for the rules in [`fully-clean.md`](fully-clean.md) and [`clean-is-a-snapshot.md`](clean-is-a-snapshot.md).
The records here support the same rules.

## A review wake carried one finding out of five

(`Morrison-Lab/gha#571`, 2026-08-21/22.
The round-3 review posted **five** inline findings within about two minutes.
The first wake carried one of them, and a `get_review_comments` fetch made
seconds later returned four.
The fifth arrived on its own wake roughly two minutes after that, once the
first four had already been read, fixed, and their threads resolved.

So the count was wrong twice in the same round, in both directions: acting on
the wake alone would have missed four, and treating the first fetch as
complete would have missed the fifth.
Only the second fetch, made when a later wake arrived, produced the whole set.

The four that the wake did not carry were not minor.
One was a genuine bug in the diff --- an unanchored `*"$RUN_URL"*` substring
match, where a run id can be a numeric prefix of another
(`.../runs/325256962` inside `.../runs/3252569628`), so a failure comment
about a different run could decide this one.
Another caught a changelog fragment claiming a fix the PR explicitly did not
ship.

The general shape is the one the list in [`review-finding-surfaces.md`](review-finding-surfaces.md) already teaches for GitHub's own
surfaces, arriving through the delivery channel instead: a count you did not
derive is not a count.
Re-fetch on every wake, and treat a later wake as evidence that the earlier
fetch was incomplete rather than as a duplicate.)

## A `check_suite.completed` wake at a superseded head

(`ucdavis/bcs#732`, measured 2026-08-23.
Two wakes arrived reporting that no check suite was still running.
Each was true of a population that was not the one the session needed.

The first named suite head `4176bd5`.
That commit's own `R-CMD-check.yaml` run, `32613062007`, was cancelled at 02:40:52Z, ten seconds after the successor run `32613455542` was created against the new head `ab40071`.
That successor did not conclude until 03:20:15Z.
So the wake reported on a commit the PR had already left, while the live head's `R CMD check` still had most of forty minutes to run.

The second wake named the live head, and still arrived inside that window.

What the wake's body says about its own scope is not reproduced here, because it lives only in that session's transcript and no later reader can check it.
What is checkable is the pair of fields above: the event's `head_sha`, and a check-runs read on the PR's actual head.
Compare the first, then run the second.
The success-direction framing, the exclusions the event body itself declares, and later occurrences across two further repositories are in
[`memories/github-mcp-tools.md`](../../memories/github-mcp-tools.md),
"A `check_suite.completed` event can name a superseded head".)

## A poller exited on an empty check list

Measured 2026-08-26 on
[wai#120](https://github.com/Morrison-Lab/wai/pull/120).

A background poller watching the PR head reported:

```
wai#120 CHECKS COMPLETE after 30s
--- reviews ---
0
```

with no conclusion lines between the two headings, because the check-runs
list was empty.
The terminal condition was:

```bash
pend=$(gh api ".../check-runs" --jq '[.check_runs[]|select(.status!="completed")]|length')
if [ "$pend" = "0" ]; then   # true before any check exists
```

Workflow runs for that head were created at `22:06:42Z`.
The poller had exited at about `22:03:30Z`.
It had been armed immediately after `git push`, while the PR was still a
draft, and the checks were created by the later `ready_for_review`
transition --- so it ran entirely inside a window where the head legitimately
carried zero checks, and read that as completion.

The corrected form asserts the population and prints what it examined:

```bash
[ "${total:-0}" -ge "$EXPECTED_MIN" ] && [ "$pend" = "0" ]
```

Re-armed that way, the same head reported its real state.

The corrected poller then exposed a second hole in the same loop.
Its per-tick trace was:

```
t=150s total=13 pending=1
t=180s total=13 pending=1
t=210s total=16 pending=2
t=240s total=17 pending=2
t=270s total=18 pending=1
```

The population is not fixed.
It grew from 13 to 18 while the poll ran, as later workflows registered their
checks.
A non-empty-population guard therefore rules out the empty case and nothing
else: had `pending` reached 0 at `t=180s`, the loop would have exited
satisfied, with 13 checks examined and five not yet created.

The guard that closes it is repetition rather than a larger threshold ---
zero pending **and** an unchanged total across two consecutive polls.
Printing the total each tick is what made the growth visible; a loop that
reports only its exit condition cannot show it.

## Required-checks arithmetic reported three PRs ready over a red review check

(`ucdavis/bcs` #745/#746/#748, 2026-08-27.)

The repository's review job was failing on every open PR at once, on a
credential fault rather than on anything in any diff.
Every other check passed, and the failing one was absent from the branch
ruleset's `required_status_checks`, read off the API rather than assumed:

```
["docs-check","version-check / version-check","docs",
 "ubuntu-latest (release)","macos-latest (release)","windows-latest (release)"]
```

From that list plus a green rollup for each required entry, three PRs were
reported ready to merge.
Rule 1 of [`fully-clean.md`](fully-clean.md) already says "not just the
required checks", so nothing new had to be learned for this to have been
avoided.

What the arithmetic establishes is that **branch protection would permit the
merge**, which is a fact about the forge's gate rather than about the PR.
The requiredness list is a live, quotable API artifact, so deriving the wrong
answer from it arrives with evidence attached --- which is what separates this
from an eyeballed "looks green".
[`memories/gh-cli.md`](../../memories/gh-cli.md) records the inverse error on
the same repository, a red check wrongly *dismissed* as non-required; the two
are the same conflation run in opposite directions.

`scripts/check-pr-fully-clean.py` settles it, exiting 1 on all three.

**The second finding then changed wording as the PR state changed, and the
change is the instructive part.**

Before any fallback review was *admitted*, the script reported:

```
  - No review comment has been posted evaluating HEAD SHA a72741ec yet
```

A fallback review existed when that printed, and it quoted the commit
correctly --- the matcher tests `sha[:7]`, so a default `git --short`
abbreviation matches.
It was never admitted: `_reviewer_identity()` reads only the **first and last
non-blank line**, that comment opened with a `## Self-review fallback`
heading of its own, and a marker buried below the first line resolves to the
poster's login rather than to an agent.
An unadmitted comment cannot become a matching item whatever SHA it carries,
so the finding reads *nothing was posted* when the truth is *what you posted
did not count*.

A later fallback opened with the marker and was admitted.
The finding then became a different branch (headers elided):

```
  verdict scan: examined 2 dated automated review item(s), 0 bore a verdict, latest = NONE
...
  - NOTE: Review from Claude (2026-08-27T09:15:56Z) has a format the verdict classifier cannot read -- not treated as 'no review'
...
  - No valid clean review found for HEAD SHA a72741ec.
```

The tempting reading of that second state is that a self-review posted under
the author's own login was filtered out for being the author's.
That is wrong, and checking rather than assuming is what shows it: this
comment *was* admitted and was quorum-eligible, because the admission test
accepts an `OWNER` or `MEMBER` comment whose first or last line resolves to
an agent, and these were `MEMBER` comments opening with the agent's marker.

It failed on **format**.
`classify_verdict()` reads `Verdict: Clean` on one line and returns
`unreadable` for a `### Verdict` heading whose word sits on the next ---
`unreadable` rather than empty, and that distinction is what produces the
`NOTE:` line at all.
The same split heading without a marker returns nothing and prints no note.

So the outage was real, and on top of it every fallback verdict written to
stand in for the bot failed one of two silent gates.
The only sign was a `NOTE:` line the script emits **non-blocking by
design**.

[`self-review-fallback.md`](self-review-fallback.md) carries the three
requirements as rules.

Reposting the same verdicts in the parsed form settled it: the scan went from
`0 bore a verdict, latest = NONE` to
`1 bore a verdict, latest = clean; per-reviewer: Claude=clean`, and the
`No valid clean review found` finding cleared on every PR, leaving only the
red review check the outage itself causes.
Nothing about any review changed --- only a colon and a line break --- which
is the measure of how quietly this fails.

## A passing job spawned three more checks

Measured 2026-08-28 on
[ucdavis/bcs#771](https://github.com/ucdavis/bcs/pull/771).

`get_check_runs` reported `total_count: 27` for most of the run.
The `update-snapshots` job completed **successfully** at `17:39:22Z`, and
three matrix legs --- `macos-latest`, `ubuntu-latest`, and `windows-latest`,
all `release` --- started at `17:39:25Z`, taking the total to 30.

So the growth was caused by a job going green, three seconds earlier, rather
than by the registration lag the section above measured.
A merge taken on "27 of 27 green" would have merged with three checks not yet
started.

The two-poll rule in [`fully-clean.md`](fully-clean.md) was not defeated here.
The spawning job was itself in the check set, so it was pending throughout the
stable stretch and a poll reading zero pending was not available --- an
inference from the topology, since the per-tick pending counts were not
recorded.
That is the point of the entry rather than an exemption from it: the guard
held by a property of where the spawner sat, not by anything it checked.

`fully-clean.md`'s check-run-name entry already records these legs as gated on
`needs: [matrix, update-snapshots]`, from the name-ambiguity angle.
The gating and the late growth are the same fact read for two different
purposes.

## A preview comment read as a finished docs job

Measured 2026-08-28 on the same PR, twice in one session, and corrected both
times before anything was acted on.

A `pr-preview-action` comment posted at `17:32Z` was read as evidence the
`docs` job had finished.
It had not: `docs` completed at `17:44:06Z`, and posted a **second** preview
comment at `17:43Z` on the way.
So the job outlived the first comment by twelve minutes and posted another
before finishing.

The coverage-report comment behaves the same way, arriving before
`test-coverage` reports completion.

Both inferences were wrong for one reason: the comment is written by a step,
so it dates that step and nothing after it.

## A hung retry step, not a crashed one

(`Morrison-Lab/gha#361`, 2026-07-29: a review check sat `in_progress` for roughly 28 minutes with no conclusion.
Reading the check run alone gave no way to tell a hang from the fast double-crash `Morrison-Lab/gha#368` documents --- both read `status: in_progress`, `conclusion: null`.
The job's step list resolved it: `Run Claude Code Review (attempt 1)` succeeded in 52 seconds, `Fail the check if the review did not complete` succeeded (it had detected a stub result), and `Retry Claude Code Review after a stub result` was the one stuck `in_progress`, next to a sibling attempt that had finished in under a minute.
That distinguished "the retry hangs" from "the reviewer is broken", and confirmed the stub-retry machinery itself had fired correctly --- neither conclusion was available from the check run's own status.)

## A review cited the fix commit, not the round's merge-topped head

(`d-morrison/ai-config#786`, 2026-07-28, now `Morrison-Lab/ai-config#786`: a round-2 review said both nits were "addressed in commit `004266a`", where the PR's `head.sha` was `2624610`.
The cited SHA matched nothing on hand, which reads exactly like a fabricated citation.
The round had two commits: the fix (`004266a`) and a `Merge origin/main` on top of it (`2624610`), and the reviewer had named the commit that actually carried the fix --- arguably the more useful citation of the two.
`git cat-file -t 004266a` resolving, and `git show -s` placing it in the branch's own history, settled it in one command.)

## Auto-merge armed after a sync-only push, having verified the previous head (#2556)

(`Morrison-Lab/ai-config#2556`, 2026-08-28 / Issue #2558: PR was verified fully clean at `2c1ae45d` --- checker exit 0, verdict `Ready for merge` at that exact SHA, zero unresolved threads.
A direct merge was refused because `main` had moved (`the head branch is not up to date with the base branch`).
The author merged `origin/main` in and pushed `54874be0`, then armed `gh pr merge --auto`, reasoning about it as *scheduling a merge already verified* rather than authorizing an unreviewed head.
The sync was content-free (no author changes), so it did not feel like a new head needing a new verdict.
However, pushing created a new HEAD commit ref that silently invalidated the prior clean verdict.
Auto-merge fires server-side as soon as CI passes, with no check of whether a review verdict has posted for the new HEAD.
A clean verdict for `54874be0` posted at 22:18:44Z and auto-merge fired at 22:20:29Z.
Had the auto-merge beaten the review, it would have merged a head no reviewer had seen.)

## The review JSON's `commit_sha` named the synthetic merge commit

(`Morrison-Lab/ai-config#2907` and `UCD-SERG/serodynamics#298`, 2026-09-01,
one session, two triggers.
On #2907, auto-reviewed on push, the review's JSON block said
`commit_sha: da51b7b1...` while its `Reviewed commit:` trailer said
`ce350638...`, and `ce350638` was the branch tip.
The JSON's SHA was resolved rather than assumed:

```bash
git fetch origin da51b7b141726693d4b2c5919108fc35867d9f32
git log -1 --format='%P%n%s' da51b7b141726693d4b2c5919108fc35867d9f32
#=> 10d438f43729722411448ee1cb09b4423c8f3cbb ce350638245ff07dbb1cd350010fa52ec4a89d55
#=> Merge ce350638245ff07dbb1cd350010fa52ec4a89d55 into 10d438f43729722411448ee1cb09b4423c8f3cbb
```

Two parents, the second being the tip: the synthetic merge commit at
`refs/pull/2907/merge`, which `actions/checkout` produces by default on a
`pull_request` event.
So the verdict genuinely covered `ce350638`, and a script comparing the JSON
field against `head.sha` would have called it stale.

On #298, dispatched by a `/review` comment through `workflow_dispatch`,
which checks out the PR head explicitly, the JSON and the trailer agreed on
`6b101d8a`.
The difference tracks the trigger, not the repository.

The PR recording this, `Morrison-Lab/ai-config#2911`, reproduced the shape
on itself and added one datum: its review's JSON gave only a seven-character
`a1081f5`, which `git fetch origin a1081f5` could not resolve, while the
trailer's `4059bf08` was the tip.
Whether `a1081f5` was the merge ref is therefore unconfirmed, and is recorded
as such; the trailer settled it either way.)

## A clean round that names a prior finding reads as not clean

(Morrison-Lab/ai-config#2906 and wai#174, 2026-09-01.
A round with `"verdict": "CLEAN"` and an empty findings array still failed
`check-pr-fully-clean.py`, because its prose said "the prior blocking
finding" in one case and carried a `### Findings (non-blocking)` heading in
the other.
That is the classifier working as designed: the prose scan runs before
`payload_is_clean`, and prose wins the contradiction (#2736).
The driver-side remedy is not to argue with the instrument or to hand-read
the round as clean.
Push the next code change, or the round's own follow-up, so a fresh round is
worded cleanly, and let the instrument read that one.
Only a round with no such phrase and no such heading exits 0.)

## A prose "Ready for merge" over a structured `NOT_CLEAN` payload

(`d-morrison/rme#1138`, review posted 2026-09-09T15:40:54Z.
The comment's "### Verdict" section read "**Ready for merge** --- ... no new
blocking issues were found; the remaining items above (subfile extraction,
`\ba`/`\ea` consistency, citation verification) are suggestions/nits, not
blockers", while the same comment's structured payload carried
`"verdict": "NOT_CLEAN"` with three entries in `findings`.
`scripts/check-pr-fully-clean.py` consumed the structured payload and
refused, per the payload-wins rule [`review-finding-surfaces.md`](review-finding-surfaces.md) settles
(ai-config#3054): a confirming occurrence, not a new failure mode.
What made it worth recording anyway is the driving session's own state going
in --- it had cached the *previous* round on this same head as "Ready for
merge with zero findings," so the new round's prose/payload disagreement read
as consistent with what was already believed, and stayed invisible until the
checker was run fresh against the current head.
The reviewer's own "suggestions/nits, not blockers" framing was also not the
bar to apply: [`strict-merge-policy`](strict-merge-policy.md) vetoes a merge over
any standing not-clean, nits included, regardless of the reviewer's own
blocking/non-blocking classification of its findings.)

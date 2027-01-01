"Fully clean" is the terminal state the ARDI review loop drives toward.
A GitHub PR is **fully clean** when **both** of these hold, verified via `python3 scripts/check-pr-fully-clean.py --quorum <number-of-reachable-providers> <pr-number>`.
For a GitLab MR, establish the same criteria from GitLab's current-head pipeline, review, and discussion APIs;
`check-pr-fully-clean.py` queries GitHub and cannot verify a GitLab MR.

**Active monitoring and polling are required after every push until fully clean.**
Reaching fully clean requires an active polling loop or scheduled wake mechanism after each push.
Do not pause passively or assume check runs and reviews will complete without polling.
Actively query the current head's CI/pipeline runs and review verdicts (`gh` for GitHub, `glab` for GitLab) until each round reaches a terminal state, re-arming the poll while work remains.

- **Do:** actively poll and re-arm monitoring after every push until CI and review reach a terminal state at the current head.
- **Don't:** stop polling while CI or reviews are in flight, or assume automated pipelines completed without querying the forge.

**A verdict counts only once it is posted on the PR and names the current head.**
A "Ready" in an agent's report, a session transcript or a local notebook is invisible to the checker and to everyone reading the PR.
On 2026-08-26, several cloud agents reported "Ready" that way with no matching comment on the PR ([ai-config#2336](https://github.com/Morrison-Lab/ai-config/issues/2336)).

- **Do:** before passing on an agent's "Ready", run the checker, and confirm that a comment or review on the PR names the live head commit.
- **Do:** when none does, post that agent's full report with its `Reviewed-Commit:` line, or request a new review.
- **Don't:** post a verdict for a head that the reviewer did not read.

**A PR/MR does not count as clean for MWC if there are reviews still running.**
Consensus clean verdicts across all active and dispatched reviewers are strictly required to merge.
If one reviewer (such as Claude Code Review) has reviewed a commit and reported clean,
but another review (such as GitHub Copilot, an in-progress review check run, or a pending review request) is still running,
the PR is not fully clean and cannot be merged under MWC.
Wait for every in-flight review to complete and evaluate its verdict.
A single clean verdict while another review is running does not authorize merge under MWC
(Morrison-Lab/ai-config#3570, citing #3469 where Claude reported clean while Copilot was still running and subsequently recommended changes).
Note that while `reviewRequests` catches pending requests when present,
`memories/gh-cli.md` documents that Copilot review requests frequently clear from `reviewRequests` upon worker pickup before review completion.
Therefore, in-flight review detection for automated reviewers like Copilot must not rely on `reviewRequests` alone;
it additionally relies on active check runs from the commit check-runs REST endpoint
(`commits/<sha>/check-runs`, since GraphQL `statusCheckRollup` drops `copilot-pull-request-reviewer` per `fully-clean.cases.md:79`),
persisting standing `NOT_CLEAN` review states from prior rounds across commits,
and requiring consensus clean verdicts at the current HEAD.

- **Do:** wait for all in-flight reviews (check runs in progress, pending review requests) to finish and verify what each review says before declaring fully clean or merging under MWC.
- **Do:** read every annotation on the current head, warnings and notices included, even on a run that concluded `success` (Ezra, 2026-11-02, ai-config#4892).
  List runs with `output.annotations_count > 0`, read each through `check-runs/<id>/annotations`, and fix it or state in the PR why it is a false positive.
  `check-pr-fully-clean.py` fails until you rerun it with `--annotations-read <id>[,<id>...]` (or `all`, after reading every run the checker listed;
  GitHub puts a platform notice on every Actions job, so the checker cannot tell a notice you can ignore from a warning you cannot).
- **Do:** before that rerun, post a PR comment beginning `Annotation dispositions for head <sha7>:` that names each warning or failure annotation as fixed or as a false positive, with the reason, and may group routine notices (Ezra, 2026-11-12, ai-config#4893).
  The checker fails while runs are marked read and no such comment, newer than the head commit, names the head.
- **Do:** each time you check annotations, ask whether any finding that does not fail CI today should fail it (Ezra, 2026-12-31: "when you check annotations, ask yourself if any should fail CI that don't currently").
  Look at what CI let pass: a warning or notice in a repository with no annotation gate, one the gate allows, and a warn-only report in a log, job summary or PR comment.
  Answer on a `Should fail CI:` line, at the start of a line, in the disposition comment, which the checker requires, or in your report when you owe no comment.
  For each one that should, make CI fail on it, in a separate infrastructure PR, or file the issue when the fix is too large for this turn.
  Name the finding or write `none`, and leave out the words yes and allow:
  `hooks/block-redo-denied-write-via-other-tool.py` denies the retry of a refused gate comment that holds them.
- **Do:** pass `--annotations-base auto` (or a base sha) when the base tip already carries most of the head's annotations, as Morrison-Lab/gha PRs do from their selftest negative controls (on [gha#2564](https://github.com/Morrison-Lab/gha/pull/2564), 2026-12-21, 654 of 660 warnings and failures matched the base;
  Ezra's `daytb`, [ai-config#6972](https://github.com/Morrison-Lab/ai-config/issues/6972)).
  The checker compares warnings and failures per check-run name, pooling same-name runs, with `diff-annotations-vs-base.py`'s reader and normalizers.
  It sets aside each run whose name carries at least one warning or failure, all of which appear on the base.
  Those runs need no `--annotations-read` and no disposition, and a NOTE line gives their count.
  While the base tip's own checks still run, `auto` compares with the merge base instead, and the NOTE names it
  (on [gha#3327](https://github.com/Morrison-Lab/gha/pull/3327), 2026-12-31, 171 of 179 runs matched it; [ai-config#7887](https://github.com/Morrison-Lab/ai-config/issues/7887)).
  That also sets aside an annotation that the base branch has fixed since, which is not the PR's to fix.
  A notice-only run is not compared and still needs reading.
  Any disposition comment you still owe names only the runs that were not set aside.
  The comparison needs every other run on both commits finished, or on the head and the merge base with `auto`;
  until then it says so and counts every run.
  A base-identical annotation on a real file is still a defect on `main`, so file it in the repo rather than in each PR's comment.
- **Do:** fix, in the same PR or one it stacks on, any warning a warn-only check newly raises at the head, such as a slide that gha's `check-slide-overflow` now finds over its limit, and do the follow-up work you can do now rather than filing it (coordinator correction, 2026-12-17, [mcs#395](https://github.com/Morrison-Lab/mcs/pull/395)).
- **Don't:** call a PR fully clean, or hand over its merge line, while it newly breaks a warn-only check, even when every check concluded `success`, or file the fix as a follow-up issue you could close this turn ([mcs#396](https://github.com/Morrison-Lab/mcs/issues/396) and [mcs#397](https://github.com/Morrison-Lab/mcs/issues/397) were filed that way and then done in mcs#395).

Take the verdict from the checker, and answer each annotation:

- **Do:** run `python3 scripts/check-pr-fully-clean.py <pr> -R <owner/repo>` in a cloud session too, and take its exit status as the verdict (Ezra, 2026-11-19, ai-config#4830).
  Slip, 2026-11-19, lds project: a thread called [lds#2858](https://github.com/Morrison-Lab/lds/pull/2858) "clean on its current head" from a Clean review comment and MCP `get_check_runs`, believing the checker cannot run in cloud.
  The checker exited 1 on that head, because `build / build` was still queued.
  The belief was wrong: when GraphQL is blocked the checker falls back to the CCR `review_threads` REST route by itself and gives a verdict.
- **Do:** in cloud, read annotations with `ALLOW_BASH_OVER_MCP=1 gh api repos/<owner>/<repo>/check-runs/<id>/annotations`, since the GitHub MCP server has no annotation reader.
- **Don't:** call a PR clean from a Clean review comment plus MCP `get_check_runs`, which sees neither a queued build nor an unread annotation.
- **Don't:** judge a warning a false positive and merge with the reason written nowhere, as mds#770 did: `--annotations-read` is only your word that you read it.
- **Don't:** give a true-positive warning a third disposition such as "deferred to the maintainer" or "warn-only, the job still passes".
  The only dispositions are fixed and false positive, so fix it (Ezra, 2026-12-17, on cie#98's `check-def-wiktionary` warnings: "why are you ignoring these annotations?").
  A check's warn-only default says the job may pass while you fix it, not that the finding is optional.

Compare two commits' annotations with the script, not by a total:

- **Do:** when you compare a head's annotations with the base branch's tip, run `scripts/diff-annotations-vs-base.py --repo <owner/repo> --base <sha> --head <sha>` (ai-config#5281).
  It reads every page of check runs and annotations on both commits, compares per check-run name after normalizing temp paths, shas, run ids and durations, exits 1 on any difference you have not traced and named with `--explained <run name>`, and exits 2 until every run on both commits has finished.
- **Don't:** report a bare annotation total, or a total from the first page of `commits/<sha>/check-runs`, as evidence that a head adds nothing (gha#1825 counted 174 against 168 that way, but over every page both had 249).

Replace a reviewer that cannot review:

- **Do:** substitute a reviewer that is out of quota (Ezra, 2026-11-07, ai-config#5064).
  A Clean verdict on the live head from another reviewer (agy or Claude) fills its slot, so being out of quota is never, by itself, grounds to ask for a manual waiver.
  Argon's quota is not agy's: Gemini 3.8 Flash has its own (Ezra, 2026-11-11, ai-config#5291),
  so an Argon `RESOURCE_EXHAUSTED` means rerunning the agy review on Flash, not marking agy out of quota.
  Rerun the checker with `--reviewer-out-of-quota <name>` (for example `copilot`):
  the quota-blocked reviewer's stale not-clean verdict then stops vetoing and a NOTE names the substitute,
  but its not-clean verdict on the live head itself still vetoes.
  Such a run also needs a clean adversarial self-review of the exact head posted on the PR by a maintainer (Ezra, 2026-12-16, ai-config#5959).
  Post the adversarial-reviewer subagent's report under a title that opens with `Adversarial review`, such as `## Adversarial review at <sha8>`, with Summary and Findings headings, the line `### Verdict: Ready for merge` (a bare `clean` under the heading reads as no verdict, [ai-config#6878](https://github.com/Morrison-Lab/ai-config/issues/6878)), `Reviewed-Commit: <full 40-hex head sha>` and the agent disclosure footer.
  The latest adversarial self-review of the head decides, and any later review of the head titled Claude, Self-, Independent or Adversarial review that is not clean cancels the waiver.
  Without a clean one the checker reports NOT fully clean.
  The merge hook credits a Bash run's FULLY CLEAN line only beside the checker's `out-of-quota waiver` confirmation line;
  a relayed line carries no flags to read, which stays open in ai-config#5959.
- **Don't:** merge on a run with `--quorum 0` or `--from-json` (Ezra, 2026-12-16, ai-config#5959).
  The checker fails closed on a quorum below 1, and under `--from-json` it scores a payload the caller supplied, so its pass line there says it is not merge evidence.
  The merge hook refuses both flags as well, in case an older checker copy ran.

Count every reviewer's verdict:

- **Do:** require consensus clean verdicts across all reviewers evaluating the current head.
- **Don't:** declare a PR clean or merge under MWC when one reviewer has posted clean but another review is still in flight.
- **Don't:** assume an empty `reviewRequests` list means a bot review has completed ---
  inspect check runs and review bodies instead.

**The GitHub MCP `get_check_runs` returns 30 runs per page even when `total_count` is larger.**
A merge or an "all checks green" claim based on page 1 covers 30 of however many runs exist
(Morrison-Lab/ai-config#4619, from Morrison-Lab/gha#1102, where page 1 held 30 of 101).
The count rule under "A paginated sweep with an inconsistent page size" below applies in full;
this adds the tool's page size.
`scripts/check-pr-fully-clean.py` and `scripts/build-pr-payload.py` already page the REST endpoint, so this binds reads made by hand through MCP.

- **Do:** call `get_check_runs` with `perPage: 30` and `page: 2, 3, ...` until the number listed equals `total_count`, confirm none is pending or failed, and state the counted total in the report.
- **Don't:** use `perPage: 100` (page 2 came back empty), and don't merge or report green from a partial listing.

**A red `annotation-gate` check reads annotation messages and never PR comments.**
A dispositions comment therefore satisfies `check-pr-fully-clean.py` and leaves the check red ([ai-config#5643](https://github.com/Morrison-Lab/ai-config/issues/5643)).

- **Do:** clear it with the pragma or the fix that the annotation's own message offers, or with an allow pattern in the caller's gate configuration.
- **Don't:** re-run the annotated job, or post another dispositions comment, to turn it green.
  On [sds#619](https://github.com/Morrison-Lab/sds/pull/619) both left it red until the page carried the `<!-- no-figure: reason -->` pragma.

**A forge's `mergeable` result is an integration-state signal, not a review verdict.**
It can be true while a reviewer has left resolvable findings open.
Do not report a PR/MR fully clean, ready to merge, or merge it until the review thread sweep is also clear.

- **Do:** for a GitLab MR, page through `projects/<project>/merge_requests/<iid>/notes` and confirm that every resolvable, actionable `DiffNote` is resolved before reporting it fully clean.
  The notes endpoint is authoritative because it can expose unresolved diff notes absent from a discussion-level sweep;
  use `discussions` to resolve the thread after finding it.
- **Do:** for a GitLab MR, obtain the current head SHA and page through every pipeline on that SHA;
  confirm each has completed successfully or was skipped.
- **Do:** accept a GitLab review verdict as current-head evidence only when its body names that SHA or its diff discussion has `position.head_sha` equal to it;
  then read every review note's full body for a clean verdict.
- **Do:** re-read the GitLab MR head SHA immediately before reporting fully clean;
  when it changed during the sweep, restart the pipeline, review, and discussion checks against the new head.
- **Do:** state an MR is *mergeable but not fully clean* when CI and merge status are green but an actionable review thread remains open.
- **Don't:** treat GitLab's `detailed_merge_status: mergeable` as a substitute for a current clean review verdict and resolved discussion threads.
- **Don't:** treat an unresolved clean final verdict as an actionable finding;
  GitLab can mark that all-clear note resolvable too.
- **Don't:** treat a resolved GitLab discussion sweep as a clean current-head review;
  findings can appear in an overall review note without a resolvable discussion.
- **Don't:** let an earlier review's green pipeline or later code push erase an unresolved finding without a reviewer-confirmed clean round.

**Finding a cause for an aggregate rollup signal is not finding all of its causes, and a satisfied explanation is what stops you looking for a second one.**
`mergeable_state: unstable` (GitHub) or a comparable aggregate integration
signal is a single value computed from several independent inputs --- a
pending status check, a stale branch, an unresolved review, more than one
provider's own required-checks list.
Chasing it down to one genuine, checkable cause (a pending third-party
status, say) explains the value completely from the inside: the signal was
`unstable`, a cause was found, the cause was real, and the reasoning closes.
Nothing about that chain tests whether it was the *only* input, because a
rollup does not report which of its several inputs are currently non-passing,
only that at least one is.

- **Do:** after explaining an aggregate signal with one confirmed cause, ask
  what else the same rollup can mean before treating it as accounted for ---
  and re-derive the rollup once the confirmed cause clears, rather than
  reading its earlier `unstable` reading as now resolved.
- **Don't:** read "I found a cause for this and it checks out" as "I found
  the cause" for a value that is, by construction, an aggregate of several
  independent signals.

(Morrison-Lab/ai-config#3084, 2026-09-03: `mergeable_state: unstable` was
chased to a pending `jules/review` commit status, which was real and
correctly diagnosed.
When that status cleared, `unstable` was treated as explained and the PR was
merged.
A Copilot formal review carrying a real, unaddressed finding --- posted to
the PR's `reviews` list, not as an inline thread --- had submitted on the
exact head that merged, 4 minutes 47 seconds earlier, and was never read: the
pre-merge check called `get_review_comments` for threads, never `get_reviews`
for the formal review itself, and two of those threads being resolved read as
the review question settled.
The defect reached `main` and needed a follow-up PR.)

**The rollup trap above has an earlier form:
naming a cause the signal never confirmed, and reporting that to a human.**
The trap above needs a real, checked cause before it closes.
This one needs none.
[`metacognitive-instruments`](metacognitive-instruments.md)'s "Read the artifact that failed, not the one beside it" and [`metacognitive-monitoring`](metacognitive-monitoring.md)'s "A story that fits the evidence is not a finding" own the mechanism and the remedy:
proximity is not evidence,
and a cause no experiment discriminates is reported as not established rather than as the likeliest candidate.
One thing here is local to a rollup.
`mergeable_state: blocked` reports that at least one input is non-passing and never which,
so every input you can see is equally available as an explanation,
and the field can neither confirm nor refute whichever one you pick.

The other is who acts on it.
`blocked` prompts a re-check, which costs a query.
`blocked waiting for your approval` sends a person to approve something that needed no approval,
and they cannot tell from the message that the cause was inferred rather than derived.

- **Do:** name the field a reported cause came from --- `statusCheckRollup`, `reviewDecision`, the branch-protection endpoint --- none of which is `mergeable_state`.
- **Don't:** put an underived cause in a sentence someone else will act on;
  `blocked, cause not yet derived` costs them a query, where a wrong cause costs them an action.

(Measured 2026-09-03 on ai-config#3115:
a fresh reading of the PR's `mergeable_state` field returned `blocked` while every review sat at `COMMENTED` rather than `APPROVED`,
and that was reported to the user as branch protection holding the PR for a human approving review.
Nothing in the field said so.
Re-queried about an hour later, with no push and no approval between,
it returned `clean` and the PR merged on the standing grant.
Which input was non-passing at the first reading was never derived.
The record establishes only that nothing in the field confirmed the reported cause, which is all the argument needs.)

**In a remote/web session the instrument still runs, and hand-checking the
axes in its place is not acceptable** (user directive, 2026-08-29,
ai-config#2441).
Those sessions have no `gh` CLI, and an MCP tool cannot be called from inside
a Python subprocess, so the split is that the **agent** retrieves and the
**script** judges: gather the PR's state via MCP, write it to a file, and pass
`--from-json <file>`.

Build that file with the repo's own builder rather than by hand:

```bash
python3 scripts/build-pr-payload.py OWNER/REPO N out.json
python3 scripts/check-pr-fully-clean.py N -R OWNER/REPO --from-json out.json
```

In a cloud container (`CLAUDE_CODE_REMOTE=true` with `GITHUB_TOKEN` or `GH_TOKEN` set) the checker does both steps itself when given `-R`: `python3 scripts/check-pr-fully-clean.py N -R OWNER/REPO` is the whole command.
Any thread can run it, so a checker run needs no Remote Control hop to another machine.
Use that `-R` form for a merge: a run with `--from-json` reports status but never counts toward a merge (Ezra, 2026-12-16, ai-config#5959).

`scripts/build-pr-payload.py` (ai-config#2908) assembles the whole payload
from plain REST, which a remote session's proxy does reach even where its
GraphQL surface is pinned.
The table below documents the payload's shape so the builder can be checked
and extended, and is the fallback when the builder itself cannot run;
it is not an instruction to transcribe MCP output by hand.
A session that did transcribe it by hand had the transcribing commands
denied three times and reported the gate as blocked for hours, while the
one-line builder was named in the instrument's own `--help`
(ai-config#2938).

| Payload key | Gather with | Notes |
| :--- | :--- | :--- |
| `repo` | the `OWNER/REPO` under check | Or pass `-R` instead. |
| `pr` | `pull_request_read` (`get`, `get_reviews`, `get_comments`) | See the field list below. |
| `check_runs` | `pull_request_read` (`get_check_runs`) | Bare list or the REST `{"check_runs": [...]}` envelope. |
| `actions_runs` | `actions_get` (`get_workflow_run`), keyed by run id; `build-pr-payload.py` fills it from each check run's run id ([#1697](https://github.com/Morrison-Lab/ai-config/issues/1697)) | Omitting it changes verdicts --- see below. |
| `review_threads` | GraphQL `reviewThreads(first:100)` or `pull_request_read` | Required by `check-pr-fully-clean.py` (ai-config#3586). List of thread objects or `{"nodes": [...]}` envelope. |

`pr` needs `headRefOid`, `headRefName`, `state`, `reviewDecision`,
`commits[].committedDate`, and `reviewRequests` (for in-flight review tracking, ai-config#3570),
plus two nested shapes the scan reads directly:
each entry of `reviews[]` needs `state`, `submittedAt`, `body`,
`commit.oid`, `author.login`, and `authorAssociation`, and each entry of
`comments[]` needs `body`, `author.login`, `createdAt`, `updatedAt`, and
`authorAssociation`.
Without `updatedAt`, a slide-overflow or PDF-margin report counts as unanswered ([#7716](https://github.com/Morrison-Lab/ai-config/issues/7716)).
`commit.oid` is the exact-SHA gate, and `submittedAt`/`createdAt` order the
latest-verdict selection, so a payload omitting them is accepted and scored on
weaker evidence.

`review_threads` entries require `id`, `path`, and `line`,
plus resolution flags `isResolved` (or `is_resolved`) and `isOutdated` (or `is_outdated`).
Unresolved live threads block clean status;
unresolved outdated threads emit a non-blocking `NOTE:`.
An absent `review_threads` key exits 2 rather than assuming zero unresolved threads,
so a data gap never launders into a clean verdict.

The field names are `gh pr view --json`'s rather than the MCP tool's, so a
small mapping is needed --- `head.sha` becomes `headRefOid`, and an author
becomes `{"author": {"login": ...}}`.
That mapping is the agent's job precisely because it is the part that differs
between session kinds.

**Page through `pull_request_read`.**
It caps at 100 per page, and a truncated `comments[]` is indistinguishable
from a complete one --- so dropping a later standing not-clean yields a
**false clean**, which is the one error this instrument exists to prevent.

**`actions_runs` is optional but not inert.**
Omitting it disables the ai-config#2277 suppression of a `cancelled` run
superseded by a later success, disables the same suppression of a `failure`
run superseded by a later run's success (ai-config#3343; same job name,
workflow file and `event`, ordered by run id, with `completed_at` breaking a
tie within one run; a missing event, run id or timestamp fails closed), and
disables run-based attribution of a verdict whose comment cites its run URL
rather than a SHA.
Two trade-offs are accepted on purpose.
An old run that re-fails after a newer run passed stays suppressed, because
re-running a stale job is how a gate gets stuck red (macros#143); a newer
not-clean review verdict still blocks through the verdict scan.
Two same-named jobs in one run attempt cannot be told apart from the check
run's URL, so one can excuse the other only when its `completed_at` is later.
The suppression covers every conclusion other than `success`, `neutral` and
`skipped`: `timed_out`, `action_required`, `startup_failure` and `stale` as
well as `failure` and `cancelled`.
Each omission pushes toward a false **not**-clean, which is the safe direction
--- but if a PR reads not-clean for a reason you cannot see in its checks or
reviews, gather this key before concluding anything.
Never add entries until the verdict flips: that is tuning the instrument to
agree with you.

**Unusable payload data exits 2, never 1.**
Exit 1 is the script's real not-clean verdict, so a data problem reported as
exit 1 would be indistinguishable from a finding about the PR.
That covers a missing or wrong-typed top-level key, a `pr` missing
`headRefOid`, malformed JSON, and --- while `--from-json` is active --- any
other exception, since none of them can be a statement about the PR.
A live read that GitHub refuses, such as a 403 on check runs, exits 2 as well and says `Not verifiable` (ai-config#6810).
When the refusal is a rate limit, the checker first waits and tries again, for up to three minutes of waiting in all, and then reports the hourly quota beside the error (ai-config#7926).

- **Do:** treat exit 2 as no verdict, and read the pull request's `state` and `merged_at` again after any wait, before trying to merge.
- **Don't:** take a healthy `rate_limit` count as proof that reads will succeed, since GitHub also limits how fast an account may ask.

Note what the rationale is *not*: an absent `check_runs` read as `[]` does not
score clean.
`check_ci_runs` already reports "No check runs found" and returns not-clean.
Refusing absent data is still right, because substituting an empty value would
manufacture a *finding bullet* out of missing data, which is worse than a
crash rather than better.

Extended rationale --- the mechanism, evidence, and argument behind
each rule below --- lives in
[`fully-clean.rationale.md`](fully-clean.rationale.md),
moved out of the auto-loaded context.
Each rule here keeps its statement and its Do/Don't pair;
read the companion when the reasoning or the evidence is the question.

Worked-example case records for the rules below live in
[`fully-clean.cases.md`](fully-clean.cases.md), moved out of the auto-loaded context.

1. **All CI workflows and check runs are green AND completed.** Every workflow and check run passes --- not just the required checks and not just the review job.

   **`status` itself can be stale, so never infer a job's *duration* from it.**

   - **Do:** read elapsed time from log timestamps whenever the length of a
     run is the thing being judged.
   - **Don't:** conclude a job is still running, or has passed some duration
     threshold, from `in_progress` plus the wall clock.

   **When you are waiting for a job rather than timing one, poll its step list
   instead of its status --- the steps are not subject to the same lag.**

   - **Do:** poll `actions/jobs/<id>`'s `steps[]` when waiting on a specific
     job, and treat its terminal step completing as the signal.
   - **Do:** report which step the job is on, so a stalled job is
     distinguishable from a slow one.
   - **Don't:** poll a check run's `status` in a loop and read repeated
     `in_progress` as evidence the job is still working.

   See [`fully-clean.cases.md`](fully-clean.cases.md),
   "Poll a job's step list, not its check-run status".

   **A `BlobNotFound` / HTTP 404 on the job-log fetch means the job has not completed, not that it has hung.**

   - **Do:** read a 404 / `BlobNotFound` on the job-log endpoint as "the job has not finished", and wait for completion (or read the live UI log) before judging its outcome.
   - **Do:** take a job's real state from its `status`/`conclusion`, since the same 404 covers a still-running job and a completed-with-no-logs one.
   - **Don't:** read a 404 on the log fetch as positive evidence of a hang or a stall --- it is the opposite, evidence the job is still running.
   - **Don't:** file an issue reporting a review job as hung or "no verdict produced" while its log fetch still 404s and its status is `in_progress`.
   - **Don't:** run the rule backwards: a log URL being **served** is not evidence the job completed.
     The blob can exist mid-run, so a successful log fetch and a still-running job coexist.
     Completion comes from `status`/`conclusion` alone, in both directions.

   **A hung check is a distinct state from a crashed one, and the step list is what tells them apart.**
   `status`/`conclusion` look identical for both --- empty and `in_progress` either way --- so the remedies above for a *finished* check that misled you do not apply here: there is no failure yet to `rerun_failed_jobs`, and a fast-crash signature has nothing to match against a job that has not crashed.
   Read the step list instead: which step is `in_progress`, and for how long relative to that step's usual duration.
   A retry step stuck for tens of minutes where its sibling attempt finished in under a minute is a hang, not a slow-but-normal run.

   - **Do:** read the job's step list when a check runs unusually long, and name which step is hung and for how long.
   - **Do:** state a hung check as a tooling status when another reviewer has already given a verdict at the same head, rather than either declaring clean or chasing it as a finding.
   - **Don't:** try to re-run an `in_progress` job, or apply a fast-crash remedy to a hang --- neither condition has fired yet.
   - **Don't:** infer from `status: in_progress` alone that the check is merely slow;
     read the step list before concluding either way.

   See [`current-head.cases.md`](current-head.cases.md), "A hung retry step, not a crashed one".

   **`gh pr checks` is not a complete enumeration of a head's check runs, so
   read the commit check-runs endpoint before deciding that everything has
   finished.**
   GraphQL `statusCheckRollup` is the same kind of short surface for a
   *progress* report --- not enough for a terminal "fully clean" /
   "ready to merge" claim.
   That claim needs `scripts/check-pr-fully-clean.py`
   (ai-config#2277, 2026-08-26).

   **`--paginate` is load-bearing, not tidiness.**

   **The endpoint covers check runs only, so a repo that still uses legacy
   commit statuses needs a second query.**

   **Why the two surfaces disagree is unexplained, so do not assert a
   mechanism for it.**

   **`commits/<sha>/status` reports the combined state of an EMPTY status set
   as `pending`, not `success` or absence --- so a gate that tests the rollup
   `state` alone reads every PR with no legacy commit statuses as not-clean,
   which is most PRs in a repo that has none configured.**
   The condition has to be on the members, not the rollup: `total_count == 0`
   means no commit statuses exist, which is the ordinary case and not a
   blocker, while `total_count > 0` with any member `pending` or `failure` is
   genuinely not-clean --- name the offending `context` when it is.
   The same `pending` state means opposite things depending on `total_count`
   alone: `state: pending, total_count: 0, statuses: []` is silence, and
   `state: pending, total_count: 1, jules/review -- "Jules is reviewing..."`
   is a real in-flight reviewer.

   - **Do:** take the check-run half of criterion 1 from the paginated
     check-runs endpoint, and add `commits/<sha>/status` where the repo uses
     commit statuses, rather than treating either query as sufficient alone.
   - **Do:** branch on `total_count`, not on the combined `state` alone, when
     reading `commits/<sha>/status` --- an empty set reports `pending` and is
     not a finding.
   - **Do:** report both counts when the endpoint and the rollup disagree, so
     the gap stays visible to whoever reads the status next.
   - **Do:** re-derive check state from that endpoint on the PR's current
     head when a completion notification wakes you, having first compared
     the wake's own `head_sha` against that head.
   - **Don't:** read `0 pending` from `gh pr checks` as evidence that nothing
     is still running.
   - **Don't:** drop `--paginate` --- an unfinished run on page 2 returns the
     same empty result as a finished head.
   - **Don't:** offer a reason for the omission --- none was established.
   - **Don't:** read a wake reporting check suites finished as an all-clear
     --- [`ardi`](ardi.md)'s superseded-head case is a **red** wake inviting
     a needless fix, and this is its **green**-sounding mirror, inviting a
     needless merge.
   - **Don't:** treat an empty `commits/<sha>/status` response's `pending`
     state as a finding --- the check has to read `total_count`, not the
     rollup, or the ordinary case (no commit statuses at all) reads as
     blocking on every PR.

   (Morrison-Lab/ai-config#3106, 2026-09-03: the issue's own suggested fix
   proposed treating a `pending` combined state as not-clean, then a
   follow-up comment on that same issue caught that the suggestion would
   misfire on most PRs, an hour after it was written --- the rollup-versus-
   population bug this section already warns about, reintroduced into the
   proposed fix for it.)

   **A paginated sweep with an inconsistent page size silently skips items, and every response still reads as complete coverage.**
   `--paginate` above is the CLI answer;
   the same failure reaches a manual REST/GraphQL sweep (an MCP tool taking explicit `page`/`perPage` arguments, say) when the page size changes partway through --- `page: N` is relative to whatever size was last requested, so changing it mid-sweep silently renumbers what "page 2" means, and a page fetched at the wrong offset that way returns real, green data with nothing in the response flagging the gap.
   Both API surfaces hand you the check for free (`total_count` on REST, `pageInfo.hasNextPage`/`endCursor` on GraphQL), so this is a count to assert, not a judgment call.

   - **Do:** hold the page size constant across a paginated sweep, and assert items seen equals `total_count` before drawing a conclusion from it.
   - **Do:** prefer cursor pagination (`after`/`endCursor`) where offered, since a cursor cannot be invalidated by a page-size change.
   - **Don't:** change the page size between pages of the same sweep.
   - **Don't:** treat "every item I looked at was green" as "every item is green" without the count check --- the same mistake made while sweeping review threads (below) is worse, since a skipped range there means an unresolved thread reads as a clean PR.

   See [`fully-clean.cases.md`](fully-clean.cases.md), "A paginated sweep with inconsistent page size skipped 8 of 30 items and read as complete".

   See [`current-head.cases.md`](current-head.cases.md),
   "A `check_suite.completed` wake at a superseded head".

   **A polling loop needs the same negative control a sweep does, because an
   EMPTY check list satisfies "nothing is pending" exactly as well as a
   finished one.**
   The rules above that concern the check list each found one that came back
   **short**; this is the case where it comes back **empty**, which none of
   them reaches.
   "Not yet started" and "finished successfully" produce an identical reading,
   which is [`fail-fast`](../principles/fail-fast.md)'s
   pass-path-equals-failure-path shape failing in the dangerous direction ---
   it reports a PR ready.
   [`batch-merge-and-resolve`](batch-merge-and-resolve.md) states the
   governing rule for a **sweep**, and a sweep and a poll do not resemble each
   other from the inside --- one feels like a measurement, the other like
   waiting --- so that rule loads and matches nothing here.

   A non-empty population is necessary and **not sufficient**, because the
   population grows while the poll runs.
   Measured on the corrected run: the total went 13, then 16, 17, 18 across
   two minutes, as later workflows registered their checks.
   So a threshold only rules out the empty case, and a poller that happened to
   observe zero pending at total 13 would have exited before five further
   checks existed.
   Require the terminal reading to repeat --- zero pending **and** an
   unchanged total across two consecutive polls --- and print the total each
   tick, so growth is visible rather than inferred.

   - **Do:** require a non-empty population before reading zero-pending as
     done, and report how many check runs were examined.
   - **Do:** confirm the total is unchanged since the previous poll, since the
     population grows as workflows register.
   - **Don't:** arm a poller assuming the push already created the checks ---
     a draft-to-ready transition creates them on a separate event, so a
     poller armed at push time can run entirely inside a zero-check window.
   - **Don't:** treat a single zero-pending reading as terminal, however large
     the population was when you took it.

   See [`current-head.cases.md`](current-head.cases.md),
   "A poller exited on an empty check list".

   **The population also grows LATE, from a job PASSING rather than from
   registration lag, so a total that has been stable for many polls is not
   evidence the set is final.**
   The paragraph above measured growth in the two minutes after a push, as
   workflows registered --- 13 to 18 across t=150s to t=270s --- and that
   shape invites reading the growth window as bounded by the push.
   It is not.
   A job gated on `needs:` creates its checks only when its dependency
   **completes**, so a green job is a cause of new checks rather than one
   fewer thing to wait for.

   That inverts what a stable total means.
   Under registration lag a stable total is at least weak evidence the set
   has settled, because registration is contiguous with the push and then
   stops.
   Under a gated successor the total is stable *because* the spawning job has
   not finished, so the stretch that looks most settled is the one
   immediately preceding the growth.

   The two-poll rule above held in the case below, and for a reason that does
   not generalize: the spawning job sat inside the polled set and was itself
   pending, so no poll could have read zero.
   A spawner outside that set --- a job in another workflow, a
   `workflow_run` trigger --- leaves the guard nothing to see.
   So the reading that licenses a merge is one taken **at the merge
   decision**, not a count carried forward, however many polls agreed on it.

   - **Do:** re-read the check list at the moment of the merge decision, and
     compare its total against the one the earlier polls agreed on.
   - **Do:** read a job completing as a reason to expect new checks.
   - **Don't:** read a long-stable total as evidence the set is final --- the
     stable stretch is where a gated successor is still waiting to appear.
   - **Don't:** generalize the two-poll rule's success here; it depended on
     the spawner sitting inside the polled set.

   See [`current-head.cases.md`](current-head.cases.md),
   "A passing job spawned three more checks".

   **A bot comment on the PR is not evidence that the job posting it has
   finished, because a step writes that comment partway through the job.**
   A preview-deployment comment, a coverage report, a benchmark table: each
   is emitted mid-job, so its existence establishes that one step ran and
   says nothing about the steps after it.
   One job can post two such comments, minutes apart, and finish after both.

   It is the comment rather than the check row that gets read this way for a
   structural reason: the comment is the most visible thing the job produces
   and it lands in the thread already open, while the check list has to be
   fetched.
   [`efficient-pr-babysitting`](efficient-pr-babysitting.md) compounds that by
   telling you to work from CI's own report rather than re-deriving it, which
   is right about the comment's **content** and silent about its **timing** ---
   so trusting the content makes the timing inference feel already licensed.
   This is
   [`verify-the-right-artifact`](verify-the-right-artifact.md)'s
   neighbour-for-the-target shape: a real artifact of the right job, read for
   a property it does not carry.

   - **Do:** take job completion from the check list, and read a bot comment
     only for what it measured.
   - **Don't:** date a job's completion from a comment that job posted.

   See [`current-head.cases.md`](current-head.cases.md),
   "A preview comment read as a finished docs job".

   **A check-run NAME is not unique across workflows, so a name alone does not
   identify which check passed.**
   Two workflows in one repo can each define a job with the same name, and
   `gh pr checks` prints the bare name with no workflow attached --- so a
   passing row can belong to a workflow you were not asking about.
   The ambiguity is invisible in the output, which is what makes it dangerous:
   nothing in a duplicated name looks different from a unique one, so no
   prompt to check ever arrives.

   Resolve it from the run behind the check rather than from the name:

   ```bash
   gh api "repos/<owner>/<repo>/commits/<sha>/check-runs" --paginate \
     --jq '.check_runs[] | select(.name == "<name>") | .html_url'
   gh run view <run-id> -R <owner>/<repo> --json workflowName --jq .workflowName
   ```

   Cross-check against the workflow's own job list too.
   A matrix leg gated on `needs:` may not have started at all, so its absence
   from a run's jobs contradicts any same-named row reported as passing.

   `check-pr-fully-clean.py` annotates a duplicated name with the run URL only
   on the lines it actually reports --- a run still pending, or one that
   finished badly.
   A **passing** duplicated name produces no line at all, so it is never
   annotated, and the manual lookup above is the only thing that resolves it.
   That is precisely the case this section was written from: the passing row
   belonged to the wrong workflow, and nothing in the script's output would
   have said so.

   - **Do:** take the workflow from the check run's own URL before attributing
     a pass or a failure.
   - **Don't:** read a job name as identifying a workflow --- it identifies a
     job, and two workflows may define the same one.

   (Measured 2026-08-21 on `ucdavis/bcs`: `ubuntu-latest (release)` exists in
   both `R-CMD-check.yaml` and `check-readme`.
   On a PR fixing an `R CMD check` failure, the passing row was
   `check-readme`, while `R-CMD-check.yaml`'s matrix legs had not started ---
   they are gated on `needs: [matrix, update-snapshots]`.
   Reporting the regression fixed on that row would have cited an unrelated
   workflow.)

   **Every subsection above explains a per-PR failure in reading the check
   state --- a short or empty list, a lagging status surface, an ambiguous
   name --- and a platform outage produces the same shape for a reason none
   of them can reach.**

   **A job's conclusion is set by whichever step failed, which need not be the step whose verdict you read.**
   Most rules above concern an enumeration that came back incomplete.
   This one's enumeration is complete and terminal, and the answer you read came from the wrong member of it.
   A workflow can carry a guard step that decides what a run *meant* --- a review guard classifying an outcome, a summarizer, a status resolver --- and that step can conclude "this is fine", write its output, and end `success`, while the job is red because an earlier step failed without `continue-on-error`.
   Reading the guard's own log line then reports the opposite of the check.
   So when a red job's log carries a green verdict, do not treat it as a contradiction to explain: enumerate the steps and find the one whose conclusion is `failure`.
   The same reading also settles what to do next: whether a fix to the classifier can clear the check at all, since a classifier the job does not consult is fixable without changing anything the reader sees.

   - **Do:** identify the failing *step* before diagnosing a failing job, rather than reasoning from whichever step's output you happened to read.
   - **Do:** treat a green guard step beside a red job as evidence about the wiring, since the two were decided by different steps.
   - **Don't:** read a guard step's own log line as the job's verdict --- the two are decided by different steps, so agreeing is a coincidence rather than a confirmation.
   - **Don't:** claim a fix to a classifier clears a check until you have confirmed the job's conclusion actually depends on that classifier.

   See [`fully-clean.cases.md`](fully-clean.cases.md), "A green guard step beside a red job".

   **One SHA can carry two check runs of the same name, from the same workflow, with opposite conclusions --- because a workflow gated on a base-ref diff runs VACUOUSLY on `push` and meaningfully on `pull_request`.**
   The subsection above covers a green step inside a red job.
   This is the mirror at the run level, and it is worse, because nothing about the green one looks partial: it reports the same check name, it completed, and it passed.

   The mechanism is a workflow that needs a base to diff against.
   `check-new-line-breaks.yml` passed `base-ref` only when `github.event_name == 'pull_request'`, so the `push`-triggered run of the identical workflow had no base, examined zero added lines, and passed having measured nothing.
   In this repository the `new-line-breaks` job in `validate.yml` is now gated with `if: github.event_name == 'pull_request'` ([ai-config#1730](https://github.com/Morrison-Lab/ai-config/issues/1730)),
   so its push run reports `skipped` rather than `success`.
   That closes the missing-base push case only:
   a `pull_request` run can still skip with the same warning when the diff cannot be computed,
   so read the job log before trusting a green run whose base could have been unreachable.
   The rest of this subsection still governs any workflow of this shape that lacks the guard.
   Both runs attach to the same commit, so `gh pr checks` prints two rows with one name, one `pass` and one `fail`, and reading the list top-down finds whichever came first.

   The vacuous run is the one to discard, and the trigger event is the only field that separates them.
   `gh api "repos/<owner>/<repo>/actions/runs/<id>" --jq '.event'` settles it in one read per run.
   A `pass` from a run whose event supplies no base is [`batch-merge-and-resolve`](batch-merge-and-resolve.md)'s zero-matrix problem arriving as a green check.
   That fragment states it as "a matrix of zeros is indistinguishable from a detector that never ran", and prescribes a negative control before trusting any zero.
   The same remedy applies here, and the trigger event is what supplies it: a run given no base examined nothing, so its `pass` is the zero rather than a result.

   Note that this is not the same as [ai-config#1870](https://github.com/Morrison-Lab/ai-config/pull/1870)'s ambiguity, where two *different* workflows contribute check runs sharing a name.
   Here it is one workflow, and the disambiguator is the event rather than the workflow name --- so a fix keyed on `workflowName` cannot see it.

   - **Do:** read the `event` of any run whose verdict you are about to rely on, whenever the same check name appears twice on one head.
   - **Do:** take the verdict from the `pull_request`-triggered run for any check that diffs against a base.
   - **Don't:** read a `pass` as evidence the check examined anything --- ask what population it was given first.
   - **Don't:** resolve a same-name disagreement by workflow name.
     On this shape both runs carry the same one.

   (Measured 2026-08-21 on [ai-config#1884](https://github.com/Morrison-Lab/ai-config/pull/1884).
   Run `32545283504` (`event=push`) and run `32545289903` (`event=pull_request`) both had `head_sha=8c456074`, both were named `new-line-breaks / check-new-line-breaks`, and they concluded `success` and `failure` respectively.
   The push run was read first and taken as the verdict.
   The PR run was the one carrying four real findings.)

2. **Every reviewer's latest verdict is totally clean:** no nits, and every item that wasn't directly **Addressed** is either **Deferred** to a tracked follow-up issue, or **Rebutted with a rebuttal that actually convinced the reviewer** --- i.e. the reviewer did *not* re-raise it on the next round.
   A later all-clear from a different reviewer does not clear another reviewer's standing not-clean, nits included.
   One exception settles a free reviewer that keeps raising new minor items.
   Ezra chose it on a decision card on 2026-11-20, "Second free model breaks ties" ([ai-config#6046](https://github.com/Morrison-Lab/ai-config/issues/6046)).
   A relayed cross-model reviewer's not-clean stops vetoing once both of these are posted on the PR, in this order, after it:
   - a rebuttal record for that model, naming the live head, ending with the disclosure footer, and posted from a member's account;
   - a clean relay from a different model, naming the live head.

   The record's first line is exactly `Rebuttals for model <model> on head <sha>:`, with the model id in backticks and no blank line before it.
   The record needs at least one disposition line that rebuts, in the form `- **Finding 1** -- rebutted` followed by the reason.
   A model id that differs only by a `-free` or `:free` suffix is the same model.
   `check-pr-fully-clean.py` reports the release as a NOTE.
   Write a rebuttal for every open finding in the record, since the checker cannot tell whether one is missing.

   Relay one model per comment, with the first line `Cross-model review by <provider>, model <model>, of head <sha>`, the model id in backticks.
   `Cross-model review of head <sha> by <provider>, model <model>` works as well ([ai-config#7199](https://github.com/Morrison-Lab/ai-config/issues/7199)).
   Write the word `model` before the id: a line such as "by Antigravity (agy, `gemini-4`), head <sha>" names no model to the checker, so it cannot clear that reviewer's earlier not-clean.
   For a reviewer that reports no model, such as agy, the first line `Cross-model review of head <sha> by **agy**` works too ([ai-config#7178](https://github.com/Morrison-Lab/ai-config/issues/7178)).
   Put nothing before `Cross-model`, and nothing after the name except, exactly, `, its default model`.
   A line that also names a model or a second reviewer gets an identity of its own.
   Such a relay's later clean replaces that reviewer's earlier not-clean, and never breaks another model's tie.
   Quote the reviewer's own verdict on a line of its own, `> Verdict: clean` or `> Verdict: not clean`.
   The checker also reads a cross-model relay that covers several models ("Cross-model reviews by ..., from models `a` and `b`") or names none, and it fails closed on one ([ai-config#6281](https://github.com/Morrison-Lab/ai-config/issues/6281)).
   Several models share one identity, so no single model's later clean, rebuttal record or tie-break releases it.
   Any other relay naming no model has an identity of its own, so no later relay supersedes it.
   A verdict written as one word, `Verdict: NOT_CLEAN` or `NOT-CLEAN` alone on its line, reads as not clean.
   A mention of an earlier round's `NOT_CLEAN` elsewhere in a review does not.

**In a local CLI session, "external reviewer" means the bot reviewers, not the human one.**
`gh`/the MCP server authenticate as the same human account that owns the repo, so a formal review *request* against that human always 422s (`request-pr-review`'s own edge case) --- not occasionally, structurally, on every PR such a session opens.
That does not relax criterion 2; it changes which providers can satisfy it.
The pinned quorum below is still required in full, and it is answerable entirely by the bot reviewers (`claude-review`, `jules/review`, Copilot) --- none of which is the human the deadlock-escalation ladder in `CLAUDE.md`'s "Address every in-scope review comment, even non-blockers" section (and [`skills/ardi/SKILL.md`](../../skills/ardi/SKILL.md)) points to.
So read that ladder's "request the human reviewer" step, in a local session, as "post an `@`-mention with the impasse" instead: the mention still notifies and still counts as re-checking reviewer reachability right before declaring clean, which criterion 2 requires regardless of session type.

- **Do:** treat the bot quorum as the external-reviewer requirement in a local session, and re-check its reachability before calling a PR clean.
- **Do:** escalate a deadlock with an `@`-mention comment in a local session, in place of a review request that would 422.
- **Don't:** read the 422 as a transient failure worth retrying, or as evidence the PR cannot reach criterion 2.
- **Don't:** assume a remote/web session is exempt --- per `memories/github-mcp-tools.md`, that session's authenticated identity varies by container and client, and can itself be the repo owner, in which case the identical 422 fires there too;
  settle it from an actual write's attributed author rather than from the session type alone.

**Criterion 2's test is the absence of findings, not the presence of a verdict
line saying so.**

So when the two disagree inside one comment, **the findings win**.
Read to the end of the comment before calling anything clean, and count the
items under every heading, whatever that heading is called ---
[`address-every-comment`](address-every-comment.md) already establishes that
"informational", "non-blocking", "nit", "minor", and "optional" are prioritization labels rather
than a pass, and a reviewer files findings under exactly those words in the
section that contradicts its own verdict line.

**Final approval requires a clean verdict from every available provider in the pinned quorum.**
A single agent's clean verdict does not clear criterion 2 on its own;
it must be joined by a clean verdict from the rest of the quorum.

This is a directive rather than a derivation, so treat it as a standing preference.
What it settles is when a PR is reported **ready** for merge.

The reason it needs stating is that multiple verdicts are indistinguishable from a single one to the CI review gate.
Every agent posts the same shape --- a summary, some analysis, a positive closing line.
So a findings-free report from just one agent turns the review-gate check green,
even while other providers' reviews are pending or blocked.

Two failure modes make the preference concrete, and both have recurred:

- **A clean verdict over tooling that errored.**
  A report can open by saying its own grep failed and then approve on the
  strength of the analysis that grep was supposed to support.
  The error line sits above the verdict, so it reads as a caveat rather than as
  the verdict's foundation collapsing.
- **A clean verdict at a head another agent finds a real defect in.**
  Not a difference of opinion about a nit --- a checkable factual error, at the
  same commit, that the clean verdict passed over.

So when the pinned quorum is reachable, their verdicts are the ones to report on:

- **Do:** dispatch reviews to the quorum and wait for all verdicts before reporting a PR ready,
  whatever one agent has already said.
- **Do:** name which agents produced the verdicts you are reporting,
  so "clean" is attributable rather than anonymous.
- **Do:** treat any agent's findings as real findings ---
  every provider's objections count.
- **Don't:** report a PR ready on a single clean verdict while the quorum is still reachable and pending,
  however thorough that report reads.
- **Don't:** read a green review-gate check as settling this;
  the gate does not know how many agents answered,
  only that one did.

**A disagreement among reviews vetoes merge, including under `mwc`.**
Criterion 2 is every reviewer's latest verdict, not the globally last comment.
If one review is all-clear and another raises blocking issues, nits, minor
items, or any other flagged heading, the findings win.
ARD every item from every review, then request fresh reviews.
A later all-clear from a different reviewer does not supersede a standing
not-clean; only a later clean from the same reviewer does
(the ordinary ARDI iterate path).
`check-pr-fully-clean.py` encodes the per-reviewer scan
(ai-config#2274).

- **Do:** ARD the union of findings from every review, then request a fresh
  round from the reviewers that spoke.
- **Don't:** merge on one reviewer's all-clear while another still has a
  standing not-clean, even with `mwc` active.

**The standing not-clean can be your own, and clearing it takes a specific comment shape.**
The rule above is usually read as being about a *reviewer's* verdict, but the per-reviewer scan does not distinguish a bot's identity from a human session's own `gh pr comment` --- so a scoped do-not-merge warning a session posted itself, about a head that has since been replaced, sits exactly the same way and needs the same identity-scoped supersession.
Prose does not clear it.
`_is_structured_review_body()` admits a non-bot clean verdict only through the structured-report branch --- a report heading (`## Summary` / `## Findings` / `### 2. Blocking Defects` / `### Verdict`, including numbered variants) plus a commit fingerprint (a line starting `Reviewed-Commit:` or a header referencing the commit like `## Cross-harness review ... of <sha>`) --- while a non-bot not-clean is admitted unconditionally, so the two paths are not mirror images (#2402, #4425).
The function checks for report structure and the commit fingerprint rather than evaluating the SHA itself, but writing the full 40-character sha in `Reviewed-Commit: <sha>` or in the report header is still the right convention, since it is what lets a human or another tool confirm which head the withdrawal actually covers.
A prose withdrawal ("the blocking concern is withdrawn") that fails the structure gate is silently discarded, with nothing distinguishing "not admitted" from "never commented."

- **Do:** withdraw your own earlier not-clean as a structured report --- `## Summary` / `## Findings` / `### Verdict` headings (or numbered headings) plus a `Reviewed-Commit: <full sha>` line or a header referencing the commit --- not as prose.
- **Do:** confirm the withdrawal landed by re-running `check-pr-fully-clean.py` and watching the "examined N dated automated review item(s)" count increase, rather than by re-reading the refusal text.
- **Do:** avoid the finding-regex vocabulary in the withdrawal itself --- `blocking`, `blocked`, `rejected`, `unapproved`, `impasse`, `deadlock`, `changes requested`, `actionable findings`, `partial review` --- since the scanner reads a clearing comment exactly as it reads a review, and a withdrawal that uses the word "blocking" to say a concern is no longer blocking still matches as a finding.
- **Don't:** assume a plain-prose withdrawal counted just because it posted without error;
  the comment call succeeding and the verdict being admitted are different facts.
- **Don't:** read an unchanged refusal after posting a withdrawal as the supersession rule failing --- check the examined-item count first to tell "not admitted" from "admitted and still not-clean."

(Measured 2026-09-09 driving `d-morrison/rme#1138` to merge: a session's own hours-old, head-scoped do-not-merge comment needed three attempts to clear --- plain prose matched the finding regex on its own word "blocking," a reworded prose-with-`### Verdict`-heading version was silently dropped, and only the full structured-report-plus-`Reviewed-Commit` form was admitted, moving the examined count from 29 to 30.
Measured again 2026-10-08 on `ai-config#4419`: an Antigravity `agy --print` review posted verbatim under `d-morrison` was skipped because its headings were numbered `### 2. Blocking Defects` and it lacked `Reviewed-Commit:`;
ai-config#4425 updated `check-pr-fully-clean.py` to recognize numbered headings, the `Defects` family, and header commit references.)

**An agent's reply to a review is cleared by the bot's next clean review of the head.**
A reply that quotes a finding's label ("**Blocking line break** in `x.qmd`: fixed.") can read as a not-clean verdict under the maintainer's login.
`check-pr-fully-clean.py` drops it once a review bot posts a clean review whose `review-data` names the current head after the reply, as long as the reply carries the disclosure footer, answers a review (fixed, addressed, rebutted, deferred, declined, "reply to") and names no other reviewer.
Before that bot review the reply still blocks, so a reply stating an open defect is not lost ([ai-config#5748](https://github.com/Morrison-Lab/ai-config/issues/5748), lds#2635).

A reply that answers a named reviewer, such as agy, is cleared the same way when its first line is a disposition title ("Corrected dispositions for the agy review of 39a91036") and it carries no verdict.
No verdict means no line that states one on its own ("Ready for merge.", "> **Blocking**") and no not-clean phrase anywhere ("not clean", "needs more work", "changes requested", "request changes", "verdict: not ...").
It is also cleared once every reviewer it names has a later relayed clean on the head from the same login.
That relay has a title that says "review" and names the reviewer and the head ("Cross-model review (agy) of #1991 at 788fbd6a") and is not a disposition or reply title, a line of its own reading `VERDICT: CLEAN`, and no not-clean phrase or standing defect ("still missing", "before merge") anywhere.
A reply naming a reviewer without that title may be a relay of the reviewer's verdict, so only that reviewer's own later clean clears it ([ai-config#5783](https://github.com/Morrison-Lab/ai-config/issues/5783), sparta#1991).

An agent-posted clean review of the head counts as that login's latest verdict, and never toward quorum, when it meets the same relay conditions and also:

- has an own-review title: Claude, Self, Independent or Adversarial review ("### Claude review (opus subagent) at 788fbd6a");
- carries a `Reviewed-Commit:` line naming the head;
- names no other reviewer anywhere.

**A clean comment that names the current head clears the same login's earlier comment verdicts.**
The comment must read as a clean verdict and name the head in its opening line (`Independent review of head <sha>`, or a review or read title with `, head <sha>` in it) or in the `commit_sha` of its `review-data` payload ([ai-config#4869](https://github.com/Morrison-Lab/ai-config/pull/4869)).
It needs no report headings.
It does not clear a formal `CHANGES_REQUESTED` review.
This applies to any commenter whose comment speaks for their own login, not only an owner or member, as the structured-report rule does.
Such a clean never counts toward quorum, and a clean that names an older head is not admitted.
The opening line `Independent review of head <sha>` and the payload also keep the comment out of the unanswered-maintainer-feedback check.

- **Do:** after answering a review, let the next bot review of the new head clear the reply.
  Post nothing else, and edit nothing.
- **Do:** title a reply to a named reviewer with "dispositions" or "reply to", and keep verdict lines out of it.
- **Don't:** edit your own reply or post a clean status under the maintainer's login to clear it.
- **Reviewer:** flag a change to the checker that lets a reply be cleared by anything but a later bot clean naming the current head, a same-login head-clean status (ai-config#5283), or, for a disposition reply to named reviewers, each one's later relayed clean on the head (ai-config#5783).

This is a different question from how much two reviewers **agreeing** is worth,
which [`self-review-fallback`](self-review-fallback.md)'s cross-vendor section
settles: there, same-vendor agreement measures a shared blind spot, and a
cross-vendor split is a prompt to check the item yourself.
That section weighs corroboration; this one names whose approval is terminal.
They compose --- a cross-vendor reviewer is always required, and every clean
verdict is necessary before a PR is reported ready while the quorum is
reachable.

Where a quorum provider is genuinely unreachable --- quota-skipped, a stub with no stated
verdict, or not configured --- fall back per
[`self-review-fallback`](self-review-fallback.md), which already governs that
case.
Note that merging autonomously under `mwc` (merge-when-confident) strictly requires
genuine clean automated review verdicts from the reachable quorum evaluating the HEAD commit;
a fallback self-review or reviewer skip notice allows the ARDI iteration loop to proceed,
but NEVER satisfies the MWC autonomous merge gate.

**One more gate stacks on top (user directive, 2026-08-25):
no merge under any grant, `mwc` included,
without a 100% all-clear adversarial verdict at the shipping head from a
reviewer meeting [`adversarial-self-review`](adversarial-self-review.md)'s
independence bar.**
It composes with the external-reviewer requirement above ---
neither satisfies the other.
When the external reviewer self-skips by design (workflow modification is
the known case), autonomous merging stays blocked:
human approval is the only path.
Specification and mechanics live in that fragment.

See [`fully-clean.cases.md`](fully-clean.cases.md),
"Two agents, one head, opposite verdicts".

**A document-producing PR has a further gate (user directive, 2026-10-02): no "ready" report and no merge under any grant, `mwc` included, until the rendered document at the current head has been viewed page by page, the evidence posted on the PR, and an independent referee read of that render posted too.**
It stacks on both criteria and on the adversarial gate above;
none of them satisfies it.
Specification and procedure live in [`review-rendered-documents`](review-rendered-documents.md).

**Both criteria are per-PR, and a stack is where that stops being automatic.**

- **Do:** derive a verdict per PR number, and name the PR beside each one.
- **Do:** treat a refusal from one reviewer on one PR as evidence about that reviewer on that PR, and nothing else.
- **Don't:** report a stack's review state from a single read --- "I read the review" is a per-PR claim, and the stack is what makes it read as a claim about the work.

See [`fully-clean.cases.md`](fully-clean.cases.md),
"Both criteria are per-PR, and a stack is where that stops being automatic".

**The disagreement is measurable, and it is not a wording problem.**

**A reviewer's own verification block can be wrong while its verdict is
right.**

- **Do:** re-derive a posted verification's groups, not just its total.
- **Do:** fix the wording that invited a wrong reconstruction, even when
  nothing in the diff was false.
- **Don't:** let the word "verification" stand in for having verified.
- **Don't:** read a table that sums as one that partitions correctly.

**A clean verdict can ratify an enumeration instead of testing it, and then it
reads as independent corroboration of a false scope claim.**

- **Do:** derive any enumeration you publish with a command, and publish the
  command beside it.
- **Do:** treat a reviewer restating your count as that count still being
  unverified.
- **Don't:** read a clean verdict as evidence that a scope claim in the diff is
  complete --- a reviewer can only check the members you named.
- **Don't:** count a reviewer's agreement as independent when its population
  came from your own prose.

**What "an approving review" means here is not a review state.**

- **Do:** read the whole review comment and count findings under every heading
  before calling a PR clean.
- **Do:** establish approval from the findings and thread lists, since `.state`
  is `COMMENTED` on every review this repo receives.
- **Don't:** quote a **Ready for merge** line as the clean signal while the same
  comment lists findings.
- **Don't:** wait for a formal `APPROVED` review, or read `COMMENTED` as a
  defect in the reviewer.

Where findings hide, how to read the checker's verdict scan, and which commit a review read: moved to [`review-finding-surfaces.md`](review-finding-surfaces.md) (ai-config#6821).

Why a clean reading expires, and when a moved base needs an update: moved to [`clean-is-a-snapshot.md`](clean-is-a-snapshot.md) (ai-config#6821).

**Threads:** at fully-clean, every **inline** review thread is resolved, and the only conversation left open is the final all-clear exchange --- the reviewer's all-clear comment and your reply to it. (The all-clear is usually a top-level PR comment, not an inline thread.)

**One finding can own two threads, so sweep by thread id rather than by
finding.**

**Deadlock -> escalate to a human.** If you and the reviewer(s) can't reach consensus on an item (a rebuttal was exchanged and neither side is budging), don't loop forever and don't unilaterally override the reviewer --- request a **human reviewer**, `@`-mention them in a comment summarizing the impasse, and surface the open item.

**An automated reviewer's verdict on a disputed factual/technical claim is not stable across independent runs, even with identical evidence available each time.** Don't treat one round's "settled, no need to keep arguing" as durable: the very same review job, re-triggered later with no new code changes, can re-raise a claim it previously retracted --- and then retract it again on a subsequent run --- purely from re-deriving the question differently each time, not from anything changing in the PR. This means a rebuttal thread's outcome (however many rounds of citations and counter-citations) doesn't itself resolve a genuine deadlock the way a human's decision does; only escalating per the bullet above actually settles it. The one thing that DOES help going forward: fold the authoritative citation/evidence directly into the code or doc being reviewed (a comment, not just a PR conversation reply) --- a fresh reviewer run re-deriving the claim from scratch is more likely to find the citation sitting right next to what it's evaluating than to dig through prior thread history for it, though even that is not a guarantee against a bot that ignores context already in front of it.

**Algorithmic safeguards:** Algorithmic checks and hooks can only invalidate, not validate, a PR.
You still need to use your own judgment in addition to satisfying the algorithmic safeguards;
they are a safety net, not a gold standard.

**Never characterize a PR with a verdict word.**
`clean`, `green`, `clear`, `ready` --- each is a claim quantified over the whole PR: every required check, every review pathway, every touched file.
It is produced from whatever subset happened to be looked at, so the word asserts far more than the reading behind it.

The gap is mechanical rather than a matter of tone, and on a repo whose review jobs skip for bot-sender pushes it runs the wrong way by construction.
A skipped required check satisfies branch protection, so the PR's own status display, `mergeable_state`, and a conclusions sweep all agree the PR is fine while **nothing has reviewed that head** ([`claude-bot-workflows`](../../memories/claude-bot-workflows.md) carries the measurement and the four occurrences).
Relaying the display as a whole-PR verdict converts an absence of evidence into a report of evidence, which is strictly worse than an ordinary overreach: the more you trust the summary, the further off you are.

Report the **triple** instead --- *what was measured*, *on which SHA*, *what remains unverified*:

> no merge conflict;
> `validate` concluded `success` on `38368e1`;
> the six `review /` jobs are `skipped` on this head, so nothing has reviewed it.

The word also carries three meanings in this corpus at once --- conflict-free, CI green, and fully clean in this fragment's sense --- so a stopping-point declaration reading "clean stopping point" in the same message that reports on a PR merges the session sense into the PR sense.
A caveat placed after a headline does not survive being skimmed: disclosing "no verdict exists" below a sentence that already said clean is not a correction, it is a footnote to a claim the reader has already taken.

- **Do:** state what was measured, on which SHA, and what is still unverified, and let the human draw the conclusion --- including when asked point-blank whether a PR is ready.
- **Do:** pin the SHA on every status sentence;
  a status without a head SHA is not a measurement, because the head moves under it.
- **Do:** say so explicitly when a bot pushed the head, since that is the condition that silences the review jobs.
- **Do:** lead with the fully-clean status when it is negative --- "not fully clean, no verdict on this head, and the conflict is gone" --- rather than trailing it as a caveat.
- **Don't:** write a verdict word about a PR anywhere: project chat, a thread reply, a PR body, a commit message, or a handback summary.
- **Don't:** read `skipped` as satisfied, whatever the required-checks rollup shows.
  Enumerate the check runs and read each `conclusion` rather than reading the rollup.
- **Don't:** use "clean stopping point" in a message that also characterizes a PR;
  the session sense and the PR sense need different words when they share a message.

(Maintainer directive, 2026-09-18, after ai-config#3767 was reported `fully clear` on the strength of two readings --- no merge conflict, and `validate` concluding `success` on `38368e1`.
All six `review /` jobs were `skipped` on that head under the ai-config#3743 sender gate, and a real review landed hours later on that same commit returning `NOT_CLEAN` with two findings, one of them a `permissions:` block missing `pull-requests: read`.
It is [`metacognitive-monitoring`](metacognitive-monitoring.md)'s scope claim applied to check status rather than to file coverage.)

**`check-pr-fully-clean.py` exits 1 for two distinct reasons, and they need different things.**
Both produce identical green checks and an identical `mergeable_state`, so nothing on the PR page separates them --- only the scorer's `verdict scan` line does.

1. **No verdict on the head** --- `verdict scan: examined N ... 0 bore a verdict, latest = NONE`.
   Nothing has ever reviewed this commit.
2. **A standing not-clean verdict** --- `latest = not-clean`, dated before the current head.
   The scorer reports these from the reviewer's review-data payload, with the prose phrase scan skipped.

Score every PR rather than generalizing from one.
Asserting that a group of PRs "all fail on the same line" is the scope claim again, one level up: measured 2026-09-17 across five open ai-config PRs, three were case 1 and two were case 2.

Both scripts take **positional** arguments, and calling either wrong costs a round trip:

```bash
python3 scripts/build-pr-payload.py <owner>/<repo> <N> <OUT.json>
python3 scripts/check-pr-fully-clean.py -R <owner>/<repo> --from-json <OUT.json> <N>
```

The checker requires `pr_number` even with `--from-json`, and omitting it exits 2 --- the same exit code the missing-`review_threads` failure produces (ai-config#3653), so an argument mistake reads as the known GraphQL blocker.

- **Do:** read the `verdict scan` line per PR before characterizing any group of them.
- **Do:** splice measured review threads from `GET /repos/{owner}/{repo}/pulls/{n}/ccr/review_threads` before `--from-json` where the builder's GraphQL fetch is blocked;
  substituting `[]` for a failed fetch manufactures the same output as a PR with no threads.
- **Don't:** summarize several PRs' blockers from one PR's output.
- **Don't:** chase the NOTE's cited issue on a case-2 reading --- ai-config#3054 is closed as completed, so the citation is the checker's own stale message text rather than a live blocker.

(Measured 2026-09-17 on ai-config#3745, #3750 and #3760 for case 1, and on #3690 and #3692 for case 2, the latter carrying verdicts dated two days before their current heads.
Both classes clear the same way --- a push from a non-bot account re-runs the reviewer --- so the remedy is shared even though the diagnosis is not.)

## A blocked claim expires exactly as a clean one does

Everything above governs the claim that a PR is ready.
Its mirror gets no attention anywhere in this corpus, and it is the one a session repeats: the claim that a PR is **not** ready.

The asymmetry is what hides it.
Understating readiness reads as caution rather than as a claim that could be wrong, so "not eligible yet" feels like the safe thing to say while being a live-state assertion exactly as "ready to merge" is.
`hooks/no-stale-pr-status.py` mechanizes the clean direction, and nothing points the other way.

**No hook can cover it, and widening that one would cost more than the gap.**
It works because the event invalidating a clean claim is *your own push*, which the transcript carries.
The event invalidating a blocked claim is a third party's review landing, which never appears in the transcript at all.
The hook's own comments name "waiting on CI" as honest phrasing it must not trip --- the exact sentence at issue --- so widening it would fire on nearly every truthful status line.

**The evidence gap is a wrong artifact rather than a missing query.**
A session repeating "blocked" is usually querying every turn, on the current head, and a check-runs query cannot see a verdict.
Where review jobs skip for a bot-pushed head, a skipped required check reads as satisfied, so conclusions say nothing in either direction.
Only `scripts/check-pr-fully-clean.py`, or the verdict comment body itself, settles it.
That is [`verify-the-right-artifact`](verify-the-right-artifact.md)'s substitution in its most convincing form, because querying the wrong artifact felt like checking.

- **Do:** re-run the scorer before repeating that a PR is blocked, not only before saying it is ready.
- **Do:** run the query before answering, when someone asks why something has not happened yet.
- **Don't:** read a check-runs sweep as evidence about a verdict --- it is evidence about jobs.
- **Don't:** carry a status claim across a turn boundary in either direction, since a verdict can land on an unchanged head at any moment.

(Measured 2026-09-18 on ai-config#3760.
A clean verdict landed at 18:20:12Z, and at 18:25:44Z the maintainer asked why the PR had not merged under this repository's standing `mwc` grant.
It had been reported blocked several times, each report repeated rather than re-derived.
The scorer exited 0 the moment it was actually run, and the PR merged.)

## A pending review request is a second, independent blocker

`scripts/check-pr-fully-clean.py` prints the pending-request blocker on its
**own line**, separate from the verdict line:
`PR has pending review request(s) still in flight: <login>`.
The two coexist.
A PR can carry a standing not-clean verdict and a pending request at once, so
clearing the verdict clears one blocker and the scorer still exits 1 ---
which reads as the verdict fix having failed.

**A hand-check of the PR object and the scorer can disagree, and the cause is
staleness rather than the field.**
An earlier revision of this entry claimed the two fields themselves
disagree.
They cannot: `scripts/build-pr-payload.py` builds `reviewRequests` from
`requested_reviewers` and `requested_teams` off the same
`GET /repos/{owner}/{repo}/pulls/{n}` response, so one fetch can never
produce both an empty hand-check and a populated payload.
What separates them is *when* each was read.
A request is added and removed repeatedly over a PR's life --- ai-config#3778
carries three `review_requested` and three `review_request_removed` events
between 2026-09-18T18:48:11Z and 2026-09-20T00:09:17Z --- so a payload built
minutes before a hand-check describes a different moment, and neither reading
is wrong about the moment it took.

The remedy is the same one this file applies to verdicts: re-derive rather
than compare two readings taken at different times.
Take the pending request from the scorer's own output, or from the payload
that same run consumed, rather than from a separate fetch made alongside it.

A review asked for in a comment (`@claude review`, `/review`) leaves no pending-request entry, so the scorer reads the comments too.
It blocks until a review newer than the newest such comment is posted
([ai-config#3965](https://github.com/Morrison-Lab/ai-config/issues/3965): a merge went through 14 seconds after Ezra asked for a fresh review).
Any later verdict answers it, including the self-review that stands in for a reviewer that is down.

Only the named reviewer clears a pending request, by reviewing or by being un-requested.
A request made correctly is cleared by its reviewer, not by the session.
Where the request was created in error --- by a session requesting human
review before any AI verdict, against this corpus's own ordering rule ---
withdrawing it is repair rather than gaming the gate, and the
review workflow restores only what it stashed, so the withdrawal is durable.
See
[`fixing-mistakes-is-top-priority`](fixing-mistakes-is-top-priority.md)'s
"Undo it yourself, the moment you notice it".

- **Do:** read every blocker line the scorer prints, not the first one.
- **Do:** take a pending request from the scorer's own output, or from the
  payload that run consumed.
- **Do:** say the request is still pending, and leave clearing it to its
  reviewer.
- **Do:** wait for the review a person just asked for, also when the same
  comment says "merge when you're ready".
- **Do:** after an interrupted command, read the PR's timeline for each step
  the command contained before saying any of them did not run.
- **Do:** run a write that changes a PR's reviewers as a command of its own,
  never chained in front of a long wait, so it can be approved or rejected by
  itself and its outcome is unambiguous.
  This is the same shape as [`pr-on-claim`](pr-on-claim.md)'s own-call rule,
  for a different reason; no hook enforces it yet.
- **Don't:** compare a hand-fetched `requested_reviewers` against a payload
  built at another moment and read the difference as a field asymmetry.
- **Don't:** read a still-failing exit after a verdict fix as the fix having
  failed --- check whether a second blocker line is doing it.
- **Don't:** withdraw a person's pending review request yourself because that
  person told you to merge the PR (a per-PR [`mwc`](../../skills/mwc/SKILL.md),
  "merge it").
  A merge instruction is not an un-request, and the carve-out above covers only
  a request made in error.

(Measured 2026-10-06 on
[Morrison-Lab/lds#415](https://github.com/Morrison-Lab/lds/pull/415).
The session had requested the maintainer's review under that repository's
CLAUDE.md, which has the maintainer merge content PRs, so the request was not
made in error.
After the maintainer's per-PR `mwc`, the session removed the request in one
command that then waited on post-build workflows, and the maintainer interrupted
that command.
The PR's timeline shows `review_request_removed` at 06:54:05Z with actor
`dem-extra1`, the account the session's token acts as, not the maintainer's
`d-morrison`, so the removal had run before the interruption, and the session's
next reply wrongly said it would not remove the request.)

## Read the check runs before calling a head final

`hooks/no-final-head-unread-checks.py` ([ai-config#5198](https://github.com/Morrison-Lab/ai-config/issues/5198)) denies a reply that calls a head final when no read of any head's check runs, or none of any PR's `mergeable_state`, returned without error since the last user turn ([ai-config#5252](https://github.com/Morrison-Lab/ai-config/issues/5252)).
Read both in the turn that calls a head final.
The hook does not match either read to this PR, and it does not judge the value, so a `dirty` state still means the head is not final.
rme#1450 had `build` still running and ai-config#5186 was reported before its CI was read.

- **Do:** read the check runs live (`get_check_runs`, or `gh api repos/<r>/commits/<sha>/check-runs?per_page=100`), count them against `total_count`, and only then write "final".
- **Don't:** call a head final from a review verdict, a check-suite wake or an earlier read.

The merge-state read is already owed by the conflict bullets earlier in this file;
ai-config#5246 skipped it and was reported final at 6c456cc9 while it conflicted with `main` (coordinator, 2026-11-10).
No hook requires that read yet: extending the hook above to do so is tracked in [ai-config#5252](https://github.com/Morrison-Lab/ai-config/issues/5252).

(Measured 2026-11-19 in a cloud session on [ai-config#5997](https://github.com/Morrison-Lab/ai-config/pull/5997).
Every real run was green, yet `scripts/check-pr-fully-clean.py` still refused:
the `lint-qmd / lint-qmd` check run (run 44699146232, job 136163026756) read status `in_progress` with conclusion `success` and a `completed_at`,
while its owning `validate` run, a push-event run, was already `completed` and `success`.
The checker keys on the status field (`if status != "completed":`), not the conclusion,
and GitHub can leave a job record at `in_progress` after its workflow run completes.)

- **Do:** read the owning workflow run (`actions_get` `get_workflow_run`) and the job (`get_workflow_job`) to confirm the run completed and every step succeeded.
  Then re-run that workflow run once (`actions_run_trigger` `rerun_workflow_run`), which refreshed the record,
  and rerun the checker after it settles.
  The re-run restarts the run's other jobs too, about 15 minutes for `validate`.
- **Don't:** merge over the checker, push an empty commit, or re-run the job a second time.
  Report the run id as a blocker instead.

## A running review of the head blocks

Two sessions acted on one merge grant on 2026-10-30.
One merged [canvas#8](https://github.com/Morrison-Lab/canvas/pull/8) on its own clean review, and two minutes later the other session posted a review of the same head with two valid blockers ([ai-config#4850](https://github.com/Morrison-Lab/ai-config/issues/4850)).

`scripts/check-pr-fully-clean.py` now fails while a claimed review of the current head has no result.
A session claims a review with `scripts/review-claim.py`, and the claim ends when the review is posted with the claim's done marker, when the head moves, or after two hours.

- **Do:** claim the head before a review of an open PR that runs outside its CI, and put the done marker in the review comment:
  `python3 scripts/review-claim.py start <N> -R <owner>/<repo> --by "<reviewer>"`.
- **Do:** run `review-claim.py done` when a claimed review ends with no comment, such as a reviewer that failed.
- **Don't:** merge on your own clean review while the checker names another review as running.
- **Don't:** end a claim that another session made;
  wait for its result or for the time that the checker prints.

## A hold label blocks

`scripts/check-pr-fully-clean.py` fails while the PR carries a label named `hold`, `on hold`, `do not merge`, `don't merge`, `dont merge`, `blocked` or `WIP`, in any case and with spaces or hyphens ([ai-config#5582](https://github.com/Morrison-Lab/ai-config/issues/5582)).
A maintainer's comment stops blocking once an agent answers it, so a comment cannot keep a PR back.
The label can: no push, reply or clean review clears it.

- **Do:** put the `hold` label on a PR when its maintainer says to hold it, or raises a point that only they can settle, and say so in a comment that links their words.
  Create the label first in a repository that has none.
- **Do:** take the label off only when the person who asked for the hold says to.
- **Don't:** take the label off because the point looks settled, or because the PR is otherwise clean.
  No hook stops that, so reviewers look for it.

## An open prerequisite blocks

`scripts/check-pr-fully-clean.py` fails while a prerequisite of the PR has not landed ([ai-config#6398](https://github.com/Morrison-Lab/ai-config/issues/6398)).
It reads three sources: the PR's own "blocked by" relationships, a merge-order `> [!IMPORTANT]` alert in its body ([`surface-merge-order.md`](surface-merge-order.md)), and the "blocked by" relationships of each issue it closes.
A prerequisite that is open, or a PR closed without merging, blocks.
A read that fails blocks too.
On 2026-12-02, Morrison-Lab/pds#565 had to merge before Morrison-Lab/lds#3538, and the order lived only in chat.

- **Do:** merge the prerequisite first, or remove the relationship or alert once it no longer holds.
- **Don't:** list a PR as ready while the checker names an open prerequisite.

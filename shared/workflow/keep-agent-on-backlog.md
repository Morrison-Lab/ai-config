Keep at least one agent working while any project repo has an open issue backlog.

Ezra, 2026-11-05 ([ai-config#4967](https://github.com/Morrison-Lab/ai-config/issues/4967)): "while there's an issue backlog in any of our project repos, keep at least one agent working on something".

## The rule

When any project repo has an open issue that no thread, open PR or claim comment owns, the coordinator starts a thread on the top such issue.
An issue labeled `file-only` is not backlog: Ezra asked only to have it filed, so it waits for him to say start ([`start-or-file`](start-or-file.md#file-it-means-file-only)).
A busy thread does not satisfy the rule.
With any thread busy, an issue filed as owed follow-up would never be picked up (gha#1563, 2026-11-07: filed, no owner, nothing moved;
[ai-config#5056](https://github.com/Morrison-Lab/ai-config/issues/5056)).
Each P1 issue, and each issue a thread files as owed follow-up, gets an owner within one hour of being filed.
Rank by priority label (`P1`, then `P2`, then `P3`), then by age.
Check the tracker, the live threads and project memory first, as [`triage-new-asks`](triage-new-asks.md) says.

An idle agent with an unowned backlog is a defect, not a rest.

- **Do:** give each P1 and each owed follow-up an owner within an hour, while other threads are busy, because the issue waits on its own clock and not on theirs.
- **Don't:** write or apply a trigger such as "when no thread is working" to an issue that has a deadline.

The check is [`scripts/check-unowned-issues.py`](../../scripts/check-unowned-issues.py) (below), and the reviewer layer is the "Filed issues with no owner" item in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#filed-issues-with-no-owner).

## Always be working on something

Ezra, 2026-12-22: "always be working on something".

The rule above and [A waiting thread takes the next issue](#a-waiting-thread-takes-the-next-issue) cover issues.
This section covers every other open item in a project, such as the next step of its plan or a follow-up with no issue.
When a piece of work finishes, or can go no further without Ezra, the coordinator starts the next open item in the same turn.
In a session with no coordinator, the session starts it itself.
A question waiting on Ezra stops only the work that depends on the answer.
Look in the plan, the trackers and project memory before concluding that nothing is open.
The rule gives no merge authority, and it licenses no unrequested [sweep](no-sweeps-by-default.md) and no start on a `file-only` issue.

- **Do:** report what finished, and name the next item as already started.
- **Don't:** ask Ezra to say "next", ask whether to start the next item, or sit idle while one item waits on his answer.

`hooks/no-manual-step-ask.py` denies a few common wordings of those asks.
Other wordings, and a turn that just ends quietly, get past it;
the reviewer item [Open work left waiting for "next"](../../.claude/agents/adversarial-reviewer.md#open-work-left-waiting-for-next) covers both.

## A written hold keeps an issue out of the backlog

[ai-config#7876](https://github.com/Morrison-Lab/ai-config/issues/7876).
On 2026-12-31 an hourly pickup passed [sds#526](https://github.com/Morrison-Lab/sds/issues/526) as ready to start.
Its body said "Not started, by Ezra's instruction", and its parent, [sds#592](https://github.com/Morrison-Lab/sds/issues/592), said "nothing here starts until Ezra says so".
The pickup had looked only for a claim, an open PR and an owner.

A written hold works like the `file-only` label: the issue is not backlog until the hold is lifted.
A hold on a plan issue covers every sub-issue under it.
A general "pick up more" or "always be working on something" lifts no hold;
only words that name the issue or its plan do.

- **Do:** before starting an issue, read its whole body, its comments, and each parent (`gh api repos/<owner>/<repo>/issues/<N>/parent`), and skip it when any of them holds it.
- **Do:** when Ezra lifts a hold, edit the holding sentence out of the issue and link his words in a comment, so the next pickup does not skip it.
- **Don't:** treat no assignee, no claim and no open PR as proof that an issue is ready.

## A backlog thread keeps going

The thread that takes the top issue does not stop after one issue or one batch while unowned backlog remains (coordinator correction, 2026-11-05: a backlog thread stopped after finishing one split and a few closes, and had to be told to continue).
When the next issues are large, pick the most tractable and break off a small first slice that ships on its own, then continue to the next.
Stop only when every remaining issue is owned, waits on a person's decision, or cannot be worked with the access the session has, and say which of those it is.
Do not stop merely because the remaining issues look large.

## A waiting thread takes the next issue

Ezra, 2026-12-22: "always be working on something" ([ai-config#6999](https://github.com/Morrison-Lab/ai-config/issues/6999)).
He sent it to the bcs project while its one running thread was stuck on a CI cluster outage and a device approval,
and to the Machine Learning course project the same hour.

A thread whose next step waits on someone or something (a merge line, a decision, CI, an outage, a quota reset, an approval) is not working on that step.
In the same turn, after saying what it waits on, it takes the next unowned issue (`P1`, `P2`, `P3`, then age) and says which.
Before moving on, make sure the waiting issue carries a claim comment or a linked open PR,
so the check does not report it as unowned and nobody duplicates it.
In a project where one thread per item is the practice, the thread asks the coordinator to start the next one instead.

This binds every project's coordinator, not only the one that holds the scheduled task under [Mechanism](#mechanism).
A project with open issues and no hourly check of its own arms one (one per project) over its own repos,
since a scheduled task wakes only the session it was made for.

It licenses no merge and no work the session lacks the access or data for.
When every remaining issue is owned or cannot be worked, say which of those it is.

- **Do:** start the next item while a PR waits for a merge line, even a `FINAL` one.
- **Don't:** treat a `FINAL` report or a passing `no-idle-stop-with-open-pr.py` as leave to stop with unowned backlog.

No hook enforces this.
`no-owner-silence-while-pr-waits.py` covers one case, a PR wait, and only after an hour of silence.
A Stop hook would have to read every open issue with its comments and timeline at each stop, against an API budget all sessions share,
so the hourly check is the enforcement.

## Finding the unowned issues

Run `python3 scripts/check-unowned-issues.py` for the list.
It reads open P1 and P2 issues, and any issue labeled `owed-followup`, in lds, mds, pds, sds, mcs, psw, ai-config, gha, macros, mlg and data571, and drops each one with a linked open PR, a claim comment or the label `file-only`.
It prints a `held` line, not an unowned one, for an issue named by the last commit of a pushed branch that has no PR, for 14 days after that commit.
Read that branch before doing the work again: open its PR, or finish it.
It prints an `on hold` line, with the sentence, for an issue that carries a [written hold](#a-written-hold-keeps-an-issue-out-of-the-backlog) or sits under one that does.
It knows only a few wordings, so read the issue and its parents yourself before starting it.
Pass `--repo` to read a project's own repos, and `--any` to add P3 issues and exit 1 on any unowned one.
A waiting thread picking its next issue passes both, since that issue can be a P3.
It exits 1 when a P1 issue, or an issue labeled `owed-followup`, has been unowned for more than an hour.
It cannot see threads, so the coordinator checks the live thread list for each issue it reports before starting a thread on it.
Otherwise it exits 2 when a repo could not be read.
It always reports the repos it did read, and says why it could not read each other one.
The check works on its own: it does not depend on the scheduled task.

## Holding a finished branch

A thread that has pushed finished work but must wait to open its PR (a PR cap, a stack, an outage) makes the wait visible on the issue.
On 2026-11-11 a thread held its branch for [lds#2342](https://github.com/Morrison-Lab/lds/issues/2342) under the lds PR cap and said nothing there.
A backlog worker redid the work as [lds#2485](https://github.com/Morrison-Lab/lds/pull/2485), and the held branch was thrown away ([ai-config#5697](https://github.com/Morrison-Lab/ai-config/issues/5697)).

- **Do:** post a claim comment ([`claim-pr`](claim-pr.md)) that names the branch and says what the PR waits for, and name the issue in the branch's last commit, which is what the script reads.
- **Do:** before opening a held PR, read the issue's state again and run `git merge-tree --write-tree origin/main HEAD`.
- **Don't:** hold a branch with nothing on the issue, or start an issue the script lists as `held` without reading its branch.

**Reviewers:** when a PR finishes an issue, check that no other pushed branch already held that work, and ask for the claim comment when a description says its work waited for a PR slot.

## Deciding whether an agent is working

Do not rely on `list_threads` with `state: "working"` alone, because it can return an empty list while threads are active (measured 2026-11-05).
Also count any thread with a post or a PR event in the last 15 minutes, and read the live thread list rather than memory.

## An idle loop counts only its own work as busy

A thread or scheduled task that grabs an issue "if nothing is in progress" must read "in progress" as work that loop itself owns: its own claimed issue, its own open PR, its own running step.
On 2026-11-26 the hourly grab task in the lds project counted any lds PR updated in the last 90 minutes as in progress.
Other threads touch PRs every hour, so the task found itself busy at every firing and grabbed nothing from 05:18 to 16:55 PST, and Ezra asked "why hasn't it worked all day".

- **Do:** define the busy test by ownership (this loop's claim comment, this loop's PR, this thread's own pending step), and grab when none of those is live.
- **Don't:** treat repo-wide activity (any PR updated recently, any thread working) as a reason for this loop to wait.

## What the rule does not license

- It does not license merges.
  Merging still needs Ezra's `mwc`, except in repos with a standing grant for fully clean PRs.
- It does not relax the other limits: issue first, small PRs, no scope creep, FERPA, no Claude in Chrome, no force-push, no push to main.
- It does not apply when every open issue is owned.
  Then there is no unowned backlog to work.

## Owners stay active

Checking that some thread is working is not enough ([ai-config#5088](https://github.com/Morrison-Lab/ai-config/issues/5088)).
On 2026-11-07 the ids owner thread sat idle from 09:56Z to 19:20Z while its repo had open issues and PRs, and the check said "no action" because other threads were working.

Every hourly run also reads the last activity of each owner thread listed in project memory.
It restarts any owner with no post or PR event in the last 60 minutes whose repo has an open issue or PR, by messaging that thread or starting a replacement.
An owner whose repo has nothing open is left alone.
"Any thread working" never ends the run early.

A coordinator also restarts any thread, owner or not, that stopped with work still queued,
such as one whose last report says `Not a clean stopping point`.
It does so when it sees the report, without waiting for an hourly run or the 60 minutes.
It [reads that thread's transcript first](status-requests-act.md#read-a-threads-transcript-before-nudging-it),
and leaves alone a thread that the transcript shows will wake by itself (a pending timer, PR event or background task)
or is waiting on an open decision card.

Neither restart overrides a hold.
A thread or project the user [paused](../../skills/pause/SKILL.md) or told to stop stays stopped,
and under a [freeze](freezes-allow-filing.md) or [`finish-wave`](../../skills/finish-wave/SKILL.md), a restart starts no work that the hold bars.

- **Do:** message the stopped thread with its next queued item.
- **Don't:** leave it stopped because nothing woke the coordinator about it.

## Mechanism

An hourly scheduled task, `trig_01N2XJVzro32Mtpv6ZrGLKPu`, fires into the project coordinator session ([ai-config#4968](https://github.com/Morrison-Lab/ai-config/issues/4968), created 2026-11-05 with Ezra's OK).
Each firing has the coordinator run the check above.
The coordinator starts a thread on every issue the check reports as overdue, whether or not other threads are working.
It also starts a thread on the top unowned issue, whether or not other threads are working.
Its prompt exists only in the scheduled task, so this file holds the source text, and the task is updated from it.
Step 2 of the prompt below still opens "if no thread is working", which [The rule](#the-rule) forbids;
the next edit of the live task should drop that condition.
Prompt as of 2026-11-29 (read back from the live task after the edit):

> Hourly backlog check (Ezra's rule, ai-config#4967 / #4968 / #5088).
> Step 1, owners: read the last activity of every owner thread listed in project memory with read_thread, not list_threads with state "working", which can return empty.
> Also list resolved threads (list_threads with state "done", plus include_pull_requests where offered) and pick out every resolved thread that still has an open PR (Ezra 2026-11-29 12:55 PM "yes", REOPEN ON RESUME).
> Reopen each such thread first, then restart it.
> Restart any owner or reopened thread with no post or PR event in the last 60 minutes whose repo has an open issue or PR, by message_thread or a new thread, and say which you reopened and restarted.
> Whenever you send new work to a resolved thread, reopen it in the same turn.
> Step 2, backlog: if no thread is working, find the top open lds issue that no thread, open PR or claim comment owns and that is not blocked: rank lds issues by P1, P2, P3 label, then by age (Ezra 2026-11-15: "yes for this project lds is top priority").
> Only when no lds issue is unowned and unblocked, fall back to the other project repos (mds, pds, sds, mcs, psw, ai-config, gha, macros), ranked the same way.
> Check live PR and thread state first rather than trusting memory.
> Start a thread on it.
> Standing limits apply: issue first, small PRs, no merges without mwc or a standing grant, FERPA, no browser use, never Codex, never force-push or push to main.
> Reply "no action" only after step 1 reopened and restarted nothing and step 2 found nothing to start.

The task's prompt can be changed only from the session it posts into, or by a thread that passes `ask_owner: true` to `update_trigger`, which shows Ezra a card to allow the exact change.

"No browser use" in that prompt means the Claude in Chrome plugin (Ezra, 2026-11-19: "i meant the claude in browser plugin");
the next edit of the live task should say "no Claude in Chrome" instead.

That prompt predates the label `file-only`, so the next edit of the live task should add "and that is not labeled `file-only`" to step 2.
It should also add "and that carries no written hold, on itself or on a parent issue".
Until then `hooks/no-start-on-file-only-issue.py` denies a start on a `file-only` issue.
No hook reads a written hold, so the thread that is about to start the issue checks for one.

No hook starts a thread on an unowned issue, so the scheduled task is the only enforcement, in cloud sessions and on a device.
Update or delete that task rather than adding a second one.

## Reopen a resolved thread before sending it new work

Ezra, 2026-11-29 12:55 PM, "yes" to "always reopen a thread when sending it new work, and have the hourly check also look at resolved threads that still have open PRs".
The thread "Work the top unowned lds issue" was resolved, then sent more work on lds#3241 without being reopened.
It went quiet waiting on CI, and the hourly check skipped it because it was resolved.

- **Do:** call `set_thread_resolved` with the thread's `thread_id` and `resolved: false` in the same turn, before the `message_thread` that gives it new work.
- **Do:** in the hourly check, list resolved threads with their PRs, and reopen and restart each one that still has an open PR.
- **Don't:** rely on the send to reopen the thread, or skip a thread in the hourly check because it is resolved.

`hooks/require-reopen-before-resuming-thread.py` denies `message_thread` to a thread the transcript last shows resolved, by a `set_thread_resolved(true)` call or a `list_threads` row, until a `set_thread_resolved(false)` call reopens it.
It cannot see a thread resolved by the person or in an earlier session, so the hourly check's resolved-thread step is the backstop.

A `list_threads` page reads only the most recently started threads (its result says so), so a check that reads one page misses an old thread.
The thread that owned mlg#336 started on 2026-11-09 and sat resolved with that PR open for twelve days ([ai-config#6224](https://github.com/Morrison-Lab/ai-config/issues/6224)).

- **Do:** in the hourly check, run `python3 scripts/open-prs-by-thread.py` from an ai-config checkout.
  It lists every open PR whose attribution block links a thread, keyed by thread id, and exits 2 when the read is incomplete.
  Reopen and restart each listed thread of this project that is resolved.
- **Don't:** read only the first page of `list_threads` and conclude that no resolved thread owns an open PR.

`hooks/no-resolve-with-open-pr.py` denies `set_thread_resolved(true)` while the thread owns an open PR, by the same live read, and denies when the read fails.

## While a PR waits, report hourly and keep working

[ai-config#5116](https://github.com/Morrison-Lab/ai-config/issues/5116).
On 2026-11-08 an owner thread posted nothing for 90 minutes while its PR waited in the merge queue, and the coordinator's hourly check could not tell a queued thread from a stalled one.

- **Do:** while a PR waits, take the next backlog item, and post one status to the coordinator per hourly check, naming the PR, its head and what it waits on.
- **Don't:** go silent because the PR is queued, or merge main into a queued PR that is already clean.

`hooks/no-owner-silence-while-pr-waits.py` blocks a stop once per user turn when the thread has created or subscribed to a PR, has not resolved itself, and its last `post_message` or `message_coordinator` is over an hour old.
A Stop hook can read that time, because every transcript entry carries a timestamp.
It cannot read whether the PR is still open, so a merged PR in an unresolved thread also triggers it.
Cloud sessions load hooks too (measured 2026-10-08, [#2004](https://github.com/Morrison-Lab/ai-config/issues/2004)), but a cloud project thread can lack a transcript on disk (measured 2026-12-15 and 2026-12-16, [#6772](https://github.com/Morrison-Lab/ai-config/issues/6772)).
This hook allows the stop there, so the hourly check above is the enforcement.

## Never end a turn on an idle PR with nothing to wake you

[ai-config#6506](https://github.com/Morrison-Lab/ai-config/issues/6506).
On 2026-12-04 the thread driving lds#3710 reported that every check passed except the review gate, marked its checklist done, and ended its turn with its own next steps undone.
macros#477 sat about 85 minutes with green CI because nothing started its review.
In both, the PR subscription had nothing to deliver: it wakes a thread only on an external event, such as a check finishing or a comment, and no check was running.

- **Do:** before ending a turn with an open PR you drive, take its next step yourself (request or re-run the review, run the fully-clean checker, push the fix), or report it FINAL with the exact merge line, or arm `send_later` for the step that has to wait and say when it fires.
- **Don't:** end the turn on a subscription alone when no check is running on the head, or mark every checklist step done while the PR is open and not FINAL.

`hooks/no-idle-stop-with-open-pr.py` blocks such a stop once per turn, by a live read of the PR and its head's check runs.

## Never end a turn with an open checklist step and nothing to wake you

[ai-config#6899](https://github.com/Morrison-Lab/ai-config/issues/6899).
On 2026-12-17 a thread posted "Next is the rest of lds#3843, and then the remaining per-site issues.", ended its turn, and sat idle for about an hour until Ezra asked whether it was working.
Its checklist still had that step unstarted.
A checklist lists only the agent's own steps, so an open step at the end of a turn is owed work, whatever the closing sentence says.

- **Do:** end a turn only when every checklist step is done, or when the closing message names what the open step waits on and something will wake the thread (a pending `send_later`, a PR subscription, a background task, a decision card, or a question to the person or coordinator).
- **Don't:** close on an announcement of the next step ("Next is X", "X is next", "Still to do: X") and end the turn with that step open.

`hooks/no-idle-stop-with-open-step.py` blocks such a stop once per turn, from the latest checklist in the transcript, whatever the closing wording.

## Never end a turn on a question while launched work is still running

[ai-config#1774](https://github.com/Morrison-Lab/ai-config/issues/1774).
Twice on 2026-08-19/20 a session ended a turn with "I'll keep digging unless you'd rather..." while a SLURM array it had launched was still running.
Nothing woke it, and the user had to send `status?` both times: 2.5 hours and 2 hours were lost against a hard deadline.

- **Do:** after launching work the harness does not track (`sbatch`, `condor_submit`, `nohup`, a background `codex exec`), arm a `Monitor` or `send_later` that resumes you, or check the work and report whether it finished, before the turn ends.
- **Don't:** close a turn on a question or an offer ("want me to...?", "unless you'd rather") while that work is still running and nothing will wake you.

`hooks/no-stall-with-work-in-flight.py` blocks such a stop once per turn, from the launch, wake and closing message in the transcript.

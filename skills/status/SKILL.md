---
name: status
description: "Diagnose stalls, resume dropped work, and report status."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# status (Status Update and Recovery)

Inspect conversation history, active processes, and live repository/forge state to deliver an authentic status update.
If the agent became stuck, frozen, or dropped the ball in previous turns, diagnose the stall and resume the dropped work immediately.

## When this fires

- "status", "status update", "progress update", "what's the status", "where are we"
- "are you stuck", "are you frozen", "did you drop the ball", "what happened"
- Any general inquiry about the state of ongoing work or current turn progress

## Procedure

### 1. Inspect the transcript for stalls and dropped balls

Before polling forge or CI state, review recent session turns in the conversation transcript (`transcript.jsonl` or conversational turn history):
1. **Unhandled tool failure:** Did a command, API call, or script return an error, auth failure, rate limit, or denial that was never diagnosed or retried?
2. **Abandoned or forgotten subagent/task:** Was a subagent dispatched or background job started that completed or hung without the conductor processing the result?
3. **Unarmed pause:** Did the agent end its previous turn without arming a wake mechanism (timer or monitor) while work remained queued?
4. **Unfulfilled commitment:** Did the agent announce an action ("I'll start on X", "I will push after review") but stop without doing it?
5. **Frozen or silent stall:** Did execution pause mid-stride without completing the planned task?
6. **Cloud thread refusing every tool call:** Does a project thread's transcript show "can't load its hook settings" or a hook list "more than a session takes"?
   Check the account-synced ai-config copy's age before blaming `main`, and have Ezra press **Update** on the plugin card if it predates the fix.
   [`memories/claude-app-projects.md`](../../memories/claude-app-projects.md), "Project threads run the account-synced ai-config copy", has the procedure.

If any dropped ball or stall occurred:
- State what failed or where execution paused.
- **Resume immediately:** In this very same turn, re-run the failed step, resolve the error, or continue the interrupted workflow.
  Never make status report-only when work was dropped.

### 2. Inspect live workspace and git state

Run local git checks:
```bash
git status --short
git log -n 3 --oneline
git worktree list
```
Verify whether any uncommitted edits, unpushed commits, or detached worktrees exist.

### 3. Inspect live forge and CI state

If working on a PR or issue:
- Check if the PR is still open:
```bash
gh pr view <N> --json state,title,headRefOid   # VIEW_PR
```
- Check CI status:
```bash
gh pr checks <N>   # PR_CHECKS
```
- Parse the latest review comments on HEAD to ensure no unresolved findings remain.

### 3a. Audit thread model choices (coordinators)

In a session that starts threads, check that each launch chose its model deliberately (Ezra, 2026-12-02: "what can ensure you actually choose explicitly and consciously each time?";
ai-config#6328).
This is the review layer behind `hooks/require-model-choice.py` and `hooks/check-thread-launch-model.py`, and it does not depend on either hook having run.

```bash
python3 scripts/audit-thread-model-choice.py
```

It exits 1 on a launch with no `model`, an incomplete `Model-fit:` line, or a reason another launch shares word for word, and 2 when it found no launch to examine.
In a project, also read the root message of each thread started since the last audit (`list_threads`, then `read_thread`) for the same line, since a launch from another session is not in this transcript.
Report each problem, and fix the launch side (the brief template, the skill or the hook) rather than the one thread.

Before calling another thread stalled, idle or blocked, or nudging it,
read its session transcript with `list_events` (`kinds` `system`, `result`, `other`),
and cite the event that shows the cause ([`status-requests-act`](../../shared/workflow/status-requests-act.md#read-a-threads-transcript-before-nudging-it); ai-config#6753).
A status report that links a thread `list_threads` showed as `blocked` is refused until that read is done (ai-config#6910), so read first, then write the report.

A coordinator also restarts a thread that stopped with work still queued,
with the exceptions in [Owners stay active](../../shared/workflow/keep-agent-on-backlog.md#owners-stay-active).

### 3b. Find asked-for work whose blocker cleared

List each issue Ezra asked for whose blockers have all closed
but which no PR has started ([`freezes-allow-filing`](../../shared/workflow/freezes-allow-filing.md#start-the-filed-work-when-its-blocker-clears); ai-config#6333).

```bash
python3 scripts/find-unstarted-unblocked-asks.py -R <owner>/<repo>
```

Pass `-R` once for each repository the session works in.
It exits 1 when it lists an issue, including one marked "unsearched" because its mention search failed, 2 when another GitHub read failed (the issue list, a dependencies listing or a timeline), and 0 otherwise.
It also lists an issue whose blocker it could not read ("unreadable"), whose blocker PR closed without merging ("abandoned"), or whose search for mentions failed ("unsearched").
For each issue it lists, first search main for the change the issue describes, since work can land without naming its issue.
Then start the work in this turn, under step 4, or close the issue as done with the commit that did it, and report either in the past tense.
An unreadable or abandoned blocker gets read by hand, and an unsearched issue gets the search by hand.

### 4. Advance work and arm a wake mechanism if waiting

- If concrete actions are ready (tests to run, review findings to fix, branch to push, PR to merge), execute them in the same turn.
- If legitimately waiting for external automation (e.g. CI running, remote review in progress), ensure an active wake timer or monitor is armed with `schedule`.
- If the CI is offline, backlogged, queued for long or never started, run the same checks locally in this turn and keep working ([`run-checks-when-ci-stalls`](../../shared/workflow/run-checks-when-ci-stalls.md)).
  Report the result as "clean locally, CI pending", never as fully clean.

### 5. Report concise, dated status

Conclude with:
- What was diagnosed and resumed (if a stall occurred).
- Current live state (PR#, CI state, review verdict).
- Clock time in Pacific Time (`TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"`).
- Explicit `**Stopping Point**` declaration stating whether the session is done or ongoing.

- **Do:** check the transcript for unhandled errors, forgotten subagents, or unarmed pauses before reporting status.
- **Do:** resume stalled or dropped work immediately in the same turn.
- **Do:** report fresh live state rather than echoing stale cached facts.
- **Don't:** treat a status request as report-only when the agent previously froze or dropped the ball.
- **Don't:** ask the user for permission to resume work that was already queued or promised.

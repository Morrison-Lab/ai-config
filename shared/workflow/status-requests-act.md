# Status requests do not make issues report-only

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#status-requests-do-not-make-issues-report-only) to keep it out of the
always-loaded context; that section keeps the rule's one-sentence core and a
link here.

Treat a request for status as a request to inspect live state and finish every
safe, in-scope, concrete action that inspection reveals. A report is the recap
after the work, not a substitute for it. When an issue cannot be fixed
directly, carry it forward with an actual next action. **Every issue noticed,
however small or outside the current task's scope, must at minimum be filed in
the owning GitHub, GitLab, or equivalent tracker.** File it before reporting
it; use the correct private tracker and redact sensitive details when needed.

A status report never lists a PR or MR as waiting on human review without a clean automated review on its latest commit;
when that review has not run, start it under the conditions in [`automated-review-before-human`](automated-review-before-human.md).

## "Needs you" means actionable now

Ezra, 2026-12-08: "why did you say it needed me?", about a status post that listed a PR under "Needs you" while the same line said it was rerunning checks before his merge.
An item whose checks are still running, or that is not yet clean, needs nobody: the agent is still working it.

- **Do:** list under "Needs you" only what the user can act on now, such as a clean PR awaiting a merge word, an open decision card or a sign-in.
- **Do:** list anything still running, pending or not yet clean under "Still working", and keep driving it.
- **Don't:** list a PR as needing the user "once it's clean" or "after the checks finish".

`hooks/no-premature-needs-you-in-chat.py` denies a chat post whose "Needs you" section, or a line saying something needs the user, also says the item is still in flight.

## Read a thread's transcript before nudging it

Ezra, 2026-12-15: "always look under the hood" ([ai-config#6753](https://github.com/Morrison-Lab/ai-config/issues/6753)).
Three project threads sat about nine hours in `blocked`.
The coordinator nudged them twice and read only their thread posts, which said nothing, because every tool call in those sessions was refused.
The cause showed only in each session's transcript: a `system` warning that the machine's hook list could not be used, then a `result` whose `permission_denials` listed every call of the turn.

Writer: before messaging a thread to resume it, or reporting it as stalled, idle, stuck, blocked or done, read its session transcript and act on the cause.
Find its `session_id` with `list_threads`, then call `list_events` with `kinds` including `system`, `result` and `other`, paging back with `before_id` as [`skill-audit`](../../skills/skill-audit/SKILL.md) describes.
Say which kind of `blocked` it is, waiting on the user or refused calls, and cite the event by time and content.
A session whose tool calls are all refused cannot be nudged back to work: replace it with a fresh thread and say why.

- **Do:** call `list_events` on the thread's session, cite the event in the nudge or report, and act on it.
- **Don't:** send a second nudge, or report a thread as stuck, idle or blocked, from its thread posts or its `list_threads` state alone.

Gate: [`hooks/no-thread-nudge-without-transcript-read.py`](../../hooks/no-thread-nudge-without-transcript-read.py) denies a `message_thread` without an `Intake:` line unless `list_events` read the target thread's session since the last user message.
A message carrying an `Intake:` line hands the thread new work and is exempt.
The same hook denies a `post_message` or `edit_message` that links a thread a `list_threads` result last showed as `blocked` until `list_events` read that thread's session ([ai-config#6910](https://github.com/Morrison-Lab/ai-config/issues/6910)).
A report that names a stalled thread without linking it is wording, and only the reviewer below catches it.
Reviewer: [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#thread-nudged-without-its-transcript) flags a stall report or nudge that cites no transcript event, and one that ignored what the transcript showed.

## Examine the transcript for stalls, freezes, and dropped balls

When a user asks for a "status update", "status?", or "how is it going", the inquiry is often prompted because the agent stopped responding, lost momentum, or paused unexpectedly.
Never limit a status check to passive reporting or live forge polling alone: examine the conversation transcript and turn history to determine if the agent got stuck, frozen, or dropped the ball.

Check for these dropped-ball patterns in recent turns:
1. **Unhandled tool failure or denial:** A command or tool call errored (e.g. auth failure, rate limit, permission denial, syntax error) and the agent stopped without diagnosing, fixing, or retrying it.
2. **Abandoned background task or subagent:** An asynchronous task or subagent was launched or notified, but was never polled, checked, or integrated into the main pipeline.
3. **Unarmed pause:** The session paused or returned control to the user without arming a timer or wake mechanism while work remained queued.
4. **Unfulfilled commitment:** An assistant turn announced an intended step (e.g. "I will push after review", "Starting on X") but stopped without executing it.
5. **Passive status repetition:** The agent previously repeated that something was in progress without inspecting whether it had completed, stalled, or failed.

When a stall or dropped ball is discovered:
- **Diagnose the failure:** Name what failed and why progress halted.
- **Resume immediately:** Do not ask for permission to continue or end the turn with a passive status report.
  Perform the dropped or next concrete action in that very same turn.

- **Do:** examine recent transcript turns and tool results to detect whether previous turns froze, errored, or dropped the ball before reporting status.
- **Do:** resume stalled or dropped work immediately in the same turn instead of waiting for a separate user prompt.
- **Do:** fix an actionable CI defect, review finding, or configuration gap
  before reporting it as status; revalidate and continue the sweep.
- **Do:** turn an issue outside current authority into a filed/routed blocker,
  not an unowned observation.
- **Do:** file every noticed issue in its owning tracker, even when it is
  trivial, already fixed locally, or outside the active task.
- **Don't:** treat "status update" as passive report-only when the transcript reveals a dropped ball or an unhandled failure.
- **Don't:** repeat cached or previous status without checking whether the in-flight step finished, stalled, or crashed.
- **Don't:** interpret "status" as report-only after discovering a concrete,
  safe, in-scope repair.
- **Don't:** end with "this failed" or "this needs a fix" when the fix is
  available to perform in the same turn.
- **Don't:** leave a noticed issue as chat prose because it seems too small or
  too far outside the current scope to track.

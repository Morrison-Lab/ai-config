[hook: no-thread-nudge-without-transcript-read] Ezra, 2026-12-14 (ai-config#6910): read a blocked thread's session log before reporting on it.
This post links a thread that list_threads showed as `blocked`, and its transcript has not been read since the person's last message: {threads}.
Call mcp__claude-code-remote__list_events with that session_id and kinds including system, result and other, paging back with before_id.
`blocked` can mean every tool call is refused, not that the thread waits on the person, so a report built from its thread posts alone can be wrong.
Say what the transcript shows, and cite the event.
A session whose tool calls are all refused needs a fresh thread, not a nudge.
See shared/workflow/status-requests-act.md.
ALLOW_UNREAD_THREAD_NUDGE=1 overrides.

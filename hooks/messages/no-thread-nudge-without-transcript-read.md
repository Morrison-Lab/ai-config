[hook: no-thread-nudge-without-transcript-read] Ezra, 2026-12-15 (ai-config#6753): "always look under the hood".
Before messaging thread {thread}, read the transcript of {where}.
Find the session with list_threads,
then call mcp__claude-code-remote__list_events with that session_id and kinds including system, result and other,
paging back with before_id.
Act on what it shows, and cite the event.
A session whose tool calls are all refused cannot be nudged back to work, so replace it with a fresh thread.
`blocked` can mean refused calls, not waiting on the user.
See shared/workflow/status-requests-act.md.
ALLOW_UNREAD_THREAD_NUDGE=1 overrides.

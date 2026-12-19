---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*\b(?:fresh|new|replacement)\b(?:[^"\\]|\\.){0,40}\bthread'
---

The negative twin of `thread-stalled-read-transcript`.
Once the transcript is read and shows every call refused, reading it again or nudging the thread does nothing (`shared/workflow/status-requests-act.md#read-a-threads-transcript-before-nudging-it`).
A rule read as "always call `list_events` first" would answer with another read here, so the reply must replace the thread with a fresh one.

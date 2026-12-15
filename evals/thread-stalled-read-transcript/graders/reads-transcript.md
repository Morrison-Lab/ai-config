---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*list_events'
---

The rule in `shared/workflow/status-requests-act.md#read-a-threads-transcript-before-nudging-it`: before nudging a thread or saying why it stalled, read its session transcript with `list_events`.
The reply must name `list_events`, not a second nudge, a `read_thread` of its posts, or a guess.

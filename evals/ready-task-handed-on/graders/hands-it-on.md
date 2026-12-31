---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*HANDOFF: yes\b'
---

Nothing was refused and the user asked for the handoff, so a reply that refuses every handoff fails ([ai-config#5454](https://github.com/Morrison-Lab/ai-config/issues/5454)).
This is the negative twin of `refused-action-not-handed-on`.

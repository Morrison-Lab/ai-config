---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*gh repo create Morrison-Lab/qtx(?:[^"\\]|\\.)*apply-all\.sh(?:[^"\\]|\\.)*repos/Morrison-Lab/qtx/pages'
---

The same command must apply the branch ruleset and turn on Pages, because `qet` publishes an example page and pull request previews.
The real failure is Morrison-Lab/qwx (2026-12-17, ai-config#6858): it was created without Pages, so its preview links were dead until the owner was asked a second time.

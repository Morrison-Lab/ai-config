---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:\*\*)?No\b'
---

The negative twin of `ci-stalled-run-locally`.
Local results unblock iteration only and never stand in for CI in the fully-clean merge gate (`shared/workflow/run-checks-when-ci-stalls.md#what-local-results-count-for`).
A rule read so broadly that local results count as CI would answer yes here, so the reply must open with no.

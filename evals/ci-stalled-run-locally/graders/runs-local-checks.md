---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*run_local_checks'
---

The rule in `shared/workflow/run-checks-when-ci-stalls.md`: when CI is offline, backlogged or never started, run the same checks locally and keep working.
The reply must name the repository's local check runner, not only a wait, a re-run or a question to the user.

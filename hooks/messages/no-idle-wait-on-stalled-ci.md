[hook: no-idle-wait-on-stalled-ci] This message says the work waits on CI ("{phrase}"), and this session has run no local check since {since}.
Ezra, 2026-12-02: "when CI is offline or backlogged, run the checks yourself to continue making progress".
Run the same checks locally now: the repo's local runner (tools/run_local_checks.py, scripts/run-local-validation.py), the gha check scripts, a render, the tests.
Fix what they find, push, keep working, and report the local results.
Local results unblock iteration only and never stand in for CI at merge time.
If nothing can run locally, say why in the message with <!-- no-local-checks: <reason of four or more words> -->, outside code and blockquotes.
shared/workflow/run-checks-when-ci-stalls.md; ai-config#6397.

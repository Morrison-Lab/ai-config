[hook: no-premature-needs-you-in-chat] This post lists an item as needing the user while it is still in flight (checks running, not clean yet).
Ezra, 2026-12-08: "why did you say it needed me?", about a PR listed under "Needs you" that was still rerunning its checks.

Put an item under "Needs you" only when the user can act on it now: a clean PR waiting for a merge word, a decision card, a sign-in.
Move anything still running, pending or not yet clean under "Still working", and keep driving it (shared/workflow/status-requests-act.md#needs-you-means-actionable-now).

ALLOW_PREMATURE_NEEDS_YOU=1 overrides a false positive.

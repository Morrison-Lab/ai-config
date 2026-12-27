Run {run} checked {old}, which is no longer the head of its pull request: {prs}.
A rerun of it says nothing about the current head.
Where the workflow keeps one run per PR, the rerun also cancels the run on the current head (ai-config#7030).

Read the PR's head again, then rerun the run whose `head_sha` matches it, or leave the current head's own run to finish.

If the outdated run is the one you want, rerun it from the shell with `ALLOW_STALE_RERUN=1` right before `gh`.
A rerun through an MCP tool has no override.
Rule: shared/workflow/self-review-fallback.md.

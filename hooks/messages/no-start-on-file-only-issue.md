[hook: no-start-on-file-only-issue] This call starts work on an issue that Ezra asked only to have filed:

{issues}

The `file-only` label means that the issue waits for Ezra to say start (ai-config#7767).
"File it", "always be working", an empty queue and a coordinator's note are not that word.

- If Ezra has not said to start it, leave it filed, and take another issue.
- If Ezra has said so in their own words, remove the label, link those words in a comment on the issue, and try again.
- If this work does not do any of that issue, write "Related to <issue>" in the PR body.
  That form is the only one that passes.

Rule: shared/workflow/start-or-file.md.

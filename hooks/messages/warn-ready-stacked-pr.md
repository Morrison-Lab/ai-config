[hook: warn-ready-stacked-pr] This opens a pull request against `{base}`, not as a draft.
If `{base}` is another open PR's branch, this PR is stacked.
A person can merge it into that branch after the branch has merged,
and its commits then never reach the default branch (mds#928).

Open it as a draft: `--draft`, `-F draft=true` on `gh api`, or `draft: true` on the MCP tool.
If it is already open, convert it:
`gh api -X POST repos/O/R/pulls/N/ccr/convert_to_draft` in a cloud session, or `gh pr ready N --undo` elsewhere.
Mark it ready once the base has merged and it targets the default branch.

Ignore this if you, and no person, will merge the whole stack,
or if `{base}` is this repository's default branch or another long-lived one.
See shared/workflow/surface-merge-order.md.

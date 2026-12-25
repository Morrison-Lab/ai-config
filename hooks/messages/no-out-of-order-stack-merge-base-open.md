PR {num} is stacked on `{base}`, the branch of open PR #{other}, not on the default branch.
Merging it now puts its commits on that branch instead of the default one (ai-config#5793).

Merge #{other} first, with a merge commit (`--merge`, or `merge_method=merge`).
Then check that GitHub moved PR {num} to the default branch, and move it yourself if it did not
(`gh api -X PATCH repos/<owner>/<repo>/pulls/{num} -f base=<default branch>`).
Run the clean checker on PR {num} again before you merge it.

If the user asked for PR {num} to go into `{base}`, merge from the shell with `ALLOW_STACK_MERGE=1` before the command.
A merge through an MCP tool has no override.
Rule: shared/workflow/surface-merge-order.md.

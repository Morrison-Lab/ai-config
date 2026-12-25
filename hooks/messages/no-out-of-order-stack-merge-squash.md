Open work is stacked on this PR's branch `{head}`: {other}.
A {method} merge of PR {num} gives its commits new ids, and the stacked branch still holds the old ones,
so it conflicts on every file that both changed (ai-config#5793, ai-config#1950).

Merge PR {num} with a merge commit instead: `--merge`, or `merge_method=merge`.
Keep the branch `{head}` until the stacked work has moved to its new base.

If the user asked for a {method} here, merge from the shell with `ALLOW_STACK_MERGE=1` before the command.
A merge through an MCP tool has no override.
Rule: shared/workflow/surface-merge-order.md.

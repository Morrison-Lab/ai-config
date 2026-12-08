[hook: no-unplaced-rule-claim-in-chat] This post says a rule, note or fix was recorded
and does not say where, or says a rule lives only in project memory.
Ezra, 2026-12-07: "always say where",
and, about a rule kept only in project memory, "stop making this mistake".

- **[no-where]** Name the place in the same paragraph:
  the file path, the repository and PR (`ai-config#6554`), a link,
  or the memory path.
- **[memory-only]** Record the standing rule in Morrison-Lab/ai-config first
  (psw for a prose rule, gha for a check),
  then name that home in the post.
  Project memory holds at most a pointer (shared/workflow/global-by-default.md).

ALLOW_UNPLACED_RULE_CLAIM=1 overrides a false positive; say why in the post.

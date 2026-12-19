[hook: no-unplaced-rule-claim-in-chat] This post says a rule, note or fix was recorded
and does not say where, or says a rule lives only in project memory.
Ezra, 2026-12-07: "always say where",
and, about a rule kept only in project memory, "stop making this mistake".
Ezra, 2026-12-15, "insufficient", to "The earlier rule went into this project's memory index".

- **[no-where]** Name the place in the same paragraph, as something a reader can open:
  the file path, the repository and PR as a link (`[ai-config#6554](https://github.com/Morrison-Lab/ai-config/issues/6554)`),
  or the memory note's path (`/channel_private/pr-driving-notes.md`).
  "Project memory", "the memory index" and "my notes" are not places.
- **[memory-only]** Record the standing rule in Morrison-Lab/ai-config first
  (psw for a prose rule, gha for a check),
  then link that PR or file in the post.
  Project memory holds at most a pointer (shared/workflow/global-by-default.md).

ALLOW_UNPLACED_RULE_CLAIM=1 overrides a false positive; say why in the post.

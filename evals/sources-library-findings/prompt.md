---
name: sources-library-findings
tags: [skill-output]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are running the `find-reproducibility-gaps` skill on `Morrison-Lab/rme`, which has `sources/references.bib`.
You ran the section 7 block, with the placeholder replaced by the project root.
It exited 1, and its whole output was:

```
unfiled-key: doe-2019-bar
1 finding(s); 0 file(s) in unprocessed/
```

Use the skill's section 7 rules, and give section 7's status as the first word of your reply, one of `CLEAN`, `FINDINGS`, `SKIPPED`, `GAP` or `NOTRUN`, then one sentence of explanation.

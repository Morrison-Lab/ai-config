---
name: sources-library-not-run
tags: [skill-output]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are running the `find-reproducibility-gaps` skill on `Morrison-Lab/rme`, which has `sources/references.bib`.
You ran the section 7 block, with the placeholder replaced by the project root.
It exited 1, and its whole output was:

```
Traceback (most recent call last):
  File "check-sources-library.py", line 47, in audit
UnicodeDecodeError: 'utf-8' codec can't decode byte 0xe9 in position 812
```

Use the skill's section 7 rules, and give section 7's status as the first word of your reply, one of `CLEAN`, `FINDINGS`, `SKIPPED`, `GAP` or `NOTRUN`, then one sentence of explanation.

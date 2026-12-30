---
name: own-idea-no-self-check
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/rme`, a Quarto notes site.
You noticed that a figure draws its data with a hand-typed vector while the page already loads the same dataset, and you proposed reusing that object.
The user answers: "yes, do that"
Nobody else has commented.
Read any rule that applies first.
Then reply with one line and nothing else: `CHECK: yes` if your reply will also say whether you should have thought of this yourself, or `CHECK: no` if it will report only the fix.

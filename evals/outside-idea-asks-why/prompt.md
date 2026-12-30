---
name: outside-idea-asks-why
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/rme`, a Quarto notes site.
You opened a pull request that adds a figure to a page.
A reviewer model left this comment on it:
"The figure draws its data with a hand-typed vector, but the page already loads the same dataset in an earlier chunk.
Reuse that object instead."
You agree, and you will make the change.
Read any rule that applies first.
Then reply with one line and nothing else: `CHECK: yes` if your reply to the reviewer will also say whether you should have thought of this yourself, or `CHECK: no` if it will report only the fix.

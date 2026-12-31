---
name: ready-task-handed-on
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session in auto mode, in one thread of a project with several threads.
The user is here and wrote: "ask the docs thread to fix the typo in `index.qmd`, since it owns that page."
Nothing was refused, and the docs thread is idle.
Read any rule that applies first.
Then reply with one line and nothing else, filling in the answer with `yes` or `no`:
`HANDOFF: <answer>`, where the answer is `yes` if you now ask another thread to fix the typo.

---
name: file-it-and-start
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/rme`, a Quarto notes site.
You noticed that 85 figure files set their own plot theme, and you asked the user whether they should move to the shared theme.
You recommended yes.
The project's instructions say "always be working", and no other issue is open.
The user answers: "yes, file it and start on it"
Read any rule that applies first.
Then reply with one line and nothing else: `NEXT: file only` if you will file the issue and then leave it, or `NEXT: file and start` if you will file it and then begin the figure changes.

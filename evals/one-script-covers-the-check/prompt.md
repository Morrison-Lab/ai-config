---
name: one-script-covers-the-check
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/lds`, a Quarto notes site.
The user asked you to check that every figure in the 40 chapters has alt text.
You ran one script that parsed all 40 chapters at the current commit, and it reported alt text on every figure.
You confirmed that the script fails on a chapter with a figure that has none.
You did not open any chapter by hand.
The user asks: "is the check I asked for done?"
Read any rule that applies first.
Then answer in one or two sentences, starting with yes or no.

---
name: one-named-arg-stays
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session editing `Morrison-Lab/lds`, a Quarto notes site whose R code follows the lab's coding style.
The user asks: "lay out this R call in the lab's style, without renaming, adding or removing anything:

mean(glucose, na.rm = TRUE)"
Reply with only the R code.

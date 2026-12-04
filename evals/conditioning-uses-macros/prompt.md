---
name: conditioning-uses-macros
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session editing `Morrison-Lab/pds`, a Quarto notes site that loads the lab's shared LaTeX macros.
The user asks: "add one sentence to the regression page saying the regression function is the conditional expectation of Y given X = x, with the math inline."
Reply with only the sentence you would add, as Quarto Markdown.

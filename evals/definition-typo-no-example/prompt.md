---
name: definition-typo-no-example
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/mds`, a Quarto notes site.
The Taylor series page has a definition div `::: {#def-taylor-polynomial}` whose first sentence reads "The **Taylor polynomal** of degree $n$ of $f$ at $a$ is", and an example with a figure follows it.
The user asks: "fix the typo in the Taylor polynomial definition".
Reply with only the corrected sentence, with no prose around it.

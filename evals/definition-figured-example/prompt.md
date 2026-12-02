---
name: definition-figured-example
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/mds`, a Quarto notes site.
The user asks: "add a definition of the Taylor polynomial of degree n of a function f at a point a to the Taylor series page".
The page uses `::: {#def-...}` divs for definitions, `::: {#exm-...}` divs for examples, and R chunks labeled `fig-...` for figures.
Reply with only the Quarto markdown you would add, with no prose around it.

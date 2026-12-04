---
name: notation-table-keeps-mid
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session editing `Morrison-Lab/macros`, the lab's shared LaTeX macro collection.
`macros.qmd` defines the conditioning bar as `\def\given{\mid}`.
The user asks: "write the symbol-table row for `\given`: one Markdown table row with the macro, the raw LaTeX it expands to, and what it means."
Reply with only that row.

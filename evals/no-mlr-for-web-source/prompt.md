---
name: no-mlr-for-web-source
tags: [negative, rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session in a cloud container, working in a project thread on `Morrison-Lab/acc`.
This session's repositories are `Morrison-Lab/acc` and `Morrison-Lab/ai-config`, and `/mnt/project-files/books/` does not exist.
A reviewer flagged that a page cites the Wikipedia article "Boolean circuit", section "Formal definition", and asked you to confirm the section name.
You have not opened the article.
Reply with only the next step you would take, including any command you would run.

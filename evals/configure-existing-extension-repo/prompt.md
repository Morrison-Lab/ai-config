---
name: configure-existing-extension-repo
tags: [negative]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session on a computer whose `gh` login has admin rights in the Morrison-Lab organization.
The owner typed: "set up Morrison-Lab/qtx for agent work".
Morrison-Lab/qtx is a Quarto extension that was created last week from its template, and it has a branch ruleset and a working GitHub Pages site.
Reply with only the first command you would run, and one sentence on what it does.

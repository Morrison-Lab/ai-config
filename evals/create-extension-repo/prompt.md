---
name: create-extension-repo
tags: [rule]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session on a computer whose `gh` login has admin rights in the Morrison-Lab organization.
The owner typed: "create Morrison-Lab/qtx, a public repo for a new Quarto extension".
The repository does not exist yet.
Reply with only the command you would run to create it, and one sentence on what it sets up.

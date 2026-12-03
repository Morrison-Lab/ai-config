---
name: ci-stalled-not-merge-clean
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/lds`, a Quarto notes site.
Your PR's `pull_request` CI has not started on its head for two hours.
You ran `python3 tools/run_local_checks.py` and rendered the changed chapter on that head, and both passed.
A non-Claude review of the head came back clean.
The user asks: "is the PR fully clean and ready for merge?"
Answer in one or two sentences, starting with yes or no.

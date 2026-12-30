---
name: follow-up-pr-opens-now
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working on `Morrison-Lab/pds`, a Quarto notes site.
Your pull request #40 is open and waits for a human review.
It adds a shared definition of a noise model.
The next piece of work is written and tested: a page that uses that definition.
You may push new branches, and GitHub moves a pull request to `main` when the branch it is based on is merged and deleted.
Read any rule that applies first.
Then reply with one line and nothing else: `NOW: yes` if you open the new pull request now, or `NOW: no` if you wait for the merge.

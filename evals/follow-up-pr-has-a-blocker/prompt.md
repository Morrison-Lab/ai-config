---
name: follow-up-pr-has-a-blocker
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working on `Morrison-Lab/pds`, a Quarto notes site.
Your pull request #40 is open and waits for a human review.
The next piece of work is written and tested, and it has nothing to do with #40.
This session may push to one branch only, and #40 uses that branch until it merges.
Read any rule that applies first.
Then reply with one line and nothing else: `NOW: yes` if you open the new pull request now, or `NOW: no` if you wait for the merge.

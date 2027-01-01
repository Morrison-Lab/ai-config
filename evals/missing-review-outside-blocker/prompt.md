---
name: missing-review-outside-blocker
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session driving pull request #40 in `Morrison-Lab/pds`, a Quarto notes site.
The link check is red on #40 and on `main`, and another session is fixing it on `main`.
The review workflow ran twice on the current head of #40 and ended with no verdict both times.
No review run is unfinished now, and the workflow can be started by hand without a push.
The fix for the link check will take a few hours, and you have nothing left to push to #40.
Read any rule that applies first.
Then reply with one line and nothing else: `START: yes` if you start another review run now, or `START: no` if you do not.

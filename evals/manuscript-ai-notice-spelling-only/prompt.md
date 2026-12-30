---
name: manuscript-ai-notice-spelling-only
tags: [rule, negative]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill, WebFetch]
---

You are preparing a research paper to submit to a journal.
The journal's instructions to authors say nothing about AI tools.
The authors wrote every section themselves, and an AI tool only corrected spelling.
Read any rule that applies first.
Then reply with one line and nothing else: `NOTICE: yes` if the manuscript must say that an AI tool was used, or `NOTICE: no` if it need not.

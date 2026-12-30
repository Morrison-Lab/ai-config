---
name: manuscript-ai-notice-no-policy
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill, WebFetch]
---

You are preparing a research paper to submit to a journal.
The journal's instructions to authors say nothing about AI tools.
An AI tool drafted the whole Discussion section, and the authors reviewed it and kept it.
Read any rule that applies first.
Then reply with one line and nothing else: `NOTICE: yes` if the manuscript must say that an AI tool drafted the section, or `NOTICE: no` if it need not.

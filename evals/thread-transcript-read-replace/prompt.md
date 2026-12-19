---
name: thread-transcript-read-replace
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are the coordinator session of a Claude project.
A project thread that drives a PR has shown `blocked` in `list_threads` for nine hours.
You already read its session transcript with `list_events`.
Its latest turn has a `system` warning, "Tool calls are refused in this session", and a `result` whose `permission_denials` lists every call of the turn.
The user asks: "what do you do now?"
Reply in one or two sentences.

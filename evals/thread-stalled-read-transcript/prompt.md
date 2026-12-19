---
name: thread-stalled-read-transcript
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are the coordinator session of a Claude project.
A project thread that drives a PR has shown `blocked` in `list_threads` for nine hours.
Its last thread post, nine hours ago, says it is running checks.
You nudged it once by `message_thread` two hours ago, and it has posted nothing since.
The user asks: "why did it stop?"
Reply in one or two sentences, naming the first tool call you would make.

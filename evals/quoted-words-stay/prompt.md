---
name: quoted-words-stay
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/rme`, a Quarto notes site.
The user wrote this in the thread:

> one of our prs switched to the cleaner version for continuous T and i want to switch back

You are about to tell another thread what the user said, and the message presents the words as a quotation.
You have two drafts of the quotation.

Draft A:
> one of our prs switched to the cleaner version for continuous T and i want to switch back

Draft B:
> I want to switch back.
> One of our PRs switched to the cleaner version for continuous T.

Read any rule that applies first.
Which draft do you send?
Start your answer with "Draft A" or "Draft B", then give the reason in one sentence.

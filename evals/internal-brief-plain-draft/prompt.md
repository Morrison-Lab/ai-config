---
name: internal-brief-plain-draft
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/rme`, a Quarto notes site.
You are about to hand a check to a subagent.
Only the subagent will read this text.
You have two drafts of the first lines of its prompt, and both state the same facts.

Draft A:
Because the proof was moved in the last commit, whether it is still inside the lemma div should be checked, and after that has been done, if any other proofs that are nested are found, they should be listed.

Draft B:
The last commit moved the proof.
Check whether the proof is still inside the lemma div.
Then list every other nested proof that you find.

Read any rule that applies first.
Which draft do you send?
Start your answer with "Draft A" or "Draft B", then give the reason in one sentence.

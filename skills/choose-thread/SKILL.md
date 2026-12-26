---
name: choose-thread
description: "New or existing thread?"
user-invocable: true
allowed-tools:
  - Read
  - Grep
  - Glob
---

# choose-thread -- new thread or existing thread, and which model

Run this before giving new work to an existing thread, and before starting a thread.
A message cannot change a running thread's model, so continuing in an old thread also fixes its model and its accumulated context ([`require-model-choice.py`](../../hooks/require-model-choice.py) enforces the pause;
Ezra, 2026-11-16).

## Procedure

Answer each criterion from live state (the thread's latest message, its open PRs, its files), not from memory.

1. **Topic ownership.**
   Does an existing thread already own this topic, issue or PR?
   Yes: continue there, because a second thread on the same item collides with the first.
2. **File overlap with in-flight work.**
   Do the files the new work touches overlap a thread's open branch or PR?
   Yes, and the new work is part of that PR's own task: continue in that thread.
   Yes, but the new work is an independent edit, such as separate preview feedback: start a new thread, and stack its PR per [`stack-prs`](../stack-prs/SKILL.md) when the passage-overlap test says to ([`post-feedback-to-pr`](../../shared/workflow/post-feedback-to-pr.md)).
   No overlap: a new thread can run in parallel.
3. **Context size.**
   Is the existing thread's context large, stale or mostly irrelevant to the new work?
   Yes: start a new thread with a brief that carries only what the work needs.
   No, and the new work needs what that thread already learned: continue.
4. **Model mismatch.**
   Does the new work need a different tier from the thread's model, by [`select-model`](../select-model/SKILL.md)?
   Yes: start a new thread on the right model.
   Examples: a bounded edit sent to an Opus thread, or a large content pass sent to a Sonnet thread.
5. **Decide and record.**
   - New thread: start it with `model` set and a `Model-fit: <model> -- <why>; Alternative: <model> -- <why not>; Default-fit: <default picks only>; Fable: <why this task needs it | not the best fit because ...>` line, every reason written for this task ([`select-model`](../select-model/SKILL.md)).
   - Existing thread: add `Why-not-new-thread: <the criterion that decided it>` to the message.
   - A message that assigns no new work (relaying an answer, pinning a sha, routing a head): add `No-new-work: <what it carries>`.
   - A new thread or new work also carries the intake record from [`triage-new-asks`](../../shared/workflow/triage-new-asks.md): `Intake: accurate -- <evidence>; Filed: <issue links>; Priority: <P1|P2|P3>`, plus `; Starts-now: nothing open outranks or ties it -- <the query and its result>` for P2 or P3;
     `Intake: backlog -- <issue link>, <priority>` for an issue already filed (with the same Starts-now field for P2 or P3);
     `Intake: pr -- <PR URL>, <priority>` for an open PR that has no issue (same field);
     or `Intake: not an issue -- <what the ask is>`;
     or, to forward a raw ask to the project's standing intake thread (and no other thread), `Intake: to intake -- <the ask>`.
     A new ask goes to the intake thread, never to a busy execution thread, which takes work only as a filed issue.
     Start a P2 or P3 item only when no work is in progress and nothing open outranks or ties it.
     Otherwise file it and leave it queued ([`require-intake-line.py`](../../hooks/require-intake-line.py) enforces the line).
     In a project whose memory names core repos, add `; Tier: 1|2|3`, and for tier 3 `; Tier-1-clear: <the open core PRs and threads you checked>`.
     Answer questions at once, and start side-repo (tier 3) work only when no tier 1 item waits ([tiers](../../shared/workflow/triage-new-asks.md#rank-change-work-by-tier-in-a-project-with-core-repos)).
     In a project whose memory ranks notes repos before infra repos, add `; Repo-class: notes|infra`.
     For infra, also add `; Notes-first: no open, unowned notes-repo issue at <priority> -- <the search you ran>` or `; Notes-first: unblocks <link> -- <what it holds up>` ([notes first](../../shared/workflow/triage-new-asks.md#rank-notes-repos-before-infra-repos-in-a-project-that-says-so)).

Choose Fable without asking when the task needs it, and tell the user why ([`fable-subagents`](../../shared/workflow/fable-subagents.md)).

## Example

An owner thread is mid-PR on `lds` chapter X on Opus.
The new request is a typo fix in an unrelated chapter.
Topic differs, no file overlap, and the work is bounded, so start a new Sonnet thread.
The reverse, a follow-up review fix on the same PR, continues in the owner thread with `Why-not-new-thread: same PR and files, context needed`.

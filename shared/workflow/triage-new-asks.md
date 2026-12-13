Every issue the user hands an agent goes through intake before anyone works on it: check that the concern is accurate, file it, triage it against the open issues, and keep working in priority order.

Ezra, 2026-12-11 ([#6677](https://github.com/Morrison-Lab/ai-config/issues/6677)):

> every issue I give to an agent gets handled in the following step:
>
> 1. review for accuracy of concern
> 2. if a real concern, file it as one or more issues
> 3. triage the new issue(s) relative to existing issues
> 4. keep working through issues in priority order;
>    only start the newly presented issues if they are high priority

It extends the rule from 2026-10-29 ([#4839](https://github.com/Morrison-Lab/ai-config/issues/4839)): "when I give you (the orchestrator) tasks to work on, you should triage them against the current backlogs".
It applies to every agent, orchestrator and coordinator, in every project, by default.

An "issue" here is any concern the user raises: a defect on a page, a wrong claim, a missing feature, a practice that slipped.
A plain request for a deliverable (a draft, an answer, a lookup) is not a concern to check for accuracy, but it is still triaged against the open work (step 3).

## The intake pass

1. **Check the concern is accurate.**
   Read the thing the concern is about, at its live source: the page, the code at `main`, the PR, the rendered output.
   Decide whether the concern is real, partly real, or mistaken, and say which, with the evidence.
   A mistaken concern gets the evidence in reply and is not filed;
   a partly real one is filed for the part that is real.
   Per [`dont-take-my-word-for-it`](../principles/dont-take-my-word-for-it.md), the user's framing is a claim to check, not a fact.
2. **File each real concern as an issue.**
   Search the tracker first, closed issues included ([`issue-first`](issue-first.md)).
   Split independent concerns into one issue each, so each can be prioritized and closed on its own;
   a new symptom of a tracked defect family is a comment on that family's issue ([`triage-backlog`](triage-backlog.md)).
   Label each new issue at creation ([`label-agent-filed-issues`](label-agent-filed-issues.md)).
3. **Triage each issue against the existing ones.**
   Check the open issues and PRs in every repo the issue touches, the live threads or sessions, and project memory for standing decisions.
   Then state which of these applies, in one line:
   - **duplicate**: the work already exists, so link it and close the new one as a duplicate;
   - **extends**: fold it into the owning issue, PR or thread, and message that thread instead of spawning one;
   - **conflicts**: name the conflicting item and the issue's resolution;
   - **blocks / is blocked by**: link the item and record the relationship;
   - **new**: give it a priority (`P1`, `P2`, `P3`) relative to what is open.
4. **Keep working in priority order.**
   A newly filed issue preempts the work in progress only when it is `P1`.
   Otherwise it joins the queue and is worked in priority order, older issues first among equal priorities, so it never preempts work of the same priority.
   It starts at once only when no work is in progress and nothing open outranks or ties it.
   Report the issue links, their priorities, and what runs first.

## Why the order matters

Without step 1, an agent "fixes" a page that was already right, or copies the user's mistaken premise into the notes.
Without step 2, a concern raised in chat lives only in a transcript that the next session never reads.
Without steps 3 and 4, every new message preempts the queue, so the most recent ask always runs first and older, higher-priority work starves.

## What intake must not do

- It does not delay the acknowledgement: acknowledge first, run intake in the same turn.
- It does not add questions for the user: an intake outcome the agent can decide is decided, per [`default-to-action-grants`](default-to-action-grants.md) and [`start-or-file`](start-or-file.md).
  The user can still reorder the queue, and an explicit "do this now" makes the item `P1`.
- It does not replace the weekly backlog pass in [`triage-backlog`](triage-backlog.md), which labels issues already filed.

## Mechanism

`hooks/require-intake-line.py` denies a thread start, and a message that gives an existing thread new work, with no `Intake:` line:

```text
Intake: accurate -- <evidence>; Filed: <issue links>; Priority: P1
Intake: accurate -- <evidence>; Filed: <issue links>; Priority: P2; Starts-now: nothing open outranks or ties it -- <the query you ran and what it showed>
Intake: backlog -- <the existing issue link>, P2; Starts-now: nothing open outranks or ties it -- <the query you ran and what it showed>
Intake: not an issue -- <what the ask is, such as a draft or a lookup>
```

The `backlog` form is for a launch on an issue already filed and triaged, such as the top unowned issue under [`keep-agent-on-backlog`](keep-agent-on-backlog.md).
A launch or message is where routing becomes work, so it is the one point a hook can see.
The hook checks that each field is present, that `Filed:` names an issue rather than a PR or `none`, and that a `P2` or `P3` start claims an empty queue with evidence.
Whether the evidence is real, and whether a `not an issue` ask really raises no concern, is a judgment only the writer can supply.
`hooks/warn-agent-spawn-without-backlog-check.py` warns on a write-capable subagent launch with no tracker query earlier in the session.

Neither hook sees a single agent that answers an issue by editing files in its own session, since no launch happens there.
For that case the rule lives in this fragment, the `triage` skill's "New asks" section, and the skills that receive asks (`st`, `gi`, `send-notes`).

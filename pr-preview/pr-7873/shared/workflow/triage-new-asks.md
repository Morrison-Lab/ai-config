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

## Intake and execution run in separate threads

Ezra, 2026-12-13 ("should we have separate threads for intake triage vs execution?", answered yes): in a project with a coordinator, one standing **intake thread** runs the pass below for every new ask, and **execution threads** do the work.

- **The intake thread never runs a long job.**
  It does not render, wait on CI, drive a PR loop or hold a subagent past the review of a draft issue.
  So it answers a quick question (a notation choice, where a rule lives, what an issue says) within a minute of the ask, and its replies never queue behind work.
- **The coordinator forwards each new ask to the intake thread**, not to whichever execution thread is running.
  An ask sent to an execution thread waits behind that thread's CI-bound work, and the most recently busy thread becomes the queue by accident (2026-12-13: notation questions and an unrelated psw rule waited behind sds moves).
- **Execution threads take work from the tracker, not from chat.**
  The intake thread hands over a filed, prioritized issue, either to the standing queue thread that works issues in priority order or, for a `P1` or independent item, through the coordinator to a new thread.
  So the priority order the user sets still decides what runs, whoever heard the ask first.
- **Work the intake thread may do itself** is what finishes in the same turn: an answer, a lookup, a one-line correction to an issue.
  Anything that needs a push, a render or a PR goes to an execution thread.

Without a coordinator (a single session), the same agent does both jobs, and the pass below still runs before the work.

## The intake pass

1. **Check the concern is accurate.**
   Read the thing the concern is about, at its live source: the page, the code at `main`, the PR, the rendered output.
   Decide whether the concern is real, partly real, or mistaken, and say which, with the evidence.
   A mistaken concern gets the evidence in reply and is not filed;
   a partly real one is filed for the part that is real.
   Per [`dont-take-my-word-for-it`](../principles/dont-take-my-word-for-it.md), the user's framing is a claim to check, not a fact.
2. **Formulate each real concern as an issue, review the draft, then file it.**
   Search the tracker first, closed issues included ([`issue-first`](issue-first.md)).
   Split independent concerns into one issue each, so each can be prioritized and closed on its own;
   a new symptom of a tracked defect family is a comment on that family's issue ([`triage-backlog`](triage-backlog.md)).
   Before filing, have an independent subagent (the `adversarial-reviewer`) read the user's words and the draft side by side and answer three questions: does the draft capture what the user asked, is every claim in it accurate at the live source, and is its scope neither wider nor narrower than the ask.
   Fix what it finds, then file.
   The reviewer is a subagent of the intake thread rather than a separate stage, so the ask still gets one owner and no extra handoff (Ezra, 2026-12-13, asking whether "a separate agent [should] consider the request, formulate it as an issue, and clarify questions with the user as needed").
   Label each new issue at creation ([`label-agent-filed-issues`](label-agent-filed-issues.md)).
   **Ask the user only what only the user can settle.**
   When the ask reads two ways and the readings would file different issues, put one decision card to the user with a recommended reading ([`present-decisions-one-at-a-time`](present-decisions-one-at-a-time.md)).
   Then file on the recommended reading at once, and edit the issue if the answer picks the other one, so the ask never sits unfiled while the user is away.
   A question the agent can answer by reading a source is not asked ([`research-before-asking`](research-before-asking.md)).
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
   An ask to file only ("file it") stops after step 3: label the issue `file-only`, and leave it out of the queue ([`start-or-file`](start-or-file.md#file-it-means-file-only)).
   Leave out an issue that carries a written hold too, or sits under a plan issue that does ([`keep-agent-on-backlog`](keep-agent-on-backlog.md#a-written-hold-keeps-an-issue-out-of-the-backlog)).
   Report the issue links, their priorities, and what runs first.

## Rank change work by tier in a project with core repos

A project whose memory names **core repos** ranks its work in tiers, ahead of the intake pass's `P1`/`P2`/`P3` order ([#6774](https://github.com/Morrison-Lab/ai-config/issues/6774)).
The rule is the CSCI 201 coordinator's choice after Ezra answered its question on ranking work with `daytb` (2026-12-15, as the CSCI 201 project memory records it), and Ezra questioned keeping it only in project memory ("insufficient?"), which coordinators of other projects never read.

- **Questions are answered at once.**
  A question never waits in a queue behind change work, whatever its tier.
- **Tier 1: unblocking open PRs and merges in the core repos.**
  A review round, a failing check, a merge word to ask for, or a conflict on an open PR comes before any new change.
- **Tier 2: new changes in the core repos.**
- **Tier 3: side repos.**
  Work in a side repo starts only when no tier 1 item is waiting on a thread.
  The rule as stated does not cover a side-repo fix that a tier 1 item needs (a gha check blocking a core PR).
  This fragment reads such a fix as part of the tier 1 item, since the core PR cannot merge without it, but no hook checks that claim.

Within a tier, the `P1`/`P2`/`P3` order and the age rule of step 4 still decide.
A thread start in such a project names its tier on the `Intake:` line, as [Mechanism](#mechanism) shows, so the thread knows when to yield.

The recorded instance, CSCI 201:

| Tier | Repos |
| --- | --- |
| Core (tiers 1 and 2) | csci201, mcs, mcsg, dsc, ifp |
| Side (tier 3) | lds, acc, gha, psw, ai-config, qwt, and every other repo |

- **Do:** answer a question in the turn it arrives, and before starting side-repo work, check the core repos' open PRs and the live threads for a waiting tier 1 item.
- **Don't:** start a psw or gha thread while a core PR waits on a review round or a merge word that nobody has taken up.

## Rank notes repos before infra repos in a project that says so

A project whose memory names its **notes repos** and its **infra repos** picks between two issues of the same priority by class: the notes-repo issue goes first ([#6784](https://github.com/Morrison-Lab/ai-config/issues/6784)).
Ezra asked for it in the Machine Learning course project: "in this project, should we prioritize issues in notes repos over issues in infra repos, all else equal?", and chose "Notes first within a priority" on the decision card (2026-12-15).

- The class decides only within one priority.
  A `P1` infra issue still goes before a `P2` notes issue.
- An infra issue that blocks a thread or a merge goes first within its priority.
- For step 4, an infra issue does not tie a notes issue of the same priority, because the notes issue outranks it.

This order replaces the slight preference for infrastructure in [`pr-prioritization`](pr-prioritization.md), and only in a project that has chosen it.

The recorded instance, the Machine Learning course project:

| Class | Repos |
| --- | --- |
| Notes | lds, mds, lads, vcods, pds, sds, mcs, data571, mlg |
| Infra | ai-config, gha, macros, qwt, and the other template and tooling repos |

- **Do:** search the notes repos for an open, unowned issue at the same priority before starting an infra issue, and record the search.
- **Don't:** start a `P2` gha issue that blocks nothing while an unowned `P2` lds issue is open.

## Why the order matters

Without step 1, an agent "fixes" a page that was already right, or copies the user's mistaken premise into the notes.
Without step 2, a concern raised in chat lives only in a transcript that the next session never reads.
Without steps 3 and 4, every new message preempts the queue, so the most recent ask always runs first and older, higher-priority work starves.

## What intake must not do

- It does not delay the acknowledgement: acknowledge first, run intake in the same turn.
- It does not ask what the agent can decide: an intake outcome the agent can decide is decided, per [`default-to-action-grants`](default-to-action-grants.md) and [`start-or-file`](start-or-file.md).
  The only question it adds is the one card in step 2, for an ambiguity only the user can settle.
  The user can still reorder the queue, and an explicit "do this now" makes the item `P1`.
- It does not replace the weekly backlog pass in [`triage-backlog`](triage-backlog.md), which labels issues already filed.

## Mechanism

`hooks/require-intake-line.py` denies a thread start, and a message that gives an existing thread new work, with no `Intake:` line:

```text
Intake: accurate -- <evidence>; Filed: <issue links>; Priority: P1
Intake: accurate -- <evidence>; Filed: <issue links>; Priority: P2; Starts-now: nothing open outranks or ties it -- <the query you ran and what it showed>
Intake: backlog -- <the existing issue link>, P2; Starts-now: nothing open outranks or ties it -- <the query you ran and what it showed>
Intake: pr -- <the open PR's URL>, P2; Starts-now: nothing open outranks or ties it -- <the query you ran and what it showed>
Intake: not an issue -- <what the ask is, such as a draft or a lookup>
Intake: to intake -- <the ask, forwarded unchecked to the standing intake thread>
```

In a project that ranks by tier, the line also carries `; Tier: 1`, `2` or `3`.
A tier 3 start adds `; Tier-1-clear: <the query you ran and what it showed>`, the evidence that no tier 1 item waits:

```text
Intake: backlog -- Morrison-Lab/psw#880, P2; Starts-now: nothing open outranks or ties it -- <query>; Tier: 3; Tier-1-clear: <the open core PRs and threads you checked>
```

The hook denies a `Tier:` that is not 1, 2 or 3, and a tier 3 start with no `Tier-1-clear:` evidence.
It cannot tell which project a start belongs to, so a start that leaves out `Tier:` in a tiered project passes, and the `adversarial-reviewer`'s intake section checks for it.

In a project that ranks notes repos before infra repos, the line also carries `; Repo-class: notes` or `; Repo-class: infra`.
An infra start adds `; Notes-first:` in one of two forms:

```text
Intake: backlog -- Morrison-Lab/gha#2064, P2; Starts-now: nothing open outranks or ties it -- <query>; Repo-class: infra; Notes-first: no open, unowned notes-repo issue at P2 -- is:issue is:open label:P2 -linked:pr repo:Morrison-Lab/lds repo:Morrison-Lab/mds <each other notes repo> returned none
Intake: backlog -- Morrison-Lab/gha#2064, P2; Starts-now: nothing open outranks or ties it -- <query>; Repo-class: infra; Notes-first: unblocks <PR, issue or thread link> -- <what it holds up>
```

The hook denies any other class, and an infra start whose `Notes-first:` has neither form.
The search must name `is:issue`, `is:open`, the item's own `label:Pn` and at least one `repo:`.
As with `Tier:`, the hook cannot see the project, so a start that leaves out `Repo-class:` passes and the reviewer checks for it.

The `to intake` form is the coordinator's forward of a raw ask to the intake thread, which runs the pass itself.
It is the only form that routes an unfiled ask, and only the intake thread may receive it.
The hook accepts it in a message only, never on a thread start, since a start runs work and work runs on a filed issue.
The `backlog` form is for a launch on an issue already filed and triaged, such as the top unowned issue under [`keep-agent-on-backlog`](keep-agent-on-backlog.md).
The `pr` form is for work on an open PR that has no tracking issue ([ai-config#6906](https://github.com/Morrison-Lab/ai-config/issues/6906)).
Use `backlog` when the PR closes an issue.
A launch or message is where routing becomes work, so it is the one point a hook can see.
The hook checks that each field is present, that `Filed:` names an issue rather than a PR or `none`, and that a `P2` or `P3` start claims an empty queue with evidence.
Whether the evidence is real, and whether a `not an issue` ask really raises no concern, is a judgment only the writer can supply.
The hook cannot see which thread a message goes to, so it cannot tell a `to intake` forward to the intake thread from one misrouted to an execution thread;
the `adversarial-reviewer`'s intake section checks the target.
`hooks/warn-agent-spawn-without-backlog-check.py` warns on a write-capable subagent launch with no tracker query earlier in the session.

Neither hook sees a single agent that answers an issue by editing files in its own session, since no launch happens there.
For that case the rule lives in this fragment, the `triage` skill's "New asks" section, and the skills that receive asks (`st`, `gi`, `send-notes`).

# Practices from the Machine Learning course project threads

Rules Ezra and the coordinator gave in the course project, 2026-10-12 to 2026-10-16, that are not already in [`claude-app-projects`](claude-app-projects.md) (link both PR and thread, broadcast to all threads, launch sessions yourself, check previews yourself, never merge over a wrong gate).

## File a follow-up when you notice it

Ezra asked "are those issues filed?" and "why not?"
(2026-10-13) after a thread closed with two actionable items listed as "open items for you" and no issue behind either (lds#818 and pds#128 were filed late).
A line in a reply is not tracked and no other session can find it.

- **Do:** file the issue in the owning repo in the same turn and link it in the sentence that mentions the follow-up.
- **Don't:** write "open item", "left to Ezra" or "unchecked" about something actionable, or close a thread, with no issue number beside it.
- **Do:** read the post-merge runs of every merged PR before saying a stopping point is clean.

## Paywalled or institution-only content goes through a VPN session

Rule (Ezra, 2026-10-12): try the UC Davis VPN or the WWU VPN to get the content.
One of his registered devices is on the Davis VPN, and a WWU VPN is available through his work Linux machine.
The AdamW, Adam and He et al. statements in lds#599 to #602 were first written from memory, and the fact-check (lds#628) found three that did not match the papers.

- **Do:** start a Remote Control session with `start_rc_session` on a `list_devices` folder that is on a VPN.
- **Do:** tell it to save downloads outside any git repo (such as `~/Downloads/<topic>/`) and to commit and push nothing.
- **Do:** ask for verbatim quotes with section and page, so the thread does the fact-check.
- **Do:** send follow-up briefs through `start_rc_session` again (it returns `running` and delivers them), and `stop_rc_session` when done.
- **Do:** treat `stop_rc_session` as not atomic: it ends the consent, and a command already running (an upload to Canvas, say) is not cancelled ([#5080](https://github.com/Morrison-Lab/ai-config/issues/5080)).
  Before stopping a rushed run, tell it not to upload, and afterwards read the target (a Canvas file's `updated_at`) to learn what the run did.
- **Don't:** assume a stop that was issued in the same minute as a student-facing upload prevented it.
- **Don't:** put paper text in any repo (copyright);
  a one-sentence quote in a PR is fine.
- The Linux machine did not appear in `list_devices` on 2026-10-12;
  if a task needs the WWU VPN, ask Ezra to connect it.
- The standing fetch route is in [`fetch-untrusted-files`](../shared/workflow/fetch-untrusted-files.md).

## Read the latest instruction again just before a student-facing upload

A stop does not reach a command that is already running, as the Canvas upload in [the VPN section](#paywalled-or-institution-only-content-goes-through-a-vpn-session) showed ([#5080](https://github.com/Morrison-Lab/ai-config/issues/5080)).

- **Do:** build first, then read the newest message about the job, and only then upload.
  Give a run on another computer the same order: build, report back, and upload on a second instruction.
- **Don't:** put a build and a student-facing upload into one command, since nothing can stop it between the two.

## Hand work over where the next reader can see it

On 2026-11-03 Ezra said that another account would take over a thread.
The thread answered that the state was "saved to project memory so the other account can pick it up".
That was false: the project was private to one account ([#4933](https://github.com/Morrison-Lab/ai-config/issues/4933)).

- **Do:** put the handoff in an issue or pull request comment when the work passes to another account, person or tool, and link it in the reply.
- **Don't:** say that project memory, a thread, a notebook or a scratch file will reach a reader whose access you have not checked.

## Track a resource in every repo whose topic it covers

Ezra's rule (2026-10-13): track any resource relevant to any of our repos or projects, not only the course in hand (for example later Deep Learning or RL courses).
Before adding a course or channel link, check the directory CSV for the channel's row and extend it rather than adding a duplicate (lds#775, Pieter Abbeel's Berkeley playlists).
The general rule is [`track-useful-resources`](../shared/workflow/track-useful-resources.md).

## Delegation lanes

Delegate only to flat-rate subscriptions or free tiers;
never to pay-as-you-go API keys (Ezra, 2026-10-13).
This is recorded in [`delegation`](delegation.md) and [`manage-quota`](../shared/workflow/manage-quota.md) (ai-config#4491, #4495).

## ai-config's own context gate

CLAUDE.md and AGENTS.md sit at their size caps (100,000 characters total for the CLI gate with margin 5 on 2026-10-16, and the 32,768-byte Codex cap for AGENTS.md).
A new `## section` failed `validate` by 347 characters on the branch for ai-config#4569.
Put new rules in `shared/workflow/<name>.md` or a `memories/` file, fold at most a one-line pointer into an existing section, and run `python3 scripts/check-context-closure.py` before pushing.
A red main is a request for the fix, not a reason to wait on Ezra (2026-10-16;
see [`red-main`](../shared/workflow/red-main.md)).

## Confirm which thread owns a PR before fixing a relayed finding

On 2026-11-11 (Pacific) the coordinator relayed Flash verdicts on three PRs to one thread.
That thread fixed all three, but gha#1930 belonged to another thread, which had pushed its own answer minutes earlier.
The first thread's fix was dropped.

- **Do:** before editing for a relayed finding, run `git ls-remote origin <branch>` and read the PR's latest comments (`gh pr view <n> --comments`).
- **Do:** if this thread did not open the PR, or another session pushed or commented since the reviewed head, ask the coordinator which thread owns the PR.
  An owner still working locally leaves no trace on the remote, so a quiet branch does not prove the PR is yours.
- **Don't:** treat every PR named in a relayed message as yours to fix.

2nd occurrence, 2026-11-30: a thread asked to "finish" [mlg#464](https://github.com/Morrison-Lab/mlg/pull/464) re-ran a review job and subscribed to the PR while its opening thread was still driving it, and the coordinator had to flag the overlap.
The PR body's project-thread link already named the owner thread.
- **Do:** before any write to a PR you did not open, including a re-run, a `/review` or a subscription, read the PR body's thread link and message that thread first.
- **Don't:** re-run a review job, post `/review`, or subscribe to a PR you did not open because you were asked to "finish" it.

## An idle-thread sweep pages every state and skips threads with an open PR

Ezra, 2026-11-17: "all 37 are in this project", and the coordinator resolved "Add psw rule for choosing result div types" while its PR (lds#2623) was still open ([ai-config#5806](https://github.com/Morrison-Lab/ai-config/issues/5806)).
An idle thread is any unresolved thread, not only one in `review_ready` or `blocked`.

- **Do:** page `list_threads` with `state=done` (every cursor), `review_ready` and `blocked`, with `include_pull_requests`, and collect every row not marked resolved.
- **Do:** skip any thread whose row shows an open or draft PR, and resolve a thread only when it shows none.
- **Don't:** say a thread belongs to another project without checking the project's own listing.
- **Mechanism:** `hooks/require-pr-read-before-resolve.py` denies `set_thread_resolved` unless that read ran this turn, and when the row shows an open or draft PR.
- **Do:** from a thread session, read PR state with `list_prs`, since a thread's `list_threads` has no `include_pull_requests` and errors on any value ([ai-config#5812](https://github.com/Morrison-Lab/ai-config/issues/5812)).
  That read satisfies the resolve hook, but it does not show this thread's PRs.
  On 2026-11-20, `list_prs` with `limit: 100` returned 40 old merged PRs from other sessions, marked `truncated`, and none of the seven this thread had opened.
  So also read each of the thread's own PRs with `pull_request_read` (method `get`) and resolve only when every one is merged or closed.
- **Don't:** take a `list_prs` listing that does not name the thread's PRs as evidence that none is open.
- **Mechanism:** `hooks/no-resolve-with-open-pr.py` denies `set_thread_resolved(true)` when a live GitHub read finds an open PR whose attribution block links the thread, or one this session created that is still open, and it denies when that read fails ([ai-config#6224](https://github.com/Morrison-Lab/ai-config/issues/6224)).
  Ezra's message of 2026-11-29 at 17:07 PST read "don't let this happen again", after mlg#336 sat open in a resolved thread for twelve days.
- **Do:** to resolve your own thread, read its id from `read_thread` with no arguments, then pass it as `thread_id` beside `resolved: true`, though the tool's schema may list only `resolved`.
  A thread with no transcript was denied without it on 2026-12-31, because the hook could not tell which thread it was ([ai-config#7934](https://github.com/Morrison-Lab/ai-config/issues/7934)).
  If the tool refuses the argument, leave the thread open and tell the user that it is ready to resolve.
- **Don't:** call it with `resolved` alone, or type the id from memory.

A resolved thread that gets new work is reopened first:

- **Do:** reopen a resolved thread with `set_thread_resolved` (`thread_id`, `resolved: false`) in the same turn you send it new work (Ezra, 2026-11-29, after lds#3241 stalled in a resolved thread).
- **Don't:** send work to a resolved thread and leave it resolved, where the hourly backlog check cannot see it.
- **Mechanism:** `hooks/require-reopen-before-resuming-thread.py`; see [`keep-agent-on-backlog`](../shared/workflow/keep-agent-on-backlog.md#reopen-a-resolved-thread-before-sending-it-new-work).
`post_message` refused nine files in one call on 2026-12-01, with "attached_outputs exceeds the per-call cap of 6" ([ai-config#6298](https://github.com/Morrison-Lab/ai-config/issues/6298)).
Attach the six that the reader needs first, and link the folder for the rest.

- **Do:** call `send_later` with `message` and exactly one of `delay_minutes` or `at`, `subscribe_pr_activity` and `unsubscribe_pr_activity` with `owner`, `repo` and `pullNumber`, and set a PR assignee through `issue_write` with method `update`.
- **Do:** expect every GitHub comment write from a cloud thread, by MCP or REST, to end with `---` and `_Generated by [Claude Code](https://claude.ai/code)_` after the agent marker;
  `check-pr-fully-clean.py` accepts that shape.
- **Do:** answer a multi-finding review with bare dispositions, such as "- **Blocking, `file.qmd:21`** -- fixed.", and put explanations in a separate paragraph.
- **Don't:** edit a comment to differ from its current body only by the `Generated by` footer;
  the edit is a silent no-op and `updated_at` does not change.
- **Don't:** write a disposition with a free-word label, such as "**Blocking, line breaks**", or an explained "fixed" or "kept";
  the checker keeps that line in its verdict scan and reads the reply as not-clean ([ai-config#5819](https://github.com/Morrison-Lab/ai-config/issues/5819)).
- **Don't:** pass `delaySeconds` to `send_later`, `pr_number` to `subscribe_pr_activity`, or `assignees` to `update_pull_request`; each errors on the first call.

## Check whether another thread owns a PR before driving it

On 2026-11-30 a "Finish mlg PR 464" thread re-ran a quota-hit review job and subscribed to mlg#464 while the thread that opened it was still driving it.
Both acted within the same minute, and the coordinator had to flag the overlap.
Subscribing moves the PR's events to the new session, away from the owner.

- **Do:** before acting on a PR, call `list_threads` and read the PR's body, whose project-thread link names the owner thread;
  if that thread is live, message it and work only on what it hands over.
- **Don't:** subscribe to the PR, re-run its jobs or dispatch a review before that check.

## Write an owner status post so the posting hooks pass on the first try

On 2026-12-03 one owner thread's status posts were refused eight times in a day, each time by a different hook.
Each refusal named a wording that can be predicted before the post.

- **Do:** link a PR every time it is named, in the Stopping Point line too;
  `no-unlinked-session-mention` checks PR and file mentions despite its name, and checks each mention, not only the first.
- **Do:** link every file named in a post, and write "from here" where the post would say "this thread", "this session" or "this cloud session".
- **Do:** say a clean head "went on for the merge list", after sending it to the coordinator with `message_coordinator`;
  the mergeability read and the `pr-overlap.py` run below still apply.
- **Do:** read each PR's mergeability with a literal `gh api repos/O/R/pulls/N` in the same turn before calling it clean, mergeable or waiting on another PR, the dependent PR included.
- **Do:** start a step before naming it in a post, and name it in the past tense.
- **Do:** link a notes page through its rendered site, such as `https://morrison-lab.github.io/lds/chapters/bias-variance.html`, not a `blob/main` source link (`no-notes-blob-link`).
- **Do:** run `scripts/pr-overlap.py -R O/R` for each repo before a post that lists PRs as clean or merge-ready (`no-merge-list-without-conflict-check`),
  and name any shared file beside the PR it affects.
- **Don't:** write "needs your mwc" or "needs your merge words" in a post (`no-merge-ask-in-post-message`).
- **Don't:** write "I'm now doing X" before the first tool call of X;
  the unstarted-step hook refuses it.
- **Don't:** call a failure pre-existing without naming the PR that fixed it, such as lds#3581 (`no-unfixed-preexisting-failure`).
- **Don't:** name an infra PR in a coordinator message that lists content PRs for mwc (`no-mwc-ask-for-infra-pr`).
- **Don't:** reach for grep, head, sed or tail in Bash for file reads;
  use the Grep and Read tools.
  A `git log -- path` in a shallow clone is refused too; run `git fetch --unshallow` first.

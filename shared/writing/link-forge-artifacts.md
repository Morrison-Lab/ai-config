# Link PRs in tables

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#link-prs-in-tables) to keep it out of the
always-loaded context; that section keeps the rule's one-sentence core and a
link here.

When listing PRs in a table (or anywhere they could be clickable), make each PR number a markdown link to the PR URL --- `[#237](https://github.com/<owner>/<repo>/pull/237)`.
The plain text form forces the user to copy/paste; the linked form lets them open the PR in one click.

**The same rule covers any item I reference, not just a PR number in a table.**
Telling the user I replied to a comment, filed an issue, posted a review, kicked off a run, opened a GitLab MR, published a page, or wrote a file --- in a table or in ordinary chat prose --- and naming it without a link leaves them to go find it themselves, which is the exact cost the table-only version of this rule already removes for PR numbers.
A comment has no number to recognize the way a PR does, so its link is the *only* way the user can locate it without re-deriving the search themselves.
Give the direct link in the reply that mentions the item, never a description of where to find it.
That holds for items I only read, fetched, or inspected too, not only ones I created:
naming "the preview page" or "the example subfile" without a URL makes the user search for the thing they asked about.

The scope is items the reply names for the user to open.
It does not reach a private repository's file in a context the user cannot see, where psw's [Links to videos and other media](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#links-to-videos-and-other-media) governs.

- **Do:** link every comment, review, issue, PR, MR, run, check, PR preview, published page, or file I mention, wherever the mention occurs --- table or prose, created by me or only read.
- **Do:** link every item Ezra must act on, whether a PR, issue, thread, session or decision card, wherever the ask appears (Ezra, 2026-12-02).
  An item he has to find himself is an ask he cannot act on in one click.
- **Do:** give a preview page as its preview URL (with a `#anchor` where one exists).
- **Do:** give a file as its blob URL on the branch once it is pushed, and as a clickable path while it exists only locally.
- **Don't:** report "I replied to that", "posted the referee report on the MR", or "filed the issue" as a bare fact with no link attached.
- **Don't:** answer a question about a rendered page or a source file by naming it in plain text.

**Resolve whether a bare number is a PR or an issue before linking it.**
GitHub numbers PRs and issues from one sequence, and the path segment names the type: `/pull/N` for a PR, `/issues/N` for an issue.
One query answers it, and the ways to run it are already recorded:
`git ls-remote origin refs/pull/<N>/head` in a clone
([`memories/git.md`](../../memories/git.md#classify-a-bare-nnnn-as-issue-or-pr-with-git-ls-remote-origin-refspullnnnnhead)),
or the `pull_request` key from the issues API
([`memories/gh-cli.md`](../../memories/gh-cli.md), the bullet "Whether `#N` is an issue or a PR is decided by the `pull_request` key").
The MCP `issue_read` tool (method `get`) also answers it: its `html_url` carries the right path for a PR number too.

- **Do:** look the number up and link it with the path the forge returns.
- **Don't:** default every unresolved number to `/issues/N` because checking looked costly.
  A batch of links made that way labels each PR as an issue
  ([ai-config#4401](https://github.com/Morrison-Lab/ai-config/pull/4401), 2026-10-08).

**Post first, then link what the post returned.**
GitHub assigns the id in a comment, review, run or job link, so it can only be read.
On 2026-11-13 one thread sent a comment and the message linking it in one step at least six times, and each link needed a correction ([ai-config#5641](https://github.com/Morrison-Lab/ai-config/issues/5641)).
On 2026-09-28 a pull request draft held a comment id typed from memory ([ai-config#3781](https://github.com/Morrison-Lab/ai-config/issues/3781)).

- **Do:** make the call that posts, read the URL it returns, and send the link in a later call.
- **Don't:** write a comment, review, run or job link before a tool has shown you its id.

`hooks/flag-unmeasured-digest.py` warns when a GitHub comment or an issue or pull request body holds such a link.
`hooks/no-dead-record-link.py` refuses a project-chat message or a message to another session whose link names a record that GitHub does not have,
or one that belongs to another issue, pull request or run.
Neither hook can tell that a real record is the wrong one for your sentence, so copy each link from the call that made or read the record.

See [`hyperlink-liberally`](hyperlink-liberally.md) for the general principle covering tools, internal rules, and technical terms.

(Directive from the user, 2026-09-09: telling them a reply had been posted without linking it made them go find it themselves.)
(Directive from the user, 2026-10-02, after a referee report was posted on a GitLab MR without a link: "give me the link" --- "always".)
(Directive from the user, 2026-10-08, after an answer named a PR preview page and two source files with no links: "haven't I told you to always provide links?")

## Link a PR's project thread too

When a message names a PR, link both the PR by its full URL and the project thread it belongs to, wherever a thread exists and is relevant.
In a Claude Projects chat or thread message, write the thread link as `[thread title](#cmsg_…)`, which the app resolves.
Outside the app, such as in a GitHub comment or a PR body, a bare fragment goes nowhere, so write the full thread URL as a link, `[project thread](https://claude.ai/code/project/<project id>?thread=<cmsg id>)`, the form the PR attribution block uses.

- **Do:** write the PR as `[#4516](https://github.com/Morrison-Lab/ai-config/pull/4516)` followed by its thread link.
- **Don't:** name a PR with only its number, or link the PR and leave the user to find the thread.

(Directive from the user, 2026-10-14: "when you mention PRs, always link to both the PR and the corresponding thread (if relevant)".)

`hooks/warn-pr-without-thread-link.py` warns, never blocks, when a project-chat reply names a PR by its `/pull/N` URL in a paragraph or list item with no thread link
([ai-config#4565](https://github.com/Morrison-Lab/ai-config/issues/4565), after a coordinator post linked a PR without its thread on 2026-10-16).
It names only a PR that the session saw beside a thread id, unless it cannot read the transcript
([ai-config#6907](https://github.com/Morrison-Lab/ai-config/issues/6907)).
Ignore the warning for a PR that has no thread.

## Link the rendered section of a content change too

When a report describes a content change, link the PR, its project thread, and the rendered section that changed.
Use the PR preview URL with the section's `#anchor`.
If no preview exists yet, use the published URL with the anchor.
If the change has no rendered section, such as an infrastructure change, the PR and thread links suffice.

`hooks/warn-pr-without-thread-link.py` warns when a project-chat reply names a pull request of a notes repository
and no post of the session has linked a `#section` of that repository's site
([ai-config#4562](https://github.com/Morrison-Lab/ai-config/issues/4562)).
It cannot tell a content change from an infrastructure change, so ignore it for the second.

- **Do:** write `[PR](…/pull/N)`, then the thread link, then `[section](https://preview.example/page.html#sec-id)`.
- **Don't:** report a content change with only the PR link and leave the user to find the section.

(Directive from the user, 2026-10-16: "always link me to the relevant section as well as the relevant pr", then corrected to include the thread.)

## Link what you ask the user to look at, or say it is not up yet

Whenever a message asks the user to look at a preview, page, render, deck, PR, file or other artifact, put its direct URL beside the ask.
Live-check the URL first.
If it is not available yet, say so in the same paragraph and name what it waits on, such as a queued preview build.
A promise to link next time is not a fix: the hook is the fix.

- **Do:** write `Please look at the [preview](https://…/pr-preview/pr-3655/page.html).`, or `The preview isn't up yet: its build is queued.`
- **Don't:** write "please look at the preview" with nothing to click, or promise "I'll link it from now on".

`hooks/no-view-ask-without-link.py` blocks a project post that asks the user to look at an artifact in a paragraph with no link and no not-yet-up note.
(Ezra, 2026-12-03: "why no hyperlink?", "should you have said that explicitly?", then "empty promise?" about the promise to link next time.)

## Name and link the CI job you mean

When a reply mentions a CI job, check run or workflow run, name the job and link its page.
Two jobs often share a name on one head, because a push run and a pull_request run both run `validate`, so also say which one.
A link to the PR does not say which job.

- **Do:** write `` [validate](https://github.com/O/R/actions/runs/N/job/M), in the pull_request run on head abc1234, is on its last steps. ``
- **Don't:** write "one `validate` job is just finishing" or "two check runs are still going" with nothing to click.

`hooks/no-unlinked-ci-job-mention.py` blocks a project post that names one job without a link to that run or job, or mentions CI jobs or checks in general with neither that nor the PR's checks page.
(Ezra, 2026-12-15: "cai: always say which one and link to it", [ai-config#6781](https://github.com/Morrison-Lab/ai-config/issues/6781).)
A batch job on a cluster has no run to link, so name its scheduler or cluster in the same paragraph ("the setup job on shiva").

## Link other threads, never your own

These thread and session links point the reader at somewhere else.
A project thread never links itself: inside a thread, say "this thread", and link a PR's thread only when the PR belongs to a different one.
The coordinator, posting in the project chat, links the owning thread of every PR and merge ask.

- **Do:** write `The merge word goes in [Runner work](#cmsg_…).` from the coordinator, or from a thread about a different thread.
- **Don't:** write `This is in [Qualify residual risk](#cmsg_…)` inside the Qualify residual risk thread.

`hooks/no-self-thread-link.py` blocks a thread's reply that links that thread.
Tracked in [ai-config#4843](https://github.com/Morrison-Lab/ai-config/issues/4843).
(Ezra, 2026-10-29: "threads have started providing links to themselves; why?")

## Link every session you mention

Whenever a message names a session, either a Claude Code session or a project thread, link it in the sentence that names it.
Write `[session](https://claude.ai/code/session_…)` for a Claude Code session, or the thread link above for a project thread.

- **Do:** write the session as a link the user can open, including a Remote Control session on the user's device, the coordinator, and every other thread or session.
- **Don't:** name a session by title or id alone, or by a phrase such as "your Mac session", "the ab12-03 chat" or "that chat".
  A chat is a session.

- **Do:** before pushing a prose change, run `python3 scripts/check-bare-forge-refs.py`.
  It fails on a bare `repo#N` or `owner/repo#N` on a line the branch adds to a `.md` file
  ([ai-config#5132](https://github.com/Morrison-Lab/ai-config/issues/5132)).
  CI runs it advisory only, because the corpus already holds many bare references.

(Directive from the user, 2026-10-16: "anytime you mention a session, you must provide a link".
Reaffirmed 2026-10-22: "always hyperlink when you mention other sessions".
Tracked in [ai-config#4570](https://github.com/Morrison-Lab/ai-config/issues/4570).)

- **Do:** in a chat reply, link every `repo#N` as `[psw#542](https://github.com/Morrison-Lab/psw/pull/542)`, checking pull versus issue.
  `hooks/no-bare-repo-ref.py` denies a bare one in a hearthbot reply (Ezra, 2026-11-09, [ai-config#5164](https://github.com/Morrison-Lab/ai-config/issues/5164)).
- **Do:** link the keyword forms the same way: `[PR #700](https://github.com/<owner>/<repo>/pull/700)`, and likewise `pull request #700`, `issue #123` and `MR !12` ([ai-config#6568](https://github.com/Morrison-Lab/ai-config/issues/6568)).
- **Don't:** count an Antigravity `.url.json` bookmark card as the link for a PR the reply names;
  the mention in the text needs its own.

## Check what a forge write tool will keep

Text pasted into a GitHub MCP write tool can arrive damaged, and the damage cannot be seen in the text you sent.
GitHub strips an angle-bracket placeholder such as `<gha>` from a posted body, in prose, in a code span and in a fence alike, so a quoted command loses its argument ([`memories/github-mcp-tools.md`](../../memories/github-mcp-tools.md)).
A heredoc terminator left as the last line of a `commit_message` lands on the default branch for good once the merge runs.
`hooks/warn-mcp-body-artifacts.py` warns on both, and never blocks ([ai-config#1836](https://github.com/Morrison-Lab/ai-config/issues/1836)).

In a claude.ai cloud session, GitHub access removes an exclamation mark that stands directly before an opening square bracket, in a code span and a fence too, and reports success (measured 2026-12-25 on a pull request description and an issue comment, [ai-config#3975](https://github.com/Morrison-Lab/ai-config/issues/3975)).
An image becomes a plain link, and a regular expression with a negated group comes back meaning the opposite.
It appears to be a deliberate block on remote images, so work within it rather than around it.
`hooks/no-dropped-image-mark-in-cloud.py` denies such a `gh` post.

- **Do:** write a placeholder as `$NAME` or `path/to/name`, and end a `commit_message` on its last sentence.
- **Do:** from a cloud session, link an image, and say in words what a pattern matches or link the line that holds it.
- **Don't:** read a code span or fence as protection for an angle-bracket token, or paste a message composed for `git commit -F -` into a tool call with its terminator.

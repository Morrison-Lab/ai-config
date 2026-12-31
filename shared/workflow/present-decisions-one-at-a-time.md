# Present decisions one at a time

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#present-decisions-one-at-a-time) to keep it out of the
always-loaded context; that section keeps the rule's one-sentence core and a
link here.

When more than one decision needs my input, go through them one at a time:
pose the single most pressing question, wait for my answer, then pose the next.
Don't batch several decisions into one message or one multi-question `AskUserQuestion` call.

Two reasons.
The answer to the first question often changes or moots the later ones, so a batch makes me answer against stale premises.
And a wall of questions invites a partial reply that leaves the rest silently unanswered --- the exact failure mode `prompt-me` / `prompt-me-all` exist to recover from.

Mechanics:

- Rank by how blocking each decision is, most pressing first (the same ranking `prompt-me` uses), and pose only the top one --- always via a single-question `AskUserQuestion` card (Ezra, 2026-11-19), and via one boxed ❓ **QUESTION** only where that tool is unavailable.
- Say how many more are queued behind it ("2 more decisions after this one"), so the backlog is visible without being posed.
- Fold each answer into the framing of the next question, and silently drop any queued question the answer mooted.
- Keep working on whatever the pending decision doesn't block while waiting.

A question holds only the item it is about.
Unrelated work continues while it waits.
A pause is written down with its scope: name exactly which repository, issue or PR is held, and why (Ezra, 2026-11-09, on a cluster-migration pause that waited on one question about another repository: "why did this stop us from migrating lds and mlg?";
[ai-config#5179](https://github.com/Morrison-Lab/ai-config/issues/5179)).
No hook decides this, because whether a held item is related to the question is a judgment about the work, not about the text of a post.

- **Do:** write "holding only `<repo>#<N>` until you answer; continuing `<other work>`".
- **Don't:** write "paused until you answer" with no scope, or let a thread idle on unrelated items.

This changes how decisions are *posed*, not whether to ask at all: `research-before-asking` still gates each question, and an `away` grant still means don't block on questions --- resolve them by judgment, or skip-and-note, per that skill's scope.
And it yields to an explicit request for the full backlog --- `prompt-me-all` / "ask me everything at once" is the user opting into a batch view.

Pose each question where the user reads first.
When work needs the user (a merge word, a decision, an answer to a question), say so where they read first, not only inside the thread that needs it (Ezra, 2026-10-08).
In a project with a coordinator session, a thread session asks the coordinator to post the request in the main project chat, and the coordinator posts it there.
Name the thread, say exactly what is needed, and link the item (PR, issue or question).
A request that sits only in a thread can wait unseen for hours.

- **Do:** post the ask in the main project or channel chat, with a link to the thread.
- **Don't:** leave "waiting on you" only in a thread reply or a status checklist.

Pose a question once.
While it waits, put progress on the status checklist and end the turn without a reply, even when a stop hook asks for output
([ai-config#3883](https://github.com/Morrison-Lab/ai-config/issues/3883), one question posted four times in 78 minutes).
Reply again only with a new result, a blocker, or a different decision, and say just what is new.
`hooks/remind-repeated-reply.py` adds a reminder when a third reply repeats an earlier one in much the same words.
It cannot see a question asked again in new words.

Outside a project thread every turn needs a reply, so answer a background notice that changes nothing in one line
([ai-config#4445](https://github.com/Morrison-Lab/ai-config/issues/4445), about 25 full recaps for notices that an agent was still running).
The same hook asks for that line when a notice follows two final replies that repeat each other.

- **Do:** refresh the checklist with `update_progress_checklist`, then call `no_reply_needed`.
- **Do:** write "The parser agent is still running, and nothing changed." for a notice with no news.
- **Don't:** post "still waiting on your answer about `<question>`" on each wake.
- **Don't:** repeat the status table, the open question and the stopping point for each notice.

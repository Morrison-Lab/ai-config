# Post in-chat feedback to the PR

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#post-in-chat-feedback-to-the-pr) to keep it out of the
always-loaded context; that section keeps the rule's one-sentence core and a
link here.

When the user gives feedback, corrections, or guidance in the CLI or chat while working a PR, paraphrase it and post it as a PR comment:

```
gh pr comment <N> --body "<paraphrase>

_Posted by Claude Code (AI agent) --- not written by a human._"
```

One to three sentences is enough.
The trailing marker is required, per [`disclose-agent-authorship`](disclose-agent-authorship.md): this comment paraphrases the user in the user's own voice under the user's own login, which is the shape most easily read as their own writing.
Don't quote verbatim --- paraphrase so it reads naturally in the PR thread.
Skip trivial acknowledgments or conversational exchanges with nothing to act on.
Post it only on a PR that passes `memories/reviewing-prs.md`'s scope test.
Feedback about an out-of-scope PR, such as a request not to touch it, stays in chat and the session notebook rather than on that PR.

This makes context visible to future @claude sessions, other reviewers, and contributors who only see the PR thread.

## Triage feedback given through a preview

A user reviewing a PR's preview links what they see there, and a preview shows the whole site, not only what the PR changed.
So a link into `pr-preview/pr-<N>/` names a page, not the scope.
Before acting on such feedback, sort each item:

- **In scope:** the PR added or changed that content, or the item is a defect the PR introduced.
  Fix it on the PR's branch, and post the paraphrase above on that PR.
- **Separate:** the content predates the PR, or it is on a page the PR did not touch.
  File it as its own issue, and route it to its own thread and PR (in a project, ask the coordinator for a new thread with the user's message attached).
  It never goes into the PR under review.

Say the sort in the first reply, item by item, so the user can correct it before any work lands.
When an item is unclear, call it separate: moving a fix out of a PR later costs a revert, and a separate PR costs nothing.
`hooks/no-preview-feedback-without-triage.py` denies a thread reply to a message that links a preview until a reply states the sort.
It cannot judge the sort itself, which is a question of what the PR changed, so the rule above still carries the judgment.

- **Do:** reply "items 1 and 3 are in scope for the PR;
  2 and 4 are separate issues, filed and routed to their own threads", then do each.
- **Don't:** put every item linked from a preview into the PR under review because the link points at its preview.

(Ezra, 2026-12-01, while reviewing the preview of [lds#3507](https://github.com/Morrison-Lab/lds/pull/3507), where every linked item had gone into that PR and a dozen came back out as separate issues: "I'm passing you links from the 3507 preview since that's what I'm reviewing, but some of these issues are unrelated to 3507;
are you considering that?", "haven't I told you to distinguish relevant from separate issues when I provide feedback based on previews?", and "are you sending independent issues to separate threads?".
[ai-config#6318](https://github.com/Morrison-Lab/ai-config/issues/6318).)

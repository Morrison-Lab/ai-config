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

## Find a highlight link's text on the page first

A link with `:~:text=` holds the words that the user selected on the rendered page.
Those words can be a code chunk's printed output, which the source does not hold, so a source search finds a neighbour instead ([the case](verify-the-right-artifact.cases.md#a-text-fragment-link-resolved-by-grepping-the-source-which-found-the-neighbour)).
`python3 scripts/find-text-fragment.py '<link>'` finds the words on the page and prints the text around them and the last heading and element id before them.
`hooks/remind-find-linked-text.py` prints that command when a message holds such a link.

- **Do:** run the script on the link, and map the heading, id and nearby text to the source.
- **Don't:** search the source for the linked words before you have found them on the page.

## Independent edits get their own thread and their own PR, even from a preview

Sorting an item "in scope" does not license pushing it onto the previewed PR.
Each independent edit, including each piece of preview feedback, is its own task: its own thread, issue and PR off `main`.
Branch off `main` unless the dependency or passage-overlap tests of [`stack-prs`](../../skills/stack-prs/SKILL.md) say to stack, and then stack with its alert.
File overlap alone never sends an independent edit to the previewed PR's owner thread ([`choose-thread`](../../skills/choose-thread/SKILL.md)).
Never push an independent edit onto the previewed PR, and never queue one on that PR's owner thread with `message_thread`.
A defect the PR itself introduced is not independent: fix it on that PR's branch, as the triage section above says.
A coordinator that relays new asks to the owner of a previewed PR makes the same mistake one level up: start a new thread per item.
`hooks/require-model-choice.py` denies a `message_thread` that links `pr-preview/pr-N`, assigns new work, and has no `Preview-scope:` line naming the content the PR itself added.
The line may instead say that the receiving thread already owns the separate item the message is about, such as the issue or PR the preview feedback was filed under.
The hook cannot judge either claim, so the line makes it be written.
Per-PR scope also holds for tests, review fixes and infra: one concern per PR ([`pr-scope`](pr-scope.md), [`small-prs`](small-prs.md)).

- **Do:** open a new thread and PR for a new general rule asked for in a preview, such as a code-layout rule for every page, off `main`.
- **Don't:** send that request to the thread that owns the previewed PR because the line that prompted it was in its preview.

(Ezra, 2026-12-02, in the lds#3589 preview: "are you remembering to separate independent edits into separate PRs, even when I give you feedback based on a PR preview?" and "are you giving each independent task its own thread?")

## One argument per line in calls with two or more named arguments

When a call has two or more **named** arguments, put every argument on its own line, in R chunks and everywhere else, including calls inside `summarise()` and `mutate()`, with one exception.
A call with fewer than two named arguments, such as `mean(x, na.rm = TRUE)` or `head(data, 1)`, may stay on one line.
The exception: when an argument is a multi-line `{` block, or a function or formula with such a block as its body, that argument and the one before it may share a line, as `expr` and `error` do in `tryCatch(expr = f(), error = function(e) {`.
Ezra raised the layout on 2026-12-02 ("swc", on a `dplyr::summarize(n = dplyr::n(), mean = mean(balance), var = var(balance))` line in the [lds#3589](https://github.com/Morrison-Lab/lds/pull/3589) preview), and set the two-named-arguments threshold on 2026-12-23, choosing it on a decision card for [psc#197](https://github.com/Morrison-Lab/psc/issues/197).
[psc#227](https://github.com/Morrison-Lab/psc/pull/227) (merged 2026-12-23) states the same rule and exception in psc and adds `lms::one_argument_per_line_linter()`, off by default.
Until a repository runs that linter, reviewers flag the miss.

- **Do:** count the named arguments, and at two or more give every argument, named or not, its own line, apart from the block exception above.
- **Don't:** pack such a call's arguments onto one line because each is short.
- **Don't:** split a call that has one named argument on this rule's account.

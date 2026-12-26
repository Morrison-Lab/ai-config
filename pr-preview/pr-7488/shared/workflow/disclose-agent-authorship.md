Every comment an agent posts to a forge --- GitHub, GitLab, or any other --- says, in the body, that an agent posted it.

The reason is that the forge cannot say it for you.
An agent driving `gh` under the account holder's credentials posts as **that person**: the comment carries their avatar, their login, and a `MEMBER` or `OWNER` association, and nothing in the API response distinguishes it from a comment they typed.
`type` reads `User`, not `Bot`, because the token belongs to a user.
So a reader deciding how much weight to give a claim, a status report, or a review has no way to tell which of the two they are reading, and the default reading is the wrong one.
`memories/gh-cli.md` records auditors mistaking exactly that.

The marker is one line, on its own, at the end of the body:

```
_Posted by Claude Code (AI agent) --- not written by a human._
```

**It deliberately does not use the robot emoji.**
That looks like the obvious choice, and it is the one thing the marker must avoid: `scripts/check-pr-fully-clean.py` matches the bare emoji as a `REVIEW_BODY_MARKERS` entry, so a comment carrying it is *admitted* into the verdict scan as a review item.
A disclosure footer on every agent comment would therefore turn every claim, every status note, and every deferral into something the fully-clean checker can read as a review --- and a claim comment carries no findings, so it would scan as a **clean** one.

**Admission is necessary and not sufficient, which is worth stating precisely.**
The comment must ALSO name the current HEAD SHA to count toward criterion 2.
A synthetic `Working on this 🤖` with no SHA returns `No review comment has been posted evaluating HEAD SHA`, not a clean verdict.
So the emoji does not single-handedly manufacture a false clean --- it removes the one filter standing between a claim comment and the verdict scan, and leaves a SHA mention as the only thing still separating them.
A claim comment that quotes the head SHA is ordinary, which is why the gap is worth closing at the marker rather than relying on the second gate.

The marker above collides with none of the checker's `REVIEW_BODY_MARKERS` (the robot emoji, `### ` plus that emoji, `code review`, `**claude finished`, `### verdict`, `verdict:`) nor with any `REVIEW_AGENT_MARKERS` entry, verified against `scripts/check-pr-fully-clean.py` on 2026-08-24.
Check a replacement marker against both tuples before changing it.

**The scope is every comment, not every review.**
Review comments are the case that already discloses, since a review body announces its own agent.
The comments that need this are the ones that read most like a person: a claim, a release, a status update, a reply on a review thread, a comment filed on an issue on the user's behalf, a paraphrase of the user's own in-chat feedback.
An issue's own **body** is not a comment and stays unattributed, per [`defer-issue`](../../skills/defer-issue/SKILL.md), which is why this item says *comment* rather than *issue*.
Each of those is short, conversational, and posted under a human login, which is exactly the shape that gets mistaken for a human.

**A disclosed reply can still read as a verdict.**
`check-pr-fully-clean.py` drops a disclosed reply only when its rejection words sit in a recognized disposition line, so a rebuttal that labels a finding in its own words ("**Blocking (wiring missing):** ...") vetoes the merge as the maintainer's not-clean.
A later disclosed status from the same login supersedes such a reply (ai-config#5283) when the status:

- names the current head on its first line;
- has a line starting `Verdict: Clean`;
- carries no rejection or open-work word ("blocking", "needs more work", "broken", "except") anywhere else, the rest of the verdict line included;
- names no other reviewer.

The superseded reply must carry a disposition word and name no other reviewer, since a relayed verdict is cleared only by that reviewer's own later clean.
A reply to a named reviewer is the exception when its first line is a disposition title ("Corrected dispositions for the agy review") and it carries no verdict, not even a not-clean phrase mid-line.
[`fully-clean`](fully-clean.md) lists what clears that reply (ai-config#5783).
The status never counts toward quorum, and never supersedes a comment without the marker, a review that names its head, or a formal review.

- **Writer:** label each finding in a reply with a disposition shape (`- **Blocking, path:line** -- rebutted.`).
  The bold holds only the label and one locator token, with the separator outside it.
  The disposition word is one of rebutted, deferred, declined, addressed, fixed, done or resolved (the checker's `_REPLY_DISPOSITION_WORD`, which also accepts other forms of rebut, defer and address).
  Keep every disposition line bare apart from an optional commit sha, and put the explanation in a paragraph of its own below the list.
  After a reply that may read as not-clean, post such a status instead of editing the reply.
- **Don't:** write `- **Blocking, encoding:** accepted.` with the colon inside the bold and a word off the list.
  The checker read that reply on [#5944](https://github.com/Morrison-Lab/ai-config/pull/5944) as the maintainer's standing not-clean (2026-11-19).
  A later status cannot supersede a reply with no disposition word, so editing the reply, with an edit note, was the only way out there.
  That is the one exception to posting a status instead of editing, and writing the shape the first time avoids it.
- **Reviewer:** flag a reply that labels a finding with a rejection word outside a disposition shape and has no later status of that shape.

**A comment posted under a genuine BOT identity needs no marker.**
The whole argument above is that the forge cannot report authorship when the token belongs to a person.
Where it belongs to an app --- a workflow posting as `github-actions[bot]`, so the API returns `type: Bot` and the UI shows a bot badge --- the forge already says it, and a marker adds nothing.
`skills/claude-agent-workflow/SKILL.md`'s in-workflow reply is that case.

The test is the **token**, not the author: an agent driving `gh` with the account holder's PAT posts as a `User` however automated the surrounding workflow is.
Check `.user.type` on a posted comment if unsure, rather than reasoning from how the comment was produced --- and pick the endpoint by comment KIND, since an issue-or-PR comment and a review-thread comment have separate id spaces and separate routes:

```bash
gh api repos/<o>/<r>/issues/comments/<id> --jq .user.type   # PR or issue comment
gh api repos/<o>/<r>/pulls/comments/<id>  --jq .user.type   # review-thread reply
```

Asking the first about a review-thread comment returns `404 Not Found` --- which reads as a missing comment rather than as the wrong route, and is the reason to pick the route by kind rather than to try one and see.

**A prose self-identification is not a substitute for the marker.**
"Claude Code CLI (local session) is working on this" already discloses, so appending the footer to it looks redundant.
Keep both.
A convention worth anything has to be checkable by one query rather than by reading each body and judging whether its prose happened to disclose --- and a uniform trailing marker is what makes a sweep, or a hook, possible at all.

**Search for the marker as a substring, never as a whole line.**
A body composed inside an indented code fence carries that fence's indentation into the posted comment, so the marker can arrive with leading spaces.
Dedenting the source to column 0 is not the fix: a column-0 line ends the enclosing list item, which closes the fence and turns the marker into prose, so the comment stops being shown as a command at all.
Whether markdownlint notices depends on the file --- measured 2026-08-24 with `markdownlint-cli2@0.22.1` in a repo-wide run under this repo's config, the same dedent raises `MD049` (emphasis-style) in `skills/post-merge/SKILL.md`, `MD046` (code-block-style) in `commands/release-pr.md`, and **nothing at all** in `skills/st/SKILL.md`.
Read the per-file lines, not the run's whole output.
A first pass at this measurement dedented one file at a time and grepped the rule codes out of the entire run, which reported `MD049` for all three --- because a *different* file was broken at the time and contributed its own `MD049` to every run.
The cause was never the invocation.
`markdownlint-cli2` unions a command-line path with the config's globs, so `markdownlint-cli2 commands/release-pr.md` lints all 573 files under the same config as a bare run --- which is why filtering the output by filename is what the loop needed.
Single-file scope does exist, and `--help` names it: `--no-globs` ignores the config's `globs` and lints the one path (573 files versus 1, measured 2026-08-24).
Reach for that rather than for a filter when isolating a file.
The mistake was attributing an error to whichever file the loop happened to be testing, which is [`metacognitive-monitoring`](metacognitive-monitoring.md)'s cause check going unasked.
`MD049` defaults to `consistent`, so it fires only where the document already established asterisk emphasis --- which makes the linter a partial detector here rather than the check.

**That `consistent` default cuts the other way too, and it is the sharper hazard.**
The marker is underscore-emphasised, so a marker that escapes its fence into prose becomes the document's first emphasis and sets the expectation to underscore --- whereupon every pre-existing `*asterisk*` in that file starts failing, at line numbers far from the edit.
`skills/migrate-discussion/SKILL.md` has exactly that shape, with two asterisk-emphasised lines around 165.

Do not rely on the linter to catch it, though.
A re-measurement on 2026-08-24 could not reproduce an `MD049` there by the same method that reproduces the other three files' results exactly, so the structural hazard is real and the detector's coverage of it is not established.
Treat marker indentation as something to get right rather than something a check will report.

**The harness's own footer is not the marker.**
A cloud session's system prompt tells the agent to end GitHub comments with `_Generated by [Claude Code](https://claude.ai/code)_`.
That line is a different string, and `scripts/check-pr-fully-clean.py` does not read it as disclosure.
On 2026-11-17 a `gia` run posted two disposition comments with only the harness footer ([#5747](https://github.com/Morrison-Lab/ai-config/pull/5747), [#5755](https://github.com/Morrison-Lab/ai-config/pull/5755)), and the checker read both as unanswered maintainer feedback, which blocked fully-clean until the comments were edited to add the marker.

`hooks/require-agent-disclosure.py` denies a comment whose body it can read, inline or in a file, and that lacks the exact marker.
A near miss such as "posted by Claude (an AI agent)" is denied too:
on 2026-11-18 one read as unanswered feedback from the account holder and blocked a merge ([#5856](https://github.com/Morrison-Lab/ai-config/issues/5856)).
It anchors the marker at the end of the body (`discloses()`).
It forgives a trailing footer only when the footer is exactly a `---` rule line followed by the `_Generated by [Claude Code](https://claude.ai/code)_` line.
Any other footer placement after the marker fails the check.
On 2026-11-20 a comment on [#6019](https://github.com/Morrison-Lab/ai-config/pull/6019), posted with `mcp__github__add_issue_comment`, was denied with the marker followed by a bare footer line, and accepted when retried with the footer first and the marker as the last line.

- **Do:** make the marker the LAST line of the body, and put the harness footer (if the harness requires one) before it.
- **Don't:** put the harness footer after the marker, or treat the footer as the disclosure marker.

**Where the marker must NOT go: content that is not a comment.**
A commit message, a title of any kind, an issue **body**, or a PR body has its own attribution conventions and its own consumers, and a trailing italic line in a commit message corrupts a changelog.
PR bodies already carry the harness's own generated-with footer.
This rule governs comment bodies.

**The first of two exemptions, and it is narrow: a comment another MACHINE parses as a command.**
`@dependabot rebase`, `@dependabot squash and merge`, and their equivalents are not addressed to a reader at all --- they are an API call wearing a comment, and the receiving bot parses the body.
Appending prose to one risks changing what it parses, for no reader's benefit, since nobody mistakes `@dependabot rebase` for a human's considered opinion.

The exemption is about the **audience**, not about brevity.
A one-line status comment is short and still has a human reader, so it carries the marker.

As of 2026-08-24 the exemption covers three sites: `skills/chores/SKILL.md`'s two Dependabot commands, and the review re-request `skills/ardi/SKILL.md` mandates, whose whole body is the reviewer's own `@`-mention.
That third one is worth naming because the first draft of this rule missed it and asserted the other two were the only instances --- an enumeration of a population nobody had queried, which is [`metacognitive-monitoring`](metacognitive-monitoring.md)'s scope-claim failure.

**No single query derives that set, so run two and say why the first is short.**
The literal `--body "@...` grep finds the two Dependabot sites and misses the third for a mundane reason: `ardi` states its review re-request in prose rather than in a `--body` command, so a command-shaped search cannot reach it.

An earlier draft of this passage gave a different and wrong reason --- that the handle is never spelled contiguously in a source file, because a diff view would summon the bot.
That is false twice over.
The handle appears in the hundreds across this corpus's markdown --- run the command below for the figure at your commit, rather than trusting one written here, since it moves whenever any file mentioning the handle changes.
And [`memories/mention-triggers.md`](../../memories/mention-triggers.md) states the gate as `contains(github.event.comment.body, '@claude')`, over comment, review and issue bodies --- file contents are not among them.
The practice of not spelling it applies to text that becomes a comment, which is what that file scopes it to.

```bash
# Option flags go BEFORE `--`; after it they are read as file operands, and the
# search silently runs unfiltered. The first draft of this block got that wrong
# and returned its own test fixtures as apparent sites.
grep -rn --include='*.md' --include='*.sh' -- '--body "@' .   # command-shaped sites
grep -rn '@claude' skills/                                    # prose sites
git grep -noi '@claude' -- '*.md' ':!shared/workflow/disclose-agent-authorship.md' | wc -l   # the figure above
```

- **Do:** omit the marker on a comment whose whole body is a command addressed to another bot.
- **Don't:** widen that to any comment that happens to be short, or to any comment posted by automation --- the test is whether a machine parses the body, not whether a machine wrote it.

- **Do:** end every agent-posted forge comment with the marker line, on its own, after a blank line.
- **Do:** keep the marker on comments whose prose already identifies the session, so one query finds all of them.
- **Do:** check a proposed replacement marker against `check-pr-fully-clean.py`'s `REVIEW_BODY_MARKERS` and `REVIEW_AGENT_MARKERS` before adopting it.
- **Don't:** use the robot emoji in the marker --- it is a review-body marker, and it converts every disclosed comment into a finding-free review item.
- **Don't:** treat a comment posted under a human login as self-evidently agent-authored because the account holder knows an agent is running.
  The reader is whoever finds the thread later.
- **Don't:** put the marker in a commit message, a title, an issue body, or a PR body.

Recurrence, 2026-11-17 ([ai-config#5785](https://github.com/Morrison-Lab/ai-config/pull/5785)):
a PR comment through `mcp__github__add_issue_comment` was denied by the PreToolUse hook for lacking the marker,
because the tool's own "Generated by Claude Code" footer is not the disclosure line.
The retry with the line added went through.

- **Do:** end the first body with `_Posted by Claude Code (AI agent) --- not written by a human._`, in addition to any tool footer.
- **Don't:** rely on a footer the tool or the session's PR instructions suggest to satisfy this rule.

(Directive from the user, 2026-08-24: "all comments online posted by bots should say so", citing <https://github.com/UCD-SERG/ucd-serg.github.io/pull/108#issuecomment-5397889734> --- an agent-authored claim comment posted under `the repository owner`, `type: User`, `author_association: MEMBER`, reading exactly like a human's.)

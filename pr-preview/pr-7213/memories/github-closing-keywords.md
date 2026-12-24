# GitHub closing-keyword parser traps

GitHub's closing keywords (`close` / `closes` / `closed`, `fix` / `fixes` /
`fixed`, `resolve` / `resolves` / `resolved`) match as a substring:
`KEYWORD #N`, with an optional colon.
The rest of the sentence is not read.
A line that *says* the keyword is not being used still closes `#N` when the
keyword sits next to the number.

Split out of [`github.md`](github.md) because that file sits at the 1250-line
gate (`scripts/check-memory-file-size.py` fires strictly above 1250, enforced with `--strict` in CI per ai-config#2970).

## A closing keyword does not auto-close a referenced pull request, only an issue

Every case in this file assumes `#N` names an **issue**.
GitHub's own docs for the feature are titled "Linking a pull request to an
issue" and describe only that direction: a PR's closing keyword closes an
**issue** it references, on merge to the default branch.
Nothing in that surface closes a second **pull request** referenced the same
way, even though issues and PRs share one number space in a repo and `#N`
reads identically either way.

Measured 2026-09-17 on `d-morrison/rme`:
PR [#1173](https://github.com/d-morrison/rme/pull/1173)'s body read "Fixes issue #1169",
where #1169 was itself an open PR (a near-duplicate CI fix).
That PR was squash-merged (`681ecbc9`, 08:19:28Z).
A query against #1169 immediately after showed `state: open`, `merged: false`
--- the keyword did not close it.
It had to be closed by hand
(`update_pull_request` with `state: closed`, or `gh pr close`).

This inverts the assumption this file's other sections make by omission:
they warn that a keyword closes an issue even when unwanted,
never that it can silently fail to close a PR when wanted.
Don't write "merging PR A will auto-close PR B" from a keyword in A's body
--- verify by querying B's state after the merge,
and close it explicitly if that's the intent.
A duplicate **issue** closes natively via
`gh issue close <N> --reason duplicate --duplicate-of <target>`
(shipped December 2024; confirm with `gh help issue close` since an older CLI may lack it),
or via the `issue_write` MCP tool with `state_reason: duplicate` / `duplicate_of: <N>`.
The two tools behave differently on a PR number, though, so treat them separately rather than as one rule.
Both use GraphQL, and the axis that matters is which *field* each one queries, not the transport.
`issue_write`'s `state: closed` path resolves via GraphQL's type-specific `Repository.issue(number:)` field,
which only exists for true issues and fails ("Could not resolve to an Issue with the number of N") on a PR number.
`gh issue close <PR-N>` resolves instead via `FindIssueOrPR`'s polymorphic `issueOrPullRequest(number:)` field
(inline-fragmented on `...on Issue` and `...on PullRequest`, so it matches either type) and **succeeds**,
closing the PR through a separate GraphQL `closePullRequest` mutation
(`PullRequestClose` in `api/queries_pr.go`) --- it just can't attach a duplicate reason to a PR
(`--duplicate-of` on a PR number fails its own client-side check: "`--duplicate-of` is only supported for issues").
Either way, a duplicate PR still needs `update_pull_request` / `gh pr close` for a close that carries duplicate semantics,
since neither tool's PR-close path has a duplicate-reason concept.

- **Do:** query the referenced PR's state after a merge that used a closing
  keyword on it, rather than assuming the keyword closed it.
- **Do:** use `update_pull_request` / `gh pr close` for a duplicate PR close
  that needs to carry duplicate semantics --- neither `issue_write` nor
  `gh issue close` can attach one to a PR.
- **Don't:** claim or plan around "merging this will auto-close that PR" for
  any `#N` that names a pull request rather than an issue.
- **Don't:** assume `issue_write` and `gh issue close` behave the same on a
  PR number --- `issue_write` queries a GraphQL field typed for issues only
  and errors; `gh issue close` queries a polymorphic GraphQL field that
  matches PRs too and silently succeeds as a plain close.
- **Don't:** attribute the difference to REST vs. GraphQL --- both tools use
  GraphQL; only the queried field's type differs.

## Measured case

The squash commit of [ai-config#1718](https://github.com/Morrison-Lab/ai-config/pull/1718)
(`b67a4cfe`, 2026-08-20) contained:

```
Closes #1717 is deliberately NOT used -- #1717 tracks the registration that
must follow this merge.

Refs #1717
```

GitHub still closed [#1717](https://github.com/Morrison-Lab/ai-config/issues/1717)
(closedAt `2026-08-20T06:40:40Z`).
The hook that commit shipped therefore never landed in `hooks/hooks.json`.
Registration had to be recovered later as #2275 / #2294.

GitHub's docs (retrieved 2026-08-26) state the syntax as
`KEYWORD #ISSUE-NUMBER` (optional colon, also uppercase):
<https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue>
They do not say the parser ignores a following negation.
This instance shows the parser still closes.

The parser also runs on commit messages merged to the default branch, not
only on the PR body.
The PR body of #1718 used `Refs #1717` and did not contain the closing
keyword.
The squash message did.

## Do / Don't for the negated keyword

- **Do:** if you must mention a closing keyword you are not using, keep the
  number off the keyword (`the closing keyword was not used for #1717`;
  `Refs #1717` only).
- **Do:** read the squash / merge commit message, not only the PR body,
  before assuming a tracker stayed open.
- **Don't:** write `Closes #N is deliberately NOT used` (or any
  `Closes` / `Fixes` / `Resolves` `#N` substring) in a commit message or
  PR body.
- **Don't:** treat a following dash, or a later `Refs #N`, as protection
  --- the keyword-plus-number substring is enough.

## Position and quoting do not shield a keyword

The scan of commit messages on the default branch reads the body as well as the subject.
Five commits pushed to a test repository by 2026-08-17, one reference each, gave this ([#1558](https://github.com/Morrison-Lab/ai-config/issues/1558)):

| Where the reference sat | Issue |
| --- | --- |
| closing keyword alone on a body line | closed |
| closing keyword in the middle of a sentence | closed |
| closing keyword inside parentheses | closed |
| closing keyword behind a `>` quote marker | closed |
| `refs` | stayed open |

Whether a squash merge carries the branch's commit messages to the default branch is a repository setting.
A PR description closes issues on a merge into the default branch whatever that setting is, so check both texts.

- **Do:** search the whole commit message for a keyword before a number.
- **Don't:** rely on a quote marker, parentheses or surrounding prose to disarm one.

## A PR number in a commit subject closes that PR

The scan treats `fix #N` as a closing keyword whether `#N` is an issue or a pull request.
[PR 5788](https://github.com/Morrison-Lab/ai-config/pull/5788) carried commit `3a85e8b` with the subject `ums: fix #5781 case and instruction wording in implementer-brief entry`.
[PR 5788](https://github.com/Morrison-Lab/ai-config/pull/5788) merged at 2026-11-18T02:42:26Z (`merged_at`), and GitHub closed the open, fully clean [PR 5781](https://github.com/Morrison-Lab/ai-config/pull/5781).
Its `closed` event at 02:42:29Z names `3a85e8b`.
Reopening it restarted its CI.
(Measurement recorded on [#1558](https://github.com/Morrison-Lab/ai-config/issues/1558).)

- **Do:** refer to a PR or issue the commit must not close as "the #5781 case" or "PR 5781", without a keyword before the number.
- **Don't:** write `fix #N`, `close #N` or `resolve #N` anywhere in a commit message, subject included, unless merging that commit should close #N.
  This holds for PR numbers too.

## Distinct from three nearby `Closes` traps

- An **invented** number filling a habitual `Closes` slot
  ([`ardi.cases.md`](../shared/workflow/ardi.cases.md), ai-config#1361).
  The number here was the *right* tracker.
- The open [#5196](https://github.com/Morrison-Lab/ai-config/issues/5196) case, a commit that closed an issue which had to stay open.
  The PR-number case above adds that the number was a pull request, and the merge closed a different, unrelated open PR.
- A **partial-ship** `Closes` that closes leftover sub-items
  ([`issue-first.md`](../shared/workflow/issue-first.md)).
  The author here was trying *not* to close.

## A `Refs` on a branch is a decision to read, not a gap to fill

The mirror of the #1718 case above.
There the squash body carried a keyword the author had not wanted;
here a brief asserted a keyword the branch did not carry,
and the branch was right to lack it.

Under a squash merge of a PR that targets the default branch,
what closes an issue is the whole squash commit message as entered, plus the PR body;
a PR targeting any other branch has its body keywords ignored, per the docs cited above.
The title counts:
the docs cited above say a keyword in a commit message merged to the default branch closes the issue,
and the subject is part of the message.
This repo sets `squash_merge_commit_title` to `COMMIT_OR_PR_TITLE` (read 2026-09-04),
which GitHub documents as the sole commit's subject on a one-commit PR and the PR title otherwise;
so a keyword in either of those reaches `main` unless the merger edits the prefilled title.
The branch's commit messages reach the squash *body* only through the default body,
which GitHub builds from them as a bullet list
when `squash_merge_commit_message` is `COMMIT_MESSAGES` (read 2026-09-04),
and a body written by hand at merge time replaces that default entirely.
So a listing of the branch's keyword-carrying commits answers what the default body would carry,
and the message actually entered is what to read once it exists.

Measured 2026-09-04 on the six wave-1 PRs,
[#3211](https://github.com/Morrison-Lab/ai-config/pull/3211) through [#3216](https://github.com/Morrison-Lab/ai-config/pull/3216),
whose first commits carry `Closes` in bd5f0400, 6bd132d3, 38222457, and 6ef32462 and `Refs` in 70caac00 and f30d108e,
on the fix-loop scripts from the first wave-1 script through r5
(r5 alone carries the shape ai-config#3203 proposed),
on issue #3068's timeline,
and on a run of `hooks/remind-brief-premises.py`.
The fixer brief asserted for every branch that its first commit already carried the closing keyword;
the assertion held for four of the six and failed for two.
The sentence entered the loop's brief on 2026-09-03, in the first wave-1 script,
and was copied into each later script through r5 without anyone re-reading the branches.
The assertion was never true for `fix/3102-memory-size-approach`,
which says `Refs #3102` because PR #3215 shipped one of the issue's two parts;
seven of that branch's nine commits carry the `Refs`, and the other two are generated merge-commit lines.
The assertion was true for `fix/3068-flag-cd-stderr` on 2026-09-03 and false by 03:57Z on 2026-09-04,
thirteen hours before the r5 script was written.
A rebase reworded the keyword out of the branch's first commit on purpose,
because the issue's first "done when" item (the warning surfaces in a live session)
is one that branch could not show;
the empty commit `78fda241` records the rebase and the reason.
Both PRs merged with hand-written squash bodies carrying `Refs`,
and both issues stayed open, which was the intended outcome in each case.
The mistake came after:
issue #3068 was closed by hand on the strength of the item
asking for a test that pins the `additionalContext` emission
plus an item the issue marks optional,
and reopened twenty minutes later once `78fda241` and `a92de7b4` on the branch were read.
The hook did not fire on the brief's sentence, and cannot:
its clauses A and B anchor a claim to a named corpus path,
and clause C fires only on the `[FINDINGS_COUNT: N]` token over findings, rounds, or reviews,
so a count in a claim about a branch's commits reaches neither.

- **Do:** before opening the PR, list the branch commits whose messages carry a closing keyword,
  in every spelling and both issue forms the parser accepts,
  with the PR's base resolved rather than assumed
  (`base="$(git remote show origin | sed -n 's/.*HEAD branch: //p')"`, or the branch a stacked PR targets):
  `git rev-list --count "origin/$base..HEAD"` first,
  since a zero says HEAD is not ahead of that base (wrong ref, uncommitted work, or a branch merged by a merge commit or fast-forward),
  and the count separates nothing-to-search from searched-and-found-nothing;
  then
  `pat='(close[sd]?|fix(es|ed)?|resolve[sd]?):? *([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)?#[0-9]+'` and
  `git log --regexp-ignore-case --extended-regexp --grep="$pat" --format='== %h %s%n%b' "origin/$base..HEAD" | grep -iE "^== |$pat"`;
  each `==` line names a matching commit and the lines under it are its matching body lines,
  which is where this repo's keywords sit,
  and the pattern carries no word boundary,
  so it also hits a word that merely ends in a keyword (`prefixes #`);
  the substring claim at the top of this file is about the sentence around a keyword,
  not about letters inside a word,
  so read each hit.
- **Do:** put whatever keyword the merge should carry in the PR body,
  scoped per [`issue-first.md`](../shared/workflow/issue-first.md),
  then read every surface the parser will see for the merge method in use.
  The PR body counts only when the PR targets the default branch (the docs cited above say so);
  on a stacked PR its keyword never fires,
  while the branch commits' keywords still fire once those commits reach the default branch.
  Under a squash merge whose body you write: the PR body, the squash title, and the squash body you write.
  Under a squash merge with the default body: the PR body, the squash title,
  and the default squash body with the branch commits listed in it.
  Under a merge commit: the PR body, the branch commits, the merge commit's subject
  (`merge_commit_title` read as `MERGE_MESSAGE` on 2026-09-04,
  the generated `Merge pull request #N from <owner>/<branch>` line),
  and the merge commit's body, which defaults to the PR title
  (`merge_commit_message` read as `PR_TITLE` on 2026-09-04);
  both merge-commit fields are editable in the dialog.
  Under a rebase merge: the PR body and the branch commits.
- **Do:** when a branch carries `Refs` where a `Closes` was expected,
  read its commit messages for the reason before treating the absence as an omission,
  and look for the acceptance item a deliberate removal names.
- **Do:** when a brief asserts what a branch's commits carry,
  run the listing above on that branch and paste its output beside the claim,
  per [`challenge-the-assignment.md`](../shared/workflow/challenge-the-assignment.md);
  the check is by hand, since the hook above does not see the claim.
- **Do:** close an issue by hand only when every required acceptance item is met,
  by the merged diff or by the evidence the item asks for (a transcript line, for an observation),
  with a comment naming that evidence.
- **Don't:** open the PR having written its body but not read what the branch's commits would land;
  the #1718 case above is a `Refs` PR body over a `Closes` squash body.
- **Don't:** read only the squash body you typed;
  the title arrives prefilled from the PR or the sole commit and reaches `main` unless you edit it.
- **Don't:** count a stacked PR's body keyword as what will close the issue.
- **Don't:** add the `Closes` because the branch appears to have forgotten it.
- **Don't:** assert in a brief that a commit carries a closing keyword the brief's author never read,
  or read once and never re-read after the loop rewrote history.
- **Don't:** close an issue by hand because its PR merged,
  or because the required items that remain unmet are the hard ones.

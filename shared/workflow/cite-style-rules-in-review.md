# Cite a style rule by its section, and lint what you cite

Ezra, 2026-12-09 (cai): "when you refer to the lab style guide in review comments, always hyperlink to the specific location in the style guide.
and simultaneously, implement a linter in lms to catch the style violation automatically going forward" ([ai-config#6579](https://github.com/Morrison-Lab/ai-config/issues/6579)).

The lab's style guides are [psc](https://morrison-lab.github.io/psc/) for code, [psw](https://morrison-lab.github.io/psw/) for prose, vds for figures, and the [UCD-SERG lab manual](https://ucd-serg.github.io/lab-manual/) for collaboration.
[`lms`](https://github.com/Morrison-Lab/psc/tree/main/lms) is the lab's shared `{lintr}` configuration, kept in psc's `lms/` directory.

## Link the section that states the rule

Every review, review comment, reply or issue comment that cites a lab style rule links the section that states it: the rendered page plus the section id, `<site>/<page>.html#<id>`.
A link to the guide's home page, to a page with no anchor, or to the source file on GitHub makes the author hunt for the rule, and a source subfile link opens a file that is not the rule's rendered home.
psc's coding-style rules live in subfiles that render inside one page, so they link as `https://morrison-lab.github.io/psc/chapters/coding-style.html#<id>`.
Read the id from the `{#...}` on the source heading;
a heading with no explicit id gets Quarto's generated one (the heading text, lower-cased, with spaces as hyphens), which you check on the rendered page before linking.
When the rule is not deployed yet, link its source lines pinned to a branch or SHA (`blob/<sha>/<path>#L<n>`) and say so.
Make the claim the link text, as [`hyperlink-liberally`](../writing/hyperlink-liberally.md#link-the-maximal-phrase) asks, so `as [the lab style asks](<url>)` rather than a trailing `([psc](<url>))`.

- **Do:** write "Name the condition first, as [the lab style asks](https://morrison-lab.github.io/psc/chapters/coding-style.html#sec-precompute-conditions)."
- **Don't:** write "as the lab style asks", or cite `[psc](https://github.com/Morrison-Lab/psc/blob/main/chapters/coding-style/avoid-nesting.qmd)`, as the review on [UCD-SERG/serodynamics#323](https://github.com/UCD-SERG/serodynamics/pull/323#pullrequestreview-6256741093) did on 2026-12-09.

`hooks/no-unlinked-style-guide-citation.py` denies a review or comment post whose body names a lab style guide with no deep link into one, or links a guide page with no anchor.
It reads `gh api` posts to review and comment endpoints (including `--input` review JSON and heredoc bodies), the `gh pr|issue` comment and review commands, and the GitHub MCP review tools.
It does not read GraphQL mutations or a body piped in from another command, and one deep link satisfies it for the whole comment, so a comment that cites two rules still owes the second link by this rule alone.
`ALLOW_UNLINKED_STYLE_CITATION=1` overrides it, for a comment that names a guide without citing a rule.

## Make sure a linter catches what you flag

A violation a reviewer has to spot by eye will come back in the next PR.
So when a review flags a code style violation that psc states, check whether an `lms` linter catches it, by running the linter on the flagged lines, not by reading its name:

1. If a linter catches it and the repository runs it, say so in the comment and name the linter.
2. If a linter catches it but the repository does not run it (no `lms` in `.lintr.R`, or the linter is off by default, as the nested-call family is until `nested_calls = TRUE`), name the linter and file an issue in that repository to turn it on.
3. If no linter catches it, add one to psc's `lms/` in the same stride: the linter in `lms/R/`, its tests in `lms/tests/testthat/`, a line in `lms/README.md`, and a link from the psc section to the linter.
   Open that psc PR from the review's thread, and link it in the review comment.
   A rule no algorithm can decide (a name that does not say what a value means) gets no linter;
   say that in the comment instead.

- **Do:** after flagging an unnamed `if()` condition, name `lms::bare_condition_linter()` and check that the repository's lint workflow runs it.
- **Don't:** flag the same pattern by hand in review after review with no linter behind it.

No hook enforces this half.
Whether a violation already has a linter, and whether a repository runs it, is not in the comment's text, so it rests on this writer rule and on the reviewer check in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#style-guide-cited-without-a-section-link).

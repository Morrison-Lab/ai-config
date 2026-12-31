# Check sources; do not answer from memory

When a source can be checked, check it before answering.
Sources include books, repositories, documentation, APIs and files.
Cite what you read (file and page or line), not what you remember.

Ezra, 2026-11-04: "never use memory when you can check."
The slip (ai-config#4957): a reply named the datasets ISL uses "from my memory of the book, not checked against the text" and then asked where the book lives.
The project library at `/mnt/project-files` held it.

- Search the library, the attached repos (`add_repo` if needed), the docs or the API first.
- Ask the user where a source lives only after naming the places you searched.
- A hedge such as "from memory" or "not checked against" is a defect, not a disclosure: replace it with the check.
- If no source exists, say what you searched and that the claim rests on inference.

Enforced by `hooks/no-answer-from-recall.py`, which denies a reply that says it answers from memory or recall in the first person.
"Not checked against" and asking where a source lives are not matched, because every pattern for them over-matched ordinary prose or missed real cases.
Those two rest on this rule alone (#4959).

Ezra, 2026-12-13: "never rely on memory for factual knowledge."
The slip: a CSCI 201 thread gave four textbooks' chapter orders "from my knowledge of their tables of contents", under a heading "Inferred, not checked live", while the publishers' pages and the library (`Morrison-Lab/mlr`) held the answers.
The hook did not match that wording, so it now also denies first-person knowledge or training hedges ("from my knowledge", "based on my general knowledge", "from training data") and "not checked live".
Marking a claim as inferred does not license skipping the check: look it up, then cite it.
Related: [`live-state-over-notes`](live-state-over-notes.md) (a note's claim about a changing condition), `hooks/flag-book-unavailable-without-library-search.py`, [`dont-take-my-word-for-it`](../principles/dont-take-my-word-for-it.md).

## Look up a public fact before calling it unknown

Ezra, 2026-11-24, after a thread left his office room, mail stop, phone and department web address off a WWU letterhead and told him it "didn't know" them: "why didn't you look them up online?" and "don't make this mistake again".
His faculty page, one search away, listed every one of them.

- **Do:** before leaving a field blank, writing a placeholder, or saying a fact is unknown, search the web (`WebSearch`, then the `web-fetch` agent for the page) and the attached sources.
  Fill the field from what you read, and cite the page.
- **Don't:** treat a single blocked request (such as a proxy 403 from `curl`) as proof the fact is unreachable, or report "I didn't know" without naming what you searched.
- If the search finds nothing, say what you searched and leave the field for the user.

## Hyperlink the evidence for every factual claim

Ezra, 2026-11-12, after a coordinator post hedged a claim with "I may be out of date on that":
"all your factual claims need citations linking to current information",
then "correction: need *evidence* hyperlinked to current information",
then "(in other words, don't rely on your neural memory)" ([#5588](https://github.com/Morrison-Lab/ai-config/issues/5588)).

- **Do:** in every message to the user, link each factual claim to the live evidence it rests on,
  such as the PR, issue, commit, workflow run, file at a sha or doc page you read this turn.
  This covers status, PR, CI and review state, settings, file contents, tool behaviour and dates.
- **Don't:** state a fact from model recall, or hedge it ("I may be out of date") instead of checking it.
  A source named without a link, or a link to an earlier report, is not evidence of current state.
- If no live source exists, say the claim is unverified.

Whether a sentence is a factual claim is not lexically decidable in general,
so most of this rests on the rule, as [#5215](https://github.com/Morrison-Lab/ai-config/issues/5215) concluded for its sibling.
One kind is: what a page or document says, lists, has or lacks.

### Read the page before you repeat what it holds

On 2026-11-13 a coordinator told Ezra "Midterm 2's sheet already has an exp/log table", repeated from a thread's report.
It had not opened the [note sheet](https://morrison-lab.github.io/lds/chapters/midterm2-note-sheet.html), and it linked nothing ([#5626](https://github.com/Morrison-Lab/ai-config/issues/5626)).

- **Do:** open the live page yourself before you repeat another session's claim about it, use the page's own wording, and link the page at its `#anchor`.
- **Don't:** pass on a report of what a page holds, or cite the report as the evidence.

`hooks/no-unlinked-page-content-claim.py` denies a project post or a relay that makes such a claim with no link in its paragraph or list item.
It cannot tell whether you read the page.

## Claims about how code or a statistical method works

A claim about what a function, package, or method does needs more than a link, because a wrong default or assumption runs without an error and returns a plausible number.
The lab teaches students to demand this of agents in wai's [Require a source for every factual claim](https://morrison-lab.github.io/wai/chapters/applied-stats-with-agents.html#sec-stats-agents-sources), so our own agents meet the same bar (Ezra, 2026-12-16).

- **Do:** link the primary source: the package's reference manual or help page, its source code, or the paper that introduced the method.
- **Do:** quote the passage that supports the claim, so a reader can check it without re-reading the whole source.
- **Do:** cite the version that is installed or pinned.
  Read it with `packageVersion("<pkg>")` or `sessionInfo()` in R, or the lockfile, and link the docs or source at that version's tag, since defaults change between versions.
- **Do:** for a statistical method, cite the original paper or a standard textbook.
- **Don't:** make the claim when no source turns up.
  Say what you searched and that you found no source, instead of stating the claim and marking it unverified.
  For these claims this replaces the "say the claim is unverified" fallback above, which still covers other claims.
- **Don't:** cite a blog post or a forum answer for how a method works when a primary source exists.

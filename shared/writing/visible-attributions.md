# Attributions are reader-visible

Credit a source where the document's readers can see it, not only in an HTML comment, a commit message, or a PR description.

psw holds the rules:

- [Adapting another course's material](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#adapting-another-courses-material) for the collapsed "Source" callout, and for saying what you adapted.
- [Material from your own work](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#material-from-your-own-work) for the lab's own work, which gets a link and no credit.
- [Cite at the end of the sentence](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#cite-at-sentence-end) for a credit that is only a citation.

Read those sections for the forms and examples.
This file holds only what an agent needs in addition, and psw wins where the two disagree.

An HTML comment (`<!-- Source: ... -->`), a commit message,
or a PR description is not an attribution:
no reader of the rendered website, slides, handout or paper ever sees it.
Credit does not cure a copied passage, though: the text must be the author's own or a marked quotation ([`avoid-unintentional-plagiarism.md`](avoid-unintentional-plagiarism.md)).

Visible credit covers every outside source a reader would want to know about:

- the book or paper an item follows;
- another course's site, notes, or repository it was adapted from;
- the person whose lecture, notes or code it was adapted from.

When a source credits its own upstream,
carry that credit along,
so the chain reaches the reader rather than stopping one hop short.

## A page's credit is not every item's credit

A page header that says "adapted from [a textbook]" covers what came from that textbook, not every item added to the page since.
[cie#115](https://github.com/Morrison-Lab/cie/pull/115) (2026-12-22) reused a worked example from an rme page,
and a reviewer asked for the textbook credit in that page's header.
The file's history showed that the example was written for rme months after the credit, with no source.

- **Do:** before you carry a page-level credit to one item, trace that item with `git log --follow` on its file, in a clone with full history, and credit only what the history or the source supports.
- **Don't:** copy a page's "adapted from" line onto an item because the page has one, or post the credit as "not checked" for the user to settle.

**Reviewers:** when you ask for an inherited credit, name the evidence that this item came from that source.

## A source the PR names is a source the page credits

When a PR description or commit message says content was adapted from, based on or inspired by a source, or links an outside page as the material's origin, the changed page credits that source too, in the same PR.
Writing the credit in the PR is a sign the page owes one, not a substitute for it.
Before pushing, check that every source the PR body or a commit names appears on a changed page.
A link given only as evidence (a bug report, a tool's source code) is not a source.
gha's `check-source-credits` ([gha#2361](https://github.com/Morrison-Lab/gha/pull/2361)) fails a PR that misses one, in a repository that calls it, and takes `source-credit-ok: <reason>` in the PR body for evidence links.
Where no workflow calls it, check by hand.
That check cannot see adaptation nobody named, so the reviewer still reads added content for structure, lists or examples that follow an outside work with no credit anywhere.

- **Do:** add the page's Source callout or citation in the same commit that writes "adapted from" into the PR.
- **Don't:** credit a source in the PR description and leave the page without it ([csci201#64](https://github.com/Morrison-Lab/csci201/pull/64) credited Stanford CS103 only in its description until a later commit added it to the page).

## Never formally acknowledge the group's own work

psw's [Material from your own work](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#material-from-your-own-work) section holds the rule:
what "the group" covers, which credits and citations stay, and what to carry over from the group's own source.
For this lab, "the group" is the maintainer (Ezra Morrison) and the members of the lab that maintains these repositories and manuals.
The group's notes are in Morrison-Lab and d-morrison repositories, such as rme, lds, mds, pds, and sds.
Material that someone outside the group wrote keeps its credit, even when it sits in those repositories.
Credit a person such as Kameron Decker Harris, Brian Hutchinson, or Logan Sizemore by name when reusing their words or lectures.

The maintainer gave two directives:

- 2026-10-05: "you don't have to give attributions for content taken from my other repos".
- 2026-10-16: "we need to stop self-citing", then "cross-refs between our repos are fine, but we shouldn't formally acknowledge borrowing content from ourselves like we do when we adapt content from others".

The rule covers a Source callout, an "adapted from" sentence,
and a bibliography entry for the group's own notes cited as the source of a definition or result.

Leave a credit to the group's own work out of new work, and remove an existing one when you find it
(read as covering existing credits, since the 2026-10-16 directive says to stop self-citing;
the earlier rule, "do not strip one that already exists unless the maintainer asks", is superseded).
Keep the cross-reference link to the group's page.

- **Do:** credit the outside book, paper or person an item follows,
  even when it reached you through a sister repository.
- **Do:** write `[Math for Data Science](https://morrison-lab.github.io/mds/...)` as a plain link, with no `[@key]` citation after it.
- **Do:** flag an existing credit to the group's own work for removal in review.
- **Don't:** report a credit to the group's own work as missing in review, or add one.

## Logan Sizemore's materials may be used freely with attribution

Ezra, 2026-12-22: "we can use Logan's materials freely with attribution".
Ezra maintains the notes and decides what they may use, so an agent relies on this statement.
The agent that wrote it down has not read the grant it rests on.
If you come across that grant and it says less than this, tell Ezra before you use more material.
Logan is read as Logan Sizemore, whose Spring 2025 lectures the lds notes credit.

So an agent may copy, adapt, move between the lab's repositories and publish Logan's lecture notes, exercises and figures,
without looking for the grant first.
Each item keeps a credit to Logan by name that readers can see, placed as in "Where the credit goes" below.
The credit moves with the item.

The statement covers Logan's own work only:

- It does not cover Kameron Decker Harris's or Brian Hutchinson's material.
  Brian Hutchinson's permission has conditions, so read its file before touching that material
  (the paragraph on permissions to use other people's material in [lds's `CLAUDE.md`](https://github.com/Morrison-Lab/lds/blob/main/CLAUDE.md)).
- It does not cover a figure or passage that Logan's lectures took from someone else.
- It does not change which repository holds graded questions and their answers.

For an item Logan wrote:

- **Do:** move an exercise adapted from Logan's lectures to the site that teaches its topic, with its "Source" credit inside the div.
- **Don't:** hold Logan's material back until a grant file turns up,
  as a session did on 2026-12-22 with two surface exercises for [vcods#23](https://github.com/Morrison-Lab/vcods/issues/23).

## The group's tools and templates are its own work too

The rule covers the group's tooling, not only its content.
A page never acknowledges the lab, its CI and build tooling, its macros, or its templates (qwt, qbt, qmt, qet, rpt, grt),
whether as an Acknowledgments section, "built from qwt", "CI tooling by Ezra", "template by Morrison-Lab" or "thanks to the lab".
Ezra, 2026-10-26, on [psw#362](https://github.com/Morrison-Lab/psw/pull/362): "we don't self-acknowledge" and "same with qwt - that's ours".
Credit still goes to outsiders by name, and a plain link for further reading stays.
The mechanism is gha's `check-self-credits` ([gha#1249](https://github.com/Morrison-Lab/gha/pull/1249)),
which needs each repository's own tools and templates listed under `names` in `.github/own-works.yml`.
Before a push, `hooks/no-push-with-failing-notes-checks.py` runs it on the added lines
([psw#761](https://github.com/Morrison-Lab/psw/issues/761)).
The hook covers a repository that calls `check-self-credits.yml`, runs the check on a `run-check.sh` line,
or gets it through gha's `content-checks.yml` bundle
([ai-config#4760](https://github.com/Morrison-Lab/ai-config/issues/4760)).
It denies the push only when the check blocks in that repository's CI,
and only notes a credit that is still uncommitted.
So word a pointer to a lab page as further reading the first time.

- **Do:** write "see the [chapter on ethics](https://morrison-lab.github.io/lds/chapters/ethics.html) in lds".
- **Do:** list the group's templates and tools under `names` in `.github/own-works.yml`.
- **Don't:** write "adapted from the [chapter on ethics](https://morrison-lab.github.io/lds/chapters/ethics.html) in lds".
- **Don't:** end a lab site with an Acknowledgments section that names the lab, its tooling or its templates.

## Material written from scratch names no source

Material the maintainer's group wrote from scratch,
with no outside source behind it, has nothing to credit,
so it carries no source line, not even one saying it is new
(user directive, 2026-10-08:
"we don't need to state sources for material that we generated ourselves").
A line such as "Source: new for Fall 2026, written for Midterm 1",
in the text or in a comment, credits nobody;
leave it out, and remove it where you find one.
Material adapted from an outside source is not written from scratch,
however much it was reworded, and keeps its credit.
A note on where a worked example's numbers came from
("the counts are invented for hand computation",
or the library version that produced them)
is not a source line, and stays.

- **Do:** leave the source line off a question, example or section you wrote from scratch.
- **Don't:** add a "new for <term>" or "written for <assessment>" line as if it were a credit.

## Where the credit goes

psw's [Adapting another course's material](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#adapting-another-courses-material) section gives the form for a credit that holds more than a citation, such as a link, a licence, or a note of changes: a collapsed `.callout-note` titled "Source".
Do not invent a separate attribution class or style it ad hoc (`.small .text-muted`), since the callout is the lab's one pattern for such credits.

A credit that is only a citation goes at the end of the sentence it supports, as `[@key]`, never on a separate "Source: @key." line
(psw's [Cite at the end of the sentence](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#cite-at-sentence-end), from Ezra's 2026-12-17 comment, [psw#887](https://github.com/Morrison-Lab/psw/pull/887)).
Change an existing "Source:" line only when an edit touches it.
A page that adapts another course's material credits that course in the callout, even when the credit is one citation.

Commentary about a source's history is not a credit, and goes in a `#rem-source-` remark div (Ezra, 2026-10-15;
see [`quarto-remarks-vs-callouts`](quarto-remarks-vs-callouts.md)).

Where content lives in small included fragments, keep each credit in the same subfile as its item, not only at the top of the page, so the credit travels with the fragment when another site includes it:

```markdown
::: {#def-overfitting}
#### Overfitting

A model *overfits* when ... [@james2021islr2e, sec. 5.1].

:::
```

A collapsed callout goes inside the item's div, as its last block before the closing `:::`:

```markdown
::: {.callout-note collapse="true"}
#### Source

Adapted from [the course page](https://example.org/notes) under its licence, with the examples replaced.
:::
```

It differs from a `#rem-source-` remark in what it holds: the callout holds the credit's link, licence and changes, and the remark comments on the source's history.
A symbol that the source uses for the same quantity goes in the definition div, per psw's [State the notation and its alternatives](https://morrison-lab.github.io/psw/chapters/note-units.html#state-the-notation-and-its-alternatives) section.

Cite books and papers through the bibliography (`[@key, locator]`),
and link an outside site's rendered page at the item's anchor,
checking that the anchor exists and holds the text the credit points to.

## What stays in a comment

A comment remains the right place for maintainer-only notes
that are not attributions:
what was checked in a PDF,
a page number not yet verified,
or a wording edit made while porting.

- **Do:** end each item whose credit holds more than a citation (a link, a licence, a note of changes) with PSW's collapsed "Source" callout.
- **Do:** credit adapted course material in that callout too, even when the credit is one citation.
- **Do:** put any other credit that is only a citation at the end of the sentence it supports.
- **Don't:** give a bare citation a "Source:" line of its own.
- **Don't:** leave an attribution only in an HTML comment.

(Morrison-Lab/sds, 2026-10-05:
every item ported from rme or lds, or following ISLR or ESL,
carried its credit only in a `<!-- Source: ... -->` comment.
The maintainer's correction was that attributions should be reader-visible,
and in divs;
[sds#72](https://github.com/Morrison-Lab/sds/pull/72)
moved all 20 into PSW's Source callouts,
after a first attempt that invented an `.attribution` class
was caught for contradicting PSW.
Later the same day the maintainer added that credits to their own repositories are not needed,
pointing at one of the PR's rme credits,
so the PR's commit `714dd913` dropped its rme and lds credits,
and `aae43d26` kept those to ISLR, ESL, Dobson and the lecturers the lds notes credit.)

(Morrison-Lab/mlg, 2026-10-08:
23 questions in mlg's question bank ended their answers with
"Source: new for Fall 2026, written for ...",
and two more carried the same note in an HTML comment.
The maintainer pointed at one of them on
[mlg#67](https://github.com/Morrison-Lab/mlg/pull/67),
which removed all of them and kept the notes on where each question's numbers came from.)

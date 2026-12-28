# Move content when it helps the reader, and check what the move breaks

Move, cut, or insert a passage whenever it helps the reader, then check that nothing was lost and that the text around the edit still holds.
psw's *Organizing a document* chapter holds the rules:

- [Keep the narrative intact when you insert or remove content](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#keep-the-narrative-intact-when-you-insert-or-remove-content)
- [Make each paragraph follow from the one before](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#make-each-paragraph-follow-from-the-one-before), which also covers the page that content belongs on and the count of uses that a move strands
- [Avoid forward references](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#avoid-forward-references)
- [Put each topic where a reader looks for it](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#group-by-topic), which says when a section belongs on another page

Read those sections before you move, insert, or remove a passage.
This file holds only what an agent needs in addition:

- when a move needs no permission, and what to check before and after one
- where removed content goes, and what happens to the outtakes copy when it returns
- how an inserted step or a merge can break the order of a document

When writing or editing prose, rearranging is part of the edit, not a separate
permission to seek.
A section, subsection, paragraph, or sentence may move --- within the document
you were asked to touch, and in a multi-document repo (a website, a book, a
manuscript, a docs site), **across** documents --- whenever moving it makes the
prose you are writing more straightforward or removes a defect that staying
put would leave in place.

This is the standing case for the remedy several review-side rules already
prefer over a local patch.
[`forward-references.md`](forward-references.md) takes reordering as the first
fix for a forward-pointing phrase, ahead of keeping it as a working link.
[`challenge-redundant-content.md`](../workflow/challenge-redundant-content.md)
asks whether two copies could consolidate into one.
Related content stranded across distant sections or distant files is the
third shape: nothing points at it as broken, but a reader assembling the full
picture has to hold pieces from several places in mind at once, which a single
reordering pass can fix outright.

## What licenses a move

Three motivating cases, and the list is illustrative rather than exhaustive:

- **A forward reference.** The content a sentence points ahead to can move
  earlier instead of the sentence being reworded around a dangling pointer.
- **Duplicate content.** Two passages saying the same thing can collapse to
  one, with the surviving copy placed wherever it is first needed.
- **Related content split across distant locations.** A concept explained in
  one section and used three sections (or three files) away reads better with
  the explanation moved next to its first real use, or with both pulled
  together under one heading.

## Cross-document scope

In a multi-document repo, the same three cases can span files rather than
sections: a Quarto book's chapter, a docs site's page, a manuscript's section.
Content drafted in the file that happened to be open is not anchored there by
that fact alone --- if it is more at home in a different document, moving it
there is in scope for the same edit, not a separate restructuring project to
propose first.

## Removed content lands elsewhere or is justified

Every sentence, definition, example, exercise, citation or figure a diff deletes from a page must reappear somewhere in the repo, or the PR must say why it is gone.
Acceptable destinations are the surviving copy of a duplicate, the page it moved to, and an outtakes file.
Acceptable reasons are that the content was wrong (say what was wrong), that it duplicates content that stays (name where), or that its owner asked for removal (cite the request).
"Tidied", "simplified" and "shortened" are not reasons.

This is the writer and reviewer layer behind gha's [`check-removed-content`](https://github.com/Morrison-Lab/gha/tree/main/check-removed-content) ([gha#1791](https://github.com/Morrison-Lab/gha/issues/1791)), which fails a pull request when a prose sentence it removes shares too few word sequences with the lines it adds, or when a sentence it keeps loses a cross-reference link.
`removed-content-ok: <reason>` in the pull request's description excuses a deliberate removal.
The three layers are described in [`checks-need-writer-and-reviewer-instructions`](../workflow/checks-need-writer-and-reviewer-instructions.md).

- **Writer:** before deleting a passage, decide its destination or its reason, and write it in the PR description.
  A move is a deletion plus an addition, so name both ends.
- **Reviewer:** for each deleted block in the diff, find where it reappears, quoting the added lines, or find the stated reason.
  Search by a distinctive phrase, then by the idea, since a reworded move shares no phrase.
  A deletion with neither is a finding, even when the check passed, because the check matches text and a reworded or half-moved passage can evade it.
- **Do:** report a removal whose destination you cannot find as a finding that quotes the removed lines.
- **Don't:** accept "consolidated" or "cleaned up" without finding the surviving text.
- **Don't:** treat a passing content-preservation check as having verified this.

An image belongs to its figure.
When a diff removes the last reference to an image file, the image has no reader and no owner.
It either moves to the outtakes file with its figure, or is deleted in the same PR with the reason in the description.
A file left in the image directory with no reference hides the loss, because nothing renders it and nothing fails.

- **Writer:** after removing a figure, search the repo for the image's file name.
  If nothing else references it, move or delete it in the same PR and say which in the description.
- **Reviewer:** for each figure the diff removes, find where its image file went, or find that another page still uses it.
  Do this from the diff, not from the output of an orphaned-image check, since that check had no caller in the seven notes repos on 2026-11-09 ([#5233](https://github.com/Morrison-Lab/ai-config/issues/5233)).
- **Don't:** leave an unreferenced image in the tree because deleting it feels risky.
  Git history keeps it, and an outtakes file keeps it where a reader can see.

## Restored content is deleted from the outtakes

Ezra, 2026-12-14: "when we return removed content to a repo do we check for duplicate content in outtakes" ([#6722](https://github.com/Morrison-Lab/ai-config/issues/6722)).
The section above sends content to an outtakes file.
This section covers the trip back.
A block of text must not sit both on a live page and in an outtakes file.
A block left in both places forks the next time either copy is edited, and nothing renders the outtakes copy to show that it has gone stale.

There are two ways to restore content.
Enabling the disabled include, by unescaping and uncommenting it as [`course-repos`](../../memories/course-repos.md#format-outtakes-with-per-file-escaped-includes-directly-at-removal-sites) describes, renders the outtakes file itself, so no copy exists and nothing needs trimming.
Copying text out of the outtakes file into a live page makes a second copy, and this rule applies to that copy-restore.

The gate is gha's [`check-outtakes-duplicates`](https://github.com/Morrison-Lab/gha/tree/main/check-outtakes-duplicates) ([gha#2445](https://github.com/Morrison-Lab/gha/issues/2445)).
By default it fails a PR when a run of added lines on one side shares, with one file on the other side, a run of 15 or more consecutive verbatim words, or at least 60% and at least 10 of its 6-word sequences.
It counts only new duplication.
In a changed file, a 6-word sequence is not scored when that file held it at the merge base outside an opted-out paragraph, or when it moved: some changed file on the same side lost it from text outside an opted-out paragraph, and no more changed files there newly hold it outside an opted-out paragraph than lost it.
Files are counted, not copies.
So editing, reflowing, or moving an existing duplicate passes, while copying a passage into a file that did not hold it is scored in full, one file's deletion does not cover new copies in two other files, and deleting an opted-out copy covers no new copy elsewhere.
`<!-- outtakes-duplicate-ok: reason -->` in the paragraph of either copy keeps a duplicate on purpose.
Put it on the added copy, where the reviewer sees it in the diff.
Its reason says why both copies must stay, such as an outtakes file kept as a verbatim record of a retired lecture.
The check misses a copy reworded enough to fall under both thresholds, a run of added text under 15 words, an outtakes file left empty, a disabled include left pointing at an empty or deleted outtakes file, a second copy added to a file that already held the text outside an opted-out paragraph, and any change that adds no line of a duplicate.
That last case covers a restore made by deleting or moving only the comment markers around a commented-out copy on a live page, and deleting an opt-out comment that sits on its own line.
The reviewer covers these cases.

- **Writer:** in the PR description of a copy-restore, name the outtakes file and the text deleted from it, or, when an opt-out keeps the outtakes copy, the outtakes file and the opt-out's reason.
- **Reviewer:** for each block a diff adds to a live page, search the outtakes files for it, and for each block a diff adds to an outtakes file, search the live pages for it.
  Search by a distinctive phrase, then by the idea.
  A block still on the other side is a finding that quotes both copies, even when `check-outtakes-duplicates` passes, unless the paragraph of either copy carries an opt-out whose reason holds.
  With the same opt-out exception, so are a copied run under 15 words that the other side still holds, comment markers removed from around a passage that an outtakes file still holds, and a second copy added to a file that already held the text, while the other side still holds it.
  None of these duplicate cases covers an uncommented block the diff only edits, reflows, or moves, within its file or from another file on the same side, deleting it there: that duplicate already existed, and existing duplicates are not swept.
  Removing the comment markers from a commented-out copy is a restore, not an edit.
  Also flag, with no exception, an outtakes file the diff empties without deleting it, a disabled include left pointing at an outtakes file the diff emptied or deleted, a removed opt-out comment whose paragraph an outtakes file or live page still duplicates when no copy keeps an opt-out, a copy-restore whose PR description does not name what the Writer line asks for, and an added opt-out whose reason does not say why both copies must stay (such as "cleanup later").
- **Do:** delete the outtakes copy in the PR that copies the content back, and delete the file and its disabled include once the file is empty.
- **Do:** delete a passage from the live page in the PR that sends it to the outtakes.
- **Don't:** copy a passage out of the outtakes and leave the outtakes copy for a later cleanup.
- **Don't:** copy a passage into the outtakes and leave it on the live page.

Existing duplicates are not swept, per [No sweeps for new rules by default](../../AGENTS.md#no-sweeps-for-new-rules-by-default).
A `whole-tree` run on 2026-12-14 counted 35 paragraphs in 24 of lds's live files that 16 outtakes files still hold.
Reproduce it from an lds checkout with `OTD_WHOLE_TREE=true OTD_FAIL=false python3 <gha>/check-outtakes-duplicates/check-outtakes-duplicates.py`.
The check reports one of them only when a PR copies its text, past either threshold, into a file that did not hold that text at the merge base.

## Keep the narrative intact around every insertion and removal

Ezra, 2026-12-10, after the car-data hyperplane examples on lds's linear-functions page read as non sequiturs once the results they applied had moved to lads: "when you extract content, make sure what's left behind still has a coherent narrative flow", "likewise, when you insert content, make sure not to disrupt narrative flow", and "reviewers should check for coherence not only in changed lines but also the content around them".
psw's [Keep the narrative intact when you insert or remove content](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#keep-the-narrative-intact-when-you-insert-or-remove-content) section states what the writer rereads after a removal or an insertion, the linked lead-in sentence to give an example whose definition moved away, and what the reviewer reads around each changed line ([psw#806](https://github.com/Morrison-Lab/psw/pull/806)).

Every check in the next section asks whether a pointer still resolves or whether a word survived.
This one asks whether the text still reads as one argument, which no pointer sweep and no preservation diff can answer.
Removal covers a move to another page or site, a page split, a dissolve, a send to the outtakes, and a duplicate-definition cleanup.
An agent does these things in addition:

- **Writer, when a definition or result moves away from its example:** give every example left behind that lead-in on the source page, in the same PR as the move.
- **Reviewer:** report a coherence defect as a finding that quotes the stranded passage and names the edit that stranded it, even when the passage sits wholly in lines the diff does not show.
- **Do:** list, in the PR body of a move, each example or transition left behind and the lead-in or rewrite it got.
- **Do:** do the after-removal read on the rendered page (the PR preview or a local render), from the heading above the first cut to the heading below the last, before the PR goes to a reviewer or onto a merge card.
  The source diff hides what an include, an inline value, or a link's text does to the sentence around it.
- **Do:** after you insert a sentence, read the first words of the next one.
  A "For example", "So" or "This" there leaned on the sentence that is now one place too far back, so move the insertion or reword the opening.
  On mds#1052 a sentence about the value at zero went in between a formula and the "For example" that computes one of its values, at 1.5
  (Ezra, 2026-12-25: "is 'For example,' a non sequitur", and "you should have rechecked narrative flow after inserting content?").
  gha's [`check-stranded-transitions`](https://morrison-lab.github.io/gha/reference/check-stranded-transitions.html) warns on an unchanged line that opens this way after its passage was replaced.
  It cannot see a transition whose own line the diff edits, or one that opens in other words, so it does not replace the read.
- **Don't:** count term-link, link and lone-subfloat checks going green as that read.
  On sds#717 (2026-12-13, Ezra: "are you checking that what's left behind is coherent?") every check passed while the page held a dropped word ("using and the `cv_mse()` function"), a parenthetical whose link text was a stranded title ("what the cross-validation estimate estimates"), and an example that still leaned on an lds exercise for its setup.
- **Don't:** call a move done because the moved text landed and every link resolves;
  read what stayed behind.

## Check the reading path before moving content between pages

Ezra, 2026-12-14, after a coordinator recommended moving the lds K-nearest-neighbors section to the nonparametric models chapter by topic fit, without checking where that chapter falls in the course: "did you consider how that move affects the number of forward references and narrative flow through the notes?", "when considering forward references, did you check for unlinked mentions that should be linked?", and "are there broader principles to learn?"
psw's [Make each paragraph follow from the one before](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#make-each-paragraph-follow-from-the-one-before) section answers with three rules: put content on the earliest page that needs it, judge a move, split, or merge by the reader's whole path, and count the uses that a move strands before making it ([psw#820](https://github.com/Morrison-Lab/psw/pull/820)).
An agent applies them with these details:

- **Reading order:** a notes site's reading order is the sidebar order of `_quarto-website.yml`, and a course site's is its calendar.
  Topic fit picks candidate homes, and the first page that uses the content decides among them.
- **Dependencies:** a later page depends on content when it links it, cites its id, uses its symbol, names its term in plain words, or assumes the concept without naming it.
  An unlinked mention is a dependency that a link count misses, and it is also a link that should exist.

Before recommending or making a move of a definition, result, example or section between pages:

1. Read the reading order, and place the old and new homes in it.
2. List what moves: each id, each defined term with its aliases, and each symbol.
3. Count the uses of each between the two positions in reading order: the rest of the earlier position's page after it, the pages in between, and the part of the later position's page before it.
   Count `@id` citations, `[text](#id)` links, and plain mentions of the term or its symbol.
   A move to a later page turns the uses in that span into forward references.
   A move to an earlier page leaves the uses in that span after the definition.
   For a move to a later page, uses above the old position were forward references already, so the move does not add them.
   Pages outside that span keep the same order relative to the content, so the move changes nothing there.
   Where the site builds a dependency graph (`dependency-graph.json`, from gha's [`build-dependency-graph`](https://github.com/Morrison-Lab/gha/tree/main/build-dependency-graph)), read the edges into the moved ids from it.
   The graph records only references made inside definition and result divs (`def`, `thm`, `lem`, `prp`, `cor`), so it undercounts.
   gha's [`check-forward-crossrefs`](https://morrison-lab.github.io/gha/reference/check-forward-crossrefs.html), run over the whole tree, lists forward references, and psw's [Make each paragraph follow from the one before](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#make-each-paragraph-follow-from-the-one-before) section says why its number is not the count this step needs.
   Its `mention-min-words` input sets the shortest term it matches.
   When the caller sets `prior-repos` or `prior-dirs`, it also treats a term that an earlier site defines as already introduced.
   Take the count from a grep of each page in the span for every id, term, alias and symbol, and read the graph's edges and the check's findings as leads for the grep, not as a bound on it.
4. Count the same uses that the move removes, such as mentions that were forward references to the old home and now follow the new one.
5. When a definition moves and its example stays, count the pages between them in the new reading order.
   Put that count in the recommendation or on the decision card.
   By default, write a short example right after the definition, from data already on its new page, and keep the old worked example as a later application.
   On lds#4236 three definitions moved 5, 6 and 16 pages ahead of their examples.
   A card offered to leave the examples behind as an equal choice and did not say how far apart they were
   ([#7263](https://github.com/Morrison-Lab/ai-config/issues/7263)).
6. State both counts, and the pages they fall on, in the recommendation and in the PR body, as the move's cost beside its benefit ([`rec`](../../skills/rec/SKILL.md) rule 6).
   Link each plain mention that the move leaves after the definition, in the same PR.

- **Writer:** run the six steps before the recommendation, not after Ezra asks.
- **Reviewer:** on a PR that moves content between pages, find the counts in the body and spot-check one page between the old and new homes that uses a moved term, for a plain mention the counts missed.
  A move PR with no counts is a finding.
- **Check:** gha's `check-forward-crossrefs` ([gha#2454](https://github.com/Morrison-Lab/gha/pull/2454)) runs in lds, mds, pds, sds and psw as of 2026-12-26.
  psw's [Make each paragraph follow from the one before](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#make-each-paragraph-follow-from-the-one-before) section lists the uses that it flags.
  It is warn-only by default.
  The annotation gates of mds, pds, sds and psw fail a PR on a warning from any workflow,
  and lds's gate fails on one from the workflows it lists, this check's among them.
  So once a repository calls the check, a finding there blocks the move until it is fixed or excused with an allow comment that gives a reason.
  Its output gives leads for step 3's count, not the count.
- **Do:** write "Moving KNN to page 8 adds 5 forward references (pages 5 to 7: three `@def-knn` citations, and two plain mentions of 'nearest neighbors' on page 6) and removes none."
- **Don't:** recommend a destination by topic fit, or count only links and `@id` citations.

## What a move has to preserve

Relocating prose is authorship, not a no-op, for exactly the reason
[`ascii-punctuation-in-source.md`](../coding/ascii-punctuation-in-source.md)
gives for a section moved between files: "the diff cannot tell a move from an
authoring pass, and neither can a reviewer." Everything that rule and its
neighbors already require of moved prose still applies here; this fragment
grants the move, it does not exempt it from what a move costs.

- **Self-references go stale.** "This section", "as noted above", "earlier in
  this file" are relative to where the text used to live.
  [`forward-references.md`](forward-references.md)'s "Moving prose makes
  self-references stale" section is the sweep to run --- grep the moved block
  (and, for a cross-file move, the survivor left behind) for locative and
  directional phrases, and re-point or delete every one that no longer
  resolves.
  **A phrase grep only catches the instances that quote their target.**
  A reference can allude to a moved rule in its own words --- "the UMS rule
  above", naming no heading --- and a grep keyed on the target's wording
  finds nothing to match.
  Once a reviewer (or a self-sweep) has found more than one instance of this
  defect in a moved block, stop pattern-matching and read the block end to
  end, checking each `above`/`below`/`bullet`/`section`/`rule` reference's
  actual target by hand --- the site list for this defect class is derived by
  reading, not by grep, because it is defined by what a sentence refers to
  rather than by what string it contains.
  See [`address-every-comment.cases.md`](../workflow/address-every-comment.cases.md),
  "A defect whose surface form varies defeats a phrase grep", for the case
  this generalizes from --- a quoted-heading grep sweep still left two more
  rounds' worth of differently-worded instances for reviewers to find.
- **Inbound links to the SOURCE file go stale too, and the sweep that finds
  them is an enumeration rather than a search.**
  The bullet above sweeps the moved block and the survivor left behind.
  Both are searches over *text you moved*, so both are blind to the other
  direction: a third file that links to the source file and describes content
  that has just left it.
  Nothing turns red, because the link still resolves to a file that still
  exists, and the reader who follows it lands somewhere real and finds no trace
  of what was cited, with no pointer onward.

  A phrase search over the moved content **sometimes** finds these, and cannot
  be relied on to.
  A citing file that quotes the moved block's own distinctive string --- an
  error message, a command --- does match.
  One that paraphrases in its own words does not, and neither does one that
  cites the *file* for a claim it states differently.
  So a clean phrase sweep is evidence about the sites that quote, and says
  nothing about the rest, which is exactly the reading that makes it feel
  finished.

  Enumerate instead.
  List every inbound link to the source file, then ask of each, one at a time,
  whether the claim it makes still describes something in that file:

  ```bash
  grep -rn '<source-basename>' --include='*.md' .
  ```

  That list runs to dozens of files in a corpus this size, so narrow it
  mechanically rather than by eye: take the distinctive terms of the moved block
  and keep only the links whose surrounding lines contain one.

  Report that count with its exclusion and its commit, or not at all.
  A sweep's own fixes change what it counts, so the population moves between
  the measurement and the sentence about it --- which is why no figure is
  quoted here.
  See [`reorganize-prose.cases.md`](reorganize-prose.cases.md), "A sweep's count
  moves while you write the sentence about it".
  That filter is a heuristic in both directions, and both matter.
  It surfaced two real stale sites here, and it also returned two false
  positives keyed on a phrase as generic as "default branch", so read its
  output as a shortlist to check by hand rather than as the answer.

  - **Do:** enumerate the inbound links and check each claim against the source
    file's remaining content.
  - **Do:** narrow a long list by context overlap with the moved block, then
    read the survivors.
  - **Don't:** read a clean phrase sweep as having checked this direction ---
    it covers only the citing sites that happen to quote.
  - **Don't:** write this rule and skip running it, which is how the move that
    prompted it left two stale links standing after the sweep was codified.

- **A downstream count or position reference can silently break**, even
  though you touched neither its sentence nor its file.
  [`forward-references.md`](forward-references.md)'s "Inserting prose makes a
  downstream back-reference stale" section covers the mechanism: content
  inserted or removed ahead of a count-based pointer ("the two sections
  above", "the previous chapter") changes what that pointer resolves to.
  Prefer naming a target over counting to it, in prose you touch either way.
- **A relocation can hand a reference a new, closer, wrong antecedent,
  without the original target moving or vanishing at all.**
  The two checks above both ask whether a reference still resolves, which is
  a question about the reference's own target.
  This failure resolves fine by that test --- the intended target is still
  there, several entries up, untouched --- and breaks anyway, because
  something nearer moved in front of it and reads as the referent instead.
  The two checks above are answered by looking *at the reference's target*;
  this one is answered by looking *at what now precedes the reference*, which
  is why finishing them does not catch it.
  It hits a moved block's own opening sentence hardest, because a mover
  naturally checks the seams they created --- what now follows the block,
  what the block now follows --- while the block's first few words get read
  as content rather than as a reference in their own right.
  A demonstrative ("this", "that", "the same X") at the very start of a
  relocated entry is the shape to check first: read only the text now
  directly above it and ask whether it could pass as that demonstrative's
  antecedent, even wrongly.
  Fixing it by moving again just relocates the same exposure; naming the
  referent at first mention (instead of pointing at "the same defect" or
  "this pattern") holds wherever the entry ends up, so prefer that repair.
  **Do:** name the referent explicitly in a relocated block's opening
  sentence, and re-check that opening sentence against whatever now
  immediately precedes it after every move.
  **Don't:** treat "the target still exists somewhere earlier" as clearing a
  relocated block's own opening reference --- a nearer, wrong antecedent can
  capture it even when the real one is untouched.
  (Morrison-Lab/ai-config#3375, 2026-09-09: a paragraph opening "the same
  defect" landed just below an unrelated paragraph describing a case where a
  figure does *not* go stale, so its nearest antecedent read as the opposite
  of what it meant, even though the entry's real referent sat unmoved several
  entries earlier and every mechanical check --- an identical sorted line
  multiset, all five repo checks --- was clean.)
- **Line-level checks are diff-scoped, so a moved line is a line you just
  wrote.**
  [`ascii-punctuation-in-source.md`](../coding/ascii-punctuation-in-source.md)
  and [`semantic-line-breaks.md`](semantic-line-breaks.md) both judge added
  lines, and a relocation adds every line it touches --- there is no
  grandfathering for content that merely changed address.
  Bring a moved block into compliance with both on the way, the same as any
  other line you add.
- **An insertion can split a list item from its continuation.**
  A bullet's later lines are indented under it, so a block added after the bullet's first lines, rather than after its last, leaves the remaining indented lines attached to the wrong item, and a reader's "neither" or "the check" loses its antecedent.
  Read the lines that follow the insertion point before writing, and run `scripts/semantic-line-breaks.py` on the file without `--write` and read its diff, since the preview shows a stranded continuation line.
  (Two insertions on 2026-11-09, [ai-config#5239](https://github.com/Morrison-Lab/ai-config/pull/5239) and [psw#553](https://github.com/Morrison-Lab/psw/pull/553), each stranded one;
  a reviewer caught the first, the preview the second.)
  - **Do:** insert after the last indented line of the item you are extending.
  - **Don't:** treat a one-line summary from the formatter as the check.
    Read the diff it prints.
- **Referenced assets move with their content.**
  [`migrate-referenced-assets.md`](../workflow/migrate-referenced-assets.md)
  covers images, data files, and anything else a moved passage embeds by
  relative path --- grep for them and confirm each exists at the destination,
  since a missing local asset frequently degrades silently in HTML and fails
  loudly (and late) in a PDF render.
- **Prove nothing was lost, and nothing was gained by accident.**
  A whitespace- and markup-normalized word-level comparison between the
  pre-move and post-move text, run in both directions, is what
  [`ascii-punctuation-in-source.md`](../coding/ascii-punctuation-in-source.md)
  and [`fail-fast.md`](../principles/fail-fast.md)'s "third pattern direction"
  both point to for this: a one-sided "did anything go missing" diff cannot
  see a token the move itself introduced, such as a diff header or stray
  marker a mechanical extraction leaked into the result.

  **That proof cannot stand in for the self-reference sweep above, and it is
  the substitution to expect** --- the word comparison is the more rigorous
  of the two, it runs in both directions, and it returns a clean verdict, so
  having run it makes the softer-sounding grep feel already covered.
  It is not, and the reason is structural rather than a matter of thoroughness:
  a preservation check tests **membership** in the union of the results, while
  a pointer's correctness is a **relational** property of where its target sits
  relative to it.
  A split leaves both the pointer and its target present somewhere, so the
  comparison reports nothing lost --- correctly --- while every "see below"
  whose target went to the sibling file now resolves to nothing.
  The two checks are independent, and only one of them can see this.

  **A pointer's target is one relational property;
  a rule's scope and its location are two more, and a condensing move breaks those with the vocabulary conserved exactly.**
  Measured on Morrison-Lab/ai-config#3572, which moved three sections out of `CLAUDE.md` and ran this comparison at line and then token granularity: two rules were damaged while it reported the words accounted for.
  One had moved wholly into the fragment, so the totals balanced and what was lost was only its availability to a reader who never opens that fragment.
  The other left its section no longer stating its own titular obligation, with the original sentence intact in the fragment, so nothing read as missing.
  A third arrived later and is the sharpest, because it damaged a rule by **adding** words: the fix for the first widened a qualifier from one review state to every review state, contradicting a paragraph a few lines above it in the same bullet list.
  A removal-oriented diff cannot show that at all.

  Three checks follow, and none of them counts words.

  1. **Scope.**
     For each qualifier in the condensed text, name what it qualified in the original.
     This is [`fact-check-prose`](fact-check-prose.md)'s condensation rule --- a shorter sentence is under pressure to choose the claim's scope wider --- reached here by a different route, so run that rule rather than a second copy of it.
  2. **Location.**
     Ask which rules the move took *out of loading*, not merely out of one file.
     `python3 scripts/check-context-closure.py` already decides this: it lists the auto-loaded root as `d0` and each `@`-imported file as `d1`, and a file that is only *linked* appears nowhere in it.
     A rule that leaves that listing is available on demand and unavailable by default, whatever a content total says.
  3. **Neighbours.**
     Read each rewritten statement against the paragraphs now adjacent to it in the destination.
     This one stays human: a contradiction between two claims is a property of the pairing, and no lexical rule decides it.

  The obvious shortcut for the first check was built and measured before being claimed, and the measurement did not support shipping it.
  Flagging a heading when *any* distinctive word of it is absent from its body fires on roughly three quarters of this corpus's level-2 headings;
  requiring that *no* word be shared still fires on about a quarter, and misses the case above, whose body kept two of the heading's four words.
  Those proportions hold across stopword list, stem length and whether fenced blocks are skipped, though the exact counts move with each.
  What that measurement does **not** establish is the claim it is tempting to draw from it: the check would run over a move's own diff, where the population is a handful of sections rather than thousands, so the whole-corpus rate is the wrong denominator and the diff-scoped experiment is still open (Morrison-Lab/ai-config#3575).

- **A line's "pre-existing" status is a fact about a destination, not about a
  file.**
  A line that has sat in the source file for months is an **added** line in the
  file a split creates, so every line-level rule --- banned glyphs, one
  sentence per line, house punctuation --- applies to it there.
  The trap is that both halves of a split feel like the same file, so a scan
  run on the survivor, where the lines genuinely are pre-existing and
  genuinely are out of scope, reads as having covered the move.
  Scan each destination separately, and treat a relocated line by where it is
  landing rather than by where it has been.
- **A multi-document move can break navigation and cross-file crossrefs.**
  A Quarto sidebar, table of contents, or `_quarto.yml` entry that named the
  section by its old location may need updating, and a crossref id
  (`{#sec-...}`, `{#def-...}`) used from another file has to keep resolving
  after the move --- check with the project's own render or a link-check pass
  rather than assuming project-wide unique ids make this automatic.

## The sweep needs a trigger, and the split now has a mechanical one

Everything above says *what* a move has to preserve.
None of it says *when* to check, and
[`skill-checklists.md`](../workflow/skill-checklists.md) is explicit that a
checklist with no stated pause point is read only by whoever was already
careful.

That gap used to cost little, because relocating prose was an occasional and
deliberate act, prepared for by whoever chose it.
It is no longer.
`scripts/check-context-closure.py` enforces a 100,000-byte cap on every
non-root auto-loaded fragment, and it fails rather than warns, so a fragment
that grows past the line forces a `.cases.md` split on whoever happens to be
editing it that day.
The split now arrives as a red check mid-task rather than as a plan.

So the observable pause point is **the cap check failing**, and that check's
own remediation message names the sweep and the deriving command, so a mover
meets both at the moment the split is decided rather than having to recall a
rule in a different file.

**What earns the split this treatment is that no other instrument here can
see what it breaks.**
The bullet above notes that line-level checks are diff-scoped, so a moved
line is a line you just wrote.
The complement is the half that hides the defect: the thing that line
*refers to* is content that did **not** move, so it appears in the diff as
unchanged context or not at all.
A reviewer reading the diff closely therefore sees the pointer and never sees
what it points at, and `check-links.py` is no help either, since a positional
reference is prose rather than a link.

The remedy is unchanged and already written down --- fix each hit by naming
its referent, per
[`forward-references.md`](forward-references.md)'s "Sweep the general
directional pattern" section, rather than by flipping the direction or
repointing at the file the content stayed in.
A name survives the next reorganisation and a pointer survives only until the
file it names moves.
Note that this is the rule failing to *fire* rather than the rule being
incomplete, which is why the fix is a trigger rather than another statement
of it.

## Inserting into a procedure can break an ordering dependency nothing marks

Insertion already appears above, in "What a move has to preserve": content
inserted ahead of a count-based pointer changes what that pointer resolves to.
This is a **different** failure with the same trigger.
There the broken thing is a *visible reference* whose referent moved.
Here it is an *implicit operational prerequisite*, and nothing visible breaks
at all.

It appears wherever a document's steps are meant to be *executed* rather than
only read --- a skill, a runbook, a setup guide.

Such a document carries dependencies that live in the **order** rather than in
the words: a variable has to be defined before it is used, a snapshot has to be
taken before the thing it records, a lock has to be acquired before the work it
guards.
Insert a new step on the wrong side of one and the paragraph still reads
correctly, because a paragraph does not know where it sits.
No directional word appears, so the forward-reference grep cannot see it.
Nothing is stale, so the self-reference sweep cannot either.
Both sweeps are keyed on marks in the text, so what defeats them is precisely
an **unmarked** dependency --- a reader who understands what the step is *for*
can still catch it, and in practice reviewers do.

Two kinds, and the difference is **how the dependency is found**, not whether
a machine can check it once found:

- **Mechanically discoverable.**
  A shell variable used above its assignment.
  A scan can surface the candidate by collecting assignments and uses across a
  file's fenced blocks.
  It surfaces candidates rather than defects: a variable may be inherited from
  the environment, assigned conditionally, scoped to a function, or shown in
  an independent example, so a human still decides whether the earlier
  assignment was required.
- **Requiring semantic identification.**
  A snapshot placed after the command it is meant to precede.
  Nothing *marks* it, so no scan proposes it as a candidate --- but once the
  dependency is named, checking it is the same positional comparison as the
  first kind.
  That is the argument for **stating the dependency in the prose** --- "only
  if it runs before the passes that prune" --- since a stated prerequisite is
  one a later reader can find and check.

The check is cheap and mechanical: after inserting a step with an ordering
dependency, `grep -n` for both the inserted step and the thing it must precede
or follow, and compare the numbers.
Reading the passage and finding it sensible tests the wrong property.

- **Do:** verify an inserted step's position by line number against its
  dependency, not by re-reading the passage.
- **Do:** state the ordering requirement in the prose when nothing marks it,
  so the next reader can find the constraint --- the statement survives an
  insertion, though correct execution order still has to be checked.
- **Do:** hoist a definition to the top of its step when a second consumer
  appears, rather than placing the consumer after it --- that shrinks the
  window in which a later insertion can land wrongly, without removing the
  requirement that consumers stay below it.
- **Don't:** conclude a fix generalizes because it resolved one dependency;
  a commit that introduces two can have one fixed and one left.
- **Don't:** expect the directional-word or self-reference sweeps to catch
  this --- an insertion in the wrong place is not stale and points nowhere.

See [`reorganize-prose.cases.md`](reorganize-prose.cases.md),
"Three ordering regressions in one skill".

## Do and don't

- **Do:** move a section, paragraph, or sentence --- within a file or across
  files in a multi-document repo --- when doing so removes a forward
  reference, a duplicate, or a split between related content, as part of the
  prose edit already in front of you.
- **Do:** run the self-reference and back-reference sweeps, the line-level checks, the asset migration check, and a bidirectional content-preservation diff on anything you relocate, and on any scripted whole-file rewrite (asserting file growth is a cheap pre-filter for an intended insertion, but the bidirectional word diff is the actual gate).
- **Do:** run the directional sweep over both the companion and the fragment
  when a cap breach forces a `.cases.md` split, before opening the PR ---
  the failing check is the pause point, not a topic to remember.
- **Do:** treat a single stranded reference a reviewer names as one member of
  a class, and derive the rest, per
  [`address-every-comment.md`](../workflow/address-every-comment.md).
- **Don't:** treat a section as anchored to its current file or position
  merely because that is where it was originally drafted.
- **Don't:** relocate content and stop at "the words are all still there somewhere" --- a move that breaks a self-reference, a count-based back-reference, or a cross-file crossref, or that widens a rule's scope or takes it out of loading, is a defect the move introduced, not a pre-existing one.
- **Don't:** rely on reading the diff to surface a stranded reference --- the
  moved line is in the diff and the content it refers to is not.
- **Don't:** read a green `check-links.py` as covering this; the broken
  pointer is prose, so no link check can reach it.

A renamed, moved, or removed heading breaks a link rather than a prose pointer, so it has its own pair:

- **Do:** when you rename, move or remove a heading, search the repository
  for links to its old anchor (`#old-slug`) and update each one, because a
  link to a missing heading still opens the page and only lands at the top.
  [`check-links.py`](../../scripts/check-links.py) fails most such links
  with "(no such heading)" (ai-config#3630), and the
  [adversarial reviewer](../../.claude/agents/adversarial-reviewer.md#renamed-headings)
  looks for them too.
- **Don't:** rely on the check alone; it misses a rename that changes only
  punctuation or spacing, or a trailing -N on a fragment, so search anyway.

## This same staleness arrives through a merge, not only through a deliberate move

Everything above assumes a person decided to relocate prose.
The identical defect also arrives with nobody deciding to move anything: two
branches each append a new section at the same location in a file, git
reports a conflict, and the resolution keeps both sections --- which is
correct, since an append collision should keep both sides
(see [`batch-merge-and-resolve.md`](../workflow/batch-merge-and-resolve.md)'s
`merge=union` section).
What is not free is the **order** the two end up in.

A section's opening sentence can be a self-reference to whatever sits
immediately above it --- "the section above governs X" --- and that sentence
was true against its own branch's context, where nothing else stood between
it and its actual target.
Interposing the other branch's unrelated section between them, which is what
keeping both in the "wrong" order does, leaves that opening sentence pointing
at content it was never written about.
Nothing about resolving the conflict looks like a move: no file changed
address, no section was cut and pasted, so it is easy to conclude the
self-reference sweep does not apply here.
It applies exactly as it does to a deliberate relocation, because the
sentence's target moved out from under it either way --- the resolution
chose which section printed first, and printing order is what a relative
pointer resolves against.

The remedy is the same one this fragment already prefers over rewording: move
one of the two sections so each one's "the section above" (or "the two rules
above," or any other relative pointer) names its real target again --- a pure
reorder, not a rewrite of prose neither side of the merge authored.
Generalize past the one opening-sentence case: after resolving an append
collision, sweep every relative pointer in **both** appended blocks, and in
whatever content now follows them, using the self-reference and back-reference
sweeps above.

- **Do:** run the self-reference sweep on both sides of a kept append
  collision, and reorder rather than reword when a pointer's target moved.
- **Do:** treat a merge conflict resolution that keeps both sides as a move,
  for the purposes of every check this fragment already requires of one.
- **Don't:** assume a cleanly-resolved append collision needs no
  self-reference sweep because nothing was deliberately relocated --- the
  sweep's trigger is a pointer's target changing position, not an author's
  intent to move it.
- **Don't:** reword a self-reference broken by a merge instead of reordering
  --- rewording edits prose neither branch actually wrote.

### This is the routine conflict shape here, not an occasional one, and the judgment call is the order

In a repo where many sessions independently append UMS sections to the same
handful of shared fragments, an append collision is the **default** conflict
shape a sync merge produces, not an unusual one.
"Keep both sides" is therefore almost always the right resolution, and it is
almost never the part that needs a decision --- git's own three-way merge
already does that part correctly.

What actually needs judgment every time is the **order** the two kept
sections end up in, and that decision has a mechanical answer: read each
appended block's opening sentence, and put first whichever block's opening
line makes **no** back-reference to what sits above it.
A block that opens by naming its subject outright can go in either position
safely; a block that opens with "the section above" or an equivalent pointer
can only go second, immediately under whatever it actually refers to.
When both blocks' opening lines make a back-reference, neither position is
safe as a bare append, and the resolution needs the reorder-and-name-the-real-
target remedy above rather than a choice of which one goes first.

Treat this as a checklist item on every resolved append collision in a
UMS-heavy repo, not as a one-off fix for a reference a reviewer happened to
catch: read both appended blocks' opening sentences before accepting the
merge, and reorder if either one's opening line resolves against the wrong
neighbour.

- **Do:** read both appended blocks' opening sentences on every resolved
  append collision, as a standing step rather than a reaction to a reviewer's
  finding.
- **Do:** order the two blocks by which one's opening sentence makes no
  back-reference, when only one of them does.
- **Don't:** treat "keep both sides" as the whole resolution --- it settles
  content, and the order is a separate decision this fragment's sweep still
  has to make.
- **Don't:** wait for a broken pointer to surface before checking; on this
  repo's merge frequency, the check is due on essentially every sync.

A second occurrence did not break anything, and is worth recording precisely
because of that: `memories/claude-code-hooks.md`
([`Morrison-Lab/ai-config#3269`](https://github.com/Morrison-Lab/ai-config/pull/3269),
merged 2026-09-05) hit the identical append collision --- `main`'s "A
non-blocking hook must write `additionalContext` on stdout, not stderr"
against the branch's "An invoked skill's body arrives as user-role transcript
text and can arm an issue-scanning hook on an unrelated repo" --- and the kept
order happened to be safe, because neither section's opening sentence makes a
back-reference to its neighbour.
The check still has to run every time regardless of outcome, since nothing
about the collision itself signals in advance whether the kept order is safe;
that is exactly why this reads as a routine sweep item rather than a
reviewer-triggered fix.

(Measured 2026-09-05 while syncing
[`Morrison-Lab/ai-config#3173`](https://github.com/Morrison-Lab/ai-config/pull/3173)
with `main`.
The collision was in `shared/coding/avoid-hardcoding-external-data.md`, which
that PR does touch: the branch appended "A suite's pass count is a liability
twice over when written as an expectation" at the same point `main` had
appended "A figure with no source of truth cannot be pinned into
reproducibility".
Keeping both put `main`'s section first, which stranded the branch section's
opening line --- "The sections above govern a claim about a block the same
file carries --- a count of its items, or a generalization over them" ---
since the section now directly above it was about neither.
An adversarial review caught it, and the fix was to swap the two rather than
reword either.

The event is not visible in that PR's title or its squashed subject, because
it happened inside the sync merge rather than in the work the PR set out to
do.
That is the general case for this failure and the reason to name the file and
both headings here: a merge-arrival defect leaves no artifact a bare PR
number would lead a reader to.)

### Two things the order sweep leaves open

The sweep above settles the **order** of two kept blocks.
Two things it does not, each of which a correctly-ordered resolution can
still get wrong.

Proving both blocks actually survived is a third, and it is not this
fragment's to state: the bullets above pull the "prove nothing was lost" check
into a resolved collision by treating the resolution as a move, and
[`batch-merge-and-resolve.md`](../workflow/batch-merge-and-resolve.md) already
gives the merge-shaped form of it, taking its inputs from `HEAD^1` and
`HEAD^2` and pairing a count delta with a set difference so a dropped block is
named rather than merely implied.
Read it there rather than settling for the weaker "no deletions" reading,
which a resolution that drops one line and adds another survives.

**The no-reword rule is about prose neither branch wrote.**
One of this fragment's bullets rules out rewording a self-reference broken by
a merge, on the ground that "rewording edits prose neither branch actually
wrote".
That reasoning scopes it, and the scope needs stating because the bullet reads
absolutely.
Quoting it beats pointing at it here.
Another Do/Don't list now sits in between, which is the same broken-pointer
failure this subsection is about.
When the broken pointer sits in **your own** appended block, you wrote it.
Rewriting it to name its subject outright is then editing your own prose, and
it is the remedy the both-blocks-back-reference case above already reaches
for.
Reordering still beats it wherever reordering can give both blocks an
accurate pointer, since one reorder repairs the pair at once.

**A pointer sweep is not a read.**
The two blocks were written by sessions that could not see each other.
So they can restate one rule twice, contradict each other, or leave the file
arguing both ways.
None of that is a relative pointer, and none of it is what the sweep above
inspects.
Once the order is settled, read your own appended block against its new
neighbour and apply
[`challenge-redundant-content.md`](../workflow/challenge-redundant-content.md)
to the pair.
Consolidating at the conflict is nearly free;
after the merge lands it is a separate PR nobody has a reason to open.

- **Do:** reword your own block's opening sentence where reordering cannot
  leave both blocks with an accurate pointer.
- **Do:** read the two appended blocks against each other for duplication and
  contradiction, once their order is settled.
- **Don't:** read the no-reword rule as covering a sentence you wrote
  yourself.
- **Don't:** treat a clean pointer sweep as having read the merged result ---
  it inspects one grammatical relation and nothing else.

## Relationship to other rules

- [`forward-references.md`](forward-references.md) is the specific case this
  fragment generalizes: its "reorder" remedy, its two staleness sections, and
  its roadmap exception all still apply --- read it for the mechanics.
- [`challenge-redundant-content.md`](../workflow/challenge-redundant-content.md)
  supplies the litmus test for whether two passages are duplicates worth
  consolidating in the first place, before this fragment's "where do they go
  once consolidated" question is even live.
- [`definition-crossrefs.md`](definition-crossrefs.md) is the formal-div
  version of "content split from its first use": a definition div that
  follows its own first mention is fixed by moving the div, exactly as this
  fragment licenses.
- [`migrate-referenced-assets.md`](../workflow/migrate-referenced-assets.md)
  is the asset-specific half of "what a move has to preserve," cited above.

(User directive, 2026-08-09: "when writing and editing prose, you can
rearrange sections (and subsections, paragraphs, sentences, etc) of the
larger document to improve the flow... in multi-document repos (for example
websites), you can also rearrange content across documents when helpful.")

## A quoted section title is not checked by `check-links.py`

`check-links.py` proves a link's file and fragment exist and never reads a section title quoted beside the link.
After renaming or moving a heading, run `python3 scripts/check-section-refs.py` and fix each quote it reports ([ai-config#1766](https://github.com/Morrison-Lab/ai-config/issues/1766)).
It reports a quote only when the quote once matched a heading of its target, so a paraphrase passes.
It needs history, so unshallow a shallow clone first.

Moving a section can also turn "above" into "below" in the text that names it.
`python3 scripts/check-section-refs.py --directions` runs in CI and reports a quoted title that is on the other side of the pointer, or that names the section the pointer is in ([ai-config#5736](https://github.com/Morrison-Lab/ai-config/issues/5736)).

- **Do:** point at a section with a link to its heading, which a move does not make false.
- **Don't:** write only "see above" or "the note below", which no check can follow.

- **Do:** run it after a heading rename and update each citing quote.
- **Don't:** read a clean `check-links.py` run as proof that a quoted title still exists.

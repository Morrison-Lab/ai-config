# Link each technical term and result to its definition

In prose with formal cross-reference divs, link each technical term and named result to the div that defines it, and put that div first in reading order.
psw holds the rules:

- [Define and link every technical term at its first use in each div](https://morrison-lab.github.io/psw/chapters/referring-to-terms.html#define-and-link-every-technical-term-at-its-first-use-in-each-div);
- [Link the longest defined phrase](https://morrison-lab.github.io/psw/chapters/referring-to-terms.html#link-the-longest-defined-phrase);
- [Link a flagged term; never delete it](https://morrison-lab.github.io/psw/chapters/referring-to-terms.html#link-a-flagged-term-never-delete-it);
- [Link an earlier site's definition instead of defining a concept again](https://morrison-lab.github.io/psw/chapters/naming-terms.html#link-an-earlier-sites-definition);
- [Put a definition restated in local notation in a recall div](https://morrison-lab.github.io/psw/chapters/naming-terms.html#restate-a-definition-in-a-recall-div);
- [Avoid forward references](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#avoid-forward-references).

Read those sections before adding or reviewing a definition, a result, or a link to one.
This file holds only what an agent needs in addition: Quarto details, the checks and what they miss, and what to report.

The formal divs are Quarto's theorem-like divs (`::: {#def-...}`, `{#thm-...}`, `{#lem-...}`, `{#cor-...}`, `{#prp-...}`, `{#cnj-...}`, `{#exm-...}`, `{#exr-...}`) or an equivalent glossary or definition-list convention.
Check each of these for every mention:

- **Linked at its first use in each div or passage.**
  psw states this rule for technical terms, and it holds for named results too.
  The link is a Quarto crossref (`@def-token-budget`, `@thm-cauchy-schwarz`) or a Markdown link to the div's anchor.
  A bare mention forces the reader to search instead of click.
  A div's title takes no link, so the first use in the body carries it
  ([`hyperlink-liberally`](hyperlink-liberally.md#no-links-in-div-titles)).
  One exception: you may leave out the pointer when the passage motivates the definition that follows, per
  [`forward-references.md`](forward-references.md#keep-the-crossref).
- **Every result div links a definition.**
  A `#thm-`, `#lem-`, `#cor-`, or `#prp-` div links each defined term that it uses
  to that term's definition, with `@def-id` or a link to the `#def-id` anchor.
  A result with no defined term to link, such as an identity between numbers,
  carries `<!-- check-result-definition-links: allow: reason -->`.
  gha's `check-result-definition-links` warns on a result div a PR edits that links no definition
  (Ezra, 2026-11-09).
- **A definition restated in local notation goes in a recall div.**
  Write it as `::: {.recall title="Recall: <term>"}`, with a link to the original `#def-` div inside it.
  psw's custom-callout block holds the reference styling that each site copies.
  gha's `check-recall-links` fails a recall div that a PR adds or edits when it links no `#def-` id.
  The rule carries no sweep: convert an existing restatement only when an edit touches it.
  - **Do:** wrap "In this chapter's notation, a hyperplane is ..." in a recall div that links `def-hyperplane`.
  - **Don't:** leave the restatement as plain prose, or give it a new `#def-` id of its own.
- **No hand-written type word in front of the crossref.**
  Quarto emits the type name as part of a theorem-family crossref, so
  `@def-hessian` already renders as "Definition 5".
  Writing `Definition @def-hessian` therefore renders as
  "Definition Definition 5", and the doubling hits every member of the
  family: `Proposition @prp-x` renders as "Proposition Proposition 4",
  `Theorem @thm-x` as "Theorem Theorem 1".
  Write the bare `@def-hessian` and let Quarto supply the word.
  It renders capitalized, so a parenthesized or sentence-initial mention
  reads correctly with no prefix of your own --- `(@def-hessian)` renders
  as "(Definition 5)", and `of @prp-x` as "of Proposition 4".
- **No forward references.**
  Each definition or result div must appear before its first mention in reading order, in the same document.
  A crossref to a div that the reader has not reached yet is a forward reference.
  Move the div earlier, or, when it has to stay where it is, keep the crossref and signpost it,
  per [keep the crossref](forward-references.md#keep-the-crossref).

Scope note: "same document" means the single rendered file this checklist runs against.
In a multi-file Quarto book, a term defined in a later chapter and referenced from an earlier one is a forward reference from the reader's perspective too.
This checklist does not cover it, so when reviewing a diff to a multi-page site, flag by hand any added reference or plain mention of a term or label that a later page defines.
For content that moves between pages, follow [Check the reading path before moving content between pages](reorganize-prose.md#check-the-reading-path-before-moving-content-between-pages),
which counts plain mentions of a term before its definition as well as crossrefs.
gha's `check-forward-crossrefs` ([gha#2454](https://github.com/Morrison-Lab/gha/pull/2454)) warns, in a repository that calls it, on a citation of a label on a later page, on a citation inside an exercise, example, solution, definition or result div of a label later on its own page, and on a plain mention of a term of two or more words defined later.
It cannot see a same-page citation in prose outside those divs, and by default it matches only terms of two or more words, once per page, so its findings are leads for a hand count rather than the count.
Where such a reference has to stay, [keep the crossref](forward-references.md#keep-the-crossref) and signpost it.
Before adding a `check-forward-crossrefs: allow` comment for one, search the earlier sites (such as pds, for sds) for a definition of the term, and link that instead.
On 2026-12-30 a `run-caller-checks.py` run did not show warnings from this check that the sds annotation gate then failed on,
so run `check-forward-crossrefs` on its own too (cause not determined).

## A label on another lab site

Link a label on another lab notes site by its short form, not by its full URL
(Ezra, 2026-12-17: "we have short forms for cross-repo hyperlinks now"):

- `[standardized](@sds:def-standardization)` links your own words;
- `@mcs:def-function` alone prints the label's number, page and site.

qwt's [Cross-site references](https://morrison-lab.github.io/qwt/chapters/theorem-examples.html#cross-site-references) shows both forms rendered.
A Quarto filter, `cross-site-xrefs.lua`, looks the label up in the other site's published `anchor-index.json`,
so the link still works after the label moves to another page there.

Keep the full URL in three cases:

- your own repository does not have the filter;
- the other site publishes no `anchor-index.json` (`https://morrison-lab.github.io/<site>/anchor-index.json` answers 404);
- that file does not list the label.

Replace a full URL only on a line you are editing anyway.
`hooks/warn-full-url-lab-link.py` warns when an edit adds a full URL to a label in a repository that has the filter.

- **Do:** write `[standardized](@sds:def-standardization)`.
- **Don't:** write `[standardized](https://morrison-lab.github.io/sds/exploratory-descriptive.html#def-standardization)`,
  which breaks when the definition moves.

## What to check

- For each technical term or named result mentioned in the prose, find its
  defining div (if one exists) and confirm the first mention in each div
  (or in each prose passage outside divs) is a working crossref/link to it,
  not bare text.
  A bare mention in a passage that motivates the definition that follows
  is not a missing crossref
  ([keep the crossref](forward-references.md#keep-the-crossref)).
- For each definition/theorem/etc. div, confirm it precedes --- in document
  reading order --- every place that references it, whether a prose mention
  or a crossref used elsewhere in the same document.
- A term or result mentioned but never defined anywhere in the document is
  a separate gap from ordering: flag it as missing a definition entirely,
  not just as a forward reference. If the term actually *was* stated with
  definitional precision somewhere in the prose --- just not inside a
  formal div --- that's [`informal-definitions.md`](informal-definitions.md)'s
  case specifically, not this one.
- Grep the source for a type word immediately preceding a theorem-family
  crossref, which is the whole of the doubling check and needs no
  judgment:

  ```bash
  grep -nEi '(definition|theorem|lemma|corollary|proposition|conjecture|example|exercise) +@(def|thm|lem|cor|prp|cnj|exm|exr)-' <file>.qmd
  ```

  Derive the site list rather than fixing the flagged line, since the habit
  produces the same collision at every mention.

## What to report

For each violation, name the term or result, the mention's location, and
one of:

- **Missing crossref** --- the mention is bare text; add a link to the
  defining div.
- **Wrong target** --- the mention links a definition of the same words in another sense,
  such as "coverage probability", defined for a fixed parameter, linked from a sentence about prediction intervals,
  or "F statistic", defined for one-way ANOVA, linked from a sentence about two crossed factors.
  Open the definition behind every link you add, one you chose yourself included.
- **Forward reference** --- the div is at `<location>`, after the mention
  at `<location>`; move the div earlier, or restructure so the definition
  precedes its use.
  When a general definition and its special cases appear to form a cycle because the general definition lists the special cases, define the general concept directly from prerequisite terms defined before it and state the special cases after it, rather than moving the general definition after its special cases.
  When the div has to stay where it is, keep the crossref and signpost it
  ("defined later in this section (@def-x)"), per
  [keep the crossref](forward-references.md#keep-the-crossref);
  never delete the link or add `<!-- check-term-links: allow -->` to hide the forward reference from a dependency-graph check.
- **Loop of definitions** --- two or more definitions, on one site or on several, lead back to each other.
  Fix the definitions by the steps in [`definition-loops`](definition-loops.md).
  Never point the link at an external page to break the loop.
- **Allow pragma on an edited line** --- when an edit changes a line that carries a `check-term-links: allow` pragma,
  reread the reason the pragma gives against the new wording.
  If a term it excuses is now used in its defined sense, link the term and drop it from the pragma.
  The checker cannot tell: a pragma that still suppresses a finding passes even when its reason has become false
  ([lds#3966](https://github.com/Morrison-Lab/lds/pull/3966), Ezra, 2026-12-12: "isnt train a technical term here?").
- **Allow marker added to a flagged term** --- link the term to an existing anchor, on this site or a sibling course site, instead of adding `<!-- check-term-links: allow -->` (Ezra, 2026-11-05, after HW3 terms went unlinked, [mlg#285](https://github.com/Morrison-Lab/mlg/issues/285): link a flagged term to an existing course anchor).
  Keep the marker only where no target exists anywhere, and name each such term in the PR description so a reviewer can look for a target.
  No hook can tell whether a target exists, so this is a writer and reviewer rule;
  a diff that adds the marker with no term named in the PR body is a review finding ([ai-config#5015](https://github.com/Morrison-Lab/ai-config/issues/5015)).
- **Flagged term** --- `check-term-links` flags a term as unlinked or undefined.
  Follow psw's rule on flagged terms (Ezra, 2026-11-20:
  "never remove technical terms that get flagged as unlinked;
  always link to them to a definition instead, writing one if necessary").
  Never swap the term for another word either.
  Deleting "finite" from an exercise in lds#3017 passed the check and lost the precision that the word carried.
  The same holds when no check flagged anything:
  never replace a technical term with a plain word to avoid defining it
  ([`plain-prose`](plain-prose.md), "Never swap a technical term for a plain word").
  `hooks/no-delete-flagged-term.py` denies an edit that rewords a flagged line and drops the term.
  - **Do:** keep the term and write `[finite](#def-finite-set)`, with no page name, even when the definition is on another page.
    A site-wide filter finds the page (`cross-page-refs` from qwx, or lds's `filters/site-xrefs.lua`), so the link survives a page split.
    Name the page only on a site without such a filter, or for an id the filter does not index:
    an equation, a figure made by a code chunk, an automatic heading id, or an id on several pages
    ([ai-config#7498](https://github.com/Morrison-Lab/ai-config/issues/7498)).
  - **Don't:** copy `page.qmd#id` from an older link beside yours.
  - **Don't:** reword "a finite set" to "a set" because the check flagged "finite".
  - **Do:** before reusing the target the check suggests, open that definition and confirm it defines the term you are linking.
    `check-term-links` learns its targets from links that already exist, so one wrong target spreads to every later link it suggests.
    In lds, "inputs" had been linked to sds's definition of a data set, and the check went on to suggest that target until 131 links in 121 files pointed there ([lds#3026](https://github.com/Morrison-Lab/lds/issues/3026), found in review of lds#2989).
  - **Don't:** copy a link target from a neighbouring file, or from the check's suggestion, without reading the definition it points at.
- **Undefined term** --- the term is mentioned but no div defines it
  anywhere in the document; add the missing definition.
  Before saying that a term has no definition, in a reply, a review or an issue,
  search every site in the [course sequence](course-sequence.md#the-sequence)
  for a `#def-` id, a `#def-` div title and the bolded term,
  and name the sites you searched.
  Say which ones you could not search.
  An answer on 2026-11-12 rested on a search of lds alone,
  and Ezra had to ask "are you sure there's no definition even in sds?"
  ([ai-config#5586](https://github.com/Morrison-Lab/ai-config/issues/5586)).
  `hooks/no-undefined-claim-without-def-search.py` denies a reply or a forge comment that makes the claim about a site
  before a search for a `def-` id in the same turn.
  When an earlier site has a definition, link it;
  otherwise write one in the earliest document that needs the term.
  Land the missing definition in the same PR as the link,
  or in a PR stacked under it (see [`stack-prs`](../../skills/stack-prs/SKILL.md)),
  so no merged page links to a definition that does not exist yet.
  [`informal-definitions.md`](informal-definitions.md) covers a concept defined only in plain prose.
  - **Do:** write "No definition of *design vector* in mcs, mds, lads, vcods, pds, itds, acc, sds, lds, win or cie:
    I searched each for a `#def-` id, a `#def-` div title and the bolded term.
    I could not search rme, because its clone failed."
  - **Don't:** write "it isn't defined" after searching the site you are working in.
- **Missing definition link** --- a `#thm-`, `#lem-`, `#cor-`, or `#prp-` div
  links no definition; link each defined term it uses to its definition,
  or add the `check-result-definition-links: allow: reason` comment when it has none.
- **Partial link** --- `check-term-links` finds the link text covering only part
  of its target definition's title, followed immediately by another word of
  that title, and suggests widening the link over that word.
  The defined term is the word or phrase the definition bolds, which can be
  shorter than the title.
  When the word the check would add is a function word ("of", "a", "the"),
  reword the sentence so the word immediately after the link is not in the
  title, and never widen the link over the function word.
  In [mds#844](https://github.com/Morrison-Lab/mds/pull/844) and
  [mds#858](https://github.com/Morrison-Lab/mds/pull/858),
  the definition titled "Limit of a sequence" bolds **limit**, and the check
  suggested linking "limit of", which an agent did.
  Rewording to "the sequence's limit", with only "limit" linked, fixes it.
  The check's own handling is tracked in
  [gha#2146](https://github.com/Morrison-Lab/gha/issues/2146).
- **Link text names an alias** --- when the link text names a term that a
  definition carries as an alias id (qwx's `aliases="old-id"` div attribute),
  link the alias id, not the canonical one: `[natural numbers](#def-natural-numbers)`,
  where `def-natural-numbers` is an alias of `def-nonnegative-integers`.
  Never repoint such a link to the canonical id just because the alias's
  original div was merged away.
  Ezra, 2026-12-21: "should the lines where the prose says natural numbers
  link to def-natural-numbers?", after which the two PRs that had repointed
  those links ([csci201#254](https://github.com/Morrison-Lab/csci201/pull/254)
  and a private grading-repository PR) were closed unmerged.
  A check for it is proposed in
  [gha#2581](https://github.com/Morrison-Lab/gha/issues/2581).
- **Doubled type word** --- the mention writes the type name in front of a
  crossref that already supplies it; drop the hand-written word.

## Relationship to other checks

- **[`informal-definitions.md`](informal-definitions.md)** --- runs before
  this check, conceptually: it catches a concept stated with definitional
  precision that never became a formal div at all (or rides along inside a
  *different* concept's div), which is exactly the "undefined term" case
  above when the "definition" is sitting in plain prose rather than
  missing outright.
- **[`forward-references.md`](forward-references.md)** --- the general case
  of this same problem: any plain-text forward-pointing phrase ("below",
  "later", "in the following section") about any kind of content, not just
  a formal definition/theorem div. That check's grep-for-directional-word
  heuristic won't catch a bare `@def-x` crossref with no signpost word at
  all --- this check's direct div-position comparison is what catches that
  case. Run both on a diff that touches definitions.
- **[`check-rendered-refs`](../../skills/check-rendered-refs/SKILL.md)**
  (`crr`) is a post-render check: does `@def-x` resolve at all, without
  leaking `?@def-x` or `**key?**` into the built HTML. This check runs
  earlier, on the source prose itself: even a crossref that will resolve
  cleanly can still target the wrong spot (no link at all) or point
  backward at content that hasn't appeared yet.
- **[`challenge-ambiguous-terminology.md`](../workflow/challenge-ambiguous-terminology.md)**
  catches terms whose *meaning* is unresolved; this check assumes the
  meaning is fine and instead verifies the *link and its ordering* --- a
  resolved term can still be unlinked or defined too late.

## The corpus form: a fragment linked once, then named bare

The checks above run against a rendered document's crossref divs.
This repo's own prose has a plainer version of the same miss, and it has an
instrument:

```bash
python3 scripts/check-bare-fragment-mentions.py
```

It reports a fragment a file links correctly on first mention and then names
as plain prose further down the same file --- the author knew the link form
and stopped using it.
`scripts/check-links.py` cannot see this, because it validates the links that
exist and the defect here is a link nobody wrote.

Advisory, and always exits 0.
It also runs as a non-gating step in `.github/workflows/validate.yml`, so the
numbers land in the log on every run.
Whether a bare occurrence is a missing link or ordinary English is a judgment
the corpus cannot settle, so names that double as phrases, unhyphenated
basenames, and basenames that also name a script under `scripts/` are dropped
into a reported `exempt` bucket rather than guessed at.

- **Do:** run the checker over a prose diff that names a fragment more than
  once.
- **Do:** fix a real finding by linking the *first* bare mention, not every
  one --- five links in a paragraph is the redundancy
  [`challenge-redundant-content.md`](../workflow/challenge-redundant-content.md)
  rejects.
- **Don't:** link a fragment on its first mention and then repeat the basename
  as plain prose further down the same file.
- **Don't:** read a clean `scripts/check-links.py` run as covering this; that
  script answers whether the links present resolve, and this defect is an
  absent link.

## The doubling survives every check that already runs

The crossref linking and ordering checks in the earlier sections are decidable from the source: a mention is linked or it is not, and a div precedes a mention or it does not.
The doubled type word is decidable from the source too --- the grep above
settles it outright --- but only for a reader who already knows to look.
`Definition @def-hessian` is a well-formed crossref that resolves, numbers
correctly, and leaks no `?@` marker, so every check that asks whether a
reference *worked* reports clean, and the defect shows up only on the page.

That is why it survives a review round rather than being caught in one.
An automated reviewer reads the diff, and the diff shows a sentence that
looks like ordinary prose introducing a reference.

- **Do:** write the bare `@def-x` and let Quarto emit the type name.
- **Do:** read the rendered page, or run the grep above over the source,
  before calling a crossref pass clean.
- **Don't:** write `Definition @def-x`, `Proposition @prp-x`, or
  `Theorem @thm-x` --- Quarto supplies the word, so yours doubles it.
- **Don't:** read a clean `check-rendered-refs` scan as covering this; that
  scan answers whether the reference resolved, and a doubled type word is a
  reference that resolved perfectly.

(`UCD-SERG/serocalculator`
[#654](https://github.com/UCD-SERG/serocalculator/pull/654), 2026-08-08/09: a
methodology vignette formalizing statistical definitions into theorem-style
divs wrote the type word in front of 25 crossrefs, so the rendered page read
"Definition Definition 5", "Proposition Proposition 4", and "Theorem Theorem
1".
Two automated review rounds came back clean over them, because the source is
well formed and every reference resolved.
Fixed by dropping the hand-written word at all 25 sites.)

---
name: detect-informal-definitions
description: "Detect informal definitions."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Grep
  - Edit
  - Write
---

# detect-informal-definitions — find concepts defined only in prose

A concept can be defined with all the precision of a formal definition —
a bolded name, an equation, an `\eqdef` — and still never become one,
because the sentence stating it was never wrapped in the project's formal
definition construct. That concept has no stable id: nothing downstream
can cite it, and `definition-crossrefs.md`'s hyperlink-on-first-mention
check has nothing to link to, since as far as that check is concerned no
definition exists.

The full detection heuristic, confirmation checklist, and fix menu live in
[`shared/writing/informal-definitions.md`](../../shared/writing/informal-definitions.md) ---
read it before running this skill; the steps below are the short version.

## When this fires

- "detect informal definitions", "find informal definitions", "check for
  missing definitions", "is this concept formally defined", "this reads
  like a definition but has no div", "detect-informal-definitions", "did"
- **As part of any PR/MR review, or self-review before a push, that
  introduces new technical content** — run alongside
  `definition-crossrefs.md`'s formal-crossref-div ordering check,
  `fix-forward-references`, `fact-check-prose`, and `find-ai-tells`.

## Procedure

1. **Identify the target.** A file, a PR/MR diff, or pasted prose that
   introduces new technical content.
2. **Grep for candidates** using the three patterns in [`informal-definitions.md`](../../shared/writing/informal-definitions.md#the-detection-heuristic) --- a bolded term followed by defining language (`\eqdef`, "is the", "="), a naming sentence ending "is:"/"are:" immediately before a display equation, and a clause that gives a symbol its meaning ("let $X$ be", "write $X$ for", "denotes").
   Run all three;
   each catches phrasing the others miss,
   and formatting does not decide candidacy: a term with its bold removed is still a candidate.
   ```bash
   # Pattern 1: bolded term followed by defining language
   rg -n '\*\*[A-Za-z][a-zA-Z .-]{2,60}\*\*[^.]*(\\eqdef|is (defined|the)\b|=)' <file>
   # Pattern 2: naming sentence ending with is: or are: before display math
   rg -n '\bis:\s*$|\bare:\s*$' <file>
   # Pattern 3: a clause that introduces notation
   rg -n '\b([Ll]et|[Ww]rite|[Ww]riting) \$|\bdenotes?\b|\b[Cc]all (this|these|it)\b' <file>
   ```
3. **For each hit, find its enclosing div** (search backward for the
   nearest `:::{#...}` opener, forward for its matching closer). It's a
   candidate if it sits in no formal-definition div at all, or if it sits
   inside a *different* concept's div (riding along inside someone else's
   definition).
4. **Confirm each candidate** against the checklist in the fragment: is it
   introducing something new (not just reusing an already-defined term)?
   Is it a practical/tool-usage aside rather than a theoretical concept?
   Is it part of a deliberately informal list?
   Is it actually cited downstream?
   Drop anything that fails the "new, theoretical, not-a-list, worth-citing" bar.
   A candidate that restates, in this page's notation, a term that another page or site already defines is not new:
   put it in a recall div that links the original `#def-` div, not in a new definition div
   ([`definition-crossrefs`](../../shared/writing/definition-crossrefs.md), gha's `check-recall-links`).
   Then check each definition div's display, and its Source callout,
   per [the display must define the term](../../shared/writing/informal-definitions.md#the-display-must-define-the-term-and-only-the-term):
   one defined quantity per definition div
   (a second defining operator or a defining "where" clause is a second one),
   a display of the defined object rather than of a use of it,
   and no example, usage rule or rationale inside the div.
   Two of these are mechanical, so run the instrument rather than reading for them: `python3 scripts/check-definition-divs.py operators <file>` lists definition divs with more than one defining operator, and `python3 scripts/check-definition-divs.py repeated-displays _site/<page>.html` lists display math repeated on the rendered page.
   Each prints what it examined, and each hit is a candidate to read, not a finding.
   Check, too, that each noun's definition says what the term is, not what it does:
   `python3 scripts/check-definition-divs.py predicate <file>` lists definitions whose first sentence puts an action verb ("assigns", "maps") before any "is"
   ([`informal-definitions`](../../shared/writing/informal-definitions.md#a-definition-says-what-the-term-is-not-what-it-does)).
   Check, too, that no example, exercise, solution, or remark names a new term or states a general rule (a rule in an exercise and its solution is fine when the next definition or result states it), and that no theorem, lemma, corollary, or proposition names a new term
   ([`informal-definitions`](../../shared/writing/informal-definitions.md#examples-exercises-and-remarks-introduce-no-term-and-no-general-rule)).
   Check, too, that the definition cites the Wiktionary entry, or else the Wikipedia article, of the whole bolded name as a `[@key]` citation, not a link on the bold, and cites none when the whole name has neither: [`informal-definitions`](../../shared/writing/informal-definitions.md#cite-a-dictionary-entry-only-when-the-whole-defined-name-has-one).
5. **Fix each confirmed finding**, per the fragment's fix menu:
   - Wrap it in its own formal-definition div, with its own id and
     heading.
   - Give it its own worked example, immediately after — before any new
     theoretical claim builds on it.
   - Update anything that already depended on it informally to cite the
     new id explicitly.
   - If it was riding along inside a different concept's div, split it
     out into its own div rather than leaving both sharing one id.
   - Never remove the bold or italics instead: the definition stays hidden in the other div ([`no-cheap-fixes`](../../shared/principles/no-cheap-fixes.md)).
   - Move commentary, examples and usage rules out of the div
     into a remark, an example div or a callout (fix step 5).
   - Give a second quantity defined in a display its own div (fix step 6),
     and correct a display that shows something other than the defined object (fix step 7),
     keeping any quantity the old display defined in a div of its own.
   - Compare each definition that you add, or whose requirements you change, with Wikipedia and a reference text, and record the comparison in the PR description, where a definition that you only reword gets a `same meaning` line: [`informal-definitions`](../../shared/writing/informal-definitions.md#compare-each-definition-with-published-ones-and-record-the-comparison).
   - For each definition div whose term is a misnomer, check that the div or a remark right after it explains the name: [`informal-definitions`](../../shared/writing/informal-definitions.md#a-misnomer-is-explained-where-it-is-defined).
   - For each concept with several equivalent definitions, check that the div uses the form the name means and that each other form is a result: [`informal-definitions`](../../shared/writing/informal-definitions.md#among-equivalent-definitions-the-definition-is-the-one-the-name-means).
6. **Re-scan** the touched section after editing — a newly-added
   definition can itself introduce a forward reference (see
   `fix-forward-references`) if its worked example isn't moved to sit
   right after it.
7. **Report.** For each finding: the term, its location, whether it had no
   div at all or was riding along inside another's, the fix applied (new
   div id, new example, updated citations), and the diff.

## Relationship to other skills

- **`shared/writing/definition-crossrefs.md`** (cited from `CLAUDE.md`'s
  "Hyperlink technical terms and results" section, not a standalone skill)
  --- assumes the defining div already exists and checks that mentions
  link to it in the right order, flagging a term as "undefined" only when
  no div states it *anywhere*. This skill runs conceptually first: it
  catches prose that reads like a definition but never became a div at
  all, which is exactly the case `definition-crossrefs.md`'s div-position
  comparison has nothing to compare.
- **`fix-forward-references`** --- a concept without its own div can't be
  crossref'd, which is exactly what forces an author into a forward-
  pointing phrase ("the definition below") instead of a working link.
  Fixing this skill's findings often removes a forward reference for free;
  run both on a diff that touches definitions.
- **`fact-check-prose`** / **`check-info-quality`** --- sibling prose-rigor
  checks; run this alongside them on a diff that introduces new technical
  content.
- **`ard` / `ardi`** --- when reviewing a PR/MR, or self-reviewing before a
  push, apply this check alongside the other prose-review rules `CLAUDE.md`
  lists.

## Anti-patterns

- ❌ Flagging every bolded term as a missing definition --- most bolded
  text is emphasis on a term already formally defined elsewhere; check for
  an existing div before flagging.
- ❌ Treating a practical tool-usage explanation (what a function argument
  or CLI flag does) as a theoretical concept needing a formal div.
- ❌ Flagging items in a deliberately informal list (a "practical
  considerations" or "gotchas" section) that the surrounding content
  already signals isn't the formal-definitions section.
- ❌ Wrapping a confirmed finding in a div without also giving it a worked
  example --- a definition with no example is still incomplete by this
  project's own content-writing conventions.
- ❌ Leaving a split-out concept's new example after, instead of
  immediately after, its new definition --- reintroduces the forward-
  reference problem this skill is meant to help avoid.

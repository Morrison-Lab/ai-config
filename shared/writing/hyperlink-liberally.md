# Hyperlink liberally

Link named concepts, tools, artifacts, and references so that a reader can check a claim or learn more in one click.

psw holds the rules:

- [Link liberally](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#link-liberally) for what to link.
- [Link a phrase that no notes site covers](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#link-out-of-scope-phrases) for the choice between an outside page and a new page.
- [Link the words, not a trailing citation](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#link-the-words) for where the link goes and how long its text is.
- [Link the term where the sentence uses it](https://morrison-lab.github.io/psw/chapters/referring-to-terms.html#link-the-term-where-the-sentence-uses-it-not-in-a-parenthetical-list) for definition links.
- [No links in div titles](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#no-links-in-div-titles) for why a div title holds no link.

Read those sections for the tests and examples.
This file holds only what an agent needs in addition.
psw's rules also apply to documentation, guides, READMEs, rules, skills, memories, PR descriptions, issue comments, commit explanations, and agent replies.

## What to hyperlink

psw's list covers terms, results, sources, software, people, courses, notes, and back-references.
An agent also links these, and aims each link as follows:

- **External tools, standards, and services**, to their official documentation or upstream repository (e.g. [Quarto](https://quarto.org), [CommonMark](https://commonmark.org)).
- **Internal rules, skills, fragments, and memories.**
  When citing a policy, operating rule, skill, memory file, or repository script, provide a clickable relative markdown link to the file (e.g. [`strict-merge-policy`](../workflow/strict-merge-policy.md), [`use-preferred-style`](../../skills/use-preferred-style/SKILL.md), [`check-context-closure.py`](../../scripts/check-context-closure.py)).
- **Forge artifacts.**
  Always format issues, pull requests, commits, discussions, workflow runs, and review comments as clickable hyperlinks to their forge URLs (e.g. [issue #4066](https://github.com/Morrison-Lab/ai-config/issues/4066), [PR #4152](https://github.com/Morrison-Lab/ai-config/pull/4152)), never as bare numbers, review ids, or SHAs.
  See [`link-forge-artifacts`](link-forge-artifacts.md).
- **Technical terms**, to their defining section, glossary anchor, or canonical specification.
  See [`definition-crossrefs`](definition-crossrefs.md).
- **The exact content a reply mentions, not its container.**
  When a reply names a figure, page, section, file, comment, or preview, link that item itself (Ezra, 2026-11-03: "always give me direct links to content you mention").
  A figure links to its anchor on the page or preview (`<preview root>/chapters/<page>.html#fig-<id>`), a file to its path or blob URL, and a comment to its own URL.
  Link notes content (lds, mds, pds, sds, mcs, psw, psc and the rest) on the rendered GitHub Pages site, the page that includes a subfile plus its div id (Ezra, 2026-11-16: "when you hyperlink to content in the notes, can you prefer hyperlinking to the rendered github pages site (when the relevant content is up to date there)?").
  **Do:** link `https://morrison-lab.github.io/lds/chapters/classification-lab.html#dat-smarket`, and link the source only when the change is not deployed yet (pinned to the PR's branch or SHA, or said on the same line) or for its source lines (a `#L` anchor).
  **Don't:** link deployed content as `github.com/Morrison-Lab/lds/blob/main/...qmd`; `hooks/no-notes-blob-link.py` denies it, and [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#notes-page-prose) looks for it.
  A link to the PR, the preview root, or the repository alone leaves the reader to hunt for the thing named.
  A review comment that cites a lab style rule links that rule's section, never the guide or its source file ([`cite-style-rules-in-review`](../workflow/cite-style-rules-in-review.md)).
  Check the anchor id in the source before linking it, and say when a link has not been opened.
- **Error messages, diagnostic codes, and flags.**
  When discussing a compiler warning, linter rule, or CLI flag, link directly to the manual page or rule documentation explaining its behavior and remediation.

## Best practices

- **Use informative anchor text.**
  Wrap the name of the subject or entity in the link (e.g. [`strict-merge-policy.md`](../workflow/strict-merge-policy.md) or [Quarto documentation](https://quarto.org)).
  Avoid vague link labels such as "here", "click here", "link", or pasting bare URLs.
- **Link once per div or passage.**
  psw's [Define and link every technical term](https://morrison-lab.github.io/psw/chapters/referring-to-terms.html#define-and-link-every-technical-term-at-its-first-use-in-each-div) section sets how often to repeat a link.
- **Use relative markdown links for repository files.**
  Keep links to files within the repository portable by using relative paths rather than absolute filesystem paths or forge URLs.
- **Preserve semantic line breaks and ASCII punctuation.**
  Write one sentence per line (SemBr) and use ASCII punctuation (`---` for em-dashes).

In short:

- **Do:** hyperlink tools, libraries, internal rules, forge artifacts, and technical terms to make finding more information effortless.
- **Do:** use informative anchor text naming the referenced entity.
- **Don't:** leave references to external packages, internal policies, or forge items as plain unlinked text.
- **Don't:** use bare URLs or uninformative labels like "here" as anchor text.

## A topic no notes repo covers still gets a link

psw's rule on [a phrase that no notes site covers](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#link-out-of-scope-phrases)
([psw#792](https://github.com/Morrison-Lab/psw/pull/792), Ezra, 2026-12-09) gives two targets, an external reference or a new page of our own.
A new notes repository goes through [`configure-repo`](../../skills/configure-repo/SKILL.md).

Observed on [mcs#274](https://github.com/Morrison-Lab/mcs/pull/274) (2026-12-09): an exercise in the contrapositive chapter named the "SHA-256 hash" of a download with no link, since no lab notes repo covers cryptography.
The fix links it to [SHA-2 on Wikipedia](https://en.wikipedia.org/wiki/SHA-2).

No deny check can decide this: gha's `check-term-links` knows only terms that some notes site defines, which is exactly the set this case lies outside.
So it is a writer and reviewer instruction.

- **Do:** link every hyperlinkable phrase, picking an external reference or a new notes page when no notes repo covers it.
- **Don't:** leave a phrase without a link because the lab's notes have nowhere to send it.

## A course gets a link to its catalog page

Ezra, [ai-config#4652](https://github.com/Morrison-Lab/ai-config/issues/4652): "when discussing courses, link directly to their course descriptions in the institution's catalog", and "also search for, and include direct links to, all publically available syllabi and materials for the course in question".

The catalog page says what the course covers and what it requires, which a course number alone does not.
Link the page of the one course, such as [this one in WWU's catalog](https://catalog.wwu.edu/preview_course_nopop.php?catoid=23&coid=166998), and not the catalog's front page.
A catalog's address often names the year it is for, so open the link and check that it is the current year.

- **Do:** link a course's own catalog page where you first name the course, then search for its public syllabi and materials and link each one you open.
- **Do:** say that you found no public syllabus when the search finds none.
- **Don't:** link a syllabus or a course page that only opens after a sign-in, and never one that holds graded work or its answers.

## No links in div titles

psw's [rule on div titles](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#no-links-in-div-titles) is an exception to linking every hyperlinkable phrase
(Ezra, 2026-12-23: "let's stop hyperlinking in div titles").
Leave the title's words plain, and link them where the body uses them.
The rule covers every div type, proofs and solutions included.

The links Ezra saw were on ifp's Anonymous Functions page, where the [racket-doc-links](https://github.com/Morrison-Lab/racket-doc-links) extension linked the code in "Definition 1 (`lambda`)" when the page rendered.
[racket-doc-links#9](https://github.com/Morrison-Lab/racket-doc-links/pull/9) stops that.
gha's `check-heading-titles` flags a link written by hand ([gha#2781](https://github.com/Morrison-Lab/gha/pull/2781)), but it reads the source, so it cannot see a link that a filter adds.

- **Do:** title a definition `` #### `lambda` ``, and link `lambda` in its body.
- **Do:** when you write or review a filter that turns text into links, make it leave div titles alone, and look at a rendered title to confirm it.
- **Don't:** link a title's word to satisfy the rule that every phrase gets a link.

## A request to link one thing is a request to sweep the page

When someone asks for one missing link on a page, the missing link is a sample of a gap, not the whole gap.
Read the whole page for every other named organization, person, tool, book, or concept that has no link, and add those in the same change.
Check each target URL before adding it.

Observed on [Morrison-Lab/morrison-lab.github.io#7](https://github.com/Morrison-Lab/morrison-lab.github.io/pull/7) (2026-10-13).
When asked to link "SeRG", the first pass searched only for other SeRG mentions.
It missed UC Davis, Kristen Aiemjoy, two cited books, Quarto, GitHub Actions, and R packages, all on the same short page, and the user had to ask twice more.

- **Do:** after adding the requested link, reread the whole page and link every other unlinked name it carries.
- **Do:** open each new target URL and confirm it names the entity before linking it.
- **Don't:** search only for other mentions of the term the user named and report the page done.

## Link the maximal phrase

psw's [Link the words](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#link-the-words) section holds the rule
(Ezra, 2026-11-10: "as always, link the maximal phrase").
The maximal phrase is the longest clause or sentence that the target actually explains.
Links cannot nest, so the one link on the claim replaces any term links inside it.

- **Do:** link `[it measures the average number of bits per symbol needed to encode a source with a code designed for another distribution](https://morrison-lab.github.io/itds/source-coding.html#thm-wrong-code)`, the whole claim the page explains.
- **Don't:** link one word of that clause, or leave the claim unlinked and add "The coding theorems behind these statements are in Source Coding" two paragraphs later.

Observed on a private `Morrison-Lab/lds` chapter, `_cross-entropy-origin.qmd`, 2026-11-10 ([Morrison-Lab/lds#2271](https://github.com/Morrison-Lab/lds/issues/2271)).
No mechanism can decide which clause a target explains, so this is a writer and reviewer instruction only:
a writer links the whole claim, and a reviewer checks each link text against the claim it supports.

## Link a term where the sentence names it, not in a trailing parenthetical

psw's [Link the term where the sentence uses it](https://morrison-lab.github.io/psw/chapters/referring-to-terms.html#link-the-term-where-the-sentence-uses-it-not-in-a-parenthetical-list) section holds the rule.
Two cases agents miss:

- A single crossref after the term it defines, such as "differentiable at $c$ (@def-differentiable)", is the same defect.
  On a split site the crossref renders as "(Definition 6 in Derivatives and Taylor Series)", which is longer than the word it explains.
  Link the term itself, as in `[differentiable at](#def-differentiable) $c$` (Ezra, 2026-11-02, [Morrison-Lab/mds](https://morrison-lab.github.io/mds/optimization-critical-points.html), `_def-critical-point.qmd`).
- A parenthetical `([why](url))` or `([proof](url))` after a claim is the same defect too.
  Make the whole claim the link text, as in `[A kernel has the same mode as its density](url)`, and drop the parenthetical (same date, `_exr-miller-deriv-opt-gamma-kernel.qmd`).

A crossref stays only where the sentence has no word to carry it, such as "see @thm-x" naming a result as a whole.

The test is observable: does a sentence in the passage use the term as a word?
If so, link it there, rewriting the sentence in prose when the term sat only in a formula.
If the term occurs only as a math label (for example an underbrace in a displayed equation), name it in words in the sentence and link those words, as psw says.

Observed on a private `Morrison-Lab/mlg` exercise and practice exam question (issue 203, fixed in pull request 204 in `exercises/generalization/_exr-kfold-cv-feature-count.qmd`, which the Midterm 1 practice exam includes as question 3(c), with duplicate pull request 205 closed unmerged, 2026-10-26;
no link is given because the repository is private, per psw's [Links to videos and other media](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#links-to-videos-and-other-media)).
Midterm 1 practice exam question 3(c) wrote the decomposition as a formula and listed the three terms in a parenthetical after it, and Ezra asked for the links in the sentence itself:

- **Before:** `Each model's expected squared error on a new point decomposes into $\text{bias}^2 + \text{variance} + \text{irreducible error}$ (definitions: [bias](https://morrison-lab.github.io/lds/chapters/big-ideas.html#def-bias), [variance](https://morrison-lab.github.io/lds/chapters/big-ideas.html#def-variance), [irreducible error](https://morrison-lab.github.io/lds/chapters/big-ideas.html#def-irreducible-error)).`
- **After:** `Each model's expected squared error on a new point is the sum of three terms: its squared [bias](https://morrison-lab.github.io/lds/chapters/big-ideas.html#def-bias), its [variance](https://morrison-lab.github.io/lds/chapters/big-ideas.html#def-variance), and the [irreducible error](https://morrison-lab.github.io/lds/chapters/big-ideas.html#def-irreducible-error).`

In general practice, place the link on the term where the sentence uses it and sweep the document for remaining parenthetical link lists:

- **Do:** link each term at its mention, and check matches of `grep -n -E '\((definitions?|see)[: ]' <files>` over the document you are editing for trailing link lists, and `grep -n -E '\(@(def|thm|lem|prp|cor)-' <files>` for a trailing crossref (keeping only one with no word to carry it, such as `see @thm-x`).
- **Don't:** append a parenthetical list of links after a sentence whose words could carry them.

## Link a lab site's page, not the file its text is in

A lab site keeps many sections in files that a page includes.
Such a file has no page of its own, so a link built from its path is dead.
On [ai-config#6381](https://github.com/Morrison-Lab/ai-config/pull/6381), a link to `chapters/defining-terms/derivation-format.html` led nowhere, because `chapters/defining-terms.qmd` includes that file.

- **Do:** find the page that includes the file, and link that page with the section's anchor.
- **Do:** run `python3 scripts/check-site-links.py --base origin/main` from ai-config before you push, with `--root <repository>` for another repository.
- **Don't:** turn a `.qmd` path into a `.html` address without checking that the site has the page.

`validate.yml` runs the same check on the lines a pull request adds to ai-config ([ai-config#6391](https://github.com/Morrison-Lab/ai-config/issues/6391)).

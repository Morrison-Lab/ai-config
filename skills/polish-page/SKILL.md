---
name: polish-page
description: "Clean up a notes page and consolidate overlap."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
  - Grep
  - Glob
---

# polish-page --- clean up and flesh out one notes page, and consolidate overlap

Bring one page of a Morrison-Lab notes site (`lds`, `mds`, `pds`, `sds`, `rme`, `mcs` and the rest) up to the lab's current rules,
fill the gaps in its content,
and decide where it duplicates another page or repository.
This skill points at the rules; it does not restate them.
When a rule changes, the linked source changes and this skill does not.

## When this fires

- "clean up and flesh out this page", "polish this page", "bring this page up to our style".
- "check for overlap with other pages or repos", "should we consolidate this?"
- A page link plus "follow our psw style and semantic macros".

## Procedure

### 1. Scope the page and open the issue first

- Name the one page (and its `_subfiles/` units) the task covers.
  One page per PR; adjacent pages and findings outside the ask become issues (`defer-issue`).
- File the issue before editing (`st` / `shared/workflow/issue-first.md`).
  Read the repository's `CLAUDE.md`, `AUTHORING.md` and `.github/copilot-instructions.md` first: they override the lab defaults for that site.
- Fetch the live page and the source together.
  The source is the truth.
  The live page shows what a reader sees (slides and handout too, when the site builds them).
  To split a proof that is too long for its slide, follow
  [Split a long proof into two proof divs](../../shared/writing/quarto-revealjs-div-styling.md#split-a-long-proof-into-two-proof-divs).

### 2. Survey overlap before editing

Search for the page's main terms and results across the notes repos, and decide per overlap.

```bash
# every attached notes repo; adjust the list to the sites that exist
for r in mds pds sds lds rme mcs ids win cie; do
  [ -d "$r" ] && grep -rniE "<term one>|<term two>" "$r" --include='*.qmd' -l
done
```

- Place content by the prerequisite sequence in [`course-sequence`](../../shared/writing/course-sequence.md):
  math in mds, probability in pds, statistics in sds, information theory in ids.
- **Same idea, earlier site** (a prerequisite already defines or derives it): link its definition and drop the local copy
  ([`notes-content-rules`](../../shared/writing/notes-content-rules.md), "Link prerequisite definitions").
- **Same idea, same site, another page**: keep one home, link from the other, and fix cross-references.
- **Same idea, later or sibling site**: link as further reading only.
  Never define a page's own terms by pointing forward.
- **Copied from a source**: run gha's `check-source-overlap` and read [`avoid-unintentional-plagiarism`](../../shared/writing/avoid-unintentional-plagiarism.md).
- Track a useful outside resource in every notes repo whose topic it covers (AGENTS.md, "Track each useful resource in each notes repo whose topic it covers").
- Before adding a Further reading item or a `.reading` callout, read [`media-links-beside-content`](../../shared/writing/media-links-beside-content.md),
  and check that the site runs the callout class ([`quarto-sites`](../../memories/quarto-sites.md)).
- Order the page's Further reading and other resource lists from introductory to advanced ([`track-useful-resources`](../../shared/workflow/track-useful-resources.md#order-each-list-from-introductory-to-advanced)).
- Never lose content: moved or removed text goes to the repository's outtakes location, not the bin ([`prefer-optionality-over-removal`](../../shared/principles/prefer-optionality-over-removal.md#what-counts-as-kept)).
- Text copied back from the outtakes is deleted from the outtakes file in the same PR, with the file and its disabled include when the file is empty, and text sent to the outtakes is deleted from the page ([`reorganize-prose`](../../shared/writing/reorganize-prose.md#restored-content-is-deleted-from-the-outtakes)).
  Name the outtakes file you trimmed, and the text deleted from it, in the PR description, or, when an opt-out keeps the outtakes copy, the outtakes file and the opt-out's reason.
- Keep the page readable after each move, link-out or duplicate cleanup: reread the text around every cut and insertion, the first words of the sentence after it included, and give an example whose definition or result moved away a linked lead-in to what it applies, rather than copying the definition back ([`reorganize-prose`](../../shared/writing/reorganize-prose.md#keep-the-narrative-intact-around-every-insertion-and-removal)).
- A move across repositories is a separate PR per repository, stacked, with the issue linked in GitHub's relationships field.
  Use [`send-notes`](../send-notes/SKILL.md) to route content to the destination repo.

Record the decisions (keep / link / move, with the destination) in the issue before editing.

### 3. Clean up the existing text

Apply the rules from their canonical homes.
Read these, rather than working from memory:

- Prose: [`use-preferred-style`](../use-preferred-style/SKILL.md), [`plain-prose`](../../shared/writing/plain-prose.md), [`semantic-line-breaks`](../../shared/writing/semantic-line-breaks.md), and psw's `chapters/word-choice.qmd`, `chapters/conciseness.qmd` and `chapters/defining-terms.qmd`.
  Also read every file in psw's `chapters/naming-terms/`, `chapters/statistical-terms/` and `chapters/referring-to-terms/`.
  The three chapters with those names keep their rules in these files, so the chapter file itself shows headings and no rules.
- A misnomer is explained in or right after its definition: [`informal-definitions`](../../shared/writing/informal-definitions.md#a-misnomer-is-explained-where-it-is-defined).
- Reread every example, exercise, solution, and remark on the page, old ones too, and move each new term or general rule into its own definition or result, except a rule in an exercise and its solution that the next definition or result states: [`informal-definitions`](../../shared/writing/informal-definitions.md#examples-exercises-and-remarks-introduce-no-term-and-no-general-rule).
- A proof you repair keeps its main idea, and changes only in the step that fails: [`math-derivation-steps`](../../shared/writing/math-derivation-steps.md#keep-a-proofs-main-idea-when-you-repair-it-and-keep-the-proof-short).
- Lecture structure (exercise and solution pairs, definitions, one term or result per div, headings): [`lecture-conventions`](../../shared/writing/lecture-conventions.md), the psw sections that it links, and [`quarto-divs-for-typed-content`](../../shared/writing/quarto-divs-for-typed-content.md).
- List the section headings of every page the change touches, and give a page with none its sections ([`grouping-levels`](../../shared/writing/grouping-levels.md#check-the-headings-of-every-page-you-change)).
- Every display in a definition div puts the defined symbol on its left, never a bare expression ([`notes-content-rules`](../../shared/writing/notes-content-rules.md#give-every-equation-in-a-definition-a-left-hand-side)).
  gha's `check-definition-equations` fails a definition you touch that lacks one, so fix it in the same pass.
- An opening motivating problem: check that the page opens, before its first section heading, with a real problem from the field posed as an exercise and solution, and add one when it is missing ([`lecture-conventions`](../../shared/writing/lecture-conventions.md), and psw's [Order each page from its problem to its answer](https://morrison-lab.github.io/psw/chapters/teaching.html#order-each-page-from-its-problem-to-its-answer)).
- Remarks: move a claim that a remark argues for into a result div with a proof ([`quarto-remarks-vs-callouts`](../../shared/writing/quarto-remarks-vs-callouts.md#a-claim-argued-in-a-remark-is-a-result)).
  Move commentary nested in a definition, result, or example, whether a callout or a loose sentence, into a remark of its own after it ([same file](../../shared/writing/quarto-remarks-vs-callouts.md#give-commentary-on-a-result-its-own-remark)).
  First [classify the note](../../shared/writing/quarto-remarks-vs-callouts.md#classify-a-note-before-you-move-it): one with a hypothesis and a conclusion is a result, not a remark.
- Derivations and displayed equations: check that [every step has its reason beside it](../../shared/writing/math-derivation-steps.md#give-every-step-a-reason),
  that ["by definition" names and links the definition](../../shared/writing/math-derivation-steps.md#label-a-step-that-applies-a-definition-and-link-the-definition),
  and that [each display says where it holds, with quantifier symbols](../../shared/writing/math-derivation-steps.md#say-in-the-display-where-it-holds-with-quantifier-symbols).
- Definitions of a rate, a score or any other statistic: define the quantity as its estimand first, then its formula in the data as the estimate, with its own div and an estimate macro ([`notes-content-rules`](../../shared/writing/notes-content-rules.md#state-the-estimand), and psw's [Distinguish estimands from estimators](https://morrison-lab.github.io/psw/chapters/statistical-terms.html#distinguish-estimands-from-estimators)).
  [lds#3974](https://github.com/Morrison-Lab/lds/pull/3974) did so for the false negative rate, which the page had defined only as a fraction of counts.
  A page that shows only the estimate still says in words what it estimates ([lds#3975](https://github.com/Morrison-Lab/lds/pull/3975)).
- Math: [`use-math-macros`](../use-math-macros/SKILL.md).
  Look each operator up in the `macros` repository's `macros.qmd` before writing LaTeX.
  Add a missing macro there instead of writing `\operatorname`.
  Also psw's `chapters/notation/` pages.
- Figures and data: [`visuals-everywhere`](../../shared/writing/visuals-everywhere.md), [`quarto-figure-captions`](../../shared/writing/quarto-figure-captions.md), [`quarto-visible-chunk-results`](../../shared/writing/quarto-visible-chunk-results.md).
  Code produces every output the page shows; never type output.
  Read each `no-figure` comment on the page: a reason that points at a figure elsewhere is not one, so draw the example's own case.
  Pair a level-set plot (a fitted plane's level line, a decision boundary) with a 3D view that shows the plane at that level slicing the surface ([`graph-and-equation-defaults`](../../shared/writing/graph-and-equation-defaults.md)).
- Arbitrary analysis choices get a prose explanation: [`explain-analysis-choices`](../../shared/writing/explain-analysis-choices.md).
- Use real data, not a hypothetical example, wherever the site has a dataset: [`hypothetical-examples`](../../shared/writing/hypothetical-examples.md).
- [ ] Did I see a pattern in the existing text that psw, psc and the site's guides do not state?
  Ask Ezra whether to codify it, and do not copy it meanwhile: [`ask-to-codify-patterns`](../../shared/workflow/ask-to-codify-patterns.md).

### 4. Flesh out the content

Find what a reader needs and the page lacks, and add it in the page's existing form.

- List the page's topic against the course outline and the calendar, and against the gap map or source book the site follows.
  For `lds`, that is ISL: see the repository's `CLAUDE.md`.
- Add each missing item as the lecture form requires: an exercise, then its solution, then the formal definition or result.
- Cite every source through `references.bib`.
  Check the citation against the source, and never invent one ([`citations`](../../shared/writing/citations.md)).
- Fact-check every number and claim, and recompute every value the page states ([`fact-check-prose`](../../shared/writing/fact-check-prose.md)).

### 5. Split a long page, or move a section off it

If `check-page-length` flags the page, split it along its existing headings, even when it holds one topic
([`grouping-levels`](../../shared/writing/grouping-levels.md#page-scope), and psw's [Split a page before it grows too long](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#split-a-page-before-it-grows-too-long)).
After the split has deployed, repair the links that other repositories make to it, with the last part of
[`dissolve-page`'s step 5](../dissolve-page/SKILL.md#5-rewrite-the-inbound-links-later-in-batches).
When every piece of the page belongs elsewhere, use [`dissolve-page`](../dissolve-page/SKILL.md) instead.
The examples here are from the cleanup of lds's Metrics page.

1. **Choose the section by what cites it, not by its size.**
   For each section, count the citations of its ids on the rest of the page and on the pages up to its new place ([`reorganize-prose`](../../shared/writing/reorganize-prose.md#check-the-reading-path-before-moving-content-between-pages)).
   [lds#4214](https://github.com/Morrison-Lab/lds/pull/4214) moved the token sequence section and kept the larger ROC section,
   because six places earlier on Metrics cite the ROC section's ids, and each would have become a forward reference.
2. **Look for each moved id on the destination page.**
   Rename a colliding id in a pull request before the move, and map the old id to the new one in the redirect:
   [lds#2720](https://github.com/Morrison-Lab/lds/pull/2720) renamed ten exercise and solution ids that the destination page already used.
3. **Find what each moved chunk reads from the page it leaves.**
   A chunk can use data that a hidden chunk or an earlier example loaded.
   Have the moved example load its own data, and list the file under the new page's `resources:`, as [lds#2779](https://github.com/Morrison-Lab/lds/pull/2779) did.
4. **Reread each moved example against its new place in the course.**
   An example that uses terms taught later than its new page needs different terms:
   [lds#2780](https://github.com/Morrison-Lab/lds/pull/2780) rewrote the metric example, which had listed accuracy and cross-entropy, and kept the old text as an outtake.
5. **Register a new page in full:** the render list, the navbar, the sidebar, and every format its neighbors have.
   Compare its `format:` block with a neighbor's.
   [lds#4214](https://github.com/Morrison-Lab/lds/pull/4214) first gave its new page `revealjs` alone, so the page's navbar and sidebar links had no HTML page to open.
6. **Redirect every moved id, the section heading's own id included,** and leave no stub section.
   Then open one old link of each kind on the preview.

### 6. Check before the one push

Run gha's checks locally on the diff.
List them from the current checkout rather than from this file, because the set changes:

```bash
ls -d <gha-checkout>/check-* | sed 's|.*/||'
```

Run at least the ones that match the edit, per each check's `README` or `action.yml`:

- prose: `check-new-line-breaks`, `check-heading-titles`, `check-heading-siblings`, `check-avoided-words`, `check-hybrid-sentences`, `check-self-reference`, `check-term-links`, `check-definite-antecedents`;
- structure: `check-page-length`, `check-one-div-per-subfile`, `check-div-ids`, `check-exercise-before-result`, `check-multipart-exercises`, `check-solution-citations`;
- math and figures: `check-macro-expansions`, `check-literal-math-letters`, `check-equation-renders`, `check-self-contained-captions`, `check-figure-placement`;
- text hygiene: `check-non-standard-chars`, `check-typos`, `check-links`.

```bash
NLB_GLOBS='*.qmd' NLB_BASE_REF=origin/main python3 <gha-checkout>/check-new-line-breaks/check-new-line-breaks.py
```

Use a `<gha-checkout>` at the tag that the site's workflow pins, such as `v3`, fetched again just before the run.
On 2026-12-31 a checkout older than `v3` rejected an input that `v3` accepts,
and the same check passed from `v3` ([psc#315](https://github.com/Morrison-Lab/psc/pull/315)).

- **Do:** when a local check rejects an input or a setting, fetch the pinned tag and rerun before you change the site.
- **Don't:** read a failure from an older checkout as a fault in the site's settings.

Commit before you run them, since a check that compares two commits, such as `check-removed-content`, cannot see uncommitted text.
`hooks/no-push-with-failing-notes-checks.py` runs the checks that the repository's workflows call before each push:
the ones with a workflow of their own, and gha's whole `content-checks.yml` bundle with the settings in `.github/content-checks.yml`
([ai-config#4760](https://github.com/Morrison-Lab/ai-config/issues/4760)).

- **Do:** fix every finding it refuses the push for, then commit and push once.
- **Do:** answer the findings it only notes.
  A check that the PR's description can clear needs its line there (`removed-content-ok: <reason>`) when the PR opens,
  and a warning fails CI where the repository runs the annotation gate.
- **Don't:** read a silent push as "every check passed" when the hook said that some checks could not run or did not finish.
  CI still runs those.
- **Don't:** expect it to lint R code: run the [`lint`](../lint/SKILL.md) skill for that.

When the request links highlighted text (`:~:text=`), run `python3 scripts/find-text-fragment.py '<link>'` from ai-config and check that your diff changed that place ([`post-feedback-to-pr`](../../shared/workflow/post-feedback-to-pr.md#find-a-highlight-links-text-on-the-page-first)).
Then render the page to every format the site builds, and read the rendered output against the prose.
A renamed heading changes its anchor: grep the repository for the old `#slug` before pushing.
Checks are diff-scoped.
Do not sweep other pages (AGENTS.md, "No sweeps for new rules by default").

Before the PR opens, confirm:

- [ ] For each definition I added or edited: does each quantity have a symbol, do later definitions use it, is its kind named exactly and linked, does its equation follow every psw rule on defining equations, and, if it is new or requires something different, does the PR description compare it with Wikipedia and a reference text?
  If I only reworded it, does the description have its `same meaning` line?
  Report any exemption: [`notes-content-rules`](../../shared/writing/notes-content-rules.md#ask-the-readers-questions-of-each-definition).
- [ ] For each example I added or edited: does it illustrate one definition or result only, and does its title name what it shows, without the word "example" or the kind of example it is ([`notes-content-rules`](../../shared/writing/notes-content-rules.md#ask-two-questions-of-each-example))?

### 7. Ship

- Small PRs: at most 40 files and 1200 lines.
  A pure movement PR is exempt.
  Content and infrastructure never share one.
  Split a large page into stacked PRs (`stack-prs`).
- Then `ardi` to clean.
  Do not merge without the merge grant in force (`mwc`).

### 8. Feed lessons back

Every correction Ezra or a reviewer makes on the page is a candidate rule.
Record it where it lives: prose rules in psw, agent behavior here or in ai-config, a checkable content rule as a failing gha check (`ums`).
Add a pointer to this skill only when the procedure changes.

## Relationship to other skills

- [`send-notes`](../send-notes/SKILL.md): routes new content to a repo; this skill reworks an existing page.
- [`dissolve-page`](../dissolve-page/SKILL.md): when the overlap survey says every piece of the page belongs elsewhere, dissolve it into its neighbors instead of polishing it.
- [`find-overlap`](../find-overlap/SKILL.md): overlap between skills and memory, not notes pages.
- [`use-preferred-style`](../use-preferred-style/SKILL.md), [`use-math-macros`](../use-math-macros/SKILL.md), [`fact-check-prose`](../fact-check-prose/SKILL.md): the rule skills this one calls.
- `defer-issue`, `st`, `stack-prs`, `ardi`, `mwc`: the PR workflow around it.

## Anti-patterns

- Copying a rule's text into the PR or this skill instead of linking its source.
- Editing before the overlap survey, then moving the same text twice.
- Sweeping other pages for the same fix.
- Deleting overlapping text instead of moving it to outtakes.
- Copying a passage back from the outtakes and leaving the outtakes copy for a later cleanup.
- Defining a term locally that a prerequisite site already defines.

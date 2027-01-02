# Find definitions that never became definition divs

Find each concept that the prose defines without a formal definition block, and give it one.
psw holds the rules for definitions: [Defining terms clearly](https://morrison-lab.github.io/psw/chapters/defining-terms.html) and [Naming terms](https://morrison-lab.github.io/psw/chapters/naming-terms.html).
Read both before writing or reviewing a definition div, rather than trusting a search of this repository to find a rule.
This file holds only what an agent needs in addition: how to find the misses, how to confirm them, and how to fix them.

An **informal definition** is prose that names a concept and gives it a precise meaning, often with an equation or an `\eqdef`, outside the project's formal definition construct.
In a Quarto book or site, that construct is the theorem-like crossref div (`{#def-...}`, and its siblings `{#thm-...}`, `{#lem-...}`, `{#cor-...}`, `{#prp-...}`).
In other repo types it might be a docstring, a glossary entry, or a spec's defined-terms list.
A concept defined only in running prose has no stable id, so nothing downstream can cite it,
and the hyperlink-on-first-mention check in [`definition-crossrefs.md`](definition-crossrefs.md) has nothing to link to.
That check compares mentions with the position of the defining div, so it never sees a definition that has no div.

## The detection heuristic

Three independent patterns, each catching phrasing the others miss --- run all three:

1. **A bolded or otherwise emphasized term, immediately followed by
   language that states a precise meaning** --- "is", "is defined as",
   `\eqdef`, an equation:

   ```bash
   rg -n '\*\*[A-Za-z][a-zA-Z .-]{2,60}\*\*[^.]*(\\eqdef|is (defined|the)\b|=)' <file>
   ```

2. **A naming sentence ending "is:"/"are:" immediately before a display
   equation** --- catches a concept named in plain prose with no bold at
   all, which pattern 1 misses entirely:

   ```bash
   rg -n '\bis:\s*$|\bare:\s*$' <file>
   ```

   Treat a hit as a real candidate only when the very next non-blank line
   opens a display-math block (`$$`) or contains `\eqdef` --- a line
   ending "is:" that instead introduces a list or a code block isn't a
   definitional naming sentence.

3. **A clause that gives a symbol or term its meaning** --- "let $X$ be", "write $X$ for", "$X$ denotes", "call this" --- which patterns 1 and 2 both miss because nothing is bolded and no line ends in "is:":

   ```bash
   rg -n '\b([Ll]et|[Ww]rite|[Ww]riting) \$|\bdenotes?\b|\b[Cc]all (this|these|it)\b' <file>
   ```

   A hit inside a definition div is a candidate when the symbol it introduces is not the one that div's id and heading name.

Formatting is not the test.
A sentence that tells the reader what a term or symbol means is a definition however it is typeset, so a term with its bold removed is still a candidate.

For each hit from any pattern, find its enclosing div (search backward for the nearest `:::{#...}` opener and forward for the matching closer).
Treat it as a **candidate** if:

- it is **not** inside any `{#def-...}`/`{#thm-...}`/`{#lem-...}`/
  `{#cor-...}`/`{#prp-...}` div at all (plain prose), **or**
- it **is** inside such a div, but that div's id and heading name a *different* concept than the one this sentence defines (a second concept riding along inside another's definition).

## Confirming a candidate

Not every bolded, precise-sounding sentence is a missing definition. Check
each candidate against these before flagging it:

1. **Is this introducing something new, or just reusing an
   already-defined concept?** Bolding for emphasis when restating a term
   that already has its own `{#def-...}` div elsewhere is fine --- only
   flag a term that has **no** formal div anywhere in the document.
2. **Is this a practical/tool-usage explanation, not a theoretical
   concept?** Describing what a function argument or CLI flag does (e.g.
   "the percentile method (`type = "perc"`)") is instructional prose, not
   a concept this document is building theory on --- don't flag it.
3. **Is this a deliberately informal list, not a formal-definition
   context?** A numbered "practical considerations" or "gotchas" list is
   allowed to state things precisely without a div for each item --- the
   surrounding content already signals "this is not the formal-definitions
   section."
4. **Is it actually used downstream?** A concept that gets cited by name
   elsewhere in the document (in a proof, another definition, an example)
   is a strong signal it needed a stable, cross-referenceable id --- and a
   strong signal you're looking at a real finding, not just informal color
   that happens to sound precise.

Only a candidate that introduces a genuinely new concept, isn't a
practical aside, isn't part of a deliberately informal list, and would
benefit from being citable, is a confirmed finding.

## This is KISS applied to definitions, not a separate rule

The shapes below are the prose/math counterpart of
[`avoid-nesting`](../coding/avoid-nesting.md)'s "avoid ... nested function
definitions": a definition, like a function, should do one job and stand on
its own, and defining it inside another definition's scope is the same
complexity cost the coding rule already prices --- it hides a reusable unit
inside a container that wasn't built to hold it.
The general principle is
[KISS](../principles/README.md#kiss--keep-it-simple-stupid); this file is
its definitions-specific operationalization.

**Shape 1: a new concept defined inside a div that names something else.**
Already covered above --- the div's id and heading name concept A, and the
body's own naming sentence or bolded term precisely defines concept B, with
B getting no id of its own.
A reader who wants to cite B has nothing to link to except A's div,
which is about a different thing.

**Shape 2: a div's own heading names two concepts, and only one gets an
id.**
A heading like "Likelihood and log-likelihood" under a single
`{#def-likelihood}` div is not shape 1's case of a concept smuggled in
unnamed --- both concepts are named, right there in the heading --- but the
second one (log-likelihood) still has no citable id of its own, because a
div can only have one.
The heading itself is the tell:

```bash
rg -n '^#### .+ and .+$' <file>
```

For each hit, check whether the body gives *each* named concept its own
precise definition (its own `\eqdef`, its own "is defined as ...") rather
than defining one and merely mentioning the other in passing.
Two full definitions sharing one heading and one id is the finding; one
definition whose statement happens to use the word "and" is not.

**Shape 3: a definition div carries motivation, justification, or
"why this matters" commentary that isn't part of the definition itself.**
psw's guidelines keep examples, special cases, motivation, and caveats out of a definition block.

The tell is a sentence inside a `{#def-...}`/`{#thm-...}` div that could
be deleted without changing what the defined quantity or claim *is* ---
only how well-motivated it feels.
"It is maximized at the same $\lambda$, and is easier to work with
because the logarithm turns products into sums" explains why a
log-likelihood definition is convenient; it adds nothing to what the
definition states.
"This is a documented property ... not a bug" reassures rather than
specifies.
Both are candidates for extraction.

Not everything inside a definition div is commentary, though.
A worked-out detail needed to state the definition precisely --- a
finite-difference approximation's step size, a fallback's exact
condition --- is part of the specification, not motivation for it.
The test is whether removing the sentence changes what a reader would
need to *compute* or *cite*, not just how *persuaded* they would be.

The same test applies to examples and usage rules, not only to motivation,
and to the div's collapsed "Source" callout
([`visible-attributions.md`](visible-attributions.md)) as much as to its body.
"such as the degree of a polynomial fit" is an example;
"scored once, after the choice is made" is a rule for using a test set;
"given a name here because this page compares several such rules" is rationale,
and a Source callout holds only the credit.
Fix step 5 below says which box each one moves to.

- **Do:** move an example into an example div after the definition,
  and other material into the box
  [`quarto-remarks-vs-callouts`](quarto-remarks-vs-callouts.md)'s test picks:
  a remark for commentary on the math, such as rationale,
  and a callout for guidance to the reader,
  such as a `.callout-warning` for a usage rule that guards against a trap.
- **Don't:** leave a "such as ..." clause, a "used only once ..." rule,
  or a "named here because ..." aside in the definition or in its Source callout.

## A definition stated in words also gets a symbolic form

psw holds the rule: [State technical definitions and results in both prose and a display equation](https://morrison-lab.github.io/psw/chapters/defining-terms.html#state-definitions-in-prose-and-an-equation).
The [Give a defined quantity its expression and its prose reading](https://morrison-lab.github.io/psw/chapters/defining-terms.html#give-a-defined-quantity-its-expression-and-its-prose-reading) section shows the pair.
A term with no mathematical form, such as "active voice", keeps its prose definition alone.
Ezra asked for the missing half on 2026-12-07 (mcs#242, the definition of "operation"): "why didn't you add an equivalent symbolic expression?"

- **Do:** follow the words of a definition with a labeled display that says the same thing in symbols, naming the object with a symbol first if the words gave it none, as in `$$g: \underbrace{S \times \cdots \times S}_{k \text{ copies}} \to S$$ {#eq-operation}`.
- **Don't:** leave a quantitative definition in words only, or put its symbolic form in a later example or remark.

## Rewording a passage keeps its formulas

psw holds the rule: [Keep the formula when you reword the passage](https://morrison-lab.github.io/psw/chapters/mathematical-writing.html#keep-the-formula-when-you-reword-the-passage).
It covers prose, code comments, captions, and plot labels.
Fix an outdated symbol by changing that symbol, not by rewriting the sentence around it.
A notation cleanup in [rme#1612](https://github.com/Morrison-Lab/rme/pull/1612) turned the comment `# plot the cumulative hazard H(t) = -log(S(t))` into words only, when only the letter `H` was at issue.
Ezra asked (2026-12-24): "why was the symbolic expression `H(t) = -log(S(t))` removed?", and then "did you similarly remove symbolic math anywhere else".
Five more pull requests from the same work had, because each rewrite was checked for style and none was compared with the math it replaced.

- **Do:** before committing a rewording, read the removed lines of the diff, and find each formula again on the added lines or at the place you moved it to and linked.
- **Do:** when a removal is intended, because the formula was wrong or a check allows one equation per definition, say so in the pull request and name where the formula went.
- **Don't:** delete a formula to satisfy a check on notation, line length, or one equation per div.
  Move it to a sentence, display, or remark after the div.

## The display must define the term, and only the term

A definition div's display equation is where a reader looks for what the term *is*,
so check the display against the div's id and heading,
not only the prose around it.
Two shapes slip past the three detection patterns above,
because those patterns read the prose,
and here the prose names the right term while the display is well-formed.

**Shape 4: two quantities in one definition div.**
A display carrying two defining operators, or one followed by a "where $X = \ldots$" clause,
defines a second quantity inside another term's div,
which is shape 1 written in math rather than in prose.
A "cross-validation choice procedure" div whose display also defines
the chosen index $\hat l(T) \eqdef \argmin_l \ldots$ is this shape.
Count the defining operators in each definition div,
wherever it is nested and with any number of colons in its fence.
Lines inside any div nested within a definition div are skipped,
callout or not, such as the Source callout;
a nested definition div is counted on its own.
`--ops` sets the operator set, a regular expression: extend it to whatever the project writes for "is defined as".

```bash
python3 scripts/check-definition-divs.py operators [--ops '<regex>'] <files>
```

The script skips fenced code blocks by CommonMark's rules, so `:=` in a code chunk inside a definition div is not a hit, and it warns on an unclosed fence.
`scripts/test_check_definition_divs.py` tests it in CI ([ai-config#894](https://github.com/Morrison-Lab/ai-config/issues/894)).
Then read each definition div's "where" clauses by hand,
since a "where" that only names a symbol already defined is fine.

- **Do:** give the second quantity its own div, and cite it from the first.
- **Don't:** leave a second defining operator, or a defining "where" clause, in a definition div.

**Shape 5: the display shows a use or a consequence, not the defined object.**
Read the display's left-hand side as the term the heading names,
and check that the right-hand side depends on everything the heading says it does.
Four ways it fails:

- the display defines a different quantity,
  such as a "validation set" div whose only display is $\hat l \eqdef \argmin \ldots$,
  the choice made with the set rather than the set;
- the display is a quantity *computed from* the term,
  such as a "test set" div that displays the test mean squared error rather than the set;
- an index in the heading is missing from the right-hand side,
  such as a "fold-based standard error of procedure $g$" whose right-hand side has no $g$,
  so it is identical to the unindexed definition and the dependence exists only in prose;
- the display repeats an earlier display,
  such as a "nested cross-validation" div whose display matches the plain cross-validation one,
  so the thing that makes it nested appears nowhere in the math.

The last is mechanical: list display bodies that occur more than once on a page.
Run it over the rendered HTML (`_site/<page>.html` after `quarto render <page>.qmd --to html`),
not the source:
a page is often assembled from one-div include files,
so a source file cannot see a repeat across includes,
and the render has already separated math from code, so a `$$` in a code chunk cannot pair wrongly.

```bash
python3 scripts/check-definition-divs.py repeated-displays _site/<page>.html
```

Quarto appends `\tag{N}` to every labelled display,
so the lister strips tags before comparing;
otherwise two identical labelled displays would never match.

A hit is a candidate, not a finding:
a proof may legitimately restate an earlier display.
A display that collapses to its own left-hand side only after macro expansion
is the sibling case in
[`fact-check-prose.md`](fact-check-prose.md#a-definition-can-resolve-render-and-still-say-nothing).

- **Do:** display the defined object itself, with every index the heading names on the right-hand side.
- **Don't:** display a different quantity, a statistic computed from the term,
  or a formula already displayed for a different term.

## Fixing a confirmed finding

1. **Wrap it in its own formal-definition div**, with its own id and
   heading, following the same convention every other definition in the
   document already uses.
2. **Give it its own worked example**, immediately after the new
   definition and before any new theoretical claim builds on it --- the
   same "definition, then example, then theorem" ordering this project's
   other content-writing checks already expect.
3. **Update anything that already depended on it informally** to cite the
   new id explicitly (`(@def-<new-id>)`), instead of just reusing the bare
   symbol or term with no traceable source.
4. If the concept was crammed inside a *different* definition's div (the
   "riding along" case above), **split it out** rather than leaving both
   concepts sharing one id --- each gets its own div, its own id, and its
   own example.
   Removing the bold or italics from the term instead is not a fix: the definition is still inside the other div, and it is now harder to find (see [`no-cheap-fixes`](../principles/no-cheap-fixes.md)).
5. If it's shape 3's commentary rather than a second concept,
   **move it out of the div** rather than deleting it,
   so the fix is relocation, not loss.
   Choose the box by
   [`quarto-remarks-vs-callouts`](quarto-remarks-vs-callouts.md)'s test,
   as [`quarto-divs-for-typed-content`](quarto-divs-for-typed-content.md) requires:
   - an example goes into an example div;
   - commentary on the math (motivation, rationale, naming, scope)
     goes into a remark after the definition div
     (`::: {.remark .notes}` to keep it off the slides);
   - guidance to the reader, such as a usage rule or a trap to avoid,
     goes into the matching callout (`.callout-warning` for a trap).
6. If a definition div defines a second quantity in its display (shape 4),
   **give that quantity its own div** before the first,
   and have the first cite it, as step 4 does for a term in the prose.
7. If the display shows something other than the defined object (shape 5),
   **correct the math, not the placement**:
   display the defined object itself,
   with every index or argument the heading names on its right-hand side.
   When the displaced formula defines a quantity of its own,
   such as a choice made with the term or a statistic computed from it,
   keep that quantity: give it its own div per step 6 and cite it,
   since the fix is relocation, not loss.
   A display that repeats another term's display means the two terms
   are not yet told apart in the math,
   so add the index or argument that tells them apart
   rather than rewording the prose around the same formula.

## A bolded keyword is one signal; every defined term gets its own div

psw's guidelines ask for one `#def-` div per term, with commentary after the div.
They say that a bolded term in running prose is usually an inline definition that belongs in a div.
This file is how an agent checks those two rules.
The [Name the synonyms](https://morrison-lab.github.io/psw/chapters/naming-terms.html#name-the-synonyms) section of psw's next chapter says where synonyms and near-synonyms go.
In lecture material, a definition or theorem div follows an exercise that asks for it,
placed after that exercise's informal solution rather than inside it;
Morrison-Lab/mln's [`AUTHORING.md`](https://github.com/Morrison-Lab/mln/blob/main/AUTHORING.md#lectures-are-built-from-exercise-and-solution-pairs) is the canonical statement.

## Each alias names the same concept as the title

psw holds the rule: [Tell synonyms from equivalent concepts](https://morrison-lab.github.io/psw/chapters/naming-terms.html#tell-synonyms-from-equivalent-concepts) and [Tell synonyms from hyponyms](https://morrison-lab.github.io/psw/chapters/naming-terms.html#tell-synonyms-from-hyponyms).
gha's `check-informal-definitions` accepts any name introduced by "also called", so no check sees a name that belongs to another concept.
For each comma-separated name in the title, and each "also called" name in the text, ask what kind of thing it names: a connective, a proposition, an operation, its result.
A name for a different kind of thing gets its own div, and the two divs link to each other.

[mcs#532](https://github.com/Morrison-Lab/mcs/pull/532) titled one div "Implies, conditional, implication".
"Implies" is a connective, while an implication is the proposition that the connective builds.
The author had declined a review comment on a repeated sentence because "the parenthetical names the connective, and the later sentence names the proposition", which was the evidence for two divs.
Ezra, 2026-12-27: "if there's two different concepts, they need two different divs".

- **Do:** define "implies" in one div and "implication, conditional" in another.
- **Do:** split the div when the reason for keeping two similar sentences is that they name different things.
- **Don't:** put a name in the title because another source, or a remark, lists it beside the term.

## Examples, exercises, and remarks introduce no term and no general rule

The rule for writers is psw's section [Introduce each term in a definition and each rule in a result](https://morrison-lab.github.io/psw/chapters/note-units.html#introduce-each-term-in-a-definition-and-each-rule-in-a-result).
In short, an example, exercise, solution, or remark introduces no new term and no general rule, because no other block could link it there.
One exception: an exercise may ask for a rule, and its solution may derive it, when the next definition or result states that rule.
A theorem, lemma, corollary, or proposition states a rule, but introduces no new term except its own name.
Ezra caught two on [mcs#562](https://github.com/Morrison-Lab/mcs/pull/562) on 2026-12-29:
an example that opened with "An implication about x is false when ..., and true otherwise",
and a remark that said an implication "is sometimes called *vacuously true*".
Two clean reviews had passed the first one.

- **Do:** before pushing a page, reread every example, exercise, solution, and remark in the blocks around the change, the old ones too.
  Move each new term into its own `#def-` div, and each general rule into a `#def-` or result div.
  Then link that div from the block.
  Leave a rule in an exercise and its solution when the next definition or result states it.
- **Don't:** write the missing rule into the example because no definition holds it yet.
  That gap is what the new definition is for.

gha's `check-informal-definitions` flags the common wordings ([gha#3162](https://github.com/Morrison-Lab/gha/pull/3162)).
It leaves a rule in an exercise or solution to you ([gha#3164](https://github.com/Morrison-Lab/gha/issues/3164)).
A rule in other words passes it.

## Cite a dictionary entry only when the whole defined name has one

psw holds the rule: [Cite the Wiktionary or Wikipedia entry for a defined name](https://morrison-lab.github.io/psw/chapters/naming-terms.html#cite-defined-name-entries).
Read that section for the citation form and the bibliography keys.
A made-up name such as "training-size gap" cites nothing, not even an entry for "gap"
(Ezra, 2026-12-27: "No, only for names with an entry", on a card asking whether such a name needs a citation for each word).

gha's [`check-def-wiktionary`](https://github.com/Morrison-Lab/gha/blob/main/website/reference/check-def-wiktionary.qmd) checks which entries exist and whether they are cited ([gha#3011](https://github.com/Morrison-Lab/gha/pull/3011)).
Whether an entry fits the sense is a judgment that it leaves to the reviewer (`wrong-sense` comments).

## A definition says what the term is, not what it does

psw holds the rule: [Define a term by what it is, not by what it does](https://morrison-lab.github.io/psw/chapters/defining-terms.html#define-by-what-it-is).
Ezra asked about a definition of "function" on 2026-12-21 ([mcs#458](https://github.com/Morrison-Lab/mcs/issues/458)): "that says what it does, not what it is?"

- When the identity needs a term the reader has not met yet, check the page order and pick a form built from terms defined earlier.
  mcs defines a function as a subset of $A \times B$ because its Cartesian products come before Functions and its definition of a relation comes after.
- A definition of a verb ("an algorithm **computes** $f$ when ...") or of a property ("$A$ is **closed under** ...") says when the term applies, and is not a case of this rule.
- `python3 scripts/check-definition-divs.py predicate <files>` lists noun definitions whose first sentence puts an action verb before any copula, and [`warn-definition-by-action-on-push.py`](../../hooks/warn-definition-by-action-on-push.py) runs the same check on the definition divs that a push touches.
  A hit is a candidate: a definition of a process may name what it produces.
- Do not sweep existing definitions: the check is for new and changed divs.

## A misnomer is explained where it is defined

psw holds the rule: [Keep an entrenched misnomer, and clarify it once](https://morrison-lab.github.io/psw/chapters/naming-terms.html#keep-an-entrenched-misnomer).
No pattern check can tell a misleading name from an accurate one, so this is a reviewer instruction, not a hook.

## Among equivalent definitions, the definition is the one the name means

psw holds the rule: [Among equivalent definitions, choose the one that the name means, and state the others as results](https://morrison-lab.github.io/psw/chapters/defining-terms.html#choose-the-definition-the-name-means).
Which form a name means is a judgment about language, not a pattern that a script can match, so this is a reviewer instruction, not a hook.

- **Do:** state each other form as a result (theorem, lemma, corollary, or proposition) with its proof or a cited one.
- **Don't:** pick the form that is shortest, or easiest to prove with, or that the current chapter happens to have the tools for, and leave the name's meaning to a remark.

## Compare each definition with published ones, and record the comparison

psw holds the rule, "Compare a definition with published ones before you settle it", in its [Defining Terms chapter](https://morrison-lab.github.io/psw/chapters/defining-terms.html).
It covers a new definition and a change to what one requires.
Do the same comparison before you answer a question such as "should this definition require X?", which psw's section does not mention.
It does not cover an edit that leaves the meaning alone, such as a link, a label, or a move to another page.
A rewording needs only the `same meaning` line, which says why the comparison is not needed.
Ezra, 2026-12-31: "when you write definitions, do you consult reference texts and Wikipedia to make sure our version is reasonable".
Agents did not do it reliably: one had judged [the mcs definition of a proof](https://github.com/Morrison-Lab/mcs/issues/627) by its own reasoning.
The definition cited Wikipedia, and it let a proof use assumptions that it never named.

Open the sources in the same session, because a remembered definition is not a comparison ([`check-sources-over-recall`](../workflow/check-sources-over-recall.md)).
Read the Wikipedia article and at least one textbook or reference text.
When Wikipedia has no article on the term, read two other sources instead.
Another lab site does not count as a source.
When a source will not open, say so and read another.
Put one line for each definition in the pull request description.
Only a `same meaning` line may name several terms:

```text
Definition compared: <term>: <link> "<its defining words>", <link> "<its defining words>". Difference: <none, or what differs and why>.
```

Cite each source that shaped the wording on the page too, since readers never see the description,
and cite the Wikipedia article there whenever there is one, as psw's [Cite Wikipedia, beside the primary source](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#cite-wikipedia-beside-the-primary-source) section asks.
gha's `check-source-credits` asks for every other source that the description links.
When one of those only confirmed the wording, put `source-credit-ok: <reason>` in the description ([`visible-attributions`](visible-attributions.md)).
That marker turns the check off for the whole pull request, so first confirm by hand that the page credits every source that shaped it.

- **Do:** look for an object that fits one definition and not the other, and quote the sources beside the proposed wording when you answer a question about a definition.
- **Do:** when only one source defines the term, write `none other: <the names you searched for>` in place of the second source.
  When no source does, write `Definition compared: <term>: none: <the names you searched for>`.
- **Do:** when an edit rewords definitions and changes nothing that they require, write `Definition compared: <term>, <term>: same meaning: <reason>`.
- **Do:** when you keep a difference on purpose, explain it in a remark on the page.
- **Don't:** treat a citation in the definition as the comparison.
  It shows where the name came from, not that the conditions agree.
- **Don't:** compare existing definitions whose requirements you are not changing, even on a page that you edit ([`no-sweeps-by-default`](../workflow/no-sweeps-by-default.md)).

gha's [`check-definition-comparison`](https://morrison-lab.github.io/gha/reference/check-definition-comparison.html) fails a pull request without that line, in each site that calls it.
It sees only that sources are named and quoted.
The [reviewer](../../.claude/agents/adversarial-reviewer.md#definition-never-compared-with-published-ones) opens the sources and repeats the comparison.

## Worked before-and-after example: tightening definitions and extracting formal theorems

psw says to [make a definition as concise as possible](https://morrison-lab.github.io/psw/chapters/defining-terms.html#make-a-definition-concise), and to [put only the defining equation in a definition](https://morrison-lab.github.io/psw/chapters/defining-terms.html#put-only-the-defining-equation-in-a-definition), with each equivalence stated as a result.
The refactor in
[`Morrison-Lab/pds#22`](https://github.com/Morrison-Lab/pds/pull/22)
demonstrates both techniques:

### Tightening `def-probability` by eliminating redundant conditions

The probability measure definition was originally written with an unnecessary
preamble and redundant bulleted conditions:

**Before (redundant and cluttered):**

```markdown
A **probability measure** on a [sample space](#def-sample-space) $\Omega$,
often denoted $\Pr()$ or $\P()$,
is a function that assigns a number $\Pr(A)$ to each [event](#def-event) $A$
and satisfies:

- $\Pr$ is a [measure](#def-measure) on the events of $\Omega$.
- The whole sample space has probability 1: $\Pr(\Omega) = 1$.
```

*Critique*:
"is a function that assigns a number $\Pr(A)$ to each event $A$" is redundant
because being a measure on events already means assigning a value to each event.
Furthermore, having only a single condition left beyond being a measure
($\Pr(\Omega) = 1$) makes a bulleted list unnecessary scaffolding.

**After (concise and explicit):**

```markdown
A **probability measure** on a [sample space](#def-sample-space) $\Omega$,
often denoted $\Pr()$ or $\P()$,
is a [measure](#def-measure) on the [events](#def-event) of $\Omega$
that gives the whole sample space probability 1:

$$\Pr(\Omega) = 1$$
```

*Improvement*:
The definition states the concept in one direct sentence,
embeds the condition as a prominent display equation,
and eliminates the redundant clause and bullet list.

### Elevating informal equivalence notes into a citable theorem

In the same file, the notes after the definition previously made an informal,
un-citable claim:

**Before (informal equivalence in notes):**

```markdown
::: notes

Many sources state this definition as three axioms instead
(the Kolmogorov axioms):

1. For any event $A$, $\Pr(A) \ge 0$.
2. The probability of the whole sample space is 1:
   $$\Pr(\Omega) = 1$$
3. $\Pr$ is [countably additive](#def-countable-additivity):
   for any [mutually exclusive](#def-mutually-exclusive) events $A_1, A_2, \ldots$,
   $$\Pr\!\left(\bigcup_{i=1}^{\infty} A_i\right) = \sum_{i=1}^{\infty} \Pr(A_i)$$

The two forms are equivalent.
The axioms do not list $\Pr(\emptyset) = 0$, but they imply it...
:::
```

*Critique*:
Claiming "the two forms are equivalent" in informal running notes gives
downstream proofs and notes no stable id to cite,
leaves the equivalence unproven,
and clutters the definition notes with a major mathematical result.

**After (formal theorem with two-direction proof):**

```markdown
:::{#thm-kolmogorov-axioms}
#### Kolmogorov axioms

A function $\Pr$ that assigns a real number $\Pr(A)$ to each [event](#def-event) $A$
of a sample space $\Omega$
is a [probability measure](#def-probability) if and only if it satisfies:

1. For any event $A$, $\Pr(A) \ge 0$.
2. The probability of the whole sample space is 1:
   $$\Pr(\Omega) = 1$$
3. $\Pr$ is [countably additive](#def-countable-additivity):
   for any [mutually exclusive](#def-mutually-exclusive) events $A_1, A_2, \ldots$,
   $$\Pr\!\left(\bigcup_{i=1}^{\infty} A_i\right) = \sum_{i=1}^{\infty} \Pr(A_i)$$

:::

::: proof
Suppose $\Pr$ is a probability measure...
Conversely, suppose $\Pr$ satisfies the three axioms...
:::
```

*Improvement*:
The equivalence becomes a formal, citable theorem with a complete proof,
and downstream references (such as in `rme` or course notes) can cite
`@thm-kolmogorov-axioms` directly.

## Relationship to other checks

- **[`definition-crossrefs.md`](definition-crossrefs.md)** --- assumes the
  defining div exists and checks that mentions link to it, in the right
  order. This check runs first, conceptually: it catches the case where
  prose reads like a definition but never became a div at all, so there's
  nothing yet for `definition-crossrefs.md` to track.
- **[`forward-references.md`](forward-references.md)** --- a concept
  without its own div can't be crossref'd, which is exactly what forces an
  author into a forward-pointing phrase ("the definition below") instead
  of a working link. Fixing this check's findings often removes a forward
  reference for free.
- **[`fact-check-prose.md`](fact-check-prose.md)** /
  **[`check-info-quality`](../../skills/check-info-quality/SKILL.md)** ---
  sibling prose-rigor checks; run this alongside them on a diff that
  introduces new technical content.

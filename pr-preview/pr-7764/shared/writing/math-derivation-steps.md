# Show every step of a derivation, and keep each equation simple

Hold a mathematical derivation, such as an algebraic manipulation, a proof, or a statistical argument, to a stricter completeness bar than ordinary prose reasoning.
psw holds the rules, their reasons, and their examples:

- **Steps:** [One operation per step](https://morrison-lab.github.io/psw/chapters/derivations.html#one-operation-per-step), and [One equals sign per line](https://morrison-lab.github.io/psw/chapters/derivations.html#one-equals-sign-per-line) (Ezra, 2026-10-08)
- **Size of an expression:** [Making expressions concise](https://morrison-lab.github.io/psw/chapters/notation.html#making-expressions-concise), and [Abstracting sub-expressions you are not manipulating](https://morrison-lab.github.io/psw/chapters/notation.html#abstract-unused-subexpressions)
- **Displays:** [Display and number the formulas that matter](https://morrison-lab.github.io/psw/chapters/mathematical-writing.html#display-and-number-the-formulas-that-matter), [State in the display where the equation holds](https://morrison-lab.github.io/psw/chapters/mathematical-writing.html#state-in-the-display-where-the-equation-holds), and [Write logical symbols as words in prose, and as symbols in displays](https://morrison-lab.github.io/psw/chapters/mathematical-writing.html#write-logical-symbols-as-words)
- **Notation:** [Parenthesizing to show precedence](https://morrison-lab.github.io/psw/chapters/notation.html#parenthesizing-to-show-precedence), [Choosing delimiters and scripts](https://morrison-lab.github.io/psw/chapters/notation.html#choosing-delimiters-and-scripts), and [Avoiding double inequalities](https://morrison-lab.github.io/psw/chapters/notation.html#avoiding-double-inequalities)
- **Prose about a formula:** [Functions and their values](https://morrison-lab.github.io/psw/chapters/functions-variables.html#functions-and-their-values)
- **Teaching material:** [Presenting a derivation: exercise, solution, theorem, proof](https://morrison-lab.github.io/psw/chapters/defining-terms.html#presenting-a-derivation-exercise-solution-theorem-proof)

Read the sections that bear on the math before you write or review it.
This file holds only what an agent needs in addition:
how far to decompose an equation, how to decide between display and inline, what a reviewer checks and reports, and which checks run.

## Writing: don't skip steps

A reader should get from one line to the next by checking a single mechanical operation, never by re-deriving an omitted one.
psw lists the combined steps that read as one idea, such as "cancel", or the derivative of a sum together with the chain rule.
Check each displayed line against [that list](https://morrison-lab.github.io/psw/chapters/derivations.html#one-operation-per-step).

- **Do:** give each displayed line one operation and its own justification, and prove a fact the step relies on in its own block or exercise before citing it.
- **Don't:** label a line with one justification that names a rule while the line also applies a second rule or a substitution, as sds#54's first OLS solutions did ("(inner derivative is $-1$)" over a line that also factored and summed).

### Give every step a reason

The justification that each displayed line needs is written beside it, the first equality included:
a definition, a named result, an assumption, or the operation.
psw asks for [a justification on each line](https://morrison-lab.github.io/psw/chapters/derivations.html#one-operation-per-step),
and names the two kinds of line that need none.
Any other line with nothing beside it hides a skipped step, because nobody had to say what the step was.

- **Do:** write "LOTUS" beside the line that turns $\Exp[f(X)]$ into a sum.
- **Don't:** go from "the definition of cross-entropy" straight to that sum, with nothing beside the line.

When the sentence before the display says "from the definition", the first right-hand side is the definition's own form
([Label a step that applies a definition, and link the definition](#label-a-step-that-applies-a-definition-and-link-the-definition)).
(Ezra, 2026-12-25, on a pds solution that began at the sum:
"should [the solution] cite [the theorem for discrete variables]?"
[gha#2923](https://github.com/Morrison-Lab/gha/issues/2923) tracks a check.)

### Say in the display where it holds, with quantifier symbols

psw's [State in the display where the equation holds](https://morrison-lab.github.io/psw/chapters/mathematical-writing.html#state-in-the-display-where-the-equation-holds) section says which displays need their values.
Write the quantifier there as a symbol, $\forall$ or $\exists$, through the shared macros (`\all`), and keep the words for running prose.
(Ezra, 2026-12-25: "should display equations [...] include their domain limitations", "let's revise psw to prefer quantifier symbols in display equations?")

- **Do:** end the display with `\quad \all x \in (a, b)`.
- **Don't:** display the bare equation and leave "for $x$ in $(a, b)$" to the next sentence.

### Label a step in words; cite an equation in the prose

Quarto resolves an `@id` crossref only in prose, never inside math.
A crossref written inside `\text{}` in a display, such as `\text{(@eq-lda-mahalanobis-sq and the definition of $\deviationv_k$)}`, renders as the literal text "@eq-...".
Write the justification of each step in words,
such as `\text{(definitions of $\mahal_k$ and $\deviationv_k$)}`,
and cite the equation with `@eq-...` in the sentence around the display.
A definition or a result div has a page address.
When the reason is one of those, [link it inside the math](https://morrison-lab.github.io/psw/chapters/derivations.html#link-each-reason-inside-the-math) with `\href{url}{\text{...}}`.

- **Do:** label a derivation step in words inside `\text{}`, and cite the equation with `@eq-...` in the surrounding prose.
- **Don't:** put `@id` inside math, even when a reviewer suggests it.
  On [lds#3144](https://github.com/Morrison-Lab/lds/pull/3144) (2026-11-24) an automated reviewer suggested exactly that label, and a local render showed the literal "@eq-..." text.

## Reviewing: name the gap, don't just flag it

[`fact-check-prose.md`](fact-check-prose.md)'s document-internal-reasoning
check already covers whether each *stated* step is valid (verifying it
follows from the last, checking dimensions/units, checking edge cases). This
fragment is about a different failure mode: a step that isn't stated at
all --- the derivation jumps from one line to a non-adjacent one.

When a derivation skips a step:

1. **Point to the exact gap** --- the last line before the jump and the
   first line after it, not just "this derivation skips steps" in general.
2. **Name the missing operation** --- what specific move closes the gap
   (which distribution, cancellation, substitution, identity, or
   assumption). Don't leave it to the author to guess what you think is
   missing.
3. **Draft the missing line(s)** where feasible, so the author can drop them
   in directly rather than re-deriving the gap themselves --- the same
   spirit as proposing a concrete fix rather than only naming a problem
   (see [`challenge-unnecessary-complexity.md`](../workflow/challenge-unnecessary-complexity.md)'s
   "propose the fix, don't just name the issue" pattern).

A derivation with a plausible-looking but unstated jump is exactly the kind
of gap a reader skims past --- the same reason
[`challenge-ambiguous-terminology.md`](../workflow/challenge-ambiguous-terminology.md)
warns against accepting a plausible reading at face value instead of
verifying it.

### Reviewing: audit the whole derivation, not only the symbol asked about

When someone asks about one symbol in an equation,
read the whole result and its proof before you answer.
For every expectation, variance or probability, check three things:

- what is random and what is fixed;
- what the operator conditions on, and whether the statement says so;
- whether each definition that the statement links,
  such as an expected prediction error or a risk,
  treats the same quantities as random.

Then check that each step takes only constants out of the operator,
and that each vanishing cross term cites the independence or zero mean that kills it.

- **Do:** answer the symbol question, and also report any step that takes a random quantity out of an expectation,
  or any conditioning that the statement leaves unstated.
- **Don't:** check only the notation of the symbol you were asked about and call the equation fine.

Case: on 2026-11-17 Ezra asked whether a term in an lds error decomposition
should be $\hat\mu$ rather than $\hat y$
([lds#2763](https://github.com/Morrison-Lab/lds/issues/2763)).
The first answer checked only the notation.
Ezra then pointed to the proof, which takes $(\hat y - \mu(x))^2$ out of an expectation
that the linked definition averages over training sets, where $\hat y$ is random.
No hook can catch this,
because whether a quantity is random under an operator depends on what it means,
not on a pattern in the text.

## Keep each equation simple: decompose its internal structure

The rules above govern what happens *between* two displayed lines.
This one governs what is packed *inside* one of them.
It applies to every displayed equation, a standalone definition included.

When an equation's operator takes a compound expression as its operand, a
reader has to parse two structures at once: the outer relation, and whatever
is nested inside it.
Give the inner structure its own name, and state the outer relation in terms
of that name.
Introducing extra notation is the mechanism rather than a cost to work
around, because the goal is a simple equation and not a short one.

### Worked example, in three states

A cluster's score contribution, written as one equation that inlines the
per-observation score:

```latex
$$U_c = \sum_{i \in c} \nabla_\lambda \log \dens(Y_i \mid \lambda)$$
```

Decomposed once, by naming the per-observation score:

```latex
$$
\begin{aligned}
U_i &= \nabla_\lambda \log \dens(Y_i \mid \lambda)
\\
U_c &= \sum_{i \in c} U_i
\end{aligned}
$$
```

Decomposed again, by naming the per-observation log-likelihood that was still
nested inside the gradient:

```latex
$$
\begin{aligned}
\llik_i(\lambda) &= \log \dens(Y_i \mid \lambda)
\\
U_i &= \nabla_\lambda \llik_i(\lambda)
\\
U_c &= \sum_{i \in c} U_i
\end{aligned}
$$
```

Each line of the third state performs exactly one operation: a log, a
gradient, a sum.

### The rule reapplies to its own output

The second state above is the near-miss worth naming, because it is visibly
better than the first and therefore reads as finished.
It is not.
$U_i$'s own definition still nests a log inside a gradient, which is the same
defect the first decomposition was made to remove, one level down.

So decomposition is recursive rather than a single split.
After naming an intermediate, ask the original question again about that
intermediate's own definition, and keep asking until each line carries one
operation.
Stopping at the first split is the failure mode, and it is a comfortable one:
the diff already shows a clear improvement, so nothing about it prompts
another look.

### Where to stop: a quantity the reader already accepts

The recursion above says to keep going, so it needs a floor, and "until each
line carries one operation" is not one.
A density can always be unfolded further into whatever constructed it.

Stop at the level where an expression names a **modeled quantity the reader
already accepts** --- usually a density, sometimes a moment, sometimes a data
summary.
Operationally: keep naming intermediates until the next unfolding would
replace an accepted quantity with internal construction the reader does not
need at this point.

That is what settled the worked example.
$\Lik_i$ was the right floor not because densities are primitive, but because
by that point in the document the reader has already accepted the
marginal-likelihood proposition and should not have to re-open it.
This is a different question from whether a given name is *cheap* --- whether
it is reusable, and consistent with notation the document already uses.
Cheapness decides what a name costs to introduce; the floor decides *how far
down to go*, which is the question the recursion actually raises.

#### Why the floor is not simply "a single probability expression"

In likelihood-based work, decompositions usually do terminate at a single
probability expression, and that is a serviceable heuristic.
It is worth knowing why it is only a heuristic, because the three ways it
fails are the three ways this rule gets misapplied.

1. **Operators are atomic too, and are not probability expressions.**
   The irreducible pieces of the worked example include $\nabla_\lambda$,
   $\log$, $\sum$, $\prod$, and $\int$, each as non-decomposable as the
   density they act on.
   Atomicity splits into objects and operations, and only the first family is
   probabilistic.
2. **Moment expressions are a parallel family of atoms, not derived ones.**
   Expectation can be taken as primitive with the density derived, and whole
   methods deliberately stop at the moment level and never descend to a
   density: method of moments, GEE, quantile regression, the empirical CDF.
   The sandwich estimator in the worked example is itself an instance ---
   its justification is $E[UU^\top]$ against $-E[H]$, and its selling point
   is remaining valid when the probability model is not correctly specified.
3. **Atomicity is relative to the exposition, not intrinsic to the
   expression.**
   In the same vignette, $\dens(Y_i \mid \lambda)$ is atomic in the
   sandwich-variance section and *composite* one section earlier, where it
   unfolds into an integral over the continuous part plus a never-infected
   term.
   Nothing about the symbol changed; the level of the argument did.

The third is the load-bearing one, and it is what makes this a test rather
than a list of primitive kinds.
You are not looking for an intrinsically irreducible object.
You are looking for the level at which *this* reader, at *this* point in the
argument, should stop unfolding --- which is why the same expression can be a
floor in one section and the thing to decompose in the next.

### Apply it at document scope, not one equation at a time

The recursion above is still local: it fixes the equation in front of you.
Applying the principle thoroughly asks a wider question --- where does this
concept *first* enter the document?
Introduce the name there, so every later section consumes it instead of
rebuilding what it stands for.

In the same document that meant defining a participant's own likelihood and
log-likelihood once, in the proposition where the index $i$ first appears, as
the per-observation mirror of the document's existing full-sample $\Lik$ and
$\llik$:

```latex
$$
\begin{aligned}
\Lik_i(\lambda) &= \dens(Y = y_i)
\\
\llik_i(\lambda) &= \logf{\Lik_i(\lambda)}
\end{aligned}
$$
```

Three later sections then use those names rather than restating what they
stand for:

```latex
\Lik(\lambda) = \prod_{i=1}^n \Lik_i(\lambda)
\llik(\lambda) = \logf{\prod_{i=1}^n \Lik_i(\lambda)} = \sum_{i=1}^n \llik_i(\lambda)
U_i = \nabla_\lambda \llik_i(\lambda), \qquad U_c = \sum_{i \in c} U_i
```

The difference from the states above is scope rather than depth.
Decomposing an equation where it stands is a tidy-up.
Naming the concept where it first enters is a convention the rest of the
document can rely on, and it is what lets a construction repeated across
sections become visible as redundancy.

### What the decomposition buys

Four specific gains.
Naming them is what makes the rule checkable rather than a matter of taste,
and the first three double as the test for when *not* to apply it.
The fourth arrives only once the naming is thorough in the sense just
described, and it is the strongest argument for the rule.

1. **The named intermediate becomes independently referenceable.**
   Surrounding prose can now say something about $U_i$ by name --- that it is
   the quantity the estimating equation sets to zero, that it is what is
   assumed independent across clusters --- without restating the gradient
   each time.
2. **The structure becomes visible at a glance.**
   The line defining $U_c$ says that it is a sum over its cluster, and says
   nothing else.
   In the inlined form that fact is buried inside a summand.
3. **Each line can be checked on its own.**
   A reader verifying the per-observation score never has to hold the cluster
   summation in mind, and a reader verifying the summation never has to
   re-read the gradient.
4. **Redundancy that was invisible becomes visible.**
   Once the participant likelihood had a name, the same integral turned out
   to have been written out in three separate sections.
   Naming it collapsed those to one definition and three references.

That fourth gain makes this a DRY check for mathematical prose, not only a
readability preference.
While a concept is inlined it can be silently duplicated, because there is no
symbol whose repetition would give the duplication away, and each copy looks
necessary where it sits.
[`challenge-redundant-content.md`](../workflow/challenge-redundant-content.md)
is the general form; what is specific to math is that the duplication is
*undetectable* until the decomposition surfaces it.

The prose improves for the same reason.
Once the notation stopped carrying the concept's internal structure, the
point that structure had been making --- that each term is the log of an
integral, so the derivative does not come out cleanly --- moved into the
sentence, where it reads better than it did inside an equation.

### When not to decompose

Every named intermediate is another symbol a reader has to carry, so the rule
has a real cost and a real limit.

A name earns itself when it buys at least one of the first three gains above.
It does not when the expression is already self-contained and shallow, or
when the expression is not a coherent concept and its name is used exactly once and never referred to again --- there the
decomposition enlarges the reader's working set and returns nothing.
Splitting a simple equation in two to satisfy a rule is the failure this
limit exists to prevent.

The cost also depends on the name, so choose one the document's existing
notation already implies.
A symbol that slots into an established pattern is close to free, because a
reader who knows the pattern can read it without being taught anything.
In the example above, `\llik` already denoted the full-sample log-likelihood
in the document being edited, so `\llik_i` reads immediately as its
per-observation piece, and summing over $i$ recovers the whole.
The cheapest names of all are a *mirror pair*: `\Lik_i` and `\llik_i` cost a
reader nothing beyond the subscript, because `\Lik` and `\llik` were already
the document's full-sample versions of exactly those quantities.
A symbol invented for one equation and used nowhere else is the expensive
kind, and it is the kind most likely to fail the earns-itself test above ---
so reusability and consistency are what make a name cheap, not brevity.

A name that survives into a later section has settled the question on its
own.
Reuse across sections is gain 4 arriving, so a name consumed downstream needs
no further justification, and the earns-itself test is really a test on names
that stay local.

Note also what this is not.
[`use-math-macros`](../../skills/use-math-macros/SKILL.md) condenses the
*symbols* an expression is written with; this rule reduces the *structure* it
is built from.
Macroizing a dense equation makes it shorter on the page while leaving its
nesting depth untouched, so it is not a substitute for decomposing it.

A name introduced this way is new notation, so it carries notation's usual
obligations: define it where a reader meets it first, per
[`definition-crossrefs.md`](definition-crossrefs.md), and give it a formal
construct rather than only prose when it is doing definitional work, per
[`informal-definitions.md`](informal-definitions.md).

### The same principle, one medium over

This is [`avoid-nesting.md`](../coding/avoid-nesting.md)'s named-intermediate
rule applied to mathematical notation rather than to code.
That fragment prefers a named intermediate variable over `f(g(h(x)))`, on the
grounds that naming each step makes the flow read top-to-bottom and leaves
the intermediate values inspectable --- gains 2 and 3 above, in a different
medium.

The parallel runs to the shape of both fragments, not just their advice.
Each covers a within-one-expression axis and a between-steps axis, and
`avoid-nesting.md`'s "prefer more, simpler steps over fewer, denser ones" is
the counterpart of the skipped-step rule at the top of this file.

### Do and don't

- **Do:** pull a compound sub-expression out into its own named symbol, and
  write the outer equation in terms of that symbol.
- **Do:** reapply the rule to the intermediate you just named, and keep going
  until each line carries one operation.
- **Do:** stop at the level where an expression names a modeled quantity the
  reader already accepts at that point in the argument.
- **Do:** introduce the name where the concept first enters the document, not
  where you happened to notice the dense equation, so later sections consume
  it instead of rebuilding it.
- **Do:** pick a name the document's existing notation already implies, so a
  reader needs no introduction to it.
- **Do:** before finishing any definition, theorem or proof, scan it for a sub-expression written out two or more times, or a conceptually coherent chunk even if it appears once (the prediction error, fitted minus outcome;
  the loss of a prediction on one observation);
  name it, give it a macro, and use the macro everywhere.
  Add the macro to `Morrison-Lab/macros` with an `interpretations.tsv` row, never as a local macro.
  (Directive from Ezra, 2026-10-16: "always try to make each expression as concise as possible, especially by using additional notation to represent conceptually coherent chunks of an expression ...
  The more we can reduce clutter in expressions, the easier they are to read.")
- **Do:** check a proposed name against the first three gains above, and drop it
  when it buys none of them.
- **Don't:** unfold past that floor into internal construction the reader has
  already been asked to accept --- and don't decide the floor from the kind
  of expression, since the same expression can be a floor in one section and
  composite in the next.
- **Don't:** stop at the first decomposition because it is plainly better
  than what you started with --- that is the state that most reads as
  finished while still nesting.
- **Don't:** inline a structure that the surrounding prose then has to
  describe in words, because it has no name to refer to.
- **Don't:** split a self-contained expression, or introduce a
  used-once-never-referenced name, merely to have decomposed something.
  A conceptually coherent chunk is not such a case:
  psw's [Making expressions concise](https://morrison-lab.github.io/psw/chapters/notation.html#making-expressions-concise) section names it even when it appears once.

### In review

Flag a displayed equation whose operand is itself a compound expression,
where naming that operand would buy one of the first three gains.
Give it the weight of the other prose-review findings, raised as a suggestion
rather than a blocker.
Propose the decomposed form in the finding rather than only observing that
the equation is dense, per the drafting step in "Reviewing: name the gap"
above.
Flag a partial decomposition too: a diff that names one intermediate and
leaves that intermediate's own definition nesting, which is the second state
above.
Read a decomposition's last line as the place to look, since that is where
the remaining structure collects.
Flag the opposite as well: a named intermediate used once and never
referenced has spent a symbol and bought nothing.

The highest-value finding is the document-scope one, and it is the only one
that needs more than the diff to see.
When a diff names a concept, grep the rest of the document for the expression
that concept replaced --- an unnamed concept is duplicated silently, so the
copies are found by searching, never by reading the diff.
A diff that decomposes one equation while two other sections still spell the
same object out has taken the tidy-up and left the DRY gain on the table.

Flag over-decomposition on the same terms: a diff that unfolds a quantity the
surrounding argument had already established is making the reader re-open a
settled point.
Judge that against where the document is, not against the kind of expression,
and say which earlier result the reader is being sent back to.

(Three directives from the user, 2026-08-09.
First: "try keep each equation simple, by decomposing out complicated
internal structures using extra notation.
for example, in
<https://ucd-serg.github.io/serocalculator/pr-preview/pr-654/vignettes/methodology.html#eq-anchor-22>,
why not define U_i as the score contribution of observation i, and then write
the score contribution of cluster u as a the sum of the U_i's for i \in c?"
Then, on the result: "note that you should apply the same principle to the
definition of U_i; the log-likelihood of observation i should get its own
notation (something like \llik_i) to make U_i's definition simpler."
Then, on that result in turn: "go even further: $\Lik_i \eqdef p(Y_i \mid
\lambda)$ and $\llik_i \eqdef \logf{\Lik_i}$.
apply the principle thoroughly."
All three quoted verbatim, typo included; that URL is a PR-preview build and
will stop resolving once the PR closes.

Applied in `UCD-SERG/serocalculator#654`.
The recursion point is the second directive's, and it is why this fragment
treats the one-split version as a near-miss rather than as the fix.
The document-scope point and gain 4 are the third's: applying it thoroughly
moved the definitions out of the sandwich-variance section entirely and into
`@prp-full-sample-likelihood`, where the index $i$ first enters
(`vignettes/methodology.qmd:791-801`), after which three separate sections
consumed the names instead of restating the integral --- the full-sample
product at :807, the numerical-MLE log at :829-834, and the score
contributions in the cluster-robust section.
The prose gain is visible at :836, where "each $\llik_i$ is the log of an
integral, so the derivative of this sum doesn't come out cleanly" now says in
a sentence what had been buried in the notation.

Both `\Lik` and `\llik` were already the vignette's own notation before this
change --- it defines `$\Lik(\lambda) \eqdef \dens(\text{data} \mid
\lambda)$` at :472 and `$\llik(\lambda) \eqdef \logf{\Lik(\lambda)}$` at
:474 --- which is what made `\Lik_i` and `\llik_i` a cheap mirror pair rather
than two new symbols to learn.

The stopping rule came out of a follow-up exchange on the same example, from
the question of whether the atoms of statistical notation are essentially
always single probability expressions, and the user approved encoding the
answer.
It is stated here as a test rather than as a taxonomy because complication 3 is real and checkable in this very document: `@prp-marginal-likelihood` at :746 unfolds `$\dens(Y=y)$` into `$\int_0^a \dens(Y=y\mid T=t)\,\lambda\expf{-\lambda t}\,dt$` plus a never-infected term, so the expression that is the floor in the sandwich-variance section is composite two propositions earlier.)

## Choose display or inline, deliberately

psw's [Display and number the formulas that matter](https://morrison-lab.github.io/psw/chapters/mathematical-writing.html#display-and-number-the-formulas-that-matter) section says which formulas get a display.
This section is about making that decision on purpose, for every line of math.
Left unasked, the question is usually settled by accident.

The failure here is not choosing wrong.
It is never posing the question.
An equation's form gets inherited from whatever neighbouring equation the author copied it from, so the new equation is correct, it renders, and nothing about it looks unfinished --- which is exactly why it survives self-review.
Ask the question at write time and again at edit time, for every equation you touch: does this want to be display, or inline?

**Display marks an equation the reader will return to.**
An equation the surrounding prose cites again later, or that carries the step the section's argument turns on, is display --- set apart from the running text and, wherever the format supports it, labeled so a later mention can point back to it rather than restate it (Quarto's `{#eq-...}` div, a LaTeX `\label{}` inside an `equation` environment).
A named quantity that is never cited again does not automatically earn this: the test is whether the *argument* returns to it, not merely whether it happens to have a name.

**Inline marks an equation that is a grammatical constituent of its own sentence.**
"the density $f(t)$ is decreasing on $(0, a)$" reads as one sentence with a symbol standing in for a noun phrase;
setting $f(t)$ on its own display line breaks that sentence in two for no reason the reader can find, and running prose directly into a display line on either side is the specific defect that neighbour-copying habit produces.
If removing the equation and reading the sentence aloud with a plain noun phrase in its place still parses, the equation belongs inline.

**A definition or a result states its formula as a display equation.**
Every technical definition and every theorem, corollary or lemma gets
a prose sentence saying what it means *and* its formula displayed inside the same block,
built from terms already defined;
a formula left inline in the sentence is easy to miss and cannot be labeled.
A purely descriptive definition with no formula (a kind of plot, a kind of variable) stays prose.

**Two equations meant to be compared must be given the same form as each other.**
A reader can weigh two expressions side by side only when both are shown at the same scale and in the same position relative to the surrounding text --- both inline, or both display, never one of each.
Mismatched form silently withdraws the comparison the passage is asking the reader to make, even when each individual equation renders correctly on its own.

### The mechanics are format-specific; the question is not

The decision is the same question on every authoring surface this corpus touches, only the syntax differs:

- **Quarto/LaTeX**: `$...$` for inline, `$$...$$` or an `equation`/`align` environment for display --- and in Quarto specifically, display is also what makes an equation crossreferenceable at all (`{#eq-...}`), so choosing inline for an equation the prose later needs to cite forecloses that citation before it is written.
- **Word/OOXML**: `<m:oMath>` in a normal run for inline, `<m:oMathPara>` wrapping the `<m:oMath>` for display.
  The two are structurally distinct elements rather than a style applied to one element, so converting between them means moving the equation into (or out of) the paragraph-level wrapper, not toggling an attribute.
  `m:oMathPara` does not claim its own line by itself: two separate `w:br` elements do that work, one immediately before it and one as the last child inside `m:oMath`, and either can be missing on its own --- see [`memories/office-open-xml.md`](../../memories/office-open-xml.md)'s "`m:oMathPara` does not claim its own line" section for the exact shape and why that gap looks like a display/inline mistake without being one.

### Do and don't: display versus inline

- **Do:** ask "display or inline?" explicitly for every equation you author or edit, rather than copying the form of the nearest neighbouring equation.
- **Do:** make an equation display, and label it, when the prose returns to it or when it carries the step the argument is making.
- **Do:** make an equation inline when it is a grammatical constituent of the sentence around it --- test this by reading the sentence aloud with the equation replaced by a plain noun phrase.
- **Do:** give two equations meant to be compared the same form and scale as each other.
- **Do:** display the formula of every definition and result (theorem, corollary, lemma) inside its own block, next to its prose statement.
- **Don't:** let a fresh equation's form default to whatever markup the equation before it happened to use.
- **Don't:** treat "it renders correctly" as evidence the display/inline choice was made deliberately --- a correct render is fully compatible with the form having never been decided at all.
- **Don't:** compare two equations set at different scales and expect the reader to do the normalizing.
- **Don't:** leave a definition's or result's formula inline in its sentence, where it is easy to miss and cannot be labeled.

### In review: display versus inline

A display equation running directly into the sentence that introduces it, with no separating punctuation or paragraph break, is a symptom rather than a diagnosis, and that symptom is ambiguous between two causes with opposite remedies.
Either the display/inline choice was wrong and the equation should be inline, or the choice was right and the display mechanics are incomplete --- in Quarto/LaTeX a missing blank line around `$$...$$`, in Word/OOXML a missing `w:br` (see the Word/OOXML bullet above).
**Check the underlying markup before changing anything.**
Converting a correctly-display equation to inline because it looks glued to its introducing sentence removes the display form the argument actually needed, and does not fix the missing break that caused the symptom.

Flag the inverse too --- an equation the prose cites again later, written inline with no way to reference it.
Flag a definition or result whose formula appears only inline, or only in its proof.
And flag a pair of compared equations set at different scales, since that finding is invisible on the diff of either equation alone;
it shows only once both are read together.

(Directive from the user, 2026-09-09: "let's make a cai policy: every time you write or edit an equation, ask yourself if it should be a display equation or inline".
A Word manuscript supplement authored three new equations in one section that session, each correctly authored as display, and each rendering ran directly into the sentence introducing it because the equation's `m:oMathPara` was missing one or both of the surrounding `w:br` breaks described above --- the display/inline choice itself was right throughout.
A checker written afterward --- per file, counting display equations examined and how many missing-break findings each had on either side --- ran first as a negative control over the three untouched original documents, examining 14 display equations in the supplement, 13 in the response letter and none in the manuscript, and finding nothing in any of them.
On the supplement's working build it then found 7 missing-break findings across 5 defective equations, and 0 after repair, with the repair keeping all five equations display and adding the missing breaks.
The finding count and the equation count differ because a single equation can be missing a break on either side or both: three of the five were missing only one side, two were missing both, which is 1 + 1 + 1 + 2 + 2 = 7.
Two of the five defective equations sat in a different section from the three the author knew about, and neither the author nor the user had noticed those two: the defect carries no text of its own, so a build check that only compares accepted versus rejected text was blind to the defect by construction.)

## Parenthesize to make operator precedence explicit

This section is the agent's writer and reviewer instruction for psw's [Parenthesizing to show precedence](https://morrison-lab.github.io/psw/chapters/notation.html#parenthesizing-to-show-precedence) (Ezra, 2026-11-19: "let's make a habit of using parentheses to clarify operator precedence").

- **Do:** write `\set{x : (x \in A) \lor (x \in B)}` and `(x > 0) \Rightarrow (x^2 > 0)`.
- **Don't:** write `\set{x : x \in A \lor x \in B}`,
  even on a note sheet or in a solution where the meaning seems obvious.
- **Reviewer:** in a math diff, flag each relation without parentheses beside a logical connective,
  each mix of connectives without them, and each repeated implication or biconditional without them,
  quoting the expression and its parenthesized form.

The deterministic half is gha's
[`check-precedence-parens`](https://github.com/Morrison-Lab/gha/tree/main/check-precedence-parens),
which fails a pull request adding any of those forms.
Its whole-tree count on 2026-11-19 was 24 lines in mcs, 52 in mcsg, and 7 in csci201;
per the no-sweeps rule, existing lines change only when they are edited anyway or when Ezra says "sweep".
A line that shows an ungrouped form on purpose carries `<!-- check-precedence-parens: allow -->`.

## Write an observation index as a plain subscript

A subscript holds an index and parentheses hold a function's input
(Ezra, 2026-11-29: "why don't we write y_i and yhat_i instead of y(i) etc").
The style rule is the "Scripts" list on psw's
[Delimiters and scripts](https://morrison-lab.github.io/psw/chapters/notation.html#choosing-delimiters-and-scripts),
and the macros repository's `notation-choices.qmd` ("Subscripts and parentheses");
this section is the agent's writer and reviewer instruction for it.

- **Do:** write observation i's outcome as `\outvari` (`y_i`), its prediction as `\hat{y}_i`,
  and a fitted function at observation i's input as `\hat{y}(x_i)`.
- **Don't:** write `\outvar_{(i)}`, `y(i)`, `\hat{y}(i)`, or an f form such as `\modmemf{i}` for observation i.
  `y_{(i)}` prints the ith order statistic, and `y(i)` reads as y applied to the number i.
- **Reviewer:** flag each parenthesized index in a math diff.
  Quote the expression and its subscripted form.

The deterministic half is gha's
[`check-index-parens`](https://github.com/Morrison-Lab/gha/tree/main/check-index-parens),
which fails a pull request adding any of those forms.
Its whole-tree count on 2026-11-29 was 561 lines in lds, every one the old observation convention,
18 in sds (order statistics and jackknife deletions), and 1 in psw (the rule's own counterexample);
per the no-sweeps rule, existing lines change only when they are edited anyway or when Ezra says "sweep".
A genuine order statistic or leave-one-out deletion carries
`<!-- check-index-parens: allow: <reason> -->`.

## Write the integers that start at 0 or 1, never the natural numbers

Sources disagree about whether the natural numbers include 0: ISO 80000-2 includes it, and many analysis and number-theory texts start at 1 (Ezra, 2026-12-01, approving "always specify" for ℕ and ℤ).
The convention and the forms other sources use are in the macros repository's `notation-choices.qmd` ("The nonnegative and positive integers");
this section is the agent's writer and reviewer instruction for it.

- **Do:** write the nonnegative integers as `\nonnegints` (prints ℤ≥0) and the positive integers as `\posints` (prints ℤ>0).
  The integers themselves, `\bbZ`, need no qualifier.
- **Don't:** write ℕ in any form (`\mathbb{N}`, `\Nat`, `\bbN`, `\N`, `ℕ`), with or without a script such as `\mathbb{N}_0`, `\mathbb{N}_1`, `\mathbb{N}^{*}` or `\mathbb{N}^+`.
  Don't write `\mathbb{Z}^+` or `\mathbb{Z}_+` either: sources disagree about whether those hold 0, too.
  Don't spell out `\mathbb{Z}_{\geq 0}` by hand where the macro names it.
- **Reviewer:** flag each ℕ and each ℤ with a `+` script in a math diff, quoting the expression and its replacement.
  When the text does not say which set it means, check what its statements need, such as a division by n or a sum starting at 0, and ask if that does not settle it.

The deterministic half is gha's [`check-number-sets`](https://github.com/Morrison-Lab/gha/tree/main/check-number-sets), which fails a pull request adding any of those forms.
Per the no-sweeps rule, existing lines change only when they are edited anyway or when Ezra says "sweep".
A line that names ℕ on purpose, such as a sentence that compares notations, carries `<!-- check-number-sets: allow: <reason> -->`.

## Write a set of reals given by inequalities on one variable as an interval

A set such as `{x : a <= x <= b}`, or the event in `Pr(a <= X <= b)`, is an interval, and an interval has its own notation (Ezra, 2026-12-14, asking for [pds#616](https://github.com/Morrison-Lab/pds/pull/616)'s display to use it).
psw's [Avoiding double inequalities](https://morrison-lab.github.io/psw/chapters/notation.html#avoiding-double-inequalities) section gives the reasons and the case of three different quantities.

- **Do:** write `\Prf{X \in \sb{a, b}}` for the closed interval and `\paren{a, b}` for an open one, built from the shared `\sb` and `\paren` macros.
- **Don't:** write a two-sided chain such as `a \le X \le b` inside a probability, or a set-builder set whose condition is only inequalities on one variable, such as `\set{x : x > 0}`.
  A one-sided event such as `\Pr(X \le x)` is the distribution function's own form and stays.
  A condition on several variables, such as `0 \le a \le b \le 1`, is not a set of reals and stays.
- **Reviewer:** flag each such chain or set in a math diff, quoting it and the interval that replaces it.

The deterministic half is the interval rule in `scripts/lib/raw_math.py`, which `hooks/warn-raw-math-notation.py` applies as a file is written and `scripts/check-raw-math.py` applies to a tree.
It warns and does not block, because a chain can be deliberate, such as a sentence comparing notations.
Per the no-sweeps rule, existing lines change only when they are edited anyway or when Ezra says "sweep".
The macros repository has no macro for a half-open interval yet, so a half-open set stays in set-builder notation until one exists.

## Define every notation before you use it

A symbol or notation form is a technical term written in math.
It needs a definition the reader has already met, just as a word does.
AGENTS.md states the rule for words in its [definitions section](../../AGENTS.md#define-technical-terms-never-dodge-them).
Morrison-Lab/pds wrote `\Pr(X \in dx)` in its definition of expectation and four other places without ever saying what `dx` stands for, and every check and review passed it (Ezra, 2026-12-11: "how did the checks and reviews miss this?").
The term checks read words, not symbols, and the first use sat on the right of `\eqdef`, where it looked like part of a definition.

- **Do:** introduce each new notation where it first appears, by putting it left of `\eqdef` in a definition, in a `.notation` div or the site's notation page, or in a sentence that says "we write ... for ...".
  Where the definition lives on an earlier site, link it there.
- **Don't:** use a notation on the right of `\eqdef`, or in a theorem, as though the reader already knows it, because the definition it sits in does not define it.
- **Reviewer:** for each symbol or notation form a math diff adds, find where the reader first meets its meaning.
  Quote the use and name the definition, or report it as undefined.

The deterministic half is gha's [`check-undefined-notation`](https://github.com/Morrison-Lab/gha/tree/main/check-undefined-notation), which fails a pull request adding a use of a listed form (such as `X \in dx` or `\mu(dx)`) that no file introduces.
Its list of forms is a ratchet: a form a review finds undefined joins it.
Per the no-sweeps rule, existing uses change only when they are edited anyway or when Ezra says "sweep".

## Teaching material: exercise, solution, theorem, proof

psw's [Presenting a derivation](https://morrison-lab.github.io/psw/chapters/defining-terms.html#presenting-a-derivation-exercise-solution-theorem-proof) section gives the order of the blocks, with one exercise per step and one result per theorem block.
psw's [Pair each exercise with its solution](https://morrison-lab.github.io/psw/chapters/exercises.html#pair-each-exercise-with-its-solution) section says when a proof is complete.

- **Do:** make the proof complete:
  it derives the result step by step, or cites result divs stated earlier (`@thm-`, `@lem-`).
  When one solution just before the theorem derives this same result, the proof may say only "By `@sol-foo`."
- **Do:** split a theorem, corollary, or lemma block whose statement joins two results with a semicolon or a `\qquad`.
- **Don't:** state a theorem and derive it in one long proof block with no exercise before it,
  or write a proof that cites the exercises or strings several solutions together.
- **Don't:** state two results in one block because they share a setting.

## Keep a proof's main idea when you repair it, and keep the proof short

A proof rests on one idea, and the reader takes that idea away.
A repair that replaces the argument can drop the idea even when every new step is right.

- **Do:** before you restore or repair a proof, write down its main idea in one sentence.
  Then change only the step that fails.
- **Do:** tell the person why before you replace an idea that cannot be kept.
- **Do:** before you write any proof, state its idea in one sentence.
  Ask whether that sentence, with one displayed line, is already the proof.
  Add a step only when you can name the question of a reader that it answers
  ([`thorough-not-convoluted`](../principles/thorough-not-convoluted.md)).
  The steps that remain still follow [Writing: don't skip steps](#writing-dont-skip-steps).
- **Do:** when one lost piece of an old version turns up, compare the whole old section with the new one,
  and report what to bring back and what to leave out.
- **Don't:** restore a statement and write a different argument for it without saying so.
- **Don't:** wait for the next question to look for the next lost piece.

The case is the proof of the hazard formula in [rme#2080](https://github.com/Morrison-Lab/rme/pull/2080) (2026-12-29).
Its whole idea is a substitution: the event "$T = t$ and $T \ge t$" is the event "$T = t$".
One step applied that identity to a density, and the agent replaced the argument with a limit of probabilities, which was longer and never stated the idea.
Ezra asked "why aren't we using our old argument '(T=t &T>=t) equiv (T=t)'".
The next version wrapped the idea in a sum over two joint densities, and Ezra asked "why not just substitute the joint event for the equivalent single one".
Then came "what else should we rescue from the old version":
a full comparison found that the named theorem behind the subset step was missing too.

**Reviewer:** on a diff that replaces a proof or a section, follow the
[checklist section in `adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#a-replaced-proof-that-lost-its-idea).
No check enforces this rule, since no pattern can tell what a proof's idea is.

## Start from the side that simplifies

This section is the reviewer instruction for psw's [Start from the side that simplifies](https://morrison-lab.github.io/psw/chapters/defining-terms.html#start-from-the-side-that-simplifies) rule
(Ezra, 2026-12-02: "avoid steps that add and subtract the same term, which comes out of nowhere").

- **Do:** derive an equality from the side that a definition expands.
- **Don't:** add and subtract a term to reach an expression
  that starting from the other side would reach by simplifying.
- **Reviewer:** flag a step whose right-hand side holds `t - t` in one sum for a term `t` the line before lacks,
  whatever the justification calls it, including inside a square or expectation and across parentheses (`Y = mu + (Y - mu)`).
  A line that simplifies `mu + (Y - mu)` does not count, since the line before already holds `mu`.
  Multiplying out a product whose cross terms cancel adds nothing, so it does not count,
  and neither does expanding two definitions that share a term, such as an error minus a bias.

The deterministic half is gha's [`check-derivations`](https://github.com/Morrison-Lab/gha/tree/main/check-derivations),
which fails such a step in the displays a sidecar names, under any justification,
and gha's [`check-avoided-words`](https://github.com/Morrison-Lab/gha/tree/main/check-avoided-words),
which warns on "add and subtract", "adding and subtracting", "subtract and add", and "adding zero in the form"
on any added line of a page, in prose or a justification
([gha#2280](https://github.com/Morrison-Lab/gha/pull/2280), for gha#2279).
Per the no-sweeps rule, existing derivations change only when they are edited anyway or when Ezra says "sweep".

## Label a step that applies a definition, and link the definition

When a step replaces a quantity by what its definition says it is,
its justification reads "definition of <term>" and links the canonical definition of the term.
Link the definition in the notes repository that owns the term
(pds for a general probability term such as variance),
not an equation of the page you are editing:
a reader who sees "variance of a prediction" beside a page-local equation
cannot tell that the step is the definition of variance,
and may take it for a derived fact (Ezra, 2026-12-02, lds#3538,
"shouldn't the first step ... apply the definition of variance?").

- **Do:** label the first step of a variance derivation "definition of variance",
  and link it to the term's `#def-` div in pds.
- **Don't:** label it with a description of the quantity ("variance of a prediction"),
  or link a page-local display equation as if that were the definition.

Running prose follows the same rule: "by definition" names the definition and links it
(Ezra, 2026-12-25, on "By definition $G(0) = 0$" in mds#1052: "which definition?").
gha's [`check-step-reasons`](https://morrison-lab.github.io/gha/reference/check-step-reasons.html) flags one that names none.

- **Do:** write `By the definition of the [accumulation function](#def-accumulation-function), $G(0) = 0$.`
- **Don't:** write "By definition, $G(0) = 0$."

Apply the definition or result in the form the notes state it, too
(Ezra, 2026-12-02, lds#3538).
Read the form from the canonical definition's own display equation,
and copy its notation and macros.
The variance's definition writes a squared deviation inside an expectation,
so the first step writes that squared deviation as the definition does
and leaves its expansion to a later step,
rather than jumping straight to an expanded squared difference.
The same goes for any definition or result with a stated form:
state it as given, then manipulate it.

- **Do:** write the first step of a variance derivation with the squared deviation
  written as the definition of variance writes it,
  then expand it in the next step.
- **Don't:** write the expanded squared difference in the first step,
  which is the definition's form rewritten rather than the definition applied.

The check is filed as [lds#3581](https://github.com/Morrison-Lab/lds/issues/3581), and no checker enforces the rule until it merges.
It extends the derivation checker, built on gha's `check-derivations`,
to fail a step whose matched rule expands a definition but whose label lacks "definition",
and one whose line lacks the notation the definition's display equation uses.
Per the no-sweeps rule, existing steps change only when they are edited anyway or when Ezra says "sweep".

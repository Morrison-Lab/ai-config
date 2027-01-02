# Content rules for lecture notes

Rules from Ezra, starting 2026-10-16.
Each has a canonical prose rule in [`psw`](https://github.com/Morrison-Lab/psw/), possibly still in review.
This fragment only points agents to it.

## State the estimand

- **Do:** name what is being estimated or predicted.
  A prediction's estimand is the new observation's outcome, not its mean.
- **Don't:** leave the target implicit or swap the mean for the outcome.

Canonical rule: [psw#219](https://github.com/Morrison-Lab/psw/pull/219).
Tracked in [ai-config#4556](https://github.com/Morrison-Lab/ai-config/issues/4556).

## Link prerequisite definitions

- **Do:** link a prerequisite definition from its home site: math in mds, probability in pds, statistics in sds.
- **Don't:** restate a definition the prerequisite course already gives.

Canonical rule: [psw#214](https://github.com/Morrison-Lab/psw/pull/214).
Tracked in [ai-config#4563](https://github.com/Morrison-Lab/ai-config/issues/4563).

## Talk about the ideas, not the notes

- **Do:** write about the concepts themselves.
- **Don't:** refer to "the notes" or "this document" as the subject of a sentence.

Canonical rule: [psw#216](https://github.com/Morrison-Lab/psw/pull/216).
Tracked in [ai-config#4564](https://github.com/Morrison-Lab/ai-config/issues/4564).

## Qualify "mean" and "average" as population or sample

- **Do:** write "population mean" or "sample mean" (likewise "average"),
  and pMSE vs sMSE, pRMSE vs sRMSE, pMAE vs sMAE.
- **Don't:** write a bare "mean", "average", MSE, RMSE or MAE,
  unless it is completely clear from context.

Canonical rule: [psw#235](https://github.com/Morrison-Lab/psw/pull/235).
Tracked in [ai-config#4584](https://github.com/Morrison-Lab/ai-config/issues/4584).

## Include graphical methods in exploratory data analysis

- **Do:** pair the numerical summaries of an exploratory data analysis exercise or lab with plots:
  a histogram or boxplot for a distribution, a scatterplot or time plot for a trend or relationship.
- **Don't:** limit an exploratory data analysis to counts, means and correlations.

Ezra, 2026-11-04, on the logistic regression lab in lds.
No check for it exists yet, so this is a prose rule for now.
Canonical rule: [psw#478](https://github.com/Morrison-Lab/psw/pull/478).
Tracked in [ai-config#4938](https://github.com/Morrison-Lab/ai-config/issues/4938).

## Keep expository content out of labs

- **Do:** put every definition, theorem, lemma, proposition, corollary, remark,
  and explanation of a concept on the exposition page for its topic,
  and link to it from the lab step that uses it.
  When a lab needs a concept no exposition page covers,
  add it to an exposition page first.
- **Don't:** introduce a definition, a result, or an explanation in a lab page,
  or in a subfile a lab page includes.

Ezra, 2026-11-19, on psw:
labs should not introduce new expository content, such as definitions or theoretical results,
and all expository content belongs on the exposition pages.
In lds a lab page is `chapters/*-lab.qmd` or `chapters/linear-regression-auto.qmd`.
The gha check `check-lab-exposition`, proposed in [gha#2136](https://github.com/Morrison-Lab/gha/pull/2136),
fails a PR that adds a definition, result, or remark div to a lab page in a repository that runs it.
Until a repository runs it, a reviewer enforces the whole rule there.
A reviewer always enforces the rest, since no check can tell an explanation from an instruction.
Canonical rule: [psw#677](https://github.com/Morrison-Lab/psw/pull/677).

## Write parameters with Greek letters

- **Do:** write each parameter, a constant that picks out one member of a family
  (a model's coefficients, a distribution's mean and variance, a hyperplane's normal vector and offset),
  with a Greek letter through the shared macro for its role,
  such as `\vcoef` and `\intcoef` for a hyperplane.
- **Don't:** write a parameter with a Latin letter, such as $\vec{w}$ and $b$ for a hyperplane,
  or sweep existing pages for it unasked; fix the lines you are already editing.

Ezra, 2026-12-04, for every repository: "let's use greek for parameters in all our repos?"
The macros' notation choices already follow this convention, and their recorded exceptions, such as the noise, stand.
Canonical rule: [psw#779](https://github.com/Morrison-Lab/psw/pull/779).
A narrow check is proposed in [gha#2336](https://github.com/Morrison-Lab/gha/issues/2336);
until it exists, a reviewer enforces the rule, since deciding whether a symbol is a parameter needs judgment.

## Give every equation in a definition a left-hand side

- **Do:** put the defined symbol on the left of each display in a definition div,
  such as `\obsloss{\iobs} = H(\vp_{\iobs}, \vq_{\iobs})` for a per-observation loss.
- **Don't:** display only the definitional expression, such as a bare `H(\vp_{\iobs}, \vq_{\iobs})`,
  which leaves the defined term with no symbol.

Ezra, 2026-12-19, on the cross-entropy loss definition in lds, chosen on a decision card:
"Yes, rule plus a blocking check".
gha's `check-definition-equations` fails a touched definition display with no relation symbol,
from [gha#2536](https://github.com/Morrison-Lab/gha/pull/2536).
Canonical rule: [psw#859](https://github.com/Morrison-Lab/psw/pull/859).
Tracked in [ai-config#6948](https://github.com/Morrison-Lab/ai-config/issues/6948).

The rule covers a table's "Definition" column too.
A row of sds's table of error terms gave the prediction error only as `\fitted_\iobs - \outvar_\iobs`,
and no check read it, because the check read only definition divs
(Ezra, 2026-12-28: "should we have caught those notation issues automatically").
[gha#3117](https://github.com/Morrison-Lab/gha/pull/3117) extends the check to those columns,
and [psw#1089](https://github.com/Morrison-Lab/psw/pull/1089) extends the canonical rule.

- **Do:** fill the cell with `\prederri{\iobs} = \fitted_\iobs - \outvar_\iobs`.
- **Don't:** leave the cell a bare expression when no other column shows the symbol.

## Label an estimation error with the hatted symbol of its estimand

- **Do:** state once that the estimate equals the hatted symbol, as in `\fitted_\iobs = \emean_\iobs`,
  and use `\erf{\emean_\iobs}` for its error everywhere after that.
- **Don't:** use `\esterr{\fitted_\iobs}{\mean_\iobs}`, a second notation for the same error.

Ezra, 2026-12-28, on the same table in [sds#802](https://github.com/Morrison-Lab/sds/pull/802#issuecomment-8159352050).
The macro library's own table had recommended the second form.
[macros#629](https://github.com/Morrison-Lab/macros/pull/629) marks `\esterr` deprecated,
so gha's `check-literal-math-letters` fails a new use of it wherever the macros pin holds that change.
Canonical rule: psw's [Give each quantity its own symbol](https://morrison-lab.github.io/psw/chapters/functions-variables.html#give-each-quantity-its-own-symbol), extended by [psw#1089](https://github.com/Morrison-Lab/psw/pull/1089).

## Ask the reader's questions of each definition

Before you open the pull request, ask these of each definition you added or edited:

1. Does each quantity the definition defines have a symbol ([psw](https://morrison-lab.github.io/psw/chapters/defining-terms.html#pair-each-term-with-its-symbol))?
   A `def-lhs-ok` comment is legitimate only when the display is not the defining equation.
   Name each one, with its reason, in the PR description and in the report to the requester.
2. Do later definitions on the page use that symbol ([psw](https://morrison-lab.github.io/psw/chapters/defining-terms.html#reuse-the-introducing-notation))?
3. Does the definition name exactly what kind of thing the term is, such as "probability distribution" and not only "distribution" ([psw](https://morrison-lab.github.io/psw/chapters/defining-terms.html#define-by-what-it-is)),
   and link that kind to its own definition ([`definition-crossrefs`](definition-crossrefs.md))?
4. Does the defining equation follow every rule in psw's [Writing the defining equation](https://morrison-lab.github.io/psw/chapters/defining-terms.html#writing-the-defining-equation) section,
   and does it state the [symbol's most direct, literal meaning](https://morrison-lab.github.io/psw/chapters/defining-terms.html#define-a-symbol-by-its-literal-meaning) rather than a formula derived from it?
   Read each rule there, not only the one that a comment or a question named.
5. If you added the definition or changed what it requires, did you compare it with Wikipedia and a reference text, does a remark explain each difference you kept, and does the pull request description record the comparison ([`informal-definitions`](informal-definitions.md#compare-each-definition-with-published-ones-and-record-the-comparison))?
   If you only reworded the definition, does the description have its `same meaning` line?

- **Do:** fix each "no" before the pull request opens, unless an exemption that you report covers it.
- **Don't:** answer a "no" with an exemption comment that only the source shows.

On [sds#820](https://github.com/Morrison-Lab/sds/pull/820), CI and both automated reviews passed, and Ezra had to ask all three (2026-12-29):
"why didn't we assign a symbol for relative frequency", "why didn't we use it in the definition of empirical distribution", and "shouldn't the empirical distribution be a probability distribution".
The author had settled the first with a `def-lhs-ok` comment and never reported it.
Tracked in [ai-config#7773](https://github.com/Morrison-Lab/ai-config/issues/7773).

The fourth question comes from 2026-12-30: an agent asked about a definition confirmed the rule on prose and a display equation, and missed that the equation was a derived form ([ai-config#7800](https://github.com/Morrison-Lab/ai-config/issues/7800#issuecomment-8234644554)).

## Ask two questions of each example

Before you open the pull request, ask these of each example you added or edited:

1. Does it illustrate one definition or result only ([psw](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#show-each-idea-applied-and-in-a-figure))?
   When it covers two, split it, and put each half right after what it illustrates.
2. Does its title name what the example shows, without the word "example" or the kind of example it is ([psw](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#write-a-descriptive-heading))?
   The page already prints "Example 2" in front of the title.

- **Do:** title it "Checking the Pythagorean theorem on a 3-4-5 triangle".
- **Don't:** copy a neighboring example's "Numerical example:" prefix, which no rule supports ([`ad-hoc-choices-are-not-conventions`](../workflow/ad-hoc-choices-are-not-conventions.md)).

Two of gha's checks catch part of this ([gha#3232](https://github.com/Morrison-Lab/gha/pull/3232)).
`check-heading-titles` reads how the title opens.
`check-example-placement` reports an example that follows a definition and whose title joins its name with another definition's, when either of the two has no example of its own.
An example that covers two ideas under a title that names one passes both, so read its body.

On [sds#820](https://github.com/Morrison-Lab/sds/pull/820), one example covered the frequency and the relative frequency, under a title that began "Numerical example:".
CI and both automated reviews passed it, and Ezra asked "why wasn't that flagged?" and "why was 'numerical example' allowed in the title" (2026-12-30, [ai-config#7774](https://github.com/Morrison-Lab/ai-config/issues/7774)).

# Use real data in a worked example

Use a real dataset, not invented round numbers, in a worked example that needs data.

psw holds the rule: [Use real data and compute every number](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#use-real-data-and-compute-every-number).
Read that section for which data to prefer, how to show and cite them, simulated data, and what counts as a toy example.
The [Invent numbers only when real data cannot make the point](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#invent-numbers-only-when-real-data-cannot-make-the-point) section gives the only reasons to invent numbers, and says how to label them.

This file holds only what an agent needs in addition: how to find an example that misses the rule, and how to fix it.
The clearest case is a document that already loads a real dataset and uses it elsewhere.
Typical signs are "Suppose a binary covariate Z...", "If 20% of the exposed group experience the outcome...", and "Consider a hypothetical scenario with two strata...".
The math in such an example can be right, and the example can sit in a well-formed `{#exm-...}` div, so neither a fact-check nor
[`informal-definitions.md`](informal-definitions.md) catches it.

## The detection heuristic

Grep for the recurring signal phrases inside a worked-example or
formal-definition div:

```bash
rg -n '\b(hypothetical|[Ss]uppose a\b|[Ss]uppose the\b|[Ss]uppose only\b|[Ii]n a population where\b|[Cc]onsider a hypothetical|[Ii]f \d+% of\b)' <file>
```

Also grep for a made-up round-number proportion or rate sitting inside an
`#exm-`/`#def-` div --- `\b\d+%` for a round percentage (no trailing `\b`:
`%` isn't a word character, so a boundary right after it never matches
ordinary prose like "20% of"), or `\b0\.[1-9]0?\b` for a one- or two-digit
decimal (a suspiciously round value such as `0.1`, `0.3`, `0.20` is a
stronger signal than an irregular one like `0.112`, which reads as computed
rather than chosen for the example):

```bash
rg -n '\b\d+%|\b0\.[1-9]0?\b' <file>
```

For each hit, check whether the same document (or project) already loads a real dataset earlier in execution order --- a `read.csv`/`read_csv`/`haven::read_dta` call, a `glm(...)`/`lm(...)`/`coxph(...)` fit, or a loaded data frame referenced elsewhere in the chapter --- or whether the project has a documented "running example dataset" convention (e.g. this book's WCGS dataset, used throughout `rme`).
A hit with **no** real dataset in scope is not cleared: psw says that the work of finding and loading one is not a reason to invent numbers, so look in the datasets that the course and its reference texts use.

## Confirming a candidate

Not every invented-number example is a finding. Check each hit against
these before flagging it:

1. **Does a real dataset have the variables that this illustration needs?**
   Look at the document's loaded data first, then at the datasets that the course and its reference texts use: the right covariate, the right outcome, a comparable stratification.
2. **Is the invented-number version teaching a general mechanism that
   doesn't depend on a specific numeric example?** An abstract statement
   ("as the sample size grows, the estimator's variance shrinks") doesn't
   need real numbers to make its point --- don't flag prose that never
   needed a worked numeric example in the first place.
3. **Does one of psw's reasons to invent numbers hold?**
   Read them in [Invent numbers only when real data cannot make the point](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#invent-numbers-only-when-real-data-cannot-make-the-point).
   Confirm the reason by looking, not by assuming: check the datasets that the course and its reference texts use for the pattern, other variables and subsets included, or, for steps worked by hand, for real rows with simple enough values.

A candidate with a real substitute, a genuine need for a concrete number, and none of psw's reasons to invent numbers is a confirmed finding.
Fix it with the menu below.

When a reason does hold, the numbers may stay.
The example is still a finding if it breaks psw's other rules for invented numbers, such as the label, and the real-data version or the reason why there is none.
Then skip the menu, keep the numbers, and apply psw's [rules for invented numbers](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#invent-numbers-only-when-real-data-cannot-make-the-point).

An example adapted from a source follows psw's [Match datasets and assignments to the reference texts](https://morrison-lab.github.io/psw/chapters/teaching.html#match-datasets-and-assignments-to-the-reference-texts) section instead.
If the source invented its numbers and the text does not say so where they first appear, that is a finding.
Fix it by adding that statement, and skip the menu below.

## Fixing a confirmed finding

Fixing isn't mechanical find-and-replace --- forcing every invented number to
come from the real dataset's actual value can produce a much less dramatic
effect than the toy numbers showed (a confounding example built to show a
0.20-vs-0.14 gap can collapse to a real ~0.112-vs-0.109 gap once it's
recomputed from actual data), which can undermine the very point the example
exists to teach. Work through the fix menu in order:

1. **Recompute the illustration directly from the real dataset**,
   preserving the same worked-example structure (same steps, same
   notation) --- just substitute the invented inputs for values pulled from
   the data.
2. **If the real data's effect is too weak to show the teaching point**, do one of:
   - Search the real dataset for a more naturally illustrative covariate or subset first --- a different stratifying variable, a different subgroup --- before giving up on a real substitute.
     If you use one, tell the reader that you chose it for that reason.
   - If no real substitute makes the point clearly, keep the invented numbers and follow all of psw's [rules for invented numbers](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#invent-numbers-only-when-real-data-cannot-make-the-point): label them, and also give a real-data version, or say in the text why there is none.
3. **When a real substitute is used, verify the arithmetic numerically
   against the actual data** --- rerun the computation against the loaded
   dataset and compare --- before publishing. Don't eyeball whether the
   substituted numbers are plausible.

## Relationship to other checks

- **[`informal-definitions.md`](informal-definitions.md)** --- a sibling
  content-quality check on the same `#exm-`/`#def-` divs, but a different
  failure mode: that check catches a concept defined with definitional
  precision that never got its own formal div; this check assumes the div
  already exists and asks whether its *illustrative numbers* should have
  come from real data instead of being invented.
- **[`fact-check-prose.md`](fact-check-prose.md)** --- checks whether a
  document's claims and computed values are correct; this check is
  upstream of that: even a correctly-computed invented example is still a
  missed opportunity to use real data, which `fact-check-prose.md`'s
  accuracy lens alone wouldn't flag (an invented example can be
  internally consistent and still not be a finding for that check).
- **[`math-derivation-steps.md`](math-derivation-steps.md)** --- governs
  the completeness of the algebraic steps inside an example's derivation;
  this check governs where the example's *input numbers* come from. Apply
  both when fixing a confirmed finding, since replacing invented inputs
  with real ones is exactly the kind of edit that needs every step
  re-verified.
- **[`check-info-quality`](../../skills/check-info-quality/SKILL.md)** ---
  its check C (misleading/out-of-context information) covers a citation
  or statistic that misrepresents its source; this check is narrower and
  applies even with no citation involved at all, whenever a made-up
  number stands in for a value the document's own data could have
  supplied.

# Quarto: remarks for commentary on the math, callouts for guidance to the reader

Choose between a remark and a callout by what the block says: a remark comments on the math, and a callout speaks to the reader.
psw holds the rule: [Choose a remark or a callout by what the block is about](https://morrison-lab.github.io/psw/chapters/note-units.html#choose-a-remark-or-a-callout-by-what-the-block-is-about).
Read that section for what goes in each one.
Two kinds of text go in neither, and stay in the definition div:

- a synonym of the term ([Name the synonyms](https://morrison-lab.github.io/psw/chapters/naming-terms.html#name-the-synonyms))
- another symbol for the same thing, such as $A^c$ for $\neg A$ ([State the notation and its alternatives](https://morrison-lab.github.io/psw/chapters/note-units.html#state-the-notation-and-its-alternatives))

Whether a block needs a box at all is [`quarto-divs-for-typed-content`](quarto-divs-for-typed-content.md)'s question.
This file holds only what an agent needs in addition, and some details that psw does not state yet.

## Details and markup

- A pointer to another source on the same topic is commentary on the math, so it goes in a remark.
- `::: {.remark .notes}` keeps a remark off the slides, and `::: remark` shows it on them.
  A long paragraph is the first form, per psw's [Structure slides for the reader](https://morrison-lab.github.io/psw/chapters/teaching-layout.html#structure-slides-for-the-reader) section.
- Besides `.callout-warning`, `.callout-caution` can hold a common mistake.
  Besides `.callout-note`, `.callout-important` can hold course logistics or a note about the document itself.
- `collapse="true"` on a callout marks optional material, such as a long digression or an advanced aside.
  Proofs and solutions already fold through their own configuration.

## A claim argued in a remark is a result

Read each remark you write for a claim it argues for.
The tell is a statement about the math followed by its reasons ("because", "so", "since", "to see why"), even with no displayed equation and no word such as "theorem".
Such a claim goes in a result div (`#thm-`, `#lem-`, `#cor-` or `#prp-`) with a proof, and the remark keeps only the commentary.
Motivation ("this matters because ...") is not a claim about the math, so it stays in the remark.

When the claim says that something has mean zero, name what the mean is conditioned on, in the statement and in the proof.
"The error has mean zero given the inputs" and "the error has mean zero" are different claims, and only the first makes the function the conditional mean.

gha's `check-results-in-remarks` ([gha#1571](https://github.com/Morrison-Lab/gha/issues/1571)) sees a claim when the remark displays an equation.
From [gha#2925](https://github.com/Morrison-Lab/gha/pull/2925) on, it also sees a remark with a sentence that opens with "let" and a later one that opens with "then", with or without an equation.
Any other claim made in prose rests on this rule and on the reviewer.
(Ezra, 2026-12-21, on a pds remark that argued in prose that requiring mean zero does not change which distributions the data can have: "should the remark be a result?")

## Classify a note before you move it

Moving or unnesting a note does not settle what kind of statement it is.
Before you give it a div, read what it says and choose the div from that:

- It gives a hypothesis and a conclusion, such as "if $g$ is continuous at $c$, then $G$ is differentiable at $c$": a result div, with a proof.
- It is a displayed equation that follows from a result and says something new, such as the theorem applied to a named function: a corollary, with a proof.
  The same equation in another notation is a restatement, and stays in the result.
- It is one concrete instance: an example.
- It says something about the item and claims nothing new: a remark.

Read each result the same way: a theorem whose text goes on to a second conclusion under a weaker condition states two results,
and [each block holds one](math-derivation-steps.md#teaching-material-exercise-solution-theorem-proof).

- **Do:** when you unnest a note saying that continuity at one point is enough, write it as a theorem of its own, with that condition as its hypothesis and a proof.
- **Don't:** change a nested note into a `#rem-` div because the task was to unnest it.

(Ezra, 2026-12-25, on [mds#1052](https://github.com/Morrison-Lab/mds/pull/1052), of a remark on a weaker condition: "should [it] be a result?"
The session had just moved that note out of the theorem's div and never asked what kind of statement it made.)

## Give commentary on a result its own remark

A definition, theorem, lemma, corollary, proposition, conjecture, or example div holds only its own content.
Commentary on it goes in a `#rem-` div of its own, right after it and after its proof, in a subfile of its own.
There it has a title, a number, and a link target.
Inside the theorem, a reader cannot tell the comment from the hypotheses and the conclusion.

This holds for a nested callout and for a plain sentence alike.
Some text stays where it is:

- a hint inside an exercise, which belongs to that exercise
- a restatement of the result itself, such as the same equation in Leibniz notation
- a `.callout-tip` with software advice, such as an R idiom
- the credit: a citation at the end of the sentence it supports, or the collapsed "Source" callout ([`visible-attributions`](visible-attributions.md#where-the-credit-goes))

In practice:

- **Do:** put "every other antiderivative gives the same difference" in a remark after the theorem.
- **Don't:** nest a `.callout-note` in the theorem div.
- **Don't:** add the comment as a loose sentence between the theorem's equations.

gha's `check-def-commentary` flags a note, warning, caution, or important callout nested in one of these divs.
A plain comment sentence in a result is a judgment, so that half rests on this rule and on the reviewer.
(Ezra, 2026-12-25, on the Fundamental Theorem of Calculus in [mds#1052](https://github.com/Morrison-Lab/mds/pull/1052): "should we unnest notes like the one in" the theorem, and "similarly remarks like 'The accumulation function in Theorem 1 is one antiderivative'".
Tracked in [ai-config#7482](https://github.com/Morrison-Lab/ai-config/issues/7482).)

## Source credits: a bare citation goes in the div, prose goes in a remark

A credit that is only a citation goes inside the definition or result div (Ezra, 2026-10-15),
since one reference adds no commentary to the statement.
Put the citation at the end of the sentence it supports, not on a separate "Source:" line, as psw's [Cite at the end of the sentence](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#cite-at-sentence-end) section says.
Adapted course material is the exception: it takes the collapsed "Source" callout even when the credit is one citation (see [`visible-attributions`](visible-attributions.md)).

Substantial prose about the source or history of the content is commentary.
Examples are the history of a symbol, an account of who proved what, and a note that a proof is omitted.
That prose goes in a `#rem-source-` remark div titled "Source:" followed by the source's short name.
Place the remark right after the item's div and its proof, in the same subfile.
A def or thm div never carries that prose.

```markdown
::: {#rem-source-bias-variance}
#### Source: James et al.

James et al. state the bias-variance decomposition without a proof.
:::
```

- **Do:** put the citation, as `[@key]`, at the end of the sentence it supports.
- **Do:** put "James et al. state the bias-variance decomposition without a proof" in a `#rem-source-` remark.
- **Do:** put "James et al. denote the quantity by $\generr$, without the argument" in the definition div, since it names another symbol.
- **Don't:** make a one-line remark div whose only content is a citation.
- **Don't:** put a paragraph of history inside the definition.

## Examples

- **Do:** put "Other sources write $A^c$ for $\neg A$" in the definition div.
- **Do:** put "R's `var()` divides by $n - 1$, not $n$" in a `.callout-tip`.
- **Don't:** put a historical note in a `.callout-note`.
- **Don't:** put a result, with or without its proof, in a remark.
- **Don't:** leave "requiring mean zero does not change which distributions the data can have, because ..." in a remark.
  State it as a result and prove it.

## Style remarks like definitions

A remark is read alongside the definitions and results around it,
so it should look like them:
a minimal callout with only its colored left border,
no shaded title band (what the user called the "color bar"),
and no fold toggle.
With the `callouty-theorem` extension, the `remark` entry matches `def`:

```yaml
callouty-theorem:
  remark:
    override-title: false
    callout:
      type: remark
      appearance: minimal
```

`override-title: false` leaves the inline "*Remark*." label
as the only heading.
With `override-title: true`, the same label is repeated under a separate title band.
Keep a distinct `custom-callout` color for `remark`,
so remarks stay distinguishable from definitions.
The `qwt` template carries this configuration;
the lab's Quarto sites adopted it in Morrison-Lab/pds#29 and the matching PRs.

(Directives from the user, 2026-09-28:
"let's style remarks like definitions (not foldable, no color bar)?",
"(across all our quarto repos?)",
and "and when should we use remarks vs callouts?",
the last answered with "dyatb" (sic: the `daytb` keyword) to the proposal above.)

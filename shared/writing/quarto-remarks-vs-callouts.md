# Quarto: remarks for commentary on the math, callouts for guidance to the reader

In lecture notes where every block sits in a typed div,
a reader should be able to tell from the box alone
whether a block is part of the mathematical development
or a sign by the road.
A remark and a callout look similar and are easy to swap,
so choose by what the content is about.
That every typed block belongs in a div in the first place
is [`quarto-divs-for-typed-content.md`](quarto-divs-for-typed-content.md)'s rule;
this file decides between two of the boxes.

## Which one

- **Remark** (`::: {.remark .notes}` for commentary kept off the slides,
  `::: remark` for commentary shown on them;
  a long paragraph is the first form, per [`lecture-conventions`](lecture-conventions.md)):
  commentary on the mathematical content,
  attached to the definition, result or example just before it.
  Typical content:
  - synonyms and alternative notation
  - history and naming
  - scope limits ("the rigorous version also needs ...")
  - motivation ("this matters because ...")
  - pointers to other sources

  The test: the text is about the math,
  and it belongs to the item above it.
- **Callout** (`.callout-*`):
  guidance addressed to the reader
  that is not part of the mathematical development.
  - `.callout-warning` or `.callout-caution`: a common mistake or trap
  - `.callout-tip`: study or software advice, such as an R idiom
  - `.callout-important` or `.callout-note`:
    course logistics, or a note about the document itself
- **Collapsible callout** (`collapse="true"`):
  optional material a reader may skip,
  such as a long digression or an advanced aside.
  Proofs and solutions already fold through their own configuration.

A remark is never a container:
no theorem-type div goes inside it
(see `skills/quarto-authoring/references/divs-and-spans.md`).
A claim that needs a proof is a result div, not a remark;
a concrete instance is an example div.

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
- the credit: a final "Source:" line that holds only the citation, or the collapsed "Source" callout ([`visible-attributions`](visible-attributions.md#where-the-credit-goes))

In practice:

- **Do:** put "every other antiderivative gives the same difference" in a remark after the theorem.
- **Don't:** nest a `.callout-note` in the theorem div.
- **Don't:** add the comment as a loose sentence between the theorem's equations.

gha's `check-def-commentary` flags a note, warning, caution, or important callout nested in one of these divs.
A plain comment sentence in a result is a judgment, so that half rests on this rule and on the reviewer.
(Ezra, 2026-12-25, on the Fundamental Theorem of Calculus in [mds#1052](https://github.com/Morrison-Lab/mds/pull/1052): "should we unnest notes like the one in" the theorem, and "similarly remarks like 'The accumulation function in Theorem 1 is one antiderivative'".
Tracked in [ai-config#7482](https://github.com/Morrison-Lab/ai-config/issues/7482).)

## Source credits: a bare citation goes in the div, prose goes in a remark

A credit that is only a citation goes inside the definition or result div.
It is the div's final line, starting "Source:" and followed by the citation.
One reference adds no commentary to the statement (Ezra, 2026-10-15).

Substantial prose about the source or history of the content is commentary.
Examples are a comparison of notation, an account of who proved what, and a note that a proof is omitted.
That prose goes in a `#rem-source-` remark div titled "Source:" followed by the source's short name.
Place the remark right after the item's div and its proof, in the same subfile.
A def or thm div never carries that prose.

```markdown
::: {#rem-source-overfitting}
#### Source: James et al.

James et al. write the quantity as $\generr$, without the argument.
:::
```

- **Do:** end a definition div with a "Source:" line that holds only the citation.
- **Do:** put "James et al. write the quantity as $\generr$, without the argument" in a `#rem-source-` remark.
- **Don't:** make a one-line remark div whose only content is a citation.
- **Don't:** put a paragraph of history inside the definition.

## Examples

- **Do:** put "Other sources write $A^c$ for $\neg A$" in a remark after the definition.
- **Do:** put "R's `var()` divides by $n - 1$, not $n$" in a `.callout-tip`.
- **Don't:** put a synonym or a historical note in a `.callout-note`.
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

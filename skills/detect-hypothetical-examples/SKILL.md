---
name: detect-hypothetical-examples
description: "Flag invented examples when real data exists."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Grep
  - Edit
  - Write
---

# detect-hypothetical-examples — find invented illustrations where real data exists

A worked example can be perfectly well-formed — its own `{#exm-...}` div, a
clean derivation, correct arithmetic — and still reach for invented,
round-number quantities ("suppose 20% of the exposed group...") when the
document already loads a real dataset it uses elsewhere. That's not a wrong
example, and it's not `detect-informal-definitions`'s missing-div problem —
it's a missed opportunity to ground the teaching point in real data that was
already sitting right there.

The full detection heuristic, confirmation checklist, and fix menu live in
[`shared/writing/hypothetical-examples.md`](../../shared/writing/hypothetical-examples.md) ---
read it before running this skill; the steps below are the short version.

## When this fires

- "detect hypothetical examples", "find hypothetical examples", "replace
  hypothetical examples with real data", "is this example using made-up
  numbers", "this example should use the real dataset",
  "detect-hypothetical-examples"
- **As part of any PR/MR review, or self-review before a push, that
  introduces or edits a worked example** — run alongside
  `detect-informal-definitions`, `fix-forward-references`,
  `fact-check-prose`, and `find-ai-tells`.

## Procedure

1. **Identify the target.** A file, a PR/MR diff, or pasted prose that
   introduces or edits a worked example (an `{#exm-...}` div, or the
   equivalent in a non-Quarto project).
2. **Grep for candidates** using the patterns in
   [`hypothetical-examples.md`](../../shared/writing/hypothetical-examples.md#the-detection-heuristic) ---
   the "hypothetical"/"suppose a"/"consider a hypothetical"/"if N% of"
   signal phrases, plus suspiciously round proportions (`0.1`, `0.3`,
   `20%`) sitting inside an example or definition div:
   ```bash
   rg -n '\b(hypothetical|[Ss]uppose a\b|[Ss]uppose the\b|[Ss]uppose only\b|[Ii]n a population where\b|[Cc]onsider a hypothetical|[Ii]f \d+% of\b)' <file>
   rg -n '\b\d+%|\b0\.[1-9]0?\b' <file>
   ```
3. **Look for a real dataset**, first in scope --- a `read.csv`/`read_csv`/`glm(...)`-style loading chunk earlier in the same document, or a project-level running-example dataset convention.
   If none is in scope, look in the datasets that the course and its reference texts use.
4. **Sort each remaining candidate** with the fragment's checklist, and take the first case that fits:
   - **It illustrates a general mechanism that never needed a specific number:** drop it.
   - **It is adapted from a source:** it follows psw's [Match datasets and assignments to the reference texts](https://morrison-lab.github.io/psw/chapters/teaching.html#match-datasets-and-assignments-to-the-reference-texts) section.
     It is a finding if the source invented its numbers and the text does not say so where they first appear.
   - **One of the reasons in psw's [Invent numbers only when real data cannot make the point](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#invent-numbers-only-when-real-data-cannot-make-the-point) section holds:** it is a finding only if it breaks that section's rules for invented numbers.
     Confirm the reason by looking in the datasets, not by assuming.
   - **A real dataset has the variables that it needs** (loaded, or used by the course or its reference texts): it is a finding.
5. **Fix each finding according to its case:**
   - **Adapted from a source:** add the missing statement.
     Keep the source's data or numbers, unless a different dataset is better for the point.
   - **A psw reason holds:** keep the numbers, and apply that section's rules, which include a label and either a real-data version or a reason in the text why there is none.
   - **A real dataset has the variables:** follow the fragment's [fix menu](../../shared/writing/hypothetical-examples.md#fixing-a-confirmed-finding) in order.
     Recompute from the real dataset first.
     If the real effect is too weak to show the point, search for a real covariate or subset that shows it, and tell the reader why you chose it.
     If none does, keep the invented numbers and treat the example as one where a psw reason holds.
     Verify any real substitute's arithmetic numerically against the actual data before publishing.
6. **Re-check the surrounding text** after substituting real numbers — a
   sentence built around the invented effect size's magnitude ("a stark
   40 percentage-point gap") often needs rewording once the real number is
   much smaller.
7. **Report** each finding: the phrase and location, its case in step 4,
   the fix, the before/after numbers if they changed, and the diff.

## Relationship to other skills

- **`detect-informal-definitions`** --- a sibling content-quality check on
  the same `#exm-`/`#def-` divs, but a different failure mode: that skill
  catches a concept defined with definitional precision that never got a
  formal div; this skill assumes the div already exists and asks whether
  its illustrative *numbers* should have come from real data instead of
  being invented.
- **`fact-check-prose`** --- verifies a document's claims and computed
  values are correct; this skill runs upstream of that, since an invented
  example can be internally consistent and still be a finding here even
  before any accuracy check applies.
- **`math-derivation-steps.md`** (cited from `CLAUDE.md`'s "math
  derivations" section, not a standalone skill) --- governs the
  completeness of a derivation's algebraic steps; run it alongside this
  skill when substituting real numbers into an existing derivation, since
  every step needs re-verifying against the new values.
- **`check-info-quality`** --- its misleading/out-of-context check (check
  C) covers a citation or statistic that misrepresents its source; this
  skill is narrower and fires even with no citation involved, whenever a
  made-up number stands in for a value the document's own data could have
  supplied.
- **`ard` / `ardi`** --- when reviewing a PR/MR, or self-reviewing before a
  push, apply this check alongside the other prose-review rules `CLAUDE.md`
  lists.

## Anti-patterns

- ❌ Flagging every invented number as a finding.
  An example whose numbers psw allows, and that follows psw's rules for invented numbers, is not one.
- ❌ Treating an abstract statement that never needed a specific numeric
  example as a finding just because it names a general mechanism.
- ❌ Mechanically substituting real numbers into an example without
  checking whether the resulting effect size still makes the teaching
  point — silently publishing a collapsed, unpersuasive example is worse
  than flagging the tradeoff and choosing a hedge or a better covariate.
- ❌ Eyeballing a real-data substitution instead of numerically verifying
  the new arithmetic against the actual dataset.
- ❌ Leaving a stale magnitude description ("a large gap", "20 points
  higher") in the surrounding prose after the underlying numbers changed.
- ❌ Silently keeping invented numbers without psw's label, or with neither a real-data version nor a reason in the text why there is none, when a real substitute wasn't available --- present a toy scenario as a toy scenario, not as if it were computed from data.

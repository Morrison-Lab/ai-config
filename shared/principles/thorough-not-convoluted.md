# Thorough is not convoluted, and efficient is not lazy

Judge work by what it covers, not by how much of it there is.
Ezra, 2026-12-26: "distinguish between thorough work vs convoluted, and efficient vs lazy".

Each pair looks alike from the outside.
Thorough and convoluted work both take more steps, and efficient and lazy work both take fewer.
So the amount of work, its length and the time it took cannot tell them apart.
What the result covers can:

- **Thorough** work covers every case, claim and requirement the task has, and checks each one.
- **Convoluted** work adds steps, layers, options or words that cover nothing more.
- **Efficient** work reaches the same coverage and the same evidence at a lower cost.
- **Lazy** work lowers the cost by dropping coverage or evidence, often without saying so.

## Two questions

**Before adding a part, ask what this task would miss without it.**
A part is a step, check, layer, option or paragraph.
The part is thorough if you can name a case, claim or requirement of this task that nothing simpler, and nothing already there, covers.
Otherwise leave it out, or use the simpler thing.
When a plan adds a file, class, layer, option or dependency, write the answer down before you build it: one line with the simplest version that does without the part, and the case, claim or requirement that version misses.
A repository convention, or a parameter that [a caller could reasonably want to vary](#in-code), counts as a requirement.
If you can name none, build the simple version ([a shared CLAUDE.md on Reddit](https://www.reddit.com/r/claudeskills/comments/1yhhjpt/heres_my_claudemd_which_was_refined_over_months/), [ai-config#6884](https://github.com/Morrison-Lab/ai-config/issues/6884)).

- **Do:** write "simplest version: a constant in the script, which misses the two callers that need another value", then add the option.
- **Don't:** write "for flexibility" or "in case we need it", which names no case of this task.

**Before skipping or shortening a part, ask what the result loses.**
If it loses nothing, because a cheaper method gives the same answer with the same evidence, the cut is efficient.
If it loses a case, a check or a requirement, the cut is lazy: do the part.

In both questions, an independent second check, such as a review after a passing test, counts as covering something new:
it catches what the first check misses ([`defense-in-depth`](defense-in-depth.md)).

Admitting a lazy cut does not make it efficient.
When something outside your control stops you from doing a part, such as access you do not have, name that limit and the part in the report, and file an issue for the rest.
A separate request that you defer with its own issue, as [`issue-first`](../workflow/issue-first.md) allows, is outside this task and is not a cut.

The two questions are independent, so work can fail both.
A workaround with many moving parts that avoids fixing the cause is convoluted and lazy at once.

## In code

Ezra, 2026-12-27: "what about convoluted code".

Code is convoluted when a simpler version behaves the same for every input that can occur.
Behaving the same means the same results (up to rounding), errors, warnings and side effects, and speed that still meets the need.
It takes two forms:

- **An extra part:** a wrapper that only forwards, an option that no caller could reasonably want to change, or a branch that handles a case that cannot occur and carries on.
  The first question above finds these.
  A check that stops with an error when something impossible happens is a guard, not an extra part ([`fail-fast`](fail-fast.md)).
  A parameter that a caller could reasonably want to vary is not one either, even while every caller takes the default ([`configurable-parameters`](../coding/configurable-parameters.md)).
- **Tangled flow:** a flag set in one place and read in another, conditions nested inside conditions, or one function doing several jobs.
  Every part may be needed, so the first question misses it.

So once code works, and before you show it, ask whether a simpler version would behave the same.
If one would, write that version.
Passing the same tests shows this only when the tests cover every kind of input that can occur, so add a missing test first.

- **Do:** handle each case that can occur, such as a missing value or an empty input, and test it.
  That is thorough, even though it adds lines.
- **Do:** return early, name each step, and give each function one job.
- **Don't:** count lines to decide which version is simpler.
  One dense line can be more convoluted than five plain ones.
- **Don't:** drop a case that can occur to make the code shorter.
  That is lazy.

psc's [KISS section](https://morrison-lab.github.io/psc/chapters/coding-practices.html#sec-kiss) gives the reasons to keep code simple,
and [`avoid-nesting`](../coding/avoid-nesting.md) covers nested calls and definitions.

## Neither word excuses the other fault

- **Do:** check every item, by the simplest method that really checks it, such as one script over all the files instead of a separate look at each.
- **Do:** reuse a result when you have confirmed that its inputs have not changed, such as a test run on the same commit, and say that you reused it.
  Query live state, such as a PR's checks, again each time.
- **Do:** state a result briefly after checking it fully.
  A short report is not a lazy one.
- **Don't:** call extra machinery, repeated passes over unchanged work, or a longer report "thorough".
- **Don't:** call a sample "efficient" when the task was to check them all, or report the sample as the whole.
- **Don't:** drop an edge case, a test or a verification step in the name of simplicity.

## Recorded cases

- **Convoluted:** a custom 50-line knitr engine, built to remove semicolons that were already the idiom ([`challenge-unnecessary-complexity`](../workflow/challenge-unnecessary-complexity.md#your-own-work-an-idiom-is-not-a-workaround)).
- **Lazy:** dropping the bold from a hidden definition instead of giving the definition its own div ([`no-cheap-fixes`](no-cheap-fixes.md)).

## Related rules

- [`challenge-unnecessary-complexity`](../workflow/challenge-unnecessary-complexity.md) finds convoluted prose, math and code in review.
- [`no-cheap-fixes`](no-cheap-fixes.md) covers the lazy fix.
- [`manage-quota`](../workflow/manage-quota.md) and [`restructure-for-efficiency`](../workflow/restructure-for-efficiency.md) cover how to cut cost.

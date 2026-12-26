When reviewing code that implements an algorithm, computation, math, or
statistics, check whether it's *right* --- not just styled well. Use domain
knowledge and, where checkable, an external source (the referenced paper, a
package's own docs, a spec) --- the same evidentiary bar
[`fact-check-prose.md`](../writing/fact-check-prose.md) applies. This is the
code counterpart to that fragment: it fact-checks claims and reasoning
written in prose; this one fact-checks the logic embedded in code itself.

Worked-example case records for the rules below live in
[`fact-check-code-logic.cases.md`](fact-check-code-logic.cases.md), moved out of the auto-loaded context.

## What to check

- **Strategic correctness (the chosen approach).** Is this the right
  algorithm or design for the problem? A correct-looking implementation of
  the wrong strategy still produces wrong or needlessly costly results ---
  a data structure with the wrong complexity for the expected scale, a
  statistical method whose assumptions don't hold for this data (e.g.
  treating clustered or correlated observations as independent), a
  concurrency strategy prone to races. Ask whether a standard, better-known
  approach exists for this problem that the diff doesn't use --- the review
  counterpart to [`prefer-packaged-functions.md`](prefer-packaged-functions.md),
  but at the level of the overall approach rather than a single function call.
- **Tactical correctness (the implementation).** Given the chosen strategy,
  does the code actually execute it correctly? Off-by-one errors, wrong
  comparison operators, sign errors, a formula transcribed incorrectly from
  a paper or spec, mismatched units or dimensions, incorrect edge-case or
  boundary handling, numerical instability (catastrophic cancellation,
  overflow/underflow).
  **A unit/scale conversion fix applied on the way into a computation needs
  the same check on the way out.** When a function rescales an input (e.g.
  years -> days) so it's dimensionally consistent with some internal
  computation, any of that rescaled value that gets returned or reused
  downstream needs converting back --- otherwise fixing the input-side mismatch
  just moves the same bug to the output side. Check every quantity the
  rescaling touches, not just the one the original bug report named.
  (serocalculator#552: fixing a day/year mismatch on a function's *input*
  correctly rescaled an `age_range` parameter before use, but the resulting
  `age` column --- derived from that same rescaled range --- was returned
  unconverted, so it shipped ~365x too large; caught by a follow-up review
  round, not the same pass that fixed the input side.)
  **When one parser construct becomes tolerant of a condition,
  audit its siblings for the same condition.**
  A regex or parser that handles CRLF, indentation, escaping,
  or blank-line boundaries in one construct
  makes the file *look* tolerant of that condition.
  That appearance is dangerous if sibling constructs still hard-code
  the old assumption.
  Grep for every construct that consumes the same syntax class,
  not only the one a reviewer named,
  and add fixtures that move the measurement in both directions.
  A missed sibling can create either a false inclusion or a false exclusion,
  so a one-sided test is not enough.

  - **Do:** grep for every sibling parser construct
    when one construct gains tolerance for a syntax condition.
  - **Do:** add fixtures that prove the tolerance works in each direction
    the measurement can move.
  - **Don't:** treat one CRLF-aware or indentation-aware regex
    as evidence the file is tolerant as a whole.
  - **Don't:** test only the construct the reviewer named
    when neighbouring constructs parse the same text.

  (Morrison-Lab/ai-config#1029:
  round 5 made `_ANCHORED_IMPORT_RE` tolerant of CRLF,
  but round 7 found fence closers and span blank-line bounds still LF-only.
  The remaining two defects moved the context-closure measurement
  in opposite directions,
  so the earlier CRLF-looking code hid both.)
- **Math and statistics embedded in code.** When code implements a formula,
  statistical test, or model, verify it against its source (a paper, a
  textbook, a package's reference implementation, a spec) with the same
  rigor `fact-check-prose.md` applies to a derivation --- don't assume a
  formula is right because the code compiles and runs. Re-derive or
  spot-check by hand, or construct a small worked example with a known
  answer and compare it against the code's output.

For a report built from data that can be refreshed, also run the four checks in [`analysis-report-checks`](analysis-report-checks.md): signs, log scales, retention windows and estimands.

## Check tests the same way, especially for assertions that cannot fail

Vacuous assertions, mutation testing of a fix, and negative controls are covered in
[`fact-check-tests.md`](fact-check-tests.md#check-tests-the-same-way-especially-for-assertions-that-cannot-fail),
moved out of this file (ai-config#6821).

## When the runtime is available, run the claim instead of reasoning about it

Every check above can be done by reading.
Most of them can be *settled* by execution, and when the language runtime is
present in the session, execution is both cheaper and stronger than the
careful reading it replaces.
This is [`algorithmatize-checks`](../workflow/algorithmatize-checks.md)
pointed at your own diff: a claim about what a function returns is decidable
by calling it, so calling it is the check.

The claims worth executing are the ones that feel too settled to bother
with --- what a call returns on an edge input, which of two forms errors, a
printed value quoted in a comment or a doc.
Confidence is not the filter, because a claim you are confident about is
exactly the one you will publish without support.
So the filter is simply: *is this checkable here, right now?*
Install the package if it is missing rather than downgrading the claim to a
hedge; one `install.packages()` usually costs less than a review round.

Two habits make it pay off beyond the one check:

- **Paste the verified output into the fragment or comment**, so the next
  reader inherits the evidence rather than re-deriving it.
- **Say what you ran and what version you ran it on.** Behaviour is
  version-dependent, so "verified on rlang 1.3.0" survives contact with a
  future reader in a way "verified" does not --- the same reasoning
  [`timestamp-volatile-claims`](../writing/timestamp-volatile-claims.md)
  applies to prose.

**An illustration you invented is the one claim that never prompts the check.**
Everything above is a claim you set out to verify.
An example is different: it is chosen to make something you already believe concrete, so it inherits that belief's verification in the writing and is never checked on its own.
The rule being true is not evidence about the instance, and an instance picked to demonstrate a rule can turn out to be a **counterexample** to it.

That is worse than an ordinary slip, because a wrong example names the wrong failure mode and the surrounding argument then reasons from it.
A reader takes the example as the concrete case and the prose as its generalization, so a false example redirects the conclusions drawn near it.
Where a mechanism has more than one outcome, pick the example showing the **dominant** one, and say which outcome it shows.

Distinct from [`examples-are-scanned`](../writing/examples-are-scanned.md), where the example's claim is correct and a checker matches a **token** the prose is discussing.
Here the claim itself is wrong, so re-reading cannot catch it and only running it can.

- **Do:** execute an illustrative example --- in a comment, a docstring, or prose --- before shipping it, on the same terms as any other claim.
- **Do:** re-read the surrounding argument after checking one, since a corrected example can invert the point it was supporting.
- **Don't:** let an example inherit the verification of the rule it illustrates.
- **Don't:** generalize from one member of a class to the class --- checking U+201C and then writing "a smart quote" is the same unchecked step, one level up.

(Morrison-Lab/ai-config#2086, 2026-08-23: a pre-push draft comment offered "a smart quote in a PR title, an emoji in a check-run name" as inputs that would raise under cp1252.
Both were wrong in the same direction, and the draft was corrected before reaching a commit --- `git show 36268396:scripts/check-pr-fully-clean.py` carries the corrected wording --- so this is a draft error the process caught rather than a shipped one.
Measured: cp1252 leaves five bytes undefined, `0x81`, `0x8D`, `0x8F`, `0x90`, `0x9D`, so U+1F600 (`f0 9f 98 80`) mojibakes silently while U+1F44D (`f0 9f 91 8d`) raises on `0x8D`.
The draft named the rare outcome as though it were the common one, inverting its own argument for why `errors="replace"` was the wrong fix: silent corruption is the dominant case, and `errors="replace"` preserves exactly that.
The first draft of *this entry* then generalized from U+201C to "a smart quote", which an adversarial review refuted by measurement: U+201C (`e2 80 9c`) decodes silently and U+201D (`e2 80 9d`) raises, `0x9D` being one of the five.
Recording that second step because it is the same error at one remove, committed while documenting why not to.)

### The claim to execute can be a whole embedded program, not just one call or one printed value

Everything the section above names is a single, isolated claim: what one
call returns, which of two forms errors, a value quoted in a comment.
The same argument extends to a **program**, when the diff carries one and
review is reading it rather than running it --- and it is worth stating
separately, because a multi-line shell script embedded in a GitHub Actions
`run:` block does not read like a program to review.
It sits inside YAML, indented like configuration, next to `uses:` and
`with:` keys, so the reviewing eye treats it the way it treats the
surrounding file: something to check for shape and plausibility, not
something to execute.
It is a shell program regardless of where it is written, with its own
control flow, its own exit-status handling, and its own bugs that only
show up when it runs.

The fix is the same instrument the section above already prescribes, aimed
wider: extract the `run:` block's text with `yaml.safe_load` and execute it
--- under whichever shell the step actually specifies, or the runner's own
default when it specifies none (`bash -e {0}` with no `pipefail`; a step
that declares `shell: bash` instead gets `bash --noprofile --norc -eo
pipefail {0}`, a materially different interpreter) --- against stub inputs
that exercise the paths a review reads past, rather than reasoning about
the block from the page.

- **Do:** extract a workflow `run:` block's text and execute it against
  stub scripts and stub input, rather than reviewing it only as YAML prose.
- **Do:** treat a fix to one finding in a `run:` block as owing the same
  execution the original review owed, since a fix is new code with no
  history of having been run.
- **Don't:** read a `run:` block's indentation and neighbouring `uses:`/
  `with:` keys as license to review it as configuration rather than as the
  shell program it is.

(Reported by the authoring session, driving `Morrison-Lab/ai-config#3673`
(issue #3669), hardening `.github/workflows/upload-skills.yml`: two local
adversarial review rounds, each reading the diff carefully, found four and
then two real findings and missed three others, by that session's own
account rather than from PR #3673's posted review history --- the PR's own
GitHub reviews carry a single final clean verdict with no per-round
findings listed, consistent with this corpus's own practice of running
review rounds locally and posting only the terminal verdict.
A fix for one round-1 finding introduced the `PIPESTATUS`-clobbering bug
recorded in [`errexit-is-not-uniform`](errexit-is-not-uniform.md)'s
"`PIPESTATUS` is destroyed by the first intervening command that is not a
whole-array copy" section.
Fixes for two round-2 findings introduced an unhandled `iconv -c` exit
status (that file's "A command's own non-zero exit can be the normal,
correct outcome" section) and a related `grep`-no-match miss.
Executing the extracted shell against stub scripts caught all three of
those fix-introduced bugs, in three separate executions, where reading had
not.
Distinct from [`adversarial-self-review`](../workflow/adversarial-self-review.md)'s
"Give a docs-only diff describing an instrument a full round" section, which
covers a negative claim about a parser inside **prose** describing an
instrument; this is the code itself, carrying no prose claim to check
against, only behaviour.)

## A signature change's caller set is derived by grep, never from the callers you can see

Adding or retyping a parameter on a shared function changes every call site at once, and the call sites are not a property of the file you are editing.
Another module in the same repo can load yours and call it while your file says nothing about it, so a careful and entirely correct reading of the code in front of you enumerates a strict **subset** of the population --- and does it in a way that feels like diligence, because the reasoning about each caller you did name was sound.

That is [`metacognitive-monitoring`](../workflow/metacognitive-monitoring.md)'s scope claim in its most mechanical form.
"The callers" is a claim about a population, the population is one grep away, and per [`algorithmatize-checks`](../workflow/algorithmatize-checks.md) a decidable check does not get spent on reasoning.

**Key the grep on the call, not on the import.**
A module can be loaded dynamically --- `importlib.util.spec_from_file_location` is the usual Python form, and a script whose filename contains a hyphen can only be loaded that way --- so there is no `import <module>` line to find, and a grep for one returns nothing while reading exactly like a clean result.
Search for every function whose signature the change touched, not only the one you edited:

```bash
grep -rn '\.classify(\|\.collect(' --include='*.py' .
```

- **Do:** derive the caller set with a grep keyed on the call, before pushing a signature change.
- **Do:** grep for every function the change touched, since one edit usually moves more than one signature.
- **Do:** run the *importing* module's tests too, not only the edited module's.
- **Don't:** substitute reasoning about the callers you can name --- that enumerates the sample and reports it as the population.
- **Don't:** grep for the import statement and stop;
  a dynamically loaded module has no import line to match.

(Morrison-Lab/ai-config#1841, 2026-08-21: `classify()` in `scripts/check-install.py` gained a required `repo_roots: set[Path]` parameter.
The session hook and the CI job were both traced and both correct.
`scripts/check-harness-installs.py` loads the module through `spec_from_file_location` and calls `ci.classify()` and `ci.collect()`, was never searched for, and CI failed with `TypeError: 'PosixPath' object is not iterable`.)

## Changing which exception a function RAISES is a signature change that fails silently

The section above derives a **parameter** change's caller set by grep.
The exception a function raises belongs to the same interface and needs the same grep, and it is the more dangerous of the two because of how the two fail.

Adding a genuinely **required** parameter fails loudly at the call site, on an arity mismatch.
The section above's own case was quieter than that and still red: `classify()` kept five parameters and *retyped* one, so nothing mismatched at the call site and the `TypeError` surfaced several frames inside the callee, in CI.
An optional parameter with a default, or a reordering of same-typed positionals, is quieter again.
So "parameter changes are loud" is a spectrum, and what follows is the end of it that has no red at all: an exception-type change raises nothing anywhere.
Where a handler upstream already catches the new type, the error is routed into whatever that handler does next --- and a handler that returns a default, returns `None`, or logs and continues is the code that carries on.
So the change lands green, and the failure it was meant to report stops being reported.

**The direction is what makes it worth a rule of its own.**
This edit is typically made *to improve* error handling --- replacing an incidental `AttributeError` with an explicit `raise RuntimeError("...")` that names the problem.
It therefore reads as a strict improvement and attracts less scrutiny than a change that looks risky, while its actual effect can be to make the error **quieter** than the incidental one it replaced.
That effect depends entirely on how *narrow* the enclosing handlers are, which is the thing to look up rather than assume.
Against a narrow `except RuntimeError` the incidental `AttributeError` would have escaped and the explicit one does not, so the change really does make it quieter.
Against a broad `except Exception` the two are indistinguishable and the change buys nothing either way.
Measured here on 2026-08-23, the broad form is the overwhelming majority --- 138 of the 140 hits below --- so assuming the narrow case is the wrong default.

Derive the handler set before claiming the change makes anything louder, and note that **base classes catch too**:

```bash
grep -rnE 'except \(?[A-Za-z_, ]*RuntimeError|except (Exception|BaseException)\b|^[[:space:]]*except[[:space:]]*:' \
  --include='*.py' .
```

The narrow form is the trap, and it is the one that comes to mind.
Measured in this repo on 2026-08-23, `grep -rn 'except RuntimeError'` returns **2** hits where the form above returns **140** --- because `except Exception`, `except (RuntimeError, OSError)`, and a bare `except:` all catch a `RuntimeError` while none of them matches the literal string `except RuntimeError`.
A grep keyed on the type name is therefore a grep for the handlers that happen to *name* it, which is the same sample-for-population substitution the section above warns about.

That broader form is broader and still not exhaustive, so report it as what it examined rather than as the population: it misses `except(Exception):` with no space, two-space spellings, a tuple split across lines, and a dotted `except errors.RuntimeError:`.
None of those occurs in a `RuntimeError`-catching form in this repo today, which is why the 140 stands here and is not a general guarantee.

Then read what each hit does with it.
A handler that re-raises or exits is fine.
One that returns a default, returns `None`, or records a status and carries on is the case this rule is about.

The same-file case of this check is decidable, so a script runs it:
`python3 scripts/check-caught-raises.py` lists each new `raise` whose exception type a caller in the same file already swallowed
([ai-config#2105](https://github.com/Morrison-Lab/ai-config/issues/2105)).
It is advisory, since catching a helper's error is often right.
The cross-file case stays a reading task, since it turns on what each handler
then does.

- **Do:** run `python3 scripts/check-caught-raises.py` after changing what a Python function raises, and read each handler it lists.
- **Do:** grep for handlers of the NEW exception type before changing what a function raises.
- **Do:** read each handler's body, since only the ones that swallow matter.
- **Do:** reach for an exception the enclosing handlers do not catch when the point of the change is to stop something being swallowed --- `SystemExit` derives from `BaseException`, so `except Exception` misses it --- and confirm that from the grep rather than assuming it, since a bare `except:` and `except BaseException` do catch it.
- **Don't:** count an explicit `raise` as louder than the incidental error it replaced.
  That is a claim about the handlers, not about the raise.
- **Don't:** read a green suite as evidence, since the swallowing path is the one that does not fail.

(Morrison-Lab/ai-config#2086, 2026-08-23: a fix for a Windows cp1252 decode bug replaced an `AttributeError` from `None.strip()` with an explicit `raise RuntimeError(...)`, to name the decode failure rather than leave it incidental.
`_resolve_run_head_sha` in `scripts/check-pr-fully-clean.py` wraps its `run_cmd` call in `except RuntimeError: return None`, so the explicit error was swallowed and the caller went on to append `No review comment has been posted evaluating HEAD SHA ...`.
That is exit 1 **with** a `  - ` finding bullet --- exactly the shape [`fully-clean`](../workflow/fully-clean.md)'s crash test, `rc==1` plus the absence of bullets, cannot tell apart from a genuine verdict.
The `AttributeError` it replaced had escaped that catch and was at least loud.
An adversarial self-review caught it before merge.
The shipped fix calls `die()`, whose `SystemExit` no `except RuntimeError` intercepts.)

## A "safe because X never happens" comment needs its own counter-example before it ships

When a fix's safety rests on a claim that some input shape "never" happens or "is not realistic phrasing" --- a live finding won't describe itself this way, a user never types that --- construct the counter-example yourself and run it through the actual code before writing the comment, not after a reviewer does it for you.
The claim reads as reasoning, but it is a factual assertion about a population of possible inputs, and "I can't think of a case" is not the same evidence as "I tried to construct one and it didn't work."

The tell is a comment or docstring asserting "X is not realistic" or "this never happens in practice" sitting beside the exact regex or conditional whose safety depends entirely on that claim being true.
That is checkable, by this fragment's own ["run the claim instead of reasoning about it"](#when-the-runtime-is-available-run-the-claim-instead-of-reasoning-about-it) section above --- the difference here is which claim to run: not "what does this return", but "can I construct an input that breaks the thing I just asserted can't happen."

A single refutation is a normal review finding.
What makes it worth a rule of its own is a SECOND refutation of the same underlying ambiguity on the same fix, because that is the signal the first counter-example didn't generalize from --- a narrower patch closed the one case found without closing the *class* the case belonged to.

- **Do:** for every "X never happens" / "not realistic phrasing" safety claim in a comment, write the adversarial counter-example and execute the actual function against it before shipping.
- **Do:** treat a second reviewer refutation of the same underlying ambiguity as a signal to search for the general class of counter-example, not just patch the specific instance found.
- **Don't:** ship a safety claim in a comment that was reasoned about but never executed against an adversarial input.
- **Don't:** treat one fixed counter-example as proof the class is exhausted --- the next one can share its shape exactly.

(Morrison-Lab/ai-config#1762, 2026-08-20: a citation-stripping regex fix went through three review rounds.
Round 1 refuted the FIRST shipped claim --- "a genuine bold-labeled finding in parens is never blanked" (a co-occurring-wording gate) --- with a live finding that mentioned "the previous round" in its own text.
Round 2 refuted the SECOND shipped claim --- "a live finding does not describe itself that way" (adjacency alone) --- with a live finding re-raised across rounds using the identical citation syntax.
Only the THIRD version, which added an explicit resolution-wording requirement on top of adjacency, was approved ("Ready for merge"), with one narrow residual gap the reviewer explicitly judged non-blocking.
Both refuted claims were found by the reviewer executing a constructed counter-example, not by the author testing one first, despite this fragment's own execution-based verification section already existing in the corpus at the time either claim was written.)

## A comment beside a value you changed is part of the edit

Changing a literal --- a cap, a threshold, a timeout, a path, a flag --- edits every comment near it that states, computes from, or justifies that literal.
Read the neighbourhood before changing the value, and change the comment in the same commit.

The failure is easy to miss because nothing about it looks like an omission.
The changed line is correct, the diff is small and legible, and the surrounding comment is not in the diff at all, so a reader reviewing their own change sees only lines they meant to write.
What the reader does not see is the line that now contradicts them, and a stale comment is worse than no comment, because a reader trusts it exactly as much as the code.

Three things go stale at once, and they are worth separating because only the first is obvious.
The **stated value** is the visible half.
The **arithmetic derived from it** goes with it, so a comment reciting a product or a total is wrong by whatever factor the value moved.
The **justification** is the half that actually matters, because a comment explaining why a value was chosen frequently records a **prior incident** --- an outage, a resource exhaustion, a bug that motivated the limit.
Editing the value without reading that justification means changing a number whose reason you never learned, which is a different and larger mistake than leaving a stale sentence behind.

The corpus already states scoped versions of this and none of them fires here.
`memories/preferences.md` says to grep both code and comments when renaming a **concept**.
[`simplify`](../../skills/simplify/SKILL.md) calls a vestigial comment worse than none, as a cleanup pass rather than at edit time.
[`check-dependency-updates`](../../skills/check-dependency-updates/SKILL.md) says a stale comment beside a fresh SHA is its own bug, for **pinned dependencies** only.
The general case --- any literal, at the moment it is edited --- is what this section adds.

The condition is decidable from the diff alone, with no semantics: a literal leaves a changed line, and an unchanged comment line nearby still carries it.
So it is mechanized, per [`algorithmatize-checks`](../workflow/algorithmatize-checks.md), by `hooks/flag-stale-adjacent-comment.py`.
That guard **warns and never blocks**, because a comment quoting a value historically --- a changelog line, a "was N until ..." note --- is a real and common false positive it cannot distinguish from a stale assertion.
Reading the flagged comment is the whole of the response.
Confirming it is deliberately historical discharges the warning.

- **Do:** read the comment lines above and below a literal before changing it, and update them in the same commit.
- **Do:** search the whole file, then the repository, for the old value once you have changed it.
  `hooks/flag-old-value-elsewhere.py` names the lines of the same file after an `Edit`, and sees no other file and no change made by a shell command
  ([ai-config#3458](https://github.com/Morrison-Lab/ai-config/issues/3458)).
- **Do:** treat a comment that justifies a value as a record of a past incident, and find out what happened before overriding it.
- **Do:** recompute any arithmetic a nearby comment derives from the value.
- **Don't:** read "my changed line is correct" as the change being finished --- the line that contradicts it is the one outside your diff.
- **Don't:** dismiss the hook's warning without reading the comment it names.
  The false-positive case is confirmed by reading, not by assuming.

(`ucdavis/bcs#679`, 2026-08-20: `#SBATCH --array=1-25%6` was raised to `%20` in `data-raw/ab507bs-imp.sbatch`.
The four comment lines directly above went untouched, so they still said 6, their stated 192G total was now wrong by more than a factor of three, and they still recorded the incident that had motivated the cap --- an unbounded array previously drained a node with an unkillable process stuck on network I/O.
Only the directive line was ever read.
An AI reviewer returned "Needs more work" on the contradiction.)

## A disclosed gap next to an undisclosed one makes the second read as checked

When two adjacent comments each classify or assert something about the code, and only one of them labels its own uncertainty, the labelled one does not just describe itself --- it changes how the unlabelled one reads.
A reader (including the author, on a later pass) sees the careful hedging on the first claim and infers the same diligence was applied to its neighbour, precisely because the neighbour offers no hedge to notice.
Disclosure discipline applied unevenly within one change is worse than applied nowhere: an undisclosed guess sitting alone reads as a guess, while the same guess sitting beside a disclosed one reads as verified.

This is a distinct failure from stating a claim confidently in isolation.
The mechanism here is contrast: the disclosed neighbour is what manufactures the undisclosed claim's appearance of having been checked, so the tell is "does this comment have a sibling that hedges, right where this one doesn't."

- **Do:** when one classification in a group carries a disclosed gap (unmeasured, inferred, unattested), audit every sibling classification in the same comment or block for the same standard, not just the one already flagged.
- **Do:** state the actual evidence for a classification next to the classification itself --- "the repo's only evidence is X, which does not cover Y" --- rather than a bare assertion, so a reader can tell it apart from a measured fact without needing a neighbour's hedge as a contrast.
- **Don't:** leave one classification in a group stated as flat fact while a sibling in the same group is explicitly labelled as inference or unmeasured --- fix the labelling in the same pass that adds the disclosed one, not in a later round.
- **Don't:** treat "I disclosed the other gap" as having discharged scrutiny on the whole group;
  disclosure of one item says nothing about a different item's evidence.

(Morrison-Lab/ai-config#3707, commit `0a125ec`, 2026-09-17: a hook's dispatch-tool-name set carried two comments about names added on incomplete evidence.
One explicitly said "`collaboration.spawn_agent` is the name a reporter used for the interface in prose;
nothing here has measured it as the name a transcript carries" --- a disclosed, cited gap.
Three entries later, `manage_task` was classified retrieval-only with no such hedge, stated as settled fact, though the repository's only evidence for it (three files, two showing `Action='status'` and the third naming the tool with no `Action` at all) never covers the creation case the classification also assumes.
A review round found it by asking whether every classification in the group met the same bar the disclosed one had already set, not by doubting the `manage_task` line on its own.)

## A comment asserting the state of ANOTHER artifact is a claim with an expiry across commits

A comment asserting facts about *another* file, prompt format, or test expectation
(such as "prompts render the payload 3 spaces in",
"this field was removed as provably dead in helper X")
is a cross-artifact claim.
In a multi-commit PR where designs iterate across review rounds,
modifying the referenced file immediately expires the comment in the other file.

Because the comment is in a different file from the code change,
single-file adjacent-comment linters (e.g. `hooks/flag-stale-adjacent-comment.py`,
which checks a 10-line window in the modified file)
cannot flag it,
and the diff of the modifying commit does not contain it.
Worse,
a stale test comment pointing readers away from the test pinning a restored feature
actively misleads reviewers.

- **Do:** grep for cross-artifact references, format descriptions,
  and justification comments across the repository when updating a shared data
  format or reversing a prior round's deletion.
- **Do:** audit explanatory comments in test files when restoring logic
  that an earlier commit removed.
- **Don't:** rely on 10-line adjacent-comment hooks to catch stale claims about
  other files.

(Measured on PR [#2736](https://github.com/Morrison-Lab/ai-config/pull/2736)
commit `c725c449`:
after restoring `commit_sha` in `scripts/check-pr-fully-clean.py`
and making reviewer payloads flush-left,
comments in `scripts/test_check_pr_fully_clean.py`
and `scripts/lib/review_payload.py`
still asserted the old, opposite states.)

## Matching values is not matching roles

When checking whether our code follows a reference implementation, confirm the
matched quantity plays the **same role** in both systems.
Equal values are not agreement.

The failure is a `grep` for a constant that finds it in the reference and
stops there.
Two things make it more persuasive than an ordinary bad lookup.
A matching number feels like *verification* rather than inference, so the
check feels finished the moment the grep returns.
And the coincidence is often structural rather than lucky: when both
quantities derive from the same underlying schedule, geometry, or protocol,
they are *bound* to share values while meaning different things --- which is
exactly when this error is likeliest and least visible.

Read what surrounds the match rather than the match alone.
One line of context usually names the role: the comment above it, the
assignment target, the procedure it feeds.
Then state the role in the finding, since "the reference uses 18 months to
filter exams and we use it as a readout horizon" is falsifiable while "the
reference uses 18 months too" is not.

Be most careful when the match *confirms* something already decided.
A coincidence that agrees with the expected answer gets less scrutiny than a
surprising one, and it arrives at the moment it will be acted on.

- **Do:** name what the number does in each system before reporting agreement.
- **Do:** treat a shared origin as grounds for more care, not as corroboration.
- **Don't:** conclude one implementation follows another because a constant
  appears in both.
- **Don't:** relax the check because the match supports a decision already
  taken.

## A docstring that explains why, but not how, misattributes the mechanism

A docstring can be entirely correct and still hide a dead parameter, if it states the *reason* a behaviour holds without saying *how* the code produces it.
A reader --- including the author, in self-review --- fills the gap with whatever is nearest at hand, and the nearest thing is usually a parameter sitting right there in the signature.

The shape: a function takes a parameter the body never reads, and a comment or docstring above it explains a real, correct fact that sounds like it depends on that parameter.
"The root file is excluded because `--root-char-cap` already governs it" is true.
It does not say the exclusion is implemented by checking depth, so a reader credits the unused `root` argument with doing the excluding, when a `depth > 0` filter elsewhere does the actual work.
Nothing about the sentence is false, which is what makes it survive review: there is no wrong claim to catch, only a mechanism the sentence never names.

This is not the same failure as [`reuse-docs-and-args.md`](reuse-docs-and-args.md)'s doc-reuse rules, which are about a docstring going stale relative to the code it describes.
Here the docstring is accurate throughout --- the gap is that it explains a fact instead of a mechanism, and an unrelated parameter absorbs the explanation by proximity.

The check is to ask, of every sentence justifying a behaviour, whether it names the line, branch, or filter that produces it.
A sentence that would still read true with the parameter deleted is explaining the *why*, not the *how*, and the parameter it sits beside is a candidate for being unused.

- **Do:** state the mechanism a docstring is invoked to justify --- the actual line, branch, or filter --- not only the reason the behaviour is correct.
- **Do:** check whether a nearby parameter is actually read by the code the docstring describes, whenever the docstring explains a fact rather than a mechanism.
- **Don't:** treat a docstring as covering a parameter's purpose merely because it explains something true about the parameter's neighbourhood.
- **Don't:** read "the docstring makes sense" as evidence a parameter is used --- a correct sentence can justify behaviour that a different part of the function actually implements.

(Morrison-Lab/ai-config#1406: `render_fragment_caps(files, root, cap)` carried a docstring reading "The root file is excluded because `--root-char-cap` already governs it," and `root` was never referenced in the function body --- the exclusion was a `depth > 0` filter.
Caught as a non-blocking review note.
Restating the docstring to name the depth filter made the parameter visibly redundant, and it was removed.)

## A rationale can be false while the code it justifies is correct

The section above covers a docstring that is **true and incomplete**.
This is a related but distinct failure: a comment, docstring, or PR rationale
that is **explicitly false**, sitting beside code that works.
The contrast is omitted mechanism versus incorrect explanation, and it is
worth keeping sharp, because a rationale that merely *understates* how
something works belongs to that section rather than this one.

The pairing matters because the two are told apart only by checking, and
nothing about either one feels like a claim while you are writing it.
A rationale is written in the same breath as the code, from the same
understanding, and it inherits the code's air of having been verified ---
the code was tested, so the sentence about the code feels tested too.
It was not.
Tests exercise behaviour, and a rationale is a claim about *why* the behaviour
holds --- so an ordinary behavioural test can pass with the explanation still
false.

The failure has a signature worth learning:

- **The artifact is right, so nothing fails.**
  No check goes red and no output is wrong, so the defect is invisible to the
  behavioural checks a change normally runs.
- **The claim is checkable in seconds**, and usually by a command adjacent to
  what you already ran --- reading the function's documented defaults, grepping
  the file you cited, checking which commit introduced a line.
- **It survives review** unless a reader independently verifies the claim,
  because the natural review question is whether the code works.

**A rationale that reasons about defaults is particularly easy to get wrong**,
because the default is the thing you did not write and therefore did not think
about.
"Safe here, because the caller validates the input" is false when the caller
validates nothing and the safety comes from a filter further upstream ---
and note that the code is still safe, which is what makes it an instance of
this pattern rather than of a bug.
Deleting the sentence would leave a correct program; keeping it teaches the
next reader to protect the wrong invariant.
Read the signature and the call site rather than the intent.

The check is one question per justifying sentence:
**what command would show this false?**
If a command exists and takes seconds, run it before the sentence ships.
If none exists, the sentence is not a rationale but a guess, and should be
written as one.

- **Do:** run the deriving command for a rationale's factual claim --- the
  documented defaults, the introducing commit, the cited file's text --- and
  publish it beside the claim where the claim is load-bearing.
- **Do:** treat a sentence explaining *why* code is correct as unverified until
  checked, however thoroughly the code itself was tested.
- **Don't:** let a rationale inherit the code's credibility --- the tests
  covered the behaviour, never the explanation.
- **Don't:** reason about a call's semantics from its intent when its
  **defaults** decide them.

**Not decidable by a guard, though partly checkable by hand.**
The condition is "a sentence asserting why code behaves as it does is false",
and deciding it means evaluating the claim against the world, which no
transcript-scoped trigger can do.
A cue-word proxy --- `because`, `so that`, `rather than` --- would carry
unacceptable error in both directions: it fires on correct rationales that use
those words, and misses false ones that do not.
That is a claim about a *truth detector*, not about checkability in general.
The specific checks named above --- reading documented defaults, grepping a
cited file, finding the commit that introduced a line --- are exactly the
mechanical steps that settle individual instances, and they are why this is a
review question and a self-check rather than a guard.

(Measured 2026-08-21, three instances in one session, each caught by a
reviewer rather than by any check, and in each the artifact itself was
correct.
A fragment's prose about a hook attributed an omitted gate to "earlier fixes
rather than the original design", where `git log -S` put it in the hook's own
first PR, ai-config#1566 (ai-config#1860).
The gate was real and the hook was right; only the sentence about where it
came from was wrong.
`fully-clean.md` said a checker "annotates duplicated names automatically",
where it annotates only the lines it reports, never a passing one ---
which was the very case the passage illustrated (ai-config#1870).
And a PR rationale justified a reword by saying "the same entry already uses
the long form", where the entry used the abbreviation (ucdavis/bcs#725).

A fourth candidate was dropped on review, and the reason is instructive.
An R helper's comment claimed it used R's own regex engine "rather than
reimplementing the matching and risking a divergence", while calling `grepl()`
with defaults that are case-sensitive POSIX ERE, against `.Rbuildignore`
patterns that Writing R Extensions specifies as Perl-like and
case-insensitive (ucdavis/bcs#720).
That looks like this section's pattern and is not: the **code** diverged from
the semantics it was implementing, so the artifact was not correct, and the
sentence stayed arguably true while omitting which mode was selected ---
which is the preceding section's failure, not this one's.
The test of membership is whether the artifact would still be right once the
sentence were deleted.)

## A false rationale can also be load-bearing, and then the code is wrong too

The section above is the harmless case: the rationale is false, and the code
stays correct once you delete the sentence.
This is the other branch of the same failure, and it is the more dangerous
one, because nothing about writing the rationale marks which branch you are
on.

Here the false claim is not decoration beside working code --- it is the
**justification the code was built from**, so the code encodes the same
error the sentence states.
Deleting the sentence does not fix anything; the wrong behaviour is still
there, now with no comment explaining why someone thought it was right.
The test from the section above still separates the two: would the artifact
stay correct with the sentence gone?
Here the answer is no.

The check is identical to the harmless case --- find the command that would
show the claim false, and run it before the sentence and the code it
justifies both ship --- but the stakes are higher, because review of the
harmless case only costs a stale comment, while review of this case has to
catch an actual defect that reads as deliberate and documented.

- **Do:** ask, for every rationale a change depends on, whether the code
  would still be correct if the rationale turned out false --- not only
  whether the rationale itself is checkable.
- **Do:** run the deriving command before the rationale becomes the reason a
  branch, precedence order, or early return exists in the code.
- **Don't:** treat a rationale that sounds like a general property of a
  well-known tool (git, a stdlib function, a language's own scoping rules) as
  needing less verification than an unfamiliar one --- familiarity is not
  evidence.

(Measured 2026-09-05, `hooks/flag-stale-branch-mutation.py`
(ai-config#3205): a docstring justified treating `git checkout <name>` as
ambiguous whenever a same-named local branch and tracked file both exist, on
the claim that "git itself refuses without `--`" in that case.
[`memories/git.md`](../../memories/git.md)'s "`git checkout <name>` prefers
an existing local branch over a same-named file, and does not refuse"
section has the measurement: git 2.50.1 does not refuse, and resolves to the
branch.
The rationale was not decoration --- the hook's disambiguation order was
built to match it, so the false claim produced code that dropped a real
branch selection from tracked state and false-positived on the very next
ordinary commit, the same failure mode the heuristic existed to prevent.
Caught and fixed before merge, so the shipped hook implements the correct
precedence; the false rationale never reached `main`, but it did reach a
draft of the code that acted on it.)

**Second occurrence, 2026-09-17, `ai-config#3737` round 9, and the false
claim is about what a POSITION anchor excludes rather than about a git
command.**
`hooks/warn-unmeasured-capability-claim.py` gates a forge-write command on
one of several position-anchored regexes (`RX_COMMENT_POST`, `RX_GLAB_POST`,
`RX_GH_CREATE_EDIT`), each anchored with `(?:^|[;&|\n])` so the command must
start a line or a statement.
A comment beside the gate reads: "Each shape is position-anchored, so prose
or a heredoc quoting the command does not count as issuing it."
That is false for the heredoc half, and the code built from it is wrong in
exactly the way the belonged-elsewhere case above is not: a `cat <<'EOF' ...
EOF` heredoc's body is literal text whose every line begins right after a
`\n`, which is the same character the anchor accepts as a line start, so a
heredoc merely documenting a `gh pr comment` invocation is read as issuing
one.
Reproduced directly: `RX_COMMENT_POST.search()` against a heredoc body
quoting `gh pr comment 123 --body "hi"` inside a `cat <<'EOF2' > /tmp/notes.md`
block returns a match at the embedded line, confirming the gate fires on
exactly the case the comment says it does not.)

## A reported digit finer than its Monte Carlo error is a claim about precision

A simulation estimate arrives with a standard error, and the number of digits
you print asserts that the estimate resolves them.
It usually does not, and the check is arithmetic: compare each reported digit
against the MCSE sitting in the same table you read the estimate from.

**Where a closed form exists, it supplies the values and the simulation
validates it.**
The two answer different questions.
The simulation establishes *that* a derivation describes the system; once it
does, the derivation supplies the numbers, because it carries no Monte Carlo
error and the estimate does.
Reporting the estimate at that point throws away precision the derivation
already gave you, and rounds noise into the last digit as though it were
signal.

The instinct that produces this is worth naming, because it sounds like
rigour: a measurement feels more honest than an argument, since it came from
the system rather than from reasoning about the system.
That is true of *whether* the relation holds and false of *what its values
are*.

Look for the closed form before reaching for replicates, too.
A generator assembled from standard pieces --- a beta-binomial draw, a
mixture, a deterministic map --- usually has one by construction, and finding
it is cheaper than the simulation that would estimate it.

- **Do:** compare every reported digit against its own MCSE before publishing.
- **Do:** report derived values and cite the measurement as corroboration,
  once a closed form fits.
- **Do:** ask whether the quantity has a closed form before designing a
  simulation to estimate it.
- **Don't:** round a noisy estimate to three digits because it is "what was
  measured" --- the rounding asserts a precision the estimate does not have.
- **Don't:** treat a measurement as the more conservative choice; where a
  derivation is available, it is the less precise one.

(Measured on
[ucdavis/matt.contracts#2](https://github.com/ucdavis/matt.contracts/pull/2),
2026-08-23.
A generator's realized ICC was reported as 0.011 / 0.018 / 0.032 from 12
replicates.
The relation is exactly derivable ---
`((1-p)/(2-p)) * (rho + (1-rho)/m)`, which is `0.0037234 + 0.1452128*rho` at
the parameters in use --- and three published figures were wrong against it:
0.032 for 0.032766, and ratios of 4.5 and 6.2 for 4.552 and 6.104.
The ICC estimate behind the first of those was `0.032131` on 12 replicates,
with a Monte Carlo standard error of `0.00087`, against a derived `0.032766`.
The estimate therefore sat 0.73 standard errors from the derived value ---
squarely inside its own noise, and unable to discriminate 0.032 from 0.033 in
either direction.
The two ratios are functions of that same estimate and inherit the problem.
The standard error was in the same table the estimate was read from.
Tracked as
[ai-config#2028](https://github.com/Morrison-Lab/ai-config/issues/2028).)

## What to report

For each issue found, state:

1. **Whether it's strategic or tactical.** The fix differs: a strategic
   mistake needs a different approach; a tactical mistake needs a
   correction within the existing approach. Don't file "the algorithm is
   wrong" when the algorithm is right and only a line of it is wrong, or
   vice versa.
2. **The specific line or function**, and what's wrong with it.
3. **The basis for the judgment** --- cite the source checked (a paper, a
   spec, a package's reference implementation, a hand-worked example) so
   the finding can be verified without re-deriving it.

Distinguish blocking correctness issues from optional "there's a better
approach" suggestions, and don't let a plausible-looking implementation pass
unchecked just because it runs without error.

## When a fix changes what code COMPUTES, sweep everything that DESCRIBES it

The section above covers a literal and the comment beside it, and mechanizes
that with a ten-line window in one file.
The commoner and costlier version is wider on both axes: a fix changes what a
value *means*, and every place that describes the old meaning survives ---
docstrings hundreds of lines away, a user-facing message template, a catalog
row in `README.md`, sibling prose in other directories.

**It recurs across rounds of one review**, which is the tell.
The description sites are not one set: fixing the ones you remember leaves the
ones you did not, so each round closes some and reveals more, and each round
feels like the last one.

Measured on [ai-config#1884](https://github.com/Morrison-Lab/ai-config/pull/1884),
2026-08-21, where the same defect was filed three times:

| round | fixed | still describing the old behaviour |
| --- | --- | --- |
| 3 | the comparison (`HEAD` -> the pushed ref) | the warning's label, the docstring's classification table, the `README.md` row |
| 5 | the warning's label | the remediation *commands* in the same message |
| 6 | the remediation commands | the same-branch test underneath them |

Every intermediate state had correct code, a green suite, and a description
that contradicted it.
The reviewer's own summary of round 5 named it exactly: the label was fixed
"precisely because" of the case at hand, "but the sibling block ... never got
the same treatment".

**Advice is behaviour when a reader runs it**, which is what raises this above
tidiness.
Round 5's stale text was not a comment: it was the remediation the guard printed,
and following it literally would have merged the wrong branch.
A description that a reader *acts on* is a second implementation of the same
logic, and it needs the same fix.

**Derive the sites, do not recall them.**
The population is every occurrence of the old concept, so grep for it rather
than revisiting the places you remember writing:

```bash
git grep -n "HEAD" -- hooks/ shared/ skills/ README.md CLAUDE.md AGENTS.md
```

Then ask of each hit whether it asserts the behaviour you just changed.
This is [`metacognitive-monitoring`](../workflow/metacognitive-monitoring.md)'s
scope claim applied to your own diff: check the population, do not recall it.

**Assert the message, not just the verdict.**
A suite that checks only *whether* a guard fires cannot see *what it says*, so
a wrong message survives every green run.
Where output is advice, pin its content --- ai-config#1884's `LABEL_EXPECT`
asserts both the label and the emitted commands, and the mutation clauses that
revert each one flip a case rather than nothing.

- **Do:** grep for the old concept across the whole repo after changing what a
  value means, and re-read every hit.
- **Do:** treat a printed remediation as code, and test its content.
- **Do:** expect several rounds when a reviewer files this once --- the sites
  you did not fix are the ones you did not remember.
- **Don't:** read "the computation is right now" as the change being finished.
- **Don't:** rely on an adjacent-comment guard for this; its window is ten
  lines and one file, and these sites are neither.

## A comment describing HOW a mechanism works survives the mechanism, and a superset replacement leaves no test able to catch it

The section above covers a fix that changes what code *computes*, where the remedy is to grep for the old concept across the repo.
This is the case that remedy does not reach: a fix that changes *how* a mechanism works --- a narrower scan widened, a shared helper given a second caller and then only one, a data structure retired --- while the comment documenting the old design stays in place, worded exactly as it was.

**Nothing turns red.**
The widened mechanism is a superset of the one it replaced: every assertion the old design satisfied, the new one satisfies too, plus more.
So the suite that passed before the change passes after it, and it passes identically whether the nearby comment was updated or not.
Only a reader notices, and a reader is exactly who consults the comment *before* touching the mechanism it describes --- which means the miss is most costly at precisely the moment it matters.

Three confirmed instances from one PR, `Morrison-Lab/ai-config#2668` (`_strip_posted_aside`'s re-raise veto, `scripts/check-pr-fully-clean.py`): a block above `_RERAISE_VOCAB` said the veto scans "the containing sentence BACKWARD and its containing paragraph FORWARD" after the scan had moved to the whole containing section in both directions;
a block above `_SENTENCE_END_RE` said the regex was "shared by the citation-aside veto and the negated-resolution guard" after the veto stopped using it (it moved to bisecting heading positions, leaving `_sentence_start_before` with exactly one caller);
and a third comment still named `_paragraph_starts` and `_paragraph_ends`, two variables a later commit in the same PR had already deleted.
All three were caught, but not by the suite: the third was a reviewer's non-blocking nit in the PR's own final review round and still shipped as-is (no fix for it existed to lose), while the first two were never raised in any of #2668's review rounds at all.
All three surfaced only in a later retrospective sweep, `Morrison-Lab/ai-config#2722`, and were fixed in the follow-up PR it produced, `#2726`.

**The sweep method matters more than the instance count.**
Two successive attempts at collecting these each missed at least one, because grepping for the vocabulary of the comments written in the *current* round finds those comments and misses ones written earlier in different words --- "shared by" and "scans ... backward ... forward" do not share a token with each other, let alone with whatever a third, older comment happened to say.
The sweep that worked instead enumerated the *mechanisms* (the re-raise veto, the shared regex, the paragraph-bound variables) and read every comment touching each one, structurally rather than lexically.
This sharpens the "derive the sites, do not recall them: grep for it" prescription in the section above: grep is the right instrument when the *sites* are unknown but the *word* naming the changed concept is stable;
it is the wrong one when the word itself has drifted across rounds, because the search inherits the same blind spot as recall did.

**Record why the abandoned design was abandoned, not only what replaced it.**
A comment that says "the veto scans the whole containing section" is already accurate, but it gives a future reader no reason not to narrow it back to a sentence-and-paragraph window --- the exact design this PR spent several rounds proving unsafe.
Naming the failure the narrower version had is what stops it from being reintroduced.

- **Do:** when a fix replaces *how* a mechanism works, enumerate the mechanisms touched and read every comment referencing each one --- not just the comments using the new round's own vocabulary.
- **Do:** state, in the updated comment, why the retired narrower design was unsafe --- not only what the current one does.
- **Don't:** trust a green suite as evidence a mechanism-describing comment is current;
  a superset replacement passes every old assertion by construction, comment or no comment.
- **Don't:** grep for the concept's *current* name and call the sweep complete --- an older comment describing the same mechanism in different words is invisible to that search.

## Replacing a mechanism: enumerate what the OLD one handled, not what the new one adds

Swapping one implementation for another is not the same review problem as writing one.
The new code gets read on its own merits and looks better, because it *is* better along the axis that motivated the swap.
The set of cases the old one handled and the new one does not is absent from the replacement by construction, so reading the new code cannot surface it.

The tell is a justification that enumerates **only the gains**.
A comment or commit message listing three ways the replacement is superior, with nothing about what it gives up, is not a summary of the trade.
It is one side of a ledger presented as the whole.
It reads as thorough precisely because it is specific.

So derive the old one's coverage from the old one's own source and check each case against the new one.
Where the code being replaced is itself a pattern, that pattern is the enumeration: a regex's alternations, a table's keys, a dispatch dict's entries.
Turn each entry into a test case, so the coverage claim is asserted and not merely reasoned about.

The enumeration disappears from the working tree when the change lands, which is what makes the loss feel permanent --- but it is still in history.
`git show <pre-change-commit>:<path>` prints it.
Finding that sha is the only fiddly part, and it is worth saying plainly that it is **not** always the commit before the PR: a replacement landing mid-PR has its own predecessor inside the same branch.
Derive it rather than assuming.
`git log --oneline -- <path>` names the commits that touched the file, and the one before the swap is the one to read --- but check how the repo merges before trusting that list, because a squash-merging repo collapses a PR to a single commit and the mid-PR predecessors never appear in it.
Where that is the case, reach them by sha through the PR's own ref, which a default clone does not fetch --- and note that fetching it is only half the route.
`git fetch origin refs/pull/<n>/head` writes `FETCH_HEAD` and no persistent ref, and a bare `git log --oneline -- <path>` still walks `HEAD`, so it lists the same squash it listed before.
Name the ref you just fetched: `git log --oneline FETCH_HEAD -- <path>`.
Fetch into a durable ref (`refs/pull/*/head:refs/remotes/pr/*`) if you want it to survive the next fetch.

This is [`check-purpose-before-reusing`](../workflow/check-purpose-before-reusing.md)'s "mirror failure" section pointed at a **replacement** rather than at a sibling.
That one governs a new check written *beside* an existing one, where the guards to mine are still in the tree.
Here they are in the diff's own deleted lines.
[`challenge-redundant-content`](../workflow/challenge-redundant-content.md)'s "inverse failure" section is the third case, where consolidation *gains* a trigger rather than losing one.

Measured 2026-08-22 on [ai-config#1932](https://github.com/Morrison-Lab/ai-config/pull/1932).
A regex push-detector in a `PreToolUse` hook --- at the time of writing on that PR's branch rather than on `main` --- was replaced by the shell-parsed detector from a sibling hook, correctly, on the DRW grounds the replacing comment itself cited.
That comment block named three cases the new detector handled better --- `git -C <dir> push`, `git -c k=v push`, and excluding the two forms that re-head nothing --- and none of the cases it dropped.
The deleted `KEYWORD_PREFIX` alternation had covered twelve shell prefixes, and the deleted `GIT_PROG` pattern had covered an unexpanded `$GIT` or `${GIT}` program token.
The detector stopped recognizing those forms, so a push written that way was not treated as a push at all and passed the guard unexamined --- among them a `for ... do` retry loop, an `if !` or `while !` guard, a brace group, a bare `!`, and a `sudo` prefix.
Later rounds restored them, and the restoring comment says outright that dropping them "was a REGRESSION rather than a simplification".
The alternation listing all twelve was in the deleted lines the whole time.

- **Do:** read the replaced code for its case list, and check the replacement against each one.
- **Do:** add a test per entry in that list, so the recovered cases are asserted and not argued.
- **Do:** derive the pre-change sha from the file's own history where the repo's merge style preserves it, and from the PR ref where it does not --- never assuming it is the PR's base.
- **Do:** state what the swap gives up alongside what it gains, even when the answer is nothing --- an explicit "nothing" is checkable and an omission is not.
- **Don't:** accept a justification that lists only improvements.
  The cases it is silent about are the ones nobody will look for.
- **Don't:** read a passing suite as covering the difference.
  The suite was written against the old behaviour's *intent* rather than its edges, so a dropped case usually has no test until you write one.

**A generalization loses properties of the matching FORM, which the case list does not contain.**
The section above says to derive the old mechanism's coverage from its own source, and that where the replaced code is a pattern, "that pattern is the enumeration: a regex's alternations, a table's keys, a dispatch dict's entries".
That instruction is right and it is not sufficient, because the second occurrence lost something the enumeration never held.

Replacing a four-name alternation with a structural regex is the case:

```
<(task-notification|system-reminder|wake|command-name)\b     the old one
<[A-Za-z][A-Za-z0-9_-]*(?:\s[^>]*)?>                         the new one
```

Every one of the four names still matches, so enumerating them --- exactly as prescribed --- reports full coverage.
What went missing is the `\b`: the old form matched on a word boundary and so needed no closing `>`, while the new one requires one.
A truncated opener stopped being recognized, and the resulting fail-open was found by a reviewer rather than by the coverage check.

The asymmetry is worth naming.
An enumeration's **entries** are visible in the deleted lines, so the prescribed check finds them.
Its **form** --- an anchor, a flag, a boundary, a greediness, a case sensitivity --- is a property of how the entries are matched, and it survives no entry-by-entry comparison, because each entry passes.
A generalization is exactly the change most likely to alter the form while preserving every entry, so the two directions of scrutiny are complementary rather than redundant.

Read the two patterns side by side and ask what the old one accepted that the new one does not, rather than which of its cases the new one still covers.
The question is answerable by execution: run both over a corpus that includes malformed and truncated inputs, and diff the accepted sets, per Pattern 15's base-parity rule in [`mistake-patterns`](../../memories/mistake-patterns.md).

- **Do:** diff the old and new patterns for anchors, boundaries, flags and greediness, not only for the cases they enumerate.
- **Do:** feed both the malformed inputs, since a form difference shows on inputs no entry describes.
- **Don't:** read "every old entry still matches" as coverage --- that is the check a generalization passes by construction.

(Measured 2026-08-28 on [ai-config#2539](https://github.com/Morrison-Lab/ai-config/pull/2539).
The generalization was itself the fix for a prior fail-open, and it shipped with the four names checked and the boundary unexamined.
It became the tenth certification fail-open of that PR, and the reviewer's reproducer was one line: a tag opener with no closing bracket anywhere in the block.)

## Two literals for one concept drift apart inside a single session

When two separate regexes, literals, or parsers match the same syntax or concept
(such as harvesting a token at one site and scanning for trailing content
after that token at another),
modifying one site in response to a review finding causes them to drift apart.

A relaxed matcher accepts an input that the second matcher rejects,
causing unexpected `None` dereferences, missed checks, or silent inconsistencies.

- **Do:** hoist duplicate literals or regexes for the same concept into a single
  shared constant or helper, or assert their identity.
- **Don't:** maintain two separate regex literals for the same concept across
  multiple checks in the same file.

(Measured on PR [#2736](https://github.com/Morrison-Lab/ai-config/pull/2736)
commit `5dfd3883`:
`parse_review_verdict` in `scripts/pre-push-review.py` used two separate regexes
for `Reviewed-Commit:`;
loosening one to accept bold and spaced formatting while replacing the other with
a line scan caused `last_fp` to stay `None` on loosened inputs,
raising an `AttributeError`.
This is the single-constant counterpart to the sibling-audit rule in
[What to check](#what-to-check) above
("When one parser construct becomes tolerant of a condition, audit its siblings for the same condition"):
where that rule prescribes sweeping distinct constructs that parse the same syntax class,
this one prescribes eliminating duplicate literals for the exact same construct outright.)

## Prose about your own tests and instruments overclaims by default, and it can be the dominant finding class

Every section above treats one claim at a time --- a mutation that did not apply, a needle already present, a count asserted rather than derived.
Across a long review it compounds into something worth naming on its own: a PR whose *code* was correct within a round or two can still take many more rounds to land, because nearly every remaining finding is a **claim about the code's own tests**, not a defect in the code.

The claims that keep failing this way share a shape --- each is a sentence about the session's own instruments, and each is cheap to write and expensive to check, so the writer settles for plausible:

- A "superset" relation between two mutations or two test arms, asserted rather than run.
- A phrase attributed to a rendered or generated artifact ("the docstring says X", "the comment lands in paragraph Y") without rendering it and looking.
- A coverage claim scoped with "the only arm that ..." when a neighboring arm was never checked against the same input.
- An enumeration claimed exhaustive ("two cases: A and B") when a third case exists in the code (an `||`, an early return, an alternate branch) and was simply not looked for.
- A count in prose ("four mutations were confirmed") that does not match the count of items actually named in the surrounding paragraph.

None of these is a hard error to catch in isolation --- each reads as a small, plausible aside in a paragraph that is otherwise doing real work, which is exactly why they survive a first self-read and only surface once a reviewer tries to reproduce the specific claim.

The remedy is the same one this file gives for code: run the thing before describing it.

- **Do:** run the mutation and the ablation before asserting a superset or coverage relation between them.
- **Do:** render the artifact (the docstring, the generated message, the diff) and grep or read it before saying a phrase appears in it.
- **Do:** enumerate the actual branches in the code (grep for the operator, walk the `if`/`elif`/`else`) before writing "the only case" or "two cases".
- **Do:** count the items you are about to name in a sentence, and match the stated count to that count.
- **Don't:** treat a plausible-sounding claim about your own tests as needing no check merely because it is about testing infrastructure rather than about the feature --- it is exactly as checkable, and exactly as likely to be wrong.
- **Don't:** read "the code is right" as "the PR is ready" while claims about the code's own verification remain unmeasured.

(A session working in `Morrison-Lab/gha` recorded the incident that produced this section in its own local `prose-about-my-own-tests-overclaims.md` --- project-local Claude Code auto-memory, not a file committed to any repository, so there is no link to give here: roughly eleven adversarial review rounds on one PR, where the code was correct by round two and every one of the remaining rounds found a claim of exactly the shapes listed above.)

### A parity fixture that omits the dimension where the two sides differ

A parity test compares two implementations that must agree, and its value is entirely in the **inputs it feeds them**.
When the body list omits the one dimension on which they actually diverge, the suite reports agreement forever, and reports it in the vocabulary of a cross-check --- which is stronger-sounding than an ordinary test, and so displaces the scrutiny an ordinary test would have drawn.

It is not a weak test.
It is a test of the wrong population, and the population is invisible in the result: "parity holds over the matrix" and "parity holds" differ by a clause nobody reads.

Measured 2026-09-14/15 on `plugins/ai-config/enforce-mwc-review-gate.py` (ai-config#3629).
The gate transcribes `scripts/lib/review_payload.py` because it must stay import-free, and `ReviewPayloadParityTests` compared the copy against the original over a matrix of payloads and body shapes.
Every body in that list was unfenced.
The copy had no code-region masking at all --- the single dimension on which the two implementations differed --- so the parity suite agreed on every input while an unclosed fence quoting the reviewer prompt's own CLEAN template overrode a genuine NOT_CLEAN verdict and flipped the merge gate to allow.
137 tests passed throughout.

The check is one question asked of the fixture rather than of the code: **name the dimension on which these two could differ, and point at the input that exercises it.**
Where the answer is a shrug, the parity claim is about the matrix and not about the implementations.
A negative control does not rescue it either --- a control proves the detector fires somewhere, and this fails by never reaching the axis at all, which is [`derive-dont-enumerate`](../workflow/derive-dont-enumerate.md)'s coverage gap wearing a test's clothes.

- **Do:** enumerate the axes on which two implementations could diverge, then show the fixture entry for each.
- **Do:** delete one side's distinguishing mechanism and confirm the parity suite reddens --- the mutation that matters is on the axis, not on the code in general.
- **Don't:** read "the parity suite passes" as "the implementations agree" until the matrix has been checked against the axes.
- **Don't:** trust a cross-check more than a unit test merely because it names two artifacts;
  a cross-check over the wrong inputs is weaker than either.

### "Over-X is the safe direction" is a claim about the CONSUMER

A guard that cannot decide a case has two ways to be cautious, and choosing between them feels local: blank more text, or conclude less from it.
The argument for the first is usually stated as a one-liner --- over-masking is safe, the worst case is a verdict we hide --- and that sentence is not about the code writing it.
It is about what the caller does with the result.

Measured on the same PR, twice, in opposite directions.
`blank_comment_regions` swallowed everything after an unparseable payload on the argument that a hidden verdict classifies `ambiguous` and `ambiguous` denies.
`evaluate` vetoes only on `not-clean` and `stale`, so an ambiguous verdict beside a standing human APPROVED review **allows** --- and the blank added for caution discarded a reviewer's stated "needs more work" and merged the PR.
The repair was to move the asymmetry: withhold what the text may CONCLUDE (a clean reading) rather than erase the text, since leaked payload text can only ever manufacture a false clean while prose stating a finding must stay readable.

The generalization is worth more than the instance.
Before writing "the safe direction is X", name the consumer of this value and the branch it takes for each outcome.
Where an outcome has two consumers that disagree --- as `ambiguous` did --- the blanket claim is false for one of them, and the safe move is the one that is safe in every branch rather than in the one that came to mind.

- **Do:** trace the value into its caller and state what each outcome does there, before calling any direction safe.
- **Do:** prefer narrowing the conclusion to destroying the evidence;
  the first is reversible by a later reader and the second is not.
- **Don't:** assert a safety property of a return value from inside the function that produces it.
- **Don't:** treat a fix in the cautious direction as exempt from the review a fix in the permissive direction would get --- two of this PR's seven fail-opens were introduced by the fix for the previous one.

## An allowlist the input can name is not an allowlist

On 2026-11-19 the push hook's runner for bundled checks ([#5881](https://github.com/Morrison-Lab/ai-config/pull/5881)) went through about ten review rounds before one came back clean, and most of them found the same kind of flaw in a new place.
Each guard limited one thing the workflow line chose, and left another choice open.

- The variable prefix came from the line's own `*_BASE_REF` key, so `LD_BASE_REF` admitted `LD_PRELOAD`.
- The script was any `.gha/*.py` the line named, so it could pick a gha script that renders the repository.
- The gha ref came from the workflow, so a commit sha could name a fork's code, and `..` named a directory the cache cleanup then deleted.
- The line could set any variable under its own prefix, so `TYPOS_BIN_DIR=tools` ran a binary from the pushed repository.
- The line passed arguments to its script, so `--output-markdown /home/<user>/.bashrc` wrote over a file outside it.
- The line chose its variables' values, so `PHI_BASE_REF=--output=<path>` became a `git diff` option that wrote a file.
- The value check read the raw string, but the checks strip and split it, so `' /etc/passwd'` and `'x /root/.netrc'` passed a test for a leading `/`.

Probes that kept the check's real prefix (`CAW_`), script, arguments and values passed every round.
A bundled line still names its check, its prefix, a gha tag or branch, and its values.
What the hook now holds itself is the shape of each.

- The script is that check's own, with no arguments.
- Variables come only from a fixed list of suffixes.
- Each suffix has a closed form of value, checked after splitting as the checks split it.
- The ref has no `..` and is not a commit sha.

The prefix still comes from the line, checked only for its shape and against a list of refused prefixes.
Nothing ties it to the named check, so `X_BASE_REF` passes with `check-avoided-words`, and the hook does not yet follow the **Don't** below ([#5955](https://github.com/Morrison-Lab/ai-config/issues/5955)).
A committed symlink can still lead a check out of the repository ([#5948](https://github.com/Morrison-Lab/ai-config/issues/5948)).
The `uses:` route still accepts a commit sha ([#5933](https://github.com/Morrison-Lab/ai-config/issues/5933)).
Limiting variable names was not enough while the line chose which program read them, limiting the program was not enough while the line chose its arguments, and limiting both was not enough while the line chose the values.

- **Do:** for every allowlist on untrusted input, list each thing the input still chooses, and probe with the input choosing each one.
- **Do:** when an allowlist limits names, ask what each allowed name does in the program that reads it.
- **Do:** check a value in the form the reading program sees, after its strip and split, against the forms it may take.
- **Don't:** derive the allowed set from the same input it filters.

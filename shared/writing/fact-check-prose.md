When reviewing prose in a PR/MR --- documentation, lecture notes, a README, any
non-code narrative content --- assess it for **accuracy and clarity**, not just
style. This is broader than the terminology check in
[`challenge-ambiguous-terminology.md`](../workflow/challenge-ambiguous-terminology.md):
that guide catches phrasing whose meaning is unresolved; this one catches
claims and reasoning that are resolved but wrong.

Worked-example case records for the rules below live in
[`fact-check-prose.cases.md`](fact-check-prose.cases.md), moved out of the auto-loaded context.

One class of source needs naming before the checks below, because it defeats
the premise they rest on.
A **test fixture** looks like a source --- it lives in the repo, it is named
after real output, and its comment often claims to be verbatim --- so a claim
checked against one feels checked rather than guessed.
It is not a source: see
[`fixtures-are-not-evidence.md`](../workflow/fixtures-are-not-evidence.md).

A fixture is one instance of a wider substitution: the artifact inspected is
adjacent to the one the claim is about, so the evidence is genuine, the
reasoning from it is sound, and the conclusion is false.
The checks below all assume the object in hand is the object under discussion.
[`verify-the-right-artifact.md`](../workflow/verify-the-right-artifact.md)
covers confirming that, and the shapes the substitution takes when it is not
so.

## What to check

- **Factual claims.** Check each claim against the AI's own domain knowledge
  and, where the claim is checkable against an external source (a paper, a
  spec, a package's documentation, a dataset), fetch and check it against the local `sources/` corpus.
  Do **not** fall back to the open web (`WebFetch`/`WebSearch`) if the local source is missing or incomplete.
  Don't accept a plausible-sounding claim without checking it.
- **Claims inherited from the tracking issue or upstream discussion.** Prose
  copied or paraphrased from the issue body, review thread, or proposal that
  motivated the change is unverified input, not established fact --- the
  author wrote it while proposing, usually without checking the mechanism.
  Before restating such a claim in a code comment, changelog entry, or doc,
  verify it against the mechanism's own documentation the same way you would
  a fresh claim; inheriting it verbatim launders it into text reviewers
  trust. (gha#259/#260: the issue body claimed an untrusted `@claude` mention
  "burns runner minutes"; the implementing session propagated that phrase
  into two workflow comments and a changelog fragment, and it survived two
  review rounds before a fact-check pass caught that a job whose
  [job-level `if:`](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idif)
  is unmet never runs (it's marked *skipped*), and GitHub Actions
  [bills only minutes actually used on a runner](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
  --- so the pre-fix gap cost zero minutes.)
- **Undefended claims.** Separately from accuracy, check that each factual
  claim is *defended* --- either by reasoning laid out in the surrounding
  text, or by a citation to an external source. Flag a bare assertion that
  has neither, even when it turns out to be true: a reader has no way to
  verify an undefended claim without redoing the checking work themselves.
  This is distinct from `check-info-quality`'s citation-mismatch check
  (does an existing citation actually back its claim) --- this check is
  about claims that carry **no** citation or reasoning at all.
- **Tool/library behavior claims.** When prose describes how a specific tool
  or library behaves (a git merge driver, a shell built-in, a regex engine, a
  function's edge-case handling) and that behavior is deterministic and cheap
  to reproduce, run a small live test rather than relying on memory or a
  half-remembered doc. A plausible-sounding mechanism description ("union
  merge de-duplicates identical lines") can be wrong in a specific,
  checkable way; a two-minute constructed repro settles it definitively where
  recall alone can't.
- **Protections, sandboxes, and security controls.**
  When prose documents how to configure a protection
  (a sandbox, an allowlist, a permission, a firewall),
  check and state every way around it before pushing:
  what happens in non-default modes,
  which platforms the control does not run on (and whether it fails open or closed),
  what overrides it
  (precedence of user, project, or CLI settings;
  list merging vs replacement),
  and what escape hatches or unmonitored tools exist.
  Do not document a protection from its setup section alone.
- **Document-internal reasoning.** Work through the logic of any argument the
  document makes, not just its individual factual claims --- this includes
  **formal mathematical reasoning** (derivations, proofs, algebraic steps ---
  verify each step follows from the last, check dimensions/units, check
  edge cases and boundary conditions) and **informal reasoning** (an argument
  that X implies Y, a causal claim, a justification for a design choice).
  Flag steps that don't follow, unstated assumptions load-bearing enough that
  the conclusion breaks without them, and conclusions the stated reasoning
  doesn't actually support. This checks whether each *stated* step is valid ---
  for the complementary check (a step missing entirely, where the derivation
  jumps from one line to a non-adjacent one), see
  [`math-derivation-steps.md`](math-derivation-steps.md).
- **Rendered/computed artifacts.** When the document references a computed
  value, a figure, or a numeric result (a fitted coefficient, a plotted
  curve, a table entry), don't take the source prose's word for it --- check it
  against the rendered output. If the project has a rendered preview site
  (a PR-preview deploy, a `gh-pages` branch, a built docs site), fetch the
  live preview and/or the underlying built files on that branch to confirm
  the value or figure the prose describes actually matches what was computed.
  Prefer the live preview when the PR is far enough along to have one; fall
  back to the `gh-pages`/built-output branch's raw files when the preview
  isn't deployed yet or doesn't cover the changed page. Many PR-preview
  setups (e.g. `rossjrw/pr-preview-action`, used by this lab's Quarto repos)
  deploy each PR's rendered site to a `gh-pages` branch under
  `pr-preview/pr-<N>/`, with the direct URL posted in a sticky PR comment ---
  check that comment or the repo's own CLAUDE.md for the exact convention
  rather than assuming a layout.
- **Displayed equations vs the implementation they cite.**
  When the document says an equation is what the Stan, R, or JAGS
  code, the R runner, or the simulator implements,
  read that implementation.
  A derivation that is algebraically fine but is not what those
  programs do is still a finding: the filter, the mixture,
  the defaults that produced the tables, and similar choices,
  not only the algebra on the page.
  (UCD-SERG/shigella#31, 2026-08-25:
  `@eq-lpfilter` used the per-chain max of `lp__`.
  Every R runner used the median.
  `@eq-brt` wrote a truncated exponential.
  The R likelihood mixed a uniform into that density.
  `@eq-joint` and `@eq-shared` wrote `p(y | y_0^{(k)})` for the
  never-infected branch.
  The R likelihood used `y_f = 0` instead.
  The R simulator evaluated a decay-only curve
  while the design said to evaluate `@eq-curve`.)

## What to report

For every claim or reasoning step checked, state:

1. **Which claims are inaccurate**, if any --- quote or point to the specific
   sentence, and say what's wrong with it.
2. **The basis for each judgment** --- cite the specific source checked (a URL,
   a file path and line, a rendered page, a computed value pulled from the
   preview/`gh-pages` branch) so the author can verify the check without
   re-deriving it.
3. **Additional citations or references that would help**, proactively ---
   not just where a claim is already flagged as uncited, but anywhere a
   reader would benefit from a pointer to a source (a foundational
   result, a dataset's documentation, a package's reference page) even if
   the prose isn't currently wrong without it.
4. **Which claims are undefended** --- identify factual claims that carry no
   citation and no internal reasoning, even when the claim itself turns out
   to be accurate.

Silence on a checkable claim reads as "verified" --- don't leave one unchecked
because it sounded right on a first pass.

## Applies to your own PR descriptions and comments too

This checklist isn't just for reviewing someone else's prose --- run it on
your **own** PR description, commit message, and code comments before
posting them, especially any "design choice" claim (a justification for why
the code does X instead of Y, or a claim that it *excludes* / *handles* a
specific case). A design-choice claim is exactly the "informal reasoning"
category above, and it's checkable against the same code you just wrote: did
you actually implement the exclusion/handling you're describing, or does the
claim just describe your *intent*? (gha#201's PR description and code
comments asserted a retry mechanism "excludes" a known bad pattern via a
`stub_review` flag --- but the flag was set purely from "no verdict," with no
check on the signal (`permission_denials_count`) that actually distinguished
the excluded pattern from the retried one. A `claude[bot]` review caught the
gap: the code didn't implement what the prose claimed. Re-reading the claim
against the actual `if` conditions before posting would have caught it
without needing a review round.)

**A design-choice comment can also assert a fact about the platform or
runtime rather than about the code beside it, and that variant is checkable
by running it, not by rereading the diff.**
The gha#201 case above is checked against the code you just wrote --- the
claim and its refutation live in the same file.
A platform claim's refutation lives outside the diff entirely, in whatever
the OS or interpreter actually does, so "reread the `if` conditions" finds
nothing wrong and the false claim ships looking exactly as checked as a true
one.

(ai-config#3624: a hook comment justified passing `$0` through unchanged by
asserting that a Windows `python3` cannot resolve a Git Bash `/c/Users/...`
path.
That was never run.
An adversarial reviewer measured it and found the opposite: MSYS converts a
POSIX-looking path passed as an *argument* to a native binary, so that same
`/c/Users/...` path arrives at `sys.argv[1]` already spelled `C:/Users/...`
--- the normalized form resolves fine.
Re-measuring confirmed the reviewer.
The corrected justification was the **opposite risk** from the one the
comment named: passing `$0` through unchanged isn't protection against a
false alarm, it's protection against a rewritten path *masking* a real
outage by landing the probe somewhere the interpreter can read while the
registered path stays invisible --- so the wrong reason had been guarding
the right design by accident.)

- **Do:** before shipping a comment that justifies a design choice with a
  claim about what the OS, shell, or interpreter does, run the claim on the
  target platform rather than reasoning about it from memory.
- **Do:** when a platform claim turns out false, check whether the design it
  justified is still correct for a *different* reason --- a wrong
  justification does not imply a wrong choice.
- **Don't:** treat "I reread the code and the claim still looks right" as
  having checked a platform-behavior claim --- the code has nothing to say
  about what the platform does.

## Prose that distills code is a code claim, checked like code

When prose restates a code formula, invariant, or gate condition -- a UMS pass
distilling a hook into English, a doc summarizing a function's logic -- that
prose is a claim about what the code computes, and it earns the logic
fact-check in [`fact-check-code-logic`](../coding/fact-check-code-logic.md), not
the lighter reading prose usually gets.
A dropped negation or a renamed variable is invisible in the restated form the
way it never is in the code: the right-hand side matches term for term while
only the gate's sense inverts, so the formula computes the exact opposite of
the invariant the surrounding prose defines, with every word around it arguing
for the original.
The restatement gets less scrutiny than the code it came from, not more,
because restating something already verified feels like transcription rather
than a fresh claim.

So evaluate a distilled formula the way you would the code: name what each
variable means, run the gate against a case whose answer you know, and confirm
every negation kept its sense across the rewrite.

- **Do:** fact-check a prose formula, invariant, or gate against the code it
  distills, checking that each negation and comparison kept its sense.
- **Don't:** treat a restatement of already-verified code as transcription
  exempt from the logic check -- the inverted copy reads as authoritative.

## The general case: any condensation of a verified source is a fresh claim

The section above is scoped to code, and the psychology it names is not.
Its reason --- that a restatement gets less scrutiny than its source
"because restating something already verified feels like transcription rather
than a fresh claim" --- holds for every source, so the same exemption applies
whenever prose condenses **prose**: a paragraph into a bullet, a section into
a heading, a measurement into the sentence that reports what it showed.

The condensed copy is where the falsehood enters, because condensing chooses
the claim's *scope* again, and a shorter sentence is under pressure to choose
it wider.
The source says "the one line", meaning one specific hook; the bullet says
"the one place", and a true narrow claim has become a false general one with
no measurement having changed.

Two things make this survive the checks that should catch it.

**Re-checking the source catches nothing**, which is the whole difficulty.
A pre-push pass that re-verifies your measurements re-verifies the half that
was already right, and never reaches the sentence, because the sentence is
not what you measured.
The gap is not diligence; it is that the verified artifact and the false one
are different artifacts and only one of them gets checked.

**Adjacency launders the claim.**
The false sentence usually sits directly beside the real measurement, so the
measurement's credibility transfers to it while the verification does not.
`fail-fast`'s
["The narration can be the unfalsifiable part, while the check is
fine"](../principles/fail-fast.md) is this exact mechanism in a shell script,
and its explanation carries over unchanged: the label "is the part a reader
believes, because it is phrased as a conclusion while the lines above it are
raw data", and it "survives review of the command" because nothing is wrong
with the command.
Here the raw data is a measurement in the paragraph above rather than a
command's stdout, and the reader who believes the conclusion is the author.

Note that two neighbouring rules read as covering this and do not.
[`metacognitive-monitoring`](../workflow/metacognitive-monitoring.md) supplies
the right claim types -- a widened summary is a **scope** claim -- but its
Do-bullet says to "re-measure any that is not from this turn", and a
condensation and its source are both from this turn, so that bullet reads as
already satisfied at exactly the moment it is needed.
The same file's "a summary of settled conclusions cannot fail, so it cannot
test anything" is true of a summary as an **instrument** and false of a
summary as an **artifact**, which is the intuition this section exists to
contradict.

So check a condensation against its source before pushing, the way the
section above checks prose against code: confirm the scope did not widen, and
that any quantity, count, or uniqueness claim in the short copy is one the
long copy actually supports.

- **Do:** re-read a bullet, heading, or summary sentence against the passage
  it condenses, treating the short copy as an unverified claim.
  This holds when two bullets are merged into one: compare the merged bullet with each source clause.
  ([ai-config#5425](https://github.com/Morrison-Lab/ai-config/pull/5425), 2026-11-17: in a merged Reason bullet, "the coordinator clarified the gate" became "the coordinator added the bullet", a different fact, and a reviewer caught it.)
- **Do:** re-read the bullets *after* correcting the prose above them --- a
  bullet written before the correction is not covered by having made it.
- **Do:** treat a sentence adjacent to a measurement as unverified unless the measurement is about *that sentence*, not merely nearby.
- **Don't:** count re-checking your measurements as having checked what you wrote about them -- that pass cannot reach the condensed copy.
- **Don't:** read "both are from this turn" as exempting a restatement from re-verification;
  the source's freshness says nothing about the copy.
- **Don't:** treat a merged bullet as verified because each bullet it came from was verified.

## A command written into documentation is a condensation of the code that builds it

The two sections above cover prose that distills code and prose that distills
prose.
A **command** written into guidance is the same act wearing a disguise: it
reads as an artifact rather than a claim, because it is copy-pasteable and it
runs.
It is still a condensation, and of the least forgiving kind, because what it
condenses is frequently a script that assembles the command
**conditionally** --- so the flat form quietly asserts that those conditions
do not exist.

The carve-outs are what get dropped, and they are the load-bearing part.
A tool that omits a flag in several cases omits it for reasons, and at least
one of those reasons is usually safety rather than convenience.
A reader who follows the documented unconditional form in a carved-out case
does the unsafe thing while believing they followed the docs, which is worse
than there having been no documentation for that case at all.

**Having applied the carve-out yourself is not having written it down.**
That is the part worth naming, because it defeats the remedy the section
above prescribes.
There, re-checking the source catches nothing because the verified artifact
and the false one are different artifacts.
Here the source was not merely verified: it was **obeyed**, minutes earlier,
in the same session, correctly.
Executing a command and documenting one are separate acts, and knowledge that
reached the first does not cross into the second on its own --- so the
feeling of knowing the rule is at its strongest exactly while the sentence
dropping it is being typed.

So when documenting a command that a repo's own tooling constructs, read the
constructing code and port every branch, or say plainly that the form given
covers the common case and name where the tool departs from it.

- **Do:** read the script, action, or function that builds the command, and
  carry each of its conditions into the documented form.
- **Do:** say which case the documented form covers, when you deliberately
  give only one.
- **Don't:** document the unconditional form of a conditionally-constructed
  command --- the flat version asserts the conditions are absent, and says so
  silently.
- **Don't:** treat having just run the command correctly as evidence about
  the sentence describing it; obeying a rule and stating it are different
  acts, and only the second one ships.

(`UCD-SERG/shigella#46`, 2026-08-31.
Guidance was written reading
`gh workflow run claude-code-review.yml --ref <pr-branch> -f pr_number=<N>`,
with no conditions attached.
`Morrison-Lab/gha`'s `.github/workflows/scripts/dispatch-review.sh` omits
`--ref` in four cases, read at `838011e`: a fork PR, a `PR_BRANCH` it cannot
resolve, a PR editing top-level `.github/workflows/*.yml`, and a changed-file
listing it cannot complete.
Its own header comment names the first three, so the fourth is derivable only
from the code --- which is the same lesson one level down, since the header
is itself a condensation of the branches below it.
The workflow-editing case is a trust boundary rather than a convenience: with
`--ref` pointed at the PR branch, GitHub executes the PR head's own
unreviewed caller YAML under the repository's model credentials, which is
what [`Morrison-Lab/gha#598`](https://github.com/Morrison-Lab/gha/issues/598)
exists to prevent.
The same session had applied that carve-out in its own dispatch, choosing the
default branch as the ref precisely because the PR edited workflow YAML, and
then wrote the unconditional form into the guidance anyway.
An [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) subagent
found it.)

## An edit made for precision can assert what the loose version never did

The section above covers a **condensation**, where a shorter restatement widens
scope because a short sentence is under pressure to choose it wider.
This is the neighbouring transformation, and it usually runs the other way.
A **precision** edit adds specificity: which proposition, which operation,
which object.
Each added specific is a new checkable claim, so tightening raises the claim
count, at the moment confidence in the sentence is highest.

The loose original was not vague by accident.
Vagueness is how it avoided committing to anything, so it could be correct
without asserting much.
The sharper replacement commits, and a commitment can be false.
So the point is not that prose can be wrong, which is obvious.
It is that the **tightening pass is itself a source of new false claims**, and
it is the pass least likely to be re-read, because its stated purpose is
accuracy.

**The tell is a word.**
"exactly", "precisely", "just", "identical to", "the same" --- words added
while sharpening, which upgrade a loose relation into an asserted identity.
They are the same word-class an overclaim sweep removes ("will be", "always",
"appropriately"), met from the opposite direction: a sweep deletes them, and a
precision edit installs them.

That yields the part worth keeping, which no amount of care on any single pass
supplies.
**An overclaim sweep is not a one-time pass over a file.**
It is a check on each edit, and most of all on an edit whose purpose is
improving precision.
A file swept clean does not stay clean, and the edit most likely to reintroduce
the defect is the one that feels like it is fixing it.

- **Do:** re-read a sentence you tightened as a fresh claim, checking each
  specific it now names --- the proposition, the operation, the object.
- **Do:** require the identity that "exactly", "precisely", "identical to", or
  "the same" asserts to actually hold, rather than reading the word as
  emphasis.
- **Do:** re-run an overclaim check on the edits that follow one, rather than
  counting the file as swept.
- **Don't:** exempt a precision edit from checking because its purpose was
  accuracy --- that purpose is what suppresses the check.
- **Don't:** read the looser original as the weaker sentence; it may have been
  correct precisely by declining to commit.

## Check a general claim against the concrete numbers in the same document

The checks above compare prose against an external referent --- the code,
the source, the tool.
The cheapest referent is usually closer than that: a document that reports
a measurement and then generalizes from it carries its own test case, and
the two can contradict each other with nothing external consulted at all.

The shape is a sentence of the form "X behaves like this" sitting near a
figure that only makes sense if X behaves the other way.
Both read fine alone.
The generalization sounds authoritative because it is stated as background
rather than as a finding, and the number reads as a detail of the example
rather than as evidence about the claim.

So when a passage states a rule *and* reports a number the rule governs,
run the rule against the number before publishing.
A mismatch means one of them is wrong, and the number is usually the
trustworthy one, since it was observed while the rule was recalled.
This is the same missing-input-variety tell as elsewhere, inverted: here
the disconfirming case is already present in the text, unexamined.

- **Do:** re-read each general claim against every figure in the same
  passage, and reconcile the two before pushing.
- **Do:** prefer the measured number over the remembered rule when they
  disagree, then re-verify the rule directly.
- **Don't:** treat a number as illustration rather than as evidence about
  the claim it sits next to.

**When a disputed figure cannot be recounted, say so and fall back to internal
consistency.**
The section above trusts the measured number over the remembered rule because
the measurement is available.
This is the case where the source measurement is not available anymore, or not
available from the machine making the fix.
A recount that cannot reach the original population is not a stronger
replacement for the disputed number.
It is a new unverifiable number, and publishing it upgrades the claim beyond
what the evidence supports.

Use the part the reader can check without trusting your local data, but do not
pretend the mismatch identifies its own source.
An itemized breakdown and its total are an internal-consistency test: when the
rows sum to one value and the total prints another, one side is wrong.
Prefer the rows only when their completeness is itself inspectable or stated as
a remaining premise; otherwise report the discrepancy without selecting a side.
Then bound the downstream effect rather than leaving the correction open-ended:
check whether derived percentages or labels still hold, and say when they do
not.
This composes with
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md)'s enumeration
rule and
[`fail-fast`](../principles/fail-fast.md)'s count-what-you-examined rule, but it
adds the escape hatch those rules need when the enumeration's scope does not
match the cited source.

- **Do:** report the attempted recount's scope and result, including why it does
  not reproduce the cited source.
- **Do:** use the itemized breakdown over a disagreeing total only when the
  rows' completeness is checkable, and state which derived claims survive the
  correction.
- **Don't:** assert a fresh recounted number when the source population rotated,
  lived on another machine, or otherwise cannot be reached.
- **Don't:** replace one unverifiable figure with another merely because the new
  one came from a command you just ran.

**An entry's case record is its own test case, and the numbers check above does
not fire on one, because the record reads as the reason the claim is true.**
That check governs a passage that happens to report a figure.
An entry written to this corpus's conventions always reports one, in the
parenthetical case record that closes it, and that record is attached to
*support* the generalization above it.
So it is read as corroboration rather than as evidence the claim is measured
against, and the check goes unrun on the one document guaranteed to hold the
material for it.

Run the rule against its own record before shipping the entry, and again on any
round that edits the rule.
A round addressing a finding about the claim is a likely place for the
contradiction to enter, since attention is on the reviewer's wording rather than
on the evidence below it.
A mismatch means one of the two is wrong, and the numbers check above already
says which is usually which, and that the rule still needs verifying directly
afterwards.
Both halves hold here, with one addition: a case record is authored prose too,
so its own figures are recalled until checked.
A record that contradicts a rule is therefore a counterexample to verify, not a
source to copy from.
Check each side against its referent before re-deriving, and expect the
correction to sharpen the rule rather than only delete a clause: the record is
the concrete thing the generalization was abstracted from, so what it refutes
is usually the step where the abstraction went wrong.

- **Do:** read a case record back against the rule it supports, before shipping
  and after every edit to the rule.
- **Do:** verify both sides against their referents when they disagree, then
  re-derive the rule rather than striking the contradicted clause and leaving
  the rest.
- **Don't:** read a case record as corroboration, which is the stance its
  placement invites and the reason nothing tests the rule against it.
- **Don't:** exempt a bullet you have just rewritten to satisfy a review
  finding, since that rewrite is an edit to the rule like any other.

## Check every sentence against the hedges the passage states elsewhere

The checks above take a sentence and ask whether it is true of the world.
This one takes a sentence and asks whether it is true of the **document**: a passage that marks something unestablished, withdraws a cause, or narrows a claim to one measured case has thereby constrained every other sentence in scope, and a sentence written against the un-narrowed version reads perfectly well on its own.

The cost is that it goes wrong in the direction nothing complains about.
An internally contradictory passage renders, parses, and reads fluently, and the reader takes away whichever half they met first --- usually the confident one, since a hedge is the half written to be unobtrusive.

**A phrase sweep cannot be relied on to find these.**
A sentence that breaks a hedge re-asserts the withdrawn claim in *different words*, which is why it was not caught when the hedge was written: it shares no vocabulary with the sentence it contradicts, so a grep for the hedge's terms returns the hedge and nothing else.
This is [`grep-is-not-coverage`](../workflow/grep-is-not-coverage.md)'s point applied to a document's own internal consistency --- the search is over strings and the property is over propositions.

**It is not "a later edit forgot an earlier hedge", so a diff-ordering heuristic misses it too.**
One measured instance had the hedge and the contradicting assertion added in the **same commit**, in two different files.
Hedging one statement of a claim and asserting another is a single act when the two live apart, because writing the careful version discharges the sense of having been careful.
That is the same mechanism [`metacognitive-monitoring`](../workflow/metacognitive-monitoring.md)'s "A hedge you attach for one audience is owed to the other, and writing it once is the tell" describes, across a different span: there the two statements go to different **audiences**, here they sit in different **files of one change**, which is why a same-commit break does not feel like an inconsistency to write.

**The test:** enumerate what the passage and its siblings mark unestablished, hedged, or withdrawn --- as a list, before reading anything else --- then ask of every other sentence whether it would still be true if one of those hedges resolved the other way.
Enumerating first is what makes it work, since a sentence read in isolation supplies its own missing context and reads as fine.
Derive the list from the text rather than from what you remember writing.
A reviewer applying this to one prose PR derived **eight** hedged points where the author's own list had four --- which is the argument for deriving it, and says nothing on its own about which of the eight the breaks sat under.

Run it across the sibling files a change touches, not only within one file.
A hedge stated in the file that argues for it constrains the file that cites it, and the citing file is where the unhedged restatement lands.

(Measured 2026-09-03/04 while preparing ai-config [#3267](https://github.com/Morrison-Lab/ai-config/pull/3267).
The rounds were **local `adversarial-reviewer` dispatches before each push**, so the PR's own review activity shows two verdict-bearing rounds rather than nine;
the count is recorded in prose in that PR's `no-ai-review` comment ("It also went through nine adversarial-reviewer rounds locally"), which is the citation for it.
Nine consecutive such rounds each returned exactly one finding of this shape.
The eight-versus-four figure in the paragraph above comes from the same series, whose per-round detail that comment does not carry --- so read that figure as unciteable even though the round count beside it is not.
That per-round count is itself the argument for enumerating the hedges up front rather than re-reading for consistency: re-reading surfaced one break per pass, so the rounds converged only as fast as a reviewer happened to notice, while an enumeration bounds the set to check in one pass.
Tracked as [#3271](https://github.com/Morrison-Lab/ai-config/issues/3271).)

- **Do:** list the passage's hedged and withdrawn points explicitly before checking any other sentence against them.
- **Do:** derive that list from the text, and expect it to be longer than the one you would have written from memory.
- **Do:** extend the check to sibling files the same change touches, since the citing file is where an unhedged restatement lands.
- **Don't:** grep for the hedge's wording and call the passage consistent --- a break restates the claim in words the hedge never used.
- **Don't:** assume a break implies a later edit, and so skip a passage nothing has touched since --- one measured instance had the hedge and the break written in the same commit, which retires the ordering heuristic without supporting any claim about how often that happens.

## Check that a stated trigger actually fired

A justification for why a file was split, a check was added, or a workflow was
changed is a factual claim.
It often reads as background rather than as the change itself, which makes it
less likely to be checked than the mechanics it justifies.
That is exactly why it needs the same fact-check as any other claim.
If the sentence says a threshold, gate, or rule caused the action, read that
gate's source and compare it with the measured state before publishing.
This is an [`algorithmatize-checks`](../workflow/algorithmatize-checks.md)
case: one comparison against the threshold decides it.

Duplicating the justification makes the problem worse, not safer.
Two independently authored copies can share the same false reason when both
sessions inferred the motivation from the same visible action.
A reviewer then sees agreement across files and reads it as corroboration,
although neither copy was ever measured.

- **Do:** verify a stated motivation against the source of the gate or threshold
  it names, and quote the command or value that settles it.
- **Do:** re-check every duplicate copy of the justification, because agreement
  between copies is not evidence that either one was checked.
- **Don't:** treat a sentence about why work was done as less factual than a
  sentence about what changed.
- **Don't:** infer that a threshold fired from the fact that someone took the
  action the threshold would have suggested.

## A superlative you inherited is one you are now asserting

The **claims inherited from the tracking issue** bullet above covers the
general case.
This is the shape it takes most often and catches least, and two things narrow
it.

The inheritance source need not be the issue.
A sibling repo's code comment is the same unverified input, and porting a fix
between repos is precisely when you reach for one --- the phrase arrives
carrying the authority of having already shipped somewhere else, which the
original never earned either.
And the claim is a **superlative** --- "the most common", "the usual", "almost
always" --- which is the class where measuring is cheapest and the answer is
most often no.

Copying such a phrase does not feel like asserting it.
It feels like carrying context over faithfully, which is a virtue, so nothing
about the moment prompts a check.
It is an assertion, and it inherits none of the verification the original never
had.

A superlative is a quantitative claim wearing prose, so it is decidable by one
command rather than by judgment, per
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md).
Run that command before copying the phrase, rather than after a reviewer asks
for it.

Two notes for when you do measure it.
Fix the wrong claim at every site it reached, deriving that list by grepping
rather than by recollection --- see
[`address-every-comment`](../workflow/address-every-comment.md)'s rule on
deriving a finding's site list, since a superlative that got copied once tends
to have been copied more than once.
And name the denominator of whatever figure replaces it: a percentage
**increase** and a **share of total** answer different questions, and the two
are easy to swap without noticing.

- **Do:** measure a superlative before restating it, whatever its source.
- **Do:** treat a sibling repo's code comment as unverified input, exactly as
  you would an issue body.
- **Do:** name the denominator when a figure replaces a superlative.
- **Don't:** read faithful porting as an exemption, since the copy is your
  assertion now.
- **Don't:** ship a superlative you have not counted even where it turns out to
  be true --- an undefended claim is a finding on its own, per the bullet above.

## A clause you carried through a rewrite is a claim you are now asserting

The section above covers a phrase you bring **in** from somewhere else --- an
issue body, a sibling repo's comment --- where the tell is that copying feels
like faithful porting.
This is the nearer miss and it has no import step at all: the clause was
already in the sentence, and you rewrote the sentence around it.

[`ascii-punctuation-in-source`](../coding/ascii-punctuation-in-source.md) states
the line-level form --- touching a line makes its contents yours, because the
diff cannot tell which words you meant to change.
The content-level form has no check behind it, so nothing reports it at all.

Rewriting a sentence puts every clause in it under your name, including the ones
that rode through unexamined: a locator, a figure, an attribution, a claim about
what some other file says.
Those parts go on feeling like someone else's while you work, precisely because
you were not thinking about them --- and that feeling is the defect rather than
a symptom of it.
Attention went to the clause being changed, and the untouched clause quietly
inherited the confidence of the rewrite around it.

The check has to be deliberate, since nothing prompts it and the sentence reads
as freshly written.
Read the finished sentence back as though you had written it from scratch, and
verify each factual clause against its referent rather than against your memory
of having left it alone.

- **Do:** verify every factual clause in a sentence you rewrote, not only the
  part you rewrote it for.
- **Do:** re-check locators and figures specifically, since those are the
  clauses a rewrite is least likely to touch and most likely to invalidate.
- **Don't:** treat a clause you did not deliberately change as still belonging
  to whoever wrote it --- you shipped the sentence.
- **Don't:** read this as covered by the import rule above; there is no source
  to have been faithful to, which is what removes the moment of doubt.

**The worst case is a rewrite that raises the burden on the clause it left alone.**
Above, the carried clause keeps asserting what it always asserted, and the defect is that nobody re-checked it.
Here the rewrite changes what the clause has to support.
A sentence rewritten to say where in a source something appears --- "in his conclusion", "in the opening section", "in the abstract" --- turns a locator that only had to land somewhere in the document into a claim about that document's structure.
The citation's text is unchanged, so it reads as untouched; its job is not.
The tell is a rewrite that adds a structural noun about the source, and the check is to open the source and find that structure, not merely the content.

- **Do:** re-verify a locator whenever the rewritten sentence makes a claim about where in the source the material sits, even though the locator itself was not edited.
- **Don't:** treat a pre-existing citation as pre-verified --- it was only ever as good as the weaker claim it used to carry.

(ucdavis/lbt#7, 2026-09-15: replacing a hollow "In conclusion," opening with "Pinter states in his conclusion that ... (pp. 32-33)" made the inherited, already-wrong citation load-bearing.
The conclusion is on p. 31.
pp. 32-33 are the references and the author's address.
Caught by foreground adversarial review, and the same pass had to re-check the other four "In conclusion," rewrites in the branch for the same reason.)

## When each rewrite is refuted on a NEW clause, the passage is over-specified

The section above governs one rewrite: every clause you carried through it is
now yours.
This governs the *series* --- a passage rewritten three, four, five times,
where each round's finding is new, correct, and lands on a clause the previous
rewrite did not touch, so nothing in any single round says stop.

The rewrite count is the signal, and it is a fact about the passage rather than
about any of the findings.
A passage refuted five times on five different clauses is not one that keeps
getting unlucky.
It is one reconstructing something the record cannot settle, and each rewrite
re-derives that reconstruction with a fresh set of details --- which is why
plausibility is no defence.
Every version was plausible; the plausibility is what kept producing the next
one.

Attention makes it worse rather than better, by the mechanism the section above
names.
A targeted rewrite fixes the refuted clause and its untouched neighbours
inherit the credibility of the fix, so the next round's finding lands on one of
those.

**So once a passage has been rewritten a third time, stop repairing the clause
and ask what the evidence can carry.**
The convergent version states what is derivable, names what is not as
unrecoverable, and deletes the connective tissue between them.
That version is usually much shorter, and it is not a hedge.
"This cannot be recovered, and here is why" is a claim a reader can check,
where a softened reconstruction is the same unsupported claim with a smaller
adverb ---
which [`address-every-comment`](../workflow/address-every-comment.md)'s closing
section rejects for exactly that reason.

**This does not contradict
[`algorithmatize-checks.rationale`](../workflow/algorithmatize-checks.rationale.md)'s
"A review flagging an overclaimed check is a prompt to build it, not to soften
the claim", and the boundary is worth stating because the two prescribe
opposite edits.**
There the claim is about a property of the system, which you control: deleting
the sentence throws away a check you could have shipped, so the fix is to make
the claim true.
Here the claim is about a historical record, and no work available to you can
make it true --- a rewritten message destroyed the copy that would settle it.
The test is whether the claim is one you could go and *make* true.
When it is, build; when it is not, say what survives and name the loss.

- **Do:** count the rewrites, and read a third one as evidence about the
  passage rather than about the latest finding.
- **Do:** state what the record supports, name the rest as unrecoverable, and
  delete the reconstruction joining them.
- **Do:** ask whether the claim is one you could make true before choosing
  deletion, so this rule does not swallow the build-the-instrument case.
- **Don't:** answer the third refutation with a fourth reconstruction, however
  well it fits the surviving evidence --- so did the previous three.
- **Don't:** read the shorter passage as the weaker one; the named loss is
  checkable and the reconstruction never was.

(Morrison-Lab/ai-config#3180, 2026-09-04.
One case-record paragraph in this file was rewritten five times ---
`186577c62`, `85101fe1c`, `626209e68`, `7a797d3f8`, `bd8b1bfcc`, all pre-squash
on that PR, so fetch `refs/pull/3180/head` before running `git show` on them.
Read the five messages rather than a summary of them: each states its own
finding, and no shorter list maps cleanly onto the five, which is itself the
section's point.
Two things about the series are derivable and worth stating.
Every refutation came from the history rather than from argument, and no two
were about the same clause: a misattributed PR, a chain that cannot span two
separately-merged PRs, evidence resting on commits a reader could not fetch, a
conjunction that could never hold.
That list is deliberately shorter than the series.
One rewrite's finding was that the *previous* rewrite had overstated its own
reason --- so listing both as independent refutations would present a claim
beside its own correction and count the pair twice.
And the convergent move was named *before* it was performed: `85101fe1c`, the
second of the five, already says "the record now says what it can verify and
names the rest as unrecoverable", and three further refutations followed it.
Naming the remedy is not applying it, and the three rewrites after that one are
the evidence for this section rather than an exception to it.
`bd8b1bfcc`, the fifth, is 6 insertions against 7 deletions --- a shorter
replacement rather than a pure deletion, which is the usual shape of the
convergent version.)

## A definition can resolve, render, and still say nothing

The "Rendered/computed artifacts" bullet above covers a computed value or a
figure the prose describes.
A **definition** is checkable against the rendered page in the same way, and it
fails in a way the source cannot show.

When a macro corpus contains **aliases**, both sides of a definition can expand
to the same glyph.
A line written as `\score(\lambda) \eqdef \llik'(\lambda)` names a concept on the
left and defines it in terms of the log-likelihood on the right, which is exactly
what a definition should look like.
Expand the aliases and it is `A \eqdef A`.
The rendered page shows a symbol defined as itself.

Two properties make it survive every check short of reading the output.

**The source reads correctly**, because the two names are genuinely different
strings and each is genuinely defined.
Nothing about the line is malformed, so no linter, no render warning, and no
source-reading reviewer has anything to report.
Only expansion collapses the two sides, and expansion happens at render time.

**Checking that the reference resolves answers a different question.**
Confirming that `@def-score` has a matching `::: {#def-score}` target, that no
`?@` marker leaked into the HTML, and that the crossref numbers correctly,
establishes that the definition **exists**.
It establishes nothing about whether the definition **says** anything.
That gap is easy to walk into precisely because the resolve check is real work
and comes back clean.

So the general rule: **a check that a reference resolves is not a check that the
referenced thing has content.**
Read the rendered form of a definition, not its source, and read it for whether
the two sides differ after expansion.

Where a corpus defines the concept canonically, prefer its form over an alias
restatement.
Spelling the operator out (`\deriv{\lambda}\llik(\lambda)`) says something the
alias cannot, and a definition that merely renames is usually a deviation from
the corpus's own house style rather than a shorthand for it.

- **Do:** read a definition's rendered output and confirm the two sides differ
  after macro expansion.
- **Do:** grep the macro corpus for the concept's canonical definition before
  writing your own, since a library that has aliased a symbol has usually
  defined it properly somewhere too.
- **Don't:** treat a resolving crossref, a clean `?@` scan, or a correct
  definition number as evidence that the definition has content.
- **Don't:** define a macro'd concept by restating another macro, which is the
  form that collapses under expansion while reading perfectly in source.

## Confirm a rendered page carries your commit before reading anything off it

The "Rendered/computed artifacts" bullet above sends you to the preview.
The section directly above sends you there again, to read a definition's
expanded form.
Neither says how to tell that the page you fetched is the one your branch
produced.

A published preview is a **build**, not a view of your branch.
Three things put a lag between the two, and they compound: the build has not
started yet, the build is still running while later pushes queue behind it, and
a cache serves whatever was deployed last.
So the page can sit one commit behind, or several, with nothing on it saying
so.

The failure direction is the expensive one.
A stale page still shows the defect you already fixed, so it argues for
re-fixing correct code.
Unlike an ordinary stale reading, the natural response is to **edit**, on top
of a file that was already right.
That reading is also the one that feels diligent, since it looks like catching
your own incomplete work.

The positive test costs one grep.
Pick a string your commit introduced that no earlier build could contain, such
as a renamed symbol, a new sentence, or the corrected side of a definition.
Search the fetched page for it.
Present means you are reading your build.
Absent means you are reading an older one, and the page is silent about your
fix rather than evidence against it.
That is [`fail-fast`](../principles/fail-fast.md)'s denominator move applied to
a page: a check that cannot separate "not fixed" from "not built yet" is not
yet a check.

The mechanics live elsewhere and are not repeated here.
[`memories/github-remote-sessions.md`](../../memories/github-remote-sessions.md)
covers reading the deployed
bytes off `gh-pages` when the served URL is blocked, and reading that branch's
own commit log to see which build is actually deployed.
[`check-rendered-refs`](../../skills/check-rendered-refs/SKILL.md) covers the
local rendered tree, where the fix is a re-render rather than a wait.

- **Do:** grep a fetched page for a string unique to your commit before drawing
  any conclusion from it.
- **Do:** compare the docs build's own duration against your push spacing when
  a preview keeps disagreeing with your source, since pushes that outpace
  builds guarantee a lag.
- **Don't:** read a defect still present on a preview as evidence your fix
  failed; a build predating the fix looks exactly like that.
- **Don't:** treat a preview comment's timestamp, or the mere existence of a
  deployed page, as saying which commit it was built from.

A CDN copy of the deployed site is a further step removed than the build is,
and reading one for the branch's own bytes is the same substitution one layer
out; see
[`verify-the-right-artifact.md`](../workflow/verify-the-right-artifact.md).

## A block presented as program output is a claim, so capture it rather than composing it

A fenced block introduced as what a command prints is a factual claim about
behaviour, and it earns the same check as any other.
The usual way it goes wrong is that it was **composed** from convention rather
than **captured** from a run: you know roughly what the tool says, you know
what error output generally looks like, and you type the block.

The invented element is almost always **added detail shaped like
boilerplate** --- a severity tag, a timestamp field, a leading `$`, an exit
line --- rather than a wrong message.
That is what makes it survive review.
Every part a reader would think to check is correct: the wording is the
wording, the flags are the flags, the advice is the advice.
What is wrong is a decoration nobody reads as a claim, because it looks like
the format rather than like content.

Note this is not the fixture case.
[`fixtures-are-not-evidence`](../workflow/fixtures-are-not-evidence.md) governs
reasoning **from** a repo artifact **back to** the real system, and its remedy
is to consult the real artifact instead.
Here there is no artifact at all --- the block was written from memory of a
genre, and the real output was one command away the whole time.

It also propagates, which raises the cost past one wrong line.
Sample output is written once and pasted into every surface that explains the
feature --- a README, a PR body, an issue, a changelog entry --- so the fix has
to sweep all of them rather than the one a reviewer named, per
[`address-every-comment`](../workflow/address-every-comment.md)'s rule on
deriving a finding's site list.

The remedy costs one command, and it is the same shape
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md) prescribes for
publishing a command you ran: run the thing, paste what it printed, and
compare it against what you were about to write.
Where the real output cannot be produced --- an error path you cannot trigger,
a machine you do not have --- read the code that emits it and quote the format
string, rather than reconstructing the line from what such lines usually look
like.

- **Do:** run the command and paste what it actually printed, whenever a block
  is introduced as program output.
- **Do:** read the emitting code's own format string when the output cannot be
  produced, and say that is what you did.
- **Do:** grep every surface carrying the same block once one copy is found
  wrong --- sample output is pasted, so it is rarely wrong in one place.
- **Don't:** add a severity tag, prefix, or field because output of that kind
  usually has one; that decoration is the part most likely to be invented and
  least likely to be checked.
- **Don't:** treat a block as verified because its message text is right ---
  the wording is the half you remembered correctly.

(`Lacaedemon/sparta#1305`, 2026-08-17, review round 1: `tools/README.md` and
the PR body both carried a sample block showing the new Godot version check's
failure output with an `[ERR]` prefix on each line.
`check.sh`'s `err()` is `printf '%s%s%s\n' "$C_RED" "$1" "$C_RESET" >&2` ---
ANSI color only, no text severity tag, and no severity tag anywhere in the
script.
The four message lines were verbatim correct; only the invented prefix was
wrong, and it appeared in two places, so the fix swept both.
This entry's own first draft then quoted that `err()` line as
`printf '%s\n' "$*" >&2`, composed from memory rather than read from the
script --- caught in this fragment's own review, the failure mode illustrating
itself.)

**3rd occurrence, and the one that generalizes the rule past "program
output": the same failure hits a quoted line from a tracked *source* file
used as illustrative evidence in prose, not only a block claiming to be a
command's stdout.**
`Morrison-Lab/ai-config`'s own `memories/claude-review-dispatch.md` carries a
section titled "Derive it rather than recalling it", arguing that a
per-repo trigger fact must come from a live command rather than from memory.
A paragraph inside that very section, illustrating why the derivation loop
strips comments before grepping, quoted a commented-out workflow trigger line
as `` `#   pull_request:` `` (three spaces after the `#`).
The real line, in both repos cited, is `` `  # pull_request:` `` --- two spaces
of indent, then `#`, then one space --- verified with `od -c` against each
repo's `claude-code-review.yml`.
An adversarial reviewer caught it; no check did, because none of this corpus's
prose checkers (markdownlint, `check-links.py`,
[`check-ascii-punctuation.py`](../../scripts/check-ascii-punctuation.py)) know
what a quoted code span is supposed to be a quote *of* --- each passes a
mis-quoted span exactly as it passes a correct one.

The claim the paragraph made was true and reproducible under either spelling;
only the copy-pasteable artifact supporting it was wrong.
That is what makes this a case of the rule stated above rather than an
unrelated typo: a quoted artifact is a separate assertion from the claim it
supports, so verifying the claim does not verify the quote, and the section
this happened inside exists specifically to make that distinction for facts
derived from repo state.
Writing the rule and applying it to your own prose are different acts, the
same gap [`challenge-the-assignment`](../workflow/challenge-the-assignment.md)
names for an assignment's author.

- **Do:** when prose quotes a specific line from a file (not just a claimed
  command's output), derive that quote from the file in the same command that
  writes it into the doc, rather than typing it from an earlier read --- the
  same shape [`timestamp-local-recaps`](../workflow/timestamp-local-recaps.md)
  uses for a time written into a file.
- **Don't:** treat "I already read this file today" as license to retype a
  line from memory; the read and the transcription are separate acts, and
  only a fresh derivation in the writing command catches drift between them.

(`Morrison-Lab/ai-config`, 2026-09-09, fixed in
[#3378](https://github.com/Morrison-Lab/ai-config/pull/3378), which
squash-merged to `main` as `d482b528`.
Whether an instrument could catch this --- something that finds fenced or
code-span content attributed to a named `file:line` and diffs it against that
file --- is worth asking, per
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md); filed as
[ai-config#3380](https://github.com/Morrison-Lab/ai-config/issues/3380)
rather than built here, since this corpus rarely attributes a quote to a
specific line and a general-purpose version would need to parse several
citation shapes.)

## A contrast sentence imports the neighbouring rule's parameters

[`Check a general claim against the concrete numbers in the same
document`](#check-a-general-claim-against-the-concrete-numbers-in-the-same-document)
above already turns a sentence back on its own document.
This check does too, and differs in **what it compares against**: that one
reads a stated rule against a figure the document reports elsewhere, while this
one reads a contrast sentence's parameters against the rule that sentence is
supposed to be stating.
Not against the neighbour.
The neighbour is where a wrong parameter comes *from*, never what you check
against --- checking against it would flag every asymmetry this section goes on
to sanction.

The construction at risk is the one this corpus is built on: stating a rule by
contrasting it with an adjacent rule.

> That rule says the third time you do a judgment task by hand, build a tool.
> This one says the third time your tool gets the same finding, the tool is wrong.

The second sentence is wrong, and the rule it belongs to says so earlier in
the same section --- its trigger is the **second** occurrence.
The number came from the neighbour, whose bar genuinely is the third.
Parallel structure is the mechanism: writing "That rule says X / This one says
Y" pulls the shape of X into Y, and a parameter rides along inside the shape.

**Three things conspire to hide it**, which is why it needs a named check rather
than ordinary care.
The imported parameter is *correct about the neighbour*, so the sentence
survives a spot-check aimed at the neighbour rather than at your own rule.
The contradiction sits far enough away to be invisible locally, so the paragraph
reads fine on its own.
And the parallelism makes the wrong value look deliberate --- third against
third scans as a designed symmetry rather than as a slip.

**The cost is highest in an auto-loaded instruction fragment**, where the reader
is an agent rather than a person.
A person who notices two thresholds asks which is right.
An agent gets two sanctioned readings and may reasonably take the more permissive
one --- which, in the case behind this entry, was exactly the behaviour the rule
existed to prevent.

So when a sentence contrasts your rule with another, **re-read your own rule's
statement, not the neighbour's**, and confirm every number, threshold, scope, and
disposition in the contrast matches it.
Where the two genuinely differ, say that they differ and why, in the same
breath.
An unexplained asymmetry invites the next reader to "fix" it back into agreement.

- **Do:** verify each parameter in a contrast sentence against your own rule's
  statement, not against the rule you are contrasting with.
- **Do:** state a deliberate asymmetry as deliberate, with its reason, so it is
  not read as an oversight.
- **Don't:** let parallel phrasing carry a neighbour's number, scope, or
  threshold into your rule.
- **Don't:** treat "that number is right for the other rule" as the check
  having passed --- the question is whether it is right for yours.

(Morrison-Lab/ai-config#1742, from the review of
[#1735](https://github.com/Morrison-Lab/ai-config/pull/1735).
The fragment added there stated its trigger as the second recurrence in both its
rule statement and its Do/Don't pair, and as the third in the sentence
contrasting it with
[`deterministic-tools`](../principles/deterministic-tools.md).
The construction is widespread here rather than incidental: `grep -rn "pointed
the other way\|the mirror of\|inverts cleanly" shared/
--exclude=fact-check-prose.md` returned 9 hits when this was written, and that is
one phrasing family among several.
The exclusion is load-bearing rather than tidy: this paragraph quotes the pattern
it searches for, so a run that includes this file counts itself.)

## An availability claim about a repository is a state claim, not a safe default

The **Factual claims** bullet above already covers claims checkable against an
external source.
This is the shape that slips past it: a claim about a repository's or
service's *current status* --- public or private, released or unreleased,
open-source or not --- reads as a safe default rather than as a claim, because
it lines up with intent rather than with anything actually asserted.

Writing "open-source, available at `<URL>`" in a Code and Data Availability
statement, a README, or similar prose feels natural when publication is
planned or eventually expected.
It is a claim about **state** in
[`metacognitive-monitoring`](../workflow/metacognitive-monitoring.md)'s
taxonomy, and a claim about state gets re-queried, not recalled from what
seems likely.
A repository actively being developed toward eventual publication is not
automatically public yet, and intent to publish is not evidence of the state
now.

Query the system directly before writing the claim: `gh api
repos/<owner>/<repo> --jq .private`, or an unauthenticated fetch of the given
URL.
Neither a `DESCRIPTION` file's `URL:` field nor "most packages like this
eventually go public" settles it, since both describe intent rather than the
live state.

- **Do:** verify a repository's or service's current visibility live, before
  asserting it in an Availability statement, README, or similar prose.
- **Do:** treat a live-looking URL offered as evidence of accessibility as
  itself a claim needing the same check.
- **Don't:** write an availability or open-source claim as a natural default
  because publication is planned or intended.
- **Don't:** infer current visibility from a config file's URL field, or from
  what similar projects usually do.

This is a first occurrence of this specific pattern, so it does not yet clear
[`deterministic-tools`](../principles/deterministic-tools.md)'s
third-occurrence bar for a dedicated instrument.
Revisit as a check only if the pattern recurs.

## An insertion asserts something about the whole file, not just the added lines

Two earlier sections in this file each turn a sentence back on its own document --- [`Check a general claim against the concrete numbers in the same document`](#check-a-general-claim-against-the-concrete-numbers-in-the-same-document) and [`A contrast sentence imports the neighbouring rule's parameters`](#a-contrast-sentence-imports-the-neighbouring-rules-parameters).
Both compare the new text against something *inside* the passage being written --- a figure the same passage reports, or the rule the contrast sentence is stating.
This one compares it against a sentence it never touched.
Naming them beats counting to them here, deliberately, because the section directly above this one ([`An availability claim about a repository is a state claim, not a safe default`](#an-availability-claim-about-a-repository-is-a-state-claim-not-a-safe-default)) is about verifying against **external** live state and is not one of them.

Inserting a paragraph into an existing fragment publishes a file, not a paragraph.
Whatever the insertion claims, the file now claims, alongside everything the file already said --- so a sentence a dozen lines away that **qualifies, bounds, or hedges the same phenomenon** is part of the assertion you are making, and contradicting it makes the fragment say both things at once.

**Nothing in the normal loop looks there.**
The author reads the insertion, which is coherent on its own.
The reviewer reads the diff, and the contradicted sentence appears in it as context or not at all, so a review can be careful, correct, and still never consider it.
This is the instrument-soundness argument [`sync-with-main`](../workflow/sync-with-main.md) already states for merges --- "when a defect can be introduced by **deleting** a line, any instrument keyed on added lines is unsound" --- borrowed for its *reasoning* rather than for its merge case.
Here the added line is the defective one, and it is only defective **relative to an unchanged line**, which leaves every diff-scoped check equally blind.

**Read the surrounding paragraphs before landing the insertion, not the insertion point.**
Read far enough out to cover the section the insertion joins, and look specifically for a sentence that already limits the claim you are about to state without limits.
A hedge is the likeliest collision, because a hedge and a confident restatement of the same finding are the two natural things to write about one phenomenon.
Duplication is the same read's second finding --- an option list or definition the file already owns elsewhere --- and [`challenge-redundant-content`](../workflow/challenge-redundant-content.md) governs what to do with it.

**This does not license checking your claim against the neighbour.**
[`A contrast sentence imports the neighbouring rule's parameters`](#a-contrast-sentence-imports-the-neighbouring-rules-parameters) above says the neighbour is where a wrong parameter comes *from*, never what you verify against, and that still holds: a deliberate asymmetry between two rules is sanctioned there.
The question here is different --- not whether your parameter matches the neighbour's, but whether the file now states two incompatible things about **one** phenomenon.
Where the difference is deliberate, say so in the insertion, so the next reader does not reconcile them by deleting one.

- **Do:** read the whole section an insertion joins, before pushing it, for a sentence that qualifies or bounds the same phenomenon.
- **Do:** rewrite whichever of the two is wrong, or state the difference as deliberate in the insertion itself.
- **Don't:** treat a clean review as evidence of consistency --- the reviewer read the diff, and the contradicted sentence was not in it.
- **Don't:** confuse this with a deliberate asymmetry between two rules, when the defect is two readings of one phenomenon rather than two rules with different thresholds.

No mechanical check is proposed, and this is not a case where one is being deferred: contradiction between two paragraphs is semantic, so it is not lexically decidable over the artifact, and [`grep-is-not-coverage`](../workflow/grep-is-not-coverage.md)'s point applies to any grep that would stand in for it.
The reviewable action is the read, not an instrument.

(Morrison-Lab/ai-config#1788, 2026-08-20.
Commit `4d1a979b` inserted a paragraph into [`self-review-fallback`](../workflow/self-review-fallback.md) calling a high-denial review stub a "non-recovering" subcase, asserting that "re-running this pattern has repeatedly NOT recovered", and that "two high-denial stubs back to back is conclusive".
Thirteen lines below, untouched by the diff, the file already said that two stubs back to back is "still not conclusive" and that the failure modes behind stubs "don't always repeat".
The automated reviewer read the same diff and reported only a tense problem on a different line.
The insertion additionally re-listed a set of reviewer options the same file defines in another section, which [#1778](https://github.com/Morrison-Lab/ai-config/pull/1778) was concurrently editing.
Tracked as [#1794](https://github.com/Morrison-Lab/ai-config/issues/1794), and corrected on the branch by `0cc398ca`.
This section's own first draft then committed the same error: it opened by describing "the two sections above", carrying that framing over from its neighbour, when the section directly above it argues the opposite of what the sentence attributed to it.
The reviewer on [#1795](https://github.com/Morrison-Lab/ai-config/pull/1795) caught it, which is worth recording as evidence about the remedy rather than about the author --- naming a target beats counting to it, exactly as [`forward-references`](forward-references.md) says, and the count was wrong here because an unrelated section had been inserted between the two being counted.)

(Second case, 2026-10-22, in PR [#4690](https://github.com/Morrison-Lab/ai-config/pull/4690).
The inserted text was a dated measurement, not a hedge, and the same collision followed.
The measurement was appended to step 3 of [`delegate-to-opencode`](../../skills/delegate-to-opencode/SKILL.md) and qualified two older sentences the first draft never touched: step 1's "confirmed-working route" claim and an earlier step-3 bullet recommending a retry on a different model or a shorter prompt.
Reviewers found these across several review rounds, and later commits on the PR fixed both (the PR's [round-history comment](https://github.com/Morrison-Lab/ai-config/pull/4690#issuecomment-6354793764) lists them).
So the read this section prescribes also covers a new measurement: search the file for older advice the measurement qualifies or contradicts, and update it in the same edit.)

(Third case, 2026-12-01, in [Morrison-Lab/mcs#216](https://github.com/Morrison-Lab/mcs/pull/216).
A changed definition is an insertion into every page that uses the term, so the read reaches past the file.
The PR added $0$ to the natural numbers and listed statements "left alone because they stay true with 0 included".
Two of them were false at $0$: the digit-count theorem, since $d(0) = 1$ but $10^{0} > 0$, and the big-O definitions, whose functions on all naturals could no longer include $\log_2 n$.
Review caught both.
When a definition gains or loses an element, evaluate every statement that uses the term at that element, including the domains of functions defined on the set, before writing "still true".)

## A number in a commit message is an assertion nobody re-derives

The section on your own PR descriptions above names the commit message as a
surface this checklist covers.
What it does not say is that the commit message is the surface where an
unmeasured figure most reliably survives.
Every other place a figure appears has a reader with a reason to check it:
a PR body gets read against the diff,
prose gets read against the file it describes,
a changelog line gets read against the behaviour it announces.
A commit message is read for its subject line and skimmed for its body,
so a number inside one is asserted into permanent history and re-derived by nobody.

**A figure about state the commit did not touch is an assertion the commit has no standing to make.**
This is the mirror of
[`An insertion asserts something about the whole file, not just the added lines`](#an-insertion-asserts-something-about-the-whole-file-not-just-the-added-lines)
above.
That section says an insertion claims for the whole file;
this one says a commit message may claim only for what the commit changed.
A `git show --stat` settles the boundary in one command,
and it is the command nobody runs before writing the sentence,
because describing what you just did feels like reporting rather than measuring.

**The remedy is usually to delete the number, not to correct it.**
Ask what the figure is load-bearing for.
Where a formatting change is being explained, the answer is nothing:
the reader needs to know the change was a split at a clause boundary,
and the character counts on either side of it decide nothing the reader will do.
A wrong figure then costs an amend --- or several --- to repair a sentence that was carrying no information to begin with.
Where a figure genuinely is load-bearing, measure it,
and re-derive it rather than inheriting it, per
[`address-every-comment`](../workflow/address-every-comment.md)'s
"a figure inherited from the tracking issue is both the copy git keeps and the copy nobody verified".

- **Do:** state what the change did, and leave the change's measurements out of the message unless a reader has to act on them.
- **Do:** run `git show --stat` before writing any count into a commit message, and confine the claim to the lines it reports as changed.
- **Do:** re-derive a load-bearing figure from the artifact at the moment of writing the message.
- **Don't:** quantify a formatting change --- a range, a character count, a line count --- to make the message sound measured.
- **Don't:** state a measurement of a neighbouring line the commit left alone,
  however natural it is to characterize the result rather than the edit ---
  rationale about untouched code is ordinary and welcome, and a count of it is the claim this rules out.
- **Don't:** treat an amend as the cheap remedy for a figure you could have omitted;
  [`address-every-comment`](../workflow/address-every-comment.md) recommends the amend for a **wrong** figure in an unmerged message,
  and this bullet is about not writing the figure at all.

(Morrison-Lab/ai-config#3060, 2026-09-03.
One message said a re-wrap brought a line "into the corpus's 60-to-80 range"
when the three resulting lines measured 54, 84 and 81, none of them in range.
Its replacement said the split "replaced a 143-character line with three of 54, 84 and 81"
when it produced two, the third having pre-existed --- `git show --stat` on `f9068299` reporting 2 insertions and 1 deletion.
The two errors have different causes, and only the second is about neighbouring state:
the first misread a range against the two lines the commit created,
while the second counted a line the commit never touched as one it had produced ---
a claim about surrounding text the commit had no standing to make.
Each cost a message-only amend to repair.
The amends are why this record cites the quoted messages rather than counting the rounds:
rewriting a message destroys the copy a later reader would check,
so a count of them is a figure this section's own rule would refuse.
The reviewer's closing judgement is the transferable half:
the figures were load-bearing for nothing,
the paragraph's content was "split at the clause boundary",
and the honest form carries no numbers at all.
Tracked as [#3158](https://github.com/Morrison-Lab/ai-config/issues/3158).)

**The amend that repairs one such figure is where the next one enters, so the
fix round is the exposure rather than the recovery.**
The passage above treats the amend as a cost.
What it does not say is that the amend is itself an act of composition,
performed under exactly the conditions that produced the original ---
describing what you just did, quickly, about a passage you are looking at
rather than measuring.
So the corrected message gets a fresh unmeasured figure, and the correction
reads as diligence while carrying the same defect one layer down.

Two things make this harder to catch than a first-draft error.
The amend is *targeted*, so attention sits on the number that was wrong and a
different number in the same sentence inherits the credibility of the fix.
And the rewrite destroys its own evidence, per the case record above: there is
no diff between a message and its predecessor, so nothing a later reader sees
shows that the figure ever changed.

(Recurrence, ucdavis/lbt#7, 2026-09-15: the original commit and its first amend each carried the same two figures that disagreed with their own diff, and the second amend fixed both.
"145 packed lines" where the diff showed 117, and "three negation-reversal antitheses" where two were antitheses and the third was a metaphor removal.
The second widens the class this section states.
It counts the *kinds* of edit in the diff, not its size, so `git show --stat` cannot settle it and only reading the hunks can --- which is why a message describing a mixed cleanup is likelier to carry one of these than a message describing a single mechanical change.
A parenthetical in the same message named four of the five items its own lead-in counted, which is [`check-leadin-counts.py`](../../scripts/check-leadin-counts.py)'s defect class on a surface that checker does not read --- and not its shape: that checker requires the count to open the last sentence of a lead-in line with the enumeration below it, while this count sat mid-sentence inside a bullet with the items inline in parentheses.
[`hooks/flag-positional-figure-in-commit-message.py`](../../hooks/flag-positional-figure-in-commit-message.py) shows the surface is reachable --- a `PreToolUse` guard sees the message before the commit exists --- so a commit-message count check is buildable, though it needs a predicate for the inline-parenthetical form rather than a port of the existing bounds.)

**A *positional* figure is in scope here, not only a measurement of the
change.**
"Thirteen lines above", "the section three lines below", "the sibling 39 lines
down" locate a passage rather than size an edit, so they slip past a reader
applying the rule above, which is worded around counts of what the commit
touched.
They are worse than a size claim on two counts.
They are load-bearing for nothing --- a reader who wants the passage searches
for it --- and they go stale on the next insertion anywhere between the two
points, so a figure that was true when written becomes false with nobody
having edited it.
The remedy is the one stated in
[`An insertion asserts something about the whole file`](#an-insertion-asserts-something-about-the-whole-file-not-just-the-added-lines)'s
own case record: naming a target beats counting to it.
Name the section, or quote its heading, and the sentence survives every later
edit.

- **Do:** re-derive every figure in an amended message, including the ones the
  amend was not about.
- **Do:** name a passage by its heading or a quoted phrase, rather than by its
  distance from where you are standing.
- **Don't:** treat a message you are correcting as already checked --- the
  correction is the first draft of a new sentence.
- **Don't:** write a positional figure into a commit message on the grounds
  that it is true right now; the next insertion falsifies it and nobody
  re-reads it.

(Morrison-Lab/ai-config#3060 and #3167, 2026-09-03, recorded here rather than
as a sibling section because it is this same rule failing rather than a second
one.
Both PRs put positional figures into commit messages --- "into the corpus's
60-to-80 range", "three lines below", "twelve lines above" --- and none was
load-bearing.

Only two of the three are checkable now, and the difference between them is
the record worth keeping.
`2156b439d` asserts "three lines below" in its own voice, so a reader can
fetch the claim and test it.
`d29d33c71` carries "twelve lines above" only to disavow it, so what survives
there is the correction rather than the assertion --- and reading that grep
hit as the assertion is
[`verify-the-right-artifact`](../workflow/verify-the-right-artifact.md)'s
substitution.
The "60-to-80" message survives nowhere: it was amended away, and no reachable
commit carries it.

Successive drafts of this paragraph tried to say more --- that the three
formed a chain, that one gap was ten, that another was thirteen --- and each
attempt was refuted by the history rather than by argument.
The reconstructions were plausible every time, which is the finding: a
rewritten message destroys the copy a later reader would check, and nothing
about the gap announces itself, so each attempt filled it confidently and
wrongly.
Cite the squash commit on the default branch, or name the PR alongside a
pre-squash SHA.
Such a SHA is reachable from no branch, so it does not resolve in a fresh
clone until the reader fetches `refs/pull/<N>/head` --- which reaches the
PR's final head and its ancestors, and so not a message that was amended
away.

That a rule gets broken while being authored is not itself the finding, and is
already stated in this corpus three times over:
[`learn-from-review-findings`](../workflow/learn-from-review-findings.md),
[`no-empty-promises`](../workflow/no-empty-promises.md) and
[`fully-clean.cases.md`](../workflow/fully-clean.cases.md) each put it as a
rule consulted at read time and broken at composition time.
The recordable remainder is the positional shape above, and the way a rewritten message hides its own history.

Whether the condition deserved a guard was measured rather than argued.
`hooks/flag-positional-figure-in-commit-message.py` is the result, and
[`deterministic-tools`](../principles/deterministic-tools.md)'s
third-occurrence bar is what licensed building it: the pattern
`~?\b\d+\s+(?:lines?|characters?|chars?|words?)\s+(?:above|below|earlier|later)\b`
matched 14 occurrences across 13 commit messages, measured 2026-09-03 over
roughly 2,400 commits, and every one was the decorative-positional shape,
with no legitimate code-move description among them.
It warns and never blocks, because whether a figure is load-bearing is not
lexically decidable even where its shape is.

**What the measurement was for is worth stating, because it changed the
guard.**
A first version also matched `\b\d+-to-\d+\s+range\b`, on the strength of the
"60-to-80 range" case recorded above being one of the three.
That arm turned out to have exactly one match in the whole history, and the
match was a **misfire**: a commit saying "the 60-to-80 range is human
guidance" states what the style guide asks, locates no passage, decays on no
insertion, and loses its meaning if the number is deleted.
The message the arm was built for had been amended away, so it was never in
the population at all.
An arm with no true positive and one false positive is exactly the noise that
costs a warn-only guard its credibility, so it was dropped --- which is the
measurement doing the work an argument could not, since the shape was
proposed on a real case and still failed to earn its place.

The denominator is deliberately approximate and dated, and two drafts of this
paragraph are why.
The first said "15 of 2412 commit messages", conflating occurrences with the
messages carrying them and pinning a total that writing the sentence had
already moved.
The second carried the range arm's match into the claim that every match was
the target shape, which an adversarial review refuted by reading the commit.
Both are this section's own rule failing inside the paragraph recording it,
on figures load-bearing for nothing: what the measurement establishes is that
the shape is rare and its matches are true positives, and no reader acts on
the total.)

## A tool's behaviour quoted in a commit message is written after the measurement, not before

The section above covers a figure in a commit message.
This covers a quotation: the error text a tool printed, the exit status it returned,
or the behaviour a reviewer ascribed to it,
written into the body as the reason for the change.
The inherited-claims bullet near the top of this file governs restating such a claim in a doc or a comment,
and "A block presented as program output is a claim, so capture it rather than composing it" above governs a block composed from memory in a doc;
this governs the commit body, where the sentence is inherited from a reviewer's paraphrase and the draft usually precedes the measurement.

A commit message is usually drafted before the commit,
and often before the measurement the message describes has been read,
because the change was made to answer a reviewer's finding
and the finding already says what the tool does.
So the body inherits the reviewer's phrasing of the tool's behaviour,
and the phrasing is checked against nothing:
the reviewer paraphrased, the author copied, and the tool's own output never entered the text.
For the reason the section above gives (rewriting destroys the copy a later reader would check),
the correction goes on the PR and into the squash body rather than into an amend,
and the wrong quotation stays in the history.
The same `address-every-comment` bullet the section above cites recommends the amend for a wrong figure;
under squash merge the intermediate body never reaches `main`,
so the squash body is the copy that rule is about, and the two agree.

- **Do:** run the command, read its output and status on screen, and only then write the sentence that quotes them.
- **Do:** when the change answers a reviewer's description of a tool's behaviour,
  treat that description as a claim to measure before it becomes the commit's own.
- **Don't:** write a tool's error text or exit status into a commit body from a reviewer's wording
  or from the result you expect.
- **Don't:** draft the body before the gate chain runs and leave it untouched after the chain prints something else.

(Morrison-Lab/ai-config#3154, 2026-09-03, three times in one evening on grep alone.
`75829fad`'s body said a `-zz` subject "exits 2 with \"invalid option\"";
on GNU grep 3.11 `-zz` is the valid `-z` flag twice, so grep took the first path as its pattern and searched the current directory instead,
exiting on whether that accidental pattern matched; `-Q` is the case that exits 2.
`a51a170f`'s body quoted the error for a `[` subject as "Unmatched [", the reviewer's wording, where the tool prints "Invalid regular expression".
The prose line that same commit added, and the prepared squash body, said a bare `(` motivates `-F`;
`(` is a literal in grep's default BRE mode, and of the four characters the two versions of that prose line name (`[`, `(`, `.`, `*`) only `[` errors, which `27bb9588` corrected.
The `(` case was caught by an adversarial verdict that ran the command;
the other two surfaced while re-measuring for the next round's PR comment,
and each correction went onto the PR and into the squash body rather than into an amend.
The same day's fourth case was not grep:
`e698c456`'s body called three commits "not fetchable" from a short-SHA fetch on a shallow clone,
retracted in `709bc612`'s body on the same PR.)

## An elapsed-time claim is a computation, not a memory

The section on claims inherited from upstream discussion covers a figure you
took from somewhere.
This covers the figure you took from nowhere: "an hour ago", "earlier today",
"four hours later".

It is the one quantity that feels **observed** rather than derived, because you
were present for the interval.
Nothing about writing it prompts a check, in the way a version number or a file
count does --- those are obviously lookups, and a duration feels like something
you already know.

**You do not know it.**
An agent's sense of elapsed time is anchored to turns and tokens rather than to
a clock, and those run at no fixed rate against wall time.
A stretch of many tool calls reads as long whether it took four minutes or
forty.

**The error has a direction**, which makes it worth more than a general warning.
Both figures measured below were **over**-estimates, by factors of about three
and about sixteen.
The bias runs one way because the felt duration tracks work done, and dense work
compresses into little clock time.
So treat your own elapsed-time estimate as an upper bound at best, and derive
the number.

Both endpoints are almost always recorded --- a commit timestamp, a merge event,
a comment's `created_at`, a run's `started_at`.
Subtract them.

- **Do:** derive a duration from two recorded timestamps, and cite them.
- **Do:** read a duration you are about to write as a claim of the same kind as
  a version number, since both are lookups wearing different clothes.
- **Don't:** report elapsed time from the sense of how much happened --- that
  measures the work, not the interval.
- **Don't:** treat "I was there for it" as evidence; presence is what makes this
  feel exempt.

(Measured twice on 2026-08-21, in one session, after the first had already been
corrected.
On [ai-config#1838](https://github.com/Morrison-Lab/ai-config/pull/1838) a
corpus entry claimed two events were "ninety minutes" apart; review derived the
real gap as about twenty-nine minutes from `17:12:39Z` and `17:41:36Z`.
Two PRs later, on [#1840](https://github.com/Morrison-Lab/ai-config/pull/1840),
the PR body said a dependency had merged "four hours ago"; review derived
**about fifteen minutes** --- 14m49s --- from a merge at `18:14:25Z` and a
commit at `18:29:14Z`.
The second figure was not inherited from anywhere --- unlike the first, which at
least came from an earlier comment, it was generated whole.
Both were wrong in the same direction.

This entry then needed three review rounds to get its own arithmetic right,
which is the strongest evidence it has.
The first draft said "fourteen", having floored the subtraction and reported the
floor as the value.
The second gave the over-estimate factor as eighteen where 240/14.82 is about
sixteen --- a ratio nobody had computed, sitting in the sentence that says to
compute ratios.
Neither was caught by writing carefully about the very discipline they violate;
both were caught by review.
So: deriving a number is not the whole of it.
An integer division is an estimate wearing a computation's clothes, and a figure
derived FROM derived figures needs its own arithmetic run rather than an
eyeball.)

**A third case, and the arithmetic was right.**
The operand was stale.

2026-09-09, during a scheduled sweep.
A peer session's claim comment on [#3340](https://github.com/Morrison-Lab/ai-config/issues/3340) was reported as "~3 hours ago".
It was **45 minutes** old --- 45m15s, from a claim at `10:51:46Z` read at `11:37:01Z` --- an over-estimate by a factor of 3.98, the same direction and magnitude class as the 2026-08-21 pair above.

What makes it worth a separate entry is that none of the remedies above would have caught it.
A clock reading was taken in that very turn, and the subtraction from it was sound.
The timestamp it subtracted came from a query run an hour earlier, when the newest comment on that issue was a **different** one --- a new comment had arrived between the two checks.
So the age was computed correctly, from an operand that had silently expired.

The general shape is worse than misremembering an interval, because every instinct that guards against that fires and passes: a clock was read, a timestamp was on hand, arithmetic was performed.
What was never checked is whether the two operands describe the same moment in the same artifact.
A repeated query against a moving collection --- an issue's comments, a PR's reviews, a run list --- returns a different last element each time it is run, so `[-1]` is not a stable referent across turns.

The remedy is the one this whole section already prescribes, applied to the operand rather than the clock: read both numbers in the turn that uses them.
Pairing a body fetched now with a timestamp fetched earlier is the same class of error as [`verify-the-right-artifact`](../workflow/verify-the-right-artifact.md) names for a cached copy standing in for an origin, at field granularity.

- **Do:** re-read the timestamp in the same turn as the content whose age you are reporting, not only the clock.
- **Do:** treat `[-1]` on a growing collection as a query result rather than an identifier --- it names a different element after anything is appended.
- **Don't:** carry a timestamp across turns and subtract a fresh clock reading from it;
  the arithmetic will be right and the answer wrong.
- **Don't:** read "I measured this" as covering the operands --- it usually covers only the clock.

(Tracked as [#3455](https://github.com/Morrison-Lab/ai-config/issues/3455), which proposes extending `hooks/no-unmeasured-clock-claim.py` to relative-age claims keyed on a timestamp read in the same turn.
That hook currently matches absolute Pacific times only, so it guards "as of 04:37 PDT" and not "45 minutes ago" --- the harder of the two, since only the second requires arithmetic.)

## An instrument named in a rule must be one that exists

Naming a check as "an awk pass" or "a scan" reads as grounding a rule in something mechanical.
That grounding is the whole appeal of an instrument,
per [`algorithmatize-checks`](../workflow/algorithmatize-checks.md).
That appeal survives even when no such instrument exists in the repo.
That survival is what makes this a fact-check gap rather than a wording one.
The sentence names a tool the way a version number names a release,
and the claim is false in the same way an uninspected version number can be.

The tell is that the author really did run something.
An ad-hoc `awk` one-liner or a manual `grep` during the session produced a real result,
and writing that command up as "an awk pass" or "a scan" describes that session's shell history
rather than a repo artifact a later reader could run.
Nothing about the sentence signals the difference,
so the sentence reads as citing an instrument while citing a memory of typing a command once.

Before naming an instrument in a rule,
`ls` or `grep` the repo for that instrument and cite the path that runs it.
When no such path exists,
either say so plainly ("no repo check does this; this is judgment")
or build the instrument first and then cite it.

- **Do:** run `ls` or `grep` for the named script before writing that script into a rule, and cite the script's path.
- **Do:** write "unautomated judgment" when that is true,
  rather than dressing the check as an instrument that does not exist.
- **Don't:** promote a one-off shell command run during the session into a rule's instrument list.
- **Don't:** write a check into an instrument list on the strength of its sounding mechanical.

([ai-config#3061](https://github.com/Morrison-Lab/ai-config/pull/3061), 2026-09-02:
a new section listed "line length (an awk pass)" and "ambiguous pronouns (a scan)" as deterministic pre-dispatch instruments.
Review found that no such scan exists anywhere in the repo,
that [`ambiguous-reference`](ambiguous-reference.md) itself says an ambiguous antecedent
"has no decidable condition" and "stays in the judgment residue",
and that the repo's actual gate is the sentence-and-clause checker,
`scripts/vendor/gha-check-new-line-breaks.py`,
documented in [`semantic-line-breaks`](semantic-line-breaks.md),
not a raw character-length pass.
The author had run an ad-hoc `awk` and `grep` during the session and wrote them up as if they were repo instruments.)

## A prompt is a standing instruction, so it gets more checking than documentation

Prose that steers a model --- a review workflow's `prompt-addendum`, an agent's `CLAUDE.md`, a skill body, a subagent brief --- is not read once and judged.
It is executed on every future run,
by a reader that cannot ask which of two readings was meant.
So a false sentence in it does not mislead one reader;
it propagates into every verdict or edit made under it,
and nothing downstream reports where it came from.

In practice it gets less checking than a PR body,
because it sits inside a YAML or config file and reads as configuration rather than as a claim.
The checks above apply unchanged.
The ones that bite hardest are state claims (what a repository contains, what happened in it)
and unhedged absolutes,
since an instruction that says where *not* to look is a scope claim the reviewer will obey.

- **Do:** fact-check prompt text sentence by sentence before committing it,
  running the same state queries you would for a PR body.
- **Do:** describe the tree the prompt runs against,
  which is the default branch at run time rather than the unmerged branch you wrote it on.
- **Do:** state a hazard as what to check and what makes it easy to miss,
  not as a story of how it was found --- a list of hazards over a narrative about them.
- **Don't:** write an incident, a repository's contents, or a "this is safe" absolute into a prompt from recall.
- **Don't:** treat prompt text as configuration because it lives in a YAML string.
- **Don't:** encode a relation between events --- which check caught which,
  what happened before what, who is responsible --- when a claim about the
  hazard itself would do the reader's job just as well.

([`Morrison-Lab/mln#25`](https://github.com/Morrison-Lab/mln/pull/25), 2026-09-21:
nine false or misleading claims in the review workflows merged in `mln#23`,
found by an adversarial review of the sibling `mlg#5`.
It carried the unhedged "material arriving is safe"
in the sentence telling the reviewer where not to look.

That round also "corrected" the addendum's claim that three disclosure leaks
"reached this repository" to say nothing had been pushed,
on the evidence that `main`'s history held none of the files.
**That correction was itself false**, and is the worked example
in [`git-branches`](../../memories/git-branches.md)'s
"Scrubbing a later commit does not remove what an earlier commit already pushed" section:
the material was pushed on a pull-request branch and stays reachable through that PR's refs,
so a clean `main` was the wrong artifact to check.
The original claim was right, and a round of review replaced it with a wrong one.)

**Narrative structure is a defect factory in its own right, independent of any single false claim inside it.**
A prompt that *narrates* an incident --- what happened, in what order, which
check caught it, who is responsible --- asserts a relation between events on
top of every claim about the events themselves.
A relation costs more to keep true than a claim about a thing, because it
decays whenever any one element is edited: fix the date of one leak and the
"after" clause pointing at it goes stale, fix which check caught a leak and
the ordinal position in the list is now wrong, without either edit touching
the sentence that broke.
No single query settles an ordering or attribution claim the way a query can
settle "does this secret exist", so nobody re-derives the relation when
editing one sentence near it --- and the narrative reads as informative
precisely because it sounds like it is telling the reader something, when
what it is telling them adds no instruction value a hazard list would not
carry on its own.

(`Morrison-Lab/mlg#5`, 2026-09-22: two GitHub Actions caller workflows carried
a `prompt-addendum` that told the review bot about three past disclosure leaks,
in narrative form, so it would check for the same classes.
Because gha#904 means a repository's first-workflow PR cannot get an automated
review, ten rounds of adversarial fallback review ran against the addendum.
Rounds 4 through 10 produced 23 findings, and almost none were YAML or logic
defects.
A few were claims about what the pinned callee does: an exhausted quota is not
caught pre-flight, only a missing secret is; a draft, fork, or bot-sender skip
concludes `skipped` rather than `success`; a `GITHUB_TOKEN` push fires no
`synchronize` event at all, so no run exists for the sender gate to skip.
One was a permission claim that got acted on and then had to be reverted: a
round singled out `id-token: write` as the worst scope to expose, the next
commit dropped it, and two rounds later a further commit put it back, because
all five scopes the callee's job requests are required and a caller missing
any one fails the run before it starts.
The rest, and the majority, were the incident narration: the wrong three leaks
(two list items described the same mistake, and the first leak actually caught
was missing), in an order the commits refute, credited to checks that did not
catch them, with a claim that a sweep could not have caught something the
sweep's own README says it did catch.
Three consecutive rounds found a new error in the chronology alone, and each
fix was locally correct and introduced the next, because the narration
asserted relations between events that no single query settles.
**Patching each narration error individually reads as diligence, and is what
kept the defect alive for three rounds** --- what ended it was deleting the
chronology: state what each hazard is and what makes it hard to see, and drop
every claim about sequence and attribution.
A prompt's job is to tell the reader what to check, not to recount how the
team found out.
A related, narrower finding from the same rounds: a secrets listing returns
names, not scopes, so it cannot support "no secret here can do X" --- name the
specific secret the consumer reads instead.)

## Read a config list's own comment before stating why an entry belongs on it

Before proposing to add an item to an allowlist, blocklist, or exclusion list,
or asserting in prose or comments what its entries have in common,
read the comment or documentation defining that list.
Inferring a list's purpose from its identifier name
or from the immediate error or outage you want to bypass
produces claims about code intent that contradict the code itself.
An exclusion list usually exists for one narrow, permanent property
(such as an entry lacking a DOI or requiring a custom fixture),
not for transient failure modes (such as an upstream 503 HTTP outage).
A claim about why an entry belongs on a config list
needs the defining comment or documentation as its source.

- **Do:** read the comment or documentation defining an allowlist or exclusion list
  before proposing an entry or describing what entries have in common.
- **Do:** verify that an entry satisfies the list's defining criteria
  rather than matching the error symptom currently blocking CI.
- **Don't:** infer a list's purpose from its identifier name
  or from the immediate fix you want to land.
- **Don't:** use an exclusion list meant for missing identifiers
  to silence transient upstream outages for valid entries.

(Case record: [`fact-check-prose.cases.md`](fact-check-prose.cases.md).)

## A reason given for why a definition is narrow is a claim about its author

When asked why a definition covers only some cases,
for example why a notes repository defines a term only for densities,
the honest first answer is the one you can source:
the author's reason if it is recorded, and otherwise "I don't know their reason".
A mathematical justification you supply
(such as "a mode belongs to a density, not to the distribution")
is a separate claim that must hold on its own
and must not be presented as the reason the definition is narrow.
A definition is often narrow because it was written for one context,
and the wider usage may be standard.

- **Do:** say whether the narrowness is a convention of one text or a necessity,
  after checking how the term is used more widely (unimodal functions, the mode of a likelihood).
- **Do:** keep "here is a true fact about the term" apart from "here is why it was defined this way".
- **Don't:** turn a true property into a rationale for a limit you have not checked.

(Case: Morrison-Lab/psw#472, 2026-11-03.
The first answer said the pds `def-mode` was limited to densities for a mathematical reason,
and it was corrected when asked whether other functions can have modes.)

## When documenting a protection, check every way around it before the first push

Before pushing prose that instructs readers how to configure a protection
(a sandbox, an allowlist, a permission, a firewall, or a security guard),
check and state every way around it before the first push.
Reading only the setup or "how to turn it on" documentation
produces instructions that promise safety while leaving common bypasses unmentioned.
Fetch and read the full source documentation covering limits, precedence, and execution modes.

Specifically verify and state each of these four dimensions:

- **Modes:** what happens to the blocked case in every mode,
  not only the default one (e.g. bypass vs prompt vs strict).
- **Platforms:** where the control does not run,
  and what happens there (whether it fails open or fails closed).
- **Precedence:** what can override the setting
  (project vs user configuration, local overrides, environment variables, CLI flags),
  and whether list-valued options merge or replace.
- **Escape hatches:** retries, exclusions, exceptions,
  or commands and tools the control does not govern.

- **Do:** read the sections on limits, platform support, and precedence
  before writing prose that explains how to configure a protection.
- **Do:** explicitly state what happens when running under non-default modes or unsupported platforms.
- **Don't:** document a security control or sandbox from its "how to enable" section alone.
- **Don't:** assume a control fails closed everywhere without confirming its behavior across platforms.

(Case record: [`fact-check-prose.cases.md`](fact-check-prose.cases.md).)

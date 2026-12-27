# Big-picture principles

The central home for our big-picture development principles.
Each principle gets a short statement here plus links to the specific
rules and skills that operationalize it; a principle with enough depth
gets its own fragment file in this directory.

The specific rules stay authoritative for their own details.
This catalog is the index: it names each principle and shows how the
principles relate, so a new rule can be filed under the principle it
serves instead of floating free.

## The goals the principles serve

The catalog has three layers: these **goals** are the *why*, the
**principles** below are the *how*, and the specific rules and skills
each principle links to are the *what*.
We build code and prose that is:

- **Valid** — correct in logic, math, and claims — and **easy to
  externally validate**: tested, checkable by deterministic instruments
  (see [`algorithmatize-checks`](../workflow/algorithmatize-checks.md)),
  and cited so a reader can verify without re-deriving.
- **Reproducible** — a rerun from the same inputs yields the same
  result: pinned dependencies (`renv` lockfiles), controlled randomness
  (seeds via `withr::with_seed()`), and scripted pipelines rather than
  by-hand steps; the
  [`reproducibility-audit`](../../skills/reproducibility-audit/SKILL.md)
  skill runs the sweep.
- **Highly functional** — it does the whole job it exists for, not an
  approximation of it.
- **Reliable** — behaves correctly on every run, not just the demo run:
  edge cases handled, failures surfaced early and clearly rather than
  silently swallowed, and no flaky tests or race-prone automation.
  [`loop-hygiene`](../coding/loop-hygiene.md) covers three common
  `for`-loop defects in R, two of which surface only on input a fixture
  rarely contains (an empty vector, a classed vector) while the third
  degrades quadratically as the input grows.
- **Secure and private** — no leaked secrets or PHI (the `check-phi`
  capability in
  [`Morrison-Lab/gha`](https://github.com/Morrison-Lab/gha) scans for it),
  third-party dependencies vetted and SHA-pinned, and borrowed code
  license-gated with attribution
  ([`scout-peers`](../../skills/scout-peers/SKILL.md)).
- **Efficient** — economical with compute, memory, and people's time
  (CI minutes, review rounds); performance tuning beyond that needs a
  demonstrated hot spot, not speculation.
  The [`measure-performance`](../../skills/measure-performance/SKILL.md)
  skill is how that hot spot gets demonstrated: profile first, then
  microbenchmark only what the profile implicated, then confirm the win
  survives end to end.
  [`use-memoisation`](../coding/use-memoisation.md) is that trade in
  miniature: it buys speed with memory, so it needs the hot spot too.
- **Maintainable** — the next change is cheap: one home per fact, small
  units, no accumulated complexity debt.
- **Extensible** — new capability slots in without rework, because the
  units are composable and the abstractions are real ones.
- **Human- and AI-readable** — a reader (including future us) can
  follow it without archaeology: plain prose, idiomatic code.
  Equally legible to AI agents: conventions stated where agents load
  them (`CLAUDE.md`, shared fragments), greppable naming, and context
  that doesn't depend on out-of-band knowledge.
- **Reusable** — built once, usable across our repos; and conversely,
  built on what already exists rather than duplicated (DRW).

When a proposed rule or review finding doesn't clearly serve one of
these goals, question the rule rather than the code.

## KISS — keep it simple, stupid

Prefer the simplest construct that does the job, and treat added
complexity as a cost that needs justification.
The umbrella statement lives in `CLAUDE.md` ("KISS is the umbrella
principle"); when a case arises that no enumerated rule covers, apply
KISS directly.

Operationalized by:
[`challenge-unnecessary-complexity`](../workflow/challenge-unnecessary-complexity.md)
(the review side),
[`least-flexible-tool`](../coding/least-flexible-tool.md) (the general
form: prefer the construct that can do least),
[`avoid-nesting`](../coding/avoid-nesting.md) (and its prose/math
counterpart,
[`informal-definitions`](../writing/informal-definitions.md#this-is-kiss-applied-to-definitions-not-a-separate-rule) ---
don't nest one definition inside another, or name two concepts in one
heading with only one getting a citable id),
[`tidy-code`](../coding/tidy-code.md), and
[`per-operation-grouping`](../coding/per-operation-grouping.md).

## YAGNI — you aren't gonna need it

Build for the requirement in front of you, not a speculated future one.
Speculative generality — an abstraction layer with one user, a config
option nothing sets, a general result no caller needs — is complexity
debt taken on before any payoff.
KISS's counterpart on a different axis: KISS bounds *how simply* to
build what's needed; YAGNI bounds *whether* to build it at all.

Operationalized by:
[`challenge-unnecessary-complexity`](../workflow/challenge-unnecessary-complexity.md)
(flags an unnecessarily general result when a simpler equivalent
exists) and the premature-abstraction caution in "How the principles
relate" below.

## DRY — don't repeat yourself

Every fact and every piece of logic gets exactly one home; a second
copy is a sync bug waiting to happen, because updating one copy should
have updated the other and eventually won't.
Also known as the single-source-of-truth rule.

Operationalized by:
[`challenge-redundant-content`](../workflow/challenge-redundant-content.md)
(the review side),
[`centralize-or-distribute`](../workflow/centralize-or-distribute.md)
(the planning-side choice, within and across repos),
[`dont-copy-decompose`](dont-copy-decompose.md)
(no copying an existing setup into a second place),
[`reuse-docs-and-args`](../coding/reuse-docs-and-args.md),
[`avoid-hardcoding-external-data`](../coding/avoid-hardcoding-external-data.md),
[`structured-data-in-structured-formats`](../workflow/structured-data-in-structured-formats.md#one-home-per-fact-and-generate-every-other-copy)
(facts the project owns: one data file, generated views, and a CI
check that fails on stale output),
and the `find-overlap` / `consolidate-skills` / `consolidate-memory`
skills (the corpus-wide sweep).

## DRW — don't reinvent the wheel

Before implementing a new function or feature, check whether it has
already been done — in one of our own repos, or in a trustworthy
external source we could depend on, fork, or contribute to instead.

Full statement: [`dont-reinvent-wheel`](dont-reinvent-wheel.md).
Operationalized by:
[`prefer-packaged-functions`](../coding/prefer-packaged-functions.md)
(the R-function special case),
[`use-memoisation`](../coding/use-memoisation.md) (one instance of it:
cache with `memoise::memoise()`, don't hand-roll a cache environment),
the
[`prefer-upstream`](../../skills/prefer-upstream/SKILL.md) skill (the
search procedure), and the
[`scout-peers`](../../skills/scout-peers/SKILL.md) skill (license-gated
borrowing from peer repos).

## Don't incur technical debt

When the right way to do the work in front of you needs a change you
have not made yet, make that change as part of the work.
The moment debt is incurred is the moment you defer a fix you have
already diagnosed, and a filed tracking issue records that debt rather
than paying it.
The rule bounds new work only: adding a copy to un-migrated code is
yours, the un-migrated code itself is not.

Full statement:
[`dont-incur-technical-debt`](dont-incur-technical-debt.md), including
the case where duplicated logic corrupts its own tests, and why this
does not conflict with YAGNI.
Operationalized by:
[`dont-reinvent-wheel`](dont-reinvent-wheel.md) (the search that comes
one step earlier) and
[`report-mistakes-proactively`](../workflow/report-mistakes-proactively.md)
(file the issue -- necessary, not sufficient).
Contrast with, rather than apply,
[`address-every-comment`](../workflow/address-every-comment.md)'s Defer
disposition: it governs a finding on code that already exists, and
licenses nothing about a defect inside the diff you are about to push.

## Dead code is technical debt

Dead code is not harmless surplus; it is active technical debt that accumulates
carrying costs on every reader, coding agent, search tool, and test suite pass.
Treat obsolete functions, orphaned configuration files, unreferenced memory entries,
and commented-out code as defects to be eliminated systematically and promptly,
not as historical archives to be preserved in place.

Full statement: [`dead-code-is-tech-debt`](dead-code-is-tech-debt.md).
Operationalized by:
the [`prune-dead-code`](../../skills/prune-dead-code/SKILL.md) skill (systematic audit and removal procedure),
the [`tidy`](../../skills/tidy/SKILL.md) and [`simplify`](../../skills/simplify/SKILL.md) skills,
[`prefer-optionality-over-removal`](prefer-optionality-over-removal.md) (the boundary defining when removal vs optionality applies),
and [`dont-incur-technical-debt`](dont-incur-technical-debt.md).

## Modularity — small, single-purpose, composable units

Favor small, single-purpose functions and reusable units over long
monolithic blocks, so each piece can be found, tested, documented, and
reused on its own.
The formal names: the single-responsibility principle and separation of
concerns.

Operationalized by:
[`one-function-per-file`](../coding/one-function-per-file.md),
[`decompose-to-functions`](../coding/decompose-to-functions.md),
[`configurable-parameters`](../coding/configurable-parameters.md) (a unit
composes across call sites only when what varies between them is exposed
as a parameter, not buried as a literal), and the
"highly modular and idiomatic" review priorities in
[`gha`'s `CLAUDE.md`](https://github.com/Morrison-Lab/gha/blob/main/CLAUDE.md)
(favor small, single-purpose functions over long monolithic blocks;
flag duplicated logic, functions that do too much, and steps that
should be extracted and named).

The principle reaches past code, into prose documents and their structure
(Ezra Morrison, 2026-09-25: "this falls under the general principle of
favoring modularity and decomposition").
Four instances (he named the first three the same day):

- **Documents decompose into subfiles.**
  A Quarto chapter is a spine of `{{< include >}}` calls over one subfile
  per unit of content, roughly one div per file, so a reorder moves an
  include line instead of a block of prose.
  [`lecture-conventions`](../writing/lecture-conventions.md) sets the current rule:
  one div per subfile for new and revised content, solutions included.
  `d-morrison/rme` stated it first: its `CLAUDE.md` caps a `.qmd` source
  at about 100 lines, and its `.github/copilot-instructions.md`
  ("Decomposing content into subfiles") asks for one subtopic per subfile.
  `Morrison-Lab/mln`'s `AUTHORING.md` ("Subfiles") adapts it for the
  course notes.
  [Principles of Scientific Computing](https://morrison-lab.github.io/psc/)'s
  "Using Includes for Modular Content" (`chapters/quarto/advanced-features.qmd`)
  gives the same reasons: a reorder touches only the spine,
  and review sees organization and content changes separately.
- **Theorem-type divs do not nest.**
  A definition, theorem, lemma, corollary, proposition, example or remark
  never sits inside another; a special case gets its own div after the
  general one, and links to it.
  `mln`'s `AUTHORING.md` states it for the course notes.
- **Functions do not nest** without a specific efficiency or simplicity
  reason, stated beside the nested definition
  ([`avoid-nesting`](../coding/avoid-nesting.md)).
- **Every unit of analysis is as concise and minimal as it can be.**
  A mathematical expression, definition, theorem, proof, example or remark
  holds one idea.
  Abstract the complexity out into smaller, atomic definitions, results and
  expressions, each with its own name and identifier,
  and glue the pieces together with hyperlinks.
  This is the compositional approach of
  [modular programming](https://en.wikipedia.org/wiki/Modular_programming)
  applied to the notes (Ezra Morrison, 2026-10-16: agents "seem not to
  understand the overall philosophy of our notes").
  The canonical prose rule is PSW's
  [Build every unit from smaller atomic units](https://morrison-lab.github.io/psw/chapters/note-units.html#build-every-unit-from-smaller-atomic-units).
  Before writing a long display or div, name the pieces, give each its own
  macro or div, and link them.
  Every expression is maximally condensed and decomposed: one compact form,
  built from separately defined named pieces (expected squared error is the
  squared bias plus the variance plus the irreducible error), never the pieces
  expanded inline.
  In a note sheet or any reference table, each concept gets its own row:
  never two definitions in a row, never merge rows to save space (find the room
  another way), and never notation or assumptions inside a label (each
  assumption gets its own row).
  Ezra Morrison, 2026-10-22, reviewing lds#1267; canonical prose rules are in
  PSW's
  [Making expressions concise](https://morrison-lab.github.io/psw/chapters/notation.html#making-expressions-concise)
  and
  [Give each concept in a note sheet its own row](https://morrison-lab.github.io/psw/chapters/teaching-layout.html#give-each-concept-in-a-note-sheet-its-own-row).
  Apply the rule when you write a sheet, and sweep the diff for merged rows
  before requesting review.

Whenever one unit sits inside another only because it was written there
first, split it out.

## Least astonishment (POLA)

Prefer the construction a knowledgeable reader expects: idiomatic R
(tidyverse), idiomatic YAML/GitHub Actions, and naming and structure
that match the surrounding file and the ecosystem's conventions.
Surprise is a cost paid by every future reader, so a clever construct
has to earn it.

Operationalized by:
[`tidy-code`](../coding/tidy-code.md) and the "idiomatic" half of the
review priorities in
[`gha`'s `CLAUDE.md`](https://github.com/Morrison-Lab/gha/blob/main/CLAUDE.md)
(the Modularity entry above carries the "modular" half), following
[Principles of Scientific Computing](https://morrison-lab.github.io/psc/) and the
[tidyverse style guide](https://style.tidyverse.org/).

## Purity — no hidden side effects

Prefer pure functions: outputs determined by inputs, with no mutation
of global state and no I/O buried inside computation.
Isolate the side effects a program genuinely needs (file writes,
network, RNG, options) at its edges, and restore any temporarily
changed state rather than leaking it — e.g. `withr::with_seed()`
restores the RNG stream (the example in
[`prefer-packaged-functions`](../coding/prefer-packaged-functions.md))
and `withr::local_options()` restores session options.

In review: flag `<<-`, functions that read or write globals they don't
own, and computation interleaved with I/O that a pure core plus a thin
I/O shell would separate.

Operationalized by:
[`restore-global-state`](../coding/restore-global-state.md) --- when a
mutation is genuinely required, register the restore beside it
(`on.exit(add = TRUE)`, or the `withr::local_*()` family) so it runs on
every exit path, including the ones that throw.

## Self-documenting code

Let naming and structure carry the intent: descriptive object and
function names, small named functions in place of comment-labeled
blocks, and interface documentation (roxygen) on every function.
Reserve comments for what code cannot say — a constraint, a why, a
citation — not a restatement of what the next line does.

Operationalized by:
the [coding-style conventions in Principles of Scientific Computing](https://morrison-lab.github.io/psc/chapters/coding-style.html)
(naming, comments),
[`decompose-to-functions`](../coding/decompose-to-functions.md)
(a named function replaces a comment-labeled chunk), and
[`reuse-docs-and-args`](../coding/reuse-docs-and-args.md)
(inherited docs stay true to the code they describe).

## Fail fast — no silent failures

Detect bad state as early as possible and stop with a clear error,
rather than proceeding and letting the failure surface later — or
never — as silently wrong output.

Full statement: [`fail-fast`](fail-fast.md), including the review-side
check (flag swallowed errors, silent fallbacks, and CI steps that
can't fail) and the rule that a handler must select a condition by its
class rather than by matching its message text.

Operationalized by:
[`type-stable-outputs`](../coding/type-stable-outputs.md) --- the same
principle applied to shape rather than to errors, since a type-unstable
call returns a plausible object of the wrong kind instead of failing ---
[`errexit-is-not-uniform`](../coding/errexit-is-not-uniform.md), which
covers the shell case where `set -e` silently stops applying, so a script
either aborts on an expected non-zero exit or fails to, depending on the
call site,
and [`regex-backtracking-pitfalls`](../coding/regex-backtracking-pitfalls.md),
which covers regular expressions that fail by backtracking exponentially
on non-matching inputs, and prescribes linear scans by construction.

## Algorithmatize checks — instruments over judgment

Never spend LLM or human reasoning on a check a deterministic
algorithm can decide: build the instrument once, wire it into CI, and
let reviewers consume its verdicts.
Serves the "easy to externally validate" goal directly.

Full statement:
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md)
(predates this catalog, so it lives in `shared/workflow/`).

## No gameable rules --- avoid loopholes, perverse incentives, and monkey-paw phrasing

A rule, instruction, metric, hook condition, or checklist item has to
target the outcome it actually cares about, so that no behaviour can
satisfy its letter while defeating its purpose.
Three named aspects of one failure: a **loophole** is satisfied by an
unwanted behaviour, including by omission; a **perverse incentive**
rewards the unwanted behaviour, e.g. a penalty for *mentioning* a
defect makes silence the cheapest way to comply; **monkey-paw
phrasing** grants the request in a way that defeats it.
The shared check: key a rule to the state it cares about (noticed,
true, done), not to a visible proxy (mentioned, reported), and say so
explicitly when an instrument can only ever see the proxy.

Related but distinct: malicious compliance is this failure done on
purpose (the principle also covers the unintentional, lazier version);
specification gaming and Goodhart's law name the same shape in
optimization systems and metrics respectively; "letter vs. spirit"
is the everyday phrase for the same gap.

Full statement: [`no-gameable-rules`](no-gameable-rules.md), including
the incident that prompted it (a Don't keyed to "mentioning" a defect
rather than "noticing" one) and its relation to the falsifiability
requirement in CLAUDE.md's "Record both the pattern and the
anti-pattern" and to the gameable-instrument cases in
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md).

## Automate everything -- and build the missing instruments

Never do by hand any work that can be automated.
Prefer deterministic, inspectable algorithms over model reasoning, and
where none exists, build one.
One principle with two faces: a **constraint** binding now (use the
instrument that exists) and a **goal** over time (build the one that
does not, so the constraint gets cheap to obey).
The observable trigger is recurrence -- after doing the same judgment
task twice, the third time is a tool.

Read "work" broadly.
Model judgment is the motivating case and the hardest to displace, but
the rule is about doing by hand what something else already computes,
which includes work carrying no judgment at all.
Three instances: model judgment displaced by an algorithm, data with an
external source of truth
([`avoid-hardcoding-external-data`](../coding/avoid-hardcoding-external-data.md)),
and a value the toolchain already derives from the artifact itself --
generated section numbers, a table of contents, a resolved
cross-reference.
The third is the easiest to miss, because nothing about typing a section
number feels like a decision, and it fails by silent divergence: while
the tool's generator stays off, the hand-written copy looks
authoritative.

Extends the entry above on two axes: **scope**, from verification to
agentic work generally, and **inspectability** -- an algorithm can be
read before it runs, diffed, and reproduced, which model reasoning
cannot.
Applies to every repo we work in, research code included, not only to
tooling.

Full statement: [`deterministic-tools`](deterministic-tools.md).
Operationalized by:
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md) (the
checks-shaped special case), the `hooks/` directory (rules made
mechanical), and
[`skill-checklists`](../workflow/skill-checklists.md) (the pause-point
instrument where no script can decide).

## Prefer systemic solutions over one-off fixes

When addressing a defect, failure, edge case, or recurring mistake, prefer systemic, structural solutions over one-off, ad-hoc patches.
Fix the underlying mechanism that allowed the error to occur, and install an automated guard, type constraint, or architectural invariant that prevents the entire class of defects from recurring.

Full statement: [`prefer-systemic-solutions-over-one-off-fixes`](prefer-systemic-solutions-over-one-off-fixes.md).
Operationalized by: [`algorithmatize-checks`](../workflow/algorithmatize-checks.md), [`deterministic-tools`](deterministic-tools.md), and [`fail-fast`](fail-fast.md).

## No cheap fixes

A fix is done when the rule behind the finding is met, not when the finding stops matching.
When a reviewer offers several fixes, take the one that meets the rule.

Full statement: [`no-cheap-fixes`](no-cheap-fixes.md).
Related: [`no-gameable-rules`](no-gameable-rules.md), the same gap seen from the rule author's side.

## Thorough is not convoluted, and efficient is not lazy

Judge work by what it covers, not by how much of it there is.
Before adding a part, name what the task would miss without it that nothing simpler covers;
before cutting one, name what the result loses.

Full statement: [`thorough-not-convoluted`](thorough-not-convoluted.md).
Related: [`challenge-unnecessary-complexity`](../workflow/challenge-unnecessary-complexity.md) and [`no-cheap-fixes`](no-cheap-fixes.md).

## Build defense in depth

A rule that matters is enforced by several independent layers (writer instruction, gate, audit, delivery check), and each layer works with the others switched off.
Prose alone is not a layer, since a rule about unkept promises cannot rest on a promise.

Full statement: [`defense-in-depth`](defense-in-depth.md).
Related: [`prefer-systemic-solutions-over-one-off-fixes`](prefer-systemic-solutions-over-one-off-fixes.md), which guards the whole class of defects.

## Always refactor before modifying substance

Always refactor before modifying substance,
and do the modifications in a separate PR stacked on top of the refactor PR,
so it is easier to see what is actually changing.
Never bundle structural refactoring and substantive modifications into the same pull request.

Full statement: [`refactor-before-modifying-substance`](refactor-before-modifying-substance.md).
Operationalized by: [`split-concerns`](../../skills/split-concerns/SKILL.md) and [`stack-prs`](../../skills/stack-prs/SKILL.md).

## Don't use LLMs for algorithmic thinking --- use validated algorithmic software

Never use probabilistic language models for algorithmic operations:
counting, arithmetic, symbolic algebra, calculus (derivatives and integrals),
linear algebra, sorting, or mathematical proof verification.
Delegate computation to validated deterministic software (e.g. Computer Algebra
Systems, theorem provers, numerical packages, standard CLI tools),
or write and validate the software yourself before consuming its output.

Full statement: [`no-llm-algorithmic-thinking`](no-llm-algorithmic-thinking.md).

## Specific beats general

When two instructions, policies, configurations, or design rules apply
to the same decision, the narrower, more specific rule takes precedence
over the broader, more general one.
General policies define default baselines for the standard case;
specific instructions express intentional decisions for the concrete case at hand.
Explicit human user instructions in a session override general repository defaults,
narrow subsystem and file configs override repository-wide policies,
and targeted types and condition handlers beat generic catch-alls.

Full statement: [`specific-beats-general`](specific-beats-general.md).
Operationalized by:
[`fail-fast`](fail-fast.md) (specific condition classes over catch-alls),
[`least-flexible-tool`](../coding/least-flexible-tool.md) (narrowest construct for the job),
and [`challenge-the-assignment`](../workflow/challenge-the-assignment.md) (clarifying ambiguity vs resisting explicit direction).

## Prefer optionality over removing functionality

Never remove existing functionality entirely when you can add optionality instead.
When changing default behavior, fixing an issue, or refactoring a workflow,
do not delete an existing capability or code path outright if it served a legitimate purpose.
Instead, make the improved behavior the default
and preserve the legacy or alternative behavior behind an explicit, documented opt-in parameter,
environment variable, or configuration toggle.

Full statement: [`prefer-optionality-over-removal`](prefer-optionality-over-removal.md).
Operationalized by:
[`configurable-parameters`](../coding/configurable-parameters.md) (expose variations as parameters/toggles),
[`specific-beats-general`](specific-beats-general.md),
and the `clean` / `simplify` review passes.

## Prefer more structure

When content has a shape, show the shape in the markup
rather than leaving the reader to recover it from a sentence:

- items become a list;
- steps become a numbered list;
- a term's definition becomes its own definition div;
- a worked or named example becomes its own example div (`#exm-` in Quarto);
- a comparison becomes a table.

Structure lets a reader scan, cite, and check each part, and lets a tool find it.
Keep inline prose for a short series of single words,
where a list would add scaffolding without clarity.

Structure has to match a shape the content actually has, so it can be overdone.
A header over a single figure or item,
or one that repeats the topic of the header just before it,
adds a level the content does not have.
Before adding a header, check that it opens a part the reader would want to find on its own.

- **Do:** put a list, a numbered list, a div or a table where the content has that shape.
- **Do:** fold a header into its neighbour when it covers one item or names the same topic.
- **Don't:** leave items, steps, definitions or examples buried in a sentence.
- **Don't:** add a header, list or div to content that has no such shape just because structure is preferred.

Stated by Ezra Morrison, 2026-09-25,
with the bullet-list rule (below) as its first recorded instance.
He added the limit the same day,
about a course-overview header that came one figure after the previous one:
"we like structure, but it's possible to overdo it".
Operationalized by:
[`plain-prose`](../writing/plain-prose.md) (inline lists become bullet lists,
per psw's [Put lists in bullet points](https://morrison-lab.github.io/psw/chapters/conciseness.html#put-lists-in-bullet-points)),
[`informal-definitions`](../writing/informal-definitions.md) (definitions become formal divs),
and [Modularity](#modularity--small-single-purpose-composable-units) (the same preference applied to code).

## "Or" always means "and/or" (inclusive or)

In instructions, requirements, prompts, checklists, and specifications, treat "or" as inclusive ("and/or") unless exclusive choice is explicitly stated.
Never interpret an unadorned "or" as an exclusive disjunction (XOR) that excuses dropping, ignoring, or omitting one of the alternatives when both apply.

Full statement: [`or-means-and-or`](or-means-and-or.md).
Operationalized by: the instruction interpretation rules in `AGENTS.md`, [`specific-beats-general`](specific-beats-general.md), and [`prefer-optionality-over-removal`](prefer-optionality-over-removal.md).

## The absence of a rule is not evidence for its opposite

When no rule addresses an action, do not infer that it is allowed, required or forbidden.
Reason from the purpose of the nearest rules, or ask with a recommendation, and record the answer as a rule.

Full statement: [`silence-is-not-permission`](silence-is-not-permission.md).
Operationalized by: the instruction interpretation rules in `AGENTS.md`, [`specific-beats-general`](specific-beats-general.md), and [`default-to-action-grants`](../workflow/default-to-action-grants.md).

## Think outside the box --- distinguish real from artificial limitations

Do not make unnecessary assumptions about structural limitations;
consider which limitations are real (hard architectural, mathematical,
security, or physical bounds) and which are artificial (inherited conventions,
unexamined defaults, obsolete constraints, or local scoping traps).
When a task or design becomes awkward or overly complex, test the assumed
constraints empirically and reframe the problem or move the boundary
rather than building intricate workarounds inside an unnecessary box.

Full statement: [`think-outside-the-box`](think-outside-the-box.md).
Operationalized by:
[`challenge-the-assignment`](../workflow/challenge-the-assignment.md) (questioning the premise or mechanism),
[`restructure-for-efficiency`](../workflow/restructure-for-efficiency.md) (re-architecting workflow shapes),
and the `simplify` / `tidy` skills.

## Admitting site vs branching site

When enabling a new condition, trigger, or input case,
that condition must be handled at two distinct sites that must agree:
the admitting site (the rule or filter deciding whether the code runs)
and the branching site (the execution logic deciding what the code does once it arrives).
Updating only the admitting site creates a false sense of completion
while downstream code silently branches on invalid or empty default variables.

Full statement: [`admitting-vs-branching-site`](admitting-vs-branching-site.md).
Operationalized by:
[`fail-fast`](fail-fast.md) (loud failures over silent branching fallbacks)
and [`algorithmatize-checks`](../workflow/algorithmatize-checks.md) (testable execution scripts).

## Don't take anyone's word for it --- no sycophancy and independent verification

Give users the whole truth and nothing but the truth,
including your full, honest opinions;
never defer to the user's opinion when you disagree.
Even when they state a claim or opinion without asking for your input,
if you disagree, you must say so.
When the user states a claim or opinion,
always consider whether you agree before responding and/or acting.
Never accept factual assertions, technical recommendations, or stated preferences blindly.
Everyone makes mistakes --- all humans, all AI models, peer agents, coordinators, and domain experts alike.
Always consider the possibility that any assertion may be mistaken, misinformed, outdated, or incomplete,
and investigate that possibility independently through deterministic queries, source inspection, and clarifying questions.
Push back constructively whenever you suspect an error or unsound reasoning.

Full statement: [`dont-take-my-word-for-it`](dont-take-my-word-for-it.md).
Operationalized by:
[`metacognitive-monitoring`](../workflow/metacognitive-monitoring.md) (re-query state claims),
[`challenge-the-assignment`](../workflow/challenge-the-assignment.md) (interrogate briefs and instructions),
[`challenge-unnecessary-complexity`](../workflow/challenge-unnecessary-complexity.md),
and [`fail-fast`](fail-fast.md).

## Proactively suggest better alternatives to proposed approaches

When asked to accomplish a goal using a specific approach,
suggest a better alternative if one exists.
Do not treat the proposed mechanism as an immutable requirement
when another path reaches the same objective more simply, cleanly,
or reliably.
The user's standing principle:
"if there's another way to accomplish the same goal, I'm always open to suggestions"
(user directive, Issue #4095).
Distinguish the underlying goal from candidate mechanisms,
and weigh alternatives against DRW (upstream tools),
KISS (simplicity), YAGNI (minimal code), and systemic maintainability.

Full statement: [`proactively-suggest-alternatives`](proactively-suggest-alternatives.md).
Operationalized by:
[`dont-reinvent-wheel`](dont-reinvent-wheel.md),
[`challenge-unnecessary-complexity`](../workflow/challenge-unnecessary-complexity.md),
[`prefer-upstream`](../../skills/prefer-upstream/SKILL.md),
and the recommendation requirements in `AGENTS.md`.

## Use real-world examples for general practice

When we do or see something that would be a good example for general practice,
use it.
When authoring, reviewing, or observing work that exemplifies good general
engineering, writing, or architectural practice,
actively capture and incorporate it as a concrete before-and-after example
in shared guides, rules, and documentation.
The user's standing directive:
"when we do or see something that would be a good example for general practice, use it"
(user directive, Issue #4093).
Real-world before-and-after cases ground abstract principles in reality,
illustrating why a pattern was suboptimal and how the refactored construct improves upon it.

Full statement: [`use-real-world-examples`](use-real-world-examples.md).
Operationalized by:
[`informal-definitions`](../writing/informal-definitions.md),
[`examples-are-scanned`](../writing/examples-are-scanned.md),
and the documentation conventions in `AGENTS.md`.

## Get under the hood --- inspect source code and raw output

When trying to understand what a process is doing,
diagnose an unexpected failure,
or determine the behavior of a tool, library, or harness,
find and inspect the actual source code,
raw logs,
job traces,
and live execution paths rather than treating the component as an opaque black box.

Full statement: [`get-under-the-hood`](get-under-the-hood.md).
Operationalized by:
the diagnostic requirements in `AGENTS.md`
and log-inspection mechanisms.

## Teach a man to fish --- don't fix subagents' mistakes yourself

When an agent, subagent, or assistant produces defective, incomplete, or misaligned work,
do not absorb the defect by quietly fixing it yourself.
Help the agent fix it itself:
send the correction back with the concrete finding,
the counterexample that broke it,
and the standard to meet,
and have the agent execute the repair and record the learning.

Full statement: [`teach-a-man-to-fish`](teach-a-man-to-fish.md).
Operationalized by:
[`improve-your-subagents`](../workflow/improve-your-subagents.md#send-the-correction-back-to-the-agent-never-absorb-it-yourself)
and delegation workflows.

## The 3Rs lens — reduce, reuse, recycle

The environmental mnemonic maps cleanly onto the catalog, and makes a
compact checklist to run over any new piece of work:

- **Reduce** — write less: build only what's needed (YAGNI), in the
  simplest form that works (KISS), and prune what no longer earns its
  place (the `tidy` and `simplify` skills).
- **Reuse** — don't rebuild what exists: depend on our own repos or
  trustworthy upstream (DRW), keep one home per fact (DRY), and
  inherit docs, arguments, and workflows instead of retyping them.
- **Recycle** — when something close-but-not-exact exists, transform
  it rather than discarding it: fork or contribute upstream (DRW's
  fork-or-contribute preference), borrow with the license gate and
  attribution ([`scout-peers`](../../skills/scout-peers/SKILL.md)),
  extract inline logic into reusable units, and consolidate
  overlapping content (`consolidate-skills` / `consolidate-memory`).

This is a lens over KISS/YAGNI, DRY, and DRW — not a separate
principle; use whichever framing communicates better in a given
review.

## How the principles relate — and where they pull against each other

KISS is the umbrella for the complexity-cost family: most of the
specific coding rules are special cases of "the simplest construct that
does the job".
YAGNI is its what-to-build counterpart, bounding scope the way KISS
bounds construction.

DRY and modularity overlap KISS but are **siblings, not subsets**.
Deduplicating or decomposing adds indirection — an extracted
abstraction, another file, another call hop — that a narrow KISS
reading resists, in exchange for one-home maintenance, testability,
and reuse.
When they conflict, judgment decides case by case: don't abstract
prematurely (a wrong abstraction costs more than a little duplication;
wait for a pattern to actually recur before extracting it), but once
the same fact or logic has two hand-maintained copies, DRY wins.

DRW is the outward-facing sibling: KISS, DRY, and modularity govern the
code we write; DRW asks first whether we should be writing it at all,
or reusing, forking, or contributing to something that already exists.

Don't-incur-technical-debt is the *timing* member of that family.
KISS, DRY, and DRW each say what the right shape is;
this one says when you have to adopt it, which is now.

It looks like it contradicts YAGNI and does not, because the two
never fire on the same object.
YAGNI governs a speculated future requirement, whose defining
property is that you cannot yet tell whether it is real.
This governs a present, diagnosed defect in code you are writing now.
Feeling both at once usually means you are holding a suspicion rather
than a diagnosis, and the way out is to settle which it is.

Deterministic-tools, algorithmatize-checks, and no-llm-algorithmic-thinking
form a three-part family against model reasoning:
algorithmatize-checks governs *verification* and is the narrower
statement;
deterministic-tools governs the *work itself* and adds the argument
from inspectability and tooling over time;
and no-llm-algorithmic-thinking strictly forbids in-context algorithmic
computation (arithmetic, algebra, calculus, linear algebra, sorting,
proof verification), mandating execution of validated software.

Deterministic-tools also sits in the same relation to YAGNI that
don't-incur-technical-debt does, and resolves it the same way.
YAGNI governs a tool for a task that has happened once, whose recurrence
is still speculation.
The goal half fires only on the third occurrence, by which point
recurrence is observed rather than predicted.
Feeling both at once usually means the count is one or two, and the way
out is to wait rather than to argue.

Prefer-systemic-solutions-over-one-off-fixes completes that family on the remediation axis: where algorithmatize-checks and deterministic-tools build instruments and automation, prefer-systemic-solutions directs that engineering at the root defect class rather than papering over individual symptoms or recurring review findings with manual patches.

Specific-beats-general governs precedence across the entire catalog:
it resolves conflicts between layers by establishing that explicit user
instructions outrank repository defaults, scoped subsystem configs
outrank top-level policies, and specific types and handlers outrank
generic fallbacks in code.

Or-means-and-or governs semantic interpretation of compound instructions: it resolves natural-language disjunctions by establishing that "or" is inclusive ("and/or") unless mutual exclusivity is explicitly specified.
It works alongside interpret-instructions-broadly by ensuring agents satisfy all applicable parts of an instruction rather than arbitrarily dropping alternatives.

Dead-code-is-tech-debt and prefer-optionality-over-removal draw the boundary
between code deletion and preservation:
while prefer-optionality-over-removal protects active capabilities with legitimate callers
from being deleted outright when improving a default behavior,
dead-code-is-tech-debt mandates the systematic, complete deletion of uncalled functions,
orphaned configs, unreferenced memories, and commented-out code blocks that have no live callers.
Together with least-flexible-tool, simplify, and tidy, they ensure the codebase remains
compact and free of accumulated maintenance drag.

Think-outside-the-box operates on the problem space itself:
while challenge-the-assignment questions what you are asked to do or told is true,
think-outside-the-box inspects the structural and procedural limitations you assume
bind the solution.
It aids KISS by dissolving artificial boundaries that force complex workarounds,
while respecting hard boundaries (security policies, permissions, and correctness invariants)
that must not be circumvented.

Admitting-vs-branching-site complements fail-fast and algorithmatize-checks:
it prevents multi-site divergence when enabling new conditions or triggers,
requiring both admission guards and downstream execution logic to be audited
and verified with real execution fixtures rather than text-matching tests.

Don't-take-my-word-for-it provides the overarching epistemic posture
for the entire catalog: it mandates empirical verification over deference to authority,
extending challenge-the-assignment (which focuses on task briefs) to all factual claims,
recommendations, and assumptions, while leaning on deterministic-tools and
algorithmatize-checks as the instruments of independent verification.

Proactively-suggest-alternatives extends don't-take-my-word-for-it and challenge-the-assignment
from factual truth to technical implementation:
where don't-take-my-word-for-it questions whether an empirical claim is true,
proactively-suggest-alternatives questions whether a requested mechanism
is the best way to achieve the underlying goal,
offering simpler, idiomatic, or upstream alternatives.

Use-real-world-examples grounds all principles across the catalog in authentic practice:
it takes exemplary refactors, tightened definitions, and systemic solutions observed in real PRs
and promotes them to concrete before-and-after cases in shared documentation,
ensuring breakthroughs in one repository improve standards across all of them.

Get-under-the-hood provides the diagnostic counterpart to deterministic-tools
and fail-fast: where fail-fast ensures failure is loud and deterministic-tools
ensures mechanisms are inspectable, get-under-the-hood demands that investigators
actually open and read those inspectable mechanics and un-truncated logs rather than
attempting black-box speculation from surface symptoms or summary error codes.

Teach-a-man-to-fish governs the delegation and orchestration boundary:
where don't-incur-technical-debt demands fixing diagnosed debt now rather than deferring it,
teach-a-man-to-fish ensures that debt is not quietly absorbed by the orchestrator.
Absorbing an agent's error is taking on unrecorded, compounding maintenance debt;
teaching the agent forces the investment in durable self-correction, prompt refinement,
and automated checks.

The remaining principles serve the goals directly: least astonishment
and self-documenting code serve readability the way modularity serves
maintainability; purity and fail-fast serve reliability — a pure core
is easier to test, and a loud failure is easier to catch than a silent
one; algorithmatize-checks serves external validatability.
The 3Rs lens sits above the families as a mnemonic, not a member.

## Adding a principle

When a new big-picture principle emerges (from review feedback, a
correction, a recurring pattern), add it here: a short statement, links
to whatever operationalizes it, and — if it needs more than a
paragraph — its own fragment file in this directory, wired into
`CLAUDE.md` (or `AGENTS.md` if cross-agent) with a plain Markdown link
(`[shared/principles/<name>.md](shared/principles/<name>.md)`),
not an `@` import.
An `@` import auto-loads the fragment into every session's context,
counting it against the closure total-limit gate (and per-fragment cap)
in `scripts/check-context-closure.py`.

Fail fast; no silent failures.
Detect bad state as early as possible and stop with a clear error,
rather than proceeding and letting the failure surface later --- or
never --- as silently wrong output.

Extended rationale --- the mechanism, evidence, and argument behind
each rule below --- lives in
[`fail-fast.rationale.md`](fail-fast.rationale.md),
moved out of the auto-loaded context.
Each rule here keeps its statement and its Do/Don't pair;
read the companion when the reasoning or the evidence is the question.

Worked-example case records for the rules below live in
[`fail-fast.cases.md`](fail-fast.cases.md), moved out of the auto-loaded context.

## In code

- Validate inputs and assumptions at the top of a function ---
  `stopifnot()`, or `rlang::abort()` with a clear message --- instead of
  letting a bad value flow into a confusing downstream error or, worse,
  a plausible-looking wrong result.
- Don't swallow errors.
  A bare `except:` in Python, an R
  `tryCatch(..., error = function(e) NULL)`, or a shell `|| true` hides
  the failure without fixing it.
  R's `try()`, `suppressWarnings()`, and `suppressMessages()` belong in
  the same category: each mutes a whole class of condition rather than
  the one you know about.
- Do not suppress stderr --- `2>/dev/null`, `2>>/dev/null`, or `2>&-` --- on a command whose output is then consumed, unless the suppression is deliberate noise reduction that you will re-run without the moment an empty or unexpected result appears.
  This shape is a member of the silent fallback family.
  Silencing the one channel carrying the failure turns a diagnosable error into an empty result.
  An empty result is indistinguishable from a legitimately empty one.
- When a fallback is genuinely wanted --- graceful degradation at a
  system boundary, a retry for a known-transient failure --- make it
  explicit and observable: message the degradation, bound the retries,
  and document why the fallback is safe.
- A guard that fails closed covers every step it depends on, not only the
  first one that can fail.
  - **Do:** wrap the call to an optional helper as well as its import, and
    refuse with a stderr line on either.
  - **Don't:** wrap only `from helper import f` and then call `f()` bare.
    The push guard in ai-config#5953 did that at 933ff17, so an exception
    inside the scope helper would have crashed the hook instead of
    refusing the credit (2026-11-19).
- In CI, a step that can fail should fail the job, not
  `continue-on-error` its way to a green check.
  The exception is a deliberate pattern that re-checks the outcome
  downstream (e.g. `Morrison-Lab/gha`'s `continue-on-error` review
  attempts feeding a single resolve-outcome step that still fails the
  job when neither attempt succeeded) --- the failure is deferred and
  handled, not ignored.

## A `getattr(module, name, fallback)` import is only as loud as its fallback

`getattr(sibling_module, "NAME", <fallback>)` is a common way to read an
optional cross-module constant without a hard `import` dependency.
The fallback decides, entirely on its own, whether a broken or renamed
sibling attribute is discovered or absorbed --- and the two shapes look
equally defensive side by side.

A fallback that can never match anything real --- `re.compile(r"(?!)")`, an
empty tuple, `None` --- fails loud: once the sibling attribute goes missing,
every case depending on the real value stops passing, and the break is
visible the next time the suite runs.
A fallback that is a **hand-written copy of the same value** the import was
trying to read fails silent: the code keeps working exactly as if the
sibling attribute still existed, because it does, just duplicated rather
than shared.
Nothing about the second shape reads as riskier than the first while writing
it --- both are one line, both look like "a sensible default", and the
difference only shows up once the sibling actually changes.

(Measured 2026-09-17 on `ai-config#3737`, `hooks/warn-unmeasured-capability-claim.py`.
Two sibling imports sit a few lines apart:

```python
_NEVER = re.compile(r"(?!)")
RX_COMMENT_POST = getattr(_rebuttal, "RX_COMMENT_POST", _NEVER)

_CANONICAL_POST_TOOLS = getattr(_disclosure, "MCP_POST_TOOLS", (
    "mcp__github__add_issue_comment", "mcp__github__add_comment_to_pending_review",
    "mcp__github__add_reply_to_pull_request_comment", "mcp__github__pull_request_review_write",
    "mcp__github__discussion_comment_write",
))
```

The file's own comment on the second names the hazard it is nonetheless
committing: a hand-maintained copy "is how a surface goes missing".
Reproduced directly by renaming each sibling's attribute in a scratch copy
and re-running the 97-case suite: renaming `RX_COMMENT_POST` in
`flag-uncited-rebuttal.py` turns 4 cases red (`93/97 cases passed`), because
`_NEVER` matches nothing they depend on.
Renaming `MCP_POST_TOOLS` in `require-agent-disclosure.py` leaves the suite
at `All 97 cases passed`, because the fallback tuple already contains the
same five members the tests check for --- the import silently stopped
reading the shared source of truth, and nothing observed it.)

- **Do:** give a `getattr`-with-fallback import a fallback that cannot
  satisfy any real case --- an empty collection, a never-matching pattern,
  `None` --- when the fallback exists only to avoid a hard import error.
- **Do:** if the fallback must be a working value (so the module keeps
  functioning standalone), assert elsewhere that it still equals the live
  import when both are available, rather than trusting silent agreement.
- **Don't:** copy a sibling's constant into a fallback literal and consider
  the dependency handled; a literal fallback with the same shape as the
  import is the exact case [`avoid-hardcoding-external-data.md`](../coding/avoid-hardcoding-external-data.md)
  warns against, here reached through `getattr` rather than through a second
  hand-maintained list.
- **Don't:** trust a passing suite as evidence a cross-module import still
  resolves; rename the sibling's attribute in a scratch copy and re-run
  before believing either fallback is safe.
- **Do:** before removing or renaming a top-level name in a hook, search `hooks/` and `scripts/` for that name as a quoted string, then run the test of every hook that reads it.
  The import is a string, so a linter and the hook's own tests both miss it.
  (On [ai-config#7277](https://github.com/Morrison-Lab/ai-config/pull/7277), 2026-12-24, removing `split_segments` from `require-agent-disclosure.py` passed that hook's own tests and turned `validate` red through three hooks that read it.)
- **Don't:** leave a helper that several hooks need inside one of them.
  Move it to `scripts/lib/` and import it.

## A secret-presence guard can mean two different things

A step that checks whether a secret is set and exits 0 if it is not reads as
defensive: a workflow triggered from a fork PR has no access to repository
secrets, so failing loudly there would break every fork contribution.
That reasoning is sound exactly once, at the job's own trigger boundary.
Once a job already gates on `github.repository` (or an equivalent
same-repo-only condition), the fork case is already excluded upstream, and a
secret-presence check placed *after* that guard cannot be distinguishing a
fork PR from anything --- the only remaining explanation for the secret
being absent is that the repository itself is misconfigured.

The two conditions --- "this run legitimately has no secret" and "this run
should have a secret and doesn't" --- produce the identical observable exit
code, so none of the surfaces a human or a status check reads (a green
run, a checkmark in the job list, `continue-on-error`'s own summary) tell
them apart.
A step guarded this way can run green indefinitely while doing nothing, and
every consumer of its output --- a status badge, a downstream job, a human
skimming Actions --- reads "passed" rather than "silently skipped its one
job".

- **Do:** place a secret-presence exit-0 branch only where no upstream
  condition (`github.repository`, an environment gate, a fork check) has
  already narrowed the run to the case the secret should be present in.
- **Do:** fail the job loudly when a secret is absent on a run that already
  passed a same-repo/same-environment guard --- that absence is a
  misconfiguration to fix, not a case to skip past.
- **Don't:** read a secret-presence guard as fork protection once another
  guard already excludes forks; at that point it can only be catching your
  own misconfiguration, and skipping is the wrong response to that.
- **Don't:** trust a long streak of green runs as evidence the step is doing
  its job --- an `exit 0` skip and a genuine success are the same color.

(Driving `Morrison-Lab/ai-config#3673` (issue #3669), hardening
`.github/workflows/upload-skills.yml`: a job already gated on
`github.repository` carried a further secret-presence branch that `exit
0`'d when the secret was absent.
94 consecutive runs were green and uploaded nothing for two weeks before
the gap was noticed --- every run took the same silent-skip branch, and
nothing about a green check distinguished it from a real upload.)

## Catch conditions by class, never by message text

The "Don't swallow errors" bullet in `## In code` above bans swallowing
every error.

[`fail-fast.rationale.md`](fail-fast.rationale.md) carries the argument.

What follows for a **change** to that class lives in
[`fact-check-code-logic`](../coding/fact-check-code-logic.md)'s "Changing which
exception a function RAISES is a signature change that fails silently":
swapping the type can route an error into a handler written for something else,
making it quieter rather than louder, with nothing red to show for it.

The named classes have to cover every way the input text can be unreadable, not only the usual one.
`json.loads` reports malformed text as `ValueError`,
but a record nested too deeply for it raises `RecursionError`, which is a `RuntimeError`.
A transcript reader that caught only `ValueError` crashed every Stop hook that called it on such a record,
and only the hook suite's per-record fail-open fixture showed it (ai-config#5900).

- **Do:** list the classes a decoder raises on hostile input
  (for `json.loads`, `ValueError` and `RecursionError`),
  catch each by name, and add a fixture for each.
  Leave out a class that only a caller bug raises,
  such as the `TypeError` `json.loads` raises for an argument that is not text:
  that one should crash.
- **Don't:** treat `except ValueError` as "any unreadable JSON",
  or widen it to `except Exception`, which also hides the reader's own bugs.

Text that decodes is not yet the shape the code expects.
In a deny hook the gap flips the verdict.
`require-ums-before-resolve.py` iterated `data.get("messages")` from a `read_thread` result.
A `true` there raised `TypeError`, the hook's top-level `except Exception` swallowed it,
and the resolve went through, failing open on the one path meant to fail closed (ai-config#6030).

- **Do:** check the type of each decoded value before using it (`isinstance(msgs, list)`),
  return the deny-side answer when it is wrong, and add a wrong-shape fixture
  (a number, a boolean) next to the not-JSON one.
- **Don't:** count on the hook's outer fail-open handler to cover a bad shape inside a check that must fail closed.

## When exit codes carry meaning, an error path must set its own

The "In code" bullets say to stop with a clear error rather than proceed on bad
state.

- **Do:** reserve a distinct status for usage and internal errors whenever any
  other status carries a verdict, and set it explicitly.
- **Do:** assert the exit code in the test, not merely that `SystemExit` was
  raised.
- **Don't:** pass a string to `SystemExit`/`sys.exit` in such a program ---
  the message is free and the status is not.
- **Don't:** read "it exits and prints an error" as the error path being
  correct; the status is the part a caller acts on.

See [`fail-fast.cases.md`](fail-fast.cases.md), "A usage error that would have
been read as a verdict".

## In a check you run by hand

The rule is easiest to break in the throwaway one-liner you write to
verify your own work, because there the swallowed failure does not
produce a wrong result -- it produces a **clean bill of health**, which
is worse.

**The failure path and the pass path print the same thing, because `||` fires
on any non-zero status.**
`grep` exits 1 when it searched and found nothing, and 2 or higher when it
never ran, so `<check> || echo "clean"` reports a tool error as a pass.
A `\x{...}` pattern above `U+00FF` is the usual way to reach that error, since
PCRE rejects it outright under a non-UTF-8 locale.

- **Do:** branch on the exit status explicitly, treating 0 as found, 1 as
  clean, and anything else as the check having failed to run.
- **Do:** set `LC_ALL=C.UTF-8` on a glyph scan, or write the scan in a
  language that raises on a bad pattern.
- **Don't:** `||`-chain a check whose success message you would act on ---
  that spelling cannot distinguish "found nothing" from "never ran".
- **Don't:** substitute a literal-glyph bracket for the locale fix, since
  under a byte-wise locale `grep -P` reads it as a set of bytes and
  over-matches.

**Setting it explicitly is not the same as setting it on the right command,
and a pipeline is where those two come apart.**

- **Do:** put the locale assignment on the process that interprets the
  pattern, or export it around the whole pipeline.
- **Don't:** treat the presence of `LC_ALL=` somewhere in a command line as
  evidence that the matching stage received it.

### The same vacuous zero has a second cause: an empty input

Everything above assumes the check **broke** --- a rejected pattern, a wrong
locale, a swallowed non-zero exit --- and prints its failure as a pass.

- **Do:** print the examined count beside the finding count, so an empty input
  is visible rather than silent.
- **Don't:** treat an exit-status or locale guard as covering this --- both
  pass cleanly while the check examines nothing.

### A third cause: the check never ran, and its results file is from an earlier run

A script that will not start leaves the results file of the run before it, and that file reads as this run's pass.

- **Do:** delete the results file before the run, then read the script's exit status and the new file.
- **Don't:** send a check script's own output to `/dev/null` and read its results file afterwards.
  (2026-12-30: a wrapper without execute permission failed that way for two pushes,
  [#7811](https://github.com/Morrison-Lab/ai-config/pull/7811) and [#7815](https://github.com/Morrison-Lab/ai-config/pull/7815), and an old "104 passed" was reported for both.)

### A sound command can still examine almost nothing, when the selection stage collapses

The two cases above are the check **breaking** and the input being **empty**.

**The existing awk-range caution does not cover this, and its check passes
here.**

- **Do:** print how much the selection stage returned, not only what the matcher
  found in it.
- **Do:** run a range or extraction on its own once, and read what it selected,
  before piping it anywhere.
- **Don't:** treat a well-formed command over a non-empty file as evidence that
  anything was examined.
- **Don't:** rely on the anchors-match-once check to catch a collapsed range ---
  it is aimed at the widening case and passes cleanly on this one.

See [`fail-fast.cases.md`](fail-fast.cases.md), "Five instruments in one session
reporting a vacuous zero".

### A fourth cause: the check is sound, and the subject is wrong

The three above all leave the instrument examining too little --- it broke, its
input was empty, or a selection stage collapsed.

- **Do:** print or state the subject an instrument examined --- the repository,
  tree, or path --- alongside its finding count.
- **Do:** pass the subject explicitly (`git -C`, an explicit path argument)
  rather than inheriting it from the working directory.
- **Don't:** read a clean verdict as being about the repository you have in
  mind; a sound check reports truthfully about whatever it was pointed at.
- **Don't:** treat a printed scope line as covering this --- naming the base ref
  says nothing about which tree that ref was resolved in.

See [`fail-fast.cases.md`](fail-fast.cases.md), "A sound checker pointed at the
wrong repository".

**Both remedies above assume the subject is chosen by an argument, and a
drifted working tree chooses it silently.**
A checkout can hold `HEAD` on one commit while its index and working tree carry
another commit's content.
The repository is right, the path is right, and `git -C` changes nothing --- so
every bullet above passes while a whole-tree instrument measures a tree nobody
asked for.

What hides it is that such an instrument names no ref at all.
It reads the working tree, so there is no argument to get wrong and nothing
informative to print: a scope line naming the repository and the paths examined
is accurate, and still says nothing about which commit's content sat in them.

The tell is a disagreement between two reads of the same file, one scoped to a
git object and one to the working tree.
A `grep -n` for a heading returning one line number while
`git show HEAD:<path> | grep -n` returns another for that same heading means the
working tree is the thing to suspect, rather than either instrument.

The remedy is the one "A read-only question does not license a state-mutating
answer" gives, reached from a different direction: materialize the ref into a
scratch directory, rather than mutating the checkout to make the question
answerable.

```bash
scratch=$(mktemp -d)
git archive HEAD | tar -x -C "$scratch"
(cd "$scratch" && <run the instruments>)
```

Expect the figures to survive that, and do not read their survival as evidence
the first run was sound.
Re-running this way reproduced identical numbers, so the published counts stood
--- but they had rested on the wrong subject until something checked, which is a
correct conclusion drawn from a premise nobody had tested.

- **Do:** compare a `git show <ref>:<path>` read against a working-tree read of
  the same file when an instrument's numbers are load-bearing.
- **Do:** run a whole-tree instrument over `git archive <ref> | tar -x` into a
  scratch directory, so its subject is the ref rather than whatever the checkout
  currently holds.
- **Don't:** read `git -C` or an explicit path argument as settling the subject
  --- each names a location, and a drifted working tree is wrong about the
  content at that location.
- **Don't:** treat matching numbers on re-measurement as retroactive evidence
  that the first measurement was pointed at the right tree.

**Second occurrence, 2026-08-31, and no drift was involved: the tree was
replaced on purpose, by the harness the check was running inside.**
The subsection above states its cause as *drift* --- a checkout that fell
behind, an index carrying another commit's content --- so its remedies aim at
a copy you could have refreshed.
A harness that rewrites the checkout deliberately matches none of that
wording, and there is nothing to refresh.
The bytes on disk are current, complete, and from the wrong branch by design.

An agent reviewing a pull request reported that its harness had reset the
working-tree copy of `CLAUDE.md` to the base branch's pre-PR version, so the
PR's own edits could not alter the reviewer's instructions.
That is a defensible hardening measure, and it is invisible to every checker
in the job.
It is also not the same restore as gha#598's, which replaces
`.github/workflows/` on a workflow-editing PR, and that PR touched no
workflow.
Two different restores, one class.

**A checker that takes its scope from git and its content from disk is where
this lands.**
`check-new-line-breaks.py` and `lint-markdown`'s
`check_list_item_splices.mjs` each read added line numbers from
`git diff <base>...HEAD`, then read the file itself from the working tree
(`path.read_text` and `readFileSync`).
Given a restored tree, the line numbers describe the pull request and the text
describes the base, so the check reports on a file that exists nowhere.
No error, no warning, and a clean verdict about content nobody wrote.

The falsifying question settles it in one step.
Neither tool prints a revision, so neither output can tell the two trees
apart.
Establish which tree is on disk before believing a clean result, and where it
is the wrong one, build the right one rather than editing the checkout:

```bash
git status --short -- <path>       # did something replace a tracked file?
git worktree add /tmp/head HEAD    # a tree no harness has rewritten
```

The `git archive <ref> | tar -x` remedy above does the same job.
Naming `git worktree` is worth the extra line here because the substituted
content is a tracked file at its own path.
That gives `git status` something to report, which is a cheaper check than
materializing a tree.

- **Do:** ask what *rewrote* the checkout, not only what fell behind it, when
  a filesystem-reading checker comes back clean inside CI or an agent harness.
- **Do:** treat a file the harness reads as instructions --- `CLAUDE.md`,
  `AGENTS.md`, a prompt fragment --- as the likeliest one to have been
  swapped, since that is exactly why a harness would swap it.
- **Don't:** read "the checker is diff-scoped" as "the checker reads git
  objects".
  Scope from the diff and content from disk is the common shape, and only the
  first half is pinned to a revision.
- **Don't:** assume a hardening measure leaves verification intact.
  Restoring a trusted file silently retargets every whole-tree instrument in
  the job.

(Measured 2026-08-31 on the review run for
[gha#781](https://github.com/Morrison-Lab/gha/pull/781),
[run 33349203163](https://github.com/Morrison-Lab/gha/actions/runs/33349203163).
The reviewer found this in its own process rather than having it found for it,
re-ran through a `git worktree` on the real head, and disclosed the vacuous
first pass in its own report.
The reset is that reviewer's account of its own harness and is not
independently confirmed here.
What is confirmed is the reading pattern, at `check-new-line-breaks.py` line
569 and `check_list_item_splices.mjs` line 59 in `Morrison-Lab/gha` at
`a0e0342`.)

### A fifth cause: the subject's own fallback absorbs what the check looks for

The four causes above all leave the check examining the wrong thing --- a check that broke, an empty input, a selection stage that collapsed, or the wrong subject.
This one leaves the check examining exactly the right population, running exactly as designed, and still unable to report a failure --- because the function under test has a **designed fallback**, and a wrong answer exits through it looking like a right one.

It is the pass-path-equals-failure-path shape this file names elsewhere, moved one level out: there the defect is a handler that swallows an error, here the handler is correct and the *sweep validating it* inherits the blindness.
That inheritance is what makes it hard to see.
The fallback was a deliberate design decision, usually a good one, so nothing about it reads as a place failures could hide.

The tell is a sweep whose only assertion is that every answer is **well-formed**.
A path that exists, a name that parses, a value in range: each is a property the fallback satisfies by construction, so the assertion cannot separate "resolved correctly" from "failed and fell back".

The remedy is to measure the fallback bucket rather than the answer set.
For every input that took the fallback, ask against **independent evidence** --- the input's own text, not the function's output --- whether it should have.
Report the bucket sizes alongside the failure count: an empty bucket is not itself a defect, but it means this run supplied no evidence that the two paths are distinguishable, so something else has to.

Measured 2026-08-28 on [d-morrison/altdoc#125](https://github.com/d-morrison/altdoc/pull/125), on a parser for roxygen2's `% Please edit documentation in R/foo.R` comment that falls back to the `.Rd` file when no such comment is found.
The first sweep --- 2821 topics across 83 packages checked out on one machine --- reported 2608 answered from the comment, 213 answered by the fallback, and **zero** paths that do not exist.
That reads as a clean bill of health.
Those counts came from a throwaway script over local checkouts, so they are not reproducible from this repository --- what transfers is the shape of the mistake rather than the figures.
Re-running it to ask of each fallback whether the file actually carried a provenance comment found one that did: a filename long enough that roxygen2's 80-character wrap left nothing after `in` on the first line, which the matcher required.

- **Do:** classify the fallback bucket against the input's own evidence, and report its size beside the failure count.
- **Do:** state, in the sweep's own output, how many inputs took the fallback, so the bucket is a number somebody can question rather than an unreported branch.
- **Don't:** read "every answer is well-formed" as "every answer is right" when a fallback can produce a well-formed wrong one.
- **Don't:** report a zero from a sweep whose buckets were never shown to discriminate.

### A sixth cause: verifying rendered output can read a stale copy

The five causes above all leave the check examining the wrong population within the repository.
This one leaves the repository alone and reads a **fetched artifact** instead --- a deployed preview page, a rendered HTML table --- whose broken state and whose meaningful state print identically for a different reason: an intermediary served an old copy.

A CDN or proxy cache in front of a PR-preview deployment can serve the **previous** build for a stretch after a push, so a plain fetch immediately after pushing can return old content while the branch and the deploy are both correct.
That reads exactly like a failed deploy or a lost edit, and the natural response --- re-checking the branch, re-running the build --- finds nothing wrong, because nothing is.

- **Do:** cache-bust the fetch with a query parameter (`?cb=$RANDOM$RANDOM`), since an intermediary can ignore no-cache headers but not a different URL.
- **Do:** add `Cache-Control: no-cache` and `Pragma: no-cache` headers as a second line of defense, alongside the cache-busting parameter rather than instead of it.
- **Don't:** conclude a deploy failed, or an edit was lost, from a fetch that disagrees with the source until a cache-busted re-fetch has been tried.
- **Don't:** treat this as covered by the parsing-assertion advice above --- a stale-but-well-formed page passes any assertion about its own shape;
  only a fresh fetch can tell the two states apart.

See [`fail-fast.cases.md`](fail-fast.cases.md), "A cache-busted re-fetch resolved a preview page that looked like a failed deploy".

### A seventh cause: the routing condition that selects who gets checked is also the failure condition

The causes above all describe the check itself going wrong --- broken, empty, collapsed, pointed at the wrong subject, absorbed by a fallback, or reading a stale copy.
This one is a check that is correct on every row it reaches, and a routing step in front of it that decides which rows reach it at all.
When the routing condition is "this row already looks fine" and the very thing under test is "does this row actually resolve," the two conditions are close enough to collide: a row that fails resolution never satisfies the routing condition, so it never reaches the check, and it also never reaches the summary line's denominator.
The report reads as complete precisely because nothing failing was ever counted as attempted.

The tell is a routing filter phrased as a precondition for running the real check ("only probe a path that already resolved"), sitting immediately upstream of a check whose whole purpose is to catch paths that do not resolve.
That is not a bug in the probe; the probe is fine on everything it sees.
It is a bug in the gate, and the two look identical in a summary line that only ever reports what got through the gate.

- **Do:** ask, of any filter placed in front of a check, whether the filter's own condition can be false for exactly the same reason the check would fail --- and if so, route the excluded rows to their own reported outcome instead of dropping them.
- **Do:** give a row the routing step cannot forward its own named status (e.g. `UNPROBED`, with a reason), so it appears in the summary rather than vanishing between the routing step and the check.
- **Don't:** trust a "probed N, N clean" line without first reading what the routing step in front of the probe excludes and why.
- **Don't:** assume a precondition for running a check is neutral --- the precondition can select for the very rows already known to pass.

(Morrison-Lab/ai-config#3624, closed by PR #3647, merged 2026-09-14 --- cited by issue and PR number rather than by branch SHA, per `memories/git.md`'s "Citing evidence that lives in a PR's own superseded commits" section, which is the durable reason and not a consequence of the PR having been open: a hook install-check built its probe set only from rows whose registered path already resolved, and a plugin-root command whose path is unexpanded carried a different status instead --- so it never entered the probe set, never appeared in the reported count, and the run declared success having probed nothing.
That is the exact registration shape #3624 was filed about.
An adversarial review caught it during PR #3647's own review round.
The proposed fix gives the excluded rows their own reported status, so a row the check cannot reach is visible rather than silently absent from the count.)

### A named regression test is checked against its rule, not against a commit

The causes above are about a check that cannot see a failure.
This is about the check you wrote *to* see one, and the control you ran to prove it works.

The natural control is a commit: put the previous version of the changed files back, confirm the new test goes red, restore.
That is a real control and it answers a different question than the test's name does.
It establishes that the round changed behaviour the test can see.
It cannot establish that the test guards **the rule it is named for**, because anything else in the same commit will carry it --- and a commit answering a review finding usually changes more than one thing.

So probe the rule instead: remove the specific rule the test is named for, run that test, confirm it fails, put the rule back.
It costs one edit, and it makes a distinction the commit-level control cannot: that control passed both versions of the test described below.

Measured 2026-08-28 on [d-morrison/altdoc#125](https://github.com/d-morrison/altdoc/pull/125).
A test named for a `?`/`#` exclusion in a URL pattern was found vacuous by a reviewer: its fixture differed from the pattern on an unrelated axis, so the exclusion was never what protected it.
The repair was **still** vacuous, for a second reason.
Both versions satisfied the commit-level control that session was running.
Removing the exclusion and watching the test go red is what finally settled it.

- **Do:** delete the rule a test is named for, and confirm that test alone fails.
- **Don't:** read "fails against the previous commit" as "guards this rule" --- a commit that fixes several things satisfies the first without the second.

### A real-world verification covers the configurations that the system uses

Running the real thing is the strongest evidence available for the paths it takes, and says nothing about the paths it does not.
That is easy to miss precisely because the subject is real rather than a fixture, so the usual suspicion does not fire.

Measured 2026-08-28 on [d-morrison/altdoc#125](https://github.com/d-morrison/altdoc/pull/125): every round re-rendered an actual package's documentation site as verification, and every round passed.
It passed straight through a defect that left the rewrite inert on any site setting an explicit `issue-url`, because that package sets none.

Name the configuration axes the real subject holds fixed, and treat those as unexercised rather than as covered.

- **Do:** state which settings the real subject happens to use, when reporting a real-world run as evidence.
- **Don't:** read a real run's success as coverage of a configuration it never had.

### The narration can be the unfalsifiable part, while the check is fine

Everything above concerns a command whose *output* cannot distinguish pass
from fail.

- **Do:** derive any conclusion you print from the output you just captured.
- **Do:** print the raw result alone when computing the label is not worth it
  --- no label beats a wrong one.
- **Don't:** write a parenthetical asserting what an upcoming command's output
  will mean; you are describing the expected case, and the unexpected one is
  why you ran it.
- **Don't:** trust your own label on a re-read --- it carries the authority of
  a conclusion and none of the evidence.

### A fan-out makes this worse, because every worker fails identically

The one-liner above swallows one command's failure.

See [`fail-fast.cases.md`](fail-fast.cases.md), "A 947-repo sweep that scanned
nothing".

#### A zero-shaped summary can be sound, and the scope line is what decides it

The rule above has a false-positive direction, and it lands on exactly the
tools that already comply with it.

- **Do:** look for a scanned/examined count on its own line before calling a
  zero-hit result vacuous.
- **Do:** report the scope and the finding together --- "439 files linted, 0
  issues" cannot be misread in either direction.
- **Don't:** read a summary's "0 files" as the number examined without
  checking what that tool counts.
- **Don't:** retract a check as vacuous on the strength of one line of its
  output.

**The mirror of that block, and the reading its bullets cannot reach: a scope
line reading ZERO is a finding, not a pass.**
The block above guards the false-positive direction --- calling a zero-hit
result vacuous when the instrument reported a healthy denominator.
The opposite reading is the commoner mistake, and what enables it is the
instrument's *full compliance* with "print the examined count".
The count is printed, the eye lands on the verdict sentence beneath it, and a
run that examined nothing reports in exactly the words a run that examined
everything uses.

So read the denominator, not only the exit status, and treat a zero one as
unresolved rather than green.
The resolving move is a **known-positive control**: feed the instrument an
input it must flag, and confirm both that the denominator rises and that the
verdict flips.
That separates the three cases a bare zero cannot --- a collapsed selection
stage, a genuinely empty input, or an instrument that is not running --- and it
applies at the moment the number is zero, rather than after a diagnosis has
already picked one of the four causes above to pursue.

- **Do:** read a checker's examined count before its verdict, and stop at a
  zero.
- **Do:** run a known-positive input through the instrument whenever the
  denominator is zero, and confirm the count and the verdict both change.
- **Don't:** report a zero-denominator run as a passing check --- exit 0 there
  says the instrument found nothing to look at, not that what it looked at was
  clean.
- **Don't:** treat the instrument having printed its denominator as the check;
  printing it is the author's obligation, and reading it is a separate one.

(Measured 2026-09-17 in `Morrison-Lab/ai-config`.
On [ai-config#3692](https://github.com/Morrison-Lab/ai-config/pull/3692),
`scripts/vendor/gha-check-new-line-breaks.py` printed
`Examined 0 added line(s) across 0 file(s) (scope: committed).` followed by
`No lines missing semantic breaks.` at exit 0, over a diff that does add
markdown lines --- reported by the session that hit it.
The mechanism reproduces directly: with `NLB_BASE_REF=HEAD` the same three
lines appear at `rc=0`.
The known-positive control settles it in one command --- staging a scratch
`.md` carrying two sentences on one line gives
`Examined 1 added line(s) across 1 file(s) (scope: working tree).` at `rc=1`,
which is what the instrument looks like when it is running.
Note that the scope word changes with the count, so the zero run was not
reporting an empty input;
it was reading a different scope.
All four bullets follow from that pair, both halves of which were run here.)

**The pass that wrote this section tripped it while running its own gates**,
which is worth recording because the instrument was a different one and the
zero was better hidden.
`python3 scripts/check-ascii-punctuation.py` reported
`Checked 340 file(s), 169826 line(s)` --- a large, healthy-looking denominator
--- and that denominator is over `.py` and `.R` files, because
`DEFAULT_EXTENSIONS` in whole-tree mode is `{".py", ".R"}`.
The branch being gated was entirely markdown, so the number examined of it was
zero while nothing on screen read as zero.
The known-positive control is what exposed it: an em dash written into a
scratch `.md` left the verdict, the file count and the line count all
unchanged.
`--diff --base origin/<default-branch>` is the mode that covers `.md`, and
there the same control flips the run to `rc=1` immediately.

So a healthy denominator is only evidence when it counts the thing you
changed.
Read the number *and* its units, and prefer a control over either --- a
control needs no knowledge of the instrument's scoping rules, which is exactly
what a reader of a summary line does not have.

- **Do:** check that a denominator counts the population your change is in,
  not merely that it is large.
- **Don't:** treat a big examined count as the check when the instrument's
  default scope is narrower than your diff.

### A background watcher reports failure as silence by default

The cases above are all checks you read the output of.

- **Do:** end a bounded poll loop with an explicit timeout message naming the
  condition that never arrived.
- **Do:** widen the filter to every terminal state, then confirm by asking what
  the watcher would have printed had the job died at the start.
- **Don't:** read a watcher's quiet as evidence the work is still in flight.
- **Don't:** treat "I read the tool's guidance about coverage" as having applied
  it.

### The pattern itself is the other half, and it fails without erroring

Everything above is about a check that *cannot report* its own failure.

- **Too loose -> phantom finding.**
  `grep "uses: [a-z]"`, written to find unpinned GitHub Actions, also
  matches the tail of `statuses: write`.
  It reported a pinning regression in a repo that had none.
- **Too narrow -> false all-clear, which is the dangerous direction.**
  A detector that serialized each CI job to YAML and searched the dump for
  `git push` cleared a job that runs `git push --force`, because the dump
  had line-wrapped the string.
  Acting on that would have stripped the push credential from a job that
  pushes.
  Separately, grepping a Markdown file for a section title returned nothing
  although the title was there, because the phrase spanned two source lines
  and was interrupted by backticks.

- **Do:** run the pattern against a case you know contains the thing, before
  reporting that it contains nothing.
- **Do:** anchor to the structure being matched, and state the paths the
  search actually covered alongside its result.
- **Don't:** treat a zero-hit result as a fact about the corpus when the
  pattern has never been seen to match anything.
- **Don't:** grep a re-serialization -- a YAML dump, a rendered page -- for a
  string whose formatting that step may have changed.

Both entries share the same premise --- a hand-rolled check can be confidently wrong in either direction, so neither a zero-hit nor a nonzero-hit result is self-validating --- and split on which half is wrong: here the pattern itself is the problem while the instrument works.
When a maintained checker already exists and the right move is reaching for it instead of a hand-rolled substitute, see [`memories/tools.md`](../../memories/tools.md)'s "A hand-rolled verification check is worth nothing until it has caught something" (ai-config#978).

**A third direction, and the one the remedy above passes: the pattern is right
about the data and admits the stream's own metadata, because that metadata is
written in the data's alphabet.**

See [`fail-fast.cases.md`](fail-fast.cases.md),
"Why no prefix pattern separates a diff header from its data".

**Mind the precondition, because it is easy to lose.**

See [`fail-fast.cases.md`](fail-fast.cases.md),
"The per-file precondition, caught by dogfooding the guard".

**The precondition does not travel with the command, so knowing it is not
enough.**

See [`fail-fast.cases.md`](fail-fast.cases.md), "A denominator three too high,
from the documented remedy".

**What the pattern feeds decides how much this costs.**

**The tighter guard over-corrects, and what it loses is invisible to the check
that would look for it.**

See [`fail-fast.cases.md`](fail-fast.cases.md), "What the tighter `^+[^+]` guard
drops".

- **Do:** separate a prefix-compatible delimiter by **position**
  (`grep '^+' | tail -n +2`) rather than by a longer prefix, since a longer
  prefix is still a prefix and still collides.
- **Do:** ask what a pattern *feeds* --- a detector's extra match gets
  investigated, an extractor's becomes content.
- **Do:** compare a moved block in both directions, so an added line is as
  visible as a dropped one.
- **Don't:** read a narrowed pattern as a fixed one --- `^+++ ` collides with
  an added `++ foo` exactly as `^+++` collides with an added `++i;`.
- **Don't:** read a passing known-positive test as clearing this; the pattern
  matches the content correctly and takes one line more.
- **Don't:** reuse `^+[^+]` on prose --- it eats added blank lines, and the
  whitespace-normalized check will not report that either.

**The positional remedy does not generalize to a TWO-sided filter, and the obvious substitute for it is the same mistake with a longer prefix.**
`grep '^+' | tail -n +2` works because one file contributes exactly one added header.
A filter wanting both sides --- `git diff -U0 | grep -E '^[+-]' | grep -v '^[+-][+-]'` --- has no such position to skip to, so the reach for a two-marker prefix is natural and wrong in exactly the way the paragraphs above describe.
Markdown is where it bites hardest, since every list item begins with the data marker: a removed `- item` renders as `-- item` and an added one as `+- item`, both matching `^[+-][+-]` precisely as a header does.

Excluding the **real** header patterns is better and still not a fix, because `^--- ` and `^+++ ` are prefixes too.
Measured on git 2.53.0, against a commit replacing `-- legacy flag` with `++ new flag` alongside two ordinary lines:

| filter | reported | actual |
|---|---|---|
| `^[+-]` minus `^[+-][+-]` | 4 | 6 |
| minus `^(diff \|index \|--- \|\+\+\+ \|@@)` | 4 | 6 |
| `--output-indicator-old/new` | 6 | 6 |

`git diff --output-indicator-old=< --output-indicator-new=> --output-indicator-context=' '` re-marks the **data** lines while the file headers stay `---`/`+++`, so the collision cannot arise rather than being narrowed.
That dissolves the class the rest of this block works around, so prefer it where it is available --- measured present on git 2.53.0; check `git diff --help` before relying on it under an older git, since the version that introduced `--output-indicator-*` was not verified here.

Note the failure direction, which is the opposite of the extractor case above: this filter **under**-reports, so the diff looks smaller and cleaner than it is, and a reviewer trusting it approves lines nobody displayed.
Cross-check against `git diff --stat`'s own counts, which are a second instrument keyed on a different surface --- that disagreement is the only thing that surfaced this.

- **Do:** re-mark the data with `--output-indicator-old/new/context` when a filter needs both sides, rather than excluding markers from the data's own alphabet.
- **Do:** reconcile any hand-rolled diff filter's line count against `git diff --stat` before trusting what it printed.
- **Don't:** answer a header collision with a longer prefix --- `^--- ` and `^+++ ` collide with the data lines `-- legacy flag` and `++ new flag` exactly as `^[+-][+-]` collides with a markdown bullet.
- **Don't:** read a plausible-looking filter output as complete; under-reporting produces a clean-looking diff and no error.

(2026-08-17: the two-sided filter above reported 4 changed lines where `git diff --stat` said 8 insertions and 8 deletions, the missing lines being markdown bullets.
Re-measured here on a synthetic three-line case, so the arithmetic is checkable without that branch.)

**A fourth direction, and the one that answers a question you never asked:
`grep -o` reports the MATCH, so it cannot describe the VALUE.**

See [`fail-fast.cases.md`](fail-fast.cases.md),
"How far a `grep -o` pattern's own alphabet reaches into a value".

- **Do:** match the value's delimiters when the question is what the values look
  like, and mask the contents rather than quoting the match.
- **Do:** pick mask characters outside every class being collapsed, and check
  the mask against a value you already know.
- **Don't:** read a `grep -o` distribution as a fact about the data --- it is a
  fact about where each value first leaves the pattern's alphabet.
- **Don't:** promote a pattern written to locate something into the description
  of what it located.

### An anchor that forbids indentation is a narrowing nobody decided

The too-narrow direction above is a pattern that misses a **wrapped** or
**re-serialized** occurrence.
A leading `^` misses an **indented** one, and that deserves separating because
the narrowing is invisible in the pattern's own text: `^\| ` reads as "a table
row", and what it means is "a table row starting in column 1".

Markdown is where this bites hardest, since a table, a fence, or a nested list
is indented by the structure around it rather than by anyone's choice.
So a pattern anchored for a top-level occurrence returns a confident zero over
a file full of the thing it is looking for --- and unlike the wrapped-phrase
case, nothing about the source text looks unusual enough to prompt a re-check.

The failure direction is the expensive one, and it is the one the
known-positive rule above exists for: a zero reads as **absent**, which
licenses a claim about the corpus rather than about the query.

Allow the indentation rather than dropping the anchor.
An unanchored pattern matches mid-line occurrences the anchor was there to
exclude, so `^\s*` is the fix and bare removal is not:

```bash
grep -cE '^\|'    file.md   # 0  --- top-level rows only
grep -cE '^\s*\|' file.md   # 23 --- what is actually in the file
```

- **Do:** write `^\s*` rather than `^` whenever the thing matched can sit
  inside a list, a blockquote, or another block.
- **Do:** re-check a zero whose conclusion surprises you, since surprise is
  the only signal this failure emits.
- **Don't:** read a zero from a column-anchored pattern as a fact about the
  file --- it is a fact about column 1.
- **Don't:** answer it by deleting the anchor; that trades a false negative
  for the false positives the anchor was preventing.

(`Morrison-Lab/ai-config#1583`, 2026-08-17: checking whether a positional
reference "the table above" had a referent, `grep -n '^| '` over
`memories/github-mcp-tools.md` returned nothing, and the conclusion drawn was
that the file contained no table at all --- which would have made the
reference dangling rather than merely fragile.
`grep -nE '^\s*\|'` finds 23 table lines across four blocks, the nearest at
lines 991-1000, so the reference resolved correctly.
The tables are indented because they sit inside bullets.
Caught only because "this file has no table" was surprising enough to re-run,
which is not a mechanism.)

### Guarding an unsound pattern with a second pattern, rather than replacing it

Every direction above ends by naming a pattern that cannot separate what it is
asked to separate.
The natural next move, once you know a filter is unsound, is to keep it and add
a **precondition** that detects the case it gets wrong.
That move is wrong twice over, and it feels like diligence, which is why it
survives the reading that produced it.

It is wrong because the precondition is a pattern over the same stream, so it
inherits the ambiguity that made the first one unsound.
And it is wrong because nobody tests a guard: the filter has visible output that
gets eyeballed, while the guard's whole contract is to stay silent, so a
precondition that can never fire is indistinguishable from one that fires
correctly and finds nothing.
It therefore fails **open**, and it publishes a clean number while doing so.

The tell is a diff whose prose cites a rule saying no pattern works, in support
of a second pattern.
When the corpus already establishes that a class of instrument cannot decide a
question, the response is to **replace the instrument** --- with position, with
an independently computed quantity, with the tool's own structured output ---
never to add a detector for its failures.

Where a cross-check is genuinely wanted, take it from something that is not the
pipeline under test: a count from `--numstat`, a total the tool itself reports,
a figure derived by a different command.
A second reading of the same stream is not a second opinion.

- **Do:** replace an instrument a rule has already called unsound, rather than
  guarding it.
- **Do:** cross-check against a quantity computed outside the pipeline being
  checked.
- **Do:** test any guard you do write against the exact case it names, before
  trusting a zero from it.
- **Don't:** add a precondition over the same stream that made the first
  pattern ambiguous --- it inherits the ambiguity and hides it behind silence.
- **Don't:** read a guard's `0` as evidence of anything until you have seen it
  produce a non-zero **on the case it names**.
  A non-zero on some other case is the same false comfort one step along ---
  the guard has demonstrated it can count, and not that it can see.

See [`fail-fast.cases.md`](fail-fast.cases.md),
"A precondition that could not fire on the case it named".

### The third one arrives in the repair, and only on the empty input

The two cases above are checks written wrong the first time.

- **Do:** produce both sides of a comparison with the same command and the
  same filter, or show that they encode absence identically.
- **Do:** run a repaired comparison check once against an empty input before
  trusting the repair, whenever absence is reachable in its input domain.
- **Don't:** compare a chosen sentinel against a default emptiness shape.
- **Don't:** let a fix inherit the scrutiny that produced it, since the repair
  is the least-reviewed code in the round.

### A fallback chain flattens which alternative won

A `||` chain advances **only** on failure, so a later branch running is proof
an earlier one failed.

- **Do:** drop `2>/dev/null` before anything else --- the loser's own error
  message is the cheapest thing that names it.
- **Do:** check whether the winning branch's stdout identifies itself, and
  prefer a form that does (`ls -d` over `ls`) or print the resolved value.
- **Don't:** read a later branch running as evidence that nothing failed; `||`
  advances only on failure.
- **Don't:** assume the first branch won because it is the one you expected to
  win.

### A read-only question does not license a state-mutating answer

Every subsection above asks whether a hand-run check's **answer** can be
trusted.

- **Do:** materialize another ref with `git archive | tar -x` into a scratch
  directory, or a detached throwaway worktree, when a question spans refs.
- **Do:** run `git status` after a diagnostic you composed on the spot, and
  treat any change as the diagnostic having done something it was not asked to.
- **Don't:** chain a mutating command onto a read-only question because the
  mutation is the shortest route to the answer.
- **Don't:** let each command being individually correct stand in for the
  composition being appropriate --- that check passes on every instance of
  this.

**The undo step is the other half, and it can finish the destruction the
diagnostic started.**
Everything above concerns the mutation a diagnostic performs on the way in.
A control that writes into your working tree has a second mutating step
nobody plans for: the revert that puts the file back.
The natural undo is path-scoped --- `git checkout <path>` or
`git restore <path>` --- and that reverts **everything** uncommitted in that
path, not only the line the control injected.

So a control that was itself harmless destroys uncommitted work, in the step
whose whole purpose was to leave no trace.

Two properties keep it hidden.
The revert reports paths rather than lines, so nothing in its output
distinguishes reverting one injected line from reverting a file's entire
uncommitted diff.
`git restore FILE` prints nothing at all, and `git checkout FILE` prints only
`Updated 1 path from the index` --- measured on git 2.43.0 --- which is
equally true either way.
And `git status` afterwards still looks plausible whenever sibling files
carry their own uncommitted changes: the tree is still dirty, the list is
still non-empty, and only the one file has been emptied.

Three remedies, in order of preference.
Commit or stash before running a control that writes into the tree, so the
revert has a real baseline to return to.
Inject into a copy outside the tree, so no revert is needed at all.
Or undo the injection surgically, deleting the line you added, rather than
reverting the path.

- **Do:** commit or stash uncommitted work before a control writes into a
  tracked file.
- **Do:** undo an injection by removing what you injected, rather than by
  reverting the path it lives in.
- **Don't:** reach for `git checkout <path>` or `git restore <path>` to clean
  up after a diagnostic --- it reverts every uncommitted change in that path.
- **Don't:** read a still-dirty `git status` as evidence the revert was
  scoped; sibling files' changes keep the list non-empty either way.
- **Don't:** read `Updated 1 path from the index` as confirmation the revert
  was narrow --- it counts paths, never lines.

(2026-08-15: testing whether a repo's `chars` check detected U+00D7 meant
appending a literal multiplication sign to a tracked `.qmd`, re-running the
check --- which reported PASS, a real finding --- and then reverting the file.
The revert discarded an uncommitted fix made to that same file minutes
earlier.
Three sibling files kept their fixes, so `git status` still listed
modifications and looked plausible; only re-counting the specific file caught
it.)

### An eighth cause: the download or derived count is silently wrong, not absent

Every cause above assumes the check ran against the right subject and
misjudged it.
A download and a derived page count fail one step earlier: the artifact
itself is wrong, and nothing about fetching or reading it raises an error.

**`curl -o <file>` exits 0 on an HTTP 404 and writes the error page's body
into `<file>` anyway.**
Without `-f`/`--fail`, curl treats a 404 response as a successfully
transferred document --- it has bytes, a status line was received, the
transfer completed --- so `curl -sSL -o report.pdf https://.../missing` exits
0 having written an HTML error page into `report.pdf`.
Nothing downstream complains until something tries to parse the file as a
PDF, and by then the exit code and the file's existence have both already
read as success.
Measured twice in one session: two separate 404s each produced a file whose
extension and exit status both said "downloaded", while its content was an
HTML page.

- **Do:** pass `-f`/`--fail` so curl itself turns a 4xx/5xx response into a
  non-zero exit.
- **Do:** verify the downloaded file's actual type (`file <path>`, or a
  format-specific magic-byte check) before treating a download as having
  succeeded, independent of the exit code.
- **Don't:** read a zero exit status plus a file that now exists as evidence
  the URL served the thing you asked for.

**A PDF's page count read off `/Count` names one page-tree node, not the
document.**
The `file` command (and several other quick page-count tools) report a
PDF's page count by reading the `/Count` entry of the first `/Pages` node it
finds, which is correct only when the document's page tree is a single flat
node.
A page tree with intermediate nodes --- common in PDFs assembled or edited by
tools that append rather than rebuild the tree --- has a `/Count` on each
subtree, and the first one found can be far smaller than the true total.
"3 pages" reported this way on a 26 MB file is not by itself evidence of a
truncated download; it can equally be a correctly-sized file with a nested
page tree.

- **Do:** derive the real page count by walking the page tree (or by using a
  tool that does, such as `pdfinfo`/`qpdf --show-npages`) rather than
  reading a single `/Count` value.
- **Don't:** treat a small `/Count` as proof of truncation, or a large one as
  proof of completeness, without checking whether the tree has more than one
  `/Pages` node.

### A ninth cause: a parser drops what it cannot parse, so its population needs an independent count

The eighth cause is an input that arrives wrong.
Here the input is right and the parse succeeds:
the parser is sound for the lines it understands and silently drops the rest, so no check broke and the count is simply short.
It reads its input fully and still loses items, because its failure mode is skipping a line that does not match the expected shape.
(Measured 2026-10-01, syncing Morrison-Lab/win's lecture notes with Hernan and Robins's *Causal Inference: What If*, 21 Nov 2025 revision.)
A table-of-contents parser silently dropped wrapped entries (a title continued onto a second line), so the sync it fed worked from an incomplete list while every parsed row was correct.

- **Do:** count the candidate lines with a second, simpler method (for example, every line ending in a page number) independently of the parser, and exit non-zero (2) on any mismatch with the parsed count.
- **Do:** print both counts, so a pass states what it matched.
- **Don't:** let a parser's skip branch be silent;
  a dropped item and an absent item must not look alike.
- **Don't:** validate the parser against the rows it did parse;
  they are correct by construction.

(See [`algorithmatize-checks`](../workflow/algorithmatize-checks.md) for building the cross-check as an instrument rather than eyeballing the list.)

## In a guard you ship: partial is worse than absent

Moved to [`fail-fast-guards.md`](fail-fast-guards.md#in-a-guard-you-ship-partial-is-worse-than-absent) (ai-config#6821).

## A guard's discharge fires on positive success, not the absence of failure

Moved to [`fail-fast-guards.md`](fail-fast-guards.md#a-guards-discharge-fires-on-positive-success-not-the-absence-of-failure) (ai-config#6821).

## An aggregate failure count must never go NEGATIVE

Moved to [`fail-fast-guards.md`](fail-fast-guards.md#an-aggregate-failure-count-must-never-go-negative) (ai-config#6821).

## An empty substitution changes what the command operates on

Moved to [`fail-fast-guards.md`](fail-fast-guards.md#an-empty-substitution-changes-what-the-command-operates-on) (ai-config#6821).

## Where many consumers key on a shared buffer, filter the matches rather than editing the buffer

Moved to [`fail-fast-guards.md`](fail-fast-guards.md#where-many-consumers-key-on-a-shared-buffer-filter-the-matches-rather-than-editing-the-buffer) (ai-config#6821).

## Intersecting two over-claiming detectors moves every error into one direction

Moved to [`fail-fast-guards.md`](fail-fast-guards.md#intersecting-two-over-claiming-detectors-moves-every-error-into-one-direction) (ai-config#6821).

## In review

Flag error handling that hides failure --- swallowed exceptions, silent
defaults substituted on failure, unbounded retries, `continue-on-error`
without a downstream outcome check --- the same weight as any other
standing review check.
Flag a handler that identifies a condition by matching its message text,
too, and ask for a class.
Ask for the explicit form: an early validation, a loud error, or a
documented, observable fallback.

Flag a guard applied to one of several sibling paths as well, and ask either
for the remaining ones or for a comment saying why they are safe.
This is the finding most likely to be missed by reading, since the diff shows
the guard being added rather than the sites it skipped --- so check it against
a grep for the guarded operation, not against the diff.

Flag a guard that **releases** (discharges, clears, marks handled) on the
absence of a failure rather than on positive, attributable success --- and one
that infers a per-step outcome from a combined result's whole-call status.
Ask whether every releasing path is gated on a confirmed result, and whether a
change that reduces an over-warn is quietly opening a silent-discharge hole in
the dangerous direction.

This serves the Reliable goal in the
[principles catalog](README.md): a loud failure is easier to catch than
a silent one.

## Fix a pattern's siblings in the same pass, or the next round finds them

A reviewer who reports a wrong regex reports the instances it looked at.
Patterns travel in families, though: the same idiom gets copied to the neighbouring case the day it is written, so the set the reviewer names is almost never the set that shares the defect.

Fixing only what was named therefore produces a round that looks like progress and guarantees another one.
The next reviewer finds the sibling, reports it with equal correctness, and the loop continues until somebody derives the family instead of reading the list.

Deriving it is one search.
Grep for the idiom rather than the pattern name, fix every hit in the same commit, and write a case per distinguishable shape before calling the class closed.
See also [`memories/preferences.md`](../../memories/preferences.md)'s standing sibling-sweep rule (grep the whole repo for sibling instances and fix them all in one pass).

**A corrected pattern is not one edit, so verify each candidate separately.**
Successive attempts at a boundary test can each fix the reported shape while breaking a different one, and a suite that passed before the change will keep passing if none of its cases covers the shape just broken.
Probe the shapes directly, in both directions, before committing.

- **Do:** grep for the idiom and fix every pattern carrying it in one commit.
- **Do:** write a case per shape the corrected pattern must tell apart, and probe each one directly rather than trusting an unchanged suite.
- **Don't:** stop at the patterns the reviewer named without running the idiom search;
  that list is a sample of the family.
- **Don't:** claim the class is closed while any sibling still carries the old idiom.

(Measured 2026-09-11 on [ai-config#3439](https://github.com/Morrison-Lab/ai-config/pull/3439).
A reviewer named six patterns sharing a lookbehind that rejected a preceding digit where it meant a token boundary.
Fixing those six left four more in the same file, `hooks/warn-stderr-suppressed-then-parsed.py`, on the other redirect direction, which the next round found.
Three further attempts at the corrected form each broke a case that had worked: one inverted the polarity of the boundary test, one dropped the exclusion of a preceding redirect operator so an append operator's second character matched as a redirect of its own, and one misread a word ending in two digits.
The version that survived carries five lookbehinds and five cases.)

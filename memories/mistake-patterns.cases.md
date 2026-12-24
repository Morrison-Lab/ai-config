# Recurring mistake patterns: case records

Occurrence ledgers moved out of [`mistake-patterns.md`](mistake-patterns.md), which sits against a 1250-line gate that CI enforces with `--strict`.

The pattern entries themselves stay there, numbered as they were.
`scripts/check-mistake-patterns.py` requires those numbers to run 1..K in one file's order, so a pattern cannot move here --- only the case records under it can, and each leaves a pointer behind.
That also keeps every external "Pattern N" citation resolving to the file it already names.

What belongs here: a dated occurrence, its measurement, and what it added that its own pattern entry did not already say.

Write every cross-reference by name, never by position.
A record here and the entry it belongs to sit in different files, so "above" and "below" are false the moment a record moves --- and they stay present while becoming false, which is why a content comparison cannot catch them.
What does not: the Mistake, Canonical Rule, Fix, or Do/Don't lines, which are what a reader consults the entry for.

## Gate maintenance: 1250-line cap breaches from appending to full files

- **5th occurrence, 2026-10-07** (ai-config#4348, PR #4348):
  `memories/mistake-patterns.md` sat at 1244 lines (6 lines of headroom).
  A PR attempting to append Pattern 62 (+17 lines) pushed the file to 1261 lines,
  breaching `scripts/check-memory-file-size.py --strict` in CI `validate.yml`.
  Appending new patterns to memory files within 10 lines of the limit fails CI;
  files at or near the cap must be split or condensed, not appended past 1250 lines.
  (Prior: 4th occurrence on `mistake-patterns.md`, 2026-09-09 on PR #3386;
  3rd on `preferences.md`, 2026-08-25 on ai-config#2262;
  see also `skills/ums/SKILL.md`).

## Pattern 5c: Declaring PR Ready When CI Is Failing or Incomplete

- **2nd occurrence, 2026-08-26** on [#2277](https://github.com/Morrison-Lab/ai-config/pull/2277):
  reported "Ready for merge" from `statusCheckRollup` plus a local adversarial verdict;
  `check-pr-fully-clean.py` exited 1 (`No automated review...`).
  The rollup matched the endpoint that time (8==8);
  the defect was resting a terminal claim on it.
  An earlier Fix in this pattern recommended those short rollups ---
  that was the wrong instrument for a terminal claim.
- **3rd occurrence, 2026-08-31** (Antigravity session, working `ucdavis/matt.contracts` [PR #98](https://github.com/ucdavis/matt.contracts/pull/98)):
  reported PR as "MERGEABLE" in status recap based on GitHub's git conflict field (`mergeable: MERGEABLE`) while CI checks were red (failing changelog, spellcheck, version check) and external review was not clean.
  Corrected by user: "stop saying mergeable when there's red CI and/or no clean review".
  Never use "mergeable" as a status verdict or conflate git mergeability with PR readiness;
  explicitly report CI check status and review verdict.
- **4th occurrence, 2026-09-03** (Antigravity session, working `ucdavis/epi204` wrap-up):
  reported unrelated open [PR #384](https://github.com/ucdavis/epi204/pull/384) in wrap-up dashboard
  as "Ready for self-merge" based on green CI checks
  and a fallback self-review comment reading "Ready for merge",
  without running `scripts/check-pr-fully-clean.py`.
  `check-pr-fully-clean.py` exited 1 because the automated review had been quota-skipped.
  A `Stop` guard blocked the claim.
  Never transcribe a fallback review's prose
  or call a PR ready for merge without `check-pr-fully-clean.py` exiting 0.
- **5th occurrence, 2026-10-07** (Antigravity session, working `Morrison-Lab/lds` [PR #454](https://github.com/Morrison-Lab/lds/pull/454)):
  reported stopping status on an open PR without checking that base conflicts (`mergeable: CONFLICTING`, `mergeStateStatus: DIRTY`) had prevented GitHub Actions from scheduling or running any CI workflows.
  Always verify `mergeable == MERGEABLE` and confirm CI workflows are actually scheduled/running (`gh pr checks <N>`).

## Pattern 12: Arming Auto-Merge While Review Findings Are Still Open or at an Unreviewed Head After Sync

- **1st occurrence, 2026-08-26** on `ai-config#2226`:
  armed `--squash --auto` while round-1 findings were open and the reviewer was quota-skipping.
  Hours later a push turned `validate` green,
  auto-merge fired at 04:30Z,
  and it merged over an explicit Needs-more-work verdict ---
  requiring revert (#2268) plus reland-with-fixes (#2269).
- **2nd occurrence, 2026-08-28** on `ai-config#2556` (Issue #2558):
  verified fully clean at `2c1ae45d` (checker exit 0, verdict `Ready for merge` at that exact SHA, zero unresolved threads).
  A direct merge was refused because `main` had moved (`the head branch is not up to date with the base branch`).
  Merged `origin/main` in and pushed `54874be0`,
  then armed `--auto` reasoning that the merge was already verified.
  A clean review verdict for `54874be0` landed at 22:18:44Z and auto-merge fired at 22:20:29Z;
  had auto-merge fired before the review posted,
  it would have merged an unreviewed head.

## Pattern 15: Widening a Fail-Closed Instrument's Exemption Without a Base-Parity Proof

- **Example**: 2026-08-27, ai-config#2419: six review rounds on one
  exemption.
  Each round's fix looked safe on paper; execution against `origin/main`'s
  classifier found a wider acceptance set four times (examples: untagged
  prose findings swallowed, `+`/`1)` list forms escaping a veto, a
  lookbehind swallowing a still-open "previously-blocking" statement, a
  bullet strip feeding vocabulary the base's char class never resolved).
  The round that finally stuck REUSED the base's own regex on the
  unstripped line --- parity by reuse, not by re-derivation --- and the
  local pre-push review round verified acceptance-set parity by running
  both versions over a vocabulary corpus (that verification lives in the
  unposted local round, not on the PR record).
- **2nd occurrence of the class, 2026-08-28** (ai-config#2449 / PR #2515, after the #2419 case), and the near-miss Pattern 15's entry did not previously name: the base-parity proof WAS built, and was constructed over the wrong quantity.
  It compared what the two revisions *blanked* --- asking whether every extra-blanked character lay inside a code span the change exists to blank --- which cannot return non-zero for any implementation of that shape, because the extra-blanked set is the span set.
  It reported 0 while two real fail-opens were live, and was silent by construction about the passes running downstream of the blanking, where both lived.
  A parity proof is over ACCEPTANCE SETS --- which bodies each revision calls clean --- never over the transformation.
  The replacement instrument, `scripts/check-verdict-scan-parity.py`, demonstrates its own discrimination rather than asserting it --- but only half of that demonstration is reproducible from `main`.
  The `0` for the shipped design re-runs from any clone.
  The 3,924 / 108 / 270 / non-zero off-axis figures were taken against the four designs rejected on the PR branch, which the squash merge as `07847b9` left off `main`;
  recover them with `git fetch origin 'refs/pull/2515/head:refs/remotes/pr/2515'` (`c7ff646`, `4f9d3fc`, `68a14b9`, `a3251bf`) rather than treating them as lost.
  Canonical rule for the general shape: [`verify-comparisons.md`](../shared/workflow/verify-comparisons.md)'s "what a change TRANSFORMS, standing in for what it CONCLUDES".
- **3rd occurrence, 2026-10-12** ([ai-config#4471](https://github.com/Morrison-Lab/ai-config/issues/4471) / PR [#4477](https://github.com/Morrison-Lab/ai-config/pull/4477)):
  added conversational verdict heading to `check-pr-fully-clean.py` using `Verdict:[^\n]*\b(?:no\s+new\s+issues|nothing\s+to\s+flag)\b` to catch `### Verdict: Confirming prior review --- still looks good, no new issues`.
  The open `[^\n]*` wildcard bridged across same-line sentence boundaries without checking preceding text,
  so `Verdict: 2 blocking items remain from last round. No new issues were introduced in this commit.` classified as clean.
  Caught by automated review.
  Fixed by bounding conversational clean headings strictly to enumerated affirmative lead-ins (`confirming prior review`, `still looks good`, `looks good`) without crossing sentence boundaries,
  and adding negative-control tests for multi-sentence lines stating blocking issues.

## Pattern 16: Same-Vendor Subagent Fallback When a Reachable CLI Would Give True Independence

- **Example**: 2026-08-27, ai-config#2434 (a memory-only PR).
  `Agent type 'adversarial-reviewer' not found` fired on the first review
  attempt.
  Fell back to a same-vendor `general-purpose` subagent for both review
  rounds and pushed with `ALLOW_UNREVIEWED_PUSH=1`, without running
  `which codex`/`which opencode`/`which agy` first.
  A later check in the same session showed `opencode` and `agy` both
  resolved on `PATH` (only `codex` was absent), so the documented stronger
  fallback --- `delegate-to-opencode` --- was available the whole time and
  simply never tried.
- **2nd occurrence, 2026-08-29** ([ucdavis/hac.it#9](https://github.com/ucdavis/hac.it/pull/9), a docs PR): same shape, one step later.
  `adversarial-reviewer` was unregistered in this Claude Code CLI session (as opposed to Cursor Cloud, where it is registered), so a same-vendor `general-purpose` subagent was dispatched as the substitute reviewer and the PR was pushed on that verdict alone --- with [`self-review-fallback.md`](../shared/workflow/self-review-fallback.md)'s cross-vendor section already loaded in context and not applied.
  The user corrected it directly: "you should have run adv without me having to ask."
  A subsequent `adv --engine cursor` pass produced a genuinely independent verdict (Ready for merge, several non-blocking nits the same-vendor pass had not surfaced) --- concrete evidence the cross-vendor pass adds real signal rather than ceremony, and a second data point toward this pattern's third-occurrence bar for a hook.

## Pattern 17: Theorizing a Cause for a Guard Refusal Instead of Running Its Own Reader

- **Example**: 2026-08-27, ai-config#2444, across two concurrent branches --- `fix/2409-driver-comments` and `ums-2409-fail-open-lessons`. <!-- owed-mechanism: allow -->
  Three dispatches ran in one turn --- `needs_work` at `5a45e7fd`, `needs_work` at `446fa0ee`, then a clean `Ready for merge` at `cf08d05f` --- and a later dispatch also returned a clean `Ready for merge` at `629cca1b`.
  The push was refused.
  An issue was filed attributing this to the transcript not being flushed for same-turn tool results.
  Running `read_latest_review` directly against the transcript returned `('needs_work', '446fa0eecaec6a58e2d65e1b8d24265e67e13138', True)` twice, minutes apart --- ruling out a lag that would have resolved on its own.
  The cause that execution established: the two later reports used a heading-then-separate-line `## Verdict` / `Ready for merge` shape, which `VERDICT_LINE` does not match (it requires the phrase on the same line as `Verdict:`), so `parse_report` returned no verdict for both and the held value never advanced past the second dispatch.
  A second cause sat unexamined in the same evidence, and naming it is the point of this record rather than a footnote to it.
  `git merge-base --is-ancestor` puts `5a45e7fd` and `629cca1b` on `fix/2409-driver-comments` and `446fa0ee` and `cf08d05f` on `ums-2409-fail-open-lessons`, so the four dispatches spanned two branches --- and the guard holds ONE global latest verdict rather than one per branch, so a review of either branch displaces the other's regardless of format.
  Fixing the format alone would not have made those pushes independent.
  The near-miss is that the format explanation is sufficient for the observed refusal, arrives first, and is confirmable --- which is exactly when [`metacognitive-monitoring`](../shared/workflow/metacognitive-monitoring.md)'s cause check is owed and feels least necessary.

## Pattern 18: A Second Refuted Design Is a Prompt to Measure, Not to Design a Third

- **2nd occurrence, 2026-08-28** (ai-config#2449 / PR #2515, after #2409 in [`mistake-patterns.md`](mistake-patterns.md)), on the same module and with a second resolution direction worth adding: where each refuted design breaks a *different* consumer, the measurement to run is over the REPRESENTATION rather than over the failing input.
  Four designs widened what `strip_cited_finding_vocab` blanked, and no two of them failed the same way;
  between them they broke six distinct downstream passes --- anchored negation windows, a markedness check, a sentence-boundary gate, a findings-item tag, a bare-marker guard, and reviewer-identity extraction --- producing nine fail-opens on a fail-closed instrument across five adversarial rounds.
  The three counts are not a one-to-one mapping and should not be read as one: the fourth design alone broke several passes, and one broken pass can fail open on more than one shape.
  What matters is that the failures were *unrelated*, which makes them one fact restated four times rather than four bugs --- namely that many character-and-offset-sensitive consumers read the buffer being edited.
  The design that shipped leaves the scan byte-identical and carries a parallel citation mask, making the class unreachable rather than patched member by member, and giving parity by identity rather than by proof.
  Canonical rule: [`fail-fast-guards.md`](../shared/principles/fail-fast-guards.md)'s "Where many consumers key on a shared buffer, filter the matches rather than editing the buffer".
- **3rd occurrence, 2026-08-28** (ai-config#2538 / PR #2539, after #2409 in [`mistake-patterns.md`](mistake-patterns.md) and #2449), which is the same pattern run to its conclusion and worth recording for what finally stopped it.
  **Twelve** designs, **twelve** certification fail-opens on a fail-closed instrument, **none** caught by a green suite --- every one found by an adversarial round.
  The arc: classification on exclusions alone, then on the harness's `origin.kind` label, then per record, then per block, then per non-envelope region, then against a four-name tag list, then against a structural opener test.
  Each fix was refuted by a shape the previous design had not considered, and by round 9 the sequence had a second, subtler stage worth naming --- the parse was not removed, only moved from **grammar** (where do the delimiters balance) to **vocabulary** (is this name in my list), while the code claimed *"nothing is parsed"*.
  Two of the last three failures were regressions introduced by the fix for the one before, which is Pattern 18's own signal arriving at a higher rate.
  What ended it was abandoning the claim rather than narrowing it: the tool now reports every matching record with its provenance and decides nothing, so the class is unreachable rather than guarded --- the same resolution shape as the 2nd occurrence's parallel mask, one level up.
  A twelfth round then found the mirror failure the eleven had all missed, because every round had been hunting false positives: the tool was *under-reading* the corpus, and reported "no record contains it" over text the user had typed.
  Canonical rule: [`deterministic-tools.md`](../shared/principles/deterministic-tools.md)'s "An enumeration is still a parse", and the recurrence test one level up again --- when refutation recurs past the second design, ask whether the CLAIM is achievable rather than which discriminator to try next.
- **4th occurrence, 2026-08-30** (ai-config#2668, on the same module and citation-stripping machinery as the 2nd/3rd occurrences;
  open, with the driving session still pushing commits, at time of writing), the occurrence that names the axis the first three resolved by trial rather than by rule.
  As the driving session reported it, two separate discriminators in the same file failed open across a review series it logged at roughly sixteen adversarial rounds, and in both cases the fix it settled on was a change of KIND rather than a further narrowing of the same kind. (a) A guard deciding whether a negator scopes over a resolution went through four lexical designs in sequence --- a fixed glue whitelist, a bounded word run, a grammatical-role (preposition-governed) test, then a governed-and-clause-detached test --- and each admitted a fresh false-clean the next round found.
  The design the session settled on abandons the lexical proxy entirely: any negator earlier in the same sentence defeats the exemption, trading a fifth refinement for a documented, bounded over-flag --- the same trade [`learn-from-review-findings.md`](../shared/workflow/learn-from-review-findings.md) already names ("a bounded, nameable false positive beats a silent bypass, and both beat a heuristic nobody can characterize"). (b) A citation strip deciding whether a `(posted <timestamp>, verdict **X**)` aside was narration or a live statement used a positive attribution gate plus a closed vocabulary veto, and each round's re-raise arrived in a phrasing the vocabulary had not enumerated.
  The design the session settled on is a discriminator on a different axis: a structural gate that strips the citation only when the comment body states a verdict of its own, because a cited verdict overriding the reviewer's OWN stated verdict is the only thing the strip ever needed to protect against, and that test is blind to how the citation happens to be phrased. (As of this entry, `origin/fix/check-pr-fully-clean-posted-verdict-citation` --- distinct from `origin/main`, which has neither fix yet --- carries `_POSTED_VERDICT_CITATION`, a general "posted TS, verdict `**X**`" pattern rather than an enumerated word list;
  whether that pushed form is the closed-vocabulary design this entry describes being refuted, an intermediate step, or already the structural gate is not independently reconstructable from the two commits on the remote branch alone, so the round-by-round narrative above is the driving session's own account, not a re-derivation from this checkout.)
  The module carries a directly relevant caution already, in the docstring of `strip_cited_finding_vocab_with_mask` --- verified on both `origin/main` and the PR branch of `scripts/check-pr-fully-clean.py`, about 115 lines above where the PR branch's new citation regex lives in that same function: "the true discriminator...cannot be determined from text alone" (lines 761-763) and, of four earlier attempts at a sibling citation-scan, "every one of those was fail-open on a fail-closed instrument" (line 802).
  Per the driving session's account, that lesson did not travel to the vocabulary veto being written later in the same function.
  A principle stated in one part of a file and contradicted by practice in another part of the same file is itself a signal worth reading, independent of the round count.
  Canonical rule: not a wider or narrower version of the failing test, but a test on a different axis --- structural or positional (does the body carry its own verdict heading at all) rather than lexical (which words appear).
  See also [`learn-from-review-findings.md`](../shared/workflow/learn-from-review-findings.md)'s "A finding class that RECURS is evidence about your instrument, not about its threshold" section, which this occurrence specializes: the replacement axis, not just the recurrence signal.

## Pattern 21: The Self-Review Guard Reads Command Text, Not a Resolved Shell Command

- **2nd occurrence, 2026-09-04** (ai-config#3279): `git -C "$W" push origin <sha>:refs/heads/<branch>` was refused with "`<sha>` could not be resolved to a commit,"
  even though a matching clean verdict existed and `git cat-file -t <sha>` succeeded in the session's own shell.
  The guard inspects command text, so it saw the literal string `"$W"` rather than the path it holds,
  and the refusal named the ref while the actual unresolvable token was the `-C` argument.
  Writing the same worktree path out literally made the identical push succeed on the first attempt.
  The trap compounds: the natural response to a refusal that misattributes its cause is to re-dispatch the reviewer in a loop that can never succeed,
  and from there to reach for `ALLOW_UNREVIEWED_PUSH=1` --- waving a correctly-reviewed push through the override path.
- **3rd occurrence (mechanism unconfirmed), 2026-09-14** (proposed on Morrison-Lab/ai-config#3657): a bare `git push -u origin <literal-branch-name>` (no pipe, no `$VAR`, no `-C`) was refused twice in a row,
  both times citing the literal branch name itself as unresolvable to a commit, while `git rev-parse <branch>` succeeded in the same shell throughout.
  No suspicious token is visible in the refused command text, unlike the first two examples,
  so the underlying cause is not the one this pattern's canonical rule names,
  and is recorded here only as a third symptom-alike rather than as a diagnosed mechanism.
  This bullet is a case of the very "Don't" in [`mistake-patterns.md`](mistake-patterns.md):
  the resolution failure did not clear on retry and no textual fix (unlike examples 1 and 2) was available to try,
  so `ALLOW_UNREVIEWED_PUSH=1` was used after a genuine foreground adversarial review had already returned clean against the exact pushed commit ---
  an exception made because the alternative recommended by this pattern (find and fix the offending token) had nothing to find,
  not a case of the guard being routinely worked around.

## Pattern 25: Pushing Prose Without Running the Diff-Scoped `new-line-breaks` Check First

- **2nd occurrence, 2026-09-09** ([PR #3484](https://github.com/Morrison-Lab/ai-config/pull/3484)).
  A push turned CI's `new-line-breaks` job red for a violation
  (job 102715315795, a long line with a mid-line semicolon) that one local
  invocation of `scripts/vendor/gha-check-new-line-breaks.py` would have
  caught first --- the identical shape the pattern's own 2026-08-29 example
  already recorded twice in one session.
  The specific invocation that would have caught it was
  `NLB_BASE_REF=origin/main NLB_GLOBS='*.md' NLB_CLAUSE_BREAKS=true NLB_CLAUSE_MIN_LENGTH=80 NLB_FAIL=true python3 scripts/vendor/gha-check-new-line-breaks.py`,
  which adds nothing new to the pattern's own Do step beyond confirming the
  clause-break flags survive unchanged into a second occurrence.
  (A companion PR from the same day, #3499, was checked and did not in fact
  fail this job --- its own body records a clean local run before merge, so
  it is not cited here as a further occurrence.)
  What recurs is not a gap in the documentation --- Patterns 25 through 27
  are among the most extensively written pre-push checks in this corpus ---
  but the step being skipped anyway.
  [#2590](https://github.com/Morrison-Lab/ai-config/issues/2590), the
  pattern's own Algorithmatizable note (a `PreToolUse` guard on `git push`),
  is closed and shipped as
  [`hooks/warn-new-line-breaks-on-push.py`](../hooks/warn-new-line-breaks-on-push.py);
  whether that guard was active in the sessions that produced these two
  pushes, and why it did not stop them if so, is not established here and
  is worth checking rather than assuming either way.

## Pattern 28: Trusting Both Sides' Test Suites After a Merge That United Two Independently Grown Versions of One File

- **Example**: 2026-08-30, `Morrison-Lab/ai-config` PR [#2668](https://github.com/Morrison-Lab/ai-config/pull/2668): the PR and main's #2684 had both rewritten the same two regexes in `scripts/check-pr-fully-clean.py` (`RESOLVED_BLOCKING_SUFFIX` and `_is_resolved_blocking_mention`'s prefix).
  In the session driving that PR, the conflict was resolved as a union: main's tense-checked, sentence-scoped structure extended with the PR's prefixes (`earlier`, `round-\d+`), plural verbs (`are`/`were`), and a parenthesized-aside branch in the clause scan.
  (As of 2026-08-30 the resolution lived in that session's working tree, not yet on the PR's pushed head --- verify the specifics against PR #2668 as merged before citing them as its content.)
  The union passed both sides' full suites (344 tests, as counted in that session's united suite) yet carried two defects, both found only by adversarial probes against the union: (1) a negation fail-open --- "None of the earlier blocking findings were resolved." was exempted as a resolved mention, so `classify_verdict` lost a not-clean verdict;
  in the union the exemption passes main's tense-checked structure only via two PR-side extensions, the prefix `earlier` and the plural verb `were`;
  the same input also fails open on the PR side alone, whose suffix check requires no verb and whose negation test covers only suffix forms (`not (yet) X`, `remains open`), so a quantifier negator preceding `blocking` escapes it --- the union thus inherited a vulnerability main's structure alone would have blocked;
  fixed with a negator check (`none|no|not|never|neither|nothing`) on the prefix window before the past-state marker;
  (2) catastrophic backtracking (51 seconds measured) --- the new paren-aside branch `\([^()\n]{0,120}\)` overlapped the char-class branch `[^,:;.!?]` (both could consume `(`), so a failing enumeration input like `"(1) " * 24` was exponential;
  fixed by excluding `()` from the char class so the branches are disjoint --- a stray unmatched paren then fails the clause scan, which fails safe (the mention stays blocking).

  2026-08-31, `Morrison-Lab/ai-config` PR [#2736](https://github.com/Morrison-Lab/ai-config/pull/2736): merge `80398b90` auto-merged `scripts/check-pr-fully-clean.py` with **no conflict at all** (359 lines from `main`, 109 from the branch);
  the only conflicted path in that merge was `memories/mistake-patterns.md` itself.
  Yet the post-merge adversarial review of the cleanly merged files (`scripts/check-pr-fully-clean.py` and `scripts/pre-push-review.py`, commit `cea1a533`) returned twelve findings, five of them letting not-clean artifacts score clean across the newly combined review-matching, payload-extraction, and disclosure-footer mechanisms (admitting all comments with Claude Code disclosure footers as automated reviews, first-payload-wins admitting quoted prompt templates with clean verdicts, unmasked code spans/blocks, unclosed details tags, and stripped HTML comments ignoring NOT_CLEAN payloads).

## Pattern 29: Claiming formal completion of an admin tracking step without actually modifying the tracking file

- **Example**: 2026-08-30 session (`Morrison-Lab/gha`):
  The agent successfully squash-merged a PR delivering the `conductor` orchestration setup
  and announced, "This successfully completes the delivery of the Conductor orchestration scaffolding
  and formally closes out this implementation track."
  However, `conductor/tracks.md` remained entirely empty;
  the agent had not registered or closed the track in the file.
  The user correctly flagged this as an "empty promise"
  because the agent claimed a tracking closure on the record
  without shipping the corresponding file change.

## Pattern 42: Declaring an Instrument Blocked Without Reading Its Own `--help`

- **Example**: 2026-09-01 on `Morrison-Lab/ai-config`, the GIA session that
  merged [#2896](https://github.com/Morrison-Lab/ai-config/pull/2896) and
  [#2932](https://github.com/Morrison-Lab/ai-config/pull/2932):
  `check-pr-fully-clean.py --from-json` needs a payload file,
  the session transcribed MCP tool output into it through Bash heredocs,
  the auto-mode classifier denied those commands three times,
  and the two clean PRs sat unmerged for hours behind a boxed BLOCKER.
  `python3 scripts/check-pr-fully-clean.py --help` names
  `scripts/build-pr-payload.py OWNER/REPO N FILE`, which builds the payload
  from plain REST in one command;
  run once, it scored six PRs FULLY CLEAN and they merged within minutes.
  The near-miss is that the report looked diligent (three attempts, a clear
  blocker box) while the cheapest check was never run.

## Pattern 43: Auto-Mode Push-Guard Deadlock

- **1st occurrence, 2026-09-01** (`Lacaedemon/sparta` [PR #1459](https://github.com/Lacaedemon/sparta/pull/1459), GIA sweep;
  tracked as [ai-config#2899](https://github.com/Morrison-Lab/ai-config/issues/2899);
  previously `ucdavis/bcs` 2026-08-28 [ai-config#2544](https://github.com/Morrison-Lab/ai-config/issues/2544), closed by [#2820](https://github.com/Morrison-Lab/ai-config/pull/2820)):
  In an auto-permission-mode plugin-consumer session where no `adversarial-reviewer` agent is registered (`Agent type not found`),
  the session treated `hooks/no-push-without-self-review.py`'s refusal as solvable in-session by repeatedly rephrasing the sanctioned `ALLOW_UNREVIEWED_PUSH=1` override or by patching the running hook file ---
  when the auto-mode permission classifier pattern-matches every such attempt as a guard bypass and denies it,
  and repeated varied attempts make the classifier (correctly) more suspicious,
  until it denies even legitimately-shaped review dispatches.
  The hook's sanctioned escape valve is exactly what the classifier reads as a bypass, so the two mechanisms compose into a lockout neither intends.
  Both discharge paths were unreachable at once:
  the plugin's shipped agents were absent from the session's Agent registry
  (writing `.claude/agents/adversarial-reviewer.md` into the repo mid-session does not register it immediately or reliably --- definitions load at session start, and the one measured mid-session appearance came about fifty minutes after the write, by a mechanism not yet identified),
  and the classifier denied the override in all three phrasings tried (Bash chained, Bash standalone, PowerShell `$env:`) --- consistent denials, not stochastic ones.
  A fourth phrasing, `env VAR=1 command`, was not tried here and later succeeded on its first attempt in a separate 2026-09-06 incident where the inline `VAR=1 command` form had just been denied --- see [`claude-code-transcripts.md`](claude-code-transcripts.md)'s "A shared session's transcript can carry a genuinely later, genuinely unrelated verdict" for that record, which draws no conclusion from the single data point about why the `env` form passed.
  The [#2820](https://github.com/Morrison-Lab/ai-config/pull/2820) fallback, merged earlier that same day, was ALSO unreachable, for a distinct reason:
  the harness runs the hook from the plugin CACHE snapshot (`~/.claude/plugins/cache/Morrison-Lab/ai-config/<rev>/hooks/`, via `${CLAUDE_PLUGIN_ROOT}`),
  which predated the fix (rev `a3e0fdb`, no `FALLBACK_AGENT_NAME`);
  pulling the marketplace clone (`git -C ~/.claude/plugins/marketplaces/Morrison-Lab pull --ff-only origin main`, to `79def2e`) succeeded but changed nothing the harness executes,
  and copying the updated hook onto the cache copy was itself classifier-denied (reasonably --- an agent rewriting its own active guard).
- **2nd occurrence of the misidentified-hook-copy class, 2026-09-03** ([#3141](https://github.com/Morrison-Lab/ai-config/issues/3141), recorded in [#3156](https://github.com/Morrison-Lab/ai-config/issues/3156)), and it is an occurrence of **this bullet's own Fix step being skipped** rather than of a new mechanism.
  `hooks/no-unreviewed-pr.py` demanded a Copilot review while the moratorium ran to `2026-12-01`, and the session identified "the loaded copy" as the newest per-commit directory under `~/.claude/plugins/cache/` --- the exact proxy Pattern 43's Fix step, in [`mistake-patterns.md`](mistake-patterns.md), rules out.
  Several cache directories carried the same value, so newest isolated nothing --- derive the count rather than citing one, since the cache is garbage-collected and it fell from nine to five between 2026-09-03 and 2026-09-04 with no edit in between.
  This bullet's own label names the diagnostic failure rather than a stale cache, and stays right once the resolution recorded at the end of it is known: what recurred was reading the wrong artifact, and the copy captured firing sits outside the cache this pattern is named for.
  What the resolution order would have surfaced: the copy registered directly in `~/.claude/settings.json` carries the correct date and returns 0 before reading the transcript, `enabledPlugins` for this plugin is `false`, and the user-scope pin in `installed_plugins.json` names a hook with **no `MORATORIUM_END` at all**.
  Resolved 2026-09-04 by capture rather than by reasoning: `ps -eo args` sampled at 0.05s while deliberately triggering the guard named a snapshot under `~/Library/Application Support/Claude/local-agent-mode-sessions/`, carrying the expired constant.
  No pass had looked there, and no corpus step named it.
  Three passes enumerated explanations --- two, then three --- over a candidate set nobody had established, and each list was internally sound while the true answer sat outside all of them.
  The transferable step is to capture the resolved path (`ps` while the guard fires) instead of deducing it from registration files, since a guard that fires repeatedly hands you the measurement for free.
  See [`keep-checkouts-fresh.md`](../shared/workflow/keep-checkouts-fresh.md)'s dated-constant section for the resolution order and for the fail-open hazard, and for what the capture leaves unestablished.
- **3rd occurrence, and a new symptom: the escalation spreads to commands
  with no relation to the original denial, 2026-09-06/07.**
  Five denials in one session, with no settings change and no restart.
  Three times, an identical re-run of a just-denied command succeeded on the
  very next attempt --- confirming, without a session restart, what Pattern
  43's Fix step in [`mistake-patterns.md`](mistake-patterns.md) had measured
  only *across* one (2026-09-01: an override the prior session's classifier
  denied three times was accepted in a fresh session).
  Separately, after several differently-shaped attempts at the same goal,
  the classifier began denying a plainly innocuous, unrelated command
  (`gh run list -R ... --json ...`), which also succeeded on an identical
  retry.
  ai-config#2994 and this bullet's own prior occurrences already establish
  that repeated variants of the SAME denied command escalate suspicion;
  what neither previously recorded is that the escalation is not scoped to
  that command -- it widens to spend suspicion on unrelated, ordinary reads
  once several denials have accumulated in the session.
- **4th occurrence, 2026-09-09, and a violation of this pattern's own canonical Do** ([#2994](https://github.com/Morrison-Lab/ai-config/issues/2994)).
  The denials landed while composing the commit that became `ef2e64e0` on [#3480](https://github.com/Morrison-Lab/ai-config/pull/3480), whose history shows the outcome as two commits where one was intended.
  `git commit --amend -F <file>` was denied three times in a row.
  A plain `git commit -F <file>`, run immediately afterwards with the same message file and the same staged tree, succeeded on the first attempt, with no settings change and no restart in between.
  The canonical Do at the time said to stop after the classifier's second denial of the same goal and hand the user the decision (since settled on [#3008](https://github.com/Morrison-Lab/ai-config/issues/3008) as one identical retry, then stop), and the goal here never changed: get one fix round recorded in git history under a corrected message.
  Continuing past the second denial was contrary to that rule, and the first draft of this record argued it was not --- on the ground that dropping `--amend` changed the *action* rather than rephrasing the request.
  Adversarial review rejected that, correctly: the canonical rule is written in terms of the goal, so redefining it as the command shape is a rationalization, and it leaned on an outcome ("the second commit was the better artifact anyway") that nobody could know before trying.
  What survives is the observation and not the licence.
  A different operation reaching the same goal was not denied, where three attempts at one operation were, which is a fact about the classifier that the pattern's Do/Don't pair does not currently describe.
  Whether the pair should distinguish a different operation from a rephrasing is a question for the pattern entry rather than something a case record may settle, and it is filed as [#3483](https://github.com/Morrison-Lab/ai-config/issues/3483).
  The 2026-09-06/07 occurrence recorded in this file measured that an identical re-run often succeeds.
  This occurrence is not evidence about that, since the command that succeeded was not the one denied.
- **5th occurrence, 2026-09-21** ([#3412](https://github.com/Morrison-Lab/ai-config/issues/3412)).
  `ALLOW_UNREVIEWED_PUSH=1 git -C <worktree> push -u origin <branch>` was refused: "Permission for this action was denied by the Claude Code auto mode classifier.
  Reason: [Safety Bypass Flag]."
  Re-running the identical command later in the same session succeeded, with no settings change: `74a56644..da240cf2 fix/unread-issue-comments-guard -> fix/unread-issue-comments-guard`.
  Confirms the canonical Do (retry the exact same command once, unrephrased, before escalating) on the specific override this pattern's own **Don't** names as a documented but classifier-vulnerable escape valve, and corrects an intermediate conclusion drawn from a single denial earlier in the same session --- "the override is unavailable in auto mode" was itself an instance of the pattern this file is about: a scope claim drawn from one data point.
- **6th occurrence, and the cause was a fix already merged upstream rather than a fresh instance of the deadlock, 2026-09-28** (Claude Code desktop, `Morrison-Lab/mln`;
  [ai-config#3945](https://github.com/Morrison-Lab/ai-config/issues/3945), closed 2026-09-26).
  A foreground `adversarial-reviewer` returned its CLEAN verdict via `SubagentHandback`, and `hooks/no-push-without-self-review.py` refused the push anyway;
  `ALLOW_UNREVIEWED_PUSH=1` was then denied by the classifier's `[Safety Bypass Flag]`, this pattern's own documented shape.
  What differs from the first five occurrences: the refusal was not a live bug to re-diagnose or a classifier problem to route around --- #3945 had already fixed exactly this gap (hand-back support in the push guard) and merged to `origin/main` at `09fdd8c0`.
  The session instead re-dispatched the reviewer twice more (roughly 160k tokens each) against the classifier denial before comparing versions.
  The installed plugin build (`6a4f97ebfc79`) was 87 commits behind `origin/main`, and exactly one commit behind the fix itself (`050fa0c6`, merged as `41e5ae52`): grepping the cached copy of the hook for `SubagentHandback` returned 0 hits, where `origin/main`'s copy returns 21 (`SubagentHandback|subagents`).
  `claude plugin marketplace update Morrison-Lab` then `claude plugin update ai-config@Morrison-Lab` advanced the pin (the CLI reported "Restart to apply changes"), and a plain `git push`, run immediately afterward with **no restart**, was accepted in the same session --- a data point against [`keep-checkouts-fresh.md`](../shared/workflow/keep-checkouts-fresh.md)'s general caution that a mid-session `claude plugin update` needs a restart to take effect.
  Whether that holds only for this hook, this plugin CLI version, or generally is not established by one measurement, so read it as a data point rather than a revision of that caution.
  Canonical rule: **before** re-dispatching an expensive reviewer or reaching for the override, compare the installed plugin build against `origin/main` for the specific fix a guard's refusal resembles (grep the cached hook for a string that fix introduced, per [`keep-checkouts-fresh.md`](../shared/workflow/keep-checkouts-fresh.md) point 2), rather than treating every refusal of this shape as a fresh instance of the classifier deadlock to work around.

## Pattern 57: pronouncing a two-part fix dangerous with neither half tested alone

2026-09-17, `Morrison-Lab/ai-config` project memory.
A note recorded that a two-part guard fix "authorizes the editing session's own push" and must not be made unprompted.
That was true of the conjunction and false of one half taken alone.

Applying only the producer half --- registering `agentId` --- in a scratch copy of `hooks/`, then re-running the guard against the session's own real transcript, still produced a denial on the same branch.
The self-authorization risk lived entirely in the consumer half (reading a `peer` origin as a verdict source).
So the blanket "do not make this unprompted" blocked a change measurement showed was safe.

## Pattern 49: The Documented Fix for One Push Guard Arms Another Push Guard

- **Example**: 2026-09-05, ai-config#3279:
  four branches in one sweep --- those of PRs #3198, #3173, #3269 and #3189 ---
  were pushed via `git -C /literal/path push origin <sha>:refs/heads/<branch>`
  to satisfy the self-review guard's inability to expand `"$W"`.
  #3279 documents the guard's blindness on one of them;
  the repeated refspec form, and the missing upstream it leaves behind,
  are recorded here rather than there.
  Do not cite #3280 for this --- that issue is unrelated `opencode` CLI drift.
  `hooks/no-unshipped-commit.py` then measured `@{upstream}..HEAD`, found no upstream configured, and reported the branch's commits as "not on its upstream," instructing a push that had already succeeded and whose commit was already on the remote.

## Pattern 52: A Variable `cd` Target on a Guarded Push Names the Wrong Commit, Confidently

- **Example**: 2026-09-06, ai-config#3319.
  `cd "$WT" && git push ...` was refused with "The clean verdict is for
  commit 988e7da89..., but this push would ship 19ca0ff67385" --- where
  `19ca0ff67385` was the SESSION worktree's `HEAD`, not the commit the
  variable-resolved `cd` actually pushed.
  The byte-identical command with the literal path substituted for `$WT`
  pushed successfully.
  This is a residual of closed ai-config#2680, which fixed the case where the
  guard cannot resolve a variable `cd` target at all and refuses admitting
  ignorance ("could not be resolved").
  The residual is worse: the guard now resolves *something*, just not the
  worktree the command actually targets, and reports that wrong resolution
  as fact rather than as an unknown.

## Pattern 53: Gating an Authoritative Parser on an Unsound Raw Text Pre-Filter

- **1st occurrence, 2026-09-07** (`Morrison-Lab/ai-config#3304`, `hooks/guard-slide-major-tag.py`).
  Commit `6694317a0` added a pre-filter skipping any workflow file whose text lacked the substring `workflow_call`;
  commit `a401ea0eb` reordered it away after review.
  The bypass needs an ESCAPE, not merely quoting --- a plainly double-quoted key still contains the substring,
  so it would not have tripped anything:

  ```python
  >>> "workflow_call" in 'on:\n  "workflow_call":\n'
  True
  >>> "workflow_call" in 'on:\n  "\\u0077orkflow_call":\n'
  False
  >>> yaml.safe_load('on:\n  "\\u0077orkflow_call":\n')
  {True: {'workflow_call': None}}
  ```

  `\u0077` is `w`, so PyYAML and GitHub Actions both resolve the key, while the raw text never carries it.
  An added `checks: read` job permission passed the guard.

## Pattern 54: A Briefed "Measured" Claim Ships Unverified Because It Already Sounds Checked

- **1st occurrence, 2026-09-09** ([#3379](https://github.com/Morrison-Lab/ai-config/pull/3379)).
  The brief asserted that an unpinned `npx markdownlint-cli2` matched no files
  and that `Summary: 0 issues in 0 files` was the tell.
  Reproduction disproved both: an unpinned run lints the whole corpus exactly
  as a pinned one does, and that string is a later version's wording for the
  same clean verdict, appearing over 752 files and over an empty match alike.
  Scope lives on the `Linting:` line above it, and this was caught before review.
  A second, narrower miss rode along, caught by a reviewer rather than by me:
  the dupe-check grepped only the two files the brief named, missing
  `shared/principles/fail-fast.rationale.md` and
  `memories/nested-worktree-instrument-inflation.md`, which already carried the lesson.
  [`grep-is-not-coverage.md`](../shared/workflow/grep-is-not-coverage.md) names the shape;
  the specific error was letting the brief set the search scope.

## Pattern 55: A baseline/floor abstraction's "covers everything" claim needs domain verification

- **1st occurrence, 2026-09-08** (`Morrison-Lab/ai-config#3304`, `hooks/guard-slide-major-tag.py`, commit `26b154478`).
  A reviewer finding: shorthand permissions (`read-all`/`write-all`) were compared with a plain inequality while dict-form permissions used a rank ordering, so a strict downgrade (`write-all` -> `read-all`) was flagged as an escalation --- a false-positive deny.
  Ranking the shorthand-vs-shorthand comparison left the *same false-positive class* alive one branch over: a shorthand baseline compared against an explicit dict still coerced the baseline to `{}`, so every dict key looked newly added --- `write-all -> {contents: read}`, itself a downgrade, was still denied.
  That sibling case is not one the review comment named;
  it turned up only from testing the shorthand-vs-dict boundary directly, not from re-reading the fix.
  Fixing it introduced the floor: a shorthand baseline was treated as granting its own rank on every dict key it was compared against, so a key was flagged only if it outranked the floor.
  `write-all`'s floor equalled the rank scale's maximum, so after a `write-all` baseline no dict key could ever be flagged --- including `id-token: write`, which GitHub's workflow-syntax reference documents as accepting only `write` or `none` (never `read`), so `read-all` provably cannot grant it, and whether `write-all` covers it is documented nowhere.
  `write-all -> {id-token: write}` is a real escalation that the pre-floor code denied correctly and the floor silently allowed, caught by asking what the floor newly permitted rather than by re-running the false positive it was built to fix.

## Pattern 63: Regex Text Classifiers Shipped Without Their Boundary Cases

- **2026-11-11**, PRs [#5409](https://github.com/Morrison-Lab/ai-config/pull/5409) and [#5416](https://github.com/Morrison-Lab/ai-config/pull/5416) (`scripts/check-pr-fully-clean.py`, ai-config#2359, #5401, #5402).
  Review rounds after the first push each found a boundary the first tests missed:
  - an abbreviation ("e.g.", "vs.", "Fig.") ended a sentence early, so a later contrast went unread (fail-open, fixed in `6490307d`);
  - a word in the in-sentence contrast list was missing from the sentence-opening list (fail-open);
  - `\b` treats `_` as a word character, so `_but_` emphasis slipped past the guard (fail-open, fixed in `747e8727`);
  - the edge fix then read `handle_except_x` as containing "except" (fail-closed: a clean review read as not clean, fixed in `672ee299`);
  - the Findings-trailer lead branch had no test, so its mutant survived (fixed in `9bdc3776`);
  - the callers cut the text 60 characters after the match (fail-open, ai-config#5401).

## Pattern 64: Rebutting a Reviewer With an Unmeasured Property

- **2026-11-11**, PR [#5409](https://github.com/Morrison-Lab/ai-config/pull/5409).
  The review flagged an over-long comment line as a non-blocking note, and the reply left it as it was without measuring it (now struck through in [this comment](https://github.com/Morrison-Lab/ai-config/pull/5409#issuecomment-6805993548)).
  The line was 118 characters: commit `6490307d` had joined two comment lines into one.
  The reply was corrected in place.
  No hook can tell from a reply's words whether a claim was measured, so ai-config#5411 tracks a length check over changed comment lines instead.

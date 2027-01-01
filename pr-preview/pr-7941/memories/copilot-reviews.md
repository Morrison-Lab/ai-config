# GitHub Copilot Code Reviews

GitHub Copilot pull-request code reviews (`copilot-pull-request-reviewer[bot]`,
`request_copilot_review` tool, and `requested_reviewers` API endpoint):
quota mechanics, latency, timing and per-push guarantees, suppressed comments,
branch-ruleset blocks, and review verification.
Split out of [`github-mcp-tools.md`](github-mcp-tools.md) topically per
ai-config#2969 (ai-config#694 pattern) to keep both files well under the
1250-line gate.

- **`mcp__github__request_copilot_review` is a real, separate tool** (not a
  `pull_request_read` method) --- requests a Copilot code review on a PR,
  equivalent to `gh api .../requested_reviewers -X POST -f
  "reviewers[]=copilot-pull-request-reviewer[bot]"`.
  Verified directly against `github/github-mcp-server`'s own source
  (`pkg/github/copilot.go`'s `RequestCopilotReview`), registered in the
  **default** toolset (`pkg/github/tools.go`), not behind an opt-in flag ---
  don't assume a tool is a hallucination just because it's absent from this
  file, which is a running collection of quirks encountered, not an
  exhaustive registry.
- **`request_copilot_review` returns success even when Copilot's quota is
  exhausted -- the refusal arrives later, as a posted review.**
  The tool reports no error and no output whether or not Copilot will
  actually review; what comes back minutes later is a `COMMENTED` review
  whose entire body is *"Copilot was unable to review this pull request
  because the user who requested the review has reached their quota
  limit"*.
  So a clean return is **not** evidence the quota is back, and neither is
  the absence of an error --- only the posted review body settles it.
  Two further specifics:
  - The quota is **per requesting user**, not per repo or per PR, so every
    request from the same account keeps refusing until it resets, however
    many different PRs it's spread across.
  - **Latency is a weak tell, and an untested one.**
    Every refusal came back within roughly a minute of the request.
    A later request was still pending when last checked about ten minutes
    in, which is the only reason to suspect a long-pending request may be
    a real review rather than a slow refusal -- but its outcome was never
    observed, because the PR merged first.
    So treat a long wait as weak grounds for holding off on re-requesting,
    not as evidence a review is coming, and read the posted review either
    way.
  Copilot and the `@claude` reviewer fail **independently**: Copilot can be
  quota-dead while `claude-review` posts genuine verdicts at the same head,
  so a Copilot refusal is never a reason to stop checking the other one.
  (`ucdavis/rampp#111`, 2026-07-24/25: three refusals across two heads while
  `claude-review` reviewed both normally, and Copilot itself had worked on
  the same PR two days earlier.)
- **A Copilot run follows a request, not a push, and a missing one is
  silent.**
  Measured on [Morrison-Lab/ai-config#2913](https://github.com/Morrison-Lab/ai-config/pull/2913)
  on 2026-09-01 PT (2026-09-02 on the UTC clock used below).
  Every source is public and re-runnable: commit times from
  `git log --format=%cI` on `refs/pull/2913/head`; check runs from
  `GET repos/Morrison-Lab/ai-config/commits/<sha>/check-runs` filtered to
  `name == "copilot-pull-request-reviewer"`; request times from the
  `review_requested` events whose `requested_reviewer.login` is `Copilot`
  on `GET repos/Morrison-Lab/ai-config/issues/2913/timeline`; review times
  from `get_reviews`.
  `28c20e5`: committed 03:17:52, requested 03:18:15, run `100111746156`
  started 03:18:28, review 03:23:12.
  `988b545`: committed 03:24:10, no run at 03:30, requested 03:31:08, run
  `100114154380` started 03:31:22, review 03:35:41.
  `3b32086`: committed 03:36:59, no run at 03:38, requested 03:39:03, run
  `100115600016` started 03:39:16, review 03:44:37.
  `ab89045`: committed 03:47:53, requested 03:48:09 without waiting, run
  `100117262861` started 03:48:21, review 03:53:50.
  Every run followed a request by twelve to sixteen seconds, none started
  on its own in the time it was given, and two waited seven and two minutes.
  `get_check_runs` (current head) or the per-SHA endpoint above is the tell.
  One minute is therefore the heuristic rather than a guarantee: an absent
  run after that is grounds to re-issue, and a duplicate request when
  creation was merely delayed is the accepted side of the trade.
  These timings now matter only for the one request each PR gets.
- **Request Copilot once per PR, when the PR is ready for review.**
  Later pushes rely on the Claude and OpenCode reviews (Ezra's card, 2026-12-23, "Once per PR", [ai-config#3033](https://github.com/Morrison-Lab/ai-config/issues/3033)).
  Copilot draws on one monthly credit pool shared by every PR:
  on 2026-09-02 its usage page showed 15,426 of 20,000 credits used with 29 days left,
  after one PR had asked for a review on each of 41 pushes.
  - **Do:** request it once, right after `gh pr create` for a ready PR or `gh pr ready` for a draft.
    Check that a `copilot-pull-request-reviewer` run appears within about a minute, and ask again only if none does.
  - **Do:** ask for Balanced effort: `gh api -X POST repos/<owner>/<repo>/pulls/<N>/copilot-code-review -f review_effort=balanced` ([ai-config#3967](https://github.com/Morrison-Lab/ai-config/issues/3967)).
    A Lite review of a large diff can end in `Needs a closer look` with no finding, which still blocks the merge checker.
    The [endpoint's documentation](https://docs.github.com/en/rest/pulls/copilot-code-review), read 2026-12-26, gives 201 with `state: PENDING` for an accepted request, 409 when one is already pending, 422 when the quota is used up or the effort is unknown, 429 when rate limited, 403 when refused (such as a flagged account), and 503 when the service is down.
    On 403 or 503, go on with the other reviewers.
    `requested_reviewers` and `mcp__github__request_copilot_review` have no effort setting: use one of them only where this endpoint answers 404, refuses the effort, or `gh` is missing.
  - **Do:** answer every finding it posted, whichever commit it read, in one PR comment.
    Its first line is exactly `Copilot findings answered on <sha>:`, naming the commit Copilot reviewed.
    A list item for each finding follows, and the agent footer ends it.
    `check-pr-fully-clean.py` and `enforce-mwc-review-gate.py` stop counting its verdict on an older commit once that comment exists and another reviewer posts a clean verdict on the live head.
  - **Don't:** request it again after a push, or after a round that pushed nothing.
  - **Don't:** arm a check-in that waits for a second Copilot round.
- **A Copilot review reporting `Comments generated: 0 new` can still carry
  findings.**
  They sit under `Suppressed comments` in the `COMMENTED` review body that
  `get_reviews` returns and nowhere in `get_review_comments`, so a
  `success` check run plus zero open threads is not a clean round.
  Rounds thirty-five and thirty-six on [#2913](https://github.com/Morrison-Lab/ai-config/pull/2913) each carried two such findings.
  The same shape from the `gh` side is `fully-clean.cases.md`'s
  collapsed-block case ([#1029](https://github.com/Morrison-Lab/ai-config/pull/1029)).
  - **Do:** read the review body with `get_reviews` every round.
    Page through every review page first, as `skills/ardi/SKILL.md`'s
    `--paginate` query does.
    Then filter the complete list to every entry whose `user.login` is
    `copilot-pull-request-reviewer[bot]`, whatever its `commit_id`,
    and work each unhandled one in submission order.
    Later human reviews can push that entry off the last page without the
    head moving, and the newest entry alone can be a human review or a
    stale round.
    `shared/workflow/review-verdict-pitfalls.md`'s reviewer-login table
    carries the field and value per surface.
  - **Don't:** call a round clean from `get_review_comments` and the check
    run alone.
- **A branch ruleset can block Copilot from pushing a fix while leaving my
  own push to the same branch unaffected.**
  When Copilot reports it prepared a change but could not apply it ---
  e.g. *"Cannot update this protected ref"* --- don't infer the branch is
  write-protected for this session too: try the push.
  The corollary matters more for review triage: a Copilot-identified issue
  still sitting unfixed may be unfixed because its push was rejected,
  **not** because the fix was wrong, disputed, or deliberately dropped.
  Re-check such a finding on its own merits rather than reading "Copilot
  left it alone" as a signal it was already settled.
  (`ucdavis/rampp#111`: Copilot had prepared the `DESCRIPTION` version bump
  that `version-check` was failing on and was rejected with that error; the
  identical fix pushed fine from this session as `0c72d81`.)
- **Copilot applied `one-function-per-file` to Python scripts and to test modules on 2026-09-01 (Pacific),
  and the rule as then written backed it:
  rebut only from the rule's own carve-outs, or comply.**
  Measured 2026-09-01 (Pacific) on [#2976](https://github.com/Morrison-Lab/ai-config/pull/2976):
  it asked for `_triggers` and a new `test_*` function to move into their
  own modules.
  The first rebuttal called the rule R-only, which
  [`shared/coding/one-function-per-file.md`](../shared/coding/one-function-per-file.md)
  contradicts: it applies per-language and names a substantial Python
  function, and it then gave a new function no exemption for landing in an
  existing multi-function file.
  Since 2026-12-30 the rule exempts the helpers of a single-purpose script,
  hook or test module that only that file and its own tests call
  ([#2990](https://github.com/Morrison-Lab/ai-config/issues/2990)),
  which covers the helpers from that PR.
  The rule also carves out a two-liner ("a trivial wrapper or short
  helper", in its words) grouped with closely related functions in a
  shared file; "short helper" there describes the two-liner, not a second,
  looser exemption.
  So a rebuttal has to show one of the two: a helper that only its own
  single-purpose script, hook or test module calls (its tests aside), or a
  helper of about two lines closely related to the functions beside it.
  Anything else goes in its own module.
  - **Do:** rebut only by one of the rule's own carve-outs, citing the
    fragment, or move the new function into its own module.
  - **Don't:** call the rule R-only, or cite a file's existing shape as if
    the fragment did not already address that case.
- **On a repository without a `review_on_push` ruleset, Copilot was not
  observed to re-review after a push until re-requested, and a
  re-requested round can repeat a finding the previous round already
  answered.**
  This is the measured shape on one PR; the per-push behaviour recorded
  earlier in this file is "not guaranteed", not "never".
  Measured 2026-09-01 (Pacific) on [#2976](https://github.com/Morrison-Lab/ai-config/pull/2976):
  a finding rebutted in one ARD comment was restated in the next review
  body's `Suppressed comments` section, in different words, while the
  inline thread kept only the earlier comment.
  So read the review body as well as the inline thread when checking for
  a repeat.
  A repeat says nothing by itself about whether the earlier disposition was
  a rebuttal or a fix; compare the repeated comment against the prior
  disposition on the thread (the ARD comment, or the fix commit) before
  treating it as new.
  - **Do:** read the prior round's disposition for a repeated comment, and
    answer it again by citing that disposition when nothing has changed.
  - **Don't:** treat repeated comment text as proof that an earlier fix did
    not land, or as a new finding, without checking the thread.
- **A PR does not count as clean for MWC while Copilot (or any review) is still running, even if another reviewer reported clean.**
  In [#3469](https://github.com/Morrison-Lab/ai-config/pull/3469#pullrequestreview-5175527714), Claude review finished clean at `06:09:39Z`,
  while Copilot was still running until `06:19:33Z` when it submitted `### 🟡 Changes recommended`.
  An in-flight review blocks clean status;
  consensus clean verdicts across all active reviewers are required before merging under MWC (ai-config#3570).
  - **Do:** wait for all running reviews (check runs in progress or pending review requests) to complete before evaluating whether the PR is fully clean.
  - **Don't:** declare clean or merge under MWC when one reviewer has finished clean while another review is still in flight.
- **Automated bot review tracking must account for formal states, header variations, and commit boundaries.**
  In `plugins/ai-config/enforce-mwc-review-gate.py`, bot reviews (like Copilot and CodeRabbit) require:
  1. Recognizing both formal states (`CHANGES_REQUESTED`, `APPROVED`, `DISMISSED`) and header verdicts (`Changes recommended`, `Needs a closer look`, `Approval recommended`).
  2. Preserving earlier `NOT_CLEAN` verdicts across commit pushes until the same reviewer evaluates the new HEAD commit or is dismissed/approved.
  3. Verifying `Suppressed comments` blocks even when the header states `Approval recommended`.
  4. Guarding against short commit abbreviations (`len(oid) >= 7`) before matching head OIDs.
  5. Normalizing bot logins across GitHub surfaces (`copilot-pull-request-reviewer[bot]` on REST reviews, `copilot-pull-request-reviewer` on GraphQL, and `Copilot` on REST inline comments) rather than comparing raw strings.
  - **Do:** ensure bot review gates require a later clean review from the same bot or formal dismissal before clearing standing negative reviews across pushes.
    Copilot is the exception, since it reviews a PR once: its older verdict clears on the answer comment plus another reviewer's clean verdict on the live head.
  - **Don't:** drop standing bot findings simply because a new commit moved `HEAD`.
- **Copilot review logins vary across GitHub surfaces: REST reviews, GraphQL reviews, and inline comments use different login strings.**
  Copilot reports different user and author logins across GitHub endpoints:
  - REST reviews (`pulls/<N>/reviews` and MCP `get_reviews`): `user.login` is `copilot-pull-request-reviewer[bot]`.
  - GraphQL reviews (`gh pr view --json reviews`): `author.login` is `copilot-pull-request-reviewer` (no `[bot]` suffix).
  - REST inline review comments (`pulls/<N>/comments`): `user.login` is `Copilot` (or `author.login` in synthesized wrappers).

  When correlating inline comments with review items (such as `_has_live_inline_bot_item` in `plugins/ai-config/enforce-mwc-review-gate.py` and `scripts/check-pr-fully-clean.py`), normalize logins across both surfaces to a common identity (e.g. mapping both `copilot` and `copilot-pull-request-reviewer` to `Copilot` or `copilot`) rather than comparing raw strings or merely stripping `[bot]`.
  A raw string comparison (`c_login != login` or `c_login.lower().replace("[bot]", "") != login_lower`) drops Copilot inline comments because `"copilot"` does not equal `"copilot-pull-request-reviewer"`, failing to block merge on live inline bot findings ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318), [PR #4319](https://github.com/Morrison-Lab/ai-config/pull/4319)).
  Furthermore, test fixtures that mock inline comments must test authentic REST logins (`'Copilot'`) rather than GraphQL review logins (`'copilot-pull-request-reviewer'`);
  using the review login in inline-comment test fixtures masks surface mismatches.
  - **Do:** normalize bot logins across surfaces before comparing review authors to inline comment authors.
  - **Do:** use authentic REST logins (`'Copilot'`) in inline-comment test fixtures and unit tests.
  - **Don't:** compare raw login strings or rely only on `.replace("[bot]", "")` when correlating inline comments with reviews.
  - **Don't:** write test fixtures using the review login (`'copilot-pull-request-reviewer'`) for inline comments, which masks surface mismatches.
- **An empty BALANCED "Needs a closer look" review is non-blocking.
  The identical review at LITE effort still blocks.**
  The `ccr-overview-v2` heading `Needs a closer look` is Copilot flagging a large or ambiguous diff for a human's own judgment, not stating a finding.
  When it carries `**Review effort:** Balanced`, `**Findings:** None`, no "Open (N)" details block, and no "Previously missed" item, there is no finding behind it at all --- `scripts/check-pr-fully-clean.py`'s `copilot_verdict()` used to treat ANY `Needs a closer look` occurrence as `not-clean` unconditionally, so this exact shape blocked a merge with nothing to address ([Lacaedemon/sparta#1638](https://github.com/Lacaedemon/sparta/pull/1638), [review 5316721676](https://github.com/Lacaedemon/sparta/pull/1638#pullrequestreview-5316721676), `b36fe3bb`, 2026-09-25T10:42:37Z).
  Fixed in [ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004): the carve-out reads the body as NO VERDICT (`""`), never as `clean` --- it must not count toward a clean-review quorum, and it must not supersede an earlier not-clean Copilot verdict from an earlier round.
  `Changes recommended` stays unconditionally blocking regardless of effort or Findings count.
  Only `Needs a closer look` gets the carve-out.
  By 2026-12-01 Copilot posts a marker-first body instead: no `## Copilot review overview` heading, `**No open issues**` for the count, and `<sub>Review effort: Balanced</sub>` for the effort ([ai-config#6275](https://github.com/Morrison-Lab/ai-config/issues/6275), seen on every empty round of [ai-config#6266](https://github.com/Morrison-Lab/ai-config/pull/6266) and [ai-config#6277](https://github.com/Morrison-Lab/ai-config/pull/6277)).
  The checker reads that shape in `copilot_is_empty_balanced_closer_look_marker_first()` (`scripts/lib/copilot_marker_first.py`), and the merge hook matches it with a second whole-body template, `COPILOT_EMPTY_BALANCED_MARKER_FIRST_TEMPLATE`.
  A marker-first round carrying a `previously missed issues` section stays not-clean in both.
  - **Do:** when Copilot changes its overview format, run the checker over the real bodies on the PR it blocked, and add a carve-out for the new field spellings.
  - **Don't:** loosen the old template to accept a missing field.
    Add the new shape beside it.
  A `Lite` review carrying the identical `Findings: None` still blocks: `Needs a closer look` at Lite effort is Copilot declining to do a Balanced pass on a diff it judged too large, so it says nothing about the diff's actual content.
  A live re-check on the same merged PR after the fix landed: with an EARLIER `Needs a closer look` review (2026-09-25T09:44:20Z, same PR) that DOES carry a genuine `Previously missed (1)` item, `check-pr-fully-clean.py` correctly reports THAT round as the latest not-clean Copilot verdict, and the later empty-Balanced round at 10:42:37Z is silently skipped rather than reported at all --- confirming the carve-out discriminates a real finding from an empty flag-for-review even between two rounds of the same reviewer on the same PR.
  Applies to EVERY agent's merge gate, not just `check-pr-fully-clean.py` (AGENTS.md's "Generalize instructions to every AI agent by default").
  Antigravity's own, independent Copilot classifier in `plugins/ai-config/enforce-mwc-review-gate.py` (`latest_bot_review_states()`, consumed by its `deny()` path) never calls `check-pr-fully-clean.py`, so it needed its own carve-out rather than inheriting one.
  `copilot_is_empty_balanced_closer_look()` there went through THREE successive heuristic designs, and a fresh adversarial probe defeated each one in turn.
  The first read the heading/effort/findings patterns anywhere in the raw body, and was defeated by the shape stated only inside an HTML comment or a collapsed `<details>` section.
  The second required those patterns to be LIVE (comment/`<details>`-stripped text), and was defeated by a live heading BEFORE the v2 overview marker combining with an unrelated, heading-less Balanced/None block AFTER it, since nothing required the two to belong to the same overview.
  The third scoped the live check to the block after one confirmed-live marker, and was defeated by a bare marker with no `## Copilot review overview` line at all, by the marker (or the effort/findings lines) sitting inside a fenced code block or an inline code span, and by CRLF line endings.
  Each fix closed exactly the probe that found it and left the next one open, because a heuristic enumerates ways a shape can be EXCLUDED and a reviewer only has to find one exclusion it missed.
  Fixed (so far) by inverting the approach entirely: `copilot_is_empty_balanced_closer_look()` now normalizes line endings and strips trailing whitespace per line, then runs ONE `re.fullmatch` of the WHOLE body against a strict template.
  That template is: the exact marker line, blank lines, the exact `## Copilot review overview` line, blank lines, a `###` heading line for `Needs a closer look` (an emoji or other non-letter prefix allowed, nothing else), blank lines, EXACTLY ONE prose paragraph, blank lines, the exact `**Review effort:** Balanced` line immediately followed by the exact `**Findings:** None` line, and optional trailing blank lines, with NOTHING else anywhere.
  A template enumerates the single shape the carve-out APPLIES to instead of the ways a body can be excluded from it, so it fails closed on any character this function does not explicitly expect -- a details block, a code fence, an extra section, a second marker -- rather than only on the specific deviations a probe has already tried.
  This is STRICTER than `check-pr-fully-clean.py`'s own carve-out on purpose: a real empty-Balanced review that also lists resolved items in a trailing `<details>` (a legitimate, common shape once a PR has had a prior round) stays NOT_CLEAN in this gate even though the more sophisticated checker would correctly read it as no verdict, which is the safe direction for a second, independent, coarser classifier to err in.
  The template alone was STILL not the whole fix: its prose-paragraph rule only forbade a line's OWN FIRST character from being `#`, `*`, `<`, a backtick, or `~`, so plain prose reading "Previously missed items were checked and none remain outstanding." or "See the Open (1) section" -- nothing forbidden at the START of the line -- matched the template outright, and a `<strong>Open (1)</strong>` sitting MID-SENTENCE inside an otherwise ordinary-looking prose line did too, since only the line's first character was ever checked.
  Fixed two ways at once: the prose-line pattern now forbids a `<` ANYWHERE in the line, not just as its first character (and, as shipped, a `*` anywhere too -- ``_COPILOT_TEMPLATE_PROSE_LINE = r"(?![ \t]*[#`~])[^\n<*]+"``, `plugins/ai-config/enforce-mwc-review-gate.py:464`, so a stray `**field:**`-looking fragment mid-sentence cannot hide as prose either), and two raw-body guards -- a case-insensitive `previously missed`, and `Open (` followed by digits and `)` with whitespace tolerated inside the parens (`COPILOT_OPEN_COUNT = re.compile(r"Open[ \t]*\([ \t]*[0-9]+[ \t]*\)", re.IGNORECASE)`, same file:493, e.g. `Open ( 1 )`) -- are checked ALONGSIDE the fullmatch and fail the carve-out closed regardless of where in the body either phrase appears, mirroring `check-pr-fully-clean.py`'s own `COPILOT_PREVIOUSLY_MISSED`/`COPILOT_OPEN_ITEMS_HEADING` guards but broader (no `<strong>` wrapping required, since the bare phrase in plain prose is just as real a finding).
  Four more gaps surfaced in [ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008)'s own review rounds (a Claude re-review plus Copilot's own automated review of the #4004 PR, reviewing the carve-out that reviews Copilot):
  1. `scripts/lib/copilot_overview.py`'s `copilot_v2_block_review_efforts()` did not exclude an HTML-comment-hidden `**Review effort:**` line the way its sibling `_copilot_v2_findings_count` excludes a comment-hidden `**Findings:**` line, so a body with NO live effort statement anywhere -- only one hidden inside a comment -- still read as consistently Balanced;
     it also silently dropped a second, EMPTY live effort line via `if rest`, instead of keeping it as an invalid value that breaks the "every live line reads Balanced" equality check.
     Both are now handled: comment-hidden matches are excluded via `_position_in_spans` against `_find_html_comment_spans`, and every live value (including an empty one) is kept in the returned list.
  2. `scripts/check-pr-fully-clean.py`'s `_copilot_is_empty_balanced_closer_look()` returned before ever reaching a `COPILOT_SUPPRESSED_BLOCK` veto of its own, so a Balanced closer-look body with `Findings: None` and a genuine `Suppressed comments` block carrying a real finding (one naming neither "Previously missed" nor an "Open (N)" listing) read as no verdict instead of not-clean.
     `COPILOT_SUPPRESSED_BLOCK.search(scan)` is now checked alongside the other two body-wide guards.
  3. The Antigravity gate's own `_COPILOT_TEMPLATE_PROSE_LINE` lookahead only inspected a line's own FIRST character, so a fence or heading indented by leading spaces (e.g. three spaces then a code fence, or three spaces then `###...`) still matched as ordinary prose -- the lookahead now rejects any run of leading spaces/tabs immediately before `#`, a backtick, or `~`, not just the character in the line's own first position.
  4. `latest_bot_review_states()`'s carve-out relied only on the overview body's own `**Findings:** None` line, never checking whether a separate inline review comment/thread from that same bot was still live on the current head -- `fetch_pr_data()` now also fetches the PR's inline review comments (`pulls/{n}/comments`, a different REST endpoint from the issue-comments fetch), and the carve-out is gated on finding none tied to the current head (`commit_id`/`original_commit_id` matching `headRefOid`) from the same bot login.
  5. When a bot reviewer evaluated the current HEAD commit with the empty-Balanced shape and has no live inline review comments on that head, it clears any standing not-clean state set by an earlier round ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318)) --- preserving the prior round's `NOT_CLEAN` across commits even after the bot reviewed the new head with zero findings created an unresolvable merge deadlock, because GitHub API rejects bot review dismissals with HTTP 422 (`Can not dismiss a commented pull request review`).
  6. Copilot logins vary across GitHub API surfaces: REST reviews (`pulls/{n}/reviews`) report `user.login: "copilot-pull-request-reviewer[bot]"`, GraphQL reviews (`gh pr view --json reviews`) report `author.login: "copilot-pull-request-reviewer"` (no `[bot]` suffix), and REST inline comments (`pulls/{n}/comments`) report `user.login: "Copilot"` ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318), [PR #4319](https://github.com/Morrison-Lab/ai-config/pull/4319)).
     Correlating inline comments with review items (such as `_has_live_inline_bot_item` in `plugins/ai-config/enforce-mwc-review-gate.py` and `scripts/check-pr-fully-clean.py`) must normalize logins across both surfaces rather than comparing raw strings or merely stripping `[bot]`, which previously failed because `"copilot"` != `"copilot-pull-request-reviewer"`.
     Test fixtures verifying inline comments must test authentic REST logins (`'Copilot'`) rather than GraphQL review logins to avoid masking surface mismatches.
  7. Fail-closed error handling and cross-surface coverage parity for lazy review comment checks ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318), [PR #4319](https://github.com/Morrison-Lab/ai-config/pull/4319)).
     When checking whether an empty Balanced review on HEAD clears a standing not-clean state, verifying the absence of live inline comments calls a lazy fetcher (`PullRequest.get_review_comments()`).
     If the fetcher fails (network error, rate limit, or unmapped payload key in `--from-json`), the checker must fail closed (preserve standing not-clean state, output a `NOTE:` explaining why) rather than crashing the script with an unhandled exception.
     Furthermore, remote session evaluation tools (`PayloadFetcher._api()` and `build-pr-payload.py`) must maintain endpoint parity: adding calls to `/pulls/{n}/comments` in `pull_request.py` requires mapping `/pulls/{n}/comments` to `review_comments`/`pr.reviewComments` in `PayloadFetcher` and populating them in `build-pr-payload.py` so `--from-json` sessions don't raise unmapped `PayloadError`s.
  8. Unavailable/quota-exhausted reviewer notices and merge-gate parity ([ai-config#4329](https://github.com/Morrison-Lab/ai-config/issues/4329), [PR #4331](https://github.com/Morrison-Lab/ai-config/pull/4331)).
     When a reviewer (such as Copilot) runs out of quota or suffers an outage, it posts an unavailable notice (`REVIEWER_UNAVAILABLE_MARKERS`).
     In `check-pr-fully-clean.py` and `enforce-mwc-review-gate.py`, such notices clear older `NOT_CLEAN` verdicts when dated strictly after that verdict, provided no live inline review comments from that bot remain on the current HEAD.
     An unavailable notice must never clear a formal `CHANGES_REQUESTED` state and must fail closed on missing/empty timestamps.
     Crucially, when duplicating logic between `scripts/check-pr-fully-clean.py` and `plugins/ai-config/enforce-mwc-review-gate.py`, replicate the exact `REVIEW_BODY_MARKERS` tuple and pin parity with an automated test suite (`UnavailableNoticeParityTests`) so that self-reviews quoting outage notices are never misclassified as outage notices.
  Tested in `scripts/test_enforce_mwc_review_gate.py` and `scripts/test_check_pr_fully_clean.py` against the real, verbatim body of [Lacaedemon/sparta#1638](https://github.com/Lacaedemon/sparta/pull/1638)'s [review 5316721676](https://github.com/Lacaedemon/sparta/pull/1638#pullrequestreview-5316721676) (and the same body under CRLF), which the template must always match, alongside every adversarial probe that defeated an earlier design, a harmless trailing "Resolved since last review" block that the template still refuses, and -- separately from that trailing-content case -- `Previously missed`/`Open (N)` stated INSIDE the one permitted prose paragraph, with and without `<strong>` markup.
  - **Do:** read an empty `Needs a closer look` review at Balanced effort (no Open/Previously-missed anywhere in the body, Findings: None) as no verdict, and rely on the other reviewers rather than treating it as a blocker to ARD.
  - **Do:** clear standing bot not-clean state when an empty Balanced review evaluates the current HEAD commit with no live inline comments on that head, so an addressed prior round does not deadlock merge ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318)).
  - **Do:** recognize reviewer unavailable/quota-exhausted notices to clear standing not-clean state when no live inline comments remain on HEAD, preventing permanent deadlock when bots run out of quota ([ai-config#4329](https://github.com/Morrison-Lab/ai-config/issues/4329), [PR #4331](https://github.com/Morrison-Lab/ai-config/pull/4331)).
  - **Do:** pin reviewer-outage notice logic in `enforce-mwc-review-gate.py` against `check-pr-fully-clean.py` via dedicated parity tests (`UnavailableNoticeParityTests`) to prevent guard drift ([ai-config#4329](https://github.com/Morrison-Lab/ai-config/issues/4329), [PR #4331](https://github.com/Morrison-Lab/ai-config/pull/4331)).
  - **Do:** normalize bot logins across surfaces (`'Copilot'` on inline comments, `'copilot-pull-request-reviewer'` on GraphQL reviews) before correlating inline comments with review objects ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318), [PR #4319](https://github.com/Morrison-Lab/ai-config/pull/4319)).
  - **Do:** author inline-comment test fixtures with authentic REST logins (`'Copilot'`) to avoid masking cross-surface login mismatches in unit tests.
  - **Do:** fail closed gracefully with an informational `NOTE:` if lazy fetches for inline comments raise an exception, preserving standing not-clean state without aborting the check ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318), [PR #4319](https://github.com/Morrison-Lab/ai-config/pull/4319)).
  - **Do:** maintain API endpoint parity across `pull_request.py`, `payload_fetcher.py`, and `build-pr-payload.py` whenever introducing new REST or GraphQL calls.
  - **Do:** keep treating the identical shape at Lite effort, or one carrying an "Open (N)" listing or a "Previously missed" item -- whether in a trailing block or stated in plain prose -- as a real not-clean verdict, in every classifier in this repo.
  - **Do:** give every independent Copilot-body classifier in this repo (currently `scripts/check-pr-fully-clean.py` and `plugins/ai-config/enforce-mwc-review-gate.py`) the same carve-out, since neither imports the other's logic.
  - **Do:** when a second, independent classifier re-derives a structural check that another tool already gets right through careful block-and-citation parsing, reach for a strict whole-body template over a growing sequence of heuristic patches -- a template's failure mode (denying a shape it should have allowed) is the safe direction, and a heuristic's failure mode (allowing a shape it should have denied) is not.
  - **Do:** check a structural template's own character-class exclusions for whether they apply to a whole line or only to its first character -- a first-character-only check reads as complete while leaving every later character in the line unchecked, which is exactly where a real finding's own vocabulary can hide.
  - **Don't:** treat "the fullmatch now covers the structural shape" as proof it covers every VOCABULARY-level finding too -- a template that accepts a wide-open prose paragraph still needs its own content-level guards for phrases a structural check cannot see.
  - **Don't:** let an empty Balanced "Needs a closer look" round count toward a clean-review quorum.
  - **Don't:** let an empty Balanced review on an *older* commit clear a standing not-clean verdict from an earlier round, or let it clear one when live inline comments remain on HEAD ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318)).
  - **Don't:** allow an unavailable notice to clear a formal `CHANGES_REQUESTED` review state, clear a timestamped review with an untimestamped notice, or clear a review sharing the identical timestamp (strict `>` required) ([ai-config#4329](https://github.com/Morrison-Lab/ai-config/issues/4329), [PR #4331](https://github.com/Morrison-Lab/ai-config/pull/4331)).
  - **Don't:** compare raw login strings across different API surfaces or use review-level logins in inline comment mocks.
  - **Don't:** let lazy fetch exceptions crash the checker or crash `--from-json` runs through missing payload mappings.
  - **Don't:** assume fixing one classifier (e.g. `check-pr-fully-clean.py`) reaches a sibling classifier that reads the same review body independently.
  - **Don't:** treat a third or fourth heuristic refinement of the same structural check as progress once two in a row have already been defeated by fresh probes -- that recurrence is the signal to change the approach's SHAPE, not to patch it again.
  (Directive from the user, 2026-09-25: "you can ignore empty 'balanced' copilot reviews like [Lacaedemon/sparta#1638#pullrequestreview-5316721676](https://github.com/Lacaedemon/sparta/pull/1638#pullrequestreview-5316721676)".
  Tracked as [ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004), refined under [ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318).)
- **`reviewRequests` is uninformative for Copilot in-flight status.**
  Check runs and review bodies govern instead.
  As measured in `memories/gh-cli.md`, `gh pr view --json reviewRequests` and REST `requested_reviewers`
  clear within moments of a request landing, even while Copilot is actively running or queued to review (as occurred in #3469).
  While `reviewRequests` catches pending requests when present (e.g. human reviewers), detecting Copilot in flight requires:
  1. Checking for queued or in-progress check runs (e.g. `copilot-pull-request-reviewer`)
     via the commit check-runs REST endpoint (`commits/<sha>/check-runs`),
     since GitHub GraphQL `statusCheckRollup` drops `copilot-pull-request-reviewer`
     (ai-config#3570, `fully-clean.cases.md:79`).
  2. Preserving prior `NOT_CLEAN` verdicts across pushes until a new clean review is posted on HEAD.
  - **Do:** check check-run status via the commit check-runs REST endpoint and poll `reviews[]` rather than relying on `reviewRequests` to know if Copilot is in flight.
  - **Don't:** treat an empty `reviewRequests` response as proof that Copilot has completed its review.

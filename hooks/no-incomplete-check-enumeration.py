#!/usr/bin/env python3
"""Stop-hook guard: catch declaring a PR clean on a short check list alone.

`gh pr checks` does not enumerate every check run on a head. Measured
2026-08-19 on ucdavis/bcs#651 at a5f4f3f2: it printed 21 rows, all passing,
while `commits/<sha>/check-runs` returned 24 runs, one of them a `failure`
(`review / antigravity-review`). The PR was reported fully clean on the
strength of the shorter list.

GraphQL `statusCheckRollup` is a different short surface, not a second
measurement of that omission. On Morrison-Lab/ai-config#2277 (2026-08-26)
the rollup matched the endpoint (8==8); the false Ready-for-merge claim
failed because the complete instrument (`check-pr-fully-clean.py`) exited 1
for missing automated review. The hook still treats the rollup as a partial
reading: a terminal clean claim needs the complete instrument, not any short
CI list that happens to look green.

That omission (for `gh pr checks`) is invisible by construction. A short list
and a clean list are the same observable -- there is no gap in the output, no
warning, and the counts look healthy. So the reader cannot tell a complete
enumeration from an incomplete one, and neither can the author, which is why
this is a hook rather than a rule to remember.

It is distinct from its sibling `no-stale-pr-status.py`, which asks whether a
reading is CURRENT. A reading can be perfectly current and still incomplete;
that hook's RX_QUERY accepts `gh pr checks` / `statusCheckRollup` as a fresh
reading, correctly for staleness and insufficiently for a terminal claim.
This one asks whether the reading could authorize the claim.

The original condition, decidable from the transcript:

    message declares the PR clean (original vocabulary: "fully clean",
        "ready to/for merge", "safe to merge", "nothing failing/red",
        "all/every checks green")
    AND a partial reading (`gh pr checks` or `statusCheckRollup`) appears
    AND no complete enumeration appears after the last push

where a complete read is `check-pr-fully-clean.py` (exit status + finding
bullets). A paginated `commits/<sha>/check-runs` read covers the check-run
half only and does not authorize "fully clean" / "ready to merge".

SUBJECT -- the read's argument, measured 2026-09-17, ai-config#3485
-------------------------------------------------------------------------------
`RX_COMPLETE` matches the call's SHAPE and never its ARGUMENT, so a complete
read of one PR discharged a terminal claim about another:

    python3 scripts/check-pr-fully-clean.py 50 -R owner/repo
    -> "#100 is fully clean."

`last_complete` was set, the discharge held, and nothing had been verified
about #100. The evidence is the right KIND and about the wrong THING, which
is why no other guard here sees it: the instrument ran, it exited cleanly,
and its output says nothing whatever about the PR being claimed.

It happened for real on Morrison-Lab/ai-config the same day. One PR was
scored, five were reported as sharing its blocker; rescoring each separately
showed two different blockers, and two of the five were failing on a verdict
two days older than their own head.

A read now contributes coverage only for the PRs its own argv names, and only
when it postdates the push or subagent report it would have to follow. A
claim naming a PR no fresh read covers earns a WARN.

It never BLOCKS, and it fails open when the argument cannot be recovered at
all. #3485 warns specifically against fixing this by tightening: a guard that
reads every unparsed argument as a mismatch fires on every session whose
extraction misses, which is how this hook got silenced once already.

Closed in ai-config#3761: `_find_all_claims` iterates all declare-phrases and
anchored merge-ready matches across the message, evaluating coverage per hit
and warning on the union of uncovered PRs rather than stopping at the first.

EXTENSION -- two gaps measured 2026-09-09, written up in ai-config#3472
-------------------------------------------------------------------------------
A session dispatched sidecar subagents to open PRs. One subagent's own
report read "status: CLEAN / MERGEABLE, CI green, @claude review verdict
CLEAN"; the conducting session relayed that as "fully clean: CI green,
@claude verdict CLEAN, no open threads" to the user -- without itself
running any instrument, partial or complete. `check-pr-fully-clean.py`
exited 1: a verdict-bearing review had landed AFTER the subagent's report.
That false claim was made in chat on Morrison-Lab/ai-config#3468 -- the
subject PR where it happened, not a write-up of it; #3468's own thread
never discusses PR-readiness claims.
A second PR was reported "green, awaiting your merge" four times across
separate messages; the instrument found no automated review had EVER run on
it (only Copilot quota-exhaustion notices, which are not reviews). That
claim was made in chat on d-morrison/macros#87 -- again the subject PR
where it happened, not a write-up; #87's own body is a LaTeX `\v` bug fix
and never mentions PR-readiness claims either. ai-config#3472 is the
write-up covering both.

Two distinct misses, both folded into this hook rather than split into a
sibling, because both are instances of the same underlying question this
file already asks -- "could the reading in this transcript authorize the
claim?" -- just answered over a wider evidence set:

  (a) VOCABULARY: "green, awaiting your merge" asserts the identical
      terminal fact as "ready to merge" (nothing more to check, go ahead
      and merge) but used none of RX_DECLARE's original phrases, so it
      tripped nothing. RX_DECLARE_MERGE_READY covers this family.

  (b) EVIDENCE SOURCE: a dispatched subagent's report is a CLAIM, not an
      instrument reading, and it is stale by construction -- the agent
      stops, then reviews and checks keep landing. The original condition
      required a *partial* reading (`gh pr checks` etc.) to even consider
      firing; relaying a subagent's report with NO reading of any kind by
      the conducting session tripped nothing at all. `last_subagent` tracks
      the most recent point a dispatched Agent/Task call's result landed in
      THIS transcript (via tool_use_id correlation, the same technique
      `remind-brief-premises.py` uses to attribute a value to a session's
      own agent calls); a complete read is now required after that point
      too, not just after the last push.

      Scoped to the CLAIM's own evidence, not the whole transcript: a
      subagent report counts as involved only if it landed after the CI
      reading in play (`last_partial`) or its own target PR matches the PR
      named in the claim (`_relevant_last_subagent`). An adversarial review
      of an earlier draft reproduced a regression where this was scoped
      globally instead -- a totally unrelated `Agent` dispatch anywhere
      earlier in the session flipped the original BLOCK case to a WARN,
      which would have silently disarmed the hook's core protection for
      most real sessions, since this corpus pushes routine subagent
      dispatch.

Both extensions WARN (`systemMessage`) rather than BLOCK. The original,
narrowly-scoped condition -- original vocabulary, a partial CI reading in
play, no subagent involved -- keeps blocking exactly as before (same cases,
same verdicts; see test file). Warning rather than blocking for the wider
evidence set follows the standing instruction for this rule: prefer warning
where the vocabulary or evidence is more heterogeneous than the original
"fully clean" family, and a subagent's report is common and not
automatically suspect -- it is the *lack of a fresh instrument reading after
it* that is the problem, and that is a softer, more inferential signal than
"you quoted `gh pr checks` and then said fully clean."

CI REVIEWER AND REVIEW VERDICTS -- ai-config#4468 (2026-10-10, wai#274, psc#11)
-------------------------------------------------------------------------------
When `ai-config` is loaded as a plugin inside a CI review runner
(`claude-code-review.yml` in GitHub Actions), the PR reviewer evaluates the
diff and posts a review comment (concluding with a verdict heading such as
`### Verdict\n**Ready for merge**` or `<!-- review-data: ... "verdict": "CLEAN" -->`).
The reviewer does not push, does not merge, and cannot run
`check-pr-fully-clean.py` (which is absent from consumer repos, while `gh api`
is denied to the review token). Firing on a review-only CI session created an
inescapable deadlock: the reviewer withheld CLEAN until every check was green,
and the last check (`claude-review / require-clean-verdict`) stayed red until
the reviewer said CLEAN.

A code review verdict is an evaluation of the diff's content, not a terminal
claim that CI check runs are fully enumerated. A claim phrase located within a
review verdict heading or structured review block (`_is_review_verdict`)
evaluates the diff rather than CI check status and is excluded from claim
evaluation. A blanket environment exemption based on `GITHUB_ACTIONS`/`CI` was
considered and rejected (ai-config#4481 review finding): it would silence the
guard for the interactive `@claude` bot (`claude-bot.yml`) before its first push
in a session. Anchoring on the review verdict content structure directly
resolves the deadlock for review jobs while preserving the guard for interactive
bots.

Deliberately narrow on the assertion side either way. A progress report --
"13 pass, 5 pending" -- is honest and must not trip this; only a terminal
claim does.

Fails OPEN on any parse trouble, and fires at most once per distinct message,
so it cannot wedge a session.

transcript-shapes-skip: post_message -- no-unchecked-status-claim-in-post.py
runs this hook on a post before it is sent (ai-config#4830)
"""
import hashlib
import json
import os
import re
import sys
import tempfile

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
from review_verdict import is_review_verdict  # noqa: E402
from sibling import load_sibling  # noqa: E402

# "#5 is not fully clean" and "I said #5 was fully clean; I never ran the
# checker" are the honest reports this guard asks for (ai-config#3053). The
# sibling already reads both, so the two guards cannot disagree about them.
_nsp = load_sibling(__file__, "no-stale-pr-status.py")
_is_negated = getattr(_nsp, "_is_negated", lambda text, hit: False)

# Terminal claims only. "N pass, M pending" is a progress report and is fine.
# UNCHANGED from the original hook -- this is the vocabulary the BLOCK path
# still keys on; see RX_DECLARE_MERGE_READY below for the newer, WARN-only
# vocabulary added 2026-09-09.
RX_DECLARE = re.compile(
    r"\bfully clean\b|"
    r"\bready (to|for) merge\b|"
    r"\bready for you to merge\b|"
    r"\bsafe to merge\b|"
    r"\bnothing (is )?(failing|red)\b|"
    r"\b(all|every) checks? (are |is )?green\b",
    re.I,
)

# Merge-readiness vocabulary that asserts the same terminal fact -- "nothing
# left to check, go ahead and merge" -- without using RX_DECLARE's original
# words. Measured 2026-09-09 (write-up: ai-config#3472; the claim itself was
# made in chat on d-morrison/macros#87, not a write-up): "green, awaiting
# your merge" was repeated across four separate messages and tripped
# nothing. Matched separately from RX_DECLARE because a claim resting on
# THIS vocabulary only ever WARNS below, never blocks.
RX_DECLARE_MERGE_READY = re.compile(
    r"\bawaiting (your )?merge\b|"
    r"\bgood to merge\b|"
    r"\bgood for you to merge\b|"
    r"\bjust needs (your )?merge\b|"
    r"\bneeds (only )?your merge\b|"
    r"\byour call to merge\b|"
    r"\bup to you to merge\b",
    re.I,
)

# RX_DECLARE_MERGE_READY has no PR/git anchoring of its own, so a plain
# data-frame merge ("the covariates are good to merge with the outcome
# table") shares its vocabulary without naming a PR at all -- a real risk
# in a statistics repo. Require a nearby `#N` or `!N` reference or a PR/branch
# token before treating a match as a merge-readiness claim.
RX_PR_ANCHOR = re.compile(
    r"#\d{1,6}\b|(?<!!)!\d{1,6}\b|\b(?:pull|merge) requests?\b|\bPRs?\b|\bbranch(es)?\b",
    re.I,
)
_ANCHOR_WINDOW = 80


def _anchored_merge_ready_hits(text):
    """Yield all RX_DECLARE_MERGE_READY matches that have a PR/git
    anchor within _ANCHOR_WINDOW characters.
    """
    for m in RX_DECLARE_MERGE_READY.finditer(text):
        lo = max(0, m.start() - _ANCHOR_WINDOW)
        hi = m.end() + _ANCHOR_WINDOW
        if RX_PR_ANCHOR.search(text[lo:hi]):
            yield m


def _anchored_merge_ready(text):
    """Return the first RX_DECLARE_MERGE_READY match that has a PR/git
    anchor within _ANCHOR_WINDOW characters, or None.
    """
    return next(_anchored_merge_ready_hits(text), None)


def _find_all_claims(text):
    """Return sorted list of all declare and anchored merge-ready claim matches.

    Each entry is a tuple: (match, is_core)
    """
    matches = []
    for m in RX_DECLARE.finditer(text):
        matches.append((m.start(), m, True))
    for m in _anchored_merge_ready_hits(text):
        matches.append((m.start(), m, False))
    matches.sort(key=lambda t: t[0])
    return [(m, is_core) for _, m, is_core in matches]


# Review verdict prefix patterns (ai-config#4468):
# A code review evaluates the PR diff. Review verdicts commonly conclude with
# `### Verdict\n**Ready for merge**`, `Verdict: Clean`, or
# `**Verdict**: Ready for merge`. These are diff evaluations, not claims
# that CI check runs are fully enumerated.
def _is_review_verdict(text, hit):
    """Return True if hit is a code review verdict on a diff rather than a
    merge-readiness claim about CI checks (ai-config#4468).
    """
    return is_review_verdict(text, hit.start(), hit.end())

# Incomplete instruments for a terminal clean claim.
# `gh pr checks` can omit runs (bcs#651); `statusCheckRollup` is a short
# rollup that is not the complete instrument (ai-config#2277). Paginated
# `commits/<sha>/check-runs` and MCP `get_check_runs` cover the check-run
# half only --- same demotion as in RX_COMPLETE's docstring.
RX_PARTIAL = re.compile(
    r"gh\s+pr\s+checks|"
    # GitLab's short surfaces: one pipeline's jobs, never the review half.
    r"\bglab\s+(?:ci|pipe|pipeline)\s+(?:status|view|list|get)\b|"
    r"\bstatusCheckRollup\b|"
    r"commits/[0-9a-f]{7,40}/check-runs|"
    r"\bget_check_runs\b",
    re.I,
)

# Only the fully-clean script authorizes a terminal clean / ready-to-merge
# claim. A paginated check-runs read is the check half only (ai-config#2277).
# `check-mr-fully-clean.py` is the GitLab counterpart, run for an MR where
# `check-pr-fully-clean.py` is run for a PR (ai-config#4161).
RX_COMPLETE = re.compile(
    r"\bcheck-(?:pr|mr)-fully-clean\.py",
    re.I,
)

RX_PUSH = re.compile(r"git\s+push|create_or_update_file|push_files", re.I)

# The PR a complete instrument read was actually ABOUT.
#
# `RX_COMPLETE` matches the call's SHAPE and never its ARGUMENT, so a complete
# read of one PR silently discharged a terminal claim about another
# (ai-config#3485). This recovers the read's own subject.
#
# ONLY the first positional argument counts, taken immediately after the
# script name. A windowed scan for any bare integer nearby was tried first and
# is unsound in two ways a reviewer reproduced against real input: the script
# has a genuine `--quorum N` integer flag, so `--quorum 2` manufactured
# coverage for PR #2; and a window wide enough for the repo and a payload path
# also reaches past a shell `&&` into whatever the next command names, so a
# trailing `gh pr comment 3745` manufactured coverage for #3745. Both
# reproduced #3485's exact failure through the mechanism meant to close it.
#
# Anchoring to the first token cannot do either: a flag value is never first,
# and nothing after an `&&` is. It also cannot see `-R owner/repo 3760`, where
# the PR trails the flag -- that returns nothing, and returning nothing means
# falling back to the pre-#3485 behaviour rather than asserting a mismatch.
# The leading `\b` is what excludes a `test_check-pr-fully-clean.py` run, here
# as in `RX_COMPLETE`: `_` is a word character, so no boundary follows `test_`
# (ai-config#4184). The trailing lookahead excludes a path digit.
RX_COMPLETE_ARG = re.compile(
    r"\bcheck-(pr|mr)-fully-clean\.py[\s\"']+[#!]?(\d{1,6})(?![\w./-])",
    re.I,
)


def _mr_refs(number):
    """Both spellings of a GitLab MR: `!N`, and the `#N` some messages use."""
    return {"!" + number, "#" + number}


def _complete_refs(blob):
    """The PR or MR numbers a fully-clean checker invocation names.

    Returns a set of `#N` strings (and `!N` for an MR) so it compares
    directly against the references `_claim_window_refs` pulls out of the
    message, and an empty set when no positional argument is recoverable.
    """
    refs = set()
    for m in RX_COMPLETE_ARG.finditer(blob):
        is_mr = m.group(1).lower() == "mr"
        refs |= _mr_refs(m.group(2)) if is_mr else {"#" + m.group(2)}
    return refs


# A PR reference in the claim itself, so the warning can name it instead of
# saying "the PR" generically. First match wins; good enough for a hook that
# fails open on anything it cannot parse.
# `!N` is a GitLab MR, also after its project, as in `group/project!110`
# (ai-config#4180).
RX_PR_REF = re.compile(r"#\d{1,6}\b|(?<!!)!\d{1,6}\b")

# An issue a GitLab message names beside its MR ("!110 closes #12"). It is
# skipped only when a `!N` is there too, since on GitHub `#N` may be the PR.
RX_ISSUE_LEAD = re.compile(
    r"\b(?:clos(?:e|es|ed|ing)|fix(?:es|ed|ing)?|resolv(?:e|es|ed|ing)|issue)"
    r":?\s+$",
    re.I,
)

# Regexes to recover PR references from partial readings and pushes (ai-config#3838).
# Where a command or payload specifies a PR, associate the reading/push with that PR
# so an unrelated reading on PR B does not invalidate or block a clean claim on PR A.
RX_PARTIAL_GH_PR = re.compile(
    r"\bgh\s+pr\s+(?:checks|view)\b[^\n&|;]*?\b#?(\d{1,6})(?![\w./-])",
    re.I,
)
RX_PARTIAL_MCP = re.compile(
    r"[\"'](?:pull_?[nN]umber|pr|pullRequestNumber)[\"']\s*[:=]\s*#?(\d{1,6})\b",
    re.I,
)
RX_PARTIAL_MR = re.compile(
    r"\bglab\s+mr\s+\w+\s+!?(\d{1,6})(?![\w./-])|"
    r"/merge_requests/(\d{1,6})\b|"
    r"[\"']merge_request_iid[\"']\s*:\s*[\"']?(\d{1,6})\b",
    re.I,
)
RX_PULL_URL = re.compile(r"/pull/(\d{1,6})\b", re.I)
RX_GRAPHQL_PR = re.compile(r"pullRequest\s*\(\s*number\s*:\s*(\d{1,6})\b", re.I)

RX_PUSH_BRANCH = re.compile(
    r"\b(?:feat|fix|pr|branch|issue)[/-]#?(\d{1,6})(?![\w./-])",
    re.I,
)


def _hash_refs(blob):
    """The `#N` a command's text names.

    A `!N` is left out: in a commit message or an awk script it is plain text,
    and reading it as the subject would tie the command to another MR.
    """
    return {r for r in RX_PR_REF.findall(blob) if r.startswith("#")}


def _partial_refs(blob):
    """The PR numbers a partial CI reading names.

    Returns a set of `#N` strings, or an empty set if unrecoverable.
    """
    refs = _hash_refs(blob)
    for m in RX_PARTIAL_GH_PR.finditer(blob):
        refs.add("#" + m.group(1))
    for m in RX_PARTIAL_MCP.finditer(blob):
        refs.add("#" + m.group(1))
    for m in RX_PULL_URL.finditer(blob):
        refs.add("#" + m.group(1))
    for m in RX_GRAPHQL_PR.finditer(blob):
        refs.add("#" + m.group(1))
    for m in RX_PARTIAL_MR.finditer(blob):
        refs |= _mr_refs(next(g for g in m.groups() if g))
    return refs


def _push_refs(blob):
    """The PR numbers a push target branch or command names.

    Returns a set of `#N` strings, or an empty set if unrecoverable. A branch
    number stays `#N`, since `issue-12` names an issue rather than MR `!12`.
    """
    refs = _hash_refs(blob)
    for m in RX_PUSH_BRANCH.finditer(blob):
        refs.add("#" + m.group(1))
    return refs


def _relevant_last_event(events, claim_pr_refs):
    """Return the highest index among events relevant to claim_pr_refs.

    An event with recoverable `refs` matches if `claim_pr_refs` is empty (un-scoped
    claim) or if `refs & claim_pr_refs`.
    An event with empty `refs` (unrecoverable subject) is an un-scoped event,
    so it matches all claims as a safe fallback. So does an event that shares no
    reference form with the claim: on GitLab `#N` is an issue, as in a push whose
    commit message says "closes #12".
    """
    rel = -1
    claim_forms = {r[0] for r in claim_pr_refs}
    for idx, refs in events:
        if not refs:
            rel = max(rel, idx)
        elif claim_forms and not claim_forms & {r[0] for r in refs}:
            rel = max(rel, idx)
        elif not claim_pr_refs:
            rel = max(rel, idx)
        elif refs & claim_pr_refs:
            rel = max(rel, idx)
    return rel


# Tool names a subagent dispatch arrives under, for correlating a dispatch's
# `tool_use` id with the `tool_result` that later carries its report. Same
# set `remind-brief-premises.py` uses for the identical correlation.
AGENT_TOOLS = {"Agent", "Task", "agent", "task", "dispatch_agent", "run_agent"}


def scan(path):
    """Return (last_push, last_partial, last_complete, complete_events,
    subagent_events, partial_events, push_events, text).

    `complete_events` is a list of `(index, pr_refs)` for every complete
    instrument read, where `pr_refs` is the set of `#N` arguments that
    invocation actually named. `last_complete` records only THAT a
    complete read happened; it cannot say which PR was read, which is how
    a read of one PR came to discharge a claim about another
    (ai-config#3485).

    `subagent_events` is a list of `(index, pr_refs)` for every
    `tool_result` in THIS transcript whose `tool_use_id` belongs to a
    dispatched Agent/Task call -- i.e. every point a subagent's report
    landed. `pr_refs` is the set of `#N` references found in that
    dispatch's own input plus its report's content, so a later relevance
    check can tell which PR the subagent was actually working on.
    Relevance to a *specific* claim (in-window vs. matching target) is
    scored in `main()`, not here -- see the module docstring's EXTENSION
    section, finding (1) in ai-config#3472.

    `partial_events` and `push_events` track `(index, pr_refs)` for partial
    reads and pushes, so un-scoped global integers do not invalidate readings
    taken for a different PR (ai-config#3838).
    """
    last_push = last_partial = last_complete = -1
    agent_pr_refs = {}
    subagent_events = []
    complete_events = []
    partial_events = []
    push_events = []
    text = ""
    i = 0
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            i += 1
            try:
                m = json.loads(line)
            except Exception:
                continue
            role = m.get("type") or m.get("role")
            blocks = (m.get("message") or {}).get("content")
            if blocks is None:
                blocks = m.get("content") or []

            # Antigravity tool calls
            if m.get("type") in {"PLANNER_RESPONSE", "GENERIC"} or m.get("source") == "MODEL" or "tool_calls" in m:
                for tc in m.get("tool_calls") or []:
                    if isinstance(tc, dict):
                        blob = (tc.get("name") or "") + " " + json.dumps(tc.get("args") or tc.get("input") or {})
                        if RX_PUSH.search(blob):
                            last_push = i
                            push_events.append((i, _push_refs(blob)))
                        if RX_COMPLETE.search(blob):
                            last_complete = i
                            complete_events.append((i, _complete_refs(blob)))
                        elif RX_PARTIAL.search(blob):
                            last_partial = i
                            partial_events.append((i, _partial_refs(blob)))

            # Antigravity text content
            if m.get("type") == "PLANNER_RESPONSE":
                raw_content = m.get("content")
                if isinstance(raw_content, str) and raw_content.strip():
                    text = raw_content

            if isinstance(blocks, list):
                for b in blocks:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        bname = b.get("name") or ""
                        blob = bname + " " + json.dumps(b.get("input") or {})
                        if RX_PUSH.search(blob):
                            last_push = i
                            push_events.append((i, _push_refs(blob)))
                        if RX_COMPLETE.search(blob):
                            last_complete = i
                            complete_events.append((i, _complete_refs(blob)))
                        elif RX_PARTIAL.search(blob):
                            last_partial = i
                            partial_events.append((i, _partial_refs(blob)))
                        if bname in AGENT_TOOLS:
                            tid = b.get("id")
                            if tid:
                                agent_pr_refs[tid] = set(RX_PR_REF.findall(blob))
                    elif b.get("type") == "tool_result":
                        tid = b.get("tool_use_id") or b.get("id")
                        if tid and tid in agent_pr_refs:
                            content = b.get("content")
                            content_text = content if isinstance(content, str) else json.dumps(content or "")
                            pr_refs = agent_pr_refs[tid] | set(RX_PR_REF.findall(content_text))
                            subagent_events.append((i, pr_refs))
                    elif b.get("type") == "text" and role == "assistant":
                        if b.get("text", "").strip():
                            text = b["text"]
            elif isinstance(blocks, str) and role == "assistant" and blocks.strip():
                text = blocks
    return (last_push, last_partial, last_complete, complete_events,
            subagent_events, partial_events, push_events, text)


def already_fired(text):
    """Fire at most once per distinct message, so a block cannot wedge a session."""
    digest = hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()[:16]
    marker = os.path.join(tempfile.gettempdir(), "no-incomplete-check-enum-" + digest)
    if os.path.exists(marker):
        return True
    try:
        open(marker, "w", encoding="utf-8").close()
    except Exception:
        pass
    return False


# How far from the claim phrase a `#N` may sit and still be taken as its
# subject. Past this, the message is naming something else -- another PR, a
# closed duplicate, an issue -- and a guess is worse than saying nothing,
# because the label is carried into the remediation command the user runs.
_LABEL_WINDOW = 120


def _claim_ref_matches(text):
    """Every `#N` and `!N` match, less an issue number named beside an MR."""
    matches = list(RX_PR_REF.finditer(text))
    if not any(m.group(0).startswith("!") for m in matches):
        return matches
    return [m for m in matches
            if not RX_ISSUE_LEAD.search(text[max(0, m.start() - 20):m.start()])]


def _claim_window_refs(text, hit):
    """Every `#N` or `!N` near the claim phrase, in reading order.

    ONE windowed source of truth for what the claim is about, from which
    the two consumers take what each needs. They want different things,
    and rounds 7 and 8 of #3475 were the two ways of getting that wrong:

    - The LABEL wants exactly one, conservatively, since it is carried
      into the remediation command the user runs. Naming the wrong PR
      sends the instrument somewhere useless (round 5).
    - The MATCH wants all of them, permissively, since it only asks
      whether a subagent worked on something this claim is about. Too
      narrow and a genuinely relevant report stops matching, which
      silences the WARN entirely (round 8). Too wide -- the whole message
      -- and an unrelated subagent counts, which downgraded the canonical
      BLOCK case to a WARN (round 7).

    A shared window gives both what they need without letting them
    disagree about which references are in play at all.
    """
    if hit is None:
        return [m.group(0) for m in _claim_ref_matches(text)]
    pos = hit.start()
    end = hit.end()
    return [m.group(0) for m in _claim_ref_matches(text)
            if (m.end() <= pos and pos - m.end() <= _LABEL_WINDOW)
            or (m.start() >= end and m.start() - end <= _LABEL_WINDOW)]


def _pr_label(text, hit=None):
    """Name the PR the CLAIM is about, or decline to name one.

    Takes the nearest windowed reference, preferring one before the claim
    phrase since a claim's subject usually precedes it. Outside the window
    it returns the generic label: no heuristic over free text always picks
    right, and a confident wrong label is worse than an honest vague one,
    because the label is carried into the command the user then runs
    (#3475 rounds 5 and 6).
    """
    generic = "the PR you named"
    matches = _claim_ref_matches(text)
    if hit is None:
        return matches[0].group(0) if matches else generic
    pos = hit.start()
    before = [m for m in matches
              if m.end() <= pos and pos - m.end() <= _LABEL_WINDOW]
    if before:
        return before[-1].group(0)
    after = next((m for m in matches if m.start() >= pos), None)
    if after and after.start() - hit.end() <= _LABEL_WINDOW:
        return after.group(0)
    return generic


def _relevant_last_subagent(subagent_events, last_partial, claim_pr_refs):
    """Scope subagent involvement to THIS claim's own evidence chain
    (ai-config#3472, finding 1), rather than to the whole transcript.

    A subagent report counts as involved in the claim only if it sits in
    the relevant evidence window -- landed AFTER the CI reading in play
    (`last_partial`), i.e. after the point whose evidence the claim could
    be resting on -- or if its own target (the PR named in its dispatch or
    its report) matches the PR named in the claim. A totally unrelated
    earlier dispatch (different PR, before any CI reading was even taken)
    must not count: the reviewer reproduced that flipping the original
    BLOCK case to a WARN.

    Returns the highest transcript index of a relevant event, or -1.
    """
    relevant = -1
    timed = -1
    for idx, pr_refs in subagent_events:
        # A window exists only if there IS a CI reading to be after.
        # With `last_partial == -1`, `idx > -1` is true for EVERY
        # event, which re-admits the whole transcript through the
        # very branch that was scoped to stop it (#3475 finding 2).
        in_window = last_partial >= 0 and idx > last_partial
        matches_target = bool(claim_pr_refs) and bool(pr_refs & claim_pr_refs)
        if in_window:
            timed = max(timed, idx)
        if in_window or matches_target:
            relevant = max(relevant, idx)
    return relevant, timed


def _instrument_command(refs):
    """The command to run, by forge: `!N` is an MR, and `#N` may be either."""
    mr = ("    python3 scripts/check-mr-fully-clean.py <MR> "
          "-p <group/project>\n\n")
    if refs and all(r.startswith("!") for r in refs):
        return mr
    return ("    python3 scripts/check-pr-fully-clean.py <PR> "
            "-R <owner>/<repo>\n\n"
            "or, for a GitLab MR:\n\n" + mr)


def _format_coverage_warning(hit, read_prs, missing_prs):
    # An MR read is recorded under both spellings; name it once.
    read = ", ".join(sorted(
        r for r in read_prs if "!" + r[1:] not in read_prs or r[0] == "!"))
    missing = ", ".join(sorted(missing_prs))
    return (
        "Your message makes a terminal merge-readiness claim -- "
        f"\"{hit.group(0).strip()}\" -- and the only complete instrument read in this "
        f"transcript is of {read}. Nothing in this transcript names {missing}.\n\n"
        "A complete read is the right KIND of evidence about the "
        "wrong THING, which is why nothing else catches it: the "
        "instrument ran, it exited cleanly, and its output says "
        "nothing whatever about the other PRs. Measured 2026-09-17 on "
        "Morrison-Lab/ai-config: one PR was scored and five were "
        "reported as sharing its blocker; rescoring each separately "
        "showed two different blockers, and two of the five were "
        "failing on a verdict two days older than their own head.\n\n"
        "Score each PR the claim covers, and report each one from its "
        "own exit status:\n\n"
        f"{_instrument_command(missing_prs)}"
        "If you have not run it against a PR in this transcript, you "
        "have no evidence about that PR -- say so rather than "
        "extending a neighbour's reading to cover it."
    )


def _format_warn_claim(hit, is_core, pr_label, last_subagent, subagent_on_topic,
                       last_partial, last_push, last_complete):
    evidence = [
        (last_subagent, "subagent"),
        (last_partial, "partial"),
        (last_push, "push"),
        (last_complete, "complete"),
    ]
    newest = max(v for v, _ in evidence)
    kinds = {k for v, k in evidence if v == newest and v >= 0}

    reasons = []
    if "complete" in kinds:
        reasons.append(
            "A complete instrument read and the push (or subagent report) it "
            "would have to postdate are in the SAME turn, so the transcript "
            "cannot say which came first. Re-run the instrument in a turn of "
            "its own, so the reading is unambiguously the later one."
        )
    else:
        if "subagent" in kinds and not subagent_on_topic:
            reasons.append(
                "A dispatched subagent's report in this transcript concerns a PR "
                "mentioned alongside this claim. Whether it is what this claim "
                "rests on is not something the transcript settles -- but if it "
                "is, note that a subagent's report is a claim rather than an "
                "instrument, and it is stale by construction: the agent stops, "
                "and then reviews and checks keep landing."
            )
        elif "subagent" in kinds:
            reasons.append(
                "The most recent evidence in this transcript for that claim is a "
                "dispatched subagent's OWN report, not a reading you ran yourself. "
                "A subagent's report is a claim, not an instrument, and it is stale "
                "by construction: the agent stops, and then reviews and checks keep "
                "landing. Measured 2026-09-09 (write-up: ai-config#3472; the false "
                "claim itself was made in chat on Morrison-Lab/ai-config#3468, not a "
                "write-up): a subagent reported \"status: CLEAN / MERGEABLE\", and "
                "`check-pr-fully-clean.py` later exited 1 because a verdict-bearing "
                "review landed AFTER the subagent finished."
            )
        if "partial" in kinds:
            reasons.append(
                "The most recent reading in this transcript is a SHORT CI surface -- "
                "`gh pr checks`, `statusCheckRollup`, a paginated check-runs "
                "read. A short list and a clean list look identical, and none of "
                "them carries a review verdict at all, so none can authorize a "
                "terminal claim."
            )
        if "push" in kinds and last_complete >= 0:
            reasons.append(
                "A complete instrument read is in this transcript, but a "
                "`git push` landed after it, so it describes a head that is "
                "no longer this PR's. A verdict covers the commit it named; "
                "re-run the instrument against what you just pushed."
            )
        if "push" in kinds and last_complete < 0:
            reasons.append(
                "A `git push` is the newest thing in this transcript, and no "
                "complete instrument read appears anywhere in it -- only a "
                "short CI surface, which the push has now outdated as well. "
                "Run the instrument against the head you just pushed."
            )
    if not is_core:
        reasons.append(
            "This phrasing (\"awaiting merge\", \"good to merge\", \"just needs "
            "your merge\", ...) asserts the same terminal fact as \"ready to "
            "merge\" -- nothing left to check, go ahead -- without the vocabulary "
            "this guard originally keyed on. Measured 2026-09-09 (write-up: "
            "ai-config#3472; the claim itself was made in chat on "
            "d-morrison/macros#87, not a write-up): \"green, awaiting your "
            "merge\" was repeated across four separate messages, and "
            "`check-pr-fully-clean.py` found no automated review had ever run "
            "on the PR at all."
        )
    if not reasons:
        reasons.append(
            "No reading in this transcript postdates the evidence this claim "
            "rests on. Run the instrument and report from its exit status."
        )
    source_note = "\n\n".join(reasons)

    return (
        f"Your message makes a terminal merge-readiness claim about {pr_label} "
        f"-- \"{hit.group(0).strip()}\" -- with no fully-clean checker run "
        "in this transcript that postdates the most recent push or subagent "
        "report.\n\n"
        f"{source_note}\n\n"
        f"Before relaying this, run and read the instrument yourself:\n\n"
        f"{_instrument_command([pr_label])}"
        "reading its EXIT STATUS: 0 clean, 1 a verdict of not-clean (confirm "
        "the output has `  - ` finding bullets, since an unhandled exception "
        "also exits 1), anything else the check having failed to answer.\n\n"
        "If this is a progress report rather than a terminal claim, say the "
        "counts without the merge-readiness phrasing -- \"13 pass, 5 pending\" "
        "trips nothing."
    )


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path") or ""
        (last_push, last_partial, last_complete, complete_events,
         subagent_events, partial_events, push_events, text) = scan(path)
    except Exception:
        return 0  # fail open

    if not text:
        return 0

    all_claims = [
        (hit, is_core) for hit, is_core in _find_all_claims(text)
        if not _is_review_verdict(text, hit) and not _is_negated(text, hit)
    ]
    if not all_claims:
        return 0

    # Evaluate each claim in the message.
    # A message may make multiple claims (e.g. multi-PR status recap);
    # iterate all hits rather than resolving only the first (ai-config#3761).
    block_claims = []
    coverage_warnings = []
    warn_claims = []

    for hit, is_core in all_claims:
        pr_label = _pr_label(text, hit)
        claim_pr_refs = {r for r in _claim_window_refs(text, hit)}
        rel_last_partial = _relevant_last_event(partial_events, claim_pr_refs)
        rel_last_push = _relevant_last_event(push_events, claim_pr_refs)
        rel_last_complete = _relevant_last_event(complete_events, claim_pr_refs)
        last_subagent, subagent_timed = _relevant_last_subagent(
            subagent_events, rel_last_partial, claim_pr_refs)
        subagent_on_topic = any(
            idx == last_subagent and pr_label in refs
            for idx, refs in subagent_events)
        reading_needed_since = max(rel_last_push, last_subagent)

        fresh_complete_refs = set()
        for idx, refs in complete_events:
            if idx > reading_needed_since:
                fresh_complete_refs |= refs

        uncovered = sorted(r for r in claim_pr_refs if r not in fresh_complete_refs)
        if last_complete > reading_needed_since:
            # Fail open when the read's subject could not be recovered at all --
            # an MCP-shaped call, a wrapper script, a number the lookarounds
            # rightly refused (#3485).
            if not fresh_complete_refs:
                continue
            if uncovered:
                coverage_warnings.append((hit, pr_label, fresh_complete_refs, uncovered))
        else:
            w_push = rel_last_push if rel_last_push >= 0 else (last_push if not claim_pr_refs else -1)
            w_partial = rel_last_partial if rel_last_partial >= 0 else (last_partial if not claim_pr_refs else -1)
            w_complete = rel_last_complete if rel_last_complete >= 0 else (last_complete if not claim_pr_refs else -1)
            is_original_ci_case = (
                bool(is_core) and subagent_timed < 0 and rel_last_partial >= 0)
            if is_original_ci_case:
                block_claims.append((hit, pr_label))
            elif w_partial >= 0 or last_subagent >= 0:
                warn_claims.append((hit, is_core, pr_label, last_subagent, subagent_on_topic,
                                    w_partial, w_push, w_complete))

    # Priority 1: Canonical BLOCK. If any claim in the message is backed only
    # by a short CI surface without a subagent or complete read, block.
    if block_claims:
        if already_fired(text):
            return 0
        hit, pr_label = block_claims[0]
        named_prs = sorted({pr for _, pr in block_claims if pr != "the PR you named"})
        label = ", ".join(named_prs) if named_prs else pr_label
        print(json.dumps({
            "decision": "block",
            "reason": (
                f"Your message declares a PR clean -- \"{hit.group(0).strip()}\" -- but the "
                "supporting reading in this transcript is `gh pr checks`, "
                "`statusCheckRollup`, paginated `commits/<sha>/check-runs`, "
                "MCP `get_check_runs`, or `glab ci status` --- none of which is the complete instrument for a "
                "terminal clean claim.\n\n"
                "Measured 2026-08-19 on ucdavis/bcs#651 at a5f4f3f2: `gh pr checks` printed "
                "21 rows, all passing, while the commit endpoint returned 24 runs including "
                "a `failure`. The PR was reported fully clean on the shorter list. A short "
                "list and a clean list look identical -- there is no gap in the output and "
                "no warning, so neither the reader nor you can tell them apart.\n\n"
                "`statusCheckRollup` is a different short surface: on ai-config#2277 "
                "(2026-08-26) it matched the endpoint (8==8), but a Ready-for-merge claim "
                "still rested on it instead of `check-pr-fully-clean.py`, which exited 1 "
                "for missing automated review.\n\n"
                f"Run an instrument that can authorize the claim about {label}, then "
                "report from it:\n\n"
                f"{_instrument_command(named_prs)}"
                "reading its EXIT STATUS three ways -- 0 clean, 1 a verdict of not-clean "
                "(confirm the output has `  - ` finding bullets, since an unhandled "
                "exception also exits 1), anything else the check having failed to answer.\n\n"
                "For the check-run half only on GitHub, read the endpoint directly with --paginate "
                "(an unfinished or failing run on page 2 returns the same empty result as a "
                "clean head):\n\n"
                "    gh api \"repos/<owner>/<repo>/commits/<sha>/check-runs?per_page=100\" "
                "--paginate --jq '.check_runs[]|select(.conclusion!=\"success\" and "
                ".conclusion!=\"skipped\")|\"\\(.conclusion) \\(.name)\"'\n\n"
                "That check-runs read does not authorize a terminal fully-clean claim; "
                "only the checker does. "
                "Note the repo may also use legacy commit statuses, which that endpoint does "
                "not cover; add `commits/<sha>/status` where it does.\n\n"
                "If you meant a progress report rather than a terminal claim, say the counts "
                "without declaring the PR clean -- \"13 pass, 5 pending\" trips nothing."
            ),
        }))
        return 0

    system_messages = []

    # Coverage warning: A complete instrument read ran, but did not
    # cover all PRs claimed clean across the message (ai-config#3485, #3761).
    if coverage_warnings:
        all_fresh_complete_refs = set()
        all_uncovered = set()
        for hit, pr_label, fresh_refs, uncov in coverage_warnings:
            all_fresh_complete_refs |= fresh_refs
            all_uncovered |= set(uncov)
        if all_fresh_complete_refs and all_uncovered:
            first_hit = coverage_warnings[0][0]
            system_messages.append(_format_coverage_warning(
                first_hit, all_fresh_complete_refs, all_uncovered))

    # Timing / subagent / partial reading / merge-readiness warning (ai-config#3472, #3761).
    # Do not let coverage_warnings suppress warn_claims, and do not drop later
    # warn_claims: report all distinct unverified claims across the message.
    if warn_claims:
        seen_warn_prs = set()
        for hit, is_core, pr_label, last_subagent, subagent_on_topic, w_partial, w_push, w_complete in warn_claims:
            if pr_label != "the PR you named":
                if pr_label in seen_warn_prs:
                    continue
                seen_warn_prs.add(pr_label)
            system_messages.append(_format_warn_claim(
                hit, is_core, pr_label, last_subagent, subagent_on_topic,
                w_partial, w_push, w_complete))

    if system_messages:
        if already_fired(text):
            return 0
        print(json.dumps({"systemMessage": "\n\n---\n\n".join(system_messages)}))
        return 0

    return 0



if __name__ == "__main__":
    sys.exit(main())

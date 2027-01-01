"""PreToolUse gate for Antigravity & Claude Code: deny PR merges that lack a clean review.

Fires on merge commands and MCP tools (`gh pr merge`, `gh api .../pulls/N/merge`,
GraphQL `mergePullRequest` / `enablePullRequestAutoMerge` / `enqueuePullRequest`, GitLab `glab mr merge`,
or GitHub MCP `mcp__github__merge_pull_request`). Denies unless the PR carries an
affirmative approval: a human APPROVED review, a human review whose body affirmatively
approves (bounded per the reviews bullet below), or a verdict-bearing bot comment
whose latest verdict is clean for the current head. Fails closed on ambiguity:
an unparseable state denies with a reason rather than allowing.

Hardened per Morrison-Lab/ai-config#2676 after Lacaedemon/sparta#1427 was
merged over a "Needs more work" verdict (reverted in sparta#1429):
- the verdict comes from the latest comment carrying a `### Verdict`
  heading outside blockquotes and code fences, not from whichever bot
  comment happens to be last (on sparta that was a demo-diff snapshot);
  a human-authored verdict *comment* counts for deny but never for
  allow (only a review can carry human approval; see below);
  a standing not-clean verdict vetoes merge even beside a human
  APPROVED review (ai-config#2274);
- only the text under `### Verdict` is classified, and negated approvals
  ("cannot approve", "not approved") classify as not-clean;
- a formal review's mere existence no longer satisfies the gate (Copilot's
  COMMENTED review used to); a human review counts as approval when its
  latest state is APPROVED or its body affirmatively approves
  (ai-config#3062 -- reviewers here never submit APPROVED, so keying the
  allow-path on that state alone made it dead code), and a standing
  CHANGES_REQUESTED denies. A body-derived approval is bounded so it
  cannot become a self-approval route: it never counts from the PR's own
  author, never from an `authorAssociation` outside the repository,
  never from a review whose own `commit.oid` is not the head, never from
  a raw body carrying the agent-disclosure marker (quoted or fenced
  included), and never from a body that says anything besides the
  approval itself -- one line, under an optional `### Verdict` heading,
  matched end to end, with no lead-in, no trailing clause, and no later
  line; a later non-approving review from the same human retracts it.
  Those bounds carry a narrower property across the reviews channel
  than the comments channel enforces: an agent posting under the user's
  login cannot approve the merge of a PR it opened. On a PR someone else
  opened (a bot's chore PR, another member's), the author key does not
  fire, and what stands between an agent's own review and an allow is
  the disclosure marker `hooks/require-agent-disclosure.py` obliges it
  to carry -- a convention rather than a property of the record.
  Keying the veto on the merging account instead would deny the human
  reviews this repo actually gets, since the reviewer and the merging
  agent share one login here (ai-config#3062);
- a verdict naming a `Reviewed commit:` other than the PR head is stale and
  denies;
- `--admin` merges (server-rule bypass) and GraphQL mergePullRequest
  mutations are denied outright, and `gh api .../pulls/N/merge` is
  gated against the PR named in the URL;
- comments are fetched via the paginated REST endpoint, so the latest
  verdict on a long thread is not lost to `gh pr view` truncation;
- GitLab merges (`glab mr merge` / GitLab API merge) fail closed with a denial.

Under the user's typed `mwr` or `mwrs` grant (ai-config#3946), a merge whose
transcript holds the checker's `--mwr` MERGE-READY line for the live head is
evaluated without the review verdict (`decide`, `mwr_cleared`); a formal
CHANGES_REQUESTED or REJECTED review and every non-review gate still deny.
Before such a merge is allowed, live data read in the same hook call is
checked again (`fetch_mwr_live`, `mwr_live_problem`; round 7): no review in
any state DISMISSED, CHANGES_REQUESTED or REJECTED, no change under
`.github/`, or to a file the live base's workflows run (ai-config#5981),
between the live base and the pinned head, and a live head equal
to the pinned sha. When the live base is not the default branch, the same
file checks also run against the default branch, since the base can be
changed after the read (ai-config#5983). Any unreadable field denies. These re-checks also run
when the ordinary gate allows (a stale formal APPROVED, a trusted verdict)
but the merge rests on the MERGE-READY line, not a FULLY CLEAN line (round
8); `block-merge-without-clean-checker.py` runs the same functions. Under an
mwr grant with no mwc grant, a FULLY CLEAN line never skips them (round 9).
A merge the MERGE-READY line credits takes the strict MCP route
(`mwr_credit_route_denial`, round 13) whatever other grant covers it, as an
mwr-only merge does (`mwr_route_denial`, round 12).

`git merge origin/main` is deliberately NOT gated: it merges main *into*
the branch (the corpus-mandated sync direction) and cannot merge into main.
"""
import functools
import os
import sys
import json
import subprocess
import re
import shlex

# gh accepts inherited flags between the command group and the subcommand
# ("gh pr -R o/r merge 5"), so the trigger is token-based, not a literal.
GRAPHQL_MERGE_RE = re.compile(
    r"\bgh api\b(?=.*\bgraphql\b)"
    r"(?=.*\b(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest)\b)",
    re.DOTALL,
)
GH_API_MERGE_RE = re.compile(
    r"\bgh api\b[^|;&\n]*?repos/(\S+?/\S+?)/pulls/(\d+)/merge\b"
)
GLAB_MERGE_RE = re.compile(
    r"\bglab\b(?=.*\bmr\b)(?=.*\bmerge\b)",
    re.IGNORECASE | re.DOTALL,
)
GLAB_API_MERGE_RE = re.compile(
    r"\bglab\s+api\b[^|;&\n]*?(?:merge_requests/[^/\s]+/merge)",
    re.IGNORECASE,
)

MCP_AUTO_MERGE_PATTERNS = (
    "enable_pull_request_auto_merge",
    "enablepullrequestautomerge",
)


def is_mcp_auto_merge_tool(tool_name: str) -> bool:
    tn = (tool_name or "").lower()
    return any(p in tn for p in MCP_AUTO_MERGE_PATTERNS)


def is_mcp_merge_tool(tool_name: str) -> bool:
    tn = (tool_name or "").lower()
    return (
        tn.endswith("merge_pull_request")
        or is_mcp_auto_merge_tool(tool_name)
    )

ACTIONS_RUN_ID_RE = re.compile(r"/actions/runs/(\d+)")
VERDICT_MARKER_RE = re.compile(r"^\s*#{2,4}\s*Verdict\b", re.MULTILINE)
# Logins the review workflows post verdicts under (memories/gh-cli.md: the
# login varies by repo and run). GraphQL review/comment payloads report bot
# logins bare (no [bot] suffix); REST reports the suffixed form.
VERDICT_AUTHOR_LOGINS = {"github-actions", "claude"}
REVIEWER_BOT_LOGINS = VERDICT_AUTHOR_LOGINS | {
    "copilot", "copilot-pull-request-reviewer", "coderabbitai", "gemini-code-assist",
    "jules",
}
FENCE_RE = re.compile(r"^\s*(```|~~~).*?^\s*\1\s*$", re.MULTILINE | re.DOTALL)
BLOCKQUOTE_LINE_RE = re.compile(r"^\s*>.*$", re.MULTILINE)
CLEAN_VERDICT_RE = re.compile(
    r"\b(ready (?:for|to) merge|verdict[:*\s]+\**\s*(?:clean|green|ready)"
    r"|no findings|approved?)\b",
    re.IGNORECASE,
)
# regex-safe[a613b97c]: worst case 100k-char review body of `not be` repeats 0.013s; timeout none (host default) (ai-config#3989)
NOT_CLEAN_VERDICT_RE = re.compile(
    r"\b(needs? (?:more )?work|changes requested"
    r"|request[_ ]changes|do not merge|needs? revision"
    r"|(?:\w+n'?t|not|cannot|never)\s+(?:be\s+|yet\s+)*"
    r"(?:approv\w*|ready)|unapproved|disapprov\w*)\b",
    re.IGNORECASE,
)
# The reviewer's machine-readable `review-data` payload, restated here.
# `scripts/check-pr-fully-clean.py` reads it through
# `scripts/lib/review_payload.py`; this gate must stay import-free (see
# `extract_request_names` below), so the semantics are duplicated rather than
# shared, and `scripts/test_enforce_mwc_review_gate.py` pins them against that
# module so the two cannot drift apart silently (ai-config#3628).
PAYLOAD_OPEN_RE = re.compile(r"<!--\s*review-data\s*:\s*", re.IGNORECASE)
# Verdict strings that block / clear, normalized to upper case with `-` and
# spaces folded to `_`, so `Not clean`, `NOT-CLEAN` and `NOT_CLEAN` are one key.
PAYLOAD_NOT_CLEAN_VERDICTS = frozenset({
    "NOT_CLEAN", "NEEDS_WORK", "NEEDS_MORE_WORK", "CHANGES_REQUESTED",
    "BLOCK", "BLOCKED", "REJECTED",
})
PAYLOAD_CLEAN_VERDICTS = frozenset({
    "CLEAN", "READY_FOR_MERGE", "APPROVED", "APPROVE",
})
# Code-region masking, transcribed from `scripts/lib/fences.py` for the same
# reason the payload reader is: this file takes no imports. Over-masking is the
# safe direction and under-masking is not -- a payload this mask hides falls
# back to the prose scan, which is the behaviour that predates structured
# review data, whereas a payload read out of quoted example text inverts a
# verdict. `evaluate_verdict`'s own `FENCE_RE.sub` is NOT a substitute: it
# requires a matching closing delimiter, so an UNCLOSED fence quoting the
# reviewer prompt's own CLEAN template stays fully live (the ai-config#2482
# class), and it does not touch inline code spans at all.
# An HTML comment is invisible in rendered Markdown, so nothing inside one is
# prose a reviewer wrote for a human to read. The `review-data` payload is the
# case that matters: its raw JSON is TEXT, and `"verdict": "approved"` matches
# `CLEAN_VERDICT_RE`'s own `approved?` alternative, so a payload reaching the
# prose scan votes twice -- once as structured data and once as prose. That
# defeats the rule directly above `classify_verdict_body`'s payload block: a
# payload without `schema_version` may block but must never clear, and one
# spelling its verdict `approved`, `approve`, or `Ready For Merge` cleared
# anyway, flipping the gate from deny to allow (review finding, PR #3629).
#
# `blank_comment_regions` does the stripping rather than a `<!--.*?-->` regex,
# which was the first cut and was defeated twice in the same direction:
#
#   - An UNTERMINATED comment matches nothing, so a truncated payload's JSON
#     stayed live in full.
#   - A payload whose JSON contains a literal `-->` (a finding quoting the
#     payload format, say) ends the non-greedy match early, leaving whatever
#     follows -- including a later `verdict` field -- live.
#
# Both are the terminator ambiguity `extract_structured_review` already
# refuses to have, by reading the object with `raw_decode` instead of matching
# a closing delimiter (ai-config#3054). Stripping by regex reintroduced in one
# half of the function the hazard the other half was hardened against, so the
# two halves now share `iter_payload_spans`.
#
# Sharing the span reader covers a payload that PARSES, and a third route ran
# under it: a payload `iter_payload_spans` declines -- invalid JSON is the
# likely spelling, since a model writes these -- reached the closer search
# after all, because the reader yielded only its successes and so said nothing
# about it. It now reports the failure as `(start, None, None)`, and both
# readers act on that: `read_payload_state` refuses to clear on a sibling
# payload, and `blank_comment_regions` records that some of that payload's
# text may have survived its blank.
PAYLOAD_FENCE_LINE_RE = re.compile(
    r"^(?P<indent> {0,3})(?P<run>`{3,}|~{3,})(?P<info>[^\r\n]*)$"
)
PAYLOAD_CODE_SPAN_RE = re.compile(
    r"(?<!`)(`+)(?!`)(?:[^\n\r]|\r?\n(?![ \t]*\r?\n))*?(?<!`)\1(?!`)"
)

REVIEWED_COMMIT_RE = re.compile(
    r"Reviewed[-\s]commit[:\s]+`?([0-9a-f]{7,40})`?", re.IGNORECASE
)
_COPILOT_HEADING_PREFIX = r"(?:^|\n)[ \t]*#{1,6}[ \t]*(?:[^\w\n\'\"]+[ \t]*)?"
COPILOT_AFFIRMATIVE_HEADER = re.compile(
    _COPILOT_HEADING_PREFIX + r"\bApproval\s+recommended\b", re.IGNORECASE
)
COPILOT_NEGATIVE_HEADER = re.compile(
    _COPILOT_HEADING_PREFIX
    + r"\b(?:Changes\s+recommended|Needs\s+a\s+closer\s+look)\b",
    re.IGNORECASE,
)
COPILOT_SUPPRESSED_BLOCK = re.compile(
    r"\b(?:Suppressed\s+comments|Comments\s+suppressed\s+due\s+to\s+low\s+confidence)\b",
    re.IGNORECASE,
)
# A legacy `Comments generated: N` label states a finding count of its own, so
# the empty-Balanced templates' prose paragraph must not carry one, whatever
# the number (ai-config#6282 Copilot review of d4560b60).
COPILOT_COMMENTS_GENERATED_LABEL = re.compile(
    r"\bComments\s+generated\s*:", re.IGNORECASE
)
REVIEWER_UNAVAILABLE_MARKERS = (
    "unable to review this pull request because the user who requested the "
    "review has reached their quota limit",
    "unable to review this pull request because the user has reached their "
    "quota limit",
    # Copilot's wording as of 2026-12-02 (psw#726 to psw#729).
    "unable to review this pull request because the user who requested the "
    "review has insufficient remaining quota",
)

# The body markers that make a comment look like a review regardless of author.
# Replicated from scripts/check-pr-fully-clean.py for strict parity (ai-config#4329).
REVIEW_BODY_MARKERS = (
    "\U0001f916",
    "### \U0001f916",
    "code review",
    "**claude finished",
    "## verdict",
    "### verdict",
    "_posted by codex (ai agent)",
    "_posted by opencode (ai agent)",
    "verdict:",
    "review-data:",
    "(argon /",
)


def has_review_body_marker(body):
    """True when *body* carries a marker that makes it read as a review."""
    body_lower = body.lower()
    return any(marker in body_lower for marker in REVIEW_BODY_MARKERS)


def is_reviewer_unavailable_notice(body):
    """True when *body* says the reviewer could not review due to quota or outage.

    Guarded by the same review-body-marker precedence the notice test uses, so
    a self-review that opens by quoting the outage it stands in for is still
    read as the review it is. Replicated from scripts/check-pr-fully-clean.py
    for strict parity (ai-config#4329).
    """
    if not body:
        return False
    if has_review_body_marker(body):
        return False
    window = body[:200].lower()
    return any(marker in window for marker in REVIEWER_UNAVAILABLE_MARKERS)


# `copilot_is_empty_balanced_closer_look`'s carve-out, at its own call site
# in `latest_bot_review_states`, went through three heuristic designs in a
# row ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004)) -- reading the heading/effort/findings patterns anywhere
# in the body; then requiring them live (comment/`<details>`-stripped);
# then scoping them to one v2 overview block -- and a review found a fresh
# way to defeat each one in turn (a shape hidden in a `<details>`; a
# heading before the marker combined with an unrelated block after it; a
# bare marker with no overview heading; a marker or a field wrapped in a
# code fence or an inline code span). See that function's own docstring
# for the WHOLE-BODY TEMPLATE this settled on instead, and why a template
# closes the class of gap a heuristic reopens on every fix.
#
# This gate duplicates rather than imports `scripts/check-pr-fully-clean.py`'s
# (and `scripts/lib/copilot_overview.py`'s) equivalent logic throughout this
# file: this file is staged into `~/.gemini/config/plugins/ai-config/` as a
# symlinked FILE alongside a SIBLING `scripts` symlink (see
# `scripts/test_agy_hook_adapter.py`'s
# `test_bootstrap_establishes_staging_runtime_layout...`), so the relative
# path from this file to `scripts/lib` in that staged layout (`./scripts/lib`)
# differs from the repo's own `plugins/ai-config/` -> `scripts/lib/` layout
# (`../../scripts/lib`) -- one relative import cannot resolve in both, and
# this file's own `extract_request_names` docstring already states the
# design intent (no external module dependency, for portability across
# standalone or minimal plugin environments).
#
# Shortest sha abbreviation a head-binding prefix test will accept.
ABBREV_SHA_LEN = 7
# Markdown emphasis and terminal punctuation around an approval headline,
# so `**Ready for merge**.` reads as the phrase itself. Heading, quote, and
# strikethrough markers are deliberately absent: a human approval must be
# the bare phrase, and a quoted or struck-through line is not it.
HEADLINE_TRIM_RE = re.compile(r"^[\s*_`]+|[\s*_`.!]+$")
LIST_ITEM_RE = re.compile(r"^([-+*]|\d+[.)])\s")
# The cloud harness ends every comment it posts with this footer, and an agent
# that follows the harness and not the disclosure rule writes only it, so it
# marks agent authorship as well (ai-config#4785).
HARNESS_FOOTER = (r"_generated (?:by|with) \[claude code\]"
                  r"\(https://claude\.(?:ai/code|com/claude-code)\)_")

# The corpus-mandated agent-disclosure marker, plus the headers review
# workflows post under. `gh pr review --comment` is a first-class agent
# surface (hooks/require-agent-disclosure.py gates it), so a review body
# declaring itself agent-written is not human approval, whoever submitted it.
AGENT_AUTHORSHIP_RE = re.compile(
    r"posted by\b[^\n]*\(ai agent\)|\*\*claude finished|\U0001f916|" + HARNESS_FOOTER,
    re.IGNORECASE,
)

# The footer an agent puts on a reply it posts under the maintainer's login.
# Such a reply answers the maintainer items before it (ai-config#5577).
# Narrower than AGENT_AUTHORSHIP_RE: the robot emoji and "Claude finished" also
# mark automated review output, which answers nothing.
AGENT_REPLY_RE = re.compile(r"posted by\b[^\n]*\(ai agent\)|" + HARNESS_FOOTER,
                            re.IGNORECASE)

# `authorAssociation` values that mark a reviewer as belonging to the
# repository. A COMMENTED review is an ordinary drive-by comment that anyone
# with read access can post, so without this bound any stranger's "Ready for
# merge." would authorize the merge; a formal APPROVED review is a distinct
# authorizing act GitHub records, which is why its fast path needs no such
# check.
TRUSTED_REVIEW_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
PR_URL_RE = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
# "&" also covers "&&"; "$(" and "`" catch command substitution. Substring
# matching can over-fire on quoted bodies -- that direction fails closed.
CHAIN_CHARS = (";", "&", "|", "\n", "$(", "`", "(")

BLOCKED_CI_CONCLUSIONS = {
    "FAILURE", "ACTION_REQUIRED", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE",
}
PASSED_CI_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
PENDING_CI_STATUSES = {"IN_PROGRESS", "QUEUED", "PENDING", "WAITING", "REQUESTED"}
BLOCKED_STATUS_STATES = {"FAILURE", "ERROR", "PENDING", "EXPECTED"}
# The subset of BLOCKED_STATUS_STATES that means "not finished yet" rather
# than "failed": the user's typed override lets a merge through these only.
PENDING_STATUS_STATES = {"PENDING", "EXPECTED"}


def finished_with_stale_status(check):
    """Whether CHECK passed and ended, whatever its `status` says.

    GitHub can leave a finished job's `status` at `in_progress` (ai-config#7904).
    `check-pr-fully-clean.py` reads such a job as completed too (ai-config#5637).
    The GitHub CLI prints year 1 for a job with no end time.
    """
    ended = check.get("completedAt") or ""
    return ((check.get("conclusion") or "").upper() in PASSED_CI_CONCLUSIONS
            and re.match(r"2\d{3}-\d\d-\d\dT", ended) is not None)


def deny(reason):
    return {
        "decision": "deny",
        "reason": reason,
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        },
    }


ALLOW = {
    "decision": "allow",
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
    },
}


def is_bot_login(login):
    norm = (login or "").strip().lower()
    return (norm.endswith("[bot]")
            or norm.removesuffix("[bot]") in REVIEWER_BOT_LOGINS)


def human_review_body_approves(body):
    """Whether a human review body affirmatively approves the PR.

    An `APPROVED` state alone cannot carry human approval in this corpus,
    so keying the allow-path on it made that branch dead (ai-config#3062).
    Measured 2026-09-02 over the 25 most recently merged
    Morrison-Lab/ai-config PRs: 168 of 168 reviews were COMMENTED and none
    was APPROVED, and shared/workflow/fully-clean.md tells reviewers not to
    wait for a formal APPROVED review. So read the body's substance beside
    the state.

    The rule is that a reviewer who wants to authorize writes the approval
    and stops. One bar governs the whole body, not one bar per zone: every
    non-empty line is collected, an optional `### Verdict` heading may
    stand above them, and exactly one line may remain -- the approval
    phrase itself, once Markdown emphasis and a terminal `.` or `!` are
    trimmed, matched end to end rather than as a substring.

    That bar is emptiness rather than a word list because the ways of
    withholding an approval are unbounded while an approval is not.
    Enumerating in the allow direction fails closed; enumerating in the
    veto direction authorizes a merge over whatever the list omits. Three
    earlier attempts at the veto direction each shipped a hole a reviewer
    could walk through in ordinary prose: a conditional word list let
    "Ready for merge." stand over "Please fix the typo."; splitting the
    headline on sentence punctuation let the same request back in joined
    by a semicolon, comma, colon, or dash; and exempting the lead-in above
    a `### Verdict` heading let the findings stand wherever this corpus's
    own review layout puts them (`### Findings` above `### Verdict`, per
    shared/workflow/self-review-fallback.md).

    Nothing is blanked before the count, either. Blockquoting and fencing
    hide a region from a veto that reads text, so a quoted request or a
    fenced snippet would otherwise vanish and leave a bare approval
    standing. Here they add lines instead. `>` is also absent from the
    trim, so a body quoting someone else's approval is not itself one.

    Two further bounds, each closing a route by which this would be looser
    than the `APPROVED` state it stands in for:

    - a body carrying the agent-disclosure marker is not human approval,
      whichever login submitted the review;
    - the review must be head-bound and its author a repository member,
      which `body_approval_is_admissible` checks on the review record
      rather than on its prose.
    """
    if not body:
        return False
    if AGENT_AUTHORSHIP_RE.search(body):
        return False
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    if lines and VERDICT_MARKER_RE.match(lines[0]):
        rest = VERDICT_MARKER_RE.sub("", lines[0], count=1).strip()
        lines = ([rest] if rest else []) + lines[1:]
    if len(lines) != 1 or LIST_ITEM_RE.match(lines[0]):
        return False
    return bool(CLEAN_VERDICT_RE.fullmatch(HEADLINE_TRIM_RE.sub("", lines[0])))


def body_approval_is_admissible(review, head_oid):
    """Whether a COMMENTED review's metadata permits reading approval from it.

    Two bounds, both on the review record rather than on its prose, so they
    hold whatever the body says:

    - `authorAssociation` must mark the reviewer as belonging to the
      repository. Submitting a COMMENTED review is what any commenter can
      do, so trusting a non-bot login alone would let a stranger's "Ready
      for merge." authorize the merge.
    - the review's own `commit.oid` must be the PR head. GitHub records the
      commit every review was submitted against, and never dismisses a
      COMMENTED review, so this is what makes a body-derived approval
      head-bound like every other allow path here; a `Reviewed commit:`
      footer is a bot convention a human body does not carry, so it is a
      secondary check rather than the head binding.

    Each fails closed on an absent value: a payload that cannot show the
    review was submitted by a repository member against the head cannot
    show the approval is admissible, and an unverifiable approval is
    treated as no approval.
    """
    assoc = (review.get("authorAssociation") or "").upper()
    if assoc not in TRUSTED_REVIEW_ASSOCIATIONS:
        return False
    oid = ((review.get("commit") or {}).get("oid") or "")
    if len(oid) < ABBREV_SHA_LEN:
        return False
    return bool(head_oid and head_oid.startswith(oid))


def latest_human_review_states(reviews, head_oid="", pr_author=""):
    """Latest standing per non-bot author.

    Values are APPROVED, CHANGES_REQUESTED, NOT_CLEAN, or SELF_APPROVED.
    NOT_CLEAN is a body-derived blocker: an admissible review body stating
    the PR is not clean, matched over the raw body with quotes and fences
    included. SELF_APPROVED is a body-derived approval that cannot be
    attributed to someone other than the PR's own author, which is
    recorded so the caller can say why it does not authorize a merge, and
    which never allows.

    PENDING never changes an author's standing, and COMMENTED changes it
    only when the review record is admissible (see
    `body_approval_is_admissible`) and the body either affirmatively
    approves (see `human_review_body_approves`) or matches
    `NOT_CLEAN_VERDICT_RE`. GitHub marks a dismissed review by
    mutating its state to DISMISSED in place; handle a trailing DISMISSED
    entry too, so either payload shape clears standing.

    A body-derived approval deliberately cannot clear a standing
    CHANGES_REQUESTED: CLAUDE.md holds that only that reviewer or an
    explicit dismissal resolves one, and an inferred approval is weaker
    evidence than the formal state it would be overriding.

    It is also genuinely *latest* rather than sticky: a later
    non-approving review from the same human retracts it, since GitHub
    never dismisses a COMMENTED review and `evaluate_verdict` reads issue
    comments only, so nothing else would see the retraction. Retraction is
    keyed on the approval a body *established*, not on every body that
    approves, so a formal APPROVED that a later approving COMMENTED review
    merely restates stays formal, and chatty follow-up prose cannot clobber
    it.

    The PR author's own body-derived approval never counts. GitHub itself
    forbids an author approving their own PR, which is why the formal
    APPROVED fast path never needed the guard; `gh pr review --comment`
    has no such restriction, so without this an agent running under the
    user's login could authorize its own merge by posting its self-review
    as a review rather than as a comment (which `evaluate_verdict`
    already refuses). An empty `pr_author` fails closed the same way: a
    payload that cannot name the author cannot show the reviewer is
    someone else.
    """
    states = {}
    inferred = set()
    for r in reviews:
        login = r.get("author", {}).get("login", "")
        if not login or is_bot_login(login):
            continue
        state = r.get("state", "")
        if state in ("APPROVED", "CHANGES_REQUESTED"):
            states[login] = state
            inferred.discard(login)
        elif state == "DISMISSED":
            states.pop(login, None)
            inferred.discard(login)
        elif state == "COMMENTED" and states.get(login) != "CHANGES_REQUESTED":
            raw_body = r.get("body", "") or ""
            admissible = body_approval_is_admissible(r, head_oid)
            if admissible and human_review_body_approves(raw_body):
                # Only an approval this body established is retractable.
                # Marking the login inferred while a formal APPROVED already
                # stands would let the next chatty review pop that formal
                # state, which is a false deny.
                if states.get(login) != "APPROVED" or login in inferred:
                    inferred.add(login)
                states[login] = (
                    "APPROVED" if pr_author and login != pr_author
                    else "SELF_APPROVED"
                )
            elif admissible and NOT_CLEAN_VERDICT_RE.search(raw_body):
                states[login] = "NOT_CLEAN"
                inferred.discard(login)
            elif login in inferred:
                states.pop(login, None)
                inferred.discard(login)
    return states


def extract_request_names(review_requests):
    """Extract reviewer logins or team slugs from reviewRequests.

    Defined self-contained here so the enforcement hook has no external
    library or module import dependencies when run across standalone or
    minimal plugin environments.
    """
    names = []
    for r in review_requests:
        if isinstance(r, dict):
            name = r.get("login") or r.get("name") or r.get("slug") or ""
        else:
            name = str(r).strip()
        if name:
            names.append(name)
    return names


# The empty-Balanced 'Needs a closer look' carve-out ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004)) as a
# WHOLE-BODY TEMPLATE, matched with `re.fullmatch` after normalizing line
# endings and trailing whitespace -- see `copilot_is_empty_balanced_closer_
# look`'s own docstring for why three narrower heuristic designs in a row
# each lost to a fresh adversarial probe, and for the exact shape this
# requires. Built as named line-fragments rather than one opaque pattern,
# so each requirement in the docstring below has one line of regex to
# check it against.
#
# `_COPILOT_TEMPLATE_HEADING_PREFIX` allows a leading emoji or other
# non-letter decoration before the heading's own words, matching the
# `[^\w\n'"]+[ \t]*` shape `_COPILOT_HEADING_PREFIX` already uses elsewhere
# in this file for the identical purpose -- but inline, since this
# fragment sits INSIDE the larger template rather than being its own
# `(?:^|\n)`-anchored standalone pattern.
_COPILOT_TEMPLATE_HEADING_PREFIX = r"(?:[^\w\n'\"]+[ \t]*)?"
# A prose line may not begin with any character that starts a Markdown
# structural construct this template does not otherwise account for: `#`
# (a heading), `*` (bold/italic emphasis, covering `**Review effort:**`-
# shaped text so a stray field-looking line cannot hide as prose), a
# backtick (an inline code span or the start of a ``` fence), or `~` (a
# ~~~ fence). `<` (an HTML tag) and `*` (emphasis) are excluded from the
# whole line, not just its first character; a backtick stays allowed mid-line
# because a real summary quotes identifiers in inline code ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004) review finding): a real empty-Balanced
# review's summary prose never contains an HTML tag, and `[^\n]+` alone let
# a MID-SENTENCE `<strong>Open (1)</strong>` (or any other tag) hide inside
# an otherwise-ordinary-looking prose line, which is exactly how
# `COPILOT_OPEN_COUNT` below can be defeated from inside the fullmatch
# rather than only from outside it.
#
# The lookahead also rejects any run of leading spaces/tabs immediately
# before one of those four characters, not just the character in the
# line's own first position ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding): `(?![#`~])`
# alone only inspected `m.start()` itself, so an indented line -- `   ```
# ` or `   ### Blocking concern`, whose first character is a literal space
# -- passed the lookahead there and then matched `[^\n<*]+` in full,
# backticks/hash and all, since nothing in that character class excludes
# them mid-line. Markdown itself does not require zero indentation for a
# fence or heading to render (GitHub tolerates a few leading spaces before
# treating either as real), so an indented fence or heading swallowed this
# way as the template's one permitted prose paragraph, letting an entire
# extra fenced block or heading ride through the fullmatch. No amount of
# leading whitespace is exempted here (unlike the 0-3-space tolerance
# `COPILOT_FINDINGS_LINE`/`COPILOT_REVIEW_EFFORT_LINE` grant elsewhere in
# this codebase for a genuine field line): a 4+-space indent starts an
# indented code block instead of a fence, but that is exactly as much a
# structural construct out of scope for "one prose paragraph" as a fence
# is, so rejecting on ANY leading run of spaces/tabs before the four
# characters is the safe, fail-closed direction for a single-paragraph
# template to take.
_COPILOT_TEMPLATE_PROSE_LINE = r"(?![ \t]*[#`~])[^\n<*]+"
COPILOT_EMPTY_BALANCED_TEMPLATE = re.compile(
    r"\n*"
    r"<!--[ \t]*ccr-overview-v2[ \t]*-->\n+"
    r"##[ \t]+Copilot review overview\n+"
    r"###[ \t]+" + _COPILOT_TEMPLATE_HEADING_PREFIX + r"Needs a closer look\n+"
    r"(?:" + _COPILOT_TEMPLATE_PROSE_LINE + r"\n)*" + _COPILOT_TEMPLATE_PROSE_LINE + r"\n+"
    r"\*\*Review effort:\*\*[ \t]*Balanced\n"
    r"\*\*Findings:\*\*[ \t]*None"
    r"\n*",
    re.IGNORECASE,
)
# Copilot's newer marker-first overview ([ai-config#6275](https://github.com/Morrison-Lab/ai-config/issues/6275)), seen on every
# empty-Balanced review of ai-config#6266 and #6277 on 2026-12-01: no
# `## Copilot review overview` heading, `**No open issues**` (with an emoji
# after it) in place of `**Findings:** None`, and the effort level as a
# closing `<sub>Review effort: Balanced</sub>` line. Same line-by-line rules
# as the template above; the emoji run excludes letters, digits, `<`, `*`
# and backticks, so nothing but decoration can follow the bold phrase.
COPILOT_EMPTY_BALANCED_MARKER_FIRST_TEMPLATE = re.compile(
    r"\n*"
    r"<!--[ \t]*ccr-overview-v2[ \t]*-->\n+"
    r"###[ \t]+" + _COPILOT_TEMPLATE_HEADING_PREFIX + r"Needs a closer look\n+"
    r"(?:" + _COPILOT_TEMPLATE_PROSE_LINE + r"\n)*" + _COPILOT_TEMPLATE_PROSE_LINE + r"\n+"
    r"\*\*No open issues\*\*(?:[ \t]*[^\w\s<>*`~#]{1,8})?\n+"
    r"<sub>Review effort:[ \t]*Balanced</sub>"
    r"\n*",
    re.IGNORECASE,
)
# Two raw-body guards checked ALONGSIDE the fullmatch, not inside it
# ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004) review finding): the fullmatch alone only rejects a STRUCTURAL
# deviation from the template's own line shapes, so plain prose that
# happens to read "Previously missed items were checked and none remain
# outstanding." or "See the Open (1) section" -- no heading, no tag, no
# fence, nothing the prose-line pattern above forbids -- matched the
# template outright before this pair existed. Both mirror
# `scripts/check-pr-fully-clean.py`'s own `COPILOT_PREVIOUSLY_MISSED` /
# `COPILOT_OPEN_ITEMS_HEADING` guards, but broader: that file's Open-items
# check requires `<strong>...Open (N)...</strong>` markup specifically,
# while this one matches the bare phrase with no tag required at all, since
# the prose-line fix above already forbids a `<` from reaching the fullmatch
# and a reviewer could still write the same words in the summary sentence
# with no markup whatsoever. Checked against `raw_body`, not the normalized
# text: a real finding stated this way is a real finding regardless of
# what line endings or trailing whitespace the review happened to use.
COPILOT_PREVIOUSLY_MISSED = re.compile(r"previously\s+missed", re.IGNORECASE)
COPILOT_OPEN_COUNT = re.compile(r"Open[ \t]*\([ \t]*[0-9]+[ \t]*\)", re.IGNORECASE)


def copilot_is_empty_balanced_closer_look(raw_body):
    """True when `raw_body` is EXACTLY the empty-Balanced 'Needs a closer
    look' shape [ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004) asks this gate to read as no verdict rather than
    not-clean: Copilot flagging a large or ambiguous diff for a human's own
    judgment, with no finding of its own behind it.

    FOURTH DESIGN, not a refinement of the third ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding:
    this label previously read "THIRD DESIGN" while the paragraph below it
    already enumerated three prior, defeated designs before this one --
    making the whole-body template the fourth). Three heuristic
    approaches were each defeated by a fresh adversarial probe in turn:

    1. read the heading, `**Review effort:**`, and `**Findings:**` patterns
       anywhere in the raw body -- defeated by a shape stated only inside
       an HTML comment or a collapsed `<details>` section (not live text
       at all);
    2. require those three to be LIVE (comment/`<details>`-stripped) --
       defeated by a live heading BEFORE the v2 overview marker combining
       with an unrelated, heading-less Balanced/None block AFTER it, since
       nothing required them to belong to the same round's overview;
    3. scope the check to the one block after a single live marker --
       defeated by a bare marker with no `## Copilot review overview`
       heading at all, by the marker (or the effort/findings lines) sitting
       inside a fenced code block or an inline code span, and by CRLF line
       endings.

    Each fix closed exactly the probe that found it and left the next one
    open, because a heuristic enumerates ways a shape can be EXCLUDED and
    a reviewer only has to find one it missed. A WHOLE-BODY TEMPLATE
    inverts that: it enumerates the single shape the carve-out APPLIES to,
    and `re.fullmatch` fails closed on any character this function does
    not explicitly expect, rather than only on the specific deviations
    tried so far.

    The template, applied to the body after normalizing line endings
    (`\\r\\n` and bare `\\r` both become `\\n`) and stripping trailing
    whitespace from every line (so a real Copilot body's two-space
    Markdown line breaks do not need their own accommodation):

    - optional leading blank lines;
    - the exact `ccr-overview-v2` marker line, one or more blank lines;
    - the exact `## Copilot review overview` line, one or more blank
      lines;
    - a `###` heading line for 'Needs a closer look' (an emoji or other
      non-letter prefix before the words is allowed, nothing else on the
      line), one or more blank lines;
    - EXACTLY ONE prose paragraph -- one or more lines with no blank line
      between them, none starting with `#`, `*`, a backtick, or `~` (so a
      heading, a bold-looking field, or a fence can never masquerade as
      prose), and none containing a `<` ANYWHERE in the line, not merely
      as its first character (so an HTML tag cannot hide mid-sentence
      either) -- then one or more blank lines;
    - the exact line `**Review effort:** Balanced`, immediately (no blank
      line permitted) followed by the exact line `**Findings:** None`;
    - optional trailing blank lines, and NOTHING else.

    Copilot's newer marker-first body is a second template,
    `COPILOT_EMPTY_BALANCED_MARKER_FIRST_TEMPLATE`
    ([ai-config#6275](https://github.com/Morrison-Lab/ai-config/issues/6275)): the marker, the heading line, the one prose
    paragraph, a `**No open issues**` line (an emoji may follow), and the
    exact line `<sub>Review effort: Balanced</sub>`, with only blank lines
    between them and nothing else. Either template matching is enough.

    Any structural deviation returns False: a details block anywhere
    (INCLUDING a harmless "Resolved since last review" list with no live
    finding in it), a code fence or inline code span anywhere, a second
    marker, extra prose paragraphs, a missing or reworded heading, a
    different effort or findings value, or any trailing content after the
    findings line. This is STRICTER than `scripts/check-pr-fully-clean.py`'s
    own carve-out, which is the safe direction for a coarser, second,
    independent classifier to err in: a real empty-Balanced review that
    ALSO lists resolved items (a legitimate, common shape once a PR has
    had a prior round) stays NOT_CLEAN in this gate even though the more
    sophisticated checker would correctly read it as no verdict. That gap
    is accepted deliberately -- see `scripts/test_enforce_mwc_review_gate.py`'s
    test against the real, verbatim body of Lacaedemon/sparta#1638's
    review 5316721676, which this template matches, alongside a test
    confirming the identical body PLUS a trailing details block does not.

    Two further checks apply ALONGSIDE the structural template, on
    `raw_body` rather than the normalized text, and either one alone
    fails this closed regardless of an otherwise-perfect structural match
    ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004) review finding -- see `COPILOT_PREVIOUSLY_MISSED` /
    `COPILOT_OPEN_COUNT`'s own definitions for why a purely structural
    template cannot catch these on its own): a case-insensitive
    "previously missed" appearing anywhere, or "Open (" plus digits plus
    ")" appearing anywhere. Both are real findings the overview's own
    Findings count does not capture, whether stated as plain prose inside
    the one paragraph the template otherwise allows, or as
    `<strong>`-wrapped markup the `<`-exclusion above already rejects on
    its own.
    """
    # A suppressed-comments mention or a legacy `Comments generated:` count is
    # a finding signal however it is worded, and the template's prose
    # paragraph could otherwise carry one (ai-config#6282 Copilot reviews).
    if (
        COPILOT_PREVIOUSLY_MISSED.search(raw_body)
        or COPILOT_OPEN_COUNT.search(raw_body)
        or COPILOT_SUPPRESSED_BLOCK.search(raw_body)
        or COPILOT_COMMENTS_GENERATED_LABEL.search(raw_body)
    ):
        return False
    normalized = "\n".join(
        line.rstrip()
        for line in raw_body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    )
    return any(
        template.fullmatch(normalized) is not None
        for template in (
            COPILOT_EMPTY_BALANCED_TEMPLATE,
            COPILOT_EMPTY_BALANCED_MARKER_FIRST_TEMPLATE,
        )
    )


def _normalize_bot_login_for_inline(login):
    cleaned = (login or "").strip().lower().replace("[bot]", "")
    if cleaned in ("copilot", "copilot-pull-request-reviewer"):
        return "copilot"
    return cleaned


def _has_live_inline_bot_item(review_comments, login, head_oid):
    """True when `review_comments` (the PR's inline review comments, in the
    REST `pulls/{n}/comments` shape) has one authored by `login` and tied to
    the current head commit.

    Ties to the current head via `original_commit_id` (the commit the comment
    was posted against), falling back to `commit_id` only when that field is
    absent. REST moves `commit_id` forward to every later head on which the
    commented line still exists, so matching it made a resolved comment from
    an earlier round read as posted on HEAD, and the empty-Balanced clear
    could never fire on a PR that had one (ai-config#6283). An unresolved
    older comment is still caught by `unresolved_review_threads`.
    `head_oid` missing or empty fails this closed to True (an
    item MIGHT exist that this function cannot rule out), rather than to
    False (treating the absence of a comparison as proof of absence) --
    the same asymmetry `_copilot_is_empty_balanced_closer_look`'s own
    docstring already applies to its two body-wide guard phrases: a false
    positive here costs a round of asking a human to look again, a false
    negative would let a real, unaddressed inline finding disappear behind
    the empty-Balanced carve-out.
    """
    if not head_oid:
        return True
    target_norm = _normalize_bot_login_for_inline(login)
    for c in review_comments or ():
        c_login = (c.get("author") or c.get("user") or {}).get("login", "")
        if _normalize_bot_login_for_inline(c_login) != target_norm:
            continue
        posted_on = c.get("original_commit_id") or c.get("commit_id") or ""
        if not posted_on:
            continue
        if posted_on == head_oid or (
            len(posted_on) >= ABBREV_SHA_LEN
            and head_oid.startswith(posted_on[:ABBREV_SHA_LEN])
        ):
            return True
    return False


# The author's answer to Copilot's one review of a PR (ai-config#3033): a
# comment whose first line is exactly "Copilot findings answered on <sha>:",
# naming the commit Copilot read, with at least one list item saying what was
# done and the agent footer at the end. scripts/check-pr-fully-clean.py and
# hooks/enforce-mwc-review-gate.py each hold this code; a test keeps them equal.
COPILOT_ANSWER_RE = re.compile(
    r"\ACopilot findings answered on ([0-9a-f]{7,40}):[ \t]*\r?\n", re.IGNORECASE)
# A line of only dashes, asterisks and blanks is a separator, not an item.
COPILOT_ANSWER_ITEM_RE = re.compile(r"^[ \t]*[-*][ \t].*[^-*\s]", re.MULTILINE)
COPILOT_ANSWER_FOOTER_RE = re.compile(
    r"^_Posted by Claude Code \(AI agent\) --- not written by a human\._\s*"
    r"(?:---\s*_Generated by \[Claude Code\]\(https://claude\.ai/code\)_\s*)?\Z",
    re.MULTILINE,
)


def copilot_answer_sha(body):
    """The commit an answer to Copilot's review names, or "" for any other text."""
    m = COPILOT_ANSWER_RE.match(body or "")
    footer = COPILOT_ANSWER_FOOTER_RE.search(body or "")
    if not m or not footer:
        return ""
    if not COPILOT_ANSWER_ITEM_RE.search(body[m.end():footer.start()]):
        return ""
    return m.group(1).lower()


def copilot_answered(answers, review_oid, review_when):
    """True when a maintainer-account comment in *answers* names the commit
    Copilot reviewed and is newer than that review.

    *answers* holds (created_at, association, body). An unknown review commit
    or date is never answered, so the release fails closed.
    """
    if len(review_oid or "") < 7 or not review_when:
        return False
    for when, association, body in answers or []:
        sha = copilot_answer_sha(body)
        if (
            sha
            and (association or "").upper() in ("OWNER", "MEMBER")
            and (when or "") > review_when
            and review_oid.lower().startswith(sha)
        ):
            return True
    return False


def _names_live_head(oid, body, head_oid):
    """True when a review's commit or body names the live head, as the
    checker's `_names_head` reads it."""
    if len(head_oid or "") < 7:
        return False
    if len(oid or "") >= 7 and head_oid.lower().startswith(oid.lower()):
        return True
    return head_oid[:7].lower() in (body or "").lower()


def _clean_verdict_names_head(comments, head_oid):
    """True when a review workflow's comment holds a clean verdict that names
    the live head."""
    for c in comments:
        login = (c.get("author") or {}).get("login", "") or ""
        if login.removesuffix("[bot]") not in VERDICT_AUTHOR_LOGINS:
            continue
        body = FENCE_RE.sub("", BLOCKQUOTE_LINE_RE.sub("", c.get("body") or ""))
        if (
            VERDICT_MARKER_RE.search(body)
            and _names_live_head("", body, head_oid)
            and classify_verdict_body(body, head_oid) == "clean"
        ):
            return True
    return False


def latest_bot_review_states(reviews, head_oid="", review_comments=None, comments=None):
    """Latest standing per bot author.

    Tracks whether any bot review (e.g. Copilot, Coderabbit) submitted a formal
    CHANGES_REQUESTED review or has a negative verdict header (such as
    'Changes recommended' or 'Needs a closer look').
    A formal CHANGES_REQUESTED or an admissible negative verdict stands across commits
    until superseded by a clean review on the current head or dismissed.

    A 'Needs a closer look' heading gets one narrow carve-out
    ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004), `copilot_is_empty_balanced_closer_look`): an empty
    BALANCED review under that heading states no verdict at all, so this
    round is skipped entirely rather than setting NOT_CLEAN. When evaluating
    the current head commit (and having no live inline review comments on that
    head), it also clears any standing not-clean state an earlier round set
    ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318)), since the reviewer has re-evaluated the current head
    with zero findings and no live comments. This is checked only when
    `is_negative` fired SOLELY off the heading (never when `NOT_CLEAN_VERDICT_RE`
    or the suppressed-block-over-affirmative check also independently matched),
    so a genuinely blocking phrase elsewhere in the same body is never carved out.

    The carve-out is ALSO gated on `_has_live_inline_bot_item` finding no
    current-head inline review comment from the same bot login
    ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding): the overview body's own `**Findings:**
    None` line is Copilot's summary of its OWN overview, not proof that no
    inline comment/thread from that same review round is still live on the
    current head -- `review_comments` (the PR's inline comments, supplied by
    the caller from `fetch_pr_data`) is the only surface that can confirm
    that, since `reviews`/`comments` (formal reviews and top-level issue
    comments) never carry review-thread comments at all. `review_comments`
    defaults to `None` (treated as empty) for callers -- tests included --
    that have no inline-comment data to supply; production always passes
    the real fetched list.

    An unavailable/quota-exhausted notice ([ai-config#4329](https://github.com/Morrison-Lab/ai-config/issues/4329), parity with
    scripts/check-pr-fully-clean.py) also clears a standing NOT_CLEAN verdict
    when dated strictly after that verdict, provided no inline review comments
    from that bot remain live on the current head. An unavailable notice never
    clears a formal CHANGES_REQUESTED or REJECTED state.

    Copilot reviews a PR once (ai-config#3033), so its NOT_CLEAN on an older
    commit is released, as scripts/check-pr-fully-clean.py does, when the
    author answered every such review (`copilot_answered`) and another
    reviewer's clean verdict names the live head. A formal CHANGES_REQUESTED
    stays, whatever Copilot posts after it.
    """
    review_comments = review_comments or []
    comments = comments or []
    copilot_answers = [
        (c.get("createdAt") or "", c.get("authorAssociation") or "", c.get("body") or "")
        for c in comments
    ]
    # Each bot's negative reviews since its last clean one: (oid, date, body).
    # A dismissal or a bare approval of another review does not clear them.
    # A formal objection is stored with no oid, so no answer can match it.
    standing = {}
    states = {}
    unavailable_since = {}

    for c in comments:
        login = (c.get("author") or {}).get("login", "")
        if not login or not is_bot_login(login):
            continue
        c_body = c.get("body", "") or ""
        if is_reviewer_unavailable_notice(c_body):
            when = c.get("createdAt") or c.get("created_at") or ""
            norm_login = _normalize_bot_login_for_inline(login)
            if when >= unavailable_since.get(norm_login, ""):
                unavailable_since[norm_login] = when

    for r in reviews:
        login = (r.get("author") or {}).get("login", "")
        if not login or not is_bot_login(login):
            continue
        state = (r.get("state") or "").upper()
        if state == "DISMISSED":
            states.pop(login, None)
            continue
        submitted_at = r.get("submittedAt") or r.get("submitted_at") or ""
        if state in ("CHANGES_REQUESTED", "REJECTED"):
            standing.setdefault(login, []).append(("", submitted_at, ""))
            states[login] = (state, submitted_at)
            continue
        if state == "APPROVED":
            states[login] = ("APPROVED", submitted_at)
            continue

        raw_body = r.get("body", "") or ""

        oid = ((r.get("commit") or {}).get("oid") or "")
        is_negative_header = bool(COPILOT_NEGATIVE_HEADER.search(raw_body))
        is_not_clean_verdict = bool(NOT_CLEAN_VERDICT_RE.search(raw_body))
        is_suppressed_over_affirmative = bool(
            COPILOT_SUPPRESSED_BLOCK.search(raw_body) if COPILOT_AFFIRMATIVE_HEADER.search(raw_body) else False
        )
        is_negative = is_negative_header or is_not_clean_verdict or is_suppressed_over_affirmative
        if (
            is_negative_header
            and not is_not_clean_verdict
            and not is_suppressed_over_affirmative
            and copilot_is_empty_balanced_closer_look(raw_body)
            and not _has_live_inline_bot_item(review_comments, login, head_oid)
        ):
            if head_oid and oid and len(oid) >= ABBREV_SHA_LEN and head_oid.startswith(oid):
                states.pop(login, None)
                standing.pop(login, None)
            continue
        if is_negative:
            standing.setdefault(login, []).append((oid, submitted_at, raw_body))
            states[login] = ("NOT_CLEAN", submitted_at)
            continue

        if is_reviewer_unavailable_notice(raw_body):
            norm_login = _normalize_bot_login_for_inline(login)
            if submitted_at >= unavailable_since.get(norm_login, ""):
                unavailable_since[norm_login] = submitted_at
            continue

        is_affirmative = bool(
            (COPILOT_AFFIRMATIVE_HEADER.search(raw_body) and not COPILOT_SUPPRESSED_BLOCK.search(raw_body))
            or CLEAN_VERDICT_RE.search(raw_body)
        )
        if is_affirmative:
            if head_oid and oid and len(oid) >= ABBREV_SHA_LEN and head_oid.startswith(oid):
                states[login] = ("CLEAN", submitted_at)
                standing.pop(login, None)
            elif states.get(login) and states[login][0] == "CLEAN":
                states.pop(login, None)

    result = {}
    for login, (st, t) in states.items():
        if (
            st == "NOT_CLEAN"
            and _normalize_bot_login_for_inline(login) == "copilot"
            and _clean_verdict_names_head(comments, head_oid)
            and all(
                copilot_answered(copilot_answers, oid, when)
                and not _names_live_head(oid, body, head_oid)
                for oid, when, body in standing[login]
            )
        ):
            continue
        if st == "NOT_CLEAN" and not _has_live_inline_bot_item(review_comments, login, head_oid):
            norm_login = _normalize_bot_login_for_inline(login)
            if norm_login in unavailable_since:
                outage_when = unavailable_since[norm_login]
                # Parity with check-pr-fully-clean.py (outage_when > when):
                # An outage notice clears a standing not-clean review only when its
                # timestamp is strictly after that review's timestamp. If the outage
                # notice is untimestamped, or timestamps are tied, it cannot clear (fails closed).
                if (outage_when or "") > (t or ""):
                    continue
        result[login] = st
    return result


def payload_code_mask(body):
    """Byte-per-character mask: 1 where *body* is inside a code region.

    Covers fenced blocks (including an UNCLOSED fence, swallowed to end of
    text), CommonMark indented code blocks, and inline code spans -- the same
    three regions `scripts/lib/review_payload.py`'s `code_region_mask` covers,
    because the two must score the same artifact the same way. The
    indented-block test is correspondingly crude (it also catches indented
    list continuations) for the over-masking reason above.
    """
    lines = body.split("\n")
    fenced_lines = set()
    in_fence = False
    fence_char = ""
    fence_len = 0
    start_idx = 0
    for idx, line in enumerate(lines):
        m = PAYLOAD_FENCE_LINE_RE.match(line.rstrip("\r"))
        if not in_fence:
            if m:
                run, info = m.group("run"), m.group("info")
                # A backtick opener's info string may not contain a backtick.
                if run[0] == "`" and "`" in info:
                    continue
                in_fence, fence_char, fence_len, start_idx = True, run[0], len(run), idx
        elif m:
            run, info = m.group("run"), m.group("info")
            if run[0] == fence_char and len(run) >= fence_len and not info.strip():
                fenced_lines.update(range(start_idx, idx + 1))
                in_fence = False
    if in_fence:
        # Swallow an unclosed fence to end of text. Recording only its opener
        # line leaves the interior live, which fails in both directions: a
        # truncated review's quoted CLEAN template counts as a real verdict,
        # and a quoted NOT_CLEAN payload mints a finding no ARD round can
        # discharge.
        fenced_lines.update(range(start_idx, len(lines)))

    mask = bytearray(len(body))
    offset = 0
    for idx, line in enumerate(lines):
        end = offset + len(line)
        if idx in fenced_lines or line.startswith("    ") or line.startswith("\t"):
            mask[offset:end] = b"\x01" * (end - offset)
        offset = end + 1
    for m in PAYLOAD_CODE_SPAN_RE.finditer(body):
        mask[m.start():m.end()] = b"\x01" * (m.end() - m.start())
    return mask


def normalize_payload_verdict(raw):
    """Fold a payload `verdict` value to the form the frozensets above use."""
    return str(raw or "").strip().upper().replace("-", "_").replace(" ", "_")


def iter_payload_spans(body):
    """Yield `(start, end, data)` for every `review-data` opener at a readable
    position: a well-formed payload as `(start, end, dict)`, and one that
    could not be bounded as `(start, None, None)`.

    `end` is derived from `raw_decode`, never from a search for `-->`, so a
    finding whose own text contains that substring cannot shorten the span.
    Both readers of a payload -- the one that classifies it and the one that
    removes it from the prose -- take their boundaries from here, so the text
    blanked is exactly the text parsed.

    REPORTING THE FAILURES is what makes "the last valid payload wins" safe.
    Yielding only the valid ones cannot distinguish a body with one payload
    from a body whose real, final payload has a trailing comma and whose only
    parseable one is an earlier draft the reviewer had already corrected. The
    second silently degrades to the first, so a CLEAN quoted above a genuine
    NOT_CLEAN decided the merge (review finding, PR #3629).
    """
    if not body or not isinstance(body, str):
        return
    mask = payload_code_mask(body)
    for m in PAYLOAD_OPEN_RE.finditer(body):
        if mask[m.start()]:
            continue
        line_start = body.rfind("\n", 0, m.start()) + 1
        if body[line_start:m.start()].strip():
            continue
        json_start = m.end()
        while json_start < len(body) and body[json_start] in " \t\r\n":
            json_start += 1
        if json_start >= len(body) or body[json_start] != "{":
            yield m.start(), None, None
            continue
        try:
            data, end_idx = json.JSONDecoder().raw_decode(body, json_start)
        except ValueError:
            yield m.start(), None, None
            continue
        tail = end_idx
        while tail < len(body) and body[tail] in " \t\r\n":
            tail += 1
        if body[tail:tail + 3] != "-->":
            yield m.start(), None, None
            continue
        if isinstance(data, dict) and "verdict" in data:
            yield m.start(), tail + 3, data
        else:
            yield m.start(), None, None


def blank_comment_regions(text):
    """Replace every HTML comment in *text* with a space.

    Returns ``(blanked, payload_unreadable)``. The flag says a `review-data`
    opener was found that :func:`iter_payload_spans` could not bound, so some
    of that payload's text may have survived into *blanked*. The caller uses
    it to refuse a CLEAN reading while still honouring a not-clean one --- see
    :func:`classify_verdict_body`.

    A WELL-FORMED payload's span comes from :func:`iter_payload_spans`, so a
    literal `-->` inside its JSON cannot end the region early. An UNTERMINATED
    `<!--` is swallowed to end of text, which loses nothing a human could read
    anyway: everything after it is inside the comment. Any other comment,
    including a payload whose JSON will not parse, is blanked only as far as
    its own closer.

    THE FLAG RATHER THAN A WIDER BLANK, and the reasoning matters because the
    first cut got it backwards. An unparseable payload was swallowed to end of
    text on the argument that over-blanking is the safe direction, since a
    hidden verdict classifies ambiguous and ambiguous denies. That second
    clause is false: `evaluate` treats only `not-clean` and `stale` as vetoes,
    so an ambiguous bot verdict beside a standing human APPROVED review
    ALLOWS. Swallowing therefore discarded a reviewer's stated "needs more
    work" and let the merge through --- a fail-open built out of an
    over-cautious blank (review finding, PR #3629).

    So the asymmetry lives in what the text may CONCLUDE rather than in how
    much of it is erased. Leaked payload text can only manufacture a false
    CLEAN, which the flag refuses; prose that states a finding is left where
    the scan can still find it.
    """
    chars = list(text)
    for start, end, _ in iter_payload_spans(text):
        if end is not None:
            chars[start:end] = " " * (end - start)
    text = "".join(chars)

    out = []
    pos = 0
    unreadable = False
    while True:
        open_idx = text.find("<!--", pos)
        if open_idx < 0:
            out.append(text[pos:])
            return "".join(out), unreadable
        out.append(text[pos:open_idx])
        out.append(" ")
        # A `review-data` opener surviving the pass above is one
        # `iter_payload_spans` could not bound. Four reasons reach here:
        # invalid JSON, trailing text before the closer, a position the code
        # mask rejected, and one the line-start rule rejected. Its closer
        # cannot be located by searching for `-->`, since its own text may
        # contain that substring -- so some of it may survive the blank below,
        # and the flag is how the caller is told not to trust a CLEAN reading
        # of this section.
        #
        # The last two reasons carry a cost that is CHOSEN rather than
        # overlooked. A fenced example, or a sentence naming the format
        # mid-line, is benign, and flagging it denies an unrelated clean
        # headline elsewhere in the same section. Telling those apart means
        # asking whether the blank below actually fell short, which is the
        # terminator question this function exists not to answer -- so the
        # answer is the same one it gives everywhere else, and the reviewer
        # re-runs. `test_a_benign_payload_mention_withholds_a_clean_headline`
        # pins it so the cost stays visible, and refining it is ai-config#3691.
        if PAYLOAD_OPEN_RE.match(text, open_idx):
            unreadable = True
        close_idx = text.find("-->", open_idx + 4)
        if close_idx < 0:
            return "".join(out), unreadable
        pos = close_idx + 3


def extract_structured_review(body):
    """Return the LAST well-formed `review-data` payload in *body*, or None.

    Two properties are load-bearing, and both are the shared module's:

    * **The last valid payload wins.** The contract puts the authoritative
      payload after the verdict, and the reviewer persona template it is
      copied from hardcodes a CLEAN verdict -- so first-match-wins let a
      reviewer who quoted the template above their own payload publish a
      NOT_CLEAN review that scored clean.
    * **The opener must start its own line, outside every code region.**
      `payload_code_mask` decides the second half, because the caller's own
      blanking decides only part of the first: `evaluate_verdict` removes
      blockquote lines and CLOSED fences, and leaves an unclosed fence and
      every inline code span live. The line-start rule is what the mask
      cannot supply -- a payload written mid-sentence in ordinary prose
      ("reviewers must end with <!-- review-data: ... -->") sits in no code
      region at all. One to three spaces of indent stays readable, since four
      is a CommonMark indented code block the mask already covers: the review
      prompt once rendered the payload indented, and rejecting that spelling
      failed open by dropping a NOT_CLEAN payload.

    The JSON object is read with `raw_decode` rather than a non-greedy regex,
    so a finding's own text containing a literal close-brace-then-arrow
    substring cannot terminate the object early (ai-config#3054).
    """
    return read_payload_state(body)[0]


def read_payload_state(body):
    """Return `(last_valid_payload_or_None, unreadable)`.

    `unreadable` is True when any `review-data` opener at a readable position
    could not be bounded. A caller may still BLOCK on the payload it did get;
    it must not CLEAR on one, because the payload that would have decided the
    review may be the one that failed to parse.
    """
    found, unreadable = None, False
    for _start, end, data in iter_payload_spans(body):
        if end is None:
            unreadable = True
        else:
            found = data
    return found, unreadable


def payload_findings_malformed(payload):
    """True when `findings` is PRESENT but is not a list.

    A present-but-malformed field must never clear, only block: folding it to
    an empty list makes a type deviation do what an empty array does, which is
    the fail-open direction in a fail-closed gate.
    """
    if not payload:
        return False
    return "findings" in payload and not isinstance(payload["findings"], list)


def payload_is_blocking(payload):
    """True when the payload blocks: not-clean verdict, any finding, or a
    malformed `findings` field.

    Findings block regardless of the stated verdict: a reviewer that
    enumerates findings and then labels itself clean is contradicting itself,
    and the safe reading of a contradiction is the blocking one.
    """
    if not payload:
        return False
    if payload_findings_malformed(payload):
        return True
    findings = payload.get("findings")
    if isinstance(findings, list) and findings:
        return True
    verdict = normalize_payload_verdict(payload.get("verdict"))
    return verdict in PAYLOAD_NOT_CLEAN_VERDICTS


def payload_is_clean(payload):
    """True when the payload affirmatively clears.

    Requires all three: a clean verdict, a `findings` key that is present and
    a list, and that list empty. Requiring presence is the point -- the
    reviewer prompt says a CLEAN payload requires an empty findings array, and
    a payload that simply omits the key must not clear.
    """
    if not payload:
        return False
    if not isinstance(payload.get("findings"), list):
        return False
    if payload["findings"]:
        return False
    verdict = normalize_payload_verdict(payload.get("verdict"))
    return verdict in PAYLOAD_CLEAN_VERDICTS


def classify_verdict_body(body, head_oid, payload_stripped=False):
    """Classify one blanked, marker-bearing verdict body.

    `payload_stripped` says the caller removed a `review-data` opener from
    this body and left none behind --- see :func:`evaluate_verdict`, which
    deletes blockquoted lines and then closed fences before calling. Either
    pass can hide a payload, and the body cannot show that by itself, because
    the evidence is exactly what was deleted.
    """
    section = VERDICT_MARKER_RE.split(body, maxsplit=1)[1]
    # The verdict's own footer is the last "Reviewed commit:" line; earlier
    # occurrences may quote prior rounds. A format that prints the line
    # above the heading still gets a staleness check via the whole body.
    shas = REVIEWED_COMMIT_RE.findall(section) or REVIEWED_COMMIT_RE.findall(body)
    if shas and head_oid and not head_oid.startswith(shas[-1]):
        return "stale"
    # The reviewer's own machine-readable payload outranks the prose scan
    # below, as it does in `scripts/check-pr-fully-clean.py` (ai-config#3054,
    # #3628): a verdict phrase matched out of a retrospective or a negated
    # sentence must not override the verdict the reviewer actually published.
    # `schema_version` is the contract's version marker, so a payload carrying
    # it decides on its own; one without it can still BLOCK, but never clear
    # -- the asymmetry keeps a half-formed payload out of the allow path of a
    # fail-closed gate.
    #
    # Deliberately NOT identical to that sibling, which is why this does not
    # claim to be. Its `classify_verdict` runs a second, unconditional
    # `payload_is_clean` AFTER its prose scans, so a `schema_version`-absent
    # payload can clear there when the prose matches nothing. A gate that
    # refuses a merge is the wrong place to copy an extra allow path into, so
    # a payload here clears only through the one route below and never after
    # the prose scan.
    structured, payload_unreadable = read_payload_state(body)
    # `read_payload_state` reports an opener it tried to parse and could not.
    # It says nothing about one it never tried, which it skips for POSITION --
    # masked as code, or not alone on its line. `blank_comment_regions` is the
    # reader that sees those, so its flag is consulted here as well as over
    # the prose section below.
    #
    # Consulting it HERE is the point. Without it the two clean routes
    # disagreed: a benign mid-line mention denied a clean stated in prose (the
    # cost `test_a_benign_payload_mention_withholds_a_clean_headline` pins)
    # and did not deny a clean stated in a payload, because this block
    # returned before the prose path ever ran. A reviewer quoting a NOT_CLEAN
    # payload mid-sentence and publishing a CLEAN one therefore cleared, while
    # the same quote beside a prose headline did not (review finding, #3629).
    #
    # `payload_stripped` covers the positions neither reader can see. A
    # payload inside a CLOSED fence, or inside a blockquote, is deleted by the
    # caller before this function runs, so a body whose ONLY payload sat in
    # one arrives looking like a body that never had one, and a clean-reading
    # headline then decides unopposed. That is right when a live payload also
    # exists --- the fence or the quote held an example --- and wrong when it
    # does not, because either may be a formatting slip around the reviewer's
    # real verdict. Only the caller can tell those apart, so it passes the
    # answer in.
    _, body_unreadable = blank_comment_regions(body)
    payload_unreadable = payload_unreadable or body_unreadable or payload_stripped
    # A payload that neither clears nor blocks, such as `SKIPPED`, says the
    # review reached no verdict, so its prose may not clear either (ai-config#4426).
    if structured is not None:
        payload_unreadable |= normalize_payload_verdict(structured.get("verdict")) \
            not in PAYLOAD_CLEAN_VERDICTS | PAYLOAD_NOT_CLEAN_VERDICTS

    # Blocking first, and once: a payload that blocks does so whether or not
    # it carries `schema_version`, so the two tests the fast path used to run
    # separately collapse into this one. Clearing then needs all three of the
    # version marker, a payload that affirmatively clears, and no sibling
    # opener either reader could not bound.
    if payload_is_blocking(structured):
        return "not-clean"
    if (isinstance(structured, dict) and "schema_version" in structured
            and payload_is_clean(structured) and not payload_unreadable):
        return "clean"

    # Everything below is a scan of PROSE, so the payload's own JSON must not
    # reach it -- see `blank_comment_regions`. Stripping here rather than at
    # the top of the function is deliberate: the payload block above needs the
    # comment intact, and the staleness check reads a `Reviewed commit:` line
    # that a reviewer may legitimately place inside one.
    section, section_unreadable = blank_comment_regions(section)
    payload_unreadable = payload_unreadable or section_unreadable
    # The headline (first non-empty line under the heading) outranks later
    # prose, so "Ready for merge --- the concern that this wasn't ready is
    # resolved" classifies by its headline rather than its narrative.
    lines = [ln.strip() for ln in section.splitlines() if ln.strip()]
    headline = lines[0] if lines else ""
    for text in (headline, section):
        if NOT_CLEAN_VERDICT_RE.search(text):
            return "not-clean"
        if CLEAN_VERDICT_RE.search(text):
            # An unbounded payload may have leaked its own JSON into this
            # text, and that text can only ever manufacture a FALSE clean --
            # so the clean reading is withheld while the not-clean one above
            # is not. Downgrading to ambiguous rather than erasing the prose
            # is what keeps a reviewer's stated finding readable.
            return "ambiguous" if payload_unreadable else "clean"
    return "ambiguous"


def evaluate_verdict(comments, head_oid):
    """Classify the PR's review-verdict state.

    Returns one of: "clean", "not-clean", "stale", "ambiguous",
    "untrusted-clean", "none".

    The latest TRUSTED verdict (reviewer-login comment with an unquoted,
    unfenced `### Verdict` heading) governs. An untrusted verdict -- any
    other login, including the agent posting under the user's own -- can
    only tighten the result: a later untrusted not-clean/stale verdict
    (e.g. a human self-review) denies, but an untrusted clean or ambiguous
    comment never supersedes the trusted state, so a stray `### Verdict`
    heading in an ARD reply cannot launder a standing veto (nor block a
    legitimately clean merge). One exception, which retires no veto: a stale
    untrusted verdict that read clean on its own commit stops denying once
    the same login posts a later clean verdict whose `Reviewed commit:` names
    the current head (ai-config#5698).
    """
    trusted_state, trusted_idx = None, -1
    untrusted = []
    for idx, c in enumerate(comments):
        login = c.get("author", {}).get("login", "") or ""
        trusted = login.removesuffix("[bot]") in VERDICT_AUTHOR_LOGINS
        raw = c.get("body", "")
        # A blockquoted verdict (an ARD reply citing the review) is not a
        # verdict; fenced content (a comment showing the format) isn't either.
        unquoted = BLOCKQUOTE_LINE_RE.sub("", raw)
        blanked = FENCE_RE.sub("", unquoted)
        # A payload that EITHER strip removed, with none left behind, is the
        # reviewer's only one -- possibly its real verdict, wrapped in a stray
        # fence or quoted back at itself. `classify_verdict_body` cannot see
        # this: the evidence is the text just deleted.
        #
        # Compared against `raw` rather than `unquoted`, because the
        # blockquote strip runs FIRST and hides a payload from the comparison
        # exactly as the fence strip does. Anchoring on `unquoted` measured
        # only the second pass, so a sole blockquoted NOT_CLEAN payload was
        # already gone before the check began (review finding, #3629).
        #
        # Firing only when NOTHING survives is what keeps this narrow: a
        # reviewer quoting an earlier round's payload while publishing its own
        # still clears, since its own payload is in `blanked`.
        stripped = (PAYLOAD_OPEN_RE.search(raw) is not None
                    and PAYLOAD_OPEN_RE.search(blanked) is None)
        if VERDICT_MARKER_RE.search(blanked):
            if trusted:
                trusted_state = classify_verdict_body(blanked, head_oid, stripped)
                trusted_idx = idx
            else:
                state = classify_verdict_body(blanked, head_oid, stripped)
                # What a stale verdict said about the commit it names, and
                # whether a clean one explicitly names the head: only those
                # two let a re-review retire an old verdict (#5698).
                said = (classify_verdict_body(blanked, None, stripped)
                        if state == "stale" else state)
                shas = REVIEWED_COMMIT_RE.findall(blanked)
                names_head = bool(shas and head_oid
                                  and head_oid.startswith(shas[-1]))
                untrusted.append((idx, login, state, said, names_head))
        elif trusted and VERDICT_MARKER_RE.search(unquoted):
            # The reviewer's own verdict heading was swallowed by a fence
            # (e.g. an unclosed code block): unreadable, so fail toward
            # ambiguity rather than treating the round as verdict-free.
            trusted_state, trusted_idx = "ambiguous", idx
    # A stale untrusted verdict that read CLEAN on its own commit is
    # superseded by a later CLEAN verdict from the same login whose
    # `Reviewed commit:` names the current head: that login reviewed again,
    # so the old one adds nothing. Without this, a fallback self-review on an
    # earlier head denied every later head until someone deleted the comment
    # (ai-config#5698, lds#2565). A stale not-clean or ambiguous verdict still
    # binds, since its findings may apply to code still in the head, and an
    # ambiguous or commit-less re-review never supersedes anything.
    rereviewed = {}
    for idx, login, state, _said, names_head in untrusted:
        if state == "clean" and names_head:
            rereviewed[login] = idx
    for idx, login, state, said, _names_head in untrusted:
        if idx <= trusted_idx or state not in ("not-clean", "stale"):
            continue
        if (state == "stale" and said == "clean"
                and rereviewed.get(login, -1) > idx):
            continue
        return state
    if trusted_state:
        return trusted_state
    if any(entry[2] == "clean" for entry in untrusted):
        return "untrusted-clean"
    return "none"


def extract_actions_run_id(check):
    url = check.get("detailsUrl") or check.get("details_url") or check.get("html_url") or ""
    m = ACTIONS_RUN_ID_RE.search(url)
    if m:
        try:
            return int(m.group(1))
        except (ValueError, TypeError):
            pass
    return None


# Runs that evaluate a PR, which may stand in for each other. A `push` run tests
# the branch alone, so it never excuses a PR run. Same grouping as `_event_group`
# in scripts/check-pr-fully-clean.py.
PR_COMPATIBLE_EVENTS = {"pull_request", "pull_request_target", "workflow_dispatch"}
# One API call each. Together they must fit this hook's own time limit, since a
# hook that times out blocks nothing.
MAX_RUN_LOOKUPS = 6
RUN_LOOKUP_SECONDS = 2


def read_run_origin(repo, run_id, cwd):
    """(workflow file, event group) of an Actions run, or None when it cannot be read."""
    try:
        result = run_gh(
            ["api", f"repos/{repo}/actions/runs/{run_id}", "--jq", "[.path, .event] | @tsv"],
            cwd, timeout=RUN_LOOKUP_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return None
    path, _, event = result.stdout.strip().partition("\t")
    if result.returncode != 0 or not path or not event:
        return None
    return path, "pr" if event in PR_COMPATIBLE_EVENTS else event


def mark_cancelled_after_pass(rollup, repo, cwd):
    """Set `sameJobPassed` on each cancelled run whose own job also passed on this head.

    "Own job" is the same job name, workflow file and event group, read from the
    runs themselves: a rollup's workflow name is only a display name, and may be
    missing. The run id is no part of it, since a re-run keeps its run's id, so
    two jobs of one run that share a name count as one, as in the checker.
    `evaluate()` then excuses the cancelled run whichever ran last
    (ai-config#7129). A run that cannot be read is never marked, which leaves
    the later-success rule in force.
    """
    origins = {}

    def origin(check):
        """(workflow file, event group) of the check's run, or None when unknown."""
        run_id = extract_actions_run_id(check)
        if run_id is None:
            return None
        if run_id not in origins:
            if len(origins) >= MAX_RUN_LOOKUPS:
                return None
            origins[run_id] = read_run_origin(repo, run_id, cwd)
        return origins[run_id]

    passes = {}
    for check in rollup:
        if check.get("conclusion") == "SUCCESS":
            passes.setdefault(check.get("name"), []).append(check)
    for check in rollup:
        candidates = passes.get(check.get("name"), [])
        if check.get("conclusion") != "CANCELLED" or not candidates:
            continue
        own = origin(check)
        check["sameJobPassed"] = own is not None and any(origin(c) == own for c in candidates)


# A maintainer's comment on a PR is feedback until a push answers it. Ezra,
# 2026-10-17: sds#278 merged with two of his suggestions unread and pds#196
# nearly did, because no gate re-listed comments right before the merge call.
MAINTAINER_FEEDBACK_EXEMPT_RE = re.compile(
    r"/?(?:ai-config:)?(?:mwc|maw|merge(?:[- ]it)?|lgtm|approved?"
    r"|looks good|ship it)(?: ?#?(?:all|\d+))?[.!]?",
    re.IGNORECASE,
)


# Copy of scripts/lib/maintainer_feedback.py REVIEW_COMMENT_RE (pinned by
# scripts/test_maintainer_feedback.py): an agent's review posted under the
# maintainer's login is a review, not feedback.
REVIEW_COMMENT_RE = re.compile(
    r"\A\s*Independent review of head\s+`?[0-9a-f]{7,40}`?(?![0-9a-z])"
    r"|<!--\s*review-data:"
    r"|\A\s*<!-- review-claim(?:-done)?: ",
    re.IGNORECASE,
)


def _configured_maintainers():
    """Comma-separated maintainer logins: `MAINTAINER_LOGINS`, else the
    "maintainers" list in the JSON file `AI_CONFIG_LOCAL` names (default
    `~/.config/ai-config/local.json`, see `ai-config.local.example.json`),
    else `d-morrison`, the repo owner, so an unconfigured install keeps its
    behaviour, plus `_session_login()` in a cloud container. A missing file
    or an absent or empty list is "unconfigured"; a file that exists but is
    unreadable, is not a JSON object, or holds anything but a list of
    non-empty strings warns on stderr and falls back too.
    Standalone: hooks are staged one file at a time and cannot import a
    sibling module."""
    raw = os.environ.get("MAINTAINER_LOGINS")
    if raw is not None:
        return raw
    path = os.path.expanduser(
        os.environ.get("AI_CONFIG_LOCAL") or "~/.config/ai-config/local.json")
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                names = json.load(fh).get("maintainers", [])
            if not isinstance(names, list) or not all(
                    isinstance(n, str) and n.strip() for n in names):
                raise ValueError('"maintainers" must be a list of login strings')
            if names:
                return ",".join(names)
        except (OSError, ValueError, AttributeError) as err:
            print(f"ai-config: ignoring {path}: {err}", file=sys.stderr)
    return ",".join(x for x in ("d-morrison", _session_login()) if x)


@functools.lru_cache(maxsize=None)
def _session_login():
    """The GitHub login a cloud session acts as, or "" outside one.

    A cloud container (`CLAUDE_CODE_REMOTE=true`) holds a token for the user's
    own account, so the user's PR comments and the agent's replies share that
    login, and the agent's are told apart by their footer. Without it the
    unconfigured default missed the user's comments from that account, and a
    PR they had commented on still read as clean (ai-config#6321). Any `gh`
    trouble warns on stderr and adds nothing, so the default is never worse
    than `d-morrison` alone. Asked once per process, a failure included, since a
    hung `gh` costs 15 s each time (ai-config#6338)."""
    if os.environ.get("CLAUDE_CODE_REMOTE", "").lower() != "true":
        return ""
    try:
        out = subprocess.run(["gh", "api", "user", "--jq", ".login"],
                             capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"ai-config: could not read the session's GitHub login: {err}",
              file=sys.stderr)
        return ""
    login = out.stdout.strip()
    if out.returncode != 0 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", login):
        detail = (out.stderr or out.stdout).strip()[:200]
        print(f"ai-config: could not read the session's GitHub login: {detail}",
              file=sys.stderr)
        return ""
    return login


def maintainer_logins():
    raw = _configured_maintainers()
    return {x.strip().lower() for x in raw.split(",") if x.strip()}


def _words(line):
    """The letters and digits of one line, so no mark, space or case matters.
    A code-fence line holds none: "```suggestion" says nothing."""
    text = line.lstrip("> \t")
    return "" if text.startswith(("```", "~~~")) else "".join(re.findall(r"[^\W_]+", text.lower()))


def _own_lines(item):
    """The lines of `item` that hold words, without the lines it quotes from
    someone else, unless it holds nothing but quotes."""
    lines = [line.strip() for line in item.splitlines() if _words(line)]
    return [line for line in lines if not line.startswith(">")] or lines


def _answers(reply, item):
    """True when `reply` block-quotes (`> `) the words of a line of `item`, or
    12 or more characters of them, so that one shared word does not count. An
    item with no words ("??") cannot be quoted, so any reply answers it. The
    quote says which item the reply answers, so this reads the text and not the
    rendered Markdown: a `> ` line inside a code block names the item too."""
    lines = [_words(line) for line in _own_lines(item)]
    quoted = [_words(line) for line in reply.splitlines()
              if line.lstrip().startswith(">")]
    return not lines or any(
        q in lines or len(q) >= 12 and any(q in line for line in lines)
        for q in quoted)


def unread_maintainer_feedback(pr_data):
    """Descriptions of maintainer items that no agent reply has answered yet.

    Input: the PR as `gh pr view --json` returns it, plus `reviewComments`
    (`pulls/<n>/comments` entries with `createdAt`, `author`, `body`).
    Output: one `"<kind> by <login> at <timestamp>, opening "> <line>""`
    string per item, empty when none.

    An item is answered only by a later agent reply that quotes a line of it:
    an item under a maintainer login whose body carries the agent footer
    (`AGENT_REPLY_RE`) and is not itself a head review. Before ai-config#5587
    any later agent post answered every item, a note about CI included. One
    quoted line answers the whole item, so whether each point in it was met is
    still for the reader. A push answers nothing, since a merge of the base
    branch is a push too (ai-config#5577; the rule before was "newer than the
    head commit", ai-config#4611).

    Skipped as not feedback: a blank body (an Approve click with no text), a
    body with the agent-disclosure marker, a bare grant or approval, and an
    agent's head review. A payload without `commits` reports nothing, as
    before; the real fetch always supplies it.
    """
    commits = pr_data.get("commits") or []
    if not commits or not commits[-1].get("committedDate"):
        return []
    logins = maintainer_logins()
    items = (
        [("comment", c.get("author"), c.get("createdAt"), c.get("body"))
         for c in pr_data.get("comments") or []]
        + [("review", r.get("author"), r.get("submittedAt"), r.get("body"))
           for r in pr_data.get("reviews") or []]
        + [("inline comment", c.get("author"), c.get("createdAt"), c.get("body"))
           for c in pr_data.get("reviewComments") or []]
    )
    mine = []
    for kind, author, when, body in items:
        login = ((author or {}).get("login") or "").lower().removesuffix("[bot]")
        if login in logins:
            mine.append((kind, login, when or "", body or ""))
    replies = [(when, body) for _, _, when, body in mine
               if AGENT_REPLY_RE.search(body) and not REVIEW_COMMENT_RE.search(body)]
    found = []
    for kind, login, when, body in mine:
        if any(sent > when and _answers(reply, body) for sent, reply in replies):
            continue
        text = body.strip()
        if not text or AGENT_AUTHORSHIP_RE.search(body) or MAINTAINER_FEEDBACK_EXEMPT_RE.fullmatch(text) \
                or REVIEW_COMMENT_RE.search(body):
            continue
        opening = (_own_lines(text) or [text])[0].lstrip("> ")[:80]
        found.append(f'{kind} by {login} at {when}, opening "> {opening}"')
    return found


REVIEW_THREADS_QUERY = (
    "query($owner:String!,$name:String!,$n:Int!,$endCursor:String){"
    "repository(owner:$owner,name:$name){pullRequest(number:$n){"
    "reviewThreads(first:100,after:$endCursor){"
    "pageInfo{hasNextPage endCursor}"
    "nodes{isResolved isOutdated path line}}}}}"
)
REVIEW_THREADS_JQ = (
    "[.data.repository.pullRequest.reviewThreads.nodes[]? | "
    "{isResolved, isOutdated, path, line}]"
)


def unresolved_review_threads(pr_data):
    """`path:line` of each inline review thread that is neither resolved nor
    outdated (`?` when GitHub reports no line). Matches what
    `check-pr-fully-clean.py` counts as open; a payload without
    `reviewThreads` reports nothing, and the real fetch always supplies it."""
    return [
        f"{t.get('path') or '?'}:{t.get('line') if t.get('line') is not None else '?'}"
        for t in pr_data.get("reviewThreads") or []
        if not t.get("isResolved") and not t.get("isOutdated")
    ]


def typed_override(transcript_path):
    """True when the user typed the merge override phrase in this session.

    Reuses `typed_override` from the sibling hook
    `block-merge-without-clean-checker.py`, so both hooks accept the same
    words ("merge it anyway", "merge them anyway", "override the merge
    check") from the same sources: a user-role text block or a relayed
    `<cited author="user">` entry, never an agent's note, negation-aware.
    The sibling is found through `realpath(__file__)`, which resolves a
    staged symlink back to this repo's `hooks/` directory. Fails closed:
    no transcript, or a sibling that cannot load, means no override.
    """
    if not transcript_path or not os.path.isfile(transcript_path):
        return False
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                        "block-merge-without-clean-checker.py")
    try:
        spec = importlib.util.spec_from_file_location("_sib_block_merge", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return bool(module.typed_override(transcript_path))
    except Exception as exc:
        print(f"enforce-mwc-review-gate: cannot read the merge override ({exc}); "
              "pending checks still block", file=sys.stderr)
        return False


def _block_merge_sibling(key):
    """Load the sibling hook `block-merge-without-clean-checker.py` by its
    real path, so a staged symlink still finds it. Raises on failure."""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                        "block-merge-without-clean-checker.py")
    spec = importlib.util.spec_from_file_location(key, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fully_clean_in_transcript(payload, pr_data):
    """True when the transcript holds an accepted FULLY CLEAN line for this
    PR's live head, read by the sibling hook's `evidence` (round 8).
    Fails toward False, which makes an mwr merge run the live re-checks."""
    try:
        url_match = PR_URL_RE.search((pr_data or {}).get("url", "") or "")
        head_oid = ((pr_data or {}).get("headRefOid") or "").strip()
        path = (payload or {}).get("transcript_path") or ""
        if not url_match or not head_oid or not path or not os.path.isfile(path):
            return False
        module = _block_merge_sibling("_sib_block_merge_clean")
        return bool(module.fully_clean_on(module.evidence(path), url_match.group(1),
                                          int(url_match.group(2)), head_oid))
    except Exception as exc:
        print(f"enforce-mwc-review-gate: cannot read the FULLY CLEAN line ({exc}); "
              "an mwr merge runs the live re-checks", file=sys.stderr)
        return False


def mwr_cleared(payload, pr_data):
    """True when the user's typed `mwr`/`mwrs` covers this PR and the
    transcript holds the checker's MERGE-READY line for its live head
    (ai-config#3946).

    Delegates to `mwr_clears` in the sibling hook
    `block-merge-without-clean-checker.py`, so both gates credit the same
    line from the same sources under the same grant. The repository and
    number come from the fetched PR's URL and the sha from its live
    `headRefOid`, so a line for an older head does not match. Fails closed:
    any error, a missing transcript or an unloadable sibling is False.
    """
    try:
        url_match = PR_URL_RE.search((pr_data or {}).get("url", "") or "")
        head_oid = ((pr_data or {}).get("headRefOid") or "").strip()
        if not url_match or not head_oid or not isinstance(payload, dict):
            return False
        module = _block_merge_sibling("_sib_block_merge_mwr")
        return bool(module.mwr_clears(payload, url_match.group(1),
                                      int(url_match.group(2)), head_oid))
    except Exception as exc:
        print(f"enforce-mwc-review-gate: cannot read the mwr grant ({exc}); "
              "the review gate applies", file=sys.stderr)
        return False


def mwr_route_denial(payload, repo, number, sha, mcp, tool_input):
    """Return "" when this merge may proceed on its route, else the deny reason (round 12).

    Under an mwr grant with no other authority (`mwr_only_grant` in the
    sibling `block-merge-without-clean-checker.py`), the only route is the
    MCP merge tool with a strict input (`mwr_route_problem` there, which
    reads `mwr_mcp_input_problem` in no-unauthorized-merge.py). A shell
    merge (gh, gh api, curl) is refused, since the free-form command is read
    differently by these hooks than by gh, curl or the server. Ordinary and
    mwc merges are unchanged here; a merge that the MERGE-READY line credits
    under another grant is route-checked in `decide`
    (`mwr_credit_route_denial`, round 13). An error reading the grant
    writes one stderr line and returns "". The backstop is then
    `block-merge-without-clean-checker.py`, whose own route check
    (`mwr_route_problem`) fails closed. no-unauthorized-merge.py is not
    one: it returns early when the agent sets `ALLOW_MERGE=1` or an
    `allow_merge` input key, before its mwr route rule runs.
    """
    try:
        module = _block_merge_sibling("_sib_block_merge_mwr_route")
        pin = sha.lower() if isinstance(sha, str) and SHA40_RE.match(sha.lower()) else None
        if not module.mwr_only_grant(payload, repo, number, pin):
            return ""
        problem = module.mwr_route_problem(
            module.MCP_MERGE_TOOL if mcp else "Bash", tool_input)
    except Exception as exc:
        print(f"enforce-mwc-review-gate: cannot read the mwr route rule ({exc}); "
              "no-unauthorized-merge.py still gates the route", file=sys.stderr)
        return ""
    if not problem:
        return ""
    return f"Strict Merge Control Policy: merging {repo}#{number} under `mwr`: {problem}"


def mwr_credit_route_denial(pr_data, route):
    """Return "" when a merge the MERGE-READY line credits uses the strict MCP
    route, else the deny reason (round 13).

    `route` is `(mcp, tool_input)` from `main`; None is read as a shell
    route. Applies under any grant, since the line skips the review verdict
    whoever granted the merge; `mwr_route_problem` in the sibling
    `block-merge-without-clean-checker.py` judges the input. Fails closed:
    any error is a denial.
    """
    url_match = PR_URL_RE.search((pr_data or {}).get("url", "") or "")
    target = f"{url_match.group(1)}#{url_match.group(2)}" if url_match else "this PR"
    mcp, tool_input = route if route else (False, None)
    try:
        module = _block_merge_sibling("_sib_block_merge_mwr_credit_route")
        problem = module.mwr_route_problem(
            module.MCP_MERGE_TOOL if mcp else "Bash", tool_input)
    except Exception as exc:
        problem = f"the strict-input rule could not run ({exc})."
    if not problem:
        return ""
    return (f"Strict Merge Control Policy: merging {target} under `mwr`: {problem} "
            "A merge credited by the MERGE-READY line takes this route whatever "
            "other grant covers it; only a FULLY CLEAN line for the pinned head, or "
            "the user's typed override, keeps every route.")


def mwr_only(payload, pr_data):
    """True when an `mwr` grant covers this PR and no other user-given
    authority does (round 9): no typed `mwc`, never the `.mwc` marker, and no
    named, standing or infra-PR grant (round 10). Read by `mwr_only_grant`
    in the sibling hook `block-merge-without-clean-checker.py`, with the
    live `headRefOid` for the infra-PR grant. Then a FULLY CLEAN line does
    not skip the live re-checks. Fails closed: an error is True, so the
    merge runs the live re-checks."""
    try:
        url_match = PR_URL_RE.search((pr_data or {}).get("url", "") or "")
        if not url_match or not isinstance(payload, dict):
            return False
        head_oid = ((pr_data or {}).get("headRefOid") or "").strip() or None
        module = _block_merge_sibling("_sib_block_merge_mwr_only")
        return bool(module.mwr_only_grant(payload, url_match.group(1),
                                          int(url_match.group(2)), head_oid))
    except Exception as exc:
        print(f"enforce-mwc-review-gate: cannot read the mwr or mwc grant ({exc}); "
              "the live re-checks run", file=sys.stderr)
        return True


# Merge-time re-checks for an mwr merge (round 7). The checker's `--mwr` run
# pins a head sha, but the merge happens later, against live state: a review
# can be dismissed, or the base retargeted, after the MERGE-READY line was
# printed. These read live data fetched by `fetch_mwr_live` in the same hook
# call as the merge, and every missing or malformed field denies.
MWR_BLOCKING_REVIEW_STATES = ("DISMISSED", "CHANGES_REQUESTED", "REJECTED")
MWR_CI_DIR = ".github/"
# The root AGENTS.md holds the repository's amwr marker; an mwr merge never
# changes it, so it cannot switch the marker on.
MWR_AMWR_FILE = "agents.md"
# This hook has 30 seconds (hooks.json), and a hook that runs out of time does
# not block. The workflow reads stop well before that, which denies.
MWR_WORKFLOW_SECONDS = 12
MWR_WORKFLOW_CALL_SECONDS = 5
# With more workflow files than this, the files come from one download of the
# repository's archive. gha's 256 (2027-01-01), read one call each, took 10 to
# 12 seconds, so they often outlasted the limit above (ai-config#7987).
MWR_ARCHIVE_ABOVE = 50
# GitHub's compare endpoint lists at most this many changed files.
MWR_COMPARE_FILES_CAP = 300
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


def _ci_scripts():
    """`scripts/lib/ci_scripts.py`, the rule the checker's `--mwr` run uses.
    Raises on failure, which both callers turn into a denial."""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                        "..", "scripts", "lib", "ci_scripts.py")
    spec = importlib.util.spec_from_file_location("_mwr_ci_scripts", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mwr_live_problem(pr_data):
    """The reason an mwr merge must not proceed on live data, or "" when it may.

    Reads `pr_data["mwrLive"]`, which `decide` fills from `fetch_mwr_live`
    just before evaluating under mwr. Fails closed: an absent, malformed or
    errored live read is a problem, never a pass.
    """
    live = (pr_data or {}).get("mwrLive")
    if not isinstance(live, dict):
        return "the live PR state for the mwr re-checks was not read."
    if live.get("error"):
        return f"the live PR state could not be read ({live.get('error')})."
    pinned = ((pr_data or {}).get("headRefOid") or "").strip().lower()
    head = str(live.get("headSha") or "").strip().lower()
    base = str(live.get("baseSha") or "").strip().lower()
    if not SHA40_RE.match(pinned) or not SHA40_RE.match(head) or head != pinned:
        return (f"the live head ({head or 'unknown'}) is not the pinned head "
                f"({pinned or 'unknown'}) the MERGE-READY line names.")
    if not SHA40_RE.match(base):
        return "the live base sha could not be read."
    reviews = live.get("reviews")
    if not isinstance(reviews, list):
        return "the PR's reviews could not be read."
    for review in reviews:
        if not isinstance(review, dict) or not isinstance(review.get("state"), str):
            return "a review on the PR has no readable state."
        state = review["state"].upper()
        if state in MWR_BLOCKING_REVIEW_STATES:
            who = review.get("login") or "an unknown author"
            return (f"the PR has a {state} review from {who}; mwr never merges past "
                    "a dismissed or objecting review. Ask the user to type `mwc` "
                    "for it; do not create an mwc grant yourself.")
    problem = _mwr_files_problem(live, live.get("repo"), "live base")
    if problem:
        return problem
    # `defaultBranch` is None when the live base is the default branch.
    if "defaultBranch" not in live:
        return "the comparison with the default branch was not read."
    default = live["defaultBranch"]
    if default is None:
        return ""
    if not isinstance(default, dict):
        return "the comparison with the default branch could not be read."
    return _mwr_files_problem(default, live.get("repo"), "default branch")


def _mwr_files_problem(read, repo, base_name):
    """The reason the files that READ holds rule out an mwr merge, or "".

    READ is one `_fetch_mwr_base` result, and BASE_NAME says in the message
    which branch the pinned head was compared with.
    """
    # One entry per compare file object: its path, then a rename's previous
    # path. The cap counts entries, so a rename counts once, and both of its
    # names are checked against .github/.
    files = read.get("files")
    if not isinstance(files, list) or not all(
            isinstance(f, list) and f and all(isinstance(n, str) and n for n in f)
            for f in files):
        return f"the changed files between the {base_name} and the pinned head could not be read."
    if not files:
        return f"no changed files were read between the {base_name} and the pinned head."
    if len(files) >= MWR_COMPARE_FILES_CAP:
        return (f"the compare file list reached the endpoint's cap ({MWR_COMPARE_FILES_CAP}), "
                f"so a change under {MWR_CI_DIR} cannot be ruled out.")
    ci_root = MWR_CI_DIR.rstrip("/")
    edits = sorted({n for f in files for n in f
                    if n.lower() == ci_root or n.lower().startswith(MWR_CI_DIR)})
    if edits:
        shown = ", ".join(edits[:5]) + (" ..." if len(edits) > 5 else "")
        return (f"against the {base_name}, the PR changes {shown}; mwr never merges a PR "
                "that edits CI. Ask the user to type `mwc` for it, which still needs "
                "a clean review; do not create an mwc grant yourself.")
    marker_edits = sorted({n for f in files for n in f if n.lower() == MWR_AMWR_FILE})
    if marker_edits:
        return (f"against the {base_name}, the PR changes the root {marker_edits[0]}, "
                "which holds the repository's amwr marker; mwr never merges that. "
                "Ask the user to type `mwc` for it, which still needs a clean "
                "review; do not create an mwc grant yourself.")
    return _mwr_ci_script_problem(read.get("workflows"), repo, base_name,
                                  {n for f in files for n in f})


def _mwr_ci_script_problem(workflows, repo, base_name, names):
    """The reason the changed NAMES rule out an mwr merge because WORKFLOWS,
    the ones of the branch BASE_NAME, run one of them, or "" (ai-config#5981)."""
    if not isinstance(repo, str) or not repo or not isinstance(workflows, dict) or not all(
            isinstance(text, str) for text in workflows.values()):
        return f"the {base_name}'s workflow files could not be read."
    try:
        edits = _ci_scripts().ci_files(names, workflows, repo)
    except Exception as exc:  # fail closed
        return f"the files that CI runs could not be worked out ({exc})."
    if not edits:
        return ""
    shown = ", ".join(edits[:5]) + (" ..." if len(edits) > 5 else "")
    return (f"the PR changes {shown}, which the {base_name}'s own CI runs or reads; "
            "mwr never merges a PR that can change its own checks. Ask the user to "
            "type `mwc` for it, which still needs a clean review; do not create an "
            "mwc grant yourself.")


def fetch_mwr_workflows(repo, base, cwd):
    """BASE's workflow files as path to text. Raises on any failed, partial
    or late read.

    A long list comes from one archive download. A file that the archive does
    not hold unchanged, or every file when the download fails, is read by its
    own call, within the same time limit."""
    import base64
    import time
    from concurrent.futures import ThreadPoolExecutor
    deadline = time.monotonic() + MWR_WORKFLOW_SECONDS

    def read(path):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("reading the base's workflow files took too long")
        body, error = _gh_rest_json(path, cwd, timeout=min(left, MWR_WORKFLOW_CALL_SECONDS))
        if error:
            raise RuntimeError(error)
        return body

    entries = _ci_scripts().workflow_entries(read(f"repos/{repo}/git/trees/{base}?recursive=1"))
    found = {}
    if len(entries) > MWR_ARCHIVE_ABOVE:
        found = _archive_workflows(repo, base, entries, deadline, cwd)
    rest = [e for e in entries if e["path"] not in found]
    with ThreadPoolExecutor(max_workers=8) as pool:
        blobs = list(pool.map(lambda e: read(f"repos/{repo}/git/blobs/{e['sha']}"), rest))
    found.update((e["path"], base64.b64decode(b["content"])) for e, b in zip(rest, blobs))
    return {path: content.decode("utf-8", "replace") for path, content in found.items()}


def _archive_workflows(repo, base, entries, deadline, cwd):
    """The workflow ENTRIES that one archive download of BASE holds unchanged,
    as path to bytes. A failed download gives {}, and the caller then reads
    each file by its own call, so no file is skipped."""
    import time
    try:
        result = run_gh(["api", f"repos/{repo}/tarball/{base}"], cwd,
                        timeout=min(max(deadline - time.monotonic(), 0), MWR_WORKFLOW_CALL_SECONDS),
                        binary=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.decode("utf-8", "replace"))
        return _ci_scripts().archive_blobs(result.stdout, entries, deadline)
    except Exception as exc:
        print(f"enforce-mwc-review-gate: cannot use the archive of {repo} ({exc}); "
              "reading each workflow file by itself", file=sys.stderr)
        return {}


def _fetch_mwr_base(repo, base, pinned, cwd):
    """What PINNED changes against the commit BASE, and BASE's workflows.

    `files` holds one list per file object of `compare/<base>...<pinned>` (its
    path, then a rename's previous path), and `workflows` is the result of
    `fetch_mwr_workflows`. Raises on any failed or malformed read.
    """
    # On the compare route `per_page` pages the commits, not the files:
    # GitHub returns the whole file list on the first page, "up to 300
    # changed files for the entire comparison" (REST docs, "Compare two
    # commits", 2026-11-20). So one page is enough, and a list that
    # reaches 300 may be cut short, which `_mwr_files_problem` refuses
    # (MWR_COMPARE_FILES_CAP). The read has a limit of its own, since a hook
    # that runs out of time does not block.
    compare, error = _gh_rest_json(
        f"repos/{repo}/compare/{base}...{pinned}?per_page=1", cwd,
        timeout=MWR_WORKFLOW_CALL_SECONDS)
    if error:
        raise RuntimeError(error)
    raw_files = compare.get("files") if isinstance(compare, dict) else None
    if not isinstance(raw_files, list):
        raise RuntimeError("the compare route returned no file list")
    files = []
    for f in raw_files:
        if not isinstance(f, dict) or not isinstance(f.get("filename"), str):
            raise RuntimeError("a compare file entry has no filename")
        names = [f["filename"]]
        if f.get("previous_filename"):
            names.append(str(f["previous_filename"]))
        files.append(names)
    return {"files": files, "workflows": fetch_mwr_workflows(repo, base, cwd)}


def _branch_tip(repo, branch, cwd):
    """The sha at the tip of BRANCH; raises when it cannot be read. A bare name
    in the compare route could also be read as a tag of the same name."""
    from urllib.parse import quote
    body, error = _gh_rest_json(f"repos/{repo}/branches/{quote(branch, safe='')}", cwd,
                                timeout=MWR_WORKFLOW_CALL_SECONDS)
    if error:
        raise RuntimeError(error)
    sha = str(body["commit"]["sha"]).lower()
    if not SHA40_RE.match(sha):
        raise RuntimeError(f"the tip of {branch} is not a sha")
    return sha


def fetch_mwr_live(pr_data, cwd):
    """Read, at merge time, the live data `mwr_live_problem` checks.

    Returns a dict with `headSha` and `baseSha` (from `pulls/N`), `reviews`
    (every review, not only each reviewer's latest, with its state),
    `repo`, and `files` and `workflows` for the live base (`_fetch_mwr_base`).
    `defaultBranch` holds the same two for the repository's default branch, or
    None when that is the live base. Any failed or malformed read gives
    {"error": reason}; never a partial dict read as clean.
    """
    from concurrent.futures import ThreadPoolExecutor
    try:
        url_match = PR_URL_RE.search((pr_data or {}).get("url", "") or "")
        pinned = ((pr_data or {}).get("headRefOid") or "").strip().lower()
        if not url_match or not SHA40_RE.match(pinned):
            return {"error": "the PR's repository, number or pinned head is unknown"}
        repo, number = url_match.group(1), url_match.group(2)
        pr, error = _gh_rest_json(f"repos/{repo}/pulls/{number}", cwd)
        if error:
            return {"error": error}
        if not isinstance(pr, dict):
            return {"error": "pulls/N answered something other than an object"}
        head = str(((pr.get("head") or {}).get("sha")) or "")
        base = str(((pr.get("base") or {}).get("sha")) or "")
        reviews_raw, error = _gh_rest_json(
            f"repos/{repo}/pulls/{number}/reviews?per_page=100", cwd, paginate=True)
        if error:
            return {"error": error}
        if not isinstance(reviews_raw, list):
            return {"error": "the reviews route answered something other than a list"}
        reviews = []
        for r in reviews_raw:
            if not isinstance(r, dict):
                return {"error": "a review is not an object"}
            reviews.append({"state": r.get("state"),
                            "login": ((r.get("user") or {}).get("login")) or ""})
        if not SHA40_RE.match(base.lower()):
            return {"error": "the live base sha is missing"}
        # The base is read here, in the hook, and the merge call does not pin
        # it: GitHub merges into whatever base the PR has when the merge
        # lands. So a background `gh pr edit --base main` could move the PR
        # off a decoy base between this read and the merge, and land a CI
        # change that the decoy already held (ai-config#5983). The default
        # branch is therefore compared as well whenever it is not the base. A
        # later move to a third branch is not covered.
        base_ref = (pr.get("base") or {}).get("ref")
        default = ((pr.get("base") or {}).get("repo") or {}).get("default_branch")
        if not (isinstance(base_ref, str) and base_ref and isinstance(default, str) and default):
            return {"error": "the PR's base branch or the default branch is unknown"}
        bases = [base] if base_ref == default else [base, _branch_tip(repo, default, cwd)]
        # In parallel, so that the second base adds little time.
        with ThreadPoolExecutor(max_workers=2) as pool:
            reads = list(pool.map(lambda b: _fetch_mwr_base(repo, b, pinned, cwd), bases))
        return {"headSha": head, "baseSha": base, "reviews": reviews, "repo": repo,
                **reads[0], "defaultBranch": reads[1] if len(reads) > 1 else None}
    except Exception as exc:  # fail closed
        return {"error": f"exception while reading live state: {exc}"}


def evaluate(cmd, pr_data, override=False, mwr=False):
    """Pure decision function: merge command + PR state -> hook decision.

    `override` is True when the user typed the merge override phrase (see
    `typed_override`). It lets a merge through CI checks that are still
    pending, and nothing else: failing checks and every other gate still deny.

    `mwr` is True under the user's typed `mwr`/`mwrs` grant with a matching
    MERGE-READY line (see `mwr_cleared`; ai-config#3946, "Skip review, keep
    green CI"). It skips what the checker's `--mwr` skips: review requests in
    flight, review-body and verdict-comment states, and the clean-verdict
    requirement. A formal CHANGES_REQUESTED or REJECTED review still denies,
    and so do GraphQL and `--admin` merges, unanswered maintainer feedback,
    unresolved threads and CI.
    """
    if GRAPHQL_MERGE_RE.search(cmd):
        return deny(
            "Strict Merge Control Policy: merge via a GraphQL mutation is "
            "not allowed -- the gate cannot resolve which PR it targets. "
            "Use gh pr merge <number> -R <owner>/<repo> instead."
        )
    if "--admin" in cmd:
        return deny(
            "Strict Merge Control Policy: --admin bypasses the repository's "
            "own merge rules and is never allowed from an agent session. "
            "Drive the PR to a clean verdict and merge without --admin."
        )

    reviews = pr_data.get("reviews", []) or []
    comments = pr_data.get("comments", []) or []
    head_oid = pr_data.get("headRefOid", "") or ""
    pr_author = (pr_data.get("author") or {}).get("login", "") or ""

    unread = unread_maintainer_feedback(pr_data)
    if unread:
        return deny(
            "Strict Merge Control Policy: maintainer feedback no agent reply "
            f"has answered ({'; '.join(unread[:5])}). Read it, fix its whole "
            "class or answer it, and post a reply with the agent footer that "
            "quotes a whole line of it, or 12 or more characters of one "
            "(`> ...`), and says what was done. A push alone, or a reply with "
            "no such quote, does not answer it (ai-config#5577, ai-config#5587)."
        )

    open_threads = unresolved_review_threads(pr_data)
    if open_threads:
        return deny(
            "Strict Merge Control Policy: unresolved review thread(s) at "
            f"{', '.join(open_threads[:5])}. Fix each, reply, and resolve "
            "the thread before merging."
        )

    # CI first: never merge red or incomplete checks.
    status_rollup = pr_data.get("statusCheckRollup") or []
    # CheckRun entries carry conclusion/status; classic StatusContext
    # entries carry only state (FAILURE/ERROR/PENDING/EXPECTED/SUCCESS).
    # Concurrency `cancel-in-progress` leaves a superseded run `cancelled` beside
    # a later success with the same job name and workflow on the same SHA (ai-config#1697, #3343, #3800).
    # A cancelled job says nothing about the code, so an earlier success counts too
    # once `mark_cancelled_after_pass` has read that both runs are of one workflow
    # file and event group (ai-config#7129).
    latest_success = {}
    latest_success_run_id = {}
    for idx, check in enumerate(status_rollup):
        conc = (check.get("conclusion") or "").upper()
        st = (check.get("state") or "").upper()
        if conc == "SUCCESS" or st == "SUCCESS":
            name = check.get("name") or check.get("context") or ""
            workflow = check.get("workflowName") or ""
            key = (name, workflow)
            ts = check.get("completedAt") or check.get("startedAt") or check.get("createdAt") or ""
            cand = (ts, idx)
            if cand > latest_success.get(key, ("", -1)):
                latest_success[key] = cand
            run_id = extract_actions_run_id(check)
            if run_id is not None and run_id > latest_success_run_id.get(key, -1):
                latest_success_run_id[key] = run_id

    failures = []
    pending = []
    for idx, check in enumerate(status_rollup):
        conc = (check.get("conclusion") or "").upper()
        status = (check.get("status") or "").upper()
        st = (check.get("state") or "").upper()
        name = check.get("name") or check.get("context") or ""
        workflow = check.get("workflowName") or ""
        key = (name, workflow)
        ts = check.get("completedAt") or check.get("startedAt") or check.get("createdAt") or ""
        cand = (ts, idx)

        if conc in BLOCKED_CI_CONCLUSIONS:
            run_id = extract_actions_run_id(check)
            is_superseded_cancelled = conc == "CANCELLED" and (
                bool(check.get("sameJobPassed"))
                or latest_success.get(key, ("", -1)) > cand
                or (run_id is not None and latest_success_run_id.get(key, -1) > run_id)
            )
            if is_superseded_cancelled:
                continue
            failures.append(name)
        elif (status in PENDING_CI_STATUSES and not finished_with_stale_status(check)) or st in PENDING_STATUS_STATES:
            pending.append(name)
        elif st in BLOCKED_STATUS_STATES:
            failures.append(name)

    failures = list(dict.fromkeys(failures))
    if failures:
        return deny(
            "Strict Merge Control Policy: Cannot merge with failing or "
            f"incomplete CI checks: {', '.join(failures)}. Never ignore red "
            "CI; wait for all checks to complete."
        )
    pending = list(dict.fromkeys(pending))
    if pending and not override:
        return deny(
            "Strict Merge Control Policy: Cannot merge with incomplete CI "
            f"checks: {', '.join(pending)}. Wait for all checks to complete, "
            "or have the user type 'merge it anyway' (or 'merge them anyway') "
            "to merge through pending checks; failing checks still block."
        )

    # Reviews in flight check: never merge while reviews are still running/requested (ai-config#3570).
    review_requests = pr_data.get("reviewRequests") or []
    if review_requests and not mwr:
        req_names = extract_request_names(review_requests)
        if req_names:
            return deny(
                "Strict Merge Control Policy: Cannot merge while reviews are still "
                f"in flight: pending review request(s) for {', '.join(sorted(req_names))}. "
                "Wait for all reviews to complete and post clean verdicts."
            )

    human_states = latest_human_review_states(reviews, head_oid, pr_author)
    blockers = [k for k, v in human_states.items() if v == "CHANGES_REQUESTED"]
    if blockers:
        return deny(
            "Strict Merge Control Policy: standing CHANGES_REQUESTED review "
            f"from {', '.join(sorted(blockers))}. Only that reviewer (or an "
            "explicit dismissal) can clear it -- a later bot verdict cannot."
        )
    not_clean_bodies = [k for k, v in human_states.items() if v == "NOT_CLEAN"]
    if not_clean_bodies and not mwr:
        return deny(
            "Strict Merge Control Policy: a human review body from "
            f"{', '.join(sorted(not_clean_bodies))} states this PR is not "
            "clean. Disagreement among reviews is not fully clean; address "
            "it and get an approving review on the current head."
        )

    review_comments = pr_data.get("reviewComments", []) or []
    bot_states = latest_bot_review_states(reviews, head_oid, review_comments, comments)
    # Under mwr only a formal objection blocks; a NOT_CLEAN verdict does not.
    bot_block_states = (("CHANGES_REQUESTED", "REJECTED") if mwr
                        else ("CHANGES_REQUESTED", "REJECTED", "NOT_CLEAN"))
    bot_blockers = [k for k, v in bot_states.items() if v in bot_block_states]
    if bot_blockers:
        return deny(
            "Strict Merge Control Policy: automated review from "
            f"{', '.join(sorted(bot_blockers))} states this PR is not clean. "
            "Consensus clean verdicts across all reviewers are required to merge; address "
            "it and get an approving review on the current head."
        )

    if mwr:
        # The review verdict is what the mwr grant skips (ai-config#3946).
        # The checker ran earlier, against state that may since have changed,
        # so the mwr-only safety checks run again here on live data (round 7).
        problem = mwr_live_problem(pr_data)
        if problem:
            return deny(f"Strict Merge Control Policy: mwr merge-time check failed: {problem}")
        return ALLOW

    verdict = evaluate_verdict(comments, head_oid)
    if verdict in ("not-clean", "stale"):
        # A standing not-clean (or stale) verdict vetoes merge even
        # alongside a human approval: disagreement among reviews is not
        # fully clean (shared/workflow/strict-merge-policy.md, ai-config#2274).
        pass
    elif any(v == "APPROVED" for v in human_states.values()):
        return ALLOW
    if verdict == "clean":
        return ALLOW
    if verdict == "none" and "SELF_APPROVED" in human_states.values():
        verdict = "self-approved"
    reasons = {
        "not-clean": (
            "the latest review verdict for this PR is not clean (e.g. "
            "'Needs more work'). Address every finding and get a clean "
            "verdict on the current head before merging."
        ),
        "stale": (
            "the latest review verdict names a Reviewed commit that is not "
            "the current PR head. Re-request review and wait for a clean "
            "verdict on the head commit."
        ),
        "ambiguous": (
            "the latest review comment carries no recognizable clean "
            "verdict. A merge needs an affirmative approval; ask a human "
            "to review or re-run the reviewer."
        ),
        "untrusted-clean": (
            "the only clean verdict is a comment posted under a "
            "non-reviewer login, which cannot authorize a merge (an agent "
            "posting under the user's login must not approve its own "
            "work). Get a clean verdict from the review workflow, or an "
            "approving review from a human."
        ),
        "self-approved": (
            "the only approving review is the PR author's own, or the PR "
            "author is not named in the payload, which "
            "cannot authorize a merge (an agent posting under the user's "
            "login must not approve its own work -- posting the "
            "self-review as a review rather than a comment does not "
            "change that). Get a clean verdict from the review workflow, "
            "or an approving review from someone else."
        ),
        "none": (
            "no review verdict and no human approval are present. You "
            "cannot use mwc to bypass the review boundary; request review "
            "first."
        ),
    }
    return deny("Strict Merge Control Policy: " + reasons[verdict])



# gh pr merge / gh stack merge flags that consume a following value token.
VALUE_FLAGS = {
    "-R", "--repo", "-t", "--subject", "-b", "--body", "-F", "--body-file",
    "-A", "--author-email", "--match-head-commit",
}


def mask_shell_literals(cmd):
    """Mask literal characters inside quotes while preserving command substitutions.

    Replaces characters inside single-quoted strings (which are strictly literal)
    and non-substitution characters inside double-quoted strings with '_'.
    Command substitutions inside double quotes ($(...) and `...`) remain unmasked
    and their internal command strings are parsed in subshell/backtick contexts.

    Note: This hook is deployed as a standalone script under the staged plugin
    directory (~/.gemini/config/plugins/ai-config/), where scripts/lib/ is not
    on sys.path, so it cannot import scripts/lib/shellcmd.py directly.
    """
    out = []
    i = 0
    n = len(cmd)
    stack = ["NORMAL"]  # "NORMAL", "SINGLE", "DOUBLE", "SUBSHELL", "BACKTICK"

    while i < n:
        ch = cmd[i]
        top = stack[-1]

        if top == "NORMAL":
            if ch == "'":
                stack.append("SINGLE")
                out.append(ch)
                i += 1
            elif ch == '"':
                stack.append("DOUBLE")
                out.append(ch)
                i += 1
            elif ch == "\\" and i + 1 < n:
                out.append("\\")
                out.append("_")
                i += 2
            elif ch == "$" and i + 1 < n and cmd[i + 1] == "(":
                stack.append("SUBSHELL")
                out.append("$")
                out.append("(")
                i += 2
            elif ch == "`":
                stack.append("BACKTICK")
                out.append("`")
                i += 1
            else:
                out.append(ch)
                i += 1

        elif top == "SINGLE":
            if ch == "'":
                stack.pop()
                out.append(ch)
                i += 1
            else:
                out.append("_")
                i += 1

        elif top == "DOUBLE":
            if ch == '"':
                stack.pop()
                out.append(ch)
                i += 1
            elif ch == "\\" and i + 1 < n:
                out.append("_")
                out.append("_")
                i += 2
            elif ch == "$" and i + 1 < n and cmd[i + 1] == "(":
                stack.append("SUBSHELL")
                out.append("$")
                out.append("(")
                i += 2
            elif ch == "`":
                stack.append("BACKTICK")
                out.append("`")
                i += 1
            else:
                out.append("_")
                i += 1

        elif top == "SUBSHELL":
            if ch == ")":
                stack.pop()
                out.append(")")
                i += 1
            elif ch == "'":
                stack.append("SINGLE")
                out.append(ch)
                i += 1
            elif ch == '"':
                stack.append("DOUBLE")
                out.append(ch)
                i += 1
            elif ch == "\\" and i + 1 < n:
                out.append("\\")
                out.append(cmd[i + 1])
                i += 2
            elif ch == "$" and i + 1 < n and cmd[i + 1] == "(":
                stack.append("SUBSHELL")
                out.append("$")
                out.append("(")
                i += 2
            elif ch == "`":
                stack.append("BACKTICK")
                out.append("`")
                i += 1
            else:
                out.append(ch)
                i += 1

        elif top == "BACKTICK":
            if ch == "`":
                stack.pop()
                out.append("`")
                i += 1
            elif ch == "'":
                stack.append("SINGLE")
                out.append(ch)
                i += 1
            elif ch == '"':
                stack.append("DOUBLE")
                out.append(ch)
                i += 1
            elif ch == "\\" and i + 1 < n:
                out.append("\\")
                out.append(cmd[i + 1])
                i += 2
            elif ch == "$" and i + 1 < n and cmd[i + 1] == "(":
                stack.append("SUBSHELL")
                out.append("$")
                out.append("(")
                i += 2
            else:
                out.append(ch)
                i += 1

    return "".join(out)


def parse_gh_pr_merge(cmd):
    """Detect a `gh pr merge` / `gh stack merge` invocation by tokens.

    Returns (is_merge, pr_arg). Token-based because gh accepts inherited
    flags between the command group and the subcommand
    ("gh pr -R o/r merge 5"), and flags before the number
    ("gh pr merge --squash 1427") -- a contiguous-literal trigger or a
    naive next-token grab misreads both. A shlex failure on a command
    containing "merge" reports (True, "") so the caller fails closed
    rather than letting an unparseable merge through.
    """
    try:
        tokens = shlex.split(cmd)
    except ValueError:
        return ("gh" in cmd and "merge" in cmd, "")
    gh_idx = next(
        (i for i, t in enumerate(tokens) if t == "gh" or t.endswith("/gh")),
        None,
    )
    if gh_idx is None:
        return False, ""
    rest = tokens[gh_idx + 1:]
    if not rest or rest[0] not in ("pr", "stack"):
        return False, ""
    rest = rest[1:]
    positionals = []
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok.startswith("-"):
            i += 2 if tok in VALUE_FLAGS else 1
            continue
        positionals.append(tok)
        i += 1
    if not positionals or positionals[0] != "merge":
        return False, ""
    return True, positionals[1] if len(positionals) > 1 else ""

def run_gh(args, cwd, timeout=None, binary=False):
    text = {} if binary else {"text": True, "encoding": "utf-8"}
    return subprocess.run(["gh"] + args, cwd=cwd, capture_output=True, timeout=timeout, **text)


def _merge_paginated_json(text, decoder=None):
    """Merge whitespace-separated JSON-array pages emitted by gh --paginate."""
    items = []
    if not text:
        return items
    decoder = decoder or json.JSONDecoder()
    pos = 0
    while pos < len(text):
        page, end = decoder.raw_decode(text, pos)
        items.extend(page)
        pos = end
        while pos < len(text) and text[pos] in " \r\n":
            pos += 1
    return items


GRAPHQL_BLOCKED_MARKER = "GraphQL is not available"


def _graphql_blocked(stderr):
    """True when gh's stderr says the session's proxy refuses GraphQL.

    Claude Code cloud sessions answer every GraphQL call with a 403 that
    names this phrase and points at the REST and CCR routes instead
    (ai-config#4304). Matching the phrase keeps the REST fallback to that
    one cause, so any other `gh` failure still denies as before.
    """
    return GRAPHQL_BLOCKED_MARKER in (stderr or "")


def _gh_rest_json(path, cwd, paginate=False, timeout=None):
    """Return (parsed JSON, error text) for one REST read through `gh api`.
    A call that outlasts TIMEOUT seconds raises."""
    args = ["api", path] + (["--paginate"] if paginate else [])
    result = run_gh(args, cwd) if timeout is None else run_gh(args, cwd, timeout=timeout)
    if result.returncode != 0:
        return None, f"gh api {path} returned non-zero. Output: " + result.stderr
    text = result.stdout.strip()
    if paginate:
        return _merge_paginated_json(text), None
    return json.loads(text), None


def fetch_pr_view_rest(repo, number, cwd):
    """REST stand-in for the `gh pr view --json ...` call in `fetch_pr_data`.

    Used only when GraphQL is refused (`_graphql_blocked`). Returns
    (pr_data, error_reason) with the same keys the gate reads from
    `gh pr view`: url, author, reviews, statusCheckRollup, headRefOid,
    reviewRequests and commits. `statusCheckRollup` starts empty because
    `fetch_pr_data` fills it from the commit check-runs REST endpoint.
    REST lists a PR's commits oldest first and stops at 250, so on a longer
    PR the last item is not the last commit and the gate's review-freshness
    check, which reads `commits[-1]`, would compare against a stale date.
    A list shorter than the PR's own commit count therefore denies. Any
    failed read denies, never reads as empty (shared/principles/fail-fast.md).
    """
    pr, error = _gh_rest_json(f"repos/{repo}/pulls/{number}", cwd)
    if error:
        return None, error
    reviews_raw, error = _gh_rest_json(
        f"repos/{repo}/pulls/{number}/reviews?per_page=100", cwd, paginate=True
    )
    if error:
        return None, error
    commits_raw, error = _gh_rest_json(
        f"repos/{repo}/pulls/{number}/commits?per_page=100", cwd, paginate=True
    )
    if error:
        return None, error
    total_commits = pr.get("commits")
    if isinstance(total_commits, int) and len(commits_raw) < total_commits:
        return None, (
            f"the commits list is truncated ({len(commits_raw)} of {total_commits}), "
            "so the last commit's date cannot be read."
        )
    if not isinstance(total_commits, int) and len(commits_raw) >= 250:
        return None, (
            f"the commits list reached {len(commits_raw)} and the PR does not report "
            "its commit count, so it may be truncated."
        )
    return {
        "url": pr.get("html_url") or "",
        "author": {"login": (pr.get("user") or {}).get("login", "")},
        "headRefOid": (pr.get("head") or {}).get("sha", ""),
        "statusCheckRollup": [],
        "reviewRequests": [
            {"login": r.get("login") or ""}
            for r in pr.get("requested_reviewers") or []
            if r.get("login")
        ] + [
            {"slug": t.get("slug") or t.get("name") or ""}
            for t in pr.get("requested_teams") or []
            if t.get("slug") or t.get("name")
        ],
        "reviews": [
            {
                "state": r.get("state") or "",
                "body": r.get("body") or "",
                "submittedAt": r.get("submitted_at") or "",
                "authorAssociation": r.get("author_association") or "",
                "author": {"login": (r.get("user") or {}).get("login", "")},
                "commit": {"oid": r.get("commit_id") or ""},
            }
            for r in reviews_raw
        ],
        "commits": [
            {
                "oid": c.get("sha") or "",
                "committedDate": ((c.get("commit") or {}).get("committer") or {}).get("date", ""),
            }
            for c in commits_raw
        ],
    }, None


def fetch_review_threads_ccr(repo, number, cwd):
    """Review threads from the cloud proxy's CCR route, when GraphQL is refused.

    Maps `{resolved, outdated, path, line}` onto the fields the GraphQL query
    returns. The route is not known to page, so an answer of 100 or more
    threads is refused as possibly truncated, not read as "no open threads"
    (scripts/build-pr-payload.py does the same).
    """
    data, error = _gh_rest_json(
        f"repos/{repo}/pulls/{number}/ccr/review_threads?per_page=100", cwd
    )
    if error:
        return None, error
    if not isinstance(data, list) or not all(isinstance(t, dict) for t in data):
        return None, (
            "the CCR review_threads route answered something other than a list "
            "of threads, so the open threads cannot be verified."
        )
    if len(data) >= 100:
        return None, (
            f"the CCR review_threads route returned {len(data)} threads and may "
            "be truncated, so the open threads cannot be verified."
        )
    return [
        {
            "isResolved": bool(t.get("resolved")),
            "isOutdated": bool(t.get("outdated")),
            "path": t.get("path") or "",
            "line": t.get("line"),
        }
        for t in data
    ], None


def fetch_pr_data(cmd, cwd, target_repo=None, target_number=None):
    """Resolve the merge target and fetch its state.

    Returns (pr_data, error_reason). Comments come from the paginated REST
    endpoint so a long thread cannot truncate away the latest verdict. Check-runs
    come from the commit check-runs REST endpoint to detect copilot-pull-request-reviewer
    which is dropped by GraphQL statusCheckRollup (ai-config#3570). Check-runs already
    present in the GraphQL rollup are deduplicated by detailsUrl, and timestamps are
    propagated so cancel-in-progress runs are properly superseded (ai-config#4112).
    """
    # Known gaps (ai-config#5959): the shell branch below reads the command
    # text, not gh's own parsing, so a decoy `repos/O/R/pulls/N/merge` in a
    # `-f` field or a repeated `--repo` can resolve another PR than gh
    # merges. An mwr-only merge no longer takes a shell route (round 12);
    # ordinary and mwc merges still do.
    # The (repo, number) the REST fallback can read, when both are known.
    rest_target = None
    if target_repo and target_number:
        view_args = ["pr", "view", str(target_number), "--repo", target_repo]
        rest_target = (target_repo, str(target_number))
    else:
        api_match = GH_API_MERGE_RE.search(cmd)
        if api_match:
            repo, number = api_match.group(1), api_match.group(2)
            view_args = ["pr", "view", number]
            if "{" not in repo:
                view_args += ["--repo", repo]
                rest_target = (repo, number)
            # A "{owner}/{repo}" placeholder resolves from Cwd, exactly as gh
            # api itself would, so plain `gh pr view <n>` inspects the same PR.
        else:
            _, pr_arg = parse_gh_pr_merge(cmd)
            repo_match = re.search(r"(?:-R|--repo)[= ](\S+)", cmd)
            view_args = ["pr", "view"]
            if pr_arg:
                view_args.append(pr_arg)
            if repo_match:
                view_args += ["--repo", repo_match.group(1)]
            if repo_match and pr_arg and str(pr_arg).isdigit():
                rest_target = (repo_match.group(1), str(pr_arg))

    result = run_gh(
        view_args
        + ["--json", "url,author,reviews,statusCheckRollup,headRefOid,reviewRequests,commits"],
        cwd,
    )
    if result.returncode != 0 and rest_target and _graphql_blocked(result.stderr):
        # Cloud sessions refuse GraphQL, which `gh pr view --json` needs
        # (ai-config#4304). Read the same fields over REST rather than
        # denying every merge there.
        pr_data, error = fetch_pr_view_rest(rest_target[0], rest_target[1], cwd)
        if error:
            return None, (
                "Hook failed to fetch PR state over REST after GraphQL was "
                "refused. Output: " + error
            )
    elif result.returncode != 0:
        return None, (
            "Hook failed to fetch PR state (gh pr view returned non-zero). "
            "Ensure the PR exists and is checked out. Output: " + result.stderr
        )
    else:
        pr_data = json.loads(result.stdout)

    url_match = PR_URL_RE.search(pr_data.get("url", "") or "")
    if not url_match:
        return None, (
            "Hook could not resolve the PR's repository and number from its "
            "URL, so the review thread cannot be verified."
        )
    # Read with the repository name the command gave. After a rename GitHub
    # reports the new name in the PR's URL, and a cloud session whose access
    # was granted under the old name gets a 403 for it (ai-config#7091). The
    # number must agree, so the two names can only be one repository's.
    repo_name, pr_number = url_match.group(1), url_match.group(2)
    if rest_target and rest_target[1] == pr_number:
        repo_name = rest_target[0]
    comments_result = run_gh(
        ["api", f"repos/{repo_name}/issues/{pr_number}/comments",
         "--paginate", "--jq", "[.[] | {author: {login: (.user.login // \"\")}, body: .body, createdAt: (.created_at // \"\"), authorAssociation: (.author_association // \"\")}]"],
        cwd,
    )
    if comments_result.returncode != 0:
        return None, (
            "Hook failed to fetch the PR's comments (gh api returned "
            "non-zero). Output: " + comments_result.stderr
        )
    decoder = json.JSONDecoder()
    pr_data["comments"] = _merge_paginated_json(comments_result.stdout.strip(), decoder)

    # Inline PR review comments (the `pulls/{n}/comments` REST endpoint) are
    # a DIFFERENT surface from the issue comments fetched just above and from
    # the formal `reviews` this PR's own `gh pr view` call already returned
    # ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding): a bot's empty-Balanced overview body can
    # read as no-finding while a still-live inline comment or thread from
    # that same review round sits on the current head -- `latest_bot_review_
    # states`'s carve-out needs this list to confirm no such item exists
    # before skipping a negative-header round entirely. `commit_id` and
    # `original_commit_id` are the two fields that let the caller tie a
    # comment to the current head (see `_has_live_inline_bot_item`).
    review_comments_result = run_gh(
        ["api", f"repos/{repo_name}/pulls/{pr_number}/comments",
         "--paginate", "--jq",
         "[.[] | {author: {login: (.user.login // \"\")}, "
         "commit_id: (.commit_id // \"\"), "
         "original_commit_id: (.original_commit_id // \"\"), "
         "createdAt: (.created_at // \"\"), body: (.body // \"\")}]"],
        cwd,
    )
    if review_comments_result.returncode != 0:
        return None, (
            "Hook failed to fetch the PR's inline review comments (gh api "
            "returned non-zero). Output: " + review_comments_result.stderr
        )
    pr_data["reviewComments"] = _merge_paginated_json(
        review_comments_result.stdout.strip(), decoder
    )

    # GraphQL statusCheckRollup drops copilot-pull-request-reviewer
    # (ai-config#3570, fully-clean.cases.md:79). Query commit check-runs via REST
    # and merge them into statusCheckRollup so active or failed reviewer runs block merge.
    head_oid = pr_data.get("headRefOid", "") or ""
    if head_oid:
        check_runs_result = run_gh(
            ["api", f"repos/{repo_name}/commits/{head_oid}/check-runs",
             "--paginate", "--jq", "[.check_runs[]? | {name: .name, status: (.status // \"\"), conclusion: (.conclusion // \"\"), completed_at: (.completed_at // \"\"), started_at: (.started_at // \"\"), details_url: (.details_url // \"\"), html_url: (.html_url // \"\")}]"],
            cwd,
        )
        if check_runs_result.returncode != 0:
            return None, (
                "Hook failed to fetch the PR's commit check-runs (gh api returned "
                "non-zero). Output: " + check_runs_result.stderr
            )
        check_runs = _merge_paginated_json(check_runs_result.stdout.strip(), decoder)
        existing_rollup = pr_data.get("statusCheckRollup") or []
        existing_urls = {
            c.get("detailsUrl") for c in existing_rollup if c.get("detailsUrl")
        }
        existing_workflows = {
            c.get("name"): c.get("workflowName") for c in existing_rollup if c.get("workflowName")
        }
        for cr in check_runs:
            details = cr.get("details_url") or cr.get("html_url") or ""
            if details and details in existing_urls:
                continue
            name = cr.get("name") or ""
            existing_rollup.append({
                "name": name,
                "workflowName": existing_workflows.get(name, ""),
                "status": (cr.get("status") or "").upper(),
                "conclusion": (cr.get("conclusion") or "").upper(),
                "completedAt": cr.get("completed_at") or "",
                "startedAt": cr.get("started_at") or "",
                "detailsUrl": details,
            })
        mark_cancelled_after_pass(existing_rollup, repo_name, cwd)
        pr_data["statusCheckRollup"] = existing_rollup

    # Resolution is reported only by GraphQL, so a failed fetch denies rather
    # than reading as "no open threads".
    owner, _, name = repo_name.partition("/")
    threads_result = run_gh(
        ["api", "graphql", "--paginate", "-f", f"query={REVIEW_THREADS_QUERY}",
         "-F", f"owner={owner}", "-F", f"name={name}",
         "-F", f"n={pr_number}", "--jq", REVIEW_THREADS_JQ],
        cwd,
    )
    if threads_result.returncode != 0 and _graphql_blocked(threads_result.stderr):
        threads, error = fetch_review_threads_ccr(
            repo_name, pr_number, cwd
        )
        if error:
            return None, (
                "Hook failed to fetch the PR's review threads over the CCR "
                "route after GraphQL was refused. Output: " + error
            )
        pr_data["reviewThreads"] = threads
        return pr_data, None
    if threads_result.returncode != 0:
        return None, (
            "Hook failed to fetch the PR's review threads (gh api graphql "
            "returned non-zero). Output: " + threads_result.stderr
        )
    pr_data["reviewThreads"] = _merge_paginated_json(
        threads_result.stdout.strip(), decoder
    )
    return pr_data, None


def decide(cmd, pr_data, override, payload, cwd=".", route=None):
    """`evaluate` as before; when that denies, re-evaluate under an `mwr`
    grant if `mwr_cleared` holds (ai-config#3946). Under mwr the live state
    is read again first (`fetch_mwr_live`, round 7). When `evaluate` allows,
    `mwr_cleared` holds and the transcript has no FULLY CLEAN line for the
    head, the live re-checks still run and a problem denies (round 8). Under
    an mwr grant with no mwc grant (`mwr_only`) they run when `evaluate`
    allows, FULLY CLEAN line or not (round 9). With no mwr grant, or with an
    mwc grant and a FULLY CLEAN line, the mwc path is unchanged.

    When `evaluate` denies and the MERGE-READY line is what lifts the deny,
    the merge must take the strict MCP route (`mwr_credit_route_denial`,
    round 13), whatever other grant covers it. `route` is `(mcp,
    tool_input)`; None is read as a shell route, so it fails closed."""
    decision = evaluate(cmd, pr_data, override)
    # An auto-merge never runs under mwr, mwc active or not (round 3,
    # finding 8): it merges whatever the PR holds once checks pass.
    if (re.search(r"(?:^|[\s=])--auto\b|auto[_-]?merge", cmd or "", re.IGNORECASE)
            or is_mcp_auto_merge_tool(str((payload or {}).get("tool_name") or ""))):
        return decision
    if decision.get("decision") == "deny":
        if mwr_cleared(payload, pr_data):
            route_denial = mwr_credit_route_denial(pr_data, route)
            if route_denial:
                return deny(route_denial)
            live_state = dict(pr_data)
            live_state["mwrLive"] = fetch_mwr_live(pr_data, cwd)
            return evaluate(cmd, live_state, override, mwr=True)
        return decision
    # An allow can rest on a stale formal APPROVED or a trusted verdict while
    # the clean-checker hook credits the merge by the MERGE-READY line. Then
    # the live re-checks run here too, whatever `evaluate` decided (round 8).
    # Under an mwr grant with no mwc grant they run even beside a FULLY CLEAN
    # line, which does not count there (round 9); the FULLY CLEAN skip is
    # kept only when mwc covers the merge.
    only = mwr_only(payload, pr_data)
    # No route check is needed on this allow path. An mwr-only merge was
    # route-checked in `main` before `decide` ran (`mwr_route_denial`,
    # round 12). A merge under another grant that the MERGE-READY line
    # credits is route-checked by `block-merge-without-clean-checker.py`,
    # which runs on every merge and alone reads the typed override and
    # tapped waiver that exempt it.
    if only or (mwr_cleared(payload, pr_data)
                and not fully_clean_in_transcript(payload, pr_data)):
        live_state = dict(pr_data)
        live_state["mwrLive"] = fetch_mwr_live(pr_data, cwd)
        problem = mwr_live_problem(live_state)
        if problem:
            return deny(f"Strict Merge Control Policy: mwr merge-time check failed: {problem}")
    return decision


def _read_payload():
    """Parse payload from sys.argv (--dry-run / --simulate) or sys.stdin."""
    args = sys.argv[1:]
    is_dry_run = "--dry-run" in args or "--simulate" in args
    if is_dry_run:
        positional = [a for a in args if not a.startswith("-")]
        if positional:
            raw_cmd = positional[0].strip()
            if raw_cmd.startswith("{") and raw_cmd.endswith("}"):
                try:
                    return json.loads(raw_cmd), True
                except Exception:
                    pass
            return {"tool_name": "Bash", "tool_input": {"command": raw_cmd}}, True

    try:
        payload = json.load(sys.stdin)
        return (payload if isinstance(payload, dict) else {}), is_dry_run
    except Exception as exc:
        return None, is_dry_run


def _emit(decision: dict, is_antigravity: bool = False) -> None:
    """Print the decision in the one shape the calling harness reads.

    Claude Code's top-level `decision` takes only `approve` or `block`, and a
    `deny` there made it drop the whole output, denial included (ai-config#4863).
    So Claude Code gets only `hookSpecificOutput`, and Antigravity only the rest.
    """
    out = dict(decision) if isinstance(decision, dict) else deny("Malformed decision")
    specific = out.pop("hookSpecificOutput", None)
    print(json.dumps(out if is_antigravity else {"hookSpecificOutput": specific}))


def main():
    payload, is_dry_run = _read_payload()
    if payload is None:
        # Unreadable input names no harness. Claude Code blocks on exit 2
        # whatever stdout holds, so stdout carries Antigravity's shape.
        reason = "Hook could not parse its input payload"
        _emit(deny(reason), True)
        print(reason, file=sys.stderr)
        sys.exit(2)
    if not payload:
        _emit(ALLOW, False)
        return

    # 1. Antigravity format: {"toolCall": {"name": ..., "args": ...}}
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        tool_name = tool_call.get("name") or ""
        args = tool_call.get("args") or {}
        cmd = args.get("CommandLine") or ""
        cwd = args.get("Cwd") or payload.get("cwd") or "."
        is_antigravity = True
    else:
        # 2. Claude Code format: {"tool_name": ..., "tool_input": ..., "cwd": ...}
        tool_name = payload.get("tool_name") or ""
        tool_input = payload.get("tool_input") or {}
        if not isinstance(tool_input, dict):
            tool_input = {}
        cmd = tool_input.get("command") or tool_input.get("CommandLine") or tool_input.get("cmd") or ""
        cwd = payload.get("cwd") or "."
        # A null `toolCall` names no tool, but still says who is asking.
        is_antigravity = "toolCall" in payload and "tool_name" not in payload

    is_shell_tool = tool_name in (
        "Bash", "bash", "run_command", "execute_command", "terminal", "shell"
    )
    mcp_merge = is_mcp_merge_tool(tool_name)

    if not is_shell_tool and not mcp_merge:
        _emit(ALLOW, is_antigravity)
        return

    # Handle MCP merge tools
    if mcp_merge:
        if is_mcp_auto_merge_tool(tool_name):
            _emit(deny(
                "Strict Merge Control Policy: auto-merge MCP tools cannot be verified for "
                "head review state at enable time and are denied by enforce-mwc-review-gate.py."
            ), is_antigravity)
            return

        tool_input = tool_call.get("args") if is_antigravity else (payload.get("tool_input") or {})
        if not isinstance(tool_input, dict):
            tool_input = {}
        owner = tool_input.get("owner")
        repo = tool_input.get("repo")
        # The server merges `pullNumber` and ignores unknown keys, so a call
        # with `pull_number=5, pullNumber=6` merges PR 6: deny any PR-number
        # keys that disagree (no-unauthorized-merge.py's mcp_pull_number holds
        # the same logic; this gate stays import-free).
        present = [tool_input[k] for k in ("pullNumber", "pull_number", "number")
                   if k in tool_input and tool_input[k] is not None]
        if len({str(v).strip() for v in present}) > 1:
            keys = {k: tool_input[k] for k in ("pullNumber", "pull_number", "number")
                    if k in tool_input}
            _emit(deny(
                f"MCP merge_pull_request call names conflicting PR numbers {keys!r}: "
                "the server merges `pullNumber`, so every PR-number key must agree."
            ), is_antigravity)
            return
        pull_num = present[0] if present else None
        expected_sha = (
            tool_input.get("expectedHeadSha")
            or tool_input.get("expected_head_sha")
        )

        if not (owner and repo and str(pull_num).strip().isdigit()):
            _emit(deny(
                f"MCP merge_pull_request call missing required owner, repo, or pull_number: "
                f"got owner={owner!r}, repo={repo!r}, pull_number={pull_num!r}"
            ), is_antigravity)
            return

        repo_slug = f"{str(owner).strip()}/{str(repo).strip()}"
        number = int(str(pull_num).strip())
        # An mwr-only merge needs a strict input, checked before any fetch (round 12).
        route_denial = mwr_route_denial(payload, repo_slug, number, expected_sha, True,
                                        tool_input)
        if route_denial:
            _emit(deny(route_denial), is_antigravity)
            return
        try:
            pr_data, error = fetch_pr_data("", cwd, target_repo=repo_slug, target_number=number)
            if error:
                _emit(deny(error), is_antigravity)
                return
            if expected_sha and isinstance(expected_sha, str) and expected_sha.strip():
                head_oid = pr_data.get("headRefOid", "") or ""
                if expected_sha.strip().lower() != head_oid.strip().lower():
                    _emit(deny(
                        f"Strict Merge Control Policy: expectedHeadSha ({expected_sha.strip()}) "
                        f"does not match current PR head SHA ({head_oid})."
                    ), is_antigravity)
                    return
            cmd_desc = f"mcp merge_pull_request {repo_slug}#{number}"
            override = typed_override(payload.get("transcript_path") or "")
            _emit(decide(cmd_desc, pr_data, override, payload, cwd,
                         route=(True, tool_input)), is_antigravity)
        except Exception as e:
            _emit(deny(f"Hook exception during MCP PR review check: {e}"), is_antigravity)
        return

    # Denied before any state fetch: the gate cannot resolve which PR a
    # GraphQL merge mutation targets.
    if GRAPHQL_MERGE_RE.search(cmd):
        _emit(evaluate(cmd, {}), is_antigravity)
        return

    # Detect merge-ness per chain segment, so "gh pr create; gh pr merge"
    # still registers as a merge (the chain check below then denies it).
    # "(", "$(", and backticks join the split set so a merge wrapped in a
    # subshell or command substitution becomes its own segment and registers.
    masked_cmd = mask_shell_literals(cmd)
    segments = re.split(r"[;&|\n(\x60]|\$\(", masked_cmd)

    is_glab_merge = any(
        GLAB_MERGE_RE.search(seg) or GLAB_API_MERGE_RE.search(seg)
        for seg in segments
    )
    if is_glab_merge:
        if any(ch in masked_cmd for ch in CHAIN_CHARS):
            _emit(deny(
                "Merge commands (gh pr merge, etc) must be executed on their own, "
                "not chained, piped, backgrounded, or wrapped in command "
                "substitution, so the hook can reliably inspect the PR's review "
                "status before the merge runs."
            ), is_antigravity)
            return
        _emit(deny(
            "GitLab merge requests (glab mr merge / glab api merge) do not currently "
            "support automated review gate verification in enforce-mwc-review-gate.py "
            "and are denied to fail closed."
        ), is_antigravity)
        return

    is_merge = any(
        parse_gh_pr_merge(seg)[0] or GH_API_MERGE_RE.search(seg)
        for seg in segments
    )
    if not is_merge:
        _emit(ALLOW, is_antigravity)
        return

    # Merges must run standalone so the PR state inspected here is the state
    # the merge executes against.
    if any(ch in masked_cmd for ch in CHAIN_CHARS):
        _emit(deny(
            "Merge commands (gh pr merge, etc) must be executed on their own, "
            "not chained, piped, backgrounded, or wrapped in command "
            "substitution, so the hook can reliably inspect the PR's review "
            "status before the merge runs."
        ), is_antigravity)
        return

    try:
        pr_data, error = fetch_pr_data(cmd, cwd)
        if error:
            _emit(deny(error), is_antigravity)
            return
        # Under an mwr grant with no other authority, a shell merge is
        # refused for its route (round 12). The PR is the one fetch_pr_data
        # resolved, whose parsing has the gaps named in ai-config#5959; under
        # mwrs every PR is granted, so any PR it resolves is refused here.
        url_match = PR_URL_RE.search(pr_data.get("url", "") or "")
        if url_match:
            route_denial = mwr_route_denial(
                payload, url_match.group(1), int(url_match.group(2)),
                pr_data.get("headRefOid"), False, None)
            if route_denial:
                _emit(deny(route_denial), is_antigravity)
                return
        override = typed_override(payload.get("transcript_path") or "")
        _emit(decide(cmd, pr_data, override, payload, cwd,
                     route=(False, None)), is_antigravity)
    except Exception as e:  # fail closed: an undiagnosed state never merges
        _emit(deny(f"Hook exception during PR review check: {e}"), is_antigravity)


if __name__ == "__main__":
    main()


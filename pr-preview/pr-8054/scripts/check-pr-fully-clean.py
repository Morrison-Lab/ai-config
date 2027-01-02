#!/usr/bin/env python3
"""Automated verification tool for ARDI / fully-clean status.

Verifies that:
1. All GitHub Actions check runs for the PR's HEAD commit SHA are completed and passing.
   When the script runs inside a GitHub Actions job on the PR's own
   repository, that one job's own still-running check run is a NOTE, not a
   blocker, because it cannot finish before this script does (ai-config#4521).
2. An automated review comment evaluating the exact HEAD commit SHA has been posted.
3. All review comments evaluating the HEAD commit SHA contain zero findings, and no active CHANGES_REQUESTED or REJECTED state exists on the PR.
4. Every reviewer's latest verdict-bearing statement is clean.
5. All inline review threads are resolved.
6. On a notes repo, the description links each changed section of the PR
   preview (scripts/lib/section_links.py, ai-config#6291).
7. A repo that builds PR previews has deployed the preview of the PR's
   current head (scripts/lib/preview_deploy.py, ai-config#6603).
8. The description does not say that an interactive figure was not viewed
   (scripts/lib/unviewed_figures.py, ai-config#7869).

Criterion 4 is deliberately scoped wider than criteria 2 and 3, which look only
at items evaluating the current HEAD SHA. An explicit "Needs more work" posted
against an EARLIER commit falls outside them entirely, and a later comment that
states no verdict raises no finding either -- so the PR reads clean while its
last actual verdict was "Needs more work". Absence of a verdict is not a
clearing: only a later CLEAN verdict from the SAME reviewer supersedes that
reviewer's earlier not-clean (the ordinary ARDI iterate path, #1275).
A later CLEAN from a different reviewer does not: any reviewer's standing
not-clean vetoes, including under mwc (ai-config#2274).
See shared/workflow/fully-clean.md.

NOT COVERED. A `FULLY CLEAN` line here is not the whole of that fragment's
"Findings hide on several surfaces" check, and the difference is mechanical
rather than a matter of thoroughness. Both halves of the mechanism say so.
scripts/lib/payload_fetcher.py, which governs the `--from-json` path, maps
`gh pr view`, `gh repo view`, and five `gh api` reads (`/check-runs`, `/status`,
`/actions/runs/`, `/compare/`, and `graphql`); the default path's own call sites are
`gh pr view --json`, `gh api graphql` for review threads, the `/check-runs`
read in scripts/lib/pull_request.py, the commit `/status` read,
`gh repo view` for repo resolution, and the
three `/actions/runs/` reads below (the third is the own-job lookup).
A Copilot finding inside a collapsed `<details>` block creates no inline comment
and states no verdict, so `check_copilot_suppressed` looks for the block's label
and blocks until an agent reply answers it (ai-config#3170).
A Claude review can be clean and still list suggestions, so `check_review_suggestions`
blocks until an agent reply answers those (ai-config#7600).
gha's checks of slide height and PDF margins always pass and report in a PR comment,
so `check_preview_reports` blocks until an agent reply answers one that lists
problems (ai-config#7716).
Measured on ai-config#3167, where this
script printed FULLY CLEAN twice over a standing finding -- an inline comment
at head 16544c50, and a suppressed "previously missed" item at head 7e1294b0.
Both are pre-squash heads, reachable from no branch: fetch them from
`refs/pull/3167/head`, or read the squash commit d29d33c71 on `main`.
A caller reporting a PR ready runs the fragment's three queries alongside
this script --- `pulls/<N>/comments`, `pulls/<N>/reviews` and
`issues/<N>/comments` --- unfiltered by head SHA and printing each body. Two
of them print what those findings say; the third is there because a
verdict-bearing review body can land as an issue comment rather than as a
review, which this script's own scan reads but a caller checking only the
`pulls` endpoints would miss.

Which repository is being asked about is resolved once, at startup, and threaded
through every `gh` call. It is NOT hardcoded: the same value reaches the PR
lookup and the check-runs query, so the two halves cannot describe different
repositories. Pass `-R/--repo OWNER/REPO` to target a repo other than the
current checkout's. See Morrison-Lab/ai-config#1391.

Exit codes:
0: Fully clean (safe to end ARDI loop)
1: Not clean (in-progress checks, failing checks, missing review, findings present,
   or a standing not-clean verdict that nothing later superseded)
2: Called wrong, or the repository could not be resolved. Deliberately distinct
   from 1, so "you invoked this incorrectly" is never read as "the PR is not
   clean" (shared/principles/fail-fast.md).
"""
from __future__ import annotations

import argparse
import base64
import functools
import hashlib
import json
import os
import re
import shutil
import bisect
import shlex
import subprocess
import sys
import time
import unicodedata
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from copilot_overview import (  # noqa: E402
    COPILOT_FINDINGS_LINE,
    COPILOT_REVIEW_EFFORT_LINE,
    _copilot_overview_block_spans,
    _copilot_v2_findings_count,
    _find_details_regions,
    _find_html_comment_spans,
    _position_in_spans,
    copilot_v2_block_review_efforts,
    match_content_start,
)
# Test-only re-export: not called anywhere in this file, but
# scripts/test_check_pr_fully_clean.py reaches it as
# `checker._copilot_v2_line_findings_count` (matching how the test file
# already gets at every other lib helper -- e.g. `checker.extract_structured_review`
# for review_payload.py's function -- rather than importing straight from
# the lib module). Deleting this import as dead code would silently break
# those 12+ call sites. The `# noqa: F401` documents intent for a human
# reader (and any future flake8 run); bare `python -m pyflakes` does not
# honor `# noqa` at all -- that suppression is a flake8-only convention --
# so this line still shows in a bare pyflakes run, same as this file's
# pre-existing `# noqa: E402` markers do.
from copilot_overview import _copilot_v2_line_findings_count  # noqa: E402,F401
from copilot_marker_first import (  # noqa: E402
    copilot_is_empty_balanced_closer_look_marker_first,
)
from bot_authors import is_bot_author as _is_bot_author  # noqa: E402
from fences import (  # noqa: E402
    CODE_SPAN_RE,
    find_fence_spans,
    strip_code_spans,
)
from payload_fetcher import PayloadError, PayloadFetcher  # noqa: E402
import github_rate_limit  # noqa: E402
from copilot_suppressed import suppressed_block_labels  # noqa: E402
from review_suggestions import suggestion_labels  # noqa: E402
from preview_reports import reporting_check  # noqa: E402
from ci_scripts import ci_files, workflow_entries  # noqa: E402
from maintainer_feedback import (  # noqa: E402
    AGENT_REPLY_RE, maintainer_logins, unread_maintainer_feedback)
from pull_request import extract_request_names  # noqa: E402
import section_links  # noqa: E402
import preview_deploy  # noqa: E402
from unviewed_figures import unviewed_statement  # noqa: E402
from merge_blockers import MergeBlockersError, find_open_blockers  # noqa: E402
from review_claims import Comment, open_claims  # noqa: E402
from same_issue_prs import same_issue_notes, unread_note  # noqa: E402
from crossref_drift import base_clashes, id_changes, is_source, may_clash  # noqa: E402
from unlisted_sources import unlisted_sources  # noqa: E402
from workflows_tree import workflows_unchanged  # noqa: E402
from review_payload import (  # noqa: E402
    extract_structured_review,
    payload_findings,
    payload_findings_malformed,
    payload_is_blocking,
    payload_is_clean,
    payload_withholds_clean,
    normalize_verdict,
)
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

# The status glyphs below are non-ASCII, and a Windows console defaults to
# cp1252, which cannot encode them -- so every run raised UnicodeEncodeError
# before reaching its verdict, and `errors="replace"` alone turns U+2705 into
# `?`, which fails block-merge-without-clean-checker.py's pass-line check
# (ai-config#6724). Pin UTF-8 with replace fallback so the glyph survives on
# cp1252 pipes while unencodable characters still never crash.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


# `raise SystemExit("message")` prints the message but exits **1**, which is
# this script's "not clean" code -- so a usage or environment error would have
# been read as a verdict about the PR. The exit code is set explicitly for that
# reason.
USAGE_EXIT = 2


def die(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(USAGE_EXIT)


def _step(what: str) -> None:
    """Name the step that starts now, for a caller that may stop this run (ai-config#7759)."""
    if os.environ.get("AI_CONFIG_CHECKER_STEPS"):
        print(f"step: {time.strftime('%H:%M:%S')} {what}", file=sys.stderr, flush=True)


def _payload_remedy() -> str:
    """The `--from-json` recipe for a session with no usable `gh` GraphQL."""
    here = Path(__file__).resolve()
    return (
        "\n`-R` alone cannot substitute for it, but the GitHub CLI is"
        " not required: score a JSON payload instead."
        " `build-pr-payload.py` assembles one from plain REST, and"
        " needs GITHUB_TOKEN or GH_TOKEN set:\n"
        f"  python3 {shlex.quote(str(here.parent / 'build-pr-payload.py'))}"
        " OWNER/REPO N /tmp/pr.json\n"
        f"  python3 {shlex.quote(str(here))}"
        " N -R OWNER/REPO --from-json /tmp/pr.json\n"
        "A --from-json run reports status but is never merge evidence"
        " (ai-config#5959). For a merge, run with `-R` in a cloud container"
        " (CLAUDE_CODE_REMOTE=true and a token set), where the checker builds"
        " the payload itself, or where `gh` works."
    )


def run_cmd(cmd: List[str]) -> str:
    try:
        # `encoding` is load-bearing on Windows, not tidiness. Without it the
        # locale codec decodes, which is cp1252 there, and cp1252 mis-handles
        # UTF-8 in TWO ways -- the quieter one being the commoner:
        #
        #   * Silent mojibake, for most non-ASCII. Only five bytes are
        #     undefined in cp1252 (0x81, 0x8D, 0x8F, 0x90, 0x9D), so a smart
        #     quote (e2 80 9c) or U+1F600 (f0 9f 98 80) decodes WITHOUT error
        #     into wrong characters. The JSON still parses, so callers matching
        #     verdict phrases against a review body were silently matching
        #     against corrupted text.
        #   * A hard failure, only when one of those five bytes appears --
        #     U+1F44D is f0 9f 91 8d, which carries 0x8D. The decode then
        #     raises inside subprocess's reader THREAD, so the thread dies,
        #     `returncode` stays 0, and `stdout` is left as None. The
        #     returncode guard below passes and the caller sees an
        #     AttributeError rather than anything about decoding.
        #
        # Strict UTF-8 fixes both: GitHub serves UTF-8, so strict is correct,
        # and errors="replace" would preserve the silent-corruption case this
        # is meant to end. `text=True` is omitted deliberately -- per
        # subprocess's own docs, "Text mode is triggered by setting any of
        # text, encoding, errors or universal_newlines", so `encoding` already
        # selects it and naming both invites the reader to think one of them is
        # doing separate work.
        res = github_rate_limit.run_gh(cmd, encoding="utf-8", check=False)
    except FileNotFoundError:
        # A missing binary is an ENVIRONMENT failure, and it must not surface as
        # exit 1 -- that is this script's "not clean" code, so an uninstalled
        # `gh` would be reported as a verdict about the PR. Handled here rather
        # than at one call site: `resolve_repo` guarded its own call while every
        # other `gh` call still raised a raw traceback, which is the partial
        # guard fail-fast.md describes -- the guard's presence reads as the
        # hazard being handled everywhere. See Morrison-Lab/ai-config#1330 for
        # the standing dependency on `gh` itself, which this does not remove.
        message = f"`{cmd[0]}` is not installed or not on PATH."
        if cmd[0] == "gh":
            # fail-fast.md asks a failure to name its own remedy, and the line
            # above names only the dependency. What this used to say next --
            # "This script requires the GitHub CLI; -R cannot substitute for
            # it." -- read as a closed door: it ruled out the one alternative
            # it mentioned and stopped. It was also false, because the remedy
            # ships in this same directory (`build-pr-payload.py`,
            # ai-config#2908) and needs no CLI. That remedy was reachable only
            # from `fully-clean.md` or that script's `--help`, both of which
            # require already suspecting it exists -- so a stranded session
            # hand-built the payload instead (ai-config#2938) or skipped the
            # check. The error message is the one surface such a session is
            # guaranteed to read (ai-config#3113).
            #
            # Two details the recipe cannot omit and stay executable. The
            # paths are derived from `__file__` rather than written relative
            # to the repo root, because this script is routinely invoked by
            # absolute path from an unrelated cwd, where
            # `scripts/build-pr-payload.py` resolves to nothing. And the token
            # is named because `build-pr-payload.py`'s `_token()` dies without
            # GITHUB_TOKEN or GH_TOKEN, so a recipe that omitted it would send
            # the reader into a second dead end.
            #
            # Gated on `gh` because this `die` serves every command run_cmd is
            # handed, and neither `--from-json` nor anything about the GitHub
            # CLI answers a missing `git`.
            message += _payload_remedy()
        else:
            message += "\nInstall it, or put it on PATH, and re-run."
        die(message)
    if res.returncode != 0:
        # `stderr` is exposed to the same reader-thread decode failure as
        # `stdout`, so it can be None here even though the exit code arrived.
        #
        # Splitting the two cases rather than substituting a placeholder for
        # both. A non-zero exit WITH readable stderr is a fact about the command
        # -- a 404 on a deleted run, say -- and `_resolve_run_head_sha` is
        # entitled to catch that RuntimeError and degrade to "cannot resolve the
        # SHA". A non-zero exit with an UNREADABLE stderr is an environment
        # failure, and routing it through RuntimeError would let that same catch
        # launder it into "No review comment has been posted evaluating HEAD
        # SHA ..." -- exit 1 with a finding bullet, which is the laundering this
        # whole change exists to close. `die` exits 2 and raises SystemExit,
        # which derives from BaseException and so escapes both that catch and
        # the broad `except Exception` wrappers elsewhere.
        if res.stderr is None:
            die(
                f"Command failed ({' '.join(cmd)}) and its stderr could not be "
                "read or decoded, so the reason is unavailable. This is an "
                "environment failure, not a verdict about the PR."
            )
        if cmd[0] == "gh" and "GraphQL is not available" in res.stderr:
            # A cloud session's proxy refuses GraphQL, which `gh pr view --json`
            # uses. That is an environment failure, not a verdict (ai-config#4220,
            # #4722): exit 2 with the REST recipe, not exit 1.
            die(f"`{' '.join(cmd[:3])}` was refused: {res.stderr.strip()}" + _payload_remedy())
        raise RuntimeError(f"Command failed ({' '.join(cmd)}): {res.stderr.strip()}")
    if res.stdout is None:
        # Defence in depth for the reader-thread failure described above, and
        # for any future cause of it.
        #
        # `die` rather than `raise RuntimeError`, for two independent reasons,
        # both of which a RuntimeError gets wrong:
        #   * `_resolve_run_head_sha` wraps its `run_cmd` call in
        #     `except RuntimeError: return None`. A RuntimeError here would be
        #     swallowed there, and the caller would go on to report "No review
        #     comment has been posted evaluating HEAD SHA ..." -- exit 1 WITH a
        #     finding bullet, which is the one shape fully-clean.md's crash test
        #     (rc==1 plus no `  - ` bullets) cannot distinguish from a verdict.
        #   * SystemExit(USAGE_EXIT) exits 2, so an environment failure stays
        #     out of the "not clean" code, which is why USAGE_EXIT exists.
        die(
            f"Command produced no capturable stdout ({' '.join(cmd)}); "
            "its output could not be read or decoded. This is an environment "
            "failure, not a verdict about the PR."
        )
    return res.stdout.strip()


# `gh pr view --repo` accepts a URL as well as OWNER/REPO, while
# `gh api repos/{repo}/...` accepts only the bare OWNER/REPO. Interpolating one
# spelling into both call sites is how the two halves came apart in the first
# place, so a value that cannot serve both is refused rather than passed on.
REPO_PATTERN = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


def resolve_repo(explicit: str = "") -> str:
    """The OWNER/REPO every `gh` call in this run will name.

    Defaults to the current checkout's repository rather than to a literal.
    Hardcoding a literal is the defect this function exists to remove: the PR
    lookup resolved the repo from the working directory while the check-runs
    query named `Morrison-Lab/ai-config`, so outside this repo the script read
    the PR from one repository and its checks from another -- loudly when the
    SHA did not exist there, and silently wrong when it did.

    Exits 2 rather than falling back when the repository cannot be resolved.
    A fallback is what made the wrong answer quiet.
    """
    if explicit:
        repo, source = explicit.strip(), "--repo"
    else:
        try:
            repo = fetch(
                ["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"]
            )
        except RuntimeError as exc:
            # `gh` itself missing is handled in run_cmd, because -R cannot
            # substitute for it. This branch is the narrower case where `gh`
            # ran and could not name a repo -- not a checkout, no remote, not
            # authenticated -- and there -R IS the right hint.
            die(
                f"Cannot resolve the repository from the current directory: {exc}\n"
                "Run this from inside a git checkout, or pass -R OWNER/REPO."
            )
        source = "the current checkout"

    if not REPO_PATTERN.match(repo):
        die(
            f"Repository {repo!r} (from {source}) is not in OWNER/REPO form.\n"
            "Pass -R OWNER/REPO -- a URL is accepted by `gh pr view` but not by "
            "the check-runs API path, and a value that cannot serve both is what "
            "lets the two halves disagree."
        )
    return repo


# Set by --from-json. When present it replaces every `gh` invocation, so the
# script runs where the CLI does not exist (ai-config#2441). None means "use
# run_cmd", i.e. the unchanged local behaviour.
_FETCHER = None

# True when main() built that payload itself in a cloud container that has `gh`,
# which still answers REST reads there even though GraphQL is refused.
_AUTO_PAYLOAD = False


def fetch(cmd):
    """Run *cmd* via `gh`, or answer it from a --from-json payload."""
    if _FETCHER is not None:
        return _FETCHER(cmd)
    return run_cmd(cmd)


def get_pr_info(pr_num: str, repo: str):
    if str(Path(__file__).resolve().parent.parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scripts.lib.pull_request import PullRequest
    pr = PullRequest(pr_num, repo, fetcher=fetch)
    return pr


# Known review agent opening markers -- used to detect a review whose format the
# classifier cannot read (Morrison-Lab/ai-config#1524).  The key is a lowercase
# substring to match against the body; the value is a human-readable agent name.
REVIEW_AGENT_MARKERS: Dict[str, str] = {
    "**claude finished": "Claude",
    "### \U0001f916 antigravity agent report": "Antigravity",
    # The router's own header for an Argon (agy) review it relays under the
    # owner's login: "## Independent adversarial review at `<sha>` (Argon /
    # `agy`, ...)". Without it that review's identity fell back to the login,
    # so a later "### 🤖 Antigravity agent report" CLEAN from the same reviewer
    # never superseded its FINDINGS (Morrison-Lab/gha#1255). Matched on the
    # parenthesised "(argon /" because code spans are blanked before the first
    # line is scanned and the sha before it varies.
    "(argon /": "Antigravity",
    "verdict: block": "Jules",
    "_posted by codex (ai agent)": "Codex",
    "_posted by opencode (ai agent)": "OpenCode",
    # The header gha's report-opencode-run composite writes on the comment it
    # posts as github-actions[bot]: "## OpenCode review (`<model>`)". Without
    # it that review shared the github-actions login identity with the Claude
    # CI review, so either one's later verdict superseded the other's (gha#2294).
    "## opencode review (": "OpenCode",
    # Deliberately NOT here: the Claude Code disclosure footer
    # (`_Posted by Claude Code (AI agent) ...`).  AGENTS.md's
    # "Every comment you post to a forge says an agent posted it" mandates that
    # footer on EVERY agent-posted comment -- claims, status updates, replies,
    # and the in-chat-feedback paraphrases -- not on reviews only.  Admitting it
    # here made each of those a quorum-eligible automated review with identity
    # "Claude": measured, an owner comment ending in the footer superseded a
    # real bot "Needs more work" and satisfied quorum on a PR carrying no
    # automated review at all.  That reopens #2308's invariant, quoted below:
    # approval authority comes from author identity and never from body text.
    # A Claude review identifies itself by "**Claude finished" instead.
}

# Reviewers whose marker only their own bot account writes. The Claude review
# workflow always posts as github-actions[bot], so "**Claude finished" under a
# person's login is a session's own text: on macros#117 a session edited its
# self-review to open that way and the PR read as fully clean (ai-config#4444).
# Such a comment keeps its poster's identity, so it can neither meet the quorum
# nor supersede the real Claude review. Antigravity, Codex and OpenCode are not
# here: their command-line reports are relayed under a person's login.
BOT_ONLY_AGENTS = frozenset({"Claude"})

# Logins that are one reviewer, never shared. Claude and Antigravity both post
# as github-actions, so they cannot live here; Jules posts as jules[bot], and
# its body marker (`verdict: block`) is only present on the not-clean form.
EXCLUSIVE_BOT_IDENTITY: Dict[str, str] = {
    "jules": "Jules",
    "jules[bot]": "Jules",
    "cursor": "Cursor",
    # Copilot posts under three spellings across the three surfaces that carry
    # it: `copilot-pull-request-reviewer[bot]` on the REST reviews endpoint,
    # `copilot-pull-request-reviewer` on `gh pr view --json reviews`, and
    # `Copilot` on the inline review comments (memories/gh-cli.md). Mapping all
    # three to one identity is what stops two spellings of one reviewer
    # satisfying `--quorum 2` on their own.
    "copilot": "Copilot",
    "copilot-pull-request-reviewer": "Copilot",
    "copilot-pull-request-reviewer[bot]": "Copilot",
}


# Workflow STATUS notices, which are not reviews. Every one of these is posted
# by `github-actions[bot]`, so the comment-admission test below -- bot author OR
# a review-header marker -- admits them all on author alone, and a notice that
# happens to carry no finding vocabulary then reads as a clean review.
#
# Measured on ai-config#1841, #1845 and #1853 (2026-08-21): of the six distinct
# bot comment shapes those PRs carry, exactly ONE is a review. A PR whose review
# quota-skipped four times reported FULLY CLEAN, because the skip notice was
# admitted, matched HEAD through its own `View run` link, and contained no
# findings (ai-config#1719).
#
# Matched against a PREFIX WINDOW rather than the whole body, because this
# corpus quotes these strings constantly -- a real review discussing a dispatch
# notice must stay a review. A notice always leads with its marker; a review
# always leads with `**Claude finished`, which is deliberately absent here.
NON_REVIEW_NOTICE_MARKERS = (
    "claude review dispatched",
    "claude review skipped",
    "claude review did not finish",
    # The AGENT workflow's quota shape, distinct from the review workflow's
    # wording above. self-review-fallback.md documents both and says "Both mean
    # no bot will respond on this run", so covering one and not the other left
    # the identical false clean reachable through the other notice
    # (review finding on ai-config#1862). scripts/pr-sweep.py's REFUSAL_MARKERS
    # already carried "spend limit" for the same reason.
    "spend limit",
    "[pr preview action]",
    "**cost:**",
)

NOTICE_PREFIX_WINDOW = 200


# A reviewer that cannot review THIS head, as opposed to one that has not
# reviewed it yet. Copilot posts this as an ordinary `COMMENTED` review under
# its own login, so nothing about its shape distinguishes it from a real one --
# only the body does.
#
# It is deliberately NOT treated as a clean verdict. What it does is release the
# per-reviewer latest-verdict block in the one case where waiting cannot end:
# the reviewer's last real statement is stale, and it is unable to produce a new
# one. Findings from that stale statement still have to be Addressed, Rebutted
# or Deferred -- that is the ARD loop's job, not this script's.
#
# Read that limit precisely, because it decides how much this release costs.
# The CI, review thread, and HEAD criteria are checked here and still apply.
# Unresolved review threads are checked via GraphQL in the default gh-CLI path,
# or via the review_threads payload key under --from-json (ai-config#3586).
#
# Matched against a prefix window for the same reason the notice markers above
# are: this corpus quotes the wording, and a real review discussing an outage
# must stay a review.
REVIEWER_UNAVAILABLE_MARKERS = (
    "unable to review this pull request because the user who requested the "
    "review has reached their quota limit",
    "unable to review this pull request because the user has reached their "
    "quota limit",
    # Copilot's wording as of 2026-12-02 (psw#726 to psw#729).
    "unable to review this pull request because the user who requested the "
    "review has insufficient remaining quota",
)


def is_reviewer_unavailable_notice(body: str) -> bool:
    """True when *body* says the reviewer could not review this head at all.

    Guarded by the same review-body-marker precedence the notice test uses, so
    a self-review that opens by quoting the outage it stands in for is still
    read as the review it is.
    """
    if not body:
        return False
    if has_review_body_marker(body):
        return False
    window = body[:NOTICE_PREFIX_WINDOW].lower()
    return any(marker in window for marker in REVIEWER_UNAVAILABLE_MARKERS)

# The body markers that make a comment look like a review regardless of author.
# Shared by the admission test and by is_non_review_notice()'s precedence guard,
# because those two must agree: anything wide enough to be ADMITTED as a review
# has to be wide enough to be PROTECTED from notice exclusion. They disagreed
# once, and a self-review opening by quoting the skip notice it was standing in
# for -- which self-review-fallback.md tells you to write -- was dropped
# entirely, verdict and all (review finding on ai-config#1862).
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
    # Argon's relayed header (see REVIEW_AGENT_MARKERS); every agent marker
    # must contain a body marker, so this is the superset entry for it.
    "(argon /",
)


def has_review_body_marker(body: str) -> bool:
    """True when *body* carries a marker that makes it read as a review."""
    body_lower = body.lower()
    return any(marker in body_lower for marker in REVIEW_BODY_MARKERS)


def _reviewer_identity(body: str, author: str = "",
                       bot_only_agents: "frozenset[str]" = BOT_ONLY_AGENTS) -> str:
    """Stable identity for per-reviewer latest-verdict grouping (#2274).

    A marker in *bot_only_agents* counts only from a bot login, or when the
    login is unknown (see BOT_ONLY_AGENTS).

    GitHub Actions posts Claude and Antigravity under the same bot login, so
    author alone cannot tell two reviewers apart. Exclusive bots (Jules) are
    keyed on login first, because their body marker is not stable across
    verdicts. Shared-login reviewers are keyed on a known agent marker from
    the FIRST non-empty line; fall back to the login; then to "unknown".

    The first line, not the first paragraph: semantic line breaks often put
    the header and the next sentence in one paragraph, and a quote of
    ``**Claude finished**`` on line 2 must not inherit Claude's identity.
    Code spans and cited finding vocabulary are blanked first so a code span does not
    match.

    Residual: a shared-login review whose first or last non-empty line has no known
    agent marker falls back to the login, so two unmarked ``github-actions``
    bodies share one identity.
    Real Claude and Antigravity reviews carry the marker on that first line.
    CLI agents like Codex and OpenCode append the marker on the last line.
    Scanning the whole body would re-open the quote-inheritance hole this
    first-and-last-line rule exists to minimize.
    """
    login = str(author or "").strip()
    exclusive = EXCLUSIVE_BOT_IDENTITY.get(login.lower())
    if exclusive:
        return exclusive
    lines = [ln.strip() for ln in (body or "").splitlines() if ln.strip()]
    first_line = strip_cited_finding_vocab(strip_code_spans(lines[0])) if lines else ""
    last_line = strip_cited_finding_vocab(strip_code_spans(lines[-1])) if lines else ""
    agent = _detect_review_agent(first_line) or _detect_review_agent(last_line)
    if agent in bot_only_agents and login and not _is_bot_author(login):
        agent = None
    if agent:
        return agent
    relayed = _relayed_reviewer_identity(body)
    if relayed:
        return relayed

    # The payload's own `reviewer` field deliberately does NOT feed identity,
    # even from a bot login.  It is body text a reviewer writes about itself,
    # so trusting it is the inverse of #2308's invariant restated in
    # REVIEW_AGENT_MARKERS above -- and it is load-bearing for quorum, not
    # merely stylistic: measured, two clean comments from the single login
    # `github-actions[bot]` whose payloads named different reviewers satisfied
    # `--quorum 2`.  A quorum above 1 is the ordinary case rather than a corner
    # -- `shared/workflow/fully-clean.md` prescribes
    # `--quorum <number-of-reachable-providers>` and pins a three-provider
    # quorum for this repo.  Identity comes from the marker on the first or
    # last line, or from the login.
    if login:
        return login
    return "unknown"


# An agent's relay of a cross-model reviewer's verdict, posted under the
# maintainer's login: "Cross-model review by OpenCode Go, model `kimi-k3`, of
# head 6870174 ..." (or "re-review"), ending in the Claude Code disclosure
# footer. The relayed reviewer, not the login, is whose verdict it is, so a
# later CLEAN relay from the same model supersedes its earlier NOT CLEAN
# (ai-config#5848, measured on Morrison-Lab/gha#2115). Without this, the NOT
# CLEAN relay was read as the maintainer's own verdict and the CLEAN relay
# was dropped, so the PR stayed blocked.
_RELAY_HEADER_RE = re.compile(
    # Up to two leading words ("Fresh", "Second") before the reviewer kind:
    # gha#2115's later kimi relays open "Fresh cross-model re-review by ...",
    # and missing them left an older relay standing as kimi's latest verdict.
    r"\A\s*(?:[A-Za-z]+[ \t]+){0,2}?(?:cross-model|independent)\s+"
    r"(?:re-?)?review\s+by\s+[^\n]*?"
    r"\bmodel\s+`?([A-Za-z0-9][\w.:/-]*)`?",
    re.IGNORECASE,
)
# The same line with the head first: "Cross-model review of head 45be8e1 by
# Antigravity (agy 1.6.3), model `gemini-4`" (ai-config#7199, measured on
# Morrison-Lab/lds#4268). It used to count as the login's own verdict, which no
# later relay could replace. One model name, in backticks, and no other backtick
# but a flag's: a line that names two models stays unread here and fails closed.
_RELAY_HEAD_THEN_MODEL_RE = re.compile(
    r"\A\s*cross-model[ \t]+(?:re-?)?review[ \t]+"
    r"of[ \t]+head[ \t]+[0-9a-f]{7,40},?[ \t]+"
    r"by[ \t]+[^\n`*]{1,120}?,[ \t]+model[ \t]+`([A-Za-z0-9][\w.:/-]*)`([^\n]*)",
    re.IGNORECASE,
)
# Any first line that announces a relay, the plural form included: "Cross-model
# reviews by OpenCode Go of head 0185654, from models `a` and `b`"
# (ai-config#6281). A body whose first line says this but does not match
# _RELAY_HEADER_RE is still a relay: missing it left two NOT_CLEAN verdicts
# out of the scan, so the PR read as clean on the Claude review alone.
# Only "cross-model" announces a relay here: an "Independent review by ..."
# that the single-model header does not match is a self-review or a
# fallback review, keyed on its login as before.
_RELAY_ANNOUNCE_RE = re.compile(
    r"\A\s*(?:[A-Za-z]+[ \t]+){0,2}?cross-model\s+"
    r"(?:re-?)?reviews?\s+by\b[^\n]*",
    re.IGNORECASE,
)
# The head-first form, naming the reviewer in bold: "Cross-model review of head
# d1d9613... by **agy** (...)" (ai-config#7178, Morrison-Lab/data571#24).
_RELAY_HEAD_FIRST_RE = re.compile(
    r"\A\s*((?:[A-Za-z]+[ \t]+){0,3}?)cross-model[ \t]+(?:re-?)?review,?[ \t]+"
    r"of[ \t]+head[ \t]+`?[0-9a-f]{7,40}`?,?[ \t]+"
    r"by[ \t]+\*\*([A-Za-z0-9][\w.:/-]*)\*\*([^\n]*)",
    re.IGNORECASE,
)
# The exact text that may follow the bold name for the relay to count as one
# provider's: nothing, "its default model", or the line data571#24 used. A
# looser test let a line that named another model share the identity.
_RELAY_NO_MODEL_RE = re.compile(
    r"(?:, its default model| \(its default model\)"
    r"| \(Antigravity CLI, `agy -p`, its default model\), run on the diff"
    r" `origin/main\.\.\.pull/\d+/head`\. Quoted verbatim below)?[.:]?\s*",
    re.IGNORECASE,
)
# The model names a relay's first line gives after "model" or "models".
_RELAY_MODELS_CLAUSE_RE = re.compile(r"(?<![-\w])models?\b(.*)", re.IGNORECASE)
_RELAY_MODEL_NAME_RE = re.compile(r"`([A-Za-z0-9][\w.:/-]*)`")
RELAY_IDENTITY_PREFIX = "relay:"
# The identity of a relay whose first line names no model: made unique per
# body, so no other relay's verdict supersedes it, and never a tie-breaker.
RELAY_UNIDENTIFIED = "unidentified-"
# The key of a relay that names its reviewer but no model ("provider=agy").
# "=" cannot occur in a model name, so it never equals a model's key. Its model
# is unknown, so it is never a tie-breaker either.
RELAY_PROVIDER = "provider="
# The relayed reviewer's own verdict line, quoted on a line of its own:
# "> **CLEAN**" or "> **Verdict: CLEAN**". Nothing else may share the line.
_RELAY_CLEAN_LINE_RE = re.compile(
    r"^>[ \t]*\**[ \t]*(?:Verdict[ \t]*:[ \t]*)?\**[ \t]*CLEAN[ \t]*\**[ \t]*\.?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def _unidentified_relay(body: str) -> str:
    """The identity unique to a relay whose model cannot be read."""
    digest = hashlib.sha1(body.encode("utf-8")).hexdigest()[:12]
    return RELAY_IDENTITY_PREFIX + RELAY_UNIDENTIFIED + digest


def _relayed_reviewer_identity(body: str) -> Optional[str]:
    """``relay:<model>`` for an agent-disclosed cross-model verdict relay.

    Both conditions are required: the relay header on the first line and
    the disclosure footer at the end (``_AGENT_REPLY_FOOTER_RE``, which
    tolerates the harness's trailing ``Generated by`` footer). The identity
    is body text, so it never buys quorum: callers admit relay items with
    the quorum flag False (#2308's invariant). It only lets a relayed
    reviewer's later verdict supersede that same reviewer's earlier one.
    """
    if not body or not _AGENT_REPLY_FOOTER_RE.search(body):
        return None
    m = _RELAY_HEADER_RE.match(body)
    if m:
        return RELAY_IDENTITY_PREFIX + m.group(1).lower()
    m = _RELAY_HEAD_THEN_MODEL_RE.match(body)
    if m and "`" not in re.sub(r"`--[\w-]+`", "", m.group(2)):
        return RELAY_IDENTITY_PREFIX + m.group(1).lower()
    m = _RELAY_HEAD_FIRST_RE.match(body)
    if m:
        before, provider, after = m.groups()
        # data571#24's relay opened "Third and last"; other words may name a
        # second reviewer.
        if (before.strip().lower() in ("", "third and last")
                and _RELAY_NO_MODEL_RE.fullmatch(after)):
            return RELAY_IDENTITY_PREFIX + RELAY_PROVIDER + provider.lower()
        return _unidentified_relay(body)
    # A relay announced in another shape (ai-config#6281) is still scanned,
    # failing closed: several models relayed together share one identity
    # ("relay:a+b"), so only a later relay of the same set supersedes it and
    # no single model's CLEAN releases it. A relay naming no model gets an
    # identity unique to its body ("relay:unidentified-<hash>"), so nothing
    # later supersedes it.
    announce = _RELAY_ANNOUNCE_RE.match(body)
    if not announce:
        return None
    clause = _RELAY_MODELS_CLAUSE_RE.search(announce.group(0))
    names = sorted({n.lower() for n in _RELAY_MODEL_NAME_RE.findall(
        clause.group(1) if clause else "")})
    if names:
        return RELAY_IDENTITY_PREFIX + "+".join(names)
    return _unidentified_relay(body)


def _is_relay_identity(identity: str) -> bool:
    """True when *identity* came from ``_relayed_reviewer_identity``."""
    return identity.startswith(RELAY_IDENTITY_PREFIX)


# The reviewer's own "no action" label on a non-blocking heading line:
# "## Non-blocking observations (no action needed)". Ezra, 2026-11-19, on
# ai-config#5858's decision card: "Pass only reviewer-labelled no-action".
_NO_ACTION_LABEL_RE = re.compile(
    r"\bno[ \t]+(?:further[ \t]+)?action[ \t]+(?:is[ \t]+)?"
    r"(?:needed|requested|required)\b",
    re.IGNORECASE,
)
# "blocking" that is not "non-blocking": a section that marks any item
# blocking keeps failing, whatever its heading says.
_BLOCKING_WORD_RE = re.compile(r"(?<![-\w])blocking\b", re.IGNORECASE)
_SECTION_HEADING_RE = re.compile(r"^[> \t]*#{1,6}[ \t]", re.MULTILINE)


def _is_relay_no_action_section(body: str, scan_body: str,
                                match: "re.Match") -> bool:
    """True for a relayed reviewer's non-blocking section it marks no-action.

    Scoped to a cross-model relay (``_relayed_reviewer_identity``), whose
    verdict is classified separately: a NOT CLEAN verdict still fails there.
    The heading line itself must carry the reviewer's own label ("no action
    needed", "no action requested", "no action required"); a section headed
    only "Non-blocking" or "(not bugs)" stays a finding, per fully-clean.md.
    The section, up to the next heading, must not call any item blocking.
    """
    if not _relayed_reviewer_identity(body):
        return False
    line_start = scan_body.rfind("\n", 0, match_content_start(match)) + 1
    line_end = scan_body.find("\n", match.end())
    if line_end == -1:
        line_end = len(scan_body)
    if not _NO_ACTION_LABEL_RE.search(scan_body[line_start:line_end]):
        return False
    next_heading = _SECTION_HEADING_RE.search(scan_body, line_end)
    section_end = next_heading.start() if next_heading else len(scan_body)
    return not _BLOCKING_WORD_RE.search(scan_body[line_end:section_end])


def _approval_clears(
    identity: str, author: str, approved_authors: set
) -> bool:
    """True when this reviewer's own later GitHub APPROVED supersedes them.

    `approved_authors` is logins. Skip only when this identity is that login
    (Copilot) or the exclusive-bot mapping of that login (Jules). A shared
    login such as github-actions must not clear Claude because a sibling
    bot later APPROVED.
    """
    if author not in approved_authors:
        return False
    if identity == author:
        return True
    return EXCLUSIVE_BOT_IDENTITY.get(author.lower()) == identity


def _detect_review_agent(body: str) -> Optional[str]:
    """Return the agent name if *body* contains a known review agent marker.

    Returns ``None`` when no marker matches -- which does NOT mean the comment
    is not a review; it means the comment is not one of the agents whose format
    we recognise.  A new agent or a format change lands here until its marker is
    added to ``REVIEW_AGENT_MARKERS``.

    The earliest marker in the text wins, not dict order. Claude's marker is
    first in the table, so a first-line Antigravity header that later quotes
    ``**Claude finished**`` would otherwise inherit Claude (#2274).
    """
    body_lower = body.lower()
    best_pos = None
    best_name = None
    for marker, name in REVIEW_AGENT_MARKERS.items():
        pos = body_lower.find(marker)
        if pos < 0:
            continue
        if best_pos is None or pos < best_pos:
            best_pos = pos
            best_name = name
    return best_name


ARD_DISPOSITION_PHRASE = "ard review disposition summary"


def is_ard_disposition_summary(body: str) -> bool:
    """Is this an ARD round's own disposition summary?

    An ARD round posts a disposition summary (`skills/ard/SKILL.md` requires
    the summary; the heading matched here is this checker's own convention,
    written nowhere else in the corpus). A driving session's round-up quotes
    the verdict it is disposing of, so without this skip it reads as a
    standing verdict on the session's own PR. `check_review_comments` applies
    it before it reaches `is_non_review_notice`.

    A bare substring test over the whole lowercased body, deliberately
    unlike `is_non_review_notice`: there is no heading, position, or
    review-agent precedence guard, so a review that merely QUOTES the phrase
    is skipped too.

    Extracted from `check_review_comments`, where it was inlined, so that
    `check-review-body.py` can call it instead of duplicating the phrase. A
    duplicated literal drifts silently the moment either side changes, and
    the AST guard written to detect that drift was narrowed across three
    review rounds and still had escapes.

    What the extraction closes is the literal-drift problem, and only that.
    Whether the CALL still sits ahead of admission is a property of
    `check_review_comments`, not of this function, and is covered by a
    behavioural test rather than by anything here.
    """
    return ARD_DISPOSITION_PHRASE in body.lower()


def is_non_review_notice(body: str) -> bool:
    """True when *body* is a workflow status notice rather than a review.

    A known review-agent marker takes PRECEDENCE and settles it immediately: a
    real review that DISCUSSES a dispatch or skip notice -- which any review of
    this corpus routinely does, since the notices are what these checks are
    about -- must stay a review. Without that precedence a review quoting
    `Claude Review Dispatched` in its opening paragraph was excluded outright,
    turning a false clean into a false "no review at this HEAD".

    Only then is the prefix window consulted. A notice leads with its marker,
    so a window bounds the match rather than letting a mention anywhere in a
    long body decide.
    """
    # The agent check is redundant TODAY -- every REVIEW_AGENT_MARKERS entry
    # happens to contain a REVIEW_BODY_MARKERS entry, so the second call decides
    # every case. It stays because the redundancy is a coincidence of the current
    # marker values, not an invariant: a new agent marker that is not a superset
    # of some body marker would recreate the precedence gap this round existed to
    # close. A test pins the property rather than leaving it to whoever edits the
    # marker tables next.
    if _detect_review_agent(body) or has_review_body_marker(body):
        return False
    head = body[:NOTICE_PREFIX_WINDOW].lower()
    return any(marker in head for marker in NON_REVIEW_NOTICE_MARKERS)


def _resolve_run_head_sha(body: str, repo: str, branch: str = "") -> Optional[str]:
    """Extract a workflow run ID from a review comment body and return its head_sha.

    Review comments from the ``@claude`` workflow contain a "View run" link
    like ``https://github.com/{owner}/{repo}/actions/runs/{run_id}``.
    Fetching that run's ``head_sha`` proves which commit the reviewer was
    dispatched against, which is the authoritative source per #1520.

    A ``workflow_dispatch`` run's ``head_sha`` names the dispatch ref, not
    the reviewed commit (see ``fully-clean.rationale.md``), so this only
    trusts the field when the run's ``head_branch`` matches the PR's own
    branch -- confirming the dispatcher passed an explicit ``--ref``.
    Falls back to ``None`` (body-SHA scan) when the check cannot be made.
    """
    m = re.search(r"/actions/runs/(\d+)", body)
    if not m:
        return None
    run_id = m.group(1)
    try:
        out = fetch(["gh", "api", f"repos/{repo}/actions/runs/{run_id}"])
        run = json.loads(out)
        event = run.get("event", "")
        head_branch = run.get("head_branch", "")
        head_sha = run.get("head_sha")
        if event == "workflow_dispatch" and branch and head_branch != branch:
            return None
        return head_sha
    except RuntimeError:
        return None


def _workflow_path_for_run(run_id: str, repo: str, cache: dict) -> Optional[str]:
    """Resolve a workflow file path from an Actions run id, with per-call caching."""
    if run_id in cache:
        return cache[run_id]
    try:
        out = fetch(["gh", "api", f"repos/{repo}/actions/runs/{run_id}"])
        run = json.loads(out)
        path = run.get("path") or ""
        cache[("event", run_id)] = run.get("event") or ""
        cache[("head", run_id)] = run.get("head_sha") or ""
    except RuntimeError:
        path = ""
    cache[run_id] = path
    return path or None


# Set by check_review_comments when the clean head it accepted carries the
# OpenCode review that gha's opencode-code-review workflow posted (gha#2294).
# main() then prints CI_READ_LINE, which the merge hooks credit as the
# non-Claude read of that head.
_CI_READ_SHA: Optional[str] = None

CI_READ_LOGINS = frozenset({"github-actions", "github-actions[bot]"})


def _opencode_ci_read(item: tuple, repo: str, sha: str, cache: dict) -> bool:
    """True when *item* is a clean OpenCode review the CI workflow posted on *sha*.

    Every condition is something the body's author cannot choose: the login
    is the Actions bot, the first-line header is the one gha's
    report-opencode-run composite writes, the review-data payload names the
    full head, and the "View run" link resolves, in this repository, to a
    run of a workflow file whose path names opencode. A Claude CI review
    shares the login, so the run's workflow path is what tells them apart.

    A `pull_request` run must also have read this head (ai-config#6963). A
    dispatched run cannot be tied to a PR: GitHub records the branch it was
    started on, usually `main`, as its head. `pull_requests` is no help, since
    it lists the PRs open on that branch name now, not when the run started.
    """
    if len(item) < 7 or item[6] is not True:
        return False
    body, login = item[2], item[5]
    if login not in CI_READ_LOGINS:
        return False
    if _reviewer_identity(body, login) != "OpenCode":
        return False
    if classify_verdict(body, item[4], login) != "clean":
        return False
    structured = extract_structured_review(body)
    struct_sha = str(structured.get("commit_sha", "")).strip().lower() if structured else ""
    if struct_sha != (sha or "").lower():
        return False
    m = re.search(rf"https://github\.com/{re.escape(repo)}/actions/runs/(\d+)",
                  body, re.IGNORECASE)
    if not m:
        return False
    run_id = m.group(1)
    path = _workflow_path_for_run(run_id, repo, cache) or ""
    if (cache.get(("event", run_id)) == "pull_request"
            and cache.get(("head", run_id), "").lower() != (sha or "").lower()):
        return False
    return "opencode" in path.lower()


def _run_id(cr: dict) -> Optional[int]:
    m = re.search(r"/actions/runs/(\d+)/", cr.get("html_url") or "")
    return int(m.group(1)) if m else None


def _completed_at(cr: dict) -> Optional[datetime]:
    """Parse a check run's completed_at; None when absent or unparseable."""
    raw = cr.get("completed_at") or ""
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    # A naive time cannot be compared with an aware one (TypeError).
    return parsed if parsed.tzinfo is not None else None


def _supersedes(success: dict, other: dict) -> bool:
    """True when `success` is a later run of the job than `other`.

    Runs are ordered by workflow run id, not completion time: re-running an old
    failed job re-fails it and stamps a fresh completed_at on the OLD run,
    which must not make it look newer than the run that passed. Within one run
    id (a re-run of its failed jobs) completed_at decides, and a missing or
    unparseable one fails closed. Unknown run ids fail closed too.
    """
    s_id, o_id = _run_id(success), _run_id(other)
    if s_id is None or o_id is None:
        return False
    if s_id != o_id:
        return s_id > o_id
    s_at, o_at = _completed_at(success), _completed_at(other)
    return s_at is not None and o_at is not None and s_at > o_at


PR_COMPATIBLE_EVENTS = frozenset({
    "pull_request",
    "pull_request_target",
    "workflow_dispatch",
})


def _event_group(event: str) -> str:
    """Group events that share PR evaluation context.

    `pull_request`, `pull_request_target`, and `workflow_dispatch` (such as
    an on-demand review dispatch triggered by `@claude review` that cancels
    an in-flight PR run) all evaluate the PR on the same head SHA.
    `push` runs independently on the branch head and must not excuse a PR run.
    """
    if event in PR_COMPATIBLE_EVENTS:
        return "pr_dispatch"
    return event


def _supersede_key(cr: dict, repo: str, cache: dict) -> Optional[Tuple[str, str, str]]:
    """(job name, workflow path, event group), or None when the workflow is unknown.

    The event group is part of the key so a passing push run cannot excuse a failing
    pull_request run. Runs sharing PR evaluation context (pull_request,
    pull_request_target, workflow_dispatch) group together so on-demand review
    dispatches can supersede concurrency-cancelled pull_request runs. A run
    whose event is unknown (a payload that predates the field) gets no key, so
    it is never excused.
    """
    path = _workflow_path_from_check_run(cr, repo, cache)
    if not path:
        return None
    m = re.search(r"/actions/runs/(\d+)/", cr.get("html_url") or "")
    event = cache.get(("event", m.group(1)) if m else None) or ""
    return (cr["name"], path, _event_group(event)) if event else None


def _workflow_path_from_check_run(cr: dict, repo: str, cache: dict) -> Optional[str]:
    url = cr.get("html_url") or ""
    m = re.search(r"/actions/runs/(\d+)/", url)
    if not m:
        return None
    return _workflow_path_for_run(m.group(1), repo, cache)


# The caller's own GitHub Actions job, when this script runs inside one on the
# PR it is scoring (ai-config#4521). Measured on Morrison-Lab/rme#1322
# (2026-10-15): the `review / claude-review` job ran this script, read its own
# job as `in_progress`, posted NOT_CLEAN, and every re-run did the same, since
# a job cannot complete before the process inside it finishes. Cached per repo
# so the jobs listing is read once per run.
_OWN_JOB_CACHE: Dict[str, Tuple[Optional[Tuple[str, int]], str]] = {}
# Repos whose head check runs included the caller's own job. main() adds the
# reviewer note only then, so a job that merely shares the repo (a scheduled
# sweep scoring some other PR) is never told it is reviewing this one.
_OWN_JOB_ON_HEAD: Set[str] = set()
# Review blockers that a reviewer's own fresh verdict could replace: no review
# on this head yet, or a standing not-clean verdict. Formal review states
# (`CHANGES_REQUESTED` and the like), findings in a review of this head, and
# unresolved threads are deliberately absent.
REVIEWER_REPLACEABLE_PREFIXES = (
    "No automated review",
    "No review comment has been posted evaluating HEAD",
    "No valid clean review found for HEAD",
    "Multi-provider quorum not met",
    "Latest verdict-bearing",
)


def _own_actions_job(repo: str) -> Tuple[Optional[Tuple[str, int]], str]:
    """Return ((run id, job id), "") for the Actions job running this script.

    Only the job itself is identified, never its whole workflow run: a sibling
    job in the same run can still fail on its own, so it must keep blocking.
    The job is the one in this run attempt whose `runner_name` is this
    process's RUNNER_NAME (a runner runs one job at a time) and whose status
    is `in_progress`, and only when exactly one job matches. An Actions job's
    id is the id in its check run's `html_url` (`.../job/<id>`).

    When it cannot be confirmed, the first element is None and nothing is
    exempted. The second element then says why, but only when the script IS
    running inside Actions on this repo; outside Actions it is "", since there
    is no own job to look for and nothing to explain.
    """
    if repo in _OWN_JOB_CACHE:
        return _OWN_JOB_CACHE[repo]
    env = os.environ
    run_id = env.get("GITHUB_RUN_ID", "")
    attempt = env.get("GITHUB_RUN_ATTEMPT", "") or "1"
    runner = env.get("RUNNER_NAME", "")
    if (env.get("GITHUB_ACTIONS") != "true"
            or env.get("GITHUB_REPOSITORY", "").lower() != repo.lower()):
        result: Tuple[Optional[Tuple[str, int]], str] = (None, "")
    elif _FETCHER is not None:
        # A --from-json payload has no jobs listing: payload_fetcher answers
        # every `/actions/runs/` path it cannot key with `{}`.
        result = (None, "a --from-json payload carries no Actions jobs listing")
    elif not (run_id.isdigit() and attempt.isdigit() and runner):
        result = (None, "GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT or RUNNER_NAME is "
                        "missing or malformed")
    else:
        try:
            out = fetch(["gh", "api",
                         f"repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100"])
            jobs = json.loads(out).get("jobs")
        except (RuntimeError, ValueError, AttributeError) as exc:
            jobs, why = None, f"the jobs listing could not be read ({exc})"
        else:
            why = "the jobs listing has no 'jobs' list"
        mine = []
        if isinstance(jobs, list):
            mine = [j for j in jobs if isinstance(j, dict)
                    and j.get("runner_name") == runner
                    and j.get("status") == "in_progress"
                    and isinstance(j.get("id"), int)
                    and not isinstance(j.get("id"), bool)]
            why = (f"{len(mine)} in-progress job(s) in run {run_id} attempt "
                   f"{attempt} ran on runner '{runner}', not exactly one")
            if len(jobs) >= 100:
                why += " (the listing holds 100 jobs, its page size, so more may exist)"
        if len(mine) == 1:
            result = ((run_id, mine[0]["id"]), "")
        else:
            result = (None, why)
    _OWN_JOB_CACHE[repo] = result
    return result


_JOB_URL_RE = re.compile(r"/actions/runs/(\d+)/job/(\d+)(?:[/?#]|$)")


def _is_own_job(cr: dict, own: Optional[Tuple[str, int]]) -> bool:
    if own is None:
        return False
    m = _JOB_URL_RE.search(cr.get("html_url") or "")
    return bool(m) and m.group(1) == own[0] and int(m.group(2)) == own[1]


# Check-run ids whose annotations the agent read and dispositioned (fixed, or
# explained as a false positive in the PR), set by --annotations-read
# (ai-config#4892).
_ANNOTATIONS_READ: set = set()

# Reviewer names (`copilot`, ...) declared out of quota by
# --reviewer-out-of-quota (ai-config#5064).
_OUT_OF_QUOTA: set = set()

# What the user waived by name: reviewers from --waive-reviewer, check-run ids
# from --waive-check-run, and what each one was applied to (ai-config#5046,
# #5566; Ezra's card, 2026-12-23).
_WAIVED_REVIEWERS: set = set()
_WAIVED_RUNS: set = set()
_WAIVED: List[str] = []
# Every reviewer with a verdict on the PR, lower case, so words naming one do
# not also name another whose name is part of it.
_REVIEWERS_SEEN: set = set()
WAIVED_EXIT = 3

# The base commit (a sha, or `auto` for the base branch's tip) whose
# annotations set aside identical ones on the head, from --annotations-base
# (ai-config#6972). None compares nothing.
_ANNOTATIONS_BASE: Optional[str] = None


def _load_annotation_diff():
    """Load scripts/diff-annotations-vs-base.py, whose name has hyphens."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "diff_annotations_vs_base",
        Path(__file__).resolve().parent / "diff-annotations-vs-base.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _auto_base(api, collect, unfinished, pr) -> Tuple[str, dict, str]:
    """The commit `--annotations-base auto` compares with, its annotations, and why.

    The base branch's tip, or, while the tip has unfinished check runs, the
    merge base of the head and that branch (ai-config#7887). An unfinished
    merge base raises, so the comparison still fails closed, and so does a
    merge base that is the head itself.
    """
    if not pr.base_ref:
        raise ValueError("the PR's base branch is unknown")
    tip = api(f"repos/{pr.repo}/commits/{pr.base_ref}")["sha"]
    try:
        return tip, collect(tip), ""
    except unfinished:
        base = api(f"repos/{pr.repo}/compare/{tip}...{pr.head_sha}")["merge_base_commit"]["sha"]
        if base == pr.head_sha:
            raise  # the head would be compared with itself
        return base, collect(base), (
            f" (the merge base, since the tip {tip[:7]} still has unfinished runs, ai-config#7887)")


def _base_identical_runs(check_runs, pr) -> Tuple[set, str]:
    """Ids of annotated runs whose warnings and failures all appear on the base.

    The head's and the base's warning and failure annotations are compared
    per check-run name with diff-annotations-vs-base.py's reader and
    normalizers (ai-config#6972). Same-name runs are pooled, as that script
    pools them. A name passes when it carries at least one warning or failure
    on the head and every one of them also appears on the base; its runs need
    no --annotations-read and no disposition. A run with only notices is not
    compared and keeps the old rules, so it is never set aside unread. Any
    failed read, the head's own unfinished runs included, returns no ids and
    says why, so every annotated run is still counted.
    """
    candidates = [cr for cr in check_runs
                  if cr.get("status") == "completed"
                  and cr.get("conclusion") in ("success", "neutral", "skipped")
                  and cr.get("annotations_count")]
    if not _ANNOTATIONS_BASE or not candidates:
        return set(), ""
    repo, head = pr.repo, pr.head_sha
    try:
        diff_mod = _load_annotation_diff()
        read_error = diff_mod.ReadError
    except (OSError, ImportError, SyntaxError, AttributeError) as exc:
        return set(), (
            f"NOTE: --annotations-base could not load diff-annotations-vs-base.py "
            f"({type(exc).__name__}: {exc}), so every annotated run is still "
            "counted (ai-config#6972)")
    try:
        # Live reads, not fetch(): a REST payload holds only the head's run
        # list, so it answers an annotation or a base read with the wrong
        # shape.
        def api(path):
            return json.loads(run_cmd(["gh", "api", path]))

        levels = {"warning", "failure"}
        patterns = list(diff_mod.DEFAULT_NORMALIZERS)
        cache = diff_mod.annotation_cache.default_cache_dir()

        def collect(sha):
            return diff_mod.collect(api, repo, sha, levels, patterns, cache)[0]

        if _ANNOTATIONS_BASE == "auto":
            base, base_ann, why = _auto_base(api, collect, diff_mod.UnfinishedError, pr)
        else:
            base, base_ann, why = _ANNOTATIONS_BASE, collect(_ANNOTATIONS_BASE), ""
        head_ann = collect(head)
    except (read_error, RuntimeError, PayloadError, ValueError,
            KeyError, TypeError, OSError) as exc:
        return set(), (
            f"NOTE: --annotations-base could not compare the head's annotations "
            f"with the base ({type(exc).__name__}: {exc}), so every annotated "
            "run is still counted (ai-config#6972)")
    differing = {name for name, (extra, _missing)
                 in diff_mod.diff(base_ann, head_ann).items() if extra}
    candidate_names = {cr["name"] for cr in candidates}
    matched = {name for name, c in head_ann.items()
               if sum(c.values()) and name not in differing
               and name in candidate_names}
    ids = {cr.get("id") for cr in candidates if cr["name"] in matched}
    set_aside = sum(sum(head_ann[name].values()) for name in matched)
    return ids, (
        f"NOTE: {len(ids)} annotated run(s) carrying {set_aside} warning or "
        f"failure annotation(s) match the base {base[:7]}{why} and need no "
        f"disposition (`scripts/diff-annotations-vs-base.py --repo {repo} "
        f"--head {head[:12]} --base {base[:12]} --levels failure,warning`, "
        "ai-config#6972)")



def _copilot_agent_step_failed(cr: dict, repo: str) -> bool:
    """True when the job's failed step is Copilot's own "Processing Request".

    Reads the job named in the check run's `html_url`; an unreadable job, a
    missing step list, or any other failed step returns False, so the run keeps
    blocking (ai-config#6414).
    """
    m = _JOB_URL_RE.search(cr.get("html_url") or "")
    if not m:
        return False
    try:
        job = json.loads(fetch(
            ["gh", "api", f"repos/{repo}/actions/jobs/{m.group(2)}"]))
        steps = job.get("steps")
    except (RuntimeError, ValueError, AttributeError):
        return False
    if not isinstance(steps, list):
        return False
    failed = [s.get("name") for s in steps
              if isinstance(s, dict) and s.get("conclusion") == "failure"]
    return failed == ["Processing Request"]


# The steps of gha's reusable opencode-code-review.yml that fail when no
# review was produced: the review job's step that runs only when the CLI's
# outcome was not a completed review (a timeout, auth or quota failure), and
# the require-review gate that mirrors the review job's result. A completed
# review, clean or not, never fails either step (ai-config#6976).
_OPENCODE_LOST_STEP = "Fail the check unless the review completed"
_OPENCODE_GATE_STEP = "Assert OpenCode review succeeded"


def _failed_steps(repo: str, job_id: str) -> Optional[list]:
    """Names of a job's failed steps; None when the job cannot be read."""
    try:
        job = json.loads(fetch(["gh", "api", f"repos/{repo}/actions/jobs/{job_id}"]))
        steps = job.get("steps")
    except (RuntimeError, ValueError, AttributeError):
        return None
    if not isinstance(steps, list):
        return None
    return [s.get("name") for s in steps
            if isinstance(s, dict) and s.get("conclusion") == "failure"]


def _opencode_review_lost(cr: dict, repo: str) -> bool:
    """True when an OpenCode review check failed only because no review was produced.

    The check run's called job must be gha's `review` or `require-review` job,
    by the last ` / ` part of its name. The review job must have failed at
    `_OPENCODE_LOST_STEP` alone. The require-review gate must have failed at
    `_OPENCODE_GATE_STEP` alone, and every other failed job of its run must
    have failed at `_OPENCODE_LOST_STEP` alone. Any other failed step or job,
    an unreadable job, or a run whose jobs cannot be listed returns False, so
    the run keeps blocking (ai-config#6976).
    """
    job_name = (cr.get("name") or "").split(" / ")[-1]
    if job_name not in ("review", "require-review"):
        return False
    m = _JOB_URL_RE.search(cr.get("html_url") or "")
    if not m:
        return False
    run_id, job_id = m.group(1), m.group(2)
    failed = _failed_steps(repo, job_id)
    if job_name == "review":
        return failed == [_OPENCODE_LOST_STEP]
    if failed != [_OPENCODE_GATE_STEP]:
        return False
    try:
        jobs = json.loads(fetch(
            ["gh", "api", f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100"]
        )).get("jobs")
    except (RuntimeError, ValueError, AttributeError):
        return False
    if not isinstance(jobs, list):
        return False
    reviews = [j for j in jobs if isinstance(j, dict)
               and j.get("id") != int(job_id)
               and j.get("conclusion") == "failure"]
    if not reviews:
        return False
    return all(_failed_steps(repo, str(j.get("id"))) == [_OPENCODE_LOST_STEP]
               for j in reviews)


def _listed(data: object, key: str) -> Optional[list]:
    """The complete list under `key` in one API reply, or None if not whole."""
    total = data.get("total_count") if isinstance(data, dict) else None
    if not isinstance(total, int) or isinstance(total, bool):
        return None
    rows = data.get(key)
    if total == 0 and not rows:
        return []
    if not isinstance(rows, list) or len(rows) != total:
        return None  # a count alone, or a list cut at one page
    return rows if all(isinstance(r, dict) for r in rows) else None


# Where CI services keep their configuration, in lower case: a directory ends
# in "/", and any other entry is a file at the repository root. A service not
# listed is still seen when it has reported on the head or a branch tip.
CI_CONFIG_PATHS = (
    ".github/workflows/", ".circleci/", ".buildkite/", ".semaphore/", ".teamcity/",
    ".woodpecker/", ".gitea/workflows/", ".forgejo/workflows/",
    "jenkinsfile", ".travis.yml", ".gitlab-ci.yml", ".drone.yml", ".cirrus.yml",
    ".cirrus.star", ".woodpecker.yml", ".woodpecker.yaml", "appveyor.yml",
    ".appveyor.yml", "azure-pipelines.yml", "azure-pipelines.yaml",
    "bitbucket-pipelines.yml", "buildspec.yml", "buildspec.yaml",
    "cloudbuild.yml", "cloudbuild.yaml", "codemagic.yaml", "wercker.yml",
)


def _fetch_ci(cmd: List[str]):
    """Read one REST reply for `_repo_has_no_ci`: live in a cloud run that has `gh`."""
    return json.loads(run_cmd(cmd) if _AUTO_PAYLOAD else fetch(cmd))


def _is_ci_config(path: str) -> bool:
    """Whether a tree path is one of CI_CONFIG_PATHS."""
    low = path.lower()
    return any(low.startswith(p) if p.endswith("/") else low == p for p in CI_CONFIG_PATHS)


def _tree_has_ci_config(repo: str, ref: str) -> bool:
    """Whether the commit `ref` holds a CI configuration file.

    Reads the git tree, since a missing directory and a refused read are both
    errors on the contents endpoint. An unreadable or cut tree raises.
    """
    data = _fetch_ci(["gh", "api", f"repos/{repo}/git/trees/{ref}?recursive=1"])
    tree = data.get("tree") if isinstance(data, dict) else None
    if not isinstance(tree, list) or data.get("truncated") is not False:
        raise ValueError(f"no complete tree for {ref}")
    if not all(isinstance(e, dict) and isinstance(e.get("path"), str) for e in tree):
        raise ValueError(f"malformed tree for {ref}")
    return any(_is_ci_config(e["path"]) for e in tree)


# Apps whose empty check suite says nothing about CI: each opens one on every
# push, whether or not it ever reports a run (ai-config#5892). Any other app's
# empty suite may be a CI service that has not started.
NON_CI_APPS = {"claude", "cursor", "codecov"}


def _commit_shows_no_ci(repo: str, ref: str) -> bool:
    """Whether every check suite on `ref` is an empty one from NON_CI_APPS."""
    suites = _listed(_fetch_ci(
        ["gh", "api", f"repos/{repo}/commits/{ref}/check-suites?per_page=100"]),
        "check_suites")
    if suites is None:
        return False
    for suite in suites:
        app = suite.get("app")
        slug = app.get("slug") if isinstance(app, dict) else None
        if str(slug) not in NON_CI_APPS or suite.get("latest_check_runs_count") != 0:
            return False
    return True


def _repo_has_no_ci(repo: str, sha: str, base_ref: Optional[str] = None) -> bool:
    """True only when the repo shows no sign of CI for this PR.

    A repo with workflows but no runs is a stalled or missing CI, a real
    problem, so any read that fails or is absent from the payload answers
    False and the caller keeps failing (ai-config#5065).

    Two things that look like CI are not (ai-config#5892). An installed app
    opens an empty check suite on every push, so an empty suite from
    NON_CI_APPS is skipped. A registered workflow can also exist only on an
    unrelated branch, so the head, the base and the default branch (where
    `pull_request_target` workflows are read) are searched for CI files.
    A `dynamic/` workflow has no file, so it counts, except Copilot's agent.

    An outside CI service that has not started leaves no trace on the head, so
    the tips of the base and default branches are read too: none of the three
    commits may carry another suite or any commit status. A `--from-json`
    payload holds only counts and statuses for the head, so there only zero
    workflows, zero suites and an empty status list pass. A cloud run builds
    its own payload: with `gh` it reads all of this live, and without `gh` the
    payload rule applies.
    """
    try:
        workflows = _listed(_fetch_ci(
            ["gh", "api", f"repos/{repo}/actions/workflows?per_page=100"]), "workflows")
        if workflows is None:
            return False
        if _FETCHER is not None and not _AUTO_PAYLOAD:
            return (not workflows and _commit_shows_no_ci(repo, sha)
                    and _fetch_ci(["gh", "api", f"repos/{repo}/commits/{sha}/status"])
                    .get("statuses") == [])
        paths = [str(w.get("path", "")) for w in workflows]
        if not base_ref or any(
                not p.startswith((".github/workflows/", "dynamic/copilot-swe-agent/"))
                for p in paths):
            return False
        refs = (sha, urllib.parse.quote(base_ref, safe=""), "HEAD")
        return (not any(_tree_has_ci_config(repo, ref) for ref in refs)
                and all(_commit_shows_no_ci(repo, ref)
                        and _listed(_fetch_ci(
                            ["gh", "api", f"repos/{repo}/commits/{ref}/status"]),
                            "statuses") == []
                        for ref in refs))
    except (RuntimeError, ValueError):
        return False


def _commit_status_issues(repo: str, sha: str) -> List[str]:
    """Name each legacy commit status on the head that is not `success`.

    Some apps (`jules/review`) report through the commit status API, which the
    check-runs endpoint does not list, so an all-green check-run list can sit
    beside a pending or failed status (ai-config#3106). The combined endpoint
    holds only the latest status per context. A read that fails is an issue,
    since an unread signal set is not a clean one.
    """
    statuses: list = []
    page = 1
    while _FETCHER is None or page == 1:  # a payload holds every status at once
        try:
            data = json.loads(fetch(
                ["gh", "api",
                 f"repos/{repo}/commits/{sha}/status?per_page=100&page={page}"]))
        except (RuntimeError, ValueError) as exc:
            return [f"Could not read the commit statuses for {sha[:8]}: {exc}"]
        if isinstance(data, dict) and data.get("_not_in_payload"):
            return ["NOTE: commit statuses not checked: the payload carries no "
                    "'commit_statuses' (ai-config#3106)"]
        rows = data.get("statuses") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            return [f"Commit status response for {sha[:8]} holds no status list"]
        statuses.extend(rows)
        if len(rows) < 100:
            break
        page += 1
    return [
        f"Commit status '{row.get('context')}' is '{row.get('state')}'"
        + (f" ({row['target_url']})" if row.get("target_url") else "")
        + " (ai-config#3106)"
        for row in statuses if row.get("state") != "success"
    ]


def check_ci_runs(pr) -> Tuple[bool, List[str]]:
    sha = pr.head_sha
    repo = pr.repo
    check_runs = [{"name": cr.name, "status": cr.status, "conclusion": cr.conclusion, "html_url": cr.html_url,
                   "completed_at": cr.completed_at, "id": cr.id,
                   "annotations_count": cr.annotations_count} for cr in pr.get_check_runs()]

    issues = _commit_status_issues(repo, sha)
    # GitHub sometimes leaves a finished check run's `status` at `in_progress`
    # for tens of minutes while `conclusion` and `completed_at` are set
    # (ai-config#5637). Treat it as completed, once, here, so the supersede
    # and annotation logic below sees the same view; a run missing either
    # field stays in progress.
    for cr in check_runs:
        if (cr["status"] != "completed" and cr.get("conclusion")
                and _completed_at(cr) is not None):
            issues.append(
                f"NOTE: check run '{cr['name']}' has status '{cr['status']}' "
                f"but conclusion '{cr['conclusion']}' and completed_at "
                f"{cr['completed_at']}; GitHub's status is stale, so it is "
                "counted as completed (ai-config#5637)")
            cr["status"] = "completed"
    if not check_runs:
        if _repo_has_no_ci(repo, sha, getattr(pr, "base_ref", None)):
            blocked = any(not i.startswith("NOTE:") for i in issues)
            return not blocked, issues + [
                "NOTE: repo has no CI workflows for this PR and no CI check "
                "suite on this head; check-run gate not applicable "
                "(ai-config#5065, #5892)"
            ]
        issues.append(f"No check runs found for SHA {sha[:8]}")
        return False, issues

    # A job name is not unique across workflows: two workflows in one repo can
    # each define a job called `ubuntu-latest (release)`. Naming one alone is
    # therefore ambiguous exactly when it matters, and the ambiguity is
    # invisible in the rendered line, so nothing prompts the reader to check.
    # Disambiguate the duplicated names with the run's own URL, which the
    # payload already carries -- no extra API call.
    seen = {}
    for cr in check_runs:
        seen[cr["name"]] = seen.get(cr["name"], 0) + 1
    duplicated = {n for n, count in seen.items() if count > 1}

    # Concurrency `cancel-in-progress` leaves a superseded run `cancelled` beside
    # a later success with the same job name on the same SHA (ai-config#2277).
    # Scope by workflow file path, not name alone: two workflows can share a job
    # name (#1869) without one run superseding the other.
    workflow_cache: dict = {}
    # Successes per (job name, workflow path, event). A non-passing run is
    # excused only by a success that _supersedes (a LATER run, never an older
    # one: a regression after a pass still blocks).
    successes: Dict[Tuple[str, str, str], List[dict]] = {}
    for cr in check_runs:
        if cr.get("status") != "completed" or cr.get("conclusion") != "success":
            continue
        key = _supersede_key(cr, repo, workflow_cache)
        if key:
            successes.setdefault(key, []).append(cr)

    base_identical, base_note = _base_identical_runs(check_runs, pr)
    if base_note:
        issues.append(base_note)

    own_lookup_reported = False
    for cr in check_runs:
        name = cr["name"]
        status = cr["status"]
        conclusion = cr.get("conclusion")
        where = ""
        if name in duplicated:
            # `html_url` only. A check-suite id was tried as a fallback and
            # dropped: it is a different numeric namespace from the workflow-run
            # id that `gh run view` takes, so rendering it in the same slot
            # points the reader at nothing. And `check_suite` is documented as
            # `object or null`, so `.get("check_suite", {})` returns None on a
            # real payload -- `.get()` substitutes only for an absent KEY, not a
            # null VALUE -- and the AttributeError would exit 1, the status this
            # repo reserves for "not clean". A payload quirk would then read as
            # a PR regression. No annotation beats a wrong or fatal one.
            url = cr.get("html_url")
            where = f" ({url})" if url else ""

        if status != "completed":
            own, why_not = _own_actions_job(repo)
            if _is_own_job(cr, own):
                # A NOTE, not a pass: this job's failure on a later run still
                # blocks through the conclusion branch below.
                _OWN_JOB_ON_HEAD.add(repo)
                issues.append(
                    f"NOTE: check run '{name}'{where} is still in status "
                    f"'{status}', but it is the job running this script, which "
                    "cannot complete before this script does, so it is not "
                    "counted (ai-config#4521)")
                continue
            if why_not and not own_lookup_reported:
                # Said once, so a failed lookup does not look exactly like the
                # pre-#4521 loop with nothing explaining why.
                own_lookup_reported = True
                issues.append(
                    "NOTE: running inside GitHub Actions on this repo, but the "
                    f"calling job could not be identified ({why_not}), so every "
                    "unfinished check run is counted, the caller's own job "
                    "included (ai-config#4521)")
            issues.append(
                f"Check run '{name}'{where} is still in status '{status}'")
        elif (conclusion in ("success", "neutral", "skipped")
              and cr.get("annotations_count")
              and "all" not in _ANNOTATIONS_READ
              and cr.get("id") not in _ANNOTATIONS_READ
              and cr.get("id") not in base_identical
              and not _is_own_job(cr, _own_actions_job(repo)[0])):
            # A passing conclusion hides warning and notice annotations
            # (ai-config#4892). Reading them is part of "clean": fix each, or
            # say in the PR why it is a false positive, then pass the run id
            # to --annotations-read. The PR comment is enforced below
            # (ai-config#4893).
            issues.append(
                f"Check run '{name}'{where} passed but carries "
                f"{cr['annotations_count']} annotation(s) not yet read: run "
                f"`{BATCH_READ_CMD.format(repo=repo, sha=sha)}` once for every "
                "run on this head (ai-config#5779), "
                "fix each or report it as a false positive in the PR, then "
                f"rerun with `--annotations-read {cr.get('id')}` (or pass "
                "`--annotations-base auto` to set aside annotations the base "
                "tip also carries, ai-config#6972)"
                + (". GitHub keeps 10 per step at each level, so this job may have "
                   "printed others: the batch reader lists them as LOG ONLY "
                   "(ai-config#6883)" if cr["annotations_count"] >= 10 else ""))
        elif conclusion not in ("success", "neutral", "skipped"):
            # A cancelled or failed run is superseded once a later run of the
            # same job, workflow and event passes on this same head SHA
            # (ai-config#2277, #3343).
            key = _supersede_key(cr, repo, workflow_cache)
            if key and any(_supersedes(s, cr) for s in successes.get(key, [])):
                continue
            # A `cancelled` job says nothing about the code: it is a concurrency
            # or preempt cancellation. When the same job in the same workflow
            # and event group already passed on this head SHA, a cancelled run
            # (earlier or later, whatever its timestamps) is no regression:
            # measured on Morrison-Lab/lds#1422, where a comment-dispatched
            # review was preempted by a newer one. A `failure` is never
            # excused this way.
            if conclusion == "cancelled" and key and successes.get(key):
                continue
            if cr.get("id") in _WAIVED_RUNS:
                _WAIVED.append(f"check run '{name}' ({cr['id']}, {conclusion})")
                continue
            # Copilot's reviewer fails inside its own agent step when its
            # quota or service is out (ai-config#6414). With the reviewer
            # declared out of quota, that run says nothing about the code.
            if (name == "copilot-pull-request-reviewer"
                    and conclusion == "failure"
                    and "copilot" in _OUT_OF_QUOTA
                    and _copilot_agent_step_failed(cr, repo)):
                issues.append(
                    f"NOTE: check run '{name}'{where} failed inside the "
                    "Copilot agent step and copilot is declared with "
                    "--reviewer-out-of-quota, so it is not counted "
                    "(ai-config#6414)")
                continue
            # An OpenCode review that hung or lost its backend produced no
            # verdict (ai-config#6976). With opencode declared out of quota,
            # the waiver in adversarial-self-review.md applies, and the
            # self-review gate below still demands a clean read of the head.
            if (conclusion == "failure"
                    and "opencode" in _OUT_OF_QUOTA
                    and _opencode_review_lost(cr, repo)):
                issues.append(
                    f"NOTE: check run '{name}'{where} failed because OpenCode "
                    "produced no review, and opencode is declared with "
                    "--reviewer-out-of-quota, so it is not counted "
                    "(ai-config#6976)")
                continue
            issues.append(
                f"Check run '{name}'{where} completed with conclusion "
                f"'{conclusion}'")

    unread = sum("annotation(s) not yet read" in i for i in issues)
    if unread:
        unread_ids = [int(m.group(1)) for i in issues if "annotation(s) not yet read" in i
                      for m in [UNREAD_ID_RE.search(i)] if m]
        gate_note = _gate_list_note(repo, sha, unread_ids)
        if gate_note:
            issues.append(gate_note)
    if unread > UNREAD_RUNS_BUDGET_THRESHOLD:
        issues.append(_core_budget_note(unread, repo, sha))
    marked_read = [
        cr for cr in check_runs
        if cr.get("status") == "completed"
        and cr.get("conclusion") in ("success", "neutral", "skipped")
        and cr.get("annotations_count")
        and cr.get("id") not in base_identical
        and ("all" in _ANNOTATIONS_READ or cr.get("id") in _ANNOTATIONS_READ)]
    if marked_read and not _has_disposition_comment(pr, marked_read):
        issues.append(_missing_disposition_issue(len(marked_read), sha))
    return all(i.startswith("NOTE: ") for i in issues), issues


# The marker a disposition comment opens with (ai-config#4893).
DISPOSITION_MARKER = "Annotation dispositions for head"
# The line that answers Ezra's question about findings CI lets pass.
# An answer that starts with `<` is the unfilled placeholder.
SHOULD_FAIL_RE = re.compile(r"^Should fail CI: *[^\s<]", re.MULTILINE)


def _has_disposition_comment(pr, runs=()) -> bool:
    """True when a PR comment records the head's annotation dispositions.

    `--annotations-read` alone is the agent's word that it read the
    annotations; nothing showed what it concluded. On Morrison-Lab/mds#770 a
    `check-restated-results` warning was judged a false positive and merged
    with the reason written nowhere (ai-config#4893). The comment must name
    this head (its first 7 characters) after the marker, and must be newer
    than the head commit, so a disposition of an earlier head never counts.

    It must also be newer than the completion of every run in `runs` (the
    runs --annotations-read marks read), so a run that finished after the
    comment was posted, on the same head, is not credited to a comment that
    could not have read it (ai-config#6808). It must also carry a
    `Should fail CI: <answer>` line, which says whether anything that CI let
    pass should fail it (Ezra, 2026-12-31).
    """
    sha7 = (pr.head_sha or "")[:7].lower()
    head_date = pr.commit_date or ""
    # Fail closed: without the head's date, no comment can be shown newer.
    if not sha7 or not head_date:
        return False
    finished = [cr.get("completed_at") or "" for cr in runs]
    # Fail closed: a marked run with no completion time cannot be shown older.
    if not all(finished):
        return False
    floor = max([head_date] + finished)
    # The sha may sit in backticks (ai-config#6407).
    opening = re.compile(f"{re.escape(DISPOSITION_MARKER)} `?{re.escape(sha7)}", re.I)
    for comment in pr.get_comments():
        # The comment must BEGIN with the marker and this head: a quote of it
        # inside some other comment (a review, this checker's own message) is
        # no record. Leading blank lines are allowed.
        body = (comment.body or "").lstrip()
        if not opening.match(body) or not SHOULD_FAIL_RE.search(body):
            continue
        # ISO 8601 UTC timestamps from one API compare correctly as strings;
        # "newer" is strict, so a comment stamped with the head's own second
        # does not count.
        if (comment.created_at or "") <= floor:
            continue
        return True
    return False


def _missing_disposition_issue(count: int, sha: str) -> str:
    return (
        f"{count} passing run(s) with annotations were marked read by "
        "--annotations-read, but no PR comment newer than the head commit "
        "and than each of those runs' completion records what was done "
        "about them (a run that finished after the last dispositions "
        "comment needs a new one, ai-config#6808): post a comment beginning "
        f"`{DISPOSITION_MARKER} {sha[:7]}:` that names each warning or "
        "failure annotation as fixed or as a false positive, with the reason, "
        "and may group routine notices, and that has a line "
        "`Should fail CI: <what, or none and why>` naming any finding CI "
        "lets pass today that should fail it; start that line at column 0, "
        "with no bullet or bold, then rerun (ai-config#4893)")


# The marker gha's annotation-gate puts on the first line of its check run's
# output.text, and the line that lists the check-run ids (gha#2295, gha#3080).
GATE_LIST_MARKER = "<!-- annotation-gate-list -->"
GATE_IDS_RE = re.compile(r"^Check-run ids: ([\d,]+)\s*$", re.MULTILINE)
# The run id in an unread-annotations issue line, from its `--annotations-read <id>` hint.
UNREAD_ID_RE = re.compile(r"--annotations-read (\d+)`")


def gate_list_ids(text: str, sha: str) -> Optional[str]:
    """The ids line of an annotation-gate list written for `sha`, or None.

    None when the text is not such a list, names another head, or says rows
    were omitted, since a cut list does not name every annotation.
    """
    first = (text or "").split("\n", 1)[0]
    if not first.startswith(f"{GATE_LIST_MARKER} head={sha}") or "more row(s) omitted" in text:
        return None
    m = GATE_IDS_RE.search(text)
    return m.group(1) if m else None


def _gate_list_note(repo: str, sha: str, unread_ids: Optional[list] = None) -> Optional[str]:
    """A NOTE pointing at the annotation-gate check run's list for this head, if one exists (ai-config#7693).

    A run that finished after the gate is missing from its list, so the note
    names each unread run the list lacks (measured on Morrison-Lab/ifp#136,
    where the Claude review finished after the gate).
    """
    try:
        data = json.loads(fetch(["gh", "api",
                                 f"repos/{repo}/commits/{sha}/check-runs?check_name=annotation-gate&per_page=100"]))
    except (RuntimeError, PayloadError, ValueError) as exc:
        return f"NOTE: the annotation-gate check run could not be read ({type(exc).__name__}: {exc})"
    # A cloud payload answers every check-runs read with all of the head's runs,
    # so filter by name here too.
    gates = [c for c in data.get("check_runs") or [] if c.get("name") == "annotation-gate"]
    for cr in sorted(gates, key=lambda c: c.get("id") or 0, reverse=True):
        ids = gate_list_ids((cr.get("output") or {}).get("text") or "", sha)
        if ids:
            listed = {int(i) for i in ids.split(",") if i}
            ids = ",".join(i for i in ids.split(",") if i)
            missing = [i for i in (unread_ids or []) if i not in listed]
            if not missing:
                return (f"NOTE: the annotation-gate check run on this head lists every annotation in its details "
                        f"({cr.get('html_url')}): read that table instead of running the batch reader, "
                        f"then pass `--annotations-read {ids}` (ai-config#7693)")
            later = ",".join(str(i) for i in missing)
            return (f"NOTE: the annotation-gate check run on this head lists the annotations of the runs that "
                    f"had finished when it ran ({cr.get('html_url')}): read that table, read the annotations of "
                    f"run(s) {later} too, which finished after the gate "
                    f"(`gh api repos/{repo}/check-runs/<id>/annotations`), "
                    f"then pass `--annotations-read {ids},{later}` (ai-config#7693)")
    return None


# Above this many unread annotation runs, name the shared core budget (ai-config#5045).
UNREAD_RUNS_BUDGET_THRESHOLD = 5
BATCH_READ_CMD = "scripts/batch-read-annotations.py --repo {repo} --sha {sha}"


def _core_budget_note(unread: int, repo: str, sha: str) -> str:
    """A NOTE with the core budget from GET /rate_limit (free); a failed read is stated."""
    try:
        budget = github_rate_limit.core_budget(
            json.loads(fetch(["gh", "api", "rate_limit"]))["resources"]["core"])
    except (RuntimeError, PayloadError, ValueError, KeyError, TypeError) as exc:
        budget = f"could not be read ({type(exc).__name__}: {exc})"
    return (f"NOTE: {unread} run(s) carry unread annotations, and the GitHub core budget every "
            f"agent shares {budget}; read them with `{BATCH_READ_CMD.format(repo=repo, sha=sha)}`, "
            "not one call per run (ai-config#5045)")


WORKFLOW_DIR = ".github/workflows/"
# GitHub's compare endpoint lists at most this many files.
COMPARE_FILE_CAP = 300
# `workflow_call` and `workflow_dispatch` are left out on purpose: neither runs
# on a pull request, so adding or editing one gates nothing (ai-config#5099).
# A changed line in a workflow's diff that can alter which PRs it runs on, or
# which jobs exist: a trigger or filter key, a job condition, or a new/removed
# job (a key at two-space indent). Any other edit to an existing workflow
# (a step, a script line, a version pin) cannot add a check the head never ran
# (ai-config#4911).
WORKFLOW_GATE_LINE = re.compile(
    # Trigger and filter keys, at any depth.
    r"^[+-](?:\s*(?:on|pull_request|pull_request_target|push|schedule|"
    r"workflow_run|paths|paths-ignore|branches|"
    r"branches-ignore|tags|types)\s*:"
    # Job-level keys sit at four-space indent; the same words deeper are
    # step-level (an action version pin, a step condition) and gate nothing.
    r"|    (?:if|needs|runs-on|strategy|uses)\s*:"
    # A job key itself.
    # The two triggers left out above sit at the same indent, so exclude them.
    r"|  (?!(?:workflow_call|workflow_dispatch):)[\w-]+:\s*$)")


def workflow_edit_adds_no_check(entry: dict) -> bool:
    """True for a modified top-level workflow whose diff changes no trigger,
    filter, condition or job, so it cannot gate a PR it did not gate before."""
    name = entry.get("filename") or ""
    if (entry.get("status") != "modified"
            or "/" in name[len(WORKFLOW_DIR):]
            or not name.endswith((".yml", ".yaml"))):
        return False
    patch = entry.get("patch")
    if not isinstance(patch, str) or not patch:
        return False  # binary or too large to diff: cannot tell
    return not any(WORKFLOW_GATE_LINE.match(line) for line in patch.splitlines())


# Triggers that start no run for a pull request. `workflow_call` is left out:
# another workflow can call the new one on a pull request.
NON_PR_TRIGGERS = {"schedule", "workflow_dispatch"}


def pr_file_entries(pr) -> List[List[str]]:
    """Each file the PR changes, as [path] or, for a rename, [new, old].

    Raises RuntimeError or PayloadError when the list cannot be read.
    """
    raw = fetch(["gh", "api", f"repos/{pr.repo}/pulls/{pr.pr_num}/files",
                 "--paginate", "--jq",
                 '.[] | [.filename, (.previous_filename // empty)] | join("\\t")'])
    return [[n.strip() for n in line.split("\t") if n.strip()]
            for line in str(raw or "").splitlines() if line.strip()]


def pr_file_patches(pr) -> List[dict]:
    """Each file the PR changes, with its `filename`, `changes` and `patch`.

    Raises RuntimeError or PayloadError when the list cannot be read.
    """
    raw = fetch(["gh", "api", f"repos/{pr.repo}/pulls/{pr.pr_num}/files",
                 "--paginate", "--jq", ".[] | {filename, changes, patch}"])
    return [json.loads(line) for line in str(raw or "").splitlines() if line.strip()]


def added_file_text(entry: dict) -> Optional[str]:
    """The whole text of a file the diff adds, or None if the patch lacks any of it."""
    head, _, body = (entry.get("patch") or "").partition("\n")
    size = re.match(r"@@ -0,0 \+1(?:,(\d+))? @@", head)
    lines = [line for line in body.splitlines() if not line.startswith("\\")]
    if (entry.get("status") != "added" or not size or len(lines) != int(size[1] or 1)
            or not all(line.startswith("+") for line in lines)):
        return None
    return "\n".join(line[1:] for line in lines)


def path_filter_misses(path_filter, pr_paths: Set[str]) -> bool:
    """True when a `paths` entry is a file name or a whole folder (`tools/**`)
    that surely matches none of the PR's files. Any other pattern is False."""
    if not isinstance(path_filter, str):
        return False
    if re.fullmatch(r"[\w./-]+", path_filter):
        return path_filter not in pr_paths
    folder = re.fullmatch(r"([\w.-]+(?:/[\w.-]+)*/)\*\*", path_filter)
    return bool(folder) and not any(p.startswith(folder[1]) for p in pr_paths)


def new_workflow_skips(entry: dict, pr_paths: Optional[Set[str]], base: str) -> bool:
    """True for a new top-level workflow that could not have run on this PR.

    Every trigger must be one that starts no run for a pull request, or a
    `pull_request` whose `paths` are file names or whole folders (`tools/**`)
    the PR does not change. A `push` to the base branch alone, with the same
    kind of `paths`, also passes: the merge changes only the PR's files.
    Anything else, another pattern or an unreadable file included, is False
    (ai-config#7049, ai-config#7666).
    """
    name = entry.get("filename") or ""
    text = added_file_text(entry)
    if text is None or "/" in name[len(WORKFLOW_DIR):] or not name.endswith((".yml", ".yaml")):
        return False
    try:
        import yaml
        doc = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 -- no parser, or no parse: the caller blocks
        return False
    # YAML 1.1 reads a bare `on` key as the boolean True.
    triggers = (doc.get(True) or doc.get("on")) if isinstance(doc, dict) else None
    if isinstance(triggers, str):
        triggers = [triggers]
    if isinstance(triggers, list):
        triggers = {str(t): None for t in triggers}
    if not isinstance(triggers, dict) or not triggers:
        return False
    for trigger, options in triggers.items():
        if trigger in NON_PR_TRIGGERS:
            continue
        paths = options.get("paths") if isinstance(options, dict) else None
        base_push = (trigger == "push" and paths is not None
                     and set(options) == {"branches", "paths"} and options["branches"] == [base])
        if (not (trigger == "pull_request" or base_push) or pr_paths is None
                or not isinstance(paths, list) or not paths
                or not all(path_filter_misses(p, pr_paths) for p in paths)):
            return False
    return True


def shared_file_notes(pr, base_entries: List[dict]) -> List[str]:
    """A NOTE naming the PR's files that the base also changed since the merge base.

    Two green PRs that edit one file can merge without a conflict and still break
    the base: dlg#102 broke a test that dlg#106 had added nine hours earlier
    (ai-config#7307). Same file only: whole directories overlap too often to read.
    """
    try:
        mine = {n for names in pr_file_entries(pr) for n in names}
    except (RuntimeError, PayloadError) as exc:
        return [f"NOTE: files changed on both sides not checked: {exc} (ai-config#7307)"]
    theirs = {e.get(key) for e in base_entries for key in ("filename", "previous_filename")}
    shared = sorted(mine & (theirs - {None}))
    if not shared:
        return []
    shown = ", ".join(shared[:5]) + (f" and {len(shared) - 5} more" if len(shared) > 5 else "")
    return [f"NOTE: {pr.base_ref} also changed {shown} since this head's merge base. "
            "If the checks here started before that change, run the repository's quick "
            "tests on the merged tree before merging (ai-config#7307)"]


def crossref_drift_issues(pr, base_entries: List[dict]) -> List[str]:
    """Blocking issues for cross-reference ids the PR and the base break together.

    One renames an id while the other cites the old one: no conflict, both
    green, and the site build fails after the merge (gha#3230). Merging the
    base in clears it, since the PR's own checks then see both edits.
    """
    theirs = id_changes(base_entries)
    if not any(theirs):
        return []
    try:
        mine = id_changes(pr_file_patches(pr))
    except (RuntimeError, PayloadError, ValueError) as exc:
        return [f"NOTE: cross-reference ids changed on both sides not checked: {exc} (gha#3230)"]
    issues = [f"{clash}. Merge {pr.base_ref} into the branch, fix the id, and let CI re-run "
              "(gha#3230)" for clash in base_clashes(theirs, mine, pr.base_ref)]
    unread = sorted(set(theirs.unread + mine.unread))
    if unread:
        issues.append(f"NOTE: GitHub gave no patch for {', '.join(unread[:5])}, so its "
                      "cross-reference ids were not compared (gha#3230)")
    return issues


def capped_drift(pr, data: dict, quoted_base: str) -> Tuple[Optional[str], List[dict]]:
    """Why a comparison cut off at COMPARE_FILE_CAP files must block, or None,
    and the changed source pages it left out.

    Two things can hide past the cap: a workflow change, which the tree ids of
    `.github/workflows` rule out (ai-config#7910), and a renamed cross-reference
    id. The id matters only to a PR that touches one, and the pages the
    comparison left out are then read from the two git trees (ai-config#7917).
    """
    def get_json(path: str) -> Any:
        return json.loads(fetch(["gh", "api", path]))

    same = data.get("workflows_unchanged")
    if same is None and _FETCHER is None:
        try:
            same = workflows_unchanged(data, pr.repo, quoted_base, get_json)
        except (RuntimeError, ValueError):
            same = False
    if same is not True:
        return f"so a {WORKFLOW_DIR} change cannot be ruled out", []
    unknown = "so a renamed cross-reference id that this PR cites cannot be ruled out"
    try:
        changed = pr_file_entries(pr)
        if not any(is_source(n) for names in changed for n in names):
            # An empty or cut-off list could hide a page.
            return (None if 0 < len(changed) < PR_FILES_CAP else unknown), []
        # A page that lost its source suffix leaves no patch that id_changes reads.
        if (len(changed) >= PR_FILES_CAP
                or any(is_source(names[-1]) and not is_source(names[0]) for names in changed)):
            return unknown, []
        mine = id_changes(pr_file_patches(pr))
        if not may_clash(mine):
            return None, []
        if _FETCHER is None:
            return None, unlisted_sources(data, pr.repo, quoted_base, mine, get_json)
    except (RuntimeError, PayloadError, ValueError) as exc:
        return f"{unknown} ({exc})", []
    recorded = data.get("unlisted_sources")
    if not isinstance(recorded, list) or not all(isinstance(e, dict) for e in recorded):
        return unknown, []
    return None, recorded


def check_base_drift(pr) -> Tuple[bool, List[str]]:
    """Refuse a head the base branch has added a CI gate behind.

    Every other criterion reads the PR head, so a branch cut before a new
    check landed on the base passes all of them and still turns the base red
    on merge: #2965 did exactly that to `validate` on main (ai-config#2982).
    `mergeStateStatus` cannot see it either, since nothing conflicts.

    Blocking when the base gained commits since the merge base AND one of
    them touched `.github/workflows/`, which is where a new check would be
    added. A gate added only by editing a script an existing workflow already
    runs is not caught. Drift with no workflow change is a NOTE.

    An edit to an existing top-level workflow that changes no trigger, filter,
    condition or job is also a NOTE: it adds no check the head never ran, and
    blocking on it reset every PR on a repository whose workflows change
    faster than one CI run (ai-config#4911). So is a new workflow that could
    not have run on this PR (`new_workflow_skips`, ai-config#7049).

    A cross-reference id that one side renamed and the other cites blocks too
    (`crossref_drift_issues`, gha#3230). `capped_drift` decides when the
    comparison is too long to list every file.
    """
    if pr.state and pr.state != "OPEN":
        return True, []
    base, sha = pr.base_ref, pr.head_sha
    if not base or not sha:
        return True, ["NOTE: base drift not checked: the PR names no base branch "
                      "or head SHA (ai-config#2982)"]
    quoted = urllib.parse.quote(base, safe="/")
    try:
        data = json.loads(fetch(["gh", "api", f"repos/{pr.repo}/compare/{sha}...{quoted}"]))
    except RuntimeError as exc:
        # Exit 2, not a NOTE: a NOTE would pass the PR on a gate that never
        # ran, and exit 1 would read as a verdict about the PR.
        die(f"Could not read how far {base} has moved past this head: {exc}")
    if not isinstance(data, dict) or data.get("_not_in_payload"):
        return True, ["NOTE: base drift not checked: the payload has no "
                      "'base_compare' (rebuild it with build-pr-payload.py; "
                      "ai-config#2982)"]
    behind = data.get("ahead_by")
    raw_files = data.get("files")
    if (not isinstance(behind, int) or isinstance(behind, bool) or behind < 0
            or not isinstance(raw_files, (list, type(None)))):
        return False, [f"Could not read how far {base} has moved past this head "
                       f"(compare 'ahead_by' was {behind!r}, 'files' a "
                       f"{type(raw_files).__name__}; ai-config#2982)"]
    if behind == 0:
        return True, []
    entries = [f for f in (raw_files or []) if isinstance(f, dict)]
    files = [f.get("filename") or "" for f in entries]
    gates = sorted({(f.get("filename") or "") for f in entries
                    if (f.get("filename") or "").startswith(WORKFLOW_DIR)
                    and not workflow_edit_adds_no_check(f)})
    quiet = sorted({f["filename"] for f in entries
                    if (f.get("filename") or "").startswith(WORKFLOW_DIR)
                    and workflow_edit_adds_no_check(f)})
    skipped = []
    if any(f.get("status") == "added" and f.get("filename") in gates for f in entries):
        try:
            changed = pr_file_entries(pr)
        except (RuntimeError, PayloadError):
            changed = []
        pr_paths = {n for names in changed for n in names}
        if not changed or len(changed) >= PR_FILES_CAP:
            pr_paths = None
        skipped = sorted({f["filename"] for f in entries
                          if f.get("filename") in gates and new_workflow_skips(f, pr_paths, base)})
        gates = [g for g in gates if g not in skipped]
    if not gates:
        if len(files) >= COMPARE_FILE_CAP:
            capped, unlisted = capped_drift(pr, data, quoted)
            entries += unlisted
            if capped:
                return False, [
                    f"{base} gained {behind} commit(s) since this head's merge base "
                    f"and the comparison lists {len(files)} files, the endpoint's "
                    f"cap, {capped}. Merge {base} into the branch and let CI "
                    "re-run (ai-config#2982)"]
        notes = []
        if skipped:
            notes.append(f"NOTE: head is {behind} commit(s) behind {base}; the new "
                         f"workflow(s) {', '.join(skipped)} could not have run on this "
                         "PR (ai-config#7049)")
        if quiet:
            notes.append(f"NOTE: head is {behind} commit(s) behind {base}, which edited "
                         f"{', '.join(quiet)} but no pull request trigger, filter, job or "
                         f"job condition there, so {base} need not be merged in. A new "
                         "step in an existing job has not run on this head "
                         "(ai-config#4911, ai-config#7112)")
        if not notes:
            notes.append(f"NOTE: head is {behind} commit(s) behind {base}; none "
                         f"of them changed {WORKFLOW_DIR} (ai-config#2982)")
        id_issues = crossref_drift_issues(pr, entries)
        return (all(i.startswith("NOTE: ") for i in id_issues),
                notes + shared_file_notes(pr, entries) + id_issues)
    shown = ", ".join(gates[:5]) + (" ..." if len(gates) > 5 else "")
    return False, [
        f"{base} gained {behind} commit(s) since this head's merge base, "
        f"including changes to {shown}. A check added there never ran on this "
        f"head, so green CI here does not show it passes. Merge {base} into "
        f"the branch and let CI re-run (ai-config#2982)"]


def check_required_checks(pr) -> Tuple[bool, List[str]]:
    """Refuse a head that GitHub holds as blocked by a required check that never ran.

    Every other criterion reads the check runs that exist, so a required check
    that never posted is invisible: lds#2125 read FULLY CLEAN while its ruleset
    required `annotation-gate`, which had no run on the head, and GitHub held
    the PR as `blocked` (ai-config#5143).

    Reads the base branch's required status checks from its rulesets
    (`GET /repos/{repo}/rules/branches/{base}`) and from its classic branch
    protection (ai-config#7140), and fails with a named line when a required
    context has no check run (or status) on the head. The classic list comes
    from the branch itself, since `.../protection` needs admin rights. Also treats
    `mergeable_state` `blocked` or `behind` as not clean. A `--from-json`
    payload carries neither read, so the check is a NOTE there.
    """
    if pr.state and pr.state != "OPEN":
        return True, []
    if _FETCHER is not None:
        return True, ["NOTE: required checks not checked: a --from-json payload "
                      "carries no ruleset or merge state (ai-config#5143)"]
    base, sha = pr.base_ref, pr.head_sha
    if not base or not sha:
        return True, ["NOTE: required checks not checked: the PR names no base "
                      "branch or head SHA (ai-config#5143)"]
    issues: List[str] = []
    quoted = urllib.parse.quote(base, safe="/")
    try:
        rules = json.loads(fetch(["gh", "api", f"repos/{pr.repo}/rules/branches/{quoted}"]))
        branch = json.loads(fetch(["gh", "api", f"repos/{pr.repo}/branches/{quoted}"]))
        info = json.loads(fetch(["gh", "api", f"repos/{pr.repo}/pulls/{pr.pr_num}"]))
    except (RuntimeError, ValueError) as exc:
        # Exit 2, not a NOTE: a NOTE would pass the PR on a gate that never ran.
        die(f"Could not read the required checks or merge state of {pr.repo}#{pr.pr_num}: {exc}")
    required = set()
    for rule in rules if isinstance(rules, list) else []:
        if isinstance(rule, dict) and rule.get("type") == "required_status_checks":
            for item in (rule.get("parameters") or {}).get("required_status_checks") or []:
                if isinstance(item, dict) and item.get("context"):
                    required.add(item["context"])
    protection = (branch.get("protection") if isinstance(branch, dict) else None) or {}
    classic = protection.get("required_status_checks") or {}
    required |= {c for c in classic.get("contexts") or [] if isinstance(c, str) and c}
    if required:
        present = {cr.name for cr in pr.get_check_runs()}
        try:
            status = json.loads(fetch(["gh", "api", f"repos/{pr.repo}/commits/{sha}/status"]))
            present |= {s.get("context") for s in status.get("statuses") or []
                        if isinstance(s, dict)}
        except (RuntimeError, ValueError, AttributeError):
            pass
        missing = sorted(required - present)
        if missing:
            issues.append(
                f"Required check(s) never ran on this head: {', '.join(missing)}. "
                f"The {base} rules require them, so GitHub will not merge it "
                f"(ai-config#5143)")
    state = (info.get("mergeable_state") if isinstance(info, dict) else "") or ""
    if state in ("blocked", "behind") and not issues:
        issues.append(
            f"GitHub holds this PR as {state!r} and no missing required check "
            f"explains it: look for a required review, an unresolved-thread "
            f"rule or a head behind {base} (ai-config#5143)")
    elif state in ("behind", "dirty"):
        issues.append(f"GitHub reports mergeable_state {state!r} (ai-config#5143)")
    issues.extend(_unstarted_workflow_runs(pr.repo, sha))
    return not issues, issues


def _json_read(path: str, what: str):
    try:
        return json.loads(fetch(["gh", "api", path]))
    except (RuntimeError, ValueError) as exc:
        # Exit 2, not a NOTE: a NOTE would pass the PR on a gate that never ran.
        die(f"Could not read {what}: {exc}")


def _paged_listing(path: str, key: str, what: str) -> List[dict]:
    """Every entry under *key* across all pages of *path*; exits 2 on a malformed page.

    *path* already holds a query string; each page adds per_page and page.
    """
    items: List[dict] = []
    page = 1
    while True:
        data = _json_read(f"{path}&per_page=100&page={page}", what)
        batch = data.get(key) if isinstance(data, dict) else None
        total = data.get("total_count") if isinstance(data, dict) else None
        if not isinstance(batch, list) or not isinstance(total, int):
            die(f"The listing of {what} is malformed")
        items.extend(x for x in batch if isinstance(x, dict))
        if not batch or len(items) >= total:
            return items
        page += 1


def _head_workflow_runs(repo: str, sha: str) -> List[dict]:
    """Every workflow run on *sha*, all pages; exits 2 on a malformed listing."""
    return _paged_listing(f"repos/{repo}/actions/runs?head_sha={sha}", "workflow_runs",
                          f"the workflow runs on {sha[:8]} in {repo}")


def _no_job_ran(repo: str, run: dict) -> bool:
    """True when no job of *run* got a runner or ran a step.

    A count of jobs is not enough: lds run 46851411112 listed no jobs when it
    failed and, an hour later, one `annotation-gate` job with no runner and no
    steps, a check run posted into the same suite (ai-config#6325).
    """
    jobs = _paged_listing(f"repos/{repo}/actions/runs/{run.get('id')}/jobs?filter=latest", "jobs",
                          f"the jobs of workflow run {run.get('id')} in {repo}")
    return not any(j.get("runner_name") or j.get("steps") for j in jobs)


def _unstarted_workflow_runs(repo: str, sha: str) -> List[str]:
    """Name each workflow run on *sha* that failed with no job run.

    A workflow file GitHub cannot run (a parse error, an expression over its
    size cap) gets a run that ends `failure` or `startup_failure` in which no
    job gets a runner or runs a step; GitHub names it by its file path. It
    posts no check run of its own, so check_ci_runs never sees it, and a
    ruleset that does not require its context lets the PR read clean:
    lds#3536 head 816cf0b5 passed at 2026-12-02 10:08 UTC with Cluster checks
    never run (lds#3558, ai-config#6325). Every failed run's jobs are read,
    since a workflow with no `name:` is named by its path too. A later
    successful run of the same file and event on the same head excuses an
    earlier one.
    """
    runs = _head_workflow_runs(repo, sha)
    passed = {(r.get("path"), r.get("event"), r.get("created_at") or "")
              for r in runs if r.get("conclusion") == "success"}
    issues = []
    for run in runs:
        if (run.get("status") != "completed"
                or run.get("conclusion") not in ("failure", "startup_failure")):
            continue
        path, event = run.get("path") or "", run.get("event")
        if any(p == path and e == event and created > (run.get("created_at") or "")
               for p, e, created in passed):
            continue
        if run.get("conclusion") == "startup_failure" or _no_job_ran(repo, run):
            issues.append(
                f"Workflow {path or run.get('name')} failed to start on this head "
                f"({event} run {run.get('html_url') or run.get('id')}, conclusion "
                f"{run.get('conclusion')}, no job ran), so none of its checks ran: "
                "fix the workflow file, or merge the base if the broken file came "
                "from it, and push again (ai-config#6325)")
    return issues


def check_maintainer_feedback(pr) -> Tuple[bool, List[str]]:
    """Fail when a maintainer comment, review or inline comment has no later
    agent reply that quotes it: the merge hook denies the same state
    (ai-config#4611, ai-config#5577, ai-config#5587)."""
    pr_data = dict(getattr(pr, "_data", {}) or {})
    inline_note = ""
    try:
        pr_data["reviewComments"] = pr.review_comments
    except PayloadError:
        # A --from-json payload may omit inline comments; the surface that
        # needs them (check_review_comments) still fails fast on its own.
        inline_note = " (inline comments not in the payload, so not checked)"
    unread = unread_maintainer_feedback(pr_data)
    if not unread:
        print(f"✓ No maintainer feedback is unanswered by an agent reply{inline_note}.")
        return True, []
    return False, [
        f"Maintainer feedback no agent reply has answered: {item}. Fix it, rebut "
        "it, defer it or answer it, in a reply with the agent footer that quotes a whole "
        "line of it, or 12 or more characters of one (ai-config#5587)" for item in unread]


# What was done: on the opening line, or as a list that starts under it.
# An item needs a word: not a separator, an empty checkbox or an HTML comment.
_ANSWER_TEXT = (r"(?:[ \t]*\S|\s*\n[ \t]*(?:[-*+]|\d+[.)])[ \t]+(?![ \t])"
                r"(?:\[[ xX]\][ \t]+(?![ \t]))?(?!<!--)(?!\[[ xX]\])[^\w\n]{0,6}\w)")
# The comment opening that answers Copilot's suppressed findings (ai-config#3170).
SUPPRESSED_ANSWER_RE = re.compile(r"Suppressed findings:" + _ANSWER_TEXT, re.IGNORECASE)


# The comment opening that answers a Claude review's suggestions (ai-config#7600).
SUGGESTIONS_ANSWER_RE = re.compile(r"Suggestions answered:" + _ANSWER_TEXT, re.IGNORECASE)


def _last_agent_reply(pr, opening: "re.Pattern[str]") -> str:
    """When a maintainer login's latest agent reply that starts with *opening* was posted, or ""."""
    data = getattr(pr, "_data", {}) or {}
    maintainers = maintainer_logins()
    return max(
        (item.get("createdAt") or item.get("submittedAt") or ""
         for item in [*(data.get("comments") or []), *(data.get("reviews") or [])]
         if ((item.get("author") or {}).get("login") or "").lower() in maintainers
         and AGENT_REPLY_RE.search(item.get("body") or "")
         and opening.match(item.get("body") or "")),
        default="")


def check_review_suggestions(pr) -> Tuple[bool, List[str]]:
    """Fail when a Claude review lists suggestions that no later agent reply answers (ai-config#7600).

    A review can be clean and still list them, so the verdict check does not see
    them. The answer is an agent reply from a maintainer login that opens with
    `Suggestions answered:`, posted after the review. A later clean review is not
    an answer: it may not repeat an older round's suggestions."""
    data = getattr(pr, "_data", {}) or {}
    answered = _last_agent_reply(pr, SUGGESTIONS_ANSWER_RE)
    issues: List[str] = []
    for item in [*(data.get("comments") or []), *(data.get("reviews") or [])]:
        body, author = item.get("body") or "", (item.get("author") or {}).get("login") or ""
        when = item.get("createdAt") or item.get("submittedAt") or ""
        if (answered and answered > when) or _reviewer_identity(body, author) != "Claude":
            continue
        labels = suggestion_labels(body)
        if labels:
            issues.append(
                f"Claude review at {when} lists suggestions ({'; '.join(labels)[:200]}) that no "
                "agent reply has answered: address, rebut or defer each one, and post a PR "
                "comment that opens with `Suggestions answered:` and says what you did with "
                "each (ai-config#7600)")
    if not issues:
        print("✓ No Claude review suggestion is unanswered.")
    return not issues, issues


# The comment opening that answers a preview check's report (ai-config#7716).
PREVIEW_ANSWER_RE = re.compile(r"Preview reports answered:" + _ANSWER_TEXT, re.IGNORECASE)


def _comment_updated(pr, comment: dict) -> str:
    """When *comment* was last edited, or "" when that cannot be told.

    `gh pr view` leaves that time out, so it is read by id. A payload without
    it gives "", not the creation time, since an answer to an older report
    would then pass for an answer to the current one. GitHub also moves the
    time when a comment is hidden, which can only ask for the answer again."""
    found = re.search(r"#issuecomment-(\d+)$", comment.get("url") or "")
    if not comment.get("updatedAt") and found and _FETCHER is None:
        live = _gh_api_json(f"repos/{pr.repo}/issues/comments/{found.group(1)}")
        return live.get("updated_at") or ""
    return comment.get("updatedAt") or ""


def check_preview_reports(pr) -> Tuple[bool, List[str]]:
    """Fail when a preview check's PR comment lists problems no agent reply answers (ai-config#7716).

    The check edits its one comment on every preview build, so a fix turns the
    comment into an all-clear. Otherwise the answer is an agent reply from a
    maintainer login that opens with `Preview reports answered:`, posted after
    the comment's last edit."""
    data = getattr(pr, "_data", {}) or {}
    answered = _last_agent_reply(pr, PREVIEW_ANSWER_RE)
    issues: List[str] = []
    for comment in data.get("comments") or []:
        login = ((comment.get("author") or {}).get("login") or "").removesuffix("[bot]")
        name = reporting_check(comment.get("body") or "") if login == "github-actions" else ""
        if not name:
            continue
        when = _comment_updated(pr, comment)
        if answered and when and answered > when:
            continue
        issues.append(
            f"The {name} comment (last edited {when or 'at an unknown time'}) lists problems this "
            "PR causes, and no agent reply has answered it: fix them and wait for the next "
            "preview to update the comment, or post a PR comment that opens with `Preview "
            "reports answered:` and says for each one why it stays (ai-config#7716)")
    if not issues:
        print("✓ No slide-height or PDF-margin report is unanswered.")
    return not issues, issues


def check_copilot_suppressed(pr) -> Tuple[bool, List[str]]:
    """Fail when a Copilot review holds a collapsed block of suppressed
    findings that no later agent reply answers (ai-config#3170).

    Such a finding makes no inline comment and states no verdict, so no other
    check here sees it. A review that also reads as not clean is checked too,
    since a later clean verdict clears that verdict and not the finding. The
    answer is an agent reply from a maintainer login that opens with
    `Suppressed findings:`, posted after the review. One exact form, so a
    comment that mentions the block, quotes the form, or puts the line under
    a heading, as a review does, does not answer it."""
    data = getattr(pr, "_data", {}) or {}
    answered = _last_agent_reply(pr, SUPPRESSED_ANSWER_RE)

    issues: List[str] = []
    for review in data.get("reviews") or []:
        body, author = review.get("body") or "", (review.get("author") or {}).get("login") or ""
        if _reviewer_identity(body, author) != "Copilot":
            continue
        labels = suppressed_block_labels(
            *strip_cited_finding_vocab_with_mask(body), match_is_cited)
        when = review.get("submittedAt") or ""
        if not labels or (answered and answered > when):
            continue
        issues.append(
            f"Copilot review at {when} has a collapsed findings block "
            f"({'; '.join(labels)}) that no agent reply has answered: read it in the "
            "review body, fix or rebut each finding, and post a PR comment "
            "that opens with `Suppressed findings:` and says what you did with "
            "each (ai-config#3170)")
    if not issues:
        print("✓ No collapsed Copilot findings block is unanswered.")
    return not issues, issues


def check_section_links(pr) -> Tuple[bool, List[str]]:
    """Fail a notes-repo PR whose description does not link every changed
    section of its preview (Ezra, 2026-12-01, ai-config#6291).

    The links are derived from the diff and the head's source by
    scripts/lib/section_links.py, which reads the PR through REST on its own:
    a --from-json payload carries neither the patches nor the source tree.
    A failure to derive them exits 2, since a gate that cannot read its input
    has not checked it and has no verdict on the PR (fail-fast.md, ai-config#7931).
    """
    repo = getattr(pr, "repo", "") or ""
    if not section_links.is_notes_repo(repo):
        return True, []
    number = str(getattr(pr, "pr_num", "") or "")
    try:
        reqs, gaps, _notes, site, exempt = section_links.check_pr(repo, number)
    except section_links.SectionLinksError as exc:
        die(f"Preview section links could not be derived ({exc}); run "
            f"`python3 scripts/check-pr-section-links.py {number} -R {repo}` "
            "(ai-config#6291)")
    if not gaps:
        print(f"✓ {len(reqs)} changed preview section(s) linked in the description.")
        return True, []
    if exempt:
        print(f"✓ {len(gaps)} of {len(reqs)} changed preview section(s) unlinked; "
              f"not blocking, since {exempt}.")
        return True, []
    urls = sorted({section_links.preview_url(site, number, r.suggested) for r in gaps})
    return False, [
        f"The description does not link {len(gaps)} of {len(reqs)} changed preview "
        f"section(s) (check-the-renders.md, ai-config#6291); add: {', '.join(urls)}"]


def check_preview_deployed(pr) -> Tuple[bool, List[str]]:
    """Fail a PR whose preview is not deployed for its current head.

    Ezra, 2026-12-09: "don't give me merge lines when the up-to-date preview
    build isn't deployed" (ai-config#6603). A repo with no preview workflow,
    or whose paths filter skips the diff, passes as exempt. The state is read
    through REST by scripts/lib/preview_deploy.py, or in --from-json mode from
    the payload's preview_deploy key, which build-pr-payload.py records with
    the same module; a failed read exits 2 (fail-fast.md, ai-config#7931).
    """
    repo = getattr(pr, "repo", "") or ""
    number = str(getattr(pr, "pr_num", "") or "")
    if _FETCHER is not None:
        # Payload mode may have no `gh`: build-pr-payload.py records the state.
        # A payload without the key, or with a failed read, is refused.
        value = _FETCHER.payload.get("preview_deploy")
        if value is None:
            raise PayloadError("payload has no 'preview_deploy' key; rebuild it with the "
                               "current scripts/build-pr-payload.py (ai-config#6603)")
        if not isinstance(value, dict) or "error" in value or value.get("status") not in (
                "deployed", "exempt", "missing") or not isinstance(value.get("stamp"), str):
            raise PayloadError(f"payload 'preview_deploy' is unusable: {value!r:.200}")
        print(value["stamp"])
        if value["status"] != "missing":
            return True, []
        return False, [f"{value['stamp']}: wait for the preview to deploy for this head "
                       "before merging or relaying a merge line (ai-config#6603)"]
    try:
        # The checker's own head, so the stamp and the FULLY CLEAN line
        # describe the same commit even if a push lands in between.
        result = preview_deploy.check(repo, number, head=getattr(pr, "head_sha", None) or None)
    except (preview_deploy.PreviewError, AttributeError, KeyError, TypeError, ValueError) as exc:
        die(f"Preview deploy state could not be read ({exc}); run "
            f"`python3 scripts/check-preview-deployed.py {number} -R {repo}` (ai-config#6603)")
    print(result.stamp())
    if result.status != "missing":
        return True, []
    return False, [f"{result.stamp()}: wait for the preview to deploy for this head "
                   "before merging or relaying a merge line (ai-config#6603)"]


def _gh_api_json(path: str) -> Any:
    """Parsed JSON of a live `gh api` read; read errors propagate.

    A list endpoint (its path carries `per_page`) is read every page, so a
    PR with more than 100 blockers is not cut off silently.
    """
    if "per_page=" not in path:
        return json.loads(run_cmd(["gh", "api", path]))
    pages = json.loads(run_cmd(["gh", "api", "--paginate", "--slurp", path]))
    if not isinstance(pages, list) or not all(isinstance(p, list) for p in pages):
        raise MergeBlockersError(f"the paginated read of {path} is not a list of pages")
    return [item for page in pages for item in page]


def _payload_merge_blockers() -> Optional[List[str]]:
    """The merge blockers a --from-json payload carries, or None outside payload mode.

    build-pr-payload.py records them under `merge_blockers` (a list of
    messages, or `{"error": ...}` when its reads failed). A payload without
    the key was built before the check existed; it is refused rather than
    read live, since payload mode may have no `gh` at all.
    """
    if _FETCHER is None:
        return None
    if "merge_blockers" not in _FETCHER.payload:
        raise PayloadError("payload has no 'merge_blockers' key; rebuild it with the "
                           "current scripts/build-pr-payload.py (ai-config#6398)")
    value = _FETCHER.payload["merge_blockers"]
    if isinstance(value, dict) and "error" in value:
        raise PayloadError(f"payload 'merge_blockers' records a failed read: {value['error']}")
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise PayloadError(f"payload 'merge_blockers' must be a list of strings, got {value!r:.200}")
    return value


def check_interactive_viewed(pr) -> Tuple[bool, List[str]]:
    """Fail a PR whose description says an interactive figure was not viewed.

    Reads the description alone, so a PR that says nothing passes and the
    reviewer covers it (check-the-renders.md, ai-config#7869).
    """
    data = getattr(pr, "_data", {}) or {}
    if "body" not in data:
        return True, ["NOTE: the description was not read, since this payload carries none, "
                      "so an unviewed interactive figure was not checked for (ai-config#7869)"]
    statement = unviewed_statement(data["body"])
    if not statement:
        return True, []
    return False, [
        f"The description says an interactive figure was not viewed: \"{statement}\" "
        "View it in a browser from several angles, fix what you see, and say in the "
        "description which views you looked at (check-the-renders.md, ai-config#7869)"]


def check_merge_blockers(pr) -> Tuple[bool, List[str]]:
    """Fail while a label holds the PR, or a prerequisite it names has not landed.

    The labels are `HOLD_LABELS` in scripts/lib/merge_blockers.py (ai-config#5582).

    A prerequisite (ai-config#6398) is a "blocked by" relationship of the PR or of an issue it
    closes, or a PR or issue that a merge-order `> [!IMPORTANT]` alert in its
    body names (scripts/lib/merge_blockers.py). A read that fails exits 2,
    as a payload failure does, since a gate that cannot read its input has
    not checked it, and that is an environment failure rather than a verdict
    on the PR (fail-fast.md, ai-config#2441).
    """
    repo = getattr(pr, "repo", "") or ""
    number = str(getattr(pr, "pr_num", "") or "")
    issues = _payload_merge_blockers()
    if issues is None:
        if not number.isdigit():
            die(f"Merge prerequisites could not be read (no PR number, got {number!r}), "
                "so merge order is unchecked (ai-config#6398)")
        try:
            issues = find_open_blockers(repo, int(number), _gh_api_json)
        except MergeBlockersError as exc:
            die(f"Merge prerequisites could not be read ({exc}), so merge "
                "order is unchecked (ai-config#6398)")
    if not issues:
        print("✓ No hold label and no open prerequisite (blocked-by relationship or merge-first alert).")
        return True, []
    return False, list(issues)


def same_issue_pr_notes(pr) -> List[str]:
    """A NOTE for each other open PR on an issue this PR closes (ai-config#7863).

    Notes only: two PRs may share an issue on purpose, and a mention made for
    context matches too. So an unreadable value is a note as well.
    """
    if _FETCHER is None:
        return same_issue_notes(pr.repo, int(pr.pr_num), _gh_api_json)
    notes = _FETCHER.payload.get("same_issue_prs")
    if not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
        return [unread_note("the payload has no 'same_issue_prs' list; rebuild it with the "
                            "current scripts/build-pr-payload.py")]
    return [note if note.startswith("NOTE: ") else f"NOTE: {note}" for note in notes]


def check_review_claims(pr) -> List[str]:
    """Hold while another review of this head is still being written (ai-config#4850).

    A reviewing session claims the head with scripts/review-claim.py, and its
    review ends the claim (scripts/lib/review_claims.py has the rules).
    """
    comments = [Comment(c.created_at or "", c.body or "", c.author_login or "",
                        c.author_association or "") for c in pr.get_comments()]
    comments += [Comment(r.submitted_at or "", r.body or "", r.author_login or "",
                         r.author_association or "") for r in pr.get_reviews()]
    try:
        claims = open_claims(comments, (pr.head_sha or "").lower())
    except ValueError as exc:
        return [f"A review claim has a time this check cannot read ({exc}), "
                "so a running review may be hidden (ai-config#4850)"]
    return [f"A review of this head is still running: claim {c.claim_id} by {c.login}, "
            f"posted {c.created_at}. Wait for its result, or until it expires at "
            f"{c.expires_at:%Y-%m-%dT%H:%M:%SZ} (ai-config#4850)" for c in claims]


def check_review_threads(pr) -> Tuple[bool, List[str]]:
    """Verify that all inline review threads are resolved.

    Unresolved threads on current lines block clean status (ai-config#3586).
    Unresolved threads that are outdated (the line was modified or deleted
    in a later commit) are reported as informational notes so they are not
    silently ignored, but do not block clean status because the push may have
    addressed them without an explicit resolution.
    """
    threads = pr.get_review_threads()
    issues: List[str] = []

    for t in threads:
        if not t.is_resolved:
            loc = f"{t.path}:{t.line}" if t.line is not None else t.path
            ident = f" ({t.id})" if t.id else ""
            if t.is_outdated:
                issues.append(f"NOTE: Unresolved outdated review thread at {loc}{ident}")
            else:
                issues.append(f"Unresolved review thread at {loc}{ident}")

    blocking = [i for i in issues if not i.startswith("NOTE: ")]
    if not blocking:
        count = len(threads)
        if count > 0:
            print(f"\u2713 All {count} review thread(s) are resolved.")
        else:
            print("\u2713 No review threads found.")

    return len(blocking) == 0, issues


# origin/main's own inline-span pattern, reused verbatim. The scan text this
# module produces is byte-identical to origin/main's; see
# strip_cited_finding_vocab_with_mask.
_BASE_INLINE_SPAN = re.compile(r"`[^`\n]*`")


_STRAIGHT_QUOTE_SPAN = re.compile(r'"[^"\n]*"')
_CURLY_QUOTE_SPAN = re.compile("\u201c[^\u201d\\n]*\u201d")


# Longest line this will scan for code spans. CODE_SPAN_RE restarts a lazy
# scan at every unpairable backtick run, so cost is quadratic in line length on
# a line of many unclosed runs: measured 674 ms at 34 KB against 1 ms for the
# base pass, versus 8 ms at GitHub's 65,536-character comment cap for a
# realistic multi-line body. Over the cap, a line is left UNMASKED, so nothing
# is suppressed on it and the checker behaves exactly as origin/main does --
# the over-flagging direction, which is the safe one.
_MAX_MASKED_LINE = 4096


def _citation_mask(text: str, min_backticks: int = 2) -> bytearray:
    """Mark every offset lying inside a closed code span of min_backticks+ backticks.

    The INTERSECTION of a per-line scan and a whole-body scan, which is
    strictly safer than either alone because each over-reaches where the other
    does not.

    A whole-body scan over-reaches downward: ``CODE_SPAN_RE`` bounds a span by a
    blank line rather than by a line ending, so a stray backtick on one line
    pairs with a stray backtick on the next and marks the finding between them.

    A per-line scan over-reaches upward, which is less obvious. It can
    MANUFACTURE a span CommonMark does not have, by pairing two runs on one line
    that CommonMark has already consumed into a span opened on the line above:

        A stray `` opener sits on this line.
        ``Needs more work`` on scripts/a.py is my actual verdict.

    CommonMark pairs line 3's run with the FIRST run on line 4, so
    ``Needs more work`` is literal prose and not a citation at all. A per-line
    scan sees a tidy span on line 4 and marks it, and the finding is suppressed.
    Measured: ``origin/main`` not-clean, per-line-only HEAD clean.

    Taking only offsets both scans agree on suppresses a match solely when it
    sits in a span under both readings. Everything either scan claims alone is
    left unmarked, which merely over-flags -- the safe direction
    (``shared/workflow/fully-clean.md``).
    """
    per_line = bytearray(len(text))
    offset = 0
    oversized = []
    for line in text.split("\n"):
        if len(line) > _MAX_MASKED_LINE:
            oversized.append((offset, offset + len(line)))
        else:
            for match in CODE_SPAN_RE.finditer(line):
                if len(match.group(1)) >= min_backticks:
                    begin, finish = match.span()
                    per_line[offset + begin:offset + finish] = (
                        b"\x01" * (finish - begin)
                    )
        offset += len(line) + 1

    # Blank oversized lines to same-length filler before the whole-body scan
    # too, or the quadratic cost simply moves there. Offsets are preserved, and
    # losing a whole-body span that crosses such a line only masks LESS.
    scannable = text
    if oversized:
        chars = list(text)
        for begin, finish in oversized:
            chars[begin:finish] = " " * (finish - begin)
        scannable = "".join(chars)

    whole = bytearray(len(text))
    for match in CODE_SPAN_RE.finditer(scannable):
        if len(match.group(1)) >= min_backticks:
            begin, finish = match.span()
            whole[begin:finish] = b"\x01" * (finish - begin)

    mask = bytearray(
        (int.from_bytes(per_line, "big") & int.from_bytes(whole, "big")).to_bytes(
            len(text), "big"
        )
    )
    for begin, finish in oversized:
        mask[begin:finish] = b"\x00" * (finish - begin)
    return mask


def _sub_with_mask(
    pattern, repl, text: str, mask: bytearray
) -> Tuple[str, bytearray]:
    """Like ``re.sub``, but carrying the mask along so offsets stay aligned.

    A string ``repl`` is inserted LITERALLY, not expanded as a template, so
    ``r"[\\1]"`` stays those four characters rather than becoming the first
    group. Today's callers pass ``" "`` or a callable, and no expansion is
    wanted; the difference is named so a later caller does not assume it.

    A replaced region takes mask 1 when it replaces a span; a ``repl``
    callable that returns the match unchanged keeps that region's original mask,
    which is what lets ``_blank_quote``'s preserve path survive.
    """
    out: List[str] = []
    out_mask = bytearray()
    prev = 0
    for match in pattern.finditer(text):
        begin, finish = match.span()
        out.append(text[prev:begin])
        out_mask.extend(mask[prev:begin])
        replacement = repl(match) if callable(repl) else repl
        if replacement == match.group(0):
            out_mask.extend(mask[begin:finish])
        else:
            out_mask.extend(b"\x01" * len(replacement))
        out.append(replacement)
        prev = finish
    out.append(text[prev:])
    out_mask.extend(mask[prev:])
    return "".join(out), out_mask


def _strip_fences_with_mask(
    text: str, mask: bytearray, to_strip: Optional[set[int]] = None
) -> Tuple[str, bytearray]:
    """``strip_fences(text, replacement=" ")``, carrying the mask along."""
    lines = text.split("\n")
    if to_strip is None:
        fenced, _, orphans = find_fence_spans(text)
        to_strip = fenced | orphans
    out: List[str] = []
    out_mask = bytearray()
    offset = 0
    for index, line in enumerate(lines):
        if index in to_strip:
            out.append(" ")
            out_mask.append(1)
        else:
            out.append(line)
            out_mask.extend(mask[offset:offset + len(line)])
        if index != len(lines) - 1:
            out.append("\n")
            out_mask.append(0)
        offset += len(line) + 1
    return "".join(out), out_mask


def match_is_cited(mask: bytearray, start: int, end: int) -> bool:
    """True when a match lies WHOLLY inside cited text.

    Containment is the whole discriminator. A phrase that straddles a span
    boundary -- ``Needs ``more`` work``, whose verdict words are the author's
    own and only whose emphasis is quoted -- is not a citation, and every
    earlier attempt at this fix lost exactly that case by blanking text instead
    of filtering matches.
    """
    return end > start and (0 not in mask[start:end])


def strip_cited_finding_vocab_with_mask(text: str) -> Tuple[str, bytearray]:
    """Blank out spans where finding-indicator vocabulary appears as a *citation*
    rather than as a raised finding, so the finding and verdict scans key on genuine
    findings.

    A clean verdict body routinely quotes finding vocabulary -- especially on PRs
    *about* the review tooling -- inside code spans (`**Location:**`), fenced
    blocks, or double quotes ("Needs more work"). A real verdict or findings
    heading is never expressed that way, and the structural findings-heading and
    formal CHANGES_REQUESTED/REJECTED checks remain as independent backstops.
    See Morrison-Lab/ai-config#1202.

    Code spans and fenced blocks are unambiguous citation and are always blanked.
    A double-quoted span is blanked only when it does NOT itself carry a bold
    ``**...**`` finding label, so a genuine finding that happens to fall inside
    quotes on the same line (e.g. ``"... **Location:** foo.py:1 ..."``) is
    preserved and still detected. Blanking less can only add safe-direction
    re-flags of a clean verdict; it never hides a real finding.

    A THIRD citation shape, found on Morrison-Lab/ai-config#1752 (tracked as
    #1760): a review narrating what changed since a prior round cites that
    round's verdict as bold text inside a plain parenthetical, with no quotes
    at all -- ``(**Needs more work**, reviewed at `abc1234`)``. Neither the
    code-span nor the quote handling above touches this, because there ARE no
    quotes.

    A first version of this gated on citation-shaped WORDING anywhere in the
    same parenthetical (``reviewed at``, or a ``previous``/``prior`` round)
    and blanked the WHOLE parenthetical. Review on #1762 (finding 1)
    confirmed that regresses: a genuine, still-unaddressed finding very
    plausibly mentions "the previous round" in its OWN text while re-raising
    it, and blanking the entire span erased that live finding along with the
    citation --

        (**Needs more work:** src/a.py:10 was flagged in the previous round
        and is still unfixed)

    -- which is exactly the unsafe direction line 269's ``_blank_quote``
    comment and fully-clean.md both warn against: missing a not-clean signal,
    not over-flagging, is the dangerous failure. Bold text plus citation
    wording CO-OCCURRING anywhere in the parenthetical cannot distinguish
    "citing a past verdict" from "a live finding that happens to reference
    the past" -- the two are lexically identical under that gate.

    A second version tightened the gate to SYNTACTIC adjacency -- the bold
    span immediately followed by ``reviewed at `sha` `` -- reasoning that "a
    live finding does not describe itself that way." Review on #1762 (round
    2) refuted that claim by execution: a reviewer re-raising a
    still-unresolved finding across rounds naturally cites the commit it was
    FIRST flagged at, using the identical syntax --

        (**Needs more work**, reviewed at `53f9acbf`) is still present
        and unaddressed in this diff.

    -- which the adjacency-only gate also silently erased. The syntax alone
    can never disambiguate "citing a resolved past finding" from "citing
    when a still-live finding was first raised", because both write the
    identical ``**bold**, reviewed at `sha` `` fragment; only what comes
    AFTER the citation says which one this is.

    So the gate now also requires explicit RESOLUTION wording following the
    citation within the same sentence -- ``is now Addressed`` (this corpus's
    own ARD disposition vocabulary; #1752's actual comment reads "... is now
    Addressed"), ``is now fixed/resolved``, ``has (since) been
    fixed/addressed/resolved``, or ``no longer applies``. Only "still
    present and unaddressed" (no resolution wording) fails this and is
    correctly left alone; "is now Addressed" passes and blanks the citation.
    This is deliberately grounded in the one wording actually observed
    (#1752) rather than invented -- the safe direction, when the true
    discriminator (was this specific finding actually resolved?) cannot be
    determined from text alone, is to require the narrowest signal that
    still covers the real case, not the broadest one that covers every
    hypothetical phrasing.

    Only the matched bold-plus-citation-suffix span is blanked, never the
    resolution wording or anything else in the surrounding text, so an
    unrelated live finding nearby always survives. Must run BEFORE the
    code-span stripping below, since the SHA citation is itself
    backtick-quoted and would otherwise already be blanked by the time this
    runs.

    Spans are replaced with a space (not deleted) so surrounding text and the
    ``changes requested`` negation-prefix lookbehind stay separated.

    Returns ``(scan, mask)``. The scan is byte-identical to what
    ``origin/main`` produces -- this function deliberately blanks NOTHING extra.
    The mask marks which offsets came from inside a code span delimited by a run
    of two or more backticks, and ``match_is_cited`` lets the finding scans
    ignore a match lying wholly inside one.

    That split is the entire design, and it was arrived at the hard way. A code
    span of 2+ backticks is a citation just as a single-backtick span is -- the
    longer run being the only way CommonMark lets a span quote text that itself
    contains a backtick, which is what a review of this corpus does constantly.
    The obvious fix is to blank those spans too. Four successive attempts to do
    that each broke a different downstream pass, because much of this module
    measures the scan in characters and offsets rather than reading it:

    - collapsing a span to one space moved ``classify_verdict``'s anchored
      negation windows, so a negator reached a finding it was never next to;
    - filling it to width with a non-word character unmarked a bare rejection
      that ``_is_marked_or_in_verdict_section`` had accepted, swallowed the
      sentence boundary ``RESOLVED_BLOCKING_SUFFIX`` stops at, destroyed the
      item tag ``_findings_section_resolves_empty`` vetoes on, and split
      ``Needs `` `` `` `` more `` `` `` `` work`` so the phrase stopped matching;
    - blanking the span at all removed a ``"`` the quote pass paired on and a
      ``**`` that ``_blank_quote`` preserves a span for, and could change which
      identity ``_reviewer_identity`` reads.

    Every one of those was fail-open on a fail-closed instrument. They are not a
    list of bugs to patch individually: they are what happens when the text a
    dozen character-sensitive checks consume is edited underneath them. Leaving
    the text alone retires the whole class, and the mask expresses the actual
    intent, which was never "blank more" but "do not count a quoted phrase as a
    stated one".

    Containment is the discriminator, and it falls out of the mask for free.
    ``Needs `` `` `` `` more `` `` `` `` work`` is the author's own verdict with
    one word emphasized, so the match straddles the span and still counts; a
    phrase wholly inside the span is a citation and does not.

    The line this was measured on is from the ``claude-review`` verdict comment
    on #2431 (ai-config#2449, 2026-08-27), verbatim:

        - The exact quoted string `` Addressed GitHub Claude of `9508454e`
          (Needs more work) `` matches the real comment (id 5430978306)
          verbatim, confirmed via direct API fetch.

    ``origin/main``'s pattern finds THREE matches on that line, not two: the
    inner pair around the SHA, plus each outer double-backtick delimiter
    consumed as an empty span. Consuming the delimiters is the whole mechanism
    -- it is what leaves ``(Needs more work)`` exposed between them, so a
    Ready-for-merge review reads NOT clean. The outer spaces are optional
    padding: the quoted content neither starts nor ends with a backtick, so the
    no-spaces form is fixed identically.

    That body stays not-clean after this fix, for a different reason: the bullet
    list under its ``## Findings`` heading vetoes
    ``_findings_section_resolves_empty``, so ``_unresolved_finding_pattern``
    still returns the findings-heading pattern.

    ai-config#2452 is a SEPARATE comment on the same PR, not a second signal on
    this body. Measured on ``origin/main``, the two sentences behave
    differently, which is worth recording because they read alike:

        No blocking findings.                              -> matched, then
                                                              exempted by
                                                              NOT_CLEAN_NEGATION_PREFIX
        No other findings, blocking or otherwise, remain
        open.                                              -> matched, NOT
                                                              exempted

    Only the second is #2452. The negation prefix looks back 25 characters, so
    it clears the ``No`` immediately before ``blocking`` and not the one five
    words away. Whether the second then counts still depends on whether its
    position is marked, which is why it needs the surrounding comment to
    reproduce and does not fire from the bare sentence alone.
    """
    def _blank_quote(m: "re.Match") -> str:
        # Preserve a quoted span carrying a bold finding label; blanking it could
        # hide an incidentally-quoted genuine finding -- the unsafe direction.
        return m.group(0) if "**" in m.group(0) else " "

    # A bold-labeled citation of a PAST verdict's SHA, gated on BOTH tight
    # syntactic adjacency (the bold span immediately followed by "reviewed
    # at `sha`") AND explicit resolution wording within the same sentence
    # afterward (#1752/#1760/#1762 rounds 1-2). Neither signal alone is
    # sufficient: adjacency alone still matches a live finding re-raised
    # across rounds (round 2's finding), and wording alone still matches a
    # live finding that happens to mention a prior round (round 1's
    # finding). The lookahead scans past an optional closing paren and up to
    # 40 characters, bounded by the end of the sentence, for the resolution
    # phrase -- wide enough to cross ") is now Addressed." but not into the
    # next sentence.
    RESOLUTION_WORDING = (
        r"(?:is\s+now\s+(?:addressed|fixed|resolved)"
        r"|has\s+(?:since\s+)?been\s+(?:fixed|addressed|resolved)"
        r"|no\s+longer\s+applies)"
    )
    _SHA_CITATION = re.compile(
        r"\*\*[^*\n]+\*\*"
        r"(?=[ \t,;:-]{0,6}reviewed\s+at\s*`[0-9a-f]{7,40}`"
        r"\)?[^.!?\n]{0,40}\b" + RESOLUTION_WORDING + r"\b)"
        r"[ \t,;:-]{0,6}reviewed\s+at\s*`[0-9a-f]{7,40}`",
        re.IGNORECASE,
    )
    # A parenthesized citation of a PAST round's verdict -- the shape the
    # review bot uses when narrating which round a comment responded to:
    # "This is the author's direct response to [round 6's finding](<url>)
    # (posted 2026-08-30T05:22:14Z, verdict **Needs more work**), per ..."
    # (ai-config#2662). Like _SHA_CITATION above, the strip requires a
    # POSITIVE context signal rather than just the parenthesized shape,
    # and here that signal is a markdown link whose TEXT names the cited
    # round, sitting immediately before the aside -- a semantic line
    # break between them is allowed. An unattributed "posted <ts>,
    # verdict **X**", parenthesized or not, is left alone entirely:
    # stripping a live not-clean is the dangerous direction, and a veto
    # list alone cannot enumerate every re-raise phrasing.
    #
    # An attribution PHRASE ("in response to", "responds to", "replied
    # to") was once accepted in the link's place. It is not, and must not
    # be: it matched any prose containing those words, which is what let
    # an unrelated link and a live requirement through. The link is now
    # the only accepted signal.
    #
    # The link text naming the round, and the aside ending the clause,
    # are both required, and neither is cosmetic.
    #
    # Accepting any "](url)" made an unrelated link into an attribution
    # signal, so "violates the style guide [docs](url) (posted ...,
    # verdict **Needs more work**) so please fix it" was stripped. And
    # accepting any following text let a live requirement ride behind a
    # real citation -- "[round 2](url) (posted ...) which should be
    # fixed before merge". Both classified clean while origin/main
    # classified them not-clean, which is the fail-open this whole
    # mechanism must not produce.
    #
    # So the shape is the machine-generated narration this exists for,
    # and nothing wider: a link whose text says which round, the aside,
    # then the end of the clause. Human prose falls outside it and is
    # kept, which over-flags rather than merging over a live rejection.
    _POSTED_VERDICT_CITATION = re.compile(
        r"(?P<keep>\[[^\]\n]{0,120}\bround[ \t]*[-#]?[ \t]*\d+"
        r"[^\]\n]{0,120}\]\([^()\s]{1,400}\)[ \t\n]*)"
        r"\(posted\s+[0-9]{4}-[0-9]{2}-[0-9]{2}"
        r"T[0-9]{2}:[0-9]{2}(?::[0-9]{2})?Z?"
        r"\s*,\s*verdict\s+\*\*[^*\n]+\*\*\)"
        r"(?=[,;.!?]|$)",
        re.IGNORECASE,
    )
    # The veto is the second gate, not the only one. It runs in code
    # over the citation's whole containing SECTION, heading to heading,
    # in both directions.
    #
    # Every narrower bound tried first leaked. A forward-only lookahead
    # window missed "The finding remains unaddressed despite my response
    # to it (posted ...)" and any re-raise past its length bound.
    # Bounding backward by the sentence and forward by the paragraph
    # then missed a re-raise in the preceding sentence and one in the
    # following paragraph -- which is where narration puts it, since the
    # citation must end its own clause to match at all. The section is
    # the bound that stopped leaking, and it needs no paragraph
    # arithmetic, so a run of blank lines cannot mislead it.
    #
    # The matched aside itself is excluded from the scan (its own
    # "verdict **Needs more work**" must not self-veto), while the kept
    # attribution link text is included.
    _RERAISE_VOCAB = re.compile(
        r"\b(?:still|remain(?:s|ed)?|open|unaddressed|unresolved|unfixed"
        r"|outstanding|ignored|reopen(?:s|ed)?|recurs?|persists?|stands?"
        r"|must\s+be|needs?\s+to\s+be|should\s+be|has\s+to\s+be"
        r"|blocks?|blocking|blocker|before\s+merg(?:e|ing)"
        r"|appl(?:y|ies|ied)|valid"
        r"|(?:not|never)\s+(?:yet\s+)?(?:been\s+)?"
        r"(?:fixed|resolved|addressed|corrected))\b",
        re.IGNORECASE,
    )

    def _vocab_between(lo: int, hi: int) -> bool:
        if hi <= lo:
            return False
        return bisect.bisect_left(_vocab_at, lo) < bisect.bisect_left(
            _vocab_at, hi
        )

    def _strip_posted_aside(m: "re.Match") -> str:
        _h_idx_back = bisect.bisect_right(_heading_starts, m.start()) - 1
        backward_start = _heading_starts[_h_idx_back] if _h_idx_back >= 0 else 0

        _h_idx_fwd = bisect.bisect_left(_heading_starts, m.end())
        forward_end = (
            _heading_starts[_h_idx_fwd]
            if _h_idx_fwd < len(_heading_starts)
            else len(m.string)
        )

        keep_end = m.start() + len(m.group("keep"))
        if _vocab_between(backward_start, keep_end) or _vocab_between(
            m.end(), forward_end
        ):
            return m.group(0)
        return m.group("keep") + " "

    text = _SHA_CITATION.sub(" ", text)
    # The strip only ever protects a reviewer's OWN stated verdict from
    # being overridden by one it cites. Where the body states no verdict
    # of its own, there is nothing to protect, and stripping the cited
    # one leaves a body stating no verdict at all -- which does not clear
    # anything, but does drop a signal origin/main acts on.
    #
    # That gate is structural rather than lexical, which is what makes it
    # worth having: the veto below is a closed word list, and this file
    # says elsewhere that a veto list cannot enumerate every re-raise
    # phrasing. Requiring an explicit verdict section bounds the strip's
    # blast radius no matter how the surrounding prose is worded -- the
    # worst it can now do is let a stated verdict stand, never invent
    # silence where a signal was.
    #
    # What it does NOT close: a body whose own verdict is clean and whose
    # only live signal is prose the checker cannot read as a finding.
    # That is not a detection this loses -- with the citation removed,
    # origin/main reads such a body clean too -- so it is the general
    # prose-detection gap rather than this strip's, tracked as
    # ai-config#2696 and asserted in the suite.
    # The heading is looked for in FENCE-STRIPPED text. This gate runs
    # before the fences are removed, so a "### Verdict" inside a code
    # block would otherwise license the strip -- and a review OF this
    # file quotes exactly that heading in a fence.
    # Computed ONCE for the whole body and looked up per match.
    # Recomputing inside the callback rebuilds the entire prefix on every
    # citation, which is quadratic in the body -- 6.8s on a comment at
    # GitHub's 65536-character cap packed with citations, against 0.007s
    # for origin/main. That is the same trap _sentence_start_before's
    # own two-pointer scan exists to avoid, reintroduced at its other
    # call site.
    #
    # And computed AFTER _SHA_CITATION.sub above, because that substitution
    # replaces a variable-length match with one space and therefore
    # SHIFTS every position after it. Building these against the raw
    # argument left them describing a string that no longer existed, so
    # a veto word sitting right beside a citation was looked for at the
    # wrong offset and missed -- and missing the veto strips a live
    # not-clean, the dangerous direction. Positions and text must come
    # from the same revision of the string.
    # Heading starts and veto-word positions are likewise computed once. Slicing the tail per citation re-scans the
    # rest of the body every time, which is quadratic in a body packed
    # with them: 400 citations took 1.26s and each doubling quadrupled it.
    #
    # Testing membership by bisect over precomputed positions preserves
    # the semantics exactly, rather than approximating them with a
    # per-paragraph flag: the regions searched are the containing section's
    # bounds around the citation, with the aside itself still excluded so
    # its own verdict text cannot self-veto.
    _lines = text.split("\n")
    _line_starts = [0]
    for _l in _lines[:-1]:
        _line_starts.append(_line_starts[-1] + len(_l) + 1)
    _fenced_lines, _unclosed_count, _orphans = find_fence_spans(
        text, swallow_unclosed=False
    )
    _to_strip = _fenced_lines | _orphans
    _ignored_lines = (
        _fenced_lines
        if _unclosed_count == 0
        else find_fence_spans(text, swallow_unclosed=True)[0]
    )

    _heading_starts = []
    for _h in re.finditer(r"(?m)^#{1,6}\s", text):
        _lineno = bisect.bisect_right(_line_starts, _h.start()) - 1
        if _lineno not in _ignored_lines:
            _heading_starts.append(_h.start())

    _vocab_at = [_v.start() for _v in _RERAISE_VOCAB.finditer(text)]

    _has_verdict_heading = False
    for _m in _VERDICT_HEADING_RE.finditer(text):
        _pos = _m.start() + (1 if text[_m.start()] == "\n" else 0)
        _lineno = bisect.bisect_right(_line_starts, _pos) - 1
        if _lineno not in _to_strip:
            _has_verdict_heading = True
            break

    if _has_verdict_heading:
        text_before_posted = text
        text = _POSTED_VERDICT_CITATION.sub(_strip_posted_aside, text)
        if text != text_before_posted:
            _to_strip = None

    mask = _citation_mask(text)
    # Fenced code blocks first, spanning lines.
    text, mask = _strip_fences_with_mask(text, mask, to_strip=_to_strip)
    # Inline code spans, within a line.
    text, mask = _sub_with_mask(_BASE_INLINE_SPAN, " ", text, mask)
    # Straight and curly double-quoted spans, within a line (bold-carrying spans kept).
    text, mask = _sub_with_mask(_STRAIGHT_QUOTE_SPAN, _blank_quote, text, mask)
    text, mask = _sub_with_mask(_CURLY_QUOTE_SPAN, _blank_quote, text, mask)
    return text, mask


# An explicit verdict heading, the same shape
# _is_marked_or_in_verdict_section looks for. Its presence is what
# licenses the posted-verdict citation strip.
_VERDICT_HEADING_RE = re.compile(
    r"(?:^|\n)[ \t]*#{1,4}[ \t]*verdict\b", re.IGNORECASE
)


def strip_cited_finding_vocab(text: str) -> str:
    """The scan text alone, byte-identical to ``origin/main``'s.

    Kept as the public entry point because several callers only ever wanted
    the text. The mask is what the finding scans need, and they call
    ``strip_cited_finding_vocab_with_mask``.
    """
    return strip_cited_finding_vocab_with_mask(text)[0]


# The bare rejection alternation appears in three lists that must stay
# byte-identical, because BARE_NOT_CLEAN_PATTERNS membership is tested by
# string equality against the list entries -- so it is built once here.
#
# `Block(?:ed|ing)?` needs lookbehinds because `\b` treats a hyphen as a
# boundary, so "non-blocking" -- how a reviewer marks a nit as NOT blocking
# -- read a Ready-for-merge review as not-clean (ai-config#2369, measured
# 2026-08-26 on #2288). "non-"/"non " were the only compounds exempted at
# first; "not blocking" and "no blocking findings remain" reproduced the
# identical false positive on #3468 (ai-config#3487, measured 2026-09-09),
# because a hyphen or space after "non" is not the only way a reviewer
# negates the word -- "not " and "no " immediately before it are the same
# statement in different words. Four prefixes are now guarded: `non-`,
# `non `, `not `, `no `. The hyphenated forms of the latter two --
# "not-blocking", "no-blocking" -- are deliberately NOT exempted and stay
# flagged: this is the same over-flag-rather-than-swallow direction as
# "previously-blocking" just below, not an oversight (adding them would mean
# widening word-boundary lookbehinds the same blanket way that, on the
# `NOT_CLEAN_NEGATION_PREFIX` guard a few hundred lines down, turned out to
# swallow real not-clean statements like "Not-negligible changes requested."
# -- see that guard's own comment). "previously-blocking" is deliberately NOT
# exempted either, although it produces a safe-direction false positive when
# narrating a fixed finding: "the previously-blocking finding remains open;
# do not merge" is a real not-clean statement, and a lexical lookbehind
# cannot tell it from "the previously-blocking error was fixed". Missing a
# not-clean is the dangerous direction, so the narration form stays an
# over-flag -- as does any other `-blocking` compound ("merge-blocking" is
# a real signal) and the emphasized form ("non-**blocking**": the char
# before `blocking` is `*`, which the lookbehind cannot see through). A
# negator that is NOT immediately adjacent also stays flagged, on purpose:
# "this is not a nit -- it is blocking" has "not" five words away from
# "blocking", so none of the fixed-width lookbehinds below fire on it, and
# the sentence is correctly read as a live finding.
#
# `Rejected` and `Unapproved` were checked for the same treatment
# (ai-config#3487's own question) and deliberately left unguarded: unlike
# "non-blocking", there is no established review idiom "non-rejected" or
# "not unapproved" -- a grep of this corpus's own prose and test fixtures
# turns up no such usage anywhere. Adding a speculative guard for a phrasing
# that does not occur would only buy risk (silently swallowing a genuine
# "Rejected" or "Unapproved" finding) for zero real benefit. Revisit if a
# real occurrence ever surfaces.
_BARE_REJECTION = (
    r"\b(?:Rejected|Unapproved|"
    r"(?<!\bnon-)(?<!\bnon\s)(?<!\bnot\s)(?<!\bno\s)Block(?:ed|ing)?"
    r"|Impasse|Deadlock|(?<!\bno-)Changes\s+requested|Actionable\s+findings"
    r"|Partial\s+review)\b"
)

# The clause scan admits a parenthesized aside as a single unit, because a
# reviewer enumerating the resolved findings puts them in parens -- "both
# round-2 blocking findings (demo caption overclaim, missing tactics.qmd
# companion video) are resolved" -- and the commas and filename dots inside
# that aside are not clause boundaries. Bare parens are excluded from the
# character alternative so the two branches are disjoint: letting `(` match
# either branch is exponential backtracking on a failing enumeration like
# "(1) (2) ... (24)" (measured at 51s), and a stray unmatched paren failing
# the scan fails safe (the mention stays blocking). The resolution verb is
# tense-checked ("is/are/was/were ... fixed", "has/have been fixed", "no
# longer applies") so a live directive like "must be fixed before merge"
# never reads as already resolved.
# The method phrase after a resolution verb ("fixed by re-running the
# suite", "resolved via a rebase") and after the verified continuation
# below ("fixed and verified by executing the script"). One definition, so
# the forbidden-token lookahead that keeps "fixed by disabling the test"
# not-clean guards both sites identically (ai-config#2957).
# The tokens that keep a "fixed by ..." method phrase from vouching for a
# suppressed check or a still-open finding. Applied per character of the
# phrase AND per character inside a parenthesized aside: the aside used to
# be consumed atomically, so "(but a critical bug remains)" after the
# method was never inspected (round-2 adversarial review of #2958).
_RESOLUTION_FORBIDDEN_LOOKAHEAD = (
    r"(?!\b(?:and|but|while|although|however|yet|though|"
    r"not|never|neither|nor|no|none|nothing|without|"
    r"hardly|barely|scarcely|zero|"
    r"partially?|incomplete(?:ly)?|ignor(?:e|ed|ing|es)?|omit(?:s|ted|ting)?|skip(?:s|ped|ping)?|"
    r"except|unresolved|unfixed|unaddressed|open|reproduce[s]?|broken|failing|fails?|"
    r"(?:suppress|disabl|mut|weaken|bypass|silenc|remov|delet|revert)(?:e|ed|ing)?\s+(?:(?:the|an?|all|these|those|that|our|any)\s+)?(?:[a-z0-9_-]+\s+)?(?:tests?|checks?|assertions?|warnings?|linters?|guards?|lints?|detectors?|errors?)|"
    r"comment(?:ed|ing)?\s+out\s+(?:(?:the|an?|all|these|those|that|our|any)\s+)?(?:[a-z0-9_-]+\s+)?(?:tests?|checks?|assertions?|warnings?|linters?|guards?|lints?|detectors?|errors?))\b)"
)

# Parenthesized asides inside the lead-in or method phrase are checked against
# a stricter lookahead per character: finite verbs, progress indicators,
# open-work phrasing, and defect words are forbidden (in addition to everything
# in _RESOLUTION_FORBIDDEN_LOOKAHEAD) so an aside like "(root cause under
# investigation)" or "(a fix is in progress)" cannot masquerade as a benign
# clarification (ai-config#2960).
_ASIDE_FORBIDDEN_LOOKAHEAD = (
    r"(?!\b(?:"
    r"and|but|while|although|however|yet|though|"
    r"not|never|neither|nor|no|none|nothing|without|"
    r"hardly|barely|scarcely|zero|"
    r"partially?|incomplete(?:ly)?|ignor(?:e|ed|ing|es)?|omit(?:s|ted|ting)?|skip(?:s|ped|ping)?|"
    r"except|unresolved|unfixed|unaddressed|open|reproduce[s]?|broken|failing|fails?|failed|"
    r"is|are|was|were|will|would|could|should|can|has|have|had|be|being|been|remains?|persists?|"
    r"investigat\w*|progress|pend\w*|wip|tbd|todo|"
    r"need\w*|requir\w*|follow[- ]?up|still|problem\w*|"
    r"defects?|bugs?|errors?|crashes?|leaks?|faults?|flaws?|regressions?|"
    r"because|since|if|unless|when|where|"
    r"(?:suppress|disabl|mut|weaken|bypass|silenc|remov|delet|revert)(?:e|ed|ing)?\s+(?:(?:the|an?|all|these|those|that|our|any)\s+)?(?:[a-z0-9_-]+\s+)?(?:tests?|checks?|assertions?|warnings?|linters?|guards?|lints?|detectors?|errors?)|"
    r"comment(?:ed|ing)?\s+out\s+(?:(?:the|an?|all|these|those|that|our|any)\s+)?(?:[a-z0-9_-]+\s+)?(?:tests?|checks?|assertions?|warnings?|linters?|guards?|lints?|detectors?|errors?)"
    r")\b)"
)

_RESOLUTION_METHOD_PHRASE = (
    r"(?:\s+(?:by|in|via|with|through|as|per|on|against)\b"
    r"(?:" + _RESOLUTION_FORBIDDEN_LOOKAHEAD
    + r"(?:\((?:" + _ASIDE_FORBIDDEN_LOOKAHEAD + r"[^()\n]){0,120}\)"
    r"|[^;:,.!?()]|\.(?!\s|$))){1,180})?"
)

# "are fixed and verified by <method>" is how a reviewer says the fix was
# checked rather than merely made. The method phrase reuses the guarded
# body above, so the continuation admits no more than the bare form does.
_RESOLUTION_VERIFIED_CONTINUATION = (
    r"\s+and\s+(?:re-?)?(?:verified|confirmed|validated|checked)\b"
    + _RESOLUTION_METHOD_PHRASE
)

# A `;`-joined clause after a resolved mention. Admitted by WHITELIST: the
# clause must be one of a few enumerated shapes that carry no finding by
# construction -- a "no new issues" statement, or the reviewer's habitual
# note that the round's only commit is a small documentation correction.
# A blacklist of finding vocabulary was tried first and failed open on the
# adversarial review of ai-config#2958 ("; a critical error in the login
# flow" read as clean), which is the dangerous direction by this file's
# policy: a bounded word list can never enumerate every way to name an
# open finding, while a whitelist admits only what it names.
_BENIGN_TRAILING_CLAUSE = re.compile(
    r"^\s*(?:"
    r"(?:I\s+found\s+|there\s+(?:are|were)\s+|with\s+)?no\s+new\s+(?:issues?|findings?)"
    r"(?:\s+(?:introduced|found|added|identified))?"
    r"(?:\s+in\s+(?:this|the)\s+(?:round|review|pass|diff))?"
    r"|nothing\s+else\s+to\s+report"
    r"|the\s+(?:one|only|single|sole)\s+new\s+commit"
    r"(?:\s+since\s+(?:the\s+)?(?:last|previous|prior)\s+round)?"
    r"\s+is\s+an?\s+(?:(?:small|minor|trivial|cosmetic|accurate|correct|harmless|simple),?\s+){0,3}"
    r"(?:documentation|doc|docs|comment|wording|typo|formatting|whitespace)"
    r"\s+(?:correction|fix|change|update|tweak)s?"
    r")\s*[.!?]?\s*$",
    re.IGNORECASE,
)

RESOLVED_BLOCKING_SUFFIX = re.compile(
    # The lead-in between the blocking mention and the resolution verb gets
    # the same forbidden-token guard as the method phrase, inside parens
    # too: "crash which remains open is resolved" and "crash (still open)
    # is resolved" both read as resolved before it (ai-config#2958). The
    # shared lookahead also carries the conjunction stop (and, but, while,
    # although, however) the lead-in used to assert on its own.
    r"^(?:" + _RESOLUTION_FORBIDDEN_LOOKAHEAD
    + r"(?:\((?:" + _ASIDE_FORBIDDEN_LOOKAHEAD + r"[^()\n]){0,120}\)"
    r"|[^,:;.!?()])){0,120}\b(?:"
    r"(?:is|are|was|were)\s+(?:(?:now|since|already|also|fully|completely|satisfactorily|properly|cleanly|successfully)\s+)?"
    r"(?:fixed|resolved|addressed|closed|removed|corrected)"
    r"|ha(?:s|ve)\s+(?:(?:since|already|also)\s+)?been\s+(?:(?:now|fully|completely|satisfactorily|properly|cleanly|successfully)\s+)?"
    r"(?:fixed|resolved|addressed|closed|removed|corrected)"
    r"|no\s+longer\s+applies"
    r")\b"
    + _RESOLUTION_METHOD_PHRASE
    + r"(?:"
    r"\s+and\s+(?:confirmed\s+)?passing"
    + "|" + _RESOLUTION_VERIFIED_CONTINUATION
    + r"|,?\s+and\s+(?:(?![.!?])[\s\S]){1,180}\b"
    r"(?:is|are|was|were)\s+(?:also\s+)?"
    r"(?:fixed|resolved|addressed|closed|removed|corrected)"
    r"|,?\s+with\s+no\s+new\s+(?:issues?|findings?)"
    r"(?:\s+(?:introduced|found|added|identified))?"
    r")?\s*[.!?]?\s*$",
    re.IGNORECASE,
)
AFFIRMATIVE_RESOLUTION_FOLLOWUP = re.compile(
    r"^\s*(?:I\s+found\s+no\s+new\s+(?:issues|findings)"
    r"(?:\s+in\s+(?:this|the)\s+(?:round|review|pass)[^.!?]*)?"
    r"[.!?]?)?\s*$",
    re.IGNORECASE,
)


# Used by the negated-resolution guard, its only caller: a
# [.!?] ends a sentence only when whitespace or end-of-text follows, so a
# filename ("tactics.qmd") or a decimal does not split one. A trailing
# abbreviation dot does not either -- "e.g." mid-sentence otherwise
# restarts the sentence and hides everything before it, including a
# negator. Merging two sentences only ever widens the scan, which
# over-flags rather than exempting, so the safe direction.
_SENTENCE_END_RE = re.compile(
    r"(?<!\be\.g)(?<!\bi\.e)(?<!\bcf)(?<!\bvs)(?<!\betc)"
    r"(?<!\bapprox)(?<!\bresp)(?<!\bfig)"
    r"(?<![.!?])[.!?](?=\s|$)",
    re.IGNORECASE,
)
# A dot inside one of these is not a sentence end either. Checked in code
# against the token before the candidate, since the token has no bound a
# lookbehind could take.
_TOKEN_BREAK = " \t\n"
def _is_gap(char: str) -> bool:
    """True for whitespace and for any invisible formatting character.

    ``str.isspace`` reports neither a zero-width space nor a joiner, a
    BOM, a word joiner or a soft hyphen -- and a tool inserts exactly
    those into a long URL so it can soft-wrap. One left behind becomes
    the whole token, which carries no URL marker and so accepts a faked
    sentence end. The Unicode format category covers the class rather
    than a list that the next such character escapes.
    """
    return char.isspace() or unicodedata.category(char) == "Cf"


def _sentence_start_before(text: str) -> int:
    """Offset just past the last real sentence end in ``text``.

    Splits on ``_SENTENCE_END_RE`` and then discards any candidate whose
    preceding whitespace-delimited token looks like a URL or path --
    one carrying ``/`` or ``www.``, which covers ``://`` too -- since its
    internal dots would otherwise restart the sentence mid-clause and
    hide everything before them from the caller's scan.
    """
    start = 0
    # Two pointers that only ever move FORWARD across the text, so every
    # character is visited once over the whole loop: the last token
    # break seen, and the last URL marker seen. The token then "contains
    # a marker" exactly when the marker is more recent than the break,
    # which answers the question without ever materializing the token.
    #
    # Both the backward per-candidate scan and the token slice are
    # quadratic on a body whose separators are all non-ASCII, because
    # the token extends to the start of the text and grows with each
    # candidate. Measured at 5.4s for 256,000 characters separated by
    # non-breaking spaces, against 0.02s here.
    last_break = -1
    last_marker = -1
    scanned = 0
    for end in _SENTENCE_END_RE.finditer(text):
        # The token is found by scanning back over any whitespace run and
        # then over the word itself, which costs their lengths rather
        # than the prefix's. Slicing and splitting the whole prefix
        # instead is quadratic over a body with many sentences, and a
        # review comment at GitHub's 65536-character cap took over five
        # seconds that way.
        #
        # Skipping the whitespace run FIRST is what makes the token the
        # preceding word rather than the empty string: a candidate whose
        # punctuation is itself preceded by a space ("... /etc/passwd .")
        # otherwise yields an empty token, which passes the URL check and
        # accepts a faked sentence end -- narrowing the caller's scan,
        # which is the fail-open direction.
        #
        # The two loops use DIFFERENT character sets, and each set is
        # wrong for the other's job.
        #
        # The skip consumes any str.isspace run, so a trailing
        # non-breaking space -- an ordinary copy-paste artifact -- does
        # not leave itself behind as the token ("/etc/passwd \xa0."),
        # which would be content-free and pass the URL check.
        #
        # The extent stops only at space, tab or newline, so a carriage
        # return or non-breaking space INSIDE a URL does not end the
        # token early ("http://x.io/a\rx.") and leave a bare word whose
        # dot then reads as a real sentence end.
        #
        # Both shapes are the same fail-open by different routes: a
        # faked sentence end narrows the caller's scan past the negator
        # it was looking for. (The citation veto once shared this scan
        # and no longer does, so only the negator guard is at stake.)
        token_end = end.start()
        while token_end > 0 and _is_gap(text[token_end - 1]):
            token_end -= 1
        while scanned < token_end:
            if text[scanned] in _TOKEN_BREAK:
                last_break = scanned
            elif text[scanned] == "/" or (
                scanned + 4 <= token_end
                and text[scanned:scanned + 4].lower() == "www."
            ):
                # The bound matters: startswith reads the global text, so
                # without it a token ending in "www" glued to the
                # sentence's own period matches on that period and the
                # candidate is discarded as a URL.
                last_marker = scanned
            scanned += 1
        if last_marker > last_break:
            continue
        start = end.end()
    return start
_NEGATOR_RE = re.compile(
    r"\b(?:none|no|not|never|neither|nothing|nobody|nor"
    r"|zero|hardly|barely|scarcely)\b",
    re.IGNORECASE,
)


_PAST_STATE_RE = re.compile(
    r"(?:\bpreviously"
    r"|\bprior(?:\s+(?:round|verdict|finding|issue)s?(?:['\u2019]s?)?)?"
    r"|\bearlier"
    r"|\bround-\d+(?:['\u2019]s)?"
    r")(?:[-\s]+|\s+\*{1,2}|\s+(?:the\s+)?)$",
    re.IGNORECASE,
)


def _has_resolution_suffix(scan: str, match: re.Match) -> bool:
    """True when match is followed by a resolution suffix and affirmative follow-up."""
    suffix = scan[match.end():]
    # A dot glued to the next character -- a filename ("tactics.qmd"), a
    # decimal -- is not a sentence end; only [.!?] followed by whitespace
    # or end-of-text terminates the sentence.
    sentence = re.match(r"^(?:(?![.!?](?:\s|$))[\s\S])*[.!?]?", suffix)
    if sentence is None:
        return False
    paragraph = re.match(r"^(?:(?!\n[ \t]*\n)[\s\S])*", suffix)
    if paragraph is None:
        return False
    following = paragraph.group(0)[sentence.end():]
    if AFFIRMATIVE_RESOLUTION_FOLLOWUP.fullmatch(following) is None:
        return False
    text = sentence.group(0)
    if RESOLVED_BLOCKING_SUFFIX.fullmatch(text) is not None:
        return True
    # A `;`-joined clause is inside the sentence, so it defeats the `$`
    # anchor even when it carries nothing. Retry on the head alone and
    # require the tail to be one of the whitelisted benign shapes
    # (ai-config#2957).
    head, sep, tail = text.partition(";")
    if not sep:
        return False
    return (
        RESOLVED_BLOCKING_SUFFIX.fullmatch(head) is not None
        and _BENIGN_TRAILING_CLAUSE.fullmatch(tail) is not None
    )


def _is_negated_resolution(scan: str, match: re.Match) -> bool:
    """True when a past-state blocking mention is followed by a resolution verb but negated earlier in the sentence."""
    if match.group(0).lower() != "blocking":
        return False
    prefix = scan[max(0, match.start() - 40):match.start()]
    if _PAST_STATE_RE.search(prefix) is None:
        return False
    sentence_start = _sentence_start_before(scan[:match.start()])
    if not _NEGATOR_RE.search(scan[sentence_start:match.start()]):
        return False
    return _has_resolution_suffix(scan, match)


# A whole "Blocking findings" section that says there are none and holds
# nothing else, up to the next heading of its own level or higher.
_EMPTY_BLOCKING_SECTION = re.compile(
    r"^ {0,3}(#{1,6})[ \t]+blocking[ \t]+(findings|issues)[ \t\r]*\n(?:[ \t\r]*\n)*"
    r" {0,3}(?:none|no blocking \2)\.?[ \t\r]*(?:\n|\Z)(?:[ \t\r]*\n)*"
    r"(?:\[FINDINGS_COUNT: 0\][ \t\r]*(?:\n|\Z)(?:[ \t\r]*\n)*)?"
    r"(?:[ \t\r]*\Z|(?= {0,3}(#{1,6})[ \t]))",
    re.IGNORECASE | re.MULTILINE,
)


# A heading that names blocking findings, "No blocking" and "Non-blocking" aside.
_BLOCKING_HEADING_LINE = re.compile(
    r"^[ \t]*#{1,6}(?![^\n]*\b(?:no|non)[- ]blocking)[^\n]*\bblocking\b",
    re.IGNORECASE | re.MULTILINE,
)


def _is_empty_blocking_section(text: str, line_start: int) -> bool:
    """True when the heading at ``line_start`` is exactly "Blocking findings"
    (or "issues") and its section says only that there are none."""
    section = _EMPTY_BLOCKING_SECTION.match(text, line_start)
    if section is None:
        return False
    following = section.group(3)
    return following is None or len(following) <= len(section.group(1))


def _blocking_heading_resolves_empty(
    scan: str, match: re.Match, body: str
) -> bool:
    """True for a "Blocking findings" heading over an empty section
    (ai-config#7192). Anything else in the section, or on the heading line,
    keeps blocking.

    ``scan`` has quotes, code spans and fences blanked, so a finding written in
    one of them would be invisible there. Every "blocking" heading in the
    original ``body`` must therefore be empty too.
    """
    line_start = scan.rfind("\n", 0, match.start()) + 1
    # A lone carriage return ends a line in Markdown but not for "^" here.
    body = re.sub(r"\r\n?", "\n", body)
    headings = list(_BLOCKING_HEADING_LINE.finditer(body))
    return (
        _is_empty_blocking_section(scan, line_start)
        and bool(headings)
        and all(_is_empty_blocking_section(body, h.start()) for h in headings)
    )


def _is_resolved_blocking_mention(
    scan: str, match: re.Match, cited: Optional[bytearray] = None,
    body: str = "",
) -> bool:
    """True for a past blocking state explicitly resolved in the same sentence,
    or a "Blocking findings" heading whose section says there are none."""
    if match.group(0).lower() != "blocking":
        return False
    if _blocking_heading_resolves_empty(scan, match, body):
        return True
    prefix = scan[max(0, match.start() - 40):match.start()]
    if _PAST_STATE_RE.search(prefix) is None:
        return False
    # A negated resolution -- "None of the earlier blocking findings were
    # resolved" -- is a live not-clean statement: the suffix reads as
    # resolved only because the negator sits BEFORE the past-state marker,
    # outside the suffix scan.
    #
    # Three narrower rules were tried and each failed OPEN, which is the
    # dangerous direction, so the blunt rule below is a deliberate
    # retreat rather than a first guess. Deciding whether a negator
    # scopes over the resolution is a parsing problem, and every lexical
    # proxy for it admitted a new shape: a glue whitelist let a count
    # through ("None of the TWO earlier ..."), a bounded word run let a
    # longer run through ("None of the several very recently identified
    # earlier ...") and rested on the false premise that punctuation
    # ends a negator's scope, which fails when the punctuation sits
    # INSIDE the negated noun phrase ("None of the many
    # previously-identified, still-outstanding earlier ..."), and
    # testing the negator's apparent grammatical role let a governor
    # word prepended to the target phrasing through ("WITH none of the
    # previously blocking findings were resolved"), including when a
    # required clause boundary was present but sat inside that same noun
    # phrase.
    #
    # So: ANY negator earlier in the same sentence defeats the
    # exemption, with no attempt to judge what it quantifies.
    #
    # What that costs is one over-flag: a genuinely resolved narration
    # whose sentence happens to open with an unrelated negated clause
    # ("With no new issues, both round-2 blocking findings ... are
    # resolved") stays blocking. That is a false NOT-clean, which stalls
    # a merge until a human looks, whereas every rule above bought that
    # case by risking a false clean, which merges over a live rejection.
    # The asymmetry is this file's stated policy, so the trade is not
    # close. A negator AFTER the mention is unaffected, so the common
    # trailing form ("... are resolved, with no new issues introduced")
    # still reads as resolved.
    sentence_start = _sentence_start_before(scan[:match.start()])
    if _NEGATOR_RE.search(scan[sentence_start:match.start()]):
        return False
    if cited is not None and 1 in cited[sentence_start:match.start()]:
        return False
    return _has_resolution_suffix(scan, match)

# The findings-heading pattern is likewise built once: the two list copies
# below and the section-resolution wiring in _unresolved_finding_pattern
# compare against this exact string, so a drifted copy would silently
# disable the ai-config#2370 exemption.
_FINDINGS_HEADING_PATTERN = r"#+\s*(Actionable\s+|Detailed\s+)?Findings"

# Everything before the first "findings" on the line. Text that follows any
# "findings" also follows the first, so trying only that one gives the same
# answer; a plain `.*?` retried every one and took seconds on a heading line
# that repeats the word (ai-config#5417).
_UP_TO_FIRST_FINDINGS = r"(?:(?!\bfindings\b).)*"
_EXEMPT_FINDINGS_HEADING_NON_BLOCKING = re.compile(
    r"(?i)^[ \t]*#{1,6}[ \t]*"
    r"(?:"
    + _UP_TO_FIRST_FINDINGS + r"\bfindings\b.*?\bnon[- ]blocking\b"
    r"|"
    r".*?\bnon[- ]blocking\s+(?:actionable\s+|detailed\s+)?findings\b"
    r")"
)
_EXEMPT_FINDINGS_HEADING_RESOLVED = re.compile(
    r"(?i)^[ \t]*#{1,6}[ \t]*"
    r"(?:"
    r".*?\b(?:resolved|addressed)\s+(?:actionable\s+|detailed\s+)?findings\b"
    r"|"
    + _UP_TO_FIRST_FINDINGS + r"\bfindings\b.*?(?:[\(\[\{:\-\u2013\u2014\s]|\b(?:from|prior|previous|earlier|rounds?|now|all|already|previously))\s*"
    r"(?:from\s+(?:prior|previous|earlier)\s+rounds?\s*[\-\u2013\u2014:]?\s*)?"
    r"(?:now\s+|all\s+|already\s+|previously\s+)?"
    r"(?:resolved|addressed)\b"
    r")"
)
_FINDINGS_HEADING_NOT_EXEMPT = re.compile(
    r"(?i)\b(?:"
    r"unresolved|unaddressed|unfixed"
    r"|partially\s+(?:resolved|addressed|fixed|closed|cleared)"
    r"|partly\s+(?:resolved|addressed|fixed|closed|cleared)"
    r"|not\s+(?:fully\s+|completely\s+|entirely\s+|quite\s+|yet\s+)?(?:resolved|addressed|fixed|closed|cleared)"
    r"|never\s+(?:resolved|addressed|fixed|closed|cleared)"
    r"|hardly\s+(?:resolved|addressed|fixed|closed|cleared)"
    r"|scarcely\s+(?:resolved|addressed|fixed|closed|cleared)"
    r"|without\s+(?:a\s+)?fix"
    r"|yet\s+to\s+be\s+(?:resolved|addressed|fixed)"
    r"|to\s+be\s+(?:resolved|addressed|fixed)"
    r"|still\s+(?:unresolved|open|unaddressed|broken)"
    r")\b"
    r"|(?<!non-)(?<!non\s)\bblocking\b"
)
# regex-safe[32883790]: worst case 100k-char line of spaces 0.009s; CLI script, timeout none; was >20s at 100k (ai-config#3989)
_LINE_RESOLUTION_WORDS = re.compile(
    r"(?i)\b(?:"
    r"(?:is|are|was|were|have|has)\s+(?:now\s+|also\s+|already\s+|since\s+|been\s+)*"
    r"(?:fixed|resolved|addressed|closed|removed|corrected|cleared)"
    r"(?:\s+(?:in|by|via)\s+(?:commit\s+[a-f0-9]+|[a-f0-9]{7,40}|PR\s+#?\d+|#\d+|this\s+round(?:['\u2019]s)?\s+(?:diff|push|commit|changes?|fixes?)))?"
    r"|no\s+longer\s+applies"
    r"|(?:now|already|previously|all)\s+(?:fixed|resolved|addressed|cleared|closed)"
    r"|(?:item|items|feedback|issues?|findings?|bugs?|everything|both|all)\s+(?:now\s+|also\s+|already\s+|since\s+)?(?:fixed|resolved|addressed|closed|cleared)"
    r"|(?:fixed|resolved|addressed|cleared|closed)\s+(?:(?:this|it|that|the\s+(?:bug|issue|finding|defect|crash|problem|leak))\s+)?(?:in|by|via)\s+(?:commit\s+[a-f0-9]+|[a-f0-9]{7,40}|PR\s+#?\d+|#\d+|this\s+round(?:['\u2019]s)?\s+(?:diff|push|commit|changes?|fixes?))"
    r")\b"
    r"|^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]*)?(?:\*\*)?\[?(?:resolved|fixed|addressed|closed|cleared)\b\]?"
)
_LINE_UNRESOLVED_WORDS = re.compile(
    r"(?i)\b(?:"
    r"unresolved|unaddressed|partially\s+(?:resolved|addressed|fixed)"
    r"|still\s+(?:unresolved|broken|present|failing|reproducible|open|leaks?|crashes?|fails?|in\s+main|remains)"
    r"|not\s+(?:resolved|addressed|fixed|closed|cleared|fully|completely|yet)"
    r"|(?:is|are|was|were|currently)\s+being\s+(?:fixed|resolved|addressed|closed|corrected|cleared)"
    r"|(?:must|needs?\s+to|should|ought\s+to|has\s+to|remains?\s+to|will|would|could|might|may|supposed\s+to|yet\s+to)\s+(?:have\s+been\s+|be\s+)?(?:fixed|resolved|addressed|closed|corrected|cleared)"
    r"|(?:fixed|resolved|addressed)\s+only\s+(?:in|for|on|partially)"
    r"|only\s+(?:fixed|resolved|addressed)\s+(?:in|for|on|partially)"
    r"|(?:later\s+|was\s+|since\s+)?reverted"
    r"|(?:in|for|via)\s+(?:a\s+)?(?:follow-?up|later|future|next|subsequent|separate)\s+(?:pr|commit|branch|release|issue|round)"
    r"|remains?\b|is\s+back\b|comes\s+back\b|persists?\b"
    r"|without\s+(?:a\s+)?fix\b"
    r")\b"
    r"|(?<!non-)(?<!non\s)\bblocking\b"
)
_PREFIX_DISQUALIFY_RE = re.compile(
    r"(?i)\b(?:"
    r"should|would|could|might|may|must|ought\s+to|needs?\s+to|supposed\s+to|yet\s+to"
    r"|claims?|claiming|claimed|says?|saying|said|believes?|believed|thinks?|thought"
    r"|assumes?|assumed|purports?|purported|alleges?|alleged|supposedly|allegedly"
    r"|apparently|seemingly|presumably|unconfirmed|unverified|reportedly"
    r"|if|unless|whether|had|though|although"
    r"|seems?(?:\s+to(?:\s+have(?:\s+been)?)?)?|looks?\s+(?:like|to\s+be)"
    r"|hopes?|hoping|hoped|hopefully"
    r"|in\s+theory|theoretically|hypothetically|ostensibly|tentatively"
    r"|maybe|perhaps|possibly|probably|likely|unclear|unsure|suspects?"
    r"|appears?(?:\s+to(?:\s+be)?)?"
    r"|in\s+(?:my|our|your|their|his|her)\s+(?:opinion|view|judgment|judgement|assessment|estimation|belief|impression|experience)"
    r"|to\s+(?:my|our|your|their|his|her)\s+(?:knowledge|understanding|recollection|mind)"
    r"|as\s+far\s+as\s+(?:i|we|you|they|he|she)\s+(?:know|understand|recall|remember|can\s+tell)"
    r"|according\s+to"
    r"|from\s+(?:my|our|what\s+i|what\s+we)"
    r")\b"
)
_PREFIX_NON_RESOLUTION_SUBJECT = re.compile(
    r"(?i)\b(?:fix|fixes|patch|patches|pr|pull\s+request|branch|workaround|revert)\b"
)
_AFFIRMATIVE_RESOLUTION_SUFFIX = re.compile(
    r"^(?:"
    r"\s*(?:in|by|via)\s+(?:commit\s+[a-f0-9]+|[a-f0-9]{7,40}|PR\s+#?\d+|#\d+|this\s+round(?:['\u2019]s)?\s+(?:diff|push|commit|changes?|fixes?))"
    r")?"
    r"(?:"
    r"\s*(?:and|,?\s*and)\s+(?:confirmed\s+|now\s+)?(?:passing|clean|verified|resolved|tested|closed|cleared)"
    r")?"
    r"(?:"
    r"\s*,?\s*with\s+no\s+new\s+(?:issues?|findings?)(?:\s+(?:introduced|found|added|identified))?"
    r")?"
    r"[.,!?:;\s\)\"'\`]*$",
    re.IGNORECASE,
)

# A line that reads as a finding ITEM. Severity/class tags and Location
# markers are the explicit forms; a bare list item in any CommonMark form
# (`-`, `*`, `+`, `1.`, `1)`) vetoes too, because an untagged finding
# ("1. `foo()` crashes on empty input") is still a finding, and swallowing
# it is the dangerous direction.
_SECTION_FINDING_ITEM = re.compile(
    r"(?im)"
    r"^[ \t]*(?:\*\*)?\[?"
    r"(?:Defect|Factual\s+Error|Edge\s+Case|Convention|Nit|Non-blocking|"
    r"Suggestion|Note|Question|Warning|Blocking|Critical|Major|Minor|P[0-4])\b\]?"
    r"|^[ \t]*(?:\d+[.)]|[-*+])\s+\S"
    r"|\*\*Location:\*\*"
    r"|^[ \t]*>\s*\S"
    r"|^[ \t]*\*\*(?!\s*$)"
)
_ITEM_NON_BLOCKING_TAG = re.compile(
    r"(?i)^[ \t]*(?:[-*+]|\d+[.)])?[ \t]*(?:\*\*)?\[?"
    r"(?:Nit|Non-blocking|Suggestion|Note|Question|Minor|Optional|Low)\b\]?"
    r"|^[ \t]*(?:[-*+]|\d+[.)])[ \t]*(?:Nit|Suggestion|Note|Question|Optional|Minor|Low)(?::|\b)"
)


def _item_is_resolved(line: str) -> bool:
    if _LINE_UNRESOLVED_WORDS.search(line):
        return False
    res_match = _LINE_RESOLUTION_WORDS.search(line)
    if not res_match:
        return False
    before_res = line[:res_match.start()]
    if _NEGATOR_RE.search(before_res):
        return False
    if _PREFIX_DISQUALIFY_RE.search(before_res):
        return False
    matched_verb = res_match.group(0).lower()
    if any(w in matched_verb for w in ("removed", "closed")):
        if _PREFIX_NON_RESOLUTION_SUBJECT.search(before_res):
            return False
    after_res = line[res_match.end():]
    if not _AFFIRMATIVE_RESOLUTION_SUFFIX.match(after_res):
        return False
    return True


def _section_has_unresolved_blocking_items(
    section: str, is_non_blocking_heading: bool = False
) -> bool:
    """True when the section contains unresolved severity-tagged, untagged, or blocking items."""
    for line in section.splitlines():
        line = line.strip()
        if not line:
            continue
        if _LINE_UNRESOLVED_WORDS.search(line):
            return True
        if _SECTION_FINDING_ITEM.search(line):
            if _item_is_resolved(line):
                continue
            if is_non_blocking_heading and _ITEM_NON_BLOCKING_TAG.search(line):
                continue
            return True
    return False


def _is_exempt_findings_heading(
    scan_body: str, match_start: int, match_end: int
) -> bool:
    """True when a Findings heading indicates non-blocking or resolved findings,
    AND the section body underneath it contains no unresolved severity-tagged, untagged, or blocking items.

    Exempts headings like '### Findings (non-blocking)', '### Findings (resolved)',
    '### Findings from prior rounds --- now resolved', '### Findings (addressed)', etc.
    Does not exempt headings with unaddressed/unresolved or blocking signals, or
    sections containing unresolved blocking/severity-tagged/untagged items.
    """
    line_start = scan_body.rfind("\n", 0, match_start) + 1
    line_end = scan_body.find("\n", match_end)
    if line_end == -1:
        line_end = len(scan_body)
    heading_line = scan_body[line_start:line_end]

    if not re.match(r"^[ \t]*#{1,6}\s", heading_line):
        return False

    if _FINDINGS_HEADING_NOT_EXEMPT.search(heading_line):
        return False
    is_non_blocking = bool(_EXEMPT_FINDINGS_HEADING_NON_BLOCKING.search(heading_line))
    is_resolved = bool(_EXEMPT_FINDINGS_HEADING_RESOLVED.search(heading_line))
    if not (is_non_blocking or is_resolved):
        return False

    section_start = line_end + 1
    next_heading = re.search(r"(?m)^#{1,6}\s", scan_body[section_start:])
    section = (
        scan_body[section_start:section_start + next_heading.start()]
        if next_heading
        else scan_body[section_start:]
    )
    if _section_has_unresolved_blocking_items(section, is_non_blocking_heading=is_non_blocking):
        return False

    return True

VERDICT_NOT_CLEAN_PATTERNS = [
    # Intervening words allowed, because the adjacent forms are not the only
    # ones a reviewer writes. Found by running this classifier over the real
    # verdict bodies on ai-config#1293, whose three "Needs MINOR work" rounds
    # each classified as no verdict at all -- so a genuine not-clean verdict
    # neither blocked nor superseded anything. Missing a not-clean signal is
    # the dangerous direction here, the mirror of an over-broad clean one.
    #
    # The filler refuses a NEGATOR, because the words it was widened to admit
    # are the same ones that invert the phrase: `needs no work` and `needs no
    # more work` are positive statements, and the widening turned every one of
    # them into a not-clean verdict. A negator sitting BEFORE the phrase
    # (`nothing here needs any further work`) is not the filler's business and
    # is handled by NOT_CLEAN_NEGATION_PREFIX below -- the mechanism that
    # already existed for `no changes requested`.
    r"\bNeeds\s+(?:(?!no\b|nothing\b|none\b)\w+\s+){0,3}work\b",
    r"(?:[*_]{1,3})?Verdict(?:[*_]{1,3})?:(?:[*_]{1,3})?\s*(?:Ready after addressing findings|Changes requested|Actionable findings|Block(?:ed|ing)?|Rejected|Unapproved|Impasse|Deadlock|Partial review)",
    # 'looks good with ... nit' is not clean (closes #4471, lab-manual#556).
    r"\blooks\s+good\s+with\s+(?:(?!(?:no|none|zero|nothing)\b)\w+\s+){0,3}(?:nits?|issues?|findings?)\b",
    r"(?<!\bno-)changes\s+requested\b",
    _BARE_REJECTION,
    r"\[FINDINGS_COUNT:\s*[1-9]\d*\]",  # Machine-readable finding count > 0
    # The verdict token spelled as one word, `VERDICT: NOT_CLEAN` or
    # `NOT-CLEAN`, as OpenCode Go reviewers print it (ai-config#6281). The
    # negated-word pattern needs whitespace after `not`, so this spelling
    # was read as no verdict at all.
    # Only in verdict position (after `Verdict:` or alone on its line), so a
    # clean review's prose mention ("the earlier round returned NOT_CLEAN")
    # is not read as a verdict.
    r"\bverdict\b[ \t*_:]*NOT[_-](?:CLEAN|APPROVED|READY)\b"
    r"|^[> \t*_]*NOT[_-](?:CLEAN|APPROVED|READY)[ \t*_.]*$",
    r"\b(?:not|never|no|isn't|aren't|wasn't|cannot|can't|unapproved|rejected)\s+(?:\w+\s+){0,2}(?:clean|approved|ready|lgtm|approval)\b",
    r"\b(?:omitted\s+region\s+was\s+not\s+assessed|diff\s+was\s+truncated)\b",
    r"\bnot\s+(?:an\s+)?approval\s+of\s+the\s+(?:MR|PR)\s+as\s+a\s+whole\b",
]

# Space-only, deliberately. This guard is consulted for EVERY pattern in
# `VERDICT_NOT_CLEAN_PATTERNS` / `FINDING_PATTERNS`, so a hyphen alternative
# here does not stay near the phrase it was written for: granting `non-`/`no-`
# silently read `non-rejected`, `no-rejected`, `non-unapproved`, `non-impasse`
# and `non-deadlock` as clean, which is a swallowed not-clean and the
# dangerous direction (ai-config#3497 review).
#
# Hyphen handling belongs on the phrase that needs it. `no-changes requested`
# is one phrase, so it carries its own `(?<!\bno-)`, in `_BARE_REJECTION` and
# in both pattern lists. `non-blocking` -- the case ai-config#3487 is about --
# needs nothing here either: `_BARE_REJECTION`'s own `(?<!\bnon-)` lookbehind
# already covers it.
#
# The filler-word branch stays space-separated. `not-negligible` and
# `no-nonsense` are compound adjectives whose hyphen does not negate what
# follows, and reading them as negated filler swallows a real finding.
#
# The gap crosses at most one line ending, never a blank line, and none at all
# straight after `none`, which ends an answer (`Needs more work: none`) rather
# than opening a wrapped phrase. A bare `\s+` read that answer as negating the
# heading below it, so its findings passed as clean (ai-config#5393).
_NEGATION_GAP = r"(?:[ \t]+|[ \t]*\r?\n[ \t]*)"
NOT_CLEAN_NEGATION_PREFIX = re.compile(
    rf"\b(?:(?:no|not|nothing|never){_NEGATION_GAP}|none[ \t]+)"
    rf"(?:\w+{_NEGATION_GAP}){{0,2}}$",
    re.IGNORECASE,
)


def _is_negated_mention(scan: str, match: re.Match) -> bool:
    """True when a negator just before ``match`` turns it around.

    A heading starts its own block, so nothing on the line above negates it.
    """
    before = scan[max(0, match.start() - 25):match.start()]
    if match.group(0).startswith("#") and before.rstrip(" \t").endswith("\n"):
        return False
    return NOT_CLEAN_NEGATION_PREFIX.search(before) is not None


# Two alternation groups on purpose. Emphasis markers are tolerated ONLY
# before the alternatives that are unambiguous negations when they open the
# emphasized text (`**None.**`, `**N/A**`): a bold `**Nothing major, but X is
# broken**`, `**0-day exploit...**`, or `**No issues, however...**` opens with
# a negator and carries a real finding, so extending emphasis tolerance to
# those branches would swallow it. Missing a not-clean signal is the dangerous
# direction here (see the prefix comment above), so the risky branches keep
# the plain-punctuation prefix they always had.
#
# The leading run tolerates horizontal whitespace and at most one newline, but
# strictly forbids a blank line / paragraph break (`\n\s*\n`) across the run
# (ai-config#3937): a next paragraph opening with "None are deferred..." or
# "None are blocked." is ordinary review or ARD disposition prose, not a
# same-line negation of a preceding "Needs more work" verdict.
#
# Both alternation groups also need a guard against a contrast that follows
# the negator (ai-config#2359). "Nothing major, but the retry loop leaks",
# "No issues, however the login flow is broken", "None, but the handle leaks"
# and "0-day exploit possible" each open with a negator and carry a real
# finding. So a `0` joined to a hyphenated word never counts, and a negation
# does not count when either of two contrasts follows it:
#
# - a contrast word anywhere in the negation's own sentence
#   ("Nothing major, but X", "No issues other than X"), or one of the
#   _COMMA_CONTRAST_WORDS right after a comma ("None, only X leaks");
# - a sentence-opening contrast marker at the start of the next sentence
#   ("No issues. However, X is broken.", "None. Still, X leaks.").
#
# A sentence ends at [.!?] before whitespace, so a hard wrap, a dotted
# token (`v1.2`) or an abbreviation ("e.g.", "vs.", "Fig.") does not end
# one. Later sentences are usually verification prose ("0 findings. CI
# passes, though slowly.") and are not read. "None
# beyond the above." still re-flags, the accepted safe-direction cost. A
# "yet" ending its sentence ("None yet.") is not a contrast. The scan stops
# at a paragraph break (CRLF too) or a line opening a heading, list item or
# blockquote, which is often the next section.
#
# _negation_clears() adds what a lookahead on contrast words cannot see
# (ai-config#5389): a defect stated with no contrast ("None. The lexer is
# broken."), a contrast that opens the next paragraph ("None.\n\nBut X
# leaks."), and a block too long to read to its end. Known residual: a
# defect worded with none of the _DEFECT_CLAUSE predicates ("None. The
# lexer returns the wrong token.").
_BLOCK_START = r"[ \t]*(?:#|>|[-*+][ \t]|\d+[.)][ \t])"
_SENTENCE_CHAR = (
    r"(?:(?!(?<!\b[A-Za-z])(?<!\b(?:vs|cf|al))(?<!\b[Ff]ig)[.!?](?:\s|$))"
    r"(?!\r?\n[ \t]*\r?\n)"
    r"(?!\r?\n" + _BLOCK_START + r")[\s\S])"
)
_CONTRAST_WORDS = (
    r"but|however|(?<!/)except|excepting|excluding|although|though|albeit"
    r"|unless|whereas|besides|beyond|barring"
    r"|notwithstanding|nonetheless|nevertheless|rather|otherwise"
    r"|save\s+for|apart\s+from|aside\s+from|other\s+than|outside\s+of"
    r"|short\s+of|that\s+said|with\s+(?!no\b)(?:\w+\s+){0,2}exceptions?"
    r"|yet(?![ \t]*(?:[.!?;)]|\r?\n[ \t]*(?:\r?\n|$)|$))"
)
_CONTRAST_MARKERS = (
    r"however|but|yet|still|nonetheless|nevertheless|that\s+said|except"
    r"|though|although|instead|otherwise|besides|apart\s+from|aside\s+from"
    r"|on\s+the\s+other\s+hand|that\s+being\s+said|having\s+said\s+that|regardless"
    r"|even\s+so|conversely|at\s+the\s+same\s+time|in\s+contrast|beyond\s+that"
    r"|even\s+though|despite\s+th(?:is|at)|unless|whereas|rather|albeit"
    r"|all\s+the\s+same|with\s+that\s+said|then\s+again"
)
# Words that are also ordinary words or identifiers ("No issues found while
# reviewing", "None in bar.py", "uses a set instead of a list") count only
# after a comma, semicolon or spaced dash ("None, only X leaks"). "except"
# does not count after "/" ("try/except"). A clean "None found; only CI is
# pending." re-flags, the accepted safe-direction cost.
_COMMA_CONTRAST_WORDS = r"while|whilst|still|only|just|instead|save|bar|minus"
# Horizontal space, including the no-break space pasted text often carries.
_HSPACE = r"[ \t" + chr(0xA0) + r"]"
# Up to four opener marks (emphasis, blockquote, dash, bracket, backtick,
# quote) before a comma word or marker, optionally across one line break.
# Paired double-quoted spans are already blanked as quotation. Every
# whitespace run has one quantifier and the marks are bounded, so a long
# run of spaces or " - - -" cannot make the lazy scan quadratic; for the
# same reason a spaced separator may only start at the start of a run.
_MARKER_OPENERS = _HSPACE + r"*(?:[*_>\-(\[`\"']" + _HSPACE + r"*){0,4}"
_OPENERS_ACROSS_LINE = (
    _MARKER_OPENERS + r"(?:\r?\n(?!" + _BLOCK_START + r")" + _MARKER_OPENERS + r")?"
)
# Word edges that read "_but_" (emphasis) as a word but not handle_except_x.
_WORD_START = r"(?<![^\W_])(?<![^\W_]_)"
_WORD_END = r"(?![^\W_])(?!_[^\W_])"
_CLAUSE_SEP = (
    r"(?:[,;]|(?<!" + _HSPACE + r")" + _HSPACE + r"+-{1,3}"
    r"|(?<!" + _HSPACE + r")" + _HSPACE + r"*["
    + chr(0x2013) + chr(0x2014) + r"])"
)
_CONTRAST_GUARD = (
    r"(?!" + _SENTENCE_CHAR + r"*?(?:" + _WORD_START + r"(?:"
    + _CONTRAST_WORDS + r")|" + _CLAUSE_SEP + _OPENERS_ACROSS_LINE
    + r"(?:" + _COMMA_CONTRAST_WORDS + r"))" + _WORD_END + r")"
    r"(?!" + _SENTENCE_CHAR + r"*[.!?]" + _OPENERS_ACROSS_LINE
    + r"(?:" + _CONTRAST_MARKERS + r")" + _WORD_END + r")"
)
_SAFE_NEGATION = (
    r"(?:none\b(?!\s+of\b)|n/a\b|none\s+identified\b|none\s+remaining\b)"
    + _CONTRAST_GUARD
)
# A `0` that is part of a larger token is not a count of zero: one joined to
# a hyphen or dash ("0-day", or U+2010 to U+2015), a decimal ("0.5s"), or a
# ratio ("0/5"). A bare "0 tests cover X" has no contrast word (#5389).
# "No new tests cover the error branch" is itself a finding, so "no new" is
# not an all-clear before a word for a test (ai-config#2418), nor when the
# noun is followed by a verb for missing documentation ("No new comments
# explain the retry"). Any other "no new ..." reads as an all-clear, as it did
# before #2418.
_TEST_NOUN = r"(?:tests?|test\s*cases?|assertions?|fixtures?|coverage)\b"
_MISSING_DOC_VERB = r"(?:explain|document|describe|mention|cover)s?\b"
_RISKY_NEGATION = (
    r"(?:nothing\b|0\b(?![.,]\d|/|[-\u2010-\u2015])"
    r"|no\s+(?:\w+\s+){0,3}(?:findings|issues|bugs|violations|blockers)"
    r"|no\s+new\b(?!\s+(?:\w+\s+)?" + _TEST_NOUN + r"(?!\s+failures?\b))"
    r"(?!\s+(?:\w+\s+){1,2}" + _MISSING_DOC_VERB + r"))"
    + _CONTRAST_GUARD
)
NOT_CLEAN_NEGATION_SUFFIX = re.compile(
    r"^(?:"
    r"[ \t*_:.\-]*(?:\r?\n[ \t*_:.\-]*)?"
    + _SAFE_NEGATION
    + r"|"
    r"[ \t:.\-]*(?:\r?\n[ \t:.\-]*)?"
    + _RISKY_NEGATION
    + r")",
    re.IGNORECASE,
)

# Suffix for section headings in FINDING_HEADING_PATTERNS (e.g. `## Nits`,
# `## Non-blocking`, `### Issues`, `### Remaining`), where markdown formatting
# separates the heading from an empty-section declaration (`**None.**`,
# `none identified`) with a newline or blank line.
FINDING_HEADING_NEGATION_SUFFIX = re.compile(
    r"^\s*(?:"
    r"(?:[*_:.\-]+\s*)?"
    + _SAFE_NEGATION
    + r"|"
    r"(?:[:.\-]+\s*)?"
    + _RISKY_NEGATION
    + r")",
    re.IGNORECASE,
)

# How far past a negation the suffix regexes may read (ai-config#5401). A
# fixed 60-character slice cut "None in the parser module, the lexer module
# or any of their many unit tests, but the lexer leaks." before its "but";
# the paragraph is the natural bound, and the cap keeps a paragraph of many
# negated headings linear.
NEGATION_SUFFIX_CAP = 2000
_PARAGRAPH_BREAK = re.compile(r"\r?\n[ \t]*\r?\n")
_SUFFIX_LEAD = re.compile(r"[\s*_:.\-]*")


def _negation_suffix(text: str, start: int) -> str:
    """Return text[start:] cut at the end of the paragraph that follows.

    Leading whitespace and markup are skipped first, so a heading separated
    from its "None." by a blank line keeps that line. The cut is at the next
    paragraph break, or NEGATION_SUFFIX_CAP characters on, whichever is first.
    """
    body_start = _SUFFIX_LEAD.match(text, start).end()
    limit = body_start + NEGATION_SUFFIX_CAP
    brk = _PARAGRAPH_BREAK.search(text, body_start, limit)
    end = brk.start() if brk else min(len(text), limit)
    return text[start:end]


# A word that turns the clause into a denial, a condition, a search or a report
# of the past: "The loop no longer leaks", "It warns when a link is broken",
# "I checked for memory leaks", "The earlier crash is fixed".
# "fix" is the exception: in "The fix is broken" and "This fix crashes" it is
# what has the defect. "This fixes crashes" and "to fix leaks" are not reports,
# so before a verb "fix" needs "the" or "this" in front of it.
_DEFECT_STATE = (
    r"(?:is|are|looks|remains?|stays?)\s+(?:(?:still|now|also|badly)\s+)?"
    r"(?:broken|wrong|incorrect|buggy|racy|insecure|vulnerable|inverted)"
)
_DEFECT_VERB = r"(?:leaks|crashes|hangs|deadlocks|segfaults|overflows|regresses)"
_NOT_A_DEFECT_WORD = (
    r"(?:no|not|never|nothing|none|neither|nor|without|longer|\w+n't"
    r"|for|any|if|when|whenever|whether|unless|until|once|where|how|that|which|who"
    r"|would|could|might|may|can|should|was|were|had|used"
    r"|fixed|fix(?:es)?(?!\s+" + _DEFECT_STATE + r"\b)"
    r"(?!(?:(?<=the fix)|(?<=this fix))\s+" + _DEFECT_VERB + r"\b)"
    r"|resolved|earlier|old|previous|previously|prior|former)\b"
)
_CLAUSE_WORD = r"(?!" + _NOT_A_DEFECT_WORD + r")[^\s.!?;:,]+(?:\.[^\s.!?;:,]+)*"
# A clause that states a defect in the present tense, for _negation_clears().
# "fails", "drops" and "is missing" are left out, because they also describe
# what a check does ("The lint fails on a warning"). With this list no result
# changed on 4,000 comments from ten lab repositories (measured 2026-12-28).
_DEFECT_NOUN = (
    r"(?:crash|leak|race(?:\s+condition)?|deadlock|regression|bug"
    r"|vulnerability|overflow)(?:e?s)?"
)
_DEFECT_PREDICATE = (
    r"(?:" + _DEFECT_STATE + r"|" + _DEFECT_VERB
    + r"|" + _DEFECT_NOUN + r"\s+(?:exists?|remains?|persists?)"
    r"|there(?:\s+(?:is|are)|'s)\s+(?:" + _CLAUSE_WORD + r"\s+){0,4}?"
    + _DEFECT_NOUN + r")"
)
# What says the defect is gone, in the defect's own clause: "crashes without
# this change". A comma, colon, dash, conjunction or denial ends the look, so
# "crashes after the leak is fixed", "crashes and is not fixed" and "crashes -
# the test is fixed" stay defects.
# "fixed" counts at the end of the clause or before a word that says how or
# where, so "crashes on fixed input" stays a defect too.
_DEFECT_SETTLED = (
    r"(?:(?!\b(?:and|but|while|though|although|whereas|unless|not|never|cannot"
    r"|until|once|before|after|because|since|when|whenever|if|than|that|which|who"
    r"|with|without|despite|where|as|\w+n't)\b"
    r"|\s-{1,3}\s)[^.!?;:,)\u2013\u2014])*\b(?:(?:fixed|resolved)"
    r"(?=\W*(?:$|[.!?;:,)\u2013\u2014]|\s(?:by|in|with|at|here|now|since|via|as|on|for)\b))"
    r"|(?:(?:before|without)\s+(?:this|the)\s+(?:fix|change|commit|pr)"
    r"|before\s+this(?=\W*(?:$|[.!?;:,)\u2013\u2014])))\b(?!-))"
)
# "The code that handles retries is broken": the words after the noun say which
# one is meant. Only a stated condition counts after them, since "leaks" there
# is often a noun ("The test that finds memory leaks passes"), and "that the"
# opens a report ("It warns that the link is broken"). A past tense inside them
# is no denial: "The code that was added is broken". So "The parser for config
# files crashes" is not seen: its shape is that of "I looked for memory leaks".
_NARROWED_SUBJECT = (
    r"(?:" + _CLAUSE_WORD + r"\s+){1,4}"
    r"(?:for|(?:that|which|who)(?!\s+(?:the|an?|it|its|this|these|those|some)\b))\s+"
    r"(?:(?:for|was|were|had|used|" + _CLAUSE_WORD + r")\s+){1,8}?"
)
_DEFECT_CLAUSE = re.compile(
    r"(?:[.!?;:,)\u2013\u2014]|\s-{1,3})[*_)\]\"']{0,4}\s+"
    r"(?:(?:" + _CLAUSE_WORD + r"\s+){0,10}?"
    r"(?!" + _NOT_A_DEFECT_WORD + r")" + _DEFECT_PREDICATE
    + r"|" + _NARROWED_SUBJECT + _DEFECT_STATE + r")" + _WORD_END
    + r"(?!" + _DEFECT_SETTLED + r")",
    re.IGNORECASE,
)
# A list item or a quote needs one of the plain contrast words, because one
# that opens with "Still" or "Otherwise" is often harmless.
_NEXT_PARAGRAPH_CONTRAST = re.compile(
    r"\s*(?:#+[^\n]*\n\s*)?(?:(?!" + _BLOCK_START + r")" + _MARKER_OPENERS
    + r"(?:" + _CONTRAST_MARKERS + r")"
    r"|" + _BLOCK_START + _MARKER_OPENERS
    + r"(?:but|however|though|although|except))" + _WORD_END,
    re.IGNORECASE,
)
# The same in a list item or quote that follows with no blank line.
_BLOCK_LINE_CONTRAST = re.compile(
    r"\n" + _BLOCK_START + _MARKER_OPENERS
    + r"(?:but|however|though|although|except)" + _WORD_END, re.IGNORECASE)
# The same at the start of any paragraph after the position searched from.
_LATER_PARAGRAPH_CONTRAST = re.compile(
    r"\n[ \t]*\r?\n" + _NEXT_PARAGRAPH_CONTRAST.pattern, re.IGNORECASE)
_ATX_HEADING = re.compile(r"^ {0,3}(#{1,6})(?=[ \t])[^\r\n]*", re.MULTILINE)

_BOLD_LABEL_LINE = re.compile(r"[ \t]*\*\*")
# The rest of the label's line, and the next line only when that rest is markup.
_LABEL_AND_FIRST_LINE = re.compile(r"(?:[^\w\n]*\n\s*)?[^\n]*")


@functools.lru_cache(maxsize=4)
def _heading_levels(text: str) -> Tuple[List[int], List[int]]:
    """Return the start and the level of each heading in *text*.

    Cached, so that a body with many negated labels is read for headings once.
    """
    headings = list(_ATX_HEADING.finditer(text))
    return ([heading.start() for heading in headings],
            [len(heading.group(1)) for heading in headings])


def _enclosing_heading_level(text: str, start: int) -> int:
    """Return the level of the last heading at or before *start*.

    With no heading above, the text opened with a bold label. Then return 3,
    so that a level 4 to 6 heading below it reads as part of that label's text
    and a higher one as a new section.
    """
    starts, levels = _heading_levels(text)
    above = bisect.bisect_right(starts, start)
    return levels[above - 1] if above else 3


def _section_end(text: str, start: int, limit: int, level: int) -> int:
    """Return where the section holding *start* ends, or *limit* if sooner.

    A heading of *level* or a higher one ends it, so a subheading's text
    belongs to the section.
    """
    for heading in _ATX_HEADING.finditer(text, start, limit):
        if heading.start() > start and len(heading.group(1)) <= level:
            return heading.start()
    return limit


def _bold_section_end(text: str, start: int, limit: int) -> int:
    """Return where the next bold label ends a bold label's section.

    The section's own first line may be bold (`**None.**`), so the look
    starts after it. Headings are left to _section_end().
    """
    opening = _LABEL_AND_FIRST_LINE.match(text, start, limit)
    for line in _BOLD_SECTION_END.finditer(text, opening.end(), limit):
        if not line.group().lstrip().startswith("#"):
            return line.start()
    return limit


def _states_defect(text: str) -> bool:
    """Return whether a clause of *text* states a defect.

    A period stands on each side of a heading and after each paragraph, so a
    heading is a clause of its own and the text after it opens a new one.
    """
    closed = _ATX_HEADING.sub(lambda heading: ". " + heading.group(0) + ".", text)
    return bool(_DEFECT_CLAUSE.search(_PARAGRAPH_BREAK.sub(".\n\n", closed)))


def _objects_later(text: str, start: int, end: int) -> bool:
    """Return whether text[start:end], after a negation, states a defect or a contrast.

    Both readers of a section's rest use this, so that they see the same cases.
    """
    # The period ends a negation written without one: "None", then a new line.
    # The line break after it keeps a heading at *start* at the start of a line.
    return (_states_defect(".\n" + text[start:end])
            or bool(_BLOCK_LINE_CONTRAST.search(text, start, end))
            or bool(_LATER_PARAGRAPH_CONTRAST.search(text, start, end)))


def _negation_clears(pattern: "re.Pattern[str]", text: str, start: int) -> bool:
    """Return whether the text at *start* denies the phrase before it.

    *pattern* is one of the anchored suffix patterns, which reads the negation
    and a contrast after it. A match still does not clear the phrase when the
    rest of the section, its subheadings included, states a defect, when a
    later paragraph of the section opens with a contrast, or when the end of
    the negation's paragraph or of the section was not read (ai-config#5389).
    NEGATION_SUFFIX_CAP limits both the paragraph and the text read after it.
    """
    suffix = _negation_suffix(text, start)
    paragraph_end = start + len(suffix)
    limit = min(len(text), paragraph_end + NEGATION_SUFFIX_CAP)
    section_end = _section_end(
        text, start, limit, _enclosing_heading_level(text, start))
    if _BOLD_LABEL_LINE.match(text, text.rfind("\n", 0, start) + 1):
        section_end = _bold_section_end(text, start, section_end)
    negation = pattern.search(suffix[:section_end - start])
    if not negation or _objects_later(text, start + negation.end(), section_end):
        return False
    if section_end <= paragraph_end or paragraph_end >= len(text):
        return True
    if not _PARAGRAPH_BREAK.match(text, paragraph_end):
        return False
    return not section_end == limit < len(text)


# Deliberately narrow. An over-broad CLEAN pattern is the dangerous direction:
# it would let an incidental "looks ready" in a later chatty comment discharge a
# standing "Needs more work". An over-narrow one only costs a safe-direction
# re-flag. This is fail-fast-guards.md's "a guard's discharge fires on positive
# success, not the absence of failure" applied to a verdict.
VERDICT_CLEAN_PATTERNS = [
    r"\bReady\s+for\s+merge\b",
    r"(?:[*_]{1,3})?Verdict(?:[*_]{1,3})?:(?:[*_]{1,3})?\s*(?:Clean|Approved|Ready|No\s+(?:new\s+|blocking\s+)?issues?(?:\s+(?:found|identified))?)\b",
    # Conversational verdict heading (closes #4471, lab-manual#556).
    r"(?:[*_]{1,3})?Verdict(?:[*_]{1,3})?:(?:[*_]{1,3})?\s*(?:(?:confirming\s+(?:prior|previous)\s+review\s*[,\u2013\u2014-]*\s*)?(?:all\s+|still\s+)?looks\s+good\s*(?:[,\u2013\u2014-]\s*|\s+with\s+)|confirming\s+(?:prior|previous)\s+review\s*[,\u2013\u2014-]\s*)?(?:no\s+new\s+issues|nothing\s+(?:new\s+)?to\s+flag)\b",
    r"\bno\s+new\s+issues\b",
    r"\bnothing\s+(?:new\s+)?to\s+flag\b",
    r"\bApproved\s+for\s+merge\b",
    # Anthropic code-review plugin clean template (closes #2147).
    r"^[ \t]*(?:\*{1,3})?No\s+issues\s+found\.(?:\*{1,3})?\s+Checked\s+for\s+bugs\s+and\s+(?:CLAUDE|AGENTS)\.md\s+compliance\.",
]

# The bare patterns above carry no verdict on their own: the phrase survives
# intact inside a sentence that says the opposite. `Verdict:\s*...` is safe
# without a guard because it requires immediate adjacency after the label.
#
# Both directions have to be checked, and only one of them is a negation. A
# negation sits BEFORE the phrase ("this is not ready for merge") while a
# CONDITION sits AFTER it ("ready for merge once the findings are fixed"), so a
# lookbehind alone leaves the conditional form classified clean. That form is
# the likelier one in a real review, since it is how a reviewer signs off on
# work that is nearly done.
BARE_CLEAN_PATTERNS = {
    r"\bReady\s+for\s+merge\b",
    r"\bApproved\s+for\s+merge\b",
    r"^[ \t]*(?:\*{1,3})?No\s+issues\s+found\.(?:\*{1,3})?\s+Checked\s+for\s+bugs\s+and\s+(?:CLAUDE|AGENTS)\.md\s+compliance\.",
    r"\bno\s+new\s+issues\b",
    r"\bnothing\s+(?:new\s+)?to\s+flag\b",
}
BARE_NOT_CLEAN_PATTERNS = {
    _BARE_REJECTION,
    r"\b(?:not|never|no|isn't|aren't|wasn't|cannot|can't|unapproved|rejected)\s+(?:\w+\s+){0,2}(?:clean|approved|ready|lgtm|approval)\b",
    r"\b(?:omitted\s+region\s+was\s+not\s+assessed|diff\s+was\s+truncated)\b",
    r"\bnot\s+(?:an\s+)?approval\s+of\s+the\s+(?:MR|PR)\s+as\s+a\s+whole\b",
    r"\blooks\s+good\s+with\s+(?:(?!(?:no|none|zero|nothing)\b)\w+\s+){0,3}(?:nits?|issues?|findings?)\b",
}

# Criterion 3 (HEAD) and criterion 4 (per-reviewer latest) share this list.
# Headings such as ``## Nits`` are findings even when ``### Verdict`` says
# Ready for merge: fully-clean.md's "findings win" rule, and #2274's nits
# veto. Keep the two scans on one list so a heading added for one cannot
# vanish from the other.
FINDING_PATTERNS = [
    _FINDINGS_HEADING_PATTERN,
    r"\*\*Actionable Findings\*\*",
    r"\*\*Detailed Findings\*\*",
    r"#+\s*Issues",
    r"#+\s*Remaining",
    r"#+\s*Nits?\b",
    r"(?:^|\n)[ \t]*\*\*Nits?\*\*",
    r"#+\s*(?:Minor,?\s+)?Non-blocking\b",
    r"(?:^|\n)[ \t]*\*\*(?:Minor,?\s+)?Non-blocking\*\*",
    r"\*\*Location:\*\*",
    r"(?:[*_]{1,3})?Verdict(?:[*_]{1,3})?:(?:[*_]{1,3})?\s*(?:Ready after addressing findings|Needs work|Needs more work|Changes requested|Actionable findings|Block(?:ed|ing)?|Rejected|Unapproved|Impasse|Deadlock|Partial review)",
    r"\blooks\s+good\s+with\s+(?:(?!(?:no|none|zero|nothing)\b)\w+\s+){0,3}(?:nits?|issues?|findings?)\b",
    r"\bNeeds\s+(?:(?!no\b|nothing\b|none\b)\w+\s+){0,3}work\b",
    r"(?<!\bno-)changes\s+requested\b",
    _BARE_REJECTION,
    r"\[FINDINGS_COUNT:\s*[1-9]\d*\]",  # Machine-readable finding count > 0
    # The verdict token spelled as one word, `VERDICT: NOT_CLEAN` or
    # `NOT-CLEAN`, as OpenCode Go reviewers print it (ai-config#6281). The
    # negated-word pattern needs whitespace after `not`, so this spelling
    # was read as no verdict at all.
    # Only in verdict position (after `Verdict:` or alone on its line), so a
    # clean review's prose mention ("the earlier round returned NOT_CLEAN")
    # is not read as a verdict.
    r"\bverdict\b[ \t*_:]*NOT[_-](?:CLEAN|APPROVED|READY)\b"
    r"|^[> \t*_]*NOT[_-](?:CLEAN|APPROVED|READY)[ \t*_.]*$",
    r"\b(?:not|never|no|isn't|aren't|wasn't|cannot|can't|unapproved|rejected)\s+(?:\w+\s+){0,2}(?:clean|approved|ready|lgtm|approval)\b",
    r"\b(?:omitted\s+region\s+was\s+not\s+assessed|diff\s+was\s+truncated)\b",
    r"\bnot\s+(?:an\s+)?approval\s+of\s+the\s+(?:MR|PR)\s+as\s+a\s+whole\b",
]
FINDING_HEADING_PATTERNS = {
    r"\bNeeds\s+(?:(?!no\b|nothing\b|none\b)\w+\s+){0,3}work\b",
    _FINDINGS_HEADING_PATTERN,
    r"\*\*Actionable Findings\*\*",
    r"\*\*Detailed Findings\*\*",
    r"#+\s*Issues",
    r"#+\s*Remaining",
    r"#+\s*Nits?\b",
    r"(?:^|\n)[ \t]*\*\*Nits?\*\*",
    r"#+\s*(?:Minor,?\s+)?Non-blocking\b",
    r"(?:^|\n)[ \t]*\*\*(?:Minor,?\s+)?Non-blocking\*\*",
}

# The primary guard is POSITION, not vocabulary. A qualifier list cannot be
# finished against free-form English -- the first version covered `not` and
# `once` and review immediately produced `but not`, `almost`, `however` and
# `except`, which is a class with no closed definition. So a bare phrase counts
# only where the comment MARKS it as the verdict: on its own line, behind a
# heading, a bold span, a list bullet, a blockquote, or a `Verdict` label. A
# reviewer stating a verdict marks it; a sentence merely containing the words
# does not, and every unmarked occurrence is now a mention rather than a
# sign-off, whatever words surround it.
#
# That is what makes the vocabulary below a SECOND line rather than the only
# one. It has to exist because a marked verdict can still carry a caveat
# ("**Ready for merge** -- however, two items remain"), but it now only has to
# cover qualifiers attached to an already-marked phrase, which is a far smaller
# job than parsing arbitrary prose.
BARE_CLEAN_MARKED = re.compile(
    r"(?:^|\n)[ \t]*[#>*_+\t -]*"
    r"(?:verdict[ \t]*[:.\-]*[ \t]*)?[#>*_\t -]*$",
    re.IGNORECASE,
)
CLEAN_NEGATION_PREFIX = re.compile(
    r"\b(?:not|never|no|isn't|aren't|wasn't|cannot|can't|almost|nearly"
    r"|nowhere\s+near|close\s+to)\s+(?:\w+\s+){0,2}$",
    re.IGNORECASE,
)
# Searched within the rest of the SENTENCE rather than anchored at the match's
# end, because where a match ends is an artifact of which pattern matched. Two
# patterns can match the same text at the same position with different lengths
# --- `Verdict: Ready for merge once ...` matches both `Ready for merge` and the
# shorter `Verdict: Ready` --- and an anchored check on the shorter one lands on
# ` for merge once ...`, sees no qualifier at position zero, and passes.
#
# So the guard stopped depending on match length. Sentence scope is what keeps
# that from over-reaching: a qualifier in the NEXT sentence ("Ready for merge.
# The tests pass, but coverage is unchanged.") is a separate statement and does
# not retract the verdict.
CLEAN_QUALIFIER = re.compile(
    r"\b(?:once|after|when|if|unless|pending|provided|assuming"
    r"|subject\s+to|as\s+soon\s+as|contingent|but|however|except|though|although"
    r"|aside\s+from|other\s+than|apart\s+from|save\s+for|modulo|barring"
    r"|yet|so\s+far)\b"
    # A sign-off that names a finding it does not count (ai-config#1318):
    # "(one minor nit noted above, non-blocking)". "noted above" points at a
    # finding stated in the same comment, unlike "three nits fixed". Bare
    # "non-blocking" is deliberately not a qualifier (ai-config#2369).
    r"|\bnoted\s+above\b|\bnits?\s+(?:noted|remain\w*)\b",
    re.IGNORECASE,
)
# A BARE newline does not end a sentence in this corpus, which writes semantic
# line breaks -- one clause per line. Treating `\n` as a terminator hid every
# qualifier that happened to start the next line, so `**Ready for merge**\nonce
# the findings are fixed` read as clean.
#
# This is the same corpus property the NEGATION guard is built around, mirrored:
# there a qualifier at the end of the PREVIOUS line is why the prefix scan has
# to cross a break, and here one at the start of the NEXT line is why the suffix
# scan must not stop at one. Reasoned about correctly on the prefix side and
# then contradicted on the suffix side a round later.
#
# A blank line is a real terminator -- that is a paragraph break, not a wrapped
# clause.
SENTENCE_END = re.compile(r"[.!?]|\n[ \t]*\n")


# Bounded as well as sentence-scoped, because a qualifier RETRACTS only when it
# sits close to the phrase. A real sign-off reads "Ready for merge -- three nits
# fixed, the additions are correctly sourced ..., but I noted X", where the
# `but` is ordinary continuation 100+ characters later; retracting on that makes
# criterion 4 unsatisfiable for a clean PR, which is the failure this whole
# check exists to avoid, arriving from the other side.
#
# A window is still immune to the pattern-length artifact that motivated
# dropping the anchored match: the shorter `Verdict: Ready` overlap puts its
# qualifier ~15 characters out, well inside. Only an anchored check at exactly
# position zero was brittle.
QUALIFIER_WINDOW = 60


def _sentence_remainder(text: str, start: int) -> str:
    """The rest of the sentence after `start`, for a trailing-qualifier scan.

    Bounded by QUALIFIER_WINDOW, and by the sentence, whichever comes first.
    """
    end = SENTENCE_END.search(text, start)
    stop = min(end.start() if end else len(text), start + QUALIFIER_WINDOW)
    return text[start:stop]


def _is_marked_pattern(scan: str, match_start: int) -> bool:
    """Return True if match is marked on its line (e.g. heading, bullet, bold, or label)."""
    line_start = scan.rfind("\n", 0, match_start) + 1
    return bool(BARE_CLEAN_MARKED.search(scan[line_start:match_start]))


def _is_marked_or_in_verdict_section(scan: str, match_start: int) -> bool:
    """Return True if match is marked on its line or located in the Verdict section paragraph."""
    if _is_marked_pattern(scan, match_start):
        return True
    last_verdict = -1
    for m in re.finditer(r"(?:^|\n)[ \t]*#{1,4}[ \t]*verdict\b", scan, re.IGNORECASE):
        if m.start() < match_start:
            last_verdict = m.start()
    if last_verdict != -1:
        between = scan[last_verdict:match_start]
        after_header = re.sub(r"^\s*#{1,4}\s*verdict\b\s*", "", between, flags=re.IGNORECASE)
        # Bounded by the immediate verdict paragraph (no blank line or header between verdict and match)
        if not re.search(r"\n\s*\n", after_header) and not re.search(r"\n[ \t]*#{1,4}[ \t]+", after_header):
            return True
    return False


# Copilot's formal-review verdict lives entirely in the body's opening heading
# (`### <emoji> Approval recommended`), measured on this repo's own #3166 on
# 2026-09-09. Such a body carries no `review-data:` payload, no `Verdict:`
# label, and none of the heading vocabulary FINDING_PATTERNS knows, so nothing
# else in this file can read it: every Copilot review classified as "no verdict"
# and was dropped before it could count either way (ai-config#3066).
#
# The heading prefix is bounded rather than open, so a `Approval recommended`
# mentioned in prose lower down cannot be read as the verdict. The bound is
# characters, not a character class, because the decorating emoji varies with
# the verdict and a class enumerating today's three would silently stop
# matching a fourth.
_COPILOT_HEADING_PREFIX = r"(?:^|\n)[ \t]*#{1,6}[ \t]*(?:[^\w\n\"\']+[ \t]*)?"
COPILOT_AFFIRMATIVE_HEADER = re.compile(
    _COPILOT_HEADING_PREFIX + r"\bApproval\s+recommended(?=[ \t]*(?:\r?\n|$))",
    re.IGNORECASE,
)
# Split into two patterns rather than kept as one alternation ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004)):
# `Changes recommended` is always a genuine recommendation and stays
# unconditionally blocking, but `Needs a closer look` is Copilot flagging a
# large or ambiguous diff for human judgment, which can carry zero findings
# behind it (an empty BALANCED review) -- see `_copilot_is_empty_balanced_
# closer_look`'s docstring below, at this function's one call site. Neither
# pattern gained the AFFIRMATIVE header's trailing `(?=[ \t]*(?:\r?\n|$))`
# lookahead in this split: that stays the deliberate asymmetry the original
# combined pattern already had (see `copilot_verdict`'s docstring for why
# ANY occurrence -- comment-hidden, suffixed, or not -- must keep blocking).
COPILOT_CHANGES_RECOMMENDED_HEADER = re.compile(
    _COPILOT_HEADING_PREFIX + r"\bChanges\s+recommended\b",
    re.IGNORECASE,
)
COPILOT_NEEDS_A_CLOSER_LOOK_HEADER = re.compile(
    _COPILOT_HEADING_PREFIX + r"\bNeeds\s+a\s+closer\s+look\b",
    re.IGNORECASE,
)
# A `Suppressed comments` section carries real findings that appear in NO other
# surface -- not in the inline comments, not in the check run
# (memories/copilot-reviews.md, rounds 35 and 36 on ai-config#2913). An
# affirmative header standing over one is therefore not a clean round.
COPILOT_SUPPRESSED_BLOCK = re.compile(r"\bSuppressed\s+comments\b", re.IGNORECASE)
# Copilot's ccr-overview-v2 body, as of 2026-11-02 (Morrison-Lab/mcs#47,
# reviews 08:52, 08:56, 09:18 and 17:06 UTC), states its inline-finding count
# as `**No open issues**` (followed by an emoji) or as `<strong>N open issue(s)</strong>` in a
# `<details>` summary, with no `**Findings:**` or `Comments generated:` field.
# Without these, an `Approval recommended` body had no count source, read as
# "no verdict", and never superseded the same reviewer's earlier not-clean.
COPILOT_NO_OPEN_ISSUES_LINE = re.compile(
    r"(?:^|\n)[ ]{0,3}\*\*No\s+open\s+issues\*\*", re.IGNORECASE
)
COPILOT_OPEN_ISSUES_COUNT = re.compile(
    r"<strong>[ \t]*(\d{1,6})[ \t]+open[ \t]+issues?[ \t]*</strong>",
    re.IGNORECASE,
)
# The body's own first line. This shape has no `## Copilot review overview`
# heading, so `_copilot_overview_block_spans` finds no block in it.
COPILOT_V2_MARKER_FIRST = re.compile(r"\A\s*<!--[ \t]*ccr-overview-v2[ \t]*-->")


def _copilot_open_issue_counts(
    scan, cited, comment_spans, comment_span_starts,
    details_spans, details_span_starts,
):
    """Inline-finding counts from Copilot's `open issue` wording.

    Read only from a body whose first line is the `ccr-overview-v2` marker.
    A `<strong>N open issue(s)</strong>` summary counts N wherever it sits,
    `<details>` included, since a nonzero count only ever makes the verdict
    stricter. A `**No open issues**` line counts zero only when it is live:
    uncited, and outside every HTML comment and `<details>` region, so a
    quoted earlier round cannot clear the current one.
    """
    marker = COPILOT_V2_MARKER_FIRST.match(scan)
    if marker is None or match_is_cited(cited, marker.start(), marker.end()):
        return []
    counts = []
    for m in COPILOT_OPEN_ISSUES_COUNT.finditer(scan):
        if match_is_cited(cited, m.start(), m.end()):
            continue
        if _position_in_spans(m.start(), comment_span_starts, comment_spans):
            continue
        counts.append(int(m.group(1)))
    for m in COPILOT_NO_OPEN_ISSUES_LINE.finditer(scan):
        pos = match_content_start(m)
        if match_is_cited(cited, pos, m.end()):
            continue
        if _position_in_spans(pos, comment_span_starts, comment_spans):
            continue
        if _position_in_spans(pos, details_span_starts, details_spans):
            continue
        counts.append(0)
    return counts
# The two shapes ai-config#4004's empty-Balanced carve-out must NOT apply
# over, even when the overview's own `**Findings:**` line reads `None`:
# Copilot's re-review vocabulary states these findings in a different
# surface from the Findings count (`_copilot_v2_findings_count`'s own combine
# rule already reads every `**Findings:**` line, but neither of these is
# one). A "Previously missed (N)" item is exactly what
# `copilot_closer_look_body`'s existing fixture already covers -- a finding
# in code the diff never touched, surfaced only under the "Needs a closer
# look" heading's own `<details>` block. An "Open (N)" listing is the
# unresolved half of a re-review's own accounting (paired with "Resolved
# since last review (N)", which carries no live finding and is deliberately
# NOT matched here). Neither pattern is citedness-checked: see
# `_copilot_is_empty_balanced_closer_look`'s docstring for why a false
# positive here (an over-cautious not-clean) is the safe direction and a
# false negative is not.
COPILOT_PREVIOUSLY_MISSED = re.compile(r"\bPreviously\s+missed\b", re.IGNORECASE)
COPILOT_OPEN_ITEMS_HEADING = re.compile(
    r"<strong>[ \t]*Open[ \t]*\([ \t]*[0-9]+[ \t]*\)[ \t]*</strong>", re.IGNORECASE
)
# Copilot reports its own inline-finding count in the `Review details` block, as
# `0`, `0 new`, or a positive integer. This is the only count available to a
# body-only classifier, and its absence is not evidence of zero.
#
# Split into two regexes rather than one, and the digit group is bounded
# ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding): the field's own real counts are always
# small, and an unbounded `(\d+)` let `int()` on a >4300-digit run raise
# ValueError uncaught, crashing the merge-gate classifier instead of
# failing closed. `COPILOT_COMMENT_GENERATED` matches just the phrase
# prefix; `COPILOT_COMMENT_COUNT` is then `.match()`-anchored at that
# phrase's end, bounded to 1-6 ASCII digits, with `(?<!\d)`/`(?!\d)`
# guarding both ends so a run LONGER than 6 digits cannot match a
# truncated head or tail of itself -- it fails to match at all, and the
# caller treats that as a present-but-unparseable source (fail closed)
# rather than silently reading its first 6 digits as a small count. Each
# check is a single bounded match (at most 6 backtrack attempts, O(1)) at
# one fixed anchor position, so this stays O(1) per occurrence regardless
# of how long the adversarial digit run is.
#
# The boundary lookarounds use `\d` (Unicode-aware in Python's `re` by
# default, matching every Unicode `Nd`-category digit) rather than
# `[0-9]`, even though the CAPTURE stays ASCII-only `[0-9]{1,6}`
# ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review): an
# `[0-9]`-only boundary lets a non-ASCII digit sit right where the
# boundary is checked without tripping it, since `[0-9]` doesn't
# recognise it as a digit at all. `Comments generated: 0５` (a
# full-width "5" after an ASCII "0") matched `0` as a complete count under
# `(?![0-9])`, because the following character genuinely isn't in the
# `[0-9]` class -- but it plainly IS more digit, just not an ASCII one,
# and a real Copilot count is never followed by another digit of any
# script.
#
# A trailing `\d` lookaround alone still only guards against MORE DIGITS,
# not against arbitrary trailing text of any other kind: `(?!\d)` lets
# `Comments generated: 0oops` match `0` as a complete count too, since `o`
# is not a digit either (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, second finding
# on the same class -- shape-by-shape patching of "what can follow the
# count" was the wrong level to fix this at, the same lesson already
# learned for the v2 grammar parser). The actual field never has anything
# but whitespace, end of line, end of body, or the literal word `new`
# after the digits -- checked against every legacy fixture in
# scripts/test_check_pr_fully_clean.py, which show only `0 new`, `2`
# (nothing after), and `0` at the very end of the body, never any other
# suffix -- so the trailing condition now requires the token to actually
# END there: optionally `[ \t]+new\b`, then only whitespace up to a
# newline or the end of the string. Anything else (a random word, a
# non-ASCII digit sitting right after, a stray character) fails the whole
# match, not just a same-shaped variant of it, and the caller then treats
# the occurrence as present but unparseable rather than as a clean 0 --
# see `copilot_verdict`'s combine rule.
COPILOT_COMMENT_GENERATED = re.compile(
    r"(?:^|\n)[ ]{0,3}(?:[-*+][ \t]+)?(?:\*\*)?(?P<label>Comments[ \t]+generated:\**)[ \t]*",
    re.IGNORECASE,
)
COPILOT_COMMENT_COUNT = re.compile(
    r"(?<!\d)([0-9]{1,6})(?=(?:[ \t]+new\b)?[ \t]*(?:\r?\n|$))"
)


def _copilot_is_empty_balanced_closer_look(
    scan: str, cited: bytearray, closer_look_match: "re.Match[str]"
) -> bool:
    """True when `closer_look_match` (a live 'Needs a closer look' heading)
    is the empty-Balanced shape [ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004) asks to read as no verdict
    rather than not-clean: Copilot flagging a large or ambiguous diff for
    final human judgment, with no finding of its own behind it.

    A body with no marker+heading block at all is Copilot's newer
    marker-first shape, which
    `copilot_is_empty_balanced_closer_look_marker_first`
    (scripts/lib/copilot_marker_first.py) reads instead
    ([ai-config#6275](https://github.com/Morrison-Lab/ai-config/issues/6275)).

    All four of these must hold, exactly as the issue states them:

    - the heading sits inside a genuine `ccr-overview-v2` block (the marker
      and `## Copilot review overview` heading pair `_copilot_overview_
      block_spans` looks for), not merely somewhere in the body;
    - every live `**Review effort:**` line across every block in the body
      reads `Balanced`, and at least one does -- an empty set (no effort
      line at all, e.g. the legacy `Review effort level:` wording) or a set
      containing any other value (a `Lite` round quoted alongside a
      `Balanced` one) both fail this closed;
    - `_copilot_v2_findings_count` -- the SAME whole-body, multi-block v2
      parser `copilot_verdict`'s affirmative path already uses -- reads
      exactly 0, not None (unparseable) and not nonzero;
    - none of `COPILOT_PREVIOUSLY_MISSED`, `COPILOT_OPEN_ITEMS_HEADING`, or
      `COPILOT_SUPPRESSED_BLOCK` appears anywhere in the body. Each is a
      real finding the overview's own Findings count does not capture (see
      their definitions above); `COPILOT_SUPPRESSED_BLOCK` is the same
      veto the affirmative-heading path already applies at its own call
      site below ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding -- this function used to
      return early, at the findings-count check, before ever reaching a
      suppressed-comments veto of its own, so a Balanced closer-look body
      with `Findings: None` and a suppressed-comments block carrying a real
      finding was read as no verdict instead of not-clean).

    Deliberately conservative in every direction: any ambiguity here falls
    through to the caller's pre-existing, unconditional not-clean for a
    'Needs a closer look' heading, never to a wrong clean or a wrong
    no-verdict. The two guard patterns are checked with NO citedness test,
    unlike every other vocabulary scan in this module -- a false positive
    on either only makes a genuinely clean review read as not-clean
    (costs a merge a round of asking a human to look again), while a false
    negative would let a real, unresolved finding disappear as no verdict
    at all. That asymmetry is fail-fast.md's, applied to a pair of guard
    phrases rather than to a single pattern.

    This function itself does not check whether a live 'Changes recommended'
    header is ALSO present elsewhere in the body -- `copilot_verdict` checks
    that first and returns 'not-clean' before ever reaching the 'Needs a
    closer look' branch this function serves, so a body carrying both
    headings never reaches here at all.

    It also does not check whether `closer_look_match` itself is comment-
    hidden or nested inside a `<details>` region -- the caller does that
    BEFORE calling this function at all (the same liveness check
    `_has_live_match` applies to the affirmative heading), so a hidden or
    details-nested occurrence never reaches here and keeps the caller's
    unconditional not-clean instead.
    """
    blocks = _copilot_overview_block_spans(scan, cited, match_is_cited)
    if not blocks:
        return copilot_is_empty_balanced_closer_look_marker_first(
            scan, cited, closer_look_match,
            is_cited=match_is_cited,
            open_issue_counts=_copilot_open_issue_counts,
            marker_first=COPILOT_V2_MARKER_FIRST,
            open_issues_count=COPILOT_OPEN_ISSUES_COUNT,
            guards=(
                COPILOT_PREVIOUSLY_MISSED,
                COPILOT_OPEN_ITEMS_HEADING,
                COPILOT_SUPPRESSED_BLOCK,
            ),
        )
    heading_pos = match_content_start(closer_look_match)
    if not any(start <= heading_pos < end for start, end in blocks):
        return False
    efforts = set(copilot_v2_block_review_efforts(scan, blocks, cited, match_is_cited))
    if efforts != {"balanced"}:
        return False
    if _copilot_v2_findings_count(scan, cited, match_is_cited) != 0:
        return False
    if (
        COPILOT_PREVIOUSLY_MISSED.search(scan)
        or COPILOT_OPEN_ITEMS_HEADING.search(scan)
        or COPILOT_SUPPRESSED_BLOCK.search(scan)
    ):
        return False
    return True


def is_copilot_empty_balanced_closer_look(
    body: str, scan: str = None, cited: bytearray = None
) -> bool:
    """True when `body` is an empty Balanced 'Needs a closer look' Copilot review
    ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004), [ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318)).
    """
    if not body:
        return False
    if scan is None or cited is None:
        scan, cited = strip_cited_finding_vocab_with_mask(body)
    comment_spans = _find_html_comment_spans(scan, cited, match_is_cited)
    comment_span_starts = [s for s, _ in comment_spans]
    details_spans = _find_details_regions(
        scan, comment_spans, comment_span_starts, cited, match_is_cited
    )
    details_span_starts = [s for s, _ in details_spans]

    for m in COPILOT_CHANGES_RECOMMENDED_HEADER.finditer(scan):
        if not match_is_cited(cited, match_content_start(m), m.end()):
            return False

    for m in COPILOT_NEEDS_A_CLOSER_LOOK_HEADER.finditer(scan):
        if not match_is_cited(cited, match_content_start(m), m.end()):
            is_live = not (
                _position_in_spans(m.start(), comment_span_starts, comment_spans)
                or _position_in_spans(match_content_start(m), comment_span_starts, comment_spans)
                or _position_in_spans(m.start(), details_span_starts, details_spans)
                or _position_in_spans(match_content_start(m), details_span_starts, details_spans)
            )
            if is_live and _copilot_is_empty_balanced_closer_look(scan, cited, m):
                return True
            return False
    return False


def copilot_verdict(body: str, scan: str = None, cited: bytearray = None) -> str:
    """Classify a Copilot formal review body as 'not-clean', 'clean', or ''.

    Returns ``clean`` only when all three of the issue's conditions hold at
    once: the overview heading is affirmative, the body reports zero inline
    findings, and it carries no suppressed-findings block. Anything else that
    is recognisably a Copilot verdict returns ``not-clean``, and a body this
    function does not recognise returns ``''`` so the ordinary scans decide.

    A `Needs a closer look` heading is one exception to that "anything else
    is not-clean" rule ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004)): it returns ``''`` instead, but ONLY
    for the exact empty-Balanced shape `_copilot_is_empty_balanced_closer_
    look` checks for -- Copilot flagging a large or ambiguous diff for human
    judgment with zero findings of its own behind it. `Changes recommended`
    stays unconditionally ``not-clean`` regardless of effort or count, since
    it is always a genuine recommendation rather than a flag for review. This
    is a "no verdict" outcome, not "clean": it must never win a clean-review
    quorum, and it must never supersede a standing not-clean verdict from an
    earlier round by the same reviewer -- both already fall out of returning
    ``''`` here, since `classify_verdict`'s caller (`check_latest_verdict`)
    skips an item stating no verdict rather than treating it as clearing.

    The inline-finding count is read from EVERY uncited legacy
    `Comments generated: N` occurrence and every uncited `ccr-overview-v2`
    `**Findings:**` line ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899)), not just the first of either --
    a body reading "Comments generated: 0 ... Comments generated: 3"
    used to classify clean off the first match alone, a pre-existing gap
    of the same class this function's v2 handling was already fixed for.
    The two formats are also NOT mutually exclusive with each other:
    treating them as such was itself a fail-open defect, since a body
    carrying an uncited legacy `Comments generated: 0` phrase anywhere
    (even in plain prose quoting an earlier round) used to override a
    real nonzero v2 `**Findings:**` line and read as clean.

    Each PRESENT source -- one per uncited legacy occurrence, plus the v2
    multi-line scan's own combined result if any uncited `**Findings:**`
    line exists -- contributes its own count, or None if that particular
    occurrence does not parse (an over-long legacy digit run past
    COPILOT_COMMENT_COUNT's bound, or a v2 line in an unrecognised
    shape). A source that is simply absent (the field never appears)
    contributes nothing, so a body carrying only the legacy field behaves
    exactly as it did before v2 existed. All contributed sources are
    combined the same way the v2 multi-line scan combines several
    `**Findings:**` lines on its own: any nonzero count from any present
    source is decisive and wins (not-clean); failing that, any
    unparseable present source yields no verdict; zero only when every
    present source reads zero.

    Fails closed when no source is present at all. An affirmative
    heading with no count field states an approval this function cannot
    confirm is finding-free, so it yields no verdict rather than a clean
    one -- the same direction ``_is_bot_author`` and the quorum tag
    already take.
    """
    if not body:
        return ""
    if scan is None or cited is None:
        scan, cited = strip_cited_finding_vocab_with_mask(body)

    def _has_valid_match(pattern, text):
        """Return the first uncited match of `pattern`, or None.

        Checks citedness from `match_content_start(m)`, not `m.start()`
        ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twenty-fourth round): three of this
        helper's four callers below -- COPILOT_CHANGES_RECOMMENDED_HEADER,
        COPILOT_NEEDS_A_CLOSER_LOOK_HEADER, and COPILOT_FINDINGS_LINE --
        are line-anchored with a leading `(?:^|\n)`, which consumes the
        PRECEDING newline whenever the match isn't at the very start of
        the body -- and the citation mask never marks a newline offset as
        cited, by design. Checking from the raw `m.start()` then always
        found that uncited newline in range and reported the WHOLE match
        as uncited, even when the heading itself sat wholly inside a code
        span (a double-backtick-cited `### Changes recommended` on any
        line but the first). The fourth caller (COPILOT_SUPPRESSED_BLOCK)
        is not line-anchored, so `match_content_start` is a no-op for it
        -- see the function's own docstring for why it is always a safe
        drop-in for `m.start()`.
        """
        for m in pattern.finditer(text):
            if not match_is_cited(cited, match_content_start(m), m.end()):
                return m
        return None

    # The `cited` mask (fences/quotes/code-spans) is not the only citation
    # shape: an HTML comment is invisible to it too, exactly the gap the
    # v2 path was fixed for two rounds ago ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding,
    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, fourth round) -- `<!--\n-
    # **Comments generated:** 0\n-->` counted as a real zero, since only
    # `match_is_cited` was checked. Computed once, up front, and reused by
    # every scan below that needs it (the affirmative-heading scan and the
    # legacy `Comments generated:` scan further down -- previously a second,
    # separate `_find_html_comment_spans(scan)` call right before that loop)
    # via `_find_html_comment_spans`/`_position_in_spans` from
    # copilot_overview (the same linear, bisect-backed helpers the v2 path
    # already uses), rather than inventing a second HTML-comment detector.
    comment_spans = _find_html_comment_spans(scan, cited, match_is_cited)
    comment_span_starts = [s for s, _ in comment_spans]
    details_spans = _find_details_regions(
        scan, comment_spans, comment_span_starts, cited, match_is_cited
    )
    details_span_starts = [s for s, _ in details_spans]

    def _has_live_match(pattern, text):
        """Like `_has_valid_match`, but ALSO rejects a match whose own start
        falls inside an HTML comment ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, PR
        [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review) or an already-open `<details>` region
        (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, twelfth round): a commented-out
        `<!--\n### \U0001f7e2 Approval recommended\n-->` or a details-nested
        affirmative heading from a prior round quoted inside `<details>` used
        to satisfy the affirmative heading test while the legacy count loop
        accepted the `Comments generated: 0` inside that same details section.
        Reserved for the AFFIRMATIVE heading only: see the comment at its one
        call site for why the NEGATIVE heading deliberately keeps using the
        citation-only `_has_valid_match` instead.

        The citedness check itself is from `match_content_start(m)`, not
        `m.start()`, for the same reason `_has_valid_match` above now uses
        it: COPILOT_AFFIRMATIVE_HEADER is line-anchored, so `m.start()` on
        any match past the first line is the consumed newline, which the
        citation mask never marks cited -- a double-backtick-cited
        `### Approval recommended` on a non-first line used to read as
        live regardless of the quoting ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding,
        twenty-fourth round). The HTML-comment and details containment checks
        just below keep using the raw `m.start()`: comment and details spans
        are plain character ranges with no "always uncited at a newline" quirk,
        so a newline genuinely inside an open span is correctly found inside
        it either way, and there is no matching gap to close here.
        """
        for m in pattern.finditer(text):
            if match_is_cited(cited, match_content_start(m), m.end()):
                continue
            if _position_in_spans(m.start(), comment_span_starts, comment_spans):
                continue
            if _position_in_spans(
                m.start(), details_span_starts, details_spans
            ) or _position_in_spans(
                match_content_start(m), details_span_starts, details_spans
            ):
                continue
            return m
        return None

    # Checked first: a negative heading is a verdict on its own, and reading it
    # before the affirmative test means a body carrying both spellings (a
    # re-review quoting its own earlier round) cannot resolve to clean. This
    # also covers a v2 negative heading whose `**Findings:** None` line would
    # otherwise read as finding-free: the heading itself already decided.
    #
    # Deliberately still `_has_valid_match`, NOT the comment-aware
    # `_has_live_match` the affirmative heading uses just below ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899)
    # review finding): making the NEGATIVE heading comment-aware too would
    # let a commented-out `### Changes recommended` stop blocking, and this
    # function cannot tell that apart from a live blocking heading whose
    # `<!--`/`-->` delimiters themselves got mangled or partly stripped by
    # some upstream rendering step. The fail-closed choice is to keep
    # treating ANY occurrence of the negative heading -- comment-hidden or
    # not -- as blocking: at worst a truly stale, commented-out negative
    # heading costs a real clean round a wrongly-conservative "not-clean"
    # rather than the unsafe direction of a real blocking heading silently
    # stopping being read as blocking.
    #
    # `Changes recommended` is checked on its own first and always blocks:
    # unlike `Needs a closer look`, it states an actual recommendation, and
    # nothing about its own effort level or finding count changes that.
    if _has_valid_match(COPILOT_CHANGES_RECOMMENDED_HEADER, scan):
        return "not-clean"
    # `Needs a closer look` gets one narrow carve-out ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004)): an
    # empty BALANCED review under that heading is Copilot flagging the diff
    # for human judgment with no finding of its own, and reads as "no
    # verdict" rather than "not-clean" -- see
    # `_copilot_is_empty_balanced_closer_look`'s docstring for the exact,
    # conservative shape this requires.
    #
    # Still `_has_valid_match` to DECIDE whether to block at all -- ANY
    # occurrence, comment-hidden or not, keeps blocking by default, matching
    # the comment above. The carve-out itself is narrower still: it only
    # ever fires for THIS SAME match, and only when that match is also LIVE
    # (outside every HTML comment and `<details>` region) -- a
    # comment-hidden or details-nested "Needs a closer look" heading that
    # happens to look like the empty-Balanced shape still blocks, the same
    # way a comment-hidden `### \U0001f7e2 Approval recommended` still fails
    # to clear anything below.
    closer_look_match = _has_valid_match(COPILOT_NEEDS_A_CLOSER_LOOK_HEADER, scan)
    if closer_look_match is not None:
        closer_look_is_live = not (
            _position_in_spans(closer_look_match.start(), comment_span_starts, comment_spans)
            or _position_in_spans(
                match_content_start(closer_look_match), comment_span_starts, comment_spans
            )
            or _position_in_spans(closer_look_match.start(), details_span_starts, details_spans)
            or _position_in_spans(
                match_content_start(closer_look_match), details_span_starts, details_spans
            )
        )
        if closer_look_is_live and _copilot_is_empty_balanced_closer_look(
            scan, cited, closer_look_match
        ):
            return ""
        return "not-clean"
    if not _has_live_match(COPILOT_AFFIRMATIVE_HEADER, scan):
        return ""
    if _has_valid_match(COPILOT_SUPPRESSED_BLOCK, scan):
        return "not-clean"
    counts = []
    legacy_comment_spans = comment_spans
    legacy_comment_span_starts = comment_span_starts
    for gm in COPILOT_COMMENT_GENERATED.finditer(scan):
        if match_is_cited(cited, gm.start("label"), gm.end("label")):
            continue
        if _position_in_spans(
            gm.start("label"), legacy_comment_span_starts, legacy_comment_spans
        ):
            continue
        dm = COPILOT_COMMENT_COUNT.match(scan, gm.end())
        if dm is not None and not match_is_cited(cited, dm.start(), dm.end()):
            counts.append(int(dm.group(1)))
        else:
            # The phrase is present but no bounded 1-6 digit count follows
            # it immediately -- most likely an over-long digit run that
            # COPILOT_COMMENT_COUNT's lookaround refuses to match a
            # truncated head/tail of. Present but unparseable, not absent.
            counts.append(None)
    if _has_valid_match(COPILOT_FINDINGS_LINE, scan) is not None:
        counts.append(_copilot_v2_findings_count(scan, cited, match_is_cited))
    counts.extend(_copilot_open_issue_counts(
        scan, cited, comment_spans, comment_span_starts,
        details_spans, details_span_starts,
    ))
    if not counts:
        return ""
    if any(c is not None and c != 0 for c in counts):
        return "not-clean"
    if any(c is None for c in counts):
        return ""
    return "clean"


# A line-opening `<!--` (up to three spaces of indent) starts a CommonMark
# type-2 HTML block, so when unterminated it hides the rest of the body.
_LINE_OPENING_COMMENT = re.compile(r"^[ ]{0,3}<!--", re.MULTILINE)
# Where an inline comment's paragraph ends: a blank line (CRLF included), or
# a line-opening `<!--`, since an HTML block interrupts a paragraph.
_PARAGRAPH_END = re.compile(r"\n[ \t\r]*\n|\n[ ]{0,3}<!--")


def _opens_line(text: str, start: int) -> bool:
    """True when the `<!--` at *start* has only 0-3 spaces before it on its line."""
    j = start
    while j > 0 and start - j < 3 and text[j - 1] == " ":
        j -= 1
    return j == 0 or text[j - 1] == "\n"


def _blank_html_comments(text: str) -> str:
    """Blank HTML comment interiors in *text*, preserving every offset.

    A line-opening comment (an HTML block) is blanked to its `-->`, or to the
    end of the body when it has none. A mid-line comment is inline HTML,
    which cannot cross a blank line or the start of an HTML block (see
    _PARAGRAPH_END), so a mid-line `<!--` whose nearest `-->`
    lies past the end of its paragraph renders as literal text and hides
    nothing -- otherwise a stray `<!--` in prose would pair with the trailing
    `<!-- review-data ... -->` most review bodies carry and blank the visible
    verdict between them. `<!-->` and `<!--->` close themselves.

    Callers pass the citation-masked scan, so a `-->` inside a cited code
    span is invisible here and the comment reads as unterminated; that only
    ever blanks more, which errs toward not-clean. Likewise a line-opening
    `<!--` inside a fenced block, or a second `<!--` after a closed
    line-opening comment on the same line, is treated as a comment.

    A linear scan rather than one regex: a lazy `<!--.*?-->` rescans to the
    end of the body for every stray `<!--`, which measured 18 s on 20,000 of
    them. The next `-->` and the next blank line only move forward, so each
    is cached and re-searched only once passed.
    """
    out = []
    pos = 0
    search = 0
    close = -2  # next `-->` at or after the current opener; -1 = none left
    para_end = -1  # end of the current opener's paragraph
    while True:
        start = text.find("<!--", search)
        if start < 0:
            break
        if close != -1 and close < start + 2:
            close = text.find("-->", start + 2)
        opens_line = _opens_line(text, start)
        if close < 0:
            if not opens_line:
                # Only a later line-opening comment can still hide anything.
                opener = _LINE_OPENING_COMMENT.search(text, start)
                if opener is None:
                    break
                start = opener.end() - 4
            out.append(text[pos:start + 4])
            out.append(" " * (len(text) - start - 4))
            return "".join(out)
        if not opens_line:
            if para_end < start:
                gap = _PARAGRAPH_END.search(text, start)
                para_end = gap.start() if gap else len(text)
            if close > para_end:
                search = start + 4
                continue
        if close < start + 4:
            out.append(text[pos:close + 3])
        else:
            out.append(text[pos:start + 4])
            out.append(" " * (close - start - 4))
            out.append("-->")
        pos = search = close + 3
    out.append(text[pos:])
    return "".join(out)


def classify_verdict(body: str, state: str = "", author: str = "") -> str:
    """The verdict of one automated review item, as ``_stated_verdict`` reads it.

    One reading is withheld: a clean one beside a ``review-data`` payload that
    does not say clean, such as ``SKIPPED``, or one lost in an unclosed code
    fence. That review is ``unreadable`` (ai-config#4426).
    """
    verdict = _stated_verdict(body, state, author)
    if verdict == "clean" and payload_withholds_clean(body):
        return "unreadable"
    return verdict


def _stated_verdict(body: str, state: str = "", author: str = "") -> str:
    """Classify one automated review item as 'not-clean', 'clean', or '' (none).

    Returns '' when the item states no verdict at all. That case is the whole
    point of the function: a long, evidence-dense comment that never concludes
    is NOT an approval, and must not supersede an earlier verdict. Its very
    thoroughness is what makes it read as a sign-off.

    For a body without a well-formed ``review-data`` payload, a not-clean
    signal wins over a clean one within that body, matching fully-clean.md's
    rule that when a verdict line and the findings beneath it disagree, the
    findings win. A well-formed payload is the exception described below: it
    decides on its own and the prose is not consulted.

    A Copilot heading verdict is read by ``copilot_verdict`` (ai-config#3066):
    its blocking form returns before the prose scans, and its clean form only
    after the not-clean scan has run, so an affirmative heading never
    outranks a finding stated in the same body.

    Cited finding vocabulary is blanked first (see strip_cited_finding_vocab),
    so a clean verdict that merely quotes "Needs more work" is not misread as
    stating it -- the #1202 false positive, one surface over.

    A well-formed ``review-data`` payload -- one carrying a ``schema_version``
    key, the contract's own version marker -- decides directly whenever
    ``payload_is_blocking`` or ``payload_is_clean`` applies to it, and the
    prose scan below never runs for that comment (ai-config#3054); a payload
    that is neither (a clean verdict with the ``findings`` key missing, say)
    still falls to the prose scan. Three measured
    false positives (d-morrison/rme#1128, #1130, #1132) and a fourth on the
    gha side (Lacaedemon/sparta#1547) each carried a payload of
    ``"verdict": "CLEAN", "findings": []`` that flatly contradicted a phrase
    the scan below matched anyway -- a retrospective "blocking issues ...
    addresses all of them", a negated "don't block merge", a heading whose own
    parenthetical says "(all clean)". The payload is the reviewer's own
    machine-readable verdict; letting a retrospective or negated prose match
    override it is backwards.  ``NOT_CLEAN`` always wins this way.  ``CLEAN``
    only wins when ``findings`` is present, a list, and empty -- a CLEAN label
    next to a non-empty or malformed ``findings`` field is self-contradicting,
    so it is NOT trusted here and falls through to ``payload_is_blocking``
    immediately below, which already treats a non-empty/malformed
    ``findings`` field as blocking regardless of the stated verdict.
    """
    if state in ("CHANGES_REQUESTED", "REJECTED"):
        return "not-clean"

    structured = extract_structured_review(body)
    if isinstance(structured, dict) and "schema_version" in structured:
        # Reuse the SAME helpers `payload_is_blocking`/`payload_is_clean`
        # already use a few lines below (and that `pre-push-review.py` and
        # the pre-push hook also share) rather than re-deriving a narrower
        # literal "CLEAN"/"NOT_CLEAN" string check here. A hand-rolled
        # comparison silently missed the CLEAN_VERDICTS/NOT_CLEAN_VERDICTS
        # synonyms (`READY_FOR_MERGE`, `APPROVED`, `NEEDS_WORK`, `BLOCKED`,
        # ...) that this same file already treats as equivalent everywhere
        # else, leaving exactly the false-positive class this fast path
        # exists to close only half-closed for a reviewer that spells its
        # verdict any other accepted way (review finding, PR #3359).
        if payload_is_blocking(structured):
            return "not-clean"
        if payload_is_clean(structured):
            return "clean"

    if payload_is_blocking(structured):
        return "not-clean"

    scan, cited = strip_cited_finding_vocab_with_mask(body)

    # Copilot's heading verdict, read in two halves around the prose scans
    # below rather than in one place. The blocking half returns immediately,
    # because a Copilot not-clean must not be reachable past any later guard.
    # The clean half waits until the not-clean scan has had its chance, so a
    # finding stated in the body's prose still wins over an affirmative
    # heading, exactly as fully-clean.md's "findings win" rule requires.
    is_copilot = _reviewer_identity(body, author) == "Copilot"
    copilot = copilot_verdict(body, scan, cited) if is_copilot else ""
    if copilot == "not-clean":
        return "not-clean"

    for pat in VERDICT_NOT_CLEAN_PATTERNS:
        for match in re.finditer(pat, scan, re.IGNORECASE | re.MULTILINE):
            if match_is_cited(cited, match.start(), match.end()):
                # Wholly inside a 2+ backtick code span: the reviewer quoted
                # this phrase, they did not state it (ai-config#2449).
                continue
            if pat in BARE_NOT_CLEAN_PATTERNS:
                if not _is_marked_or_in_verdict_section(scan, match.start()):
                    continue
            if _is_negated_mention(scan, match):
                if not _is_negated_resolution(scan, match):
                    continue
            if pat == _BARE_REJECTION:
                if _is_resolved_blocking_mention(scan, match, cited, body):
                    continue
                if _is_exempt_findings_heading(scan, match.start(), match.end()):
                    continue
            if pat == r"\bNeeds\s+(?:(?!no\b|nothing\b|none\b)\w+\s+){0,3}work\b":
                if _negation_clears(NOT_CLEAN_NEGATION_SUFFIX, scan, match.end()):
                    continue
            return "not-clean"

    if copilot == "clean":
        return "clean"

    # Text inside an HTML comment is hidden from the rendered review, so it
    # is not a stated verdict: a commented-out `<!-- Verdict: Ready for
    # merge -->` must not clear a PR (ai-config#3685). Blanked for the CLEAN
    # scan only, preserving offsets, so a not-clean phrase hidden in a
    # comment still blocks above -- the fail-closed direction. A line-opening
    # unterminated `<!--` hides the rest of the body when rendered, so it
    # runs to the end here too; a mid-line one hides nothing.
    clean_scan = _blank_html_comments(scan)

    for pat in VERDICT_CLEAN_PATTERNS:
        for match in re.finditer(pat, clean_scan, re.IGNORECASE | re.MULTILINE):
            # `match_content_start`, not `match.start()`: the "No issues
            # found." pattern above is `^[ \t]*...` under MULTILINE, so a
            # match with real leading indentation checks citedness from
            # that indentation rather than from the line's actual content
            # -- a `  ``No issues found. ...`` ` line (two literal
            # indentation spaces the citation does not cover, then the
            # rest wholly inside a double-backtick span) used to read as
            # uncited on the strength of those two uncited spaces alone
            # ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twenty-fourth round, generalising
            # the same fix already applied to COPILOT_FINDINGS_LINE).
            # `match_content_start` is a no-op for this loop's other,
            # unanchored patterns.
            if match_is_cited(cited, match_content_start(match), match.end()):
                continue
            # Position and negation are about how the phrase is INTRODUCED, so
            # they apply only to a bare phrase -- a `Verdict:` label is itself
            # the marking, and it already excludes a preceding negation by
            # adjacency.
            if pat in BARE_CLEAN_PATTERNS:
                if not _is_marked_pattern(scan, match.start()):
                    continue
                prefix = scan[max(0, match.start() - 40):match.start()]
                if CLEAN_NEGATION_PREFIX.search(prefix):
                    continue
            # A trailing qualifier is about what FOLLOWS, and nothing about a
            # label stops one: `Verdict: Ready, but two items remain` reads as
            # clean to any prefix-anchored check. So this guard applies to every
            # clean pattern. It was scoped to the bare ones on the reasoning
            # that adjacency after the label "already binds it" -- which is true
            # of what precedes the phrase and says nothing about what follows.
            if CLEAN_QUALIFIER.search(_sentence_remainder(scan, match.end())):
                continue
            return "clean"

    # A relayed cross-model verdict quotes the reviewer's bare verdict line
    # ("> **CLEAN**"), which no pattern above reads (ai-config#5848). Read only
    # after the not-clean scan, so a finding anywhere in the relay still wins.
    if _relayed_reviewer_identity(body) and _RELAY_CLEAN_LINE_RE.search(body):
        return "clean"

    # Checked AFTER the prose scans above, deliberately: a reviewer that states
    # findings in prose and then labels its payload clean is contradicting
    # itself, and prose wins that contradiction (#2736 review round 2).
    if payload_is_clean(structured):
        return "clean"

    # A review from a known agent whose format the classifier cannot read is
    # the dangerous third state (#1524): it is NOT "no review" (which triggers
    # self-review fallback and wastes a round), and it is NOT "no verdict"
    # (which is correctly skipped).  Report it as its own state so callers can
    # distinguish it from both.
    #
    # Only fire when no pattern matched at all -- if a not-clean or clean
    # pattern matched (even if later retracted by a negation/qualifier guard),
    # the body is readable and should return "" rather than "unreadable".
    if _detect_review_agent(body):
        # The clean half reads `clean_scan`, as the clean loop does, so a
        # verdict stated only inside an HTML comment reports "unreadable"
        # rather than "" (#3685 review finding).
        has_any_pattern_match = bool(
            re.search("|".join(VERDICT_NOT_CLEAN_PATTERNS),
                      scan, re.IGNORECASE | re.MULTILINE)
            or re.search("|".join(VERDICT_CLEAN_PATTERNS),
                         clean_scan, re.IGNORECASE | re.MULTILINE)
        )
        if not has_any_pattern_match:
            return "unreadable"

    return ""





_FINDINGS_TRAILER_SUFFIX = re.compile(
    r"^\s*(?:"
    r"(?:[*_:.\-]+\s*)?"
    + _SAFE_NEGATION
    + r"|"
    r"(?:[:.\-(]+\s*)?(?:non-blocking\b"
    + _CONTRAST_GUARD
    + r"|"
    + _RISKY_NEGATION
    + r"))",
    re.IGNORECASE,
)


# Where a section ends: the next `#` heading. A section opened by a bold line
# (`**Nits**`) also ends at the next bold line that stands alone, except a
# label for one part of a finding (`**Location:**`). An item under any other
# bold sub-heading of such a section is not seen. Lines that only give
# the review's outcome or commit are dropped from the end of a section, where
# no finding can follow them. A label line with any other text on it stays,
# since that text may be the finding.
_BARE_OUTCOME = r"(?:ready\s+(?:for|to)\s+merge|clean|approved|lgtm)"
_BARE_ALL_CLEAR = re.compile(
    r"(?i)[*_]*(?:none|0|n/a|no\s+(?:new\s+)?(?:issues|findings)(?:\s+found)?)[.*_]*")
_REVIEW_LABEL_LINE = re.compile(
    r"(?im)^[ \t]*(?:"
    r"\*\*(?:Overall[ \t]+)?Verdict\b[ \t:*]*(?:" + _BARE_OUTCOME + r")?"
    r"|\*\*Reviewed[ \t]+commit\b[ \t:*`]*(?:[0-9a-f]{7,40})?"
    r"|\*\*Stopping[ \t]+Point\b[ \t:*]*(?:clean[ \t]+stopping[ \t]+point(?:[ \t]+reached)?)?"
    r"|[-*][ \t]+[*_]{0,2}" + _BARE_OUTCOME +
    r")[ \t.*_`]*\r?$"
)
_SECTION_END = re.compile(r"(?m)^ {0,3}#{1,6}\s")
_FINDING_PART_LABEL = r"(?:location|files?|lines?|severity|problem|impact|(?:suggested\s+)?fix)"
_BOLD_SECTION_END = re.compile(
    r"(?im)^(?: {0,3}#{1,6}\s|[ \t]*\*\*(?!" + _FINDING_PART_LABEL
    + r"[ \t]*:?\*\*)[^*\n]+\*\*:?[ \t]*\r?$)")


def _findings_section_resolves_empty(
    scan_body: str, match_end: int, cited: bytearray, bold_heading: bool = False
) -> bool:
    """True when the findings section (on the lines after the heading containing *match_end*) opens with a
    whole-line no-findings statement and carries no finding-shaped content
    after it.

    Text after ``Findings`` on the matched heading line is still part of the
    heading, not the section body, so scanning starts on the following line
    (ai-config#2459). The section runs from there to the next heading or end
    of body. The FIRST non-empty line must match the
    _FINDINGS_TRAILER_SUFFIX allowlist -- the same trigger the old 60-char
    suffix shortcut keyed on, made line-anchored -- and everything after it
    must clear the item veto. The allowlist match is tried on that line
    joined to the rest of its paragraph (cut by _negation_clears()), so the
    #2359 contrast guard sees a hard-wrapped contrast in the line's own
    sentence or opening the next one.

    A resolving line reached only AFTER other content (verification prose,
    alert blocks, items) never exempts: an untagged prose finding is
    lexically indistinguishable from verification prose, and swallowing a
    finding is the dangerous direction, so that shape is a deliberate
    safe-direction re-flag (ai-config#2370's free-prose remainder). The
    mirror direction shares the residual: untagged PLAIN PROSE after a
    resolving first line is also indistinguishable and is not vetoed --
    including finding prose packed onto the SAME physical line as the
    resolving word, whether in the body or in a heading trailer, unless
    it carries a #2359 contrast or one of the _DEFECT_CLAUSE predicates
    (ai-config#5389).

    No wider than the shortcut except one vetted way, still gated by the
    item veto: no 60-char cap on where the resolving line starts. The
    first line is tested UNSTRIPPED against the allowlist, whose own
    prefix classes already accept the bullet markers the shortcut
    accepted (`- None.`, `* None.`, `- No new issues.`) and reject the
    ones it rejected (`* No new issues.`, `1. None.`) -- exact vocabulary
    parity by reuse rather than by a re-derived strip.
    """
    heading_line_end = scan_body.find("\n", match_end)
    if heading_line_end == -1:
        heading_line_end = len(scan_body)
    # Any trailing text on the heading line is CONTENT -- the section's
    # first line, tested like any other (#2499 option (a), adopted on the
    # sixth #2488 review round). Five rounds of classifying trailers as
    # decoration each enumerated a finite set (finding signals, then
    # separators, then decoration lead-words, then signal vocabulary) and
    # each enumeration left a swallow bypass; promoting the whole trailer
    # closes the class. A resolving phrase after a leading separator
    # ("## Findings: none") still exempts; a decorative suffix
    # ("## Findings on the diff content") now re-flags, the recoverable
    # direction -- reviewer-side heading style is the systemic fix.
    trailing = scan_body[match_end:heading_line_end].strip()
    lead: list[str] = []
    content = trailing.lstrip(":(-\u2013\u2014 \t").strip()
    if content:
        lead = [content]
    if heading_line_end == len(scan_body) and not _BARE_ALL_CLEAR.fullmatch(content):
        # Nothing follows the heading, so the text on it is all there is.
        return False
    section_start = heading_line_end + 1
    section = scan_body[section_start:]
    if not bold_heading:
        next_heading = _SECTION_END.search(section)
    else:
        # The section's own first line may be bold (`**None.**`), so a bold
        # line ends the section only after that line.
        opening = re.match(r"\s*[^\n]*\n?", section)
        next_heading = _BOLD_SECTION_END.search(section, opening.end() if opening else 0)
    if next_heading:
        # A subheading's text is still part of the section: "None.", then
        # "#### Details" and "The lexer is broken." (ai-config#5389). A bare
        # list item there is no finding, since the verdict often sits there.
        cut = section_start + next_heading.start()
        limit = min(len(scan_body), cut + NEGATION_SUFFIX_CAP)
        end = _section_end(
            scan_body, match_end, limit,
            _enclosing_heading_level(scan_body, match_end))
        # A bold label's caller has read its subheadings in _negation_clears().
        # A section that runs past *limit* was not read to its end.
        if not bold_heading and end > cut and (
                end == limit < len(scan_body)
                or _NEXT_PARAGRAPH_CONTRAST.match(scan_body, cut, end)
                or _objects_later(scan_body, cut, end)):
            return False
        section = section[:next_heading.start()]
    # A code span or quote is blanked in the scan text, so "- Clean `x leaks`"
    # looks like a bare label. *cited* marks such text, and a line holding any
    # stays, except a reviewed-commit line, whose hash is usually a code span.
    kept = section.splitlines(keepends=True)
    end = section_start + len(section)
    while kept:
        line = kept[-1].rstrip("\r\n")
        start = end - len(kept[-1])
        if line.strip() not in ("", "---") and not (
                _REVIEW_LABEL_LINE.match(line)
                and (1 not in cited[start:end]
                     or line.lstrip().lower().startswith("**reviewed"))):
            break
        kept.pop()
        end = start
    section = "".join(kept)
    lines = lead + [ln for ln in section.splitlines() if ln.strip()]
    if not lines:
        return False
    # The first line is tested together with the rest of its paragraph, so
    # the #2359 contrast guard sees a hard-wrapped "No issues\nHowever, X".
    if lead:
        after_first = section
    else:
        raw_lines = section.splitlines(keepends=True)
        first = next(i for i, ln in enumerate(raw_lines) if ln.strip())
        after_first = "".join(raw_lines[first + 1:])
    if not _negation_clears(
            _FINDINGS_TRAILER_SUFFIX, lines[0] + "\n" + after_first, 0):
        return False
    return not _SECTION_FINDING_ITEM.search("\n".join(lines[1:]))


# Text a review workflow adds around the reviewer's words, or that states the
# outcome without a reason for it. Only the fixed part is matched, so a reason
# on the same line stays. A stopping-point note runs to the end of its
# paragraph, since it may be hard-wrapped.
_REVIEW_FRAME = re.compile(
    r"(?im)^.*\[View\s+run\]\(.*$"
    r"|^[_* \t]*(?:posted|generated)\s+by\b.*$"
    r"|\bstopping\s+point\b.*(?:\n[ \t]*[^\s].*)*"
    r"|^[>#*_ \t-]*(?:overall\s+)?verdict\b"
    r"|\bready\s+(?:for|to)\s+merge\b|\b(?:not[_ -])?clean\b"
    r"|\bapproved?\b|\blgtm\b"
    r"|\b(?:reviewed\s+)?(?:commit|head)\b(?:\s+sha\b)?[\s:*_`-]{0,8}[0-9a-f]{7,40}\b"
)
_REVIEW_CONTENT_HEADING = re.compile(r"(?im)^[ \t]*#{1,6}\s+(?:\S+\s+)?(?:Summary|Findings?)\b")
_HARNESS_RUN_LINK = re.compile(r"(?i)\[View\s+run\]\(")
_STUB_REVIEW_WORDS = 6


def _is_bare_verdict_stub(body: str) -> bool:
    """True when a review states an outcome and nothing it rests on.

    A harness that posts only the reviewer's last message can drop the review
    and keep "### Verdict / Ready for merge" (ai-config#3495). The harness
    links its run, so a short comment with no "View run" link is a person's
    or an agent's own statement and is left alone. A stub also has no
    `review-data` payload and no Summary or Findings heading, and fewer than
    `_STUB_REVIEW_WORDS` words are left once the frame text is set aside. A
    real review that short ("The fix is correct.") is not counted either, so
    another review is asked for.
    """
    if not _HARNESS_RUN_LINK.search(body) or extract_structured_review(body):
        return False
    shown = _blank_html_comments(body)
    if _REVIEW_CONTENT_HEADING.search(shown):
        return False
    left = _REVIEW_FRAME.sub(" ", shown)
    return len(re.findall(r"[^\W\d_]{2,}", left)) < _STUB_REVIEW_WORDS


def _unresolved_finding_pattern(body: str) -> Optional[str]:
    """Return the first unmatched finding pattern in *body*, or None.

    Same scan criterion 3 uses on HEAD items. A ``## Nits`` heading with
    real items is a finding even when ``classify_verdict`` returns clean
    because the same body also says Ready for merge (#2274).

    A well-formed ``review-data`` payload (``schema_version`` present) with
    an exact ``CLEAN`` verdict and a confirmed-empty ``findings`` list is
    trusted directly, and the ``FINDING_PATTERNS`` prose scan below never
    runs for that comment (ai-config#3054) -- the same payload-first rule
    ``classify_verdict`` applies for criterion 4. This DELIBERATELY
    supersedes the #2945 "findings win over a same-comment CLEAN payload"
    stance for the exact case that rule covered (a resolution log under a
    bare ``### Findings`` heading): the issue thread that requested this
    change names #2945 as one of the false positives the new rule is meant
    to subsume, alongside #3307, #2452, #1690 and #2523.
    """
    structured = extract_structured_review(body)
    findings = payload_findings(structured)
    if findings:
        first = findings[0]
        if isinstance(first, dict):
            where = str(first.get("file") or "unknown")
            what = str(first.get("message") or first.get("summary") or "")
            return f"structured finding in {where}: {what}"
        return "structured finding"
    if payload_findings_malformed(structured):
        # Checked BEFORE the verdict branch, for the reason
        # `pre-push-review.py`'s `_structured_contradiction` states: a malformed
        # field folds to `[]`, so the verdict branch would print the payload's
        # own `CLEAN` string as the reason it blocked -- self-contradictory, and
        # reading as a parser bug to whoever has to disposition it.
        return (
            "structured payload has a `findings` field that is present but is "
            f"not a list ({type(structured.get('findings')).__name__})"
        )
    if payload_is_blocking(structured):
        return f"structured blocking verdict ({normalize_verdict(structured.get('verdict'))})"
    if (
        isinstance(structured, dict)
        and "schema_version" in structured
        and payload_is_clean(structured)
    ):
        # `payload_is_clean`, not a literal `verdict == "CLEAN"` string
        # check: the latter silently missed the `CLEAN_VERDICTS` synonyms
        # (`READY_FOR_MERGE`, `APPROVED`, `APPROVE`) this same file already
        # treats as clean everywhere else (review finding, PR #3359).
        # `findings` is confirmed empty and well-formed by the two checks
        # above (a non-empty or malformed list already returned above), so
        # this is exactly the well-formed CLEAN payload #3054 asks to trust.
        return None

    scan_body, cited = strip_cited_finding_vocab_with_mask(body)
    for pat in FINDING_PATTERNS:
        for match in re.finditer(pat, scan_body, re.IGNORECASE | re.MULTILINE):
            # `match_content_start`, not `match.start()` ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review
            # finding, twenty-fourth round): two entries in this list --
            # `(?:^|\n)[ \t]*\*\*Nits?\*\*` and
            # `(?:^|\n)[ \t]*\*\*Non-blocking\*\*` -- are line-anchored the
            # same way COPILOT_FINDINGS_LINE is, so a match on any line but
            # the first consumes the preceding newline into `match.start()`,
            # and the citation mask never marks a newline offset as cited.
            # A double-backtick-cited `**Nits**` heading on a non-first
            # line used to read as a live, uncited finding regardless of
            # the quoting. `match_content_start` is a no-op for every
            # other, unanchored pattern in this list.
            if match_is_cited(cited, match_content_start(match), match.end()):
                continue
            if pat in BARE_NOT_CLEAN_PATTERNS:
                if not _is_marked_or_in_verdict_section(scan_body, match.start()):
                    continue
            if _is_negated_mention(scan_body, match):
                if not _is_negated_resolution(scan_body, match):
                    continue
            if pat == _BARE_REJECTION:
                if _is_resolved_blocking_mention(scan_body, match, cited, body):
                    continue
                if _is_exempt_findings_heading(scan_body, match.start(), match.end()):
                    continue
            if pat == _FINDINGS_HEADING_PATTERN:
                # The section-resolution check REPLACES the negation-suffix
                # shortcut for this heading: the shortcut read "No new
                # issues." directly under the heading as resolving the whole
                # section, even when finding items followed it (ai-config
                # #2370's review of this very fix). The replacement keeps
                # the shortcut's first-line trigger and adds the item veto
                # over the rest of the section.
                if _is_exempt_findings_heading(scan_body, match.start(), match.end()):
                    continue
                if _findings_section_resolves_empty(scan_body, match.end(), cited):
                    continue
            elif pat in FINDING_HEADING_PATTERNS:
                if _is_exempt_findings_heading(scan_body, match.start(), match.end()):
                    continue
                if _is_relay_no_action_section(body, scan_body, match):
                    continue
                if pat == r"\bNeeds\s+(?:(?!no\b|nothing\b|none\b)\w+\s+){0,3}work\b":
                    if _negation_clears(
                            NOT_CLEAN_NEGATION_SUFFIX, scan_body, match.end()):
                        continue
                elif (_negation_clears(
                          FINDING_HEADING_NEGATION_SUFFIX, scan_body, match.end())
                      and _findings_section_resolves_empty(
                          scan_body, match.end(), cited,
                          bold_heading="*" in match.group(0))):
                    # Both must hold: the suffix alone read "No new issues."
                    # as clearing a section that then lists one
                    # (ai-config#2417).
                    continue
            return pat
    return None


_LEDGER_HOLD_PHRASE = re.compile(
    r"(?i)\bblocked on review of\b|\bdo not merge\b")
_LEDGER_TABLE_ROW = re.compile(r"(?im)^\|.*\bDisposition\b.*\|\s*$")
_CLAIM_TTL = timedelta(hours=2)


def _is_expired_driver_ledger(
    body: str,
    author: str,
    when: str,
    last_seen_by_author: Dict[str, str],
    now: Optional[datetime] = None,
) -> bool:
    """True for a dead driving session's status ledger, never for a review.

    A pre-#2448 driver-session disposition comment ("Do not merge. Blocked
    on review of <sha>" plus a Disposition table) posted under an
    exclusive-login bot stands as that reviewer's latest not-clean verdict
    forever, because only the same login can supersede it and the session
    behind it is gone -- the undischargeable state ai-config#2482 records,
    which blocked #2341 outright. Per #2430's fail-open analysis, the gate
    is a POSITIVE signature of the ledger class, all parts required:

      1. an EXCLUSIVE_BOT_IDENTITY author (a driving session's own login;
         shared logins never qualify),
      2. a markdown table with a Disposition column (the ARD ledger shape),
      3. a hold phrase ("Blocked on review of" / "Do not merge"),
      4. and the login's claim has EXPIRED per claim-pr's 2-hour rule:
         no item from that login on the thread within the last 2 hours.

    A real review carries none of 2-3, and a LIVE driving session fails 4,
    so anything short of the full signature stays a verdict -- admitting a
    comment is the recoverable direction, dropping one is not.

    Accepted residual: Cursor's driving persona and its Bugbot reviewer
    share one login, so a genuine review that VERBATIM restates a ledger
    (Disposition table plus hold phrase) from a session idle >2h would be
    excluded too. No such review has been observed -- the shapes differ
    by construction -- so the residual is carried as documented risk
    rather than mitigated. (The caller's commit-activity fold addresses
    the separate problem of an ACTIVE driver appearing idle; it cannot
    help here, since a reviewer never pushes.)
    """
    login = str(author or "").lower()
    if login not in EXCLUSIVE_BOT_IDENTITY:
        return False
    if not _LEDGER_TABLE_ROW.search(body or ""):
        return False
    if not _LEDGER_HOLD_PHRASE.search(body or ""):
        return False
    last = last_seen_by_author.get(login, when)
    try:
        last_dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
        if last_dt.tzinfo is None:
            # A parseable but zone-naive timestamp would raise TypeError
            # against the aware `now`; read it as UTC instead of crashing.
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        now = now or datetime.now(timezone.utc)
        return (now - last_dt) > _CLAIM_TTL
    except (ValueError, TypeError):
        # An unreadable timestamp fails toward keeping the verdict.
        return False


def _has_live_inline_bot_item(review_comments, login, head_oid):
    """True when review_comments (in the REST pulls/{n}/comments shape) has one
    authored by login and tied to the current head commit.
    """
    if not head_oid or not review_comments or not login:
        return False
    target_norm = EXCLUSIVE_BOT_IDENTITY.get(
        login.lower(), login.lower().replace("[bot]", "")
    )
    if target_norm.lower() in ("copilot", "copilot-pull-request-reviewer"):
        target_norm = "Copilot"
    for c in review_comments:
        c_login = ""
        commit_id = ""
        original_commit_id = ""
        if isinstance(c, dict):
            user = c.get("author") or c.get("user") or {}
            c_login = user.get("login") or ""
            commit_id = c.get("commit_id") or ""
            original_commit_id = c.get("original_commit_id") or ""
        else:
            c_login = getattr(c, "author_login", "")
            commit_id = getattr(c, "commit_id", "")
            original_commit_id = getattr(c, "original_commit_id", "")
        c_norm = EXCLUSIVE_BOT_IDENTITY.get(
            c_login.lower(), c_login.lower().replace("[bot]", "")
        )
        if c_norm.lower() in ("copilot", "copilot-pull-request-reviewer"):
            c_norm = "Copilot"
        if c_norm != target_norm:
            continue
        # REST moves `commit_id` forward to every later head on which the
        # commented line still exists, so a resolved comment from an earlier
        # round reads as posted on HEAD and blocks the clear forever
        # (ai-config#6283). `original_commit_id` is the commit the comment was
        # made on: use it when present, and `commit_id` only when it is not.
        # An unresolved older thread is still caught by the thread check.
        posted_on = original_commit_id or commit_id
        if not posted_on:
            continue
        if posted_on == head_oid or (
            len(posted_on) >= 7 and head_oid.startswith(posted_on[:7])
        ):
            return True
    return False


def _names_head(oid: str, body: str, head_oid: str) -> bool:
    """True when a review item's commit oid or body names the live head."""
    if not head_oid or len(head_oid) < 7:
        return False
    if oid and len(oid) >= 7 and head_oid.lower().startswith(oid.lower()):
        return True
    return head_oid[:7].lower() in (body or "").lower()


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


# A rebuttal record for one relayed reviewer's findings (ai-config#6046):
# an agent-disclosed comment whose first line is exactly
# "Rebuttals for model `<model>` on head <sha>:", with the disclosure footer
# at the end. It is the agent's answer to that reviewer, never a verdict, so
# it leaves the verdict scan. The header starts at the very first character
# (no leading blank line) and ends that line; the model is in backticks and
# the sha is bare, as fully-clean.md writes it. The wording, case and single
# spaces are literal (ai-config#6049); only the model id may have capitals.
_RELAY_REBUTTAL_HEADER_RE = re.compile(
    r"\ARebuttals for model `([A-Za-z0-9][\w.:/-]*)` "
    r"on head ([0-9a-f]{7,40}):[ \t]*(?:\r?\n|\Z)"
)
# Free-tier suffixes name the same model as their base id.
_FREE_MODEL_SUFFIX_RE = re.compile(r"[-:]free\Z", re.IGNORECASE)


def relay_rebuttal_record(body: str) -> Optional[Tuple[str, str]]:
    """``(relay identity, sha)`` for a rebuttal record, else None.

    Needs the fixed header as the first line, the disclosure footer at the
    end (``_AGENT_REPLY_FOOTER_RE`` is anchored at ``\\Z``), and at least one
    disposition line (``_REPLY_DISPOSITION_LINE_RE``) whose disposition is a
    rebuttal, so an empty record releases nothing. The checker cannot tell
    whether every finding has a line; fully-clean.md leaves that to the
    author.
    """
    if not body or not _AGENT_REPLY_FOOTER_RE.search(body):
        return None
    m = _RELAY_REBUTTAL_HEADER_RE.match(body)
    if not m:
        return None
    rebuts = False
    for line in body[m.end():].splitlines():
        d = _REPLY_DISPOSITION_LINE_RE.match(line)
        word = (d.group("word") or d.group("verb") or "").lower() if d else ""
        if word.startswith("rebut"):
            rebuts = True
            break
    if not rebuts:
        return None
    return RELAY_IDENTITY_PREFIX + m.group(1).lower(), m.group(2).lower()


def _relay_model_key(identity: str) -> str:
    """The model a relay identity names, with a free-tier suffix removed."""
    return _FREE_MODEL_SUFFIX_RE.sub("", identity[len(RELAY_IDENTITY_PREFIX):].lower())


# A review loop that finds one more member of an open-ended family each round
# never ends, and every round of it looks like progress (ai-config#3285). The
# rule asks for a decision card before the third round.
NOT_CLEAN_ROUNDS = 3


def rounds_note(commits: Set[str]) -> List[str]:
    """The note for a PR whose reviews refused NOT_CLEAN_ROUNDS commits or more."""
    if len(commits) < NOT_CLEAN_ROUNDS:
        return []
    return [f"NOTE: reviews refused {len(commits)} commits of this PR ({', '.join(sorted(commits))}). "
            "Before another fix, compare their findings. If each round found a new member of one open-ended "
            "family, stop patching: accept one exact form, move the check, or file what is left, and post the "
            "user a decision card (shared/workflow/avoid-rabbit-holes.md, ai-config#3285)"]


def check_latest_verdict(
    all_items: List[Tuple[Any, ...]],
    approved_authors: Optional[Set[str]] = None,
    commit_activity: Optional[Dict[str, str]] = None,
    head_oid: str = "",
    review_comments: Optional[List[Dict[str, Any]]] = None,
    out_of_quota: Optional[Iterable[str]] = None,
    relay_rebuttals: Optional[List[Tuple[str, str, str]]] = None,
    copilot_answers: Optional[List[Tuple[str, str, str]]] = None,
    tie_released: Optional[Set[str]] = None,
) -> Tuple[bool, List[str]]:
    """Fail when any reviewer's latest verdict-bearing statement is not clean.

    Walks every automated review item chronologically -- not just those
    evaluating HEAD -- and keeps the last one that states a verdict at all,
    both globally (for the scan line agents already read) and per reviewer.

    Items stating no verdict are skipped rather than treated as clearing,
    which is the distinction this check exists to enforce (#1275).

    A later CLEAN from the SAME reviewer supersedes that reviewer's earlier
    not-clean (ordinary ARDI iterate). A later CLEAN from a DIFFERENT
    reviewer does not: any standing not-clean vetoes, including under mwc
    (ai-config#2274). Reviewers are keyed on `_reviewer_identity`, because
    Claude and Antigravity both post as `github-actions[bot]`.

    An empty Balanced Copilot review on the current HEAD commit with no live
    inline review comments on that head clears standing not-clean state for
    Copilot ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318)), since the reviewer re-evaluated the current head
    with zero findings and no live comments.

    A reviewer named in `out_of_quota` (``--reviewer-out-of-quota``) cannot
    refresh its verdict, so its STALE not-clean verdict stops vetoing when a
    different reviewer (agy, Claude, ...) posted a clean verdict that names the
    live head; a NOTE records the substitution
    ([ai-config#5064](https://github.com/Morrison-Lab/ai-config/issues/5064)).
    The veto stays when that reviewer's not-clean verdict is on the live head
    itself, or when no substitute verdict on the live head exists.

    Copilot reviews a PR once (Ezra's card, 2026-12-23, "Once per PR";
    ai-config#3033), so nobody refreshes its verdict after a push. Its stale
    not-clean verdict is released on the same terms with no flag, and its
    unresolved threads and suppressed findings still block on their own,
    and the author must have answered the rest (`copilot_answers`).

    A second free model breaks a tie (Ezra's card, 2026-11-20, "Second free
    model breaks ties"; ai-config#6046). A relayed reviewer's not-clean
    verdict stops vetoing when both of these hold:

    - a rebuttal record for that model (``relay_rebuttals``, from
      ``relay_rebuttal_record``) was posted after the verdict and names the
      live head;
    - a CLEAN relay from a different model, posted after that record, names
      the live head.

    Only relayed reviewers qualify, a model differing only by a free-tier
    suffix is the same model, and a NOTE records the release. Each released
    identity is added to ``tie_released`` when the caller passes a set, so
    the HEAD criterion can drop that reviewer's verdict on the head too.

    Formal-review authors whose latest GitHub state is APPROVED have
    superseded their own earlier CHANGES_REQUESTED; pass those logins as
    `approved_authors`. Skip only when identity is that login or its
    exclusive-bot mapping, so a later all-clear from a *different*
    reviewer still does not clear them, and a shared github-actions
    APPROVED does not clear Claude. Applied before the global-latest
    early return, because an empty-bodied later APPROVED does not
    itself update `latest_verdict`.

    Items from a known review agent whose format cannot be classified are
    reported as "unreadable" (#1524) -- distinct from both "no verdict" (skipped)
    and "no review" (triggers self-review fallback).  A wrong answer here is
    worse than an admitted one.

    Prints what it examined alongside what it found, so a zero here cannot be
    read as an all-clear when the real cause is that nothing was examined
    (fail-fast.md, "report what a check *examined*, not only what it *found*").
    """
    dated = sorted((it for it in all_items if it[1]), key=lambda it: it[1])
    approved_authors = set(approved_authors or [])

    latest_verdict = ""
    latest_when = ""
    latest_identity = ""
    latest_author = ""
    n_with_verdict = 0
    unreadable_items = []
    per_reviewer: Dict[str, Tuple[str, str, str]] = {}
    # (commit oid, body) of each reviewer's latest verdict item, so the
    # out-of-quota substitution can tell a stale verdict from one on the head.
    per_reviewer_src: Dict[str, Tuple[str, str]] = {}
    # (commit oid, date, body) of every Copilot not-clean since its last clean.
    copilot_standing: List[Tuple[str, str, str]] = []
    # Latest "I could not review this" notice per reviewer identity (#3587).
    unavailable_since: Dict[str, str] = {}
    # Latest activity per author, for the expired-ledger test (#2482):
    # a login active on the thread within the claim TTL is a live driver.
    # Comment/review items AND commit authorship both count -- claim-pr's
    # rule is push-or-comment, and a driver mid-implementation may push
    # for hours without posting (review finding, 2026-08-28).
    last_seen_by_author: Dict[str, str] = {}
    for item in dated:
        author = str(item[5] if len(item) > 5 else "").lower()
        if author and item[1] > last_seen_by_author.get(author, ""):
            last_seen_by_author[author] = item[1]
    for login, when_c in (commit_activity or {}).items():
        login = login.lower()
        if when_c > last_seen_by_author.get(login, ""):
            last_seen_by_author[login] = when_c

    expired_ledgers = []
    payload_decided = []
    review_comment_notes = []
    refused_commits: Set[str] = set()
    for item in dated:
        _kind, when, body, _oid, state = item[:5]
        author = item[5] if len(item) > 5 else ""
        verdict = classify_verdict(body, state, author)
        identity = _reviewer_identity(body, author)
        finding_pat = _unresolved_finding_pattern(body)
        if (verdict == "not-clean" or finding_pat) and \
                _is_expired_driver_ledger(
                    body, author, when, last_seen_by_author):
            expired_ledgers.append((when, identity))
            continue
        # Report when the payload -- not the prose scan -- decided this
        # item's verdict (ai-config#3054), so a reader can see the phrase
        # scan never ran rather than inferring it from a clean scan line.
        # Uses payload_is_blocking/payload_is_clean, not a literal
        # "CLEAN"/"NOT_CLEAN" string check, for the same reason
        # classify_verdict's own fast path does (review finding, PR #3359):
        # a hand-rolled comparison would silently under-report this NOTE for
        # a CLEAN_VERDICTS/NOT_CLEAN_VERDICTS synonym spelling.
        # Not gated on `finding_pat`: a NOT_CLEAN payload makes
        # `_unresolved_finding_pattern` return its "structured blocking
        # verdict" string, so gating on an empty finding_pat would suppress
        # the NOTE for exactly the not-clean half (review finding, PR #3359).
        if state not in ("CHANGES_REQUESTED", "REJECTED"):
            payload = extract_structured_review(body)
            if isinstance(payload, dict) and "schema_version" in payload:
                if payload_is_blocking(payload) and verdict == "not-clean":
                    payload_decided.append((when, identity, "not-clean"))
                elif payload_is_clean(payload) and verdict == "clean":
                    payload_decided.append((when, identity, "clean"))
            named = str(payload.get("commit_sha") or "") if isinstance(payload, dict) else ""
        else:
            named = ""
        if (verdict == "not-clean" or finding_pat) and (_oid or named):
            refused_commits.add((_oid or named)[:7])
        # An outage notice carries no verdict, so it has to be recorded before
        # the verdict branches below rather than inside any of them.
        if is_reviewer_unavailable_notice(body):
            if when > unavailable_since.get(identity, ""):
                unavailable_since[identity] = when
            continue
        # Findings win over unreadable: a known-agent body with ## Nits and no
        # classifiable verdict line is a standing not-clean, not a NOTE.
        if verdict == "not-clean" or finding_pat:
            n_with_verdict += 1
            latest_verdict, latest_when = "not-clean", when
            latest_identity, latest_author = identity, author
            if identity == "Copilot":
                if per_reviewer.get(identity, ("",))[0] != "not-clean":
                    copilot_standing.clear()
                copilot_standing.append((_oid, when, body))
            per_reviewer[identity] = ("not-clean", when, author)
            per_reviewer_src[identity] = (_oid, body)
        elif verdict == "unreadable":
            agent = _detect_review_agent(body) or "unknown"
            unreadable_items.append((when, agent))
        elif verdict:
            n_with_verdict += 1
            latest_verdict, latest_when = verdict, when
            latest_identity, latest_author = identity, author
            per_reviewer[identity] = (verdict, when, author)
            per_reviewer_src[identity] = (_oid, body)
        elif identity == "Copilot" and is_copilot_empty_balanced_closer_look(body):
            # An empty Balanced 'Needs a closer look' review on HEAD with no live
            # inline comments clears standing not-clean state (ai-config#4318).
            # The carve-out requires verified absence of live inline comments:
            # if review_comments is None (unsupplied or fetch error), it must
            # fail closed and preserve standing not-clean state.
            if (
                head_oid
                and _oid
                and len(_oid) >= 7
                and head_oid.startswith(_oid)
            ):
                if review_comments is None:
                    review_comment_notes.append(
                        f"NOTE: review comments not supplied to verify absence of inline comments for {identity}; "
                        "preserving standing not-clean state"
                    )
                else:
                    try:
                        rcs = review_comments() if callable(review_comments) else review_comments
                    except PayloadError:
                        raise
                    except Exception as exc:
                        rcs = None
                        review_comment_notes.append(
                            f"NOTE: could not fetch review comments to verify absence of inline comments for {identity} ({exc}); "
                            "preserving standing not-clean state"
                        )
                    if rcs is not None and not _has_live_inline_bot_item(rcs, identity, head_oid):
                        per_reviewer.pop(identity, None)
                        if latest_identity == identity:
                            if per_reviewer:
                                latest_identity = max(per_reviewer, key=lambda k: per_reviewer[k][1])
                                latest_verdict, latest_when, latest_author = per_reviewer[latest_identity]
                            else:
                                latest_identity = ""
                                latest_verdict = ""
                                latest_when = ""
                                latest_author = ""

    if latest_verdict == "not-clean":
        review_comment_notes.extend(rounds_note(refused_commits))
    per_bits = ", ".join(
        f"{identity}={verdict}"
        for identity, (verdict, _when, _author) in sorted(per_reviewer.items())
    )
    per_suffix = f"; per-reviewer: {per_bits}" if per_bits else ""
    print(
        f"  verdict scan: examined {len(dated)} dated automated review item(s), "
        f"{n_with_verdict} bore a verdict, latest = {latest_verdict or 'NONE'}"
        f"{per_suffix}"
    )

    ledger_notes = [
        f"NOTE: expired driver ledger from {identity} ({when}) excluded "
        "from the verdict scan (ai-config#2482); its findings were "
        "dispositioned in that comment itself"
        for when, identity in expired_ledgers
    ]
    payload_notes = [
        f"NOTE: verdict for {identity} ({when}) came from its review-data "
        f"payload ({verdict}); the prose phrase scan did not run for this "
        "comment (ai-config#3054)"
        for when, identity, verdict in payload_decided
    ]
    # The same outage release the per-reviewer loop applies below has to apply
    # here too, or it reaches only the case where some OTHER reviewer happened to
    # post afterwards. A PR whose sole reviewer went unavailable takes this
    # branch instead, and is exactly the case that can never resolve (#3587).
    quota_names = {str(n).strip().lower() for n in (out_of_quota or []) if str(n).strip()}
    quota_notes: List[str] = []

    def _quota_released(identity: str, author: str) -> bool:
        """True when nobody will refresh *identity*'s stale verdict and a
        substitute covers the head. Either it is out of quota, or it is
        Copilot and the author answered all its reviews (`copilot_answered`)."""
        flagged = identity.lower() in quota_names or str(author).lower() in quota_names
        if not flagged and identity != "Copilot":
            return False
        v_oid, v_body = per_reviewer_src.get(identity, ("", ""))
        if _names_head(v_oid, v_body, head_oid):
            return False  # a real finding on the shipping code, not a stale one
        if not flagged and not all(
            copilot_answered(copilot_answers, c_oid, c_when)
            and not _names_head(c_oid, c_body, head_oid)
            for c_oid, c_when, c_body in copilot_standing
        ):
            return False
        for other, (o_verdict, o_when, _o_author) in sorted(per_reviewer.items()):
            o_oid, o_body = per_reviewer_src.get(other, ("", ""))
            if (
                other != identity
                and o_verdict == "clean"
                and other.lower() not in quota_names
                and _names_head(o_oid, o_body, head_oid)
            ):
                why, ref = (
                    ("is marked out of quota", "ai-config#5064") if flagged
                    else ("reviews a PR once", "ai-config#3033")
                )
                note = (
                    f"NOTE: {identity} {why}; its stale "
                    f"NOT-clean verdict ({per_reviewer[identity][1]}) no longer "
                    f"vetoes because {other} posted a clean verdict on live head "
                    f"{head_oid[:8]} ({o_when}) -- substitute reviewer "
                    f"({ref})"
                )
                if note not in quota_notes:
                    quota_notes.append(note)
                return True
        return False

    tie_notes: List[str] = []

    def _tie_broken(identity: str, when: str) -> bool:
        """True when a rebuttal and a different model's later clean on the
        live head release this relayed reviewer's not-clean (ai-config#6046)."""
        if not relay_rebuttals or not _is_relay_identity(identity):
            return False
        model = _relay_model_key(identity)
        rebutted = sorted(
            r_when for r_when, r_identity, r_sha in relay_rebuttals
            if r_when > when
            and _relay_model_key(r_identity) == model
            and _names_head(r_sha, "", head_oid)
        )
        if not rebutted:
            return False
        for other, (o_verdict, o_when, _o_author) in sorted(per_reviewer.items()):
            o_oid, o_body = per_reviewer_src.get(other, ("", ""))
            if (
                _is_relay_identity(other)
                # A different model: no model shared with a multi-model
                # relay key ("a+b"), and never a relay naming no model
                # (ai-config#6281).
                and not set(_relay_model_key(other).split("+")) & set(model.split("+"))
                and not _relay_model_key(other).startswith(
                    (RELAY_UNIDENTIFIED, RELAY_PROVIDER))
                and o_verdict == "clean"
                and o_when > rebutted[0]
                and _names_head(o_oid, o_body, head_oid)
            ):
                note = (
                    f"NOTE: {identity}'s NOT-clean verdict ({when}) no longer "
                    f"vetoes: its findings were rebutted ({rebutted[0]}) and "
                    f"{other} posted a clean verdict on live head "
                    f"{head_oid[:8]} ({o_when}) -- second free model breaks "
                    "the tie (ai-config#6046)"
                )
                if note not in tie_notes:
                    tie_notes.append(note)
                if tie_released is not None:
                    tie_released.add(identity)
                return True
        return False

    latest_outage = unavailable_since.get(latest_identity, "")
    if (
        latest_verdict == "not-clean"
        and not _approval_clears(latest_identity, latest_author, approved_authors)
        and not latest_outage > latest_when
        and not _quota_released(latest_identity, latest_author)
    ):
        return False, [
            f"Latest verdict-bearing review statement ({latest_when}) is NOT clean, "
            "and no later comment supersedes it with a clean verdict"
        ] + ledger_notes + payload_notes + review_comment_notes

    # Global latest is clean (or NONE), but another reviewer's latest may
    # still be not-clean -- the #2274 hole: a later all-clear from a
    # different reviewer used to supersede.
    issues = []
    for identity, (verdict, when, author) in sorted(per_reviewer.items()):
        if verdict != "not-clean":
            continue
        if _approval_clears(identity, author, approved_authors):
            continue
        if _quota_released(identity, author):
            continue
        if _tie_broken(identity, when):
            continue
        # The reviewer reported, AFTER this stale verdict, that it could not
        # review at all. It is unavailable rather than pending, so waiting on it
        # cannot end (#3587). This is not a clean verdict and clears no finding:
        # every finding in the stale statement still needs ARD, and the HEAD,
        # unresolved-thread and CI criteria all still apply on their own. What it
        # stops is a verdict nobody is able to refresh blocking indefinitely.
        outage_when = unavailable_since.get(identity, "")
        if outage_when > when:
            issues.append(
                f"NOTE: {identity} is UNAVAILABLE rather than pending -- its "
                f"last real verdict ({when}) is NOT clean, and it reported at "
                f"{outage_when} that it could not review this head. Not blocking "
                "on it. Confirm every finding in that verdict was Addressed, "
                "Rebutted or Deferred before merging; the notice clears none."
            )
            continue
        issues.append(
            f"Latest verdict-bearing statement from {identity} ({when}) is "
            "NOT clean; a later all-clear from a different reviewer does "
            "not supersede it (ai-config#2274). ARD every finding from "
            "every review, then request fresh reviews."
        )

    # Unreadable reviews are reported but do NOT block -- they are a warning,
    # not a verdict.  The caller surfaces them so a human (or a later agent
    # session) can see that a review arrived but could not be read, rather than
    # the misleading "no review" message that previously triggered a wasted
    # self-review fallback round.
    for when, agent in unreadable_items:
        issues.append(
            f"NOTE: Review from {agent} ({when}) has a format the verdict "
            "classifier cannot read -- not treated as 'no review'"
        )
    issues.extend(ledger_notes)
    issues.extend(payload_notes)
    issues.extend(review_comment_notes)
    issues.extend(quota_notes)
    issues.extend(tie_notes)
    blocking = [i for i in issues if not i.startswith("NOTE: ")]
    return len(blocking) == 0, issues


_REVIEW_STRUCTURE_HEADING = re.compile(
    r"(?im)^#{1,6}\s*(?:"
    r"(?:[\[\(]?\d+[.)\]]?\s*)?"
    r"(?:"
    r"(?:(?:Review|Executive)\s+)?Summary"
    r"|(?:Critical\s+|Actionable\s+|Detailed\s+|Blocking\s+|Non-Blocking\s+)?(?:Findings|Defects)"
    r"|(?:Summary\s+|Review\s+|Final\s+)?Verdict"
    r")"
    r")\b"
)
_REVIEWED_COMMIT_LINE = re.compile(
    r"(?im)^\*{0,2}Reviewed[- ]Commit\*{0,2}[ \t]*:"
)
_HEADER_COMMIT_RE = re.compile(
    r"(?im)^#{1,6}\s*(?:Cross-harness\s+|Adversarial\s+|Self-)?(?:re-)?review\b.*?\b(?:of|for|at|commit)\s+(?:[0-9a-f]{7,40})\b"
)
_MULTI_BACKTICK_SPAN_RE = re.compile(
    r"(?<!`)(`{2,})(?!`)(?:[^\n\r]|\r?\n(?![ \t]*\r?\n))*?(?<!`)\1(?!`)"
)


def _blank_fences_and_spans(body: str) -> str:
    """Blank fenced code blocks and code spans to spaces, preserving length."""
    fenced_lines, _, _ = find_fence_spans(body, swallow_unclosed=True)

    lines = body.split("\n")
    mask = bytearray(len(body))
    line_offset = 0
    unclaimed_lines = []

    for idx, line in enumerate(lines):
        if idx in fenced_lines:
            unclaimed_lines.append("")
        else:
            line_span_mask = bytearray(len(line))
            for m in CODE_SPAN_RE.finditer(line):
                b, e = m.span()
                line_span_mask[b:e] = b"\x01" * (e - b)
                mask[line_offset + b : line_offset + e] = b"\x01" * (e - b)
            unclaimed_lines.append(
                "".join(" " if m else c for c, m in zip(line, line_span_mask))
            )
        line_offset += len(line) + 1

    unclaimed_body = "\n".join(unclaimed_lines)

    line_offsets = []
    curr = 0
    for line in lines:
        line_offsets.append(curr)
        curr += len(line) + 1

    unclaimed_line_offsets = []
    curr_un = 0
    for un_line in unclaimed_lines:
        unclaimed_line_offsets.append(curr_un)
        curr_un += len(un_line) + 1

    for m in _MULTI_BACKTICK_SPAN_RE.finditer(unclaimed_body):
        b_un, e_un = m.span()
        start_line = bisect.bisect_right(unclaimed_line_offsets, b_un) - 1
        start_col = b_un - unclaimed_line_offsets[start_line]
        end_line = (
            bisect.bisect_right(unclaimed_line_offsets, max(0, e_un - 1)) - 1
        )
        end_col = e_un - unclaimed_line_offsets[end_line]

        if not any(l in fenced_lines for l in range(start_line, end_line + 1)):
            b_orig = line_offsets[start_line] + start_col
            e_orig = line_offsets[end_line] + end_col
            mask[b_orig:e_orig] = b"\x01" * (e_orig - b_orig)

    out = []
    line_offset = 0
    for idx, line in enumerate(lines):
        if idx in fenced_lines:
            out.append(" " * len(line))
        else:
            line_mask = mask[line_offset : line_offset + len(line)]
            out.append("".join(" " if m else c for c, m in zip(line, line_mask)))
        line_offset += len(line) + 1
    return "\n".join(out)


_INDEPENDENT_REVIEW_HEAD_RE = re.compile(
    r"\A\s*Independent review of head\s+`?([0-9a-f]{7,40})`?(?![0-9a-z])",
    re.IGNORECASE,
)
_REVIEW_DATA_COMMIT_RE = re.compile(
    r"<!--\s*review-data:.*?\"commit_sha\"\s*:\s*\"([0-9a-f]{7,40})\"",
    re.IGNORECASE | re.DOTALL,
)
# The opening line of an agent-posted review or read that names its head,
# such as "### Free-model read (OpenCode `x`), head `27b98a09`" or
# "### Self-review round 4 (...), head `4621bed6`: NOT CLEAN" (ai-config#6366).
# The line must say "review" or "read" and then ", head <sha>", so a status
# line such as "Annotation dispositions for head 27b98a0:" or "Status of
# every review finding on this PR, as of head bdb97ca." names no reviewed
# head: a status is not a review (ai-config#5283 keeps those apart).
_REVIEW_TITLE_HEAD_RE = re.compile(
    r"\A\s*(?:#{1,6}\s*)?[^\n]*?\b(?:review|read)\b[^\n]*?"
    r",\s*head\s+`?([0-9a-f]{7,40})`?(?![0-9a-z])",
    re.IGNORECASE,
)


def _named_review_head(body: str) -> Optional[str]:
    """The head sha a review comment says it reviewed, or None.

    Three surfaces name it: the opening line `Independent review of head <sha>`
    that agents post under the maintainer's login, an opening review or read
    title ending in `head <sha>` (a free-model read or a self-review round,
    ai-config#6366), and the `commit_sha` of a `<!-- review-data: ... -->`
    payload. A comment naming no head is not tied to one, so it cannot stand
    in for a review of the current head.
    """
    for rx in (_INDEPENDENT_REVIEW_HEAD_RE, _REVIEW_TITLE_HEAD_RE, _REVIEW_DATA_COMMIT_RE):
        m = rx.search(body or "")
        if m:
            return m.group(1).lower()
    return None


def _payload_sha_notes(items: list, sha: str) -> list:
    """One note for each credited review whose payload names another commit.

    The review still counts: its prose or its workflow run tied it to the head.
    A reviewer can invent the payload's `commit_sha`, or copy the merge ref's
    (ai-config#3508), so a reader of that field alone gets the wrong commit.
    """
    notes = []
    for item in items:
        structured = extract_structured_review(item[2]) or {}
        named = str(structured.get("commit_sha") or "").strip().lower()
        if not named or (len(named) >= 7 and sha.lower().startswith(named)):
            continue
        identity = _reviewer_identity(item[2], item[5] if len(item) > 5 else "")
        notes.append(
            f"NOTE: the review-data payload of {identity}'s review names commit "
            f"{named[:40]}, not HEAD {sha[:8]}; the review counts for HEAD because "
            "its text or its workflow run names HEAD (ai-config#3508)")
    return notes


def _line_count(repo: str, sha: str, path: str) -> Optional[int]:
    """How many lines `path` has at commit `sha`, or None when it cannot be read."""
    if not shutil.which("gh"):  # an offline `--from-json` run; `run_cmd` would exit 2
        return None
    try:
        blob = _gh_api_json(f"repos/{repo}/contents/{urllib.parse.quote(path)}?ref={sha}")
        if blob["encoding"] != "base64":  # over 1 MB, the API sends no content
            return None
        return len(base64.b64decode(blob["content"]).splitlines())
    except (RuntimeError, ValueError, TypeError, KeyError):
        return None


def _past_end_notes(items: list, repo: str, sha: str) -> list:
    """One note for each payload finding on a line its file does not have.

    A review of mlg#319 cited line 150 of a 53-line file (ai-config#5254). The
    finding still blocks: the text may be real and only the number wrong.
    """
    notes, counts = [], {}
    for item in items:
        identity = _reviewer_identity(item[2], item[5] if len(item) > 5 else "")
        for finding in payload_findings(extract_structured_review(item[2])):
            if not isinstance(finding, dict):
                continue
            path = finding.get("file") or finding.get("path")
            line = finding.get("line")
            if not isinstance(path, str) or not path or type(line) is not int:
                continue
            if path not in counts:
                counts[path] = _line_count(repo, sha, path)
            if counts[path] is not None and line > counts[path]:
                notes.append(
                    f"NOTE: {identity}'s review cites {path}:{line}, but that file has "
                    f"{counts[path]} line(s) at HEAD {sha[:8]}. Look for the quoted text "
                    "before acting on the finding; if it is nowhere in the file, say so "
                    "in a comment and request the review again (ai-config#5254)")
    return notes


# The Claude Code disclosure footer, anchored at the END of the body (with
# the optional "Generated by" trailer the harness appends). Gate-local and
# stricter than maintainer_feedback.AGENT_AUTHORSHIP_RE: there a false match
# only hides a comment from the feedback check, while here it would drop a
# verdict, so a footer quoted mid-body or a bare robot emoji must not match.
_AGENT_REPLY_FOOTER_RE = re.compile(
    r"_Posted by Claude Code \(AI agent\) --- not written by a human\._\s*"
    r"(?:---\s*_Generated by \[Claude Code\]\(https://claude\.ai/code\)_\s*)?\Z"
)
# A reply's own disposition of one quoted finding, in one of two fixed
# shapes, and nothing else on the line: a bold label naming the finding
# followed at once by the disposition ("- **Blocking, `x.qmd:21`** --
# rebutted."), or a disposition verb whose object is the finding
# ("Addressing the blocking finding:"). A disposition word anywhere else
# ("the earlier issue was fixed, but a new blocking defect ...") does not
# count, since relayed verdicts use the same ordinary words.
_REPLY_DISPOSITION_WORD = (
    r"(?:rebut(?:s|ted)?|defer(?:s|red)?|address(?:es|ed|ing)?"
    r"|fixed|done|declined|resolved)"
)
_REPLY_DISPOSITION_LINE_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:"
    # The label is a finding locator (never a verdict phrase), and the
    # disposition ends its clause, so neither "**Needs more work** -- done
    # reviewing" nor "-- declined by the author; still a defect" matches.
    r"\*\*(?:Blocking|Nit|Suggestion|Finding|Item)(?:\s+\d+)?"
    r"(?:,\s*`?[\w./-]+(?::\d+)?`?)?\*\*\s*(?:---|--|\u2014|:|,)\s*"
    r"(?P<word>" + _REPLY_DISPOSITION_WORD + r")"
    r"(?=\s*(?:[.;:(`]|in\s|$))"
    r"|(?P<verb>Rebutting|Addressing|Deferring)\s+the\s+(?:round-\d+\s+)?"
    r"(?:blocking\s+)?(?:finding|item)s?\b"
    r")",
    re.IGNORECASE,
)
# What may follow the disposition is an ALLOWLIST, so the skip fails
# closed: an unrecognized tail keeps the whole line, label included.
# Any disposition may be followed by nothing, punctuation, or a commit
# reference ("fixed in abc1234.").
_REPLY_BARE_TAIL_RE = re.compile(
    r"^\s*[.;:]?\s*(?:\(?(?:in\s+)?(?:commit\s+)?`?[0-9a-f]{7,40}`?\)?\.?)?"
    r"\s*$",
    re.IGNORECASE,
)
# Only a disposition that says the reviewer's claim was weighed (rebutted,
# declined, deferred) may carry an explanation; "fixed" and "done" are
# unverified, so they drop a veto only bare. Even then the explanation
# must hold no negation, contrast, modal, open-work word, number or file
# path, since any of those can state that the defect is still there.
_REPLY_EXPLAINED_WORDS = ("rebut", "declin", "defer")
_REPLY_RISKY_TAIL_RE = re.compile(
    r"\b(?:\w+n't|not|no|never|cannot|without|remain\w*|un\w+|should|must"
    r"|would|could|need\w*|block\w*|still|fail\w*|but|however|yet|open"
    r"|wrong|missing|bugs?|broken|defects?|crash\w*|leak\w*|reject\w*"
    r"|wait\w*|right|correct\w*|chang\w*|regress\w*|new|only|part\w*"
    r"|valid\w*|true|confirm\w*|present|lets?|second|issues?|holes?"
    r"|secur\w*|through|persist\w*|reproduc\w*|agree\w*)\b"
    r"|\d|/|[\w-]+\.[a-z]{1,5}\b",
    re.IGNORECASE,
)


# The explanation must also be one sentence of a shape that says the
# reviewer's reading is wrong ("The line already breaks after the comma.",
# "The reviewer misread the diff."); an affirmation such as "Persists on
# the head." or "Agree with the reviewer." matches neither shape.
_REPLY_REBUTTAL_TAIL_RE = re.compile(
    # Closed phrases, then at most a place ("after the comma"), with no
    # free words: free text ("The check handles nothing.") can confirm
    # the defect the disposition claims to dispose of.
    r"^(?:(?:The|This)\s+(?:line|code|text|diff|check)\s+(?:already\s+)?"
    r"(?:breaks|handles|covers|checks|exists|is\s+intended|is\s+deliberate)"
    r"|(?:The\s+)?reviewer\s+(?:misread|misreads|is\s+mistaken\s+about)\s+"
    r"(?:the|this)\s+(?:line|diff|code|text|comment))\b"
    r"(?:\s+(?:after|before|at)\s+the\s+[\w`$'-]+)?[.!]?\s*$",
    re.IGNORECASE,
)


def _disposition_drops_line(m: re.Match, tail: str) -> bool:
    """True when a matched disposition line may leave the verdict scan."""
    if _REPLY_BARE_TAIL_RE.match(tail):
        return True
    word = (m.group("word") or m.group("verb") or "").lower()
    if not word.startswith(_REPLY_EXPLAINED_WORDS):
        return False
    explanation = re.sub(r"^\s*[.;:]?\s*", "", tail)
    return bool(_REPLY_REBUTTAL_TAIL_RE.match(explanation)) and not (
        _REPLY_RISKY_TAIL_RE.search(explanation)
    )


def _has_agent_reply_shape(body: str) -> bool:
    """True when *body* ends with the disclosure footer and has no review shape.

    The review shapes are the ones this scan admits from a human login
    (report structure, a named review head) and a review-data payload, so a
    relayed or self-posted review keeps its verdict.
    """
    if not body or not _AGENT_REPLY_FOOTER_RE.search(body):
        return False
    return not (
        _is_structured_review_body(body)
        or _named_review_head(body)
        or "review-data" in body.lower()
        or extract_structured_review(body) is not None
    )


_HEX_TOKEN_RE = re.compile(r"(?<![0-9a-z])[0-9a-f]{7,40}(?![0-9a-z])", re.IGNORECASE)
# The superseding status states its verdict at the start of a line. Only
# the label is removed before the open-word scan, so the rest of that line
# ("Verdict: Clean, except the blocking finding stands.") is still read.
_STATUS_CLEAN_LINE_RE = re.compile(
    r"^\s*\**\s*Verdict\s*:\s*\**\s*Clean\b", re.IGNORECASE | re.MULTILINE
)
# Words a clean status must not carry outside its verdict line, since the
# classifier reads "Blocking: the guard is missing." mid-body as neutral.
_STATUS_OPEN_WORD_RE = re.compile(
    _BARE_REJECTION
    + r"|\b(?:needs\s+more\s+work|not\s+(?:clean|ready)|unresolved|still\s+open"
    r"|defects?|broken|fail(?:s|ed|ing)?|bugs?|wrong|incorrect\w*|regress\w*"
    r"|must|except\w*|stands?)\b",
    re.IGNORECASE,
)
# A reply the status may supersede answers a finding in the agent's own
# voice: it carries a disposition word.
_REPLY_ANSWER_RE = re.compile(
    r"\b(?:rebut\w*|defer(?:s|red|ring)?|declin(?:e|es|ed|ing)"
    r"|fix(?:ed|es)|address(?:ed|es)|repl(?:y|ies)\s+to)\b",
    re.IGNORECASE,
)
# A comment naming another reviewer may be relaying that reviewer's verdict,
# which only that reviewer's own later clean can clear (ai-config#2274).
_RELAYED_REVIEWER_RE = re.compile(
    r"\b(?:copilot|codex|gemini|antigravity|agy|opencode|open\s*code|cursor"
    r"|kimi|glm|deepseek|qwen|coderabbit|relay\w*)\b",
    re.IGNORECASE,
)
# A run of path characters around a reviewer name, and the two shapes of
# that run that name a file: one ending in a lowercase extension
# ("copilot-instructions.md") or a path under a dot directory or a root
# (".github/copilot/", "/etc/copilot/"). "Copilot/Codex", "agy-review",
# "Codex.Next", "...Copilot" and "/Copilot" match neither.
_PATH_TOKEN_RE = re.compile(r"[\w./-]*")
_FILE_TOKEN_RE = re.compile(
    r"\.[a-z][a-z0-9]{0,4}$|^\.\w[\w.-]*/|^\.{0,2}/[\w.-]+/"
)


def _named_reviewers(body: str) -> Set[str]:
    """The other reviewers *body* names, not merely in a file name.

    lds#3628's reply cited `.github/copilot-instructions.md`, so it stood as
    a possible relay of Copilot's verdict after the bot's clean review of
    the head (ai-config#5819). A name counts unless the run of path
    characters holding it, less trailing punctuation, is a file name or a
    path; a name in a code span still counts (`agy` says ...). Each name is
    lowercased with its spaces removed, so "Open Code" is "opencode".
    """
    text = body or ""
    names: Set[str] = set()
    token_end = -1
    token_is_file = False
    for m in _RELAYED_REVIEWER_RE.finditer(text):
        if m.start() >= token_end:
            # Scan back by hand: a regex anchored with \Z retries at every
            # position and took 23 s on a 60k-character run before a name.
            # A later name inside the same run reuses this token's reading,
            # so many names in one run do not rescan it.
            start = m.start()
            while start and (text[start - 1].isalnum() or text[start - 1] in "_./-"):
                start -= 1
            token_end = _PATH_TOKEN_RE.match(text, m.end()).end()
            token = text[start:token_end].rstrip(".-")
            token_is_file = bool(_FILE_TOKEN_RE.search(token))
        if not token_is_file:
            names.add(re.sub(r"\s+", "", m.group(0).lower()))
    return names


def _names_other_reviewer(body: str) -> bool:
    """True when *body* names another reviewer, not merely a file."""
    return bool(_named_reviewers(body))


# A reply that answers another reviewer's findings says so in its title:
# "## Corrected dispositions for the agy review of 39a91036" or "# agy review
# of #1991 at 39a91036: dispositions" (sparta#1991, ai-config#5783). The
# title is the first non-empty line, so a title quoted further down does not
# count.
_DISPOSITION_TITLE_RE = re.compile(
    r"\A\s*[^\n]*?\b(?:dispositions?|repl(?:y|ies)[ \t]+to|responses?[ \t]+to)\b",
    re.IGNORECASE,
)
# A line that states a verdict: a "Verdict:" label, or a bare verdict phrase
# on a line of its own ("> **NOT CLEAN**", "Ready for merge."), quoted or not.
_VERDICT_STATEMENT_LINE_RE = re.compile(
    r"^[ \t>*_#]*(?:verdict[ \t*_]*:"
    r"|(?:not[ \t]+clean|clean|ready[ \t]+(?:for|to)[ \t]+merge"
    r"|needs[ \t]+more[ \t]+work|changes[ \t]+requested|blocked|blocking)"
    r"[ \t*_.!]*$)",
    re.IGNORECASE | re.MULTILINE,
)
# A not-clean phrase anywhere in the body. Verdict lines take too many shapes
# to list ("- VERDICT: NOT CLEAN", "agy: NOT CLEAN", "| agy | NOT CLEAN |",
# "Request changes."), so the exemption fails closed on the phrase itself. A
# bare "verdict" does not count: sparta#1991's reply says "no clip verdict
# moves".
_NOT_CLEAN_PHRASE_RE = re.compile(
    r"\b(?:not[ \t]+clean|needs[ \t]+more[ \t]+work|changes[ \t]+requested"
    r"|request(?:s|ed|ing)?[ \t]+changes)\b"
    r"|\bverdict\W{0,6}(?:not|needs|changes|block)",
    re.IGNORECASE,
)


def _is_disposition_reply_to_reviewer(body: str) -> bool:
    """True when *body* answers a named reviewer's findings, not relays them.

    A reply naming another reviewer used to stand for good, since it might
    relay that reviewer's verdict, which only that reviewer's own later clean
    can clear (ai-config#2274). sparta#1991's reply titled "Corrected
    dispositions for the agy review" was the agent's own answer to agy, yet
    the bot's later clean on the head could not supersede it, and the gate
    stayed blocked with nothing else open (ai-config#5783).

    Both conditions are positive evidence of a reply: a disposition title on
    the first non-empty line, and no verdict anywhere, as a relay carries the
    reviewer's verdict ("VERDICT: NOT CLEAN", "agy: **Needs more work**"). No
    verdict means no line that states one on its own and no not-clean phrase
    anywhere. A relay whose title also says "dispositions" still carries its
    verdict, so it stays a possible relay.
    """
    text = body or ""
    if not _DISPOSITION_TITLE_RE.match(text):
        return False
    if _NOT_CLEAN_PHRASE_RE.search(text):
        return False
    return not _VERDICT_STATEMENT_LINE_RE.search(text)


# A relayed reviewer's clean, stated on a line of its own: "VERDICT: CLEAN at
# 788fbd6a." or "> **Verdict: Clean**". Nothing that reads as a condition
# ("Clean, except ...") may follow on that line.
_RELAYED_CLEAN_VERDICT_LINE_RE = re.compile(
    # The optional head is entered only through a word after "clean", so the
    # padding runs on either side of it cannot trade characters (a 60k run of
    # spaces after "clean" took 9 s when both could match it).
    r"^[ \t>*_#]*verdict[ \t*_]*:[ \t*_]*clean\b"
    r"(?:[ \t*_]*(?:at|on|of)[ \t]+(?:head[ \t]+)?`?[0-9a-f]{7,40}`?)?"
    r"[ \t*_.]*$",
    re.IGNORECASE | re.MULTILINE,
)
# What a clean review must not say anywhere else: a defect still standing.
_HEAD_CLEAN_OPEN_RE = re.compile(
    r"\b(?:still[ \t]+(?:missing|broken|open|wrong|stands?|fail\w*|drops?)"
    r"|must[ \t]+be[ \t]+\w+[ \t]+before|before[ \t]+(?:merge|merging)"
    r"|(?:finding|defect|issue)s?[ \t]+(?:stands?|remains?[ \t]+open))\b",
    re.IGNORECASE,
)
_REVIEW_WORD_RE = re.compile(r"\breview\b", re.IGNORECASE)


def _start_a_review_hint(pr) -> str:
    """The end of a missing-review message when the head's review checks are over.

    That is when the head has review checks and every one of them has finished:
    skipped (ai-config#3658), or ended with no verdict (ai-config#8025). Returns
    "" while one is unfinished, when there are none to read, and on a draft,
    where no review starts by itself.

    It does not claim that no review is coming: a run dispatched without --ref
    records its checks on the default branch, and a job that waits for an
    earlier one has no check run yet.

    Reads the cache on purpose: main() runs check_ci_runs first, and a caller
    that skipped it gets the plain message rather than a new network call here.
    """
    if getattr(pr, "is_draft", False):
        return ""
    runs = [cr for cr in getattr(pr, "_check_runs", None) or []
            if _REVIEW_WORD_RE.search(cr.name)
            and "dependency" not in cr.name.lower()]
    if not runs or any(cr.status != "completed" for cr in runs):
        return ""
    how = "was SKIPPED" if all(cr.conclusion == "skipped" for cr in runs) else "has finished"
    return (f", and every review check on its head {how}. "
            "Read why they gave no usable review, and look for an unfinished review run of this PR "
            "in the Actions tab, since a run started without --ref shows on the default "
            "branch. If there is none, start one now, also when another check blocks the PR, "
            "unless your next step is a push or you already made the one extra try "
            "(red-main.md, \"Get a missing review while you wait\").")


# The agent's own review, by a closed list of titles: "### Claude review
# (opus subagent, read-only) at <sha>", "Self-review ...", "Independent
# review ...", "Adversarial review ...". A title naming any other model
# ("Cross-model review (Grok) ...") is a relay, whether or not the model is
# in ``_RELAYED_REVIEWER_RE``.
_OWN_REVIEW_TITLE_RE = re.compile(
    r"\A\s*(?:#{1,6}[ \t]+)?(?:\*\*)?[ \t]*"
    r"(?:Claude|Self-?|Independent|Adversarial)[ \t-]*(?:re-?)?review\b",
    re.IGNORECASE,
)
# "Reviewed-Commit: <sha>", quoted or not.
_REVIEWED_COMMIT_SHA_RE = re.compile(
    r"^[ \t>*_]*Reviewed[- ]Commit[ \t*_]*:[ \t*_`]*([0-9a-f]{7,40})",
    re.IGNORECASE | re.MULTILINE,
)


def _head_clean_title(body: str, login: str, head_sha: str) -> Optional[str]:
    """The title of an agent-posted clean review of the head, or None.

    The two shapes it reads, "### Claude review (opus subagent, read-only)
    at 788fbd6a" and "Cross-model review (agy) of #1991 at 788fbd6a", lack
    the ", head <sha>" shape ``_named_review_head`` reads, so on sparta#1991
    both cleans were dropped as disclosed replies while earlier not-clean
    replies stood (ai-config#5783).

    It must end with the disclosure footer, have a title (the first
    non-empty line) that says "review" and names the head and is not a
    disposition title, state a clean verdict on a line of its own, read as
    clean overall, and say nothing that leaves a defect standing. Nothing
    here buys quorum (#2308).
    """
    if not body or not _AGENT_REPLY_FOOTER_RE.search(body):
        return None
    first_line = next((ln for ln in body.splitlines() if ln.strip()), "")
    if not _REVIEW_WORD_RE.search(first_line):
        return None
    if not _body_names_head(first_line, head_sha):
        return None
    if _DISPOSITION_TITLE_RE.match(first_line):
        return None
    if not _RELAYED_CLEAN_VERDICT_LINE_RE.search(body):
        return None
    if _NOT_CLEAN_PHRASE_RE.search(body) or _HEAD_CLEAN_OPEN_RE.search(body):
        return None
    if classify_verdict(body, "", login) != "clean":
        return None
    return first_line


def _head_clean_reviewers(body: str, login: str, head_sha: str) -> Set[str]:
    """The reviewers whose clean on the head *body* relays, by its title.

    "Cross-model review (agy) of #1991 at 788fbd6a" relays agy's clean. It
    clears only an earlier disposition reply to agy, never a verdict.
    """
    title = _head_clean_title(body, login, head_sha)
    if title is None:
        return set()
    return {n for n in _named_reviewers(title) if not n.startswith("relay")}


def _is_own_head_clean_review(body: str, login: str, head_sha: str) -> bool:
    """True when *body* is the agent's own clean review of the head.

    On top of ``_head_clean_title``: a title from the closed own-review
    list, a ``Reviewed-Commit:`` line naming the head, and no other reviewer
    named anywhere ("relayed verbatim" names none). Such a review counts as
    the login's latest verdict, like a ", head <sha>" title (ai-config#6366).
    """
    title = _head_clean_title(body, login, head_sha)
    if title is None or not _OWN_REVIEW_TITLE_RE.match(title):
        return False
    commits = _REVIEWED_COMMIT_SHA_RE.findall(body)
    head = (head_sha or "").lower()
    if not commits or not all(head.startswith(c.lower()) for c in commits):
        return False
    return not any(not n.startswith("relay") for n in _named_reviewers(body))


def _body_names_head(body: str, head_sha: str) -> bool:
    """True when *body* names *head_sha* by a prefix of 7 or more characters."""
    head = (head_sha or "").lower()
    return bool(head) and any(
        head.startswith(tok.lower()) for tok in _HEX_TOKEN_RE.findall(body or "")
    )


def _comment_time(c: dict) -> Optional[datetime]:
    """The comment's createdAt as an aware datetime, or None when unreadable."""
    raw = c.get("createdAt") or ""
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _is_head_clean_status(body: str, login: str, head_sha: str) -> bool:
    """True when *body* is an agent status that clears its own replies.

    It has the agent-reply shape, names the current head on its first line,
    states `Verdict: Clean` on a line of its own, names no other reviewer,
    and with that verdict line removed holds nothing that reads as not-clean,
    so "Blocking: X. Verdict: Clean on the rest." does not qualify.
    """
    if not _has_agent_reply_shape(body):
        return False
    first_line = next((ln for ln in body.splitlines() if ln.strip()), "")
    if not _body_names_head(first_line, head_sha):
        return False
    if not _STATUS_CLEAN_LINE_RE.search(body) or _names_other_reviewer(body):
        return False
    if classify_verdict(body, "", login) != "clean":
        return False
    remainder = _STATUS_CLEAN_LINE_RE.sub("", body)
    if _STATUS_OPEN_WORD_RE.search(remainder):
        return False
    return classify_verdict(remainder, "", login) != "not-clean"


def _superseded_agent_replies(comments: List[dict], head_sha: str) -> set:
    """Indices of disclosed agent replies that a later head clean supersedes.

    An agent's reply under the maintainer's login can read as not-clean in
    its own words ("Rebuttal of the blocking finding", "**Blocking (wiring
    missing): ...**") without matching a disposition shape, and then it
    vetoed the gate as the maintainer's verdict until the agent edited its
    own comment (ai-config#5283, gha#1826). A later status from the same
    login that passes ``_is_head_clean_status`` supersedes it, and so does a
    later clean from a review bot that names the current head: the reply
    answered an earlier round, and the bot has since read the code.

    Only the agent's own replies are superseded: the comment must have the
    agent-reply shape, carry a disposition word, and name no other reviewer
    unless ``_is_disposition_reply_to_reviewer`` reads it as a reply to that
    reviewer. A comment without the footer is the maintainer's own, a
    review-shaped one is a review, and any other comment naming another
    reviewer may relay that reviewer's verdict, so none of those leaves the
    scan this way. A comment whose time
    cannot be read is never superseded. The status is not admitted as a
    review either, so it never counts toward quorum (#2308).
    """
    clean_at: Dict[str, datetime] = {}
    # The latest clean that a review bot posted on the current head. An
    # agent's reply that answers an earlier round predates it, so the bot's
    # later read of the code is the verdict of record, and the reply's own
    # words no longer veto (lds#2635, 2026-11-17: a reply quoting "Blocking
    # line break" stood after Claude's clean on the head, and the only way
    # out was a typed approval from Ezra).
    bot_clean_at: Optional[datetime] = None
    # The latest relayed clean on the head per (login, reviewer). A
    # disposition reply to a reviewer predates that reviewer's own later
    # clean, so the reviewer has read the answer (ai-config#5783).
    reviewer_clean_at: Dict[Tuple[str, str], datetime] = {}
    head = (head_sha or "").lower()
    for c in comments:
        body = c.get("body", "")
        login = (c.get("author") or {}).get("login", "")
        at = _comment_time(c)
        if login and at and _is_head_clean_status(body, login, head_sha):
            if login not in clean_at or at > clean_at[login]:
                clean_at[login] = at
        if login and at:
            for name in _head_clean_reviewers(body, login, head_sha):
                key = (login, name)
                if key not in reviewer_clean_at or at > reviewer_clean_at[key]:
                    reviewer_clean_at[key] = at
        named = _named_review_head(body)
        if (
            at
            and _is_bot_author(login)
            and named
            and head.startswith(named)
            and classify_verdict(body, "", login) == "clean"
            and (bot_clean_at is None or at > bot_clean_at)
        ):
            bot_clean_at = at
    superseded = set()
    for idx, c in enumerate(comments):
        body = c.get("body", "")
        login = (c.get("author") or {}).get("login", "")
        at = _comment_time(c)
        cutoff = clean_at.get(login)
        if bot_clean_at is not None and (cutoff is None or bot_clean_at > cutoff):
            cutoff = bot_clean_at
        if (
            at is None
            or not _has_agent_reply_shape(body)
            or not _REPLY_ANSWER_RE.search(body)
        ):
            continue
        names = _named_reviewers(body)
        if names and not _is_disposition_reply_to_reviewer(body):
            continue
        # A disposition reply to named reviewers also leaves once every one
        # of them has posted a clean on the head after it.
        answered = bool(names) and all(
            (login, name) in reviewer_clean_at
            and at < reviewer_clean_at[(login, name)]
            for name in names
        )
        if answered or (cutoff is not None and at < cutoff):
            superseded.add(idx)
    return superseded


def _is_agent_disclosed_reply(body: str) -> bool:
    """True when *body* is an agent's reply to a review, not a verdict.

    Every condition is positive evidence, so the default is to keep the
    comment and let its verdict count (ai-config#4826):

    - the body ends with the Claude Code disclosure footer;
    - it has no review shape this scan admits from a human login (report
      structure, a named review head) and carries no review-data payload,
      so a relayed review stays in;
    - with every disposition line removed (see
      ``_REPLY_DISPOSITION_LINE_RE``), the rest of the body no longer reads
      as not-clean. The test runs on the whole remainder, not line by line,
      so a verdict spread over several lines still counts.
    """
    if not _has_agent_reply_shape(body):
        return False
    # A disposition line drops only its label and disposition; the text
    # after them stays in the scan, so "-- rebutted. A new blocking defect
    # is in foo.py" still blocks.
    # A disposition line leaves the scan only when its tail is on the
    # allowlist (see _disposition_drops_line); otherwise the whole line,
    # label included, stays, so "-- fixed. The test crashes on CI." and
    # "-- resolved: no, the gate still fails open" still block.
    kept = []
    for line in body.splitlines():
        m = _REPLY_DISPOSITION_LINE_RE.match(line)
        if m and _disposition_drops_line(m, line[m.end():]):
            continue
        kept.append(line)
    return classify_verdict("\n".join(kept)) != "not-clean"


def _is_structured_review_body(body: str) -> bool:
    """True when *body* is shaped like a review REPORT rather than prose.

    Requires report structure (#4425):
    - A report heading (Summary / Findings / Defects / Verdict families,
      including numbered variants like `### 2. Blocking Defects` or `### (1) Blocking findings`).
    - And a commit fingerprint: either a `Reviewed-Commit:` line, or a header
      referencing the reviewed commit (e.g. `## Cross-harness review ... of <sha>`).

    Tested over the CITED-VOCAB STRIPPED body so a casual comment quoting a
    prior report inside a fence or code span cannot smuggle the structure in
    (#1202/#2525). The structure keeps #1798's false-CLEAN direction closed while
    #2402's and #4425's supersession path opens.
    """
    if not body:
        return False
    blanked = _blank_fences_and_spans(body)
    scan = strip_cited_finding_vocab(blanked)

    if not _REVIEW_STRUCTURE_HEADING.search(scan):
        return False

    return bool(
        _REVIEWED_COMMIT_LINE.search(scan) or _HEADER_COMMIT_RE.search(scan)
    )


def _commit_activity(pr) -> Dict[str, str]:
    """Latest committedDate per author login (and lowercased author name).

    Names are included beside logins because a bot session's commits can
    carry an author name ("Cursor Agent") whose login differs from the
    comment-posting one; counting either as activity errs toward keeping
    a driver's hold standing, the safe direction.
    """
    activity: Dict[str, str] = {}
    for commit in (getattr(pr, "_data", {}) or {}).get("commits") or []:
        when = commit.get("committedDate") or ""
        for a in commit.get("authors") or []:
            for key in (a.get("login") or "", a.get("name") or ""):
                key = key.lower()
                if key and when > activity.get(key, ""):
                    activity[key] = when
    # An exclusive login also matches by substring of the author NAME
    # ("cursor" in "cursor agent"), so a rename cannot hide the activity.
    for login in EXCLUSIVE_BOT_IDENTITY:
        for key, when in list(activity.items()):
            if login in key and when > activity.get(login, ""):
                activity[login] = when
    return activity


# A line that asks the review workflow for a review and says nothing else, such
# as "@claude review", "@claude please re-review again." or "/review". A closed
# tail, like the one gha's detect-review-request.sh uses, so "@claude review
# this and fix the test" and prose about the command stay out.
_REVIEW_REQUEST_LINE = re.compile(
    r"^ {0,3}(?:@claude[ \t,:]+(?:please |pls |kindly )?(?:re-?)?review|/review)\b([^\n]*)$",
    re.IGNORECASE | re.MULTILINE,
)
_REVIEW_REQUEST_TAIL = frozenset(
    {"this", "the", "pr", "again", "now", "please", "latest", "changes",
     "thanks", "thank", "you"})
_REVIEW_REQUEST_BOTS = frozenset({"claude", "claude[bot]", "cursor", "cursor[bot]"})


def _asks_for_review(body: str) -> bool:
    """Whether a line of `body`, outside code and quotes, is only a review request."""
    return any(
        set(re.findall(r"[^\s.,;:!?]+", tail.lower())) <= _REVIEW_REQUEST_TAIL
        for tail in _REVIEW_REQUEST_LINE.findall(_blank_fences_and_spans(body))
    )


def check_unanswered_review_request(
    comments: List[Dict[str, Any]],
    reviews: List[Dict[str, Any]],
    all_items: List[Tuple[Any, ...]],
) -> List[str]:
    """Block while the newest "@claude review" comment has no answer (ai-config#3965).

    A comment request leaves no entry in GitHub's requested reviewers, and its
    run starts later on another check run, so an older clean verdict let a
    merge through 14 seconds after Ezra asked for a fresh review.

    Any later review answers it, from any reviewer the gate admits: a verdict,
    an approval by a repository member, or a notice that the reviewer is
    unavailable. So a dead reviewer cannot hold a PR forever: post the
    separate self-review `self-review-fallback.md` describes.
    """
    if "claude" in _WAIVED_REVIEWERS:
        return []
    asked, asker = "", ""
    for c in comments:
        login = (c.get("author") or {}).get("login") or ""
        trusted = (c.get("authorAssociation") or "").upper() in SELF_REVIEW_ASSOCIATIONS
        if not trusted and login.lower() not in _REVIEW_REQUEST_BOTS:
            continue
        when = c.get("createdAt") or ""
        if when > asked and _asks_for_review(c.get("body") or ""):
            asked, asker = when, login
    if not asked:
        return []
    answered = any(
        it[1] and it[1] > asked and classify_verdict(it[2], it[4], it[5])
        for it in all_items
    ) or any(
        (c.get("createdAt") or "") > asked
        and _is_bot_author((c.get("author") or {}).get("login") or "")
        and is_reviewer_unavailable_notice(c.get("body") or "")
        for c in comments
    ) or any(
        (r.get("submittedAt") or "") > asked
        and (r.get("state") or "").upper() == "APPROVED"
        and (r.get("authorAssociation") or "").upper() in SELF_REVIEW_ASSOCIATIONS
        for r in reviews
    )
    if answered:
        return []
    return [
        f"{asker or 'someone'} asked for a review in a comment at {asked}, and no "
        "review has been posted since (ai-config#3965). Wait for that review, or, "
        "when the reviewer is down, post a separate self-review of this head."
    ]


def _lacks_required_payload(body: str, state: str, login: str) -> bool:
    """True for an agent's review that states its verdict only in prose (ai-config#4402).

    A bot's login, an agent's report header or the agent disclosure footer
    marks an agent's review; a person's own review needs no payload. A formal
    GitHub approval is already machine-readable, and nobody can ask Copilot
    for the payload, so neither needs one.
    """
    identity = _reviewer_identity(body, login)
    if state == "APPROVED" or identity == "Copilot":
        return False
    by_agent = (_is_bot_author(login) or identity not in (login, "unknown")
                or _AGENT_REPLY_FOOTER_RE.search(body))
    return bool(by_agent) and extract_structured_review(body) is None


def check_review_comments(pr, quorum: int = 1) -> Tuple[bool, List[str]]:
    pr_num, sha, repo, review_decision, branch = pr.pr_num, pr.head_sha, pr.repo, pr.review_decision, pr.branch
    global _CI_READ_SHA
    _CI_READ_SHA = None
    comments = [{"author": {"login": c.author_login}, "createdAt": c.created_at, "body": c.body, "authorAssociation": c.author_association} for c in pr.get_comments()]
    reviews = [{"state": r.state, "author": {"login": r.author_login}, "submittedAt": r.submitted_at, "body": r.body, "commit": {"oid": r.commit_oid}, "authorAssociation": r.author_association} for r in pr.get_reviews()]

    issues = []

    # Check for pending review requests: reviews still in flight block clean status (ai-config#3570)
    pending_reviewers = getattr(pr, "pending_review_requests", None)
    if pending_reviewers is None:
        pending_reviewers = extract_request_names(getattr(pr, "review_requests", []))
    if pending_reviewers:
        author_norm = getattr(pr, "author", "") or ""
        if author_norm.startswith("app/"):
            author_norm = author_norm[4:]
        if author_norm.endswith("[bot]"):
            author_norm = author_norm[:-5]
        author_norm = author_norm.lower()

        if author_norm in ("dependabot", "renovate"):
            issues.append(
                f"NOTE: pending review request(s) for {', '.join(sorted(pending_reviewers))} "
                "on dependency-bot PR treated as informational (chores is CI-gated; ai-config#4473)"
            )
        else:
            issues.append(
                f"PR has pending review request(s) still in flight: {', '.join(sorted(pending_reviewers))}"
            )

    # Direct GitHub computed review decision check
    if review_decision in ("CHANGES_REQUESTED", "REJECTED"):
        issues.append(f"PR formal review decision is '{review_decision}'")

    # Track the latest formal review decision per author chronologically across all reviews
    author_latest_state: Dict[str, str] = {}
    for r in reviews:
        author = (r.get("author") or {}).get("login", "")
        state = r.get("state", "").upper()
        if author and state in ("CHANGES_REQUESTED", "REJECTED", "APPROVED"):
            author_latest_state[author] = state

    for author, state in author_latest_state.items():
        if state in ("CHANGES_REQUESTED", "REJECTED"):
            issues.append(f"PR has active formal review state '{state}' from {author}")

    # Collect automated review reports only (filtering out human/author disposition comments)
    all_items = []
    relayed: List[tuple] = []
    relay_rebuttals: List[Tuple[str, str, str]] = []
    copilot_answers: List[Tuple[str, str, str]] = []
    tie_released: Set[str] = set()
    superseded_replies = _superseded_agent_replies(comments, sha)
    for idx, c in enumerate(comments):
        body = c.get("body", "")
        author_login = (c.get("author") or {}).get("login", "")

        if is_ard_disposition_summary(body):
            continue

        # A rebuttal record answers a relayed reviewer; it is no verdict
        # (ai-config#6046). Only the maintainer's account posts one.
        record = relay_rebuttal_record(body)
        if record and (c.get("authorAssociation") or "").upper() in ("OWNER", "MEMBER"):
            relay_rebuttals.append((c.get("createdAt") or "", record[0], record[1]))
            continue

        # The answer to Copilot's one review is no verdict (ai-config#3033).
        # Only the maintainer's account posts one.
        if copilot_answer_sha(body) and (
            c.get("authorAssociation") or "").upper() in ("OWNER", "MEMBER"):
            copilot_answers.append(
                (c.get("createdAt") or "", c.get("authorAssociation") or "", body))
            continue

        # A workflow status notice is not a review, whoever posted it.
        if is_non_review_notice(body):
            continue

        author_assoc = (c.get("authorAssociation") or "").upper()
        identity = _reviewer_identity(body, author_login)
        is_relay = author_assoc in ("OWNER", "MEMBER") and _is_relay_identity(identity)
        is_bot_author = _is_bot_author(author_login) or (
            author_assoc in ("OWNER", "MEMBER")
            and identity not in (author_login, "unknown")
            and not is_relay
        )
        verdict = classify_verdict(body, "", author_login)

        # Automated reviews must be authored by a recognized bot author or contain a known review agent marker.
        # A comment that is neither from a bot account nor carrying a review agent marker is admitted
        # when it states a blocking (not-clean) verdict -- fail closed -- OR
        # when it is a STRUCTURED review report (headings plus a
        # Reviewed-Commit fingerprint) stating a clean verdict. Without the
        # second branch, one not-clean self-review round under a human login
        # pinned that identity's "latest" forever: later Ready-for-merge
        # rounds under the same account were dropped before
        # check_latest_verdict ever saw them, manufacturing a permanent
        # standing veto no ARDI round could clear (ai-config#2402, measured
        # on #2229's six-round sequence).
        #
        # The security invariant from #2308 is preserved by the QUORUM tag,
        # not by dropping the item: a non-bot clean may supersede that same
        # identity's own earlier not-clean, and may never count toward the
        # clean-review quorum that authorizes a merge -- body text still
        # buys no approval authority (see the unique_authors loop below).
        # A bare human comment quoting verdict phrases stays out entirely:
        # the structure test requires report headings AND a fingerprint,
        # which casual prose does not carry (#1798's guard, restated).
        if is_relay:
            # A relayed cross-model verdict (ai-config#5848): admitted under
            # the relayed reviewer's identity, clean or not, so its later
            # clean supersedes its earlier not-clean. Never quorum-eligible.
            all_items.append(("comment", c["createdAt"], body, "", "COMMENT", author_login, False))
            relayed.append(all_items[-1])
        elif is_bot_author:
            all_items.append(("comment", c["createdAt"], body, "", "COMMENT", author_login, True))
        elif (
            verdict == "clean"
            and _reviewer_identity(body, author_login) == author_login
            and (
                (
                    _named_review_head(body)
                    and (sha or "").lower().startswith(_named_review_head(body))
                )
                # The agent's own review, "Claude review ... at <head>"
                # with a Reviewed-Commit line (ai-config#5783).
                or _is_own_head_clean_review(body, author_login, sha)
            )
        ):
            # An agent that posts through the maintainer's login writes
            # `Independent review of head <sha>`, a review or read title
            # ending in `head <sha>`, or a review-data payload with a
            # commit_sha, and carries no report headings, so the
            # structured-body test below drops it. Left dropped, an earlier
            # not-clean from that login stood forever and blocked the PR
            # (epi202#4, 2026-11-02). A clean that names the CURRENT head
            # supersedes that login's earlier verdicts; it never counts
            # toward quorum, and a clean naming an older head is not
            # admitted. It is tested before the disclosed-reply skip: an
            # agent-posted free-model read of the head ends in the agent
            # footer, so that skip dropped its CLEAN while the same model's
            # earlier NOT CLEAN, which the skip keeps, stood (ai-config#6366).
            all_items.append(("comment", c["createdAt"], body, "", "COMMENT", author_login, False))
        elif idx in superseded_replies or _is_agent_disclosed_reply(body):
            # An agent's reply under the maintainer's login (an ARD
            # disposition, a rebuttal) is not the maintainer's verdict, even
            # when it quotes a reviewer's "Blocking" label. Without this skip
            # the quote vetoed the merge gate for good, and the only way out
            # was editing the agent's own comment (ai-config#4826). See
            # _is_agent_disclosed_reply for the evidence a skip needs. A
            # reply that reads as not-clean in its own words also leaves once
            # a later disclosed clean naming the head supersedes it
            # (ai-config#5283; see _superseded_agent_replies).
            continue
        elif verdict == "not-clean":
            all_items.append(("comment", c["createdAt"], body, "", "COMMENT", author_login, False))
        elif (
            verdict == "clean"
            and _is_structured_review_body(body)
            and _reviewer_identity(body, author_login) == author_login
        ):
            # The identity gate is load-bearing: without it, any commenter
            # could paste an agent marker (`**Claude finished review**`)
            # into a structured clean body and SUPERSEDE the real bot's
            # standing not-clean, since supersession keys on
            # _reviewer_identity over body text. Marker-free bodies
            # resolve to the poster's own login, so a non-bot clean can
            # clear only that same account's earlier verdicts.
            all_items.append(("comment", c["createdAt"], body, "", "COMMENT", author_login, False))

    for r in reviews:
        body = r.get("body", "")
        commit_oid = r.get("commit", {}).get("oid", "")
        state = r.get("state", "").upper()
        submitted_at = r.get("submittedAt", "")
        author_login = (r.get("author") or {}).get("login", "")
        author_assoc = (r.get("authorAssociation") or "").upper()
        # A formal review carries a real commit.oid, so admitting one attributes
        # it to HEAD with no body-content check. Scope admission to automated bot
        # authors, including CLI agents posting under human accounts
        # detected via strict body text markers, OR a blocking CHANGES_REQUESTED/REJECTED state
        # from any author.
        review_identity = _reviewer_identity(body, author_login)
        is_bot_author = _is_bot_author(author_login) or (
            author_assoc in ("OWNER", "MEMBER")
            and review_identity not in (author_login, "unknown")
            and not _is_relay_identity(review_identity)
        )
        if is_bot_author or state in ("CHANGES_REQUESTED", "REJECTED"):
            all_items.append(("review", submitted_at, body, commit_oid, state, author_login))

    # A reviewer the user waived by name neither blocks nor counts. Only items
    # from a bot account, or relayed by the repository's own members, leave. A
    # person's objection stands, also when its text carries a reviewer's marker.
    _REVIEWERS_SEEN.update(_reviewer_identity(it[2], it[5]).lower() for it in all_items)
    for name in sorted(_WAIVED_REVIEWERS):
        waived = [it for it in all_items
                  if _reviewer_identity(it[2], it[5]).lower() == name
                  and (_is_bot_author(it[5]) or it in relayed)]
        if waived:
            _WAIVED.append(f"reviewer {name} ({len(waived)} item(s))")
            all_items = [it for it in all_items if it not in waived]

    issues.extend(check_unanswered_review_request(comments, reviews, all_items))

    if not all_items:
        # Say WHY there is no review when the reason is knowable, because the
        # two cases look identical and need opposite responses. On a ready PR
        # this line means "the review has not arrived yet", and waiting is
        # correct. On a DRAFT it means the review workflow will never run, so
        # waiting is the wrong action forever -- measured on ai-config#3635,
        # which sat as a draft through seven review rounds and ten commits
        # while this exact message read as an ordinary pending state
        # (ai-config#3651).
        if getattr(pr, "is_draft", False):
            issues.append(
                f"No automated review found on PR #{pr_num}, and it is a "
                "DRAFT -- the review workflow does not run on drafts, so this "
                "will not resolve on its own. Mark it ready for review."
            )
        else:
            issues.append(f"No automated review comments or reviews found on PR #{pr_num}"
                          + _start_a_review_hint(pr))
        return False, issues

    def _lazy_rcs():
        rc = getattr(pr, "review_comments", None)
        if rc is None and hasattr(pr, "get_review_comments"):
            rc = pr.get_review_comments()
        return rc

    # Criterion 4, evaluated over the WHOLE review history rather than only the
    # items matching HEAD: a not-clean verdict at an earlier commit stands until
    # a later CLEAN from the SAME reviewer supersedes it. A later CLEAN from a
    # different reviewer does not (ai-config#2274).
    _verdict_ok, verdict_issues = check_latest_verdict(
        all_items,
        approved_authors={
            author for author, state in author_latest_state.items()
            if state == "APPROVED"
        },
        commit_activity=_commit_activity(pr),
        head_oid=sha,
        review_comments=_lazy_rcs,
        out_of_quota=_OUT_OF_QUOTA,
        relay_rebuttals=relay_rebuttals,
        copilot_answers=copilot_answers,
        tie_released=tie_released,
    )
    issues.extend(verdict_issues)

    # Match items evaluating the target HEAD commit SHA
    sha_short = sha[:7]

    matching_items = []
    for item in all_items:
        body = item[2]
        body_lower = body.lower()
        oid = item[3]

        # The structured `commit_sha` term IS live, though it is subsumed for
        # every ORDINARY payload: `sha_short` is the target sha's own
        # 7-character prefix, so a payload naming a >= 7-character prefix of the
        # target contains `sha_short` verbatim, and the `sha_short in
        # body_lower` disjunct below already matches it.
        #
        # What that argument misses -- and what an earlier cut deleted the term
        # over, calling it "provably" inert -- is that `json.loads` resolves
        # escapes, so the DECODED value need not appear in the raw body at all.
        # A payload carrying `"commit_sha": "abc\u0031234..."` decodes to a
        # match while the literal text reads `abc\u00312...`, which neither
        # substring disjunct sees.  Dropping the term made that case fail
        # closed (a real review stops counting as evaluating HEAD, reported as
        # "no review posted"), which is safe and still wrong.
        structured = extract_structured_review(body)
        struct_sha = str(structured.get("commit_sha", "")).strip().lower() if structured else ""
        sha_lower = sha.lower()
        is_struct_sha_match = bool(
            struct_sha and len(struct_sha) >= 7 and sha_lower.startswith(struct_sha)
        )
        # No `oid` term here either: `is_sha_match` is read only in the `else:`
        # arm below, where `oid` is falsy by construction, so an `oid`
        # comparison can never contribute -- and writing one reads as having
        # made formal-review OID matching case-insensitive, which
        # `is_match = (oid == sha)` in the `if oid:` arm is not.
        is_sha_match = bool(is_struct_sha_match or sha_short.lower() in body_lower or sha_lower in body_lower)
        if oid:
            # Formal reviews with an explicit commit OID must match the target HEAD SHA exactly
            is_match = (oid == sha)
        else:
            # An issue comment counts as evaluating HEAD if either:
            # (a) it references the SHA in its body (original logic), or
            # (b) it is from a bot author AND contains a "View run" link whose
            #     run's head_sha matches the target -- proving the reviewer was
            #     dispatched against this commit.  This resolves the reviewed
            #     commit from the run rather than from the comment body, which is
            #     what fully-clean.md prescribes.  Falls back to body-SHA scan
            #     when no run can be resolved (no link, or API failure).
            #     See Morrison-Lab/ai-config#1520, #1213.
            is_match = is_sha_match
            if not is_match:
                author_login = item[5] if len(item) > 5 else ""
                if _is_bot_author(author_login):
                    run_sha = _resolve_run_head_sha(body, repo, branch)
                    if run_sha == sha:
                        is_match = True

        if is_match:
            matching_items.append(item)

    if quorum <= 0:
        issues.append(f"Quorum size is {quorum}, but it must be at least 1. Failing closed.")
        return False, issues

    if not matching_items:
        issues.append(f"No review comment has been posted evaluating HEAD SHA {sha[:8]} yet"
                      + _start_a_review_hint(pr))
        return False, issues

    dated_matching = sorted(matching_items, key=lambda it: it[1] or "")
    latest_by_provider = {}
    for item in dated_matching:
        if classify_verdict(item[2], item[4], item[5] if len(item) > 5 else "") in ("clean", "not-clean") or _unresolved_finding_pattern(item[2]):
            provider = _reviewer_identity(item[2], item[5] if len(item) > 5 else "")
            latest_by_provider[provider] = item
    # A relayed reviewer whose not-clean verdict a second model's clean
    # released (ai-config#6046) no longer vetoes the head either.
    for provider in tie_released:
        latest_by_provider.pop(provider, None)
    matching_items = list(latest_by_provider.values())
    issues.extend(_payload_sha_notes(matching_items, sha))
    issues.extend(_past_end_notes(matching_items, repo, sha))

    has_findings = False
    for item in matching_items:
        body = item[2]
        state = item[4]
        author = item[5] if len(item) > 5 else ""
        if state in ("CHANGES_REQUESTED", "REJECTED"):
            has_findings = True
            issues.append(f"Matching review for SHA {sha[:8]} has state '{state}'")

        matched = _unresolved_finding_pattern(body)
        if matched:
            has_findings = True
            issues.append(
                f"Review comment for SHA {sha[:8]} contains findings "
                f"(matched pattern '{matched}')"
            )
        elif classify_verdict(body, state, author) == "not-clean":
            has_findings = True
            issues.append(f"Review comment for SHA {sha[:8]} explicitly blocks.")

    if not has_findings and not any(i for i in issues if not i.startswith("NOTE: ")):
        unique_authors = set()
        logins_with_markers = set()
        stubs = []
        without_payload = []
        for item in matching_items:
            # Quorum eligibility is carried from ADMISSION time (item[6]):
            # a non-bot item admitted for supersession only (#2402) must
            # never count toward the clean-review quorum, per #2308's
            # invariant that approval authority comes from author identity
            # and never from body text. Items without the flag predate it
            # and keep their previous (bot-pooled) eligibility.
            if len(item) > 6 and item[6] is False:
                continue
            if len(item) > 5 and classify_verdict(item[2], item[4], item[5]) == "clean":
                login = item[5]
                identity = _reviewer_identity(item[2], login)
                if item[4] != "APPROVED" and _is_bare_verdict_stub(item[2]):
                    stubs.append(identity)
                    continue
                if _lacks_required_payload(item[2], item[4], login):
                    without_payload.append(identity)
                    continue
                unique_authors.add(identity)
                if identity != login and identity != "unknown":
                    logins_with_markers.add(login)
        for login in logins_with_markers:
            if login in unique_authors:
                unique_authors.remove(login)

        if len(unique_authors) < quorum:
            for identity in stubs:
                issues.append(
                    f"The clean verdict from {identity} for SHA {sha[:8]} states no "
                    "summary, findings or review-data payload, so it is not "
                    "counted as a review. Re-run the review or post a "
                    "self-review with its reasoning (ai-config#3495).")
            for identity in without_payload:
                issues.append(
                    f"The clean verdict from {identity} for SHA {sha[:8]} has no "
                    "review-data payload, so it is not counted as a review. Re-run "
                    "the review, or have its author add the payload (ai-config#4402, "
                    "self-review-verdict-mechanics.md, \"Structured review data\").")
            if len(unique_authors) == 0 and quorum > 0:
                issues.append(f"No valid clean review found for HEAD SHA {sha[:8]}"
                              + (_start_a_review_hint(pr) or "."))
            elif quorum > 0:
                issues.append(f"Multi-provider quorum not met. Expected {quorum} distinct providers, found {len(unique_authors)} ({', '.join(unique_authors)}).")
        else:
            print(f"\u2713 Found {len(unique_authors)} clean review(s) evaluating HEAD SHA {sha[:8]}, meeting quorum of {quorum}.")
            run_cache: dict = {}
            if any(_opencode_ci_read(item, repo, sha, run_cache)
                   for item in matching_items):
                _CI_READ_SHA = sha.lower()

    # NOTE-prefixed issues are informational (unreadable-format warnings) and
    # do not block -- only real findings or missing reviews cause a failure.
    blocking = [i for i in issues if not i.startswith("NOTE: ")]
    return len(blocking) == 0, issues


# Printed just before the FULLY CLEAN line of a run with
# --reviewer-out-of-quota. block-merge-without-clean-checker.py credits that
# run's FULLY CLEAN line only when this line, naming the same PR and the full
# head SHA, is the one before it (ai-config#5959).
OUT_OF_QUOTA_CONFIRM = (
    "✓ out-of-quota waiver: clean adversarial self-review of "
    "{repo}#{num} HEAD {sha} is posted on the PR (ai-config#5959)")


def check_out_of_quota_self_review(pr) -> Tuple[Optional[str], List[str]]:
    """Under --reviewer-out-of-quota, require a clean self-review of the exact head.

    Ezra's decision card (2026-12-16, ai-config#5959): a run that declares a
    reviewer out of quota counts toward a merge only when a clean adversarial
    self-review of that exact head SHA is posted on the PR.

    Only PR comments and reviews a maintainer posted
    (``SELF_REVIEW_ASSOCIATIONS``) under an own-review title
    (``_OWN_REVIEW_TITLE_RE``: Claude, Self-, Independent or Adversarial
    review) that name the head by a prefix of 7 or more characters anywhere
    in the body are read. The latest of them titled "Adversarial review"
    must pass ``_self_review_problem``. Any other of them posted at or after
    its time that does not read as clean cancels the waiver; a later clean
    one does not. Times are parsed, not compared as strings, and an unreadable
    time fails closed.

    Returns (the confirmation line, or None; blocking issues). With no
    reviewer declared out of quota it returns (None, []).
    """
    if not _OUT_OF_QUOTA:
        return None, []
    head = (pr.head_sha or "").lower()
    items = ([(c.created_at, c.body, c.author_login, c.author_association)
              for c in pr.get_comments()]
             + [(r.submitted_at, r.body, r.author_login, r.author_association)
                for r in pr.get_reviews()])
    reviews, problem = [], "none was found"
    for when, body, login, assoc in items:
        body = body or ""
        if (assoc or "").upper() not in SELF_REVIEW_ASSOCIATIONS:
            continue
        first_line = next((ln for ln in body.splitlines() if ln.strip()), "")
        if not _OWN_REVIEW_TITLE_RE.match(first_line) or not _body_names_head(body, head):
            continue
        at = _comment_time({"createdAt": when})
        if at is None:
            reviews, problem = [], "one has a time this check cannot read"
            break
        reviews.append((at, body, login or "", first_line))
    reviews.sort(key=lambda r: r[0])
    adversarial = [r for r in reviews if _ADVERSARIAL_TITLE_RE.match(r[3])]
    if adversarial:
        chosen = adversarial[-1]
        at, body, login, _ = chosen
        why = _self_review_problem(body, login, head)
        # `>=`: one posted in the same second (a comment and a review tie)
        # counts as later, so a tie fails closed.
        later_open = [r for r in reviews
                      if r is not chosen and r[0] >= at
                      and classify_verdict(r[1], "", r[2]) != "clean"]
        if why is None and not later_open:
            return OUT_OF_QUOTA_CONFIRM.format(repo=pr.repo, num=pr.pr_num, sha=head), []
        if why is None:
            why = (f"a later self-review of the head ({later_open[-1][3].strip()!r}) "
                   "is not clean")
        problem = f"the latest one does not count: {why}"
    names = ", ".join(sorted(_OUT_OF_QUOTA))
    return None, [
        f"--reviewer-out-of-quota ({names}) waives a reviewer, so a clean "
        f"adversarial self-review of HEAD {head} must be posted on the PR by a "
        f"maintainer, and {problem}. Post the adversarial-reviewer subagent's "
        f"report with a title such as `## Adversarial review at {head[:8]}`, "
        f"Summary and Findings headings, the line `{CLEAN_VERDICT_LINE}`, a "
        f"`Reviewed-Commit: {head}` line with the full SHA, the review-data "
        "payload, and the agent "
        "disclosure footer (ai-config#5959)"]


# Inserted between "is FULLY CLEAN" and "on HEAD" when the caller passed
# --from-json, and the line drops its `! [stale-base rule]` tail, so it
# matches none of the hooks' FULLY CLEAN patterns: the merge gate's
# `is FULLY CLEAN on HEAD <sha>` and warn-merge-without-fully-clean.py's
# `is FULLY CLEAN ... [stale-base rule]` (ai-config#5959).
PAYLOAD_PASS_NOTE = "(scored from a --from-json payload; not merge evidence)"


# The clean verdict line of the adversarial-reviewer template. A bare "clean"
# under a Verdict heading reads as no verdict (ai-config#6878).
CLEAN_VERDICT_LINE = "### Verdict: Ready for merge"

# Who may post the self-review an out-of-quota waiver needs: the repository's
# own people, never a drive-by commenter or a bot (ai-config#5959).
SELF_REVIEW_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
# The waiver needs an ADVERSARIAL self-review (Ezra's card, 2026-12-16), so
# of the own-review titles only "Adversarial review" counts. A later
# own review of the head under any of those titles cancels it unless clean.
_ADVERSARIAL_TITLE_RE = re.compile(
    r"\A\s*(?:#{1,6}[ \t]+)?(?:\*\*)?[ \t]*Adversarial[ \t-]*(?:re-?)?review\b",
    re.IGNORECASE)


def _self_review_problem(body: str, login: str, head: str) -> Optional[str]:
    """Why *body* is not a clean adversarial self-review of full sha *head*, or None.

    It needs the agent disclosure footer, report structure
    (``_is_structured_review_body``), every ``Reviewed-Commit:`` line equal
    to the full head SHA, and a clean verdict by ``classify_verdict``, which
    reads the persona's "Ready for merge" as well as "Clean". A mention of
    the waived reviewer does not disqualify it.
    """
    first_line = next((ln for ln in body.splitlines() if ln.strip()), "")
    if not _ADVERSARIAL_TITLE_RE.match(first_line):
        return "its title does not open with `Adversarial review`"
    if not _AGENT_REPLY_FOOTER_RE.search(body):
        return "it does not end with the agent disclosure footer"
    if not _is_structured_review_body(body):
        return "it is not a structured review report"
    commits = [s.lower() for s in _REVIEWED_COMMIT_SHA_RE.findall(body)]
    if not commits or any(s != head for s in commits):
        return f"its Reviewed-Commit line is not the full head SHA {head}"
    verdict = classify_verdict(body, "", login)
    if not verdict:
        return ("no verdict could be read in it; state a clean one as the line "
                f"`{CLEAN_VERDICT_LINE}` (ai-config#6878)")
    if verdict != "clean":
        return "its verdict is not clean"
    if _lacks_required_payload(body, "", login):
        return "it has no review-data payload (ai-config#4402)"
    return None


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="check-pr-fully-clean.py",
        description="Verify that a pull request is fully clean (see shared/workflow/fully-clean.md).",
    )

    def non_negative_int(value):
        ivalue = int(value)
        if ivalue < 0:
            raise argparse.ArgumentTypeError(f"quorum must be >= 0, got {value}")
        return ivalue

    parser.add_argument("--quorum", type=non_negative_int, default=1, help="Number of distinct providers required to return a clean verdict at HEAD")
    parser.add_argument("pr_number", help="Pull request number to check")
    parser.add_argument(
        "--from-json", default="", metavar="FILE",
        help="Score a payload gathered by the agent instead of shelling out to "
             "`gh`. Use this in remote/web sessions, where the CLI does not "
             "exist (ai-config#2441). shared/workflow/fully-clean.md lists the "
             "payload keys and the MCP calls that fill them. When a remote "
             "session's GraphQL surface is pinned to a fixed operation set "
             "but plain REST is reachable (ai-config#2908), build FILE with "
             "`python3 scripts/build-pr-payload.py OWNER/REPO N FILE` instead "
             "of hand-transcribing MCP tool output.",
    )
    parser.add_argument(
        "-R", "--repo", default="", metavar="OWNER/REPO",
        help="Repository to check. Defaults to the current checkout's repository. "
             "Previously an extra argument here was silently ignored and the "
             "check-runs query always named Morrison-Lab/ai-config.",
    )
    parser.add_argument(
        "--annotations-read", action="append", default=[], metavar="ID[,ID...]",
        help="Repeatable; values accumulate (ai-config#4980). Check-run ids (or `all`, once every listed run's annotations "
             "were read) whose warning/notice annotations were fixed or "
             "explained as false positives (ai-config#4892).",
    )
    parser.add_argument(
        "--annotations-base", default=None, metavar="SHA|auto",
        help="Compare the head's warning and failure annotations with this "
             "commit's (`auto`: the base branch's tip, or the merge base while the "
             "tip's runs are unfinished), per check-run name, "
             "and set aside the runs whose annotations all appear there: they "
             "need no --annotations-read and no disposition. The NOTE line "
             "reports how many were set aside (ai-config#6972).",
    )
    parser.add_argument(
        "--reviewer-out-of-quota", action="append", default=[], metavar="NAME[,NAME...]",
        help="Repeatable; values accumulate. Reviewers (e.g. `copilot`) that "
             "are out of quota and cannot refresh a stale not-clean verdict. "
             "Such a verdict stops vetoing when another reviewer (agy, Claude) "
             "posted a clean verdict on the live head; it still vetoes if it "
             "is on the live head itself (ai-config#5064). With `opencode`, an "
             "OpenCode Code Review check that failed only because no review "
             "was produced (a timeout or lost backend) is not counted as red "
             "CI (ai-config#6976).",
    )
    parser.add_argument(
        "--waive-reviewer", action="append", default=[], metavar="NAME",
        help="Repeatable. A bot or relayed reviewer (as `per-reviewer:` names "
             "it) that the user waived by name for this PR. Its verdicts neither "
             "block nor count toward the quorum. Needs --waiver-words.",
    )
    parser.add_argument(
        "--waive-check-run", action="append", default=[], type=int, metavar="ID",
        help="Repeatable. One failed check run, by id, that the user waived by "
             "name for this PR. A re-run has a new id. Needs --waiver-words. A "
             "check the ruleset requires stays blocked, since GitHub refuses "
             "that merge itself.",
    )
    parser.add_argument(
        "--waiver-words", default="", metavar="TEXT",
        help="The user's own words, or the tapped option and its card's question, "
             "naming every reviewer and check waived. Whole names are matched, "
             "but not meaning: pass words that waive, never ones that refuse. "
             "A pass under a waiver "
             f"prints CLEAN EXCEPT WAIVED and exits {WAIVED_EXIT}, never FULLY "
             "CLEAN (ai-config#5046, #5566).",
    )
    parser.add_argument(
        "--mwr", action="store_true",
        help="Skip the review-verdict axis and keep every other gate, for a "
             "merge under a typed mwr or mwrs grant (ai-config#3946; the "
             "per-repository amwr marker is a later step of that issue, and "
             "this checker does not read it). Prints "
             "a MERGE-READY line, never the FULLY CLEAN line an mwc merge needs.",
    )
    return parser.parse_args(argv)


# Review items that still block under --mwr: a formal objection on the PR.
MWR_KEPT_REVIEW_PREFIXES = (
    "PR formal review decision is ",
    "PR has active formal review state ",
)

# The review workflow's `require-clean-verdict` job only restates the review
# verdict as a check run, so its failure is the axis --mwr skips, not CI
# (ai-config#6448). Only a completed failure of a job with that exact name
# is dropped; an in-progress or any other check run still blocks.
MWR_SKIPPED_CI_RE = re.compile(
    r"^Check run '(?:[^']*/ )?require-clean-verdict'.* completed with "
    r"conclusion 'failure'$")

# The CI an mwr merge still requires is defined under `.github/`, so a PR that
# edits it could make its own checks trivially green. mwr never merges one.
MWR_CI_DIR = ".github/"
# GitHub's pull-request files endpoint lists at most this many files.
PR_FILES_CAP = 3000
# The root AGENTS.md carries the per-repository amwr marker, which grants mwr
# for every PR in the repository. mwr never merges a change to it, so an mwr
# merge cannot switch the marker on (ai-config#3946).
MWR_AMWR_FILE = "agents.md"


def ci_workflows(pr) -> Dict[str, str]:
    """The workflow files on the PR's base commit, as path to text.

    Empty when the base has none. Raises RuntimeError, PayloadError or
    ValueError when they cannot be read.
    """
    if _FETCHER is not None:
        found = _FETCHER.payload.get("ci_workflows")
        if not isinstance(found, dict) or "error" in found or not all(
                isinstance(text, str) for text in found.values()):
            why = found.get("error") if isinstance(found, dict) else None
            raise PayloadError(f"payload 'ci_workflows': {why or 'missing or malformed'}")
        return found
    base = fetch(["gh", "api", f"repos/{pr.repo}/pulls/{pr.pr_num}", "--jq", ".base.sha"]).strip()
    tree = json.loads(fetch(["gh", "api", f"repos/{pr.repo}/git/trees/{base}?recursive=1"]))
    return {entry["path"]: fetch(["gh", "api", f"repos/{pr.repo}/contents/{entry['path']}?ref={base}",
                                  "-H", "Accept: application/vnd.github.raw+json"])
            for entry in workflow_entries(tree)}


def check_mwr_ci_edits(pr) -> List[str]:
    """Under --mwr, block a PR that changes any file under `.github/`, or a file
    that the base branch's workflows run from elsewhere (ai-config#5981).

    Fails closed: a file list that cannot be read, or that reaches the
    endpoint's cap, blocks too. A rename counts on both its old and new path.
    The cap is counted in entries, as the endpoint counts it.
    """
    try:
        entries = pr_file_entries(pr)
    except (RuntimeError, PayloadError) as exc:
        return [f"mwr could not read the PR's changed files ({exc}), so it cannot "
                f"rule out a change to the CI under {MWR_CI_DIR}; merge it under "
                "mwc instead (ai-config#3946)"]
    names = [n for entry in entries for n in entry]
    if not names:
        return [f"mwr read no changed files for this PR, so it cannot rule out a "
                f"change to the CI under {MWR_CI_DIR}; merge it under mwc instead "
                "(ai-config#3946)"]
    if len(entries) >= PR_FILES_CAP:
        return [f"the PR's file list reached the endpoint's cap ({PR_FILES_CAP}), "
                f"so mwr cannot rule out a change under {MWR_CI_DIR}; merge it "
                "under mwc instead (ai-config#3946)"]
    # A path that is `.github` itself (a submodule, or a file replacing the
    # directory) changes the CI as surely as a path under it.
    edits = sorted({n for n in names
                    if n.lower() == MWR_CI_DIR.rstrip("/") or n.lower().startswith(MWR_CI_DIR)})
    problems = []
    if edits:
        shown = ", ".join(edits[:5]) + (" ..." if len(edits) > 5 else "")
        problems.append(
            f"mwr cannot merge a PR that edits CI: it changes {shown}, and the CI "
            "it requires could be made green by the PR itself. Merge it under "
            "mwc, with a clean review (ai-config#3946)")
    if not edits:
        try:
            run_by_ci = ci_files(names, ci_workflows(pr), pr.repo)
        except (RuntimeError, PayloadError, ValueError) as exc:
            problems.append(
                f"mwr could not read the base branch's workflows ({exc}), so it cannot "
                "rule out a change to a script they run; merge it under mwc "
                "instead (ai-config#5981)")
        else:
            if run_by_ci:
                shown = ", ".join(run_by_ci[:5]) + (" ..." if len(run_by_ci) > 5 else "")
                problems.append(
                    f"mwr cannot merge a PR that edits what its own CI runs: it changes {shown}, "
                    "which the workflows run, load or name. Merge it under mwc, with a "
                    "clean review (ai-config#5981)")
    marker_edits = sorted({n for n in names if n.lower() == MWR_AMWR_FILE})
    if marker_edits:
        problems.append(
            f"mwr cannot merge a PR that changes the root {marker_edits[0]}, which "
            "holds the repository's amwr marker. Merge it under mwc, with a "
            "clean review (ai-config#3946)")
    return problems


def check_mwr_dismissed_reviews(pr) -> List[str]:
    """Under --mwr, block on any dismissed review.

    Dismissing a CHANGES_REQUESTED review removes it from the formal review
    decision, so without this an objection would vanish from an mwr run.
    """
    issues = []
    for review in pr.get_reviews():
        if review.state == "DISMISSED":
            who = review.author_login or "an unknown author"
            issues.append(f"PR has a dismissed review from {who}; mwr does not merge "
                          "past a dismissed review. Merge it under mwc (ai-config#3946)")
    return issues


def _auto_build_payload(repo: str, pr_number: str, mwr: bool = False) -> str:
    """Write a REST payload for *repo*#*pr_number* with build-pr-payload.py.

    The file is removed at interpreter exit. Returns its path.
    """
    import atexit
    import importlib.util
    import tempfile
    if not str(pr_number).isdigit():
        die(f"cannot build a REST payload: PR number {pr_number!r} is not an integer")
    spec = importlib.util.spec_from_file_location(
        "build_pr_payload", Path(__file__).resolve().parent / "build-pr-payload.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        payload = module.fetch_payload(repo, int(pr_number), module._token(), mwr=mwr)
    except module.PayloadBuildError as exc:
        die(f"build-pr-payload.py could not gather the payload: {exc}")
    fd, path = tempfile.mkstemp(prefix="pr-payload-", suffix=".json")
    atexit.register(lambda: Path(path).unlink(missing_ok=True))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    print(f"cloud container: built a REST payload ({path}) instead of using `gh` GraphQL",
          file=sys.stderr)
    return path


def _names(words: str, name: str, known: Iterable[str] = ()) -> bool:
    """Whether WORDS hold NAME whole: `build` is not in `preview-build-docs`.

    A longer KNOWN name is read first, so `validate (macos)` does not also name
    `validate`.
    """
    for longer in sorted((k for k in known if name in k and k != name), key=len, reverse=True):
        words = words.replace(longer, "\n")
    return re.search(rf"(?<![\w/-]){re.escape(name)}(?![\w/-]|\.\w)", words) is not None


def _waiver_problems(pr, words: str) -> List[str]:
    """Why a waiver on the command line cannot be used, as blocking items.

    A waiver that matched nothing is a typo or belongs to an earlier head, and
    one the user's words do not name was not given.
    """
    problems = []
    applied = " ".join(_WAIVED)
    said = " ".join(words.lower().split())
    runs = pr.get_check_runs()
    known = _REVIEWERS_SEEN | {r.name.lower() for r in runs}
    for name in sorted(_WAIVED_REVIEWERS):
        if f"reviewer {name} (" not in applied:
            problems.append(f"--waive-reviewer {name}: no verdict from a bot or relayed "
                            "reviewer of that name on this PR")
        if not _names(said, name, known):
            problems.append(f"--waiver-words does not name the reviewer {name}")
    for run_id in sorted(_WAIVED_RUNS):
        entry = next((w for w in _WAIVED if f"({run_id}, " in w), None)
        if entry is None:
            problems.append(f"--waive-check-run {run_id}: no failed check run with that id "
                            f"on HEAD {pr.head_sha[:8]}")
            continue
        run_name = entry[len("check run '"):entry.rindex("' (")].lower()
        if run_name in _WAIVED_REVIEWERS:
            problems.append(f"'{run_name}' is both a waived reviewer and a waived check run, "
                            "and one name in the words cannot cover two items: waive only one")
            continue
        failed = [r for r in runs if r.name.lower() == run_name
                  and (r.conclusion or "success") not in ("success", "neutral", "skipped")]
        if not (_names(said, str(run_id)) or len(failed) == 1
                and _names(said, run_name, known)):
            shared = f"; {len(failed)} failed runs share it, so give the id" * (len(failed) > 1)
            problems.append(f"--waiver-words does not name the check run '{run_name}' "
                            f"({run_id}){shared}")
    return problems


def main():
    global _FETCHER, _AUTO_PAYLOAD
    args = parse_args()
    _WAIVED_REVIEWERS.update(n.strip().lower() for n in getattr(args, "waive_reviewer", None) or [] if n.strip())
    _WAIVED_RUNS.update(getattr(args, "waive_check_run", None) or [])
    waiving = bool(_WAIVED_REVIEWERS or _WAIVED_RUNS)
    if waiving and args.mwr:
        die("--mwr and a waiver cannot be combined: --mwr already skips the review verdict")
    # A payload the caller supplied (not the cloud auto-build below) is never
    # merge evidence (ai-config#5959), so its pass line must not match the
    # FULLY CLEAN pattern on any channel, a relayed one included.
    caller_payload = bool(args.from_json)

    # A cloud container's proxy refuses GraphQL, so `gh pr view --json` always
    # fails there (ai-config#4220, #4722). Build the REST payload here instead
    # of exiting 2 with a recipe the agent must run by hand, so a thread can run
    # this checker with one command and no Remote Control hop.
    if (not args.from_json and args.repo
            and os.environ.get("CLAUDE_CODE_REMOTE") == "true"
            and (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))):
        _step("gathering the pull request over REST")
        args.from_json = _auto_build_payload(args.repo, args.pr_number, args.mwr)
        _AUTO_PAYLOAD = shutil.which("gh") is not None

    # Installed before resolve_repo, because repo resolution is itself one of
    # the `gh` reads the payload replaces.
    if args.from_json:
        try:
            _FETCHER = PayloadFetcher.from_file(args.from_json)
        except PayloadError as exc:
            die(str(exc))

    read_tokens = [
        tok.strip().lower()
        for value in (getattr(args, "annotations_read", None) or [])
        for tok in value.split(",")]
    if "all" in read_tokens:
        _ANNOTATIONS_READ.add("all")
    _ANNOTATIONS_READ.update(int(tok) for tok in read_tokens if tok.isdigit())
    global _ANNOTATIONS_BASE
    _ANNOTATIONS_BASE = (getattr(args, "annotations_base", None) or "").strip() or None
    _OUT_OF_QUOTA.update(
        tok.strip().lower()
        for value in (getattr(args, "reviewer_out_of_quota", None) or [])
        for tok in value.split(",")
        if tok.strip())
    pr_num = args.pr_number
    repo = resolve_repo(args.repo)

    # The resolved repo is printed rather than assumed, so a wrong-repo reading
    # is visible in the output instead of being inferable only from the branch
    # name in the next line.
    print(f"Checking ARDI / fully-clean status for {repo}#{pr_num}...")

    pr = get_pr_info(pr_num, repo)
    sha, branch, state, commit_date, review_decision = pr.head_sha, pr.branch, pr.state, pr.commit_date, pr.review_decision
    print(f"PR #{pr_num} ({branch}): state={state}, HEAD={sha[:8]} (committed {commit_date})")

    _step("check runs and their annotations")
    ci_ok, ci_issues = check_ci_runs(pr)
    _step("threads, feedback, suggestions and preview reports")
    threads_ok, thread_issues = check_review_threads(pr)
    feedback_ok, feedback_issues = check_maintainer_feedback(pr)
    _, suppressed_issues = check_copilot_suppressed(pr)
    _, suggestion_issues = check_review_suggestions(pr)
    _, preview_report_issues = check_preview_reports(pr)
    # Under an `mwr` grant (ai-config#3946: "Skip review, keep green CI",
    # Ezra 2026-11-19) a merge needs no clean review verdict and no quorum.
    # A formal CHANGES_REQUESTED or REJECTED still blocks: it is somebody's
    # recorded objection, not a missing approval. Every other axis still
    # runs: CI, annotations, unresolved threads, a maintainer's unanswered
    # feedback, base drift and required checks. The pass line differs from
    # the FULLY CLEAN line on purpose, so no `mwc` gate that keys on that
    # line can be satisfied by an mwr run.
    mwr = bool(getattr(args, "mwr", False))
    # The verdict below comes from the non-NOTE entries of all_issues, not
    # from the boolean check_review_comments returns, so filtering the issue
    # list is the whole of the --mwr change.
    _step("reviews")
    _, review_issues = check_review_comments(pr, args.quorum)
    waiver_line: Optional[str] = None
    if not mwr:
        waiver_line, waiver_issues = check_out_of_quota_self_review(pr)
        review_issues = review_issues + waiver_issues
    mwr_issues: List[str] = []
    if mwr:
        mwr_issues = check_mwr_ci_edits(pr) + check_mwr_dismissed_reviews(pr)
        review_issues = [i for i in review_issues if i.startswith(MWR_KEPT_REVIEW_PREFIXES)]
        skipped_ci = [i for i in ci_issues if MWR_SKIPPED_CI_RE.match(i)]
        ci_issues = [i for i in ci_issues if not MWR_SKIPPED_CI_RE.match(i)]
        review_issues.extend(
            f"NOTE: --mwr: not counted, since it restates the review verdict "
            f"(ai-config#6448): {i}" for i in skipped_ci)
        review_issues.append(
            "NOTE: --mwr: review verdicts and quorum were not evaluated (ai-config#3946); "
            "a pass under --mwr authorizes a merge only under an mwr or mwrs grant")
    _step("base branch and required checks")
    drift_ok, drift_issues = check_base_drift(pr)
    required_ok, required_issues = check_required_checks(pr)
    # Kept under --mwr too: the links are for whoever reads the PR, not a
    # review verdict that an mwr grant skips.
    _step("section links, preview, merge order and review claims")
    _, section_issues = check_section_links(pr)
    # Kept under --mwr too: Ezra reviews the rendered preview, not the diff.
    _, preview_issues = check_preview_deployed(pr)
    # Kept under --mwr too: an unviewed figure is no review verdict either.
    _, unviewed_issues = check_interactive_viewed(pr)
    # Kept under --mwr too: merge order is not a review verdict.
    _, blocker_issues = check_merge_blockers(pr)
    same_issue_notices = same_issue_pr_notes(pr)
    # Not read under --mwr, whose grant merges with no review at all.
    claim_issues = [] if mwr else check_review_claims(pr)

    all_issues = (ci_issues + thread_issues + feedback_issues + suppressed_issues + suggestion_issues
                  + preview_report_issues + review_issues
                  + mwr_issues + drift_issues + required_issues + section_issues
                  + preview_issues + unviewed_issues + blocker_issues
                  + same_issue_notices + claim_issues)

    # Inside a CI job whose own check run is on this head, some review items
    # describe the PR BEFORE that job posts anything: no review on this head
    # yet, or a standing not-clean verdict that may be the same reviewer's
    # previous round. A reviewer that copies those into its own verdict
    # re-posts that NOT_CLEAN forever (ai-config#4521). They still block,
    # since a merging agent needs them; the note says which kind they are and
    # leaves a human's change request or another reviewer's verdict standing.
    replaceable = [i for i in review_issues
                   if i.startswith(REVIEWER_REPLACEABLE_PREFIXES)]
    if repo in _OWN_JOB_ON_HEAD and replaceable:
        own, _ = _own_actions_job(repo)
        all_issues.append(
            f"NOTE: this script is running inside a CI job whose check run is "
            f"on this PR's head (Actions run {own[0]}, job {own[1]}). "
            f"{len(replaceable)} blocking review item(s) are a missing review "
            "on this head or a standing not-clean verdict. If this job is a "
            "reviewer and the not-clean verdict is its own earlier round, "
            "those items describe the PR before this job's output: render a "
            "fresh verdict on the diff rather than copying them into it. A "
            "human's change request and another reviewer's verdict are not "
            "covered by this and still stand (ai-config#4521)")

    if waiving:
        all_issues += _waiver_problems(pr, args.waiver_words)
        all_issues += [f"NOTE: WAIVED by the user: {item}" for item in _WAIVED]

    # NOTE-prefixed issues are informational (unreadable-format warnings) and
    # do not block -- only real findings or missing reviews cause a failure.
    notes = [i for i in all_issues if i.startswith("NOTE: ")]
    blocking = [i for i in all_issues if not i.startswith("NOTE: ")]

    if notes:
        print("\n\u2139\ufe0f Notes:")
        for n in notes:
            print(f"  - {n}")

    if blocking:
        print("\n\u274c PR is NOT fully clean:")
        for issue in blocking:
            print(f"  - {issue}")
        # When base drift is the only blocker, every other criterion already
        # passed on this head. Say so, so that a backlog of PRs behind one
        # new workflow on the base is not each given a main merge (and a
        # full CI cycle) long before its turn to merge (ai-config#6028).
        # Still exit 1: the head has not run the new gate.
        if all(i in drift_issues for i in blocking):
            base = pr.base_ref or "the base branch"
            waived_too = f" and what the user waived ({'; '.join(_WAIVED)})" if _WAIVED else ""
            print(f"\n\u23f8\ufe0f {repo}#{pr_num} is CLEAN EXCEPT BASE DRIFT{waived_too} on HEAD {sha[:8]}: "
                  f"merge {base} into it only when it is next to merge (ai-config#6028)")
        else:
            # Last, so output cut by `| tail` still says which PR was refused.
            print(f"\n\u274c {repo}#{pr_num} is NOT fully clean on HEAD {sha[:8]}")
        sys.exit(1)

    if mwr:
        # The full 40-character sha, so the merge hook can require equality
        # with the sha it pins rather than an 8-hex prefix (ai-config#3946).
        print(f"\n\u2705 {repo}#{pr_num} is MERGE-READY under mwr (review not evaluated) "
              f"on HEAD {sha}! [stale-base rule]")
        sys.exit(0)
    if waiving:
        # Worded and exited apart from a pass: no gate that reads the FULLY
        # CLEAN line or exit 0 may take a waived head for a clean one.
        unproved = f" {PAYLOAD_PASS_NOTE}" if caller_payload else ""
        print(f"\n\u26a0\ufe0f {repo}#{pr_num} is CLEAN EXCEPT WAIVED{unproved} on HEAD {sha}: "
              f"{'; '.join(_WAIVED)}. The merge still needs the user's waiver of the "
              "check (shared/workflow/strict-merge-policy.md)")
        sys.exit(WAIVED_EXIT)
    if waiver_line:
        # Directly before the FULLY CLEAN line, where the merge hook reads it.
        print(f"\n{waiver_line}")
    if caller_payload:
        print(f"\n\u2705 {repo}#{pr_num} is FULLY CLEAN {PAYLOAD_PASS_NOTE} on HEAD "
              f"{sha[:8]}")
        sys.exit(0)
    if (not waiver_line and _CI_READ_SHA
            and _CI_READ_SHA == (sha or "").lower()):
        # Directly before the FULLY CLEAN line, where the merge hooks read it
        # as the head's non-Claude read (gha#2294). Never beside a waiver
        # line, which takes the same slot.
        print(f"\n\u2713 non-Claude read: OpenCode CI review is CLEAN on "
              f"{repo}#{pr_num} HEAD {_CI_READ_SHA} (gha#2294)")
    print(f"\n\u2705 {repo}#{pr_num} is FULLY CLEAN on HEAD {sha[:8]}! [stale-base rule]")
    sys.exit(0)


def run_main() -> None:
    """Run main(), turning a failure to reach a verdict into exit 2."""
    # Unusable --from-json data must exit USAGE_EXIT, never 1. Exit 1 is this
    # script's "NOT fully clean" verdict, so a payload problem surfacing as 1
    # is indistinguishable from a finding about the PR -- the same conflation
    # the `gh`-missing guard in run_cmd exists to prevent (ai-config#2441).
    #
    # The catch is deliberately BROAD while --from-json is active, and narrow
    # otherwise. A hand-built payload reaches library code that assumes shapes
    # `gh` always produced, so a wrong-typed value raises AttributeError or
    # TypeError inside pull_request.py rather than PayloadError -- six such
    # shapes were measured landing on exit 1. Under --from-json no exception
    # can be a statement about the PR, so every one of them is a usage error.
    try:
        main()
    except SystemExit:
        raise
    except PayloadError as exc:
        die(f"--from-json payload is unusable: {exc}")
    except Exception as exc:  # noqa: BLE001 - see the comment above
        if _FETCHER is None:
            # A live read that failed (a 403 on check runs, say) reached no
            # verdict either, so it exits 2 too (ai-config#6810). `run_cmd`
            # raises RuntimeError for a failed read, so any other type is a
            # defect in this script and keeps its traceback.
            if type(exc) is not RuntimeError:
                raise
            die(
                f"Not verifiable: a read of GitHub failed. {exc}\n"
                "This is not a verdict about the PR. Fix the access named above, "
                "or re-run if the failure was temporary."
            )
        die(
            f"--from-json payload is unusable: {type(exc).__name__}: {exc}\n"
            "This is a defect in the payload's shape, not a verdict about the PR."
        )


if __name__ == "__main__":
    # A session's plugin copy can predate a fix to this script, and then keeps
    # failing a PR the fix clears (ai-config#6401).
    from live_copy import rerun_from_newer  # noqa: E402
    rerun_from_newer(__file__)
    from lib.provenance import print_provenance  # noqa: E402
    print_provenance(__file__)
    run_main()

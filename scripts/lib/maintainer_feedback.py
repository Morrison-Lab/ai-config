"""Maintainer feedback that no agent reply has answered yet (ai-config#4611, #5577).

A maintainer's comment, review or inline comment is feedback until a later
agent reply answers it; a push alone does not. `check-pr-fully-clean.py` calls this; the merge hook
`hooks/enforce-mwc-review-gate.py` keeps its own copy because a hook runs
without `scripts/lib` on its path, and
`scripts/test_maintainer_feedback.py` pins the two copies to the same verdicts,
and the three copies of the maintainer-login reader to the same logins.
"""

import functools
import json
import os
import subprocess
import sys
import re
from typing import Any, Dict, List, Set

# The cloud harness ends every comment it posts with this footer, and an agent
# that follows the harness and not the disclosure rule writes only it, so it
# marks agent authorship as well (ai-config#4785).
HARNESS_FOOTER = (r"_generated (?:by|with) \[claude code\]"
                  r"\(https://claude\.(?:ai/code|com/claude-code)\)_")

# The agent-disclosure marker an agent appends to a comment it posts under the
# maintainer's login.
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

# A bare merge grant or approval, not a request for change. One optional
# token, so no two quantifiers can match the same text.
EXEMPT_RE = re.compile(
    r"/?(?:ai-config:)?(?:mwc|maw|merge(?:[- ]it)?|lgtm|approved?"
    r"|looks good|ship it)(?: ?#?(?:all|\d+))?[.!]?",
    re.IGNORECASE,
)


# A review an agent posts under the maintainer's login is a review, not
# feedback to answer: it opens `Independent review of head <sha>` or carries a
# `<!-- review-data:` payload. Without this exemption the review of the current
# head was itself "feedback newer than the push" and blocked the PR it cleared
# (epi202#4, 2026-11-02). Its verdict is read by check_latest_verdict.
# A comment that opens with a review-claim marker (scripts/review-claim.py) only
# says that a review runs or has ended, so it answers nothing either (ai-config#4850).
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


def maintainer_logins() -> Set[str]:
    """Lowercased maintainer logins from `_configured_maintainers`."""
    raw = _configured_maintainers()
    return {x.strip().lower() for x in raw.split(",") if x.strip()}


def _words(line):
    """The words of one line, so Markdown marks, case and an ellipsis do not matter.
    A code-fence line holds none: "```suggestion" says nothing."""
    text = line.lstrip("> \t")
    return "" if text.startswith(("```", "~~~")) else " ".join(re.findall(r"\w+", text.lower()))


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


def unread_maintainer_feedback(pr_data: Dict[str, Any]) -> List[str]:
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
        if not text or AGENT_AUTHORSHIP_RE.search(body) or EXEMPT_RE.fullmatch(text) \
                or REVIEW_COMMENT_RE.search(body):
            continue
        opening = (_own_lines(text) or [text])[0].lstrip("> ")[:80]
        found.append(f'{kind} by {login} at {when}, opening "> {opening}"')
    return found

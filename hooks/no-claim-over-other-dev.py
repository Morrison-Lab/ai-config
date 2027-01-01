#!/usr/bin/env python3
"""PreToolUse guard: a claim comment on an issue or PR another developer holds.

## The rule

Ezra, 2026-12-02: "always make sure to deconflict with other devs on prs and
issues" (ai-config#6386).

`shared/workflow/claim-pr.md` and `gi` step 4 already deconflict AGENT
sessions: they read `hold off` claim comments and linked open PRs. Other
PEOPLE rarely post an agent-style claim. Their signals are an assignment, an
open PR that references the issue, a PR they opened, or a plain "I'll take
this" comment. Nothing read the assignment or the plain comment before a
session claimed work, and `hooks/no-pr-work-without-claim.py` (the
commit-time claim guard) was unregistered on 2026-10-01 with the other push
guards (#4177). So this guard sits where work starts, on the claim comment
itself, not on a push.

## What it does

Matches a claim comment, the observable start of work under `claim-pr`:

  * Bash `gh issue comment <N>` / `gh pr comment <N>` (an optional
    `-R/--repo owner/repo`; otherwise the checkout's `origin`), whose body
    is a `claim-pr` claim (below);
  * Bash `gh api .../issues/<N>/comments` that posts such a body, the form
    cloud sessions use (`scripts/lib/api_comment_post.py`, ai-config#7949);
  * `mcp__github__add_issue_comment` with such a body.

It reads the target from the forge and DENIES when another developer holds
it. "Another developer" is any login that is neither the invoking user (the
`gh api user` login, `DECONFLICT_SELF_LOGINS`, and the owner logins
`memories/reviewing-prs.md` names) nor a bot. A developer holds the target
when:

  * it is assigned, and no assignee is the invoking user;
  * it is a PR they opened, and no assignee is the invoking user
    (the PR scope rule, `shared/workflow/pr-scope.md`);
  * it is an issue with an OPEN pull request of theirs whose title or body
    closes it (`Closes #N` from this repository, `Closes owner/repo#N` from
    another); a bare mention holds nothing;
  * a comment of theirs in the last CLAIM_DAYS days says they are taking it,
    with no later comment of theirs releasing it.

What counts as a claim differs by author. The agent's own body opens as a
claim ("Claimed: working on this now", `is_opening_claim`), or it holds
`claim-pr`'s invariant: a working-on clause whose subject is absent, "I", or
the agent named in capitalized words with an optional session label ("Claude
Code CLI (local session) is working on this", not "Thanks for working on
this", "Alice is working on this" or "Claude Code confirms Alice is working
on this") and a
"please hold off" request, or a retired "paws off until I'm done". So "I'll
hold off until you finish" and "Taking this to the user" are not claims.
Another person's comment must say it in the first person, with the item as an
object that ends the clause (PERSON_CLAIM: "I'll take this", "I'm on it",
"Assigning myself", not "I'll take a look" or "I'll take this offline"), or
carry the agent marker and the agent invariant, where the agent may be any
tool that names its session ("Codex CLI (local session) is working on this").
Either way a question (ends in
`?`) or a conditional ("If nobody else does, I'll take this") is not a
claim, code and blockquoted lines are not the author's words, and neither
is a match with a negation ("not", "n't", "no longer", "anymore") before it in
the same clause, so "Is anyone working on this?" never denies while "I'm
working on it, don't merge yet" does.

A body file and a single-quoted body are literal text. A double-quoted or bare
body built from `$(...)`, backticks or a variable is unreadable, except exactly
`"$(cat <<TAG ... TAG)"`, whose heredoc text is read (in `gh ... comment` only, not in `gh api`). An unreadable body (also
a body file not yet on disk, or stdin) gets the same reads but only a warning,
since it may not be a claim.

## What it does not do

It does not see a person who is working without saying so on the forge (an
unpushed branch, a chat message). It does not read GitLab. These pass
silently: a `gh api` POST whose issue number is a variable, the URL form of
`gh issue comment`, `gh pr comment` with no number (the current branch's PR),
a `gh ... comment` (not a `gh api` POST) behind `command`, `env VAR=1`,
`timeout 30`, `xargs`, `bash -c '...'` or an absolute path, or wrapped in
`$(...)` or in a `( ... )` subshell, and a claim posted from inside a script such as
`skills/pr-on-claim/pr-on-claim.sh`. Assigning the invoking user clears only
the assignment and PR-author signals: a person's open closing PR or a recent claim comment
still denies, since an assignment made by someone else does not say the
person stopped. Blockquoted lines and code (fenced, indented, or inline) in a
person's comment are not their words, so a quote of an old claim holds
nothing. A person's claim older than CLAIM_DAYS is
treated as lapsed; that window is a judgment, since person claims carry no
2-hour expiry the way agent claims do. A later comment of theirs that says
RELEASE as a statement ("I'm releasing this", "unclaiming", "it's all yours")
and claims nothing ends that person's claim. Claim wording is a fixed list, so
"I'll fix this up later" or an unusual phrasing passes; that is the cheap
direction. A heredoc body line that begins with its own tag ("EOF is fine")
ends the sibling parser's heredoc early, so such a claim only warns.

Why a deny and not a warning: the action it refuses is cheap to redo (one
comment) once the user decides, while a claim over someone else's work leads
straight to duplicated or overwritten commits, which nothing later catches
now that the push guards are off.

## Failure policy

Fails OPEN, with a visible note in `additionalContext` and on stderr, when
`gh` is missing, a read fails, the repo cannot be named, or the time budget
runs out: a silent open is indistinguishable from a guard that never ran
(`shared/principles/fail-fast.md`).

## The override

`ALLOW_CLAIM_OVER_OTHER_DEV=1`, as an env prefix on the `gh ... comment`
itself, an `export` that opens the command, or in the process environment.
Use it when the user named this item for you or the other developer handed it
over, and say which in the claim.

`DECONFLICT_GH_CMD` replaces the `gh` executable (shlex-split) and
`DECONFLICT_NOW` fixes "now" as an ISO timestamp; tests use both.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"no-claim-over-other-dev: cannot load scripts/lib/sibling.py "
          f"({_exc}); not evaluating", file=sys.stderr)
    load_sibling = None

# The claim-comment parser (command positions, positional issue number, body
# extraction, claim cues), shared so the two hooks agree on what a claim is.
# Loaded lazily: this hook runs on every Bash call, and most carry no comment.
_claim = None


def claim_parser():
    global _claim
    if _claim is None and load_sibling:
        _claim = load_sibling(__file__, "warn-claim-without-comments-read.py",
                              "_sib_deconflict_claim")
    return _claim

# The comment-text judgments: what claims an item and what releases it.
from claim_text import (  # noqa: E402
    is_opening_claim, is_person_claim, is_release, own_words)

OVERRIDE = "ALLOW_CLAIM_OVER_OTHER_DEV"
BASH_TOOL_NAMES = ("Bash", "bash", "run_command", "execute_command",
                   "terminal", "shell")
MCP_COMMENT_TOOLS = ("mcp__github__add_issue_comment",)
CLAIM_DAYS = 14
TOTAL_BUDGET = 20.0
_DEADLINE = [None]
BOT_LOGINS = {"github-actions", "copilot", "claude", "dependabot",
              "copilot-pull-request-reviewer"}
# Unreadable only in an inline double-quoted or bare body; a single-quoted
# body or a body file is literal text.
UNREAD_BODY = re.compile(r"\$\(|`|\$\{?[A-Za-z_]")
# `--body "$(cat <<'EOF' ... EOF)"`: the parser strips the heredoc and leaves
# CAT_PLACEHOLDER in the token; CAT_HEREDOC reads the text from the raw command.
CAT_PLACEHOLDER = re.compile(r"\"?\$\(\s*cat\s*\)\"?")
CAT_HEREDOC = re.compile(
    r"\$\(\s*cat\s+<<-?\s*(['\"]?)(\w+)\1(\r*)(?!\r)[^\n]*\n(?P<text>.*?)\n[ \t]*\2\3[ \t]*$",
    re.S | re.M)
# The override counts only as a leading `export` of the whole command, or in
# the env-prefix of the matched `gh ... comment` itself (checked per match).
OVERRIDE_EXPORT = re.compile(
    r"\A\s*export\s+(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*" + OVERRIDE + r"=1\b")
OVERRIDE_IN_PREFIX = re.compile(r"\b" + OVERRIDE + r"=1\s")
RX_GH_PR_COMMENT = re.compile(
    r"(?:^|[;&|\n])\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*gh\s+pr\s+comment\b",
    re.I | re.M)
RX_ANY_COMMENT = re.compile(r"\bgh\s+(?:issue|pr)\s+comment\b")
RX_ORIGIN = re.compile(
    r"github\.com[\w.-]*[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")

# The refusal text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_MESSAGE = os.path.join(HERE, "messages", "no-claim-over-other-dev.md")
DENY_FALLBACK = ("Refused: this posts a claim on {kind} {repo}#{number}, "
                 "which another developer holds.\n\n{signals}\n\n"
                 "{override}=1 clears this refusal (ai-config#6386).")


def deny_text(**fields):
    """The refusal, read from DENY_MESSAGE; DENY_FALLBACK if it is missing."""
    try:
        with open(DENY_MESSAGE, encoding="utf-8") as fh:
            return fh.read().format(**fields)
    except (OSError, KeyError, ValueError, IndexError) as exc:
        print(f"no-claim-over-other-dev: cannot read {DENY_MESSAGE} ({exc}); "
              f"using the short refusal", file=sys.stderr)
        return DENY_FALLBACK.format(**fields)


def emit(decision=None, reason=None, context=None):
    spec = {"hookEventName": "PreToolUse"}
    if decision:
        spec["permissionDecision"] = decision
        spec["permissionDecisionReason"] = reason
    if context:
        spec["additionalContext"] = context
    print(json.dumps({"hookSpecificOutput": spec}))


def warn_open(message):
    """Visible fail-open: stderr plus context, never a silent allow."""
    print(f"no-claim-over-other-dev: {message}", file=sys.stderr)
    emit(context=f"no-claim-over-other-dev could not check for other "
                 f"developers: {message}. Allowed; read the item's "
                 f"assignees, linked PRs and recent comments by hand before "
                 f"claiming it.")


def parse_time(stamp):
    try:
        return datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None


def now():
    fixed = os.environ.get("DECONFLICT_NOW")
    return parse_time(fixed) if fixed else datetime.now(timezone.utc)


def run(argv, cwd=None):
    timeout = 8.0
    if _DEADLINE[0] is not None:
        timeout = min(timeout, _DEADLINE[0] - time.monotonic())
    if timeout <= 0:
        raise TimeoutError(f"the hook's {TOTAL_BUDGET}s budget is spent")
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                          timeout=timeout)


def decode_pages(text):
    """`--paginate` prints one JSON value per page; join list pages."""
    items, single, pos = [], None, 0
    decoder = json.JSONDecoder()
    while True:
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text):
            return items if single is None else single
        page, pos = decoder.raw_decode(text, pos)
        if isinstance(page, list):
            items.extend(page)
        else:
            single = page


def gh_json(path, paginate=False):
    """GET `path` through `gh api`; raises on failure (caller fails open)."""
    cmd = shlex.split(os.environ.get("DECONFLICT_GH_CMD", "gh"))
    r = run([*cmd, "api", *(["--paginate"] if paginate else []), path])
    if r.returncode != 0:
        raise RuntimeError(f"gh api {path} failed: {r.stderr.strip()[:200]}")
    return decode_pages(r.stdout)


def owner_aliases():
    """The owner logins `memories/reviewing-prs.md` names as one person."""
    path = os.path.join(os.path.dirname(HERE), "memories", "reviewing-prs.md")
    try:
        with open(path, encoding="utf-8") as fh:
            lines = [ln for ln in fh if "opened by me (" in ln]
    except OSError:
        return set()
    return set(re.findall(r"`([\w-]+)`", lines[0])) if lines else set()


def self_logins():
    """Lower-cased logins that count as the invoking user."""
    raw = os.environ.get("DECONFLICT_SELF_LOGINS", "")
    logins = {s.strip() for s in raw.split(",") if s.strip()}
    logins |= owner_aliases()
    try:
        me = gh_json("user")
    except Exception:
        me = None
    if isinstance(me, dict) and me.get("login"):
        logins.add(me["login"])
    elif not raw.strip():
        # Without the caller's own login, their own assignment reads as
        # someone else's; fail open rather than deny on it.
        raise RuntimeError("cannot read the invoking user's login "
                           "(`gh api user`)")
    return {s.lower() for s in logins}


def is_bot(user):
    if not isinstance(user, dict) or not user.get("login"):
        return True
    login = user["login"].lower()
    return (user.get("type") == "Bot" or login.endswith("[bot]")
            or login in BOT_LOGINS)


def is_other_dev(user, me):
    return not is_bot(user) and user["login"].lower() not in me


def assignment_signals(item, me):
    """Signals from the assignees and, for a PR, its author."""
    assignees = [a for a in (item.get("assignees") or [])
                 if isinstance(a, dict)]
    if any((a.get("login") or "").lower() in me for a in assignees):
        return []
    signals = []
    others = [a["login"] for a in assignees if is_other_dev(a, me)]
    if others:
        signals.append(f"  * it is assigned to {', '.join(others)}")
    author = item.get("user") or {}
    if item.get("pull_request") is not None and is_other_dev(author, me):
        signals.append(f"  * it is a pull request {author['login']} opened "
                       f"(shared/workflow/pr-scope.md)")
    return signals


def linked_pr_signals(base, me):
    """Open PRs by other developers that close this issue.

    A PR that only mentions it ("see also #5") holds nothing; only a closing
    keyword in its title or body counts (GraphQL's closing references are
    not reachable in every session).
    """
    signals = []
    parts = base.split("/")
    this_repo = f"{parts[1]}/{parts[2]}".lower()
    number = parts[-1]
    closes = re.compile(
        r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+"
        r"(?:([\w.-]+/[\w.-]+))?#" + number + r"\b", re.I)
    for ev in gh_json(f"{base}/timeline?per_page=100", paginate=True):
        ev = ev if isinstance(ev, dict) else {}
        src = (ev.get("source") or {}).get("issue") or {}
        text = f"{src.get('title') or ''}\n{src.get('body') or ''}"
        src_repo = "/".join((src.get("repository_url") or "")
                            .rstrip("/").split("/")[-2:]).lower()
        # An unqualified "#N" closes the PR's own repository's #N.
        if not any((m.group(1) or src_repo or this_repo).lower() == this_repo
                   for m in closes.finditer(text)):
            continue
        if (ev.get("event") != "cross-referenced"
                or src.get("pull_request") is None
                or src.get("state") != "open"
                or not is_other_dev(src.get("user"), me)):
            continue
        signals.append(f"  * open PR #{src.get('number')} by "
                       f"{src['user']['login']} references it "
                       f"({src.get('html_url', '')})")
    return signals


def live_claim(comments):
    """The person's latest claim comment not followed by a release, or None."""
    claim = None
    for c in sorted(comments, key=lambda c: c.get("created_at") or ""):
        body = own_words(c.get("body") or "")
        if is_person_claim(body):
            claim = c
        elif is_release(body):
            claim = None
    return claim


def comment_signals(base, me):
    """Recent unreleased claim comments from other developers."""
    by_login = {}
    for c in gh_json(f"{base}/comments?per_page=100", paginate=True):
        if isinstance(c, dict) and is_other_dev(c.get("user"), me):
            by_login.setdefault(c["user"]["login"], []).append(c)
    cutoff = now() - timedelta(days=CLAIM_DAYS)
    signals = []
    for login, comments in by_login.items():
        claim = live_claim(comments)
        when = parse_time(claim.get("created_at")) if claim else None
        if when is None or when < cutoff:
            continue
        signals.append(f"  * {login} said they are taking it on "
                       f"{claim['created_at']} ({claim.get('html_url', '')})")
    return signals


def other_dev_signals(owner, repo, number, me):
    """(kind, signals): who other than the invoking user holds the item."""
    base = f"repos/{owner}/{repo}/issues/{number}"
    item = gh_json(base)
    if not isinstance(item, dict):
        raise RuntimeError("unexpected issue payload")
    is_pr = item.get("pull_request") is not None
    signals = assignment_signals(item, me)
    if not is_pr:
        signals += linked_pr_signals(base, me)
    signals += comment_signals(base, me)
    return ("pull request" if is_pr else "issue"), signals


def origin_repo(cwd):
    try:
        r = run(["git", "remote", "get-url", "origin"], cwd=cwd)
    except (OSError, TimeoutError):
        return None
    m = RX_ORIGIN.search(r.stdout.strip()) if r.returncode == 0 else None
    return (m.group(1), m.group(2)) if m else None


GLUED = object()
NO_FLAG = object()


def body_source(rest):
    """('file' | 'inline', raw value) from the flag walk, GLUED, or None.

    The walk reads flags in order, so a flag named inside a quoted body is
    text. A value glued to the next word (`'I'\\''m here'`, or
    `--body="a b"`, which the tokenizer cuts at the space) is one shell word
    this tokenizer splits, so it is GLUED (unreadable).
    """
    found = list(claim_parser().RX_TOKEN.finditer(rest))
    for i, m in enumerate(found):
        token = m.group(0)
        nxt = found[i + 1] if i + 1 < len(found) else None
        kind = value = None
        prefix = ""
        if token in ("-b", "--body") and nxt is not None:
            kind, value = "inline", nxt
        elif token in ("-F", "--body-file") and nxt is not None:
            kind, value = "file", nxt
        elif token.startswith(("--body=", "--body-file=")):
            kind = "file" if token.startswith("--body-file=") else "inline"
            value, prefix = m, token.split("=", 1)[0] + "="
        if value is None:
            continue
        text = value.group(0)[len(prefix):]
        glued = value.end() < len(rest) and not rest[value.end()].isspace()
        if glued or (text[:1] in "'\"" and (len(text) < 2
                                             or text[-1] != text[0])):
            return GLUED
        return kind, text
    return None


def read_body_file(raw, cwd):
    """A body file's text, or None (stdin, unreadable, built path)."""
    path = raw[1:-1] if raw[:1] == "'" else raw.strip('"')
    if path == "-" or UNREAD_BODY.search(path if raw[:1] != "'" else ""):
        return None
    path = path if os.path.isabs(path) else os.path.join(cwd, path)
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def comment_body(rest, cwd, heredoc):
    """The body a `gh ... comment` would post, or None when unreadable.

    A body file is literal text, and so is a single-quoted body. A
    double-quoted or bare body built from `$(...)`, backticks or a variable
    is unreadable, except exactly `"$(cat <<TAG ... TAG)"`, whose text is
    `heredoc` (None when it cannot be tied to this post).
    """
    source = body_source(rest)
    if source is None or source is GLUED:
        return None
    kind, raw = source
    if kind == "file":
        return read_body_file(raw, cwd)
    if raw.startswith("'"):
        return raw[1:-1] if len(raw) > 1 and raw.endswith("'") else None
    if CAT_PLACEHOLDER.fullmatch(raw):
        return heredoc
    text = raw[1:-1] if len(raw) > 1 and raw[0] == raw[-1] == '"' else raw
    return None if UNREAD_BODY.search(text) else text


def repo_flag(rest):
    """The `-R/--repo` target, None when unparseable, NO_FLAG when absent."""
    parser = claim_parser()
    tokens = [t.strip("\"'") for t in parser.RX_TOKEN.findall(rest)]
    skip = False
    for i, token in enumerate(tokens):
        if skip:
            skip = False
        elif token in ("-R", "--repo") and i + 1 < len(tokens):
            return parse_repo(tokens[i + 1])
        elif token.startswith(("--repo=", "-R=")):
            return parse_repo(token.split("=", 1)[1])
        elif token in parser.VALUE_TAKING_FLAGS:
            skip = True
    return NO_FLAG


def parse_repo(value):
    """(owner, repo) from `OWNER/REPO`, `github.com/OWNER/REPO` or a URL."""
    m = re.fullmatch(r"(?:https?://)?(?:github\.com/)?([\w-]+)/([\w.-]+?)"
                     r"(?:\.git)?/?", value, re.I)
    return (m.group(1), m.group(2)) if m else None


def inert_spans(text):
    """Spans the shell does not run: quoted text and `#` comments.

    A `gh ... comment` inside one is text, not a post. The scan keeps shell
    quote state, so an apostrophe inside double quotes or a comment opens
    nothing.
    """
    spans, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "'":
            end = text.find("'", i + 1)
            end = n if end < 0 else end + 1
        elif c == '"':
            end = i + 1
            while end < n and text[end] != '"':
                end += 2 if text[end] == "\\" else 1
            end = min(end + 1, n)
        elif c == "#" and (i == 0 or text[i - 1] in " \t\n;&|("):
            end = text.find("\n", i)
            end = n if end < 0 else end
        else:
            i += 1
            continue
        spans.append((i, end))
        i = end
    return spans


def bash_targets(command, cwd):
    """Yield ((owner, repo) or None, number, body or None) per comment post.

    A post whose own env prefix sets the override is skipped, and so is one
    quoted inside another command's argument (a body that mentions gh).
    """
    parser = claim_parser()
    # A backslash-newline continues the line; join it so -R and the body on
    # a continued line stay with their command.
    text = parser.strip_heredocs(command).replace(chr(92) + "\n", " ")
    quoted = inert_spans(text)
    docs = cat_heredocs(command)
    if len(docs) != len(CAT_PLACEHOLDER.findall(text)):
        docs = []
    matches = list(parser.RX_GH_ISSUE_COMMENT.finditer(text))
    matches += list(RX_GH_PR_COMMENT.finditer(text))
    for match in sorted(matches, key=lambda m: m.start()):
        at = match.end() - 1
        if (OVERRIDE_IN_PREFIX.search(match.group(0))
                or any(a <= at < b for a, b in quoted)):
            continue
        rest = parser._command_rest(text, match.end())
        number = parser._positional_number(rest)
        if number is None:
            continue
        flag = repo_flag(rest)
        target = origin_repo(cwd) if flag is NO_FLAG else flag
        index = len(CAT_PLACEHOLDER.findall(text[:match.end()]))
        heredoc = docs[index] if index < len(docs) else None
        yield target, number, comment_body(rest, cwd, heredoc)


def cat_heredocs(command):
    """The text of each `$(cat <<TAG ... TAG` in the raw command, in order."""
    # `<<-` strips leading tabs before the text is posted.
    return [re.sub(r"(?m)^\t+", "", m["text"]) if "<<-" in m.group(0)
            else m["text"] for m in CAT_HEREDOC.finditer(command)]


def api_targets(command, cwd):
    """The same triples for each comment posted through `gh api`."""
    from api_comment_post import HERE, HINT, api_comment_posts
    if not HINT.search(command):
        return []
    return [(origin_repo(cwd) if target == HERE else target, number, body)
            for argv, target, number, body in api_comment_posts(command, cwd)
            if f"{OVERRIDE}=1" not in argv]


def mcp_targets(ti):
    number = str(ti.get("issue_number") or ti.get("issueNumber") or "")
    if ti.get("owner") and ti.get("repo") and number.isdigit():
        return [((ti["owner"], ti["repo"]), number, ti.get("body"))]
    return []


def collect_targets(payload):
    """The comment posts this call makes, or None when it is not in scope."""
    tool = payload.get("tool_name")
    ti = payload.get("tool_input")
    ti = ti if isinstance(ti, dict) else {}
    if tool in MCP_COMMENT_TOOLS:
        return mcp_targets(ti)
    command = ti.get("command") if tool in BASH_TOOL_NAMES else None
    if not isinstance(command, str) or OVERRIDE_EXPORT.search(command):
        return None
    cwd = payload.get("cwd") or os.getcwd()
    found = api_targets(command, cwd)
    if RX_ANY_COMMENT.search(command):
        if claim_parser() is None:
            raise RuntimeError("the sibling claim parser could not be loaded")
        found += bash_targets(command, cwd)
    return found


def judge(target, number, body, me_cache):
    """('deny'|'warn'|'error'|None, text) for one comment post."""
    if body is not None and not is_opening_claim(own_words(body)):
        return None, ""
    if target is None:
        return "error", f"cannot tell which repository #{number} is in"
    owner, repo = target
    try:
        if "me" not in me_cache:
            me_cache["me"] = self_logins()
        me = me_cache["me"]
        kind, signals = other_dev_signals(owner, repo, number, me)
    except Exception as exc:
        return "error", f"{owner}/{repo}#{number}: {type(exc).__name__}: {exc}"
    if not signals:
        return None, ""
    text = deny_text(kind=kind, repo=f"{owner}/{repo}", number=number,
                     signals="\n".join(signals), override=OVERRIDE)
    return ("deny" if body is not None else "warn"), text


def evaluate(payload):
    """None (silent), or a dict of emit() kwargs, or {'open_error': ...}."""
    if os.environ.get(OVERRIDE) == "1":
        return None
    try:
        targets = collect_targets(payload)
    except RuntimeError as exc:
        return {"open_error": str(exc)}
    found = {"deny": [], "warn": [], "error": []}
    me_cache = {}
    for target, number, body in targets or []:
        verdict, text = judge(target, number, body, me_cache)
        if verdict:
            found[verdict].append(text)
    if found["deny"]:
        return {"decision": "deny", "reason": "\n\n".join(found["deny"])}
    if found["warn"]:
        return {"context": "This comment's body could not be read, so it may "
                           "not be a claim. If it is:\n\n"
                           + "\n\n".join(found["warn"])}
    if found["error"]:
        return {"open_error": "; ".join(found["error"])}
    return None


def main():
    _DEADLINE[0] = time.monotonic() + TOTAL_BUDGET
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"no-claim-over-other-dev: unreadable hook input ({exc})",
              file=sys.stderr)
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        result = evaluate(payload)
    except Exception as exc:
        warn_open(f"could not evaluate ({type(exc).__name__}: {exc})")
        return 0
    if result is None:
        return 0
    if "open_error" in result:
        warn_open(result["open_error"])
        return 0
    emit(result.get("decision"), result.get("reason"), result.get("context"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

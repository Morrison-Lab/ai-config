#!/usr/bin/env python3
"""Stop-hook guard: catch opening a PR without requesting a reviewer.

Opening a PR auto-triggers the repo's *own* review workflow, so review
genuinely is in motion -- for that half. It does NOT summon Copilot, which
reviews only when explicitly requested. The auto-triggered half running is
exactly what disguises the missing half: the PR shows review-shaped activity
in its checks while no reviewer has read the diff.

That matters more here than in most repos, because `claude-review` on this
repo's own PRs has failed on every run that actually attempted a review this
session (ai-config#897). Whatever the cause -- #897 calls prompt overflow only
the leading hypothesis, states the literal error is unconfirmed, and reports
15 successful runs on six other branches -- the observed effect stands on its
own: when it fails, Copilot is the only working reviewer, so a PR opened
without an explicit request gets no review at all.

The condition is exactly decidable from the transcript, which is why this is
a hook rather than a rule to remember:

    a PR was created or marked ready this session
    AND no reviewer request came after it

A reviewer request is per-HEAD, not per-PR, so the same obligation re-arms on
every push that re-heads a tracked PR. Without that the guard is armed once and
PERMANENTLY discharged by the first request: round 2 pushes a new head, nothing
re-arms, and the PR carries a review of a commit that is no longer its head
(ai-config#1274, where round 1's Copilot request at 6a4101e5 was never renewed
at 76e619aa and nothing warned).

Attribution is the hard part, and it is answered by EXCLUSION rather than by
guessing. A push almost never names the PR it re-heads. Measured over this
machine's transcript corpus (204 transcripts, 20102 tool_use records): 718
`git push` commands, against 51 tool results anywhere carrying a PR's
`headRefName`. So branch-matching a push to a PR is unavailable for most
pushes, and a guard built on it would rarely fire.
So a push re-arms only when the session has exactly ONE live tracked PR, which
is the case where the push has only one PR it COULD re-head. With two or more
the push is genuinely unattributable and nothing is re-armed: arming all of
them would demand N requests for one push and wedge the session, which costs
more than the gap it closes.

Arming is the SAFE direction (an over-warn), so unlike every discharge path it
does not wait for a result and does not read `is_error`. Only releasing changes
need positive evidence of success -- see shared/principles/fail-fast-guards.md, "A
guard's discharge fires on positive success".

Correlation is by tool_use identity, not by position or by a scalar
timestamp. Three facts make that necessary, each an independently-reproduced
bug in the position/timestamp model this replaces:

  * A `gh pr create` command cannot carry its own PR number -- the number
    only appears in the command's RESULT. So the open is keyed from its
    result (URL or `number` field), by tool_use id, not from the command.
  * A reviewer request is discharged only by ITS OWN successful result,
    matched by tool_use id -- not by the first result in a batch, which may
    belong to an unrelated tool.
  * A read of the `requested_reviewers` endpoint (a GET) is not a request;
    only a mutating POST (or a `--reviewer`/`--add-reviewer`/
    `request_copilot_review` form) discharges the obligation.

Obligations carry owner/repo when the transcript provides it, so the same PR
number in two repositories is two obligations, not one.

Two deferrals are legitimate, and both are recorded rather than assumed: a
DRAFT PR (which does not trigger the review bot at all), and a REDACTION PR,
whose diff carries the redacted literal on the removed side of every hunk so
that requesting a reviewer is itself the exposure. See the "Redaction
exemption" block below for that second one's two forms and why it is asserted
rather than inferred.

A THIRD deferral is legitimate, and unlike the other two it suspends the
whole guard rather than one PR's obligation: a standing user directive not to
request the reviewer at all. As of 2026-08-19 that is live -- Copilot review is
off across ALL repos until MORATORIUM_END below (memories/gh-cli.md, "Restated and
widened 2026-08-19"). A user instruction outranks a hook, and every discharge
this guard offers is the one action the directive forbids, so honoring it left
the demand repeating on every turn -- the per-message dedup below stops one
identical message re-firing, and does nothing about a demand that re-arms as
the transcript grows, which is a different thing from the wedge that dedup
prevents.

The script now reads that directive itself, from `MORATORIUM_END` below, and
`main` returns before scanning while it stands. Earlier revisions said to
unregister the hook from the Stop hooks for the duration; do NOT rely on that
now. It covers only a user-settings registration, and on a PLUGIN install the
registration is this repo's own `hooks/hooks.json`, so there is nothing in
`~/.claude/settings.json` to remove and unregistering silently does nothing
(ai-config#1709).

Fails OPEN on any parse trouble, and fires at most once per distinct message
per transcript, so it cannot wedge a session.
"""
import datetime
import functools
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(
        os.path.realpath(__file__))), "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import shell_tokens, is_operator_token, GIT_VALUE_OPTS
    SHELLCMD_ERROR = None
except Exception as _exc:  # broken install: degrade, never block
    print(f"no-unreviewed-pr: cannot load scripts/lib/shellcmd.py ({_exc}); "
          "no command will be parsed", file=sys.stderr)
    shell_tokens = is_operator_token = None
    GIT_VALUE_OPTS = frozenset()
    # `no-push-without-self-review.py` then treats this detector as missing.
    SHELLCMD_ERROR = f"cannot load scripts/lib/shellcmd.py ({_exc})"

try:
    from tool_names import standard_lines  # ai-config#7004
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

try:
    from pr_view import gh_pr_view
except Exception as _exc:  # broken install: the live check reads nothing
    print(f"no-unreviewed-pr: cannot load scripts/lib/pr_view.py ({_exc}); "
          "live PR state will not be read", file=sys.stderr)
    gh_pr_view = None

NO_WINDOW = ({"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
             if sys.platform == "win32" else {})


def _gh_cmd():
    return shutil.which("gh") or "gh"


def _check_live_pr(num, repo=None):
    """Query live PR state and reviews via gh to inspect terminal state or answered head.

    Returns True if the PR should be retired because:
    1. The PR is in a terminal state (state is MERGED or CLOSED, or closed=True).
       A merged or closed PR cannot receive code pushes, and GitHub rejects or
       drops reviewer requests on merged PRs, making obligations unsatisfiable
       (ai-config#1279, #3889).
    2. Copilot has already submitted a review matching the current head commit
       (headRefOid). A reviewer request has already been answered for this head.

    Returns False if the PR is still open and unreviewed at its current head,
    or if gh is unavailable or errors (fail-safe fallback to transcript tracking).
    """
    if os.environ.get("NO_UNREVIEWED_PR_DISABLE_LIVE_CHECK"):
        return False
    if not num:
        return False
    if gh_pr_view is None:
        return False
    # `gh_pr_view` falls back to REST where a cloud session refuses GraphQL
    # (ai-config#4733).
    data, _error = gh_pr_view(
        ["state", "closed", "headRefOid", "reviews"],
        target=num,
        repo=str(repo) if repo and "/" in str(repo) else None,
        gh=_gh_cmd(),
        timeout=5,
        run=functools.partial(subprocess.run, **NO_WINDOW),
    )
    if not isinstance(data, dict):
        return False

    state = str(data.get("state") or "").upper()
    closed = bool(data.get("closed")) or state in ("MERGED", "CLOSED")
    if closed:
        return True

    head_oid = str(data.get("headRefOid") or "")
    reviews = data.get("reviews") or []
    if head_oid and isinstance(reviews, list):
        for r in reviews:
            if not isinstance(r, dict):
                continue
            author = (r.get("author") or {}).get("login") or (r.get("user") or {}).get("login") or ""
            if "copilot" in author.lower():
                commit_oid = (r.get("commit") or {}).get("oid") or r.get("commit_id") or ""
                if commit_oid and (head_oid.startswith(commit_oid) or commit_oid.startswith(head_oid)):
                    return True
    return False

# --- Copilot moratorium ----------------------------------------------------
# Every discharge this guard offers is a Copilot reviewer request, so a
# standing directive NOT to request Copilot leaves it with no satisfiable
# demand at all. That directive is live: `memories/gh-cli.md` ("Restated and
# widened 2026-08-19") forbids the request on ALL repos until MORATORIUM_END.
# A user instruction outranks a hook, so honoring it used to mean the demand
# simply repeated every turn, on a session that was already doing the right
# thing.
#
# The memory's prescribed remedy -- unregister the hook from
# `~/.claude/settings.json` -- covers ONE installation shape. Where ai-config
# is installed as a plugin the registration lives in this repo's own
# `hooks/hooks.json` under `${CLAUDE_PLUGIN_ROOT}`, so there is nothing in the
# user's settings to remove and the remedy silently does nothing
# (ai-config#1709). That shape is now the common one: `d-morrison/rme#1074`
# migrates off the submodule, and `Morrison-Lab/gha`'s
# `run-claude-review-attempt` installs the plugin for every review run.
#
# So the switch belongs in the script, where both installation shapes read it.
# It is a DATE rather than an env flag on purpose. An env flag has to be
# unset by whoever remembers the quota returned, and a guard nobody remembers
# to re-arm is a guard that is gone; a date re-arms itself on the day the
# override itself names, which is the property
# `shared/writing/timestamp-volatile-claims.md` asks of any claim whose truth
# expires. Extending the moratorium is then an edit to this constant and to
# the memory together, rather than a silent divergence between them.
#
# The guard is live ON the end date: the moratorium runs up to the date named,
# not through it.
#
# Extended 2026-09-02 on a fresh directive ("stop using copilot reviews"),
# given the day after the previous end date passed and the guard resumed
# demanding the request. That expiry is what produced the demand, so the
# recurrence is the mechanism working as designed rather than a defect --- the
# date re-armed itself and the user turned it off again.
#
# The new date is longer than the last, because the previous fortnight-scale
# window expired into an active session and cost a round of requests before
# anyone noticed. Three months puts the re-review far from the day-to-day and
# still refuses to become permanent by default.
# Keep this declaration on one line in this exact form: stale copies read
# main's value through _RX_CONST below (ai-config#3141).
MORATORIUM_END = datetime.date(2026, 12, 1)


def _today():
    """Today's date, as its own function so a test can drive a fixed clock.

    Deliberately NOT env-readable. A clock this guard reads from the
    environment would be a one-variable bypass of the guard itself, which is
    the same dangerous direction every discharge path here already refuses
    (see shared/principles/fail-fast.md). Tests import the module and override
    this name instead, which no session's environment can do.
    """
    return datetime.date.today()


def moratorium_active(today=None):
    """True while the Copilot request this guard demands is forbidden."""
    return (today if today is not None else _today()) < MORATORIUM_END


# A STALE copy of this file cannot see an extension. The installed plugin is
# a per-commit snapshot, so an older build still carrying an earlier
# MORATORIUM_END computes the moratorium as over and demands the forbidden
# request, every turn, until the plugin updates (ai-config#3141: measured
# firing from snapshots weeks behind main, on several machines). So once the
# local constant has passed, and only when the guard would otherwise block,
# ask main what the date is before demanding anything.
#
# Asking main can only make this guard QUIETER, and only when main itself
# says the moratorium stands, which is the directive the hook exists to
# follow. Disabling the fetch (the tests' env var) makes the guard louder,
# which is the safe direction for an env-readable switch. Three limits keep
# that quieting honest:
#   * a date more than CANONICAL_MAX_DAYS ahead is refused, so a typo or a
#     hostile response cannot silence the guard indefinitely;
#   * an answer is cached for CANONICAL_TTL_SECONDS (an hour), and the fact
#     that main could not be read for CANONICAL_NEGATIVE_TTL_SECONDS (five
#     minutes), so an offline machine pays the timeout at most once per
#     five minutes rather than on every turn;
#   * the cache lives in the user's own ~/.claude, is opened without
#     following symlinks, and is trusted only when this user owns it, so no
#     other local account can pre-plant a far-future date.
CANONICAL_URL = ("https://raw.githubusercontent.com/Morrison-Lab/ai-config/"
                 "main/hooks/no-unreviewed-pr.py")
CANONICAL_TTL_SECONDS = 3600
# A failed read is remembered for less time than an answer, so a brief
# network drop does not keep a stale copy loud for the full hour.
CANONICAL_NEGATIVE_TTL_SECONDS = 300
CANONICAL_MAX_DAYS = 366
_RX_CONST = re.compile(
    r"^MORATORIUM_END\s*=\s*datetime\.date\(\s*(\d{4})\s*,\s*(\d{1,2})\s*,"
    r"\s*(\d{1,2})\s*,?\s*\)", re.M)
_UNREADABLE = "unreadable"


def _canonical_cache_path():
    return os.path.join(os.path.expanduser("~"), ".claude",
                        ".no-unreviewed-pr-moratorium-end")


def _read_canonical_cache(path, now):
    """(hit, value): hit is False when there is no fresh, trusted entry."""
    # Windows has no O_NOFOLLOW, so the open below would follow a symlink.
    if not hasattr(os, "O_NOFOLLOW") and os.path.islink(path):
        return False, None
    try:
        # O_NONBLOCK so a FIFO planted at the path cannot hang the open.
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return False, None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return False, None
        if hasattr(os, "getuid") and st.st_uid != os.getuid():
            return False, None
        age = now - st.st_mtime
        raw = os.read(fd, 64).decode("ascii", "replace").strip()
    except OSError:
        return False, None
    finally:
        os.close(fd)
    # A future mtime (clock skew) is not fresh: it would never expire. A few
    # seconds are tolerated for coarse filesystem mtime rounding.
    ttl = (CANONICAL_NEGATIVE_TTL_SECONDS if raw == _UNREADABLE
           else CANONICAL_TTL_SECONDS)
    if age < -5 or age > ttl:
        return False, None
    if raw == _UNREADABLE:
        return True, None
    try:
        return True, datetime.date.fromisoformat(raw)
    except ValueError:
        return False, None


def _write_canonical_cache(path, value):
    tmp = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "%s.%d" % (path, os.getpid())
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                     | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(value)
        os.replace(tmp, path)
        tmp = None
    except OSError:
        pass
    finally:
        # A leftover tmp would make every later O_EXCL open from a recycled
        # pid fail, so the cache could never be written again.
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _parse_canonical_end(src):
    """main's MORATORIUM_END from its source text, or None."""
    match = _RX_CONST.search(src)
    if not match:
        return None
    try:
        return datetime.date(*map(int, match.groups()))
    except ValueError:
        return None


def _fetch_canonical_source():
    import urllib.request
    with urllib.request.urlopen(CANONICAL_URL, timeout=5) as resp:
        return resp.read(1 << 20).decode("utf-8", "replace")


def _canonical_moratorium_end():
    """main's MORATORIUM_END, or None when it cannot be read or trusted."""
    if os.environ.get("NO_UNREVIEWED_PR_DISABLE_LIVE_CHECK"):
        return None
    import time
    path = _canonical_cache_path()
    hit, end = _read_canonical_cache(path, time.time())
    if not hit:
        try:
            end = _parse_canonical_end(_fetch_canonical_source())
        except Exception:
            end = None
        _write_canonical_cache(path, end.isoformat() if end else _UNREADABLE)
    if end is not None and (
            end - _today()).days > CANONICAL_MAX_DAYS:
        return None
    return end


# Opening a PR, or taking a draft out of draft, via the CLI. The structured
# harness/MCP tools are matched by NAME below, not by this pattern -- a
# command string never contains `create_pull_request`, but a doc that quotes
# it would, which is the heredoc false positive README.md:265-271 warns about.
RX_OPEN = re.compile(r"gh\s+pr\s+(?:create|ready)\b", re.I)

# Marking a PR draft is a deliberate reason NOT to request review yet: a draft
# does not trigger the review bot, per shared/workflow/pr-on-claim.md. Only a
# *later* ready/create re-arms the guard.  `gh pr ready --undo` converts a
# ready PR BACK to draft, so it counts as a draft action even though it also
# matches RX_OPEN -- the draft branch is checked first below.
RX_DRAFT = re.compile(
    r"\"?draft\"?\s*[:=]\s*true|--draft\b|\bgh\s+pr\s+create\b[^|;&]*\s-d\b|gh\s+pr\s+ready[^|;&]*--undo",
    re.I,
)

# A gh action must be an actual command word, not a string quoted inside a
# DIFFERENT command's argument. This repo's own docs and this hook's own
# recovery text are full of literal `gh pr create` / `requested_reviewers -X
# POST` examples, so a `gh pr comment --body "... gh pr create ..."` would
# otherwise forge an obligation, and a `--body "... requested_reviewers -X
# POST ..."` would silently DISCHARGE a real one -- the exact false negative
# this hook exists to catch (the README.md:265-271 heredoc trap, one layer in
# from the non-shell-tool case).
#
# Open/draft detection and request detection defend against that differently,
# because they key on structurally different things:
#
#   * RX_OPEN/RX_DRAFT key on `gh pr create`/`ready`, always a LEADING command
#     word, never legitimately inside quotes. So for them every quoted span is
#     blanked (`_scrub_all`) before matching -- that neutralises an example
#     create quoted in a `--body` AND a bare `echo "gh pr create"`, with no
#     risk to a real open, whose command word is never quoted.
#   * Request detection keys on `requested_reviewers`/`-X POST`, which are the
#     STRUCTURAL argv of the hook's OWN recovery command
#     (`gh api "repos/o/r/pulls/N/requested_reviewers" -X POST`) -- double-
#     quoting a `gh api` URL is standard shell, so blanking every quote there
#     erases a genuine request and the hook nags forever after the user does
#     exactly what it asked (round 4's regression). But those same tokens also
#     appear inside ordinary string arguments -- `echo "... -X POST"`, a
#     `gh pr comment` body, a heredoc/herestring -- where they are NOT a
#     request. Blanking only known payload flags (round 5) missed every other
#     embedding mechanism. So request detection instead PARSES the command into
#     simple commands and inspects each one's argv (`request_ident`), matching
#     the request tokens only when they are the argv of an actual `gh api`/
#     `gh pr edit`/`gh pr create` invocation -- never the value of a string
#     argument. That closes the class rather than the next instance of it.
#
# Over-blanking (open/draft) only ever DROPS a match -- a missed obligation,
# the fail-open direction -- never forges or discharges one. Request parsing
# fails toward NOT-a-request (a shlex error or unrecognised form leaves the
# obligation outstanding and the hook warns), so it never silently discharges.
RX_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?\n[ \t]*\2\b", re.S)


def _scrub_all(cmd):
    """Blank heredoc bodies and EVERY quoted span (safe for RX_OPEN only)."""
    cmd = RX_HEREDOC.sub("<<", cmd)
    cmd = re.sub(r'"(?:[^"\\]|\\.)*"', '""', cmd)
    cmd = re.sub(r"'[^']*'", "''", cmd)
    return cmd


# --- Structural reviewer-request detection --------------------------------
# `requested_reviewers`/`-X POST`/`--add-reviewer` are matched against the
# argv of parsed simple commands, never as substrings of the raw string, so an
# example request embedded in any string argument (echo, a comment body, a
# heredoc or herestring) is never mistaken for a real request. Verified
# against `gh --help`: `gh pr create --reviewer` and `gh pr edit
# --add-reviewer` exist; `gh pr review --request` does NOT (review has only
# --approve/--comment/--request-changes), so it is deliberately absent.

# Shell CONTROL operators that separate one simple command from the next:
# `;`, `&`/`&&`, `|`/`||`, `(`, `)` -- and a newline, handled below. Redirection
# operators (`<`, `>`, `>>`, `2>&1`) are deliberately EXCLUDED: a redirect
# attaches to the command it decorates rather than terminating it, so treating
# `>` as a separator split a genuinely-sole request with a trailing `> /dev/null`
# into two "commands", flipped its `last` flag to False, and left it permanently
# undischargeable (a severe over-warn). A `>`/`<` token now falls through into
# the current command's argv, where the request/draft detectors ignore it.
# The set itself is `scripts/lib/shellcmd.py`'s `_SHELL_OPS`, read through
# `is_operator_token`.


def _split_commands(cmd):
    """[(ops, argv)] for each simple command in `cmd`; None on a parse error.

    `ops` is the list of shell control-operator tokens standing between the
    PREVIOUS simple command and this one -- empty for the first command,
    `[';']`, `['&&']`, `['||']`, or a run such as `['||', '(']` for a grouped
    branch. `_simple_commands` discards it, which is all its callers need; the
    callers that ask whether the call's single exit status belongs to a
    particular command need it, because a command reached only through `||`
    may have been short-circuited away by a SUCCEEDING left operand, leaving
    the call's status at 0 with the command never run (ai-config#3139).

    The tokens come from `scripts/lib/shellcmd.py`'s `shell_tokens`, which
    joins line-continuations, blanks heredoc bodies and drops comments first,
    so shlex neither chokes on a heredoc body nor mis-splits a
    `\\`-continued request (like the hook's own recovery command) into two
    commands (ai-config#3178).

    An unescaped newline is a genuine command separator, but shlex treats it as
    whitespace and silently drops it -- which merged two commands on two lines
    into one, making a trailing command's exit status masquerade as the
    request's own `last` outcome and SILENTLY DISCHARGE a failed request (the
    dangerous direction). Multi-line Bash is the ordinary shape agents emit, so
    remaining newlines are converted to `;`. A newline INSIDE a quoted string
    becomes a `;` inside that quote -- a literal character in one token, not a
    separator -- so a multi-line `--body` is not split (and its contents are
    never argv the detectors read anyway).
    """
    if shell_tokens is None:
        return None
    toks = shell_tokens(cmd)
    if toks is None:
        return None                       # unbalanced quotes, etc.
    cmds, cur, ops = [], [], []
    for t in toks:
        if is_operator_token(t):          # a control-operator run (||, |, ;, &)
            if cur:
                cmds.append((ops, cur))
                cur, ops = [], []
            ops.append(t)
        else:
            cur.append(t)
    if cur:
        cmds.append((ops, cur))
    return cmds


def _simple_commands(cmd):
    """Split a shell command into simple-command argv lists; None on error.

    The operator-free view of `_split_commands`, kept because most callers
    only ask what the commands ARE. A caller deciding whether the call's exit
    status is authoritative for one of them wants `_split_commands` plus
    `_status_owned` instead.
    """
    split = _split_commands(cmd)
    if split is None:
        return None
    return [argv for _ops, argv in split]


def _status_owned(split, i):
    """Is the whole call's exit status authoritative for simple command `i`?

    `split` is a `_split_commands` result. True only when command `i` is the
    chain's LAST simple command AND no `||` stands between it and the command
    before it.

    Last position is what makes the harness `is_error` -- the exit status of
    the WHOLE call -- readable as this command's own. After `;` the command
    always ran, and after `&&` it either ran or was short-circuited away by a
    FAILURE whose status every discharge in this file withholds on. Both are
    safe.

    After `||` neither holds: a succeeding left operand short-circuits the
    command away and leaves the call's status at 0, so a discharge keyed on
    "last and not failed" fires for a command that never ran -- the silent
    false clear this guard exists to prevent (ai-config#3139). Withholding
    instead costs a warning, which is the direction every other ambiguity here
    already takes.
    """
    if i != len(split) - 1:
        return False
    return "||" not in split[i][0]


def _has_flag(argv, *flags):
    """True if argv contains any of `flags`, as a bare token or `flag=value`."""
    for a in argv:
        if a in flags or any(a.startswith(f + "=") for f in flags):
            return True
    return False


def _post_method(argv):
    """True if argv sets the HTTP method to POST (a mutating request)."""
    for i, a in enumerate(argv):
        au = a.upper()
        if au in ("-X", "--METHOD") and i + 1 < len(argv) \
                and argv[i + 1].upper() == "POST":
            return True
        if au == "-XPOST":
            return True
        if au.startswith("--METHOD=") and au.split("=", 1)[1] == "POST":
            return True
    return False


# `gh api` shorthands that take a value (`gh api --help`): -X method,
# -f/-F fields, -H header, -p preview, -q jq, -t template. `-i` is boolean.
GH_API_SHORT_VALUE = "XfFHpqt"
GH_API_FIELD_LONG = ("--field", "--raw-field")
# `gh api` long flags that take a value (`gh api --help`). Kept apart from
# _API_VALUE_FLAGS, which also holds curl and wget flags gh rejects.
GH_API_LONG_VALUE = (
    "--field", "--raw-field", "--header", "--method", "--jq", "--template",
    "--input", "--preview", "--hostname", "--cache",
)


def _gh_api_post(argv):
    """True if a `gh api` argv sends a POST, explicitly or by implication.

    `gh api --help`: the method "is `GET` normally and `POST` if any
    parameters were added", so `-f`/`-F` with no method set is a POST
    (ai-config#1397). Any explicit method other than POST (a GET that checks
    who is requested, a DELETE that removes a reviewer) is not, which is why
    this does not reuse _mutating_api: that one counts a DELETE as a write.

    gh parses flags with pflag, so this walks argv the same way: a flag's
    value is consumed and never read as a flag (`-q -f` is a jq filter of
    `-f`, not a field), a short-flag cluster such as `-iX GET` sets the
    method, and the last method flag wins (`-X POST -X GET` is a GET).
    A body read with `--input` implies POST too: the help's own example
    `gh api repos/{owner}/{repo}/rulesets --input file.json` creates a ruleset.
    A value flag with nothing after it makes gh exit before sending anything
    ("flag needs an argument"), so that is never a POST. Only the exact
    method `POST` counts: nothing here shows gh upper-cases `-X post`, so
    a lower-case method is read as not a POST, which can only leave a
    request undischarged.
    """
    method = None
    has_body = False
    i = 0
    while i < len(argv):
        a = argv[i]
        i += 1
        if a == "--":
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
            if name in GH_API_LONG_VALUE and not eq:
                if i >= len(argv):
                    return False
                val = argv[i]
                i += 1
            if name == "--method":
                method = val
            elif name in GH_API_FIELD_LONG or name == "--input":
                has_body = True
            continue
        if not a.startswith("-"):
            continue
        for j, c in enumerate(a[1:], start=1):
            if c not in GH_API_SHORT_VALUE:
                continue
            val = a[j + 1:]
            # pflag reads `-X=POST` as the value POST, but a bare `-X=` as `=`.
            if val.startswith("=") and len(val) > 1:
                val = val[1:]
            if not val:
                if i >= len(argv):
                    return False
                val = argv[i]
                i += 1
            if c == "X":
                method = val
            elif c in "fF":
                has_body = True
            break
    if method is not None:
        return method == "POST"
    return has_body


def _url_ident(url):
    """(num, repo) from a `repos/o/r/pulls/N/...` token; RX_CMD_API is below."""
    m = RX_CMD_API.search(url)
    if m:
        return m.group(3), f"{m.group(1)}/{m.group(2)}"
    return None, None


def _verb_ident(argv):
    """(num, repo) from a `gh pr edit <N> ... -R o/r` argv."""
    num = argv[3].lstrip("#") if len(argv) >= 4 \
        and argv[3].lstrip("#").isdigit() else None
    repo = None
    for i, a in enumerate(argv):
        if a in ("-R", "--repo") and i + 1 < len(argv):
            repo = argv[i + 1]
        elif a.startswith("--repo="):
            repo = a.split("=", 1)[1]
    return num, repo


def _argv_request(argv):
    """(is_request, num, repo) for one simple command's argv.

    Identity comes from the request command ITSELF -- the `gh api` URL, or the
    `gh pr edit` number/`-R` -- so a different PR path echoed earlier in the
    line cannot misdirect the discharge. `-r` (reviewer) differs from `-R`
    (repo) only by case, and argv tokens are matched case-sensitively, so the
    two never collide.
    """
    if not argv:
        return False, None, None
    a0 = argv[0]
    if a0 == "gh" and len(argv) >= 3 and argv[1] == "pr":
        sub, rest = argv[2], argv[3:]
        if sub == "create" and _has_flag(rest, "--reviewer", "-r"):
            return True, None, None       # a create's number is in its result
        if sub == "edit" and _has_flag(rest, "--add-reviewer"):
            num, repo = _verb_ident(argv)
            return True, num, repo
    # `gh api`/`curl`/`wget` hitting the requested_reviewers endpoint with a
    # POST. The same endpoint is read via GET (to CHECK who is requested), and
    # a GET must NOT discharge, which is why the method is required.
    #
    # The endpoint has to BE the request path, exactly as in _argv_probe: a
    # scan over every argv token read `gh api repos/o/r/issues/9/comments -X
    # POST -f 'body=asked at repos/o/r/pulls/1038/requested_reviewers'` -- a
    # comment-posting WRITE -- as a reviewer request for whatever pull its
    # prose quoted, discharging that PR without a reviewer ever being added
    # (ai-config#3086 review). So the candidates come from _api_path_tokens
    # and the pattern is `.match()`-anchored to the token start.
    gh_api = a0 == "gh" and len(argv) >= 2 and argv[1] == "api"
    if (gh_api and _gh_api_post(argv)) \
            or (a0 in ("curl", "wget") and _post_method(argv)):
        for t in _api_path_tokens(argv):
            m = RX_CMD_REVIEWERS.match(t)
            if m:
                return True, m.group(3), f"{m.group(1)}/{m.group(2)}"
            # A path token built from shell variables
            # (`"repos/$O/$R/pulls/$N/requested_reviewers"`) is a genuine
            # request whose identity the command cannot supply; the result
            # backfills it. Anchored like its sibling rather than tested as a
            # substring, so this arm cannot re-admit the payload it replaced.
            if RX_CMD_REVIEWERS_ANY.match(t):
                return True, None, None
    return False, None, None


def _requests_in(cmd):
    """([(index, num, repo)], split) for every request in `cmd`.

    `split` is the `_split_commands` result the indices point into, so both
    callers can ask `_status_owned` about a hit rather than comparing indices
    to a length themselves.

    One enumeration for the two callers that need it. `request_ident` takes
    the first hit and asks whether it is last; `undischargeable_requests`
    takes them all and applies its own exclusion. Written twice at first,
    which left a future change to what counts as a request free to land in
    one loop only (adversarial review on ai-config#3071).

    Returns `([], [])` on a parse failure, so a caller testing the list gets
    the same "nothing to act on" answer either way.
    """
    split = _split_commands(cmd)
    if split is None:
        return [], []
    found = []
    for i, (_ops, argv) in enumerate(split):
        ok, num, repo = _argv_request(argv)
        if ok:
            found.append((i, num, repo))
    return found, split


def request_ident(cmd, _reqs=None):
    """(is_request, num, repo, last): does `cmd` genuinely request a reviewer?

    `last` is True when the matched request is the LAST simple command in the
    chain AND is not reached through a `||` -- `_status_owned`'s condition,
    which is exactly when the harness `is_error` exit status (reflecting the
    WHOLE call) is authoritative for the request's own outcome. It is named
    `last` throughout the caller for its history; read it as "this call's exit
    status belongs to the request".

    A last-position request after `||` was previously reported as `last`, and
    a succeeding left operand short-circuits it away while leaving the call's
    status at 0 -- so the discharge cleared an obligation on a request that
    never ran (ai-config#3139). `_status_owned` now withholds `last` there,
    which routes it down the same unattributable path as a non-last request:
    no discharge, and named in the diagnostic.

    A request chained AHEAD of other commands shares one status with them, and
    which command produced it is not recoverable here -- `_simple_commands`
    discards the operators, and a failing request short-circuits a following
    `&&` so the status can be the request's own. The discharge therefore
    treats a non-last request as unattributable and does not fire.
    """
    found, split = _requests_in(cmd) if _reqs is None else _reqs
    if not found:
        return False, None, None, False
    i, num, repo = found[0]
    return True, num, repo, _status_owned(split, i)


def undischargeable_requests(cmd, _reqs=None):
    """Every reviewer request in `cmd` this call's discharge cannot credit.

    `request_ident` stops at the first match, which is right for the discharge
    -- one call yields one exit status, so one request can be credited by it.
    It is wrong for the diagnostic: a call requesting reviewers for two PRs and
    then verifying them names only the first, and the block leaves the second
    out (Copilot on ai-config#3024).

    Returns a list of (num, repo).

    A request in the LAST position is excluded only when it is the chain's
    ONLY request AND the call's status belongs to it (`_status_owned`), which
    is the case the discharge can speak to: after `&&` or `;` the status is
    then either the request's own or a short-circuit failure that never ran
    it, and the discharge is safe under both, so `request_ident` reports it
    with `last` True. (Not "the status is the request's own" -- that is the
    unqualified attribution this file corrects elsewhere.) A last-position
    request reached through `||` is NOT excluded: a succeeding left operand
    short-circuits it away at status 0, so it is unattributable in exactly the
    way a non-last request is, and belongs in the diagnostic (ai-config#3139).

    It is NOT excluded when an earlier request exists. `pending` is keyed from
    `request_ident`, which returns the FIRST match -- so on `POST #A && POST #B`
    the discharge is offered #A with `last` False and fires for neither. #B
    would then be discharged by nothing and named by nothing, which is the
    failure this function was added to fix, one token away from where it was
    fixed (adversarial review on ai-config#3071).

    Including it over-warns at worst, since nothing on this path discharges.
    """
    found, split = _requests_in(cmd) if _reqs is None else _reqs
    if not found:
        return []
    if len(found) == 1 and _status_owned(split, found[0][0]):
        return []
    return [(num, repo) for _i, num, repo in found]


def _argv_draft(argv):
    """(is_draft, num, repo) for one simple command's argv: a draft transition.

    Structural and gh-SCOPED, exactly like _argv_request: a `--draft` token
    counts as a draft action ONLY as the flag of an actual `gh` invocation of
    the right shape -- never as a bare token in an UNRELATED command (a `--body`
    value, a different subcommand's argument). Without that scope, a failed
    `gh pr ready --undo` chained ahead of an unrelated command whose argv merely
    CONTAINS a `--draft`/`draft=true` token (`... ; gh pr comment N --body
    "draft=true"`, or a follow-up `gh pr create --draft`) is misread as the
    transition being last, silently discharging a still-ready PR -- the exact
    silent-discharge class every prior round blocked.

    Only the two shell forms that genuinely change draft state are matched:
    `gh pr ready [<N>] --undo` (ready -> draft) and `gh pr create --draft` (a
    new draft). A `gh api ... -f draft=true` is deliberately NOT matched: the
    REST `PATCH /pulls/{n}` endpoint does not accept `draft` (title/body/state/
    base/maintainer_can_modify only), so such a call does NOT convert a PR to
    draft -- treating it as one would discharge the obligation on a no-op
    success, silently clearing a still-ready PR. A real toggle is GraphQL
    (convert/markReady), which `gh pr ready` wraps and which this matches above.

    Identity comes from the draft command ITSELF, so a decoy PR verb elsewhere
    in the line (`gh pr comment 42 ... ; gh pr ready 1038 --undo`) cannot
    misdirect the clear onto the wrong PR.
    """
    if not argv or argv[0] != "gh":
        return False, None, None
    # `gh pr ready [<N>] --undo` converts a ready PR BACK to draft.
    if len(argv) >= 3 and argv[1] == "pr" and argv[2] == "ready" \
            and _has_flag(argv[3:], "--undo"):
        # `--undo` is a boolean flag, so the number may follow it
        # (`gh pr ready --undo 1038`); drop it before reading the number
        # positionally (ai-config#1095). Only this flag is skipped: skipping
        # an arbitrary leading flag could read a flag's VALUE as the PR number.
        num, repo = _verb_ident(
            argv[:3] + [a for a in argv[3:]
                        if a != "--undo" and not a.startswith("--undo=")])
        return True, num, repo
    # `gh pr create --draft` opens a NEW draft PR (a draft action for ordering);
    # like any create, its number is in the result, not the command.
    if len(argv) >= 3 and argv[1] == "pr" and argv[2] == "create" \
            and _has_flag(argv[3:], "--draft", "-d"):
        return True, None, None
    return False, None, None


def draft_ident(cmd):
    """(is_draft, num, repo, last): does `cmd` perform a draft transition, and
    is that transition the LAST simple command?

    Mirrors request_ident exactly: it locates the draft action STRUCTURALLY (the
    first simple command that is a gh draft invocation) and reports whether THAT
    command is last -- which is exactly when the harness is_error (the whole
    call's exit status) is authoritative for the transition's own outcome.
    A draft action chained AHEAD of another command shares one is_error with
    it, and which command produced that status is not recoverable here, so the
    discharge treats it as AMBIGUOUS and keeps the PR tracked (the safe
    over-warn direction). A transition reached through `||` is ambiguous for
    the same reason and by the same test (`_status_owned`, ai-config#3139).
    Fails toward not-a-draft on a parse error, so it never fabricates a clear.
    """
    split = _split_commands(cmd)
    if split is None:
        return False, None, None, False
    for i, (_ops, argv) in enumerate(split):
        ok, num, repo = _argv_draft(argv)
        if ok:
            return True, num, repo, _status_owned(split, i)
    return False, None, None, False


# Options of `git push` that consume the following token, so a value is never
# mistaken for a refspec -- nor, in _push_re_heads() below, for the
# --dry-run/-n or --delete/-d exclusion (ai-config#1935). Shared with
# no-push-without-self-review.py, which binds these names from this module.
PUSH_OPTS_WITH_VALUE = {"--repo", "--receive-pack", "--exec", "-o", "--push-option",
                        "--recurse-submodules"}

# Short options that take a value, for the clustered form (`-qo ci.skip`).
SHORT_OPTS_WITH_VALUE = "o"

# git's parse-options accepts any UNAMBIGUOUS abbreviation of a long option, so
# every table here has to be matched through a resolver rather than by string
# equality. An earlier revision of no-push-without-self-review.py, which owned
# these tables before ai-config#1935 moved them here, hardened only `--repo`
# and left the rest exact, which was a fix to one site rather than to the
# class. Measured there on git 2.43.0, with no `remote.<name>.push` configured
# so only its indeterminate table could refuse them:
#
#   git push --all up   -> refused        git push --al up   -> ALLOWED
#   git push --mirror up-> refused        git push --mir up  -> ALLOWED
#   git push --tags up  -> refused        git push --ta up   -> ALLOWED
#
# and, defeating the value-aware parsing that guard's refspec walk depends on:
#
#   git push -o --repo=other   -> refused
#   git push --pu --repo=other -> ALLOWED   (`--pu` IS `--push-option`)
#
# `--al` ships every ref. So an unresolved abbreviation is not a cosmetic gap.
# Deliberately partial: it carries the options whose resolution CHANGES a
# verdict (in either hook), plus enough neighbours to make ambiguity match
# git's. `--ipv4` and `--ipv6` are absent, which is safe only because they
# take no value -- an unknown option is passed through, and a valueless one
# parses identically either way. A future value-taking option added in a
# namespace this set does not cover would diverge silently, so add it here
# when one appears.
PUSH_LONG_OPTS = frozenset({
    "--all", "--atomic", "--branches", "--delete", "--dry-run", "--exec",
    "--follow-tags", "--force", "--force-if-includes", "--force-with-lease",
    "--mirror", "--no-verify", "--porcelain", "--progress", "--prune",
    "--push-option", "--quiet", "--receive-pack", "--recurse-submodules",
    "--repo", "--set-upstream", "--signed", "--tags", "--thin", "--verbose",
    "--verify",
})

# Ambiguity is the reason this returns a sentinel rather than just resolving.
# `--re` matches --receive-pack and --recurse-submodules and git REFUSES it, so
# neither hook may silently pick one: no-push-without-self-review.py bails to
# indeterminate on it (the fail-closed direction for a refspec walk), and
# _push_re_heads below need not care, since the command never runs. Distinct
# from this file's `_AMBIGUOUS`, which marks a PR number seen in two repos.
AMBIGUOUS_OPTION = object()


def resolve_long_opt(head: str):
    """`head` resolved to the option git would read it as.

    Returns the full option name, AMBIGUOUS_OPTION when several match (git refuses
    those outright), or `head` unchanged when nothing matches -- an option this
    table does not know, left to be handled as it was before.

    `--no-<x>` is resolved against `<x>` and returned in its `--no-` form, since
    git accepts abbreviations there too (`--no-rep` is `--no-repo`).
    """
    if head in PUSH_LONG_OPTS:
        return head
    # No `--no-verify` special case is needed here: it is in PUSH_LONG_OPTS,
    # so the exact-match return above has already fired for it.
    negated = head.startswith("--no-")
    stem = "--" + head[len("--no-"):] if negated else head
    if stem in PUSH_LONG_OPTS:
        return head
    matches = {o for o in PUSH_LONG_OPTS if o.startswith(stem) and stem != "--"}
    if len(matches) > 1:
        return AMBIGUOUS_OPTION
    if not matches:
        return head
    full = matches.pop()
    return "--no-" + full[2:] if negated else full


def walk_push_options(rest):
    """Yield git's reading of each token after `push` as (kind, head, value).

    The one walk over git's push-option grammar that both this hook and
    no-push-without-self-review.py consume (ai-config#1935, #1920): this
    hook to decide whether the command re-heads anything, that one to find
    the refspecs it ships. Two hand-rolled walks disagreed about how git
    takes values, which is the class of bug both are meant to catch.

    kind "positional": `head` is the token; everything after a bare `--` is
    positional whatever it looks like (`refs/heads/-dash` is a valid ref).
    kind "option": `head` is the long option as git would read it, through
    `resolve_long_opt` (so an abbreviation resolves, and an ambiguous one
    is AMBIGUOUS_OPTION); `value` is the attached `=value`, or the next
    token when the option takes one, else None. kind "short": one letter of
    a cluster; a value-taking letter (`-o`) takes the rest of the cluster
    or, when it ends the cluster, the next token (`-on` is `-o` with `n`,
    `-qo ci.skip` is `-q` then `-o ci.skip`), and ends the cluster.
    """
    i = 0
    end_of_options = False
    while i < len(rest):
        tok = rest[i]
        i += 1
        if end_of_options or not tok.startswith("-") or tok == "-":
            yield ("positional", tok, None)
            continue
        if tok == "--":
            end_of_options = True
            continue
        if tok.startswith("--"):
            head, has_value, value = tok.partition("=")
            head = resolve_long_opt(head)
            if not has_value:
                value = None
                if head in PUSH_OPTS_WITH_VALUE:
                    value = rest[i] if i < len(rest) else None
                    i += 1
            yield ("option", head, value)
            continue
        letters = tok[1:]
        for position, letter in enumerate(letters):
            if letter in SHORT_OPTS_WITH_VALUE:
                value = letters[position + 1:]
                if not value:
                    value = rest[i] if i < len(rest) else None
                    i += 1
                yield ("short", letter, value)
                break
            yield ("short", letter, None)


def _push_re_heads(rest):
    """True unless the options after `push` say no ref is re-headed.

    `--dry-run`/`-n` performs no push at all, and `--delete`/`-d` removes a
    ref rather than advancing one, so neither leaves a new head to review.
    git reads these last-wins, so `--no-dry-run`/`--no-delete` after one of
    them restores the push (measured on git 2.43.0: `git push -n
    --no-dry-run origin main` moves the remote ref). The tokens come from
    `walk_push_options`, so `-n` as the value of `-o`, `-d` after
    `--receive-pack`, `-on`, and a positional after `--` are never read as
    the flag. After an ambiguous abbreviation (`--rec -n`) the answer is
    immaterial: git refuses the command, so no push happens either way.
    """
    re_heads = True
    for kind, head, _value in walk_push_options(rest):
        if kind == "option":
            if head in ("--dry-run", "--delete"):
                re_heads = False
            elif head in ("--no-dry-run", "--no-delete"):
                re_heads = True
        elif kind == "short" and head in "nd":
            re_heads = False
    return re_heads


def _argv_push(argv):
    """True if argv is a `git push` that genuinely re-heads a branch.

    Structural, exactly like _argv_request/_argv_draft: `git push` counts only
    as the argv of an actual `git` invocation, never as a quoted example inside
    another command's string argument (this hook's own docs and tests are full
    of literal `git push` text, which must not arm anything).

    Global options are skipped so `git -C <dir> push` and `git -c k=v push`
    are recognised. Two push forms are excluded because they do NOT re-head the
    branch, so no new head exists to review: `--dry-run`/`-n` performs no push
    at all, and `--delete`/`-d` removes a ref rather than advancing one --
    decided by _push_re_heads(), which walks option values rather than
    scanning for the bare tokens.
    """
    if not argv or argv[0] != "git":
        return False
    i = 1
    while i < len(argv):                 # skip git's own global options
        a = argv[i]
        if a in GIT_VALUE_OPTS:          # shared with no-clobbering-push
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        break
    if i >= len(argv) or argv[i] != "push":
        return False
    return _push_re_heads(argv[i + 1:])


# A git alias whose expansion could not be read (a `!` shell alias naming
# `push`, an unparsable value, a chain too deep, or the time budget running
# out). The alias may well push, so a caller treats it as one rather than
# guessing (ai-config#1993).
UNRESOLVED_ALIAS = object()

# git runs a builtin before it consults `alias.*`, so a builtin name can never be
# an alias and needs no config read. The set only has to be a subset of git's
# builtins: a name missing from it costs one `git config` call, while a name
# wrongly listed would hide an alias, so external commands such as `lfs` are not
# in it. `push` is absent because `_argv_push` decides it.
_GIT_BUILTINS = frozenset("""
    add am apply archive bisect blame branch bundle cat-file check-ignore
    checkout cherry cherry-pick clean clone commit config count-objects
    describe diff diff-files diff-index diff-tree fetch for-each-ref
    format-patch fsck gc grep hash-object help init log ls-files ls-remote
    ls-tree merge merge-base mv name-rev notes pull range-diff rebase reflog
    remote reset restore rev-list rev-parse revert rm shortlog show show-ref
    sparse-checkout stash status submodule switch symbolic-ref tag update-ref
    var version worktree write-tree
""".split())

# git itself stops a self-referencing chain; this bound only caps the work.
_ALIAS_DEPTH = 8


def _git_subcommand_index(argv):
    """Index of the subcommand in a `git ...` argv, skipping global options.

    Mirrors the skip in `_argv_push`, so both read the same word.
    """
    if not argv or argv[0] != "git":
        return None
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in GIT_VALUE_OPTS:          # shared with no-clobbering-push
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return i
    return None


def expand_push_alias(rest, read_alias):
    """The push argv a git alias expands to, None, or UNRESOLVED_ALIAS.

    `_argv_push` matches only the literal subcommand `push`, so `git p origin`
    under `alias.p = push` reached neither push hook (ai-config#1993). Both
    hooks expand through this one loop, each supplying its own way of reading
    config: `read_alias(prefix, word)` returns the value of `alias.<word>` as
    git would read it for a command whose words before the subcommand are
    `prefix`, or None when it is unset, and raises TimeoutError when it ran
    out of time or LookupError when the config could not be read at all. A chain (`alias.a = b`, `alias.b = push`) is followed.

    Returns None when the command is not an alias of a push. Returns
    UNRESOLVED_ALIAS rather than guessing when the expansion cannot be read: a
    `!` alias naming `push` runs an arbitrary shell command, and running out of
    time must not read as "not a push". A `!` alias that hides the word
    (`!git p$x`) is not caught.
    """
    seen = 0
    while True:
        i = _git_subcommand_index(rest)
        if i is None:
            return None
        word = rest[i]
        if word in _GIT_BUILTINS or word == "push":
            return None
        if seen >= _ALIAS_DEPTH:
            return UNRESOLVED_ALIAS
        seen += 1
        try:
            value = read_alias(rest[:i], word)
        except (TimeoutError, LookupError):
            return UNRESOLVED_ALIAS
        if value is None:
            return None
        if value.startswith("!"):
            # A shell alias cannot be parsed reliably. Treat it as unresolved
            # when it names a push, and let `!git log --graph` and its kind
            # through, since they push nothing.
            if re.search(r"\bpush\b", value):
                return UNRESOLVED_ALIAS
            return None
        try:
            expansion = shlex.split(value)
        except ValueError:
            return UNRESOLVED_ALIAS
        if not expansion:
            return None
        rest = rest[:i] + expansion + rest[i + 1:]
        if _argv_push(rest):
            return rest


_ASSIGNMENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")

# Total time push_ident may spend reading aliases in one scan. The Stop hook is
# registered with a 10-second timeout and still has live PR checks to run, so
# the reads get a slice of it; past the slice a read raises TimeoutError, which
# arms, the safe direction.
_ALIAS_READ_BUDGET = 3.0
_alias_cache = {}
_alias_deadline = None


def _read_alias(env, prefix, word):
    """`alias.<word>` as git reads it for `prefix` under `env`, or None.

    `prefix` is the command's words before the subcommand, so its `-C`, `-c`,
    `--git-dir` and `--work-tree` reach the read as they reach git, and `env`
    is the command's leading assignments, so a `GIT_CONFIG_COUNT` alias is
    read too. Cached, since one session repeats its aliases.
    """
    global _alias_deadline
    key = (tuple(env), tuple(prefix), word)
    if key in _alias_cache:
        return _alias_cache[key]
    now = time.monotonic()
    if _alias_deadline is None:
        _alias_deadline = now + _ALIAS_READ_BUDGET
    remaining = _alias_deadline - now
    if remaining <= 0:
        raise TimeoutError("alias read budget spent")
    child_env = dict(os.environ)
    child_env.update(a.split("=", 1) for a in env)
    try:
        proc = subprocess.run(
            ["git", *prefix[1:], "config", "--get", f"alias.{word}"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=remaining, env=child_env, **NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("alias read timed out") from exc
    except OSError as exc:
        # The push already ran, so git existed; a spawn failure here (EAGAIN,
        # EMFILE) is an alias that could not be read, not an unset one.
        raise LookupError("git config could not run") from exc
    else:
        if proc.returncode not in (0, 1):
            # 1 is git's "key not set"; anything else (128 for a corrupt
            # config or a bad -C path) means the alias could not be read.
            raise LookupError(f"git config exited {proc.returncode}")
        value = proc.stdout.strip() if proc.returncode == 0 else None
    _alias_cache[key] = value
    return value


def push_ident(cmd):
    """True if `cmd` contains a genuine `git push` simple command.

    Deliberately returns no `last` flag, unlike request_ident/draft_ident/
    close_ident/probe_ident. Those all decide a RELEASING change, which may fire
    only on positive evidence of its own success, so each needs to know whether
    the call's is_error belongs to it. Arming is the safe over-warn direction, so a
    push arms whether it succeeded or not -- a failed push that arms costs one
    warning, while waiting for proof would silently skip a real new head
    whenever the push shared a call with anything else (which, measured on this
    corpus, is nearly every push).

    A git alias of `push` arms like the push it expands to, and so does an
    alias whose expansion cannot be read, since arming is the safe direction
    (ai-config#1993). Leading `NAME=value` assignments are skipped first, so
    `GIT_CONFIG_COUNT=1 ... git p` and an assignment ahead of a literal push
    are both seen.

    Fails toward NOT-a-push on a parse error, so a malformed command never arms.
    """
    cmds = _simple_commands(cmd)
    if cmds is None:
        return False
    for argv in cmds:
        n = 0
        while n < len(argv) and _ASSIGNMENT_RE.match(argv[n]):
            n += 1
        env, rest = argv[:n], argv[n:]
        if _argv_push(rest):
            return True
        if expand_push_alias(
                rest, lambda prefix, word: _read_alias(env, prefix, word)
        ) is not None:
            return True
    return False


RX_CMD_MERGE = re.compile(
    r"(?:https?://[^/\s]+)?/?(?:api/v3/)?"
    r"repos/([\w.-]+)/([\w.-]+)/pulls?/(\d+)/merge(?:[?#]|$)", re.I)

RX_CMD_UPDATE_BRANCH = re.compile(
    r"(?:https?://[^/\s]+)?/?(?:api/v3/)?"
    r"repos/([\w.-]+)/([\w.-]+)/pulls?/(\d+)/update-branch(?:[?#]|$)", re.I)


def _argv_close(argv):
    """(is_close, num, repo) for one simple command's argv: a terminal action.

    Merging or closing a PR takes it past the point where requesting a reviewer
    means anything: GitHub ACCEPTS `POST /pulls/{n}/requested_reviewers` on a
    merged PR with HTTP 200 and adds nobody, so the obligation this guard
    reports becomes literally unsatisfiable and it re-fires forever
    (ai-config#1279, defect 3). A guard that cannot be satisfied trains everyone
    to narrate around it, which is how a guard stops being read at all.

    Structural and gh-SCOPED exactly like _argv_draft: the verb must be the argv
    of a real `gh pr` invocation, never a token inside some other command's
    string argument, so a `--body "gh pr merge"` cannot forge a discharge.
    Identity comes from the terminal command ITSELF, so a decoy PR number
    earlier in a chain cannot misdirect the clear onto a different PR.
    """
    if not argv or len(argv) < 2:
        return False, None, None
    if argv[0] == "gh" and len(argv) >= 3 and argv[1] == "pr":
        if argv[2] in ("merge", "close"):
            num, repo = _verb_ident(argv)
            return True, num, repo
    api = (argv[0] == "gh" and len(argv) >= 2 and argv[1] == "api") \
        or argv[0] in ("curl", "wget")
    if api:
        for t in _api_path_tokens(argv):
            m = RX_CMD_MERGE.match(t)
            if m:
                return True, m.group(3), f"{m.group(1)}/{m.group(2)}"
    return False, None, None


def _argv_update_branch(argv):
    """(is_update, num, repo) for a command that updates a PR branch."""
    if not argv:
        return False, None, None
    if argv[0] == "gh" and len(argv) >= 3 and argv[1] == "pr" and argv[2] == "update-branch":
        num, repo = _verb_ident(argv)
        return True, num, repo
    api = (argv[0] == "gh" and len(argv) >= 2 and argv[1] == "api") \
        or argv[0] in ("curl", "wget")
    if api:
        for t in _api_path_tokens(argv):
            m = RX_CMD_UPDATE_BRANCH.match(t)
            if m:
                return True, m.group(3), f"{m.group(1)}/{m.group(2)}"
    return False, None, None


def update_branch_ident(cmd):
    """(is_update, num, repo): True if cmd updates a PR's branch."""
    cmds = _simple_commands(cmd)
    if cmds is None:
        return False, None, None
    for a in cmds:
        ok, num, repo = _argv_update_branch(a)
        if ok:
            return True, num, repo
    return False, None, None


def close_ident(cmd):
    """(is_close, num, repo, last): does `cmd` merge or close a PR, and is that
    the LAST simple command?

    Mirrors draft_ident, including its fail-safe: `last` is what makes the
    harness `is_error` (the WHOLE call's exit status) authoritative for this
    command's own outcome, so a terminal action chained AHEAD of something else
    is treated as ambiguous and does NOT discharge -- as is one reached
    through `||`, which a succeeding left operand can skip at status 0
    (`_status_owned`, ai-config#3139). Fails toward not-a-close on a parse
    error, so it never fabricates a clear.
    """
    split = _split_commands(cmd)
    if split is None:
        return False, None, None, False
    for i, (_ops, argv) in enumerate(split):
        ok, num, repo = _argv_close(argv)
        if ok:
            return True, num, repo, _status_owned(split, i)
    return False, None, None, False


# Flags whose VALUE is a payload, a header, or a method rather than the request
# path. `gh api ... -f 'body=see repos/o/r/pulls/1038'` posts a COMMENT, and its
# field value can quote any pull at all, so a scan over every token read that
# write as a status read of PR 1038 and discharged its reviewer obligation
# (ai-config#3086 review). `--url` is deliberately absent: its value IS the
# request path, so it stays a candidate.
_API_VALUE_FLAGS = {
    "-f", "--field", "-F", "--raw-field", "-H", "--header",
    "-X", "--method", "--request", "-q", "--jq", "-t", "--template",
    "--input", "-p", "--preview", "--hostname", "--cache",
    "-d", "--data", "--data-raw", "--data-binary", "--data-urlencode",
    "-o", "--output", "-u", "--user", "-A", "--user-agent",
    "-e", "--referer", "-b", "--cookie", "-T", "--upload-file",
    "--post-data", "--post-file",
}


def _api_path_tokens(argv):
    """The tokens of a `gh api`/`curl`/`wget` argv that could be its PATH.

    A flag is never a path, and neither is the value of a flag that carries
    payload or metadata. An `=`-joined flag (`--field=x`, `-XPOST`) starts with
    `-` and is skipped as a flag. Anything left is a positional token, and the
    caller still anchors its own pattern to the token's start, so a value this
    filter fails to recognise cannot match a path in the middle of prose.

    Skipping too much only costs a probe unrecognised, which leaves the guard
    armed and warning -- the safe direction.
    """
    skip = False
    for t in argv[1:]:
        if skip:
            skip = False
            continue
        if t.startswith("-"):
            skip = t in _API_VALUE_FLAGS
            continue
        yield t


# The `gh pr view` field selections whose VALUES cannot carry free text, and
# the subset of them that actually reports a terminal state. A `gh pr view`
# result is only a status read when both hold: every selected field is machine
# shaped, and at least one of them names the state.
#
# `_PROBE_STATE_FIELDS` is the second half of RX_TERMINAL_STATE's vocabulary,
# kept as a set of gh field names rather than derived from that pattern, since
# the pattern also has to match REST snake_case bodies gh never emits.
_PROBE_STATE_FIELDS = {"state", "merged", "mergedat", "closed", "closedat"}
_PROBE_SAFE_FIELDS = _PROBE_STATE_FIELDS | {
    "isdraft", "number", "url", "id", "mergeable", "reviewdecision",
}


def _probe_selection(rest):
    """True when a `gh pr view`/`gh pr checks` selection is a STATUS read.

    An allowlist rather than a denylist of free-text fields, because a field
    this filter fails to recognise must cost a probe (leaving the guard armed
    and warning) rather than admit one.

    `--comments` and `--json comments,reviews` are the shell twins of the MCP
    `get_comments`/`get_reviews` methods PROBE_TOOL_METHODS excludes: their
    bodies are arbitrary comment text, and a comment quoting an API response --
    which PRs in this corpus do constantly -- would otherwise report a terminal
    state for a PR that has none (ai-config#3086 review). Requiring one state
    field in the selection is the second half: `--json number` reports no
    state at all, so reading it is not the observation that discharges.

    A selection is REQUIRED, so a bare `gh pr view <N>` is not a status read
    either. gh's non-TTY output for that form is not JSON at all: it prints
    tab-separated headers -- `state:` carrying a bare `OPEN` that
    RX_TERMINAL_STATE can never match -- and then the PR BODY verbatim. So the
    unselected form can only ever discharge on free text the description
    quotes, which is the `--comments` hole reached by asking for nothing rather
    than for the wrong thing (ai-config#3086 review). Requiring the selection
    also matches what the block message prescribes: `--json state,closed`.

    `--jq`/`--template` need no separate handling HERE: both project from
    whatever `--json` selected, so the allowlist already bounds what they can
    emit. The `gh api` arm of _argv_probe has no `--json` to bound, so it
    refuses a projection outright instead (see _api_projects).
    """
    fields = None
    for i, a in enumerate(rest):
        if a == "--comments":
            return False
        if a == "--json" and i + 1 < len(rest):
            fields = rest[i + 1]
        elif a.startswith("--json="):
            fields = a.split("=", 1)[1]
    if fields is None:
        return False
    sel = {f.strip().lower() for f in fields.split(",") if f.strip()}
    return sel <= _PROBE_SAFE_FIELDS and bool(sel & _PROBE_STATE_FIELDS)


# Flags that project a SUBSET of a `gh api` response body. `gh api` has no
# field selection of its own -- it always fetches the whole pull object -- so
# there is no allowlist to bound what a projection emits, unlike the `gh pr
# view` arm `_probe_selection` gates. `--jq .body` on an OPEN pull prints the
# DESCRIPTION as raw prose, and a description quoting an API response -- which
# PRs in this corpus do constantly -- then carries a terminal-state literal
# RX_TERMINAL_STATE matches, discharging the obligation with no reviewer
# requested and no close (ai-config#3086 review). The un-projected body cannot
# do that: there the description's own quotes are escaped inside gh's JSON, so
# the literal is double-escaped and the pattern does not reach it.
#
# So a projection costs the probe. That is the same armed direction
# _api_path_tokens and _probe_selection already prefer: a status read spelled
# this way is simply not recognised, and the guard keeps warning.
_API_PROJECTION_FLAGS = ("-q", "--jq", "-t", "--template")

# `gh` is a cobra/pflag program, so a shorthand also arrives inside a CLUSTER:
# `gh api ... -iq .body` is `--include` followed by `--jq`, whose value is the
# NEXT argument because nothing follows `q` in the cluster. pflag's
# parseSingleShortArg reads a bool shorthand (`-i` has a NoOptDefVal) without
# consuming a value and hands the rest of the cluster back to the loop, so the
# `q` is a flag rather than a value. An exact-token test does not see it, and
# not seeing it ADMITS the probe -- the unsafe direction, and the same hole
# `--jq .body` was refused for (ai-config#3086 review).
#
# So any single-dash token whose letters reach a `q` or a `t` counts. That
# over-refuses a cluster where the letter is really an attached value
# (`-Xstatus` is `--method status`), which costs a probe and nothing else --
# again the armed direction.
RX_API_SHORTHAND_PROJECTION = re.compile(r"-[A-Za-z]*[qt]")


def _api_projects(argv):
    """True when a `gh api`/`curl`/`wget` argv projects part of the body.

    Covers the long forms -- the bare flag and the `=`-joined spelling -- and
    every single-dash shorthand spelling the parser accepts: the bare `-q`, a
    value attached (`-q.body`), and a `q` or `t` inside a CLUSTER (`-iq .body`)
    (RX_API_SHORTHAND_PROJECTION).
    Scanned over the WHOLE argv for the same reason RX_DIFF_MEDIA is -- a
    projection flag's value is one _api_path_tokens skips, and refusing a probe
    only costs a warning.
    """
    for t in argv[1:]:
        if t in _API_PROJECTION_FLAGS:
            return True
        if t.startswith(("--jq=", "--template=")):
            return True
        if not t.startswith("--") and RX_API_SHORTHAND_PROJECTION.match(t):
            return True
    return False


def _argv_probe(argv):
    """(is_probe, num, repo) for a single-PR status read.

    `gh pr view <N>` / `gh pr checks <N>` whose selection can only report the
    state (_probe_selection), or an API call naming ONE pull --
    `gh api repos/o/r/pulls/<N>`. These discharge nothing by themselves -- they
    are only the CHANNEL through which a PR retired OUTSIDE this session (by a
    human, by the merge queue, or by a REST call this hook does not model as an
    action) becomes visible in the transcript. The discharge additionally
    requires the result body to report a terminal state, and the probe must name
    a PR number, so a repo-wide `gh pr list` -- whose body mentions many PRs and
    whose first match need not be the obligation's -- is deliberately NOT a
    probe.

    The API arm covers the REST close, `gh api repos/o/r/pulls/<N> -X PATCH -f
    state=closed`, which is neither a `gh pr` verb nor a structured tool and so
    reached no other path: the guard stayed armed on a PR the session had just
    closed (ai-config#3086 review). Method is deliberately NOT constrained here,
    unlike _argv_request's POST requirement, because every JSON method of that
    path returns the state -- and the discharge is gated on the RESULT reporting
    a terminal one, so a GET against a still-open PR clears nothing. What the
    method does not settle is the REPRESENTATION: the same path serves the
    pull's raw diff under an `Accept: application/vnd.github.diff` header, whose
    body is diff text and says nothing about the PR's state, so that header
    disqualifies the probe (RX_DIFF_MEDIA). Without it a PR whose diff touches
    an API fixture or a JSON snapshot discharged itself merely by having that
    diff read -- the shell twin of the MCP `get_diff` hole, reached through the
    REST spelling rather than through `gh pr diff` (ai-config#3086 review). A
    `--jq`/`--template` PROJECTION narrows the representation the same way and
    disqualifies the probe for the same reason (_api_projects).
    The path must name the pull ITSELF, with no sub-resource, so
    `pulls/<N>/requested_reviewers` is not a probe. And it must be the request
    PATH: scanning every token instead let a `-f body=...` payload quoting a
    pull URL register a comment-posting WRITE as a status read of whatever pull
    its prose mentioned (ai-config#3086 review), which is the silent-discharge
    class every releasing path here refuses.
    """
    if not argv:
        return False, None, None
    if argv[0] == "gh" and len(argv) >= 3 and argv[1] == "pr" \
            and argv[2] in ("view", "checks"):
        if not _probe_selection(argv[3:]):
            return False, None, None
        num, repo = _verb_ident(argv)
        return (num is not None), num, repo
    api = (argv[0] == "gh" and len(argv) >= 2 and argv[1] == "api") \
        or argv[0] in ("curl", "wget")
    if api:
        # Scanned over the WHOLE argv, unlike the path: the header is a value
        # _api_path_tokens deliberately skips, and refusing a probe is the
        # armed direction anyway, so a stray media type costs a warning.
        if any(RX_DIFF_MEDIA.search(t) for t in argv):
            return False, None, None
        # The representation can also be narrowed by PROJECTION rather than by
        # header, and the pull's own free text is one of the things it can
        # project (see _api_projects).
        if _api_projects(argv):
            return False, None, None
        for t in _api_path_tokens(argv):
            m = RX_CMD_PULL.match(t)
            if m:
                return True, m.group(3), f"{m.group(1)}/{m.group(2)}"
    return False, None, None


def probe_ident(cmd):
    """(is_probe, num, repo, last): mirrors close_ident, for a status read.

    `last` is `_status_owned`'s condition, so a probe reached through `||` is
    unattributable here exactly as it is there (ai-config#3139).
    """
    split = _split_commands(cmd)
    if split is None:
        return False, None, None, False
    for i, (_ops, argv) in enumerate(split):
        ok, num, repo = _argv_probe(argv)
        if ok:
            return True, num, repo, _status_owned(split, i)
    return False, None, None, False


# --- Redaction exemption ---------------------------------------------------
# A REDACTION PR carries the thing being redacted on the REMOVED side of every
# hunk -- deleting the literal is the whole change -- so the reviewer's input IS
# the secret. `ucdavis/bcs#610` records the concrete failure: the `@claude`
# reviewer quoted a network user id back into a PR comment while reviewing the
# PR that redacted it. `ucdavis/bcs#614` then merged a `redaction-gate` job that
# skips AUTOMATIC AI review on such a diff -- and an explicit
# `requested_reviewers` POST, which is exactly what this guard demands, routes
# straight around that gate.
#
# Without an exemption the guard has no terminating state on such a PR
# (ai-config#1392): refusing does not discharge it, recording the refusal on the
# PR does not, and the maintainer deciding "hold, no AI reviewer" does not.
# Its only discharges were a successful request -- the exposure -- and draft
# status, which misstates the reason and stalls the PR's own ARDI loop
# (shared/workflow/pr-on-claim.md). A guard no correct action can satisfy is one
# its reader learns to narrate around, so the fix is a discharge path that a
# correct action reaches.
#
# Detection is deliberately NOT inferred from the diff. This hook reads a
# transcript, not a repository, so it cannot see the hunks; and a discharge is
# the DANGEROUS direction (shared/principles/fail-fast.md), so the exemption is
# narrow and explicit rather than guessed. Two forms, preferred first:
#
#   * A `no-ai-review` LABEL on the PR. This is the stronger of the two because
#     it is a real repository artifact rather than a session's say-so, and it is
#     load-bearing rather than a token invented for this hook: `ucdavis/bcs`'s
#     own `ai-code-review.yml` already honours it, so applying it actually
#     prevents the review as well as recording that it was withheld. Like every
#     other releasing path here it discharges only on POSITIVE evidence the
#     label landed (last/atomic, non-failed), so a repo with no such label --
#     where `gh pr edit --add-label` errors -- gets no discharge from it.
#   * An `ALLOW_UNREVIEWED_REDACTION_PR=1` env-assignment prefix, the shape
#     `no-handrolled-verdict-parse.py` and `no-whole-file-punct-replace.py`
#     already use, for a repo that has no such label. This is the "something a
#     session can ASSERT" form, needed because on a redaction PR the correct
#     action set and the previous discharge set were disjoint.
EXEMPT_LABEL = "no-ai-review"
EXEMPT_ENV = "ALLOW_UNREVIEWED_REDACTION_PR=1"
RX_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# The REST labels endpoint is issue-scoped even for a PR, so it needs its own
# pattern -- RX_CMD_API matches only `pull`/`pulls` paths.
RX_CMD_LABELS = re.compile(
    r"repos/([\w.-]+)/([\w.-]+)/issues/(\d+)/labels", re.I)


def _mutating_api(argv):
    """True if a `gh api` argv performs a write.

    `-X POST` is the explicit form, and it is NOT the only one: `gh api --help`
    states that the method "is `GET` normally and `POST` if any parameters were
    added", so `gh api .../labels -f 'labels[]=no-ai-review'` is a POST with no
    `-X` anywhere. Requiring `-X POST` alone would miss the shape gh's own
    examples use (`gh api repos/{owner}/{repo}/issues/123/comments -f body=...`).
    An explicit `--method GET` sends the same parameters as a query string, so
    it is a read and is excluded.
    """
    if _post_method(argv):
        return True
    for i, a in enumerate(argv):
        au = a.upper()
        if au in ("-X", "--METHOD") and i + 1 < len(argv) \
                and argv[i + 1].upper() in ("GET", "HEAD"):
            return False
        if au.startswith("--METHOD=") and au.split("=", 1)[1] in ("GET", "HEAD"):
            return False
    return _has_flag(argv, "-f", "--raw-field", "-F", "--field")


def _names_label(argv):
    """True if some argv token carries EXEMPT_LABEL as a whole label name.

    Whole-name matching, not a substring: a label called `no-ai-review-later`
    is a different label, and `--add-label a,b` is one token carrying two
    names. The value may arrive as `--add-label=x`, `labels[]=x`, or a bare
    following token, so the token is split on both `=` and `,`.
    """
    for a in argv:
        if any(part == EXEMPT_LABEL
               for part in a.split("=")[-1].split(",")):
            return True
    return False


def _pr_ident(argv):
    """(num, repo) for any PR-naming argv: a `gh pr <verb> <N>` or an API path.

    Wider than _verb_ident alone so the env-assertion form can be attached to
    whatever read the session was going to run anyway (`gh pr view`,
    `gh pr comment`, `gh api repos/o/r/pulls/N`), rather than to one blessed
    verb. Identity still comes from THAT command's own argv, never from a
    whole-string scan, so a decoy number elsewhere in the line cannot
    misattribute the exemption.
    """
    num, repo = _verb_ident(argv)
    if num is not None:
        return num, repo
    for t in argv:
        n, r = _url_ident(t)
        if n is not None:
            return n, r or repo
    return None, repo


def _argv_exempt(argv):
    """(kind, num, repo) for one simple command's argv; kind is None/label/env.

    Both forms are gh-SCOPED and structural, exactly like _argv_request: the
    label token counts only as the argument of a real label-adding invocation,
    and the env token counts only as an actual leading VAR=VALUE assignment.
    So a `--body "... --add-label no-ai-review ..."` explaining the exemption,
    or a doc line quoting `ALLOW_UNREVIEWED_REDACTION_PR=1`, cannot forge one --
    which matters more here than for most detectors, since this file, its tests,
    and the message text below all contain both literals.
    """
    if not argv:
        return None, None, None
    # Env-assertion form: one or more leading `VAR=VALUE` tokens, one of them
    # ours. shlex keeps an assignment as a single token, so a mention inside a
    # quoted string arrives as part of some LARGER token and never matches the
    # exact-equality test here.
    i = 0
    env_ok = False
    while i < len(argv) and RX_ENV_ASSIGN.match(argv[i]):
        if argv[i] == EXEMPT_ENV:
            env_ok = True
        i += 1
    if env_ok:
        num, repo = _pr_ident(argv[i:])
        return "env", num, repo
    # Label form: `gh pr edit <N> --add-label no-ai-review` (the label may sit
    # in a comma-separated list), or a POST to the issue-labels endpoint.
    if argv[0] != "gh" or len(argv) < 3:
        return None, None, None
    if argv[1] == "pr" and argv[2] == "edit" \
            and _has_flag(argv[3:], "--add-label") and _names_label(argv[3:]):
        num, repo = _verb_ident(argv)
        return "label", num, repo
    if argv[1] == "api" and _mutating_api(argv) and _names_label(argv):
        for t in argv:
            m = RX_CMD_LABELS.search(t)
            if m:
                return "label", m.group(3), f"{m.group(1)}/{m.group(2)}"
    return None, None, None


def exempt_ident(cmd):
    """(kind, num, repo, last): does `cmd` exempt a redaction PR from review?

    `last` is reported for the same reason request_ident reports it -- the
    harness `is_error` belongs to the whole call, so it is authoritative for the
    label form only when the label command is last. The ENV form does not
    consult it: that assertion is lexical and depends on no API outcome, so
    requiring the command it prefixes to succeed would make the escape hatch
    fail for a reason unrelated to the assertion, which is how a guard with no
    reachable discharge is reproduced one layer in.

    A label command reached through `||` is not authoritative either, for the
    reason `_status_owned` gives (ai-config#3139).

    Fails toward no-exemption on a parse error, so a malformed command never
    discharges.
    """
    split = _split_commands(cmd)
    if split is None:
        return None, None, None, False
    for i, (_ops, argv) in enumerate(split):
        kind, num, repo = _argv_exempt(argv)
        if kind:
            return kind, num, repo, _status_owned(split, i)
    return None, None, None, False


def _exempt(obligations, live, num, repo):
    """Retire EVERY outstanding obligation for an exempted PR, and stop arming.

    Exemption is a property of the PR's CONTENT, not of one head: the removed
    side of the diff still carries the redacted literal after the next push, so
    unlike a reviewer request -- which is per-head -- this survives later pushes.
    Hence the pop from `live`, and hence retiring every obligation for the PR
    rather than the single best-ranked one _clear() removes. An open's
    obligation and a push's re-armed one can both be outstanding at once, and
    leaving one behind would reproduce the unsatisfiable state this exists to
    end.
    """
    if num is None:
        return
    obligations[:] = [o for o in obligations
                      if not (o["num"] == num and _repo_ok(o["repo"], repo))]
    live.pop(num, None)


def _opens_in(cmd):
    """([(index, num, repo, create_idx)], split) for every open (create/ready) in `cmd`.

    Structural and gh-scoped: returns each simple command that is a non-draft
    `gh pr create` or `gh pr ready`. For `create`, `create_idx` is its 0-based
    index among all `gh pr create` calls (both draft and non-draft) in `cmd`,
    allowing result URLs to be paired accurately even when draft creates precede
    non-draft ones. If `_split_commands` returns None on a parse failure, falls
    back to `_scrub_all` + `RX_OPEN` with no identity.
    """
    split = _split_commands(cmd)
    if split is None:
        cmd_open = _scrub_all(cmd)
        draft = bool(RX_DRAFT.search(cmd_open))
        if not draft and RX_OPEN.search(cmd_open):
            return [(0, None, None, 0)], []
        return [], []
    found = []
    create_count = 0
    for i, (_ops, argv) in enumerate(split):
        if not argv or argv[0] != "gh" or len(argv) < 3 or argv[1] != "pr":
            continue
        if _has_flag(argv[2:], "--help", "-h"):
            continue
        sub = argv[2]
        if sub == "create":
            c_idx = create_count
            create_count += 1
            if not _has_flag(argv[3:], "--draft", "-d"):
                _, repo = _verb_ident(argv)
                found.append((i, None, repo, c_idx))
        elif sub == "ready":
            if not _has_flag(argv[3:], "--undo"):
                num, repo = _verb_ident(argv)
                found.append((i, num, repo, None))
    return found, split


# Tools whose input is a SHELL COMMAND. Matching CLI patterns against any
# other tool's serialized input is the documentation/heredoc false positive
# README.md:265-271 warns about -- self-demonstrating here, since these very
# hook files contain the strings `gh pr create` and `requested_reviewers`.
SHELL_TOOLS = {"Bash", "bash", "run_command", "execute_command", "terminal", "shell"}

# Structured PR tools, matched on the tool NAME with arguments read as fields.
OPEN_TOOLS = {"create_pull_request", "mcp__github__create_pull_request"}
EDIT_TOOLS = {"update_pull_request", "mcp__github__update_pull_request"}
REQ_TOOLS = {"request_copilot_review", "mcp__github__request_copilot_review"}
# Structured tools that commit to a branch, re-heading whatever PR it backs.
PUSH_TOOLS = {"push_files", "mcp__github__push_files",
              "create_or_update_file", "mcp__github__create_or_update_file"}
CLOSE_TOOLS = {"merge_pull_request", "mcp__github__merge_pull_request"}
# Structured tools that READ one PR's state. Every other structured path here
# has an MCP twin and this one did not, so a remote/web session -- where `gh` is
# not on PATH at all -- had no way to make an outside close visible, and the
# guard's own prescribed remedy was unrunnable (ai-config#3086 review).
PROBE_TOOLS = {"pull_request_read", "mcp__github__pull_request_read"}
# ... and the ONLY method of that tool which reports the PR's own state. The
# same tool also serves `get_diff`, `get_files`, `get_comments`, `get_reviews`
# and friends, whose bodies are arbitrary diff or comment text -- so an
# ungated registration let any PR whose diff touches an API fixture or a JSON
# snapshot discharge its own obligation merely by having that diff read
# (ai-config#3086 review). The shell arm needs the same restriction and does
# not get it by construction: `gh pr diff`, the twin of `get_diff`, is indeed
# not a probe, but `gh pr view <N> --comments` and `--json comments,reviews`
# are the twins of `get_comments`/`get_reviews`, and the `gh pr view` arm
# matched them until _probe_selection was added -- so a comment quoting an API
# response discharged the PR it was posted on (ai-config#3086 review).
# `method` is REQUIRED by the tool's schema
# (measured 2026-09-04 against the server's own input schema), so demanding it
# explicitly rejects no legitimate call, and a missing one is treated as
# not-a-probe -- the direction that leaves the guard armed.
PROBE_TOOL_METHODS = {"get"}

# A result body reporting that a PR has reached a terminal state -- merged or
# closed. Tolerates the escaped quotes of a json.dumps'd tool_result, exactly as
# RX_RES_NUM does. Only ever consulted for a result whose own command named a
# single PR (see _argv_probe), so a body listing many PRs cannot discharge an
# obligation for one of them.
#
# The `closed`/`closedAt` alternatives mirror the `merged`/`mergedAt` ones, and
# their absence was a real asymmetry rather than a tidiness point: a probe that
# selects the FIELDS rather than the state string --
# `gh pr view <N> --json merged,mergedAt` -- discharged a merged PR, while the
# close-side equivalent `--json closed,closedAt` did not, so a PR closed
# without merging stayed armed and the guard demanded a reviewer request that
# GitHub answers with HTTP 200 and nobody added (ai-config#3086). `closed` is
# true for a merged PR too, which is correct here: both states are terminal for
# review purposes, and neither can take a reviewer that ever reviews.
#
# The `_?` in `merged_?At`/`closed_?At` covers the REST spellings, since the
# same field is `mergedAt` in gh's GraphQL-backed `--json` output and
# `merged_at` in a raw `gh api` body or an MCP `pull_request_read` result. The
# two channels report the same fact and only one of them was matched.
RX_TERMINAL_STATE = re.compile(
    r"\\?\"state\\?\"\s*:\s*\\?\"(?:MERGED|CLOSED)\\?\""
    r"|\\?\"merged\\?\"\s*:\s*true"
    r"|\\?\"merged_?At\\?\"\s*:\s*\\?\"\d"
    r"|\\?\"closed\\?\"\s*:\s*true"
    r"|\\?\"closed_?At\\?\"\s*:\s*\\?\"\d",
    re.I,
)

# A PR API path (`repos/o/r/pulls/1038`) inside a shell command, used by
# _url_ident and thence by _pr_ident alone: it attaches the redaction EXEMPTION
# to whatever PR-naming command a session was going to run anyway. Deliberately
# UNANCHORED, unlike RX_CMD_PULL and RX_CMD_REVIEWERS, which the probe and
# request paths use instead precisely so a pull path quoted in a payload cannot
# supply identity (ai-config#3086 review). Open, draft, and request identity are
# all resolved STRUCTURALLY from the specific simple command
# (_opens_in/draft_ident/request_ident), never from a whole-string scan -- a
# decoy PR number chained ahead would otherwise mislabel the obligation.
RX_CMD_API = re.compile(r"repos/([\w.-]+)/([\w.-]+)/pulls?/(\d+)", re.I)

# The same path with NOTHING after the number, used by _argv_probe to spot an
# API call about one pull itself rather than about one of its sub-resources.
# `pulls/1038/requested_reviewers` is a request, not a status read, and must not
# register as a probe; `pulls/1038` and `pulls/1038?foo=1` must.
#
# Applied with `.match()`, so it is anchored to the START of a token, and the
# optional host covers the `curl`/`wget` spelling
# (`https://api.github.com/repos/...`, or a GHES `/api/v3/` prefix). Anchoring
# is the second half of the fix _api_path_tokens begins: together they mean a
# pull path has to BE the request path rather than merely appear somewhere in
# the command line (ai-config#3086 review).
RX_CMD_PULL = re.compile(
    r"(?:https?://[^/\s]+)?/?(?:api/v3/)?"
    r"repos/([\w.-]+)/([\w.-]+)/pulls?/(\d+)(?:[?#]|$)", re.I)

# The same path with `/requested_reviewers` after the number, used by
# _argv_request for the same reason and with the same anchoring: the endpoint
# has to BE the request path, not a string quoted inside a `-f body=` payload.
RX_CMD_REVIEWERS = re.compile(
    r"(?:https?://[^/\s]+)?/?(?:api/v3/)?"
    r"repos/([\w.-]+)/([\w.-]+)/pulls?/(\d+)/requested_reviewers(?:[?#]|$)",
    re.I)

# The same endpoint with the owner, repo, and number left unread, for the path
# a session assembled from shell variables (`repos/$O/$R/pulls/$N/...`). That
# is a genuine request whose identity the command cannot supply, so it is
# recorded number-less and the result backfills it.
RX_CMD_REVIEWERS_ANY = re.compile(
    r"(?:https?://[^/\s]+)?/?(?:api/v3/)?"
    r"repos/\S*/requested_reviewers(?:[?#]|$)", re.I)

# An `Accept:` media type asking for a pull's DIFF or PATCH instead of its JSON.
# GitHub selects the representation by header alone, so `.../pulls/<N>` with
# `application/vnd.github.diff` (or the versioned `...github.v3.diff`, or the
# `.patch` sibling) returns raw diff text from the very path a status read uses
# -- which is why _argv_probe cannot decide on the path alone. `+json` does not
# match, so the ordinary `application/vnd.github+json` probe is unaffected.
RX_DIFF_MEDIA = re.compile(
    r"application/vnd\.github(?:\.[\w.+-]+)?\.(?:diff|patch)", re.I)

# A PR identity carried by a tool RESULT: the PR URL (owner/repo/number), gh's
# `Pull request owner/repo#N` success line, or a bare `"number"` field.
RX_RES_URL = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)", re.I)
RX_RES_API = re.compile(r"repos/([\w.-]+)/([\w.-]+)/pulls?/(\d+)", re.I)
# `gh pr ready`/`gh pr create` print `... Pull request owner/repo#N ...` (e.g.
# `Pull request o/r#42 is marked as "ready for review"`). A BARE `gh pr ready`
# (no number -- the ordinary way to ready the current branch's PR) carries no
# number in the command, so _opens_in yields num=None and the obligation is
# appended with num=None. Without recognizing this result shape the number never
# backfills, and _clear() (which refuses to touch a num=None obligation) can
# never discharge it -- a bare `gh pr ready` would then block every message for
# the rest of the session, contradicting the "cannot wedge a session" invariant.
RX_RES_HASH = re.compile(r"[Pp]ull [Rr]equest\s+([\w.-]+)/([\w.-]+)#(\d+)")
RX_RES_NUM = re.compile(r"\\?\"number\\?\"\s*:\s*(\d+)")

# A tool result that reports failure. Kept specific: a bare 4xx substring
# matches PR numbers like 422 or a `/pull/430` URL, so failure is keyed on an
# HTTP-status shape or an explicit error word, plus the harness `is_error`
# flag when present.
RX_FAILED = re.compile(
    r"\\?\"status\\?\"\s*:\s*4\d\d|HTTP\s+4\d\d|\berror\b|\bfailed\b"
    r"|cannot be requested|not found",
    re.I,
)

# A request discharge must NOT be blocked by an UNRELATED command's failure
# text chained into the same Bash call (`some_check; gh api ... POST`, or
# `<request> || echo done`). RX_FAILED above matches generic `error`/`failed`/
# `not found` -- ordinary shell noise -- so a successful request sharing a
# result body with such text would nag forever. The discharge therefore keys
# on this NARROWER signal: an actual API-failure SHAPE (a 4xx status or GitHub's
# "cannot be requested"), plus the tool call's own is_error exit status. A
# genuinely failed `gh api`/`gh pr edit` request exits non-zero (is_error) or
# returns a 4xx, so this still catches every real failure without firing on a
# neighbouring command's stderr.
# The `\\?\"` before/after `status` tolerates the escaped-quote shape a string
# tool-result body takes once `json.dumps()` wraps it (`\"status\":422`), as
# well as an unescaped `"status":422`; without it this 4xx alternative was dead
# for the ordinary string-content case and only `HTTP 4\d\d`/`is_error` caught a
# failure. Mirrors RX_RES_NUM's `\\?\"` handling.
RX_REQ_FAILED = re.compile(
    r"\\?\"status\\?\"\s*:\s*4\d\d|HTTP\s+4\d\d|cannot be requested",
    re.I,
)

# An `update_pull_request(draft=False)` error raised BEFORE the PR can have left
# draft (ai-config#1095, gap 2). Dropping a mark-ready obligation is the
# DANGEROUS direction -- it forgets a PR that may now be ready and unreviewed --
# so it needs positive evidence the transition did not apply, and is_error alone
# is not that: github-mcp-server's UpdatePullRequest (pkg/github/pullrequests.go)
# runs the REST edit, then the GraphQL lookup and markPullRequestReadyForReview,
# then the reviewer request, then a final `PullRequests.Get`, and an error in
# the last two steps comes back with is_error set on a PR that IS ready.
# So this lists only the messages returned at or before the mutation:
#   "failed to update pull request"      REST edit, before the mutation
#   "Failed to find pull request"        GraphQL lookup, before the mutation
#   "Failed to mark pull request ready"  the mutation itself failed
#   "failed to get GitHub GraphQL client"
# and deliberately omits "Failed to get pull request" (the final Get) and the
# bare "failed to get GitHub client" (raised both before the REST edit and
# before the final Get). The reviewer request's "failed to request reviewers"
# also comes after the mutation and is not listed, which is what lets a
# mark-ready with reviewers carry the same flag. Matched with upstream's exact
# casing, since that is what the server emits. An unrecognised message keeps
# the obligation -- the
# safe over-warn direction -- so a renamed upstream string degrades to the
# old behaviour rather than to a silent discharge.
RX_READY_NOT_APPLIED = re.compile(
    r"failed to update pull request|Failed to find pull request"
    r"|Failed to mark pull request ready for review"
    r"|failed to get GitHub GraphQL client"
)


def input_ident(inp):
    """(num, repo) from a structured tool's input fields."""
    num = inp.get("pullNumber") or inp.get("pull_number")
    num = str(num) if num is not None else None
    owner, rp = inp.get("owner"), inp.get("repo")
    repo = f"{owner}/{rp}" if owner and rp else None
    return num, repo


def result_idents(body):
    """List of (num, repo) parsed from a tool_result body string, in order."""
    matches = []
    for rx in (RX_RES_URL, RX_RES_API, RX_RES_HASH):
        for m in rx.finditer(body):
            matches.append((m.start(), m.group(3), f"{m.group(1)}/{m.group(2)}"))
    for m in RX_RES_NUM.finditer(body):
        matches.append((m.start(), m.group(1), None))
    if not matches:
        return []
    matches.sort(key=lambda x: x[0])
    results = []
    seen = set()
    for _pos, num, repo in matches:
        key = (num, repo)
        if key in seen:
            continue
        seen.add(key)
        if repo is None and any(n == num for n, r in results):
            continue
        if repo is not None:
            upgraded = False
            for idx, (n, r) in enumerate(results):
                if n == num and r is None:
                    results[idx] = (num, repo)
                    upgraded = True
                    break
            if upgraded:
                continue
        results.append((num, repo))
    return results


_OBL_SEQ = 0


def _new_obl(num, repo, tid, self_, slast, srnum, srrepo, push=False, cidx=None):
    """One outstanding-open record.

    `self_` marks an open whose SAME action also requested a reviewer, so the
    request's outcome is read from the open's own result. `slast`/`srnum`/`srrepo`
    carry that request's ordering and target so the `self` discharge can apply the
    same fail-safe guard as pending[tid] (discharge only on a last/atomic,
    same-PR, non-failed request). They are unread when `self_` is False.

    `push` marks an obligation re-armed by a push rather than by an open, so the
    warning can say the head moved instead of claiming the PR was never
    reviewed at all.

    `seq` is a monotonic birth index. The deferred `nonlast` sweep needs it:
    applied at end of scan with no ordering, a chained request already
    superseded by a credited standalone one would mark an obligation created
    afterwards, and the block would blame chaining for a head that simply moved
    (adversarial review on ai-config#3024).

    `cidx` records which `gh pr create` invocation in the command this open
    corresponds to when multiple creates exist in one command.
    """
    global _OBL_SEQ
    _OBL_SEQ += 1
    return {"num": num, "repo": repo, "tid": tid, "self": self_,
            "slast": slast, "srnum": srnum, "srrepo": srrepo, "push": push,
            "seq": _OBL_SEQ, "cidx": cidx, "res": False}


# A PR number seen in two DIFFERENT repositories. `live` is keyed by number
# alone -- deliberately, because a number's repo is often unknown at append time
# and backfills from the result, so keying by (num, repo) would file one PR
# under two keys and permanently suppress arming. The cost is that the same
# number in two repos collapses to one key, which would report ONE live PR when
# there are two and arm a push that is genuinely unattributable. Marking the
# number ambiguous keeps the exactly-one-live rule honest instead.
_AMBIGUOUS = object()


def _note_live(live, num, repo):
    """Record a PR this session opened or readied, once its number is known."""
    if num is None:
        return
    prev = live.get(num)
    if prev is _AMBIGUOUS:
        return
    if prev is not None and repo is not None and prev != repo:
        live[num] = _AMBIGUOUS      # same number, two repositories
        return
    live[num] = repo or prev


def _turn_transitions(blocks):
    """(PR number, tool_use_id) THIS turn drafts or retires; number None if
    unresolved.

    The arm and the transitions run on different clocks, and that difference is
    the whole defect. An arm fires synchronously while the tool_use is read; a
    draft or terminal transition is DEFERRED to its own tool_result, for the
    fail-safe reason that a releasing change may fire only on positive evidence
    it succeeded. So at the moment an arm fires, no transition from the same
    turn has been applied yet, and `live` still holds a PR the turn is about to
    retire.

    Scoping the check to the push's OWN command closed only the case where both
    sit in one chained Bash line. A turn can just as well carry them as separate
    tool_use blocks, and then neither order helps: read the push first and the
    sibling's transition is not registered yet, read it second and the
    transition is registered but still deferred. Asking about the TURN answers
    both, and subsumes the chained case, since the push's own block is one of
    the blocks examined here.

    A transition in an EARLIER turn is not a race: its tool_result arrives in
    the user message before the next assistant turn, so it has already been
    applied by the time any later arm fires.

    Returning a bare boolean was wrong, and wrong in the DANGEROUS direction. A
    turn-wide flag suppressed the arm for the live PR whenever any transition
    appeared anywhere in the turn, including one for a different, untracked PR
    -- the routine "merge an approved PR while still pushing fixes on the one I
    am driving" shape. That is a silent under-warn: the tracked PR gets a new
    head, nothing arms, and the guard never reports the very thing it exists
    for. So identity is resolved here exactly as every other function in this
    file resolves it, from the specific command rather than from anything else
    in the turn.

    `None` means a transition whose PR could not be resolved -- a bare
    `gh pr merge` or `gh pr ready --undo`, which act on the CURRENT branch's PR.
    Those suppress, on the same reasoning _note_drafted uses for the bare form:
    with one live PR the current branch's PR is that one.

    `gh pr create --draft` is deliberately NOT a target. It OPENS a new draft
    rather than transitioning a live PR, so treating it as one suppressed the
    arm for an unrelated PR that was never touched.

    Each transition carries its own tool_use_id, because knowing that a turn
    ATTEMPTED a transition is not knowing that the transition HAPPENED. The
    attempt is all this function can see -- it reads tool_use blocks, and a
    result exists for none of them yet -- so an arm suppressed on the attempt
    alone is suppressed on no evidence. A `gh pr ready --undo` that fails
    leaves the PR ready, unreviewed, and freshly re-headed by the push, which
    is the exact silent under-warn this hook exists to report. The id is what
    lets _rearm DEFER the decision to that transition's own result, the same
    way pending_clear and pending_close already defer their discharges.

    Fails toward "no transition" on anything unparseable, which only permits an
    arm -- the over-warn direction, per shared/principles/fail-fast.md.
    """
    out = []
    for b in blocks:
        if not isinstance(b, dict) or b.get("type") != "tool_use":
            continue
        name = b.get("name") or ""
        tid = b.get("id")
        inp = b.get("input")
        inp = inp if isinstance(inp, dict) else {}
        if name in CLOSE_TOOLS:
            out.append((input_ident(inp)[0], tid))
            continue
        if name in EDIT_TOOLS:
            if inp.get("draft") is True \
                    or str(inp.get("state") or "").lower() == "closed":
                out.append((input_ident(inp)[0], tid))
            continue
        if name in SHELL_TOOLS:
            cmds = _simple_commands(inp.get("command") or "")
            if cmds is None:
                continue
            for argv in cmds:
                ok, num, _repo = _argv_close(argv)
                if ok:
                    out.append((num, tid))
                    continue
                # `gh pr ready [<N>] --undo` only. The create form that
                # _argv_draft also matches opens a new PR instead.
                if len(argv) >= 3 and argv[0] == "gh" and argv[1] == "pr" \
                        and argv[2] == "ready" and _has_flag(argv[3:], "--undo"):
                    out.append((_verb_ident(argv)[0], tid))
    return out


def _note_drafted(live, num):
    """A PR went back to draft, so it leaves the live set and stops re-arming.

    The number is frequently absent: a bare `gh pr ready --undo` is the ordinary
    way to draft the CURRENT branch's PR, exactly as a bare `gh pr ready` is the
    ordinary way to ready it, so draft_ident yields num=None. Popping only on a
    known number would leave the entry in `live` and let a later push re-arm
    review for a PR that is legitimately drafted and needs none.

    With one live PR the bare form is unambiguous -- that PR is the one on the
    current branch -- so it is popped outright. With several, the transition
    cannot be attributed to any of them, and the honest answer is that `live` no
    longer supports the exactly-one-live rule _rearm depends on: every entry is
    marked ambiguous, which withholds arming rather than guessing which PR is
    still ready.
    """
    if num is not None:
        live.pop(num, None)
    elif len(live) == 1:
        live.clear()
    else:
        for key in live:
            live[key] = _AMBIGUOUS


def _mark_uncertain(live, uncertain, num):
    """Record that a transition may have retired a PR, without proof that it did.

    The number is frequently absent, for the reason _note_drafted gives: a bare
    `gh pr merge` or `gh pr ready --undo` is the ordinary way to act on the
    CURRENT branch's PR. The same tie-break applies here -- with one live PR the
    bare form is unambiguous, so that PR is the one marked.

    With several the transition cannot be attributed, and nothing is marked.
    That costs nothing: two or more live PRs already withhold the arm on their
    own, so there is no rival to de-count and no arm to rescue.
    """
    if num is None and len(live) == 1:
        num = next(iter(live))
    if num is not None:
        uncertain.add(num)


def _rearm(obligations, live, tid, turn_targets=(), pending_arm=None,
           uncertain=()):
    """Re-arm the reviewer obligation for the sole live PR, if a push earns it.

    Three gates, each of which alone withholds the arm:

      * EXACTLY ONE live PR, counting only the CERTAIN ones (see `uncertain`
        below). With none the push belongs to no tracked PR at all (the
        overwhelming majority of pushes -- a session that opened no PR must
        never be nagged). With two or more the push is unattributable, and
        arming every candidate would demand N requests for one push and wedge
        the session.
      * NO obligation already outstanding for that PR. Without this, N pushes
        between two requests stack N obligations that one request cannot clear,
        so the guard would nag forever after the user did exactly what it asked.
      * A number is known. An obligation with num=None can never be cleared by
        _clear(), so arming one would wedge the session.

    The synthetic `tid` can never equal a real tool_use_id, so a re-armed
    obligation is never mistaken for the open that a tool_result resolves.

    A same-turn transition targeting this PR DEFERS the arm rather than
    cancelling it. Suppressing outright treated the mere ATTEMPT as proof the
    PR was retired, and a transition that fails retires nothing: the PR stays
    ready, the push still re-headed it, and nothing would ever report it. That
    is the silent under-warn direction, and withholding an arm has the same
    effect as discharging one, so it owes the same positive evidence every
    other releasing path here owes (shared/principles/fail-fast.md). The
    candidate is parked under the transition's own tool_use_id and resolved by
    _resolve_arm when that result arrives.

    `uncertain` holds PRs a transition tried to retire without an attributable
    result. Membership in `live` answers two questions that pull in OPPOSITE
    safe directions once the answer is uncertain, which is why one flag cannot
    serve both:

      * "may a future push arm THIS PR?" -- keeping it is the over-warn
        direction, so an uncertain entry is still armable.
      * "does this entry make the push unattributable?" -- keeping it is the
        UNDER-warn direction, because a stale entry pushes the count past one
        and silently disables arming for every OTHER PR for the rest of the
        session.

    So an uncertain entry is skipped when counting rivals, and armed only when
    it is the sole live PR. A PR merged by a command chained ahead of a push no
    longer suppresses a later, unrelated PR's arm, while the sole-PR recovery
    that bounds the cost of ambiguity is kept.
    """
    certain = {n: r for n, r in live.items() if n not in uncertain}
    if len(certain) == 1:
        num, repo = next(iter(certain.items()))
    elif not certain and len(live) == 1:
        num, repo = next(iter(live.items()))
    else:
        return
    if num is None or repo is _AMBIGUOUS:
        return
    # This turn is drafting or retiring THIS PR, so the arm waits for that
    # transition's result. A transition for some OTHER PR is none of this
    # push's business and does not defer anything.
    hits = [t for (tnum, t) in turn_targets if tnum is None or tnum == num]
    if hits:
        if pending_arm is not None:
            for ttid in hits:
                pending_arm.setdefault(ttid, tid)
        return
    for ob in obligations:
        if ob["num"] == num and _repo_ok(ob["repo"], repo):
            return
    obligations.append(
        _new_obl(num, repo, "rearm:%s" % (tid,), False, False, None, None,
                 push=True))


def _resolve_arm(pending_arm, rid, failed, obligations, live, uncertain=()):
    """Settle an arm a same-turn transition deferred, now that its result is in.

    Fires only on POSITIVE evidence the transition FAILED. That asymmetry is
    deliberate, and it is narrower than "not confirmed to have succeeded":

      * FAILED -- the transition did not happen, so the PR is still ready and
        the push that re-headed it still owes a reviewer. Arm.
      * SUCCEEDED -- the PR is drafted or retired and owes nothing. Withhold.
      * AMBIGUOUS -- a transition chained ahead of another command shares one
        combined exit status with them, and which command produced it is not
        recoverable here (the operators are discarded, and a failing transition
        short-circuits a following `&&`), so this call cannot attribute an
        outcome to the transition at all (the combined-result rule in
        shared/principles/fail-fast.md). Withhold, which is what
        the draft and terminal discharges in this same call already do on the
        same input: an ambiguous call changes nothing in either direction
        rather than acting on ambiguity in one of them.

    Withholding on ambiguity is bounded in a way a wrong discharge is not: the
    PR stays in `live` precisely because that same ambiguity withheld its own
    pop, so the NEXT push re-arms. The miss costs one push, not the session.

    _rearm re-runs its own gates here, so a sibling transition that succeeded
    earlier in this same result message has already removed the PR from `live`
    and no arm fires.
    """
    ptid = pending_arm.pop(rid, None)
    if ptid is not None and failed:
        _rearm(obligations, live, ptid, uncertain=uncertain)


def _repo_ok(a, b):
    return a is None or b is None or a == b


def _mark_nonlast(obligations, num, repo, seq=None, tid=None):
    """Flag every obligation an undischargeable request for (num, repo) names.

    "Undischargeable", not "non-last": `undischargeable_requests` keeps a
    LAST-position request when an earlier request took `pending`'s slot, so
    position no longer describes what reaches here. The parameter names and
    the `nonlast` key keep their old spelling only because they are read in
    several places; the meaning is the function's, not the name's.

    Message-only: nothing here discharges or arms.

    Applied from a sweep after `scan`'s loop rather than where the request is
    seen, because the obligation it speaks about may not exist yet (`_rearm`
    appends on the push path) and may not know its number yet (a bare
    `gh pr create`/`ready` backfills it from the RESULT).

    `seq` and `tid` restore the ordering that deferral gives up. Without them a
    chained request already SUPERSEDED by a credited standalone one marks an
    obligation created afterwards, and the block blames chaining for a head
    that simply moved. An obligation born at or before the request is one the
    request could speak about; one born later is only reachable when the same
    tool_use created it, which is the push-in-the-same-call case
    (adversarial review on ai-config#3024).

    `_rearm` prefixes its own tid with ``rearm:``, so that spelling is admitted
    too -- without it the push-in-the-same-call case, which is the whole reason
    the tid escape exists, never matches.
    """
    if num is None:
        return
    for ob in obligations:
        if ob["num"] is None or ob["num"] != num \
                or not _repo_ok(ob["repo"], repo):
            continue
        if seq is not None and ob.get("seq", 0) > seq \
                and ob["tid"] not in (tid, "rearm:%s" % (tid,)):
            continue
        ob["nonlast"] = True


def _clear(obligations, num, repo):
    """Remove the best obligation a (num, repo) discharges, if any.

    Matches on PR number, preferring an exact owner/repo match over one where
    a side's repo is unknown. It deliberately does NOT clear an obligation
    whose own number is still unresolved: that would let a request for one PR
    silently discharge a different, unidentified one. A create's number is read
    from its result before any request could target it, so a resolved
    obligation is the normal state, and an unresolved one means a genuinely
    unparseable result -- which stays outstanding rather than being cleared by
    an unrelated request.
    """
    best, best_rank = None, 99
    for idx, ob in enumerate(obligations):
        if ob["num"] is not None and num is not None and ob["num"] == num \
                and _repo_ok(ob["repo"], repo):
            rank = 0 if (ob["repo"] and repo) else 1
            if rank < best_rank:
                best, best_rank = idx, rank
    if best is not None:
        obligations.pop(best)


def _clear_all(obligations, num, repo):
    """Remove ALL obligations matching (num, repo) when a PR reaches terminal state."""
    if num is None:
        return
    obligations[:] = [
        ob for ob in obligations
        if not (ob["num"] is not None and ob["num"] == num and _repo_ok(ob["repo"], repo))
    ]


def scan(path):
    """Return (obligations, text).

    `obligations` is a list of {"num", "repo", "tid", "self"} records, one per
    non-draft PR opened whose reviewer request has not been discharged.
    Tracked as a list (not a scalar timestamp or a number-keyed dict) so that
    two PRs, or the same number in two repositories, are two obligations.
    """
    obligations = []
    # (num, repo) per UNDISCHARGEABLE reviewer request, applied once after the
    # loop: see the `nonlast_reqs.append` site for why the marking cannot be
    # applied where the request is seen.
    #
    # Not "per non-last request", which this used to say: a last-position
    # request is kept when an earlier one took `pending`'s slot.
    nonlast_reqs = []
    pending = {}        # tool_use_id -> (num, repo) for reviewer requests
    pending_clear = {}  # tool_use_id -> (num, repo) for draft transitions
    pending_close = {}  # tool_use_id -> (num, repo) for merge/close actions
    pending_probe = {}  # tool_use_id -> (num, repo) for single-PR status reads
    # tool_use_id -> (num, repo) for a `no-ai-review` label add, whose discharge
    # waits on positive evidence the label actually landed.
    pending_exempt = {}
    # transition tool_use_id -> the push tool_use_id whose arm it deferred. An
    # arm may not be cancelled by a transition that merely tried and failed.
    pending_arm = {}
    # PR numbers a transition tried to retire without an attributable result.
    # They stay armable on their own, and stop counting as rivals that would
    # make some LATER PR's push unattributable. See _rearm.
    uncertain = set()
    # num -> repo for PRs this session opened or readied and still open. A
    # PR leaves on a draft transition and on any terminal state, so a later
    # push never re-arms review for a PR that can no longer take one.
    live = {}
    text = ""
    # A compacted session's transcript can carry its pre-compaction history
    # twice (measured on ai-config#2996: 4000 of 5135 `uuid`s repeated). Read
    # unguarded, each `gh pr create` then arms two obligations while one
    # request clears only one, so the guard re-fires on a discharged PR. A
    # line whose `uuid` was already read is the same event, not a new one.
    # Lines without a `uuid` are kept: nothing identifies them as repeats.
    seen_uuids = set()
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in standard_lines(fh):
            try:
                m = json.loads(line)
            except Exception:
                continue
            if not isinstance(m, dict):
                continue
            uuid = m.get("uuid")
            if isinstance(uuid, str) and uuid:
                if uuid in seen_uuids:
                    continue
                seen_uuids.add(uuid)
            blocks = (m.get("message") or {}).get("content") or m.get("content") or []
            if isinstance(blocks, str):
                blocks = [{"type": "text", "text": blocks}]
            elif not isinstance(blocks, list):
                blocks = []
            else:
                blocks = list(blocks)

            if "tool_calls" in m and isinstance(m["tool_calls"], list):
                for tc in m["tool_calls"]:
                    if isinstance(tc, dict):
                        tname = tc.get("name") or (tc.get("function") or {}).get("name") or ""
                        targs = tc.get("args") or tc.get("input") or (tc.get("function") or {}).get("arguments") or {}
                        if isinstance(targs, str):
                            try:
                                targs = json.loads(targs)
                            except Exception:
                                targs = {"command": targs}
                        tid = tc.get("id") or str(id(tc))
                        blocks.append({
                            "type": "tool_use",
                            "id": tid,
                            "name": tname,
                            "input": targs if isinstance(targs, dict) else {},
                        })
            # Which PRs THIS turn drafts or retires, computed over the whole
            # turn before any of its blocks are read -- a sibling call is
            # invisible to the push's own command, in either block order. Only
            # a transition targeting the live PR defers its arm, and only that
            # transition's own result decides whether the arm is cancelled.
            turn_targets = _turn_transitions(blocks)
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                kind = b.get("type")

                if kind == "tool_result":
                    rid = b.get("tool_use_id")
                    body = json.dumps(b.get("content") or "")
                    err = bool(b.get("is_error"))
                    failed = err or bool(RX_FAILED.search(body))
                    r_idents = result_idents(body)
                    rnum, rrepo = r_idents[0] if r_idents else (None, None)
                    # Resolve the opens that produced this result.
                    matched = [ob for ob in obligations if ob["tid"] == rid and not ob.get("res")]
                    paired = [None] * len(matched)
                    used_idents = set()

                    # Pass 1: exact PR number match (e.g. from `gh pr ready <N>`)
                    for i, ob in enumerate(matched):
                        if ob.get("num") is not None:
                            for j, (num_j, repo_j) in enumerate(r_idents):
                                if j not in used_idents and num_j == ob["num"] \
                                        and _repo_ok(ob.get("repo"), repo_j):
                                    paired[i] = (num_j, repo_j)
                                    used_idents.add(j)
                                    break

                    # Pass 2: exact repo match with create-index preference
                    for i, ob in enumerate(matched):
                        if paired[i] is None and ob.get("repo"):
                            cidx = ob.get("cidx")
                            if cidx is not None and cidx < len(r_idents) \
                                    and cidx not in used_idents \
                                    and r_idents[cidx][1] == ob["repo"]:
                                paired[i] = r_idents[cidx]
                                used_idents.add(cidx)
                                continue
                            for j, (num_j, repo_j) in enumerate(r_idents):
                                if j not in used_idents and repo_j and ob["repo"] == repo_j:
                                    paired[i] = (num_j, repo_j)
                                    used_idents.add(j)
                                    break

                    # Pass 3: by create-index (`cidx`)
                    for i, ob in enumerate(matched):
                        if paired[i] is None and ob.get("cidx") is not None:
                            cidx = ob["cidx"]
                            if cidx < len(r_idents) and cidx not in used_idents:
                                paired[i] = r_idents[cidx]
                                used_idents.add(cidx)

                    # Pass 4: remaining in-order fallback
                    j = 0
                    for i, ob in enumerate(matched):
                        if paired[i] is None:
                            while j < len(r_idents) and j in used_idents:
                                j += 1
                            if j < len(r_idents):
                                paired[i] = r_idents[j]
                                used_idents.add(j)
                                j += 1

                    keep = []
                    resolved_any = False
                    for ob in obligations:
                        if ob["tid"] != rid or ob.get("res"):
                            keep.append(ob)
                            continue
                        ob["res"] = True
                        # A mark-ready that failed before the PR left draft
                        # (is_error AND a pre-mutation message): the PR is
                        # still a draft, so there is nothing to review yet.
                        if ob.get("ready") and err \
                                and RX_READY_NOT_APPLIED.search(body):
                            continue
                        idx = matched.index(ob)
                        res_pair = paired[idx]
                        onum_i, orepo_i = res_pair if res_pair else (None, None)
                        # Failure handling:
                        # * failed, NOT a self create+reviewers obligation, AND
                        #   the PR's identity is STILL unknown (never in the
                        #   input, not in this result) -> the open itself is what
                        #   failed, no PR exists to track, so drop it.
                        # * failed AND self (a create+reviewers) -> keep outstanding
                        #   as safe over-warn.
                        if onum_i is None and ob["num"] is None \
                                and (not failed or not ob["self"]):
                            continue
                        if ob["num"] is None and onum_i:
                            ob["num"] = onum_i
                            resolved_any = True
                        if ob["repo"] is None and orepo_i:
                            ob["repo"] = orepo_i
                        _note_live(live, ob["num"], ob["repo"])
                        if ob["self"]:
                            same_pr = (ob["srnum"] is None
                                       or ob["srnum"] == ob["num"])
                            if ob["slast"] and not failed and same_pr:
                                continue
                            keep.append(ob)
                            continue
                        keep.append(ob)

                    opened_tid = any(ob["tid"] == rid for ob in matched)
                    if opened_tid and (resolved_any or not failed):
                        keep[:] = [o for o in keep if o["num"] is not None or (failed and o.get("self"))]
                    obligations[:] = keep
                    # Discharge the reviewer request that produced this result.
                    # A discharge is the DANGEROUS action -- it asserts the PR
                    # got its reviewer -- so it fires only on POSITIVE evidence
                    # the request itself succeeded, never merely on the absence
                    # of failure text.
                    #
                    # The one reliable success signal is the harness `is_error`
                    # exit status, but it is the exit status of the WHOLE Bash
                    # call -- its LAST simple command -- so it is authoritative
                    # for the request ONLY when the request is that last command
                    # (`last`), or when the call is a single structured tool
                    # (atomic, recorded with last=True). A request chained AHEAD
                    # of anything else shares its is_error with that command,
                    # and no other signal recovers the request's own
                    # outcome from the one combined result blob -- RX_REQ_FAILED
                    # catches a 4xx body but not a network error, a timeout, a
                    # 5xx, or a GraphQL/auth failure. Such a call is therefore
                    # AMBIGUOUS, and the guard fails toward NOT discharging (it
                    # keeps blocking -- the safe over-warn direction) rather than
                    # risk silently clearing a genuinely-failed request.
                    #
                    # So discharge only a last/atomic request whose own result
                    # neither errored nor carries a 4xx failure body.
                    if rid in pending:
                        rnum2, rrepo2, last2 = pending.pop(rid)
                        req_failed = (not last2) or err \
                            or bool(RX_REQ_FAILED.search(body))
                        if not req_failed:
                            _clear(obligations, rnum2 or rnum, rrepo2 or rrepo)
                    # A deferred draft transition clears its PR only on POSITIVE
                    # evidence the transition itself succeeded -- a clear is the
                    # DANGEROUS action (it asserts the PR is now a draft and
                    # needs no reviewer), so it obeys the same fail-safe rule the
                    # reviewer-request discharge above does.
                    #
                    # `is_error`/`failed` is the WHOLE call's exit status, so it
                    # is authoritative for the transition ONLY when the draft
                    # action is the last simple command (`clast`) or an atomic
                    # structured tool. A `gh pr ready --undo` that genuinely
                    # fails but is chained AHEAD of a succeeding command (e.g.
                    # `... --undo; echo done`, or `... --undo || true`) shares
                    # its is_error with that command -- so such a call
                    # is AMBIGUOUS and must NOT discharge (keep the PR tracked --
                    # the safe over-warn direction), never silently clear a
                    # still-ready, unreviewed PR.
                    #
                    # For the last/atomic case the BROAD `failed` (not the
                    # narrower RX_REQ_FAILED the request side uses) is
                    # deliberate: for a clear, over-warning is the SAFE direction,
                    # so a broader failure signal is strictly safer here -- per
                    # shared/principles/fail-fast.md, prefer keeping the over-warn
                    # rather than narrowing it to cut nags.
                    if rid in pending_clear:
                        cnum, crepo, clast = pending_clear.pop(rid)
                        clear_failed = (not clast) or failed
                        if not clear_failed:
                            _clear(obligations, cnum, crepo)
                            _note_drafted(live, cnum)
                            uncertain.discard(cnum)
                        elif failed:
                            # It certainly did NOT retire the PR.
                            uncertain.discard(cnum)
                        else:
                            # Non-last, non-failed: the outcome is unknowable,
                            # so the PR stays armable but stops blocking a
                            # later PR's arm.
                            _mark_uncertain(live, uncertain, cnum)
                        # This same result settles any arm the draft deferred:
                        # a draft that FAILED left the PR ready, so the push
                        # that re-headed it still owes a reviewer.
                        _resolve_arm(pending_arm, rid, failed, obligations,
                                     live, uncertain)
                    # A PR that MERGED or CLOSED is past the point where a
                    # reviewer request does anything: the POST this guard
                    # prescribes returns HTTP 200 on a merged PR and adds
                    # nobody, so the obligation cannot be discharged by
                    # complying with it (ai-config#1279, defect 3). Same
                    # fail-safe rule as the draft clear above -- the terminal
                    # action must be last/atomic and non-failed -- so a merge
                    # that failed, or one chained ahead of another command whose
                    # exit status is what `failed` really reflects, keeps the PR
                    # tracked. A bare `gh pr merge` names no number, so identity
                    # falls back to the result's own, exactly as the request
                    # discharge above does.
                    if rid in pending_close:
                        xnum, xrepo, xlast = pending_close.pop(rid)
                        # Same settlement as the draft clear above: a merge or
                        # close that FAILED retired nothing, so an arm it
                        # deferred is owed after all.
                        _resolve_arm(pending_arm, rid, failed, obligations,
                                     live, uncertain)
                        if xlast and not failed:
                            xnum, xrepo = xnum or rnum, xrepo or rrepo
                            _clear_all(obligations, xnum, xrepo)
                            # Terminal, so it can gain no further reviewable
                            # head: it leaves the live set, and no later push in
                            # this session re-arms review for it.
                            live.pop(xnum, None)
                            uncertain.discard(xnum)
                            if not live:
                                obligations[:] = [o for o in obligations
                                                  if o["num"] is not None]
                        elif failed:
                            uncertain.discard(xnum or rnum)
                        else:
                            # A terminal command chained ahead of something
                            # else. Whether it retired the PR is unknowable, so
                            # the entry stays for its own sake and stops
                            # counting against a later PR (see _rearm).
                            _mark_uncertain(live, uncertain, xnum or rnum)
                    # A PR merged OUTSIDE this session (by a human, or by the
                    # merge queue) leaves no action in the transcript -- only an
                    # observation. Discharged on POSITIVE evidence only: the
                    # probe named one PR, the read did not fail, and the body
                    # actually reports a terminal state.
                    if rid in pending_probe:
                        pnum, prepo, plast = pending_probe.pop(rid)
                        if plast and not failed and RX_TERMINAL_STATE.search(body):
                            _clear_all(obligations, pnum, prepo)
                            live.pop(pnum, None)
                            if not live:
                                obligations[:] = [o for o in obligations
                                                  if o["num"] is not None]
                    # A `no-ai-review` label exempts a redaction PR from the
                    # reviewer request, but only once the label has actually
                    # landed: a repo with no such label fails the add outright
                    # (`gh: label not found`), and a discharge on the ATTEMPT
                    # would clear the obligation while the PR carries no
                    # exemption at all. Same fail-safe shape as the draft and
                    # terminal discharges above, with the broad `failed` for the
                    # same reason -- over-warning is the safe direction here.
                    if rid in pending_exempt:
                        enum2, erepo2, elast2 = pending_exempt.pop(rid)
                        if elast2 and not failed:
                            _exempt(obligations, live, enum2 or rnum,
                                    erepo2 or rrepo)
                    continue

                if kind != "tool_use":
                    if kind == "text" and m.get("type") == "assistant":
                        if b.get("text", "").strip():
                            text = b["text"]
                    continue

                name = b.get("name") or ""
                tid = b.get("id")
                inp = b.get("input")
                if not isinstance(inp, dict):
                    inp = {}

                if name in OPEN_TOOLS:
                    if not inp.get("draft"):
                        num, repo = input_ident(inp)
                        # Structured tool: atomic (slast=True), and its reviewers
                        # field targets this PR's own number.
                        obligations.append(_new_obl(
                            num, repo, tid, bool(inp.get("reviewers")),
                            True, num, repo))
                        _note_live(live, num, repo)
                    continue
                if name in PUSH_TOOLS:
                    # These commit to a named branch, which re-heads whatever PR
                    # that branch backs. A write to the default branch is not a
                    # PR head, so it never arms.
                    if str(inp.get("branch") or "") not in ("", "main", "master"):
                        _rearm(obligations, live, tid, turn_targets,
                               pending_arm, uncertain)
                    continue
                if name in EDIT_TOOLS:
                    num, repo = input_ident(inp)
                    if str(inp.get("state") or "").lower() == "closed":
                        # Closing is terminal for review purposes, same as a
                        # merge. Atomic tool, so is_error reflects THIS change.
                        pending_close[tid] = (num, repo, True)
                        continue
                    if inp.get("draft") is False:
                        _note_live(live, num, repo)
                    if inp.get("draft") is True:
                        # Converting a ready PR back to draft defers review, but
                        # only if it SUCCEEDS. Clearing at tool_use time would
                        # forget a still-ready PR when the transition fails, so
                        # defer the clear to this call's own non-failed result.
                        # A structured tool is atomic -- one tool_use, one result
                        # -- so is_error reflects THIS transition: last=True.
                        pending_clear[tid] = (num, repo, True)
                    elif inp.get("draft") is False:
                        # Structured, atomic: slast=True, reviewers target num.
                        # Appended NOW, not deferred, so a successful mark-ready
                        # can never lose its obligation; the result loop drops
                        # it only on positive evidence the PR is still a draft
                        # (`ready`, RX_READY_NOT_APPLIED). With reviewers in
                        # the same call the reviewer-add runs AFTER the
                        # mutation, and its failure message ("failed to
                        # request reviewers") is not in that list, so such a
                        # failure still keeps the PR tracked.
                        obl = _new_obl(
                            num, repo, tid, bool(inp.get("reviewers")),
                            True, num, repo)
                        obl["ready"] = True
                        obligations.append(obl)
                    if inp.get("reviewers") and inp.get("draft") is not False:
                        # A structured tool call is atomic -- one tool_use, one
                        # result -- so is_error reflects THIS request, with no
                        # chained command to poison it: last=True -> trust err.
                        #
                        # But NOT when draft is False: that branch already
                        # appended a `self` obligation, whose discharge/keep is
                        # decided in the obligations loop by the BROAD `failed`
                        # (success -> discharge via the `self and not failed`
                        # drop; failure -> keep). Also registering `pending[tid]`
                        # here would add a SECOND discharge path for the same
                        # tid, keyed on the NARROWER RX_REQ_FAILED, that runs
                        # AFTER the obligations loop and `_clear()`s the very
                        # obligation the broad check just kept -- so a
                        # reviewer-add failing with plain-language text
                        # ("failed"/"error"/"not found") and no 4xx/HTTP shape,
                        # with is_error unset, would silently discharge a
                        # genuinely-unreviewed PR. The self-obligation path is
                        # sufficient and fail-safe on its own; the pending path
                        # is reserved for a reviewer-add with NO draft:false
                        # transition (a request against an already-ready PR).
                        pending[tid] = (num, repo, True)
                    continue
                if name in REQ_TOOLS:
                    rn, rr = input_ident(inp)
                    pending[tid] = (rn, rr, True)  # atomic; is_error is trusted
                    continue
                if name in CLOSE_TOOLS:
                    # Structured tool: atomic, so is_error reflects THIS merge.
                    cn, cr = input_ident(inp)
                    pending_close[tid] = (cn, cr, True)
                    continue
                if name in PROBE_TOOLS:
                    # A read, not an action: it discharges nothing by itself.
                    # The RESULT must still report a terminal state and must
                    # not have failed. Atomic, so `last` is True.
                    #
                    # Only the state-reading METHOD registers, mirroring the
                    # shell arm's restriction to `gh pr view`/`gh pr checks`
                    # (see PROBE_TOOL_METHODS): every other method returns a
                    # diff or a comment thread, over which a terminal-state
                    # match says nothing about this PR.
                    if str(inp.get("method") or "") not in PROBE_TOOL_METHODS:
                        continue
                    qn, qr = input_ident(inp)
                    pending_probe[tid] = (qn, qr, True)
                    continue
                if name not in SHELL_TOOLS:
                    continue  # never text-match a non-shell tool

                cmd_raw = inp.get("command") or inp.get("CommandLine") or inp.get("cmd") or inp.get("script") or ""
                # DETECTION (is this an open/draft?) blanks EVERY quote, since
                # `gh pr create`/`ready` is always a leading command word and a
                # quoted example must not forge an obligation. IDENTITY (which
                # PR) is resolved STRUCTURALLY from the specific simple command
                # by _opens_in/draft_ident/request_ident -- never a whole-string
                # scan, which matched a decoy PR number chained ahead
                # (`gh pr view 42 && gh pr ready`) and mislabeled the obligation.
                cmd_open = _scrub_all(cmd_raw)
                draft = bool(RX_DRAFT.search(cmd_open))
                _dok, dnum, drepo, dlast = draft_ident(cmd_raw)
                opens_found, split_open = _opens_in(cmd_raw)
                reqs_parsed = _requests_in(cmd_raw)
                reqs_found, _split_reqs = reqs_parsed
                requested, rnum, rrepo, rlast = request_ident(cmd_raw, _reqs=reqs_parsed)
                pushed = push_ident(cmd_raw)
                uok, unum, urepo = update_branch_ident(cmd_raw)
                # Draft is checked: `gh pr ready --undo` matches RX_OPEN too,
                # and it is the draft action that decides for that PR. The clear is
                # deferred to the command's own non-failed result.
                if _dok:
                    pending_clear[tid] = (dnum, drepo, dlast)
                elif draft:
                    pending_clear[tid] = (dnum, drepo, dlast)
                if len(opens_found) == 1:
                    _i, onum, orepo, cidx = opens_found[0]
                    obligations.append(_new_obl(
                        onum, orepo, tid, requested, rlast, rnum, rrepo, cidx=cidx))
                    if requested and not rlast and rnum is None and onum is None \
                            and _repo_ok(orepo, rrepo):
                        obligations[-1]["nonlast"] = True
                    _note_live(live, onum, orepo)
                elif len(opens_found) > 1:
                    for idx_cmd, onum, orepo, cidx in opens_found:
                        self_k, rnum_k, rrepo_k = False, None, None
                        slast_k = False
                        if split_open and idx_cmd < len(split_open):
                            is_req, _rn, _rr = _argv_request(split_open[idx_cmd][1])
                            if is_req:
                                self_k = True
                                slast_k = _status_owned(split_open, idx_cmd)
                                rnum_k = onum
                                rrepo_k = orepo
                        if not self_k:
                            for j, req_num, req_repo in reqs_found:
                                if j != idx_cmd and req_num is not None:
                                    if onum and onum == req_num:
                                        self_k = True
                                        slast_k = _status_owned(split_open, j)
                                        rnum_k = req_num
                                        rrepo_k = req_repo
                                        break
                        obligations.append(_new_obl(
                            onum, orepo, tid, self_k, slast_k, rnum_k, rrepo_k, cidx=cidx))
                        if self_k and not slast_k and rnum_k is None and onum is None \
                                and _repo_ok(orepo, rrepo_k):
                            obligations[-1]["nonlast"] = True
                        _note_live(live, onum, orepo)
                opened = bool(opens_found)
                # A create --reviewer both opens and requests; its `self` flag
                # discharges it on the create's own result, so it is not also a
                # separate pending request here.
                if requested and not opened:
                    pending[tid] = (rnum, rrepo, rlast)
                for _rn, _rr in undischargeable_requests(cmd_raw, _reqs=reqs_parsed):
                    # EVERY request in the chain that will not discharge,
                    # not just the first: `request_ident` returns one match,
                    # so a call requesting reviewers for two PRs named only
                    # one of them (Copilot on ai-config#3024).
                    #
                    # Each is undischargeable for one of three reasons. It is
                    # followed by another simple command, so the status the
                    # discharge reads is that chain's combined status and
                    # cannot be attributed to the request -- and whether it ran
                    # at all is unknown here, since an earlier failure in a
                    # `&&` chain short-circuits it away. Or it sits last but is
                    # not the request `pending` was keyed on, because an
                    # earlier request in the same chain took that slot, so
                    # nothing offers it a status to be judged by. Or it is
                    # last and owns the slot, but sits after `||`, where a
                    # succeeding left operand skips it while the call still
                    # exits 0 (ai-config#3139), so the status says nothing
                    # about whether it ran. That
                    # is indistinguishable, from inside the turn, from a request
                    # that failed -- the POST returns 200, the reviewer may even
                    # review -- and the block message otherwise names only
                    # failure as the cause, so the reader re-issues the same
                    # shape and the guard re-fires unchanged. Record it so
                    # the message can say that a request was made at all,
                    # rather than naming failure as the only possibility
                    # -- it deliberately does NOT claim which of chaining and
                    # failure occurred, since the transcript cannot tell them
                    # apart, and neither does it distinguish the three reasons
                    # above, which differ in nothing the reader would act on
                    # (ai-config#3017).
                    #
                    # DEFERRED to after the loop rather than applied here: the
                    # obligation this request speaks about may not exist yet
                    # (`_rearm` appends on the push path) and may not know its
                    # number yet (a bare `gh pr create`/`ready` backfills it
                    # from the RESULT, which arrives in a later block). Only a
                    # sweep at the end sees every obligation in its final
                    # state (Copilot on ai-config#3024).
                    nonlast_reqs.append((_rn, _rr, _OBL_SEQ, tid))
                # Terminal actions and status reads are registered regardless of
                # the branches above: `gh pr merge` is neither an open nor a
                # draft transition, and a `gh pr view` chained after a create
                # must still be able to report that PR merged later.
                cok, cnum, crepo, clast2 = close_ident(cmd_raw)
                if cok:
                    pending_close[tid] = (cnum, crepo, clast2)
                pok, pnum, prepo, plast = probe_ident(cmd_raw)
                if pok:
                    pending_probe[tid] = (pnum, prepo, plast)
                # A redaction PR must not reach an automated reviewer at all, so
                # its exemption is registered here, BEFORE the push arm below:
                # the env form takes effect immediately (it depends on no API
                # outcome), so a call that both asserts the exemption and pushes
                # finds an empty `live` and arms nothing.
                #
                # The label form waits for its own result, and that result can
                # only be attributed when the label add is the chain's LAST
                # simple command. So `<label add> && git push` does NOT
                # discharge: the push arms synchronously here, the label's
                # result is ambiguous (elast2 False), and the guard keeps
                # warning even though the label genuinely landed. That is the
                # safe direction, and it is deliberately NOT fixed by dropping
                # the `last` requirement -- doing so would read a later
                # command's exit status as the label add's own, which is the
                # silent-discharge class every other releasing path here
                # blocks. Run the label add on its own, exactly as
                # shared/workflow/pr-on-claim.md already requires of the
                # reviewer-request POST for the same reason; the reverse
                # ordering (`git push && <label add>`) also discharges, since
                # the label add is last.
                ekind, enum, erepo, elast = exempt_ident(cmd_raw)
                if ekind == "env":
                    _exempt(obligations, live, enum, erepo)
                elif ekind == "label":
                    pending_exempt[tid] = (enum, erepo, elast)
                # A push re-heads the PR, so the per-head reviewer request is
                # owed again. Checked last: a call that both pushes and requests
                # (`git push && gh api ... -X POST`) arms here and is discharged
                # by that same call's result, which is correct -- the request
                # came after the push. Arming needs no result, per push_ident.
                #
                # But NOT when the same call also drafts, merges, or closes a
                # PR. Those two transitions are DEFERRED to this call's result
                # while the arm fires here, synchronously, so a chained `gh pr
                # merge 1038 --squash && git push -u origin next-branch` would
                # arm 1038 off a `live` set the same call is about to empty.
                # That direction is not a harmless over-warn: a merged PR cannot
                # take a reviewer (ai-config#1279, defect 3), and when the
                # terminal command is not last its own discharge is withheld as
                # ambiguous, so the arm it raced would stand unsatisfiable. One
                # call cannot both retire a PR and owe review on it, so the arm
                # yields to the transition -- but only DEFERS to it, since a
                # transition that fails retires nothing (see _resolve_arm).
                if pushed or uok:
                    if uok and unum is not None:
                        _note_live(live, unum, urepo)
                    _rearm(obligations, live, tid, turn_targets, pending_arm,
                           uncertain)
    # One sweep, after every obligation exists and every number is backfilled.
    for _rn, _rr, _rs, _rt in nonlast_reqs:
        _mark_nonlast(obligations, _rn, _rr, _rs, _rt)
    return obligations, text


def main() -> int:
    # Checked before the transcript is read: while the moratorium stands there
    # is no request to demand, so there is nothing to scan for.
    if moratorium_active():
        return 0

    try:
        payload = json.load(sys.stdin)
        transcript = payload.get("transcript_path") or ""
        obligations, text = scan(transcript)
    except Exception:
        return 0  # fail open

    if not text or not obligations:
        return 0

    # Filter out obligations for PRs that are already merged/closed in live state,
    # or whose current head commit has already been reviewed by Copilot (ai-config#3889).
    active_obligations = []
    for ob in obligations:
        num = ob.get("num")
        repo = ob.get("repo")
        if num and _check_live_pr(num, repo):
            continue
        active_obligations.append(ob)
    obligations = active_obligations

    if not obligations:
        return 0

    # Past this copy's own date, and only now that a block is due: a stale
    # copy defers to main's date (ai-config#3141).
    canonical_end = _canonical_moratorium_end()
    if canonical_end is not None and _today() < canonical_end:
        return 0

    named = sorted({o["num"] for o in obligations if o["num"]}, key=int)
    which = ", ".join("#" + n for n in named) if named else "a PR"

    # An obligation re-armed by a push states a different fact from one armed by
    # an open -- the PR was reviewed, at a commit that is no longer its head --
    # so it gets its own lead paragraph. Both can be outstanding at once.
    pushed_only = all(o["push"] for o in obligations)
    lead = (
        "You pushed a new head to {w} in this session and no SUCCESSFUL "
        "reviewer request follows that push.\n\n"
        "A reviewer request is per-HEAD, not per-PR: an earlier round's "
        "request was answered at a commit that is no longer this PR's head, so "
        "nothing has read the code you just pushed. Nothing re-requests a "
        "reviewer on your behalf."
    ) if pushed_only else (
        "You opened or readied {w} in this session and no SUCCESSFUL "
        "reviewer request follows for it.\n\n"
        "Opening a PR auto-triggers the repo's own review workflow but does "
        "NOT summon Copilot, which reviews only when explicitly requested. The "
        "auto-triggered half is what disguises this: the PR shows "
        "review-shaped activity while nothing has read the diff."
    )

    # Sentinel scoped to this transcript AND this message, so a later session
    # ending with the same recap text does not silently skip the guard. The
    # mode is part of the key so a push re-arm is not suppressed by an earlier
    # open-block that happened to name the same PR from the same message.
    key = hashlib.sha256(
        (transcript + "\0" + text + "\0" + which + "\0" + str(pushed_only))
        .encode()).hexdigest()[:16]
    sentinel = os.path.join(tempfile.gettempdir(), f".claude-unreviewed-pr-{key}")
    if os.path.exists(sentinel):
        return 0
    try:
        open(sentinel, "w", encoding="utf-8").close()
    except Exception:
        pass

    # A request WAS issued for one of these PRs and was not credited, which is
    # a different fact from no request at all and has a different remedy.
    # Named, not aggregated with a bare any(): the paragraph asserts a fact
    # about a SPECIFIC PR, and several can be outstanding at once. Saying "this
    # PR" over a mixed set tells the reader a request exists for one that never
    # had one -- the same overclaim the rnum guard above prevents at marking
    # time, reappearing at aggregation (ai-config#3017 review round 4).
    flagged = sorted({o["num"] for o in obligations
                      if o.get("nonlast") and o["num"]}, key=int)
    # Plural-aware: each API request targets exactly ONE PR, so a singular
    # sentence over several flagged numbers is wrong twice -- grammatically,
    # and about how many requests were made (Copilot on ai-config#3024).
    names = ", ".join("#" + n for n in flagged)
    # "shared a call", not "chained AHEAD of another command". The latter was
    # true of every flagged request until `undischargeable_requests` began
    # keeping a LAST-position request whose slot `pending` had already given to
    # an earlier one -- nothing follows that request, so the message sent the
    # reader looking for an operator that is not there. That is the same harm
    # the `sole_failed` arm exists to prevent, arriving through the other door
    # (adversarial review on ai-config#3071).
    #
    # One sentence rather than a branch per reason: the three differ in WHY
    # the status is unattributable, and not at all in what the reader does
    # about it, so a further branch would buy a distinction with no action
    # behind it.
    chained = ((
        "A reviewer request for %s appears in the transcript and was not "
        "credited: it shared a call with another command, so this guard "
        "does not attribute that call's exit status to it. What the request "
        "itself did is therefore unknown from here -- it may have returned "
        "200 with a review landing, it may have failed, and a `&&` or `||` chain may "
        "have short-circuited before it ran at all. That is why this looks "
        "identical to a request that failed.\n\n" % names
    ) if len(flagged) == 1 else (
        "Reviewer requests for %s appear in the transcript and none was "
        "credited: each shared a call with another command, so this guard "
        "does not attribute any call's exit status to its own request. What "
        "each request did is therefore unknown from here -- one may have "
        "returned 200 with a review landing, one may have failed, and a `&&` or `||` "
        "chain may have short-circuited before it ran at all. That is why "
        "this looks identical to requests that failed.\n\n" % names
    )) if flagged else ""

    print(json.dumps({
        "decision": "block",
        "reason": (
            lead.format(w=which) + "\n\n"
            + chained +
            "Request it now, as the only command in this call. If it is "
            "chained ahead of anything else, including the verification "
            "below, the exit status the discharge reads cannot be "
            "attributed to it, and the request is not credited. Quote "
            "every placeholder -- "
            "an unquoted `<` is a shell redirect:\n\n"
            "    gh api \"repos/<owner>/<repo>/pulls/<N>/requested_reviewers\" "
            "\\\n      -X POST -f "
            "'reviewers[]=copilot-pull-request-reviewer[bot]'\n\n"
            "Then, in a SEPARATE call, verify a review actually lands at the "
            "current head -- the request itself can 422, and a pending request "
            "can vanish from both `reviewRequests` and the GET endpoint (see "
            "memories/gh-cli.md). Note the list below is per-PR, not "
            "per-head: a review satisfies THIS head only when its `sha` "
            "equals `head`, so read those two rather than the number of "
            "reviews.\n\n"
            "    gh pr view \"<N>\" --json headRefOid,reviews \\\n"
            "      --jq '{head: .headRefOid[0:8], copilot: [.reviews[] "
            "| select((.author.login // \"\") | startswith(\"copilot\")) "
            "| {sha: .commit.oid[0:8], at: .submittedAt}]}'\n\n"
            "Three legitimate reasons to defer, and none is silence:\n\n"
            "  * The PR is CLOSED without merging, or already MERGED. Nothing "
            "is owed there: GitHub answers the request POST with HTTP 200 and "
            "adds nobody, so no review ever lands and the verification above "
            "can never succeed -- the obligation is undischargeable by the "
            "means prescribed here (ai-config#3086). This guard clears a "
            "terminal PR on its own, so seeing this means it has not "
            "CREDITED the transition -- either the transition never appeared "
            "in this transcript at all, or the close was chained ahead of "
            "another command or failed, so its own exit status could not be "
            "attributed to it, or the state was read in a form this "
            "guard does not credit as a status read. In each case, "
            "make the state visible with a single-PR status read, as "
            "the only command in its call:\n\n"
            "        gh pr view \"<N>\" -R \"<owner>/<repo>\" "
            "--json state,closed\n\n"
            "    Where `gh` is unavailable (a remote or web session), the "
            "MCP twin reads the same state: `pull_request_read` with "
            "method `get`, `pullNumber` <N>, and the owner/repo.\n\n"
            "  * The PR is deliberately a DRAFT -- a draft does not trigger "
            "the review bot (see shared/workflow/pr-on-claim.md). Say so "
            "explicitly.\n"
            "  * The diff REDACTS a secret or a participant identifier. Then "
            "requesting a reviewer IS the exposure: the removed side of every "
            "hunk carries the thing being redacted, so the reviewer's input is "
            "the secret (ucdavis/bcs#610). Hold the AI review, say so on the "
            "PR, and record the exemption so this stops asking:\n\n"
            "        gh pr edit \"<N>\" -R \"<owner>/<repo>\" "
            "--add-label no-ai-review\n\n"
            "    where the repo honours that label, or, where it does not:\n\n"
            "        ALLOW_UNREVIEWED_REDACTION_PR=1 gh pr view \"<N>\" "
            "-R \"<owner>/<repo>\" --json number\n\n"
            "    Run the label add on its own: chained AHEAD of another "
            "command, it shares one exit status with that command, so its "
            "own outcome cannot be attributed and the exemption is "
            "withheld.\n\n"
            "Writing \"review owed\" into a recap does not discharge this."
        ),
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())

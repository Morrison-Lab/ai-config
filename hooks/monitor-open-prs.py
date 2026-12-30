#!/usr/bin/env python3
"""Continuously poll the open GitHub PRs and GitLab merge requests in the user's scope."""
import functools
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

_LIB = os.path.join(os.path.dirname(os.path.dirname(
    os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from poll_errors import record_poll_error  # noqa: E402
from start_retry import run_retrying_start  # noqa: E402

POLL_SECONDS = 120
# How much of a CLI's own output an error entry keeps. The entry reaches the
# next prompt through inject-pr-monitor-status.py, so it is bounded. It is
# the TAIL, because glab's `could not authenticate to one or more ...`
# summary comes last -- but each instance's diagnosis (`API call failed`,
# `could not read the token`) is the FIRST status line of its block, so the
# bound has to hold whole blocks rather than line endings. Rendered from
# status.go's own format strings, a fully configured instance's block is
# about 480 characters. The longest branch -- a 401 on an
# environment-variable token -- adds at least three hint lines to the block
# (a fourth when the host is configured for OAuth) and a three-line trailer
# before the summary, for about 1450, and optional `Subfolder:` and
# `SSH Host:` lines can take one block past 1700. 4000 holds that with room
# for a second default block; test-monitor-open-prs.py pins the env-token
# rendering and a default block to fit together. A `glab api` or `gh`
# diagnosis is one line.
ERROR_TAIL = 4000

# The fields of a merge request kept in the state file, the counterpart of
# the `--json` list gh_search_prs() asks gh for. The rest of the object is
# volatile (`user_notes_count`, `detailed_merge_status`, ...) and would
# change the fingerprint -- and re-inject every description into the next
# prompt -- on every poll.
MERGE_REQUEST_FIELDS = ("iid", "references", "title", "updated_at", "web_url")
# The file and the "kind" marker keep their pre-GitLab names on purpose. A
# daemon started before the GitLab support landed keeps writing this path
# every poll, ensure() reads the pid from it, and scripts/install-pr-monitor.py
# stops the pid recorded in it -- renaming it would leave that daemon running
# beside a second one, with both files surfaced whenever either changes.
# Nothing reads "kind". The file holds GitLab merge requests too; see
# poll_once().
STATE_PATH = os.path.join(tempfile.gettempdir(), "claude-pr-monitors", "all-open-prs.json")
IS_WINDOWS = os.name == "nt"
# The daemon runs under pythonw, which has no console. On Windows a console
# program started from a console-less parent gets a NEW console window unless
# told otherwise, so every `gh`/`glab` call below flashed a window on the
# desktop every poll -- several per cycle, forever, for as long as the
# session lived. The flag was only ever applied to the daemon's own launch.
NO_WINDOW = ({"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
             if IS_WINDOWS else {})


def _run_once(command, **kwargs):
    return subprocess.run(command, **kwargs, **NO_WINDOW)


def run_cli(command, **kwargs):
    """Run one `gh` or `glab` command, retrying when Windows fails to start it."""
    return run_retrying_start(_run_once, command, **kwargs)


def write_state(value):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    temporary = f"{STATE_PATH}.{os.getpid()}.tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True)
    os.replace(temporary, STATE_PATH)


def sweep_orphans():
    """Delete the temporary state files that a killed monitor left behind.

    Covers the per-PR pollers of no-unmonitored-pr.py too, which write to the
    same directory. A write takes far less than one poll, so a file older than
    that has no writer (ai-config#2106).
    """
    oldest = time.time() - POLL_SECONDS
    for path in glob.glob(os.path.join(glob.escape(os.path.dirname(STATE_PATH)), "*.json.*.tmp")):
        try:
            if os.path.getmtime(path) < oldest:
                os.unlink(path)
        except OSError:
            pass  # already gone, or held open; the next poll tries again


def _alive_windows(pid):
    # memories/python.md: os.kill(pid, 0) on Windows maps to
    # GenerateConsoleCtrlEvent, where success does not track liveness, so
    # the probe goes through OpenProcess instead. A recycled pid whose new
    # process happened to exit with STILL_ACTIVE (259) reads as alive;
    # accepted, since a wrong True only delays one respawn cycle.
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False
        return exit_code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def alive(pid):
    # Non-positive pids are refused before any platform probe: signal 0 to
    # -1 would address an entire process group on POSIX rather than one pid.
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if IS_WINDOWS:
        return _alive_windows(pid)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as stream:
            return json.load(stream)
    except Exception:
        return {}


GH_PATH = shutil.which("gh")
GLAB_PATH = shutil.which("glab")


def require_cli():
    if GH_PATH is None and GLAB_PATH is None:
        sys.exit("FATAL: cannot resolve 'gh' or 'glab' on PATH; refusing to "
                 "start a monitor that can only error every poll")


# A cloud session's proxy refuses `gh search prs` and `user/orgs`, with these
# words, on every call; it allows the REST search (ai-config#4733).
REFUSED_SEARCH = "GraphQL is not available"
REFUSED_PATH = "This GitHub API path is not available"
# `gh search prs` option -> REST search qualifier. Two `user:` terms mean either.
REST_QUALIFIERS = {"--author": "author", "--assignee": "assignee", "--owner": "user"}
REST_PAGE = 100
REST_PAGES = 10  # GitHub's search returns at most 1000 results


def _refused(error, words):
    """True when a failed `gh` call was refused by the cloud proxy in `words`."""
    return words in _captured_text(error.stderr) + _captured_text(error.stdout)


def rest_page(query, page=1):
    """One page of REST search items. A search GitHub cut short raises ValueError."""
    result = run_cli(
        [GH_PATH, "api", "-X", "GET", "search/issues", "-f", f"q={query}",
         "-F", f"per_page={REST_PAGE}", "-F", f"page={page}"],
        capture_output=True, text=True, timeout=60, check=True)
    answer = json.loads(result.stdout)
    if answer.get("incomplete_results"):
        raise ValueError(f"GitHub returned incomplete results for the search {query!r}")
    return answer["items"]


def rest_search(*qualifiers):
    """The search items for the open PRs `gh search prs QUALIFIERS` would list, read over REST."""
    terms = [f"{REST_QUALIFIERS[option]}:{value}"
             for option, value in zip(qualifiers[::2], qualifiers[1::2])]
    query = " ".join(["is:pr", "is:open", *terms])
    found = []
    for page in range(1, REST_PAGES + 1):
        items = rest_page(query, page)
        found.extend(items)
        if len(items) < REST_PAGE:
            break
    return found


def rest_pr(item):
    """One REST search item as the object `gh search prs --json` writes."""
    name = item["repository_url"].split("/repos/", 1)[1]
    return {"number": item["number"], "title": item["title"], "url": item["html_url"],
            "updatedAt": item["updated_at"],
            "repository": {"name": name.split("/")[1], "nameWithOwner": name}}


def one_shape(read):
    """`read`, with an answer of another shape raising ValueError.

    poll_once() records a ValueError as that source's error. The KeyError or
    TypeError it starts as would instead end the daemon.
    """
    @functools.wraps(read)
    def checked(*arguments):
        try:
            return read(*arguments)
        except (KeyError, IndexError, TypeError, AttributeError) as shape:
            raise ValueError(f"unexpected shape in the REST search answer: {shape!r}") from shape
    return checked


@one_shape
def rest_prs(*qualifiers):
    """`rest_search(*qualifiers)` as the objects `gh search prs --json` writes."""
    return [rest_pr(item) for item in rest_search(*qualifiers)]


@one_shape
def rest_owners(known):
    """The other owners the user belongs to and ever opened a PR under, read over REST.

    Each search leaves out the owners already seen, so a busy one cannot hide
    the rest, and the last search comes back empty.
    """
    seen, mine = set(known), set()
    for _ in range(REST_PAGES):
        items = rest_page(" ".join(["is:pr", "author:@me", *(f"-user:{name}" for name in sorted(seen))]))
        if not items:
            return sorted(mine - set(known))
        found = {(rest_pr(item)["repository"]["nameWithOwner"].split("/")[0], item.get("author_association"))
                 for item in items}
        seen |= {name for name, _ in found}
        mine |= {name for name, how in found if how in ("OWNER", "MEMBER", "COLLABORATOR")}
    raise ValueError(f"more owners than {REST_PAGES} REST searches could list")


def gh_search_prs(*qualifiers):
    """One `gh search prs` arm, as a list of PR objects."""
    try:
        result = run_cli(
            [GH_PATH, "search", "prs", "--state", "open", "--limit", "1000",
             "--json", "number,repository,title,updatedAt,url", *qualifiers],
            capture_output=True, text=True, timeout=60, check=True)
        pull_requests = json.loads(result.stdout)
    except subprocess.CalledProcessError as error:
        if not _refused(error, REFUSED_SEARCH):
            raise
        pull_requests = rest_prs(*qualifiers)
    # `gh search prs --json` writes an array of objects. Anything else
    # is refused rather than stored: poll_once() catches ValueError
    # into the source's error entry, where the AttributeError a
    # non-object would raise below would instead end the daemon.
    if not isinstance(pull_requests, list):
        raise ValueError(
            f"expected a JSON array from gh search prs, got {type(pull_requests).__name__}")
    for pull_request in pull_requests:
        if not isinstance(pull_request, dict):
            raise ValueError(
                f"expected PR objects from gh search prs, got {type(pull_request).__name__}")
    # Sorted, because inject-pr-monitor-status.py fingerprints this list:
    # gh's own result order would reorder between polls and re-inject an
    # unchanged population.
    return sorted(pull_requests,
                  key=lambda item: item.get("url") or json.dumps(item, sort_keys=True))


def gh_owners():
    """The user's own login, then every organization login they belong to.

    A cloud session may not list organizations. There the owners the user ever
    opened a PR under stand in for them, without the ones the user only
    contributes to, whose bot PRs are not the user's.

    Derived per poll rather than written down, so a new organization is
    covered without editing this file. An empty result is an error: it
    would silently turn the workflow-bot arm below into a search of
    nothing, which is indistinguishable from that arm finding nothing.
    """
    owners = []
    for arguments in (["api", "user", "--jq", ".login"],
                      ["api", "--paginate", "user/orgs", "--jq", ".[].login"]):
        try:
            result = run_cli([GH_PATH, *arguments],
                             capture_output=True, text=True, timeout=60, check=True)
        except subprocess.CalledProcessError as error:
            if not _refused(error, REFUSED_PATH):
                raise
            owners.extend(rest_owners(owners))
            continue
        owners.extend(line.strip() for line in result.stdout.splitlines() if line.strip())
    if not owners:
        raise OSError("gh api resolved no owner to scope the workflow-bot PR search to")
    return owners


def workflow_bot_prs():
    """Every open PR the `github-actions` app opened under the user's owners.

    The two `@me` arms below are self-scoping. This one is not:
    unqualified, `--author app/github-actions` searches every open
    workflow-bot PR on GitHub, so it is bounded by `--owner` to the
    owners the user actually works under.
    """
    owner_flags = []
    for owner in gh_owners():
        owner_flags += ["--owner", owner]
    return gh_search_prs("--author", "app/github-actions", *owner_flags)


# memories/reviewing-prs.md states the user's PR scope as four arms: the
# user opened the PR, is assigned to it, named it in the request, or the
# repository's own workflow bot (the `github-actions` app) opened it.
# Polling `--author @me` alone covered the first arm only, so a PR assigned
# to the user, or a `bump-submodule.yml` PR the user is driving, was never
# reconciled (ai-config#2919). The named-in-request arm is a property of a
# conversation rather than of a PR, so no query can carry it. Each arm is
# its own source, the way each GitLab host is, so one failing arm -- the
# workflow-bot arm's owner lookup included -- costs only its own entry.
GITHUB_ARMS = (
    ("github_prs/authored", ("--author", "@me")),
    ("github_prs/assigned", ("--assignee", "@me")),
)
GITHUB_WORKFLOW_BOT_ARM = "github_prs/workflow-bot"


# One `glab auth status` block per instance: a host line, then indented
# status lines, of which a successful login reads `Logged in to <host> as`.
# The backreference ties the status line to the host line above it, so a
# failed instance listed between two working ones is not credited with its
# neighbour's login. A host may carry a port: `glab auth login` accepts one,
# so it can appear here, while `glab api --hostname` refuses any host with a
# ':' (gitlab-org/cli internal/glinstance/host.go, HostnameValidator). It is
# matched anyway, so that refusal -- exit status plus glab's own
# `invalid hostname` -- lands in state["error"] under the host's key rather
# than the host silently going unpolled.
GLAB_LOGGED_IN_RE = re.compile(
    r"^([A-Za-z0-9.-]+(?::[0-9]+)?)\n\s+.*Logged in to \1 as ",
    re.MULTILINE)


def authenticated_hosts(auth_status_output):
    """Hosts `glab auth status` reports a working login for, in order."""
    return GLAB_LOGGED_IN_RE.findall(auth_status_output)


def json_documents(text):
    """Every JSON document in `text`, in order.

    `glab api --paginate` writes each page's body to stdout in turn, so a
    multi-page REST response is several JSON arrays back to back rather than
    one; a single page is one array. Decoding document by document reads both.
    """
    decoder = json.JSONDecoder()
    documents = []
    position = 0
    while True:
        while position < len(text) and text[position].isspace():
            position += 1
        if position >= len(text):
            return documents
        document, position = decoder.raw_decode(text, position)
        documents.append(document)


def glab_hosts():
    """(hosts, cut_short): hosts glab is logged in to, and None or text saying the list was cut short.

    An error when the status lists no logged-in host, carrying glab's exit
    status and its own message. The message is what names the cause -- no
    login at all, or an invocation glab refused (an unreadable config, etc.)
    -- since glab exits 1 for either, and also for a working instance listed
    beside a failed one, which is why the status is never consulted when parsing.
    `--all` covers every authenticated instance (supported in glab v1.79.0+).
    When glab rejects `--all` with 'unknown flag: --all', fall back to bare
    `glab auth status`. Without it glab checks configured instances, or the
    instance implied by the cwd's git remote or GITLAB_HOST when that is not
    gitlab.com -- and this daemon inherits the cwd of whichever session spawned
    it, so the polled host set would depend on where the session happened to start.
    """
    cut_short = None
    cmd_name = "glab auth status --all"
    try:
        result = run_cli(
            [GLAB_PATH, "auth", "status", "--all"],
            capture_output=True, text=True, timeout=POLL_SECONDS)
        output = (result.stdout or "") + (result.stderr or "")
        none_listed = f"(exit {result.returncode})"
    except subprocess.TimeoutExpired as error:
        # glab gives each instance its own 30 s, so one unreachable instance
        # can exhaust the budget after the reachable ones already answered.
        # The partial output names those, and they are polled rather than
        # lost with the timeout -- but the cut is reported back, since a
        # slow logged-in instance absent from that output is otherwise
        # indistinguishable from one never logged in to.
        output = _captured_text(error.stdout) + _captured_text(error.stderr)
        none_listed = f"({error}; nothing listed before the timeout)"
        cut_short = f"{error}; hosts listed before the timeout were polled"

    if "unknown flag: --all" in output:
        cmd_name = "glab auth status"
        try:
            result = run_cli(
                [GLAB_PATH, "auth", "status"],
                capture_output=True, text=True, timeout=POLL_SECONDS)
            output = (result.stdout or "") + (result.stderr or "")
            none_listed = f"(exit {result.returncode})"
            cut_short = None
        except subprocess.TimeoutExpired as error:
            output = _captured_text(error.stdout) + _captured_text(error.stderr)
            none_listed = f"({error}; nothing listed before the timeout)"
            cut_short = f"{error}; hosts listed before the timeout were polled"

    hosts = authenticated_hosts(output)
    if not hosts:
        raise OSError(
            f"{cmd_name} listed no authenticated host "
            f"{none_listed}: {output.strip()[-ERROR_TAIL:]}")
    return hosts, cut_short


def _captured_text(captured):
    # On POSIX subprocess.run attaches BYTES to TimeoutExpired even under
    # text=True (measured on CPython 3.11; its Windows branch attaches str
    # via communicate()), so the decode is what keeps a real timeout from
    # raising TypeError out of the poll and killing the daemon.
    if captured is None:
        return ""
    return captured.decode(errors="replace") if isinstance(captured, bytes) else captured


def host_merge_requests(host):
    """Every open merge request the user authored on one GitLab host."""
    response = run_cli(
        [
            GLAB_PATH, "api", "--hostname", host, "--paginate",
            "merge_requests?scope=created_by_me&state=opened&per_page=100"
        ],
        capture_output=True, text=True, timeout=60, check=True)
    merge_requests = []
    for page in json_documents(response.stdout):
        # A page is a JSON array of merge requests. glab exits non-zero on
        # an API error, so an error object should never reach this point,
        # and extending with one would silently store its key strings as
        # merge requests.
        if not isinstance(page, list):
            raise ValueError(
                f"expected a JSON array page from glab api, got {type(page).__name__}")
        for item in page:
            if not isinstance(item, dict):
                raise ValueError(
                    f"expected merge-request objects from glab api, got {type(item).__name__}")
            merge_requests.append({field: item.get(field) for field in MERGE_REQUEST_FIELDS})
    return merge_requests


def poll_once(state):
    state.update({"kind": "all_open_prs", "pid": os.getpid(), "checked_at": time.time()})
    # Every source that answered lands under "data", every one that failed
    # under "error" (a JSON object keyed by source), so one failing does not
    # hide another's results; "data" is {} when every source failed. Each
    # GitLab host is its own source ("gitlab_merge_requests/<host>"), so a
    # host that is down, or one glab api refuses, costs only its own entry.
    # A source whose CLI is missing is left out rather than reported as an
    # empty list: an absent key means "not checked", an empty list means
    # "checked, none open", and the state file must not blur the two.
    data = {}
    errors = {}
    caught = (OSError, ValueError, subprocess.SubprocessError)

    def run(name, query):
        try:
            data[name] = query()
        except subprocess.CalledProcessError as error:
            # The exit status alone names no cause; the CLI's stderr does
            # (`invalid hostname`, an auth failure), so it rides along.
            stderr = (error.stderr or "").strip()[-ERROR_TAIL:]
            errors[name] = f"{error}: {stderr}" if stderr else str(error)
        except caught as error:
            errors[name] = str(error)

    if GH_PATH is None and GLAB_PATH is None:
        # require_cli() refuses to start the daemon in this state; a poll
        # reaching here anyway must not write a "checked, none open" file.
        raise OSError("cannot resolve 'gh' or 'glab' on PATH; nothing to poll")
    if GH_PATH is not None:
        for name, qualifiers in GITHUB_ARMS:
            run(name, functools.partial(gh_search_prs, *qualifiers))
        run(GITHUB_WORKFLOW_BOT_ARM, workflow_bot_prs)
    if GLAB_PATH is not None:
        try:
            hosts, cut_short = glab_hosts()
        except caught as error:
            errors["gitlab_merge_requests"] = str(error)
        else:
            if cut_short:
                errors["gitlab_merge_requests"] = cut_short
            for host in hosts:
                run(f"gitlab_merge_requests/{host}",
                    functools.partial(host_merge_requests, host))

    state["data"] = data
    record_poll_error(state, json.dumps(errors, sort_keys=True) if errors else None)
    write_state(state)
    return state


def own_source():
    """This script's bytes, or None while the file cannot be read."""
    try:
        with open(os.path.realpath(__file__), "rb") as stream:
            return stream.read()
    except OSError:
        return None


def monitor():
    """Poll until this script's own file changes or is gone, then stop.

    Whatever started the process starts it again with the new code: systemd,
    the Windows scheduled task, or the next prompt's `ensure()`. Without this
    a fix to the script reached no daemon already running (ai-config#3857).
    One failed read can be an update in progress, so only a second in a row
    counts as gone (ai-config#7829).
    """
    started_as = own_source()
    failed_reads = 0
    while True:
        source = own_source()
        failed_reads = failed_reads + 1 if source is None else 0
        if failed_reads > 1 or source not in (started_as, None):
            return
        poll_once(read_state())
        sweep_orphans()
        time.sleep(POLL_SECONDS)


def resolve_interpreter():
    interpreter = sys.executable or "python3"
    if IS_WINDOWS:
        from pathlib import Path

        p = Path(interpreter)
        sibling = p.with_name("pythonw.exe")
        if sibling.is_file():
            return str(sibling)
        found = shutil.which("pythonw")
        if found:
            return found
    return interpreter


def ensure():
    if alive(read_state().get("pid")):
        return
    try:
        interpreter = resolve_interpreter()
        process = subprocess.Popen([interpreter, os.path.realpath(__file__), "--monitor"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True, **NO_WINDOW)
    except OSError as error:
        sys.exit(f"FATAL: cannot start the monitor process: {error}")
    state = read_state()
    state.update({"kind": "all_open_prs", "pid": process.pid, "started_at": time.time()})
    write_state(state)


if __name__ == "__main__":
    require_cli()
    if sys.argv[1:] == ["--monitor"]:
        monitor()
    else:
        ensure()

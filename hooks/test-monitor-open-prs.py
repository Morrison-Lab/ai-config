#!/usr/bin/env python3
"""Regression test for monitor-open-prs.py."""
import functools
import importlib.util
import json
import subprocess
import sys
import time

spec = importlib.util.spec_from_file_location("subject", sys.argv[1])
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

assert subject.POLL_SECONDS == 120
# The state file and "kind" keep their pre-GitLab names: a daemon started
# before GitLab support keeps writing this path, and the installer stops the
# pid recorded in it, so a rename would leave two daemons and two files.
assert subject.STATE_PATH.endswith("all-open-prs.json")
assert "all_open_prs" in subject.poll_once.__code__.co_consts
# The GitHub search covers the three arms of memories/reviewing-prs.md's
# PR-scope test that a query can express (ai-config#2919): PRs the user
# opened, PRs assigned to the user, and PRs the `github-actions` app
# opened. The fourth arm, named in the request, is a property of a
# conversation rather than of a PR, so no query can carry it. Each arm is
# its own source key, so one failing costs only its own entry.
assert subject.GITHUB_ARMS == (
    ("github_prs/authored", ("--author", "@me")),
    ("github_prs/assigned", ("--assignee", "@me")),
), subject.GITHUB_ARMS
assert subject.GITHUB_WORKFLOW_BOT_ARM == "github_prs/workflow-bot"
BOT_CONSTS = [
    value
    for const in subject.workflow_bot_prs.__code__.co_consts
    for value in (const if isinstance(const, (tuple, list)) else (const,))
]
# The workflow-bot arm is the one that is not self-scoping, so it must be
# bounded by owner: unqualified, it searches all of GitHub.
for arm in ("--author", "app/github-actions", "--owner"):
    assert arm in BOT_CONSTS, arm
# The command must run the absolutely-resolved GH_PATH; the literal "gh"
# reappearing at a gh call site would be a revert of the #1953 fix. CPython
# folds a list display into a tuple inside co_consts, so nested consts are
# searched too -- a top-level-only check passes on the reverted code.
for gh_caller in (subject.workflow_bot_prs, subject.gh_search_prs, subject.gh_owners):
    assert not any(
        value == "gh"
        for const in gh_caller.__code__.co_consts
        for value in (const if isinstance(const, (tuple, list)) else (const,))), gh_caller
assert any(isinstance(c, (str, tuple, list)) and "created_by_me" in c for c in subject.host_merge_requests.__code__.co_consts)
assert "--hostname" in subject.host_merge_requests.__code__.co_consts
assert "--paginate" in subject.host_merge_requests.__code__.co_consts
assert "--all" in subject.glab_hosts.__code__.co_consts

# authenticated_hosts reads real `glab auth status --all` shape: a host line,
# then indented status lines, with the next instance's block starting on the
# very next line (status.go prints no separator). A failed instance between
# two working ones is not credited with a neighbour's login, a host may
# carry a port (glab api then refuses it, and that lands under the host's
# own error key below), and no login at all is an empty list, which
# glab_hosts turns into an error rather than a silent zero.
GLAB_STATUS = (
    "gitlab.com\n"
    "  \u2713 Logged in to gitlab.com as ezra (keyring)\n"
    "  \u2713 Git operations for gitlab.com configured to use https protocol.\n"
    "old.example.org\n"
    "  x old.example.org: API call failed: 401 Unauthorized\n"
    "gitlab.example.com:8443\n"
    "  \u2713 Logged in to gitlab.example.com:8443 as ezra (token)\n"
)
# A fully configured instance whose token expired, rendered line for line
# from status.go's format strings, plus glab's trailing summary. Its
# diagnosis is the FIRST status line, which is why ERROR_TAIL is sized to
# whole blocks: the tail of a no-host error must still carry that line.
GLAB_STATUS_FAILED_FULL = (
    "gitlab.example.com\n"
    "  x gitlab.example.com: API call failed: GET https://gitlab.example.com/api/v4/user: 401 {message: 401 Unauthorized}\n"
    "  \u2713 Git operations for gitlab.example.com configured to use https protocol.\n"
    "  \u2713 API calls for gitlab.example.com are made over https protocol.\n"
    "  \u2713 REST API Endpoint: https://gitlab.example.com/api/v4/\n"
    "  \u2713 GraphQL Endpoint: https://gitlab.example.com/api/graphql/\n"
    "  \u2713 Token found in operating system keyring: **************************\n"
    "\n"
    "x could not authenticate to one or more of the configured GitLab instances\n"
)
# status.go's longest branch: a 401 on a token taken from an environment
# variable, which adds at least three hint lines inside the block (a fourth
# when the host is configured for OAuth, not rendered here) and a
# three-line trailer before the summary; Subfolder/SSH Host lines can
# lengthen any block further, which monitor-open-prs.py's ERROR_TAIL
# comment sizes for. ERROR_TAIL must hold this whole rendering, or the tail
# drops the diagnosis on exactly the configuration that most needs it.
GLAB_STATUS_ENV_TOKEN_401 = (
    "gitlab.example.com\n"
    "  x gitlab.example.com: API call failed: GET https://gitlab.example.com/api/v4/user: 401 {message: 401 Unauthorized}\n"
    "    ! Token is from environment variable GITLAB_TOKEN. A wrapper may be injecting a different or expired token.\n"
    "    ! To investigate, run type glab: an alias such as 'op plugin run -- glab' means a wrapper (for example, a 1Password shell plugin) is injecting the token; a plain path rules that out.\n"
    "    ! To see the token value in use, run: env | grep -E 'GITLAB_TOKEN|GITLAB_ACCESS_TOKEN|OAUTH_TOKEN'\n"
    "  \u2713 Git operations for gitlab.example.com configured to use https protocol.\n"
    "  \u2713 API calls for gitlab.example.com are made over https protocol.\n"
    "  \u2713 REST API Endpoint: https://gitlab.example.com/api/v4/\n"
    "  \u2713 GraphQL Endpoint: https://gitlab.example.com/api/graphql/\n"
    "  \u2713 Token found in environment variable GITLAB_TOKEN: **************************\n"
    "\n"
    "! Token is from environment variable GITLAB_TOKEN. This takes precedence over tokens stored in config or keyring.\n"
    "  Run type glab to find the source: an alias such as 'op plugin run -- glab' means a wrapper (for example, a 1Password shell plugin) is injecting it, which is expected and needs no action.\n"
    "  A plain path means it is set in your environment (for example, a shell profile such as ~/.bashrc or ~/.zshrc, or a CI/CD variable); remove it there so glab uses your stored credentials.\n"
    "\n"
    "x could not authenticate to one or more of the configured GitLab instances\n"
)
assert 400 <= len(GLAB_STATUS_FAILED_FULL) <= 600, len(GLAB_STATUS_FAILED_FULL)
assert 1300 <= len(GLAB_STATUS_ENV_TOKEN_401) <= 1700, len(GLAB_STATUS_ENV_TOKEN_401)
assert len(GLAB_STATUS_ENV_TOKEN_401) + len(GLAB_STATUS_FAILED_FULL) <= subject.ERROR_TAIL
assert subject.authenticated_hosts(GLAB_STATUS) == ["gitlab.com", "gitlab.example.com:8443"]
assert subject.authenticated_hosts("gitlab.com\n  x gitlab.com: API call failed: 401\n") == []
assert subject.authenticated_hosts("") == []

# json_documents reads one page or several back to back, which is what
# `glab api --paginate` writes for a multi-page REST response.
assert subject.json_documents("[1, 2]") == [[1, 2]]
assert subject.json_documents("[1, 2]\n[3]\n") == [[1, 2], [3]]
# Real `glab api --paginate` writes the pages with NO separator (a bare
# io.Copy per page), so the boundary a line-based decoder cannot see is
# the one that matters.
assert subject.json_documents("[1, 2][3]") == [[1, 2], [3]]
assert subject.json_documents("") == []

# glab_hosts, host_merge_requests, and poll_once end to end against a stub
# glab: the hosts come from `auth status --all`, every host is queried with
# --paginate, pages are concatenated, and a host glab api refuses (the
# port-carrying one, as the real glab does) costs only its own entry. The
# stub records its argv so the flags are asserted rather than assumed.
import os
import stat
import tempfile
with tempfile.TemporaryDirectory() as d:
    argv_log = os.path.join(d, "argv.log")
    status_file = os.path.join(d, "status.txt")
    with open(status_file, "w", encoding="utf-8") as stream:
        stream.write(GLAB_STATUS)
    refuse_all_file = os.path.join(d, "refuse_all")
    stub = os.path.join(d, "glab")
    with open(stub, "w", encoding="utf-8") as stream:
        stream.write(
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            f"open({argv_log!r}, 'a').write(' '.join(sys.argv[1:]) + chr(10))\n"
            "if sys.argv[1:3] == ['auth', 'status']:\n"
            f"    if '--all' in sys.argv and os.path.exists({refuse_all_file!r}):\n"
            "        sys.stderr.write('unknown flag: --all\\n')\n"
            "        sys.exit(1)\n"
            f"    text = open({status_file!r}, encoding='utf-8').read()\n"
            "    sys.stderr.write(text)\n"
            "    sys.exit(1 if ('Error:' in text or 'failed' in text) else 0)\n"
            "host = sys.argv[sys.argv.index('--hostname') + 1]\n"
            "if ':' in host:\n"
            "    sys.stderr.write('invalid hostname' + chr(10))\n"
            "    sys.exit(1)\n"
            "if host == 'noisy.example.org':\n"
            "    sys.stderr.write('HEAD-OF-STDERR ' + 'x' * 9000 + ' TAIL-OF-STDERR')\n"
            "    sys.exit(1)\n"
            "if host == 'gitlab.com':\n"
            "    sys.stdout.write('[{\"iid\": 1, \"description\": \"long\", \"user_notes_count\": 4}, {\"iid\": 2}][{\"iid\": 3}]')\n"
            "elif host == 'object.example.org':\n"
            "    sys.stdout.write('{\"message\": \"401 Unauthorized\"}')\n"
            "elif host == 'scalars.example.org':\n"
            "    sys.stdout.write('[1, 2]')\n"
            "else:\n"
            "    sys.stdout.write('[]')\n")
    os.chmod(stub, os.stat(stub).st_mode | stat.S_IEXEC)
    saved = (subject.GH_PATH, subject.GLAB_PATH, subject.STATE_PATH)
    try:
        subject.GH_PATH = None
        subject.GLAB_PATH = stub if os.name != "nt" else None
        subject.STATE_PATH = os.path.join(d, "state.json")
        if subject.GLAB_PATH is not None:
            # Real glab exits 1 when ANY instance fails, even beside a working
            # one (status.go; `--all` itself is v1.79.0 onward), so a mixed status is exit 1 and
            # still lists the working hosts -- the exit status is not read
            # when parsing, only carried into the no-host error.
            assert subject.glab_hosts() == (["gitlab.com", "gitlab.example.com:8443"], None)
            # Each merge request is projected to MERGE_REQUEST_FIELDS: the
            # volatile fields the stub carries (a description, a note
            # count) never reach the state file.
            def mr(iid):
                return {field: (iid if field == "iid" else None)
                        for field in subject.MERGE_REQUEST_FIELDS}
            assert subject.host_merge_requests("gitlab.com") == [mr(1), mr(2), mr(3)]
            state = subject.poll_once({})
            assert state["data"] == {"gitlab_merge_requests/gitlab.com": [mr(1), mr(2), mr(3)]}, state
            errors = json.loads(state["error"])
            assert list(errors) == ["gitlab_merge_requests/gitlab.example.com:8443"], errors
            refused = errors["gitlab_merge_requests/gitlab.example.com:8443"]
            assert "returned non-zero exit status 1" in refused and "invalid hostname" in refused, refused
            with open(argv_log, encoding="utf-8") as stream:
                calls = stream.read().splitlines()
            assert calls[0] == "auth status --all", calls
            assert calls[1].startswith("api --hostname gitlab.com --paginate "), calls
            # glab_hosts ran once more for poll_once, then one api call per host.
            assert calls[2] == "auth status --all", calls
            assert calls[3].startswith("api --hostname gitlab.com --paginate "), calls
            assert calls[4].startswith("api --hostname gitlab.example.com:8443 --paginate "), calls
            assert len(calls) == 5, calls
            # Both routes that keep a CLI's own output keep a bounded tail:
            # an oversized stderr on the api route ...
            saved_hosts = subject.glab_hosts
            try:
                subject.glab_hosts = lambda: (["noisy.example.org"], None)
                state = subject.poll_once({})
            finally:
                subject.glab_hosts = saved_hosts
            noisy = json.loads(state["error"])["gitlab_merge_requests/noisy.example.org"]
            assert noisy.endswith("TAIL-OF-STDERR") and "HEAD-OF-STDERR" not in noisy, noisy[:80]
            assert len(noisy.rsplit("status 1.: ", 1)[1]) == subject.ERROR_TAIL, len(noisy)
            # ... and an oversized status listing on the no-host route, whose
            # tail still carries a full failed block's first-line diagnosis.
            with open(status_file, "w", encoding="utf-8") as stream:
                stream.write("HEAD-OF-STATUS " + "y" * 9000 + "\n" + GLAB_STATUS_ENV_TOKEN_401)
            try:
                subject.glab_hosts()
                raise AssertionError("no authenticated hosts should raise")
            except OSError as error:
                text = str(error)
                assert "(exit 1)" in text and "API call failed" in text and "HEAD-OF-STATUS" not in text, text[:120]
                assert len(text.split("): ", 1)[1]) == subject.ERROR_TAIL, len(text)
            # A page that is not a JSON array is an error, never stored as
            # merge requests (an error object would flatten to its keys).
            try:
                subject.host_merge_requests("object.example.org")
                raise AssertionError("a non-array page should raise")
            except ValueError as error:
                assert "expected a JSON array page" in str(error)
            # ... and so is an array whose elements are not objects: a
            # ValueError lands under the host's error key, where an
            # AttributeError would have ended the daemon.
            try:
                subject.host_merge_requests("scalars.example.org")
                raise AssertionError("a page of non-objects should raise")
            except ValueError as error:
                assert "expected merge-request objects" in str(error)
            # No authenticated host is an error, never a silent empty list.
            with open(status_file, "w", encoding="utf-8") as stream:
                stream.write("gitlab.com\n  x gitlab.com: API call failed: 401\n")
            try:
                subject.glab_hosts()
                raise AssertionError("no authenticated hosts should raise")
            except OSError as error:
                assert "listed no authenticated host (exit 1)" in str(error), error
                assert "API call failed: 401" in str(error), error
            state = subject.poll_once({})
            assert state["data"] == {}
            assert list(json.loads(state["error"])) == ["gitlab_merge_requests"]
            # When glab rejects `--all` with 'unknown flag: --all' (e.g. glab
            # older than v1.79.0), glab_hosts falls back to bare `glab auth status`.
            # If the fallback succeeds with authenticated hosts, they are returned:
            with open(refuse_all_file, "w", encoding="utf-8") as stream:
                stream.write("1")
            with open(status_file, "w", encoding="utf-8") as stream:
                stream.write(GLAB_STATUS)
            with open(argv_log, "w", encoding="utf-8") as stream:
                stream.write("")
            assert subject.glab_hosts() == (["gitlab.com", "gitlab.example.com:8443"], None)
            with open(argv_log, encoding="utf-8") as stream:
                fallback_calls = stream.read().splitlines()
            assert fallback_calls == ["auth status --all", "auth status"], fallback_calls

            # If the fallback also lists no authenticated hosts, the error
            # names the fallback command and keeps its output:
            with open(status_file, "w", encoding="utf-8") as stream:
                stream.write("gitlab.com\n  x gitlab.com: API call failed: 401\n")
            try:
                subject.glab_hosts()
                raise AssertionError("no authenticated hosts should raise")
            except OSError as error:
                assert "glab auth status listed no authenticated host (exit 1)" in str(error), error
                assert "API call failed: 401" in str(error), error

            # If bare `glab auth status` itself failed with unknown flag or error,
            # it also raises and reports the error:
            with open(status_file, "w", encoding="utf-8") as stream:
                stream.write("Error: unknown flag: --all\n")
            try:
                subject.glab_hosts()
                raise AssertionError("a refused status call should raise")
            except OSError as error:
                assert "(exit 1)" in str(error) and "unknown flag: --all" in str(error), error
        else:
            print("SKIP: stub-glab end-to-end block (needs a POSIX executable stub)")
    finally:
        subject.GH_PATH, subject.GLAB_PATH, subject.STATE_PATH = saved

# glab_hosts keeps the hosts that answered when `auth status --all` times
# out on a later instance: the partial output is parsed, not discarded, and
# the cut is reported so poll_once records it. The fixture carries BYTES,
# which is what subprocess.run attaches to TimeoutExpired under text=True on
# POSIX (measured on CPython 3.11; Windows attaches str) -- a str fixture
# would leave a real POSIX timeout's TypeError unseen.
real_run = subject.subprocess.run
glab_before_timeout_case = subject.GLAB_PATH
try:
    def timing_out(*args, **kwargs):
        raise subject.subprocess.TimeoutExpired(
            args[0], kwargs.get("timeout"), output=b"", stderr=GLAB_STATUS.encode())
    subject.subprocess.run = timing_out
    subject.GLAB_PATH = subject.GLAB_PATH or "glab"
    hosts, cut_short = subject.glab_hosts()
    assert hosts == ["gitlab.com", "gitlab.example.com:8443"]
    assert "timed out" in cut_short and "polled" in cut_short, cut_short

    # A timeout with no host answered is an error too, and it keeps the
    # partial output glab did write, exactly as the completed-run branch does.
    def timing_out_failed(*args, **kwargs):
        raise subject.subprocess.TimeoutExpired(
            args[0], kwargs.get("timeout"), output=b"", stderr=GLAB_STATUS_FAILED_FULL.encode())
    subject.subprocess.run = timing_out_failed
    try:
        subject.glab_hosts()
        raise AssertionError("a timeout with no host answered should raise")
    except OSError as error:
        assert "timed out" in str(error) and "API call failed" in str(error), error
finally:
    subject.subprocess.run = real_run
    subject.GLAB_PATH = glab_before_timeout_case

# Verify read_state / write_state roundtrip preserves reported fingerprint
with tempfile.TemporaryDirectory() as d:
    orig_path = subject.STATE_PATH
    subject.STATE_PATH = os.path.join(d, "test-prs.json")
    try:
        subject.write_state({"reported": "f1ng3rpr1nt", "prior": 123})
        s = subject.read_state()
        assert s.get("reported") == "f1ng3rpr1nt"
        s.update({"checked_at": 999})
        subject.write_state(s)
        subject.write_state({"data": [{"number": 1}], "reported": "f1ng3rpr1nt"})
        s = subject.read_state()
        assert s.get("data") == [{"number": 1}]
        s.pop("data", None)
        s["error"] = "Command failed"
        subject.write_state(s)
        assert subject.read_state().get("error") == "Command failed"
        assert "data" not in subject.read_state()
    finally:
        subject.STATE_PATH = orig_path

# require_cli fails fast instead of starting a monitor that can only error.
saved_gh = subject.GH_PATH
saved_glab = subject.GLAB_PATH
try:
    subject.GH_PATH = None
    subject.GLAB_PATH = None
    try:
        subject.require_cli()
        raise AssertionError("require_cli should exit when no CLI is resolvable")
    except SystemExit as exit_call:
        assert "gh" in str(exit_call.code)
finally:
    subject.GH_PATH = saved_gh
    subject.GLAB_PATH = saved_glab

# A GitHub failure must not suppress GitLab monitoring. Consecutive failures
# accumulate an error_streak; a full success resets it.
with tempfile.TemporaryDirectory() as d:
    orig_path = subject.STATE_PATH
    real_gh_search_prs = subject.gh_search_prs
    real_workflow_bot_prs = subject.workflow_bot_prs
    real_glab_hosts = subject.glab_hosts
    real_host_merge_requests = subject.host_merge_requests

    def failing(*qualifiers):
        raise OSError("[Errno 2] No such file or directory: 'gh'")

    def working(*qualifiers):
        return [{"number": 7}]

    def one_host():
        return ["gitlab.com"], None

    def working_gitlab(host):
        return [{"iid": 8}]

    # poll_once queries only the sources whose CLI resolves, so both paths
    # are pinned to a placeholder here: the queries themselves are stubbed.
    saved_paths = (subject.GH_PATH, subject.GLAB_PATH)
    try:
        subject.GH_PATH = subject.GH_PATH or "gh"
        subject.GLAB_PATH = subject.GLAB_PATH or "glab"
        subject.STATE_PATH = os.path.join(d, "streak.json")
        subject.gh_search_prs = failing
        subject.workflow_bot_prs = failing
        subject.glab_hosts = one_host
        subject.host_merge_requests = working_gitlab
        state = subject.poll_once({})
        assert not [key for key in state["data"] if key.startswith("github_prs")], state
        assert state["data"]["gitlab_merge_requests/gitlab.com"] == [{"iid": 8}]
        assert "github_prs" in state["error"]
        assert state["error_streak"] == 1
        state = subject.poll_once(state)
        assert state["error_streak"] == 2

        # A different error text restarts the streak: the streak counts
        # consecutive polls of the SAME error, so a new failure mode earns
        # its own persistent report downstream.
        def failing_differently(*qualifiers):
            raise OSError("connection timed out")

        subject.gh_search_prs = failing_differently
        subject.workflow_bot_prs = failing_differently
        state = subject.poll_once(state)
        assert "connection timed out" in state["error"]
        assert state["error_streak"] == 1
        state = subject.poll_once(state)
        assert state["error_streak"] == 2

        # Every source failing leaves "data" present but empty, with the
        # error naming every failed source. inject-pr-monitor-status.py's
        # fingerprint covers the error text beside the data, so a changed
        # error text under this constant empty data still surfaces.
        def no_hosts():
            raise OSError("glab auth status --all listed no authenticated host (exit 1): ")

        subject.glab_hosts = no_hosts
        state = subject.poll_once(state)
        assert state["data"] == {}
        assert "github_prs" in state["error"] and "gitlab_merge_requests" in state["error"]
        assert state["error_streak"] == 1

        # One GitLab host failing costs only its own entry: the other
        # host's merge requests are kept and the error names the host.
        def two_hosts():
            return ["gitlab.com", "down.example.org"], None

        def one_down(host):
            if host == "down.example.org":
                raise OSError("connection refused")
            return [{"iid": 8}]

        subject.gh_search_prs = working
        subject.workflow_bot_prs = working
        subject.glab_hosts = two_hosts
        subject.host_merge_requests = one_down
        state = subject.poll_once(state)
        assert state["data"] == {
            "github_prs/authored": [{"number": 7}],
            "github_prs/assigned": [{"number": 7}],
            "github_prs/workflow-bot": [{"number": 7}],
            "gitlab_merge_requests/gitlab.com": [{"iid": 8}]
        }, state
        assert json.loads(state["error"]) == {"gitlab_merge_requests/down.example.org": "connection refused"}

        # A host list cut short by the auth-status timeout is an error
        # beside the hosts that did answer, never a clean poll.
        def cut_short():
            return ["gitlab.com"], "Command timed out after 120 seconds; hosts listed before the timeout were polled"

        subject.glab_hosts = cut_short
        subject.host_merge_requests = working_gitlab
        state = subject.poll_once(state)
        assert state["data"]["gitlab_merge_requests/gitlab.com"] == [{"iid": 8}]
        assert json.loads(state["error"]) == {
            "gitlab_merge_requests": "Command timed out after 120 seconds; hosts listed before the timeout were polled"}

        subject.glab_hosts = one_host
        subject.host_merge_requests = working_gitlab
        state = subject.poll_once(state)
        assert "error" not in state
        assert state["error_streak"] == 0
        assert state["data"] == {
            "github_prs/authored": [{"number": 7}],
            "github_prs/assigned": [{"number": 7}],
            "github_prs/workflow-bot": [{"number": 7}],
            "gitlab_merge_requests/gitlab.com": [{"iid": 8}]
        }

        # A source whose CLI is missing is not checked, and its key stays
        # absent: an empty list would assert "none open" about a source the
        # poll never asked. No error either -- the host simply lacks it.
        gh_before = subject.GH_PATH
        try:
            subject.GH_PATH = None
            state = subject.poll_once(state)
            assert state["data"] == {"gitlab_merge_requests/gitlab.com": [{"iid": 8}]}
            assert "error" not in state
            # Neither CLI is a refusal, never a "checked, none open" file.
            subject.GLAB_PATH = None
            try:
                subject.poll_once(state)
                raise AssertionError("no CLI at all should raise")
            except OSError as error:
                assert "nothing to poll" in str(error)
        finally:
            subject.GH_PATH = gh_before
    finally:
        subject.gh_search_prs = real_gh_search_prs
        subject.workflow_bot_prs = real_workflow_bot_prs
        subject.glab_hosts = real_glab_hosts
        subject.host_merge_requests = real_host_merge_requests
        subject.GH_PATH, subject.GLAB_PATH = saved_paths
        subject.STATE_PATH = orig_path

# The GitHub arms end to end against a stub gh: each arm is searched and
# sorted on its own, the workflow-bot arm is bounded to the owners
# `gh api` resolved, and a denied owner lookup costs that arm alone. The
# stub records its argv so the flags are asserted rather than assumed.
with tempfile.TemporaryDirectory() as d:
    gh_argv_log = os.path.join(d, "gh-argv.log")
    owners_file = os.path.join(d, "owners.txt")
    with open(owners_file, "w", encoding="utf-8") as stream:
        stream.write("ezra\nMorrison-Lab\nUCD-SERG\n")
    gh_stub = os.path.join(d, "gh")
    with open(gh_stub, "w", encoding="utf-8") as stream:
        stream.write(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            f"open({gh_argv_log!r}, 'a').write(' '.join(sys.argv[1:]) + chr(10))\n"
            f"owners = open({owners_file!r}, encoding='utf-8').read().split()\n"
            "if os.environ.get('GH_STUB_CLOUD'):\n"
            "    # What the cloud proxy answers, and one REST search page (ai-config#4733).\n"
            "    if sys.argv[1] == 'search' and os.environ['GH_STUB_CLOUD'] == 'down':\n"
            "        sys.exit('HTTP 502: Bad Gateway')\n"
            "    if sys.argv[1] == 'search':\n"
            "        sys.exit('non-200 OK status code: 403 GitHub GraphQL is not available from Claude Code sessions')\n"
            "    if 'user/orgs' in sys.argv:\n"
            "        sys.exit('This GitHub API path is not available: sessions are bound to their configured repositories')\n"
            "    if 'search/issues' in sys.argv:\n"
            "        page = int(sys.argv[-1].split('=')[1])\n"
            "        def item(n, repo, how):\n"
            "            return {'number': n, 'title': 't', 'html_url': 'https://github.com/%s/pull/%d' % (repo, n),\n"
            "                    'updated_at': 'u', 'author_association': how,\n"
            "                    'repository_url': 'https://api.github.com/repos/' + repo}\n"
            "        rows = [item(n, 'Morrison-Lab/gha', 'MEMBER') for n in range(1, 102)] + [item(102, 'tidyverse/x', 'CONTRIBUTOR')]\n"
            "        if os.environ['GH_STUB_CLOUD'] == 'odd':\n"
            "            rows = [{'number': 1}]\n"
            "        query = next(a for a in sys.argv if a.startswith('q=')).split()\n"
            "        rows = [r for r in rows if '-user:' + r.get('repository_url', '//').split('/')[-2] not in query]\n"
            "        if os.environ['GH_STUB_CLOUD'] == 'bare' and '-user:tidyverse' not in query:\n"
            "            rows = [item(1, 'ezra/x', 'OWNER'), item(2, 'tidyverse/x', 'MEMBER')]\n"
            "            del rows[1]['author_association']\n"
            "        sys.stdout.write(json.dumps({'total_count': len(rows), 'items': rows[(page - 1) * 100:page * 100],\n"
            "                                     'incomplete_results': os.environ['GH_STUB_CLOUD'] == 'partial'}))\n"
            "        sys.exit(0)\n"
            "if sys.argv[1] == 'api':\n"
            "    if 'user/orgs' in sys.argv and os.environ.get('GH_STUB_ORGS_DENIED'):\n"
            "        sys.stderr.write('Resource not accessible by integration' + chr(10))\n"
            "        sys.exit(1)\n"
            "    listed = owners[1:] if 'user/orgs' in sys.argv else owners[:1]\n"
            "    sys.stdout.write(''.join(name + chr(10) for name in listed))\n"
            "    sys.exit(0)\n"
            "shape = os.environ.get('GH_STUB_SHAPE', '')\n"
            "if shape == 'object':\n"
            "    sys.stdout.write(json.dumps({'message': 'Bad credentials'}))\n"
            "elif shape == 'scalars':\n"
            "    sys.stdout.write(json.dumps([1, 2]))\n"
            "else:\n"
            "    def pr(number):\n"
            "        return {'number': number, 'url': 'https://example.com/p/%d' % number}\n"
            "    if 'app/github-actions' in sys.argv:\n"
            "        out = [pr(4)]\n"
            "    elif '--assignee' in sys.argv:\n"
            "        out = [pr(2), pr(1)]\n"
            "    else:\n"
            "        out = [pr(1), pr(3)]\n"
            "    sys.stdout.write(json.dumps(out))\n")
    os.chmod(gh_stub, os.stat(gh_stub).st_mode | stat.S_IEXEC)
    gh_before = subject.GH_PATH
    try:
        if os.name == "nt":
            print("SKIP: stub-gh end-to-end block (needs a POSIX executable stub)")
        else:
            subject.GH_PATH = gh_stub
            def pr(number):
                return {"number": number, "url": "https://example.com/p/%d" % number}
            # One search per arm of the scope test a query can express
            # (ai-config#2919): opened by the user, assigned to the user,
            # opened by the `github-actions` app. Each arm sorts its own
            # results (the assignee arm's stub answers out of order).
            assert subject.gh_search_prs("--author", "@me") == [pr(1), pr(3)]
            assert subject.gh_search_prs("--assignee", "@me") == [pr(1), pr(2)]
            assert subject.workflow_bot_prs() == [pr(4)]
            with open(gh_argv_log, encoding="utf-8") as stream:
                gh_calls = stream.read().splitlines()
            assert gh_calls[0].endswith("--author @me"), gh_calls
            assert gh_calls[1].endswith("--assignee @me"), gh_calls
            # The two `@me` arms are self-scoping and carry no owner; the
            # workflow-bot arm is not, so it is bounded to every owner the
            # lookup resolved. Unbounded, it would search every open
            # workflow-bot PR on GitHub.
            assert "--owner" not in gh_calls[0] and "--owner" not in gh_calls[1], gh_calls
            assert gh_calls[2] == "api user --jq .login", gh_calls
            assert gh_calls[3] == "api --paginate user/orgs --jq .[].login", gh_calls
            assert gh_calls[4].endswith(
                "--author app/github-actions --owner ezra --owner Morrison-Lab "
                "--owner UCD-SERG"), gh_calls
            assert len(gh_calls) == 5, gh_calls
            # A response that is not an array of objects is refused, never
            # stored: poll_once catches ValueError into the source's error
            # entry, where the AttributeError a non-object would raise
            # would instead end the daemon.
            for shape, message in (("object", "expected a JSON array"),
                                   ("scalars", "expected PR objects")):
                os.environ["GH_STUB_SHAPE"] = shape
                try:
                    subject.gh_search_prs("--author", "@me")
                    raise AssertionError(f"a {shape} response should raise")
                except ValueError as error:
                    assert message in str(error), error
                finally:
                    del os.environ["GH_STUB_SHAPE"]
            # A token that cannot read `user/orgs` costs the workflow-bot
            # arm alone: the authored and assigned arms still land under
            # "data", where one key over all three arms lost them too.
            saved_for_poll = (subject.GLAB_PATH, subject.STATE_PATH)
            os.environ["GH_STUB_ORGS_DENIED"] = "1"
            try:
                subject.GLAB_PATH = None
                subject.STATE_PATH = os.path.join(d, "orgs-denied.json")
                state = subject.poll_once({})
            finally:
                del os.environ["GH_STUB_ORGS_DENIED"]
                subject.GLAB_PATH, subject.STATE_PATH = saved_for_poll
            assert state["data"] == {
                "github_prs/authored": [pr(1), pr(3)],
                "github_prs/assigned": [pr(1), pr(2)],
            }, state
            denied = json.loads(state["error"])
            assert list(denied) == ["github_prs/workflow-bot"], denied
            assert "not accessible by integration" in denied["github_prs/workflow-bot"], denied

            # A cloud session's proxy refuses `gh search prs` and `user/orgs`,
            # so both are read over the REST search instead (ai-config#4733).
            os.environ["GH_STUB_CLOUD"] = "1"
            open(gh_argv_log, "w", encoding="utf-8").close()
            try:
                found = subject.gh_search_prs("--author", "@me")
                assert len(found) == 102, len(found)
                assert found[0] == {
                    "number": 1, "title": "t", "updatedAt": "u", "url": "https://github.com/Morrison-Lab/gha/pull/1",
                    "repository": {"name": "gha", "nameWithOwner": "Morrison-Lab/gha"}}, found[0]
                with open(gh_argv_log, encoding="utf-8") as stream:
                    gh_calls = stream.read().splitlines()
                assert gh_calls[1:] == [
                    f"api -X GET search/issues -f q=is:pr is:open author:@me -F per_page=100 -F page={page}"
                    for page in (1, 2)], gh_calls
                # tidyverse, where the user only contributes, is not an owner.
                # It sits on the second page, so the search must leave out the
                # owner it has already seen to reach it.
                assert subject.gh_owners() == ["ezra", "Morrison-Lab"], subject.gh_owners()
                subject.workflow_bot_prs()
                with open(gh_argv_log, encoding="utf-8") as stream:
                    logged = stream.read()
                assert "q=is:pr is:open author:app/github-actions user:ezra user:Morrison-Lab" in logged
                assert "q=is:pr author:@me -user:Morrison-Lab -user:ezra -user:tidyverse" in logged, logged
                # A row under an owner already known, and one with no
                # association, add no owner.
                os.environ["GH_STUB_CLOUD"] = "bare"
                assert subject.rest_owners(["ezra", "Morrison-Lab"]) == [], subject.rest_owners(["ezra", "Morrison-Lab"])
                for answer, message in (("odd", "unexpected shape"), ("partial", "incomplete results")):
                    os.environ["GH_STUB_CLOUD"] = answer
                    for read in (lambda: subject.gh_search_prs("--author", "@me"), subject.gh_owners):
                        try:
                            read()
                            raise AssertionError(f"an {answer} REST answer should raise")
                        except ValueError as error:
                            assert message in str(error), error
                # Any other failure is that arm's error, never a reason to
                # read somewhere else.
                os.environ["GH_STUB_CLOUD"] = "down"
                open(gh_argv_log, "w", encoding="utf-8").close()
                try:
                    subject.gh_search_prs("--author", "@me")
                    raise AssertionError("a failed search should raise")
                except subprocess.CalledProcessError as error:
                    assert "502" in str(error.stderr), error.stderr
                with open(gh_argv_log, encoding="utf-8") as stream:
                    assert "search/issues" not in stream.read()
            finally:
                del os.environ["GH_STUB_CLOUD"]

            # No resolvable owner is an error rather than a silently
            # unbounded-then-empty workflow-bot arm.
            with open(owners_file, "w", encoding="utf-8") as stream:
                stream.write("")
            try:
                subject.gh_owners()
                raise AssertionError("no resolvable owner should raise")
            except OSError as error:
                assert "no owner" in str(error), error
    finally:
        subject.GH_PATH = gh_before

# alive() must be truthful on every platform: signal-0 does not track
# liveness on Windows (#2082), so the probe is OpenProcess there.
# Non-positive and garbage pids are refused before any probe -- signal 0
# to -1 would address a whole process group on POSIX.
for bad in (None, "abc", 0, -1, -999):
    assert subject.alive(bad) is False, f"alive({bad!r}) should be False"
assert subject.alive(os.getpid()) is True
assert subject.alive(2 ** 30) is False
if os.name == "nt":
    assert subject._alive_windows(os.getpid()) is True

import tempfile
from pathlib import Path
from unittest.mock import patch

# ai-config#2036: a daemon that cannot be spawned ends the controller with the
# cause on stderr, which ensure-open-pr-monitor.py reports.
with tempfile.TemporaryDirectory() as empty_dir:
    with patch.object(subject, "STATE_PATH", os.path.join(empty_dir, "s.json")), \
            patch.object(subject.subprocess, "Popen", side_effect=OSError("no memory")):
        try:
            subject.ensure()
        except SystemExit as stopped:
            assert "no memory" in str(stopped), stopped
        else:
            raise AssertionError("ensure() hid a failed spawn")

with tempfile.TemporaryDirectory() as pydir:
    py_exe = Path(pydir) / "python.exe"
    pyw_exe = Path(pydir) / "pythonw.exe"
    py_exe.touch()
    pyw_exe.touch()
    with patch.object(subject, "IS_WINDOWS", True), patch.object(sys, "executable", str(py_exe)):
        resolved = subject.resolve_interpreter()
        assert resolved == str(pyw_exe), f"expected {pyw_exe}, got {resolved}"
    with patch.object(subject, "IS_WINDOWS", False), patch.object(sys, "executable", str(py_exe)):
        resolved = subject.resolve_interpreter()
        assert resolved == str(py_exe), f"expected {py_exe}, got {resolved}"

# Each poll deletes the temporary state files a killed monitor left behind,
# and no other file (ai-config#2106).
with tempfile.TemporaryDirectory() as d:
    old = time.time() - subject.POLL_SECONDS - 60
    ages = {
        "all-open-prs.json.11.tmp": old,
        "0123456789abcdef.json.12.tmp": old,
        "all-open-prs.json.13.tmp": time.time(),
        "all-open-prs.json": old,
        "0123456789abcdef.json": old,
        "notes.tmp": old,
    }
    for name, mtime in ages.items():
        Path(d, name).touch()
        os.utime(Path(d, name), (mtime, mtime))
    with patch.object(subject, "STATE_PATH", os.path.join(d, "all-open-prs.json")), \
         patch.object(subject, "poll_once"), \
         patch.object(subject.time, "sleep", side_effect=InterruptedError):
        try:
            subject.monitor()
        except InterruptedError:
            pass
    left = sorted(os.listdir(d))
    assert left == sorted(list(ages)[2:]), left

# ai-config#2062: a poll in which Windows fails to start gh once and then
# starts it reports the PRs and no error. When every attempt fails, each poll
# names the failure in words and still counts toward the error streak.
START_FAILURE = 3221225794
started = []


def start_failing(outcomes):
    def run(command, **_kwargs):
        started.append(command)
        status = outcomes.pop(0) if outcomes else 0
        if status:
            raise subject.subprocess.CalledProcessError(status, command)
        return subject.subprocess.CompletedProcess(command, 0, "[]", "")
    return run


with tempfile.TemporaryDirectory() as d, \
        patch.object(subject, "STATE_PATH", os.path.join(d, "all-open-prs.json")), \
        patch.object(subject, "GH_PATH", "/bin/gh"), patch.object(subject, "GLAB_PATH", None), \
        patch.object(subject, "workflow_bot_prs", lambda: []), \
        patch.object(subject.time, "sleep", lambda _s: None):
    with patch.object(subject.subprocess, "run", start_failing([START_FAILURE])):
        state = subject.poll_once({})
    assert "error" not in state and state["error_streak"] == 0, state
    assert state["data"]["github_prs/authored"] == [], state
    assert len(started) == len(subject.GITHUB_ARMS) + 1, started
    with patch.object(subject.subprocess, "run", start_failing([START_FAILURE] * 100)):
        for streak in (1, 2):
            state = subject.poll_once(state)
            assert state["error_streak"] == streak and state["data"] == {
                "github_prs/workflow-bot": []}, state
            assert set(json.loads(state["error"]).values()) == {
                "Windows failed to start gh on 3 attempts in a row "
                "(STATUS_DLL_INIT_FAILED, 0xC0000142)"}, state

# Every child process must be started without a console window. The daemon
# runs under pythonw, so on Windows a console program it launches gets a NEW
# window unless `CREATE_NO_WINDOW` is passed -- and only the daemon's own
# launch passed it, so every `gh` poll flashed windows on the desktop.
#
# Checked structurally, and the scope of the check is stated because it is
# narrower than it looks: it matches `subprocess.<spawner>(...)` written
# with the module name. A call spelled through an alias (`import subprocess
# as sp`) would not be seen. The floor below is what stops that degrading
# silently: if a refactor makes the matcher see fewer calls than the file
# has, the count assertion fails rather than passing on zero examined.
import ast as _ast
_tree = _ast.parse(Path(sys.argv[1]).read_text(encoding="utf-8"))
_bare = []
_seen = 0
for _node in _ast.walk(_tree):
    if (isinstance(_node, _ast.Call) and isinstance(_node.func, _ast.Attribute)
            and _node.func.attr in ("run", "Popen", "call", "check_call", "check_output")
            and isinstance(_node.func.value, _ast.Name)
            and _node.func.value.id == "subprocess"):
        _seen += 1
        _passes = any(k.arg is None and isinstance(k.value, _ast.Name)
                      and k.value.id == "NO_WINDOW" for k in _node.keywords)
        if not _passes:
            _bare.append(_node.lineno)
# Two since ai-config#2062: `_run_once`, which every `gh` and `glab` call goes
# through, and the daemon's Popen.
assert _seen >= 2, f"matched only {_seen} subprocess calls; expected the 2 in the file"
assert not _bare, f"subprocess calls without NO_WINDOW at lines {_bare}"

# A running daemon stops once its own file changes, so that whatever started it
# starts the new code (ai-config#3857). One failed read is no change, and two in
# a row mean that the file is gone (ai-config#7829).
_saved = subject.own_source, subject.poll_once, subject.read_state, subject.sweep_orphans, subject.time.sleep
try:
    subject.read_state = lambda: "state"
    subject.sweep_orphans = lambda: None
    subject.time.sleep = lambda seconds: None
    for _reads, _expected in (
        ([b"old", b"old", None, b"new"], 2),
        ([b"old", b"old", None, b"old", None, b"new"], 4),
        ([b"old", b"old", None, None], 2),
    ):
        _polls = []
        subject.own_source = functools.partial(next, iter(_reads))
        subject.poll_once = _polls.append
        subject.monitor()
        assert _polls == ["state"] * _expected, (_reads, _polls)
finally:
    (subject.own_source, subject.poll_once, subject.read_state, subject.sweep_orphans,
     subject.time.sleep) = _saved
assert subject.own_source() == open(sys.argv[1], "rb").read()

print("PASS: GitHub and GitLab CLIs are resolved or refused at startup; "
      "the GitHub search covers the opened, assigned, and workflow-bot arms; "
      "failures accumulate an error streak that success resets; "
      "a gh that Windows fails to start is retried, then named; "
      "a poll deletes orphaned temporary state files; "
      "a daemon stops when its own script changes; "
      "every child process starts without a console window")

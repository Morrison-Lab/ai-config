#!/usr/bin/env python3
"""Regression tests for check-hook-catalog.py.

Every case runs the real script as a subprocess against a scratch repo, so the
control enters at the same entry point CI uses rather than at an internal
function that is already trusted.

The cases that matter most are the negative ones: a check nobody has watched
fail is a guess about what it covers. Each drift shape the script claims to
catch gets a case here that exits non-zero, and the "vacuous parse" pair covers
the way this particular check could silently pass forever -- a README whose
table shape changed would otherwise make every set comparison compare nothing.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).parent / "check-hook-catalog.py"
ROOT = Path(__file__).parent.parent

# Read KNOWN_UNREGISTERED from the script itself rather than restating it. A
# second hand-maintained copy goes stale the moment the allowlist changes --
# which ai-config#1505 exists to make happen -- and the fixtures below would
# then fail for a reason unrelated to whatever that change was.
#
# Only the FIXTURES derive from it. Every assertion keys on the script's own
# output strings, so this cannot become the case where a test's fixture and
# its expectation move together and a wrong constant satisfies both
# (`shared/principles/dont-incur-technical-debt.md`). The last case is
# anchored outside the constant entirely: it runs against the live repo.
_spec = importlib.util.spec_from_file_location("check_hook_catalog", SCRIPT)
_catalog = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_catalog)
ALLOWLISTED = sorted(_catalog.KNOWN_UNREGISTERED)

passes = 0
failures = 0
skipped = 0


def check(name, condition):
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1


def skip(name, why):
    """Record a case that could not run, so a vacuous pass stays visible."""
    global skipped
    print(f"SKIP: {name} ({why})")
    skipped += 1


def command_for(script):
    """The registered command form for one hook script."""
    if script.endswith(".py"):
        return f'python3 -X utf8 "${{CLAUDE_PLUGIN_ROOT}}/hooks/_live.py" {script}'
    return f'"${{CLAUDE_PLUGIN_ROOT}}/hooks/{script}"'


def hooks_json(entries):
    """entries: list of (script, event, matcher). Returns JSON text."""
    events = {}
    for script, event, matcher in entries:
        events.setdefault(event, {}).setdefault(matcher, []).append(script)
    groups = {}
    for event, by_matcher in events.items():
        out = []
        for matcher, scripts in by_matcher.items():
            group = {"hooks": [{"type": "command", "command": command_for(s), "script": s}
                               for s in scripts]}
            if matcher:
                group["matcher"] = matcher
            out.append(group)
        groups[event] = out
    import json
    return json.dumps({"hooks": groups}, indent=2)


def readme(rows, heading="## Enforcement hooks (`hooks/`)"):
    """rows: list of (script, event, matcher, rest). Returns README text."""
    body = [
        "# Title", "", "## Something else", "", "prose", "", heading, "",
        "| hook | event | enforces |", "|---|---|---|",
    ]
    for script, event, matcher, rest in rows:
        ev = f"`{event}`" + (f" ({matcher})" if matcher else "")
        body.append(f"| `{script}` | {ev} | {rest} |")
    body += ["", "trailing prose", "", "## After", "", "more"]
    return "\n".join(body) + "\n"


def make_repo(tmpdir, entries, rows, heading=None, allowlisted=None,
              hooks_text=None):
    root = Path(tmpdir)
    (root / "scripts").mkdir()
    (root / "hooks").mkdir()
    script_text = SCRIPT.read_text(encoding="utf-8")
    if allowlisted is not None:
        import re
        assert "KNOWN_UNREGISTERED = {" in script_text, (
            "check-hook-catalog.py shape changed; KNOWN_UNREGISTERED = { not found"
        )
        replacement = "KNOWN_UNREGISTERED = {\n" + "\n".join(f'    "{s}": 9999,' for s in allowlisted) + "\n}"
        script_text = re.sub(r"KNOWN_UNREGISTERED = \{[^}]*\}", replacement, script_text)
    (root / "scripts" / "check-hook-catalog.py").write_text(
        script_text, encoding="utf-8")
    (root / "scripts" / "lib").mkdir()
    for name in ("hook_list.py", "hook_matcher.py"):
        text = (SCRIPT.parent / "lib" / name).read_text(encoding="utf-8")
        (root / "scripts" / "lib" / name).write_text(text, encoding="utf-8")
    # `hooks_json` keys groups by (event, matcher), so it cannot express two
    # groups carrying the SAME matcher -- which is one shape of double
    # binding. `hooks_text` writes the manifest verbatim for those cases.
    (root / "hooks" / "hooks.json").write_text(
        hooks_text if hooks_text is not None else hooks_json(entries),
        encoding="utf-8")
    kwargs = {"heading": heading} if heading else {}
    (root / "README.md").write_text(readme(rows, **kwargs), encoding="utf-8")
    return root


def run(root, issue_states="unfetchable"):
    """Run the copied check. Fixture tests default to unfetchable trackers
    so they never hit the network and never depend on live issue state.
    Pass issue_states=None to fetch live (the real-repo case).
    """
    env = os.environ.copy()
    if issue_states is None:
        env.pop("HOOK_CATALOG_ISSUE_STATES", None)
    elif isinstance(issue_states, str):
        env["HOOK_CATALOG_ISSUE_STATES"] = issue_states
    else:
        env["HOOK_CATALOG_ISSUE_STATES"] = json.dumps(issue_states)
    proc = subprocess.run(
        [sys.executable, str(Path(root) / "scripts" / "check-hook-catalog.py")],
        capture_output=True, text=True, env=env)
    return proc.returncode, proc.stdout + proc.stderr


# The allowlisted hooks in the live script, documented with the required marker.
# Every fixture starts from these so the allowlist checks are satisfied by default.
ALLOW_ROWS = [(s, "PreToolUse", "Bash", f"**not registered ([#{issue}](u))** --- would block")
              for s, issue in sorted(_catalog.KNOWN_UNREGISTERED.items())]


def case(name, entries, rows, want_fail, needle=None, heading=None,
         allowlisted=None, issue_states="unfetchable", hooks_text=None):
    with tempfile.TemporaryDirectory() as td:
        root = make_repo(td, entries, rows, heading, allowlisted, hooks_text)
        rc, out = run(root, issue_states=issue_states)
    ok = (rc != 0) if want_fail else (rc == 0)
    if ok and needle:
        ok = needle in out
    check(name, ok)
    if not ok:
        print(f"      rc={rc} needle={needle!r}\n{out}")


# --- the clean baseline: sets match, events match -------------------------
case("clean catalog passes",
     [("a.py", "Stop", ""), ("b.py", "PreToolUse", "Bash")],
     [("a.py", "Stop", "", "blocks x"),
      ("b.py", "PreToolUse", "Bash", "blocks y")] + ALLOW_ROWS,
     want_fail=False)

# --- the two drift directions from ai-config#1206 -------------------------
case("registered but undocumented fails",
     [("a.py", "Stop", ""), ("b.py", "PreToolUse", "Bash")],
     [("a.py", "Stop", "", "blocks x")] + ALLOW_ROWS,
     want_fail=True, needle="b.py is registered")

case("documented but unregistered fails",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x"),
      ("c.py", "Stop", "", "blocks z")] + ALLOW_ROWS,
     want_fail=True, needle="never fires")

# --- the event/matcher direction, which a set comparison cannot see -------
case("event mismatch fails",
     [("a.py", "Stop", "")],
     [("a.py", "UserPromptSubmit", "", "blocks x")] + ALLOW_ROWS,
     want_fail=True, needle="README says UserPromptSubmit")

case("matcher mismatch fails",
     [("a.py", "PreToolUse", "Bash")],
     [("a.py", "PreToolUse", "Agent", "blocks x")] + ALLOW_ROWS,
     want_fail=True, needle="hooks.json binds PreToolUse (Bash)")

# --- matcher semantics, measured against the harness (ai-config#2535) -----
# These lock the finding that settles #2535: a plain-name matcher is compared
# by EXACT STRING EQUALITY, not as an unanchored regex, and an alternation is
# exact membership rather than dead. Extracted from the standalone native
# `claude` binary (2.1.260 per `claude --version`) and re-run under node,
# 2026-09-04. If a harness bump changes this, these fail rather than the
# double-binding check quietly reporting the wrong answer.
check("a plain-name matcher does not match a longer tool name",
      _catalog.matcher_matches("NotebookEdit", "Edit", "PreToolUse") is False)
check("a plain-name matcher matches its own tool",
      _catalog.matcher_matches("Edit", "Edit", "PreToolUse") is True)
check("an alternation matcher matches each named tool",
      all(_catalog.matcher_matches(t, "Write|Edit|NotebookEdit", "PreToolUse")
          for t in ("Write", "Edit", "NotebookEdit")))
check("an alternation matcher matches nothing else",
      _catalog.matcher_matches("Bash", "Write|Edit|NotebookEdit",
                               "PreToolUse") is False)
check("a non-plain matcher is an unanchored regex",
      _catalog.matcher_matches("NotebookEdit", "Edit.*", "PreToolUse") is True
      and _catalog.matcher_matches("mcp__github__issue_write",
                                   "mcp__github__.*", "PreToolUse") is True)
check("an empty or star matcher fires on every tool",
      _catalog.matcher_matches("Bash", "", "PreToolUse") is True
      and _catalog.matcher_matches("Bash", "*", "PreToolUse") is True)
check("a comma-joined matcher is an alternation on a wide-class event",
      _catalog.matcher_names("Write, Edit", "PreToolUse")
      == frozenset({"Write", "Edit"}))
check("and fires on each tool it names there",
      _catalog.matcher_matches("Edit", "Bash, Edit", "PreToolUse") is True
      and _catalog.matcher_matches("Write", "Bash, Edit",
                                   "PreToolUse") is False)
check("a fast-path matcher naming nothing fires on nothing",
      _catalog.matcher_matches("Bash", "|", "PreToolUse") is False)
check("off a wide-class event a comma-joined matcher is a regex instead",
      _catalog.matcher_names("Write, Edit", "Stop") == frozenset()
      and _catalog.matcher_matches("Edit", "Bash, Edit", "Stop") is False)
check("an alternation matcher names each of its tools literally",
      _catalog.matcher_names("Write|Edit", "PreToolUse")
      == frozenset({"Write", "Edit"}))

# --- double binding (ai-config#2535) --------------------------------------
# `registered` folds a script's matcher groups into one comma-joined string,
# so a hook bound once and a hook bound twice compare equal to the same README
# row. Each case below is a binding the old catalog reported as clean.
case("three disjoint plain matchers are not a double binding",
     [("a.py", "PreToolUse", "Write"), ("a.py", "PreToolUse", "Edit"),
      ("a.py", "PreToolUse", "NotebookEdit")],
     [("a.py", "PreToolUse", "Write, Edit, NotebookEdit", "warns")]
     + ALLOW_ROWS,
     want_fail=False)

case("a regex matcher overlapping a plain one is a double binding",
     [("a.py", "PreToolUse", "Edit"), ("a.py", "PreToolUse", "Edit.*")],
     [("a.py", "PreToolUse", "Edit, Edit.*", "warns")] + ALLOW_ROWS,
     want_fail=True, needle="runs twice on one call")

# A catch-all overlaps the OTHER matcher exactly, so the message has to name
# that matcher's extent rather than claiming "every tool" of a narrow one. The
# failure is real either way; what is asserted here is that it is not
# overstated.
case("a catch-all group beside a named group is a double binding",
     [("a.py", "PreToolUse", ""), ("a.py", "PreToolUse", "Bash")],
     [("a.py", "PreToolUse", "Bash", "warns")] + ALLOW_ROWS,
     want_fail=True, needle="which both fire on Bash")

case("a catch-all beside a regex group names the regex, not every tool",
     [("a.py", "PreToolUse", ""),
      ("a.py", "PreToolUse", "mcp__github__.*")],
     [("a.py", "PreToolUse", "mcp__github__.*", "warns")] + ALLOW_ROWS,
     want_fail=True,
     needle="which both fire on every tool 'mcp__github__.*' fires on")

# A joined matcher that holds a pattern anchors its short tool names, so the
# README row has to be readable with `^` and `$` in it.
case("a row whose matcher anchors a tool name is read",
     [("a.py", "PreToolUse", "^Write$|mcp__github__.*")],
     [("a.py", "PreToolUse", "^Write$\\|mcp__github__.*", "warns")] + ALLOW_ROWS,
     want_fail=False)

# Two catch-alls really do overlap on everything, so the unqualified wording
# survives for the one pair it is true of.
case("two catch-all groups do fire on every tool",
     [("a.py", "PreToolUse", ""), ("a.py", "PreToolUse", "*")],
     [("a.py", "PreToolUse", "*", "warns")] + ALLOW_ROWS,
     want_fail=True, needle="which both fire on every tool;")

# --- pairs this check cannot decide (ai-config#2535) -----------------------
# The vocabulary is built from tool names hooks.json spells out, and a regex
# matcher spells out none -- so two DIFFERENT regexes are skipped rather than
# compared. `mcp__github__.*` and `mcp__.*` share every `mcp__github__` tool
# and this check sees none of them. Counting such a pair as compared would
# report a skip as a clean comparison, which is exactly the vacuous-zero shape
# the examined count exists to prevent.
case("two different regex matchers are reported as undecidable, not clean",
     [("a.py", "PreToolUse", "mcp__github__.*"),
      ("a.py", "PreToolUse", "mcp__.*")],
     [("a.py", "PreToolUse", "mcp__github__.*, mcp__.*", "warns")]
     + ALLOW_ROWS,
     want_fail=False, needle="both are regexes, so no tool name")

case("an undecidable pair is counted apart from the compared ones",
     [("a.py", "PreToolUse", "mcp__github__.*"),
      ("a.py", "PreToolUse", "mcp__.*")],
     [("a.py", "PreToolUse", "mcp__github__.*, mcp__.*", "warns")]
     + ALLOW_ROWS,
     want_fail=False,
     needle="0 matcher pair(s) compared for a double binding, 1 undecidable")

# The vocabulary settles some regex-regex pairs, so the undecidable
# classification has to be the FALLBACK rather than the gate: `Edit.*` and
# `Note.*` both fire on `NotebookEdit`, which a sibling binding spells out.
# Asking `undecidable_pair` first printed the NOTE and exited 0 over a real
# double binding -- a skip reported as a clean comparison, the same shape the
# undecidable count exists to prevent, running in the other direction.
case("two regexes a vocabulary name settles are a double binding, not a NOTE",
     [("a.py", "PreToolUse", "Edit.*"), ("a.py", "PreToolUse", "Note.*"),
      ("b.py", "PreToolUse", "NotebookEdit")],
     [("a.py", "PreToolUse", "Edit.*, Note.*", "warns"),
      ("b.py", "PreToolUse", "NotebookEdit", "warns")] + ALLOW_ROWS,
     want_fail=True, needle="which both fire on NotebookEdit")

case("a settled regex pair counts as compared, not as undecidable",
     [("a.py", "PreToolUse", "Edit.*"), ("a.py", "PreToolUse", "Note.*"),
      ("b.py", "PreToolUse", "NotebookEdit")],
     [("a.py", "PreToolUse", "Edit.*, Note.*", "warns"),
      ("b.py", "PreToolUse", "NotebookEdit", "warns")] + ALLOW_ROWS,
     want_fail=True,
     needle="1 matcher pair(s) compared for a double binding, 0 undecidable")

# The classifier itself, so each arm is pinned rather than inferred from the
# two fixtures above.
check("two different regexes name no tool, so nothing settles them alone",
      _catalog.undecidable_pair("mcp__github__.*", "mcp__.*",
                                "PreToolUse") is True)
check("but a vocabulary name can still settle two different regexes",
      _catalog.overlapping_tools("Edit.*", "Note.*", {"NotebookEdit"},
                                 "PreToolUse") == ["NotebookEdit"])
check("a regex paired with a plain name is decidable",
      _catalog.undecidable_pair("mcp__.*", "Bash", "PreToolUse") is False)
check("two identical regexes are decidable",
      _catalog.undecidable_pair("mcp__.*", "mcp__.*", "PreToolUse") is False)
check("a catch-all is decidable against anything",
      _catalog.undecidable_pair("", "mcp__.*", "PreToolUse") is False)

# Two groups carrying the identical matcher -- the shape `hooks_json` cannot
# build, and the one a reader is likeliest to create by appending a group
# instead of extending one.
_dup = json.dumps({"hooks": {"PreToolUse": [
    {"matcher": "Bash", "hooks": [{"type": "command", "script": "a.py"}]},
    {"matcher": "Bash", "hooks": [{"type": "command", "script": "a.py"}]},
]}}, indent=2)
case("the same matcher in two groups is a double binding",
     [], [("a.py", "PreToolUse", "Bash, Bash", "warns")] + ALLOW_ROWS,
     want_fail=True, needle="which both fire on Bash", hooks_text=_dup)

# A comma-joined matcher beside a group naming one of its tools is a real
# double binding on PreToolUse, since the harness splits on `[|,]` there.
case("a comma-joined matcher overlapping a plain one is a double binding",
     [("a.py", "PreToolUse", "Bash, Edit"), ("a.py", "PreToolUse", "Edit")],
     [("a.py", "PreToolUse", "Bash, Edit, Edit", "warns")] + ALLOW_ROWS,
     want_fail=True, needle="which both fire on Edit")

case("a double binding on different events is not one",
     [("a.py", "PreToolUse", "Bash"), ("a.py", "Stop", "")],
     [("a.py", "PreToolUse, Stop", "Bash", "warns")] + ALLOW_ROWS,
     want_fail=False)

# --- alternation matchers in the README cell ------------------------------
# The harness accepts `A|B|C` as one group, so the catalog has to be able to
# say so. A markdown cell carries the pipe escaped.
case("an escaped alternation row matches an alternation binding",
     [("a.py", "PreToolUse", "Write|Edit|NotebookEdit")],
     [("a.py", "PreToolUse", r"Write\|Edit\|NotebookEdit", "warns")]
     + ALLOW_ROWS,
     want_fail=False)

# A second, well-formed row keeps the table non-empty, so this case reaches
# the set comparison rather than short-circuiting on "parsed 0 hook rows".
case("a bare pipe in the matcher cell does not parse as a row",
     [("a.py", "PreToolUse", "Write|Edit"), ("b.py", "Stop", "")],
     [("a.py", "PreToolUse", "Write|Edit", "warns"),
      ("b.py", "Stop", "", "blocks y")] + ALLOW_ROWS,
     want_fail=True, needle="a.py is registered")

# --- allowlist hygiene, mirroring KNOWN_UNTESTED's reverse check ----------
# Always exercised by injecting a test allowlist, ensuring these checks run
# even when KNOWN_UNREGISTERED is empty in production.
test_allow = ["inert1.py", "inert2.py"]
test_allow_rows = [
    ("inert1.py", "PreToolUse", "Bash", "**not registered ([#9999](u))** --- would block"),
    ("inert2.py", "PreToolUse", "Agent", "**not registered ([#9999](u))** --- reminds")
]

case("allowlisted row without the marker fails",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x"),
      ("inert1.py", "PreToolUse", "Bash", "describes an active guard"),
      test_allow_rows[1]],
     want_fail=True, needle="reads as an active guard", allowlisted=test_allow)

case("allowlisted hook that is now registered fails",
     [("a.py", "Stop", ""), ("inert1.py", "PreToolUse", "Bash")],
     [("a.py", "Stop", "", "blocks x"),
      ("inert1.py", "PreToolUse", "Bash", "**not registered ([#9999](u))** --- would block"),
      test_allow_rows[1]],
     want_fail=True, needle="drop it from KNOWN_UNREGISTERED", allowlisted=test_allow)

case("allowlisted hook with no README row fails",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x"), test_allow_rows[1]],
     want_fail=True, needle="has no README row", allowlisted=test_allow)

# --- closed-tracker gate (ai-config#2302) ---------------------------------
# Synthetic allowlist, so these run even after production KNOWN_UNREGISTERED
# empties. Injected states, so they never hit the network.
case("open tracker passes",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x")] + test_allow_rows,
     want_fail=False, allowlisted=test_allow, issue_states={"9999": "open"})

case("closed tracker fails",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x")] + test_allow_rows,
     want_fail=True, needle="which is closed",
     allowlisted=test_allow, issue_states={"9999": "closed"})

case("missing tracker fails",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x")] + test_allow_rows,
     want_fail=True, needle="which does not exist",
     allowlisted=test_allow, issue_states={"9999": "missing"})

case("unfetchable tracker skips rather than failing",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x")] + test_allow_rows,
     want_fail=False, needle="SKIP: could not fetch",
     allowlisted=test_allow, issue_states="unfetchable")

case("invalid HOOK_CATALOG_ISSUE_STATES JSON fails",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x")] + test_allow_rows,
     want_fail=True, needle="not valid JSON",
     allowlisted=test_allow, issue_states="{nope")

case("invalid injected tracker state fails",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x")] + test_allow_rows,
     want_fail=True, needle="invalid state",
     allowlisted=test_allow, issue_states={"9999": "wobbly"})

case("injected tracker states must be an object",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x")] + test_allow_rows,
     want_fail=True, needle="must be a JSON object",
     allowlisted=test_allow, issue_states="[]")

# urllib 404/410 must return `missing`, not None. A live GET of issue 9999
# cannot lock that: both a 404-as-skip regression and a real offline miss
# print `SKIP: could not fetch` and would skip() to rc=0. Stub urlopen so
# the mapping cannot skip-pass.
def _http_error(code):
    return urllib.error.HTTPError(
        "https://api.github.com/repos/Morrison-Lab/ai-config/issues/1",
        code, "err", None, io.BytesIO(b""))


class _OpenBody:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _fetch_with_urlopen(side_effect, extra_env=None):
    saved = {
        key: os.environ.get(key)
        for key in ("HOOK_CATALOG_ISSUE_STATES", "HOOK_CATALOG_REPO",
                    "GITHUB_REPOSITORY", "GITHUB_TOKEN", "GH_TOKEN")
    }
    os.environ.pop("HOOK_CATALOG_ISSUE_STATES", None)
    os.environ.pop("HOOK_CATALOG_REPO", None)
    os.environ.pop("GITHUB_REPOSITORY", None)
    os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    if extra_env:
        os.environ.update(extra_env)
    try:
        with patch.object(_catalog.urllib.request, "urlopen",
                          side_effect=side_effect):
            return _catalog.fetch_issue_state(1)
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


check("urllib 404 is missing, not skip",
      _fetch_with_urlopen(_http_error(404)) == "missing")
check("urllib 410 is missing, not skip",
      _fetch_with_urlopen(_http_error(410)) == "missing")
check("urllib 403 is unfetchable skip",
      _fetch_with_urlopen(_http_error(403)) is None)
check("urllib 200 open is open",
      _fetch_with_urlopen(lambda *a, **k: _OpenBody(b'{"state":"open"}'))
      == "open")
check("urllib 200 closed is closed",
      _fetch_with_urlopen(lambda *a, **k: _OpenBody(b'{"state":"closed"}'))
      == "closed")

seen_urls = []
seen_auth = []


def _auth_header(request):
    return request.headers.get("Authorization") or request.headers.get("authorization")


def _capture_open(request, timeout=None):
    seen_urls.append(request.full_url)
    seen_auth.append(_auth_header(request))
    return _OpenBody(b'{"state":"open"}')


_fetch_with_urlopen(_capture_open,
                    extra_env={"GITHUB_REPOSITORY": "some-fork/ai-config",
                               "GITHUB_TOKEN": "fork-token"})
check("fork GITHUB_REPOSITORY does not redirect the issues repo",
      seen_urls == [
          "https://api.github.com/repos/Morrison-Lab/ai-config/issues/1"
      ])
check("fork GITHUB_TOKEN is not sent to DEFAULT_REPO",
      seen_auth == [None])

seen_urls.clear()
seen_auth.clear()
_fetch_with_urlopen(_capture_open,
                    extra_env={"GITHUB_REPOSITORY": "Morrison-Lab/ai-config",
                               "GITHUB_TOKEN": "home-token"})
check("same-repo GITHUB_TOKEN is sent",
      seen_auth == ["Bearer home-token"])

seen_urls.clear()
seen_auth.clear()
_fetch_with_urlopen(_capture_open,
                    extra_env={"GITHUB_TOKEN": "local-token"})
check("local token is sent when GITHUB_REPOSITORY is unset",
      seen_auth == ["Bearer local-token"])

seen_urls.clear()
seen_auth.clear()
_fetch_with_urlopen(_capture_open,
                    extra_env={"HOOK_CATALOG_REPO": "other/repo",
                               "GITHUB_TOKEN": "local-token"})
check("HOOK_CATALOG_REPO override drops the token",
      seen_auth == [None])
check("HOOK_CATALOG_REPO override redirects the issues repo",
      seen_urls == ["https://api.github.com/repos/other/repo/issues/1"])

# --- fail-fast: a parse that finds nothing must not pass vacuously --------
case("missing section fails loudly",
     [("a.py", "Stop", "")],
     [("a.py", "Stop", "", "blocks x")] + ALLOW_ROWS,
     want_fail=True, needle="cannot run", heading="## Some Other Heading")

with tempfile.TemporaryDirectory() as td:
    root = make_repo(td, [("a.py", "Stop", "")], ALLOW_ROWS)
    # Strip every table row, leaving the section heading in place. The set
    # comparison would then compare against nothing and report clean.
    p = root / "README.md"
    kept = [ln for ln in p.read_text(encoding="utf-8").splitlines()
            if not ln.startswith("| `")]
    p.write_text("\n".join(kept) + "\n", encoding="utf-8")
    rc, out = run(root)
    check("empty table fails loudly rather than passing vacuously",
          rc != 0 and "parsed 0 hook rows" in out)

# --- the live corpus: a holding-constant regression guard -----------------
# Catalog shape is checked offline so a network SKIP cannot masquerade as a
# consistent catalog. Tracker freshness is a separate live fetch: a closed or
# missing production tracker fails; an offline miss is a visible skip(), not
# a PASS. Drop a leaked HOOK_CATALOG_ISSUE_STATES so the parent environment
# cannot skip the live fetch.
offline_env = os.environ.copy()
offline_env["HOOK_CATALOG_ISSUE_STATES"] = "unfetchable"
proc = subprocess.run([sys.executable, str(SCRIPT)],
                      capture_output=True, text=True, cwd=str(ROOT),
                      env=offline_env)
check("the real repo's catalog is consistent", proc.returncode == 0)
if proc.returncode != 0:
    print(proc.stdout + proc.stderr)

if ALLOWLISTED:
    live_env = os.environ.copy()
    live_env.pop("HOOK_CATALOG_ISSUE_STATES", None)
    live_env.pop("HOOK_CATALOG_REPO", None)
    proc = subprocess.run([sys.executable, str(SCRIPT)],
                          capture_output=True, text=True, cwd=str(ROOT),
                          env=live_env)
    out = proc.stdout + proc.stderr
    if proc.returncode != 0:
        check("the real repo's trackers are open", False)
        print(out)
    elif "SKIP: could not fetch" in out:
        skip("the real repo's trackers are open",
             "issue state could not be fetched")
    else:
        check("the real repo's trackers are open", True)
else:
    skip("the real repo's trackers are open",
         "KNOWN_UNREGISTERED is empty")

# --- the exec bit on a directly-executed hook (ai-config#3624) ------------
#
# A `.py` hook is registered as `python3 "<path>"`, so the interpreter opens it
# and the mode never matters. A `.sh` hook is registered as a bare quoted path
# and is exec'd, so mode 100644 is EACCES on macOS and Linux -- a permanently
# dead hook that looks perfectly installed. Nothing else here catches it: the
# row is present, the binding is right, and hook suites run a shell subject as
# `sh <path>`, which never needs the bit.
#
# Known-positive first, per this file's own convention. The mode is read from
# the git INDEX rather than the filesystem, because `core.filemode` is false on
# Windows checkouts, so a check reading the working tree would pass there
# whatever the recorded mode said.


def modes(reg):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        result = _catalog.check_executable_bits(reg)
    return result, buf.getvalue()


with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    (root / "hooks").mkdir()
    (root / "hooks" / "x.sh").write_text("#!/bin/sh" + chr(10), encoding="utf-8")
    # `-b main` pins the fixture's initial branch. Nothing here reads the
    # branch name -- `check_executable_bits` reads the index, and the state
    # these cases assert is identical under `main`, `master` or anything else
    # -- so pinning it keeps the fixture reproducible and satisfies
    # `scripts/check-unpinned-git-fixtures.py`, rather than repairing a flake
    # this suite ever had.
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    subprocess.run(["git", "add", "hooks/x.sh"], cwd=root, check=True)

    with patch.object(_catalog, "ROOT", str(root)):
        subprocess.run(["git", "update-index", "--chmod=-x", "hooks/x.sh"],
                       cwd=root, check=True)
        (fails, examined), out = modes({"x.sh": ("Stop", "")})
        check("a registered .sh hook that is not executable fails",
              fails == 1 and examined == 1)
        check("the failure names the repair command",
              "git update-index --chmod=+x hooks/x.sh" in out)

        subprocess.run(["git", "update-index", "--chmod=+x", "hooks/x.sh"],
                       cwd=root, check=True)
        (fails, examined), _ = modes({"x.sh": ("Stop", "")})
        check("a registered .sh hook that is executable passes",
              fails == 0 and examined == 1)

        # Not merely "does not fail": it must not be counted as examined
        # either, or the reported count would overstate the coverage.
        (fails, examined), _ = modes({"a.py": ("Stop", "")})
        check("a .py hook is not checked for the exec bit",
              (fails, examined) == (0, 0))

        # A registered .sh hook git does not track has no recorded mode at
        # all, which is a finding rather than a silent pass.
        (fails, examined), out = modes({"untracked.sh": ("Stop", "")})
        check("a registered .sh hook missing from the index fails",
              fails == 1 and "no stage-0 entry in the index" in out)

        # A conflicted merge emits one row per stage for the SAME path.
        # Counting those separately drove the shortfall arithmetic negative,
        # and `failures += missing` then subtracted from the run's total --
        # cancelling real findings from the other checks. A negative count is
        # therefore not a cosmetic defect, and the assertion pins the sign.
        conflicted = root / "conflict.txt"
        conflicted.write_text(
            "100755 " + ("a" * 40) + " 1\thooks/x.sh" + chr(0)
            + "100755 " + ("b" * 40) + " 2\thooks/x.sh" + chr(0)
            + "100755 " + ("c" * 40) + " 3\thooks/x.sh" + chr(0),
            encoding="utf-8", newline="")

        class _Staged:
            returncode = 0
            stderr = ""
            stdout = conflicted.read_text(encoding="utf-8")

        with patch.object(_catalog.subprocess, "run",
                          lambda *a, **k: _Staged()):
            (fails, examined), out = modes({"x.sh": ("Stop", "")})
        check("an unmerged path never yields a negative failure count",
              fails >= 0 and examined >= 0)
        check("an unmerged path with no stage 0 is reported once, not thrice",
              fails == 1 and out.count("FAIL:") == 1)

# Outside a git repository the modes are unreadable, which says nothing about
# them -- so it skips rather than failing the whole catalog check.
with tempfile.TemporaryDirectory() as td:
    with patch.object(_catalog, "ROOT", str(Path(td) / "nope")):
        (fails, examined), out = modes({"x.sh": ("Stop", "")})
        check("unreadable index modes skip rather than fail",
              fails == 0 and examined == 0 and "SKIP" in out)

# --- the command form (ai-config#5468, #6401), moved here from the generator
# of the retired hooks-only plugin (ai-config#3950).
LIVE = '"${CLAUDE_PLUGIN_ROOT}/hooks/_live.py"'
SH = 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/a.sh"'
FORM = "Python hook command is not"
COMMANDS = [
    ("the registered form", f"python3 -X utf8 {LIVE} a.py", None),
    ("an environment setting first", f"X=1 python3 -X utf8 {LIVE} a.py", None),
    ("a plain argument", f"python3 -X utf8 {LIVE} a.py --flag", None),
    ("a bare shell path", '"${CLAUDE_PLUGIN_ROOT}/hooks/a.sh"', None),
    ("a shell hook given a .py argument", f"{SH} b.py", None),
    ("no UTF-8 flag", f"python3 {LIVE} a.py", FORM),
    ("no launcher", 'python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/a.py"', FORM),
    ("a second command", f"python3 -X utf8 {LIVE} a.py; python3 b.py", FORM),
    ("a second line", f"python3 -X utf8 {LIVE} a.py\npython3 b.py", FORM),
    ("a shell hook joined to an unflagged one", f"{SH} && python3 b.py", FORM),
    ("a substitution in a shell hook's argument", f"{SH} $(python3 b.py)", FORM),
    ("another interpreter name", f"/usr/bin/python3 {LIVE} a.py", FORM),
    ("the Windows launcher", f"py -3 {LIVE} a.py", FORM),
    ("no script after the launcher", f"python3 -X utf8 {LIVE}", FORM),
    ("a script outside hooks/", "python3 -X utf8 a.py", "does not reference"),
    ("no command", None, "does not reference"),
]
for label, command, needle in COMMANDS:
    problem = _catalog.command_problem(command)
    check(f"command form: {label}",
          problem is None if needle is None else needle in (problem or ""))


def commands(node):
    """Yield every `command` string in a parsed hook manifest."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "command" and isinstance(value, str):
                yield value
            else:
                yield from commands(value)
    elif isinstance(node, list):
        for value in node:
            yield from commands(value)


# The catalog check reads hooks/hooks.json alone, so the other harnesses'
# manifests are held to the UTF-8 flag here.
RX_FLAGGED = re.compile(r"(?:\w+=\S+ )*" + re.escape(_catalog.UTF8_FLAG))
check("the manifest pattern accepts environment settings, not a missing flag",
      RX_FLAGGED.match('X=1 python3 -X utf8 "x.py"')
      and not RX_FLAGGED.match('X=1 python3 "x.py"'))
for manifest in ("plugins/ai-config/codex-hooks.json",
                 "plugins/ai-config/hooks.json", ".cursor/hooks.json"):
    found = [c for c in commands(json.loads(
        (ROOT / manifest).read_text(encoding="utf-8"))) if ".py" in c]
    check(f"every Python hook command in {manifest} has the flag",
          found and all(RX_FLAGGED.match(c) for c in found))

# The flag is what makes the payload readable where the console is not UTF-8.
# An ASCII locale stands in for Windows' cp1252, which Linux cannot select.
READER = "import json, sys; print(json.load(sys.stdin)['prompt'] == chr(0x201c))"
CURLY = json.dumps({"prompt": chr(0x201c)}, ensure_ascii=False).encode("utf-8")
ENV = {k: v for k, v in os.environ.items() if k != "PYTHONIOENCODING"}
ENV.update(LC_ALL="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0")


def read_payload(*flags):
    done = subprocess.run([sys.executable, *flags, "-c", READER], input=CURLY,
                          env=ENV, capture_output=True)
    return done.stdout.strip()


check("negative control: a non-UTF-8 stdin misreads a curly quote",
      read_payload() == b"False")
check("-X utf8 reads the curly quote under the same locale",
      read_payload("-X", "utf8") == b"True")

case("an unflagged Python command fails the run",
     [], [("a.py", "Stop", "", "blocks x")] + ALLOW_ROWS, want_fail=True,
     needle=FORM,
     hooks_text=json.dumps({"hooks": {"Stop": [{"hooks": [
         {"type": "command", "script": "a.py",
          "command": f"python3 {LIVE} a.py"}]}]}}))

print(f"\n{passes} passed, {failures} failed, {skipped} skipped "
      f"({len(ALLOWLISTED)} hook(s) in KNOWN_UNREGISTERED)")
sys.exit(1 if failures else 0)

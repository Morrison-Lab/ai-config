#!/usr/bin/env python3
"""Regression tests for scripts/test_hooks.py.

Test case #1 is the incident that prompted the timeout: a suite that never
terminates used to stall the whole sweep with no FAIL line (ai-config#2098,
Windows 11, 2026-08-23). The runner must report FAIL on expiry rather than
wait forever, and must continue to the next suite.

Test case #4b/#4c cover that a suite's own kill-then-drain also has a
bounded deadline: CPython's subprocess.run() retries communicate() with NO
timeout after killing a timed-out process on Windows, which can hang again
if a descendant inherited the pipe handle -- reverting the runner's own
drain bound must FAIL, not hang.

The other required hardening from that issue -- verdict() spawning
sys.executable rather than a bare python3, which is a suspect for the same
hang and guarantees a real interpreter either way -- is pinned as a source
check against hooks/test-no-clobbering-push.py (case #5), and generalized
(case #5b) to a corpus-wide scan: no hooks/test-*.py may invoke its subject
via a bare "python3", since the same suspect mechanism (ai-config#2098)
applies to every one of them, not just this one file.

Test case #5c derives the population the suite timeout was measured on, so a
comment claiming a count the suite has since outgrown FAILs here rather than
waiting for a reviewer to notice it a third time (ai-config#2451).

Run: python3 scripts/test_test_hooks.py
"""
from __future__ import annotations

import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from findbash import native_bash  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "test_hooks.py"
ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location("test_hooks_under_test", SCRIPT)
th = importlib.util.module_from_spec(spec)
spec.loader.exec_module(th)

passes = 0
failures = 0


def check(name: str, condition: bool, extra: str = "") -> None:
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name} {extra}")
        failures += 1


HANG = """\
import time
print("started", flush=True)
time.sleep(30)
print("should-not-reach")
"""

OK = """\
print("1/1 ok")
"""

BOOM = """\
import sys
print("boom")
sys.exit(2)
"""


def _write_pair(hooks: Path, stem: str, test_body: str) -> tuple[str, str]:
    test_path = hooks / f"test-{stem}.py"
    subject = hooks / f"{stem}.py"
    test_path.write_text(test_body, encoding="utf-8")
    subject.write_text("pass\n", encoding="utf-8")
    return str(test_path), str(subject)


def _capture(fn):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        result = fn()
    return result, out.getvalue(), err.getvalue()


# --- 1. The incident: a hung suite must FAIL, not stall -------------------

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    hang_test, hang_subj = _write_pair(hooks, "hang", HANG)
    rc, stdout, stderr = _capture(
        lambda: th.run_one_suite(hang_test, hang_subj, timeout=1))
    check("hung suite returns failure", rc == 1, f"rc={rc}")
    check("hung suite FAIL line names timeout",
          "FAIL:" in stdout and "timed out after 1s" in stdout,
          repr(stdout))
    check("hung suite names the test on FAIL",
          os.path.basename(hang_test) in stdout, repr(stdout))


# --- 2. A hang must not prevent later suites from running -----------------

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    _write_pair(hooks, "hang", HANG)
    _write_pair(hooks, "ok", OK)
    old = th.HOOKS
    th.HOOKS = str(hooks)
    try:
        (counts, stdout, stderr) = _capture(
            lambda: th.run_suites(timeout=1))
    finally:
        th.HOOKS = old
    suite_failures, n_suites = counts
    check("sweep still examines both suites after a hang",
          n_suites == 2, f"n={n_suites} out={stdout!r}")
    check("sweep counts the hung suite as a failure",
          suite_failures == 1, f"failures={suite_failures}")
    check("later suite still runs after a hang",
          "PASS:" in stdout and "test-ok.py" in stdout, repr(stdout))


# --- 3. Timeout does not swallow a real pass or a real fail ---------------

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    ok_test, ok_subj = _write_pair(hooks, "ok", OK)
    boom_test, boom_subj = _write_pair(hooks, "boom", BOOM)
    rc, stdout, _ = _capture(
        lambda: th.run_one_suite(ok_test, ok_subj, timeout=10))
    check("fast pass still PASSes under a timeout",
          rc == 0 and "PASS:" in stdout, repr(stdout))
    rc, stdout, _ = _capture(
        lambda: th.run_one_suite(boom_test, boom_subj, timeout=10))
    check("fast fail still FAILs with exit code, not timeout",
          rc == 1 and "(exit 2)" in stdout and "timed out" not in stdout,
          repr(stdout))


# ai-config#7901: a suite's error names the failed command, and the output the
# suite captured says why it failed.
QUIET_FAILURE = """import subprocess, sys
def failing(**how):
    subprocess.run([sys.executable, "-c",
                    "import sys; print('some progress'); sys.exit('the disk is full')"],
                   check=True, capture_output=True, **how)
"""
IN_UNITTEST = """
import unittest
class T(unittest.TestCase):
    def test_it(self):
        failing()
unittest.main(argv=sys.argv[:1])
"""
SAME_AS_DIRECT = """import os, subprocess, sys
assert "disk" not in str(subprocess.CalledProcessError(1, "x", None, "disk"))
assert __name__ == "__main__" and sys.modules["__main__"].__file__ == __file__
assert sys.argv[0] == __file__ and len(sys.argv) == 2, sys.argv
assert sys.path[0] == os.path.dirname(__file__), sys.path
print("same")
"""
with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    for stem, rest in (("bytes", "failing()"), ("in_unittest", IN_UNITTEST),
                       ("text", "failing(encoding='utf-8', errors='replace')"),
                       ("timeout", "raise subprocess.TimeoutExpired('x', 1, b'some progress', b'the disk is full')")):
        quiet_test, quiet_subj = _write_pair(Path(tmp), stem, QUIET_FAILURE + rest)
        rc, _, stderr = _capture(
            lambda: th.run_one_suite(quiet_test, quiet_subj, timeout=30))
        check(f"a failed command's captured output is shown ({stem})",
              rc == 1 and ("TimeoutExpired" if stem == "timeout" else "CalledProcessError") in stderr
              and "The command's stderr:\nthe disk is full\n" in stderr
              and "The command's stdout:\nsome progress\n" in stderr, repr(stderr))
    same_test, same_subj = _write_pair(Path(tmp), "same", SAME_AS_DIRECT)
    rc, stdout, stderr = _capture(lambda: th.run_one_suite(same_test, same_subj, timeout=30))
    check("a suite sees the name, arguments, import path and error messages of a direct run",
          rc == 0, stdout + stderr)


# --- 4. HOOK_TEST_SUITE_TIMEOUT parsing ----------------------------------

with patch.dict(os.environ):
    os.environ.pop("HOOK_TEST_SUITE_TIMEOUT", None)
    check("default timeout is 900s", th.suite_timeout_s() == 900)

with patch.dict(os.environ, {"HOOK_TEST_SUITE_TIMEOUT": "12"}):
    check("env override is honored", th.suite_timeout_s() == 12)

with patch.dict(os.environ, {"HOOK_TEST_SUITE_TIMEOUT": ""}):
    check("empty env keeps the default", th.suite_timeout_s() == 900)

try:
    with patch.dict(os.environ, {"HOOK_TEST_SUITE_TIMEOUT": "nope"}):
        th.suite_timeout_s()
    check("invalid env is fatal", False)
except SystemExit as exc:
    check("invalid env is fatal", "not a number" in str(exc), str(exc))

try:
    with patch.dict(os.environ, {"HOOK_TEST_SUITE_TIMEOUT": "0"}):
        th.suite_timeout_s()
    check("non-positive env is fatal", False)
except SystemExit as exc:
    check("non-positive env is fatal",
          "positive finite number" in str(exc), str(exc))

for raw in ("nan", "inf", "-inf"):
    try:
        with patch.dict(os.environ, {"HOOK_TEST_SUITE_TIMEOUT": raw}):
            th.suite_timeout_s()
        check(f"{raw} env is fatal", False)
    except SystemExit as exc:
        check(f"{raw} env is fatal",
              "positive finite number" in str(exc), str(exc))

# A genuinely finite, positive value can still crash the underlying
# subprocess wait rather than FAIL one suite -- ai-config#2098 review
# finding #3, measured directly above MAX_SUITE_TIMEOUT_S's own docstring.
with patch.dict(os.environ, {
        "HOOK_TEST_SUITE_TIMEOUT": str(th.MAX_SUITE_TIMEOUT_S)}):
    check("the maximum itself is accepted",
          th.suite_timeout_s() == th.MAX_SUITE_TIMEOUT_S)

try:
    with patch.dict(os.environ, {"HOOK_TEST_SUITE_TIMEOUT": "1000000000"}):
        th.suite_timeout_s()
    check("a value that would overflow the subprocess wait is fatal", False)
except SystemExit as exc:
    check("a value that would overflow the subprocess wait is fatal",
          "exceeds the" in str(exc), str(exc))

def _suite_env(preset):
    """The env run_one_suite hands a suite, given os.environ pairs already set."""
    seen = {}
    with patch.dict(os.environ, preset), \
            patch.object(th, "_run_in_env", lambda *a: seen.update(a[4]) or 0):
        th.run_one_suite("t.py", "s", 5)
    return seen


# ai-config#5789: fixture repos must not inherit a global commit.gpgsign=true.
_env = _suite_env({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.pager",
                   "GIT_CONFIG_VALUE_0": "cat"})
_pairs = {_env[f"GIT_CONFIG_KEY_{i}"]: _env[f"GIT_CONFIG_VALUE_{i}"]
          for i in range(int(_env["GIT_CONFIG_COUNT"]))}
check("suite env pins commit.gpgsign and tag.gpgsign to false",
      _pairs.get("commit.gpgsign") == "false" and _pairs.get("tag.gpgsign") == "false", repr(_pairs))
check("suite env keeps a GIT_CONFIG pair the caller already set",
      _pairs.get("core.pager") == "cat", repr(_pairs))
check("timeout label drops trailing .0", th._timeout_label(600) == "600")
check("timeout label keeps a fraction", th._timeout_label(0.5) == "0.5")
check("captured None decodes to empty", th._decode_captured(None) == "")
check("captured bytes decode", th._decode_captured(b"hi") == "hi")


# --- 4b. Production run_suites() applies suite_timeout_s() ----------------
# Hang checks pass an explicit timeout=; env checks call suite_timeout_s()
# in isolation. Neither exercises main()'s path: run_suites() with
# timeout=None. Deleting that coalesce leaves communicate(timeout=None).

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    _write_pair(hooks, "ok", OK)
    old = th.HOOKS
    th.HOOKS = str(hooks)
    try:
        with patch.dict(os.environ, {"HOOK_TEST_SUITE_TIMEOUT": "12"}):
            with patch.object(th.subprocess, "Popen") as mock_popen:
                mock_proc = mock_popen.return_value
                mock_proc.communicate.return_value = ("ok\n", "")
                mock_proc.returncode = 0
                _capture(lambda: th.run_suites())
                timeouts = [
                    call.kwargs.get("timeout")
                    for call in mock_proc.communicate.call_args_list
                ]
    finally:
        th.HOOKS = old
check("production run_suites() applies suite_timeout_s()",
      timeouts == [12], repr(timeouts))


# --- 4c. A descendant that inherits the pipe must not defeat the deadline -
# ai-config#2098 review finding #1: CPython's own subprocess.run() retries
# communicate() with NO timeout after killing a timed-out process on
# Windows -- and that retry can hang forever if a descendant process
# inherited the pipe write handle, since kill() only kills the direct
# child. run_one_suite() must bound that retry itself (DRAIN_TIMEOUT_S)
# rather than trusting subprocess.run()'s own internal handling.
#
# Reproduced here on Linux with the general shape rather than the
# Windows-specific mechanism: a grandchild that inherits the pipe and
# outlives the killed direct child defeats EOF-based reads identically on
# any platform.

HANG_WITH_DESCENDANT = """\
import subprocess, sys, time
# A detached grandchild that inherits our stdout/stderr pipe and outlives
# us -- killing THIS process does not close ITS pipe handle.
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(2)"])
print("started", flush=True)
time.sleep(30)
"""

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    desc_test, desc_subj = _write_pair(
        hooks, "descendant", HANG_WITH_DESCENDANT)
    old_drain = th.DRAIN_TIMEOUT_S
    th.DRAIN_TIMEOUT_S = 0.5
    try:
        rc, stdout, stderr = _capture(
            lambda: th.run_one_suite(desc_test, desc_subj, timeout=1))
    finally:
        th.DRAIN_TIMEOUT_S = old_drain
check("a descendant holding the pipe still returns failure", rc == 1,
      f"rc={rc}")
check("a descendant holding the pipe reports output unavailable "
      "rather than hanging",
      "output unavailable" in stdout, repr(stdout))


# --- 5. verdict() spawn uses this interpreter, not a bare python3 ---------

src = (ROOT / "hooks" / "test-no-clobbering-push.py").read_text(encoding="utf-8")
start = src.index("def verdict(")
end = src.index("\ndef ", start + 1)
body = src[start:end]
check("verdict() spawns sys.executable",
      "[sys.executable, hook_path]" in body, body)
check("verdict() does not spawn a bare python3",
      '["python3", hook_path]' not in body, body)


# --- 5b. No hooks/test-*.py invokes its hook via a bare "python3" ---------
# Generalizes check #5: a bare "python3" (ai-config#2098's unverified but
# unretired suspect for a Windows hang, and in any case a real gap for
# whatever "python3" does or doesn't resolve to on a given machine's PATH)
# applies to every hooks/test-*.py that spawns its subject, not just
# test-no-clobbering-push.py -- review finding #2 named several others
# still doing it.
BARE_PYTHON3_INVOCATION = re.compile(r'\[\s*["\']python3["\']\s*,')
offenders = [
    test_file.name
    for test_file in sorted((ROOT / "hooks").glob("test-*.py"))
    if BARE_PYTHON3_INVOCATION.search(test_file.read_text(encoding="utf-8"))
]
check('no hooks/test-*.py spawns its hook via a bare "python3"',
      not offenders, repr(offenders))


# --- 5c. The timeout comment's stated population is derived, not trusted --
# The comment deriving DEFAULT_SUITE_TIMEOUT_S names the population it was
# measured on and instructs a maintainer to re-state it as the suite grows.
# Two reviews in a row found it stale regardless (ai-config#2451), which is
# the recurrence `shared/principles/deterministic-tools.md` says to turn into
# an instrument: derive the counts here rather than trust the instruction.

runner_src = SCRIPT.read_text(encoding="utf-8")
declared = re.findall(r"(\d+) cases plus (\d+) rounds", runner_src)
# The id may carry a LETTER SUFFIX. Requiring it to end in digits made the
# instrument silently non-discriminating the moment a suffixed family was
# added: 14 ids of the form `D1973a` / `S1973f` went unmatched, the derived
# population read 64 for a 78-case suite, and this check passed on the stale
# number it exists to catch (ai-config#3655; ai-config#3645 pre-merge gate,
# finding 5).
case_ids = set(re.findall(r'\(\s*"([DWS]\d+[a-z]*)"\s*,', src))
clauses = re.findall(r'^    "\w+": \($',
                     src[src.index("MUTATIONS = {"):], re.M)
check("the timeout comment states the population it was measured on",
      bool(declared), "no 'N cases plus M rounds' reading in the comment")
measured = (str(len(case_ids)), str(len(clauses)))
check("the timeout comment's latest population matches the suite",
      bool(declared) and declared[-1] == measured,
      f"comment says {declared[-1:]}, suite has {measured}")


# --- 6. Coverage allowlist branches and the two-subject FAIL (#1080) ------
# KNOWN_UNTESTED is empty in production, so both of check_coverage()'s
# allowlist branches would otherwise run only when a hook regresses; inject a
# test allowlist so they are exercised every run.

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    (hooks / "untested.py").write_text("pass\n", encoding="utf-8")
    _write_pair(hooks, "ok", OK)
    old_hooks, old_allow = th.HOOKS, th.KNOWN_UNTESTED
    th.HOOKS = str(hooks)
    try:
        th.KNOWN_UNTESTED = {"untested.py"}
        (cov, stdout, _) = _capture(th.check_coverage)
        check("an allowlisted hook without a test is a NOTE, not a failure",
              cov[0] == 0 and "NOTE: untested.py has no test" in stdout, repr(stdout))
        th.KNOWN_UNTESTED = set()
        (cov, stdout, _) = _capture(th.check_coverage)
        check("an unlisted hook without a test fails",
              cov[0] == 1 and "FAIL: hooks/untested.py has no test" in stdout, repr(stdout))
        th.KNOWN_UNTESTED = {"ok.py"}
        (cov, stdout, _) = _capture(th.check_coverage)
        # untested.py is still unlisted here, so that failure counts too.
        check("a stale allowlist entry that now has a test fails",
              cov[0] == 2 and "drop it from KNOWN_UNTESTED" in stdout, repr(stdout))
        th.KNOWN_UNTESTED = {"untested.py", "ghost.py"}
        (cov, stdout, _) = _capture(th.check_coverage)
        check("an allowlist entry naming no hook in hooks/ fails",
              cov[0] == 1 and "ghost.py is in KNOWN_UNTESTED but is not a hook" in stdout, repr(stdout))
        th.KNOWN_UNTESTED = {"untested.py"}
        # A mutant that an interrupted suite left behind (ai-config#5744).
        (hooks / "tmph5wj4k5r.py").write_text("pass\n", encoding="utf-8")
        (cov, stdout, _) = _capture(th.check_coverage)
        check("a leftover tmp*.py mutant is not counted as a hook",
              cov[0] == 0 and "tmph5wj4k5r" not in stdout, repr(stdout))
    finally:
        th.HOOKS, th.KNOWN_UNTESTED = old_hooks, old_allow

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    _write_pair(hooks, "twin", OK)
    (hooks / "twin.sh").write_text("exit 0\n", encoding="utf-8")
    old_hooks = th.HOOKS
    th.HOOKS = str(hooks)
    try:
        (counts, stdout, _) = _capture(lambda: th.run_suites(timeout=5))
    finally:
        th.HOOKS = old_hooks
    check("a stem with both .py and .sh subjects is one failure",
          counts == (1, 1), repr(counts))
    check("the two-subject FAIL names both subjects",
          "has two subjects" in stdout and "twin.py" in stdout and "twin.sh" in stdout, repr(stdout))
    check("the ambiguous suite is not invoked",
          "RUN:" not in stdout and "PASS:" not in stdout, repr(stdout))

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    (hooks / "test-shell.py").write_text(OK, encoding="utf-8")
    (hooks / "shell.sh").write_text("exit 0\n", encoding="utf-8")
    old_hooks = th.HOOKS
    th.HOOKS = str(hooks)
    try:
        (counts, stdout, _) = _capture(lambda: th.run_suites(timeout=5))
    finally:
        th.HOOKS = old_hooks
    check("a .sh-only subject resolves and its suite runs",
          counts == (0, 1) and "PASS:" in stdout, repr((counts, stdout)))

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    (hooks / "test-orphan.py").write_text(OK, encoding="utf-8")
    old_hooks = th.HOOKS
    th.HOOKS = str(hooks)
    try:
        (counts, stdout, _) = _capture(lambda: th.run_suites(timeout=5))
    finally:
        th.HOOKS = old_hooks
    check("a suite with no subject names both expected paths",
          counts == (1, 1) and "orphan.py or " in stdout and "orphan.sh" in stdout, repr((counts, stdout)))


# --- 5. HOOK_TEST_JOBS parsing and the parallel pool ---------------------

with patch.dict(os.environ):
    os.environ.pop("HOOK_TEST_JOBS", None)
    with patch.object(th.os, "cpu_count", return_value=16):
        check("default jobs is capped at 4", th.jobs() == 4)
    with patch.object(th.os, "cpu_count", return_value=2):
        check("default jobs follows a smaller CPU count", th.jobs() == 2)
    with patch.object(th.os, "cpu_count", return_value=None):
        check("default jobs is 1 when the CPU count is unknown",
              th.jobs() == 1)

with patch.dict(os.environ, {"HOOK_TEST_JOBS": "7"}):
    check("HOOK_TEST_JOBS override is honored", th.jobs() == 7)

for raw in ("0", "-3", "abc", ""):
    try:
        with patch.dict(os.environ, {"HOOK_TEST_JOBS": raw}):
            _capture(th.jobs)
        check(f"HOOK_TEST_JOBS={raw!r} is fatal", False)
    except SystemExit as exc:
        check(f"HOOK_TEST_JOBS={raw!r} is fatal", exc.code == 2, repr(exc.code))

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    hooks = Path(tmp)
    for name, body in (("a", OK), ("b", BOOM), ("c", OK), ("d", BOOM)):
        _write_pair(hooks, name, body)
    old_hooks = th.HOOKS
    th.HOOKS = str(hooks)
    try:
        with patch.dict(os.environ, {"HOOK_TEST_JOBS": "3"}):
            (counts, stdout, _) = _capture(lambda: th.run_suites(timeout=10))
    finally:
        th.HOOKS = old_hooks
    check("parallel run sums failures across suites",
          counts == (2, 4) and stdout.count("PASS:") == 2
          and stdout.count("FAIL:") == 2, repr((counts, stdout)))

    # A serial run_suites would pass the check above, so spy on the pool to
    # prove jobs() reaches max_workers.
    seen = []
    real_pool = th.concurrent.futures.ThreadPoolExecutor

    def spy_pool(max_workers=None, **kwargs):
        seen.append(max_workers)
        return real_pool(max_workers=max_workers, **kwargs)

    th.HOOKS = str(hooks)
    try:
        with patch.dict(os.environ, {"HOOK_TEST_JOBS": "3"}), \
                patch.object(th.concurrent.futures, "ThreadPoolExecutor",
                             spy_pool):
            _capture(lambda: th.run_suites(timeout=10))
    finally:
        th.HOOKS = old_hooks
    check("HOOK_TEST_JOBS reaches the pool's max_workers", seen == [3],
          repr(seen))

    # An invalid value must fail before any suite output is printed.
    (hooks / "test-orphan.py").write_text(OK, encoding="utf-8")
    th.HOOKS = str(hooks)
    def run_expecting_exit():
        try:
            th.run_suites(timeout=10)
        except SystemExit as exc:
            return exc.code
        return None

    try:
        with patch.dict(os.environ, {"HOOK_TEST_JOBS": "0"}):
            (code, stdout, _) = _capture(run_expecting_exit)
    finally:
        th.HOOKS = old_hooks
    check("invalid HOOK_TEST_JOBS fails before any suite runs",
          code == 2 and stdout == "", repr((code, stdout)))


# --- Each suite gets a fresh temp directory (ai-config#4805) --------------
# A sentinel left in the shared temp directory by an earlier run made a
# suite pass locally and fail in CI. This suite fails when that sentinel is
# visible, so it passes only if the runner hides the shared directory.

SENTINEL = f"hook-runner-sentinel-{os.getpid()}"
STALE = f"""\
import os, tempfile
tmp = tempfile.gettempdir()
if os.path.exists(os.path.join(tmp, {SENTINEL!r})):
    print("saw a stale sentinel")
    raise SystemExit(1)
print("tmp=" + tmp)
"""

shared_sentinel = Path(tempfile.gettempdir()) / SENTINEL
shared_sentinel.write_text("left by an earlier run\n", encoding="utf-8")
try:
    with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
        hooks = Path(tmp)
        stale_test, stale_subj = _write_pair(hooks, "stale", STALE)
        bare = subprocess.run([sys.executable, stale_test, stale_subj],
                              capture_output=True, text=True)
        check("control: the suite fails when it sees the shared sentinel",
              bare.returncode == 1, repr(bare.stdout))
        rc, stdout, _ = _capture(
            lambda: th.run_one_suite(stale_test, stale_subj, timeout=10))
        check("under the runner the suite does not see the sentinel",
              rc == 0 and "PASS:" in stdout, repr(stdout))
        # To end of line, not \S+: a Windows temp path can hold a space.
        used = re.search(r"-- tmp=(.+)$", stdout, re.M)
        used_dir = used.group(1).strip() if used else ""
        check("the suite ran in its own temp directory",
              os.path.basename(used_dir).startswith("hook-suite-"),
              repr(stdout))
        check("the runner removes that directory afterwards",
              bool(used_dir) and not os.path.exists(used_dir), repr(stdout))
finally:
    shared_sentinel.unlink(missing_ok=True)

# TEMP and TMP are what Windows reads, so pin them too: on Linux and macOS
# gettempdir() follows TMPDIR alone, and dropping the other two would pass.
seen_env = {}
real_run_in_env = th._run_in_env


def spy_run_in_env(test_path, subject, timeout, rel_test, env):
    seen_env.update(env)
    return real_run_in_env(test_path, subject, timeout, rel_test, env)


with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    ok_test, ok_subj = _write_pair(Path(tmp), "ok", OK)
    with patch.object(th, "_run_in_env", spy_run_in_env):
        _capture(lambda: th.run_one_suite(ok_test, ok_subj, timeout=10))
    suite_dir = seen_env.get("TMPDIR", "")
    check("TEMP and TMP name the same per-suite directory as TMPDIR",
          os.path.basename(suite_dir).startswith("hook-suite-")
          and seen_env.get("TEMP") == suite_dir
          and seen_env.get("TMP") == suite_dir,
          repr({k: seen_env.get(k) for k in ("TMPDIR", "TEMP", "TMP")}))


# --- A suite cannot reach the caller's checkout (ai-config#6556) ----------
# A ground-truth pass ran `cd - && git commit -am "fix"`, and the inherited
# OLDPWD was the caller's dirty checkout, which got the commit.

seen_env.clear()
with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    ok_test, ok_subj = _write_pair(Path(tmp), "ok", OK)
    with patch.dict(os.environ, {"OLDPWD": str(ROOT), "GIT_DIR": str(ROOT / ".git"),
                                 "GIT_WORK_TREE": str(ROOT)}), \
            patch.object(th, "_run_in_env", spy_run_in_env):
        _capture(lambda: th.run_one_suite(ok_test, ok_subj, timeout=10))
    check("OLDPWD names the per-suite scratch directory, not the caller's",
          seen_env.get("OLDPWD") == seen_env.get("TMPDIR")
          and os.path.basename(seen_env.get("OLDPWD", "")).startswith("hook-suite-"),
          repr(seen_env.get("OLDPWD")))
    check("no git location variable reaches a suite",
          not any(k in seen_env for k in th.GIT_LOCATION_VARS),
          repr([k for k in th.GIT_LOCATION_VARS if k in seen_env]))


def _git(cwd, *args):
    subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@t",
                    "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True, text=True)


with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    repo = os.path.join(tmp, "r")
    os.makedirs(repo)
    _git(repo, "init", "-q", "-b", "main")
    Path(repo, "f").write_text("a\n", encoding="utf-8")
    _git(repo, "add", "f")
    _git(repo, "commit", "-qm", "init")
    first = th.checkout_state(repo)
    check("an unchanged checkout reports no change",
          th.checkout_changes(first, th.checkout_state(repo)) == [])
    Path(repo, "f").write_text("b\n", encoding="utf-8")
    _git(repo, "add", "f")
    staged = th.checkout_state(repo)
    check("a staged change is reported as an index change",
          th.checkout_changes(first, staged) == ["index"],
          repr(th.checkout_changes(first, staged)))
    _git(repo, "commit", "-qm", "fix")
    committed = th.checkout_changes(staged, th.checkout_state(repo))
    check("a commit made during the run is reported as a HEAD change",
          "HEAD" in committed, repr(committed))
    on_main = th.checkout_state(repo)
    _git(repo, "branch", "side")
    check("a new branch made during the run is reported as a refs change",
          th.checkout_changes(on_main, th.checkout_state(repo)) == ["refs"],
          repr(th.checkout_changes(on_main, th.checkout_state(repo))))
    notrepo = os.path.join(tmp, "plain")
    os.makedirs(notrepo)
    check("a directory outside git has no checkout state",
          th.checkout_state(notrepo) is None)


# --- Undecodable suite output does not abort the sweep (ai-config#1288) ---
# A suite under a cp1252 console wrote byte 0x92, and decoding it as UTF-8
# raised inside the runner, killing every suite after it.

CP1252 = """\
import sys
sys.stdout.buffer.write(b"curly \\x92 quote\\n")
"""

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    bad_test, bad_subj = _write_pair(Path(tmp), "cp1252", CP1252)
    try:
        rc, stdout, _ = _capture(
            lambda: th.run_one_suite(bad_test, bad_subj, timeout=10))
        crashed = ""
    except UnicodeDecodeError as exc:
        rc, stdout, crashed = None, "", repr(exc)
    check("a suite printing a non-UTF-8 byte gets a verdict, not a crash",
          not crashed and rc == 0 and "PASS:" in stdout,
          crashed or repr(stdout))


# --- The suites split over several CI runners (ai-config#6551) ------------

for raw, want in (("", None), ("1/3", (1, 3)), ("3/3", (3, 3))):
    with patch.dict(os.environ, {"HOOK_TEST_SHARD": raw}):
        check(f"HOOK_TEST_SHARD={raw!r} reads as {want}", th.shard() == want)
for raw in ("0/3", "4/3", "1", "1/0", "a/b", "1/3\n"):
    try:
        with patch.dict(os.environ, {"HOOK_TEST_SHARD": raw}):
            th.shard()
        check(f"HOOK_TEST_SHARD={raw!r} is fatal", False)
    except SystemExit as exc:
        check(f"HOOK_TEST_SHARD={raw!r} is fatal", "FATAL" in str(exc.code), repr(exc.code))

with tempfile.TemporaryDirectory(prefix="hook-runner-") as tmp:
    for number in range(7):
        _write_pair(Path(tmp), f"s{number}", OK + "#" * number)
    old_hooks, th.HOOKS = th.HOOKS, tmp
    try:
        shares = [_capture(lambda k=k: th.run_suites(timeout=10, part=(k, 3)))[1] for k in (1, 2, 3)]
        with patch.dict(os.environ, {"HOOK_TEST_JOBS": "1"}):
            whole = _capture(lambda: th.run_suites(timeout=10))[1]
    finally:
        th.HOOKS = old_hooks
    ran = [set(re.findall(r"RUN: .*test-(s\d)\.py", text)) for text in shares]
    check("the shares cover every suite, and no suite twice",
          set().union(*ran) == {f"s{n}" for n in range(7)} and sum(map(len, ran)) == 7, repr(ran))
    check("each share says what it covers", "SHARE 2 of 3: 2 of 7 hook suites" in shares[1], shares[1])
    check("the largest test file starts first among suites with no recorded time",
          re.findall(r"RUN: .*test-(s\d)\.py", whole)[:1] == ["s6"], whole)

live = yaml.safe_load((Path(th.ROOT) / ".github/workflows/validate.yml").read_text(encoding="utf-8"))["jobs"]
matrix = live["hook-tests"]["strategy"]["matrix"]["shard"]
check("the workflow's shares are 1/N to N/N",
      matrix == [f"{k}/{len(matrix)}" for k in range(1, len(matrix) + 1)], repr(matrix))
gate = live["validate"]
check("the required check always runs, since GitHub passes a skipped one",
      gate.get("if") == "always()" and set(gate["needs"]) == {"validate-steps", "hook-tests"}, repr(gate))
script = gate["steps"][0]["run"]
for steps_result, hooks_result in (("success", "success"), ("failure", "success"), ("success", "failure"),
                                   ("success", "cancelled"), ("skipped", "success"), ("", "")):
    text = (script.replace("${{ needs.validate-steps.result }}", steps_result)
            .replace("${{ needs.hook-tests.result }}", hooks_result))
    code = subprocess.run([native_bash(), "-e", "-c", text], capture_output=True).returncode
    check(f"the required check on results {steps_result!r} and {hooks_result!r}",
          "${{" not in text and (code == 0) == (steps_result == hooks_result == "success"), str(code))


print(f"\n{passes}/{passes + failures} checks passed")
sys.exit(1 if failures else 0)

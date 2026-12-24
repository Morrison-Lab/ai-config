#!/usr/bin/env python3
"""Run every hook's own test suite, and flag any hook that lacks one.

The hooks in `hooks/` each can ship a `test-<name>.py` beside a `<name>.py`
or `<name>.sh`,
but those tests ran nowhere: `.pre-commit-config.yaml` and `validate.yml`
invoke `scripts/test_*.py` by name and never reach into `hooks/`. So a guard
could regress -- start blocking a message it should pass, stop catching the
case it exists for -- and no check would notice. That is the gap
ai-config#1065's "algorithmatize whenever possible" points at, one level up:
the instruments that enforce the corpus's rules were themselves unverified.

This runner does two things:

  1. Runs each `hooks/test-*.py` against its subject `hooks/<name>.py` or
     `hooks/<name>.sh` (the convention every hook test already uses, taking
     the subject as argv[1]; a stem with both spellings is a FAIL, since
     picking one silently would test the wrong file).
  2. Checks coverage in the OTHER direction -- enumerates every hook and
     confirms it has a test. A one-directional test->subject walk cannot see a
     hook that ships NO test at all, so "N/N suites passed" would read as full
     coverage while an untested hook -- including a blocking `Stop` hook, the
     highest-stakes kind -- sat invisible (ai-config#1075 review).

`KNOWN_UNTESTED` records the hooks that currently ship without a test as an
explicit, reviewable debt; adding a NEW hook without a test fails this check.
ai-config#1080 wrote the last of those tests, so the allowlist is empty; it
stays so a new untested hook is a failure, not a NOTE.

A hung suite used to stall the whole sweep with no timeout and nothing on
stdout (ai-config#2098, observed on Windows). Each suite now has a deadline;
expiry prints FAIL and the runner continues. Override with
HOOK_TEST_SUITE_TIMEOUT (seconds). Killing the suite on expiry is not
itself enough on Windows: `subprocess.run()`'s own retry-after-kill can
hang again if a descendant process inherited a pipe handle, so this runner
does its own bounded drain instead (see DRAIN_TIMEOUT_S).

Run: python3 scripts/test_hooks.py
"""
import concurrent.futures
import glob
import importlib.util
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import hook_test_times  # noqa: E402
from git_config_env import disable_signing  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, "hooks")

# Per-suite deadline. The slowest suite is test-no-clobbering-push, and its
# population is what the number below is derived from, so re-state both
# whenever the suite grows rather than leaving a stale count behind: 32 cases
# plus 17 mutation rounds finished in 178s on a Linux cloud runner
# (2026-08-26), 64 cases plus 42 rounds finished in 159s on another one
# (2026-09-04), 91 cases plus 54 rounds in 225s (2026-09-14),
# 91 cases plus 53 rounds in 255s (2026-11-11), 101 cases plus 57 rounds
# in 390s (2026-12-24), 103 cases plus 57 rounds in 543s,
# and 104 cases plus 57 rounds in 470s (both 2026-12-24, on a machine
# running other tests too). Unit: a test CASE, not a repo:
# every case
# builds a working repo AND a bare origin, and several build a clone or a
# worktree on top, so the repositories outnumber the cases at least two to
# one. Reading the derived number as a repository count made a per-repo cost
# look more than twice what it is (ai-config#2451).
# Restating it is no longer left to whoever grows the suite:
# `scripts/test_test_hooks.py` derives both counts and FAILs on a stale one,
# because two reviews in a row found this comment stale anyway
# (ai-config#2451). 900s is about 1.7x the slowest reading, so a slow
# Windows box has headroom past the 420s kill of the hang that never
# produced output (ai-config#2098) while still FAILing an infinite
# stall. Override with HOOK_TEST_SUITE_TIMEOUT.
DEFAULT_SUITE_TIMEOUT_S = 900

# The largest HOOK_TEST_SUITE_TIMEOUT this runner accepts. A genuinely
# finite, positive value can still crash the sweep: Popen.communicate()'s
# poll()-based selector (selectors.PollSelector -- CPython's subprocess
# module deliberately avoids epoll/kqueue here, per its own comment about
# not spending an extra file descriptor) converts the timeout to
# milliseconds as a C int, so a value above roughly INT_MAX ms
# (~2147483s, ~24.9 days) raises OverflowError -- measured directly
# through the real path (Linux, Python 3.11.15, 2026-08-26:
# `Popen(...).communicate(timeout=1e9)` raises "timeout is too large")
# and reported independently on Python 3.12.3 for
# HOOK_TEST_SUITE_TIMEOUT=1000000000. Windows uses blocking reads on
# child threads instead of a selector, so the exact boundary there is
# unmeasured; the cap stays far below every candidate boundary. That exception is not caught
# anywhere a per-suite FAIL could absorb it, so it aborts the whole sweep
# exactly like the nan/inf cases below. One day is far more than any suite
# should ever need and stays safely under that boundary on every platform
# this runner targets.
MAX_SUITE_TIMEOUT_S = 86400

# Hooks that ship without a test: an explicit, reviewable allowlist rather
# than a silent gap. Empty since ai-config#1080 wrote the last missing test;
# the set stays so a new hook without a test fails this check, and an entry
# added here must cite its tracking issue.
KNOWN_UNTESTED: set = set()


def suite_timeout_s():
    """Seconds a single hooks/test-*.py may run before the runner FAILs it."""
    raw = os.environ.get("HOOK_TEST_SUITE_TIMEOUT")
    if raw is None or raw == "":
        return DEFAULT_SUITE_TIMEOUT_S
    try:
        value = float(raw)
    except ValueError:
        sys.exit(f"FATAL: HOOK_TEST_SUITE_TIMEOUT={raw!r} is not a number")
    # nan and inf both pass `value <= 0` (nan comparisons are false;
    # inf is positive). On POSIX Python 3.12.3 (Linux, measured
    # 2026-08-26), subprocess.run(timeout=nan) raises ValueError
    # immediately and timeout=inf raises OverflowError, even for an
    # instant child; either would abort the whole sweep with no
    # per-suite FAIL. timeout=-inf raises TimeoutExpired immediately.
    # Rejecting all three names the bad env var instead of crashing,
    # and does not treat -inf as a zero-second deadline.
    if not math.isfinite(value) or value <= 0:
        sys.exit(
            f"FATAL: HOOK_TEST_SUITE_TIMEOUT={raw!r} must be a positive "
            "finite number")
    if value > MAX_SUITE_TIMEOUT_S:
        sys.exit(
            f"FATAL: HOOK_TEST_SUITE_TIMEOUT={raw!r} exceeds the "
            f"{MAX_SUITE_TIMEOUT_S}s maximum (a larger value can overflow "
            "the underlying subprocess wait and crash the whole sweep "
            "instead of FAILing one suite)")
    return value


def _timeout_label(timeout):
    """Render a timeout for the FAIL line without a trailing .0."""
    if timeout == int(timeout):
        return str(int(timeout))
    return str(timeout)


def _decode_captured(blob):
    """TimeoutExpired.stdout/stderr may be str, bytes, or None."""
    if blob is None:
        return ""
    if isinstance(blob, bytes):
        return blob.decode("utf-8", errors="replace")
    return blob


def test_for(subject_basename):
    """The test filename a subject is expected to ship: test-<stem>.py."""
    stem = os.path.splitext(subject_basename)[0]
    return f"test-{stem}.py"


def subjects():
    """Every hook script (not a test, not the manifest)."""
    out = []
    for path in sorted(glob.glob(os.path.join(HOOKS, "*.py"))
                       + glob.glob(os.path.join(HOOKS, "*.sh"))):
        name = os.path.basename(path)
        if name.startswith("test-"):
            continue
        out.append(name)
    return out


# After killing a timed-out suite, how long to wait for its output to drain
# before giving up on capturing it. subprocess.run()'s OWN TimeoutExpired
# handling calls communicate() a second time with NO timeout on Windows, to
# collect output for the exception -- see CPython's subprocess.py: "Windows
# accumulates the output in a single blocking read() call run on child
# threads ... communicate() after kill() is required to collect that". kill()
# only kills the direct child; a descendant that inherited the pipe write
# handle (e.g. a git helper a suite spawned) can keep that pipe open past the
# child's death, so the unbounded second communicate() never sees EOF and the
# whole sweep hangs again -- past the deadline this runner exists to enforce.
# Doing our own bounded retry, and giving up on the output rather than
# waiting forever, is what keeps the per-suite deadline a real deadline.
DRAIN_TIMEOUT_S = 5

# Suites are independent subprocesses, so run_suites runs several at once; the
# serial sweep took about 21 minutes of the 24-minute `validate` job
# (2026-10-26), long enough that every newer push cancelled the older run and
# the cancelled run blocked check-pr-fully-clean.py. This lock keeps one
# suite's multi-line output together.
_PRINT_LOCK = threading.Lock()


def jobs():
    """Parallel suite count: HOOK_TEST_JOBS, else min(4, CPUs). Always >= 1."""
    raw = os.environ.get("HOOK_TEST_JOBS")
    if raw is not None:
        try:
            value = int(raw)
        except ValueError:
            value = 0
        if value < 1:
            print(f"FATAL: HOOK_TEST_JOBS={raw!r} must be a positive integer",
                  file=sys.stderr)
            raise SystemExit(2)
        return value
    return max(1, min(4, os.cpu_count() or 1))


def shard():
    """(index, count) from HOOK_TEST_SHARD, such as "2/3", or None for every suite."""
    raw = os.environ.get("HOOK_TEST_SHARD")
    if not raw:
        return None
    match = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", raw)
    if not match or int(match[1]) > int(match[2]):
        raise SystemExit(f"FATAL: HOOK_TEST_SHARD={raw!r} must be K/N with 1 <= K <= N")
    return int(match[1]), int(match[2])


def run_one_suite(test_path, subject, timeout):
    """Run one suite against its subject. Returns 0 on pass, 1 on fail."""
    rel_test = os.path.relpath(test_path, ROOT)
    print(f"RUN: {rel_test}", flush=True)
    # PYTHONWARNINGS, not a `-W` flag: most hooks/test-*.py invoke their
    # subject hook as a SEPARATE subprocess (subprocess.run([sys.executable,
    # HOOK], ...)), and a `-W` flag given to this outer interpreter is not
    # inherited by a child `python` process it launches -- only environment
    # variables propagate that way. An earlier version of this fix used `-W`
    # and was caught in review: 36 of 46 suites spawn the subject as a
    # subprocess, and a SyntaxWarning injected into one of them (verified
    # empirically) still passed cleanly under the `-W`-only form.
    #
    # The second entry is keyed on the warning MESSAGE rather than a category
    # (ai-config#3114): an invalid escape sequence is a DeprecationWarning on
    # Python 3.11 and a SyntaxWarning on 3.12 and later, so the category-only
    # form is vacuous on whichever interpreter is not the one it names.
    # Measured 2026-09-03: `P = "a\s"` under `error::SyntaxWarning` alone
    # exits 0 on 3.11 and 1 on 3.12, and the message-keyed entry makes both
    # exit 1. Keying on the message rather than adding
    # `error::DeprecationWarning` keeps every unrelated deprecation a warning.
    env = dict(
        os.environ,
        PYTHONWARNINGS="error::SyntaxWarning,error:invalid escape sequence::",
    )
    env.pop("ANTIGRAVITY_AGENT", None)
    # Fixture repos must not inherit a global commit.gpgsign=true whose
    # signing server may be unreachable (ai-config#5789).
    disable_signing(env)
    # A fresh temp directory per suite (ai-config#4805). Several hooks keep
    # once-per-turn sentinel files under the temp directory, so a sentinel
    # left by an earlier LOCAL run made a suite skip the output it asserts on
    # and pass, while CI, starting clean, failed on the same commit
    # (1a835e69, 2026-10-28). TEMP and TMP are what Windows reads.
    suite_tmp = tempfile.mkdtemp(prefix="hook-suite-")
    env.update(TMPDIR=suite_tmp, TEMP=suite_tmp, TMP=suite_tmp)
    # A suite must never reach the checkout it is run from (ai-config#6556).
    # A ground-truth pass that really runs `cd - && git commit -am "fix"`
    # went to the inherited OLDPWD, the caller's checkout, and committed its
    # dirty tree there. OLDPWD points into the suite's scratch directory, and
    # no git location variable is inherited.
    env["OLDPWD"] = suite_tmp
    for name in GIT_LOCATION_VARS:
        env.pop(name, None)
    try:
        return _run_in_env(test_path, subject, timeout, rel_test, env)
    finally:
        # Best effort: a descendant still writing there (see the orphan note
        # below) must not turn a verdict into a crash. The cost is that such
        # a descendant, or a Windows file lock, can leave the directory
        # behind unreported.
        shutil.rmtree(suite_tmp, ignore_errors=True)


def _run_in_env(test_path, subject, timeout, rel_test, env):
    """Run the suite under env and print its verdict. 0 = pass, 1 = fail."""
    proc = subprocess.Popen(
        [sys.executable, test_path, subject],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        # Decode as UTF-8 and replace what does not decode. A suite that wrote
        # cp1252 bytes (its PYTHONIOENCODING was cp1252, ai-config#1288) made
        # text=True, decoding with this runner's UTF-8 locale, raise
        # UnicodeDecodeError here and abort the sweep, instead of reporting
        # that one suite's verdict.
        encoding="utf-8", errors="replace")
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            stdout, stderr = proc.communicate(timeout=DRAIN_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            stdout = stderr = None
            proc.stdout.close()
            proc.stderr.close()
        with _PRINT_LOCK:
            print(f"FAIL: {rel_test} (timed out after {_timeout_label(timeout)}s)")
            sys.stdout.write(_decode_captured(stdout))
            sys.stderr.write(_decode_captured(stderr))
            if stdout is None and stderr is None:
                # Known trade-off: only the direct child was killed above, so
                # a descendant that inherited the pipe survives as an orphan
                # until it exits on its own. Killing the whole process group
                # (start_new_session=True) would close that, at the cost of
                # changing signal semantics for every well-behaved suite.
                print("(output unavailable: a descendant process still held the "
                      "pipe after the suite was killed)")
            sys.stdout.flush()
            sys.stderr.flush()
        return 1
    tail = (stdout.strip().splitlines() or ["(no output)"])[-1]
    with _PRINT_LOCK:
        if proc.returncode == 0:
            print(f"PASS: {rel_test} -- {tail}", flush=True)
            return 0
        print(f"FAIL: {rel_test} (exit {proc.returncode})")
        sys.stdout.write(stdout)
        sys.stderr.write(stderr)
        sys.stdout.flush()
        sys.stderr.flush()
    return 1


def run_suites(timeout=None, changed=None, part=None):
    """Run each hooks/test-*.py against its subject. Returns (failure count, suite count).

    With `changed` (a list of paths), only the suites it can affect run.
    With `part`, a (K, N) pair, only the Kth of N shares of the suites runs.
    """
    global _SELECTED
    _SELECTED = None
    if timeout is None:
        timeout = suite_timeout_s()
    workers = jobs()
    failures = 0
    tests = sorted(glob.glob(os.path.join(HOOKS, "test-*.py")))
    runnable = []
    for test_path in tests:
        # A subject may be a .py or a .sh hook (inject-local-time.sh, #1080);
        # try the test's own extension first, then the shell spelling.
        stem = os.path.basename(test_path)[len("test-"):-len(".py")]
        candidates = [os.path.join(HOOKS, stem + ext) for ext in (".py", ".sh")]
        present = [c for c in candidates if os.path.isfile(c)]
        if len(present) > 1:
            # Two subjects for one suite is ambiguous; picking one silently
            # would test the wrong file with no signal (fail-fast).
            print(f"FAIL: {os.path.relpath(test_path, ROOT)} has two subjects: "
                  + ", ".join(os.path.relpath(c, ROOT) for c in present))
            failures += 1
            continue
        if not present:
            print(f"FAIL: {os.path.relpath(test_path, ROOT)} has no subject at "
                  + " or ".join(os.path.relpath(c, ROOT) for c in candidates))
            failures += 1
            continue
        runnable.append((test_path, present[0]))
    if changed is not None:
        runnable = select_for_change(runnable, changed)
        _SELECTED = len(runnable)
    # Longest first by recorded time, so no long suite is left to run alone at
    # the end; the larger file first among suites with no record.
    took = hook_test_times.load()
    by_name = {os.path.basename(test): (test, subject) for test, subject in runnable}
    order = sorted(by_name, key=lambda name: (-took.get(name, 0), -os.path.getsize(by_name[name][0]), name))
    if part is not None:
        order = hook_test_times.deal(order, part[1], took)[part[0] - 1]
        _SELECTED = len(order)
        print(f"SHARE {part[0]} of {part[1]}: {len(order)} of {len(tests)} hook suites", flush=True)
    runnable = [by_name[name] for name in order]
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_one_suite, t, subj, timeout) for t, subj in runnable]
        failures += sum(f.result() for f in futures)
    return failures, len(tests)


_SELECTED = None  # suites kept by `changed` or `part`; None when every suite ran


def select_for_change(runnable, changed):
    """The suites whose inputs (scripts/lib/changed_selection.py) hold a changed path."""
    spec = importlib.util.spec_from_file_location(
        "changed_selection", os.path.join(ROOT, "scripts", "lib", "changed_selection.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    selector = module.Selector(Path(ROOT))
    kept = [(t, subj) for t, subj in runnable
            if selector.needed([Path(p).relative_to(ROOT).as_posix() for p in (t, subj)], changed)]
    print(f"SELECTED: {len(kept)} of {len(runnable)} hook suites read one of the "
          f"{len(changed)} changed file(s) (RLV_CHANGED_FILES); CI runs all of them", flush=True)
    return kept


def changed_from_env():
    """The paths listed in the file RLV_CHANGED_FILES names (ai-config#5087), or None.

    Only main() reads it, so tests that drive run_suites() never inherit it.
    An empty list is refused: it would select no suite and pass vacuously.
    """
    listing = os.environ.get("RLV_CHANGED_FILES")
    if not listing:
        return None
    with open(listing, encoding="utf-8") as fh:
        lines = [ln.strip() for ln in fh if ln.strip()]
    try:
        # Repo-relative POSIX paths, whatever the producer wrote (./x, an absolute path).
        changed = [Path(os.path.relpath(os.path.join(ROOT, ln), ROOT)).as_posix() for ln in lines]
    except ValueError:  # an absolute path on another Windows drive
        raise SystemExit(f"error: RLV_CHANGED_FILES lists a path outside the repo ({listing})")
    if not changed or any(c in (".", "..") or c.startswith("../") for c in changed):
        raise SystemExit(f"error: RLV_CHANGED_FILES lists nothing, or a path outside the repo ({listing})")
    return changed


def check_coverage():
    """Confirm every hook has a test, allowing only KNOWN_UNTESTED. Returns
    (failure count, tested count, total count)."""
    failures = 0
    subs = subjects()
    tested = 0
    for name in subs:
        has_test = os.path.isfile(os.path.join(HOOKS, test_for(name)))
        if has_test:
            tested += 1
        elif name in KNOWN_UNTESTED:
            print(f"NOTE: {name} has no test (known debt; track it in an issue)")
        else:
            print(f"FAIL: hooks/{name} has no test ({test_for(name)}); "
                  "add one or add it to KNOWN_UNTESTED with a tracking issue")
            failures += 1
    # A name in KNOWN_UNTESTED that has since gained a test should be removed
    # from the list, so the debt cannot silently linger as satisfied.
    for name in sorted(KNOWN_UNTESTED):
        if os.path.isfile(os.path.join(HOOKS, test_for(name))):
            print(f"FAIL: {name} now has a test; drop it from KNOWN_UNTESTED")
            failures += 1
        elif name not in subs:
            # A deleted or renamed hook left behind in the allowlist would
            # otherwise pass both loops while inflating the known-debt count.
            print(f"FAIL: {name} is in KNOWN_UNTESTED but is not a hook in hooks/; drop it")
            failures += 1
    return failures, tested, len(subs)


GIT_LOCATION_VARS = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE", "GIT_PREFIX",
)


def checkout_state(root):
    """HEAD, branch, index and branch/tag refs of the checkout at root, or
    None when root is not a git checkout (a tarball install).

    The stash and the work tree are left out: both change under concurrent
    work by another session in the same repository, which is not a defect
    of the suites."""
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}

    def git(*args):
        return subprocess.run(["git", "-C", root, *args], capture_output=True,
                              text=True, env=env)

    head = git("rev-parse", "HEAD")
    if head.returncode != 0:
        return None
    return {
        "HEAD": head.stdout.strip(),
        "branch": git("symbolic-ref", "-q", "HEAD").stdout.strip(),
        "index": git("ls-files", "-s").stdout,
        "refs": git("for-each-ref", "--format=%(refname) %(objectname)",
                    "refs/heads", "refs/tags").stdout,
    }


def checkout_changes(before, after):
    """The names of the checkout_state fields that differ."""
    if before is None or after is None:
        return [] if before == after else ["HEAD"]
    return [k for k in before if before[k] != after.get(k)]


def main() -> int:
    # A suite may print a character a Windows console page lacks; its verdict
    # must not end as this runner's own UnicodeEncodeError (ai-config#5704).
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    before = checkout_state(ROOT)
    suite_failures, n_suites = run_suites(changed=changed_from_env(), part=shard())
    if n_suites == 0:
        print("no hooks/test-*.py found -- nothing to run")
        return 1
    # A test must never write to the repository it is run from
    # (ai-config#6556): a suite once committed the caller's dirty tree.
    changed = checkout_changes(before, checkout_state(ROOT))
    if changed:
        print(f"FAIL: the hook suites changed this checkout's {', '.join(changed)}; "
              "a suite ran git against the caller's repository instead of its "
              "fixture, or another session worked in this checkout meanwhile "
              "(check `git reflog`)")
    cov_failures, tested, total = check_coverage()

    if _SELECTED is None:
        tally = f"{n_suites - suite_failures}/{n_suites} hook test suites passed"
    else:
        tally = f"{_SELECTED} of {n_suites} hook test suites selected, {suite_failures} failed"
    print(f"\n{tally}; "
          f"{tested}/{total} hooks have a test "
          f"({len(KNOWN_UNTESTED)} known untested)")
    return 1 if (suite_failures or cov_failures or changed) else 0


if __name__ == "__main__":
    sys.exit(main())

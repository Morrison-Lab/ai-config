#!/usr/bin/env python3
"""Tests for scripts/lib/sibling.py (ai-config#2018).

The first section pins `load_sibling` itself. The second loads each hook
that uses it in a fresh process and checks that the sibling it names really
loads, so a migration that broke the path would show here rather than as a
hook that quietly runs without its sibling. The third copies each hook to
fresh trees. With scripts/lib present and the siblings missing, the hook
must bind None for each and name each on stderr. With the siblings present
and scripts/lib empty, a hook declared in GUARDED must still import and name
the missing loader, and any other hook must fail to import.

Run:  python3 scripts/test_sibling.py
"""
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))

from sibling import load_sibling  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok    {label}")
    else:
        print(f"  FAIL  {label}: got {got!r}, want {want!r}")
        failures.append(label)


tmp = tempfile.mkdtemp()
try:
    real = os.path.join(tmp, "real")
    os.mkdir(real)
    hook = os.path.join(real, "my-hook.py")
    with open(hook, "w", encoding="utf-8") as fh:
        fh.write("")
    with open(os.path.join(real, "good-sibling.py"), "w", encoding="utf-8") as fh:
        fh.write("VALUE = 7\n")
    with open(os.path.join(real, "bad-sibling.py"), "w", encoding="utf-8") as fh:
        fh.write("raise RuntimeError('boom')\n")

    mod = load_sibling(hook, "good-sibling.py")
    check("loads a hyphenated sibling", getattr(mod, "VALUE", None), 7)
    check("derives an identifier key", mod.__name__, "_sibling_good_sibling")
    check("uses a given key", load_sibling(hook, "good-sibling.py", "k").__name__, "k")
    for name, why in (("nope.py", "No such file"), ("bad-sibling.py", "boom")):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            got = load_sibling(hook, name)
        check(f"{name} is None, and stderr says why",
              (got, f"my-hook.py: cannot load sibling {name}" in err.getvalue(),
               why in err.getvalue()), (None, True, True))
    # A name without .py gets no spec from importlib: ImportError, not
    # an AttributeError on the missing spec.
    for name, exc in (("nope.py", FileNotFoundError), ("bad-sibling.py", RuntimeError),
                      ("notes.txt", ImportError)):
        try:
            load_sibling(hook, name, required=True)
            got = None
        except Exception as e:  # noqa: BLE001 -- the type is what is checked
            got = type(e)
        check(f"required=True raises for {name}", got, exc)

    # A hook symlinked into another directory still finds its real siblings.
    # Windows without Developer Mode or elevation cannot make symlinks: skip
    # there, so the hook probes below still run. Anywhere else, fail.
    linked = os.path.join(tmp, "linked")
    os.mkdir(linked)
    try:
        os.symlink(hook, os.path.join(linked, "my-hook.py"))
    except OSError as e:
        if os.name != "nt":
            raise
        print(f"  skip  symlinked hook: cannot make a symlink here ({e})")
    else:
        mod = load_sibling(os.path.join(linked, "my-hook.py"), "good-sibling.py")
        check("resolves a symlinked hook to its real directory",
              getattr(mod, "VALUE", None), 7)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# Each migrated hook and the attribute it binds to each sibling, which the
# probe reads, in a fresh `python3 -I` process: the hook must find the
# loader through its own sys.path setup, not through this test's.
HOOKS = os.path.join(os.path.dirname(HERE), "hooks")
USERS = (
    ("no-empty-promise.py", {"_ums": "remind-ums-after-error.py"}),
    ("no-mistake-without-a-hook.py", {"_ums": "remind-ums-after-error.py"}),
    ("remind-learn-from-review.py", {"_ums": "remind-ums-after-error.py"}),
    ("no-user-correction-without-mechanism.py", {
        "_corr": "remind-encode-user-correction.py", "_mist": "no-mistake-without-a-hook.py"}),
    ("remind-ums-on-scrutiny.py", {"_ums": "remind-ums-after-error.py"}),
    ("no-unread-issue-claim.py", {"_claim": "warn-claim-without-comments-read.py"}),
    ("flag-idea-without-issue.py", {"_unfiled": "no-unfiled-finding.py"}),
    ("flag-unfiled-issue.py", {"_unfiled": "no-unfiled-finding.py"}),
    ("flag-cop-out-offer.py", {
        "_idea": "flag-idea-without-issue.py", "_unfiled": "no-unfiled-finding.py"}),
    ("flag-blocker-without-retry.py", {
        "_copout": "flag-cop-out-offer.py", "_retry": "remind-retry-before-declaring-blocked.py"}),
    ("warn-title-only-issue-edit.py", {
        "_stale": "warn-stale-issue-edit.py"}),
    ("flag-uncounted-comment-claims.py", {
        "_premises": "remind-brief-premises.py", "_rebuttal": "flag-uncited-rebuttal.py"}),
    ("flag-unmeasured-digest.py", {
        "_stamp": "flag-unmeasured-timestamp.py", "_rebuttal": "flag-uncited-rebuttal.py"}),
    ("flag-unmeasured-timestamp.py", {
        "_clock": "no-unmeasured-clock-claim.py", "_rebuttal": "flag-uncited-rebuttal.py",
        "_disclosure": "require-agent-disclosure.py", "_stale": "warn-stale-issue-edit.py"}),
    ("flag-unread-commit-citation.py", {
        "_ts": "flag-unmeasured-timestamp.py", "_clock": "no-unmeasured-clock-claim.py"}),
    ("warn-claim-without-comments-read.py", {
        "_dupe": "warn-pr-create-without-dupe-check.py", "_rebuttal": "flag-uncited-rebuttal.py"}),
    ("warn-unmeasured-capability-claim.py", {
        "_disclosure": "require-agent-disclosure.py", "_rebuttal": "flag-uncited-rebuttal.py"}),
    ("block-redo-denied-write-via-other-tool.py", {
        "_REMIND": "remind-retry-before-declaring-blocked.py",
        "_MERGE": "block-merge-without-clean-checker.py"}),
    ("no-redundant-push-pr-authorization.py", {"_offer": "no-offer-to-file.py"}),
    ("flag-self-authored-verdict-echo.py", {
        "_rebuttal": "flag-uncited-rebuttal.py", "_disclosure": "require-agent-disclosure.py",
        "_clean_claim": "flag-clean-claim-over-findings.py"}),
    ("flag-conflict-with-base.py", {"_SIBLING": "no-push-without-self-review.py"}),
    ("no-commit-with-conflict-markers.py", {"_SIB": "flag-commit-a-sweeps-submodule.py"}),
    ("no-push-with-failing-notes-checks.py", {"_SIBLING": "no-push-without-self-review.py"}),
    ("no-push-with-prepush-hook-off.py", {"_SIBLING": "no-push-without-self-review.py"}),
    ("no-push-with-uncommitted-branch-files.py", {"_SIBLING": "no-push-without-self-review.py"}),
    ("no-second-branch-for-open-pr.py", {"_SIBLING": "no-push-without-self-review.py"}),
    ("warn-branch-near-size-cap.py", {"_SIZE": "no-oversized-pr-push.py"}),
    ("warn-new-line-breaks-on-push.py", {"_SIBLING": "no-push-without-self-review.py"}),
    ("warn-new-line-breaks-on-edit.py", {"_PUSH_HOOK": "warn-new-line-breaks-on-push.py"}),
    ("flag-clean-claim-over-findings.py", {
        "_hrp": "no-handrolled-verdict-parse.py", "_rums": "remind-ums-on-scrutiny.py",
        "_nsp": "no-stale-pr-status.py"}),
    ("no-incomplete-check-enumeration.py", {"_nsp": "no-stale-pr-status.py"}),
    ("block-merge-without-clean-checker.py", {"_SIB_WMWFC": "warn-merge-without-fully-clean.py"}),
    ("no-ums-deferral-in-stopping-point.py", {"_PARK": "no-park-on-tracked-blocker.py"}),
)
PROBE = ("import importlib.util as u, sys; "
         "s = u.spec_from_file_location('h', sys.argv[1]); "
         "m = u.module_from_spec(s); s.loader.exec_module(m); "
         "print(m.load_sibling is None, "
         "*(getattr(m, a) is None for a in sys.argv[2:]))")


def probe(hook_path, attrs):
    return subprocess.run([sys.executable, "-I", "-c", PROBE, hook_path, *attrs],
                          capture_output=True, text=True, timeout=30)


for hook_name, sibs in USERS:
    proc = probe(os.path.join(HOOKS, hook_name), sibs)
    want = " ".join(["False"] * (1 + len(sibs)))
    check(f"{hook_name} loads {', '.join(sibs.values())}",
          (proc.returncode, proc.stdout.strip(), proc.stderr), (0, want, ""))


def probe_copy(hook_name, sibs, with_lib, with_sibs):
    """Probe a copy of the hook in a fresh tree, with or without scripts/lib
    and the hook's siblings."""
    bare = tempfile.mkdtemp()
    try:
        hooks_dir = os.path.join(bare, "hooks")
        lib_dir = os.path.join(bare, "scripts", "lib")
        os.makedirs(hooks_dir)
        if with_lib:
            shutil.copytree(os.path.join(HERE, "lib"), lib_dir,
                            ignore=shutil.ignore_patterns("__pycache__"))
        else:
            os.makedirs(lib_dir)
        for name in (hook_name, *(sibs.values() if with_sibs else ())):
            shutil.copy(os.path.join(HOOKS, name), hooks_dir)
        return probe(os.path.join(hooks_dir, hook_name), sibs)
    finally:
        shutil.rmtree(bare, ignore_errors=True)


# The hooks that must import the loader in a try and survive a broken
# install. Declared here, not read from the hooks, so deleting a guard fails;
# GUARD_RE only cross-checks that each hook's source matches the declaration.
GUARDED = {
    "no-empty-promise.py", "no-mistake-without-a-hook.py", "remind-learn-from-review.py",
    "no-user-correction-without-mechanism.py", "remind-ums-on-scrutiny.py",
    "no-unread-issue-claim.py", "flag-uncounted-comment-claims.py", "flag-unmeasured-digest.py",
    "flag-unmeasured-timestamp.py", "flag-unread-commit-citation.py",
    "warn-claim-without-comments-read.py", "warn-unmeasured-capability-claim.py",
    "block-redo-denied-write-via-other-tool.py", "no-redundant-push-pr-authorization.py",
    "flag-self-authored-verdict-echo.py", "flag-conflict-with-base.py",
    "no-commit-with-conflict-markers.py", "no-push-with-failing-notes-checks.py",
    "no-push-with-prepush-hook-off.py", "no-push-with-uncommitted-branch-files.py",
    "no-second-branch-for-open-pr.py",
    "warn-new-line-breaks-on-push.py", "warn-new-line-breaks-on-edit.py",
    "flag-unattributable-reviewer-request.py", "no-push-without-self-review.py",
    "warn-merge-without-cross-harness-review.py", "no-mwc-ask-for-infra-pr.py",
    "no-announced-work-in-post-message.py", "no-interpreter-heredoc.py",
    "require-ums-before-resolve.py", "block-merge-without-clean-checker.py",
    "no-ums-deferral-in-stopping-point.py", "no-underived-required-check.py",
    "no-unshipped-commit.py",
}
# Deny hooks that stop gating when a sibling is missing, and must say so.
NOT_GATING = {"block-redo-denied-write-via-other-tool.py", "no-commit-with-conflict-markers.py",
              "no-push-with-failing-notes-checks.py", "no-push-with-prepush-hook-off.py",
              "no-push-with-uncommitted-branch-files.py", "no-second-branch-for-open-pr.py"}
GUARD_RE = re.compile(r"^try:\n    from sibling import load_sibling\n", re.M)
for hook_name, sibs in USERS:
    # Siblings missing, loader present: each sibling attribute is None, and
    # the loader names each missing sibling on stderr.
    proc = probe_copy(hook_name, sibs, with_lib=True, with_sibs=False)
    want = " ".join(["False"] + ["True"] * len(sibs))
    check(f"missing siblings: {hook_name} imports and binds None",
          (proc.returncode, proc.stdout.strip()), (0, want))
    check(f"missing siblings: {hook_name} names each one on stderr",
          [f"cannot load sibling {s}" in proc.stderr for s in sibs.values()],
          [True] * len(sibs))
    if hook_name in NOT_GATING:
        check(f"missing siblings: deny hook {hook_name} says it is not gating",
              "not gating" in proc.stderr, True)

    # A broken install whose scripts/lib is empty, siblings present. A hook
    # that imports the loader in a try still imports, loads no sibling, and
    # names the missing loader. A hook that imports it bare (with the other
    # scripts/lib modules it already needs) fails to import.
    guarded = hook_name in GUARDED
    with open(os.path.join(HOOKS, hook_name), encoding="utf-8") as fh:
        check(f"{hook_name} source {'guards' if guarded else 'does not guard'} the import",
              bool(GUARD_RE.search(fh.read())), guarded)
    proc = probe_copy(hook_name, sibs, with_lib=False, with_sibs=True)
    if guarded:
        want = " ".join(["True"] * (1 + len(sibs)))
        check(f"broken install: {hook_name} imports, and binds None for each sibling",
              (proc.returncode, proc.stdout.strip()), (0, want))
        check(f"broken install: {hook_name} names the missing loader on stderr",
              "scripts/lib/sibling.py" in proc.stderr, True)
    else:
        check(f"broken install: unguarded {hook_name} fails to import",
              (proc.returncode != 0, "ModuleNotFoundError" in proc.stderr), (True, True))

# Hooks whose loader runs on demand with required=True: it returns the module
# or raises, and each caller already handles the raise. The probe calls the
# loader and prints the module's name or the exception's type.
REQUIRED = (
    ("flag-tool-gap-handling.py", "_sibling", "flag-cop-out-offer.py"),
    ("flag-unattributable-reviewer-request.py", "_load_sibling", "no-unreviewed-pr.py"),
    ("no-push-without-self-review.py", "_load_sibling", "no-unreviewed-pr.py"),
    ("warn-merge-without-cross-harness-review.py", "_sibling",
     "warn-merge-without-fully-clean.py"),
    ("no-mwc-ask-for-infra-pr.py", "load_merge_hook", "no-unauthorized-merge.py"),
    ("no-announced-work-in-post-message.py", "_load_stop_hook",
     "no-announced-start-without-starting.py"),
    ("no-interpreter-heredoc.py", "_load_heredoc_parser", "warn-heredoc-doubled-backslash.py"),
    ("require-ums-before-resolve.py", "_load_ums_hook", "remind-ums-after-error.py"),
    ("no-underived-required-check.py", "_load_gh_repo_flag_hook", "require-gh-repo-flag.py"),
)
# Hooks that load a sibling lazily, fail-open: the loader returns the module,
# or None after naming the cause on stderr.
LAZY = (
    ("no-unshipped-commit.py", "_load_review_guard", "no-push-without-self-review.py"),
)
CALL_PROBE = ("import importlib.util as u, sys; "
              "s = u.spec_from_file_location('h', sys.argv[1]); "
              "m = u.module_from_spec(s); s.loader.exec_module(m)\n"
              "try:\n"
              "    print(type(getattr(m, sys.argv[2])()).__name__)\n"
              "except Exception as e:\n"
              "    print(type(e).__name__)")


def call_probe(hooks_dir, hook_name, fn):
    return subprocess.run([sys.executable, "-I", "-c", CALL_PROBE,
                           os.path.join(hooks_dir, hook_name), fn],
                          capture_output=True, text=True, timeout=60)


def required_copy(hook_name, fn, sib, with_lib, with_sib):
    bare = tempfile.mkdtemp()
    try:
        hooks_dir = os.path.join(bare, "hooks")
        os.makedirs(hooks_dir)
        if with_lib:
            shutil.copytree(os.path.join(HERE, "lib"), os.path.join(bare, "scripts", "lib"),
                            ignore=shutil.ignore_patterns("__pycache__"))
        else:
            os.makedirs(os.path.join(bare, "scripts", "lib"))
        for name in (hook_name, *((sib,) if with_sib else ())):
            shutil.copy(os.path.join(HOOKS, name), hooks_dir)
        return call_probe(hooks_dir, hook_name, fn)
    finally:
        shutil.rmtree(bare, ignore_errors=True)


check("every GUARDED hook is in USERS, REQUIRED or LAZY",
      sorted(GUARDED - {h for h, _ in USERS} - {h for h, _, _ in REQUIRED + LAZY}), [])
for hook_name, fn, sib in LAZY:
    proc = call_probe(HOOKS, hook_name, fn)
    check(f"{hook_name} {fn}() loads {sib}", (proc.returncode, proc.stdout.strip()),
          (0, "module"))
    proc = required_copy(hook_name, fn, sib, with_lib=True, with_sib=False)
    check(f"missing sibling: {hook_name} {fn}() returns None and names it",
          (proc.returncode, proc.stdout.strip(), f"cannot load sibling {sib}" in proc.stderr),
          (0, "NoneType", True))
    proc = required_copy(hook_name, fn, sib, with_lib=False, with_sib=True)
    check(f"broken install: {hook_name} {fn}() returns None and names the loader",
          (proc.returncode, proc.stdout.strip(), "scripts/lib/sibling.py" in proc.stderr),
          (0, "NoneType", True))
    with open(os.path.join(HOOKS, hook_name), encoding="utf-8") as fh:
        check(f"{hook_name} source guards the import", bool(GUARD_RE.search(fh.read())), True)
for hook_name, fn, sib in REQUIRED:
    proc = call_probe(HOOKS, hook_name, fn)
    check(f"{hook_name} {fn}() loads {sib}", (proc.returncode, proc.stdout.strip()),
          (0, "module"))
    proc = required_copy(hook_name, fn, sib, with_lib=True, with_sib=False)
    check(f"missing sibling: {hook_name} {fn}() raises", (proc.returncode, proc.stdout.strip()),
          (0, "FileNotFoundError"))
    proc = required_copy(hook_name, fn, sib, with_lib=False, with_sib=True)
    if hook_name in GUARDED:
        check(f"broken install: {hook_name} imports, and {fn}() raises ImportError",
              (proc.returncode, proc.stdout.strip()), (0, "ImportError"))
    else:
        check(f"broken install: unguarded {hook_name} fails to import",
              (proc.returncode != 0, "ModuleNotFoundError" in proc.stderr), (True, True))
    with open(os.path.join(HOOKS, hook_name), encoding="utf-8") as fh:
        check(f"{hook_name} source {'guards' if hook_name in GUARDED else 'does not guard'}"
              " the import", bool(GUARD_RE.search(fh.read())), hook_name in GUARDED)

if failures:
    print(f"\n{len(failures)} failure(s)")
    sys.exit(1)
print("\nall tests passed")

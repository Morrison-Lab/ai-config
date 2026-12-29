#!/usr/bin/env python3
"""Test the flag-conflict-with-base guard.

Tests that a `git push` whose branch conflicts with the repository's default
branch surfaces a PreToolUse warning naming the conflicting paths and the
reversion risk, while clean branches, pushes of the base branch itself,
branches merely behind the base, and non-push commands stay silent.

Three properties get their own fixtures because a plausible implementation
gets each one wrong silently:

  * the base branch is resolved FROM THE REPOSITORY (`REPO_TRUNK`, whose
    default branch is `trunk`), not assumed to be `main`;
  * reading the remote is load-bearing (`REPO_STALE`, where the conflicting commit
    exists on the remote but not yet in the clone's remote-tracking ref) --
    without it the check compares against the base as cloned and reports
    clean, which is a detector that never ran;
  * a branch merely BEHIND the base is staleness, not divergence
    (`REPO_BEHIND`), and must stay silent or the guard fires on every branch.

Run: python3 hooks/test-flag-conflict-with-base.py hooks/flag-conflict-with-base.py
"""
import json
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import write_fake_exe  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(
    "hooks/flag-conflict-with-base.py")
ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))

ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}

TEMP_DIRS = []

# The sentence ucdavis/bcs#908 removed, and the bound it replaced it with.
# Using the real text keeps the fixture recognizable as the measured case.
OLD_LINE = "The truth is known exactly by construction.\n"
NEW_LINE = "The truth is computed by Monte Carlo to a bounded standard error.\n"
REFLOWED = "The truth is known exactly\nby construction.\n"


def _git(d, *args):
    return subprocess.run(["git", "-C", d, *args], capture_output=True,
                          text=True, env=ENV, check=True).stdout.strip()


def _write(d, name, text):
    with open(os.path.join(d, name), "w", encoding="utf-8") as handle:
        handle.write(text)


def _origin(default_branch="main"):
    """A throwaway upstream repository with one commit on `default_branch`."""
    d = tempfile.mkdtemp(prefix="base-conflict-origin-")
    TEMP_DIRS.append(d)
    _git(d, "init", "-q", "-b", default_branch)
    _write(d, "simulation.qmd", OLD_LINE)
    _write(d, "other.qmd", "Untouched.\n")
    _git(d, "add", "-A")
    _git(d, "commit", "-qm", "base")
    return d


def _clone(origin, branch="main"):
    """A working clone pinned to `branch`.

    The branch is passed explicitly rather than inherited from the origin's
    HEAD: a fixture that inherits it silently follows whatever
    `init.defaultBranch` the host is configured with, so the same test reads
    a different branch on two machines.
    """
    d = tempfile.mkdtemp(prefix="base-conflict-work-")
    TEMP_DIRS.append(d)
    subprocess.run(["git", "clone", "-q", "-b", branch, origin, d],
                   capture_output=True, text=True, env=ENV, check=True)
    return d


def _advance_origin(origin):
    """The sibling PR merging: the base replaces the sentence."""
    _write(origin, "simulation.qmd", NEW_LINE)
    _git(origin, "commit", "-qam", "sibling PR: replace the claim")


def build(default_branch="main", branch="feat/estimand", conflict=True,
          fetch_into_clone=True, stay_on_base=False, branch_commits=True):
    """An (origin, clone) pair in one of the fixture shapes."""
    origin = _origin(default_branch)
    work = _clone(origin, default_branch)
    _advance_origin(origin)
    if fetch_into_clone:
        _git(work, "fetch", "-q", "origin", default_branch)
    if not stay_on_base:
        _git(work, "checkout", "-q", "-b", branch)
    if branch_commits:
        if conflict:
            # The reflow of the very sentence the base just replaced.
            _write(work, "simulation.qmd", REFLOWED)
        else:
            _write(work, "other.qmd", "Edited somewhere else entirely.\n")
        _git(work, "commit", "-qam", "branch work")
    return work


def build_upstream_remote():
    """A conflicting clone whose real remote is `upstream`, not `origin`.

    `origin` is deliberately left pointing at an EMPTY repository carrying no
    base branch at all. A guard that hard-codes `origin` therefore finds no
    base and skips silently, so this fixture separates "resolved the right
    remote" from "warned for any reason".
    """
    work = build()
    empty = tempfile.mkdtemp(prefix="base-conflict-empty-")
    TEMP_DIRS.append(empty)
    _git(empty, "init", "-q", "--bare", "-b", "main")
    _git(work, "remote", "rename", "origin", "upstream")
    _git(work, "remote", "add", "origin", empty)
    _git(work, "fetch", "-q", "upstream", "main")
    return work


# Conflicting branch, remote-tracking ref already current: the plain case.
REPO_CONFLICT = build()
# Same, but the default branch is named `trunk`.
REPO_TRUNK = build(default_branch="trunk")
# Conflicting branch whose clone has NOT fetched the sibling's merge. Only the
# hook's own read of the remote can see the conflict here.
REPO_STALE = build(fetch_into_clone=False)
# Branch edits a different file: merges cleanly.
REPO_CLEAN = build(conflict=False)
# HEAD is the base branch itself.
REPO_ON_BASE = build(stay_on_base=True)
# Branch has no commits of its own: behind the base, not diverged.
REPO_BEHIND = build(branch_commits=False)
# Conflicting branch pushed to `upstream`; `origin` exists but is empty.
REPO_UPSTREAM = build_upstream_remote()

# The hook's read leaves the new base commit in the clone's object store and
# moves no ref, so `REPO_STALE` stays stale however often it runs.


def build_many_refs():
    """A clone on a CLEAN branch that also holds a conflicting branch, a tag
    on it, and a conflicting local `main`-tracking detached commit."""
    work = build()
    _git(work, "tag", "v1")
    _git(work, "checkout", "-q", "-b", "feat/clean", "origin/main")
    _write(work, "other.qmd", "Edited somewhere else entirely.\n")
    _git(work, "commit", "-qam", "clean work")
    return work


# HEAD merges cleanly; `feat/estimand` in the same clone does not.
REPO_MANY = build_many_refs()


def run_hook(command, cwd, hook_path=HOOK, extra_env=None):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    env = {**ENV, **(extra_env or {})}
    proc = subprocess.run([sys.executable, hook_path],
                          input=json.dumps(payload), capture_output=True,
                          text=True, cwd=cwd, env=env)
    if proc.returncode != 0:
        sys.exit(f"FATAL: hook exited {proc.returncode} on {command!r}\n"
                 f"{proc.stderr.strip()}")
    if not proc.stdout.strip():
        return "silent", None
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        sys.exit(f"FATAL: hook emitted non-JSON on stdout ({exc}): "
                 f"{proc.stdout!r}")
    hso = out.get("hookSpecificOutput") or {}
    if "permissionDecision" in hso:
        sys.exit("FATAL: hook emitted permissionDecision="
                 f"{hso['permissionDecision']!r}; this guard must only warn")
    return ("WARN" if hso.get("additionalContext") else "silent"), out


# (id, command, cwd, extra_env, description)
SHOULD_WARN = [
    ("W1", "git push origin feat/estimand", REPO_CONFLICT, None,
     "branch conflicting with the base warns"),
    ("W2", f"git -C {REPO_CONFLICT} push origin feat/estimand", ROOT, None,
     "the push's own -C selects the repository"),
    ("W3", f"cd {REPO_CONFLICT} && git push", ROOT, None,
     "a cd followed by a bare push warns"),
    ("W4", "git push origin feat/estimand", REPO_TRUNK, None,
     "a repository whose default branch is `trunk` still warns"),
    ("W5", "git push origin feat/estimand", REPO_STALE, None,
     "the hook's own fetch surfaces a conflict the clone could not yet see"),
    ("W6", "git push upstream feat/estimand", REPO_UPSTREAM, None,
     "the base is resolved against the remote the push names, not `origin`"),
    # No positional here, deliberately. `git push --repo upstream
    # feat/estimand` would target a remote NAMED `feat/estimand`, because
    # git's manual gives the positional precedence over `--repo`; written
    # that way this case asserted the opposite of git's behaviour and passed
    # only because the parser had the same inversion.
    ("W7", "git push --repo upstream", REPO_UPSTREAM, None,
     "`--repo <remote>` names the remote when no positional one does"),
    ("W8", "git push origin feat/estimand", REPO_MANY, None,
     "the branch the push names is checked, not the clean one checked out"),
    ("W9", "git push origin feat/clean feat/estimand:renamed", REPO_MANY, None,
     "every refspec is checked, and `<src>:<dst>` by its source"),
    ("W10", 'git push -u origin "$BRANCH"', REPO_CONFLICT, None,
     "a variable cannot be expanded here, so HEAD is checked"),
    ("W11", 'git push origin "$(git branch --show-current)"', REPO_CONFLICT, None,
     "nor can a command substitution"),
    ("W12", "git push origin tag v1 feat/estimand", REPO_MANY, None,
     "a branch after a `tag <name>` pair is still checked"),
]

SHOULD_STAY_SILENT = [
    ("S1", "git push origin feat/estimand", REPO_CLEAN, None,
     "a branch that merges cleanly with the base stays silent"),
    ("S2", "git push origin main", REPO_ON_BASE, None,
     "pushing the base branch itself stays silent"),
    ("S3", "git push origin feat/estimand", REPO_BEHIND, None,
     "a branch merely behind the base is staleness, not divergence"),
    ("S4", "git push --dry-run origin feat/estimand", REPO_CONFLICT, None,
     "a --dry-run push transfers nothing and stays silent"),
    ("S5", "git push --delete origin feat/estimand", REPO_CONFLICT, None,
     "a --delete push stays silent"),
    ("S6", "git status", REPO_CONFLICT, None,
     "a non-push git command stays silent"),
    ("S7", "echo 'git push origin main'", REPO_CONFLICT, None,
     "a command merely quoting a push stays silent"),
    # The negative control for W5, and the reason the fetch is not decoration:
    # with the fetch suppressed, the same repository and the same command
    # report clean. A guard without the fetch would look exactly like this on
    # every stale clone.
    ("S8", "git push origin feat/estimand", REPO_STALE,
     {"BASE_CONFLICT_NO_FETCH": "1"},
     "without the fetch, the stale clone reports clean (negative control)"),
    ("S9", "git push origin", REPO_MANY, None,
     "a clean HEAD stays silent though another branch conflicts"),
    ("S10", "git push origin v1", REPO_MANY, None,
     "a tag is not a branch headed for the base"),
    ("S11", "git push origin feat/estimand:main", REPO_MANY, None,
     "any branch pushed onto the base itself stays silent"),
    ("S12", "git push --all origin", REPO_CONFLICT, None,
     "`--all` names no one branch"),
    ("S13", "git push origin :feat/estimand", REPO_CONFLICT, None,
     "a deletion refspec sends nothing"),
    ("S14", "git push --tags origin", REPO_CONFLICT, None,
     "`--tags` alone sends no branch"),
    ("S15", 'git push origin "v$VERSION"', REPO_CONFLICT, None,
     "`v` and a variable is a version tag"),
    ("S16", 'git push origin "refs/tags/$TAG"', REPO_CONFLICT, None,
     "a tag whose name is a variable"),
    ("S17", 'git push origin "$SHA:refs/tags/v1"', REPO_CONFLICT, None,
     "a variable pushed to a tag"),
]

NON_COMMAND_PAYLOADS = [
    ({"tool_name": "Bash", "tool_input": None}, "null tool_input"),
    ({"tool_name": "Bash"}, "absent tool_input"),
    ({"tool_name": "Bash", "tool_input": {"command": 12345}},
     "command is not a string"),
    ({"tool_name": "Edit", "tool_input": {"file_path": "a.md"}},
     "non-Bash tool"),
]


# `push_remote` is hand-written argument parsing, and the scenario cases above
# can only reach it through a real repository, which is far too heavy to cover
# an option grammar. These drive it directly. Every entry is a command git
# itself accepts, paired with the remote git would target.
#
# Two shapes here are regressions, both found by review rather than by this
# suite: `-fo ci.skip` (a value-taking short option inside a CLUSTER) and
# `--recurse-submodules on-demand` (a REQUIRED-argument long option, which
# takes the space form even though the manual shows only `=`). Their mirror
# is `--force-with-lease origin main`, whose argument is OPTIONAL and so does
# NOT consume the next token -- listing it alongside the others resolved the
# remote as `main`.
PUSH_REMOTE_CASES = [
    (["git", "push", "upstream", "main"], "upstream", "plain positional remote"),
    (["git", "push", "origin", "main"], "origin", "the ordinary case"),
    (["git", "push", "--repo", "upstream"], "upstream", "--repo separated"),
    (["git", "push", "--repo=upstream"], "upstream", "--repo inline"),
    (["git", "push", "--repo=upstream", "origin", "main"], "origin",
     "a POSITIONAL beats --repo, per git's own manual"),
    (["git", "push", "--repo", "upstream", "origin", "main"], "origin",
     "and the separated form of it too"),
    (["git", "push", "-f", "upstream", "main"], "upstream", "a valueless short flag"),
    (["git", "push", "-o", "ci.skip", "upstream", "main"], "upstream",
     "-o takes the next token"),
    (["git", "push", "-oci.skip", "upstream", "main"], "upstream",
     "-o takes the rest of its own token"),
    (["git", "push", "-fo", "ci.skip", "upstream", "main"], "upstream",
     "-o ENDING a cluster still takes the next token"),
    (["git", "push", "--push-option=x", "upstream", "main"], "upstream",
     "the inline form of a value option"),
    (["git", "push", "--receive-pack", "/p/rp", "upstream", "main"], "upstream",
     "a separated long value option"),
    (["git", "push", "--recurse-submodules", "on-demand", "upstream", "main"],
     "upstream", "a REQUIRED-argument option takes the space form"),
    (["git", "push", "--recurse-submodules=on-demand", "upstream", "main"],
     "upstream", "and its inline form"),
    (["git", "push", "--force-with-lease", "origin", "main"], "origin",
     "an OPTIONAL-argument option does NOT take the next token"),
    (["git", "push", "--force-with-lease=origin/main", "origin", "main"], "origin",
     "nor its inline form"),
    (["git", "push", "--signed", "origin", "main"], "origin",
     "--signed's argument is optional too"),
    (["git", "push", "--all", "origin"], "origin", "a mode flag before the remote"),
    (["git", "push", "--dry-run", "upstream", "main"], "upstream",
     "--dry-run takes no value"),
    (["git", "push", "origin", "--delete", "branchname"], "origin",
     "a flag AFTER the remote"),
]


def _load_hook_module():
    """Import the hook under test by path, for the direct-call cases."""
    spec = importlib.util.spec_from_file_location("_fcwb_under_test", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_push_remote():
    module = _load_hook_module()
    wrong = 0
    print("push_remote (direct calls):")
    for argv, want, desc in PUSH_REMOTE_CASES:
        got = module.push_remote(argv, os.getcwd())
        ok = got == want
        wrong += not ok
        label = "ok   " if ok else "WRONG"
        print(f"  {label} {' '.join(argv[1:]):<52} -> {got:<10} {desc}")
    print(f"\n{len(PUSH_REMOTE_CASES) - wrong}/{len(PUSH_REMOTE_CASES)} "
          "push_remote cases correct\n")
    return wrong


def test_merge_tree_status():
    """Only an exit of 1 is a conflict; any other failure could not ask (ai-config#4192)."""
    module = _load_hook_module()
    wrong = 0
    for status, want in ((0, []), (1, ["(path not reported by git merge-tree)"]), (128, None), (129, None)):
        module._git = lambda *a, status=status, **k: (status, "")
        got = module.conflicting_paths(".", "origin/main")
        wrong += got != want
        print(f"  {'ok   ' if got == want else 'WRONG'} merge-tree exit {status} -> {got}")
    return wrong


LEASE_PUSH = "git push --force-with-lease origin HEAD:main"


def test_moves_no_ref():
    """A push the lease rejects is still rejected after the hook has run."""
    work = build(fetch_into_clone=False)
    head = os.path.join(work, ".git", "FETCH_HEAD")
    before = _git(work, "for-each-ref")
    state, _ = run_hook("git push origin feat/estimand", cwd=work)
    run_hook(LEASE_PUSH, cwd=work)
    push = subprocess.run(["git", "-C", work, *LEASE_PUSH.split()[1:]],
                          capture_output=True, text=True, encoding="utf-8",
                          env=ENV)
    checks = {
        "the hook read the remote and warned": state == "WARN",
        "no ref moved": _git(work, "for-each-ref") == before,
        "FETCH_HEAD was not written": not os.path.exists(head),
        "the lease still rejects the push":
            push.returncode != 0 and "stale info" in push.stderr,
    }
    print("\nleaves the clone alone:")
    for desc, ok in checks.items():
        print(f"  {'ok   ' if ok else 'WRONG'} {desc}")
    return sum(not ok for ok in checks.values())


def test_never_prompts():
    """No remote read stops at a terminal prompt, and one read serves several
    pushes. `git` is replaced on PATH by a script that records each call."""
    stale = build(fetch_into_clone=False)
    read = ["ls-remote", "fetch", "merge-tree"]
    shim = tempfile.mkdtemp(prefix="base-conflict-shim-")
    TEMP_DIRS.append(shim)
    log = os.path.join(shim, "log")
    # Python, not sh: Git Bash rewrites an argument such as `<sha>^{commit}`.
    write_fake_exe(shim, "git", f"""#!{sys.executable}
import os, subprocess, sys
if sys.argv[1] in ("ls-remote", "fetch", "merge-tree"):
    with open({log!r}, "a", encoding="utf-8") as handle:
        print(sys.argv[1], os.environ.get("GIT_TERMINAL_PROMPT", ""), os.environ.get("GIT_SSH_COMMAND", ""),
              sep="|", file=handle)
sys.exit(subprocess.run([{shutil.which("git")!r}, *sys.argv[1:]]).returncode)
""")
    env = {k: v for k, v in ENV.items() if k not in ("GIT_SSH", "GIT_SSH_COMMAND")}
    wrong = 0
    print("\nremote read:")
    once = "git push origin v1 feat/clean && git push origin feat/clean"
    twice = ["ls-remote", "merge-tree", "merge-tree"]
    for own, value, cmd, repo, calls, want in (
            ("GIT_SSH", "", "git push origin feat/estimand", stale, read,
             "ssh -o BatchMode=yes"),
            ("GIT_SSH", "/opt/my ssh/ssh", once, REPO_MANY, twice,
             "'/opt/my ssh/ssh' -o BatchMode=yes"),
            ("GIT_SSH_COMMAND", "ssh -i key", once, REPO_MANY, twice,
             "ssh -i key -o BatchMode=yes"),
            ("GIT_SSH_COMMAND", "plink -batch", once, REPO_MANY, twice,
             "plink -batch")):
        extra = {"PATH": shim + os.pathsep + env["PATH"],
                 "GIT_SSH": "", "GIT_SSH_COMMAND": "", own: value}
        run_hook(cmd, cwd=repo, extra_env=extra)
        with open(log, encoding="utf-8") as handle:
            got = handle.read().splitlines()
        os.unlink(log)
        ok = got == [f"{call}|0|{want}" for call in calls]
        wrong += not ok
        print(f"  {'ok   ' if ok else 'WRONG'} {own}={value!r}: {got}")
    return wrong


def test_budget():
    """Once the shared budget is spent, no further git call starts."""
    module = _load_hook_module()
    module._deadline = module.time.monotonic() - 1
    ok = module._git(["--version"]) is None
    module._deadline = None
    ok = ok and module._git(["--version"])[0] == 0
    module.evaluate(f"git -C {REPO_CONFLICT} push origin feat/estimand")
    ok = ok and module._deadline is not None
    with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as handle:
        entries = [h for groups in json.load(handle)["hooks"].values()
                   for group in groups for h in group["hooks"]
                   if h.get("script") == os.path.basename(HOOK)]
    ok = ok and all(h["timeout"] > module.BUDGET_SECONDS for h in entries)
    print(f"\n{'ok   ' if ok else 'WRONG'} the time budget stops git calls, below the hook's timeout")
    return not ok


def test_advice_and_bytes():
    """The advice names the branch to switch to only when another is checked
    out, and output that is not UTF-8 is still read."""
    module = _load_hook_module()
    notes = [module.evaluate(f"git -C {repo} push origin feat/estimand")[0]
             for repo in (REPO_MANY, REPO_CONFLICT)]
    blob = subprocess.run(["git", "-C", REPO_MANY, "hash-object", "-w", "--stdin"],
                          input=b"caf\xe9", capture_output=True, check=True,
                          env=ENV).stdout.decode("ascii").strip()
    guessed = module.evaluate(f'git -C {REPO_CONFLICT} push origin "$REF"')[0]
    ok = (["git switch feat/estimand" in note for note in notes] == [True, False]
          and ["cannot expand" in note for note in (*notes, guessed)]
          == [False, False, True]
          and module._git(["cat-file", "blob", blob], cwd=REPO_MANY)[1] == "caf\ufffd")
    print(f"{'ok   ' if ok else 'WRONG'} advice names the pushed branch; non-UTF-8 output is read")
    return not ok


def test_main():
    wrong = 0
    print("should WARN:")
    for case_id, command, cwd, extra_env, desc in SHOULD_WARN:
        got, out = run_hook(command, cwd=cwd, extra_env=extra_env)
        is_ok = got == "WARN"
        if is_ok and out:
            ctx = out["hookSpecificOutput"].get("additionalContext", "")
            # The finding must name the conflicting path and the risk, or the
            # reader gets a merge chore rather than a reversion warning.
            if "simulation.qmd" not in ctx or "REVERT" not in ctx:
                is_ok = False
            if case_id == "W4" and "origin/trunk" not in ctx:
                is_ok = False
        wrong += not is_ok
        print(f"  {got:<6} {case_id:<4} {desc}")

    print("\nshould STAY SILENT:")
    for case_id, command, cwd, extra_env, desc in SHOULD_STAY_SILENT:
        got, _ = run_hook(command, cwd=cwd, extra_env=extra_env)
        is_ok = got == "silent"
        wrong += not is_ok
        print(f"  {got:<6} {case_id:<4} {desc}")

    print("\nmalformed payloads (must exit 0, emit nothing):")
    for payload, desc in NON_COMMAND_PAYLOADS:
        proc = subprocess.run([sys.executable, HOOK],
                              input=json.dumps(payload), capture_output=True,
                              text=True, cwd=REPO_CONFLICT, env=ENV)
        is_ok = proc.returncode == 0 and not proc.stdout.strip()
        wrong += not is_ok
        print(f"  {'ok  ' if is_ok else 'WRONG':<6} {desc}")

    proc = subprocess.run([sys.executable, HOOK], input="not json",
                          capture_output=True, text=True, cwd=REPO_CONFLICT,
                          env=ENV)
    is_ok = proc.returncode == 0 and not proc.stdout.strip()
    wrong += not is_ok
    print(f"  {'ok  ' if is_ok else 'WRONG':<6} unparseable stdin fails open")

    return wrong


# Each entry mutates ONE documented clause out of the hook and states which
# cases must flip. A clause whose mutation flips nothing is a clause no test
# depends on -- which is the whole point of running these rather than reading
# the suite. See `shared/coding/fact-check-tests.md`, "Mutate the fix,
# not only the test".
MUTATIONS = {
    "M5 exit status": (
        "the legacy three-argument merge-tree always exits 0, so keying on "
        "its status can never fire",
        [('["merge-tree", "--write-tree", base, pushed]',
          '["merge-tree", base, base, pushed]')],
        {f"W{n}" for n in range(1, 13)},
    ),
    "fetch the base": (
        "without the fetch, a stale clone reports clean",
        [("            live[key] = live_base(git_root, base, remote)",
          "            live[key] = None")],
        {"W5"},
    ),
    "M3 resolve base": (
        "assuming the base is named `main` misses a repository whose default "
        "is not",
        [('    head = _git_ok(["symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD"],\n'
          '                   cwd=git_root)',
          '    head = None'),
         ('FALLBACK_BASES = ("main", "master", "trunk", "develop", "devel")',
          'FALLBACK_BASES = ("main",)')],
        {"W4"},
    ),
    "resolve the pushed remote": (
        "without reading the remote off the push, the base is looked up "
        "under `origin`, which in these fixtures is empty",
        [("    remote = push_remote(argv, git_root)",
          '    remote = "origin"')],
        {"W6", "W7"},
    ),
    "M4 skip the base": (
        "without the base-branch skip, pushing the base itself warns about "
        "its own divergence",
        [("        if target == base:\n            continue",
          "        if False:\n            continue")],
        {"S2", "S11"},
    ),
    "M4b skip contained": (
        "the ancestor skip is a performance short-circuit, not a "
        "correctness guard: merge-tree cannot report a conflict when "
        "HEAD is an ancestor of the base, so nothing flips",
        [('        if _git_ok(["merge-base", "--is-ancestor", commit, tip],\n'
          '                   cwd=git_root) is not None:\n            continue',
          '        if False:\n            continue')],
        # Deliberately empty, and the one clause here that is meant to be:
        # this asserts the skip is inert for correctness, which is the
        # claim the docstring's M4b bullet makes. A later edit that makes
        # something flip here means the skip has acquired a correctness
        # role and both this entry and M4b need rewriting.
        set(),
    ),
    "M3b read the refspec": (
        "checking HEAD instead of what the push names misses the branch and "
        "misjudges a push onto the base",
        [("    specs = push_positionals(argv)[0][1:]\n", "    specs = []\n")],
        {"W8", "W9", "W12", "S13", "S15", "S16", "S17"},
    ),
}


def test_mutations():
    with open(HOOK, encoding="utf-8") as handle:
        source = handle.read()

    print("\nmutation tests:")
    mutation_wrong = 0
    for clause, (statement, edits, expected_flips) in MUTATIONS.items():
        mutated = source
        for find, replace in edits:
            count = mutated.count(find)
            if count != 1:
                sys.exit(f"FATAL: anchor not present once in {HOOK} "
                         f"(found {count}):\n{find}")
            mutated = mutated.replace(find, replace)

        fd, path = tempfile.mkstemp(suffix=".py",
                                    dir=os.path.dirname(HOOK))
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(mutated)

        try:
            flipped = set()
            for case_id, cmd, cwd, extra_env, _ in SHOULD_WARN:
                got, _out = run_hook(cmd, cwd=cwd, hook_path=path,
                                     extra_env=extra_env)
                if got != "WARN":
                    flipped.add(case_id)
            for case_id, cmd, cwd, extra_env, _ in SHOULD_STAY_SILENT:
                got, _out = run_hook(cmd, cwd=cwd, hook_path=path,
                                     extra_env=extra_env)
                if got != "silent":
                    flipped.add(case_id)
        finally:
            os.unlink(path)

        ok = flipped == set(expected_flips)
        mutation_wrong += not ok
        note = f"flipped {sorted(flipped)}" if flipped else "flipped nothing"
        print(f"  {'ok  ' if ok else 'WRONG'} {clause:<20} {statement}\n"
              f"         {note}")

    return mutation_wrong


if __name__ == "__main__":
    w0 = test_push_remote()
    w1 = (test_merge_tree_status() + test_main() + test_moves_no_ref()
          + test_never_prompts() + test_budget()
          + test_advice_and_bytes())
    w2 = test_mutations()
    for d in TEMP_DIRS:
        shutil.rmtree(d, ignore_errors=True)
    sys.exit(1 if (w0 or w1 or w2) else 0)

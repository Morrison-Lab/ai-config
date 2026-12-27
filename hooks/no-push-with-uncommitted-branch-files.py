#!/usr/bin/env python3
"""PreToolUse guard: deny a `git push` that leaves out edits belonging to the branch.

The incident (ai-config#5710): on Morrison-Lab/mcs#181 a commit split a page
into subfiles and deleted the old ones, but the rewrite of the page that
included them was never staged. The push went out with a page whose includes
pointed at deleted files, and the site build failed in CI.

DENIES a `git push` of the checked-out commit when a tracked file has
uncommitted edits, staged or not, and either

- the branch already changes that file, so the pushed version is half an edit; or
- the uncommitted edit drops the name of a file that the branch deletes, or adds
  the name of a file that the branch adds, so it is the other half of that change.

"The branch" is what HEAD has over its merge base with the default branch of
`origin`. An untracked file and an uncommitted edit unrelated to the branch are
left alone.

Not checked: a push of another commit, of tags only or of a deletion; a dry run;
`--all`, `--branches` and `--mirror`; the names inside a file over 2 MB; and a command
that runs any git subcommand in `CHANGES_TREE` before its first push. Such a
command changes the tree or index after this hook has read them, so
`git add a && git commit -m x && git push` passes even when it leaves `b` out.

Bypass: prefix the push with `ALLOW_PARTIAL_PUSH=1`.

Fails open, with a line on stderr, when the payload or the checkout cannot be
read, and silently when `origin` has no known default branch: a push must not be
wedged on a guess.
"""
import json
import os
import re
import subprocess
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = None
try:
    from shellcmd import git_subcommand, simple_commands
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/shellcmd.py "
          f"({_exc}); not gating", file=sys.stderr)
    git_subcommand = simple_commands = None

SHELL_TOOLS = ("Bash", "bash", "run_command", "execute_command", "terminal", "shell")
BYPASS = "ALLOW_PARTIAL_PUSH"
CHANGES_TREE = frozenset((
    "add", "am", "apply", "checkout", "cherry-pick", "commit", "merge", "mv", "pull",
    "rebase", "reset", "restore", "revert", "rm", "stash", "switch"))
# A deletion or a dry run, alone or bundled with push's other valueless short options.
SHIPS_NO_BRANCH = re.compile(r"--del|--dry|-[46fquv]*[dn][46fdnquv]*$")
ADDS_TAGS = frozenset(("--tags", "--follow-tags"))
MAX_NAMED = 5
MAX_READ = 200
MAX_BYTES = 2_000_000

# `no-push-without-self-review.py`, whose `iter_pushes` decides what a push is.
_SIBLING = (load_sibling(__file__, "no-push-without-self-review.py", "no_push_without_self_review")
            if load_sibling else None)
if _SIBLING is None:
    print(f"{os.path.basename(__file__)}: cannot load "
          "no-push-without-self-review.py; not gating", file=sys.stderr)


def git(directory, *args):
    """git's raw output, or None when the command fails."""
    result = subprocess.run(["git", "-C", directory, *args], capture_output=True,
                            encoding="utf-8", errors="replace", timeout=10)
    return result.stdout if result.returncode == 0 else None


def commit_of(directory, name):
    """The commit that `name` resolves to, or None."""
    return (git(directory, "rev-parse", "--verify", "-q", name + "^{commit}") or "").strip() or None


def merge_base(directory):
    """Where HEAD left the default branch of `origin`, or None."""
    head = (git(directory, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD") or "").strip()
    for ref in (head, "origin/main", "origin/master"):
        if ref and commit_of(directory, ref):
            return (git(directory, "merge-base", ref, "HEAD") or "").strip() or None
    return None


def changes_tree_first(command):
    """Whether `command` runs git commands that move the tree or index before its first push."""
    for argv in simple_commands(command) or []:
        found = git_subcommand(argv)
        if found and found[0] == "push":
            return False
        if found and found[0] in CHANGES_TREE:
            return True
    return False


def ships_head(directory, argv):
    """Whether this push sends the checked-out commit to a branch."""
    if any(SHIPS_NO_BRANCH.match(arg) for arg in argv):
        return False
    # Either option adds tags to what the refspecs send; `push_refspecs` gives up on both.
    refspecs = _SIBLING.push_refspecs([arg for arg in argv if arg not in ADDS_TAGS])
    if refspecs is None:
        return False
    if not refspecs:
        return "--tags" not in argv
    head = commit_of(directory, "HEAD")
    for refspec in refspecs:
        source = refspec.lstrip("+").split(":")[0]
        full = (git(directory, "rev-parse", "--symbolic-full-name", source) or "").strip() if source else ""
        if source and not full.startswith("refs/tags/") and commit_of(directory, source) == head:
            return True
    return False


def branch_changes(directory, base):
    """`{path: status letter}` for what HEAD has over `base`."""
    fields = (git(directory, "diff", "--name-status", "--no-renames", "-z", base, "HEAD") or "").split("\0")
    return dict(zip(fields[1::2], fields[0::2]))


def working_text(top, path):
    """The file's text in the working tree: empty when absent, None when too large to scan."""
    full = os.path.join(top, path)
    if not os.path.isfile(full):
        return ""
    if os.path.getsize(full) > MAX_BYTES:
        return None
    with open(full, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def mentions(text, path):
    """Whether `text` names `path`: its basename, with any directories written before it matching."""
    *parents, base = path.split("/")
    folder = path[:-len(base)]
    start = text.find(base)
    while start != -1:
        after = text[start + len(base):start + len(base) + 1]
        run = re.split(r"[^\w./-]", text[max(0, start - 200):start])[-1]
        written = [part for part in run.split("/")[:-1] if part not in ("", ".", "..")]
        # A folder name with a space does not survive the split, so look for the whole path too.
        opens = start - len(folder)
        whole = (bool(folder) and opens >= 0 and text.startswith(folder, opens)
                 and re.fullmatch(r"[./]*", re.split(r"[^\w./-]", text[max(0, opens - 200):opens])[-1]))
        partial = (not run or run.endswith("/")) and written == parents[len(parents) - len(written):]
        if (whole or partial) and not re.match(r"[\w-]", after):
            return True
        start = text.find(base, start + 1)
    return False


def other_half_of(top, path, changes):
    """The branch's added or deleted file whose name this uncommitted edit adds or drops, or None."""
    names = {name: status for name, status in changes.items() if status in ("A", "D")}
    if not names:
        return None
    after = working_text(top, path)
    if after is None:
        return None
    before = git(top, "show", f"HEAD:{path}") or ""
    for name, status in names.items():
        if status == "D" and mentions(before, name) and not mentions(after, name):
            return f"drops {name}, which the branch deletes"
        if status == "A" and mentions(after, name) and not mentions(before, name):
            return f"adds {name}, which the branch adds"
    return None


def left_out(directory):
    """`(top, [(path, why)])` for the uncommitted edits that belong to the branch."""
    top = (git(directory, "rev-parse", "--show-toplevel") or "").rstrip("\n")
    base = merge_base(top) if top else None
    if not base:
        return top, []
    names = git(top, "diff", "--name-only", "--no-renames", "--ignore-submodules", "-z", "HEAD") or ""
    dirty = [name for name in names.split("\0") if name]
    changes = branch_changes(top, base) if dirty else {}
    if not changes:
        return top, []
    found = []
    for index, path in enumerate(dirty):
        why = "the branch also changes it" if path in changes else None
        if why is None and index < MAX_READ:  # each of these costs a git call
            why = other_half_of(top, path, changes)
        if why:
            found.append((path, why))
    return top, found


def evaluate(command, cwd):
    """The refusal for the first push in `command` that leaves branch edits out, or None."""
    if changes_tree_first(command):
        return None
    for env, argv, directory in _SIBLING.iter_pushes(command):
        if f"{BYPASS}=1" in env:
            continue
        # iter_pushes yields a marker object, not a path, for a push it cannot place.
        where = os.path.join(cwd, directory or "") if isinstance(directory, (str, type(None))) else ""
        if not os.path.isdir(where):
            print(f"no-push-with-uncommitted-branch-files: cannot tell which checkout {directory!r} is",
                  file=sys.stderr)
            continue
        if not ships_head(where, argv):
            continue
        top, found = left_out(where)
        if found:
            named = "; ".join(f"{path} ({why})" for path, why in found[:MAX_NAMED])
            more = f"; and {len(found) - MAX_NAMED} more" if len(found) > MAX_NAMED else ""
            return (f"This push leaves out uncommitted edits in {top} that belong to the branch: "
                    f"{named}{more}. CI would test a half-finished change. Read "
                    f"`git -C {top} diff HEAD`, commit what belongs to the branch, and push again. "
                    f"To push without those edits on purpose, prefix the push with {BYPASS}=1 "
                    "(ai-config#5710).")
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        tool_input = payload.get("tool_input") or {}
        command = tool_input.get("command") or tool_input.get("CommandLine") or ""
        if (payload.get("tool_name") not in SHELL_TOOLS or "push" not in command
                or _SIBLING is None or simple_commands is None):
            return 0
        reason = evaluate(command, payload.get("cwd") or os.getcwd())
    except (AttributeError, OSError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"no-push-with-uncommitted-branch-files: not checked ({exc})", file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

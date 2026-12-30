"""Record which content passed local validation, and ask whether HEAD is it.

`scripts/run-local-validation.py` writes the stamp after a run in which every
selected step passed. `hooks/no-unvalidated-hook-push.py` reads it before the
first push of a new hook (ai-config#6320).

The stamp names a tree, not a commit, so a reworded commit message keeps it and
any changed byte drops it. It lives in the worktree's own Git directory, which
nothing pushes and no other worktree reads.

A second file beside it records the latest failed run: the tree it checked and
the steps that failed (ai-config#7783). A clean full run removes that file.
"""
import subprocess
from pathlib import Path

NAME = "run-local-validation.tree"
FAILURE_NAME = "run-local-validation.failed"


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout.strip()


def tree(root):
    """The hash of the content committed at HEAD."""
    return _git(root, "rev-parse", "HEAD^{tree}")


def path(root, name=NAME):
    return Path(root) / _git(root, "rev-parse", "--git-path", name)


def write(root, validated_tree):
    path(root).write_text(validated_tree + "\n", encoding="utf-8")
    path(root, FAILURE_NAME).unlink(missing_ok=True)


def write_failure(root, checked_tree, steps):
    """Record that `steps` failed on `checked_tree`, one name on each line."""
    names = [" ".join(s.split()) for s in steps]
    path(root, FAILURE_NAME).write_text("\n".join([checked_tree, *names]) + "\n", encoding="utf-8")


def failed_steps_at_head(root):
    """The steps that failed in the latest failed run, when it checked what HEAD holds."""
    try:
        record = path(root, FAILURE_NAME).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    checked, *steps = record.splitlines() or [""]
    return steps if checked == tree(root) else []


def covers_head(root):
    """True when the last clean run validated exactly what HEAD holds."""
    try:
        stamp = path(root).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False
    return stamp.strip() == tree(root)

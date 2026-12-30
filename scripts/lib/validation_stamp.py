"""Record which content passed local validation, and ask whether HEAD is it.

`scripts/run-local-validation.py` writes the stamp after a run in which every
selected step passed. `hooks/no-unvalidated-hook-push.py` reads it before the
first push of a new hook (ai-config#6320).

The stamp names a tree, not a commit, so a reworded commit message keeps it and
any changed byte drops it. It lives in the worktree's own Git directory, which
nothing pushes and no other worktree reads.

A second file beside it records the steps that failed on the latest tree with a
failure, and that have not passed on it since (ai-config#7783).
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


def failed_steps(root, checked_tree):
    """The steps that failed on `checked_tree` and have not passed on it since."""
    try:
        record = path(root, FAILURE_NAME).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    recorded, *steps = record.splitlines() or [""]
    return steps if recorded == checked_tree else []


def write_outcomes(root, checked_tree, outcomes):
    """Update the failure record from `outcomes`, which maps each step run to whether it passed."""
    outcomes = {" ".join(name.split()): passed for name, passed in outcomes.items()}
    failed = [s for s in failed_steps(root, checked_tree) if s not in outcomes]
    failed += [s for s, passed in outcomes.items() if not passed]
    if failed:
        path(root, FAILURE_NAME).write_text("\n".join([checked_tree, *failed]) + "\n", encoding="utf-8")
    elif outcomes and failed_steps(root, checked_tree):
        path(root, FAILURE_NAME).unlink()


def failed_steps_at_head(root):
    """The steps still failing on exactly what HEAD holds."""
    return failed_steps(root, tree(root))


def covers_head(root):
    """True when the last clean run validated exactly what HEAD holds."""
    try:
        stamp = path(root).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False
    return stamp.strip() == tree(root)

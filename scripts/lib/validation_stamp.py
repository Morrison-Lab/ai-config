"""Record which content passed local validation, and ask whether HEAD is it.

`scripts/run-local-validation.py` writes the stamp after a run in which every
selected step passed. `hooks/no-unvalidated-hook-push.py` reads it before the
first push of a new hook (ai-config#6320).

The stamp names a tree, not a commit, so a reworded commit message keeps it and
any changed byte drops it. It lives in the worktree's own Git directory, which
nothing pushes and no other worktree reads.

A second file beside it, in JSON, maps each tree to the steps that failed on it
and have not passed on it since (ai-config#7783). One entry per tree keeps a run
on uncommitted edits from erasing what is known about HEAD.
"""
import json
import subprocess
from pathlib import Path

NAME = "run-local-validation.tree"
FAILURE_NAME = "run-local-validation.failed.json"
MAX_TREES = 50  # the oldest entries are dropped, so the record stays small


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
    record = _failures(root)
    if record.pop(validated_tree, None):
        _save_failures(root, record)


def _failures(root):
    """The failure record: for each tree, the steps that failed on it and have not passed since."""
    try:
        record = json.loads(path(root, FAILURE_NAME).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):  # none yet, or a file cut short
        return {}
    return record if isinstance(record, dict) else {}


def _save_failures(root, record):
    kept = dict(list(record.items())[-MAX_TREES:])
    path(root, FAILURE_NAME).write_text(json.dumps(kept, indent=1) + "\n", encoding="utf-8")


def write_outcomes(root, checked_tree, outcomes):
    """Update the failure record from `outcomes`, which maps each step run to whether it passed."""
    record = _failures(root)
    before = record.pop(checked_tree, [])
    failed = [s for s in before if s not in outcomes]
    failed += [s for s, passed in outcomes.items() if not passed]
    if failed:
        record[checked_tree] = failed
    if failed or before:
        _save_failures(root, record)


def failed_steps_at_head(root):
    """The steps still failing on exactly what HEAD holds."""
    return _failures(root).get(tree(root), [])


def covers_head(root):
    """True when the last clean run validated exactly what HEAD holds."""
    try:
        stamp = path(root).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False
    return stamp.strip() == tree(root)

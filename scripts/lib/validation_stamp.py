"""Record which content passed local validation, and ask whether HEAD is it.

`scripts/run-local-validation.py` writes the stamp after a run in which every
selected step passed. `hooks/no-unvalidated-hook-push.py` reads it before the
first push of a new hook (ai-config#6320).

The stamp names a tree, not a commit, so a reworded commit message keeps it and
any changed byte drops it. It lives in the worktree's own Git directory, which
nothing pushes and no other worktree reads.
"""
import json
import subprocess
from pathlib import Path

NAME = "run-local-validation.json"


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout.strip()


def tree(root):
    """The hash of the content committed at HEAD."""
    return _git(root, "rev-parse", "HEAD^{tree}")


def path(root):
    return Path(root) / _git(root, "rev-parse", "--git-path", NAME)


def write(root, validated_tree):
    path(root).write_text(json.dumps({"tree": validated_tree}) + "\n", encoding="utf-8")


def covers_head(root):
    """True when the last clean run validated exactly what HEAD holds."""
    try:
        stamp = json.loads(path(root).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    return stamp.get("tree") == tree(root)

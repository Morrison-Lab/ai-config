"""Say which version of a script produced its output (ai-config#3031).

A clone can sit weeks behind `main` while every script in it keeps running and
printing plausible answers. A script whose output decides something prints one
line first, read from its own file rather than from the repository it checks:

    check-pr-fully-clean.py @ 30647131b (this file: 7 commits behind origin/main as of the last fetch)
"""
import re
import subprocess
import sys
from pathlib import Path

# scripts/lib/live_copy.py keeps each commit it copies under snapshots/<sha>/.
SNAPSHOT = re.compile(r"/snapshots/([0-9a-f]{40})/")


def _git(directory, *args):
    """git's output in `directory`, or None when git cannot answer."""
    try:
        done = subprocess.run(["git", "-C", str(directory), *args], capture_output=True,
                              text=True, encoding="utf-8", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def provenance(script):
    """One line naming the commit `script` comes from and how far its file is behind."""
    path = Path(script).resolve()
    copy = SNAPSHOT.search(path.as_posix())
    if copy:
        return f"{path.name} @ {copy[1][:9]} (a copy of that commit)"
    # Tracked, not merely inside a checkout: a plugin copy can sit in someone else's repository.
    tracked = _git(path.parent, "ls-files", "--error-unmatch", "--", path.name)
    head = _git(path.parent, "rev-parse", "--verify", "--short=9", "HEAD")
    if tracked is None or head is None:
        return f"{path.name} @ unknown version (this file is not in a commit of a git checkout)"
    behind = _git(path.parent, "rev-list", "--count", "HEAD..origin/main", "--", path.name)
    if behind is None:
        state = "no origin/main to compare with"
    elif behind == "0":
        state = "up to date with origin/main as of the last fetch"
    else:
        state = f"{behind} commit{'' if behind == '1' else 's'} behind origin/main as of the last fetch"
    edited = ", with uncommitted edits" if _git(path.parent, "status", "--porcelain", "--", path.name) else ""
    return f"{path.name} @ {head} (this file: {state}{edited})"


def print_provenance(script):
    """Print the line where the verdict goes, or to stderr when stdout has to stay JSON."""
    print(provenance(script), file=sys.stderr if "--json" in sys.argv else sys.stdout, flush=True)

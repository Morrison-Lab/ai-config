"""Record a live read of a repository's `private` field, and ask for a recent one.

`scripts/repo-visibility.py` writes the record, and
`hooks/no-unread-repo-visibility-claim.py` reads it before a post or commit
calls the repository public (ai-config#7348). A file, not the transcript,
because a cloud thread's transcript holds none of its tool calls.
"""
import json
import os
import re
import time
from pathlib import Path

REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")
MAX_AGE = 24 * 60 * 60  # visibility can change, so an old read proves nothing


def record_dir():
    """`$AI_CONFIG_REPO_VISIBILITY`, else `~/.cache/ai-config/repo-visibility`."""
    env = os.environ.get("AI_CONFIG_REPO_VISIBILITY")
    return Path(env) if env else Path.home() / ".cache" / "ai-config" / "repo-visibility"


def record_path(repo):
    return record_dir() / f"{repo.lower().replace('/', '__')}.json"


def write(repo, private):
    path = record_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"private": private, "read_at": time.time()}), encoding="utf-8")


def recent(repo):
    """The `private` value read in the last MAX_AGE seconds, or None."""
    try:
        record = json.loads(record_path(repo).read_text(encoding="utf-8"))
        fresh = 0 <= time.time() - record["read_at"] <= MAX_AGE
        return record["private"] if fresh and isinstance(record["private"], bool) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None

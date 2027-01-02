"""Find a plugin install record that an earlier one for its repository replaces (ai-config#6742).

Measured on Claude Code 2.1.358 on 2027-01-02, one session per record order:
a git repository's main checkout and its linked worktrees count as one folder,
and the first record in `installed_plugins.json` that applies is the one that a
session loads. `claude plugin update --scope project` also moves the first
record of that scope. So a later record for the same repository never moves,
and it does not matter that it is old.
"""
from __future__ import annotations

from pathlib import Path


def repository(folder: Path) -> Path:
    """The main checkout of a linked worktree, or the folder itself.

    A worktree's `.git` is a file that names its git directory, and that
    directory's `commondir` file names the shared one. A submodule has the
    first file and not the second.
    """
    try:
        pointer = (folder / ".git").read_text(encoding="utf-8").strip()
        git_dir = folder / pointer.removeprefix("gitdir:").strip()
        common = (git_dir / (git_dir / "commondir").read_text(encoding="utf-8").strip()).resolve()
    except (OSError, ValueError):  # no such file, or a file that git did not write
        return folder.resolve()
    return common.parent if common.name == ".git" else folder.resolve()


def enclosing_repository(folder: Path) -> Path:
    """The repository that holds `folder`, or the folder itself outside any."""
    folder = folder.resolve()
    return next((repository(d) for d in (folder, *folder.parents) if (d / ".git").exists()), folder)


def used_instead(entry: dict, entries: list) -> str | None:
    """The folder of the record that Claude Code uses in place of `entry`, or None.

    `entries` must hold `entry`.
    """
    project = entry.get("projectPath")
    if not project:
        return None
    home = repository(Path(project))
    first = next(e["projectPath"] for e in entries
                 if isinstance(e, dict) and e.get("scope") == entry.get("scope")
                 and e.get("projectPath") and repository(Path(e["projectPath"])) == home)
    return None if first == project else first

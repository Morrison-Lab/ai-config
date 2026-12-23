#!/usr/bin/env python3
"""Tests for check-section-refs.py, run against throwaway git repositories.

The script finds its repository from its own path, so each case copies it to
`<tmp>/scripts/` inside a fresh repository.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "check-section-refs.py"
FAILED: list[str] = []


def sh(cwd: Path, *cmd: str) -> None:
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True,
                   encoding="utf-8")


def commit(repo: Path, msg: str) -> None:
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "-c", "user.name=t", "-c", "user.email=t@example.com",
       "commit", "-q", "-m", msg)


def make_repo(root: Path) -> Path:
    repo = root / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPT, repo / "scripts" / "check-section-refs.py")
    sh(repo, "git", "init", "-q", "-b", "main")
    return repo


def run(repo: Path) -> tuple[int, str]:
    out = subprocess.run(
        [sys.executable, str(repo / "scripts" / "check-section-refs.py")],
        cwd=repo, capture_output=True, text=True, encoding="utf-8",
    )
    return out.returncode, out.stdout


def expect(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    if not ok:
        FAILED.append(name)


def stale_repo(root: Path, ref: str) -> Path:
    """A repo whose target once had "Old title" and now has "New title"."""
    repo = make_repo(root)
    (repo / "TARGET.md").write_text("# T\n\n## Old title\n\nx\n", encoding="utf-8")
    (repo / "page.md").write_text(ref, encoding="utf-8")
    commit(repo, "first")
    (repo / "TARGET.md").write_text("# T\n\n## New title\n\nx\n", encoding="utf-8")
    commit(repo, "rename")
    return repo


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        repo = stale_repo(root / "a", '[TARGET.md](TARGET.md) "Old title" rule\n')
        rc, out = run(repo)
        expect("renamed heading is reported", rc == 1 and "Old title" in out, out)

        repo = stale_repo(root / "b", '[TARGET.md](TARGET.md)\'s "Old\ntitle" rule\n')
        rc, out = run(repo)
        expect("a quote wrapped over a line break is reported", rc == 1, out)

        repo = stale_repo(root / "c", '[TARGET.md "Old title"](TARGET.md)\n')
        rc, out = run(repo)
        expect("a quote inside the link text is reported", rc == 1, out)

        repo = stale_repo(root / "d", '[TARGET.md](TARGET.md) "New title" rule\n')
        rc, out = run(repo)
        expect("a current heading passes", rc == 0, out)

        repo = stale_repo(root / "e", '[TARGET.md](TARGET.md) "A paraphrase" rule\n')
        rc, out = run(repo)
        expect("a paraphrase that never matched passes", rc == 0, out)

        repo = stale_repo(root / "f", '[TARGET.md](TARGET.md) "Old title" rule\n')
        (repo / "TARGET.md").write_text("# T\n\n**Old title.** x\n", encoding="utf-8")
        rc, out = run(repo)
        expect("a bold lead counts as a title", rc == 0, out)

        repo = stale_repo(root / "g", '[x](https://example.com/a.md) "Old title"\n')
        rc, out = run(repo)
        expect("an external link is ignored", rc == 0, out)

        repo = stale_repo(root / "h", '```\n[TARGET.md](TARGET.md) "Old title"\n```\n')
        (repo / "TARGET.md").write_text("# T\n\n```\n## Old title\n```\n", encoding="utf-8")
        rc, out = run(repo)
        expect("a heading inside a code fence is not a title", rc == 1, out)

        # A shallow clone cuts the history, so nothing can be reported as stale.
        src = stale_repo(root / "i", '[TARGET.md](TARGET.md) "Old title" rule\n')
        clone = root / "clone"
        sh(root, "git", "clone", "-q", "--branch", "main", "--depth", "1", f"file://{src}", str(clone))
        rc, out = run(clone)
        expect("a shallow clone reports it could not judge",
               rc == 0 and "could not be judged" in out, out)

    print(f"\n{len(FAILED)} failed" if FAILED else "\nall passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

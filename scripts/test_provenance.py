#!/usr/bin/env python3
"""Tests for scripts/lib/provenance.py (ai-config#3031).

Run: python3 scripts/test_provenance.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS / "lib"))
from provenance import provenance  # noqa: E402

DECIDING = ("check-pr-fully-clean.py", "check-links.py", "pr-overlap.py", "pr-sweep.py",
            "check-context-closure.py", "check-stale-records.py")
IDENTITY = {f"GIT_{who}_{what}": "t@example.com" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
failures = []


def check(label, got, want):
    print(f"  {'ok  ' if got == want else 'FAIL'}   {label}")
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp).resolve() / "repo"
        repo.mkdir()
        tool, other = repo / "tool.py", repo / "other.py"

        def git(*args):
            return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                                  text=True, env={**os.environ, **IDENTITY}).stdout.strip()

        def commit(path, text):
            path.write_text(text, encoding="utf-8")
            git("add", path.name)
            git("commit", "-qm", text)

        git("init", "-q", "-b", "main")
        commit(tool, "one")
        head = git("rev-parse", "--short=9", "HEAD")
        check("no origin/main", provenance(tool), f"tool.py @ {head} (this file: no origin/main to compare with)")
        commit(tool, "two")
        commit(tool, "three")
        commit(other, "not the script")
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        check("up to date", "(this file: up to date with origin/main as of the last fetch)" in provenance(tool), True)
        git("checkout", "-q", "--detach", "HEAD~3")
        check("behind, counting only commits to the script itself", provenance(tool),
              f"tool.py @ {head} (this file: 2 commits behind origin/main as of the last fetch)")
        tool.write_text("edited", encoding="utf-8")
        check("an edited copy says so", provenance(tool).endswith(", with uncommitted edits)"), True)
        loose = repo / "loose.py"
        loose.write_text("x", encoding="utf-8")
        check("a file the surrounding repository does not track", provenance(loose),
              "loose.py @ unknown version (this file is not in a commit of a git checkout)")
        unborn = Path(tmp).resolve() / "unborn"
        unborn.mkdir()
        (unborn / "tool.py").write_text("x", encoding="utf-8")
        for args in (["init", "-q", "-b", "main"], ["add", "tool.py"]):
            subprocess.run(["git", "-C", str(unborn), *args], check=True, capture_output=True)
        check("a file staged before the first commit", provenance(unborn / "tool.py"),
              "tool.py @ unknown version (this file is not in a commit of a git checkout)")
        outside = Path(tmp).resolve() / "tool.py"
        outside.write_text("x", encoding="utf-8")
        check("a file outside any checkout", "unknown version" in provenance(outside), True)
        copied = Path(tmp).resolve() / "snapshots" / ("ab" * 20) / "scripts" / "tool.py"
        copied.parent.mkdir(parents=True)
        copied.write_text("x", encoding="utf-8")
        check("a live copy names its commit", provenance(copied), "tool.py @ ababababa (a copy of that commit)")

    for name in DECIDING:
        line = '    print_provenance(__file__)\n'
        body = (SCRIPTS / name).read_text(encoding="utf-8").split('if __name__ == "__main__":\n')
        check(f"{name} prints it when run", len(body) == 2 and line in body[1], True)

    # End to end, on two that need no network.
    done = subprocess.run([sys.executable, str(SCRIPTS / "check-links.py")], capture_output=True,
                          text=True, encoding="utf-8")
    check("the first line of a run names the script", done.stdout.startswith("check-links.py @ "), True)
    done = subprocess.run([sys.executable, str(SCRIPTS / "check-stale-records.py"), "--json"],
                          capture_output=True, text=True, encoding="utf-8")
    check("--json keeps stdout to JSON",
          (done.stdout[:1], done.stderr.startswith("check-stale-records.py @ ")), ("{", True))

    print("\n".join(failures) or "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Check that the files, lines and commits an agent's report cites exist.

On ai-config#3634 a delegated audit of 59 issues came back complete, well
formatted and invented: most cited files did not exist, and one cited line was
past the end of its file. Acting on it would have closed live issues. Run this
on a report before you act on it.

For each citation in the report, the script looks in one repository at one
commit and lists:

* a file that is not there;
* a line past the end of its file, or a line 0;
* a commit the repository does not hold.

It also notes, without failing, a cited commit that changed none of the files
cited on the same line, since a sentence may name both for different reasons.

What counts as a citation:

* a path with a slash whose first folder is in the repository (`R/fit.R`);
* any file name with a line number (`_targets.R:145`);
* a bare file name that fills a code span, with an ending some file in the
  repository has, so `head.sha` is not one;
* 7 to 40 hex digits in backticks, or after the word "commit", with at least one
  letter and one digit.

A bare name matches a file of that name in any folder. Web addresses are not
read. A commit from a branch that was squash-merged is not in an ordinary clone,
so look a missing one up on the forge before you call it invented. A clean run says the citations are real, not that they support the claim:
read a sample of the cited lines as well.

Usage:
    python3 scripts/check-report-citations.py REPORT [--repo DIR] [--ref REF]

Exits 1 when a citation fails or the report has none, and 2 when it cannot read
the report or the repository.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

URL = re.compile(r"\bhttps?://\S+")
FILE = re.compile(
    r"(?<![\w./@:-])(?P<path>[\w.-]+(?:/[\w.-]+)*\.[A-Za-z]\w{0,5})"
    r"(?::(?P<first>\d+)(?:-(?P<last>\d+))?)?(?![\w/])"
)
COMMIT = re.compile(r"(?:`|\bcommit\s+`?)(?P<sha>[0-9a-f]{7,40})\b")


class Repository:
    """One commit of one repository."""

    def __init__(self, directory: str, ref: str):
        self.directory = directory
        self.ref = self.git("rev-parse", "--verify", f"{ref}^{{commit}}").strip()
        self.files = set(self.git("ls-tree", "-r", "-z", "--name-only", self.ref).split("\0")) - {""}
        self.folders = {path.split("/", 1)[0] for path in self.files if "/" in path}
        self.endings = {Path(path).suffix for path in self.files}
        self.by_name = defaultdict(list)
        for path in self.files:
            self.by_name[path.rsplit("/", 1)[-1]].append(path)

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", self.directory, *args],
            capture_output=True, check=True, encoding="utf-8", errors="replace",
        ).stdout

    def matches(self, path: str) -> list[str]:
        """The files a cited path can mean: itself, or any file of a bare name."""
        path = path.removeprefix("./")
        if path in self.files:
            return [path]
        return self.by_name.get(path, []) if "/" not in path else []

    def line_count(self, path: str) -> int:
        return len(self.git("show", f"{self.ref}:{path}").splitlines())

    def commit(self, sha: str) -> str:
        """The full id of a commit, or "" when the repository does not hold it."""
        try:
            return self.git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}").strip()
        except subprocess.CalledProcessError:
            return ""

    def changed(self, sha: str) -> set[str]:
        names = self.git("show", "-m", "--first-parent", "--format=", "--name-only", "-z", sha)
        return set(names.split("\0"))


def cited_files(line: str, repo: Repository):
    """Each (path, first line, last line) a line of the report cites."""
    for match in FILE.finditer(line):
        path, first, last = match["path"], match["first"], match["last"]
        span = line[match.start() - 1:match.start()] + line[match.end():match.end() + 1]
        if "/" in path:
            counts = path.removeprefix("./").split("/", 1)[0] in repo.folders
        else:
            counts = span == "``" and Path(path).suffix in repo.endings
        if first or counts:
            yield path, int(first or 1), int(last or first or 1)


def cited_commits(line: str) -> list[str]:
    found = (match["sha"] for match in COMMIT.finditer(line))
    return [sha for sha in found if re.search(r"[a-f]", sha) and re.search(r"\d", sha)]


def check(report: str, repo: Repository) -> tuple[int, list[str], list[str]]:
    """How many citations were read, the ones that fail, and the notes."""
    examined, failures, notes = 0, [], []
    for number, line in enumerate(report.splitlines(), start=1):
        line = URL.sub(" ", line)
        here = []
        for path, first, last in cited_files(line, repo):
            examined += 1
            found = repo.matches(path)
            if not found:
                failures.append(f"{number}: `{path}` is not in the repository")
                continue
            here += found
            longest = max(repo.line_count(name) for name in found)
            if not 1 <= first <= last <= longest:
                cited = str(first) if first == last else f"{first}-{last}"
                failures.append(f"{number}: `{path}:{cited}` is outside the file, which has {longest} lines")
        for sha in cited_commits(line):
            examined += 1
            full = repo.commit(sha)
            if not full:
                failures.append(f"{number}: commit `{sha}` is not in this clone")
            elif here and not repo.changed(full) & set(here):
                notes.append(f"{number}: commit `{sha}` changed none of the files cited on this line")
    return examined, failures, notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("report", type=Path)
    parser.add_argument("--repo", default=".", help="the repository the report is about")
    parser.add_argument("--ref", default="HEAD", help="the commit the report's author read")
    args = parser.parse_args()
    try:
        report = args.report.read_text(encoding="utf-8")
        repo = Repository(args.repo, args.ref)
        examined, failures, notes = check(report, repo)
    except (OSError, UnicodeDecodeError) as error:
        print(f"check-report-citations: cannot read the report: {error}")
        return 2
    except subprocess.CalledProcessError as error:
        print(f"check-report-citations: git failed in {args.repo}: {error.stderr.strip()}")
        return 2
    for failure in failures:
        print(f"{args.report}:{failure}")
    for note in notes:
        print(f"note: {args.report}:{note}")
    print(f"examined {examined} citation(s) against {repo.ref[:12]}: {len(failures)} do not exist")
    if any("commit `" in failure for failure in failures) and \
            repo.git("rev-parse", "--is-shallow-repository").strip() == "true":
        print("This clone is shallow, so an older commit can be missing from it.")
    if not examined:
        print("The report cites no file, line or commit, so nothing in it was checked.")
    return 1 if failures or not examined else 0


if __name__ == "__main__":
    sys.exit(main())

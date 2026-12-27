#!/usr/bin/env python3
"""List open issues that a merged pull request names, so a reader can check for finished work.

A pull request that fixes an issue without a closing keyword (`Refs #3689`, or
a bare `(#3823)` in its title) leaves the issue open, and
gha's `triage-backlog.py` reads only titles and labels, so it never notices
(ai-config#3875). Run this in a triage pass and read each listed pull request:

    python3 scripts/find-fixed-issues.py -R <owner>/<repo> --days 90

Each row is one open issue with the merged pull requests that name it, newest
first, and issues named in a pull request's title come first, since a title
names what the pull request is about. A row is a prompt to look, not a
verdict: `Refs #N` often means partial work, so this closes nothing.

Only pull requests updated in the last --days days are read, 100 to a
request. A commit message or an issue comment that names an issue is not read.

Exit 0 with or without rows, 2 when GitHub cannot be read.
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone


def fetch(path):
    """The parsed answer of `gh api PATH`; RuntimeError when it fails."""
    done = subprocess.run(["gh", "api", path], capture_output=True,
                          encoding="utf-8", errors="replace", check=False)
    if done.returncode:
        raise RuntimeError(f"gh api {path}: {done.stderr.strip()}")
    return json.loads(done.stdout)


def pages(path):
    """Every item of a listing, 100 to a page."""
    number = 1
    while True:
        batch = fetch(f"{path}&per_page=100&page={number}")
        yield from batch
        if len(batch) < 100:
            return
        number += 1


def merged_pulls(repo, since):
    """Merged pull requests updated since SINCE (an ISO time), newest update first."""
    for pull in pages(f"repos/{repo}/pulls?state=closed&sort=updated&direction=desc"):
        if pull["updated_at"] < since:
            return
        if pull["merged_at"]:
            yield pull


def named_issues(text, repo):
    """The issue numbers of REPO that TEXT names: `#N`, `repo#N`, or an issue URL."""
    name = re.escape(repo.split("/")[1])
    owner = re.escape(repo.split("/")[0])
    pattern = (rf"(?<![\w/.-])(?:(?:{owner}/)?{name})?#(\d+)\b"
               rf"|github\.com/{owner}/{name}/issues/(\d+)\b")
    return {int(a or b) for a, b in re.findall(pattern, text, re.IGNORECASE)}


def rows(repo, since):
    """`(issue, title pulls, body pulls)` for each open issue a merged pull request names."""
    issues = {i["number"]: i for i in pages(f"repos/{repo}/issues?state=open")
              if "pull_request" not in i}
    found = {}
    for pull in sorted(merged_pulls(repo, since), key=lambda p: p["merged_at"], reverse=True):
        in_title = named_issues(pull["title"], repo)
        for number in in_title | named_issues(pull["body"] or "", repo):
            issue = issues.get(number)
            if issue and pull["merged_at"] > issue["created_at"]:
                entry = found.setdefault(number, (issue, [], []))
                entry[1 if number in in_title else 2].append(pull)
    return len(issues), sorted(found.values(), key=lambda e: (not e[1], e[0]["number"]))


def main(argv=None):
    """Print one line per issue, then its pull requests."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-R", "--repo", required=True, metavar="OWNER/REPO")
    parser.add_argument("--days", type=int, default=90)
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[^/\s]+/[^/\s]+", args.repo):
        parser.error("--repo must be OWNER/REPO")
    since = (datetime.now(timezone.utc) - timedelta(days=args.days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        total, found = rows(args.repo, since)
    except (RuntimeError, OSError, ValueError) as err:
        print(f"find-fixed-issues: {err}", file=sys.stderr)
        return 2
    for issue, by_title, by_body in found:
        print(f"#{issue['number']} {issue['title']}")
        for where, pulls in (("title", by_title), ("body", by_body)):
            for pull in pulls:
                print(f"  {pull['merged_at'][:10]} #{pull['number']} ({where}) {pull['title']}")
    print(f"{len(found)} of {total} open issue(s) are named by a pull request"
          f" merged in the last {args.days} days")
    return 0


if __name__ == "__main__":
    sys.exit(main())

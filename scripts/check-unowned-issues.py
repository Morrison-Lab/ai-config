#!/usr/bin/env python3
"""List open issues that nothing owns (ai-config#5056, ai-config#6999).

An issue is owned when a linked open PR references it or a comment claims it.
It is also held when a pushed branch with no PR ends in a commit that names it,
made in the last `HELD_DAYS` days (ai-config#5697): finished work can wait there
for a PR slot.  Held issues print as `held` lines and do not change the exit code,
so read each line: a commit that only mentions the issue also makes it held.
The check cannot see coordinator threads; the caller checks those for each
reported issue.  It is a plain report plus an exit code, not a warning: exit 1
when a P1 issue or an `owed-followup` issue has been unowned for more than
`--grace-minutes` (default 60), so it can gate a routine or CI step.  With no
such issue, exit 2 when a repo could not be read, naming each one.

`--any` also reads P3 issues and exits 1 when any unowned P1, P2, P3 or
`owed-followup` issue exists, whatever its age.  Pair it with `--repo`: each
issue read costs two more API requests, and an unowned one a few more for each
recent commit that names it, so P3 across every repo is left out of the default.

An issue labeled `file-only` is left out: Ezra asked only to have it filed, so it
waits for him to say start (ai-config#7767).

An issue whose own text, or the text of an issue above it, carries a written hold
("nothing here starts until Ezra says so") prints as an `on hold` line with the
sentence, and does not change the exit code (ai-config#7876).  Only the wordings
in `lib/hold_text.py` are read, so the caller still reads the issue and its
parents before starting one.

Data comes from `gh api`; tests inject it through `find_unowned(issues, ...)`.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from claim_text import (  # noqa: E402
    is_opening_claim, is_person_claim, is_release, own_words, own_working)
from hold_text import written_hold  # noqa: E402

REPOS = ["lds", "mds", "pds", "sds", "mcs", "lads", "vcods", "psw", "ai-config", "gha", "macros",
         "mlg", "data571"]
ORG = "Morrison-Lab"
# A claim naming its holder, or one that opens a later line, which claim_text.py does not read (ai-config#5248).
NAMED_CLAIM = re.compile(
    r"^\W*(?:(?:claimed by\b|owner:)(?!\W*(?:nobody|no[ -]?one|none|unassigned|tbd)\b)"
    r"|I(?:'ll| will) claim\b|claiming\s+\[?[\w/.-]*#\d)", re.I | re.M)
PRIORITY = {"P1": 1, "P2": 2, "P3": 3}
FILE_ONLY = "file-only"
HELD_DAYS = 14
DEFAULT_BRANCHES = {"main", "master"}
# GitHub's answers for a commit that was deleted or that this token cannot see.
GONE = re.compile(r"HTTP (?:404|422)")


def priority(labels: list[str]) -> int | None:
    return min((PRIORITY[name] for name in labels if name in PRIORITY), default=None)


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def wanted(labels: list[str], include_p3: bool) -> bool:
    if FILE_ONLY in labels:
        return False
    if "owed-followup" in labels:
        return True
    rank = priority(labels)
    return rank is not None and (include_p3 or rank < 3)


def is_claimed(comments: list[str]) -> bool:
    """True when the comments, oldest first, leave a claim that no later one releases."""
    claimed = False
    for body in comments:
        words = own_words(body)
        if (is_opening_claim(words) or is_person_claim(words) or own_working(words)
                or NAMED_CLAIM.search(words)):
            claimed = True
        elif is_release(words):
            claimed = False
    return claimed


def recent_references(events: list[dict], now: datetime) -> list[str]:
    """API paths of the commits, newest first, that named the issue in the last HELD_DAYS days."""
    recent = [e for e in events
              if e.get("event") == "referenced" and e.get("commit_url")
              and (now - parse_time(e["created_at"])).days < HELD_DAYS]
    recent.sort(key=lambda e: e["created_at"], reverse=True)
    return [e["commit_url"].split("api.github.com/")[-1] for e in recent]


def held_branch(events: list[dict], now: datetime, read=None) -> str:
    """The pushed branch, with no PR, whose last commit names the issue, or ''.

    GitHub records a `referenced` event when a commit that names an issue is
    pushed to any branch.  A commit that is no branch's last one is old work,
    and a commit with a PR, whatever its state, is that PR's to report.
    """
    read = read or gh
    for path in recent_references(events, now):
        try:
            for branch in read(f"{path}/branches-where-head"):
                name = branch["name"]
                if name not in DEFAULT_BRANCHES and not has_pr(path, name, read):
                    return name
        except subprocess.CalledProcessError as err:
            stderr = (err.stderr or "").strip()
            if not GONE.search(stderr):
                print(f"WARNING could not read {path}, so an issue it names may be held: "
                      f"{stderr[:200]}", file=sys.stderr)
    return ""


def has_pr(path: str, branch: str, read) -> bool:
    """True when a PR, open, merged or closed, has the commit at `path`.

    A commit's own `pulls` list leaves out a PR closed without merging, so the
    branch's PRs are read too.  They are matched by commit, because a thread
    reuses its branch name for one PR after another.
    """
    repo, sha = path.split("/commits/")
    if read(f"{path}/pulls"):
        return True
    owner = repo.split("/")[1]
    pulls = read(f"{repo}/pulls?state=all&head={owner}:{quote(branch, safe='')}")
    return any(pull["head"]["sha"] == sha for pull in pulls)


def split_by(found: list[dict], key: str) -> tuple[list[dict], list[dict]]:
    """(items with no `key`, items with one) from what `find_unowned` returned."""
    return [i for i in found if not i.get(key)], [i for i in found if i.get(key)]


def read_or_warn(read, path: str):
    """What `read` returns for `path`, or None after a warning when it fails."""
    try:
        return read(path)
    except subprocess.CalledProcessError as err:
        print(f"WARNING could not read {path}, so an issue under it may be on hold: "
              f"{(err.stderr or '').strip()[:200]}", file=sys.stderr)
        return None


def hold_on(row: dict, comments: list[str], read_issue, read_comments) -> str:
    """The written hold on `row` or on an issue above it, with where it is, or ''.

    A hold on a plan issue covers each of its sub-issues, so every parent is read.
    Comments that cannot be read do not stop the walk to the next parent.
    """
    seen, path = set(), ""
    while True:
        if path:
            row, comments = read_or_warn(read_issue, path), None
            if row is None:
                return ""
        sentence = written_hold(row.get("body"))
        if not sentence and comments is None:
            comments = [c["body"] for c in read_or_warn(read_comments, f"{path}/comments") or []]
        sentence = sentence or next(filter(None, map(written_hold, comments)), "")
        if sentence:
            return f"{row['html_url']}: {sentence}"
        parent = row.get("parent_issue_url")
        if not parent or parent in seen:
            return ""
        seen.add(parent)
        path = parent.split("api.github.com/")[-1]


def find_unowned(issues: list[dict], now: datetime, grace_minutes: int = 60,
                 include_p3: bool = False) -> list[dict]:
    """Return unowned issues, each with `overdue`, oldest-P1 first.

    P3 issues are included only with `include_p3`.

    Each input issue: repo, number, title, labels (names), created_at,
    open_pr_refs (count of linked open PRs), comments (body strings, oldest first).
    """
    out = []
    for issue in issues:
        labels = issue["labels"]
        rank = priority(labels)
        owed = "owed-followup" in labels
        if not wanted(labels, include_p3):
            continue
        if issue["open_pr_refs"] > 0:
            continue
        if is_claimed(issue["comments"]):
            continue
        age = (now - parse_time(issue["created_at"])).total_seconds() / 60
        overdue = (rank == 1 or owed) and age > grace_minutes
        out.append({**issue, "rank": rank or 3, "age_minutes": age, "overdue": overdue})
    return sorted(out, key=lambda i: (i["rank"], -i["age_minutes"]))


PER_PAGE = 100


def fetch_page(path: str, page: int) -> list:
    """One page, parsed on its own: no splicing of raw JSON.

    `gh api --paginate` follows Link headers that name repositories/{id}/...
    paths, which the cloud session proxy refuses with HTTP 403, so page
    explicitly.
    """
    joiner = "&" if "?" in path else "?"
    done = subprocess.run(
        ["gh", "api", "-X", "GET", f"{path}{joiner}per_page={PER_PAGE}&page={page}"],
        capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


@functools.lru_cache(maxsize=None)
def fetch_issue(path: str) -> dict:
    """One issue; cached, because a plan's sub-issues share their parent."""
    done = subprocess.run(["gh", "api", path], capture_output=True, text=True,
                          encoding="utf-8", check=True)
    return json.loads(done.stdout)


def gh(path: str) -> list:
    rows, page = [], 1
    while True:
        chunk = fetch_page(path, page)
        rows += chunk
        if len(chunk) < PER_PAGE:
            return rows
        page += 1


@functools.lru_cache(maxsize=None)
def fetch_parent_comments(path: str) -> list:
    """A parent's comments; cached for the same reason as `fetch_issue`."""
    return gh(path)


def load_repo(repo: str, include_p3: bool = False) -> list[dict]:
    issues = []
    rows = gh(f"repos/{ORG}/{repo}/issues?state=open")
    for row in rows:
        if "pull_request" in row:
            continue
        label_names = [label["name"] for label in row["labels"]]
        if not wanted(label_names, include_p3):
            continue
        comments = gh(f"repos/{ORG}/{repo}/issues/{row['number']}/comments")
        events = gh(f"repos/{ORG}/{repo}/issues/{row['number']}/timeline")
        refs = sum(
            1 for e in events
            if e.get("event") == "cross-referenced"
            and e["source"]["issue"].get("pull_request")
            and e["source"]["issue"]["state"] == "open"
        )
        bodies = [c["body"] for c in comments]
        owned = refs > 0 or is_claimed(bodies)
        held = "" if owned else held_branch(events, datetime.now(timezone.utc))
        hold = "" if owned else hold_on(row, bodies, fetch_issue, fetch_parent_comments)
        issues.append({"repo": repo, "number": row["number"], "title": row["title"],
                       "labels": label_names, "created_at": row["created_at"],
                       "open_pr_refs": refs, "comments": bodies, "held_branch": held,
                       "hold": hold})
    return issues


def unread_reason(stderr: str) -> str:
    """Why a repo could not be read. GitHub answers 404 for a missing item and a hidden one alike."""
    if "HTTP 404" in stderr:
        return "it, or one of its issues, does not exist or this token cannot see it"
    if "HTTP 403" in stderr:
        return "access was refused"
    return "the request failed"


def load(repos: list[str], include_p3: bool = False) -> tuple[list[dict], list[str]]:
    """Return (issues, repos that failed to load); one bad repo never hides the rest."""
    issues, failed = [], []
    for repo in repos:
        try:
            issues += load_repo(repo, include_p3)
        except subprocess.CalledProcessError as err:
            stderr = (err.stderr or "").strip()
            print(f"ERROR could not read {ORG}/{repo}: {unread_reason(stderr)}\n  {stderr[:300]}",
                  file=sys.stderr)
            failed.append(repo)
    return issues, failed


def exit_code(found: list[dict], any_unowned: bool = False) -> int:
    if any_unowned:
        return 1 if found else 0
    return 1 if any(i["overdue"] for i in found) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--grace-minutes", type=int, default=60)
    parser.add_argument("--repo", action="append", help="limit to these repos")
    parser.add_argument("--any", action="store_true",
                        help="include P3 and exit 1 on any unowned P1, P2, P3 or owed issue")
    args = parser.parse_args()
    issues, failed = load(args.repo or REPOS, args.any)
    found, on_hold = split_by(find_unowned(issues, datetime.now(timezone.utc),
                                           args.grace_minutes, args.any), "hold")
    found, held = split_by(found, "held_branch")
    for item in found:
        flag = "OVERDUE" if item["overdue"] else "unowned"
        print(f"{flag} P{item['rank']} {ORG}/{item['repo']}#{item['number']} "
              f"({int(item['age_minutes'])} min) {item['title']}")
    for item in held:
        print(f"held P{item['rank']} {ORG}/{item['repo']}#{item['number']} "
              f"by branch {item['held_branch']}, which has no PR: {item['title']}")
    for item in on_hold:
        print(f"on hold P{item['rank']} {ORG}/{item['repo']}#{item['number']} "
              f"{item['title']} -- {item['hold']}")
    if not found:
        print("No unowned issues in the priorities read.")
    # A finding in the repos that were read outranks an unread one (ai-config#5247).
    return exit_code(found, args.any) or (2 if failed else 0)


if __name__ == "__main__":
    sys.exit(main())

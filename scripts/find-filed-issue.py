#!/usr/bin/env python3
"""Look for an issue that already covers what you are about to file.

Run it before you file, with words the issue would use:

    python3 scripts/find-filed-issue.py -R <owner>/<repo> math_comments "code comments"

GitHub's issue search alone can miss a duplicate: on 2026-12-30 a search for
`math_comments` returned nothing while an issue filed 79 minutes earlier named
`math_comments.mjs` in its title (ai-config#7797). So this does two things:

1. It asks GitHub search for issues that hold every keyword, open or closed.
2. It reads the newest issues from the plain listing, which needs no search
   index, and looks for each keyword as a run of characters in the title and
   body, so `math_comments` finds `math_comments.mjs`.

It prints the matches, those with the most keywords first, then the titles of
the newest issues. Read those titles too: a duplicate can use none of your
words, and a run with no match does not show that no issue exists.

Exit 0 with or without matches, 2 when either half could not be read.
"""
import argparse
import json
import re
import subprocess
import sys
from urllib.parse import quote

PER_PAGE = 100


def fetch(path):
    """The parsed answer of `gh api PATH`; RuntimeError when it fails."""
    done = subprocess.run(["gh", "api", path], capture_output=True,
                          encoding="utf-8", errors="replace", check=False)
    if done.returncode:
        raise RuntimeError(f"gh api {path}: {done.stderr.strip()}")
    return json.loads(done.stdout)


def searched(repo, keywords):
    """`(total, issues)` GitHub search finds for all KEYWORDS, in every state."""
    phrases = [f'"{k}"' if " " in k else k for k in keywords]
    query = quote(" ".join([f"repo:{repo}", "is:issue", *phrases]))
    answer = fetch(f"search/issues?q={query}&per_page={PER_PAGE}")
    return answer["total_count"], answer["items"]


def newest(repo, count):
    """The COUNT newest issues in every state. The listing holds pull requests too."""
    found, page = [], 1
    while len(found) < count:
        batch = fetch(f"repos/{repo}/issues?state=all&sort=created&direction=desc"
                      f"&per_page={PER_PAGE}&page={page}")
        found += [i for i in batch if "pull_request" not in i]
        if len(batch) < PER_PAGE:
            break
        page += 1
    return found[:count]


def held(issue, keywords):
    """The KEYWORDS that appear in the issue's title or body, in any case."""
    text = f"{issue['title']}\n{issue['body'] or ''}".lower()
    return [k for k in keywords if k.lower() in text]


def line(issue):
    return f"#{issue['number']} ({issue['state']}, {issue['created_at'][:10]}) {issue['title']}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-R", "--repo", required=True, metavar="OWNER/REPO")
    parser.add_argument("--newest", type=int, default=100, metavar="N",
                        help="how many of the newest issues to read (default 100)")
    parser.add_argument("--titles", type=int, default=30, metavar="N",
                        help="how many of their titles to print (default 30)")
    parser.add_argument("keywords", nargs="+", help="quote a phrase to keep its words together")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[^/\s]+/[^/\s]+", args.repo):
        parser.error("--repo must be OWNER/REPO")
    if args.newest < 1:
        parser.error("--newest must be at least 1")
    keywords = [k for k in (k.strip() for k in args.keywords) if k]
    if not keywords:
        parser.error("give at least one keyword that is not blank")

    failed = False
    try:
        total, items = searched(args.repo, keywords)
        print(f"GitHub search: {total} issue(s) hold every keyword")
        for issue in items:
            print(f"  {line(issue)}")
        if total > len(items):
            print(f"  ... and {total - len(items)} more; add a keyword to narrow it")
    except (RuntimeError, OSError, ValueError) as err:
        failed = True
        print(f"find-filed-issue: the search did not run: {err}", file=sys.stderr)

    try:
        recent = newest(args.repo, args.newest)
    except (RuntimeError, OSError, ValueError) as err:
        print(f"find-filed-issue: the newest issues were not read: {err}", file=sys.stderr)
        return 2
    matches = [(issue, held(issue, keywords)) for issue in recent]
    matches = sorted((m for m in matches if m[1]), key=lambda m: -len(m[1]))
    print(f"\nNewest {len(recent)} issue(s): {len(matches)} hold a keyword")
    for issue, words in matches:
        print(f"  {line(issue)} [{', '.join(words)}]")
    print(f"\nTitles of the newest {len(recent[:args.titles])}, to read:")
    for issue in recent[:args.titles]:
        print(f"  {line(issue)}")
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

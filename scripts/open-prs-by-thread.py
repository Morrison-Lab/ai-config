#!/usr/bin/env python3
"""Print every Claude project thread that owns an open PR, with those PRs.

ai-config#6224. A thread owns a PR when the PR body's attribution block links
`thread=cmsg_...`. The hourly backlog routine runs this to find resolved
threads that still own an open PR, however long ago the thread started:
a `list_threads` page reads only the most recently started threads, so a read
that does not follow every cursor misses an old thread (mlg#336's thread, started
2026-11-09, sat resolved for twelve days).

Output is JSON: {"threads": {"cmsg_...": ["https://github.com/.../pull/N", ...]}}.
Exit 0 on a complete read, 2 when the read failed or was incomplete.

Usage: python3 scripts/open-prs-by-thread.py [--thread cmsg_...]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))

from thread_prs import ThreadPrsUnknown, gh_fetcher, open_prs_by_thread  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--thread", help="print only this thread's open PRs")
    args = parser.parse_args()
    try:
        owned = open_prs_by_thread(gh_fetcher(timeout=30))
    except ThreadPrsUnknown as exc:
        print(f"open-prs-by-thread: unknown: {exc}", file=sys.stderr)
        return 2
    if args.thread:
        owned = {args.thread: owned.get(args.thread, [])}
    print(json.dumps({"threads": owned}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Print every Claude project thread that owns an open PR, with those PRs.

ai-config#6224. A thread owns a PR when the PR body's attribution block links
`thread=cmsg_...`. The hourly backlog routine runs this to find resolved
threads that still own an open PR, however long ago the thread started:
a `list_threads` page reads only the most recently started threads, so a read
that does not follow every cursor misses an old thread (mlg#336's thread, started
2026-11-09, sat resolved for twelve days).

Output is JSON: {"threads": {"cmsg_...": ["https://github.com/.../pull/N", ...]}}.
With --mergeable each URL maps to GitHub's merge state, so a parked PR that
gained a merge conflict shows as "dirty" (ai-config#7706: qwx#45 sat in conflict
because the thread that owned it polled a hand-kept list that left it out).
Exit 0 on a complete read, 2 when the read failed or was incomplete,
which includes a merge state GitHub still answers as "unknown".

Usage: python3 scripts/open-prs-by-thread.py [--thread cmsg_... [--mergeable]]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))

from thread_prs import ThreadPrsUnknown, gh_fetcher, merge_state, open_prs_by_thread  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--thread", help="print only this thread's open PRs")
    parser.add_argument("--mergeable", action="store_true",
                        help="with --thread, also read each PR's merge state")
    args = parser.parse_args()
    if args.mergeable and not args.thread:
        parser.error("--mergeable needs --thread")
    fetch = gh_fetcher(timeout=30)
    try:
        owned = open_prs_by_thread(fetch)
        if args.thread:
            owned = {args.thread: owned.get(args.thread, [])}
        if args.mergeable:
            owned = {args.thread: {url: merge_state(fetch, url) for url in owned[args.thread]}}
    except ThreadPrsUnknown as exc:
        print(f"open-prs-by-thread: unknown: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"threads": owned}, indent=2, sort_keys=True))
    if args.mergeable:
        unread = [url for url, state in owned[args.thread].items() if state == "unknown"]
        if unread:
            print(f"open-prs-by-thread: merge state unknown, ask again: {', '.join(unread)}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

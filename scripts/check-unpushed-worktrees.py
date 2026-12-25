#!/usr/bin/env python3
"""List git worktrees that hold commits on no remote (ai-config#5902).

It reads every worktree of the repository, locked ones included, since an
abandoned agent worktree is locked and the cleanup skills skip those.
It only reports: whether the commits are wanted is for the reader to decide,
so it never pushes, unlocks or removes anything.
Work whose content is already on the remote's default branch is left out.
It does not fetch, so run `git fetch` first for a current answer.

Exit 0 when nothing is unpushed, 1 when something is, 2 when it cannot tell.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))
from unpushed_worktrees import describe, find_unpushed  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--min-age-days", type=int, default=0,
                    help="leave out work whose newest commit is younger than this")
    ap.add_argument("--json", action="store_true", help="print the rows as JSON")
    args = ap.parse_args()
    try:
        examined, rows = find_unpushed(args.repo, args.min_age_days)
    except (RuntimeError, OSError, ValueError) as err:
        print(f"check-unpushed-worktrees: {err}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rows, indent=1))
    else:
        for row in rows:
            print(describe(row))
        print(f"{len(rows)} of {examined} worktree(s) hold commits on no remote")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())

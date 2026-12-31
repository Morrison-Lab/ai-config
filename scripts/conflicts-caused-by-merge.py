#!/usr/bin/env python3
"""Say which open pull requests a merge put into conflict.

ai-config#7863: csci201#344 merged cleanly with its base before csci201#339
landed and conflicted after it, on files #339 changed or added. The written
test counted a conflict as caused only when the merge deleted or renamed the
path, so it called that one drift. This script asks the question directly: it
merges each head with the base as it was just before the merge, then with the
base just after it, and compares the two sets of conflicting paths.

    python3 scripts/conflicts-caused-by-merge.py <merge-commit> <head>...

A head is a pull request number, whose `refs/pull/<N>/head` is fetched from
--remote, or any ref or sha already here. Lines printed, one per head:

    CAUSED  the merge added these conflicting paths
    BEFORE  it conflicts, on the same paths as before the merge
    CLEAN   it merges cleanly with the base after the merge
    MERGED  its commits are already in the base after the merge

The base before is the merge's first parent. A rebase merge or a merge queue
lands several commits, so there pass --before with the base's older tip.

GitHub ignores `merge=union`, so the attributes in the tree are ignored here
too (`--attr-source`, git 2.41 or later).

Exit status: 0 when every head was compared, whatever was found; 2 when a
read failed, since a head that was not compared is not a clean one.
"""
import argparse
import subprocess
import sys
from typing import List, Optional, Set


class GitError(Exception):
    """A git command this comparison needs failed."""


def git(args: List[str], ok=(0,)) -> str:
    """The output of `git *args*`; any exit status outside *ok* is an error."""
    done = subprocess.run(["git", *args], capture_output=True,
                          encoding="utf-8", errors="replace")
    if done.returncode not in ok:
        raise GitError(f"git {' '.join(args)} exited {done.returncode}: "
                       f"{done.stderr.strip() or 'no message'}")
    return done.stdout


def commit(ref: str) -> str:
    return git(["rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}"]).strip()


def head_commit(head: str, remote: str) -> str:
    """The commit *head* names, fetching it when it is a pull request number."""
    number = head.lstrip("#")
    if not number.isdigit():
        return commit(head)
    git(["fetch", "--quiet", "--no-tags", remote, f"refs/pull/{number}/head"])
    return commit("FETCH_HEAD")


def conflicts(base: str, head: str, empty_tree: str) -> Set[str]:
    """The paths that conflict when *head* is merged with *base*."""
    out = git([f"--attr-source={empty_tree}", "merge-tree", "--write-tree",
               "--name-only", "--no-messages", "-z", base, head], ok=(0, 1))
    # The first field is the tree's id, and each one after it is a path.
    return {name for name in out.split("\0")[1:] if name}


def report(head: str, sha: str, before: str, after: str, empty_tree: str) -> str:
    """The line that says what the merge did to *head*."""
    if git(["merge-base", sha, after]).strip() == sha:
        return f"MERGED {head}"
    now = conflicts(after, sha, empty_tree)
    if not now:
        return f"CLEAN {head}"
    added = now - conflicts(before, sha, empty_tree)
    if added:
        return f"CAUSED {head}: {', '.join(sorted(added))}"
    return f"BEFORE {head}: {', '.join(sorted(now))}"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("merge", help="the merge or squash commit on the base branch")
    parser.add_argument("heads", nargs="+", help="pull request numbers, refs or shas")
    parser.add_argument("--before", help="the base's tip before the merge "
                                         "(default: the merge's first parent)")
    parser.add_argument("--remote", default="origin")
    args = parser.parse_args(argv)
    try:
        after = commit(args.merge)
        before = commit(args.before or f"{args.merge}^1")
        empty_tree = git(["hash-object", "-t", "tree", "/dev/null"]).strip()
    except GitError as exc:
        print(f"Could not start: {exc}", file=sys.stderr)
        return 2
    lines: List[str] = []
    failed = 0
    for head in args.heads:
        try:
            lines.append(report(head, head_commit(head, args.remote), before, after, empty_tree))
        except GitError as exc:
            failed += 1
            print(f"NOT COMPARED {head}: {exc}", file=sys.stderr)
    for line in lines:
        print(line)
    caused = sum(line.startswith("CAUSED") for line in lines)
    found = caused + sum(line.startswith("BEFORE") for line in lines)
    print(f"{len(lines)} of {len(args.heads)} compared: {found} conflict with "
          f"{after[:8]}, {caused} because of it")
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

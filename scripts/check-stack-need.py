#!/usr/bin/env python3
"""Say whether a stacked branch needs the branch it is stacked on.

    python3 scripts/check-stack-need.py <base-branch> <stacked-branch> [--main REF]

Runs the mechanical half of the gate in `skills/stack-prs/SKILL.md`, from local
refs only, so fetch first. An unneeded stack makes one pull request wait for
another's merge and rebuild (ai-config#5605).

Verdicts:

- NEEDED (exit 0): the stacked branch's own changes conflict with main, or they
  use a name that the base branch adds and main does not have.
- UNDECIDED (exit 0, with a warning): neither, but both branches edit the same
  file, which git can merge silently and wrongly, or the stacked branch uses a
  word that main has and the base branch now defines: a function, class, keyword
  parameter, top-level variable, heading anchor or new file's name. Read those.
- NOT NEEDED (exit 1): none of these, or the base is already in main. Read both
  diffs once more, then point the pull request at main.

A ref that git cannot read, or a branch with no changes, exits 2.

A "name" is any word of three or more characters, hyphens and underscores
included, on a line the base branch adds or in the path of a file it adds. So
an unrelated new word that both branches use also reads as NEEDED, and a claim
in prose that shares no new word with the base reads as NOT NEEDED. So does a
stacked branch that needs only something the base deletes, a one- or two-letter
name, or a parameter on a later line of a signature. NOT NEEDED means that no
link was found, not that none exists.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import PurePosixPath

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{2,}")
DEFINED = re.compile(r"^\s*(?:async\s+)?(?:def|class|function)\s+([\w.]+)"
                     r"|^([\w.]+)\s*(?:=(?!=)|<-|\(\)\s*\{|:\s*[\w.]+(?:\[[^=]*\])?(?:\s*\|\s*[\w.]+)*\s*=(?!=))")
SIGNATURE = re.compile(r"^\s*(?:async\s+)?(?:def|function)\b|\bfunction\s*\(")
KEYWORD = re.compile(r"[(,]\s*(\w+)\s*(?::[^,=]*)?=(?!=)")
HEADING = re.compile(r"^#{1,6}\s+(.+)")


class GitError(Exception):
    """A git command that this check depends on failed."""


def git(*args, ok=(0,)):
    """(exit code, stdout) of a git command; GitError on any other exit code."""
    done = subprocess.run(["git", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode not in ok:
        raise GitError(done.stderr.strip() or f"git {args[0]} failed")
    return done.returncode, done.stdout


def names(text):
    return {found.rstrip("-") for found in NAME.findall(text)}


def definitions(lines, added_paths):
    """Names that LINES define, heading anchors included, and new files' stems."""
    found = {PurePosixPath(path).stem for path in added_paths}
    for line in lines:
        defined = DEFINED.match(line)
        if defined:
            found.add(defined.group(1) or defined.group(2))
        if SIGNATURE.search(line):
            found.update(KEYWORD.findall(line))
        heading = HEADING.match(line)
        if heading:
            words = re.sub(r"[^\w\s-]", "", heading.group(1).lower())
            found.add("-".join(words.split()))
    return found


def changes(start, end):
    """(changed paths, names added, names defined) from START to END."""
    paths = git("diff", "--no-renames", "--name-only", "-z", start, end)[1]
    added_paths = git("diff", "--no-renames", "--name-only", "-z",
                      "--diff-filter=A", start, end)[1]
    lines, in_hunk = [], False
    diff = git("diff", "--no-renames", "--no-color", "--no-ext-diff", "-U0",
               start, end)[1]
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            lines.append(line[1:])
    return (set(paths.split("\0")) - {""},
            names("\n".join(lines) + "\n" + added_paths.replace("\0", "\n")),
            definitions(lines, set(added_paths.split("\0")) - {""}))


def missing_from(ref, wanted):
    """The WANTED names that occur nowhere in the tree at REF."""
    if not wanted:
        return set()
    hits = git("grep", "-h", "-I", "-e", ".", ref, ok=(0, 1))[1]
    paths = git("ls-tree", "-r", "--name-only", ref)[1]
    return wanted - names(hits) - names(paths)


def judge(main, base, top):
    """(exit code, report lines) for TOP stacked on BASE."""
    base_start = git("merge-base", main, base)[1].strip()
    top_start = git("merge-base", base, top)[1].strip()
    if base_start == git("rev-parse", f"{base}^{{commit}}")[1].strip():
        return 1, [f"NOT NEEDED: {base} is already in {main}."]
    base_paths, base_names, base_defines = changes(base_start, base)
    top_paths, top_names, _ = changes(top_start, top)
    for label, paths in ((base, base_paths), (top, top_paths)):
        if not paths:
            raise GitError(f"{label} changes no file, so there is nothing to compare")
    if git("merge-tree", "--write-tree", f"--merge-base={top_start}", main, top,
           ok=(0, 1))[0]:
        return 0, [f"NEEDED: {top} conflicts with {main} without {base} (Test B)."]
    used = sorted(missing_from(main, base_names & top_names))
    if used:
        more = f" and {len(used) - 10} more" if len(used) > 10 else ""
        return 0, [f"NEEDED: {top} uses names that {base} adds and {main} lacks "
                   f"(Test A): {', '.join(used[:10])}{more}."]
    shared = sorted(base_paths & top_paths)
    if shared:
        return 0, [f"::warning::UNDECIDED: {top} merges onto {main} alone, but both "
                   f"branches edit {', '.join(shared)}. Read those hunks (Test B)."]
    redefined = sorted(base_defines & top_names)
    if redefined:
        return 0, [f"::warning::UNDECIDED: {top} uses words that {main} has but "
                   f"{base} defines: {', '.join(redefined[:10])}. "
                   f"Read those uses (Test A)."]
    return 1, [f"NOT NEEDED: {top} merges onto {main} without {base}, uses no name "
               f"that {base} defines or that {main} lacks, and shares no file with it.",
               f"Read both diffs, then point the pull request at {main} unless it "
               f"depends on what {base} says or deletes."]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("base", help="the branch it is stacked on, e.g. origin/a")
    parser.add_argument("top", help="the stacked branch, e.g. origin/b")
    parser.add_argument("--main", default="origin/main", help="default: origin/main")
    args = parser.parse_args(argv)
    try:
        code, report = judge(args.main, args.base, args.top)
    except GitError as exc:
        print(f"cannot decide: {exc}", file=sys.stderr)
        return 2
    print("\n".join(report))
    return code


if __name__ == "__main__":
    sys.exit(main())

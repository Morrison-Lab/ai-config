#!/usr/bin/env python3
"""Find a phrase in tracked files even where it wraps over a line break.

This corpus breaks its lines at clauses, so `git grep "a phrase of six words"`
often finds nothing where the phrase is present (ai-config#1772). Between two
words this search accepts any run of spaces, line breaks and Markdown marks
(emphasis, backticks, and the `>` or `#` that opens a quoted or comment line).

Usage: scripts/find-phrase.py [-i] "the phrase" [pathspec ...]

The pathspecs are git's, and the default is `*.md`. Prints `path:line` and the
matched text, then how many files were read. Exits 1 when nothing matches and
2 when no file matched the pathspecs.
"""
import argparse
import re
import subprocess
import sys

GAP = r"[\s*_`>#]+"


def pattern(phrase: str, ignore_case: bool = False) -> re.Pattern:
    """The phrase, with every gap between words loosened."""
    return re.compile(GAP.join(map(re.escape, phrase.split())),
                      re.I if ignore_case else 0)


def matches(rx: re.Pattern, text: str) -> list[tuple[int, str]]:
    """The line each match starts on, and the match on one line."""
    return [(text.count("\n", 0, hit.start()) + 1, " ".join(hit.group().split()))
            for hit in rx.finditer(text)]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("phrase")
    parser.add_argument("pathspec", nargs="*", default=["*.md"])
    parser.add_argument("-i", "--ignore-case", action="store_true")
    args = parser.parse_args(argv)
    if not args.phrase.strip():
        parser.error("the phrase is empty")
    listed = subprocess.run(["git", "ls-files", "-z", "--", *args.pathspec],
                            capture_output=True, encoding="utf-8", errors="surrogateescape", check=True)
    paths = [path for path in listed.stdout.split("\0") if path]
    if not paths:
        print(f"no tracked file matches {args.pathspec}", file=sys.stderr)
        return 2
    rx, found, read = pattern(args.phrase, args.ignore_case), 0, 0
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except (FileNotFoundError, IsADirectoryError):  # deleted, or a submodule
            continue
        read += 1
        for line, shown in matches(rx, text):
            found += 1
            print(f"{path}:{line}: {shown}")
    print(f"{found} match(es) in {read} file(s) read", file=sys.stderr)
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Fail when a branch adds a writing fragment that does not link its psw section.

psw holds the official wording of each writing rule, and the matching file in
shared/writing/ links to it (Ezra, 2026-12-26, ai-config#7506). The rule is in
shared/workflow/global-by-default.md; this is the half a diff can decide.

A branch *adds a writing fragment* when it adds a `.md` file directly under
`shared/writing/`, or moves one there from another directory, that is not a
`.cases.md` or `.rationale.md` companion. A file renamed inside the directory
is not new. Such a file must hold one of:

- a link to a psw section, `https://morrison-lab.github.io/psw/chapters/<page>.html#<id>`;
- `<!-- psw-home: none: <reason> -->`, for a file about agent behaviour only,
  or one whose rule another guide holds, such as pdv for figures.

It does not see a rule added to a file that already exists, and it does not
open the link, so a reviewer compares the two texts.

Usage:
    python3 scripts/check-psw-home.py [BASE]    # BASE defaults to origin/main

Exit codes: 0 clean, 1 a file lacks both, 2 the diff could not be read.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "check-common"))
import diffscope  # noqa: E402

FRAGMENT = re.compile(r"^shared/writing/[^/]+(?<!\.cases)(?<!\.rationale)\.md$")
SECTION_LINK = re.compile(r"https://morrison-lab\.github\.io/psw/chapters/[\w-]+\.html#[\w-]+")
NO_HOME = re.compile(r"<!-- psw-home: none: [^\s<>-][^\n]* -->")


def has_home(text: str) -> bool:
    """Whether the text links a psw section or says why there is none."""
    return bool(SECTION_LINK.search(text) or NO_HOME.search(text))


def main(argv: list[str]) -> int:
    base = argv[1] if len(argv) > 1 else "origin/main"
    fork = diffscope.run_git(["merge-base", base, "HEAD"])
    # The path limit makes a move from another directory count as an addition.
    added = fork and diffscope.git_paths(
        ["diff", "--name-only", "-M", "--diff-filter=A", fork.strip(), "HEAD", "--", ":/shared/writing"])
    if not fork or added is None:
        print(f"check-psw-home: cannot diff against {base}")
        return 2
    fragments = [path for path in added if FRAGMENT.match(path)]
    # Read the committed text, since the list of files comes from the commit.
    missing = [path for path in fragments
               if not has_home(diffscope.run_git(["show", f"HEAD:{path}"]) or "")]
    for path in missing:
        print(f"{path}: link the psw section that states this rule, as "
              "https://morrison-lab.github.io/psw/chapters/<page>.html#<id>, or add "
              "`<!-- psw-home: none: <reason> -->`. See shared/workflow/global-by-default.md.")
    print(f"examined {len(fragments)} new writing file(s) against {base}: {len(missing)} finding(s)")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

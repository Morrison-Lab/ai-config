#!/usr/bin/env python3
"""Flag a note that copies a code constant whose value has since changed (ai-config#6534).

On 2026-12-05 an lds project note said the pre-push size hook capped a PR at
10 files. `hooks/no-oversized-pr-push.py` had said `MAX_FILES = 40` since at
least 2026-12-02. The note had copied a value that lives in code, so it went
stale when the code changed, and nothing noticed.

The rule (`shared/workflow/live-state-over-notes.md`) is to name the file and
the constant instead of copying the value. This script is the audit for notes
that copy one anyway: for each line of a note that names a repository file
(`hooks/x.py`, `scripts/y.sh`) and states an upper-case constant with a number
(`MAX_FILES = 10`, `` `MAX_FILES` is 10 ``, `MAX_FILES: 10`), it reads the
constant's assignment in that file and reports a mismatch. A past-tense record
("MAX_FILES was 10 on 2026-11-21") does not match the pattern, so a dated
history passes.

It compares numbers only, the caps, thresholds and counts that go stale. A
name the file does not assign is skipped: on this repo's memories that is
almost always an environment variable set on a command (`ALLOW_X=1 git push`)
or a label such as `FAIL:`, not a copied constant. A value written in words
("caps a PR at ten files") names no constant, so it cannot be compared; the
policy, not this script, covers that case.

Exit 0 when every stated number matches, 1 on a mismatch, 2 when a note path
is missing.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

FILE_REF = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)+[\w.-]+\.(?:py|sh|R|yml|yaml|js|ts))\b")
STATED = re.compile(
    r"`?\b([A-Z][A-Z0-9_]{2,})\b`?\s*(?:=|:|\bis\b|\bof\b)\s*`?(-?[\d_]+(?:\.\d+)?)\b"
)
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
ASSIGN = r"^\s*(?:export\s+|readonly\s+|const\s+|let\s+)?{name}\s*(?::\s*[\w\[\], .|]+)?=\s*(.+?)\s*(?:#.*)?$"


def normalize(value: str) -> str:
    """Strip quotes, a trailing period, and digit-group underscores."""
    value = value.strip().strip("\"'`").rstrip(".,;")
    if re.fullmatch(r"-?[\d_]+(?:\.\d+)?", value):
        value = value.replace("_", "")
    return value


def defined_value(path: Path, name: str) -> str | None:
    """The value the first assignment of `name` in `path` gives, if any."""
    pattern = re.compile(ASSIGN.format(name=re.escape(name)))
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = pattern.match(line)
        if match:
            return normalize(match.group(1))
    return None


def audit(note: Path, root: Path) -> list[str]:
    """Mismatch messages for one note."""
    problems = []
    lines = note.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        files = [root / ref for ref in FILE_REF.findall(line)]
        files = [f for f in files if f.is_file()]
        if not files:
            continue
        for name, stated in STATED.findall(line):
            stated = normalize(stated)
            found = [(f, defined_value(f, name)) for f in files]
            found = [(f, v) for f, v in found if v is not None and NUMBER.fullmatch(v)]
            if found and all(v != stated for _, v in found):
                f, v = found[0]
                problems.append(
                    f"{note}:{number}: note says {name} = {stated}, "
                    f"{f.relative_to(root)} says {v}; name the constant instead of copying it"
                )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("notes", nargs="*", type=Path, help="note files (default: memories/*.md)")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="the repository the notes' file paths are relative to (default: this repo)",
    )
    args = parser.parse_args(argv)
    notes = args.notes or sorted((args.root / "memories").glob("*.md"))
    missing = [n for n in notes if not n.is_file()]
    if missing:
        for note in missing:
            print(f"error: no note at {note}", file=sys.stderr)
        return 2
    problems = [p for note in notes for p in audit(note, args.root)]
    for problem in problems:
        print(problem)
    print(f"checked {len(notes)} notes: {len(problems)} copied constants out of date")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

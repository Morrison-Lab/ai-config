#!/usr/bin/env python3
"""Check that every correction in the registry names its three layers.

Ezra, 2026-12-02: "why aren't you practicing defense in depth consistently?"
The rule is shared/workflow/layer-every-correction.md: every correction or new
rule from Ezra gets a written policy, an automated gate and an audit. The
registry memories/correction-layers.csv lists each correction with one cell
per layer. A cell holds one of:

  - a path in this repository, optionally with a #anchor, for a layer that
    exists (the anchor is checked against the Markdown file's headings);
  - an issue or PR reference such as ai-config#6324 or Morrison-Lab/gha#2272,
    for a layer that is filed or in review but not yet on main;
  - in the gate column only, "none: <reason>", for a miss no computation can
    see.

Exit 0 when every row is well formed, 1 when any row is not or the registry
has no rows, and 2 when the registry cannot be read, so the gate cannot pass
without having looked. `--self-test` pins each branch against a vacuous pass.
"""
import argparse
import csv
import io
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REGISTRY = REPO / "memories" / "correction-layers.csv"
COLUMNS = ["date", "correction", "policy", "gate", "audit"]
LAYERS = ["policy", "gate", "audit"]
REF_RE = re.compile(r"^(?:[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+#\d+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NONE_PREFIX = "none:"


def slugify(heading):
    """Return GitHub's anchor for a Markdown heading."""
    text = heading.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors_in(path):
    """Return the set of heading anchors in a Markdown file."""
    anchors = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
        if match:
            anchors.add(slugify(match.group(1)))
    return anchors


def check_cell(column, value, root):
    """Return a problem string, or None when the cell is well formed."""
    if not value.strip():
        return f"{column} is empty"
    if value.startswith(NONE_PREFIX):
        if column != "gate":
            return f"{column} cannot be 'none:'; only the gate column can"
        if not value[len(NONE_PREFIX):].strip():
            return "gate 'none:' gives no reason"
        return None
    if REF_RE.match(value):
        return None
    path_part, _, anchor = value.partition("#")
    target = root / path_part
    if not target.is_file():
        return f"{column} names {path_part}, which does not exist"
    if anchor and target.suffix == ".md" and anchor not in anchors_in(target):
        return f"{column} names #{anchor}, which no heading in {path_part} makes"
    return None


def check_text(text, root):
    """Return (rows_checked, problems) for the registry's text."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != COLUMNS:
        return 0, [f"header is {reader.fieldnames}, expected {COLUMNS}"]
    problems = []
    rows = 0
    for lineno, row in enumerate(reader, start=2):
        rows += 1
        if not DATE_RE.match(row["date"] or ""):
            problems.append(f"line {lineno}: date {row['date']!r} is not YYYY-MM-DD")
        if not (row["correction"] or "").strip():
            problems.append(f"line {lineno}: correction is empty")
        for column in LAYERS:
            problem = check_cell(column, row[column] or "", root)
            if problem:
                problems.append(f"line {lineno}: {problem}")
    if rows == 0:
        problems.append("registry has no rows")
    return rows, problems


def self_test():
    """Run each branch on a known input; return 0 when all behave."""
    header = ",".join(COLUMNS) + "\n"
    page = "shared/workflow/layer-every-correction.md"
    cases = [
        (header + "2026-12-02,ok,scripts/check-correction-layers.py,"
         "none: not decidable,ai-config#1\n", 0),
        (header + f"2026-12-02,x,{page}#the-registry,"
         "Morrison-Lab/gha#2,ai-config#1\n", 0),
        (header, 1),
        ("a,b\n1,2\n", 1),
        (header + "2026-12-02,x,,ai-config#1,ai-config#1\n", 1),
        (header + "2026-12-02,x,ai-config#1,none:,ai-config#1\n", 1),
        (header + "2026-12-02,x,ai-config#1,ai-config#1,none: why\n", 1),
        (header + "2026-12-02,x,no/such/file.md,ai-config#1,ai-config#1\n", 1),
        (header + f"2026-12-02,x,{page}#no-such-heading,"
         "ai-config#1,ai-config#1\n", 1),
        (header + "Dec 2,x,ai-config#1,ai-config#1,ai-config#1\n", 1),
    ]
    failed = 0
    for i, (text, want) in enumerate(cases):
        _, problems = check_text(text, REPO)
        got = 1 if problems else 0
        if got != want:
            failed += 1
            print(f"self-test case {i}: expected {want}, got {got}: {problems}")
    if failed:
        return 1
    print(f"self-test: {len(cases)} cases passed")
    return 0


def main():
    """Check the registry, or run the self-test."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    try:
        text = args.registry.read_text(encoding="utf-8")
    except OSError as err:
        print(f"cannot read {args.registry}: {err}", file=sys.stderr)
        return 2
    rows, problems = check_text(text, REPO)
    for problem in problems:
        print(f"{args.registry.name}: {problem}")
    if problems:
        print(
            "Each correction needs a policy, a gate and an audit: "
            "see shared/workflow/layer-every-correction.md"
        )
        return 1
    print(f"{rows} corrections checked, each names three layers")
    return 0


if __name__ == "__main__":
    sys.exit(main())

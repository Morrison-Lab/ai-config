#!/usr/bin/env python3
"""Find two mechanical definition-div defects in Quarto notes.

Both checks were hand-run one-liners in
shared/writing/informal-definitions.md; ai-config#894 promoted them to a
tested script so they are executed rather than only read.

``operators``  (shape 4) reports each ``#def-`` div whose own lines carry
               more than one defining operator.  Lines inside a nested div
               (a callout, a Source note) are skipped, a nested definition
               div is counted on its own, and fenced code blocks are skipped
               by CommonMark's rules (scripts/lib/fences.py), so ``:=`` in a
               code chunk is not a hit.  An unclosed fence is reported on
               stderr, and the lines after it are checked as prose.

``repeated-displays``  (shape 5, the mechanical case) lists display-math
               bodies that occur more than once in a rendered HTML page,
               ignoring the ``\\tag{N}`` Quarto adds to labelled displays.
               Run it on ``_site/<page>.html``, not the source, because a
               page assembled from include files repeats across files.

``predicate``  (shape 6) reports each ``#def-`` div whose defining sentence
               says what the term does rather than what it is: after the
               first bold term, an action verb ("assigns", "maps",
               "returns") comes before any copula ("is", "are", "means").
               Inline math, link targets and citations are stripped first,
               so ``[assigns](#rem-x)`` still counts as "assigns".

A hit is a candidate for a human to read, not a finding.  Exit status: 0
when nothing is reported, 1 when something is, 2 on a usage or read error.
Each run prints how much it examined, so an empty report can be told apart
from a run that read nothing.
"""
from __future__ import annotations

import argparse
import collections
import html
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from fences import find_fence_spans  # noqa: E402

DEFAULT_OPS = r"\\eqdef|\\triangleq|:=|\\coloneqq"
DIV_CLOSE_RE = re.compile(r"^:::+ *$")
DIV_OPEN_RE = re.compile(r"^:::+")
DEF_ID_RE = re.compile(r"#(def-[A-Za-z0-9_-]+)")
DISPLAY_RE = re.compile(r"<span class=.math display.>(.*?)</span>", re.S)
TAG_RE = re.compile(r"\\tag\{[^}]*\}")
WHITESPACE_RE = re.compile(r"\s+")
BOLD_RE = re.compile(r"\*\*[^*]+\*\*")
COPULA_RE = re.compile(r"\b(is|are|means|refers to|consists of)\b|\\eqdef|\\coloneqq|:=")
# Third-person verbs that say what a term does; extend when a review finds another.
ACTION_RE = re.compile(
    r"\b(assigns|maps|sends|takes|returns|computes|outputs|produces|"
    r"associates|transforms|measures|counts|tells|says|describes|"
    r"determines|gives|yields|converts|turns)\b"
)
# The definiendum is a noun phrase: an article, then the bold term.
NOUN_LEAD_RE = re.compile(r"^\s*(A|An|The)\s+\*\*")
SENTENCE_END_RE = re.compile(r"\.(\s|$)|:\s*$", re.M)
INLINE_MATH_RE = re.compile(r"\$[^$]*\$")
LINK_TARGET_RE = re.compile(r"\]\([^)]*\)")
CITATION_RE = re.compile(r"\[[^\]]*@[^\]]*\]")


@dataclass
class _Div:
    def_id: str
    line: int
    count: int = 0


def count_operators(
    text: str, ops: re.Pattern[str]
) -> tuple[list[tuple[int, str, int]], int, int | None]:
    """Return (hits, divs, unclosed) for one file's text.

    ``hits`` holds (line, def_id, count) for each definition div with more
    than one operator; ``divs`` is how many definition divs were examined;
    ``unclosed`` is the 1-based line of an unclosed code fence, or None.
    """
    fenced, _, orphans = find_fence_spans(text, swallow_unclosed=False)
    unclosed = min(orphans) + 1 if orphans else None
    stack: list[_Div] = []
    hits: list[tuple[int, str, int]] = []
    divs = 0
    for index, raw in enumerate(text.split("\n")):
        number = index + 1
        line = raw.rstrip("\r")
        if index in fenced or index in orphans:
            continue
        if DIV_CLOSE_RE.match(line):
            if stack:
                div = stack.pop()
                if div.def_id and div.count > 1:
                    hits.append((div.line, div.def_id, div.count))
            continue
        if DIV_OPEN_RE.match(line):
            found = DEF_ID_RE.search(line)
            def_id = found.group(1) if found else ""
            divs += bool(def_id)
            stack.append(_Div(def_id, number))
            continue
        if stack and stack[-1].def_id:
            stack[-1].count += len(ops.findall(line))
    hits.sort()
    return hits, divs, unclosed


def _prose(text: str) -> str:
    text = CITATION_RE.sub(" ", text)
    text = LINK_TARGET_RE.sub("]", text)
    return INLINE_MATH_RE.sub(" ", text)


def action_predicates(text: str) -> tuple[list[tuple[int, str, str, int]], int]:
    """Return (hits, divs): definition divs that define by behaviour.

    ``hits`` holds (line, def_id, verb, end) for each definition div whose
    first bold term is followed by an action verb before any copula;
    ``line`` and ``end`` are the 1-based lines of its opener and closer.
    Only the div's own prose counts: headings, display math, fenced code
    and nested divs are skipped.
    """
    fenced, _, orphans = find_fence_spans(text, swallow_unclosed=False)
    stack: list[tuple[str, int, list[str]]] = []
    hits: list[tuple[int, str, str, int]] = []
    divs = 0
    in_display = False
    for index, raw in enumerate(text.split("\n")):
        line = raw.rstrip("\r")
        if index in fenced or index in orphans:
            continue
        if line.count("$$") % 2:
            in_display = not in_display
            continue
        if in_display or line.lstrip().startswith("$$"):
            continue
        if DIV_CLOSE_RE.match(line):
            if stack:
                def_id, start, body = stack.pop()
                if def_id:
                    verb = _first_action("\n".join(body))
                    if verb:
                        hits.append((start, def_id, verb, index + 1))
            continue
        if DIV_OPEN_RE.match(line):
            found = DEF_ID_RE.search(line)
            def_id = found.group(1) if found else ""
            divs += bool(def_id)
            stack.append((def_id, index + 1, []))
            continue
        if stack and stack[-1][0] and not line.startswith("#"):
            stack[-1][2].append(line)
    hits.sort()
    return hits, divs


def _first_action(body: str) -> str:
    """Return the action verb of a noun definition's first sentence, or ""."""
    body = body.lstrip("\n")
    if not NOUN_LEAD_RE.match(body):
        return ""
    bold = BOLD_RE.search(body)
    if not bold:
        return ""
    rest = _prose(body[bold.end():])
    end = SENTENCE_END_RE.search(rest)
    if end:
        rest = rest[:end.start()]
    action = ACTION_RE.search(rest)
    if not action:
        return ""
    copula = COPULA_RE.search(rest)
    if copula and copula.start() < action.start():
        return ""
    return action.group(0)


def repeated_displays(page: str) -> tuple[list[tuple[int, str]], int]:
    """Return (repeats, displays) for one rendered HTML page."""
    seen: collections.Counter[str] = collections.Counter()
    for match in DISPLAY_RE.finditer(page):
        body = TAG_RE.sub("", html.unescape(match.group(1)))
        seen[WHITESPACE_RE.sub("", body)] += 1
    repeats = [(count, body) for body, count in seen.items() if count > 1]
    return repeats, sum(seen.values())


def _read(path: Path) -> str:
    # utf-8-sig drops a byte-order mark, which would hide a div opener on line 1.
    return path.read_text(encoding="utf-8-sig")


def run_operators(paths: list[Path], ops: str) -> int:
    pattern = re.compile(ops)
    total_divs = 0
    reported = 0
    for path in paths:
        hits, divs, unclosed = count_operators(_read(path), pattern)
        total_divs += divs
        if unclosed is not None:
            print(f"warning: {path}:{unclosed}: unclosed code fence; the lines after it were checked as prose", file=sys.stderr)
        for line, def_id, count in hits:
            print(f"{path}:{line}: {def_id}: {count} definitions")
            reported += 1
    print(f"examined {total_divs} definition div(s) in {len(paths)} file(s); {reported} reported", file=sys.stderr)
    return 1 if reported else 0


def run_repeated(paths: list[Path]) -> int:
    total = 0
    reported = 0
    for path in paths:
        repeats, displays = repeated_displays(_read(path))
        total += displays
        for count, body in repeats:
            print(f"{path}: {count}x {body[:70]}")
            reported += 1
    print(f"examined {total} display(s) in {len(paths)} file(s); {reported} reported", file=sys.stderr)
    return 1 if reported else 0


def run_predicate(paths: list[Path]) -> int:
    total_divs = 0
    reported = 0
    for path in paths:
        hits, divs = action_predicates(_read(path))
        total_divs += divs
        for line, def_id, verb, _end in hits:
            print(f"{path}:{line}: {def_id}: defines by what it does ('{verb}' before 'is')")
            reported += 1
    print(f"examined {total_divs} definition div(s) in {len(paths)} file(s); {reported} reported", file=sys.stderr)
    return 1 if reported else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    ops = sub.add_parser("operators", help="definition divs with more than one defining operator")
    ops.add_argument("--ops", default=DEFAULT_OPS, help=f"regular expression for a defining operator (default: {DEFAULT_OPS})")
    ops.add_argument("paths", nargs="+", type=Path)
    rep = sub.add_parser("repeated-displays", help="display math repeated within a rendered HTML page")
    rep.add_argument("paths", nargs="+", type=Path)
    pred = sub.add_parser("predicate", help="definition divs that say what the term does, not what it is")
    pred.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "operators":
            return run_operators(args.paths, args.ops)
        if args.command == "predicate":
            return run_predicate(args.paths)
        return run_repeated(args.paths)
    except (OSError, UnicodeDecodeError, re.error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

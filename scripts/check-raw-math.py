#!/usr/bin/env python3
"""Lint: flag raw LaTeX math notation where a shared semantic macro exists.

Usage:
    python3 scripts/check-raw-math.py [--macros PATH] FILE_OR_DIR [...]

Scans `.qmd`, `.Rmd`, `.tex`, `.md`, `.R`, `.Rd`, `.Rnw` and `.ipynb` files
(directories recursively) for hand-spelled operators such as
`\\mathbb{E}`, `\\operatorname{Var}` or `\\text{logit}`, and names the macro
from the shared macros library (`Morrison-Lab/macros`) to use instead.
In Markdown-like files, fenced code blocks and inline code spans are
skipped, so prose can quote a raw form.

`--macros` points at the library's `macros.qmd`, whose zero-argument
`\\operatorname` macros then extend the built-in rules. Without it, the lint
uses, for each path, the macros submodule that the path's own git repository
declares in `.gitmodules` (found by its URL, so `latex-macros/` and
`macros/` both work, and read from the submodule's git clone when it is not
checked out), as the write-time hook does (ai-config#4794). For a path whose
repository declares none, it looks for exactly one `macros/macros.qmd` under
the current directory; when it finds several, it stops and asks for `--macros`.

Each raw Greek letter (`\\Sigma`, `\\delta`) gets one `advisory:` line per file.
Those lines never change the exit status, because a passage that discusses the
notation itself may write the letter. `\\pi` is not listed, since it is usually
the constant.

Exit status: 0 when nothing is found, 1 when raw notation is found, 2 on a
usage or read error. The rule is in `skills/use-math-macros/SKILL.md`
(ai-config#4221).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from raw_math import (  # noqa: E402
    MATH_SUFFIXES, find_greek, find_raw, is_library, is_markdown, load_rules,
    read_macros_library)

SKIP_DIRS = {".git", "_site", "_freeze", ".quarto", "node_modules", "renv"}


def _walk(root: Path):
    """Yield regular files under root, never descending into SKIP_DIRS.

    Symlinked directories are not followed. A directory that cannot be
    listed raises OSError (exit 2) rather than being skipped silently.
    """
    def fail(exc: OSError):
        raise exc

    for dirpath, dirnames, filenames in os.walk(root, onerror=fail):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            f = Path(dirpath) / name
            if f.is_file():  # skips dangling symlinks and other non-regular entries
                yield f


def iter_files(paths):
    for p in paths:
        if p.is_dir():
            for f in _walk(p):
                if f.suffix.lower() in MATH_SUFFIXES:
                    yield f
        elif p.is_file():
            yield p
        else:
            raise FileNotFoundError(f"{p}: no such file or directory")


class AmbiguousMacros(Exception):
    pass


def default_macros(root: Path) -> Path | None:
    found = [f for f in _walk(root)
             if f.name == "macros.qmd" and f.parent.name == "macros"]
    distinct = sorted({f.resolve() for f in found})
    if len(distinct) > 1:
        raise AmbiguousMacros(", ".join(str(f) for f in distinct))
    return distinct[0] if distinct else None


def rules_by_path(paths: list[Path], macros: Path | None) -> tuple[list[dict], list[str]]:
    """(the rules for each of `paths`, the libraries they came from)."""
    if macros is not None:
        return [load_rules(macros)] * len(paths), [str(macros)]
    rules, sources = [], []
    fallback = None  # looked up once, and only for a path that needs it
    for path in paths:
        found = read_macros_library(path, budget=30)
        if found is None:
            if fallback is None:
                lib = default_macros(Path.cwd())
                fallback = load_rules(lib), lib
            path_rules, source = fallback
        else:
            source, text = found
            path_rules = load_rules(macros_text=text)
        rules.append(path_rules)
        if source and str(source) not in sources:
            sources.append(str(source))
    return rules, sources


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--macros", type=Path, default=None,
                    help="the macros library's macros.qmd")
    args = ap.parse_args(argv)

    if args.macros is not None and not args.macros.is_file():
        print(f"check-raw-math: --macros {args.macros} is not a file", file=sys.stderr)
        return 2
    # The library is decoded strictly: a rule derived from a mis-decoded
    # definition would be wrong, so a bad library is a read error (exit 2).
    # Scanned files use errors="replace", since a stray byte cannot fake a hit.
    try:
        path_rules, macros = rules_by_path(args.paths, args.macros)
        files = [(f, rules) for path, rules in zip(args.paths, path_rules)
                 for f in iter_files([path])]
    except AmbiguousMacros as exc:
        print(f"check-raw-math: several macros libraries found ({exc}); "
              "pass --macros", file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError) as exc:
        print(f"check-raw-math: {exc}", file=sys.stderr)
        return 2

    hits = 0
    greek_uses = 0
    for f, rules in files:
        if is_library(f):
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"check-raw-math: cannot read {f}: {exc}", file=sys.stderr)
            return 2
        for lineno, raw, macro in find_raw(text, rules, markdown=is_markdown(f)):
            print(f"{f}:{lineno}: {raw} -> use {macro}")
            hits += 1
        for letter, where in find_greek(text, markdown=is_markdown(f)).items():
            more = f" and {len(where) - 1} more use(s)" if len(where) > 1 else ""
            print(f"{f}:{where[0]}: advisory: {letter}{more} -> use the macro that names "
                  "the concept, unless this passage discusses the notation")
            greek_uses += len(where)
    print(f"check-raw-math: {len(files)} file(s) scanned, {hits} raw notation hit(s), "
          f"{greek_uses} advisory Greek letter(s)"
          + (f" (rules extended from {', '.join(macros)})" if macros else ""))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())

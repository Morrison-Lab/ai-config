#!/usr/bin/env python3
"""Print a diff, then the source around it, for a reviewer with no tools (ai-config#5958).

A model given a bare diff guesses at the code outside the hunks. On #5940 three
free reads returned only false findings of that kind, and the same model read
the same head CLEAN once it had the unedited source.

After the diff this prints, from the head commit:

- for a Python file, the full source of each function a hunk touches, and of
  each function in the same file that those call by name;
- for any other text file, and for a Python file changed outside its
  functions, the whole file;
- for a file over the size limit, each whole section a hunk touches in a Markdown
  file, from its heading to the next one (ai-config#5899), and the lines near
  each hunk in any other file or where such a section is over the limit too.

A new file is not repeated, since the diff already shows all of it.
A piece still over the size limit is left out and named, on stderr and in the output,
so neither the caller nor the reviewer takes the context as complete.

Usage: python3 scripts/diff-with-context.py [--repo DIR] [--base REF] [--head REF]
"""
import argparse
import ast
import re
import subprocess
import sys

HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", re.M)
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, check=False)
    if r.returncode != 0:
        sys.exit(f"diff-with-context: git {args[0]} failed: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode("utf-8", errors="replace")


def diff(repo, span, *args):
    return git(repo, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames",
               span, *args)


def changed_lines(patch):
    """The head-side line numbers a zero-context patch touches."""
    lines = set()
    for start, count in HUNK.findall(patch):
        start, count = int(start), int(count or 1)
        # A pure deletion has count 0 and names the line before the gap.
        lines.update(range(start, start + count) if count else (start, start + 1))
    return lines


def functions(tree):
    """Every function outside another function: top-level ones and methods."""
    found, queue = [], list(tree.body)
    while queue:
        node = queue.pop(0)
        if isinstance(node, FUNCTION):
            found.append(node)
        else:
            queue.extend(c for c in ast.iter_child_nodes(node) if isinstance(c, ast.stmt))
    return found


def first_line(node):
    return min([node.lineno, *(d.lineno for d in node.decorator_list)])


def called_names(node):
    calls = (c.func for c in ast.walk(node) if isinstance(c, ast.Call))
    return {f.id if isinstance(f, ast.Name) else f.attr
            for f in calls if isinstance(f, (ast.Name, ast.Attribute))}


def python_spans(source, lines):
    """(first, last) of each touched function and its callees in `source`.

    None when the whole file is needed: it does not parse, or a changed line is
    outside every function.
    """
    try:
        every = functions(ast.parse(source))
    except (SyntaxError, ValueError):
        return None
    touched = [f for f in every if lines & set(range(first_line(f), f.end_lineno + 1))]
    inside = {n for f in touched for n in range(first_line(f), f.end_lineno + 1)}
    text = source.splitlines()
    if any(n not in inside and 0 < n <= len(text) and text[n - 1].strip() for n in lines):
        return None
    names = set().union(*(called_names(f) for f in touched))
    wanted = [f for f in every if f in touched or f.name in names]
    return sorted((first_line(f), f.end_lineno) for f in wanted)


MARKDOWN = (".md", ".qmd", ".rmd")
HEADING = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def section_spans(text, lines):
    """(first, last) of each Markdown section, heading to next heading, that `lines` touch."""
    starts, fence = [1], None
    for number, line in enumerate(text, start=1):
        mark = FENCE.match(line)
        if fence:
            # Only a bare run of the same character, at least as long, closes a fence.
            if mark and mark[1].startswith(fence) and not line.strip().strip(fence[0]):
                fence = None
        elif mark:
            fence = mark[1]
        elif HEADING.match(line) and number > 1:
            starts.append(number)
    ends = [start - 1 for start in starts[1:]] + [len(text)]
    return [(a, b) for a, b in zip(starts, ends) if any(a <= n <= b for n in lines)]


def nearby_spans(lines, last_line, around):
    """(first, last) of the lines within `around` of a changed line, merged."""
    spans = []
    for n in sorted(lines):
        first, last = max(1, n - around), min(last_line, n + around)
        if spans and first <= spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], last)
        elif first <= last:
            spans.append((first, last))
    return spans


def kilobytes(text):
    return len(text.encode()) // 1024


def sections(repo, span, head, limit, around):
    """(label, source text) for each piece of context."""
    names = diff(repo, span, "--name-only", "--diff-filter=M", "-z").split("\0")
    for path in filter(None, names):
        source = git(repo, "show", f"{head}:{path}")
        if "\0" in source:
            continue  # binary
        lines = changed_lines(diff(repo, span, "--unified=0", "--", f":(top,literal){path}"))
        text = source.splitlines()
        spans = python_spans(source, lines) if path.endswith(".py") else None
        if spans is None and kilobytes(source) <= limit:
            yield f"{path}, whole file", source
            continue
        if spans is None and path.lower().endswith(MARKDOWN):
            spans = section_spans(text, lines)
            if any(kilobytes("\n".join(text[a - 1:b])) > limit for a, b in spans):
                spans = None  # a section over the limit would be left out whole
        if spans is None:
            spans = nearby_spans(lines, len(text), around)
        for first, last in spans:
            yield f"{path}, lines {first}-{last}", "\n".join(text[first - 1:last])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--max-source-kb", type=int, default=60,
                    help="send no single piece larger than this (default 60)")
    ap.add_argument("--around", type=int, default=40,
                    help="lines to send on each side of a hunk where no whole function or section fits (default 40)")
    args = ap.parse_args()
    head = git(args.repo, "rev-parse", "--verify", f"{args.head}^{{commit}}").strip()
    span = f"{args.base}...{head}"
    patch = diff(args.repo, span)
    if not patch.strip():
        sys.exit(f"diff-with-context: {span} is empty")
    print("===== DIFF TO REVIEW =====")
    print(patch)
    print(f"===== CONTEXT: unedited source at {head} =====")
    print("Each piece below is code or text as it stands after the change, not an argument for it.")
    print("Before you report something about code outside the diff, find it here.")
    print("If it is not here, say that you could not see it.")
    for label, source in sections(args.repo, span, head, args.max_source_kb, args.around):
        size = kilobytes(source)
        if size > args.max_source_kb:
            note = f"NOT INCLUDED, {size} KB: {label}"
            print(f"\n===== {note} =====")
            print(f"diff-with-context: {note}", file=sys.stderr)
            continue
        print(f"\n===== {label} =====")
        print(source)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()

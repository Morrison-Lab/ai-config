#!/usr/bin/env python3
"""Tests for check-heading-structure.py (ai-config#1972) and find-phrase.py (ai-config#1772)."""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
failures = 0


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(name, got, want):
    global failures
    failures += got != want
    print(("ok    " if got == want else "FAIL  ") + name + ("" if got == want else f"  got {got!r}"))


heading, phrase = load("check-heading-structure"), load("find-phrase")

TICKS, INDENT = "its backticks do not pair up", "an indented line stands directly under it"
MEASURED = "## In review` above\n  means by an instrument\n\n## In review\n"
for name, text, want in (
    ("the measured case has both signs", MEASURED, [(1, TICKS), (1, INDENT)]),
    ("a paired code span", "# Use `x` here\n\ntext\n", []),
    ("a longer run around a single backtick", "# Write `` a`b `` here\n", []),
    ("runs of different lengths", "# Use ``x` here\n", [(1, TICKS)]),
    ("an escaped backtick", "# A \\` alone\n", []),
    ("a plain line under a heading", "## A\ntext\n", []),
    ("a list under a heading", "## A\n- item\n  more\n", []),
    ("an indented line after a blank", "## A\n\n    code\n", []),
    ("a tab-indented line", "## A\n\ttail\n", [(1, INDENT)]),
    ("a comment line in a fence", "```sh\n# it`s\n  x\n```\n", []),
    ("a comment line in a fence that never closes", "```sh\n# it`s\n  x\n", []),
    ("a heading in a comment", "<!--\n# it`s\n  x\n-->\n## B`\n", [(5, TICKS)]),
    ("a hashtag", "#tag`\n  x\n", []),
):
    check(f"heading: {name}", heading.problems(text)[1], want)
check("heading: they are counted", heading.problems("# A\n\n## B\n")[0], 2)

for name, wanted, text, want in (
    ("over a line break", "do not assert a mechanism", "so do\nnot assert a mechanism.", [(1, "do not assert a mechanism")]),
    ("over a quoted line break", "one two", "> x one\n> two", [(1, "one > two")]),
    ("through emphasis", "never merge it", "**never** merge\nit", [(1, "never** merge it")]),
    ("the line it starts on", "b c", "a\nb\nc\n", [(2, "b c")]),
    ("characters with a meaning in a pattern", "f(x) [y]", "f(x)\n[y]", [(1, "f(x) [y]")]),
    ("words run together", "one two", "onetwo", []),
    ("another case", "One two", "one two", []),
):
    check(f"phrase: {name}", phrase.matches(phrase.pattern(wanted), text), want)
check("phrase: -i ignores case", bool(phrase.matches(phrase.pattern("One two", True), "one two")), True)


def run(tool, *args, cwd):
    return subprocess.run([sys.executable, str(SCRIPTS / f"{tool}.py"), *args], cwd=cwd,
                          capture_output=True, encoding="utf-8", errors="replace").returncode


with tempfile.TemporaryDirectory() as tmp:
    subprocess.run(["git", "init", "-q", "-b", "main", tmp], check=True)
    check("heading: no file read exits 2", run("check-heading-structure", cwd=tmp), 2)
    check("phrase: no file read exits 2", run("find-phrase", "x", cwd=tmp), 2)
    (Path(tmp) / "a.md").write_text("# Fine\n\nso do\nnot\n", encoding="utf-8")
    subprocess.run(["git", "-C", tmp, "add", "a.md"], check=True)
    check("heading: a sound file exits 0", run("check-heading-structure", cwd=tmp), 0)
    check("phrase: a match exits 0", run("find-phrase", "do not", cwd=tmp), 0)
    check("phrase: no match exits 1", run("find-phrase", "do not ever", cwd=tmp), 1)
    (Path(tmp) / "a.md").write_text(MEASURED, encoding="utf-8")
    check("heading: a broken file exits 1", run("check-heading-structure", cwd=tmp), 1)

print(f"\n{failures} failure(s)")
sys.exit(1 if failures else 0)

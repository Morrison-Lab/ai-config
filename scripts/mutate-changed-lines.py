#!/usr/bin/env python3
"""Mutate the lines a branch changed, and report which mutants its own tests miss (ai-config#3941).

    python3 scripts/mutate-changed-lines.py [--base origin/main] [FILE ...]

Each changed hooks/<name>.py is tested by hooks/test-<name>.py, and each
changed scripts/<name>.py by scripts/test_<name>.py. The mutants come from the
changed lines themselves, so nothing has to be listed by hand:

  negate      an `if`, `while` or comprehension test is reversed
  ignore      one operand of `and` / `or` stops deciding the result
  flip        `True` becomes `False`, or the reverse
  drop        one constant leaves a tuple, list or set of constants
  drop alt    one alternative leaves a raw-string regex

A mutant is written only to a temporary copy of the checkout, so the working
tree is never edited and there is nothing to restore. Three things that a
hand-run sweep reads as "survived" are ruled out before any result is counted:

  - a mutant that does not parse, or parses to the same program, is discarded;
  - the suite must pass on the unmutated copy;
  - the suite must fail when the subject is broken, which shows that it loads
    the copy rather than some other file.

A survivor is a line no case pins, or an equivalent mutant. Read each one.
Files under scripts/lib have no suite of their own here, and a shell file
cannot be parsed into mutants. Both are listed as not examined.

Exit 0 every mutant was killed, 1 at least one survived, 2 nothing was
attempted, or a file could not be examined.
"""
import argparse
import ast
import concurrent.futures
import io
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tokenize
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(os.path.realpath(__file__)).parent / "lib"))
from git_config_env import disable_signing, drop_caller_checkout  # noqa: E402

ROOT = Path(os.path.realpath(__file__)).parent.parent
HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
GROUP_OPENER = re.compile(r"\(\?(?:P<\w+>|<?[=!]|[a-zA-Z-]*:)")
RAW_STRING = re.compile(r"""[rR][bB]?('''|\"\"\"|'|")""")
BROKEN = b"raise RuntimeError('mutate-changed-lines control')\n"


@dataclass(frozen=True)
class Mutant:
    """Replace source bytes start:end with text."""
    line: int
    label: str
    start: int
    end: int
    text: bytes


def git(root, *args):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if done.returncode:
        sys.exit(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8", "replace")


def changed_lines(root, base, path):
    """Line numbers the working tree adds or edits in path, relative to base."""
    lines = set()
    for row in git(root, "diff", "--no-ext-diff", "-U0", base, "--", path).splitlines():
        hunk = HUNK.match(row)
        if hunk:
            first = int(hunk[1])
            lines.update(range(first, first + int(hunk[2] or 1)))
    return lines


def suite_for(root, path):
    """The suite that tests path, or None."""
    folder, name = os.path.split(path)
    stem = os.path.splitext(name)[0]
    names = {"hooks": f"test-{stem}.py", "scripts": f"test_{stem.replace('-', '_')}.py"}
    suite = os.path.join(folder, names.get(folder, ""))
    return suite if (root / suite).is_file() else None


def is_suite(path):
    return os.path.basename(path).startswith(("test-", "test_"))


class Source:
    """One file's bytes, with the offset of each line."""

    def __init__(self, data):
        self.data = data
        self.offsets = [0]
        for row in data.splitlines(keepends=True):
            self.offsets.append(self.offsets[-1] + len(row))

    def span(self, node):
        return (self.offsets[node.lineno - 1] + node.col_offset,
                self.offsets[node.end_lineno - 1] + node.end_col_offset)

    def at(self, line, column):
        """Byte offset of a tokenize position, whose column counts characters."""
        row = self.data[self.offsets[line - 1]:self.offsets[line]].decode("utf-8")
        return self.offsets[line - 1] + len(row[:column].encode("utf-8"))


def shown(data):
    return " ".join(data.decode("utf-8", "replace").split())[:70]


def wrap(source, node, label, before, after):
    start, end = source.span(node)
    code = source.data[start:end]
    return Mutant(node.lineno, f"{label} `{shown(code)}`", start, end, before + code + after)


def condition_mutants(source, node):
    tests = []
    if isinstance(node, (ast.If, ast.IfExp, ast.While)):
        tests = [node.test]
    elif isinstance(node, ast.comprehension):
        tests = node.ifs
    for test in tests:
        yield wrap(source, test, "negate", b"(not (", b"))")
    if isinstance(node, ast.BoolOp):
        after = b") or True)" if isinstance(node.op, ast.And) else b") and False)"
        # The constant in `found or ""` is a default, not a condition.
        for value in (v for v in node.values if not isinstance(v, ast.Constant)):
            yield wrap(source, value, "ignore", b"((", after)
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        start, end = source.span(node)
        flipped = str(not node.value)
        yield Mutant(node.lineno, f"flip `{node.value}`", start, end, flipped.encode())


def member_mutants(source, node):
    """Drop each member of a literal that holds two or more constants and nothing else."""
    if not isinstance(node, (ast.Tuple, ast.List, ast.Set)) or len(node.elts) < 2:
        return
    if not all(isinstance(member, ast.Constant) for member in node.elts):
        return
    for index, member in enumerate(node.elts):
        start, end = source.span(member)
        label = f"drop `{shown(source.data[start:end])}`"
        if index + 1 < len(node.elts):
            end = source.span(node.elts[index + 1])[0]
        elif index > 1:
            start = source.span(node.elts[index - 1])[1]
        yield Mutant(member.lineno, label, start, end, b"")


def alternatives(pattern):
    """(start, end) of each piece to delete so that one alternative leaves the pattern."""
    groups, open_groups, i, in_class = [], [[0]], 0, False
    while i < len(pattern):
        char = pattern[i]
        if char == "\\":
            i += 1
        elif in_class:
            in_class = char != "]"
        elif char == "[":
            in_class = True
            i += len(re.match(r"\[\^?\]?", pattern[i:])[0]) - 1
        elif char == "(":
            opener = GROUP_OPENER.match(pattern, i)
            i = opener.end() - 1 if opener else i
            open_groups.append([i + 1])
        elif char == "|":
            open_groups[-1].append(i + 1)
        elif char == ")" and len(open_groups) > 1:
            groups.append(open_groups.pop() + [i + 1])
        i += 1
    groups += [group + [len(pattern) + 1] for group in open_groups]
    for starts in groups:
        for index in range(len(starts) - 1 if len(starts) > 2 else 0):
            last = index == len(starts) - 2
            yield (starts[index] - last, starts[index + 1] - last)


def docstring_lines(tree):
    lines = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            lines.update(range(node.lineno, node.end_lineno + 1))
    return lines


def regex_mutants(source, tree):
    skipped = docstring_lines(tree)
    for token in tokenize.tokenize(io.BytesIO(source.data).readline):
        if token.type != tokenize.STRING or token.start[0] in skipped:
            continue
        opener = RAW_STRING.match(token.string)
        if not opener:
            continue
        body = token.string[opener.end():-len(opener[1])]
        base = source.at(*token.start) + len(opener[0])
        for start, end in alternatives(body):
            offset = base + len(body[:start].encode("utf-8"))
            piece = body[start:end].encode("utf-8")
            line = token.start[0] + body[:start].count("\n")
            yield Mutant(line, f"drop alt `{shown(piece)}`", offset, offset + len(piece), b"")


def apply(source, mutant):
    return source.data[:mutant.start] + mutant.text + source.data[mutant.end:]


def parses_differently(data, original):
    try:
        return ast.dump(ast.parse(data)) != original
    except (SyntaxError, ValueError):
        return False


def mutants_of(data, lines):
    """The usable mutants whose edited text touches one of lines, in file order."""
    source, tree = Source(data), ast.parse(data)
    found = list(regex_mutants(source, tree))
    for node in ast.walk(tree):
        found += condition_mutants(source, node)
        found += member_mutants(source, node)
    original, usable = ast.dump(tree), {}
    for mutant in found:
        last = mutant.line + source.data[mutant.start:mutant.end].rstrip().count(b"\n")
        touched = lines.intersection(range(mutant.line, last + 1))
        if touched and parses_differently(apply(source, mutant), original):
            usable[(mutant.start, mutant.end, mutant.text)] = mutant
    return [usable[key] for key in sorted(usable)]


def copy_checkout(root, dest):
    """Copy every tracked and unignored file, without .git."""
    for name in git(root, "ls-files", "-z", "-co", "--exclude-standard").split("\0"):
        if name and (root / name).is_file():
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / name, dest / name)


def suite_passes(copy, path, suite, timeout):
    """Run the suite on the copy, with the environment scripts/test_hooks.py gives one."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("ANTIGRAVITY_AGENT", None)
    disable_signing(env)
    command = [sys.executable, str(copy / suite)]
    if path.startswith("hooks/"):
        command.append(str(copy / path))
        # As scripts/test_hooks.py sets it; validate.yml runs a script's suite without it.
        env["PYTHONWARNINGS"] = "error::SyntaxWarning,error:invalid escape sequence::"
    with tempfile.TemporaryDirectory(prefix="mutant-", ignore_cleanup_errors=True) as scratch:
        env.update(TMPDIR=scratch, TEMP=scratch, TMP=scratch)
        drop_caller_checkout(env, scratch)
        # Output goes to DEVNULL, so a descendant that outlives the suite
        # holds no pipe this process waits on.
        try:
            done = subprocess.run(command, cwd=copy, env=env, timeout=timeout,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return False
    return done.returncode == 0


def check_suite(copy, path, suite, timeout):
    """(problem or None, seconds the suite took on the unmutated copy)."""
    began = time.monotonic()
    if not suite_passes(copy, path, suite, timeout):
        return f"{suite} fails before any mutation", 0
    took = time.monotonic() - began
    original = (copy / path).read_bytes()
    try:
        (copy / path).write_bytes(BROKEN)
        if suite_passes(copy, path, suite, timeout):
            return f"{suite} passes with {path} broken, so it does not load it", 0
    finally:
        (copy / path).write_bytes(original)
    return None, took


def survivors(copies, path, suite, mutants, timeout):
    """The mutants the suite passes on, one checkout copy per worker."""
    source = Source((copies[0] / path).read_bytes())
    free = queue.Queue()
    for copy in copies:
        free.put(copy)

    def survives(mutant):
        copy = free.get()
        try:
            (copy / path).write_bytes(apply(source, mutant))
            return suite_passes(copy, path, suite, timeout)
        finally:
            (copy / path).write_bytes(source.data)
            free.put(copy)

    with concurrent.futures.ThreadPoolExecutor(len(copies)) as pool:
        return [m for m, alive in zip(mutants, pool.map(survives, mutants)) if alive]


def examine(root, copies, base, path, args):
    """Print one file's verdicts. Returns (attempted, survived, problems)."""
    if not path.endswith(".py"):
        print(f"NOT EXAMINED {path}: only Python files can be mutated")
        return 0, 0, 1
    suite = suite_for(root, path)
    if not suite:
        print(f"NOT EXAMINED {path}: no suite of its own")
        return 0, 0, 1
    mutants = mutants_of((root / path).read_bytes(), changed_lines(root, base, path))
    if not mutants:
        print(f"{path}: no mutant fits its changed lines")
        return 0, 0, 0
    problem, took = check_suite(copies[0], path, suite, args.timeout)
    if problem:
        print(f"NOT EXAMINED {path}: {problem}")
        return 0, 0, 1
    run = mutants[:args.max]
    # A negated loop test can spin forever, and a mutant that hangs is caught.
    alive = survivors(copies, path, suite, run, min(args.timeout, 30 + 5 * took))
    for mutant in alive:
        print(f"SURVIVED {path}:{mutant.line} {mutant.label}")
    left = len(mutants) - len(run)
    capped = f", {left} not run (raise --max)" if left else ""
    print(f"{path}: attempted {len(run)}, killed {len(run) - len(alive)}, survived {len(alive)}{capped}")
    return len(run), len(alive), 1 if left else 0


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", help="limit the run to these changed files")
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    parser.add_argument("--max", type=int, default=200, help="mutants to run in each file")
    parser.add_argument("--timeout", type=float, default=600, help="seconds for one suite run")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1),
                        help="suites to run at once, each on its own copy of the checkout")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    base = git(args.root, "merge-base", args.base, "HEAD").strip()
    changed = git(args.root, "diff", "--name-only", "--diff-filter=d", base).splitlines()
    subjects = [p for p in changed if p.startswith(("hooks/", "scripts/"))
                and p.endswith((".py", ".sh")) and not is_suite(p)]
    unknown = sorted(set(args.files) - set(subjects))
    if unknown:
        print(f"not a changed hook or script: {', '.join(unknown)}")
        return 2
    subjects = args.files or subjects
    attempted = survived = problems = 0
    with tempfile.TemporaryDirectory(prefix="mutate-", ignore_cleanup_errors=True) as scratch:
        copies = [Path(scratch) / str(n) for n in range(max(1, args.jobs))]
        for copy in copies if subjects else []:
            copy_checkout(args.root, copy)
        for path in subjects:
            ran, alive, problem = examine(args.root, copies, base, path, args)
            attempted, survived, problems = attempted + ran, survived + alive, problems + problem
    print(f"{len(subjects)} file(s): attempted {attempted}, killed {attempted - survived}, "
          f"survived {survived}, not fully examined {problems}")
    if survived:
        return 1
    return 2 if problems or not attempted else 0


if __name__ == "__main__":
    sys.exit(main())

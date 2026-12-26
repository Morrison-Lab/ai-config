#!/usr/bin/env python3
"""Tests for scripts/mutate-changed-lines.py (ai-config#3941).

Run: python3 scripts/test_mutate_changed_lines.py
Each end-to-end case builds a throwaway repository, so none reads this checkout.
"""
import ast
import importlib.util
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()
SCRIPT = os.path.join(HERE, "mutate-changed-lines.py")
spec = importlib.util.spec_from_file_location("mutate_changed_lines", SCRIPT)
mutate = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mutate
spec.loader.exec_module(mutate)

# source, the text each mutant leaves in place of the source
MUTANTS = [
    ("if a:\n    b()\n", ["if (not (a)):\n    b()\n"]),
    ("while a:\n    b()\n", ["while (not (a)):\n    b()\n"]),
    ("x = b if a else c\n", ["x = b if (not (a)) else c\n"]),
    ("x = [i for i in y if i]\n", ["x = [i for i in y if (not (i))]\n"]),
    ("x = a and b\n", ["x = ((a) or True) and b\n", "x = a and ((b) or True)\n"]),
    ("x = a or b\n", ["x = ((a) and False) or b\n", "x = a or ((b) and False)\n"]),
    ("x = a or ''\n", ["x = ((a) and False) or ''\n"]),
    ("x = True\n", ["x = False\n"]),
    ("x = ('a', 'b')\n", ["x = ('b')\n", "x = ('a', )\n"]),
    ("x = ['a', 'b', 'c']\n", ["x = ['b', 'c']\n", "x = ['a', 'c']\n", "x = ['a', 'b']\n"]),
    ("x = ['a', y]\n", []),
    ("x = ['a']\n", []),
    ("x = r'a|b'\n", ["x = r'b'\n", "x = r'a'\n"]),
    ("x = r'\\|a[|]b'\n", []),
    ("x = r'(?:a|b|c)d'\n",
     ["x = r'(?:b|c)d'\n", "x = r'(?:a|c)d'\n", "x = r'(?:a|b)d'\n"]),
    ("x = r'(?P<n>a|b)'\n", ["x = r'(?P<n>b)'\n", "x = r'(?P<n>a)'\n"]),
    ("x = r'(?<=a|b)c'\n", ["x = r'(?<=b)c'\n", "x = r'(?<=a)c'\n"]),
    ("x = r'[]|]a'\n", []),
    ("x = 'a|b'\n", []),
    ("def f():\n    r'''a|b'''\n", []),
    ("\u00e9 = '\u00e9'; x = r'\u00e9|b'\n",
     ["\u00e9 = '\u00e9'; x = r'b'\n", "\u00e9 = '\u00e9'; x = r'\u00e9'\n"]),
    ("\u00e9 = True\n", ["\u00e9 = False\n"]),
]
SUBJECT = "def size(n):\n    return 'big' if n > 5 else 'small'\n"
CHANGED = SUBJECT + "\n\ndef both(a, b):\n    return a and b\n"
IMPORT = ("import importlib.util, sys\n"
          "spec = importlib.util.spec_from_file_location('s', {path})\n"
          "s = importlib.util.module_from_spec(spec)\n"
          "spec.loader.exec_module(s)\n")
HOOK_SUITE = IMPORT.format(path="sys.argv[1]")
FULL = "assert s.both(1, 1) and not s.both(0, 1) and not s.both(1, 0)\n"
HALF = "assert s.both(1, 1) and not s.both(0, 1)\n"
VALUES = "import re\nON = True\nWORDS = ('a', 'b')\nNAME = re.compile(r'x|y')\n"
VALUES_FULL = ("assert s.ON and 'a' in s.WORDS and 'b' in s.WORDS\n"
               "assert s.NAME.match('x') and s.NAME.match('y')\n")


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def write(repo, files):
    for name, text in files.items():
        path = os.path.join(repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)


def sweep(top, name, files, *args):
    """(exit code, output) after changing files, uncommitted, on a branch."""
    repo = os.path.join(top, name)
    os.mkdir(repo)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "T")
    git(repo, "config", "user.email", "t@example.org")
    write(repo, {"hooks/a.py": SUBJECT, "scripts/b-c.py": SUBJECT, "scripts/lib/d.py": SUBJECT,
                 "hooks/e.sh": "exit 1\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "Start")
    write(repo, files)
    done = subprocess.run(
        [sys.executable, SCRIPT, "--base", "main", "--root", repo, "--jobs", "2", *args],
        capture_output=True, encoding="utf-8", errors="replace")
    for path, text in files.items():
        with open(os.path.join(repo, path), encoding="utf-8") as fh:
            assert fh.read() == text, f"{path} was edited in the checkout"
    return done.returncode, done.stdout + done.stderr


def main():
    wrong = 0

    def check(name, ok, got=""):
        nonlocal wrong
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": {got}"))
        wrong += not ok

    for text, want in MUTANTS:
        data = text.encode("utf-8")
        every = set(range(1, text.count("\n") + 1))
        found = mutate.mutants_of(data, every)
        got = [mutate.apply(mutate.Source(data), m).decode("utf-8") for m in found]
        check(f"mutants of {text!a}", sorted(got) == sorted(want), got)
        for result in got:
            ast.parse(result)
    two = b"x = True\ny = True\n"
    check("only the changed line is mutated",
          [m.line for m in mutate.mutants_of(two, {2})] == [2])
    split = b"if (a ==\n        b):\n    c()\n"
    check("a condition that ends on a changed line is mutated",
          [m.label for m in mutate.mutants_of(split, {2})] == ["negate `a == b`"])

    check("at most four checkout copies by default", 1 <= mutate.parse_args([]).jobs <= 4)

    with tempfile.TemporaryDirectory() as top:
        code, out = sweep(top, "killed", {"hooks/a.py": CHANGED,
                                          "hooks/test-a.py": HOOK_SUITE + FULL})
        check("a full suite kills every mutant", code == 0 and "attempted 2, killed 2" in out, out)
        code, out = sweep(top, "alive", {"hooks/a.py": CHANGED,
                                         "hooks/test-a.py": HOOK_SUITE + HALF})
        check("a thin suite leaves a survivor",
              code == 1 and "SURVIVED hooks/a.py:6 ignore `b`" in out, out)
        code, out = sweep(top, "values", {"hooks/a.py": VALUES,
                                          "hooks/test-a.py": HOOK_SUITE + VALUES_FULL})
        check("a full suite kills flipped, dropped and regex mutants",
              code == 0 and "attempted 5, killed 5" in out, out)
        code, out = sweep(top, "unread", {"hooks/a.py": VALUES, "hooks/test-a.py": HOOK_SUITE})
        check("a suite that checks no value leaves all of them",
              code == 1 and "attempted 5, killed 0, survived 5" in out, out)
        code, out = sweep(top, "strict", {"hooks/a.py": CHANGED, "hooks/test-a.py":
                                          HOOK_SUITE + FULL + "s = '" + chr(92) + "s'\n"
                                          "import os\nassert 'SyntaxWarning' in "
                                          "os.environ['PYTHONWARNINGS']\n"})
        check("a hook suite runs under CI's warning setting",
              code == 2 and "fails before any mutation" in out, out)
        code, out = sweep(top, "warned", {"hooks/a.py": CHANGED, "hooks/test-a.py":
                                          HOOK_SUITE + FULL + "import os\nassert 'SyntaxWarning'"
                                          " in os.environ['PYTHONWARNINGS']\n"})
        check("that setting reaches a hook suite", code == 0 and "killed 2" in out, out)
        beside = "__file__.replace('test_b_c', 'b-c')"
        code, out = sweep(top, "script", {"scripts/b-c.py": CHANGED,
                                          "scripts/test_b_c.py": IMPORT.format(path=beside) + FULL})
        check("a script finds its suite", code == 0 and "killed 2" in out, out)
        code, out = sweep(top, "red", {"hooks/a.py": CHANGED,
                                       "hooks/test-a.py": "raise SystemExit(1)\n"})
        check("a suite that already fails counts nothing",
              code == 2 and "fails before any mutation" in out and "attempted 0" in out, out)
        code, out = sweep(top, "deaf", {"hooks/a.py": CHANGED, "hooks/test-a.py": "pass\n"})
        check("a suite that never loads the file counts nothing",
              code == 2 and "does not load it" in out and "attempted 0" in out, out)
        code, out = sweep(top, "lib", {"scripts/lib/d.py": CHANGED})
        check("a file with no suite is named",
              code == 2 and "NOT EXAMINED scripts/lib/d.py" in out, out)
        code, out = sweep(top, "shell", {"hooks/e.sh": "exit 0\n",
                                         "hooks/test-e.py": "pass\n"})
        check("a shell file is named for what it is",
              code == 2 and "NOT EXAMINED hooks/e.sh: only Python files" in out, out)
        code, out = sweep(top, "capped", {"hooks/a.py": CHANGED,
                                          "hooks/test-a.py": HOOK_SUITE + FULL}, "--max", "1")
        check("a cap is not a clean result", code == 2 and "1 not run" in out, out)
        loop = SUBJECT + "\n\ndef wait(n):\n    while n > 0:\n        n -= 1\n    return n\n"
        code, out = sweep(top, "loop", {"hooks/a.py": loop, "hooks/test-a.py":
                                        HOOK_SUITE + "assert s.wait(0) == 0\n"
                                        "assert s.wait(3) == 0\n"}, "--timeout", "3")
        check("a mutant that hangs is killed", code == 0 and "killed 1" in out, out)
        code, out = sweep(top, "none", {"hooks/other.txt": "x\n"})
        check("nothing to mutate is not a clean result", code == 2, out)
        code, out = sweep(top, "named", {"hooks/a.py": CHANGED}, "hooks/zz.py")
        check("a file the branch did not change is refused",
              code == 2 and "not a changed hook or script: hooks/zz.py" in out, out)
    print(f"{wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

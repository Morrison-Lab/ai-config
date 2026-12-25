#!/usr/bin/env python3
"""Tests for diff-with-context.py on a throwaway repository (ai-config#5958).
Run: python3 scripts/test_diff_with_context.py"""
import os
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.realpath(__file__)), "diff-with-context.py")
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
FAILS = []


def filler(indent, name):
    return "".join(f"{' ' * indent}{name}{n} = {n}\n" for n in range(12))

CODE = f'''"""Module."""


def helper(value):
    kept = "HELPER BODY"
    return value


def unrelated():
    return "UNRELATED BODY"


@staticmethod
def touched(value):
    first = "FIRST LINE OF TOUCHED"
{filler(4, "x")}    result = helper(value)
{filler(4, "y")}    return result


class Box:
    def method(self):
        top = "TOP OF METHOD"
{filler(8, "z")}        return 1

    def other(self):
        return "OTHER METHOD"
'''


# A `#` line in a code fence is no heading, so the step runs on past it.
STEP_TWO = ("## Two\n\nSTART OF STEP TWO\n" + "pad\n" * 60 + "```bash\n# a comment\n```\n"
            + "pad\n" * 60 + "step: 1\n\n## Three\n\nSTEP THREE\n")


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, *args], env=ENV, check=True, capture_output=True)


def write(cwd, name, content):
    with open(os.path.join(cwd, name), "wb") as fh:
        fh.write(content if isinstance(content, bytes) else content.encode())


def context(change, *args):
    """(exit code, diff part, context part, stderr) after `change` edits the base files."""
    with tempfile.TemporaryDirectory() as repo:
        git(repo, "init", "-q", "-b", "main")
        write(repo, "code.py", CODE)
        write(repo, "key.md", "(PARAMETER BLOCK)\n" + "\n" * 20 + "answer: 1\n")
        write(repo, "big.md", "(TOP OF BIG)\n" + "filler\n" * 1999 + "total: 1\n")
        write(repo, "steps.md", "# Top\n\nTOP OF STEPS\n\n## One\n\n" + "filler\n" * 600 + STEP_TWO + "filler\n" * 600)
        write(repo, "image.bin", b"\0one")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "base")
        git(repo, "branch", "base")
        for name, edit in change.items():
            old = ""
            if callable(edit):
                with open(os.path.join(repo, name), encoding="utf-8") as fh:
                    old = fh.read()
            new = edit(old) if callable(edit) else edit
            assert new != old, f"{name}: the edit changed nothing"
            write(repo, name, new)
        git(repo, "add", ".")
        git(repo, "commit", "-q", "--allow-empty", "-m", "change")
        r = subprocess.run([sys.executable, SCRIPT, "--repo", repo, "--base", "base", *args],
                           env=ENV, capture_output=True, text=True, encoding="utf-8")
        patch, _, rest = r.stdout.partition("===== CONTEXT")
        return r.returncode, patch, rest, r.stderr


def check(name, got, want):
    if got != want:
        FAILS.append(f"{name}: got {got!r}, want {want!r}")


def has(text, *needles):
    return [needle in text for needle in needles]


swap = lambda old, new: lambda text: text.replace(old, new)  # noqa: E731

_, patch, rest, _ = context({"code.py": swap("return result", "return result + 1")})
check("the bare diff lacks the function's start", has(patch, "FIRST LINE OF TOUCHED"), [False])
check("touched function in full, with its callee",
      has(rest, "@staticmethod", "FIRST LINE OF TOUCHED", "return result + 1", "HELPER BODY"),
      [True] * 4)
check("other functions left out", has(rest, "UNRELATED BODY", "TOP OF METHOD"), [False] * 2)

_, _, rest, _ = context({"code.py": swap("        return 1\n", "        return 2\n")})
check("a method without the rest of its class", has(rest, "TOP OF METHOD", "OTHER METHOD"),
      [True, False])

_, _, rest, _ = context({"code.py": swap("    result = helper(value)\n", "")})
check("a pure deletion", has(rest, "FIRST LINE OF TOUCHED", "UNRELATED BODY"), [True, False])

code, patch, _, err = context({"code.py": lambda _: ""})
check("an emptied file does not crash the script", (code, "-def touched" in patch, err), (0, True, ""))

_, _, rest, _ = context({"code.py": swap('"""Module."""', '"""Module two."""')})
check("a change outside functions sends the file", has(rest, "whole file", "UNRELATED BODY"),
      [True] * 2)

_, _, rest, _ = context({"code.py": swap("def unrelated():", "def unrelated(:")})
check("a file that does not parse is sent whole", has(rest, "whole file"), [True])

_, patch, rest, _ = context({"key.md": swap("answer: 1", "answer: 2")})
check("the bare diff lacks the parameters", has(patch, "PARAMETER BLOCK"), [False])
check("a prose file is sent whole", has(rest, "PARAMETER BLOCK", "answer: 2"), [True] * 2)

_, _, rest, _ = context({"big.md": swap("total: 1", "total: 2")}, "--max-source-kb", "3")
check("a file over the limit gives the lines near its change",
      has(rest, "big.md, lines 1961-2001", "total: 2", "TOP OF BIG"), [True, True, False])

_, patch, rest, _ = context({"steps.md": swap("step: 1", "step: 2")}, "--max-source-kb", "3")
check("the bare diff lacks the section's start", has(patch, "START OF STEP TWO"), [False])
check("a Markdown file over the limit gives the whole section",
      has(rest, "## Two", "START OF STEP TWO", "step: 2", "TOP OF STEPS", "STEP THREE"),
      [True, True, True, False, False])

code, patch, rest, err = context({"key.md": swap("answer: 1", "é" * 2048)}, "--max-source-kb", "3")
check("a source over the limit is named", (code, "NOT INCLUDED, 4 KB: key.md" in rest,
                                           "NOT INCLUDED" in err, "PARAMETER BLOCK" in rest),
      (0, True, True, False))

_, patch, rest, _ = context({"new.md": "BRAND NEW\n", "image.bin": b"\0two"})
check("a new file and a binary file are not repeated",
      has(patch, "BRAND NEW") + has(rest, "BRAND NEW", "image.bin"), [True, False, False])

code, _, _, err = context({})
check("an empty diff stops", (code, "is empty" in err), (1, True))
code, _, _, err = context({"key.md": "x\n"}, "--head", "nowhere")
check("an unknown head stops", (code, "rev-parse failed" in err), (1, True))

if FAILS:
    print("\n".join(FAILS))
    sys.exit(1)
print("all diff-with-context tests passed")

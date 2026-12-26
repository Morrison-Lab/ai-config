#!/usr/bin/env python3
"""Tests for hooks/no-unexplained-removal-in-pr.py (ai-config#4717).

Run: python3 hooks/test-no-unexplained-removal-in-pr.py [hook path]
Each case builds a throwaway repository, so none reads this checkout's history.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()
HOOK = (os.path.realpath(sys.argv[1]) if len(sys.argv) > 1
        else os.path.join(HERE, "no-unexplained-removal-in-pr.py"))
PAGE = ("# Risk {#sec-risk}\n\n::: {#def-risk}\nThe **risk** is an expected loss.\n:::\n\n"
        "A closing line of text.\n")
CODE = "def keep(x):\n    return x\n\n\ndef total(xs):\n    return sum(xs)\n"
R_CODE = "scale_up <- function(x) {\n  x * 2\n}\n"
START = {"page.qmd": PAGE, "code.py": CODE, "tools.R": R_CODE,
         "guide.md": "# Guide {#sec-guide}\n\nOne line of text.\n",
         "report.Rmd": "# Report {#sec-report}\n\nOne line of text.\n",
         "more.R": "shrink = function(x) x / 2\nmy.shrink <- function(x) x\n",
         "snippet.txt": "pasted <- function(x) x\n",
         "notes.md": "First note line.\nSecond note line.\n",
         "test_code.py": "def test_total():\n    pass\n", "out.html": "<p>old render</p>\n"}
NO_TOTAL = "def keep(x):\n    return x\n"
NO_DEF = "# Risk {#sec-risk}\n\nA closing line of text.\n"
DEF = "::: {#def-risk}\nThe **risk** is an expected loss.\n:::\n"

# name, changed files (None deletes), PR body, what the denial must name (None passes)
CASES = [
    ("a deleted definition div", {"page.qmd": NO_DEF}, "Tidy.", "def-risk"),
    ("a deleted heading id", {"page.qmd": PAGE.replace(" {#sec-risk}", "")}, "Tidy.", "sec-risk"),
    ("a deleted Python function", {"code.py": NO_TOTAL}, "Tidy.", "total"),
    ("a deleted R function", {"tools.R": "# empty\n"}, "Tidy.", "scale_up"),
    ("a deleted R function assigned with an equals sign, beside a longer name",
     {"more.R": "my.shrink <- function(x) x\n"}, "Tidy.", "shrink"),
    ("a deleted heading id in a .md file", {"guide.md": "# Guide\n\nOne line of text.\n"},
     "Tidy.", "sec-guide"),
    ("a deleted heading id in a .Rmd file", {"report.Rmd": "# Report\n\nOne line of text.\n"},
     "Tidy.", "sec-report"),
    ("a deleted file", {"notes.md": None}, "Tidy.", "notes.md"),
    ("a deleted id beside a longer one", {"page.qmd": NO_DEF + "\n## A {#def-risk-two}\n"},
     "Tidy.", "def-risk"),
    ("a marker with no reason", {"notes.md": None}, "removed-content-ok:", "notes.md"),
    ("a body that names a longer id", {"page.qmd": NO_DEF}, "See def-risk-two.", "def-risk"),
    ("a div moved to another file", {"page.qmd": NO_DEF, "new.qmd": DEF}, "Move.", None),
    ("a function moved to another file",
     {"code.py": NO_TOTAL, "more.py": "def total(xs):\n    return sum(xs)\n"}, "Move.", None),
    ("a renamed file", {"notes.md": None, "kept.md": START["notes.md"]}, "Move.", None),
    ("a file folded into a longer one",
     {"notes.md": None, "page.qmd": PAGE + "\n" + START["notes.md"] + "More text here.\n" * 30},
     "Consolidate.", None),
    ("a deletion the body names", {"page.qmd": NO_DEF}, "`def-risk` duplicates mds's.", None),
    ("a deletion with the marker", {"notes.md": None}, "Removed-Content-OK: a stale copy", None),
    ("an ignored render", {"out.html": None, ".gitignore": "*.html\n"}, "Untrack.", None),
    ("a function indented and assigned with an equals sign",
     {"more.R": "f <- 1\n  shrink = function(x) x\nmy.shrink <- function(x) x\n"},
     "Edit.", None),
    ("an R function moved to another file", {"more.R": "shrink = function(x) x / 2\n",
                                            "moved.R": "my.shrink <- function(x) x\n"},
     "Split.", None),
    ("code in a file that is not a script", {"snippet.txt": "none\n"}, "Tidy.", None),
    ("a deleted test function", {"test_code.py": "# none\n"}, "Tidy.", None),
    ("a reworded definition", {"page.qmd": PAGE.replace("expected", "average")}, "Edit.", None),
    ("a changed signature", {"code.py": CODE.replace("(xs):", "(xs, y=0):")}, "Extend.", None),
    ("an added line that opens with two plus signs", {"notes.md": START["notes.md"] + "++ b/x\n"},
     "Add.", None),
]


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True,
                          encoding="utf-8", errors="replace").stdout


def write(repo, files):
    for name, text in files.items():
        path = os.path.join(repo, name)
        if text is None:
            os.remove(path)
            continue
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)


def build(top, name, files, message="Change"):
    repo = os.path.join(top, name)
    os.mkdir(repo)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "T")
    git(repo, "config", "user.email", "t@example.org")
    git(repo, "remote", "add", "origin", "https://github.com/o/r.git")
    write(repo, START)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "Start")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "checkout", "-qb", "work")
    write(repo, files)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    return repo


def run(repo, command=None, body=None):
    """(permission decision, text) for one call."""
    if body is not None:
        with open(os.path.join(repo, ".git", "body.md"), "w", encoding="utf-8") as fh:
            fh.write(body)
        command = "gh pr create --title T --body-file .git/body.md"
    call = command if isinstance(command, dict) else {
        "tool_name": "Bash", "tool_input": {"command": command}}
    done = subprocess.run([sys.executable, "-X", "utf8", HOOK], capture_output=True, check=True,
                          encoding="utf-8", errors="replace",
                          input=json.dumps({**call, "cwd": repo}))
    if done.stderr:
        return "stderr", done.stderr
    if not done.stdout:
        return None, ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    return (out.get("permissionDecision", "note"),
            out.get("permissionDecisionReason") or out.get("additionalContext"))


def main():
    wrong = 0

    def check(name, ok, got=""):
        nonlocal wrong
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": {got}"))
        wrong += not ok

    with tempfile.TemporaryDirectory() as top:
        for n, (name, files, body, item) in enumerate(CASES):
            got = run(build(top, f"c{n}", files), body=body)
            check(name, got[0] == "deny" and f"`{item}`" in got[1] if item
                  else got == (None, ""), got)
        repo = build(top, "calls", {"notes.md": None})
        create = ("gh api repos/{}/pulls -f title=T -f head=work -f base=main "
                  "-f body='Tidy.'")
        check("gh api names the item", run(repo, create.format("O/R"))[0] == "deny")
        check("another repository passes", run(repo, create.format("o/other"))[0] is None)
        git(repo, "remote", "set-url", "origin", "git@github.com:o/r.git")
        check("an ssh remote names the item", run(repo, create.format("o/r"))[0] == "deny")
        git(repo, "remote", "set-url", "origin", "https://github.com/big-o/r.git")
        check("an owner that only ends the same passes",
              run(repo, create.format("o/r"))[0] is None)
        git(repo, "remote", "set-url", "origin", "https://github.com/o/r.git")
        mcp = {"tool_name": "mcp__github__create_pull_request", "tool_input": {
            "owner": "o", "repo": "r", "title": "T", "head": "work", "base": "main",
            "body": "Tidy."}}
        check("the GitHub tool names the item", run(repo, mcp)[0] == "deny")
        mcp["tool_input"]["repo"] = "other"
        check("the GitHub tool for another repository passes", run(repo, mcp)[0] is None)
        text = run(repo, body="Tidy.")[1]
        check("a file is named once, with no count",
              "- file `notes.md`\n" in text + "\n" and " more\n" not in text, text)
        check("no readable body passes", run(repo, "gh pr create --fill")[0] is None)
        check("a missing base passes",
              run(repo, "gh pr create --base gone --title T --body Tidy.")[0] is None)
        check("another command passes", run(repo, "gh pr view 3")[0] is None)
        kind, text = run(repo, "git push origin work")
        check("a push gets a note only", kind == "note" and "`notes.md`" in text, (kind, text))
        kind, text = run(top, f"git -C {repo} push origin work")
        check("a push by -C reads that directory", kind == "note", (kind, text))
        said = build(top, "said", {"notes.md": None}, "Drop notes.md, a copy of page.qmd")
        check("a push whose commit accounts for it is quiet",
              run(said, "git push origin work")[0] is None)
        many = build(top, "many", {name: None for name in START})
        text = run(many, body="Tidy.")[1]
        check("a function is named with its file",
              "- function `total`, from `code.py`" in text, text)
        extra = {f"page{n}.qmd": f"One line of page {n}.\n" for n in range(14)}
        START.update(extra)
        long = build(top, "long", {name: None for name in extra})
        text = run(long, body="Tidy.")[1]
        check("a long list is counted", "- and 2 more" in text, text)
        check("outside a repository passes", run(top, "git push origin work")[0] is None)
    print(f"{wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for find-fixed-issues.py, against canned GitHub answers."""
import contextlib
import importlib.util
import io
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
spec = importlib.util.spec_from_file_location(
    "find_fixed_issues", os.path.join(HERE, "find-fixed-issues.py"))
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def issue(number, created="2026-01-01T00:00:00Z", **extra):
    """An open issue."""
    return {"number": number, "title": f"issue {number}", "created_at": created, **extra}


def pull(number, title, body="", *, merged="2026-09-01T00:00:00Z", updated="2099-01-01T00:00:00Z"):
    """A closed pull request."""
    return {"number": number, "title": title, "body": body,
            "merged_at": merged, "updated_at": updated}


ISSUES = [issue(n) for n in range(1, 8)] + [
    issue(8, pull_request={}), issue(9, created="2026-10-01T00:00:00Z")]
PULLS = [
    pull(101, "Fix it (#1) (#101)", "Refs #2"),
    pull(102, "Later work", "Refs #1, and a table that names #123",
         merged="2026-09-05T00:00:00Z"),
    pull(103, "Never merged (#3)", merged=None),
    pull(104, "Elsewhere", "o/other#4, other#4 and https://github.com/o/other/issues/4"),
    pull(105, "Named in full", "o/r#5 and https://github.com/o/r/issues/6"),
    pull(106, "Names a pull request (#8) and a newer issue (#9)", body=None),
    pull(107, "Too old to read (#7)", updated="2000-01-01T00:00:00Z"),
    pull(108, "After the old one (#7)"),
]


def run(fetch):
    """The exit code and output with GitHub answered by FETCH."""
    tool.fetch = fetch
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tool.main(["-R", "o/r", "--days", "30"])
    return code, out.getvalue() + err.getvalue()


def answer(path):
    """One page of the canned listing that PATH asks for."""
    listing = PULLS if "/pulls?" in path else ISSUES
    number = int(path.rsplit("page=", 1)[1])
    return listing if number == 1 else []


def refuse(path):
    """A failed read."""
    raise RuntimeError(f"{path}: HTTP 403")


def main():
    """Run the cases; 1 when any fails."""
    code, out = run(answer)
    lines = out.splitlines()
    many = [issue(n) for n in range(1, 251)]
    asked = []

    def paged(path):
        """The 250 issues, 100 to a page."""
        number = int(path.rsplit("page=", 1)[1])
        asked.append(number)
        return many[(number - 1) * 100:number * 100]

    tool.fetch = paged
    cases = {
        "a title and a body name are told apart":
            lines[:3] == ["#1 issue 1", "  2026-09-01 #101 (title) Fix it (#1) (#101)",
                          "  2026-09-05 #102 (body) Later work"],
        "issues named in a title come first": lines[3] == "#2 issue 2",
        "a full name and an issue URL count": "#5 issue 5" in lines and "#6 issue 6" in lines,
        "another repository's issue does not count": "#4 issue 4" not in lines,
        "an unmerged pull request does not count": "#3 issue 3" not in lines,
        "a pull request in the issue listing is left out": "#8 issue 8" not in lines,
        "an issue filed after the merge is left out": "#9 issue 9" not in lines,
        "reading stops at the first pull request older than --days": "#7 issue 7" not in lines,
        "the count says what was read":
            code == 0 and lines[-1].startswith("4 of 8 open issue(s)"),
        "a failed read exits 2 and prints no count":
            run(refuse)[0] == 2 and "open issue(s)" not in run(refuse)[1],
    }
    tool.fetch = paged
    cases["every page is read"] = len(list(tool.pages("x?a=b"))) == 250 and asked == [1, 2, 3]
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            tool.main(["-R", "no-slash"])
        bad_name = 0
    except SystemExit as stop:
        bad_name = stop.code
    cases["a repository name with no owner exits 2"] = bad_name == 2
    failed = [name for name, passed in cases.items() if not passed]
    for name in failed:
        print(f"FAIL: {name}")
    print(f"{len(cases)} checks, {len(failed)} failure(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for find-filed-issue.py, against canned GitHub answers."""
import contextlib
import importlib.util
import io
import os
import sys
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.realpath(__file__))
spec = importlib.util.spec_from_file_location(
    "find_filed_issue", os.path.join(HERE, "find-filed-issue.py"))
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

failures = []


def check(label, got, want):
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def issue(number, title, body="", **extra):
    return {"number": number, "title": title, "body": body, "state": "open",
            "created_at": "2026-12-30T00:00:00Z", **extra}


# The motivating case: the search misses an issue the listing holds.
FILED = issue(390, "math_comments.mjs skips code comments")
RECENT = [
    issue(397, "Something else"),
    issue(396, "A pull request about math_comments", pull_request={}),
    issue(395, "Names it only in the body", "see MATH_COMMENTS here"),
    issue(394, "No body at all", None),
    issue(393, "Closed one", state="closed"),
    FILED,
    issue(389, "math_comments and the parser"),
]
queries = []


def github(found=(), total=None, listing=RECENT, broken=""):
    """A `fetch` that answers the search with FOUND and the listing with LISTING."""
    def fetch(path):
        parts = urlsplit(path)
        asked = {k: v[0] for k, v in parse_qs(parts.query).items()}
        queries.append((parts.path, asked))
        kind = "search" if parts.path == "search/issues" else "listing"
        if kind == broken:
            raise RuntimeError(f"gh api {path}: HTTP 403")
        if kind == "search":
            return {"total_count": len(found) if total is None else total, "items": list(found)}
        size, page = int(asked["per_page"]), int(asked["page"])
        return listing[size * (page - 1):size * page]
    return fetch


def run(fetch, *args):
    """The exit code, stdout and stderr of a run with GitHub answered by FETCH."""
    tool.fetch = fetch
    queries.clear()
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = tool.main(["-R", "o/r", *args])
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


def numbers(text):
    """The issue numbers TEXT lists, in order."""
    return [int(row.split()[0][1:]) for row in text.splitlines() if row.startswith("  #")]


code, out, _ = run(github(), "math_comments")
search, matches, titles = out.split("\n\n")
check("an empty search is still exit 0", code, 0)
check("the empty search is stated", search, "GitHub search: 0 issue(s) hold every keyword")
check("the listing finds the word inside a longer one, in titles and bodies",
      numbers(matches), [395, 390, 389])
check("the newest titles leave out pull requests", numbers(titles), [397, 395, 394, 393, 390, 389])
check("a closed issue says so", "#393 (closed, 2026-12-30)" in titles, True)
check("the search asks for issues of the repo in every state",
      queries[0][1]["q"], "repo:o/r is:issue math_comments")
check("the listing asks for every state, newest first",
      [queries[1][1][k] for k in ("state", "sort", "direction")], ["all", "created", "desc"])

_, out, _ = run(github(), "parser", "math_comments")
check("the issue with the most keywords comes first",
      numbers(out.split("\n\n")[1]), [389, 395, 390])
_, out, _ = run(github([FILED], total=250), "code comments", "x")
check("a phrase is quoted in the search", queries[0][1]["q"], 'repo:o/r is:issue "code comments" x')
check("a search match is listed", numbers(out.split("\n\n")[0]), [390])
check("search matches past the first page are counted", "and 249 more" in out, True)
_, out, _ = run(github(), "--titles", "2", "zzz")
check("--titles limits the list", numbers(out), [397, 395])
check("no match is stated with how many were read", "Newest 6 issue(s): 0 hold a keyword" in out, True)

MANY = [issue(n, f"issue {n}", **({"pull_request": {}} if n % 2 else {})) for n in range(500, 0, -1)]
_, out, _ = run(github(listing=MANY), "--newest", "120", "zzz")
check("pages are read until enough issues are found", len(queries) - 1, 3)
check("only the number asked for is read", "Newest 120 issue(s)" in out, True)

code, out, err = run(github(broken="search"), "math_comments")
check("a failed search still lists the newest issues", numbers(out.split("\n\n")[0]), [395, 390, 389])
check("a failed search is reported", (code, "the search did not run" in err), (2, True))
code, _, err = run(github(broken="listing"), "math_comments")
check("a failed listing is reported", (code, "newest issues were not read" in err), (2, True))
for args in (["-R", "nope", "x"], ["--newest", "0", "x"], ["--titles", "-1", "x"], [" "], []):
    check(f"bad arguments {args}", run(github(), *args)[0], 2)

if failures:
    print("\n".join(failures))
    sys.exit(1)
print("find-filed-issue: all tests passed")

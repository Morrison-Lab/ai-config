#!/usr/bin/env python3
"""Tests for check-unowned-issues.py, with a known-unowned negative control.

A zero from the checker means nothing until it has been seen to report a
KNOWN unowned issue (shared/principles/fail-fast.md).
"""
import contextlib
import importlib.util
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "cui", Path(__file__).parent / "check-unowned-issues.py")
cui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cui)

NOW = datetime(2026, 11, 7, 9, 0, tzinfo=timezone.utc)
failures = 0


def check(name, condition):
    global failures
    print(("ok   " if condition else "FAIL ") + name)
    failures += 0 if condition else 1


def issue(number, labels, created="2026-11-07T07:00:00Z", prs=0, comments=()):
    return {"repo": "gha", "number": number, "title": f"t{number}", "labels": labels,
            "created_at": created, "open_pr_refs": prs, "comments": list(comments)}


found = cui.find_unowned([issue(1563, ["P1"])], NOW)
check("known unowned P1 is reported and overdue", len(found) == 1 and found[0]["overdue"])

found = cui.find_unowned([issue(2, ["P1"], created="2026-11-07T08:50:00Z")], NOW)
check("P1 inside the grace period is reported, not overdue",
      len(found) == 1 and not found[0]["overdue"])

check("linked open PR owns the issue", cui.find_unowned([issue(3, ["P1"], prs=1)], NOW) == [])
check("claim comment owns the issue",
      cui.find_unowned([issue(4, ["P1"], comments=["Claimed by thread X"])], NOW) == [])
check("an issue that Ezra asked only to have filed is left out, whatever its priority",
      cui.find_unowned([issue(14, ["P1", "file-only"]), issue(15, ["owed-followup", "file-only"])],
                       NOW, include_p3=True) == [])
check("unlabeled issue is ignored", cui.find_unowned([issue(5, ["bug"])], NOW) == [])

# A held branch, in the shape GitHub returned for Morrison-Lab/lds#2342.
COMMIT = "repos/Morrison-Lab/lds/commits/4826923792803770084cba2924bb1b81bdd28bd4"


def referenced(created="2026-11-06T00:03:16Z", path=COMMIT):
    return {"event": "referenced", "created_at": created,
            "commit_url": f"https://api.github.com/{path}"}


def reader(heads, pulls=(), branch_shas=(), error="HTTP 404"):
    answers = {f"{COMMIT}/branches-where-head": [{"name": n} for n in heads],
               f"{COMMIT}/pulls": list(pulls)}

    def read(path):
        if path.startswith("repos/Morrison-Lab/lds/pulls?state=all&head=Morrison-Lab:claude%2F"):
            return [{"head": {"sha": sha}} for sha in branch_shas]
        if path not in answers:
            raise cui.subprocess.CalledProcessError(1, ["gh"], stderr=error)
        return answers[path]
    return read


def stderr_of(call):
    caught = io.StringIO()
    with contextlib.redirect_stderr(caught):
        call()
    return caught.getvalue()


def held(events, read):
    return cui.held_branch(events, NOW, read)


BRANCH = "claude/project-thread-3fpv8u"
check("a pushed branch with no PR holds the issue", held([referenced()], reader([BRANCH])) == BRANCH)
check("a commit with a PR holds nothing", held([referenced()], reader([BRANCH], [{"number": 1}])) == "")
check("a commit whose PR was closed without merging holds nothing",
      held([referenced()], reader([BRANCH], branch_shas=[COMMIT.split("/")[-1]])) == "")
check("an earlier PR from a reused branch does not hide the hold",
      held([referenced()], reader([BRANCH], branch_shas=["0" * 40])) == BRANCH)
UNREADABLE = [referenced(path="repos/x/y/commits/1")]
check("a refused read is reported",
      "may be held" in stderr_of(lambda: held(UNREADABLE, reader([], error="HTTP 403"))))
check("a deleted commit is passed over silently", stderr_of(lambda: held(UNREADABLE, reader([]))) == "")
check("the default branch holds nothing", held([referenced()], reader(["main"])) == "")
check("a commit that ends no branch holds nothing", held([referenced()], reader([])) == "")
check("an old commit holds nothing",
      held([referenced("2026-10-20T00:00:00Z")], reader([BRANCH])) == "")
check("an unreadable commit is passed over",
      held([referenced(path="repos/x/y/commits/1"), referenced("2026-11-05T00:00:00Z")],
           reader([BRANCH])) == BRANCH)
check("other events are not read",
      held([{"event": "referenced", "created_at": "2026-11-06T00:00:00Z", "commit_url": None},
            {"event": "labeled", "created_at": "2026-11-06T00:00:00Z"}], reader([BRANCH])) == "")
unowned, held_items = cui.split_by(cui.find_unowned(
    [{**issue(70, ["P1"]), "held_branch": BRANCH}, issue(71, ["P1"])], NOW), "held_branch")
check("a held issue is listed apart from the unowned ones",
      [i["number"] for i in unowned] == [71] and [i["number"] for i in held_items] == [70])

# A written hold (ai-config#7876), in the wordings of sds#526, sds#592 and sds#594.
for text in ["Not started, by Ezra's instruction (2026-11-03).",
             "Part of the plan.\n\nA plan only: nothing here starts until Ezra says so.",
             "Do not start until Ezra says so.", "Don\u2019t start this without Ezra\u2019s yes.",
             "Nothing here starts until **Ezra** says so.", "Do not start without **Ezra**'s yes.",
             "**Not started**, by **Ezra**'s instruction.", "Don\u2019t start this until the vote.",
             "This issue is on hold.", "**Status:** on hold", "On hold: waiting for Ezra."]:
    check(f"written hold: {text!r}", cui.written_hold(text) != "")
for text in [None, "", "Not started yet.", "Work starts when someone takes it.",
             "The queue is put on hold by a freeze.", "Do not start the server until the port is free.",
             'The parent says "nothing here starts until Ezra says so".',
             "> Do not start until Ezra says so.", "```\nOn hold\n```", "~~~\nOn hold\n~~~", "## On hold label",
             "Nothing here starts until CI is green.", "Do not start work without a claim comment.",
             "The issue is on hold no longer.", "Print an `on hold` line.", "The on_hold flag is set.",
             "Do not start work until the vote-counting job is fixed.",
             "Do not start until CI says all checks pass.", "Do not start without CI's signal.",
             "    Status: on hold", "````\n```\nOn hold.\n```\n````"]:
    check(f"no written hold: {text!r}", cui.written_hold(text) == "")

API = "https://api.github.com/repos/Morrison-Lab/sds/issues/"
WEB = "https://github.com/Morrison-Lab/sds/issues/"
PLAN = {"body": "A plan only: nothing here starts until Ezra says so.", "html_url": WEB + "592"}
MIDDLE = {"body": "Step.", "html_url": WEB + "593", "parent_issue_url": API + "592"}


def hold(row, comments=(), rows=None, notes=None):
    def read_issue(path):
        if path.split("/")[-1] not in (rows or {}):
            raise cui.subprocess.CalledProcessError(1, ["gh"], stderr="HTTP 403")
        return rows[path.split("/")[-1]]
    return cui.hold_on({"body": "", "html_url": WEB + "526", **row}, list(comments), read_issue,
                       lambda path: (notes or {}).get(path.split("/")[-2], []))


check("a hold in the issue's own body is found", hold({"body": "On hold."}) == WEB + "526: On hold.")
check("a hold in a comment is found", "526" in hold({}, ["Do not start until Ezra says so."]))
check("a hold on the parent covers the issue",
      hold({"parent_issue_url": API + "592"}, rows={"592": PLAN}).startswith(WEB + "592: A plan only"))
check("a hold two levels up covers the issue",
      hold({"parent_issue_url": API + "593"}, rows={"592": PLAN, "593": MIDDLE}).startswith(WEB + "592"))
check("a hold in a parent's comment covers the issue",
      hold({"parent_issue_url": API + "593"}, rows={"592": {**PLAN, "body": ""}, "593": MIDDLE},
           notes={"593": [{"body": "On hold."}]}).startswith(WEB + "593"))
UNREAD = {"parent_issue_url": API + "592"}
def refuse(path):
    raise cui.subprocess.CalledProcessError(1, ["gh"], stderr="HTTP 403")
check("a parent's hold is kept when its comments cannot be read",
      cui.hold_on({"body": None, "html_url": WEB + "526", **UNREAD}, [], lambda path: PLAN, refuse)
      .startswith(WEB + "592"))
check("a grandparent's hold is found behind comments that cannot be read",
      cui.hold_on({"body": None, "html_url": WEB + "526", "parent_issue_url": API + "593"}, [],
                  lambda path: {"592": PLAN, "593": MIDDLE}[path.split("/")[-1]], refuse)
      .startswith(WEB + "592"))
check("an issue with no hold anywhere is not held",
      hold({"parent_issue_url": API + "592"}, rows={"592": {**PLAN, "body": "A plan."}}) == "")
LOOP = {**MIDDLE, "parent_issue_url": API + "593"}
check("a parent loop ends", hold({"parent_issue_url": API + "593"}, rows={"593": LOOP}) == "")
check("an unreadable parent is reported",
      "may be on hold" in stderr_of(lambda: hold({"parent_issue_url": API + "592"})))

found = cui.find_unowned([issue(6, ["P2"])], NOW)
check("old P2 is reported but never overdue", len(found) == 1 and not found[0]["overdue"])

found = cui.find_unowned([issue(7, ["owed-followup"])], NOW)
check("owed-followup issue is overdue after the grace period",
      len(found) == 1 and found[0]["overdue"])
check("an owed-followup with no P-label ranks 3", found[0]["rank"] == 3)

found = cui.find_unowned([issue(8, ["P2"]), issue(9, ["P1"])], NOW)
check("P1 sorts before P2", [i["number"] for i in found] == [9, 8])
check("the highest of two priority labels wins, whatever their order",
      cui.priority(["P3", "P1"]) == 1 and cui.priority(["P1", "P3"]) == 1)

CLAIM_PR = ("Working on this --- please hold off until I'm done.\n\n"
            "_Posted by Claude Code (AI agent) --- not written by a human._")
for body in ["Owner: alice", "Owner: @alice", "owner:bob", "Claimed by X", "**Claimed by** X",
             "Reproduced.\nClaimed by X", "Working on this.", "I'll take this one.", "I'll claim this.", CLAIM_PR,
             "Claiming #5704 and #5503: fixing both", "Claiming [ai-config#6719](https://x.test/6719) now",
             "Claimed: working on this now.", "Claiming this issue; a pull request will follow.",
             "Claude Code is working on this issue in a project thread."]:
    check(f"claim recognized: {body!r}",
          cui.find_unowned([issue(10, ["P1"], comments=[body])], NOW) == [])
for bodies in [["No one is working on this yet."], ["Nobody has claimed this."],
               ["This is not claimed by anyone."], ["Not claimed by anyone."],
               ["Is anyone working on this?"], ["> Working on this."],
               ["The parser claims the file is empty."],
               ["Claimed by nobody."], ["**Owner:** unassigned"],
               ["Claimed: working on this now.", "Claimed in error; releasing my claim."],
               [CLAIM_PR, "Done --- unclaiming this."]]:
    check(f"not a live claim: {bodies!r}",
          len(cui.find_unowned([issue(12, ["P1"], comments=bodies)], NOW)) == 1)
check("a claim after a release owns the issue",
      cui.find_unowned([issue(12, ["P1"], comments=["Unclaiming this.", CLAIM_PR])], NOW) == [])
check("unrelated comment is not a claim",
      len(cui.find_unowned([issue(11, ["P1"], comments=["Reproduced on main"])], NOW)) == 1)

p3 = [issue(13, ["P3"])]
check("P3 is left out by default", cui.find_unowned(p3, NOW) == [])
found = cui.find_unowned(p3, NOW, include_p3=True)
check("P3 is reported with include_p3", [i["number"] for i in found] == [13])
check("P3 alone does not fail the default run", cui.exit_code(found) == 0)
check("--any fails on an unowned P3", cui.exit_code(found, True) == 1)
check("--any passes when nothing is unowned", cui.exit_code([], True) == 0)


def fake_gh(path):
    if "issues?state=open" in path:
        return [{"number": n, "title": "t", "labels": [{"name": label}],
                 "created_at": "2026-11-07T07:00:00Z"} for n, label in [(14, "P1"), (15, "P3")]]
    paths.append(path)
    return []


real_gh, paths = cui.gh, []
cui.gh = fake_gh
check("load_repo skips P3 by default", [i["number"] for i in cui.load_repo("x")] == [14])
check("a skipped P3 costs no per-issue request", not any("/issues/15/" in p for p in paths))
check("load_repo reads P3 with include_p3",
      [i["number"] for i in cui.load_repo("x", True)] == [14, 15])


def fake_gh_held(path):
    if path.endswith("/issues/14/timeline"):
        return [referenced(created=cui.datetime.now(cui.timezone.utc).isoformat())]
    return reader([BRANCH])(path) if path.startswith(COMMIT) or "head=" in path else fake_gh(path)


def run_main():
    shown = io.StringIO()
    sys.argv = ["check-unowned-issues.py", "--repo", "x"]
    with contextlib.redirect_stdout(shown):
        code = cui.main()
    return code, shown.getvalue()


code, shown = run_main()
check("an old unowned P1 fails the run", code == 1 and "OVERDUE P1 Morrison-Lab/x#14" in shown)
cui.gh = fake_gh_held
code, shown = run_main()
check("a held P1 is printed as held and does not fail the run",
      code == 0 and f"held P1 Morrison-Lab/x#14 by branch {BRANCH}" in shown and "OVERDUE" not in shown)
cui.gh = lambda path: ([{**row, "body": "On hold.", "html_url": WEB + "14"} for row in fake_gh(path)]
                       if "issues?state=open" in path else fake_gh(path))
code, shown = run_main()
check("a P1 on hold is printed with its sentence and does not fail the run",
      code == 0 and "on hold P1 Morrison-Lab/x#14" in shown and "14: On hold." in shown
      and "OVERDUE" not in shown)
cui.gh = real_gh

full_page = [{"title": "a ][ b"}] * cui.PER_PAGE
fake_pages = {1: full_page, 2: [{"title": "c"}]}
real_fetch = cui.fetch_page
cui.fetch_page = lambda path, page: fake_pages[page]
rows = cui.gh("repos/x/y/issues")
cui.fetch_page = real_fetch
check("explicit paging joins pages and leaves '][' inside titles alone",
      len(rows) == cui.PER_PAGE + 1 and rows[0]["title"] == "a ][ b" and rows[-1]["title"] == "c")

import subprocess


def fake_load_repo(repo, include_p3=False):
    if repo == "bad":
        raise subprocess.CalledProcessError(1, "gh")
    return [issue(12, ["P1"])]


cui.load_repo = fake_load_repo
got, failed = cui.load(["bad", "good"])
check("one unreadable repo is reported and the others still load",
      failed == ["bad"] and [i["number"] for i in got] == [12])

for stderr, words in [("gh: Not Found (HTTP 404)", "cannot see it"), ("gh: ... (HTTP 403)", "was refused"),
                      ("connection reset", "request failed")]:
    check(f"unread reason for {stderr!r}", words in cui.unread_reason(stderr))
for repos, expected in [(["bad", "good"], 1), (["bad"], 2)]:
    sys.argv = ["check-unowned-issues.py", *(f"--repo={repo}" for repo in repos)]
    check(f"main() over {repos} exits {expected}", cui.main() == expected)

# main() must pass --any through to the load, the filter and the exit code.
cui.load_repo = lambda repo, include_p3=False: [issue(16, ["P3"])] if include_p3 else []
for flags, expected in [([], 0), (["--any"], 1)]:
    sys.argv = ["check-unowned-issues.py", "--repo", "x", *flags]
    check(f"main() with {flags} exits {expected}", cui.main() == expected)

sys.exit(1 if failures else 0)

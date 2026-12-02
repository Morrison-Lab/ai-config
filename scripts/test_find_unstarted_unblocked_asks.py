#!/usr/bin/env python3
"""Regression tests for find-unstarted-unblocked-asks.py.

The blocker parsing and the verdict are pure functions, so these run offline
with no `gh` call. `scan` is tested with its fetch and search functions monkeypatched.
The lds#2313 fixture is the first run's false positive: work that landed
without naming its issue, which must come back as "verify", not "unstarted".

The load-bearing fixture is the lds#3523 shape (ai-config#6333): an issue Ezra
asked for, blocked by a PR that has merged, with no PR of its own. The
negative control checks that the same issue is not reported once a PR
cross-references it, so a script that reports everything also fails here.
"""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "find_unstarted", Path(__file__).parent / "find-unstarted-unblocked-asks.py"
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

passes = 0
failures = 0


def check(name, condition):
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1


O, R = "Morrison-Lab", "lds"

# --- body_blocker_refs -------------------------------------------------------
check("bare #N after 'blocked by' resolves to this repo",
      mod.body_blocker_refs("Blocked by #3507.", O, R) == {(O, R, 3507)})
check("repo#N after 'waits on' keeps its repo",
      mod.body_blocker_refs("This waits on mlg#12 first.", O, R) == {(O, "mlg", 12)})
check("owner/repo#N after 'depends on'",
      mod.body_blocker_refs("Depends on Morrison-Lab/gha#2272", O, R)
      == {(O, "gha", 2272)})
check("markdown link after 'once'",
      mod.body_blocker_refs(
          "Start once [lds#3507](https://github.com/Morrison-Lab/lds/pull/3507) merges.",
          O, R) == {(O, R, 3507)})
check("a list of refs after one phrase",
      mod.body_blocker_refs("Waiting on #1, #2 and mlg#3", O, R)
      == {(O, R, 1), (O, R, 2), (O, "mlg", 3)})
check("a ref with no blocker phrase is not a blocker",
      mod.body_blocker_refs("See #3507 for background.", O, R) == set())
check("empty body", mod.body_blocker_refs(None, O, R) == set())

# --- is_asked ------------------------------------------------------------------
rx = mod.DEFAULT_ASKED_RX
check("'Ezra asked' counts", mod.is_asked("Ezra asked for this on 2026-12-01.", rx))
check("'requested by Ezra' counts", mod.is_asked("Requested by Ezra in chat.", rx))
check("'Ezra said yes' counts", mod.is_asked("Ezra said yes to filing it.", rx))
check("a mention of Ezra alone does not count",
      not mod.is_asked("Ezra's notes cover this topic.", rx))
check("the verb must be in the same sentence",
      not mod.is_asked("Ezra wrote the notes. Someone asked later.", rx))

# --- classify ------------------------------------------------------------------
asked = {"body": "Ezra asked for this. Blocked by #3507."}
ref = (O, R, 3507)
check("lds#3523 shape: asked, blocker closed, no PR -> unstarted",
      mod.classify(asked, {ref: "closed"}, []) == "unstarted")
check("NEGATIVE CONTROL: an open PR cross-references it -> started",
      mod.classify(asked, {ref: "closed"}, ["open"]) == "started")
check("a merged PR counts as started",
      mod.classify(asked, {ref: "closed"}, ["merged"]) == "started")
check("only a closed unmerged PR -> still unstarted",
      mod.classify(asked, {ref: "closed"}, ["closed"]) == "unstarted")
check("a blocker still open -> blocked",
      mod.classify(asked, {ref: "closed", (O, R, 1): "open"}, []) == "blocked")
check("an unreadable blocker is never treated as closed",
      mod.classify(asked, {ref: None}, []) == "unreadable")
check("no blocker -> no-blocker",
      mod.classify(asked, {}, []) == "no-blocker")
check("not asked -> not-asked",
      mod.classify({"body": "Blocked by #3507."}, {ref: "closed"}, []) == "not-asked")

# --- scan with fetches monkeypatched -----------------------------------------
issues = [
    {"number": 3523, "title": "unstarted", "html_url": "u1",
     "body": "Ezra asked for it. Blocked by #3507."},
    {"number": 3524, "title": "started", "html_url": "u2",
     "body": "Ezra asked for it. Blocked by #3507."},
    {"number": 3525, "title": "not asked", "html_url": "u3",
     "body": "Blocked by #3507."},
]
mod.open_issues = lambda owner, repo: issues
mod.ref_state = lambda owner, repo, number: "closed"
mod.linked_pr_states = lambda owner, repo, number: ["open"] if number == 3524 else []
mod.traces = lambda owner, repo, number: []
found, examined = mod.scan("Morrison-Lab/lds", rx)
check("scan examines every open issue", examined == 3)
check("scan reports only the unstarted asked-for issue",
      [f["number"] for f in found] == [3523])
check("scan names the cleared blocker",
      found and found[0]["blockers"] == ["Morrison-Lab/lds#3507: closed"])
check("with no trace the verdict is unstarted",
      found and found[0]["verdict"] == "unstarted")

# lds#2313 shape: the work landed in a PR that never linked the issue.
mod.traces = lambda owner, repo, number: ["PR #2400 (closed): Move the synthetic data"]
found, _ = mod.scan("Morrison-Lab/lds", rx)
check("a PR or commit mentioning the issue turns unstarted into verify",
      found and found[0]["verdict"] == "verify"
      and found[0]["traces"] == ["PR #2400 (closed): Move the synthetic data"])
check("every verdict scan can report has output text",
      set(mod.VERDICT_TEXT) == {"unstarted", "verify", "unreadable"})
mod.traces = lambda owner, repo, number: []
check("main exits 1 when it finds one",
      mod.main(["-R", "Morrison-Lab/lds", "--json"]) == 1)
issues.pop(0)
check("main exits 0 when nothing is unstarted",
      mod.main(["-R", "Morrison-Lab/lds"]) == 0)

print(f"\n{passes} passed, {failures} failed")
raise SystemExit(1 if failures else 0)

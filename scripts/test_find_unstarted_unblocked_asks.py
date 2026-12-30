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
check("lds#3523's own wording: 'after [#3507](url) merges'",
      mod.body_blocker_refs(
          "(after [#3507](https://github.com/Morrison-Lab/lds/pull/3507) merges, since)",
          O, R) == {(O, R, 3507)})
check("narrative 'after': a follow-up filed after a merged PR has no blocker",
      mod.body_blocker_refs("Filed after #6324 merged, as a follow-up.", O, R) == set())
check("narrative 'after': 'after #2825 it holds' has no blocker",
      mod.body_blocker_refs("Model Selection moves up: after #2825 it holds only", O, R)
      == set())
check("a link labeled #N takes its repository from the URL, not the label",
      mod.body_blocker_refs(
          "Blocked by [#2272](https://github.com/Morrison-Lab/gha/pull/2272).", O, R)
      == {(O, "gha", 2272)})
check("a 'Depends on' heading followed by a list",
      mod.body_blocker_refs(
          "## Depends on\n\n- #2831 Phases 1 to 3\n- The Resampling work (#2825).\n\n## Plan\n- #9",
          O, R) == {(O, R, 2831), (O, R, 2825)})
check("'Blocked by:' with a colon",
      mod.body_blocker_refs("Blocked by: #3507", O, R) == {(O, R, 3507)})
check("bold '**Blocked by**' (lds#2944's form)",
      mod.body_blocker_refs(
          "**Blocked by** [lds#2939](https://github.com/Morrison-Lab/lds/issues/2939)", O, R)
      == {(O, "lds", 2939)})
check("'once #N has merged', 'after #N goes in' and 'once #N is in main'",
      mod.body_blocker_refs(
          "Start once #1 has merged. Then after #2 goes in, and once #3 is in main.", O, R)
      == {(O, R, 1), (O, R, 2), (O, R, 3)})
check("a 'Dependencies' heading of packages names no blocker",
      mod.body_blocker_refs("## Dependencies\n\n- R package `x` (see #123 for the bump)", O, R)
      == set())

# --- is_asked ------------------------------------------------------------------
rx = mod.DEFAULT_ASKED_RX
check("'Ezra asked' counts", mod.is_asked("Ezra asked for this on 2026-12-01.", rx))
check("'requested by Ezra' counts", mod.is_asked("Requested by Ezra in chat.", rx))
check("'Ezra said yes' counts", mod.is_asked("Ezra said yes to filing it.", rx))
check("a mention of Ezra alone does not count",
      not mod.is_asked("Ezra's notes cover this topic.", rx))
check("the verb must be in the same sentence",
      not mod.is_asked("Ezra wrote the notes. Someone asked later.", rx))
check("a negated ask does not count",
      not mod.is_asked("Ezra never asked for this; it is an idea.", rx))
check("a plan that says it starts no work is held (lds#2320)",
      not mod.is_asked("Ezra asked for a plan. Nothing here starts work: a "
                       "workstream starts when Ezra says so.", rx))
check("an empty hold pattern turns the hold off",
      mod.is_asked("Ezra asked for a plan. Nothing here starts work.", rx, ""))

# --- classify ------------------------------------------------------------------
asked = {"body": "Ezra asked for this. Blocked by #3507."}
ref = (O, R, 3507)
CLEARED = "2026-12-02T09:00:00Z"
merged_pr = {"state": "closed", "merged": True, "closed_at": CLEARED}
open_pr = {"state": "open", "merged": False, "closed_at": None}
abandoned_pr = {"state": "closed", "merged": False, "closed_at": CLEARED}
closed_issue = {"state": "closed", "merged": None, "closed_at": CLEARED}


def pr(state, merged_at=None):
    return {"state": state, "merged_at": merged_at}


check("lds#3523 shape: asked, blocker closed, no PR -> unstarted",
      mod.classify(asked, {ref: merged_pr}, []) == "unstarted")
check("NEGATIVE CONTROL: an open PR cross-references it -> started",
      mod.classify(asked, {ref: merged_pr}, [pr("open")]) == "started")
check("a PR merged after the blocker closed counts as started",
      mod.classify(asked, {ref: merged_pr},
                   [pr("closed", "2026-12-02T10:00:00Z")]) == "started")
check("a PR merged before the blocker closed only mentions it (lds#3455)",
      mod.classify(asked, {ref: merged_pr},
                   [pr("closed", "2026-11-30T10:00:00Z")]) == "unstarted")
check("only a closed unmerged PR -> still unstarted",
      mod.classify(asked, {ref: merged_pr}, [pr("closed")]) == "unstarted")
check("a closed blocker issue clears it",
      mod.classify(asked, {ref: closed_issue}, []) == "unstarted")
check("a blocker still open -> blocked",
      mod.classify(asked, {ref: merged_pr, (O, R, 1): open_pr}, []) == "blocked")
check("a blocker PR closed without merging does not clear it",
      mod.classify(asked, {ref: abandoned_pr}, []) == "abandoned")
check("an open PR after an abandoned blocker PR was replaced -> started",
      mod.classify(asked, {ref: abandoned_pr}, [pr("open")]) == "started")
check("an unreadable blocker is never treated as closed",
      mod.classify(asked, {ref: None}, []) == "unreadable")
check("no blocker -> no-blocker",
      mod.classify(asked, {}, []) == "no-blocker")
check("not asked -> not-asked",
      mod.classify({"body": "Blocked by #3507."}, {ref: merged_pr}, []) == "not-asked")

# --- repository of an issue object ---------------------------------------------
check("repository_url names a blocker's repository",
      mod._repo_of({"repository_url": "https://api.github.com/repos/Morrison-Lab/gha"},
                   O, R) == (O, "gha"))
check("repository.full_name is the fallback",
      mod._repo_of({"repository": {"full_name": "Morrison-Lab/mlg"}}, O, R) == (O, "mlg"))

# --- scan with fetches monkeypatched -----------------------------------------
issues = [
    {"number": 3523, "title": "unstarted", "html_url": "u1",
     "body": "Ezra asked for it. Blocked by #3507."},
    {"number": 3524, "title": "started", "html_url": "u2",
     "body": "Ezra asked for it. Blocked by #3507."},
    {"number": 3525, "title": "not asked", "html_url": "u3",
     "body": "Blocked by #3507."},
    {"number": 3526, "title": "asked only to file", "html_url": "u4",
     "body": "Ezra asked for it. Blocked by #3507.", "labels": [{"name": "file-only"}]},
]
mod.open_issues = lambda owner, repo: issues
mod.ref_state = lambda owner, repo, number: merged_pr
mod.linked_prs = lambda owner, repo, number: [pr("open")] if number == 3524 else []
mod.traces = lambda owner, repo, number: []
found, examined = mod.scan("Morrison-Lab/lds", rx)
check("scan examines every open issue", examined == 4)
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
      set(mod.VERDICT_TEXT)
      == {"unstarted", "verify", "unsearched", "unreadable", "abandoned"})


def failed_search(owner, repo, number):
    raise RuntimeError("search/issues: HTTP 403 rate limit")


mod.traces = failed_search
found, _ = mod.scan("Morrison-Lab/lds", rx)
check("a failed search is reported as unsearched, never as no mention",
      found and found[0]["verdict"] == "unsearched"
      and found[0]["traces"][0].startswith("search failed"))


def failing_run(*args, **kwargs):
    class Proc:
        returncode, stdout, stderr = 1, "", "HTTP 403: rate limit"
    return Proc()


real_run = mod.subprocess.run
mod.subprocess.run = failing_run
try:
    mod.search_items("issues", "repo:x/y 1")
    raised = False
except RuntimeError:
    raised = True
mod.subprocess.run = real_run
check("search_items raises on a failed search instead of returning []", raised)
mod.traces = lambda owner, repo, number: []
check("main exits 1 when it finds one",
      mod.main(["-R", "Morrison-Lab/lds", "--json"]) == 1)
issues.pop(0)
check("main exits 0 when nothing is unstarted",
      mod.main(["-R", "Morrison-Lab/lds"]) == 0)

print(f"\n{passes} passed, {failures} failed")
raise SystemExit(1 if failures else 0)

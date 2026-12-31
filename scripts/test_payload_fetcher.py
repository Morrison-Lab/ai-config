#!/usr/bin/env python3
"""Tests for scripts/lib/payload_fetcher.py and the --from-json path.

ai-config#2441: check-pr-fully-clean.py hard-required `gh`, so the corpus's
deterministic fully-clean instrument could not run in remote/web sessions.

The cases that matter most here are the NEGATIVE ones, and for a reason
specific to this script: exit 1 is its "NOT fully clean" verdict. So a payload
that cannot be read must exit 2, not 1 -- otherwise a data problem is
indistinguishable from a finding about the PR. Every "must error" case below
asserts the exit CODE, not merely that something went wrong.

Two groups earn their place beyond that. The false-clean guard pins the one
shape that scored exit 0 wrongly (a `pr` with no `headRefOid`, which made
`"" in body` true for every comment). And the routing group asserts against
`PayloadFetcher.seen`, because a `fetch()` call site left as `run_cmd` is
invisible to an output-only test: `run_cmd` raises SystemExit(2) when `gh` is
absent, so the miss aborts the run in exactly the environment this feature
targets. Two such call sites survived mutation before those cases existed.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
from payload_fetcher import PayloadError, PayloadFetcher  # noqa: E402

SCRIPT = Path(__file__).parent / "check-pr-fully-clean.py"
HEAD = "abc1234def5678901234567890abcdef12345678"

passes = 0
failures = 0


def check(name, cond):
    global passes, failures
    if cond:
        passes += 1
        print(f"PASS: {name}")
    else:
        failures += 1
        print(f"FAIL: {name}")


def base_payload():
    return {
        "repo": "example-org/example-repo",
        "pr": {
            "headRefOid": HEAD,
            "headRefName": "feat/example",
            "state": "OPEN",
            "reviewDecision": "",
            "commits": [{"committedDate": "2026-08-30T01:00:00Z"}],
            "reviews": [],
            "comments": [
                {
                    "body": "**Claude finished review**\n\n### Verdict\n"
                            f"**Ready for merge**\n\nReviewed commit: {HEAD}\n\n"
                            '<!-- review-data:\n{"schema_version": "1.0", '
                            f'"commit_sha": "{HEAD}", "verdict": "CLEAN", '
                            '"findings": []}\n-->',
                    "author": {"login": "github-actions"},
                    "createdAt": "2026-08-30T01:05:00Z",
                    "authorAssociation": "NONE",
                }
            ],
        },
        "check_runs": [
            {"name": "validate", "status": "completed",
             "conclusion": "success", "html_url": "https://example.invalid/1"},
        ],
        "review_threads": [],
        "merge_blockers": [],
        "preview_deploy": {"status": "exempt",
                           "stamp": "PREVIEW EXEMPT: example-org/example-repo#2629 head 0000000 (no preview)"},
    }


def run_script(payload):
    """Run the real CLI against *payload*; return (exit_code, output)."""
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as fh:
        json.dump(payload, fh)
        path = fh.name
    try:
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "2629", "-R", "example-org/example-repo",
             "--from-json", path],
            capture_output=True, encoding="utf-8", check=False,
        )
        return res.returncode, (res.stdout or "") + (res.stderr or "")
    finally:
        Path(path).unlink(missing_ok=True)


def main():
    # --- end-to-end exit codes: the three states must stay distinct ---
    code, out = run_script(base_payload())
    check("a clean payload exits 0", code == 0)
    check("...and says FULLY CLEAN", "FULLY CLEAN" in out)

    p = base_payload()
    p["check_runs"][0] = {"name": "validate", "status": "in_progress",
                          "conclusion": None, "html_url": "x"}
    code, out = run_script(p)
    check("a pending check exits 1 (not clean)", code == 1)

    p = base_payload()
    p["check_runs"][0]["conclusion"] = "failure"
    code, _ = run_script(p)
    check("a failed check exits 1 (not clean)", code == 1)

    # --- legacy commit statuses in payload mode (ai-config#3106) ---
    code, out = run_script(base_payload())
    check("a payload without commit_statuses says so in a NOTE",
          code == 0 and "commit statuses not checked" in out)
    for value, want, needle in (
        ([], 0, "FULLY CLEAN"),
        ([{"context": "jules/review", "state": "success"}], 0, "FULLY CLEAN"),
        ([{"context": "jules/review", "state": "pending"}], 1, "jules/review"),
        ({"error": "fetch failed: HTTP 502"}, 2, "HTTP 502"),
        ("oops", 2, "commit_statuses"),
    ):
        code, out = run_script({**base_payload(), "commit_statuses": value})
        check(f"commit_statuses {value!r} exits {want} and says why",
              code == want and needle in out and "commit statuses not checked" not in out)

    # --- merge prerequisites in payload mode (ai-config#6398) ---
    p = base_payload()
    p["merge_blockers"] = ["#41 is open and must merge first"]
    code, out = run_script(p)
    check("an open merge prerequisite exits 1 (not clean)", code == 1)
    check("...and names the prerequisite", "#41" in out)

    p = base_payload()
    del p["merge_blockers"]
    code, out = run_script(p)
    check("a payload without merge_blockers exits 2, NOT 0", code == 2)
    check("...and names merge_blockers", "merge_blockers" in out)

    p = base_payload()
    p["merge_blockers"] = {"error": "HTTP 502"}
    code, out = run_script(p)
    check("a failed merge_blockers read exits 2", code == 2)
    check("...and never says FULLY CLEAN", "FULLY CLEAN" not in out)

    p = base_payload()
    p["merge_blockers"] = "none"
    code, _ = run_script(p)
    check("merge_blockers as a string exits 2", code == 2)

    # --- preview deployed for the head, in payload mode (ai-config#6603) ---
    p = base_payload()
    p["preview_deploy"] = {"status": "missing", "stamp": "PREVIEW NOT DEPLOYED: example-org/example-repo"
                           "#2629 head 0000000 (preview build run 1 is in_progress)"}
    code, out = run_script(p)
    check("a preview not deployed for the head exits 1 (not clean)", code == 1)
    check("...and prints the NOT DEPLOYED stamp", "PREVIEW NOT DEPLOYED" in out)

    p = base_payload()
    del p["preview_deploy"]
    code, out = run_script(p)
    check("a payload without preview_deploy exits 2, NOT 0", code == 2)

    p = base_payload()
    p["preview_deploy"] = {"error": "HTTP 502"}
    code, out = run_script(p)
    check("a failed preview_deploy read exits 2", code == 2 and "FULLY CLEAN" not in out)

    # --- the safety property: unusable data is exit 2, never exit 1 ---
    p = base_payload()
    del p["check_runs"]
    code, out = run_script(p)
    check("missing check_runs exits 2, NOT 1", code == 2)
    check("...and names the missing key", "check_runs" in out)
    check("...and does not claim a verdict", "FULLY CLEAN" not in out)

    p = base_payload()
    del p["pr"]
    code, _ = run_script(p)
    check("missing pr key exits 2", code == 2)

    code, out = run_script([1, 2, 3])
    check("a non-object payload exits 2", code == 2)

    # a file that is not JSON at all
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as fh:
        fh.write("{not json")
        bad = fh.name
    res = subprocess.run(
        [sys.executable, str(SCRIPT), "2629", "-R", "example-org/example-repo",
         "--from-json", bad],
        capture_output=True, encoding="utf-8", check=False,
    )
    Path(bad).unlink(missing_ok=True)
    check("malformed JSON exits 2", res.returncode == 2)

    res = subprocess.run(
        [sys.executable, str(SCRIPT), "2629", "-R", "example-org/example-repo",
         "--from-json", "/nonexistent/payload.json"],
        capture_output=True, encoding="utf-8", check=False,
    )
    check("a missing payload file exits 2", res.returncode == 2)

    # --- unit-level fetcher behaviour ---
    f = PayloadFetcher(base_payload())
    check(
        "check_runs accepted as a bare list",
        json.loads(f(["gh", "api", "repos/o/r/commits/deadbeef/check-runs?per_page=100"]))
        ["check_runs"][0]["name"] == "validate",
    )
    f2 = PayloadFetcher({**base_payload(), "check_runs": {"check_runs": [{"name": "x"}]}})
    check(
        "check_runs accepted as a REST envelope",
        json.loads(f2(["gh", "api", "repos/o/r/commits/d/check-runs"]))["check_runs"][0]["name"] == "x",
    )
    check(
        "gh repo view returns the bare repo string",
        PayloadFetcher(base_payload())(
            ["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"]
        ) == "example-org/example-repo",
    )

    # The deliberate asymmetry: an absent Actions-run entry is tolerated,
    # because the workflow-path lookup is a refinement and the payload cannot
    # be built by someone who does not yet know the run ids. Everything else
    # is fail-closed. If this ever becomes an error, a payload will be
    # unbuildable in practice.
    check(
        "an absent actions_runs entry returns {} rather than raising",
        json.loads(PayloadFetcher(base_payload())(
            ["gh", "api", "repos/o/r/actions/runs/12345"])) == {},
    )
    check(
        "a present actions_runs entry is served",
        json.loads(PayloadFetcher({**base_payload(),
                                   "actions_runs": {"9": {"path": ".github/workflows/v.yml"}}})(
            ["gh", "api", "repos/o/r/actions/runs/9"]))["path"] == ".github/workflows/v.yml",
    )

    # --- the false-clean guard (the defect --from-json introduced) ---
    p = base_payload()
    del p["pr"]["headRefOid"]
    p["pr"]["comments"][0]["body"] = (
        "**Claude finished review**\n\n### Verdict\n**Ready for merge**\n\n"
        "Reviewed commit: deadbeefdeadbeefdeadbeefdeadbeefdeadbeef"
    )
    code, out = run_script(p)
    check("a pr with no headRefOid exits 2, NOT 0", code == 2)
    check("...and never says FULLY CLEAN", "FULLY CLEAN" not in out)
    check("...and names headRefOid", "headRefOid" in out)

    p = base_payload()
    p["pr"]["headRefOid"] = "   "
    code, _ = run_script(p)
    check("a blank headRefOid exits 2", code == 2)

    # --- wrong-typed values must be exit 2, not exit 1 (they raise
    #     AttributeError deep in pull_request.py, not PayloadError) ---
    for mutate, label in [
        (lambda p: p.__setitem__("pr", "oops"), "pr as a string"),
        (lambda p: p.__setitem__("pr", []), "pr as a list"),
        (lambda p: p.__setitem__("pr", None), "pr as null"),
        (lambda p: p["pr"].__setitem__("commits", "oops"), "pr.commits as a string"),
        (lambda p: p["pr"].__setitem__("comments", "oops"), "pr.comments as a string"),
        (lambda p: p.__setitem__("check_runs", ["oops"]), "a string check-run entry"),
    ]:
        p = base_payload()
        mutate(p)
        code, _ = run_script(p)
        check(f"{label} exits 2, NOT 1", code == 2)

    # --- routing: every gh call site must go through the fetcher ---
    # Asserted on `seen` rather than on output, because a call site left as
    # run_cmd raises SystemExit(2) where `gh` is absent -- which looks like a
    # usage error, not like a routing bug.
    f = PayloadFetcher({**base_payload(),
                        "actions_runs": {"900": {"path": ".github/workflows/v.yml"}}})
    pr_obj = json.loads(f(["gh", "pr", "view", "1", "--repo", "o/r", "--json", "x"]))
    check("routing: gh pr view is served", pr_obj["headRefOid"] == HEAD)
    f(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
    f(["gh", "api", "repos/o/r/commits/x/check-runs?per_page=100"])
    f(["gh", "api", "repos/o/r/actions/runs/900"])
    f(["gh", "api", "graphql", "-f", "query=...", "-F", "owner=o", "-F", "name=r", "-F", "n=1"])
    check("routing: all five command shapes recorded", len(f.seen) == 5)

    # --- review_threads payload validation and verdicts ---
    p = base_payload()
    del p["review_threads"]
    code, _ = run_script(p)
    check("missing review_threads exits 2, NOT 1", code == 2)

    p = base_payload()
    p["review_threads"] = "invalid"
    code, _ = run_script(p)
    check("review_threads as string exits 2, NOT 1", code == 2)

    p = base_payload()
    p["review_threads"] = ["invalid"]
    code, _ = run_script(p)
    check("review_threads with non-dict item exits 2, NOT 1", code == 2)

    p = base_payload()
    p["review_threads"] = [
        {"id": "t1", "isResolved": False, "isOutdated": False, "path": "src/main.py", "line": 42}
    ]
    code, out = run_script(p)
    check("unresolved live review thread exits 1 (not clean)", code == 1)
    check("...and names path and line", "src/main.py:42" in out)

    p = base_payload()
    p["review_threads"] = [
        {"id": "t2", "isResolved": False, "isOutdated": True, "path": "src/old.py", "line": 10}
    ]
    code, out = run_script(p)
    check("unresolved outdated review thread exits 0 (clean)", code == 0)
    check("...and notes outdated thread", "Unresolved outdated review thread at src/old.py:10" in out)

    p = base_payload()
    p["review_threads"] = [
        {"id": "t3", "is_resolved": False, "is_outdated": False, "path": "src/snake.py", "line": 7}
    ]
    code, out = run_script(p)
    check("snake_case is_resolved False blocks clean status", code == 1)
    check("...and names snake_case path and line", "src/snake.py:7" in out)

    # --- reviewRequests payload validation and in-flight reviews ---
    p = base_payload()
    p["pr"]["reviewRequests"] = "invalid"
    code, _ = run_script(p)
    check("pr.reviewRequests as string exits 2, NOT 1", code == 2)

    p = base_payload()
    p["pr"]["reviewRequests"] = ["invalid"]
    code, _ = run_script(p)
    check("pr.reviewRequests with non-dict item exits 2, NOT 1", code == 2)

    p = base_payload()
    p["pr"]["reviewRequests"] = [{"login": "copilot-pull-request-reviewer"}]
    code, out = run_script(p)
    check("pending review request in flight exits 1 (not clean)", code == 1)
    check("...and names in-flight reviewer", "copilot-pull-request-reviewer" in out)

    # --- review_comments endpoint and Copilot empty-Balanced carve-out in --from-json ---
    f_comments = PayloadFetcher({**base_payload(), "review_comments": [{"id": 1, "body": "test"}]})
    res_comments = json.loads(f_comments(["gh", "api", "repos/o/r/pulls/1/comments?per_page=100"]))
    check("routing: pulls/comments served from review_comments", res_comments == [{"id": 1, "body": "test"}])

    f_pr_comments = PayloadFetcher({
        **base_payload(),
        "pr": {**base_payload()["pr"], "reviewComments": [{"id": 2, "body": "from_pr"}]},
    })
    res_pr_comments = json.loads(f_pr_comments(["gh", "api", "repos/o/r/pulls/1/comments?per_page=100"]))
    check("routing: pulls/comments served from pr.reviewComments fallback", res_pr_comments == [{"id": 2, "body": "from_pr"}])

    f_bad_comments = PayloadFetcher({**base_payload(), "review_comments": "not-a-list"})
    try:
        f_bad_comments(["gh", "api", "repos/o/r/pulls/1/comments"])
        check("non-list review_comments raises PayloadError", False)
    except PayloadError:
        check("non-list review_comments raises PayloadError", True)

    f_missing_comments = PayloadFetcher(base_payload())
    try:
        f_missing_comments(["gh", "api", "repos/o/r/pulls/1/comments"])
        check("missing review_comments raises PayloadError", False)
    except PayloadError:
        check("missing review_comments raises PayloadError", True)

    # End-to-end Copilot empty-Balanced carve-out under --from-json
    old_sha = "1111111111111111111111111111111111111111"
    copilot_prior_not_clean = {
        "body": (
            "<!-- ccr-overview-v2 -->\n\n"
            "## Copilot review overview\n\n"
            "### Changes recommended\n\n"
            "**Review effort:** Balanced  \n"
            "**Findings:** 1"
        ),
        "author": {"login": "Copilot"},
        "submittedAt": "2026-08-30T01:10:00Z",
        "commit": {"oid": old_sha},
        "state": "COMMENTED",
    }
    copilot_empty_balanced = {
        "body": (
            "<!-- ccr-overview-v2 -->\n\n"
            "## Copilot review overview\n\n"
            "### Needs a closer look\n\n"
            "The broad changes warrant final human review.\n\n"
            "**Review effort:** Balanced  \n"
            "**Findings:** None"
        ),
        "author": {"login": "Copilot"},
        "submittedAt": "2026-08-30T01:20:00Z",
        "commit": {"oid": HEAD},
        "state": "COMMENTED",
    }
    # Clean when review_comments is empty
    p_copilot_clean = base_payload()
    p_copilot_clean["pr"]["reviews"] = [copilot_prior_not_clean, copilot_empty_balanced]
    p_copilot_clean["review_comments"] = []
    code, out = run_script(p_copilot_clean)
    check("copilot empty-Balanced with empty review_comments exits 0 in --from-json", code == 0)
    check("...and reports FULLY CLEAN", "FULLY CLEAN" in out)

    # Blocks when review_comments has live inline comment on HEAD
    p_copilot_blocked = base_payload()
    p_copilot_blocked["pr"]["reviews"] = [copilot_prior_not_clean, copilot_empty_balanced]
    p_copilot_blocked["review_comments"] = [
        {"author": {"login": "Copilot"}, "commit_id": HEAD}
    ]
    code, out = run_script(p_copilot_blocked)
    check("copilot empty-Balanced with live inline comment exits 1 in --from-json", code == 1)

    # Missing review_comments key in --from-json when carve-out evaluated exits 2 (usage error), NOT 1
    p_copilot_missing = base_payload()
    p_copilot_missing["pr"]["reviews"] = [copilot_prior_not_clean, copilot_empty_balanced]
    # base_payload() does not include review_comments or pr.reviewComments
    code, out = run_script(p_copilot_missing)
    check("copilot empty-Balanced missing review_comments exits 2 (usage error), NOT 1", code == 2)
    check("...and names unusable payload in message", "payload is unusable" in out)

    # An end-to-end run WITHOUT -R must exercise resolve_repo through the
    # payload rather than shelling out; a run WITH a realistic Actions URL
    # must exercise the actions/runs call site.
    p = base_payload()
    p["check_runs"][0]["html_url"] = (
        "https://github.com/example-org/example-repo/actions/runs/900/job/1")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as fh:
        json.dump(p, fh)
        path = fh.name
    res = subprocess.run(
        [sys.executable, str(SCRIPT), "2629", "--from-json", path],
        capture_output=True, encoding="utf-8", check=False, cwd=tempfile.gettempdir(),
    )
    Path(path).unlink(missing_ok=True)
    combined = (res.stdout or "") + (res.stderr or "")
    check("no -R: repo resolved from the payload, not from `gh`",
          "example-org/example-repo" in combined)
    check("no -R: an Actions html_url does not abort the run",
          "not installed or not on PATH" not in combined)

    for bad_cmd, label in [
        (["gh", "issue", "list"], "an unmapped gh subcommand"),
        (["git", "status"], "a non-gh command"),
        (["gh", "api", "repos/o/r/pulls/1/files"], "an unmapped gh api path"),
    ]:
        try:
            PayloadFetcher(base_payload())(bad_cmd)
            check(f"{label} raises", False)
        except PayloadError:
            check(f"{label} raises", True)

    try:
        PayloadFetcher("not a dict")
        check("a non-dict payload raises at construction", False)
    except PayloadError:
        check("a non-dict payload raises at construction", True)

    # --- base drift (ai-config#2982): the compare endpoint maps to base_compare ---
    p = base_payload()
    p["pr"]["baseRefName"] = "main"
    p["base_compare"] = {"ahead_by": 2,
                         "files": [{"filename": ".github/workflows/validate.yml"}]}
    code, out = run_script(p)
    check("a base gaining a workflow change exits 1 (#2982)", code == 1)
    check("...and names the workflow file", "validate.yml" in out)
    p["base_compare"] = {"ahead_by": 2, "files": [{"filename": "README.md"}]}
    code, _ = run_script(p)
    check("base drift with no workflow change still exits 0 (#2982)", code == 0)
    del p["base_compare"]
    code, out = run_script(p)
    check("a payload without base_compare exits 0 with a NOTE (#2982)",
          code == 0 and "base_compare" in out)
    for label, bad in [
        ("a non-object base_compare", ["not", "a", "dict"]),
        ("a recorded fetch failure", {"error": "fetch failed: HTTP 502"}),
        ("a missing ahead_by", {"files": []}),
        ("a string ahead_by", {"ahead_by": "3", "files": []}),
        ("a negative ahead_by", {"ahead_by": -1, "files": []}),
        ("a non-list files", {"ahead_by": 2, "files": "x"}),
    ]:
        p["base_compare"] = bad
        code, out = run_script(p)
        check(f"{label} in base_compare exits 2, NOT 0 or 1 (#2982)", code == 2)

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

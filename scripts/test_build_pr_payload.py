#!/usr/bin/env python3
"""Tests for scripts/build-pr-payload.py.

Morrison-Lab/ai-config#2441's --from-json path needs a payload gathered
somehow; this script gathers one from REST alone (see its own module
docstring for why). The mapping logic is refactored into build_payload() so
it can be exercised here on canned REST fixtures, with no network call and
no GITHUB_TOKEN required -- the same shape scripts/test_pull_request.py and
scripts/test_payload_fetcher.py already use for their own mapping/scoring
functions.
"""
import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).parent / "build-pr-payload.py"
spec = importlib.util.spec_from_file_location("build_pr_payload", SCRIPT)
build_pr_payload = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_pr_payload)  # noqa: E402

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


PR_RAW = {
    "number": 173,
    "head": {"sha": "abc1234def5678901234567890abcdef1234567", "ref": "feat/example"},
    "base": {"ref": "main"},
    "state": "open",
    "merged": False,
    "draft": False,
    "mergeable": True,
    "mergeable_state": "clean",
    "labels": [{"name": "bug"}],
}

COMMITS_RAW = [
    {
        "sha": "abc1234def5678901234567890abcdef1234567",
        "commit": {
            "committer": {"date": "2026-09-01T12:00:00Z"},
            "author": {"name": "Jane Doe"},
        },
        "author": {"login": "jane"},
    }
]

CHECK_RUNS_RAW = [
    {
        "name": "R-CMD-check",
        "status": "completed",
        "conclusion": "success",
        "started_at": "2026-09-01T12:01:00Z",
        "completed_at": "2026-09-01T12:05:00Z",
        "html_url": "https://github.com/example-org/example-repo/runs/1",
        "id": 1,
        "output": {"annotations_count": 3},
    }
]


def test_keeps_only_the_annotation_gate_text():
    """ai-config#7693: the gate's list survives into the payload; other runs' text does not."""
    raw = [
        dict(CHECK_RUNS_RAW[0], output={"annotations_count": 3, "text": "build log"}),
        dict(CHECK_RUNS_RAW[0], name="annotation-gate", id=2,
             output={"annotations_count": 0, "text": "<!-- annotation-gate-list --> head=x"}),
    ]
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, [], [], COMMITS_RAW, raw
    )
    runs = payload["check_runs"]
    check("another run's output.text is dropped", "text" not in runs[0]["output"])
    check("the annotation-gate output.text is kept",
          runs[1]["output"].get("text") == "<!-- annotation-gate-list --> head=x")


def test_maps_pr_fields():
    raw_pr = dict(
        PR_RAW,
        requested_reviewers=[{"login": "copilot-pull-request-reviewer"}],
        requested_teams=[{"slug": "review-team"}],
    )
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", raw_pr, [], [], COMMITS_RAW, CHECK_RUNS_RAW
    )
    pr = payload["pr"]
    check("repo carried through", payload["repo"] == "example-org/example-repo")
    check("headRefOid mapped from head.sha", pr["headRefOid"] == PR_RAW["head"]["sha"])
    check("headRefName mapped from head.ref", pr["headRefName"] == "feat/example")
    check("baseRefName mapped from base.ref", pr["baseRefName"] == "main")
    check("body carried for the unviewed-figure check", isinstance(pr["body"], str))
    check("state uppercased when open", pr["state"] == "OPEN")
    check("mergeStateStatus uppercased", pr["mergeStateStatus"] == "CLEAN")
    check("labels mapped to name objects", pr["labels"] == [{"name": "bug"}])
    check("check_runs length matches input", len(payload["check_runs"]) == 1)
    check(
        "check run id and annotations_count carried through",
        payload["check_runs"][0]["id"] == 1
        and payload["check_runs"][0]["output"]["annotations_count"] == 3,
    )
    check(
        "commit committedDate mapped from commit.committer.date",
        pr["commits"][0]["committedDate"] == "2026-09-01T12:00:00Z",
    )
    check(
        "reviewRequests mapped from requested_reviewers and requested_teams",
        pr["reviewRequests"] == [{"login": "copilot-pull-request-reviewer"}, {"slug": "review-team"}],
    )


def test_state_merged():
    merged_pr = dict(PR_RAW, merged=True, state="closed")
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", merged_pr, [], [], [], []
    )
    check("merged PR reports state MERGED regardless of raw state", payload["pr"]["state"] == "MERGED")


def test_review_decision_changes_requested_wins():
    reviews = [
        {"state": "APPROVED", "user": {"login": "alice"}},
        {"state": "CHANGES_REQUESTED", "user": {"login": "bob"}},
    ]
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, reviews, [], [], []
    )
    check(
        "CHANGES_REQUESTED wins over a different reviewer's APPROVED",
        payload["pr"]["reviewDecision"] == "CHANGES_REQUESTED",
    )


def test_review_decision_latest_supersedes():
    reviews = [
        {"state": "CHANGES_REQUESTED", "user": {"login": "alice"}},
        {"state": "APPROVED", "user": {"login": "alice"}},
    ]
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, reviews, [], [], []
    )
    check(
        "the same reviewer's later APPROVED supersedes their earlier CHANGES_REQUESTED",
        payload["pr"]["reviewDecision"] == "APPROVED",
    )


def test_review_decision_no_terminal_reviews_is_empty():
    reviews = [{"state": "COMMENTED", "user": {"login": "alice"}}]
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, reviews, [], [], []
    )
    check(
        "a COMMENTED-only review set yields an empty reviewDecision",
        payload["pr"]["reviewDecision"] == "",
    )


def test_comments_mapped():
    comments_raw = [
        {
            "body": "looks good",
            "created_at": "2026-09-01T13:00:00Z",
            "updated_at": "2026-09-01T14:00:00Z",
            "author_association": "MEMBER",
            "user": {"login": "carol"},
        }
    ]
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, [], comments_raw, [], []
    )
    comment = payload["pr"]["comments"][0]
    check("comment body mapped", comment["body"] == "looks good")
    check("comment edit time mapped", comment["updatedAt"] == "2026-09-01T14:00:00Z")
    check("comment author login mapped to nested author.login", comment["author"]["login"] == "carol")
    check("comment authorAssociation mapped", comment["authorAssociation"] == "MEMBER")


def test_check_runs_bare_list_accepted_by_payload_fetcher():
    """The output must satisfy scripts/lib/payload_fetcher.py's shape check."""
    sys.path.insert(0, str(Path(__file__).parent / "lib"))
    from payload_fetcher import PayloadFetcher  # noqa: E402

    payload = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, [], [], COMMITS_RAW, CHECK_RUNS_RAW
    )
    fetcher = PayloadFetcher(payload)
    result = json.loads(fetcher(["gh", "pr", "view"]))
    check("payload_fetcher accepts the built pr object", result["headRefOid"] == PR_RAW["head"]["sha"])


def test_main_fails_fast_with_no_token():
    env = dict(os.environ)
    env.pop("GITHUB_TOKEN", None)
    env.pop("GH_TOKEN", None)
    with tempfile.TemporaryDirectory() as tmp:
        out = str(Path(tmp) / "out.json")
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "example-org/example-repo", "1", out],
            capture_output=True, encoding="utf-8", env=env,
        )
        check("main exits 2 with no token set", res.returncode == 2)
        check("main names the missing token in its message", "GITHUB_TOKEN" in (res.stderr or ""))
        check("no output file is written on the fail-fast path", not Path(out).exists())


def test_rest_get_paginates_enveloped_check_runs():
    """/check-runs answers with an envelope; every page must be gathered.

    ai-config#2909 review round 1 reproduced the truncation: 150 check runs
    over two pages yielded 100 with one HTTP call, silently. A dropped
    still-red run past position 100 would score a PR clean on incomplete
    evidence, the one error the fully-clean instrument exists to prevent.
    """
    import io
    import urllib.request

    calls = []
    runs = [{"name": f"job-{i}", "status": "completed", "conclusion": "success",
             "started_at": None, "completed_at": None, "html_url": ""} for i in range(150)]

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(req):
        url = req.full_url
        calls.append(url)
        page = int(url.rsplit("page=", 1)[1])
        if "/check-runs" in url:
            chunk = runs[(page - 1) * 100:page * 100]
            body = {"total_count": len(runs), "check_runs": chunk}
        elif "/reviews" in url:
            body = [{"state": "APPROVED"}] * 100 if page == 1 else [{"state": "APPROVED"}] * 7
        else:
            body = {"number": 1}
        return _Resp(json.dumps(body).encode())

    real = urllib.request.urlopen
    urllib.request.urlopen = fake_urlopen
    try:
        got = build_pr_payload.rest_get("/repos/o/r/commits/abc/check-runs", "t", envelope="check_runs")
        check("enveloped check-runs gathers all 150 items", len(got) == 150)
        check("enveloped check-runs requests two pages", len([c for c in calls if "/check-runs" in c]) == 2)
        check("enveloped check-runs stops after the short page", not any("page=3" in c for c in calls))
        reviews = build_pr_payload.rest_get("/repos/o/r/pulls/1/reviews", "t")
        check("bare-array endpoint gathers 107 items across two pages", len(reviews) == 107)
        single = build_pr_payload.rest_get("/repos/o/r/pulls/1", "t")
        check("single-object endpoint returns its dict on the first page", single == {"number": 1})
    finally:
        urllib.request.urlopen = real


def test_rest_get_reads_a_folder_listing_once():
    """The contents endpoint ignores `page`, so a long listing is not asked for again."""
    import io
    import urllib.request

    calls = []

    def fake_urlopen(req):
        calls.append(req.full_url)
        if len(calls) > 3:
            raise RuntimeError("the same listing was asked for again")
        return io.BytesIO(json.dumps([{"path": f".github/f{i}"} for i in range(120)]).encode())

    with patch.object(urllib.request, "urlopen", fake_urlopen):
        try:
            got = build_pr_payload.rest_get("/repos/o/r/contents/.github?ref=main", "t")
        except RuntimeError as exc:
            got = [str(exc)]
    check("a folder listing of 120 entries is read once and kept whole",
          len(got) == 120 and len(calls) == 1)


def test_rest_get_pages_a_repository_named_contents():
    """Only the contents endpoint is read once, not every path with that word."""
    import io
    import urllib.request

    for path in ("/repos/o/contents/pulls/1/files", "/repos/contents/r/pulls/1/files"):
        pages = [[{"n": i} for i in range(100)], [{"n": 100}]]

        def fake_urlopen(req, pages=pages):
            return io.BytesIO(json.dumps(pages.pop(0)).encode())

        with patch.object(urllib.request, "urlopen", fake_urlopen):
            got = build_pr_payload.rest_get(path, "t")
        check(f"{path} is read to its second page", len(got) == 101)


def test_run_ids_from_check_runs():
    runs = [
        {"html_url": "https://github.com/o/r/actions/runs/33570074739/job/100061971212"},
        {"html_url": "https://github.com/o/r/actions/runs/33570074739/job/100061971299"},
        {"html_url": "https://github.com/o/r/actions/runs/33572727768/job/1"},
        {"html_url": "https://github.com/o/r/runs/5"},
        {"html_url": "https://github.com/o/r/actions/runs/777"},
        {"html_url": None},
    ]
    check(
        "run ids are extracted once each, in first-seen order, skipping URLs the checker itself would not resolve",
        build_pr_payload.run_ids_from_check_runs(runs) == ["33570074739", "33572727768"],
    )


def test_run_ids_from_opencode_comments():
    link = "[View run](https://github.com/o/r/actions/runs/{})"
    comments = [
        {"user": {"login": "github-actions[bot]"},
         "body": "## OpenCode review (`m`)\n\nOK\n\n" + link.format(11)},
        {"user": {"login": "github-actions[bot]"},
         "body": "**Claude finished review**\n\n" + link.format(22)},
        {"user": {"login": "d-morrison"},
         "body": "## OpenCode review (`m`)\n\n" + link.format(33)},
        {"user": {"login": "github-actions"},
         "body": "\n## OpenCode review (`m`)\n" + link.format(11) + link.format(44)},
    ]
    check(
        "only Actions-posted OpenCode review comments contribute their run ids, once each (gha#2294)",
        build_pr_payload.run_ids_from_opencode_comments(comments) == ["11", "44"],
    )


def test_build_payload_carries_actions_runs():
    runs = {"1": {"path": ".github/workflows/claude-review.yml"}}
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, [], [], COMMITS_RAW, CHECK_RUNS_RAW, runs
    )
    check("actions_runs is carried through verbatim", payload["actions_runs"] == runs)
    without = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, [], [], COMMITS_RAW, CHECK_RUNS_RAW
    )
    check("actions_runs is absent when not gathered", "actions_runs" not in without)


def test_fetch_actions_runs_maps_paths_and_skips_404():
    """A run past retention 404s; that run is skipped with a warning, not fatal."""
    import io
    import urllib.error
    import urllib.request

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    calls = []

    def fake_urlopen(req):
        url = req.full_url
        calls.append(url)
        if "/actions/runs/404404" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"{}"))
        run_id = url.split("/actions/runs/")[1].split("?")[0]
        return _Resp(json.dumps({"id": int(run_id), "path": f".github/workflows/{run_id}.yml", "event": "pull_request",
                                 "head_sha": f"abc{run_id}"}).encode())

    real = urllib.request.urlopen
    urllib.request.urlopen = fake_urlopen
    err = io.StringIO()
    real_err = sys.stderr
    sys.stderr = err
    try:
        got = build_pr_payload.fetch_actions_runs("o/r", ["1", "404404", "2"], "t")
    finally:
        urllib.request.urlopen = real
        sys.stderr = real_err
    check(
        "each reachable run maps to its workflow path",
        got == {"1": {"path": ".github/workflows/1.yml", "event": "pull_request", "head_sha": "abc1"},
                "2": {"path": ".github/workflows/2.yml", "event": "pull_request", "head_sha": "abc2"}},
    )
    check("a 404 run is skipped and named on stderr", "404404" in err.getvalue() and "404404" not in got)
    check("each run id is fetched exactly once", len(calls) == 3)


def test_failed_job_steps_reach_the_checker_through_the_payload():
    """A failed run's job steps round-trip to the checker's `actions/jobs` read (ai-config#6414)."""
    import io
    import urllib.request

    sys.path.insert(0, str(Path(__file__).parent / "lib"))
    from payload_fetcher import PayloadFetcher  # noqa: E402

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    urls = []

    def fake_urlopen(req):
        urls.append(req.full_url)
        steps = [
            {"name": "Set up job", "conclusion": "success", "number": 1},
            {"name": "Processing Request", "conclusion": "failure", "number": 2},
        ]
        return _Resp(json.dumps({"id": 77, "steps": steps}).encode())

    failed_run = {
        "name": "copilot-pull-request-reviewer",
        "conclusion": "failure",
        "html_url": "https://github.com/o/r/actions/runs/5/job/77",
        "id": 9,
    }
    passed_run = dict(failed_run, conclusion="success", html_url="https://github.com/o/r/actions/runs/5/job/78")
    real = urllib.request.urlopen
    urllib.request.urlopen = fake_urlopen
    try:
        jobs = build_pr_payload.fetch_failed_jobs("o/r", [failed_run, passed_run], "t")
    finally:
        urllib.request.urlopen = real
    check("only the failed run's job is read", len(urls) == 1 and "/actions/jobs/77" in urls[0])
    check(
        "the job keeps each step's name and conclusion only",
        jobs == {"77": {"steps": [
            {"name": "Set up job", "conclusion": "success"},
            {"name": "Processing Request", "conclusion": "failure"},
        ]}},
    )
    payload = build_pr_payload.build_payload(
        "o/r", PR_RAW, [], [], COMMITS_RAW, [failed_run], None, None, None, jobs
    )
    answer = json.loads(PayloadFetcher(payload)(["gh", "api", "repos/o/r/actions/jobs/77"]))
    check("the fetcher answers the job read from the payload", answer == jobs["77"])
    unread = json.loads(PayloadFetcher(payload)(["gh", "api", "repos/o/r/actions/jobs/99"]))
    check("a job not in the payload answers not-in-payload", unread == {"_not_in_payload": True})
    bare = build_pr_payload.build_payload("o/r", PR_RAW, [], [], COMMITS_RAW, [failed_run])
    check("check_run_jobs is absent when none were gathered", "check_run_jobs" not in bare)


def test_cancelled_run_superseded_end_to_end():
    """The #1697 case, scored through the real checker on a built payload.

    Fails on the pre-fix builder (no actions_runs, so the checker cannot see
    that both runs belong to one workflow) and passes with it.
    """
    lib = Path(__file__).parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    checker_spec = importlib.util.spec_from_file_location(
        "check_pr_fully_clean", Path(__file__).parent / "check-pr-fully-clean.py"
    )
    checker = importlib.util.module_from_spec(checker_spec)
    checker_spec.loader.exec_module(checker)
    from payload_fetcher import PayloadFetcher

    cancelled_then_green = [
        {"name": "review / claude-review", "status": "completed", "conclusion": "cancelled",
         "started_at": "2026-09-01T23:14:00Z", "completed_at": "2026-09-01T23:16:00Z",
         "html_url": "https://github.com/o/r/actions/runs/1/job/1"},
        {"name": "review / claude-review", "status": "completed", "conclusion": "success",
         "started_at": "2026-09-01T23:50:00Z", "completed_at": "2026-09-01T23:51:00Z",
         "html_url": "https://github.com/o/r/actions/runs/2/job/2"},
    ]
    same_workflow = {"1": {"path": ".github/workflows/claude-review.yml", "event": "pull_request"},
                     "2": {"path": ".github/workflows/claude-review.yml", "event": "pull_request"}}
    other_workflow = {"1": {"path": ".github/workflows/a.yml", "event": "pull_request"},
                      "2": {"path": ".github/workflows/b.yml", "event": "pull_request"}}

    def score(actions_runs):
        payload = build_pr_payload.build_payload(
            "o/r", PR_RAW, [], [], COMMITS_RAW, cancelled_then_green, actions_runs
        )
        payload["commit_statuses"] = []
        checker._FETCHER = PayloadFetcher(payload)
        try:
            pr = checker.get_pr_info(str(PR_RAW["number"]), "o/r")
            return checker.check_ci_runs(pr)
        finally:
            checker._FETCHER = None

    ok_same, issues_same = score(same_workflow)
    check("cancelled run superseded when the payload attributes both runs to one workflow",
          ok_same and issues_same == [])
    ok_none, issues_none = score(None)
    check("without actions_runs the cancelled run still blocks (the pre-fix behaviour, safe direction)",
          not ok_none and any("cancelled" in i for i in issues_none))
    ok_other, issues_other = score(other_workflow)
    check("cancelled run is not superseded by a same-name success from another workflow",
          not ok_other and any("cancelled" in i for i in issues_other))


def test_review_threads_handling():
    # 1. review_threads is absent when review_threads_raw is None
    payload_none = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, [], [], [], []
    )
    check("review_threads is absent when not gathered", "review_threads" not in payload_none)

    # 2. review_threads carried through when provided
    sample_threads = [{"id": "t1", "isResolved": True, "isOutdated": False, "path": "x.py", "line": 1}]
    payload_threads = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, [], [], [], [], review_threads_raw=sample_threads
    )
    check("review_threads carried through when provided", payload_threads.get("review_threads") == sample_threads)

    # 3. fetch_review_threads returns nodes on successful GraphQL
    graphql_data = {
        "data": {
            "repository": {
                "pullRequest": {
                    "reviewThreads": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "nodes": sample_threads,
                    }
                }
            }
        }
    }
    class FakeResp:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self):
            return json.dumps(graphql_data).encode("utf-8")

    with patch("urllib.request.urlopen", return_value=FakeResp()):
        with patch("json.load", return_value=graphql_data):
            threads = build_pr_payload.fetch_review_threads("example-org/example-repo", 123, "tok")
            check("fetch_review_threads extracts nodes", threads == sample_threads)

    # 4. fetch_review_threads returns None on error
    with patch("urllib.request.urlopen", side_effect=Exception("network down")):
        threads = build_pr_payload.fetch_review_threads("example-org/example-repo", 123, "tok")
        check("fetch_review_threads returns None on error", threads is None)

    # 5-10. the CCR review_threads fallback (ai-config#4220)
    class CcrResp:
        def __init__(self, data, link=""):
            self._body = json.dumps(data).encode("utf-8")
            self.headers = {"Link": link} if link else {}
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self, *args):
            body, self._body = self._body, b""
            return body

    def via_ccr(resp=None, error=None):
        kwargs = {"side_effect": error} if error else {"return_value": resp}
        with patch.object(build_pr_payload, "_fetch_review_threads_graphql", return_value=None):
            with patch("urllib.request.urlopen", **kwargs) as opened:
                threads = build_pr_payload.fetch_review_threads("example-org/example-repo", 123, "tok")
        return threads, opened

    ccr_data = [
        {"resolved": False, "outdated": True, "path": "NEWS.md", "line": None, "comment_ids": [41, 42]},
        {"resolved": True, "outdated": False, "path": "R/x.R", "line": 7, "comment_ids": [43]},
    ]
    threads, opened = via_ccr(CcrResp(ccr_data))
    called = opened.call_args[0][0].full_url
    check("CCR fallback hits the ccr/review_threads route",
          "/repos/example-org/example-repo/pulls/123/ccr/review_threads?" in called)
    check("CCR fallback maps threads onto the payload fields", threads == [
        {"id": "41,42", "isResolved": False, "isOutdated": True, "path": "NEWS.md", "line": None},
        {"id": "43", "isResolved": True, "isOutdated": False, "path": "R/x.R", "line": 7},
    ])

    threads, _ = via_ccr(CcrResp([]))
    check("empty CCR answer is zero threads, not None", threads == [])

    threads, _ = via_ccr(error=Exception("proxy refused"))
    check("CCR route failure yields None", threads is None)

    threads, _ = via_ccr(CcrResp({"message": "not available"}))
    check("non-list CCR answer yields None", threads is None)

    threads, _ = via_ccr(CcrResp(["NEWS.md"]))
    check("list of non-objects from CCR yields None", threads is None)

    full = [{"resolved": True, "outdated": False, "path": "a", "line": 1, "comment_ids": [i]} for i in range(100)]
    threads, _ = via_ccr(CcrResp(full))
    check("a full page of CCR threads is refused as possibly truncated", threads is None)

    threads, _ = via_ccr(CcrResp(ccr_data, link='<https://x?page=2>; rel="next"'))
    check("a CCR answer with a next link is refused", threads is None)

    # 11. GraphQL success never consults the CCR route
    with patch.object(build_pr_payload, "_fetch_review_threads_graphql", return_value=sample_threads):
        with patch.object(build_pr_payload, "_fetch_review_threads_ccr") as ccr:
            threads = build_pr_payload.fetch_review_threads("example-org/example-repo", 123, "tok")
    check("GraphQL success skips the CCR route", threads == sample_threads and not ccr.called)



def test_review_comments_handling():
    # 1. review_comments is absent when not gathered
    payload = build_pr_payload.build_payload(
        "example-org/example-repo", PR_RAW, [], [], COMMITS_RAW, CHECK_RUNS_RAW
    )
    check("review_comments is absent when not gathered", "review_comments" not in payload)
    check("pr.reviewComments is absent when not gathered", "reviewComments" not in payload["pr"])

    # 2. review_comments mapped and carried through when provided
    sample_comments = [
        {
            "user": {"login": "Copilot"},
            "commit_id": "c1",
            "original_commit_id": "c0",
            "body": "inline feedback",
        }
    ]
    payload = build_pr_payload.build_payload(
        "example-org/example-repo",
        PR_RAW,
        [],
        [],
        COMMITS_RAW,
        CHECK_RUNS_RAW,
        review_comments_raw=sample_comments,
    )
    expected_mapped = [
        {"author": {"login": "Copilot"}, "commit_id": "c1", "original_commit_id": "c0",
         "createdAt": "", "body": "inline feedback"}
    ]
    check("review_comments carried through when provided", payload.get("review_comments") == expected_mapped)
    check("pr.reviewComments carried through when provided", payload["pr"].get("reviewComments") == expected_mapped)


def test_fetch_payload_ci_workflows():
    """`mwr=True` puts the base's workflow files in the payload (ai-config#5981)."""
    pr = dict(PR_RAW, base=dict(PR_RAW["base"], sha="b" * 40))
    state = {"truncated": False, "fail": ""}
    calls = []

    def fake_rest_get(endpoint, token, envelope=None):
        calls.append(endpoint)
        if state["fail"] and state["fail"] in endpoint:
            raise RuntimeError("HTTP 502")
        if endpoint.endswith(f"/git/trees/{'b' * 40}?recursive=1"):
            return {"truncated": state["truncated"], "tree": [
                {"type": "blob", "path": ".github/workflows/ci.yml", "sha": "e" * 40},
                {"type": "blob", "path": "src/a.py", "sha": "f" * 40}]}
        if endpoint.endswith("/git/blobs/" + "e" * 40):
            return {"content": base64.b64encode(b"run: x.py").decode()}
        if endpoint.endswith("/pulls/123"):
            return pr
        if endpoint.endswith("/pulls/123/commits"):
            return COMMITS_RAW
        if endpoint.endswith("/check-runs"):
            return CHECK_RUNS_RAW
        return {} if "/compare/" in endpoint else []

    def workflows(**kw):
        calls.clear()
        with patch.object(build_pr_payload, "rest_get", side_effect=fake_rest_get), \
                patch.object(build_pr_payload, "fetch_actions_runs", return_value={}), \
                patch.object(build_pr_payload, "fetch_review_threads", return_value=[]):
            return build_pr_payload.fetch_payload("o/r", 123, "token", **kw).get("ci_workflows")

    check("fetch_payload: mwr reads the base's workflow files only",
          workflows(mwr=True) == {".github/workflows/ci.yml": "run: x.py"})
    check("fetch_payload: without mwr there is no ci_workflows and no tree read",
          workflows() is None and not any("/git/" in c for c in calls))
    for route in ("/git/trees/", "/git/blobs/"):
        state["fail"] = route
        check(f"fetch_payload: a failed {route} read is recorded as an error",
              list(workflows(mwr=True)) == ["error"])
    state.update(fail="", truncated=True)
    check("fetch_payload: a cut-short file list is recorded as an error",
          list(workflows(mwr=True)) == ["error"])


def test_fetch_payload_integration():
    compare_calls = []
    compare_fail = []
    status_calls = []

    def fake_rest_get(endpoint, token, envelope=None):
        if "/compare/" in endpoint:
            compare_calls.append(endpoint)
            if compare_fail:
                raise RuntimeError("HTTP 502")
            return {"ahead_by": 2, "commits": [{"sha": "x"}],
                    "files": [{"filename": ".github/workflows/v.yml", "status": "modified",
                               "changes": 1, "patch": "+x"}]}
        if endpoint.endswith("/status"):
            status_calls.append((endpoint, envelope))
            if compare_fail:
                raise RuntimeError("HTTP 502")
            return [{"context": "ci/x", "state": "pending", "target_url": None, "id": 9}]
        if "/pulls/123/comments" in endpoint:
            return [{"user": {"login": "Copilot"}, "commit_id": "c1", "original_commit_id": "c0"}]
        if "/pulls/123/reviews" in endpoint:
            return []
        if "/issues/123/comments" in endpoint:
            return []
        if "/pulls/123/commits" in endpoint:
            return COMMITS_RAW
        if "/check-runs" in endpoint:
            return CHECK_RUNS_RAW
        if "/pulls/123" in endpoint:
            return PR_RAW
        return []

    with patch.object(build_pr_payload, "rest_get", side_effect=fake_rest_get):
        with patch.object(build_pr_payload, "fetch_actions_runs", return_value={}):
            with patch.object(build_pr_payload, "fetch_review_threads", return_value=[]):
                payload = build_pr_payload.fetch_payload("example-org/example-repo", 123, "token")
                check("fetch_payload runs without UnboundLocalError/NameError", isinstance(payload, dict))
                check("fetch_payload includes review_threads", "review_threads" in payload)
                check("fetch_payload includes review_comments", "review_comments" in payload)
                check("fetch_payload carries a compact base_compare (ai-config#2982)",
                      payload.get("base_compare") == {
                          "ahead_by": 2,
                          "files": [{"filename": ".github/workflows/v.yml", "status": "modified",
                                     "changes": 1, "patch": "+x"}]})
                head, base = PR_RAW["head"]["sha"], PR_RAW["base"]["ref"]
                check("fetch_payload compares head...base, in that order",
                      compare_calls and compare_calls[-1].endswith(f"/compare/{head}...{base}"))
                check("fetch_payload carries the head's commit statuses (ai-config#3106)",
                      payload.get("commit_statuses") == [
                          {"context": "ci/x", "state": "pending", "target_url": None}]
                      and status_calls[-1][0].endswith(f"/commits/{head}/status")
                      and status_calls[-1][1] == "statuses")
                capped_files = [{"filename": f"f{i}.md"} for i in range(300)]
                for label, trees, want in (
                        ("the same workflow tree", {"mb": "t1", "main": "t1"}, True),
                        ("a changed workflow tree", {"mb": "t1", "main": "t2"}, False),
                        ("an unreadable workflow tree", {"mb": "t1"}, False)):
                    def capped_rest_get(endpoint, token=None, envelope=None, trees=trees):
                        if "/compare/" in endpoint:
                            return {"ahead_by": 9, "merge_base_commit": {"sha": "mb"},
                                    "files": capped_files}
                        if "/contents/.github?ref=" in endpoint:
                            ref = endpoint.rsplit("=", 1)[1]
                            if ref not in trees:
                                raise RuntimeError("HTTP 502")
                            return [{"path": ".github/workflows", "type": "dir",
                                     "sha": trees[ref]}]
                        return fake_rest_get(endpoint, token, envelope)

                    with patch.object(build_pr_payload, "rest_get", side_effect=capped_rest_get):
                        capped = build_pr_payload.fetch_payload(
                            "example-org/example-repo", 123, "token")
                    check(f"a comparison cut off at the cap records {label} (ai-config#7910)",
                          capped["base_compare"].get("workflows_unchanged") is want)
                compare_fail.append(True)
                payload = build_pr_payload.fetch_payload("example-org/example-repo", 123, "token")
                check("a failed commit-status read is recorded, not omitted (ai-config#3106)",
                      "HTTP 502" in payload["commit_statuses"].get("error", ""))
                check("a failed comparison is recorded, not omitted",
                      "error" in (payload.get("base_compare") or {}))
    failed_run = {
        "name": "copilot-pull-request-reviewer",
        "conclusion": "failure",
        "html_url": "https://github.com/o/r/actions/runs/5/job/77",
        "id": 9,
    }
    job = {"id": 77, "steps": [{"name": "Processing Request", "conclusion": "failure", "number": 2}]}

    def rest_get_failed(endpoint, token, envelope=None):
        if "/actions/jobs/77" in endpoint:
            return job
        if "/check-runs" in endpoint:
            return [failed_run, dict(failed_run, name="review / require-review")]
        if "/actions/runs/5/jobs" in endpoint:
            return [{"id": 77, "name": "review / review", "conclusion": "failure", "url": "u"}]
        return fake_rest_get(endpoint, token, envelope)

    compare_fail.clear()
    with patch.object(build_pr_payload, "rest_get", side_effect=rest_get_failed):
        with patch.object(build_pr_payload, "fetch_actions_runs", return_value={}):
            with patch.object(build_pr_payload, "fetch_review_threads", return_value=[]):
                failed_payload = build_pr_payload.fetch_payload("example-org/example-repo", 123, "token")
    sys.path.insert(0, str(Path(__file__).parent / "lib"))
    from payload_fetcher import PayloadFetcher  # noqa: E402

    answer = json.loads(PayloadFetcher(failed_payload)(["gh", "api", "repos/example-org/example-repo/actions/jobs/77"]))
    check(
        "fetch_payload carries a failed run's job steps (ai-config#6414)",
        answer.get("steps") == [{"name": "Processing Request", "conclusion": "failure"}],
    )
    check("fetch_payload carries the jobs of a failed gate's run (ai-config#6976)",
          failed_payload.get("run_jobs")
          == {"5": [{"id": 77, "name": "review / review", "conclusion": "failure"}]})
    check("compact_compare marks a non-object comparison as an error",
          "error" in build_pr_payload.compact_compare([]))
    check("compact_compare marks a non-list files as an error",
          "error" in build_pr_payload.compact_compare({"ahead_by": 1, "files": "x"}))


def test_fetch_preview_deploy():
    """The preview state is recorded for the checker, and a failed read is an error (ai-config#6603)."""
    import urllib.error

    calls = []

    def no_preview(path, token, envelope=None):
        calls.append((path, envelope))
        return []

    def broken(path, token, envelope=None):
        raise urllib.error.URLError("down")

    def not_found(path, token, envelope=None):
        # The shape the real rest_get raises on an HTTP error.
        raise build_pr_payload.PayloadBuildError(f"GET {path} failed: 404 {{}}", status=404)

    real = build_pr_payload.rest_get
    try:
        build_pr_payload.rest_get = no_preview
        exempt = build_pr_payload.fetch_preview_deploy("o/r", 7, "t", "abc1234def")
        build_pr_payload.rest_get = broken
        failed = build_pr_payload.fetch_preview_deploy("o/r", 7, "t", "abc1234def")
        build_pr_payload.rest_get = not_found
        missing = build_pr_payload.fetch_preview_deploy("o/r", 7, "t", "abc1234def")
    finally:
        build_pr_payload.rest_get = real
    check("a repo with no preview workflow is recorded as exempt",
          exempt.get("status") == "exempt" and exempt.get("stamp", "").startswith("PREVIEW EXEMPT"))
    check("the workflows read is unwrapped from its envelope",
          any(env == "workflows" for _, env in calls))
    check("rest_get gets no per_page or page of its own",
          all("per_page" not in p and "page=" not in p for p, _ in calls))
    check("a failed read is recorded as an error, not a state", set(failed) == {"error"})
    check("an HTTP error reaches preview_deploy as a PreviewError naming the status",
          set(missing) == {"error"} and "HTTP 404" in missing["error"])
    seen = []

    def one_missing_file(path, token, envelope=None):
        seen.append(path)
        if "/actions/workflows" in path:
            return [{"id": 1, "name": "Docs", "path": ".github/workflows/gone.yml", "state": "active"}]
        if path.endswith("/pulls/7"):
            return {"base": {"repo": {"full_name": "o/renamed"}}}
        raise build_pr_payload.PayloadBuildError(f"GET {path} failed: 404 {{}}", status=404)

    try:
        build_pr_payload.rest_get = one_missing_file
        skipped = build_pr_payload.fetch_preview_deploy("o/r", 7, "t", "abc1234def")
    finally:
        build_pr_payload.rest_get = real
    check("a listed workflow missing at the head is skipped in payload mode",
          skipped.get("status") == "exempt" and any("/contents/" in p for p in seen))
    check("a renamed repo's payload stamp carries its current name (ai-config#7015)",
          skipped["stamp"].startswith("PREVIEW EXEMPT: o/renamed#7 "))

    # ai-config#6627: the payload path reads job logs too, through its own token.
    got = {}
    texts = []

    def fake_check(repo, number, fetch=None, head=None, fetch_text=None):
        got["jobs"] = fetch(f"repos/{repo}/actions/runs/5/jobs?per_page=100")
        got["log"] = fetch_text(f"repos/{repo}/actions/jobs/9/logs")
        return build_pr_payload.preview_deploy.Result("deployed", repo, number, head, "x", "u")

    def jobs_listing(path, token, envelope=None):
        texts.append(("json", path, envelope))
        return [{"id": 9, "conclusion": "success"}]

    def log_text(path, token):
        texts.append(("text", path, token))
        return "deployment_status: skipped"

    real_check, real_text = build_pr_payload.preview_deploy.check, build_pr_payload.rest_get_text
    try:
        build_pr_payload.preview_deploy.check = fake_check
        build_pr_payload.rest_get = jobs_listing
        build_pr_payload.rest_get_text = log_text
        wired = build_pr_payload.fetch_preview_deploy("o/r", 7, "t", "abc1234def")
    finally:
        build_pr_payload.preview_deploy.check = real_check
        build_pr_payload.rest_get_text = real_text
        build_pr_payload.rest_get = real
    check("the payload path passes a log fetcher to preview_deploy",
          wired.get("status") == "deployed" and got.get("log") == "deployment_status: skipped"
          and ("text", "/repos/o/r/actions/jobs/9/logs", "t") in texts)
    check("a run's jobs are unwrapped from their envelope",
          got.get("jobs") == {"jobs": [{"id": 9, "conclusion": "success"}]}
          and any(e == "jobs" for kind, _, e in texts if kind == "json"))


def test_lost_opencode_gate_is_recognised_through_the_payload():
    """The checker excuses a lost OpenCode review's gate job from a built payload (ai-config#6976)."""
    import importlib.util
    from unittest.mock import patch

    here = Path(__file__).parent
    sys.path.insert(0, str(here / "lib"))
    from payload_fetcher import PayloadFetcher  # noqa: E402

    spec = importlib.util.spec_from_file_location("gate_checker", here / "check-pr-fully-clean.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)

    def run_url(job):
        return f"https://github.com/o/r/actions/runs/5/job/{job}"

    review = {"id": 1, "name": "review / review", "conclusion": "failure", "html_url": run_url(71)}
    gate = {"id": 2, "name": "review / require-review", "conclusion": "failure", "html_url": run_url(72)}
    other = {"id": 3, "name": "lint", "conclusion": "failure",
             "html_url": "https://github.com/o/r/actions/runs/6/job/73"}
    lost = "Fail the check unless the review completed"

    def verdict(review_step, listing_fails=False):
        asked = []

        def rest(path, token, envelope=None):
            asked.append(path)
            if "/runs/5/jobs" in path:
                if listing_fails:
                    raise build_pr_payload.PayloadBuildError("HTTP 502")
                return [{"id": 71, "name": "review / review", "conclusion": "failure"},
                        {"id": 72, "name": "review / require-review", "conclusion": "failure"},
                        {"id": 74, "name": "review / notify", "conclusion": "success"}]
            step = review_step if path.endswith("/71") else "Assert OpenCode review succeeded"
            return {"steps": [{"name": step, "conclusion": "failure"}]}

        rows = [review, gate, other]
        with patch.object(build_pr_payload, "rest_get", side_effect=rest):
            jobs = build_pr_payload.fetch_failed_jobs("o/r", rows, "t")
            listed = build_pr_payload.fetch_gate_run_jobs("o/r", rows, "t")
        payload = build_pr_payload.build_payload(
            "o/r", PR_RAW, [], [], COMMITS_RAW, rows, None, None, None, jobs)
        payload["run_jobs"] = listed
        with patch.object(checker, "fetch", PayloadFetcher(payload)):
            return checker._opencode_review_lost(gate, "o/r"), asked

    excused, asked = verdict(lost)
    check("the gate job of a lost review is excused", excused is True)
    check("only the gate's run is listed",
          [a for a in asked if a.endswith("filter=latest")]
          == ["/repos/o/r/actions/runs/5/jobs?filter=latest"])
    check("a review job that failed elsewhere still blocks", verdict("Run tests")[0] is False)
    check("a run that could not be listed still blocks", verdict(lost, True)[0] is False)


def main():
    test_fetch_preview_deploy()
    test_run_ids_from_check_runs()
    test_run_ids_from_opencode_comments()
    test_build_payload_carries_actions_runs()
    test_fetch_actions_runs_maps_paths_and_skips_404()
    test_cancelled_run_superseded_end_to_end()
    test_maps_pr_fields()
    test_state_merged()
    test_review_decision_changes_requested_wins()
    test_review_decision_latest_supersedes()
    test_review_decision_no_terminal_reviews_is_empty()
    test_comments_mapped()
    test_check_runs_bare_list_accepted_by_payload_fetcher()
    test_rest_get_paginates_enveloped_check_runs()
    test_rest_get_reads_a_folder_listing_once()
    test_rest_get_pages_a_repository_named_contents()
    test_main_fails_fast_with_no_token()
    test_failed_job_steps_reach_the_checker_through_the_payload()
    test_lost_opencode_gate_is_recognised_through_the_payload()
    test_review_threads_handling()
    test_review_comments_handling()
    test_fetch_payload_ci_workflows()
    test_fetch_payload_integration()
    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

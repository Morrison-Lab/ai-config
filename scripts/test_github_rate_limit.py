#!/usr/bin/env python3
"""Tests for scripts/lib/github_rate_limit.py and its callers (ai-config#7926).

Waits are recorded instead of slept.
"""
import importlib.util
import io
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import github_rate_limit as limit  # noqa: E402
import preview_deploy  # noqa: E402
import section_links  # noqa: E402

PRIMARY = "gh: API rate limit exceeded for user ID 1. (HTTP 403)"
SECONDARY = "You have exceeded a secondary rate limit. Please wait a few minutes."
failures = []


def check(name, got, want=True):
    print(f"  {'ok  ' if got == want else 'FAIL'} {name}")
    if got != want:
        failures.append(f"{name}: got {got!r}, want {want!r}")


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Waits:
    """A fresh process whose waits are recorded, not slept."""

    def __enter__(self):
        self.seen = []
        self.patches = [mock.patch.object(limit, "_waits", []),
                        mock.patch.object(limit.time, "sleep", self.seen.append)]
        for patch in self.patches:
            patch.start()
        return self.seen

    def __exit__(self, *exc):
        for patch in self.patches:
            patch.stop()


def test_waits():
    with Waits() as waits:
        tries = [limit.wait_to_retry() for _ in range(4)]
        check("each wait is twice the last, three minutes in all",
              (tries, waits), ([True, True, False, False], [60, 120]))
    with Waits() as waits:
        check("Retry-After sets the wait", (limit.wait_to_retry("7"), waits), (True, [7]))
    for value in ("Wed, 21 Oct 2026 07:28:00 GMT", "\u00b2", "-5", "", None):
        with Waits() as waits:
            limit.wait_to_retry(value)
            check(f"an unreadable Retry-After {value!a} means a minute", waits, [60])
    with Waits() as waits:
        check("a Retry-After longer than the total gives up at once", (limit.wait_to_retry("900"), waits), (False, []))


def gh_stub(refusals, core=3723, graphql=4000, raw=False, error=SECONDARY, quota_fails=False):
    """A `gh` that refuses its first *refusals* reads, and the list of its reads."""
    reads = []

    def run(cmd, **_kwargs):
        if cmd[-1] == "rate_limit":
            quotas = {"core": {"remaining": core, "reset": 1798750000},
                      "graphql": {"remaining": graphql, "reset": 1798750000}}
            body = json.dumps({"resources": quotas})
            return subprocess.CompletedProcess(cmd, 1, "", SECONDARY) if quota_fails else \
                subprocess.CompletedProcess(cmd, 0, body, "")
        reads.append(cmd)
        out, err, code = ("", error, 1) if len(reads) <= refusals else ('["answer"]', "", 0)
        return subprocess.CompletedProcess(cmd, code, *((out.encode(), err.encode()) if raw else (out, err)))
    return run, reads


def attempt(reader, *args):
    """(what a read gave or its error text, the waits)."""
    with Waits() as waits:
        try:
            return reader(*args), waits
        except Exception as exc:  # each reader has its own error class
            return str(exc), waits


def test_gh_reads():
    readers = {
        "the checker": (load("check-pr-fully-clean").run_cmd, (["gh", "api", "x"],), False, '["answer"]'),
        "the preview check": (preview_deploy.gh_api, ("x",), True, ["answer"]),
        "the job log read": (preview_deploy.gh_text, ("x",), True, '["answer"]'),
        "the section link check": (section_links.gh_api, ("x",), True, b'["answer"]'),
    }
    for name, (reader, args, raw, answer) in readers.items():
        run, reads = gh_stub(1, raw=raw)
        with mock.patch.object(subprocess, "run", run):
            got = attempt(reader, *args)
            check(f"{name}: a read refused once succeeds on the second try",
                  (got, len(reads)), ((answer, [60]), 2))
        run, reads = gh_stub(99, raw=raw)
        with mock.patch.object(subprocess, "run", run):
            message, waits = attempt(reader, *args)
            check(f"{name}: a read refused every time fails after three tries",
                  ("secondary rate limit" in message, waits, len(reads)), (True, [60, 120], 3))
            check(f"{name}: the error states both hourly quotas",
                  "REST quota has 3723" in message and "GraphQL quota has 4000" in message)

    reader = readers["the checker"][0]
    for case in ({"core": 0}, {"graphql": 0}):
        run, reads = gh_stub(1, error=PRIMARY, **case)
        with mock.patch.object(subprocess, "run", run):
            message, waits = attempt(reader, ["gh", "api", "x"])
            check(f"an empty hourly quota {case} is stated and not waited on",
                  ("quota has 0" in message, waits, len(reads)), (True, [], 1))
    run, reads = gh_stub(1, error="Resource not accessible by integration (HTTP 403)")
    with mock.patch.object(subprocess, "run", run):
        check("another 403 is not waited on", (attempt(reader, ["gh", "api", "x"])[1], len(reads)), ([], 1))
    run, reads = gh_stub(99, quota_fails=True)
    with mock.patch.object(subprocess, "run", run):
        check("a refused quota read is stated", "could not be read" in attempt(reader, ["gh", "api", "x"])[0])


def test_payload_reads():
    builder = load("build-pr-payload")
    room = {"X-RateLimit-Remaining": "3723", "X-RateLimit-Limit": "5000", "Retry-After": "7"}

    def opener(refusals, headers, answer):
        left = [refusals]

        def urlopen(req):
            if left[0]:
                left[0] -= 1
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", headers, io.BytesIO(SECONDARY.encode()))
            response = io.BytesIO(answer)
            response.headers = {}
            return response
        return mock.patch.object(urllib.request, "urlopen", urlopen)

    with opener(1, room, b'{"number": 1}'):
        check("the payload builder follows Retry-After",
              attempt(builder.rest_get, "/repos/o/r/pulls/1", "t"), ({"number": 1}, [7]))
    with opener(1, room, b"log"):
        check("so does its text read", attempt(builder.rest_get_text, "/x", "t"), ("log", [7]))
    with opener(1, room, b"[]"):
        check("so does its review-thread read",
              attempt(builder._fetch_review_threads_ccr, "o/r", 1, "t"), ([], [7]))
    threads = {"nodes": [], "pageInfo": {"hasNextPage": False}}
    answer = json.dumps({"data": {"repository": {"pullRequest": {"reviewThreads": threads}}}}).encode()
    with opener(1, room, answer):
        check("so does its GraphQL review-thread read",
              attempt(builder._fetch_review_threads_graphql, "o/r", 1, "t"), ([], [7]))
    with opener(99, {**room, "Retry-After": None}, b""):
        message, waits = attempt(builder.rest_get, "/repos/o/r/pulls/1", "t")
        check("a read refused every time states the quota",
              ("3723 of 5000 hourly calls left" in message, waits), (True, [60, 120]))
    with opener(1, {**room, "X-RateLimit-Remaining": "0"}, b"{}"):
        message, waits = attempt(builder.rest_get, "/repos/o/r/pulls/1", "t")
        check("an empty hourly quota is stated and not waited on",
              ("(0 of 5000 hourly calls left)" in message, waits), (True, []))


if __name__ == "__main__":
    test_waits()
    test_gh_reads()
    test_payload_reads()
    print("\n".join(failures) or "all passed")
    sys.exit(1 if failures else 0)

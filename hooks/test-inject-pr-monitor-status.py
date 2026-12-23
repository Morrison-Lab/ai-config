#!/usr/bin/env python3
"""Regression tests for inject-pr-monitor-status.py."""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile

spec = importlib.util.spec_from_file_location("subject", sys.argv[1])
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

first = {"data": {"state": "OPEN", "reviewDecision": ""}}
second = {"data": {"state": "OPEN", "reviewDecision": "APPROVED"}}
assert subject.fingerprint(first) == subject.fingerprint(first)
assert subject.fingerprint(first) != subject.fingerprint(second)
assert subject.fingerprint({"error": "offline"}) != subject.fingerprint(first)
assert subject.fingerprint({"error": "offline"}) == subject.fingerprint({"error": "offline"})
# A multi-source monitor keeps partial (or empty) data beside its error, so
# the error text is part of the observation: same data, different error
# text is a change (ai-config#2896 review).
partial_a = {"data": {"gitlab_merge_requests/gitlab.com": []}, "error": "gh: timeout"}
partial_b = {"data": {"gitlab_merge_requests/gitlab.com": []}, "error": "gh: auth expired"}
assert subject.fingerprint(partial_a) != subject.fingerprint(partial_b)
assert subject.fingerprint({"data": {}, "error": "e1"}) != subject.fingerprint({"data": {}, "error": "e2"})
assert subject.fingerprint({"data": {}, "error": "e1"}) != subject.fingerprint({"data": {}})


def run_main():
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        subject.main()
    return captured.getvalue()


def read_state(path):
    with open(path, encoding="utf-8") as stream:
        return json.load(stream)


def write_state(path, state):
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(state, stream)


# A persistently-erroring monitor is surfaced once at the streak threshold,
# not repeated on every prompt, and recovery clears the flag.
with tempfile.TemporaryDirectory() as d:
    orig_dir = subject.STATE_DIR
    try:
        subject.STATE_DIR = d
        path = os.path.join(d, "monitor.json")

        # A new error is a change: reported once, then silent below the threshold.
        write_state(path, {"url": "u", "error": "no gh", "error_streak": 1, "checked_at": 1})
        assert "no gh" in run_main()
        write_state(path, {**read_state(path), "error_streak": 2, "checked_at": 2})
        assert run_main() == ""

        # At the threshold the unchanged error is surfaced once and flagged.
        write_state(path, {**read_state(path), "error_streak": 3, "checked_at": 3})
        assert "no gh" in run_main()
        assert read_state(path)["persistent_error_reported"] is True
        write_state(path, {**read_state(path), "error_streak": 4, "checked_at": 4})
        assert run_main() == ""

        # Recovery is a change: reported, and the persistent flag is cleared
        # so a later persistent error fires again.
        recovered = read_state(path)
        recovered.pop("error")
        write_state(path, {**recovered, "data": [{"number": 7}], "error_streak": 0, "checked_at": 5})
        assert '"number": 7' in run_main()
        assert "persistent_error_reported" not in read_state(path)

        # An error-text change mid-streak also re-arms the flag: the new
        # error gets its own persistent report at its own threshold (the
        # monitor restarts the streak on a text change).
        errored = read_state(path)
        errored.pop("data")
        write_state(path, {**errored, "error": "no gh", "error_streak": 3, "checked_at": 6})
        assert "no gh" in run_main()
        assert read_state(path)["persistent_error_reported"] is True
        write_state(path, {**read_state(path), "error": "timeout", "error_streak": 1, "checked_at": 7})
        assert "timeout" in run_main()
        assert "persistent_error_reported" not in read_state(path)
        write_state(path, {**read_state(path), "error_streak": 3, "checked_at": 8})
        assert "timeout" in run_main()
        assert read_state(path)["persistent_error_reported"] is True

        # An empty error message still goes persistent: presence of the
        # error key gates the report, not the truthiness of its text.
        write_state(path, {"url": "u", "error": "", "error_streak": 3, "checked_at": 9})
        assert run_main() != ""
        assert read_state(path)["persistent_error_reported"] is True
    finally:
        subject.STATE_DIR = orig_dir

# A total failure of a multi-source monitor leaves "data" present but empty
# beside the error, and every later error-text change must still surface --
# the both-sources-fail path the first draft of #2896 never exercised.
with tempfile.TemporaryDirectory() as d:
    orig_dir = subject.STATE_DIR
    try:
        subject.STATE_DIR = d
        path = os.path.join(d, "all-open-reviews.json")
        write_state(path, {"data": {"github_prs": [{"number": 7}]}, "error_streak": 0, "checked_at": 1})
        assert '"number": 7' in run_main()
        write_state(path, {**read_state(path), "data": {}, "error": "gh error 1", "error_streak": 1, "checked_at": 2})
        assert "gh error 1" in run_main()
        write_state(path, {**read_state(path), "error": "gh error 2 - totally different", "error_streak": 1, "checked_at": 3})
        assert "gh error 2" in run_main()
        # Partial failure: unchanged surviving data, changed error text.
        write_state(path, {**read_state(path), "data": {"gitlab_merge_requests/gitlab.com": [{"iid": 8}]}, "error": "gh down", "error_streak": 1, "checked_at": 4})
        assert "gh down" in run_main()
        write_state(path, {**read_state(path), "error": "gh still down, differently", "error_streak": 1, "checked_at": 5})
        assert "differently" in run_main()
        write_state(path, {**read_state(path), "checked_at": 6})
        assert run_main() == ""
    finally:
        subject.STATE_DIR = orig_dir

# A state file with no error_streak (a poller started before the streak
# existed) surfaces its error on appearance and never persistently.
with tempfile.TemporaryDirectory() as d:
    orig_dir = subject.STATE_DIR
    try:
        subject.STATE_DIR = d
        path = os.path.join(d, "prefix.json")
        write_state(path, {"url": "u", "error": "no gh", "checked_at": 1})
        assert "no gh" in run_main()
        write_state(path, {**read_state(path), "checked_at": 2})
        assert run_main() == ""
    finally:
        subject.STATE_DIR = orig_dir

# ai-config#2035: the states the per-PR poller itself writes are reported on
# the first error and once more when the same error has repeated.
_poller_path = os.path.join(os.path.dirname(os.path.realpath(sys.argv[1])),
                            "no-unmonitored-pr.py")
_poller_spec = importlib.util.spec_from_file_location("poller", _poller_path)
poller = importlib.util.module_from_spec(_poller_spec)
_poller_spec.loader.exec_module(poller)
with tempfile.TemporaryDirectory() as d:
    orig_dir = subject.STATE_DIR
    orig_sleep = poller.time.sleep
    outputs = []
    answers = [(None, "gh down")] * 4 + [({"state": "MERGED"}, None)]
    try:
        subject.STATE_DIR = d
        poller.gh_pr_view = lambda *_a, **_k: answers.pop(0)
        poller.time.sleep = lambda _s: outputs.append(run_main())
        poller.poll("https://github.com/o/r/pull/1", os.path.join(d, "pr.json"))
    finally:
        subject.STATE_DIR = orig_dir
        poller.time.sleep = orig_sleep
    assert ["gh down" in text for text in outputs] == [True, False, True, False], outputs
    assert '"error_streak": 3' in outputs[2], outputs

# ai-config#3999: a per-PR state is emitted as a summary, not raw check runs,
# and a re-poll that changes only timestamps is silent.
with tempfile.TemporaryDirectory() as d:
    orig_dir = subject.STATE_DIR
    try:
        subject.STATE_DIR = d
        path = os.path.join(d, "pr.json")

        def pr_view(conclusion, stamp):
            checks = [{"__typename": "CheckRun", "name": f"check-{i}",
                       "status": "COMPLETED", "conclusion": "SUCCESS",
                       "startedAt": stamp, "completedAt": stamp,
                       "detailsUrl": f"https://example.invalid/run/{i}"}
                      for i in range(40)]
            checks[0]["conclusion"] = conclusion
            return {"state": "OPEN", "reviewDecision": "",
                    "statusCheckRollup": checks, "reviews": []}

        write_state(path, {"url": "https://github.com/o/r/pull/1",
                           "data": pr_view("SUCCESS", "t1"), "checked_at": 1})
        first = run_main()
        assert '"SUCCESS": 40' in first
        assert "detailsUrl" not in first and "example.invalid" not in first
        assert len(first) < 400

        # Same outcome, new timestamps: the fingerprint changes, the summary does not.
        write_state(path, {**read_state(path), "data": pr_view("SUCCESS", "t2"), "checked_at": 2})
        assert run_main() == ""

        # A check turning red is a summary change, and names the check.
        write_state(path, {**read_state(path), "data": pr_view("FAILURE", "t3"), "checked_at": 3})
        red = run_main()
        assert '"FAILURE": 1' in red and "check-0" in red
    finally:
        subject.STATE_DIR = orig_dir

# ai-config#3999: a list-shaped state reports only the entries that appeared
# or disappeared; updatedAt churn on an unchanged set is silent.
with tempfile.TemporaryDirectory() as d:
    orig_dir = subject.STATE_DIR
    try:
        subject.STATE_DIR = d
        path = os.path.join(d, "all-open-prs.json")

        def pr(n, stamp):
            return {"number": n, "title": f"PR {n}", "updatedAt": stamp,
                    "url": f"https://github.com/o/r/pull/{n}"}

        write_state(path, {"data": {"github_prs/authored": [pr(1, "a"), pr(2, "a")]},
                           "error_streak": 0, "checked_at": 1})
        first = run_main()
        assert "pull/1" in first and "pull/2" in first

        write_state(path, {**read_state(path), "data": {"github_prs/authored": [pr(1, "b"), pr(2, "b")]}, "checked_at": 2})
        assert run_main() == ""

        write_state(path, {**read_state(path), "data": {"github_prs/authored": [pr(2, "c"), pr(3, "c")]}, "checked_at": 3})
        delta = run_main()
        assert '"added": ["https://github.com/o/r/pull/3"]' in delta
        assert '"removed": ["https://github.com/o/r/pull/1"]' in delta
        assert "pull/2" not in delta
    finally:
        subject.STATE_DIR = orig_dir

# ai-config#3999 review: GitLab merge requests (web_url, updated_at), a
# source left out of a poll because it errored, recovery with unchanged data,
# items without a URL, the listing cap, and review verdicts.
with tempfile.TemporaryDirectory() as d:
    orig_dir = subject.STATE_DIR
    try:
        subject.STATE_DIR = d
        path = os.path.join(d, "all-open-prs.json")

        def mr(iid, stamp):
            return {"iid": iid, "title": f"MR {iid}", "updated_at": stamp,
                    "references": {"full": f"g/p!{iid}"},
                    "web_url": f"https://gitlab.com/g/p/-/merge_requests/{iid}"}

        def gh(n, stamp):
            return {"number": n, "updatedAt": stamp,
                    "url": f"https://github.com/o/r/pull/{n}"}

        write_state(path, {"data": {"gitlab_merge_requests/gitlab.com": [mr(5, "a")],
                                    "github_prs/authored": [gh(1, "a")]},
                           "error_streak": 0, "checked_at": 1})
        first = run_main()
        assert "merge_requests/5" in first and "pull/1" in first

        # GitLab updated_at churn is silent, like GitHub updatedAt.
        write_state(path, {**read_state(path),
                           "data": {"gitlab_merge_requests/gitlab.com": [mr(5, "b")],
                                    "github_prs/authored": [gh(1, "b")]},
                           "checked_at": 2})
        assert run_main() == ""

        # One source errors and is left out: no removal is reported, only the error.
        write_state(path, {**read_state(path),
                           "data": {"github_prs/authored": [gh(1, "c")]},
                           "error": "glab timed out", "error_streak": 1, "checked_at": 3})
        errored = run_main()
        assert "glab timed out" in errored
        assert "merge_requests/5" not in errored and "removed" not in errored

        # The source recovers with the same MR: no re-add, but the recovery is news.
        recovered = read_state(path)
        recovered.pop("error")
        write_state(path, {**recovered,
                           "data": {"gitlab_merge_requests/gitlab.com": [mr(5, "d")],
                                    "github_prs/authored": [gh(1, "d")]},
                           "error_streak": 0, "checked_at": 4})
        back = run_main()
        assert "recovered_from" in back and "glab timed out" in back
        assert "added" not in back

        # Items without a URL are identified without their timestamps.
        write_state(path, {**read_state(path),
                           "data": {"items": [{"number": 9, "updatedAt": "x"}]},
                           "checked_at": 5})
        assert '"number": 9' in run_main()
        write_state(path, {**read_state(path),
                           "data": {"items": [{"number": 9, "updatedAt": "y"}]},
                           "checked_at": 6})
        assert run_main() == ""

        # A long list is capped rather than dumped.
        write_state(path, {**read_state(path),
                           "data": {"items": [gh(n, "z") for n in range(100, 150)]},
                           "checked_at": 7})
        many = run_main()
        assert "and 30 more" in many
    finally:
        subject.STATE_DIR = orig_dir

with tempfile.TemporaryDirectory() as d:
    orig_dir = subject.STATE_DIR
    try:
        subject.STATE_DIR = d
        path = os.path.join(d, "pr.json")
        base = {"state": "OPEN", "reviewDecision": "", "statusCheckRollup": []}
        write_state(path, {"url": "u", "data": {**base, "reviews": []}, "checked_at": 1})
        run_main()
        # A changes-requested review is named by its verdict, not just counted.
        write_state(path, {**read_state(path),
                           "data": {**base, "reviews": [{"state": "CHANGES_REQUESTED"}]},
                           "checked_at": 2})
        assert "CHANGES_REQUESTED" in run_main()
        # Recovery of a per-PR watcher with unchanged data is reported.
        write_state(path, {**read_state(path), "error": "gh down", "checked_at": 3})
        assert "gh down" in run_main()
        cleared = read_state(path)
        cleared.pop("error")
        write_state(path, {**cleared, "checked_at": 4})
        assert "recovered_from" in run_main()
        # A mergeability change surfaces.
        write_state(path, {**read_state(path),
                           "data": {**base, "reviews": [{"state": "CHANGES_REQUESTED"}],
                                    "mergeable": "CONFLICTING"},
                           "checked_at": 5})
        assert "CONFLICTING" in run_main()
    finally:
        subject.STATE_DIR = orig_dir

print("PASS: only changed PR observations are injected; a persistent error is "
      "surfaced once at the streak threshold and re-armed on recovery or a "
      "text change")

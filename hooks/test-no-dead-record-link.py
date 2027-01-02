#!/usr/bin/env python3
"""Tests for hooks/no-dead-record-link.py (ai-config#5641).

Run: python3 hooks/test-no-dead-record-link.py [hooks/no-dead-record-link.py]

A stand-in `gh` answers from a small set of records, so the tests stay offline.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-dead-record-link.py")

API = "https://api.github.com/repos/o/r"
RECORDS = {
    "repos/o/r": {"private": False},
    "repos/o/r/issues/comments/101": {"issue_url": f"{API}/issues/7"},
    "repos/o/r/pulls/comments/201": {"pull_request_url": f"{API}/pulls/7"},
    "repos/o/r/pulls/7/reviews/301": {"id": 301},
    "repos/o/r/actions/runs/401": {"id": 401},
    "repos/o/r/actions/runs/401/attempts/2": {"id": 401},
    "repos/o/r/actions/jobs/501": {"run_id": 401},
}
# `o/hidden` answers 404 for everything, as a private repository does to an
# account that cannot read it. `o/closed` is outside a cloud session's access.
FAKE_GH = f"""#!{sys.executable}
import json, sys
RECORDS = {RECORDS!r}
if len(sys.argv) != 3 or sys.argv[1] != "api" or not sys.argv[2].startswith("repos/o/"):
    sys.exit("unexpected call: " + " ".join(sys.argv[1:]))
path = sys.argv[2]
if path.startswith("repos/o/closed"):
    sys.exit("gh: GitHub access to this repository is not enabled (HTTP 403)")
if path not in RECORDS:
    sys.exit("gh: Not Found (HTTP 404)")
print(json.dumps(RECORDS[path]))
"""

POST = "mcp__hearthbot__post_message"
GH = "https://github.com/o/r"
NONE = "GitHub has no such record"
NO_ID = "it has no number where the id goes"
CASES = [
    # (name, message text, phrases of the denial, or None when it must pass)
    ("a comment", f"See [it]({GH}/issues/7#issuecomment-101).", None),
    ("a comment on a pull request", f"See {GH}/pull/7#issuecomment-101.", None),
    ("a guessed comment id", f"See [it]({GH}/issues/7#issuecomment-999).", [f"{GH}/issues/7#issuecomment-999: {NONE}"]),
    ("another issue's comment", f"See [it]({GH}/issues/8#issuecomment-101).", ["it belongs to #7, not #8"]),
    ("a longer issue number with the same end", f"{GH}/issues/17#issuecomment-101", ["it belongs to #7, not #17"]),
    ("a comment link with a query", f"{GH}/pull/7?w=1#issuecomment-999", [NONE]),
    ("a review", f"[review]({GH}/pull/7#pullrequestreview-301)", None),
    ("another pull request's review", f"[review]({GH}/pull/8#pullrequestreview-301)", [NONE]),
    ("a review comment", f"{GH}/pull/7#discussion_r201", None),
    ("a review comment in the files view", f"{GH}/pull/7/files#discussion_r999", [NONE]),
    ("a short review comment link", f"{GH}/pull/7/changes#r201", None),
    ("a dead short review comment link", f"{GH}/pull/7/files#r999", [NONE]),
    ("a placeholder comment id", f"[it]({GH}/issues/7#issuecomment-XXXX)", [NO_ID]),
    ("an id still to fill in", f"[it]({GH}/issues/7#issuecomment-<id>)", [NO_ID]),
    ("a placeholder run id", f"[run]({GH}/actions/runs/RUN_ID)", [NO_ID]),
    ("a placeholder job id", f"[job]({GH}/actions/runs/401/job/JOB_ID)", [NO_ID]),
    ("a heading on a pull request page", f"{GH}/pull/7#readme", None),
    ("an API address", f"{GH}/issues/comments/999", None),
    ("another pull request's review comment", f"{GH}/pull/8#discussion_r201", ["it belongs to #7, not #8"]),
    ("a run", f"[run]({GH}/actions/runs/401)", None),
    ("a run attempt", f"[run]({GH}/actions/runs/401/attempts/2)", None),
    ("a run attempt that is not there", f"[run]({GH}/actions/runs/401/attempts/9)", [NONE]),
    ("a run that is not there", f"[run]({GH}/actions/runs/999)", [NONE]),
    ("a job", f"[validate]({GH}/actions/runs/401/job/501)", None),
    ("a job that is not there", f"[validate]({GH}/actions/runs/401/job/999)", [NONE]),
    ("a job in a run attempt", f"{GH}/actions/runs/401/attempts/2/job/501", None),
    ("a job that is not in a run attempt", f"{GH}/actions/runs/401/attempts/2/job/999", [NONE]),
    ("another run's job", f"[validate]({GH}/actions/runs/402/job/501)", ["it belongs to run 401, not run 402"]),
    ("two dead links beside a good one",
     f"{GH}/issues/7#issuecomment-998 {GH}/issues/7#issuecomment-101 {GH}/actions/runs/999",
     ["issuecomment-998", "actions/runs/999"]),
    ("link text in backticks", f"[`it`]({GH}/issues/7#issuecomment-999)", [NONE]),
    ("a link in a code span", f"The link `{GH}/issues/7#issuecomment-999` was wrong.", None),
    ("a link in a fence", f"```\n{GH}/issues/7#issuecomment-999\n```", None),
    ("an issue link", f"[#7]({GH}/issues/7) and [#9]({GH}/pull/9)", None),
    ("no link", "Done.", None),
]


def run(tool_input, path, tool=POST):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_name": tool, "tool_input": tool_input}),
                       capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                       env={**os.environ, "PATH": path})
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out, p.stderr


def denied(out):
    """The text of a denial, or "" when the message passes."""
    return out.get("permissionDecisionReason", "") if out.get("permissionDecision") == "deny" else ""


def main():
    failures, total = [], 0

    def expect(name, good, seen):
        nonlocal total
        total += 1
        if not good:
            failures.append(f"{name}: {seen}")

    with tempfile.TemporaryDirectory() as tmp:
        write_fake_exe(tmp, "gh", FAKE_GH)
        path = tmp + os.pathsep + os.environ["PATH"]
        for name, text, phrases in CASES:
            out, err = run({"text": text}, path)
            good = all(p in denied(out) for p in phrases) and "{links}" not in denied(out) and denied(out) \
                if phrases else not out
            expect(name, good and not err, (out, err))

        out, _ = run({"text": f"{GH}/issues/7#issuecomment-998 {GH}/issues/7#issuecomment-101"}, path)
        expect("only the dead link is named", "issuecomment-101" not in denied(out), out)

        dead = f"{GH}/issues/7#issuecomment-999"
        for name, tool, given in [
            ("a decision card's details", "mcp__hearthbot__request_decision", {"question": "Go?", "see_more": dead}),
            ("a nested option", "mcp__hearthbot__request_decision", {"options": [{"label": "Yes", "notes": [{"text": dead}]}]}),
            ("a message to another session", "mcp__claude-code-remote__send_message", {"message": dead}),
        ]:
            out, _ = run(given, path, tool)
            expect(name, NONE in denied(out), out)

        for name, repo in [("a repository this account cannot read", "hidden"), ("a repository outside the session", "closed")]:
            out, _ = run({"text": f"https://github.com/o/{repo}/issues/7#issuecomment-999"}, path)
            expect(name, not denied(out) and "were not checked" in out.get("additionalContext", ""), out)

        many = " ".join(f"{GH}/issues/7#issuecomment-{n}" for n in range(900, 917))
        out, _ = run({"text": many}, path)
        expect("the sixteenth link is read, the next is not",
               "issuecomment-915" in denied(out) and "issuecomment-916" not in denied(out), out)

        good = f"{GH}/issues/7#issuecomment-101 "
        alive = "".join(good.replace("#", f"?n={n}#") for n in range(16))
        out, _ = run({"text": alive}, path)
        expect("sixteen good links", not out, out)
        out, _ = run({"text": alive + dead}, path)
        note = out.get("additionalContext", "")
        expect("a link past the sixteenth is named as not checked",
               not denied(out) and f"{dead}: only the first 16" in note and note.count("github.com") == 1, out)

        # The hook has 20 s. Two rounds of eight, each with two reads, must fit.
        slow = "import time\ntime.sleep(1)\n"
        write_fake_exe(tmp, "gh", FAKE_GH.replace("import json, sys\n", "import json, sys\n" + slow))
        start = time.monotonic()
        out, _ = run({"text": alive}, path)
        expect("links are read side by side", not out and time.monotonic() - start < 8, (out, time.monotonic() - start))

        write_fake_exe(tmp, "gh", f"#!{sys.executable}\nimport time\ntime.sleep(30)\n")
        start = time.monotonic()
        out, _ = run({"text": dead}, path)
        expect("a slow GitHub is given up on in time", time.monotonic() - start < 8, time.monotonic() - start)
        expect("a slow GitHub", not denied(out) and "timed out" in out.get("additionalContext", ""), out)

        out, _ = run({"text": dead}, os.path.join(tmp, "nowhere"))
        expect("no gh", not denied(out) and "were not checked" in out.get("additionalContext", ""), out)

    for failure in failures:
        print("FAIL", failure)
    print(f"{total - len(failures)}/{total} correct")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

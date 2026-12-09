#!/usr/bin/env python3
"""Tests for scripts/lib/preview_deploy.py (ai-config#6603).

The fixtures follow the REST shapes read from Morrison-Lab/mcs on
2026-12-09: a split "Quarto Preview Build" / "Quarto Preview Deploy" pair, a
pull_request build run on the PR head, and the rossjrw/pr-preview-action
sticky comment. They are shapes, not evidence about GitHub's behaviour.

Run: python3 scripts/test_preview_deploy.py
"""
import base64
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))

import preview_deploy as pd  # noqa: E402

REPO, N, HEAD = "Morrison-Lab/mcs", "275", "4eb760e" + "0" * 33
BUILD = {"id": 1, "name": "Quarto Preview Build", "path": ".github/workflows/preview.yml", "state": "active"}
DEPLOY = {"id": 2, "name": "Quarto Preview Deploy", "path": ".github/workflows/preview-deploy.yml", "state": "active"}
CLEANUP = {"id": 3, "name": "Cleanup PR previews", "path": ".github/workflows/cleanup-pr-previews.yml",
           "state": "active"}
OTHER = {"id": 4, "name": "Spellcheck", "path": ".github/workflows/check-spelling.yaml", "state": "active"}
URL = "https://Morrison-Lab.github.io/mcs/pr-preview/pr-275/"


def run(status="completed", conclusion="success", started="2026-12-09T23:00:00Z",
        updated="2026-12-09T23:10:00Z", event="pull_request", workflow_id=1):
    return {"id": 99, "workflow_id": workflow_id, "event": event, "status": status,
            "conclusion": conclusion, "created_at": started, "run_started_at": started,
            "updated_at": updated}


def comment(updated, body=None, login="github-actions[bot]"):
    return {"updated_at": updated, "user": {"login": login},
            "body": body or f":rocket: **Preview available at:** {URL}\n\nBuilt to branch gh-pages"}


def fake(flows=(BUILD, DEPLOY, CLEANUP, OTHER), runs=(), comments=(), workflow_yaml="on:\n  pull_request:\n    types: [opened]\n", files=()):
    def fetch(path):
        if path == f"repos/{REPO}/pulls/{N}":
            return {"head": {"sha": HEAD}}
        if "/runs?" in path:
            assert f"head_sha={HEAD}" in path
            wid = int(path.split("/workflows/")[1].split("/")[0])
            return {"workflow_runs": [r for r in runs if r["workflow_id"] == wid]}
        if path.startswith(f"repos/{REPO}/actions/workflows"):
            return {"workflows": list(flows)}
        if path.startswith(f"repos/{REPO}/issues/{N}/comments"):
            return list(comments) if path.endswith("page=1") else []
        if path.startswith(f"repos/{REPO}/contents/"):
            if workflow_yaml is None:
                raise pd.PreviewError("no such file")
            return {"content": base64.b64encode(workflow_yaml.encode()).decode()}
        if path.startswith(f"repos/{REPO}/pulls/{N}/files"):
            return [{"filename": f} for f in files] if path.endswith("page=1") else []
        raise AssertionError(path)
    return fetch


def main():
    passes = failures = 0

    def check(label, ok):
        nonlocal passes, failures
        print(("PASS: " if ok else "FAIL: ") + label)
        passes += ok
        failures += not ok

    ok200 = lambda url: 200  # noqa: E731
    fresh = comment("2026-12-09T23:12:00Z")
    stale = comment("2026-12-09T22:19:00Z")

    r = pd.check(REPO, N, fake(runs=[run()], comments=[fresh]), ok200)
    check("a head build that finished before the comment updated is deployed",
          r.status == "deployed" and r.url == URL)
    check("the deployed stamp names repo, number and head",
          r.stamp().startswith("PREVIEW DEPLOYED: Morrison-Lab/mcs#275 head 4eb760e"))

    r = pd.check(REPO, N, fake(runs=[run()], comments=[stale]), ok200)
    check("the mcs#275 incident: a comment older than the head build is not deployed",
          r.status == "missing" and "no preview comment updated" in r.detail)

    r = pd.check(REPO, N, fake(runs=[run(status="in_progress", conclusion=None)], comments=[stale]), ok200)
    check("a head build still running is not deployed", r.status == "missing" and "in_progress" in r.detail)

    r = pd.check(REPO, N, fake(runs=[run(conclusion="failure")], comments=[fresh]), ok200)
    check("a failed head build is not deployed", r.status == "missing" and "failure" in r.detail)

    r = pd.check(REPO, N, fake(runs=[run()], comments=[fresh]), lambda url: 404)
    check("a 404 preview URL is not deployed", r.status == "missing" and "404" in r.detail)

    r = pd.check(REPO, N, fake(runs=[run(workflow_id=4)], comments=[fresh]), ok200)
    check("a non-preview run on the head does not count", r.status == "missing")

    r = pd.check(REPO, N, fake(runs=[run()], comments=[comment("2026-12-09T23:12:00Z",
                 f"Preview removed because the pull request was closed. {URL}")]), ok200)
    check("a 'preview removed' comment is not a deploy", r.status == "missing")

    late_skip = dict(run(conclusion="skipped", started="2026-12-09T23:05:00Z"), id=100)
    r = pd.check(REPO, N, fake(runs=[run(status="in_progress", conclusion=None), late_skip]), ok200)
    check("a later label-event skip does not hide a build still running", r.status == "missing")

    r = pd.check(REPO, N, fake(runs=[run()], comments=[stale, comment(
        "2026-12-09T23:12:00Z", f"Render checked at {URL}", login="d-morrison")]), ok200)
    check("an agent's comment quoting the URL is not a deploy", r.status == "missing")

    r = pd.check(REPO, N, fake(runs=[run()], comments=[fresh]), ok200, head=HEAD)
    check("a caller-supplied head is used without re-reading the PR", r.status == "deployed")

    solo = dict(BUILD, name="Preview deploy", path=".github/workflows/preview-deploy.yml")
    r = pd.check(REPO, N, fake(flows=[solo], runs=[run()], comments=[comment("2026-12-09T23:05:00Z")]), ok200)
    check("a sole preview workflow named deploy is read as build-and-deploy", r.status == "deployed")

    r = pd.check(REPO, N, fake(flows=[OTHER, CLEANUP]), ok200)
    check("a repo with no preview workflow is exempt", r.status == "exempt")

    r = pd.check(REPO, N, fake(runs=[run(conclusion="skipped")]), ok200)
    check("a skipped head build is exempt", r.status == "exempt")

    one = dict(BUILD, name="Quarto Preview", path=".github/workflows/preview.yml")
    r = pd.check(REPO, N, fake(flows=[one], runs=[run()], comments=[comment("2026-12-09T23:05:00Z")]), ok200)
    check("one workflow that builds and deploys: a comment during the run counts", r.status == "deployed")

    yml = "name: b\non:\n  pull_request:\n    paths:\n      - '**'\n      - '!*.md'\n      - '!.github/**'\n"
    r = pd.check(REPO, N, fake(workflow_yaml=yml, files=["README.md"]), ok200)
    check("a paths filter that skips every changed file is exempt", r.status == "exempt")
    r = pd.check(REPO, N, fake(workflow_yaml=yml, files=["README.md", "chapters/a.qmd"]), ok200)
    check("a paths filter that selects a changed file leaves it not deployed", r.status == "missing")
    try:
        pd.check(REPO, N, fake(workflow_yaml=None, files=["README.md"]), ok200)
        raised = False
    except pd.PreviewError:
        raised = True
    check("an unreadable workflow file raises rather than passing", raised)

    check("glob: ** crosses directories", pd.path_selected("a/b/c.qmd", ["**"], None))
    check("glob: a later negation excludes", not pd.path_selected(".github/x.yml", ["**", "!.github/**"], None))
    check("glob: a re-include after a negation wins",
          pd.path_selected(".github/workflows/preview.yml",
                           ["**", "!.github/**", ".github/workflows/preview.yml"], None))
    check("glob: * does not cross /", not pd.path_selected("a/b.md", ["*.md"], None))
    check("glob: paths-ignore excludes a match", not pd.path_selected("a.md", None, ["*.md"]))

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

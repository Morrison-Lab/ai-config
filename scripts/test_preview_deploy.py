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
import subprocess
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


PAGES_COMMIT = [{"sha": "b70225b", "commit": {"committer": {"date": "2026-12-09T23:11:00Z"}}}]
PAGES_OK = [{"path": "dynamic/pages/pages-build-deployment", "status": "completed",
             "conclusion": "success", "head_sha": "b70225b"}]


def fake(flows=(BUILD, DEPLOY, CLEANUP, OTHER), runs=(), comments=(), workflow_yaml="on:\n  pull_request:\n    types: [opened]\n", files=(),
         contents=None, pages_commits=PAGES_COMMIT, pages_runs=PAGES_OK, seen=None, compare=None, jobs=None,
         repo_pages=True, now_named=None):
    def fetch(path):
        if seen is not None:
            seen.append(path)
        if path == f"repos/{REPO}":
            if repo_pages is None:
                raise pd.PreviewError("gh: HTTP 502")
            return {"has_pages": repo_pages}
        if "/jobs?" in path:
            return {"jobs": list(jobs or [])}
        if path == f"repos/{REPO}/pulls/{N}":
            pull = {"head": {"sha": HEAD}}
            return dict(pull, base={"repo": {"full_name": now_named}}) if now_named else pull
        if path.startswith(f"repos/{REPO}/commits?"):
            if pages_commits is None:
                raise pd.PreviewError("gh: Not Found (HTTP 404)")
            return list(pages_commits)
        if path.startswith(f"repos/{REPO}/compare/"):
            return {"status": (compare or {}).get(path.rsplit("...", 1)[1], "diverged")}
        if path.startswith(f"repos/{REPO}/actions/runs?"):
            return {"workflow_runs": list(pages_runs)}
        if contents is not None and path.startswith(f"repos/{REPO}/contents/"):
            name = path.split("/contents/")[1].split("?")[0]
            if name not in contents:
                raise pd.PreviewError("gh: Not Found (HTTP 404)")
            return {"content": base64.b64encode(contents[name].encode()).decode()}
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

    # ai-config#7015: the API answers under the old name, REPO, only.
    seen, probed = [], []
    bare = comment("2026-12-09T23:12:00Z", "Preview available at: /pr-preview/pr-275/ on branch gh-pages")
    r = pd.check(REPO, N, fake(runs=[run()], comments=[bare], now_named="Morrison-Lab/newname", seen=seen),
                 lambda url: probed.append(url) or 200)
    check("a renamed repo's stamp and Pages address use its current name",
          r.stamp() == "PREVIEW DEPLOYED: Morrison-Lab/newname#275 head 4eb760e "
                       "https://morrison-lab.github.io/newname/pr-preview/pr-275/"
          and probed == [r.url])
    check("a renamed repo's API calls keep the name given",
          len(seen) > 3 and all(p.startswith(f"repos/{REPO}") for p in seen))
    r = pd.check(REPO, N, fake(flows=[OTHER], now_named="Morrison-Lab/newname"), ok200, head=HEAD)
    check("a caller that passes the head gets the current name too",
          r.stamp().startswith("PREVIEW EXEMPT: Morrison-Lab/newname#275 head 4eb760e"))

    r = pd.check(REPO, N, fake(runs=[run()], comments=[stale]), ok200)
    check("the mcs#275 incident: a comment older than the head build is not deployed",
          r.status == "missing" and "no preview comment updated" in r.detail)

    # ai-config#7509: the old one-run preview comments before its run ends, and
    # the deploy half of the new pair is already on the default branch.
    within = comment("2026-12-09T23:09:57Z")
    commit = [{"sha": "b70225b", "commit": {"committer": {"date": "2026-12-09T23:09:50Z"}}}]
    one_run = "on:\n  pull_request:\njobs:\n  p:\n    steps:\n      - uses: rossjrw/pr-preview-action@v1\n"
    r = pd.check(REPO, N, fake(runs=[run()], comments=[within], pages_commits=commit, workflow_yaml=one_run), ok200)
    check("a build that deploys in its own run is judged from its start", r.status == "deployed")
    r = pd.check(REPO, N, fake(runs=[run()], comments=[stale], pages_commits=commit, workflow_yaml=one_run), ok200)
    check("and a comment from before that start is still stale", r.status == "missing")
    r = pd.check(REPO, N, fake(runs=[run()], comments=[within], pages_commits=commit), ok200)
    check("the build half of a pair is still judged from its end", r.status == "missing")
    r = pd.check(REPO, N, fake(runs=[run(started=None)], comments=[fresh]), ok200)
    check("a pair whose build has no readable start is still judged from its end", r.status == "deployed")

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
    # rme#1532 (2026-12-14): an infra-only PR takes the build's bypass job,
    # whose one step renders nothing, so no preview comment ever comes.
    step = lambda name: {"name": name, "conclusion": "success"}  # noqa: E731
    bypass = [{"id": 7, "conclusion": "success", "steps": [step("filter")]},
              {"id": 8, "conclusion": "success",
               "steps": [step("Set up job"), step("Bypass render for infra-only PRs"), step("Complete job")]}]
    r = pd.check(REPO, N, fake(runs=[run()], comments=[], jobs=bypass), ok200)
    check("a build that took the infra-only render bypass is exempt",
          r.status == "exempt" and "bypass" in r.detail)
    rendered = bypass + [{"id": 9, "conclusion": "success", "steps": [step("Render Quarto site")]}]
    r = pd.check(REPO, N, fake(runs=[run()], comments=[], jobs=rendered), ok200)
    check("a bypass step beside a real render step does not exempt", r.status == "missing")
    failed = [dict(bypass[1], conclusion="failure")]
    r = pd.check(REPO, N, fake(runs=[run()], comments=[], jobs=failed), ok200)
    check("a bypass step in a failed job does not exempt", r.status == "missing")

    # win#168 (2026-12-22): a `filter` job skips the job that calls gha's
    # preview.yml, and a required `build-deploy` job reports success.
    win = ("on:\n  pull_request:\njobs:\n"
           "  filter:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"
           "  build:\n    needs: filter\n    if: needs.filter.outputs.relevant == 'true'\n    uses: Morrison-Lab/gha/.github/workflows/preview.yml@v3\n"
           "  build-deploy:\n    needs: [filter, build]\n    steps:\n      - run: echo ok\n")
    report = {"id": 9, "name": "build-deploy", "conclusion": "success",
              "steps": [step("Report the preview build result")]}
    filt = {"id": 7, "name": "filter", "conclusion": "success", "steps": [step("Detect site-relevant changes")]}
    off = [filt, {"id": 8, "name": "build", "conclusion": "skipped", "steps": []}, report]

    def win_check(jobs, runs=(run(),), text=win):
        return pd.check(REPO, N, fake(runs=runs, comments=[], jobs=jobs, workflow_yaml=text), ok200)

    r = win_check(off)
    check("a preview job skipped by the workflow's own filter is exempt",
          r.status == "exempt" and "filter" in r.detail)
    built = [filt, {"id": 8, "name": "build / preview", "conclusion": "success", "steps": []}, report]
    check("a preview job that ran is not exempt", win_check(built).status == "missing")
    inner = [filt, {"id": 8, "name": "build / preview", "conclusion": "skipped", "steps": []}, report]
    check("a called preview workflow that skipped inside is not exempt", win_check(inner).status == "missing")
    check("a skipped job that builds no preview does not exempt",
          win_check([dict(filt, conclusion="skipped")] + built[1:]).status == "missing")
    check("a workflow with no job that calls a preview workflow is not exempt",
          win_check(off, text="on:\n  pull_request:\njobs:\n  build:\n    steps:\n      - run: make\n")
          .status == "missing")
    earlier = run(started="2026-12-09T22:00:00Z", conclusion="failure")
    check("an earlier run on the head that did not succeed blocks the exemption",
          win_check(off, runs=(earlier, run())).status == "missing")
    named = win.replace("  build:\n", "  build:\n    name: Build the preview\n")
    check("a job's display name is the one compared",
          win_check([dict(j, name="Build the preview") if j["id"] == 8 else j for j in off], text=named)
          .status == "exempt")
    wrapped = win.replace("needs.filter.outputs.relevant == 'true'", "${{ needs.filter.outputs.relevant == 'true' }}")
    check("the filter condition may be written inside ${{ }}", win_check(off, text=wrapped).status == "exempt")
    for cond in ("github.event.pull_request.draft == false", "needs.gone.outputs.relevant == 'true'",
                 "needs.filter.outputs.relevant != 'true'", "needs.filter.outputs.relevant == 'false'",
                 "needs.filter.outputs.relevant == 'true' && github.actor != 'x'"):
        other = win.replace("needs.filter.outputs.relevant == 'true'", cond)
        check(f"a preview job skipped by `if: {cond}` is not exempt", win_check(off, text=other).status == "missing")
    check("a skipped job that shares its name with one that ran is not exempt",
          win_check(off + [{"id": 10, "name": "build", "conclusion": "success", "steps": []}]).status == "missing")
    setup = win.replace("needs: filter\n", "needs: [filter, setup]\n") + "  setup:\n    steps:\n      - run: make\n"
    check("a preview job that needs a second job is not exempt",
          win_check(off + [{"id": 12, "name": "setup", "conclusion": "skipped", "steps": []}], text=setup)
          .status == "missing")
    check("the filter may be the one entry of a `needs:` list",
          win_check(off, text=win.replace("needs: filter\n", "needs: [filter]\n")).status == "exempt")
    for ended in ("skipped", "failure"):
        check(f"a filter job that ended {ended} does not exempt",
              win_check([dict(filt, conclusion=ended)] + off[1:]).status == "missing")
    named_filter = win.replace("  filter:\n", "  filter:\n    name: Detect changes\n")
    check("the filter job's display name is the one compared",
          win_check([dict(filt, name="Detect changes")] + off[1:], text=named_filter).status == "exempt")
    site = win + "  site:\n    steps:\n      - uses: Morrison-Lab/gha/preview@v3\n"
    check("a job that ran gha's preview action keeps the gate closed",
          win_check(off + [{"id": 13, "name": "site", "conclusion": "success", "steps": []}], text=site)
          .status == "missing")
    step_job = ("  pages:\n    needs: filter\n    if: needs.filter.outputs.relevant == 'true'\n"
                "    steps:\n      - uses: rossjrw/pr-preview-action@v1\n")
    pages = {"id": 11, "name": "pages", "conclusion": "success", "steps": []}
    check("one skipped preview job beside a preview step that ran is not exempt",
          win_check(off + [pages], text=win + step_job).status == "missing")
    clean = win + ("  cleanup:\n    if: github.event.action == 'closed'\n"
                   "    uses: Morrison-Lab/gha/.github/workflows/cleanup-pr-previews.yml@v3\n")
    check("a preview workflow job with another condition keeps the gate closed",
          win_check(off + [dict(pages, name="cleanup", conclusion="skipped")], text=clean).status == "missing")
    seen_win = []
    pd.check(REPO, N, fake(runs=[run()], comments=[], jobs=off, workflow_yaml=win, seen=seen_win), ok200)
    check("the workflow file is read at the PR's head",
          all(p.endswith(f"?ref={HEAD}") for p in seen_win if "/contents/" in p))
    both = {99: built, 98: off}

    def per_run(path, newest_first=False):
        if "/jobs?" in path:
            return {"jobs": both[int(path.split("/runs/")[1].split("/")[0])]}
        runs = [run(started="2026-12-09T22:00:00Z"), dict(run(), id=98)]
        return fake(runs=runs[::-1] if newest_first else runs, comments=[], workflow_yaml=win)(path)

    check("a label event's run that skipped the build does not hide an earlier real build",
          pd.check(REPO, N, per_run, ok200).status == "missing")
    check("the same holds when the runs are listed newest first, as GitHub does",
          pd.check(REPO, N, lambda p: per_run(p, True), ok200).status == "missing")

    # ai-config#7978: qbt#134's label runs skipped the build inside the called
    # workflow, and ended `success` through the required `build-deploy` job.
    qbt = ("on:\n  pull_request:\njobs:\n"
           "  build:\n    uses: Morrison-Lab/gha/.github/workflows/preview.yml@v3\n"
           "  build-deploy:\n    needs: build\n    if: always()\n    steps:\n      - run: echo ok\n")
    part = lambda name, ended: {"id": 20, "name": name, "conclusion": ended, "steps": []}  # noqa: E731
    did = [part("build / build", "success"), part("build / plan", "skipped"), report]
    idle = [part("build / build", "skipped"), part("build / plan", "skipped"), report]
    label_run = dict(run(started="2026-12-09T23:30:00Z", updated="2026-12-09T23:31:00Z"), id=98)

    def label_check(first, last, text=qbt, built_run=run(), marks=(fresh,), last_run=label_run):
        """A run that built, then a label event's run, each with its own jobs."""
        def fetch(path):
            if "/jobs?" in path:
                return {"jobs": last if "/runs/98/" in path else first}
            return fake(runs=[last_run, built_run], comments=marks, workflow_yaml=text)(path)
        return pd.check(REPO, N, fetch, ok200)

    check("ai-config#7978: a label run that passed with the build skipped does not hide the built preview",
          label_check(did, idle).status == "deployed")
    check("ai-config#7978: a caller job skipped whole is read the same way",
          label_check(did, [part("build", "skipped"), report]).status == "deployed")
    check("ai-config#7978: a later run that did build needs a newer comment",
          label_check(did, did).status == "missing")
    r = label_check(did, idle, marks=(stale,))
    check("ai-config#7978: the run that built still needs its own comment",
          r.status == "missing" and "23:10 UTC" in r.detail)
    r = label_check(did, idle, built_run=run(status="in_progress", conclusion=None))
    check("ai-config#7978: a build still running behind a label run is not deployed",
          r.status == "missing" and "in_progress" in r.detail)
    r = label_check(did, idle, built_run=run(conclusion="failure"))
    check("ai-config#7978: a failed build behind a label run is not deployed",
          r.status == "missing" and "failure" in r.detail)
    r = label_check(did, idle, last_run=dict(label_run, conclusion="failure"))
    check("ai-config#7978: a later run that failed still blocks, though it skipped the build",
          r.status == "missing" and "run 98 ended failure" in r.detail)
    check("ai-config#7978: when every run skipped the build, the gate stays closed",
          label_check(idle, idle).status == "missing")
    check("ai-config#7978: a label run that lists no preview job is not left out",
          label_check(did, [report]).status == "missing")
    check("ai-config#7978: a workflow with no job that makes a preview is not left out",
          label_check(did, idle, text="on:\n  pull_request:\njobs:\n  build:\n    steps:\n      - run: make\n")
          .status == "missing")
    two = qbt + "  pages:\n    steps:\n      - uses: rossjrw/pr-preview-action@v1\n"
    check("ai-config#7978: a run that skipped one of two preview jobs is not left out",
          label_check(did, idle + [part("pages", "success")], text=two).status == "missing")
    check("ai-config#7978: a run that skipped both preview jobs is left out",
          label_check(did, idle + [part("pages", "skipped")], text=two,
                      marks=(comment("2026-12-09T23:12:00Z"),)).status == "deployed")
    tidy = ("  cleanup:\n    if: github.event.action == 'closed'\n"
            "    uses: Morrison-Lab/gha/.github/workflows/cleanup-pr-previews.yml@v3\n")
    unused = part("cleanup", "skipped")
    by_hand = "on:\n  pull_request:\njobs:\n  build:\n    steps:\n      - run: make\n" + tidy
    check("ai-config#7978: a skipped cleanup job alone does not leave out a run that built by hand",
          label_check([report], [part("build", "success"), unused], text=by_hand, built_run=run(conclusion="failure"),
                      marks=(comment("2026-12-09T23:32:00Z"),)).status == "deployed")
    check("ai-config#7978: a cleanup job beside the preview job does not change the answer",
          label_check(did + [unused], idle + [unused], text=qbt + tidy).status == "deployed")
    seen_one = []
    pd.check(REPO, N, fake(runs=[run()], comments=[fresh], workflow_yaml=qbt, jobs=did, seen=seen_one), ok200)
    check("a head with one run costs no extra read of its jobs", not any("/jobs?" in p for p in seen_one))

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

    # ai-config#6615: mcsg deploys previews from the `pages` job of
    # check-student-copy.yml, to a private Pages site.
    csc = {"id": 5, "name": "Check student copy", "path": ".github/workflows/check-student-copy.yml",
           "state": "active"}
    pub = {"id": 6, "name": "Publish", "path": ".github/workflows/publish.yml", "state": "active"}
    eqn = {"id": 7, "name": "Check equation renders", "path": ".github/workflows/check-equation-renders.yml",
           "state": "active"}
    texts = {
        ".github/workflows/check-student-copy.yml":
            "on:\n  pull_request:\njobs:\n  pages:\n    steps:\n"
            "      - name: Deploy or remove the PR preview\n"
            "        uses: rossjrw/pr-preview-action@873417d # v1.8.2\n",
        ".github/workflows/publish.yml":
            "on:\n  push:\n# keeps the pr-preview/ subtree\njobs:\n  p:\n"
            "    uses: Morrison-Lab/gha/.github/workflows/quarto-publish.yml@v3\n",
        ".github/workflows/check-equation-renders.yml":
            "on:\n  pull_request:\n# reads https://x.github.io/r/pr-preview/pr-1/\n",
    }
    found = pd.preview_workflows([csc, pub, eqn], REPO, fake(contents=texts), HEAD)
    check("a workflow that runs the preview action counts whatever its name", csc in found)
    seen_reads = []
    named = pd.preview_workflows([csc, BUILD], REPO, fake(contents=texts, seen=seen_reads), HEAD)
    check("a repo with a workflow named preview reads only the named workflow files",
          named == [BUILD] and [p for p in seen_reads if "/contents/" in p]
          == [f"repos/{REPO}/contents/{BUILD['path']}?ref={HEAD}"])
    check("a workflow that only mentions pr-preview/ does not count", pub not in found and eqn not in found)
    gone = {"id": 8, "name": "Wiktionary", "path": ".github/workflows/gone.yml", "state": "active"}
    check("a listed workflow missing at the head is skipped, not an error",
          pd.preview_workflows([gone], REPO, fake(contents={}), HEAD) == [])
    caller = {"id": 9, "name": "Docs", "path": ".github/workflows/docs.yaml", "state": "active"}
    gha = {".github/workflows/docs.yaml": "on: [push, pull_request]\njobs:\n  d:\n"
           "    uses: Morrison-Lab/gha/.github/workflows/preview-deploy.yml@v3\n"}
    check("a call to a gha preview workflow counts",
          pd.preview_workflows([caller], REPO, fake(contents=gha), HEAD) == [caller])
    push_only = {".github/workflows/docs.yaml": "on:\n  push:\njobs:\n  d:\n    steps:\n"
                 "      - uses: rossjrw/pr-preview-action@v1\n"}
    check("a preview-action workflow no pull request starts does not count",
          pd.preview_workflows([caller], REPO, fake(contents=push_only), HEAD) == [])

    qr_url = "https://d-morrison.github.io/pr-preview/pr-275/"
    qr = comment("2026-12-09T23:12:00Z",
                 f'<p><img src="https://qr.rossjrw.com/?color.dark=0d1117&url={qr_url}" height="100"></p> '
                 f":rocket: View preview at <br> {qr_url} <br> Built to branch [`gh-pages`](https://github.com/o/r/tree/gh-pages)")
    probed = []
    pd.check(REPO, N, fake(flows=[BUILD], runs=[run()], comments=[qr]), lambda u: probed.append(u) or 200)
    check("a rossjrw comment's QR-code image URL is not probed as the preview (ai-config#6639)",
          probed == [qr_url])

    mcsg = {".github/workflows/check-student-copy.yml": texts[".github/workflows/check-student-copy.yml"]}
    priv = comment("2026-12-09T23:12:00Z",
                   ":rocket: View preview at https://ideal-disco.pages.github.io/pr-preview/pr-275/ "
                   "Built to branch [`gh-pages`](https://github.com/o/r/tree/gh-pages)")
    login = lambda url: pd.PAGES_AUTH  # noqa: E731
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv]), login)
    check("mcsg: a private site whose Pages deploy succeeded is deployed",
          r.status == "deployed" and "private site" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_runs=[dict(PAGES_OK[0], status="in_progress", conclusion=None)]), login)
    check("a Pages deployment still running is not deployed", r.status == "missing" and "running" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_runs=[]), ok200)
    check("no Pages deployment since the preview commit is not deployed, even with a 200 URL",
          r.status == "missing" and "has started" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_runs=[], repo_pages=False), login)
    check("ai-config#6961: a repo with Pages off is exempt, since no Pages deployment can ever start",
          r.status == "exempt" and "no Pages site" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_runs=[], repo_pages=None), login)
    check("ai-config#6961: an unreadable repo read keeps the missing-deployment gate closed",
          r.status == "missing" and "has started" in r.detail)

    blocked = lambda url: pd.PROXY_BLOCKED  # noqa: E731
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv]), blocked)
    check("ai-config#7011: a proxy-refused URL whose Pages deploy succeeded is deployed",
          r.status == "deployed" and "proxy" in r.detail and "request access" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_runs=[dict(PAGES_OK[0], status="in_progress", conclusion=None)]), blocked)
    check("ai-config#7011: a proxy-refused URL with its Pages deploy still running is not deployed",
          r.status == "missing" and "running" in r.detail)

    def tunnel_refused(*args, **kwargs):
        raise OSError("<urlopen error Tunnel connection failed: 403 Forbidden>")
    real_opener = pd.urllib.request.build_opener
    pd.urllib.request.build_opener = lambda *a: type("O", (), {"open": staticmethod(tunnel_refused)})()
    try:
        check("http_status: a proxy tunnel refusal is PROXY_BLOCKED, not an error",
              pd.http_status("https://x.github.io/") == pd.PROXY_BLOCKED)
        raised = False
        pd.urllib.request.build_opener = lambda *a: type(
            "O", (), {"open": staticmethod(lambda *x, **k: (_ for _ in ()).throw(OSError("timed out")))})()
        try:
            pd.http_status("https://x.github.io/")
        except pd.PreviewError:
            raised = True
        check("http_status: any other fetch failure still raises", raised)

        def site_forbids(*a, **k):
            raise pd.urllib.error.HTTPError("https://x.github.io/", 403, "Forbidden", {}, None)
        pd.urllib.request.build_opener = lambda *a: type("O", (), {"open": staticmethod(site_forbids)})()
        check("http_status: the site's own 403 stays an HTTP status, not PROXY_BLOCKED",
              pd.http_status("https://x.github.io/") == 403)
    finally:
        pd.urllib.request.build_opener = real_opener

    def unreadable(path):
        raise pd.PreviewError("gh: HTTP 502")
    check("has_pages: an unreadable repo read counts as Pages on, so the gate stays closed",
          pd.has_pages(REPO, unreadable) is True)
    check("has_pages: only an explicit has_pages false counts as Pages off",
          [pd.has_pages(REPO, lambda p, v=v: v) for v in ({}, {"has_pages": None}, [], {"has_pages": False})]
          == [True, True, True, False])
    other = [dict(PAGES_OK[0], head_sha="c0ffee1")]
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_runs=other), login)
    check("another push's Pages run that lacks the preview commit does not count",
          r.status == "missing" and "or later has started" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_runs=other, compare={"c0ffee1": "ahead"}), login)
    check("a later Pages run whose commit contains the preview commit counts", r.status == "deployed")
    seen = []
    several = [dict(PAGES_OK[0], head_sha=s, created_at=f"2026-12-09T23:{m:02d}:00Z")
               for s, m in (("01dc0de", 5), ("c0ffee1", 20), ("01dc0d2", 12))]
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_runs=several, compare={"c0ffee1": "ahead"}, seen=seen), login)
    check("the newest Pages run is compared first (ai-config#6622)",
          r.status == "deployed"
          and [p.rsplit("...", 1)[1] for p in seen if "/compare/" in p] == ["c0ffee1"])
    r = pd.check(REPO, N, fake(runs=[run()], comments=[fresh], pages_commits=[
        {"sha": "a", "commit": {"committer": {"date": "2026-12-09T22:00:00Z"}}}]), ok200)
    check("a public rebuild that wrote no new commit falls back to the URL", r.status == "deployed")
    check("a pull_request trigger in a comment does not make a push-only workflow count",
          not pd._pr_triggered("on:\n  push:\n# pull_request\njobs: {}\n"))
    check("a list trigger with pull_request counts", pd._pr_triggered("on: [push, pull_request]\n"))
    wr = {".github/workflows/docs.yaml": "on:\n  workflow_run:\n    workflows: [Docs build]\njobs:\n"
          "  d:\n    steps:\n      - uses: rossjrw/pr-preview-action@v1\n"}
    r = pd.check(REPO, N, fake(flows=[caller], contents=wr), ok200)
    check("a workflow_run deploy with no detected build blocks, not exempt",
          r.status == "missing")
    check("owner and action names match in any case",
          bool(pd.CONTENT_RX.search("      - uses: RossJRW/pr-preview-action@v1\n")))
    old = [{"sha": "a", "commit": {"committer": {"date": "2026-12-09T22:00:00Z"}}}]
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_commits=old), login)
    check("a preview commit older than the head build is not deployed", r.status == "missing")
    # ai-config#6627: a rebuild whose output did not change writes no commit.
    stamp = "2026-12-10T05:44:33.1583285Z "
    noop = f"{stamp}  deployment_action: deploy\n{stamp}  action_version: v1.8.2\n{stamp}  deployment_status: skipped\n"
    done = noop.replace("skipped", "success")
    old_ok = [dict(PAGES_OK[0], head_sha="a")]
    job = [{"id": 7, "conclusion": "success"}]
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_commits=old, pages_runs=old_ok, jobs=job), login,
                 fetch_text=lambda path: noop)
    check("a no-change rebuild whose earlier preview commit Pages published is deployed",
          r.status == "deployed" and "changed nothing" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_commits=old, pages_runs=old_ok, jobs=job), login,
                 fetch_text=lambda path: done)
    check("a rebuild that deployed but wrote no newer commit is not deployed", r.status == "missing")
    # ai-config#7054: gha's preview-deploy.yml says so in its own words.
    held = "gh-pages already holds this pr-preview/pr-{}; nothing to push."
    for label, log, want in (
            ("gha's own no-change line counts", f"{stamp}{held.format(N)}\n", "deployed"),
            ("gha's no-change line for another PR does not count", f"{stamp}{held.format(N + '1')}\n", "missing"),
            ("the source of gha's no-change line, echoed in the log, does not count",
             f'{stamp}  echo "{held.format(N)}"\n', "missing")):
        r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                                   pages_commits=old, pages_runs=old_ok, jobs=job), login,
                     fetch_text=lambda path, log=log: log)
        check(f"ai-config#7054: {label}", r.status == want)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_commits=old, pages_runs=[], jobs=job), login,
                 fetch_text=lambda path: noop)
    check("a no-change rebuild whose earlier preview commit Pages never published is not deployed",
          r.status == "missing")
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_commits=old, pages_runs=old_ok,
                               jobs=[{"id": 7, "conclusion": "failure"}]), login,
                 fetch_text=lambda path: noop)
    check("a no-change log from a failed job does not count", r.status == "missing")
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_commits=old, pages_runs=old_ok, jobs=job), lambda url: pd.PROXY_BLOCKED,
                 fetch_text=lambda path: noop)
    check("ai-config#7011: a proxy-refused no-change rebuild whose earlier preview commit Pages published "
          "is deployed", r.status == "deployed" and "changed nothing" in r.detail and "proxy" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_commits=old, pages_runs=[], jobs=job), lambda url: pd.PROXY_BLOCKED,
                 fetch_text=lambda path: noop)
    check("ai-config#7011: a proxy-refused no-change rebuild that Pages never published says how to restore "
          "the probe", r.status == "missing" and "request access" in r.detail)
    # ai-config#7954: a workflow that leaves its comment alone after a no-change rebuild (rmb#31).
    stale = dict(priv, updated_at="2026-12-09T22:01:00Z")
    gone = comment("2026-12-09T22:01:00Z", "[PR Preview Action] Preview removed because the pull request was closed.")
    for label, probe, log, marks, commits, pages, want in (
            ("on a public site is deployed", ok200, noop, [stale], old, old_ok, "deployed"),
            ("on a private site is deployed", login, noop, [stale], old, old_ok, "deployed"),
            ("behind a proxy is deployed", lambda url: pd.PROXY_BLOCKED, noop, [stale], old, old_ok, "deployed"),
            ("whose log says it published is not deployed", ok200, done, [stale], old, old_ok, "missing"),
            ("that Pages never published is not deployed", ok200, noop, [stale], old, [], "missing"),
            ("with no preview commit is not deployed", ok200, noop, [stale], [], old_ok, "missing"),
            ("with no earlier comment is not deployed", ok200, noop, [], old, old_ok, "missing"),
            ("whose preview was removed is not deployed", ok200, noop, [gone], old, old_ok, "missing"),
            ("whose URL answers 404 is not deployed", lambda url: 404, noop, [stale], old, old_ok, "missing")):
        r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=marks,
                                   pages_commits=commits, pages_runs=pages, jobs=job), probe,
                     fetch_text=lambda path, log=log: log)
        check(f"ai-config#7954: a no-change rebuild with an old comment {label}", r.status == want)
    newer = [{"sha": "a", "commit": {"committer": {"date": "2026-12-09T23:05:00Z"}}}]
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[stale],
                               pages_commits=newer, pages_runs=old_ok, jobs=job), ok200,
                 fetch_text=lambda path: noop)
    check("ai-config#7954: a preview that another run wrote after this no-change build started is not deployed",
          r.status == "missing" and "another run" in r.detail)
    r = pd.check(REPO, N, fake(runs=[run()], comments=[comment("2026-12-09T22:01:00Z")],
                               pages_commits=old, pages_runs=old_ok, jobs=job), ok200,
                 fetch_text=lambda path: noop)
    check("ai-config#7954: a split build's no-change log does not make an old comment count", r.status == "missing")
    # grt, a template with Pages off: its guard logs a warning, the build
    # succeeds and no preview comment ever comes (grt#21, 2026-12-10).
    off = f"{stamp}##[warning]GitHub Pages is not enabled for this repository, so nothing was published.\n"
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[],
                               jobs=job), login, fetch_text=lambda path: off)
    check("a build that logged Pages is not enabled is exempt",
          r.status == "exempt" and "no Pages site" in r.detail)
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[],
                               jobs=[{"id": 7, "conclusion": "failure"}]), login,
                 fetch_text=lambda path: off)
    check("a Pages-off warning from a failed job does not exempt", r.status == "missing")
    echoed = f"{stamp}  echo \"::warning::GitHub Pages is not enabled for this repository\"\n"
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[],
                               jobs=job), login, fetch_text=lambda path: echoed)
    check("the guard's own source echoed in a log does not exempt", r.status == "missing")
    seen = []
    r = pd.check(REPO, N, fake(flows=[csc], contents=mcsg, runs=[run(workflow_id=5)], comments=[priv],
                               pages_commits=None, seen=seen), login)
    check("a private site with no preview commit to check is not deployed",
          r.status == "missing" and "private Pages site" in r.detail)
    check("the preview branch is read from the comment",
          any("commits?sha=gh-pages&path=pr-preview/pr-275" in p for p in seen))
    r = pd.check(REPO, N, fake(runs=[run()], comments=[fresh], pages_commits=None), ok200)
    check("a public site with no preview commit to check falls back to the URL", r.status == "deployed")

    # ai-config#6633: sparta's "Website Preview Equation Check" is named like
    # a preview but runs on workflow_run, so it is never the build.
    eq = {"id": 10, "name": "Website Preview Equation Check", "path": ".github/workflows/website-preview-equations.yml",
          "state": "active"}
    bld = dict(BUILD, name="Website Preview", path=".github/workflows/website-preview.yml")
    dep = dict(DEPLOY, name="Website Preview Deploy", path=".github/workflows/website-preview-deploy.yml")
    sp = {
        ".github/workflows/website-preview.yml":
            "on:\n  pull_request:\n    paths:\n      - 'site/**'\n",
        ".github/workflows/website-preview-deploy.yml":
            "on:\n  workflow_run:\n    workflows: [Website Preview]\n",
        ".github/workflows/website-preview-equations.yml":
            "on:\n  workflow_run:\n    workflows: [Website Preview]\n",
    }
    found = pd.preview_workflows([bld, dep, eq], REPO, fake(contents=sp), HEAD)
    check("a named workflow_run-only workflow is deploy_only, a named pull_request one is not",
          [w.get("deploy_only", False) for w in found] == [False, True, True])
    r = pd.check(REPO, N, fake(flows=[bld, dep, eq], contents=sp, files=["README.md"]), ok200)
    check("a PR whose files the build's paths filter skips is exempt despite a named workflow_run check",
          r.status == "exempt")
    r = pd.check(REPO, N, fake(flows=[bld, dep, eq], contents=sp, files=["site/a.qmd"]), ok200)
    check("a PR the build's filter selects, with no run yet, is still missing", r.status == "missing")

    check("glob: ** crosses directories", pd.path_selected("a/b/c.qmd", ["**"], None))
    check("glob: a later negation excludes", not pd.path_selected(".github/x.yml", ["**", "!.github/**"], None))
    check("glob: a re-include after a negation wins",
          pd.path_selected(".github/workflows/preview.yml",
                           ["**", "!.github/**", ".github/workflows/preview.yml"], None))
    check("glob: * does not cross /", not pd.path_selected("a/b.md", ["*.md"], None))
    check("glob: paths-ignore excludes a match", not pd.path_selected("a.md", None, ["*.md"]))

    # gh 2.102 refuses a coloured job log unless given --allow-escape-sequences;
    # older gh rejects the flag, so gh_text adds it only on that refusal (mcsg#178).
    calls = []

    class Proc:
        def __init__(self, code, out=b"", err=b""):
            self.returncode, self.stdout, self.stderr = code, out, err

    def refusing_gh(argv, capture_output=True):
        calls.append(argv)
        if pd.ESCAPE_REFUSAL in argv:
            return Proc(0, out=b"\x1b[36mdeployment_status: skipped\x1b[0m\n")
        return Proc(1, err=b"the response contains terminal escape sequences; pass "
                           b"--allow-escape-sequences to output it anyway")

    def plain_gh(argv, capture_output=True):
        calls.append(argv)
        return Proc(0, out=b"log text\n")

    real_run = subprocess.run
    try:
        subprocess.run = refusing_gh
        text = pd.gh_text("repos/o/r/actions/jobs/9/logs")
        retried = list(calls)
        calls.clear()
        subprocess.run = plain_gh
        plain = pd.gh_text("repos/o/r/actions/jobs/9/logs")
    finally:
        subprocess.run = real_run
    check("gh_text retries with --allow-escape-sequences when gh refuses a coloured log",
          "deployment_status: skipped" in text and len(retried) == 2
          and retried[1] == ["gh", "api", pd.ESCAPE_REFUSAL, "repos/o/r/actions/jobs/9/logs"])
    check("gh_text passes no extra flag when gh does not refuse (older gh rejects it)",
          plain == "log text\n" and calls == [["gh", "api", "repos/o/r/actions/jobs/9/logs"]])

    # gha#2401 (2026-12-10): gha's preview.yml is a reusable workflow that
    # only workflow_call starts, so it never runs on a PR head and owes none.
    reusable = {".github/workflows/preview.yml": "on:\n  workflow_call:\n    inputs: {}\njobs: {}\n"}
    r = pd.check(REPO, N, fake(flows=[BUILD], contents=reusable), ok200)
    check("a workflow_call-only preview workflow owes no run, so the PR is exempt",
          r.status == "exempt" and "runs on a pull request" in r.detail)
    both = dict(reusable)
    both[".github/workflows/preview-pr.yml"] = "on:\n  pull_request:\njobs: {}\n"
    pr_build = {"id": 6, "name": "Preview PR", "path": ".github/workflows/preview-pr.yml", "state": "active"}
    r = pd.check(REPO, N, fake(flows=[BUILD, pr_build], contents=both), ok200)
    check("a pull_request preview build beside a reusable one still blocks with no run",
          r.status == "missing" and "no preview build run" in r.detail)
    pages = []

    def paged(path):
        if path.startswith(f"repos/{REPO}/actions/workflows?"):
            page = int(path.rsplit("page=", 1)[1])
            pages.append(page)
            filler = [dict(OTHER, id=100 + i) for i in range(100)]
            return {"workflows": filler if page == 1 else [BUILD]}
        return fake(runs=[run()], comments=[fresh])(path)
    r = pd.check(REPO, N, paged, ok200)
    check("the workflow listing reads past its first page of 100",
          pages == [1, 2] and r.status == "deployed")

    many = [dict(OTHER, id=100 + i) for i in range(193)] + [BUILD]
    asked = []

    def whole(path):
        if path.startswith(f"repos/{REPO}/actions/workflows?"):
            asked.append(path)
            return {"workflows": many} if path.endswith("page=1") else []
        return fake(runs=[run()], comments=[fresh])(path)
    r = pd.check(REPO, N, whole, ok200)
    check("a fetcher that returns every workflow on page 1 is not asked for page 2",
          len(asked) == 1 and r.status == "deployed")

    # pds#733 (2026-12-28): a label at creation starts two builds in one second.
    built, stopped = run(), dict(run(), id=run()["id"] + 1, conclusion="cancelled")
    for order in ([built, stopped], [stopped, built]):
        r = pd.check(REPO, N, fake(runs=order, comments=[fresh]), ok200)
        check("a build cancelled in the same second as one that succeeded does not count",
              r.status == "deployed")
    later = dict(stopped, created_at="2099-01-01T00:00:00Z")
    r = pd.check(REPO, N, fake(runs=[built, later], comments=[fresh]), ok200)
    check("a build cancelled after the one that succeeded still blocks",
          r.status == "missing" and "ended cancelled" in r.detail)

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

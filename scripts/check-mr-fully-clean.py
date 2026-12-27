#!/usr/bin/env python3
"""Verify the GitLab equivalent of the fully-clean merge gate.

The instrument checks the current MR head, every pipeline on that SHA,
current-head automated verdicts, unresolved diff notes, and base currency.
It accepts a pre-fetched JSON payload so remote sessions can gather through
their GitLab connector while this script remains the single verdict authority.

Exit codes match ``check-pr-fully-clean.py``: 0 is fully clean, 1 is a real
not-clean verdict, and 2 is an unusable invocation or incomplete payload.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

USAGE_EXIT = 2
HERE = Path(__file__).resolve().parent


def _load_pr_checker():
    path = HERE / "check-pr-fully-clean.py"
    spec = importlib.util.spec_from_file_location("check_pr_fully_clean", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_PR = _load_pr_checker()


def die(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(USAGE_EXIT)


def _run_glab(args: list[str]) -> object:
    try:
        result = subprocess.run(
            ["glab", "api", *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except FileNotFoundError:
        die("glab is required unless --from-json supplies a payload")
    except subprocess.CalledProcessError as exc:
        die(f"glab api failed: {exc.stderr.strip() or exc.stdout.strip()}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        die(f"glab returned invalid JSON: {exc}")


def _pages(path: str, query: list[str] | None = None) -> list[dict]:
    """Read every page without relying on glab's concatenated JSON output."""
    base = list(query or [])
    result: list[dict] = []
    page = 1
    while True:
        separator = "&" if "?" in path else "?"
        page_path = f"{path}{separator}per_page=100&page={page}"
        value = _run_glab([page_path, *base])
        if not isinstance(value, list):
            die(f"GitLab endpoint did not return a list: {path}")
        result.extend(value)
        if len(value) < 100:
            return result
        page += 1


def _payload_value(payload: dict, key: str, expected: type):
    value = payload.get(key)
    if not isinstance(value, expected):
        die(f"payload key {key!r} is missing or has the wrong type")
    return value


def _head_is_named(body: str, sha: str, position: dict | None) -> bool:
    short = sha[:8]
    return sha in body or short in body or (position or {}).get("head_sha") == sha


def _is_clean(body: str, author: str) -> bool:
    return _PR.classify_verdict(body, "", author) == "clean"


def _identity(body: str, author: str) -> str:
    # GitLab review jobs post under project-access-token logins, which
    # `_is_bot_author` does not know, so no marker is limited to bots here.
    return _PR._reviewer_identity(body, author, bot_only_agents=frozenset())


def _mr_author(mr: dict) -> str:
    author = mr.get("author") or {}
    if isinstance(author, dict):
        known = author.get("username") or author.get("name")
        if known:
            return str(known).strip()
    elif isinstance(author, str) and author:
        return author.strip()
    return ""


def _is_mr_author(name: str, mr_author: str) -> bool:
    if not name or not mr_author:
        return False
    return name.strip().lower() == mr_author.strip().lower()


def _note_time(note: dict) -> str:
    return str(note.get("created_at") or "")


def _note_author(note: dict) -> str:
    author = note.get("author") or {}
    known = author.get("username") or author.get("name")
    if known:
        return str(known)
    note_id = note.get("id")
    suffix = str(note_id) if note_id is not None else str(id(note))
    return f"unknown-note-author-{suffix}"


def _own_pipeline(encoded: str, pipelines: list[dict]) -> dict | None:
    """Read the jobs of the running pipeline this script is a job of, or None.

    A reviewer job that runs this script finds its own pipeline still running,
    and that can never change while the job runs (ai-config#4524). `jobs`
    holds the pipeline's jobs and its trigger jobs (bridges), whose
    downstream pipelines can fail too, or None when they can't be read.
    """
    pipeline_id = os.environ.get("CI_PIPELINE_ID", "")
    job_id = os.environ.get("CI_JOB_ID", "")
    if (os.environ.get("GITLAB_CI") != "true"
            or not (pipeline_id.isdigit() and job_id.isdigit())
            or not any(str(p.get("id")) == pipeline_id and p.get("status") == "running"
                       for p in pipelines)):
        return None
    base = f"projects/{encoded}/pipelines/{pipeline_id}"
    try:
        jobs = _pages(f"{base}/jobs") + _pages(f"{base}/bridges")
    except SystemExit:  # die() has printed why; the pipeline then stays blocking
        jobs = None
    return {"pipeline_id": pipeline_id, "job_id": job_id, "jobs": jobs}


def _own_job_confirmed(own: dict | None) -> bool:
    """True when this script's own job is in its pipeline's list, and running."""
    return own is not None and any(
        str(job.get("id")) == own["job_id"] and job.get("status") == "running"
        for job in own["jobs"] or [])


def _own_pipeline_blockers(own: dict) -> list[str]:
    """Say what in this script's own running pipeline still blocks.

    Only this job is left out. A sibling passes when it succeeded or was
    skipped, or when it failed or waits for a person and `allow_failure` is
    set, which is what GitLab itself counts toward a `success` pipeline.
    """
    head = f"Pipeline {own['pipeline_id']} (the one running this script)"
    if own["jobs"] is None:
        return [f"{head} is running, and its jobs could not be read."]
    if not _own_job_confirmed(own):
        return [f"{head} is running, and its jobs do not include this one "
                f"(job {own['job_id']}) as running."]
    blockers = []
    for job in own["jobs"]:
        status = str(job.get("status") or "unknown")
        if (str(job.get("id")) == own["job_id"] or status in ("success", "skipped")
                or (status in ("failed", "manual") and job.get("allow_failure") is True)):
            continue
        blockers.append(f"{head}: job {job.get('name', '?')} ({job.get('id', '?')}) is {status}.")
    return blockers


def _own_job_note(own: dict | None) -> str:
    """The note for a reviewer job, matching check-pr-fully-clean.py's."""
    if not _own_job_confirmed(own):
        return ""
    return (
        f"NOTE: this script is running inside a CI job on this MR's head (pipeline "
        f"{own['pipeline_id']}, job {own['job_id']}). If this job is a reviewer, a missing "
        "clean verdict on this head, or a standing not-clean verdict from its own earlier "
        "round, describes the MR before this job's output: render a fresh verdict on the "
        "diff rather than copying those items into it. A human's change request and another "
        "reviewer's verdict still stand (ai-config#4524)."
    )


def _check_pipelines(pipelines: list[dict], sha: str, own: dict | None = None) -> list[str]:
    if not pipelines:
        return [f"No GitLab pipelines found for HEAD SHA {sha[:8]}."]
    matching = [pipeline for pipeline in pipelines if pipeline.get("sha") in (None, sha)]
    if not matching:
        return [f"No GitLab pipelines found for HEAD SHA {sha[:8]}."]
    issues = []
    allowed = {"success", "skipped"}
    for pipeline in matching:
        status = str(pipeline.get("status") or "unknown")
        if pipeline.get("sha") not in (None, sha):
            continue
        if own is not None and str(pipeline.get("id")) == own["pipeline_id"]:
            issues.extend(_own_pipeline_blockers(own))
        elif status not in allowed:
            issues.append(
                f"Pipeline {pipeline.get('id', '?')} for HEAD {sha[:8]} is {status}."
            )
    return issues


def _check_notes(
    notes: list[dict],
    discussions: list[dict],
    sha: str,
    quorum: int,
    mr_author: str = "",
) -> list[str]:
    issues: list[str] = []
    current_clean: set[str] = set()
    latest: dict[str, tuple[str, str]] = {}

    for note in notes:
        if note.get("system") is True:
            continue
        body = str(note.get("body") or "")
        author = _note_author(note)
        identity = _identity(body, author)

        # Exclude the MR author's own notes from reviewer identities.
        # If an agent posted under the MR author's login with a recognized review
        # marker, identity will be the agent (Claude, Codex, etc.) rather than
        # the MR author. Unmarked notes from the MR author are never reviewers.
        if _is_mr_author(identity, mr_author):
            continue
        if _is_mr_author(author, mr_author) and not _PR.has_review_body_marker(body):
            continue

        verdict = _PR.classify_verdict(body, "", author)
        if verdict in ("clean", "not-clean"):
            prior = latest.get(identity)
            stamp = _note_time(note)
            if prior is None or stamp >= prior[1]:
                latest[identity] = (verdict, stamp)
        if verdict == "clean" and _head_is_named(body, sha, note.get("position")):
            current_clean.add(identity)

    unresolved = []
    seen_note_ids = set()
    for note in notes:
        if note.get("resolvable") and not note.get("resolved"):
            raw_note_id = note.get("id")
            note_id = str(raw_note_id) if raw_note_id is not None else "unknown"
            if raw_note_id is not None and note_id in seen_note_ids:
                continue
            if raw_note_id is not None:
                seen_note_ids.add(note_id)
            body = str(note.get("body") or "")
            author = _note_author(note)
            # GitLab marks an automated clean summary as resolvable too.
            # An unresolved clean verdict is not an actionable finding; an
            # unresolved note with no clean verdict remains blocking.
            if not _is_clean(body, author):
                unresolved.append(note_id)
    for discussion in discussions:
        for note in discussion.get("notes") or []:
            if note.get("resolvable") and not note.get("resolved"):
                raw_note_id = note.get("id")
                note_id = str(raw_note_id) if raw_note_id is not None else "unknown"
                if raw_note_id is not None and note_id in seen_note_ids:
                    continue
                if raw_note_id is not None:
                    seen_note_ids.add(note_id)
                body = str(note.get("body") or "")
                author = _note_author(note)
                if not _is_clean(body, author):
                    unresolved.append(note_id)
    if unresolved:
        issues.append("Unresolved GitLab diff note(s): " + ", ".join(unresolved) + ".")

    standing = [identity for identity, (verdict, _) in latest.items() if verdict != "clean"]
    if standing:
        issues.append("Standing reviewer verdict(s) are not clean: " + ", ".join(sorted(standing)) + ".")
    if len(current_clean) < quorum:
        issues.append(
            f"Clean current-head quorum not met: expected {quorum}, found {len(current_clean)}."
        )
    return issues


def _check_currency(payload: dict, sha: str) -> list[str]:
    if "base_ancestor" not in payload:
        die("payload key 'base_ancestor' is required; currency must fail closed")
    if payload["base_ancestor"] is not True:
        return ["Target branch tip is not an ancestor of the MR head."]
    return []


def _live_payload(project: str, iid: str) -> dict:
    encoded = quote(project, safe="")
    mr = _run_glab([f"projects/{encoded}/merge_requests/{iid}"])
    if not isinstance(mr, dict):
        die("GitLab merge request response is not an object")
    sha = mr.get("sha")
    if not isinstance(sha, str) or not sha:
        die("GitLab merge request has no current head SHA")
    pipelines = _pages(f"projects/{encoded}/pipelines?sha={quote(sha, safe='')}")
    notes = _pages(f"projects/{encoded}/merge_requests/{iid}/notes")
    discussions = _pages(f"projects/{encoded}/merge_requests/{iid}/discussions")
    return {"project": project, "iid": iid, "mr": mr, "pipelines": pipelines,
            "notes": notes, "discussions": discussions,
            "own_pipeline": _own_pipeline(encoded, pipelines)}


def _local_base_ancestor(target_branch: str, sha: str) -> bool:
    """Prove target currency from a local checkout, failing closed if absent."""
    refs = [f"origin/{target_branch}", f"refs/remotes/origin/{target_branch}"]
    for ref in refs:
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", ref, sha],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return True
        if result.returncode == 1:
            return False
    die(
        f"cannot prove that target branch {target_branch!r} is an ancestor of {sha[:8]}; "
        "fetch the target branch or pass a gathered payload"
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="check-mr-fully-clean.py")
    parser.add_argument("iid", help="GitLab merge request IID")
    parser.add_argument("--project", "-p", required=True, help="GitLab project ID or URL-encoded path")
    parser.add_argument("--quorum", type=int, default=1)
    parser.add_argument("--from-json", default="", metavar="FILE")
    parser.add_argument(
        "--base-ancestor", choices=("yes", "no"),
        help="Override the local currency result from merge-base",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.quorum < 0:
        die("quorum must be >= 0")
    if args.from_json:
        try:
            payload = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            die(f"--from-json payload is unusable: {exc}")
    else:
        payload = _live_payload(args.project, args.iid)

    mr = _payload_value(payload, "mr", dict)
    sha = mr.get("sha")
    if not isinstance(sha, str) or not sha:
        die("payload mr.sha is required")
    if str(mr.get("iid")) != str(args.iid):
        die("payload MR IID does not match the requested IID")
    if mr.get("state") != "opened":
        return _report(1, f"MR is not open (state={mr.get('state')!r}).")
    if mr.get("draft"):
        return _report(1, "MR is still a draft.")
    if mr.get("has_conflicts") is True:
        return _report(1, "MR has merge conflicts.")
    if mr.get("detailed_merge_status") in {"conflict", "broken_status", "not_open"}:
        return _report(1, f"MR detailed merge status is {mr['detailed_merge_status']}.")

    if not args.from_json:
        if args.base_ancestor is None:
            target = mr.get("target_branch")
            if not isinstance(target, str) or not target:
                die("GitLab merge request has no target branch for the currency check")
            payload["base_ancestor"] = _local_base_ancestor(target, sha)
        else:
            payload["base_ancestor"] = args.base_ancestor == "yes"

    # A gathered payload was read outside the CI job, so it has no own pipeline.
    own = None if args.from_json else payload.get("own_pipeline")
    issues = []
    issues.extend(_check_pipelines(_payload_value(payload, "pipelines", list), sha, own))
    note_issues = _check_notes(
        _payload_value(payload, "notes", list),
        _payload_value(payload, "discussions", list),
        sha,
        args.quorum,
        mr_author=_mr_author(mr),
    )
    issues.extend(note_issues)
    issues.extend(_check_currency(payload, sha))

    # A live caller must re-read the head after all checks. Payload callers
    # must provide the same proof explicitly rather than pretending a stale
    # read is current.
    if args.from_json:
        if payload.get("head_rechecked") is not True:
            issues.append("MR head was not re-read after the clean checks.")
        if payload.get("head_rechecked_sha") not in (None, sha):
            issues.append("MR head changed during the clean checks.")
    else:
        final_mr = _run_glab([f"projects/{quote(args.project, safe='')}/merge_requests/{args.iid}"])
        if not isinstance(final_mr, dict) or final_mr.get("sha") != sha:
            issues.append("MR head changed during the clean checks.")

    if issues:
        print(f"MR !{args.iid} is NOT fully clean on HEAD {sha[:8]}:")
        for issue in issues:
            print(f"  - {issue}")
        if note_issues and (note := _own_job_note(own)):
            print(f"  {note}")
        return 1
    print(f"MR !{args.iid} is FULLY CLEAN on HEAD {sha[:8]}.")
    print(f"Pinned merge SHA: {sha}")
    return 0


def _report(code: int, message: str) -> int:
    print(message)
    return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:  # fail closed as payload/forge data, not verdict
        die(f"instrument failed closed: {type(exc).__name__}: {exc}")

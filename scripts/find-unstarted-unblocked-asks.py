#!/usr/bin/env python3
"""List issues Ezra asked for whose blockers have all closed but no PR has started.

Ezra, 2026-12-02: after lds#3523 waited on lds#3507, the coordinator asked
"Want me to start it now?" once lds#3507 merged, and he replied "why haven't
you already?". shared/workflow/freezes-allow-filing.md ("Start the filed work
when its blocker clears") is the policy. No hook can see from a transcript
that a blocker cleared, so the miss is caught after the fact: this script is
the audit layer (ai-config#6333), run by the `status` skill and on demand.

For each open issue (not PR) in each repository named, the script decides:

  asked     -- the issue body says Ezra asked for it: "Ezra asked",
               "Ezra requested", "Ezra wants", "Ezra said yes", "Ezra
               approved", or "requested by Ezra" (--asked-rx overrides the
               pattern). An agent files issues under Ezra's own login, so
               the author is no evidence either way.
  blockers  -- the issues GitHub's dependencies API lists as blocking it,
               plus each PR or issue its body names after "blocked by",
               "waits on", "waiting on", "depends on", "after" or "once"
               (the dependencies API rejects a PR as a blocker, so a PR
               blocker lives in the body).
  cleared   -- it has at least one blocker and every blocker is closed.
  started   -- an open or merged PR cross-references it in its timeline.

and reports each issue that is asked, cleared and not started. A blocker it
cannot read is reported as unreadable, never treated as closed.

A finding is a lead, never proof that the work is missing: work can land
without naming its issue. lds#2313 was reported on the first run, though its
#dat-synthetic-data div was already on main from a PR that never named it
(2026-12-02). So for each such issue the script also searches the repository's
PRs and commits for the issue number. It reports the issue as "verify", with
the hits, when any turn up, and as "unstarted" when none do; either way, check
main for the work before starting it.

    python3 scripts/find-unstarted-unblocked-asks.py -R Morrison-Lab/lds
    python3 scripts/find-unstarted-unblocked-asks.py -R Morrison-Lab/lds -R Morrison-Lab/mlg --json

Exits 1 when it finds such an issue, 2 on a fetch or usage error, and 0 when
it examined every open issue and found none. Every run prints how many issues
it examined, so a zero is not a run that read nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

DEFAULT_ASKED_RX = (
    r"\bEzra\b[^.\n]{0,40}?\b(asked|requested|wants|said yes|approved)\b"
    r"|\brequested by Ezra\b"
)
BLOCKER_PHRASE_RX = re.compile(
    r"\b(blocked by|waits? (?:on|for)|waiting (?:on|for)|depends on|after|once)\s+"
    r"((?:\[[^\]]*\]\([^)]*\)|[\w./-]*#\d+|https://github\.com/\S+)"
    r"(?:\s*(?:,|and|or)\s*(?:\[[^\]]*\]\([^)]*\)|[\w./-]*#\d+|https://github\.com/\S+))*)",
    re.I,
)
VERDICT_TEXT = {
    "unstarted": "blocker cleared, no PR or commit names it",
    "verify": "blocker cleared, no linked PR, but PRs or commits mention it",
    "unreadable": "a blocker is unreadable",
}
REF_RX = re.compile(
    r"github\.com/([\w.-]+)/([\w.-]+)/(?:pull|issues)/(\d+)"
    r"|(?:\b([\w.-]+)/)?([\w.-]+)?#(\d+)\b"
)


def body_blocker_refs(body, owner, repo):
    """{(owner, repo, number)} the body names after a blocker phrase."""
    refs = set()
    for phrase in BLOCKER_PHRASE_RX.finditer(body or ""):
        for m in REF_RX.finditer(phrase.group(2)):
            if m.group(3):
                refs.add((m.group(1), m.group(2), int(m.group(3))))
                continue
            ref_owner = m.group(4) or owner
            ref_repo = m.group(5) or repo
            refs.add((ref_owner, ref_repo, int(m.group(6))))
    return refs


def is_asked(body, asked_rx):
    return bool(re.search(asked_rx, body or "", re.I))


def classify(issue, blocker_states, linked_pr_states, asked_rx=DEFAULT_ASKED_RX):
    """'unstarted', 'started', 'blocked', 'unreadable', 'no-blocker' or 'not-asked'.

    blocker_states   -- {ref: 'open' | 'closed' | None}; None is unreadable
    linked_pr_states -- states of PRs cross-referencing the issue:
                        'open', 'merged' or 'closed'
    """
    if not is_asked(issue.get("body"), asked_rx):
        return "not-asked"
    if not blocker_states:
        return "no-blocker"
    if any(state is None for state in blocker_states.values()):
        return "unreadable"
    if any(state != "closed" for state in blocker_states.values()):
        return "blocked"
    if any(state in ("open", "merged") for state in linked_pr_states):
        return "started"
    return "unstarted"


def gh_json(path):
    """GET a GitHub REST path, or raise RuntimeError with gh's message."""
    proc = subprocess.run(
        ["gh", "api", path], capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gh api {path}: {proc.stderr.strip() or proc.returncode}")
    return json.loads(proc.stdout)


def open_issues(owner, repo):
    """Every open issue (not PR), paged explicitly; --paginate can stop early."""
    out, page = [], 1
    while True:
        batch = gh_json(f"repos/{owner}/{repo}/issues?state=open&per_page=100&page={page}")
        out += [i for i in batch if "pull_request" not in i]
        if len(batch) < 100:
            return out
        page += 1


def ref_state(owner, repo, number):
    """'open' or 'closed' for an issue or PR, or None when it cannot be read."""
    try:
        return gh_json(f"repos/{owner}/{repo}/issues/{number}").get("state")
    except RuntimeError:
        return None


def blockers_of(issue, owner, repo):
    refs = body_blocker_refs(issue.get("body"), owner, repo)
    summary = issue.get("issue_dependencies_summary") or {}
    if summary.get("total_blocked_by"):
        for b in gh_json(f"repos/{owner}/{repo}/issues/{issue['number']}/dependencies/blocked_by"):
            refs.add((owner, repo, b["number"]) if "repository" not in b
                     else (*b["repository"]["full_name"].split("/"), b["number"]))
    refs.discard((owner, repo, issue["number"]))
    return {ref: ref_state(*ref) for ref in refs}


def linked_pr_states(owner, repo, number):
    states, page = [], 1
    while True:
        events = gh_json(f"repos/{owner}/{repo}/issues/{number}/timeline?per_page=100&page={page}")
        for e in events:
            src = (e.get("source") or {}).get("issue") or {}
            if e.get("event") != "cross-referenced" or "pull_request" not in src:
                continue
            merged = (src.get("pull_request") or {}).get("merged_at")
            states.append("merged" if merged else src.get("state"))
        if len(events) < 100:
            return states
        page += 1


def search_items(kind, query):
    """Items from a GitHub search, or [] when the search fails."""
    try:
        proc = subprocess.run(
            ["gh", "api", "-X", "GET", f"search/{kind}", "-f", f"q={query}",
             "-f", "per_page=20"],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return []
    if proc.returncode != 0:
        return []
    return json.loads(proc.stdout).get("items", [])


def traces(owner, repo, number):
    """PRs and commits in the repository whose text mentions the issue number.

    A hit means the work may already exist without the issue's timeline
    showing it, as lds#2313's did. Search is full text, so a hit can also be
    an unrelated use of the number: it is a reason to verify, not a verdict.
    """
    found = []
    for item in search_items("issues", f"repo:{owner}/{repo} is:pr {number}"):
        if item.get("number") == number:
            continue
        found.append(f"PR #{item['number']} ({item.get('state')}): {item.get('title')}")
    for item in search_items("commits", f"repo:{owner}/{repo} {number}"):
        sha = (item.get("sha") or "")[:8]
        subject = ((item.get("commit") or {}).get("message") or "").splitlines()[:1]
        found.append(f"commit {sha}: {subject[0] if subject else ''}")
    return found


def scan(full_repo, asked_rx):
    owner, repo = full_repo.split("/", 1)
    findings, examined = [], 0
    for issue in open_issues(owner, repo):
        examined += 1
        if not is_asked(issue.get("body"), asked_rx):
            continue
        blockers = blockers_of(issue, owner, repo)
        prs = linked_pr_states(owner, repo, issue["number"]) if blockers else []
        verdict = classify(issue, blockers, prs, asked_rx)
        hits = []
        if verdict == "unstarted":
            hits = traces(owner, repo, issue["number"])
            if hits:
                verdict = "verify"
        if verdict in ("unstarted", "verify", "unreadable"):
            findings.append({
                "repo": full_repo,
                "number": issue["number"],
                "title": issue.get("title"),
                "url": issue.get("html_url"),
                "verdict": verdict,
                "blockers": [f"{o}/{r}#{n}: {s or 'unreadable'}"
                             for (o, r, n), s in sorted(blockers.items())],
                "traces": hits,
            })
    return findings, examined


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("-R", "--repo", action="append", required=True,
                        help="owner/repo to scan; repeat for more")
    parser.add_argument("--asked-rx", default=DEFAULT_ASKED_RX,
                        help="regex an issue body must match to count as asked for")
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    args = parser.parse_args(argv)
    findings, examined = [], 0
    for full_repo in args.repo:
        if "/" not in full_repo:
            parser.error(f"--repo wants owner/repo, got {full_repo!r}")
        try:
            found, n = scan(full_repo, args.asked_rx)
        except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        findings += found
        examined += n
    if args.json:
        print(json.dumps({"examined": examined, "findings": findings}, indent=2))
    else:
        for f in findings:
            what = VERDICT_TEXT[f["verdict"]]
            print(f"{f['repo']}#{f['number']}: {what}: {f['title']} ({f['url']})")
            for b in f["blockers"]:
                print(f"    blocker {b}")
            for t in f["traces"]:
                print(f"    mentioned by {t}")
        print(f"examined {examined} open issue(s) in {len(args.repo)} repo(s); "
              f"{len(findings)} asked-for issue(s) to check")
        if findings:
            print("Each is a lead: check main for the work before starting it, "
                  "since work can land without naming its issue.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())

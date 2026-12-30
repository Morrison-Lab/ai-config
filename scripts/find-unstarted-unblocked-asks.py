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
               pattern), in a match holding no negation ("Ezra never
               asked"), and the body holds none of the phrases that mark a
               plan that starts no work ("nothing here starts work", "don't
               execute the plan"; --hold-rx replaces the pattern). An
               agent files issues under Ezra's own login, so the author is
               no evidence either way.
  blockers  -- the issues GitHub's dependencies API lists as blocking it,
               plus each PR or issue its body names after "blocked by",
               "waits on", "waiting on" or "depends on", after "after" or
               "once" when a verb such as "merges" follows the ref, or in
               a list under a "Depends on" heading (the dependencies API
               rejects a PR as a blocker, so a PR blocker lives in the body).
  cleared   -- it has at least one blocker, every blocker is closed, and
               no blocker PR closed without merging.
  started   -- a PR in its own repository cross-references it and is open,
               or merged after the last blocker closed. An open PR counts
               even when a blocker PR was abandoned and replaced. A PR merged earlier
               only mentions it: the blocker PR, or the PR it was filed
               after (lds#3455).

and reports each issue that is asked, cleared and not started. A blocker it
cannot read is reported as unreadable, and a blocker PR closed without
merging as abandoned; neither is treated as cleared.

A finding is a lead, never proof that the work is missing: work can land
without naming its issue. lds#2313 was reported on the first run, though its
#dat-synthetic-data div was already on main from a PR that never named it
(2026-12-02). So for each such issue the script also searches the repository's
PRs and commits for the issue number. It reports the issue as "verify", with
the hits, when any turn up, as "unstarted" when none do, and as "unsearched"
when the search failed, never as unstarted; either way, check main for the
work before starting it.

    python3 scripts/find-unstarted-unblocked-asks.py -R Morrison-Lab/lds
    python3 scripts/find-unstarted-unblocked-asks.py -R Morrison-Lab/lds -R Morrison-Lab/mlg --json

Exits 1 when it lists an issue (an "unsearched" one included, whose mention
search failed), 2 when another GitHub read fails (the issue list, a
dependencies listing or a timeline) or on a usage error, and 0 when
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
# A match whose own text holds a negation ("Ezra never asked") is not an ask.
NEGATION_RX = re.compile(r"\b(never|not|no longer)\b|n't\b", re.I)
# A body that says it starts no work is a plan, not an ask to start
# (lds#2320: "Nothing here starts work: a workstream starts when Ezra says so").
DEFAULT_HOLD_RX = (
    r"\bnothing here starts work\b|\bdon'?t execute the plans?\b"
    r"|\bdo not execute the plans?\b"
)
_REF = r"(?:\[[^\]]*\]\([^)]*\)|[\w./-]*#\d+|https://github\.com/\S+)"
_REFS = rf"({_REF}(?:\s*(?:,|and|or)\s*{_REF})*)"
BLOCKER_PHRASE_RX = re.compile(
    # "Blocked by #3507", "Blocked by: #3507" and "**Blocked by** #3507".
    rf"\b(?:blocked by|waits? (?:on|for)|waiting (?:on|for)|depends on)[\s*_:]+{_REFS}"
    # "after" and "once" name a blocker only before a verb saying it has yet
    # to land: "after #3507 merges". "Filed after #6324 merged" and "after
    # #2825 it holds" are narrative.
    rf"|\b(?:after|once)\s+{_REFS}\s+(?:merges|lands|closes|ships|goes in"
    r"|is (?:merged|closed|done|in)|has (?:merged|landed|closed))\b",
    re.I,
)
# A "## Depends on" (or "Blocked by", "Waits on") heading followed by a list.
BLOCKER_HEADING_RX = re.compile(
    # Not "## Dependencies", which also heads lists of software packages.
    r"^#{1,6}\s*(?:blocked by|waits? on|waiting on|depends on)\s*:?\s*$"
    r"((?:\n[ \t]*(?:$|[-*+]\s.*|\d+\.\s.*))*)",
    re.I | re.M,
)
MD_LINK_RX = re.compile(r"\[[^\]]*\]\(([^)]*)\)")
VERDICT_TEXT = {
    "unstarted": "blocker cleared, no PR or commit in this repository names it",
    "verify": "blocker cleared, no linked PR, but PRs or commits mention it",
    "unsearched": "blocker cleared, no linked PR, and the search for mentions failed",
    "unreadable": "a blocker is unreadable",
    "abandoned": "a blocker PR was closed without merging",
}
REF_RX = re.compile(
    r"github\.com/([\w.-]+)/([\w.-]+)/(?:pull|issues)/(\d+)"
    r"|(?:\b([\w.-]+)/)?([\w.-]+)?#(\d+)\b"
)


def body_blocker_refs(body, owner, repo):
    """{(owner, repo, number)} the body names after a blocker phrase."""
    refs = set()
    spans = [p.group(1) or p.group(2) for p in BLOCKER_PHRASE_RX.finditer(body or "")]
    spans += [h.group(1) for h in BLOCKER_HEADING_RX.finditer(body or "")]
    for span in spans:
        # A link's URL names the repository; its "#N" label would add a
        # second, wrong-repository ref.
        span = MD_LINK_RX.sub(lambda link: f" {link.group(1)} ", span)
        for m in REF_RX.finditer(span):
            if m.group(3):
                refs.add((m.group(1), m.group(2), int(m.group(3))))
                continue
            ref_owner = m.group(4) or owner
            ref_repo = m.group(5) or repo
            refs.add((ref_owner, ref_repo, int(m.group(6))))
    return refs


def is_asked(body, asked_rx, hold_rx=DEFAULT_HOLD_RX):
    """True when the body says Ezra asked for the work and does not hold it."""
    body = body or ""
    if hold_rx and re.search(hold_rx, body, re.I):
        return False
    return any(not NEGATION_RX.search(m.group(0))
               for m in re.finditer(asked_rx, body, re.I))


def classify(issue, blocker_states, linked_prs, asked_rx=DEFAULT_ASKED_RX,
             hold_rx=DEFAULT_HOLD_RX):
    """'unstarted', 'started', 'blocked', 'unreadable', 'abandoned',
    'no-blocker' or 'not-asked'.

    blocker_states -- {ref: state}; state is None when unreadable, else a
                      dict {'state': 'open' | 'closed', 'merged': bool | None,
                      'closed_at': iso str | None}; 'merged' is None for an issue
    linked_prs     -- PRs in the issue's own repository that cross-reference
                      it: dicts {'state': 'open' | 'closed', 'merged_at': iso
                      str | None}
    """
    if not is_asked(issue.get("body"), asked_rx, hold_rx):
        return "not-asked"
    if not blocker_states:
        return "no-blocker"
    states = list(blocker_states.values())
    if any(s is None for s in states):
        return "unreadable"
    if any(s["state"] != "closed" for s in states):
        return "blocked"
    # An open PR for the issue means its work started, even when a blocker PR
    # was closed unmerged and replaced.
    if any(pr["state"] == "open" for pr in linked_prs):
        return "started"
    if any(s["merged"] is False for s in states):
        return "abandoned"
    # A PR started the work only if it is open, or merged after the last
    # blocker closed. A PR merged earlier only mentions the issue: the blocker
    # PR itself, or the PR the issue was filed as a follow-up to (lds#3455).
    cleared_at = max((s["closed_at"] or "") for s in states)
    if any(pr["state"] == "open" or (pr["merged_at"] or "") > cleared_at
           for pr in linked_prs):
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
    """{'state', 'merged', 'closed_at'} for an issue or PR, or None when it
    cannot be read. 'merged' is None for an issue."""
    try:
        item = gh_json(f"repos/{owner}/{repo}/issues/{number}")
    except RuntimeError:
        return None
    pr = item.get("pull_request")
    return {
        "state": item.get("state"),
        "merged": None if pr is None else bool(pr.get("merged_at")),
        "closed_at": item.get("closed_at"),
    }


def _repo_of(item, owner, repo):
    """(owner, repo) of an issue object, from repository_url or repository."""
    url = item.get("repository_url") or ""
    m = re.search(r"/repos/([\w.-]+)/([\w.-]+)$", url)
    if m:
        return m.group(1), m.group(2)
    full = (item.get("repository") or {}).get("full_name") or ""
    if "/" in full:
        return tuple(full.split("/", 1))
    return owner, repo


def blockers_of(issue, owner, repo):
    refs = body_blocker_refs(issue.get("body"), owner, repo)
    summary = issue.get("issue_dependencies_summary") or {}
    if summary.get("total_blocked_by"):
        page = 1
        while True:
            batch = gh_json(f"repos/{owner}/{repo}/issues/{issue['number']}"
                            f"/dependencies/blocked_by?per_page=100&page={page}")
            for b in batch:
                refs.add((*_repo_of(b, owner, repo), b["number"]))
            if len(batch) < 100:
                break
            page += 1
    refs.discard((owner, repo, issue["number"]))
    return {ref: ref_state(*ref) for ref in refs}


def linked_prs(owner, repo, number):
    """PRs in the issue's own repository that cross-reference it.

    A PR in another repository that names the issue (a fixture, a note) is no
    sign the work started: ai-config#6360 cross-references lds#3523 only
    because its tests name it.
    """
    prs, page = [], 1
    while True:
        events = gh_json(f"repos/{owner}/{repo}/issues/{number}/timeline?per_page=100&page={page}")
        for e in events:
            src = (e.get("source") or {}).get("issue") or {}
            if e.get("event") != "cross-referenced" or "pull_request" not in src:
                continue
            if _repo_of(src, owner, repo) != (owner, repo):
                continue
            prs.append({"state": src.get("state"),
                        "merged_at": (src.get("pull_request") or {}).get("merged_at")})
        if len(events) < 100:
            return prs
        page += 1


def search_items(kind, query):
    """Items from a GitHub search; raises RuntimeError when the search fails,
    so a failed search is never read as "nothing mentions it"."""
    try:
        proc = subprocess.run(
            ["gh", "api", "-X", "GET", f"search/{kind}", "-f", f"q={query}",
             "-f", "per_page=20"],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"search/{kind} {query!r} timed out") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"search/{kind} {query!r}: {proc.stderr.strip() or proc.returncode}")
    return json.loads(proc.stdout).get("items", [])


def traces(owner, repo, number):
    """PRs and commits in the repository whose text mentions the issue number.

    A hit means the work may already exist without the issue's timeline
    showing it, as lds#2313's did. Search is full text, so a hit can also be
    an unrelated use of the number: it is a reason to verify, not a verdict.
    Raises RuntimeError when a search fails.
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


def _blocker_text(state):
    if state is None:
        return "unreadable"
    if state["merged"] is False and state["state"] == "closed":
        return "closed without merging"
    return state["state"]


def scan(full_repo, asked_rx, hold_rx=DEFAULT_HOLD_RX):
    owner, repo = full_repo.split("/", 1)
    findings, examined = [], 0
    for issue in open_issues(owner, repo):
        examined += 1
        if not is_asked(issue.get("body"), asked_rx, hold_rx):
            continue
        # Ezra asked only for the filing (shared/workflow/start-or-file.md).
        if any(label["name"] == "file-only" for label in issue.get("labels", [])):
            continue
        blockers = blockers_of(issue, owner, repo)
        prs = linked_prs(owner, repo, issue["number"]) if blockers else []
        verdict = classify(issue, blockers, prs, asked_rx, hold_rx)
        hits = []
        if verdict == "unstarted":
            try:
                hits = traces(owner, repo, issue["number"])
            except RuntimeError as exc:
                verdict, hits = "unsearched", [f"search failed: {exc}"]
            else:
                if hits:
                    verdict = "verify"
        if verdict in ("unstarted", "verify", "unsearched", "unreadable", "abandoned"):
            findings.append({
                "repo": full_repo,
                "number": issue["number"],
                "title": issue.get("title"),
                "url": issue.get("html_url"),
                "verdict": verdict,
                "blockers": [f"{o}/{r}#{n}: {_blocker_text(s)}"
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
    parser.add_argument("--hold-rx", default=DEFAULT_HOLD_RX,
                        help="regex that marks a body as a plan that starts no work; "
                             "an empty string turns it off")
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    args = parser.parse_args(argv)
    findings, examined = [], 0
    for full_repo in args.repo:
        if "/" not in full_repo:
            parser.error(f"--repo wants owner/repo, got {full_repo!r}")
        try:
            found, n = scan(full_repo, args.asked_rx, args.hold_rx)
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

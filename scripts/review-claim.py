#!/usr/bin/env python3
"""Claim a review of a pull request's head, so that no session merges under it.

Usage:
    python3 scripts/review-claim.py start <N> -R <owner>/<repo> --by "GLM 5.3 via OpenCode"
    python3 scripts/review-claim.py done <N> -R <owner>/<repo> --id <claim id>

`start` posts a comment with a claim marker for the current head and prints the
claim's id and its done marker. Put the done marker on a line of its own in the
review comment, or run `done` when the review ends with no comment.
scripts/check-pr-fully-clean.py holds while a claim on the head is unfinished
(ai-config#4850; the rules are in scripts/lib/review_claims.py).
"""
import argparse
import json
import os
import re
import secrets
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))
from review_claims import CLAIM_TTL, Comment, claim_ids, claim_marker, done_marker  # noqa: E402


def disclosure():
    """The footer that says an agent posted this; AGENT_NAME names another agent."""
    agent = os.environ.get("AGENT_NAME") or "Claude Code"
    return f"_Posted by {agent} (AI agent) --- not written by a human._"


def gh_api(path, payload=None):
    """Parsed JSON of one `gh api` call, a POST when it has a payload; exits on failure."""
    argv = ["gh", "api", path] + ([] if payload is None else ["--input", "-"])
    done = subprocess.run(argv, input=None if payload is None else json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    if done.returncode != 0:
        sys.exit(f"review-claim: gh api {path} failed: {(done.stderr or done.stdout).strip()}")
    return json.loads(done.stdout)


def posted_claim_ids(comments):
    """The ids claimed on a pull request, read one page of comments at a time."""
    ids, page = [], 1
    while True:
        batch = gh_api(f"{comments}?per_page=100&page={page}")
        ids += claim_ids([Comment("", c["body"] or "", "", "") for c in batch])
        if len(batch) < 100:
            return ids
        page += 1


def start_body(claim_id, head, reviewer):
    """The comment that claims a review of `head`."""
    hours = int(CLAIM_TTL.total_seconds() // 3600)
    return (f"{claim_marker(claim_id, head)}\n"
            f"A review of `{head[:8]}` by {reviewer} is running.\n"
            f"Its result will be posted here, and the merge checker waits for it for up to {hours} hours.\n\n"
            f"{disclosure()}\n")


def done_body(claim_id):
    """The comment that ends a claim whose review posted no comment of its own."""
    return (f"{done_marker(claim_id)}\n"
            f"The review claimed as `{claim_id}` has ended, and nothing waits for it now.\n\n"
            f"{disclosure()}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("action", choices=("start", "done"))
    parser.add_argument("number", type=int)
    parser.add_argument("-R", "--repo", required=True)
    parser.add_argument("--by", help="start: the reviewer, such as 'GLM 5.3 via OpenCode'")
    parser.add_argument("--id", help="done: the id that start printed")
    args = parser.parse_args(argv)
    comments = f"repos/{args.repo}/issues/{args.number}/comments"
    if args.action == "done":
        if not re.fullmatch(r"[0-9a-f]{8}", args.id or ""):
            parser.error("done needs --id, the 8-character id that start printed")
        if args.id not in posted_claim_ids(comments):
            sys.exit(f"review-claim: no claim {args.id} on {args.repo}#{args.number}, so nothing was posted")
        print(gh_api(comments, {"body": done_body(args.id)})["html_url"])
        return 0
    if not (args.by or "").strip():
        parser.error("start needs --by, the reviewer's name")
    head = gh_api(f"repos/{args.repo}/pulls/{args.number}")["head"]["sha"]
    claim_id = secrets.token_hex(4)
    print(gh_api(comments, {"body": start_body(claim_id, head, args.by.strip())})["html_url"])
    print(f"head: {head}\nid: {claim_id}\nput this line in the review comment: {done_marker(claim_id)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

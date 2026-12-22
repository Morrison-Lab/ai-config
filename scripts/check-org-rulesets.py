#!/usr/bin/env python3
"""Fail when a lab repository's default branch has no active ruleset.

`hooks/require-ruleset-on-repo-create.py` stops an agent session from creating
an unprotected repository. This is the backstop for one made any other way: the
GitHub web page, another tool, or a session without the hooks (ai-config#5610).

It checks every repository that is neither archived nor a fork, the same set
`examples/branch-rulesets/apply-all.sh` covers. A repository passes when an
active branch ruleset includes its default branch and does not exclude it.

Names of private repositories are withheld unless `--show-private` is given,
because the scheduled run's log is public. Never pass that flag in a workflow.

Exit status:
  0: every repository examined is protected.
  1: at least one is not.
  2: no verdict, because a read failed or came back short, or because
     `--require-private` was given and the token misses private repositories.

Requires `gh`, signed in.
"""

import argparse
import fnmatch
import json
import subprocess
import sys

QUERY = """
query($org: String!, $endCursor: String) {
  organization(login: $org) {
    repositories(first: 100, after: $endCursor) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        name isPrivate isArchived isFork
        defaultBranchRef { name }
        rulesets(first: 100, includeParents: true) {
          nodes {
            target enforcement
            conditions { refName { include exclude } }
          }
        }
      }
    }
  }
}
"""
FIX = (
    "Fix: examples/branch-rulesets/apply-all.sh --apply <name>, from a computer "
    "signed in with repository admin rights. If that reports the repository as "
    "ok, its ruleset is disabled or covers another branch: correct that ruleset."
)


class AuditError(Exception):
    """The audit could not read what it needs, so it has no verdict."""


def gh_json(args):
    """Runs `gh api` with `args` and returns its parsed output."""
    command = ["gh", "api", *args]
    try:
        result = subprocess.run(
            command, capture_output=True, encoding="utf-8", check=False
        )
    except OSError as exc:
        raise AuditError(f"cannot run gh: {exc}") from exc
    if result.returncode != 0:
        raise AuditError(f"gh api failed: {result.stderr}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AuditError(f"gh api printed no JSON: {exc}") from exc


def fetch_repos(org, api):
    """Returns every repository the token can see.

    Raises:
      AuditError: the response is malformed, empty or shorter than its own
        count, any of which would otherwise read as "nothing unprotected".
    """
    fields = ["-f", f"query={QUERY}", "-f", f"org={org}"]
    pages = api(["graphql", "--paginate", "--slurp", *fields])
    try:
        found = [page["data"]["organization"]["repositories"] for page in pages]
        repos = [node for page in found for node in page["nodes"]]
        total = found[0]["totalCount"]
    except (KeyError, TypeError, IndexError) as exc:
        raise AuditError(f"unexpected GraphQL response ({exc!r})") from exc
    n_read = len(repos)
    if n_read == 0 or n_read != total:
        raise AuditError(f"read {n_read} of {total} repositories")
    return repos


def matches_branch(patterns, branch):
    """Says whether any ruleset ref pattern names the default branch."""
    ref = f"refs/heads/{branch}"
    return any(
        pattern in ("~ALL", "~DEFAULT_BRANCH")
        or fnmatch.fnmatchcase(ref, pattern)
        for pattern in patterns or []
    )


def is_protected(repo):
    """Says whether an active branch ruleset covers the default branch.

    Raises:
      AuditError: the token cannot read the rulesets, which is neither
        protected nor unprotected.
    """
    if repo["rulesets"] is None:
        raise AuditError("a repository's rulesets are unreadable")
    # An empty repository has no default branch yet; `main` is what it gets.
    default_ref = repo["defaultBranchRef"] or {"name": "main"}
    branch = default_ref["name"]
    for ruleset in repo["rulesets"]["nodes"]:
        is_active = ruleset["enforcement"] == "ACTIVE"
        if ruleset["target"] != "BRANCH" or not is_active:
            continue
        conditions = ruleset["conditions"] or {}
        ref_name = conditions.get("refName") or {}
        is_included = matches_branch(ref_name.get("include"), branch)
        is_excluded = matches_branch(ref_name.get("exclude"), branch)
        if is_included and not is_excluded:
            return True
    return False


def check_private_coverage(org, repos, api):
    """Raises AuditError unless the token sees every private repository."""
    n_seen = sum(repo["isPrivate"] for repo in repos)
    org_record = api([f"orgs/{org}"])
    n_private = org_record.get("total_private_repos")
    if n_private is None:
        raise AuditError("this token cannot read the private repository count")
    if n_seen != n_private:
        raise AuditError(
            f"this token sees {n_seen} of {n_private} private repositories"
        )


def build_report(repos, show_private):
    """Returns the exit status and the text to print."""
    in_scope = [
        repo for repo in repos if not (repo["isArchived"] or repo["isFork"])
    ]
    missing = [repo for repo in in_scope if not is_protected(repo)]
    n_scope = len(in_scope)
    n_missing = len(missing)
    n_private = sum(repo["isPrivate"] for repo in in_scope)
    lines = [
        f"Examined {n_scope} repositories "
        f"({n_scope - n_private} public, {n_private} private); "
        f"{n_missing} without an active ruleset on the default branch."
    ]
    if n_missing == 0:
        return 0, lines[0]
    shown = [
        repo["name"] for repo in missing if show_private or not repo["isPrivate"]
    ]
    lines += [f"- {name}" for name in sorted(shown)]
    n_withheld = n_missing - len(shown)
    if n_withheld > 0:
        lines.append(
            f"- {n_withheld} private (names withheld; run this script with "
            "--show-private on your own computer)"
        )
    lines.append(FIX)
    return 1, "\n".join(lines)


def parse_args(argv):
    """Parses the command line."""
    parser = argparse.ArgumentParser(description="Check branch rulesets.")
    parser.add_argument("--org", default="Morrison-Lab")
    parser.add_argument(
        "--require-private",
        action="store_true",
        help="fail unless every private repository is visible",
    )
    parser.add_argument(
        "--show-private",
        action="store_true",
        help="print private repository names (never in a public log)",
    )
    return parser.parse_args(argv)


def main(argv=None, api=gh_json):
    """Runs the check and returns its exit status."""
    args = parse_args(argv)
    try:
        repos = fetch_repos(args.org, api)
        if args.require_private:
            check_private_coverage(args.org, repos, api)
        status, text = build_report(repos, args.show_private)
    except AuditError as exc:
        print(f"check-org-rulesets: no verdict: {exc}", file=sys.stderr)
        return 2
    print(text)
    return status


if __name__ == "__main__":
    exit_status = main()
    sys.exit(exit_status)

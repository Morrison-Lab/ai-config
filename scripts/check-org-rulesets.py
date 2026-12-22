#!/usr/bin/env python3
"""Fail when a lab repository's default branch is not protected.

`hooks/require-ruleset-on-repo-create.py` stops an agent session from creating
an unprotected repository. This is the backstop for one made any other way: the
GitHub web page, another tool, or a session without the hooks (ai-config#5610).

It checks every repository that is neither archived nor a fork, the same set
`examples/branch-rulesets/apply-all.sh` covers. A repository passes when active
branch rulesets on its default branch block both deletion and force-pushes. A
missing pull-request rule does not fail it, because a few repositories go
without one on purpose. Classic branch protection is not read, so a
repository protected only that way is reported and needs a ruleset. Who may
bypass a ruleset is not read either.

The token decides what is examined: one that cannot see private repositories
leaves them out, and the count in the report shows it.

Names of private repositories are withheld unless `--show-private` is given,
because the scheduled run's log is public. GitHub's own error text is withheld
too, since it can name a repository. Never pass that flag in a workflow.

Exit status:
  0: every repository examined is protected.
  1: at least one is not.
  2: no verdict, because a read failed or came back short, or because
     `--require-private` was given and the token misses private repositories
     or does not belong to an organization owner. GitHub tells only an owner
     how many private repositories exist.

Requires `gh`, signed in.
"""

import argparse
import fnmatch
import json
import subprocess
import sys

# GitHub refuses a query that could reach 500,000 nodes, hence the page sizes.
# A list cut short by one can only fail a repository, never pass it.
QUERY = """
query($org: String!, $endCursor: String) {
  organization(login: $org) {
    repositories(first: 100, after: $endCursor) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        name isPrivate isArchived isFork isEmpty
        defaultBranchRef { name }
        rulesets(first: 40, includeParents: true) {
          nodes {
            target enforcement
            conditions { refName { include exclude } }
            rules(first: 100) { nodes { type } }
          }
        }
      }
    }
  }
}
"""
REPO_FIELDS = {"name", "isPrivate", "isArchived", "isFork", "isEmpty"}
REQUIRED_RULES = {"DELETION", "NON_FAST_FORWARD"}
# The workflow's run summary shows this as Markdown, which drops a bare <name>.
FIX = (
    "\nFix: "
    "`examples/branch-rulesets/apply-all.sh --org {org} --apply <name>`, "
    "from a computer signed in with repository admin rights. "
    "If that reports the repository as ok, its ruleset is disabled, "
    "does not cover the default branch or lacks a rule, "
    "so correct that ruleset; "
    "or it covers only tags, so add a branch ruleset."
)


class AuditError(Exception):
    """The audit could not read what it needs, so it has no verdict.

    Attributes:
      detail: text from outside this script; it may name a private repository.
    """

    def __init__(self, message, detail=""):
        super().__init__(message)
        self.detail = detail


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
        message = f"gh api failed with exit status {result.returncode}"
        raise AuditError(message, detail=result.stderr)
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
    if any(repo is None or not REPO_FIELDS <= repo.keys() for repo in repos):
        raise AuditError("a repository is unreadable")
    n_read = len(repos)
    if n_read == 0 or n_read != total:
        raise AuditError(f"read {n_read} of {total} repositories")
    return repos


def matches_ref(pattern, ref):
    """Says whether a ruleset pattern matches a ref, as GitHub reads it.

    GitHub uses Ruby's `File.fnmatch` with `FNM_PATHNAME`: `*` stops at a
    slash, `**/` stands for any number of directories, including none, and a
    final `**` is a plain `*`.
    """
    return matches_parts(pattern.split("/"), ref.split("/"))


def matches_parts(globs, parts):
    """Says whether the segments of a pattern match the segments of a ref."""
    if not globs:
        return not parts
    glob, *later_globs = globs
    if glob == "**" and later_globs:
        n_skips = range(len(parts) + 1)
        return any(matches_parts(later_globs, parts[n:]) for n in n_skips)
    if not parts or not fnmatch.fnmatchcase(parts[0], glob):
        return False
    return matches_parts(later_globs, parts[1:])


def matches_branch(patterns, branch):
    """Says whether any ruleset ref pattern names the default branch."""
    ref = f"refs/heads/{branch}"
    return any(
        pattern in ("~ALL", "~DEFAULT_BRANCH") or matches_ref(pattern, ref)
        for pattern in patterns or []
    )


def rules_on_default_branch(repo):
    """Returns the types of the rules in force on the default branch.

    Raises:
      AuditError: the repository has content but no readable default branch.
    """
    default_ref = repo["defaultBranchRef"]
    if default_ref is None and not repo["isEmpty"]:
        raise AuditError("a repository's default branch is unreadable")
    # An empty repository has no default branch yet; `main` is what it gets.
    branch = default_ref["name"] if default_ref else "main"
    rules_in_force = set()
    for ruleset in repo["rulesets"]["nodes"]:
        is_active = ruleset["enforcement"] == "ACTIVE"
        if ruleset["target"] != "BRANCH" or not is_active:
            continue
        conditions = ruleset["conditions"] or {}
        ref_name = conditions.get("refName") or {}
        is_included = matches_branch(ref_name.get("include"), branch)
        is_excluded = matches_branch(ref_name.get("exclude"), branch)
        if is_included and not is_excluded:
            rules = ruleset["rules"]["nodes"]
            rules_in_force.update(rule["type"] for rule in rules)
    return rules_in_force


def is_protected(repo):
    """Says whether active rulesets protect the default branch.

    Raises:
      AuditError: the default branch or the rulesets are unreadable, which is
        neither protected nor unprotected.
    """
    try:
        rules_in_force = rules_on_default_branch(repo)
    except (KeyError, TypeError) as exc:
        message = f"a repository's rulesets are unreadable ({exc!r})"
        raise AuditError(message) from exc
    return REQUIRED_RULES <= rules_in_force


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


def build_report(org, repos, show_private):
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
        f"{n_missing} with an unprotected default branch."
    ]
    if n_missing == 0:
        return 0, lines[0]
    shown = [
        repo["name"]
        for repo in missing
        if show_private or not repo["isPrivate"]
    ]
    lines += [f"- {name}" for name in sorted(shown)]
    n_withheld = n_missing - len(shown)
    if n_withheld > 0:
        lines.append(
            f"- {n_withheld} private (names withheld; run this script with "
            "--show-private on your own computer)"
        )
    lines.append(FIX.format(org=org))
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
        help="print private names and gh errors (never in a public log)",
    )
    return parser.parse_args(argv)


def main(argv=None, api=gh_json):
    """Runs the check and returns its exit status."""
    args = parse_args(argv)
    try:
        repos = fetch_repos(args.org, api)
        if args.require_private:
            check_private_coverage(args.org, repos, api)
        status, text = build_report(args.org, repos, args.show_private)
    except AuditError as exc:
        print(f"check-org-rulesets: no verdict: {exc}", file=sys.stderr)
        if exc.detail and args.show_private:
            print(exc.detail, file=sys.stderr)
        elif exc.detail:
            print("Error text withheld; see --show-private.", file=sys.stderr)
        return 2
    print(text)
    return status


if __name__ == "__main__":
    exit_status = main()
    sys.exit(exit_status)

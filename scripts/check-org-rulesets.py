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
  2: no verdict, because
     - a read failed or came back short;
     - a ruleset's branch pattern uses syntax GitHub does not support; or
     - `--require-private` was given and the token misses private repositories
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
      detail: text that may name a private repository.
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


def read(record, *path):
    """Returns the value at `path` in GitHub's answer.

    Raises:
      AuditError: a field on the path is missing or null.
    """
    for field in path:
        try:
            record = record[field]
        except (KeyError, TypeError) as exc:
            raise AuditError(f"GitHub's answer has no `{field}`") from exc
        if record is None:
            raise AuditError(f"GitHub's answer has a null `{field}`")
    return record


def fetch_repos(org, api):
    """Returns every repository the token can see.

    Raises:
      AuditError: the response is malformed, empty or shorter than its own
        count, any of which would otherwise read as "nothing unprotected".
    """
    fields = ["-f", f"query={QUERY}", "-f", f"org={org}"]
    pages = api(["graphql", "--paginate", "--slurp", *fields])
    found = [read(page, "data", "organization", "repositories") for page in pages]
    repos = [node for page in found for node in read(page, "nodes")]
    if not repos:
        raise AuditError("no repositories are visible")
    n_read = len(repos)
    total = read(found[0], "totalCount")
    if n_read != total:
        raise AuditError(f"read {n_read} of {total} repositories")
    return repos


def matches_ref(pattern, ref):
    """Says whether a ruleset pattern matches a ref, as GitHub reads it.

    GitHub uses Ruby's `File.fnmatch` with `FNM_PATHNAME`: `*` stops at a
    slash, `**/` stands for any number of directories, including none, and a
    final `**` is a plain `*`. A set such as `[0-9]` works, but GitHub does
    not support `[^0-9]` or a backslash:
    https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository

    Raises:
      AuditError: the pattern uses syntax that GitHub does not support.
    """
    if "[^" in pattern or "\\" in pattern:
        raise AuditError("a branch pattern uses syntax GitHub does not support")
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
        for pattern in patterns
    )


def rules_on_default_branch(repo):
    """Returns the types of the rules in force on the default branch."""
    # An empty repository has no default branch yet; `main` is what it gets.
    is_empty = read(repo, "isEmpty")
    branch = "main" if is_empty else read(repo, "defaultBranchRef", "name")
    rules_in_force = set()
    for ruleset in read(repo, "rulesets", "nodes"):
        is_active = read(ruleset, "enforcement") == "ACTIVE"
        if read(ruleset, "target") != "BRANCH" or not is_active:
            continue
        ref_name = read(ruleset, "conditions", "refName")
        is_included = matches_branch(read(ref_name, "include"), branch)
        is_excluded = matches_branch(read(ref_name, "exclude"), branch)
        if is_included and not is_excluded:
            rules = read(ruleset, "rules", "nodes")
            rules_in_force.update(read(rule, "type") for rule in rules)
    return rules_in_force


def is_protected(repo):
    """Says whether active rulesets protect the default branch.

    Raises:
      AuditError: the default branch or a ruleset is unreadable, which is
        neither protected nor unprotected.
    """
    try:
        rules_in_force = rules_on_default_branch(repo)
    except AuditError as exc:
        name = repo.get("name")
        raise AuditError(str(exc), detail=f"Repository: {name}") from exc
    return REQUIRED_RULES <= rules_in_force


def check_private_coverage(org, repos, api):
    """Raises AuditError unless the token sees every private repository."""
    n_seen = sum(read(repo, "isPrivate") for repo in repos)
    n_private = read(api([f"orgs/{org}"]), "total_private_repos")
    if n_seen != n_private:
        raise AuditError(
            f"this token sees {n_seen} of {n_private} private repositories"
        )


def build_report(org, repos, show_private):
    """Returns the exit status and the text to print."""
    in_scope = [
        repo
        for repo in repos
        if not (read(repo, "isArchived") or read(repo, "isFork"))
    ]
    missing = [repo for repo in in_scope if not is_protected(repo)]
    n_scope = len(in_scope)
    n_missing = len(missing)
    n_private = sum(read(repo, "isPrivate") for repo in in_scope)
    lines = [
        f"Examined {n_scope} repositories "
        f"({n_scope - n_private} public, {n_private} private); "
        f"{n_missing} with an unprotected default branch."
    ]
    if n_missing == 0:
        return 0, lines[0]
    shown = [
        read(repo, "name")
        for repo in missing
        if show_private or not read(repo, "isPrivate")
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
        help="print private names and error details (never in a public log)",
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
            print("Details withheld; see --show-private.", file=sys.stderr)
        return 2
    print(text)
    return status


if __name__ == "__main__":
    exit_status = main()
    sys.exit(exit_status)

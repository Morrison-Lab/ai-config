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
leaves them out, and the count in the report shows it. GitHub lists the
repository list and the branch rules under "Metadata: read":
https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens
The organization's own record, which has the public repository count, needs no
permission: https://docs.github.com/en/rest/orgs/orgs#get-an-organization
GitHub left the private count out of it for an owner's fine-grained token with
only "Metadata: read" (seen 2026-12-23), so the script cannot tell when a few
private repositories are missing. `--min-private` catches a token that sees
none of them, or far fewer than it should.

Names of private repositories are withheld unless `--show-private` is given,
because the scheduled run's log is public. GitHub's own error text is withheld
too, since it can name a repository; only its HTTP status is shown. Never pass
that flag in a workflow.

Exit status:
  0: every repository examined is protected.
  1: at least one is not.
  2: no verdict, because
     - a read failed or came back short; or
     - there are fewer private repositories to examine than `--min-private`.

Requires `gh`, signed in.
"""

import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

REQUIRED_RULES = {"deletion", "non_fast_forward"}
N_WORKERS = 8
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


def gh_json(what, *args):
    """Runs `gh api` with `args` and returns its parsed output.

    `what` says what is read. It reaches a public log, so it must not name a
    repository.
    """
    command = ["gh", "api", *args]
    try:
        result = subprocess.run(
            command, capture_output=True, encoding="utf-8", check=False
        )
    except OSError as exc:
        raise AuditError(f"cannot run gh: {exc}") from exc
    if result.returncode != 0:
        http = re.search(r"\(HTTP \d{3}\)", result.stderr)
        status = http[0] if http else f"(gh exit status {result.returncode})"
        raise AuditError(f"cannot read {what} {status}", detail=result.stderr)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AuditError(f"gh api printed no JSON for {what}: {exc}") from exc


def read_list(api, what, endpoint):
    """Returns every item of a list that GitHub serves in pages.

    Raises:
      AuditError: the answer is not a list of pages, or has none. GitHub serves
        an empty list as one empty page.
    """
    pages = api(what, "--paginate", "--slurp", f"{endpoint}?per_page=100")
    is_paged = isinstance(pages, list) and all(
        isinstance(page, list) for page in pages
    )
    if not (is_paged and pages):
        raise AuditError(f"GitHub's answer for {what} is not a list")
    return [item for page in pages for item in page]


def read(record, field):
    """Returns the value of `field` in GitHub's answer.

    Raises:
      AuditError: the field is missing or null.
    """
    try:
        value = record[field]
    except (KeyError, TypeError) as exc:
        raise AuditError(f"GitHub's answer has no `{field}`") from exc
    if value is None:
        raise AuditError(f"GitHub's answer has a null `{field}`")
    return value


def fetch_repos(org, api):
    """Returns every repository the token can see.

    Raises:
      AuditError: there are none, which would otherwise read as "nothing
        unprotected"; or one is listed twice, as can happen when the list
        changes between pages, and could hide a missing one from the count.
    """
    repos = read_list(api, "the repository list", f"orgs/{org}/repos")
    if not repos:
        raise AuditError("no repositories are visible")
    if len({read(repo, "name") for repo in repos}) != len(repos):
        raise AuditError("the repository list names one twice")
    return repos


def check_public_count(org, repos, api):
    """Checks the list against the organization's own public count.

    Raises:
      AuditError: the two differ.
    """
    organization = api("the organization", f"orgs/{org}")
    n_expected = read(organization, "public_repos")
    n_private = sum(read(repo, "private") for repo in repos)
    n_public = len(repos) - n_private
    if n_public != n_expected:
        raise AuditError(
            f"this token sees {n_public} public repositories, "
            f"but GitHub counts {n_expected}"
        )


def select_in_scope(repos):
    """Returns the repositories that are neither archived nor forks."""
    return [
        repo
        for repo in repos
        if not (read(repo, "archived") or read(repo, "fork"))
    ]


def check_private_count(in_scope, min_private):
    """Checks that enough private repositories are there to examine.

    Raises:
      AuditError: there are fewer than `min_private`.
    """
    n_private = sum(read(repo, "private") for repo in in_scope)
    if n_private < min_private:
        raise AuditError(
            f"this token gives {n_private} private repositories to examine, "
            f"fewer than --min-private {min_private}"
        )


def rules_on_default_branch(org, repo, api):
    """Returns the types of the rules in force on the default branch.

    GitHub's answer covers active rulesets only, including the organization's.
    """
    name = read(repo, "name")
    default_branch = read(repo, "default_branch")
    branch = quote(default_branch, safe="")
    endpoint = f"repos/{org}/{name}/rules/branches/{branch}"
    rules = read_list(api, "a default branch's rules", endpoint)
    return {read(rule, "type") for rule in rules}


def is_protected(org, repo, api):
    """Says whether active rulesets protect the default branch.

    Raises:
      AuditError: the branch's rules are unreadable, which is neither
        protected nor unprotected.
    """
    try:
        rules_in_force = rules_on_default_branch(org, repo, api)
    except AuditError as exc:
        detail = f"Repository: {repo.get('name')}\n{exc.detail}"
        raise AuditError(str(exc), detail=detail) from exc
    return REQUIRED_RULES <= rules_in_force


def build_report(org, in_scope, api, show_private):
    """Returns the exit status and the text to print."""
    with ThreadPoolExecutor(N_WORKERS) as pool:
        results = pool.map(lambda repo: is_protected(org, repo, api), in_scope)
        missing = [
            repo for repo, passes in zip(in_scope, results) if not passes
        ]
    n_scope = len(in_scope)
    n_missing = len(missing)
    n_private = sum(read(repo, "private") for repo in in_scope)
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
        if show_private or not read(repo, "private")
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
        "--min-private",
        type=int,
        default=0,
        metavar="N",
        help="fail with fewer than N private repositories to examine",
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
        check_public_count(args.org, repos, api)
        in_scope = select_in_scope(repos)
        check_private_count(in_scope, args.min_private)
        status, text = build_report(args.org, in_scope, api, args.show_private)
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

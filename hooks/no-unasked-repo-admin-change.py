#!/usr/bin/env python3
"""PreToolUse guard: refuse deletions that cannot be undone, and access changes, on GitHub and GitLab.

Text an agent reads in an issue, a comment or a web page can ask it to delete
a repository or let someone in (ai-config#5334). Deleting one cannot be
undone (ai-config#5326), and making one public or adding a collaborator
exposes what it holds at once.

DENIES these `gh` and `glab` commands, directly, under a wrapper such as `xargs`, inside
`sh -c`, or inside a backtick or `$(...)` substitution:
- `gh repo delete`, `archive` or `unarchive`, `gh repo edit --visibility ...`,
  `gh repo deploy-key add` or `delete`, `gh issue delete`;
- `gh api` with DELETE on `repos/O/R`; with PATCH on it and a `private`,
  `visibility` or `archived` field; a POST to its `transfer`; and any write
  under its `collaborators`, `invitations` or `keys`, or under an
  organization's `memberships`, `members`, `invitations`,
  `outside_collaborators`, `teams`, `organization-roles`, `security-managers`
  or `personal-access-token-requests`, or under the older `teams/ID`;
- `gh api` with DELETE on `orgs/O`, which deletes its repositories too, and any
  other write to it with a `default_repository_permission` field;
- `gh release delete` or `delete-asset`, and `gh api` with DELETE on
  `repos/O/R/releases/ID` or `releases/assets/ID`: an uploaded asset may have no
  other copy (ai-config#5384);
- `glab repo delete` (or `project`), `glab issue delete`, `glab mr delete` and
  `glab release delete`, and `glab api` with DELETE on `projects/ID`,
  `groups/ID`, or one issue, merge request or release under a project. GitLab
  documents the first as "cannot be undone" (gitlab-org/cli,
  docs/source/repo/delete.md, read 2026-12-25).

`repos/O/R/teams` accepts only GET in GitHub's published route list
(github.com/github/rest-api-description, version 1.1.4, read 2026-12-24). A
team's access to a repository is written at `orgs/O/teams/T/repos/O/R` or
`teams/ID/repos/O/R`, which are refused.

GitHub's REST API has no route that deletes an issue: DELETE exists only on
parts of one, such as its lock (docs.github.com/en/rest/issues/issues, read
2026-12-24). So `gh issue delete` has no `gh api` REST twin to refuse here.
GitHub matches the fixed words of a REST path by case: `gh api Repos/O/R` and
`gh api repos/O/R/Labels` both answer 404 where the lowercase paths answer 200
(run 2026-12-24). So a mixed-case path changes nothing and is not refused.

ALLOWS reads, `--help`, and a `gh` command that starts with
`ALLOW_REPO_ADMIN_CHANGE=1`, for a change the user asked for in their own words,
which the reply must quote. It goes at the start of the command that runs `gh`,
so before a wrapper such as `timeout` or `xargs`. One set on a `sh -c` is
deliberately not followed into the quotes, so that command is refused, which is
the safe error. The refusal names the spelling that works, with the override
inside the quotes.

NOT COVERED, by choice: `glab` access changes; merges, force pushes and branch deletions, which have
their own guards; `gh repo rename`, which GitHub redirects; `curl`; GraphQL; a
body passed with `--input`; an endpoint built in an earlier command or fed to
`xargs` on its input; a command run by `find -exec`, by process substitution,
or from a heredoc; the other shell spellings listed in ai-config#7037, such as
an unquoted `$(...)` inside the `gh` command's own arguments; every write under
`user/`; and every other REST write, which includes some that affect access,
such as Dependabot's and Actions' access to repositories, organization blocks,
Copilot spaces, branch protection and rulesets. It does not test whether the
turn read untrusted text, since the user's own words are needed either way.
Fails open on input it cannot parse.
"""
from __future__ import annotations

import json
import os
import re
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from pr_create import (_command_lines, _gh_api_endpoint, _gh_api_options,
                           _program, _xargs_runs)
    from shellcmd import env_value, simple_commands, strip_env
    from tool_names import is_shell_tool, shell_command
except Exception as _exc:  # broken install: say so, then allow
    print(f"no-unasked-repo-admin-change: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    simple_commands = None

OVERRIDE = "ALLOW_REPO_ADMIN_CHANGE"
WRITES = {"POST", "PUT", "PATCH", "DELETE"}
SUBCOMMANDS = {
    ("repo", "delete"): "deletes a repository",
    ("repo", "archive"): "archives a repository",
    ("repo", "unarchive"): "takes a repository out of its archive",
    ("issue", "delete"): "deletes an issue, which GitHub cannot restore",
    ("release", "delete"): "deletes a release and its assets, which may have no other copy",
    ("release", "delete-asset"): "deletes a release asset, which may have no other copy",
}
RELEASE = re.compile(r"\Areleases/(?:assets/)?[^/]+\Z")
GLAB_NOUNS = {"repo": "a repository", "project": "a repository", "issue": "an issue",
              "mr": "a merge request", "release": "a release"}
# A project's or group's path is one URL-encoded word (`projects/g%2Fp`).
GLAB_PATH = re.compile(r"\A(projects|groups)/[^/]+(?:/(issues|merge_requests|releases)/[^/]+)?\Z")
GLAB_API_NOUNS = {"issues": "an issue", "merge_requests": "a merge request", "releases": "a release",
                  "projects": "a repository", "groups": "a group and its repositories"}
COMMAND_GROUPS = ([["repo", "deploy-key"]]
                  + [[noun] for noun in ("repo", "issue", "release", "project", "mr")])
# `repos/O/R`, then the rest. A leading variable, or the `{}` of `xargs -I {}`,
# may also hold both halves (`repos/$REPO/keys`), so such a path is read both ways.
REPO_ENDPOINTS = (re.compile(r"\Arepos/(?P<owner>[^/]+)/(?P<name>[^/]+)(?:/(?P<rest>.+))?\Z"),
                  re.compile(r"\Arepos/(?P<owner>)(?P<name>\$[^/]+|\{\})(?:/(?P<rest>.+))?\Z"))
# What `DELETE repos/$REPO/X` can name other than a repository called X.
SINGLE_SUBPATHS = {"automated-security-fixes", "interaction-limits", "pages",
                   "private-vulnerability-reporting", "subscription",
                   "vulnerability-alerts"}
API_HOST = re.compile(
    r"\Ahttps?://(?:api\.github\.com(?::\d+)?|[^/]+/api/v3)(?=/)", re.I)
ACCESS_PATHS = {"collaborators", "invitations", "keys"}
ORG_ACCESS = re.compile(
    r"\A(?:teams/|orgs/[^/]+/(?:memberships|members|invitations|outside_collaborators"
    r"|teams|organization-roles|security-managers|personal-access-token-requests)(?:/|\Z))")
ORG = re.compile(r"\Aorgs/[^/]+\Z")
# Options with no value, so a `--help` after one is a request for help.
BOOLEAN_OPTS = {"-y", "--yes", "--confirm", "-w", "--allow-write", "--cleanup-tag", "--with-tag"}
SETTING = re.compile(r"\A(?:private|visibility|archived)=")
# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                       "messages", "no-unasked-repo-admin-change.md")


def _reason(what):
    """The deny text for a command that WHAT describes."""
    try:
        with open(MESSAGE, encoding="utf-8") as handle:
            text = handle.read().strip()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"no-unasked-repo-admin-change: cannot read {MESSAGE} ({exc}); "
              "using the short message", file=sys.stderr)
        text = ("Refused: this {what}. Ask the user first, or put `{override}=1` "
                "before it and quote their words.")
    return text.replace("{what}", what).replace("{override}", OVERRIDE)


def _help_is_on(value):
    """False when VALUE, from `--help=VALUE`, turns help off; "" is a bare flag."""
    return (value or "true").lower() not in ("false", "f", "0")


def _api_change(args):
    """What `gh api ARGS` changes, or None."""
    helps = [value for name, value in _gh_api_options(args) if name in ("-h", "--help")]
    if helps and _help_is_on(helps[-1]):
        return None
    endpoint, method, fields = _gh_api_endpoint(args)
    method = (method or ("POST" if fields else "GET")).upper()
    if not endpoint or method not in WRITES:
        return None
    path = API_HOST.sub("", endpoint).split("?", 1)[0]
    path = re.sub(r"/+", "/", path).strip("/")
    path = re.sub(r"\Arepositories/", "repos/by-id/", path)
    if ORG_ACCESS.match(path):
        return "changes who has access to an organization"
    if ORG.match(path):
        if method == "DELETE":
            return "deletes an organization and its repositories"
        if any(f.startswith("default_repository_permission=") for f in fields):
            return "changes who has access to an organization"
    for pattern in REPO_ENDPOINTS:
        found = pattern.match(path)
        what = found and _repo_change(method, fields, **found.groupdict())
        if what:
            return what
    return None


def _repo_change(method, fields, owner, name, rest):
    """What METHOD on a repository's REST path changes, or None."""
    if rest is None:
        both_halves = owner.startswith("$") or owner == "{}"
        if method == "DELETE" and not (both_halves and name in SINGLE_SUBPATHS):
            return "deletes a repository"
        if method == "PATCH" and any(SETTING.match(f) for f in fields):
            return "changes a repository's visibility or archives it"
        return None
    if rest.split("/", 1)[0] in ACCESS_PATHS:
        return "changes who has access to a repository"
    if method == "DELETE" and RELEASE.match(rest):
        return "deletes a release or one of its assets, which may have no other copy"
    if method == "POST" and rest == "transfer":
        return "transfers a repository to another owner"
    return None


def _command_first(args):
    """ARGS with the subcommand's words first, then every other word in order.

    gh accepts options before and between those words, and there an option it
    does not know takes the next word unless it holds `=` or is a cluster. gh has
    no global option without a value besides help: `gh --debug api user` and
    `gh -- api user` both stop at "unknown command" (gh 2.89.0).
    """
    path, rest, takes_next = [], [], False
    for arg in args:
        if takes_next:
            rest.append(arg)
            takes_next = False
        elif arg.startswith("-"):
            rest.append(arg)
            takes_next = ("=" not in arg and arg not in ("-h", "--help")
                          and (arg.startswith("--") or len(arg) == 2))
        elif not path or path in COMMAND_GROUPS:
            path.append(arg)
        else:
            rest.append(arg)
    return path + rest


def _asks_for_help(args):
    """True when `gh ARGS` only prints help.

    A `--help` right after another option may be that option's value
    (`--description --help`), so it counts only after an option known to take no
    further word. The last one wins, and `--help=false` turns help off. In
    `gh repo edit`, `-h` is `--homepage`.
    """
    names = {"--help"} if args[:2] == ["repo", "edit"] else {"--help", "-h"}
    asked = False
    for before, arg in zip([""] + args, args):
        name, _, value = arg.partition("=")
        if name not in names:
            continue
        if not _help_is_on(value):
            asked = False
        elif (not before.startswith("-") or "=" in before
              or before in BOOLEAN_OPTS | names):
            asked = True
    return asked


def _glab_change(args):
    """What `glab ARGS` deletes for good, or None."""
    args = _command_first(args)
    if _asks_for_help(args):
        return None
    if args[:1] == ["api"]:
        endpoint, method, _fields = _gh_api_endpoint(args[1:])
        found = GLAB_PATH.match((endpoint or "").split("?", 1)[0].strip("/"))
        if (method or "").upper() != "DELETE" or not found:
            return None
        return f"deletes {GLAB_API_NOUNS[found[2] or found[1]]} on GitLab"
    noun = GLAB_NOUNS.get(args[0]) if args else None
    return f"deletes {noun} on GitLab" if noun and args[1:2] in (["delete"], ["del"]) else None


def _change(argv):
    """What the simple command ARGV changes, or None."""
    if env_value(strip_env(argv)[0], OVERRIDE) == "1":
        return None
    under_xargs = []

    def note(inner):
        under_xargs.append(_change(inner))
        return bool(under_xargs[-1])

    # On no hit, go on: `_program` still finds `gh` after an xargs option that the
    # xargs reader does not know.
    if _xargs_runs(argv, note):
        return under_xargs[-1]
    words = _program(argv, "gh")
    if not words:
        glab = _program(argv, "glab")
        return _glab_change(glab[1:]) if glab else None
    args = _command_first(words[1:])
    if args[:1] == ["api"]:
        return _api_change(args[1:])
    if _asks_for_help(args):
        return None
    if args[:2] == ["repo", "edit"]:
        if any(a.split("=", 1)[0] == "--visibility" for a in args):
            return "changes a repository's visibility"
        return None
    if args[:2] == ["repo", "deploy-key"] and args[2:3] in (["add"], ["delete"]):
        return "changes who has access to a repository"
    return SUBCOMMANDS.get(tuple(args[:2]))


def _hit(command):
    """What the first refused command in COMMAND changes, or None."""
    for line in _command_lines(command):
        for argv in simple_commands(line) or []:
            what = _change(argv)
            if what:
                return what
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"no-unasked-repo-admin-change: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    if (simple_commands is None or not isinstance(payload, dict)
            or not is_shell_tool(payload.get("tool_name"))):
        return 0
    what = _hit(shell_command(payload.get("tool_input")))
    if what:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": _reason(what),
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

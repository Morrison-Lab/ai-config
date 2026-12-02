"""Recognize a tool call that opens a pull request, or a shell command that pushes.

Shared by hooks/no-resolve-with-open-pr.py and
hooks/no-open-work-in-resolved-thread.py. Cloud sessions cannot run
`gh pr create` (GraphQL is refused there), so they open PRs with
`gh api repos/<owner>/<repo>/pulls -f title=... -f head=...`; a detector that
knows only `gh pr create` and the MCP tool misses every PR a cloud thread
opens (ai-config#6253 and #6260, 2026-12-01, carried no attribution block
either, so only this detector could have tied them to their thread).

Commands are split into argv lists by `shellcmd.simple_commands`, so a
`gh pr create` or `git push` quoted inside a commit message or written in a
heredoc body is not a command, and a `;` inside a quoted field does not end
one. Wrappers and keywords (`timeout 60`, `env`, `if`, `!`, `{`, `xargs`) are
peeled off before the program word. When the split fails, the PR test falls
back to an unquoted-text regex, since `no-resolve-with-open-pr.py` fails
closed and a missed creation lets a resolve through.
"""
import os
import re

from shellcmd import (
    COMMAND_WRAPPERS,
    ENV_ASSIGNMENT,
    SHELL_KEYWORDS,
    WRAPPER_ARG_WINDOW,
    git_subcommand,
    simple_commands,
)

CREATE_PR_TOOL = re.compile(r"^mcp__github__create_pull_request(?:_with_copilot)?$")
WRAPPERS = COMMAND_WRAPPERS | {"xargs"}
# gh api options that take a value, so their value is not the endpoint.
GH_API_VALUE_OPTS = frozenset({
    "-X", "--method", "-f", "--raw-field", "-F", "--field", "--input",
    "-H", "--header", "-q", "--jq", "-t", "--template", "--hostname",
    "--cache", "-p", "--preview",
})
GH_API_FIELD_OPTS = frozenset({"-f", "--raw-field", "-F", "--field", "--input"})
# repos/<owner>/<repo>/pulls, or repos/$REPO/pulls with one variable for both.
PULLS_ENDPOINT = re.compile(
    r"^/?(?:https://api\.github\.com/)?repos/(?:[^/?\s]+/[^/?\s]+|\$\{?\w+\}?)/pulls/?(?:\?.*)?$"
)
CURL_PULLS_URL = re.compile(r"^https://api\.github\.com/repos/[^/?\s]+/[^/?\s]+/pulls/?(?:\?.*)?$")
# Fallbacks for a command shlex cannot split (an unbalanced quote).
FALLBACK_PR_CREATE = re.compile(r"\bgh\s+pr\s+create\b")
FALLBACK_API_CREATE = re.compile(r"\bgh\s+api\b[^\n]*\brepos/\S+/pulls\b(?!/)[^\n]*\s-[fF]\s")


def _program(argv, name):
    """argv from the `name` program word on, past env, wrappers and keywords; else None."""
    rest, after_wrapper = list(argv), False
    while rest:
        tok = rest[0]
        if ENV_ASSIGNMENT.match(tok):
            rest, after_wrapper = rest[1:], False
            continue
        if os.path.basename(tok) == name:
            return [name] + rest[1:]
        if tok in WRAPPERS:
            rest, after_wrapper = rest[1:], True
            continue
        if tok in SHELL_KEYWORDS:
            rest, after_wrapper = rest[1:], False
            continue
        if after_wrapper:
            window = rest[1:1 + WRAPPER_ARG_WINDOW]
            hit = next((i for i, t in enumerate(window, start=1)
                        if os.path.basename(t) == name), None)
            if hit is not None:
                return [name] + rest[hit + 1:]
        return None
    return None


def _gh_api_creates_pr(args):
    """True when `gh api <args>` POSTs to a repository's pulls endpoint."""
    endpoint, method, has_field, i = None, None, False, 0
    while i < len(args):
        tok = args[i]
        if tok.startswith("--method="):
            method = tok.split("=", 1)[1]
        elif tok.startswith("-X") and len(tok) > 2:
            method = tok[2:]
        elif tok in GH_API_VALUE_OPTS:
            if tok in ("-X", "--method") and i + 1 < len(args):
                method = args[i + 1]
            has_field = has_field or tok in GH_API_FIELD_OPTS
            i += 2
            continue
        elif tok.split("=", 1)[0] in GH_API_FIELD_OPTS and "=" in tok:
            has_field = True
        elif not tok.startswith("-") and endpoint is None:
            endpoint = tok
        i += 1
    if endpoint is None or not PULLS_ENDPOINT.match(endpoint):
        return False
    # gh api sends POST when it has fields and no explicit method.
    return method.upper() == "POST" if method else has_field


def _curl_creates_pr(args):
    """True when `curl <args>` POSTs to api.github.com's pulls endpoint."""
    if not any(CURL_PULLS_URL.match(a) for a in args):
        return False
    for i, tok in enumerate(args):
        if tok in ("-X", "--request") and i + 1 < len(args) and args[i + 1].upper() == "POST":
            return True
        if tok in ("-XPOST", "--request=POST"):
            return True
        if tok in ("-d", "--data", "--data-raw", "--data-binary", "--json") or tok.startswith("--data"):
            return True
    return False


def command_creates_pr(command):
    """True when a shell command opens a PR (gh pr create, gh api POST .../pulls, curl POST)."""
    command = str(command or "")
    cmds = simple_commands(command)
    if cmds is None:
        return bool(FALLBACK_PR_CREATE.search(command) or FALLBACK_API_CREATE.search(command))
    for argv in cmds:
        gh = _program(argv, "gh")
        if gh and gh[1:3] == ["pr", "create"]:
            return True
        if gh and len(gh) > 1 and gh[1] == "api" and _gh_api_creates_pr(gh[2:]):
            return True
        curl = _program(argv, "curl")
        if curl and _curl_creates_pr(curl[1:]):
            return True
    return False


def command_pushes(command):
    """True when a shell command runs `git push` (any global options, wrappers or path)."""
    for argv in simple_commands(str(command or "")) or []:
        sub = git_subcommand(argv)
        if sub and sub[0] == "push":
            return True
    return False


def creates_pr(tool, args):
    """True when the tool call (name, input dict) opens a PR."""
    if CREATE_PR_TOOL.match(str(tool or "")):
        return True
    if tool == "Bash" and isinstance(args, dict):
        return command_creates_pr(args.get("command"))
    return False

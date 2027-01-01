"""Read the issue comments that a shell command posts through `gh api`.

Cloud sessions post a claim with `gh api repos/<owner>/<repo>/issues/<N>/comments`,
since GraphQL, which `gh issue comment` uses, is refused there (ai-config#7949).

Not seen: an issue number held in a variable, and a command that
`shellcmd.simple_commands` cannot split.
"""
import json
import os
import re

from pr_create import REPO_PART, _argvs, _gh_api_options, _program

COMMENTS_ENDPOINT = re.compile(
    r"^/?(?:https://api\.github\.com/)?repos/" + REPO_PART + r"/issues/(?P<number>\d+)/comments/?$")
# The cheap test before a command is split.
HINT = re.compile(r"\bissues/\d+/comments\b")
# The shell fills these in, so the text that the hook sees is not the text posted.
UNREAD = re.compile(r"\$\(|`|\$\{?[A-Za-z_]")


def _file_text(path, cwd):
    """A file's text, or None for stdin, a built path or a file that is not there."""
    if path == "-" or UNREAD.search(path):
        return None
    try:
        with open(os.path.join(cwd, path), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _body(options, cwd):
    """The comment's text, or None when the call does not show it."""
    for name, value in options:
        key, _, text = value.partition("=")
        if name in ("-F", "--field") and key == "body" and text.startswith("@"):
            return _file_text(text[1:], cwd)
        if name in ("-f", "--raw-field", "-F", "--field") and key == "body":
            return None if UNREAD.search(text) else text
        if name == "--input":
            try:
                return json.loads(_file_text(value, cwd) or "")["body"]
            except (ValueError, KeyError, TypeError):
                return None
    return None


def api_comment_posts(command, cwd):
    """[(argv, (owner, repo) or None, number, body or None)] per comment posted.

    The repository is None when the endpoint holds a placeholder or a variable."""
    if not HINT.search(command):
        return []
    found = []
    for argv in _argvs(command, lambda _text: False) or []:
        gh = _program(argv, "gh")
        if not gh or gh[1:2] != ["api"]:
            continue
        options = list(_gh_api_options(gh[2:]))
        endpoint = next((value for name, value in options if name == ""), "")
        method = next((value for name, value in options if name in ("-X", "--method")), None)
        writes = any(name in ("-f", "-F", "--raw-field", "--field", "--input") for name, _ in options)
        match = COMMENTS_ENDPOINT.match(endpoint)
        if not match or (method or ("POST" if writes else "GET")).upper() != "POST":
            continue
        owner = match["owner"]
        target = (owner, match["repo"]) if owner and "{" not in owner + match["repo"] else None
        found.append((argv, target, match["number"], _body(options, cwd)))
    return found

"""Read the issue comments that a shell command posts through `gh api`.

Cloud sessions post a claim with `gh api repos/<owner>/<repo>/issues/<N>/comments`,
since GraphQL, which `gh issue comment` uses, is refused there (ai-config#7949).

Not seen: an issue number held in a variable, and a command that
`shellcmd.simple_commands` cannot split. A body read from stdin or built by the
shell, a heredoc inside `$(cat ...)` included, is seen but not read.
"""
import json
import os
import re

from pr_create import REPO_PART, _argvs, _gh_api_options, _program

COMMENTS_ENDPOINT = re.compile(
    r"^/?(?:https://api\.github\.com/)?repos/" + REPO_PART + r"/issues/(?P<number>\d+)/comments/?$")
# The cheap test before a command is split.
HINT = re.compile(r"\bissues/\d+/comments\b")
# Outside single quotes the shell fills these in, so the text seen is not the text posted.
UNREAD = re.compile(r"\$\(|`|\$\{?[A-Za-z_]")
# The target of `repos/{owner}/{repo}/...`, which gh fills in from the checkout.
HERE = "{owner}/{repo}"
# `simple_commands` turns the blank line of a quoted body into `;;`.
SPACING = re.compile(r"[\s;]+")


def _file_text(path, cwd):
    """A file's text, or None for stdin, a built path or a file that is not there."""
    if path == "-" or UNREAD.search(path):
        return None
    try:
        with open(os.path.join(cwd, path), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _literal(text, command):
    """Whether COMMAND holds TEXT, a `body=` value, in single quotes."""
    seen, text = SPACING.sub("", command), SPACING.sub("", text)
    return f"'{text}'" in seen or f"'body={text}'" in seen


def _target(match):
    """(owner, repo), HERE, or None when a variable names the repository."""
    owner, repo = match["owner"], match["repo"]
    if f"{owner}/{repo}" == HERE:
        return HERE
    return (owner, repo) if owner and not re.search(r"[{$`]", owner + repo) else None


def _body(options, cwd, command):
    """The comment's text, or None when the call does not show it."""
    for name, value in options:
        key, _, text = value.partition("=")
        if name in ("-F", "--field") and key == "body" and text.startswith("@"):
            return _file_text(text[1:], cwd)
        if name in ("-f", "--raw-field", "-F", "--field") and key == "body":
            return None if UNREAD.search(text) and not _literal(text, command) else text
        if name == "--input":
            try:
                return json.loads(_file_text(value, cwd) or "")["body"]
            except (ValueError, KeyError, TypeError):
                return None
    return None


def api_comment_posts(command, cwd):
    """[(argv, target, number, body)] per comment that COMMAND posts.

    The target is (owner, repo), HERE, or None when a variable names it. The
    body is None when the command does not show it.
    """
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
        post = (argv, _target(match), match["number"], _body(options, cwd, command))
        # `$(gh api ...)` is listed twice: with the command around it, and alone.
        if all(post[1:] != other[1:] for other in found):
            found.append(post)
    return found

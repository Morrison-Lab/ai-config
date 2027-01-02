#!/usr/bin/env python3
"""PreToolUse deny: a message links a GitHub record that is not there.

Rule: `shared/writing/link-forge-artifacts.md` ("Post first, then link what the
post returned"), ai-config#5641 and ai-config#3781. On 2026-11-13 one thread
sent a comment and the message linking it in one step at least six times. The
comment had no id yet, so each message carried a placeholder or a guessed id.

It reads every string that a project-chat tool or `send_message` is given,
outside code, and asks GitHub about each link to one of these:

  - an issue or pull request comment (`#issuecomment-ID`);
  - a review (`#pullrequestreview-ID`) or a review comment (`#discussion_rID`,
    or `#rID` in the files view);
  - a workflow run (`/actions/runs/ID`) or a job in it (`/job/ID`).

It denies the message when the link has no number where the id goes
(`#issuecomment-XXXX`), when GitHub has no such record, or when the record
belongs to another issue, pull request or run than the link names, which is how
a guessed id can still open something.

Why it asks GitHub, and not whether the session has read the id, as
`flag-unmeasured-digest.py` does: a project thread keeps no transcript on disk,
and its own record (`scripts/lib/call_ledger.py`) starts afresh each turn, so an
id read an hour ago would look invented.

Deliberate limits:
  - GitHub answers 404 for a private repository that this account cannot read.
    So a 404 counts only when the repository itself can be read.
  - Any other failed read denies nothing, and only the first MAX_LINKS links of a
    message are read. A note names each link that was not checked.
  - A link in a code span or a fence is an example, and nobody can click it.
  - A link to an issue, a pull request, a commit, a GitHub discussion or a
    GitLab page is not checked. Neither is an API address, such as
    `/issues/comments/ID`, which is no page that a reader can open.
"""
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from fences import strip_code  # noqa: E402

MESSAGE = os.path.join(HERE, "messages", "no-dead-record-link.md")
MAX_LINKS = 16
LINK = re.compile(
    r"https?://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/(?:"
    r"(?:issues|pull)/(?P<item>\d+)(?:/[\w/-]*)?(?:\?[^\s#)]*)?"
    r"#(?P<kind>issuecomment-|pullrequestreview-|discussion_r|r(?=\d))(?P<record>\d*)"
    r"|actions/runs/(?P<run>\d*(?:/attempts/\d+)?)(?:/job/(?P<job>\d*))?)")


class Missing(Exception):
    """GitHub answered 404."""


def strings(value):
    """Every string inside a tool's input."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for part in value.values() if isinstance(value, dict) else value:
            yield from strings(part)


def links(tool_input):
    """The record links in the input's text, each once."""
    found = {}
    for text in strings(tool_input):
        for match in LINK.finditer(strip_code(text)):
            found.setdefault(match.group(0), match)
    return list(found.values())


def read(path):
    """The JSON at PATH on the GitHub API. Raises Missing on a 404."""
    out = subprocess.run(["gh", "api", path], capture_output=True,
                         encoding="utf-8", errors="replace", timeout=4)
    if "HTTP 404" in out.stderr:
        raise Missing("GitHub answered 404")
    if out.returncode:
        raise RuntimeError(out.stderr.strip()[:120])
    return json.loads(out.stdout)


def owner_of(link):
    """(what the record belongs to, what the link says it belongs to)."""
    root = f"repos/{link['repo']}"
    if link["job"]:
        job = read(f"{root}/actions/jobs/{link['job']}")
        return f"run {job['run_id']}", f"run {link['run'].split('/')[0]}"
    if link["run"]:
        read(f"{root}/actions/runs/{link['run']}")
        return "", ""
    if link["kind"] == "pullrequestreview-":
        # The path holds the pull request, so a review of another one is a 404.
        read(f"{root}/pulls/{link['item']}/reviews/{link['record']}")
        return "", ""
    if link["kind"] in ("discussion_r", "r"):
        url = read(f"{root}/pulls/comments/{link['record']}")["pull_request_url"]
    else:
        url = read(f"{root}/issues/comments/{link['record']}")["issue_url"]
    return "#" + url.rsplit("/", 1)[1], "#" + link["item"]


def check(link):
    """("dead" or "unread", why) for a link, or None when it is right."""
    if "" in link.group("record", "run", "job"):
        return "dead", "it has no number where the id goes"
    try:
        actual, named = owner_of(link)
        return ("dead", f"it belongs to {actual}, not {named}") if actual != named else None
    except Missing:
        try:
            read(f"repos/{link['repo']}")
        except Exception as exc:  # an unreadable repository also answers 404
            return "unread", f"cannot read {link['repo']}: {exc}"
        return "dead", "GitHub has no such record"
    except Exception as exc:  # an unread record is unknown, not missing
        return "unread", str(exc)


def verdict(payload):
    """The PreToolUse fields to print for PAYLOAD, or None to say nothing."""
    found = links(payload.get("tool_input"))
    if not found:
        return None
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(check, found[:MAX_LINKS]))
    answers += [("unread", f"only the first {MAX_LINKS} links are read")] * (len(found) - MAX_LINKS)
    lines = {"dead": [], "unread": []}
    for link, answer in zip(found, answers):
        if answer:
            lines[answer[0]].append(f"- {link.group(0)}: {answer[1]}")
    if lines["dead"]:
        with open(MESSAGE, encoding="utf-8") as handle:
            text = handle.read().strip()
        return {"permissionDecision": "deny",
                "permissionDecisionReason": text.replace("{links}", "\n".join(lines["dead"]))}
    if lines["unread"]:
        return {"additionalContext": "no-dead-record-link: these links were not checked.\n"
                                     + "\n".join(lines["unread"])}
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        out = verdict(payload) if isinstance(payload, dict) else None
    except Exception as exc:  # fail open: a broken hook must not stop every message
        print(f"no-dead-record-link: not checked ({exc})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

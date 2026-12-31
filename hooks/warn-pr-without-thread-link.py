#!/usr/bin/env python3
"""PreToolUse warn: a project-chat reply links a PR but not the thread that owns it.

ai-config#4565. The user's rule (`shared/writing/link-forge-artifacts.md`,
"Link a PR's project thread too", directive 2026-10-14) is that a message
naming a PR links both the PR and the project thread it belongs to. The
coordinator mentioned a PR in a project-chat post without the thread link
anyway, and the user asked why (2026-10-16). The miss happens at composition
time, so the rule alone did not fire; the condition is decidable at the
moment of sending, from the text of one reply tool call.

Scope: the user-visible reply tools (`mcp__hearthbot__reply`, `post_message`,
`update_message`) and nothing else. Warns, never blocks: a missing link is
cheap to add by resending, and a blocked reply costs the user a turn.

What counts, so the warning stays rare enough to be read:
  - A PR mention is a `github.com/<owner>/<repo>/pull/<N>` URL, in a link or
    bare. A bare `#N` cannot be told from an issue or an ordinal by text
    alone (warn-bare-forge-reference.py covers the unlinked number), so it is
    out of scope here. A schemeless `github.com/...` is not a mention either:
    the rule asks for the PR's full URL, which carries the scheme.
  - A thread link is `(#cmsg_...)`, the in-app form, or a URL carrying
    `thread=cmsg_...`, the form used outside the app.
  - The unit is one paragraph or one list item. Each unit that names a PR
    must hold a thread link of its own, so a bulleted status list of three
    PRs with one link at the bottom still warns for the other two.
  - Fenced code and inline code spans are removed first: a PR URL quoted as
    code is not a mention.
  - In a project thread session (its transcript says "You are a Thread Session")
    the note says never to link the thread itself (ai-config#4843).
  - A PR counts only when the session was told of a thread for it: a wake or a
    tool result in the transcript that names both the PR and a `cmsg_` id. A PR
    that no thread owns, such as one surveyed on GitHub before any thread
    started, gets no warning (ai-config#6907). A message from the user that
    links a PR also carries a `cmsg_` id, so it can still warn for such a PR.
  - With no readable transcript, nothing says which PRs have threads, so every
    unlinked PR is named, and the note says to ignore it for a PR with no thread.

ai-config#4562: the same rule asks for the rendered section that a content PR
changed. So a second note names each pull request of a notes repository
(scripts/lib/notes_repos.py) when the message links no `#section` of that
repository's site. It stays silent once an earlier post of the session linked
one, so status updates are not warned again. It cannot tell a content change
from an infrastructure one, so the note says to ignore it for the second.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from notes_repos import NOTES_REPOS, OLD_NAMES  # noqa: E402

REPLY_TOOL = re.compile(r"(^|__)(reply|post_message|update_message)$")
# A fence runs to its closing fence, or to the end of the text when unclosed.
FENCE = re.compile(
    r"^ {0,3}(```+|~~~+).*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)", re.M | re.S)
# A code span closes on a backtick run of the same length, across lines.
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
PR_URL = re.compile(
    r"https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)\b")
THREAD_LINK = re.compile(r"\(#cmsg_\w+\)|[?&]thread=cmsg_\w+")
# A blank line ends a paragraph; a list marker at the start of a line begins a
# new item. An indented marker is a nested item and stays in its parent's unit,
# so a thread link on a sub-bullet covers the PR named by the bullet above it.
UNIT_BREAK = re.compile(r"\n[ \t]*\n|\n(?=(?:[-*+]|\d+[.)])[ \t])")

# A link into a page of the lab's rendered site: a preview or the published page.
SECTION_LINK = re.compile(r"https?://morrison-lab\.github\.io/([\w.-]+)/[^\s)#]*#[^\s)]", re.I)

SECTION_NOTE = """\
[hook: warn-pr-without-thread-link] This reply names {prs} without linking a \
rendered section. A report of a content change links the section that changed, \
as <preview or published page>.html#<section id> \
(shared/writing/link-forge-artifacts.md, "Link the rendered section of a \
content change too"). Ignore this note for a change with no rendered section."""

THREAD_NOTE = """\
[hook: warn-pr-without-thread-link] This reply names {prs} without a thread \
link. You are posting inside a project thread: never link this thread \
(ai-config#4843). Add a [thread title](#cmsg_...) link only for a PR owned by \
a different thread; for a PR of this thread, ignore this note."""

NOTE = """\
[hook: warn-pr-without-thread-link] This reply names {prs} without \
linking the project thread that owns it. The user's rule: a message that \
names a PR links both the PR and its thread, written \
[thread title](#cmsg_...) in the app (shared/writing/link-forge-artifacts.md, \
"Link a PR's project thread too").
Resend with the thread link beside each PR. Get the thread id from \
list_thread_sessions, project memory, or the PR's attribution block; do not \
type an id from memory. If a listed PR has no thread, ignore this note."""


def without_section(text: str, transcript_path) -> list[str]:
    """The notes-repository PRs in `text` whose site no post links a section of."""
    text = without_code(text)
    prs = list(dict.fromkeys(
        f"{owner_repo}#{number}" for owner_repo, number in PR_URL.findall(text)))
    prs = [pr for pr in prs if site_of(pr) in NOTES_REPOS]
    if not prs:
        return []
    linked = sites_linked(text) | linked_earlier(transcript_path)
    return [pr for pr in prs if site_of(pr) not in linked]


def without_code(text: str) -> str:
    """`text` with its code fences and code spans blanked: a link there is only quoted."""
    return INLINE_CODE.sub(" ", FENCE.sub(" ", text.replace("\r\n", "\n")))


def site_of(pr: str) -> str:
    """`lds` for `Morrison-Lab/lds#7`; empty for another owner's repository."""
    owner, _, rest = pr.partition("/")
    return current_name(rest.split("#")[0]) if owner.lower() == "morrison-lab" else ""


def current_name(repo: str) -> str:
    """A repository's name today: an old link or checkout can still use an earlier one."""
    return OLD_NAMES.get(repo.lower(), repo.lower())


def sites_linked(text: str) -> set[str]:
    """The sites that `text` links a section of."""
    return {current_name(site) for site in SECTION_LINK.findall(text)}


def linked_earlier(transcript_path) -> set[str]:
    """The sites that an earlier post of this session linked a section of."""
    sites: set[str] = set()
    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if SECTION_LINK.search(line):
                    sites |= sites_linked(without_code(posted_text(line)))
    except (OSError, TypeError, ValueError):
        return sites
    return sites


def unlinked_prs(text: str) -> list[str]:
    seen: list[str] = []
    # Fences first (they span blank lines), then split into units, then strip
    # inline code per unit: a code span cannot close in another block, so it
    # must not merge two items into one unit.
    text = FENCE.sub(" ", text.replace("\r\n", "\n"))
    for unit in UNIT_BREAK.split(text):
        unit = INLINE_CODE.sub(" ", unit)
        if THREAD_LINK.search(unit):
            continue
        for match in PR_URL.finditer(unit):
            ref = f"{match.group(1)}#{match.group(2)}"
            if ref not in seen:
                seen.append(ref)
    return seen


def in_thread_session(transcript_path) -> bool:
    """True when the transcript is a project thread's own (ai-config#4843)."""
    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as f:
            return "You are a Thread Session" in f.read(200_000)
    except (OSError, TypeError, ValueError):
        return False


def with_threads(prs: list[str], transcript_path) -> list[str]:
    """The PRs that some wake or tool result names beside a thread's id.

    All of them when the transcript cannot be read.
    """
    wanted = {pr: re.compile("(?:#|/pull/)".join(map(re.escape, pr.split("#"))) + r"(?!\d)", re.I)
              for pr in prs}
    known: set[str] = set()
    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "cmsg_" not in line:
                    continue
                named = {pr for pr, ref in wanted.items() if pr not in known and ref.search(line)}
                if named and not from_assistant(line):
                    known |= named
    except (OSError, TypeError, ValueError):
        return prs
    return [pr for pr in prs if pr in known]


def posted_text(line: str) -> str:
    """The text of each reply-tool call in one transcript record."""
    try:
        content = json.loads(line)["message"]["content"]
    except (ValueError, KeyError, TypeError):
        return ""
    if not isinstance(content, list):
        return ""
    calls = [block for block in content if isinstance(block, dict)
             and block.get("type") == "tool_use" and REPLY_TOOL.search(str(block.get("name") or ""))]
    return "\n".join(str((call.get("input") or {}).get("text") or "") for call in calls)


def from_assistant(line: str) -> bool:
    """True for the agent's own record: its earlier post is no evidence of a thread."""
    try:
        record = json.loads(line)
    except ValueError:
        return False
    return isinstance(record, dict) and record.get("type") == "assistant"


def shown(prs: list[str]) -> str:
    """The first five PRs, and how many more there are."""
    more = f" and {len(prs) - 5} more" if len(prs) > 5 else ""
    return ", ".join(f"`{p}`" for p in prs[:5]) + more


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    if not REPLY_TOOL.search(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    text = tool_input.get("text") if isinstance(tool_input, dict) else None
    if not isinstance(text, str):
        return 0
    transcript = payload.get("transcript_path")
    notes = []
    prs = with_threads(unlinked_prs(text), transcript)
    if prs:
        note = THREAD_NOTE if in_thread_session(transcript) else NOTE
        notes.append(note.format(prs=shown(prs)))
    prs = without_section(text, transcript)
    if prs:
        notes.append(SECTION_NOTE.format(prs=shown(prs)))
    if notes:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": "\n\n".join(notes),
            }
        }))
    return 0


if __name__ == "__main__":
    sys.exit(main())

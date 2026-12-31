#!/usr/bin/env python3
"""UserPromptSubmit reminder: find a link's highlighted text on the live page.

A `#:~:text=` link holds the words that its writer selected on a rendered page.
On lds#3146 a thread searched the source for those words, edited a neighbour,
and opened a PR before it saw that the linked output was another example: the
printed values stood only in the render (ai-config#6104).

When the prompt holds such a link, this prints its decoded text part and the
`scripts/find-text-fragment.py` command that finds them on the page.

Why not deny: the edit guard that https://github.com/Morrison-Lab/ai-config/issues/6104
proposed needs a transcript, which a project thread does not keep. This hook
reads the prompt itself, and there is nothing in a prompt to refuse.

Fails open: a payload that it cannot read prints nothing.
"""
import html
import json
import os
import re
import shlex
import sys
from urllib.parse import unquote

LINK = re.compile(r"https?://[^\s<>\"\]]+:~:[^\s<>\"\]]*text=[^\s<>\"\]]+")
REMINDER_BLOCK = re.compile(r"<system-reminder>.*?</system-reminder>", re.S | re.I)
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                      "scripts", "find-text-fragment.py")


def links(prompt: str) -> list[str]:
    """Each highlight link in the prompt, once, without the prose around it."""
    found = []
    for match in LINK.finditer(REMINDER_BLOCK.sub(" ", prompt)):
        link = html.unescape(match[0]).rstrip(".,;:!?*_`")
        # A browser leaves parentheses as they are; Markdown adds one to close.
        while link.endswith(")") and link.count(")") > link.count("("):
            link = link[:-1].rstrip(".,;:!?*_`")
        found.append(link)
    return list(dict.fromkeys(found))


def reminder(link: str) -> str:
    parts = [" ".join(unquote(part.removeprefix("text=")).split())
             for part in link.partition(":~:")[2].split("&") if part.startswith("text=")]
    words = " and ".join(f'"{part}"' for part in parts)
    return (f'The link points at text on the rendered page: {words}. That text can be '
            "printed output that the source does not hold, so find it on the page "
            "before you search or edit the source:\n"
            f"    python3 {shlex.quote(SCRIPT)} {shlex.quote(link)}")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    prompt = payload.get("prompt") if isinstance(payload, dict) else None
    if isinstance(prompt, str):
        for link in links(prompt):
            print(reminder(link))
    return 0


if __name__ == "__main__":
    sys.exit(main())

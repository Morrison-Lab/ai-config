#!/usr/bin/env python3
"""PostToolUse note: an Edit replaced a value the same file still holds elsewhere.

On ai-config#3457 a figure went from 46 to 45 minutes in one sentence, and a
second "46 minutes" stayed three paragraphs down. gha#181 took six review
rounds for the same reason. `flag-stale-adjacent-comment.py` looks ten lines
around a committed change; this looks through the whole file (ai-config#3458).

The hook lists the distinctive values of `old_string` and `new_string`: a number
with the word after it (`46 minutes`), a percentage, a tag or version (`@v1`,
`1.2.3`), or a two-part name with one slash. A value was replaced when the edit
dropped it and brought in another of the same kind: the same unit, the same shape
of tag, or the same name after the slash, which is a repository under another
owner or a file moved to another directory. A number alone, code punctuation, a full
web address and an issue reference never count.

Measured 2026-12-25 with each changed hunk of the last 330 commits of ai-config
and of gha standing for one edit: 13 notes in 8,161 hunks, each naming a
real earlier tag or owner.

Limits: a two-part version such as `3.10` counts only with a word after it, a
bare date such as `2026-09-08` never counts, `46-minute` is not a copy of `46
minutes`, and a new owner is not seen when the pair carries a path or a tag
(`o/r@v1`). A change made by a shell command carries no old text to compare, and
other files are not read.

Why not deny: the edit has already run, and a changelog or a case record rightly keeps an old value (ai-config#3458).
"""
import json
import os
import re
import sys

MAX_BYTES = 2_000_000
MAX_TOKEN = 200
MAX_SEARCHED = 20
MAX_VALUES = 3
MAX_LINES = 5

EDGE = "\"'`.,;:!?()[]{}<>*_|~"
CODE = re.compile(r"[(){}\[\]=$<>\\\"'`|#]")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
UNIT = re.compile(r"[A-Za-z][\w-]*")
OWNER_REPO = re.compile(r"[A-Za-z][\w.-]*/[\w.-]*[A-Za-z][\w.-]*")
SHORT = re.compile(r"\S{3}|v\d|\d%")  # `P2` and `x1` are too common to follow
NOT_UNITS = {"a", "an", "and", "are", "as", "at", "but", "by", "for", "from",
             "if", "in", "is", "of", "on", "or", "so", "that", "the", "then",
             "to", "was", "were", "when", "which", "with"}


def kinds(token: str, raw: str, following: str) -> tuple[str, set[str]]:
    """The value that starts at a token and the kinds it belongs to, or ("", set())."""
    if NUMBER.fullmatch(token):
        unit = following.strip(EDGE)
        if raw[-1] in ".,;:)" or not UNIT.fullmatch(unit) or unit.lower() in NOT_UNITS:
            return "", set()
        return f"{token} {unit}", {"unit " + unit.lower().rstrip("s")}
    if (len(token) > MAX_TOKEN or CODE.search(token) or "://" in token
            or not SHORT.fullmatch(token[:3])):
        return "", set()
    if OWNER_REPO.fullmatch(token):
        return token, {"repo " + token.lower().split("/", 1)[1]}
    if re.search(r"\d", token) and (re.search(r"[A-Za-z@%]", token)
                                    or token.count(".") >= 2):
        return token, {"shape " + re.sub(r"\d+", "0", token)}
    return "", set()


def values(text: str) -> dict[str, set[str]]:
    """Each distinctive value of a text, with its kinds."""
    raw = text.split()
    found = {}
    for word, following in zip(raw, [*raw[1:], ""]):
        value, its_kinds = kinds(word.strip(EDGE), word, following)
        if value:
            found[value] = its_kinds
    return found


def old_values(old: str, new: str) -> list[str]:
    """The distinctive values `new` replaced with another of the same kind."""
    before, after = values(old), values(new)
    arrived = set().union(*(after[value] for value in after if value not in before))
    return [value for value in before
            if value not in after and before[value] & arrived][:MAX_SEARCHED]


def pattern(value: str) -> re.Pattern:
    """Whole copies of a value; a tag's `@` also follows what it pins (`x.yml@v2`)."""
    before = "" if value.startswith("@") else r"(?<![\w./-])(?<!\d,)"
    return re.compile(before + r"\s+".join(map(re.escape, value.split()))
                      + r"(?![\w/-]|\.\w)")


def leftovers(old: str, new: str, body: str) -> list[tuple[str, list[int]]]:
    """Each replaced value `body` still holds, with its line numbers."""
    found = []
    for value in old_values(old, new):
        lines, line, read = [], 1, 0
        for hit in pattern(value).finditer(body):
            line += body.count("\n", read, hit.start())
            read = hit.start()
            if line not in lines[-1:]:
                lines.append(line)
        if lines:
            found.append((value, lines))
    return found


def note(path: str, found: list[tuple[str, list[int]]]) -> str:
    parts = []
    for value, lines in found[:MAX_VALUES]:
        shown = ", ".join(map(str, lines[:MAX_LINES]))
        more = f" and {len(lines) - MAX_LINES} more" if len(lines) > MAX_LINES else ""
        parts.append(f"`{value}` on line {shown}{more}")
    return (f"[hook: flag-old-value-elsewhere] This edit replaced a value that "
            f"{os.path.basename(path)} still holds elsewhere: {'; '.join(parts)}. "
            "Read each line, and fix the ones that are now wrong. A changelog or "
            "a quoted old figure can stay. This hook reads only this file, so "
            "search the repository for the value too (ai-config#3458).")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") != "Edit":
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    path, old, new = (tool_input.get(key)
                      for key in ("file_path", "old_string", "new_string"))
    if not all(isinstance(text, str) and text for text in (path, old, new)):
        return 0
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return 0
        with open(path, encoding="utf-8", errors="replace") as handle:
            body = handle.read()
    except (OSError, ValueError):
        return 0
    found = leftovers(old, new, body)
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": note(path, found)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

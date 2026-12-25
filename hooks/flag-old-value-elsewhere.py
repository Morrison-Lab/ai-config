#!/usr/bin/env python3
"""PostToolUse note: an Edit replaced a value the same file still holds elsewhere.

On ai-config#3457 a figure went from 46 to 45 minutes in one sentence, and a
second "46 minutes" stayed three paragraphs down. gha#181 took six review
rounds for the same reason. `flag-stale-adjacent-comment.py` looks ten lines
around a committed change; this looks through the whole file (ai-config#3458).

The hook compares `old_string` with `new_string` word by word. A replaced value
counts only when it is distinctive: a number with the word after it
(`46 minutes`), a tag or version (`@v1`, `1.2.3`), or an `owner/repo` pair. A
number alone, code punctuation and issue references never count.

Measured 2026-12-25 with each changed hunk of the last 330 commits of ai-config
and of gha standing for one edit: 11 notes in 8,167 hunks. One was a test's
placeholder name; the rest pointed at a real earlier tag, owner or model name.

Limits: a change made by a shell command carries no old text to compare, and
other files are not read.

Why not deny: the edit has already run, and a changelog or a case record rightly keeps an old value (ai-config#3458).
"""
import difflib
import json
import os
import re
import sys

MAX_WORDS = 400
MAX_BYTES = 2_000_000
MAX_VALUES = 3
MAX_LINES = 5
# Below this the two texts are different sentences, not one with a new value.
MIN_RATIO = 0.5

EDGE = "\"'`.,;:!?()[]{}<>*_|"
CODE = re.compile(r"[(){}\[\]=$<>\\\"'`|#]")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
UNIT = re.compile(r"[A-Za-z%][\w%-]*")
OWNER_REPO = re.compile(r"[A-Za-z][\w.-]*/[\w.-]*[A-Za-z][\w.-]*")
NOT_UNITS = {"a", "an", "and", "are", "as", "at", "but", "by", "for", "from",
             "if", "in", "is", "of", "on", "or", "the", "to", "was", "were",
             "with"}


def distinctive(words: list[str]) -> bool:
    text = " ".join(words)
    if len(text) < 3 or CODE.search(text):
        return False
    if len(words) > 1:
        return bool(re.search(r"\d", text))
    if OWNER_REPO.fullmatch(text):
        return True
    return bool(re.search(r"\d", text)
                and (re.search(r"[A-Za-z@]", text) or text.count(".") >= 2))


def with_unit(words: list[str], raw: str, following: str | None) -> list[str]:
    """A lone number, joined with the word it counts; [] when it has none."""
    if len(words) > 1 or not NUMBER.fullmatch(words[0]):
        return words
    unit = (following or "").strip(EDGE)
    if raw[-1] in ".,;:)" or not UNIT.fullmatch(unit) or unit.lower() in NOT_UNITS:
        return []
    return [*words, unit]


def old_values(old: str, new: str) -> list[list[str]]:
    """The distinctive values `new` replaced, each as its words."""
    before, after = old.split(), new.split()
    if max(len(before), len(after)) > MAX_WORDS:
        return []
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    if matcher.ratio() < MIN_RATIO:
        return []
    found = []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op != "replace" or i2 - i1 > 3 or j2 - j1 > 4:
            continue
        words = [word.strip(EDGE) for word in before[i1:i2]]
        if not all(words):
            continue
        following = before[i2] if i2 < len(before) else None
        words = with_unit(words, before[i2 - 1], following)
        if words and distinctive(words) and words not in found:
            found.append(words)
    return found


def pattern(words: list[str]) -> re.Pattern:
    return re.compile(r"(?<![\w./-])" + r"\s+".join(map(re.escape, words))
                      + r"(?![\w/-]|\.\w)")


def leftovers(old: str, new: str, body: str) -> list[tuple[str, list[int]]]:
    """Each replaced value `body` still holds, with its line numbers."""
    found = []
    for words in old_values(old, new):
        value = pattern(words)
        if value.search(new):
            continue  # the edit keeps the value on purpose
        lines = sorted({body.count("\n", 0, hit.start()) + 1
                        for hit in value.finditer(body)})
        if lines:
            found.append((" ".join(words), lines))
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

#!/usr/bin/env python3
"""Fail when hooks/hooks.json grows past the hook-list budget (ai-config#6752).

A cloud session refuses every tool call, including the call that would report
the failure, when its machine's hook list is "more than a session takes"
(the harness warning, 2026-12-15). The cap is not published. The container's
local Claude Code binary (CLAUDE_CODE_VERSION 2.1.42, checked 2026-12-16) does
not hold the warning text, while the broken sessions reported 2.1.348-ccs, so
the cap is probably enforced on the cloud host.
What is measured:

- one copy of ai-config's hooks loads: 334 entries, 340,978 bytes
  (84aa9de, 2026-12-15), and 335 entries, 342,216 bytes (2b43e87, 2026-12-16);
- two copies (the account-synced copy plus a marketplace install) do not;
- on 2026-12-27 a thread with one copy of a 361,869-byte list, installed by hand
  while the thread ran, refused every call too (ai-config#7648);
- on 2026-12-30 a new thread with one copy, 359 entries and 294,211 bytes,
  refused every call from its start (ai-config#7648). That is fewer bytes than
  the list that loaded, so the number of entries is the best explanation, with a
  cap above 335 and below 359 unless the host lowered its cap in between.

So MAX_BYTES is the largest list measured to load, with nothing added: a
cautious limit, not a measured cap. MAX_ENTRIES is too high to protect a
session: a list that passes this check can still be refused.
The cap applies to the combined list of every hook source a session loads; this
check guards only ai-config's own list, hooks/hooks.json: it fails above
MAX_ENTRIES hook entries or MAX_BYTES bytes. Raise a budget only with evidence
that a larger list loads in a cloud session after a worker restart, and record
that evidence in memories/claude-app-projects.md.
Make room by registering fewer entries: retire a superseded hook or merge
matchers. Moving text to hooks/hook-notes.json cuts only bytes.

It also fails on text that belongs in hooks/hook-notes.json, which nothing loads:
a `why` over MAX_WHY characters, or any `_note` key.

It also fails when one PreToolUse entry is bound twice, since one group with a
joined matcher (`Write|Edit`, `mcp__github__.*|Bash`) does the same work with
one entry (ai-config#7232). A joined matcher that holds `.*` is an unanchored
regex, so anchor a short tool name in it: `^Write$|mcp__github__.*`, or
`TodoWrite` fires the hook too.

Usage: check-hook-budget.py [PATH ...]
With no PATH it checks hooks/hooks.json, and the text and matchers of
hooks/run-all.json when that file exists.
Exit 0 within budget, 1 over budget, long text or a split entry, 2 unreadable or malformed input.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOADED = ROOT / "hooks" / "hooks.json"
# What hooks/_run_all.py starts. Claude Code does not load it, so its text and
# matchers are checked, and not its size (ai-config#2406).
LISTED = ROOT / "hooks" / "run-all.json"

# The largest list measured to load: 335 entries, 342,216 bytes (2026-12-16).
# MAX_ENTRIES is about 8% above it, because main already held 347 entries when
# the byte budget came down to the measured size (ai-config#7648). It is known to
# be too high: 359 entries were refused on 2026-12-30. Lower it to 335 once the
# PreToolUse entries move behind one entry (ai-config#2406).
MAX_ENTRIES = 360
MAX_BYTES = 342_216
MAX_WHY = 1000


def measure(path: Path) -> tuple[int, int]:
    """Return (hook entries, bytes) for a native plugin hooks.json."""
    raw = path.read_bytes()
    data = json.loads(raw)
    events = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(events, dict):
        raise ValueError("no top-level 'hooks' object")
    entries = 0
    for groups in events.values():
        if not isinstance(groups, list):
            raise ValueError("an event's value is not a list of matcher groups")
        for group in groups:
            hooks = group.get("hooks") if isinstance(group, dict) else None
            if not isinstance(hooks, list):
                raise ValueError("a matcher group has no 'hooks' list")
            entries += len(hooks)
    return entries, len(raw)


def split_entries(path: Path) -> list[str]:
    """Return one line per PreToolUse entry that a single matcher could bind."""
    groups = json.loads(path.read_bytes())["hooks"].get("PreToolUse", [])
    matchers: dict[tuple, list[str]] = {}
    for group in groups:
        matcher = group.get("matcher") or ""
        for hook in group["hooks"]:
            key = tuple(sorted((k, json.dumps(v, sort_keys=True)) for k, v in hook.items()
                               if k != "why" and not k.startswith("_")))
            matchers.setdefault(key, []).append(matcher)
    return [f"{json.loads(dict(key).get('command', 'null'))}: {', '.join(found)}"
            for key, found in matchers.items() if len(found) > 1]


def long_text(path: Path) -> list[str]:
    """Return one line per piece of text that belongs in hooks/hook-notes.json."""
    found = []
    for groups in json.loads(path.read_bytes())["hooks"].values():
        for hook in (h for group in groups for h in group["hooks"]):
            name = hook.get("script") or hook.get("command")
            why = len(hook.get("why") or "")
            if why > MAX_WHY:
                found.append(f"{name}: `why` has {why} characters, over {MAX_WHY}")
            found += [f"{name}: `{key}`" for key in hook if key.startswith("_note")]
    return found


def check(path: Path, sized: bool = True) -> int:
    try:
        entries, size = measure(path)
        split = split_entries(path)
        long = long_text(path)
    except (OSError, ValueError) as err:
        print(f"check-hook-budget: {path}: {err}", file=sys.stderr)
        return 2
    over = []
    if sized and entries > MAX_ENTRIES:
        over.append(f"{entries} hook entries > budget {MAX_ENTRIES}")
    if sized and size > MAX_BYTES:
        over.append(f"{size} bytes > budget {MAX_BYTES}")
    if over:
        print(f"FAIL {path}: {'; '.join(over)}. A cloud session whose hook list "
              "grows past what is known to load can refuse every tool call (ai-config#6752). "
              "Shrink the list instead of raising the budget; see this script's "
              "docstring.")
        return 1
    if long:
        print(f"FAIL {path}: text that only readers need belongs in "
              "hooks/hook-notes.json, so that it does not count toward the hook "
              "list a cloud session takes (ai-config#7648):")
        for line in long:
            print(f"  {line}")
        return 1
    if split:
        print(f"FAIL {path}: the same hook is bound under several tool-name "
              "matchers. Bind it once, with the names joined by `|` "
              "(ai-config#7232):")
        for line in split:
            print(f"  {line}")
        return 1
    print(f"OK {path}: {entries}/{MAX_ENTRIES} hook entries, {size}/{MAX_BYTES} bytes"
          if sized else f"OK {path}: {entries} hooks listed")
    return 0


def main(argv: list[str]) -> int:
    if argv:
        return max(check(Path(a)) for a in argv)
    loaded = check(LOADED)
    return max(loaded, check(LISTED, sized=False)) if LISTED.is_file() else loaded


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

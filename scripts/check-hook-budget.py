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
- two copies (the account-synced copy plus a marketplace install) do not.

So the cap lies somewhere above one copy and at or below two, by entry count,
by bytes, or both. The cap applies to the combined list of every hook source a
session loads; this check guards only ai-config's own hooks.json, keeping it
near the size known to load:
it fails above MAX_ENTRIES hook entries or MAX_BYTES bytes. Raise a budget only
with evidence that a larger list loads in a cloud session after a worker
restart, and record that evidence in memories/claude-app-projects.md.
Shrinking the list (retiring a superseded hook, merging matchers, moving the
long `why` texts out of hooks.json) is the way to make room.

It also fails when one PreToolUse entry is bound twice under matchers that are
both plain tool-name lists (`Write` and `Edit`), since one `Write|Edit` group
does the same work with one entry (ai-config#7232). A `Bash` matcher is left
out: a hook's Bash entry usually has its own `why`, beside the file-tool one.

Usage: check-hook-budget.py [PATH ...]   (default: hooks/hooks.json)
Exit 0 within budget, 1 over budget or a split entry, 2 unreadable or malformed input.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = ROOT / "hooks" / "hooks.json"

# Known-good size (335 entries, 342,216 bytes on 2026-12-16) plus about 8%.
MAX_ENTRIES = 360
MAX_BYTES = 370_000

sys.path.insert(0, str(ROOT / "scripts" / "lib"))
from hook_matcher import fast_path_names  # noqa: E402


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
    """Return one line per PreToolUse entry that a single name list could bind."""
    groups = json.loads(path.read_bytes())["hooks"].get("PreToolUse", [])
    matchers: dict[tuple, list[str]] = {}
    for group in groups:
        matcher = group.get("matcher") or ""
        names = fast_path_names(matcher, "PreToolUse")
        if not names or "Bash" in names:
            continue
        for hook in group["hooks"]:
            key = tuple(sorted((k, json.dumps(v, sort_keys=True)) for k, v in hook.items()
                               if k != "why" and not k.startswith("_")))
            matchers.setdefault(key, []).append(matcher)
    return [f"{json.loads(dict(key).get('command', 'null'))}: {', '.join(found)}"
            for key, found in matchers.items() if len(found) > 1]


def check(path: Path) -> int:
    try:
        entries, size = measure(path)
        split = split_entries(path)
    except (OSError, ValueError) as err:
        print(f"check-hook-budget: {path}: {err}", file=sys.stderr)
        return 2
    over = []
    if entries > MAX_ENTRIES:
        over.append(f"{entries} hook entries > budget {MAX_ENTRIES}")
    if size > MAX_BYTES:
        over.append(f"{size} bytes > budget {MAX_BYTES}")
    if over:
        print(f"FAIL {path}: {'; '.join(over)}. A cloud session whose hook list "
              "grows past what is known to load can refuse every tool call (ai-config#6752). "
              "Shrink the list instead of raising the budget; see this script's "
              "docstring.")
        return 1
    if split:
        print(f"FAIL {path}: the same hook is bound under several tool-name "
              "matchers. Bind it once, with the names joined by `|` "
              "(ai-config#7232):")
        for line in split:
            print(f"  {line}")
        return 1
    print(f"OK {path}: {entries}/{MAX_ENTRIES} hook entries, "
          f"{size}/{MAX_BYTES} bytes")
    return 0


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv] or [DEFAULT]
    return max(check(p) for p in paths)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

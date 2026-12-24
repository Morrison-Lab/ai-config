#!/usr/bin/env python3
"""Fail when a hook gains a bare `.get("isMeta")` test (ai-config#6041).

A scheduled check-in is a real turn that also carries `isMeta: true`, so a hook
that skips every `isMeta` record looks back past it into an earlier turn, and
an old reply blocks every later stop (ai-config#5421). The predicates in
`scripts/lib/transcript_meta.py` tell the kinds of record apart.

ALLOWED holds what is left, by file: readers of the user's own words, where
skipping every harness record is right; fallbacks for a missing library; and
two hooks that look for one kind of meta record on purpose. The numbers may
only fall. Exit 0 clean, 1 on a finding, 2 when there
is nothing to check.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BARE = re.compile(r"""\.get\(\s*["']isMeta["']""")
ALLOWED = {
    "no-final-head-unread-checks.py": 1,
    "no-mwc-ask-in-other-thread-unread.py": 1,
    "no-park-on-tracked-blocker.py": 1,
    "no-plugin-update-handoff.py": 1,
    "no-unapproved-announcement.py": 1,
    "no-unauthorized-merge.py": 3,
    "no-unnamed-repo-pr.py": 1,
    "no-unrequested-sweep-in-brief.py": 1,
    "no-unrequested-sweep-pr.py": 1,
    "require-pr-read-before-resolve.py": 1,
    "require-stopping-point.py": 2,
    "warn-overdue-scheduled-wake.py": 1,
    "warn-red-own-pr-at-stop.py": 1,
}


def findings(hooks_dir, allowed):
    """(files read, messages) for the hooks in `hooks_dir`, tests aside."""
    files = sorted(p for p in Path(hooks_dir).glob("*.py") if not p.name.startswith("test-"))
    out = []
    for path in files:
        count = len(BARE.findall(path.read_text(encoding="utf-8")))
        limit = allowed.get(path.name, 0)
        if count > limit:
            out.append(f'hooks/{path.name} tests `.get("isMeta")` {count} time(s), {limit} allowed. Use '
                       "opens_stop_turn, is_real_user_turn, is_harness_meta or is_skill_load_meta from "
                       "scripts/lib/transcript_meta.py: a scheduled check-in is isMeta and a real turn.")
        elif count < limit:
            out.append(f"hooks/{path.name} is down to {count}: lower its number in "
                       "scripts/check-bare-ismeta.py from {}.".format(limit))
    names = {p.name for p in files}
    out += [f"hooks/{name} is gone: drop it from scripts/check-bare-ismeta.py."
            for name in sorted(set(allowed) - names)]
    return len(files), out


def main():
    read, found = findings(ROOT / "hooks", ALLOWED)
    if not read:
        print("check-bare-ismeta: no hooks found", file=sys.stderr)
        return 2
    for message in found:
        print(f"::error::{message}")
    print(f"Examined {read} hook(s), {len(found)} finding(s).")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

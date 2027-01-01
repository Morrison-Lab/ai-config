#!/usr/bin/env python3
"""Block a status-only reply after CI identifies a missing hook test.

This is intentionally narrow. CI's exact missing-test diagnostic names both
the hook and the test file, making the repair mechanically decidable. A status
request does not turn that in-scope repair into a report-only task.
"""
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

# `untested.py` is the hook that scripts/test_test_hooks.py plants to check this very line, so every run of
# that suite prints it, in CI too (ai-config#2988). `tmp_mut_*.py` is a mutated copy that a mutation run
# leaves for a moment, so no test is owed for it (ai-config#6273).
MISSING = re.compile(r"FAIL:\s+hooks/(?!untested\.py|tmp_mut_)[^\s]+\.py has no test \((test-[^)]+\.py)\)")


def scan(path):
    required = set()
    repaired = set()
    try:
        for record in transcript_records(path):
            blocks = (record.get("message") or {}).get("content") or []
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_result":
                    text = json.dumps(block.get("content") or block.get("text") or "")
                    required.update(MISSING.findall(text))
                if block.get("type") != "tool_use":
                    continue
                payload = block.get("input") or {}
                blob = json.dumps(payload)
                if block.get("name") in {"Write", "Edit", "NotebookEdit"}:
                    blob = str(payload.get("file_path") or "")
                for name in required:
                    if name in blob:
                        repaired.add(name)
    except Exception:
        return set()
    return required - repaired


def main():
    try:
        missing = scan(json.load(sys.stdin).get("transcript_path") or "")
    except Exception:
        return
    if missing:
        names = ", ".join(sorted(missing))
        print(json.dumps({"decision": "block", "reason": (
            f"CI supplied a concrete missing-hook-test repair ({names}); add "
            "that test and run it before reporting status. A known in-scope "
            "CI repair is work to do, not status to relay.")}))


if __name__ == "__main__":
    main()

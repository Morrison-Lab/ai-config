#!/usr/bin/env python3
"""Self-test for scripts/check-copied-constants.py (ai-config#6534).

The negative control comes first: a stale copied value must fail, or a pass on
the real corpus shows nothing.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ccc", HERE / "check-copied-constants.py")
ccc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ccc)

failures = 0


def check(name: str, ok: bool) -> None:
    global failures
    print(("PASS: " if ok else "FAIL: ") + name)
    failures += not ok


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "hooks").mkdir()
    (root / "hooks" / "cap.py").write_text(
        'MAX_FILES = 40\nMAX_LINES: int = 1_500  # lines\nLABEL = "big"\n', encoding="utf-8"
    )
    note = root / "note.md"

    def run(text: str) -> int:
        note.write_text(text, encoding="utf-8")
        return ccc.main(["--root", tmp, str(note)])

    check("a stale copied value fails", run("The cap is `MAX_FILES = 10` in `hooks/cap.py`.\n") == 1)
    check("'is' phrasing is read", run("`MAX_FILES` is 10 (hooks/cap.py)\n") == 1)
    check("a matching value passes", run("MAX_FILES = 40 in hooks/cap.py\n") == 0)
    check("digit-group underscores and annotations", run("hooks/cap.py: MAX_LINES = 1500\n") == 0)
    check("a string value is not compared", run('hooks/cap.py sets LABEL = "small"\n') == 0)
    check("a past-tense record passes", run("On 2026-11-21 MAX_FILES was 10 (hooks/cap.py).\n") == 0)
    check("a pointer with no value passes", run("The cap is `MAX_FILES` in `hooks/cap.py`.\n") == 0)
    check("a name the file lacks (an env var) is skipped", run("ALLOW_X=1 per hooks/cap.py\n") == 0)
    check("no file named, no check", run("MAX_FILES = 10 somewhere\n") == 0)
    check("a missing file path is skipped", run("hooks/gone.py: MAX_FILES = 10\n") == 0)
    check("a missing note exits 2", ccc.main(["--root", tmp, str(root / "absent.md")]) == 2)

print(f"{failures} failure(s)")
sys.exit(1 if failures else 0)

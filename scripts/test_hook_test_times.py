#!/usr/bin/env python3
"""Tests for scripts/lib/hook_test_times.py and scripts/record-hook-test-times.py (ai-config#7285)."""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS / "lib"))
import hook_test_times as times  # noqa: E402

spec = importlib.util.spec_from_file_location("record_times", SCRIPTS / "record-hook-test-times.py")
record_times = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record_times)

failures = 0


def check(name, ok, detail=""):
    global failures
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else f': {detail}'}")


def total(share, seconds):
    return sum(seconds.get(name, times.UNRECORDED_S) for name in share)


seconds = {"a": 60, "b": 50, "c": 40, "d": 30, "e": 20}
shares = times.deal(["a", "b", "c", "d", "e", "new"], 3, seconds)
check("every suite lands in one share, a new one too",
      sorted(sum(shares, [])) == ["a", "b", "c", "d", "e", "new"], shares)
check("each suite goes to the share with the least time",
      shares == [["a", "new"], ["b", "e"], ["c", "d"]], shares)
check("one share takes everything", times.deal(["a", "b"], 1, seconds) == [["a", "b"]])
check("more shares than suites leaves some empty", times.deal(["a"], 3, seconds) == [["a"], [], []])

LOG = """\ufeff2026-12-24T22:48:20.1234567Z RUN: hooks/test-slow.py
2026-12-24T22:48:21.0000000Z RUN: hooks/test-fast.py
2026-12-24T22:48:22.0000000Z PASS: hooks/test-fast.py -- 3 passed
2026-12-24T22:48:22.5000000Z PASS: a line of some suite's own output
2026-12-24T22:49:50.0000000Z FAIL: hooks/test-slow.py -- 1 failed
2026-12-24T22:49:51.0000000Z RUN: hooks/test-never-ended.py
2026-12-24T22:49:52Z RUN: hooks/test-no-fraction.py
2026-12-24T22:49:59Z PASS: hooks/test-no-fraction.py
"""
check("a log gives each finished suite's time",
      times.from_log(LOG) == {"test-slow.py": 90, "test-fast.py": 1, "test-no-fraction.py": 7}, times.from_log(LOG))


def record(*texts):
    """(exit code, the record written or None) for logs holding TEXTS."""
    with tempfile.TemporaryDirectory() as tmp:
        logs = [Path(tmp, f"{i}.log") for i in range(len(texts))]
        for log, text in zip(logs, texts):
            log.write_text(text, encoding="utf-8")
        out = Path(tmp, "record.json")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = record_times.main([str(log) for log in logs], out)
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else None


other = LOG.replace("test-slow", "test-other")
check("the record keeps the slow suites of every log",
      record(LOG, other) == (0, {"test-no-fraction.py": 7, "test-other.py": 90, "test-slow.py": 90}), record(LOG, other))
check("a log with no suite in it is refused and writes nothing", record(LOG, "nothing\n") == (1, None))
check("no log is a usage error", record() == (2, None))

live = times.load()
suites = sorted((p.name for p in (SCRIPTS.parent / "hooks").glob("test-*.py")), key=lambda n: (-live.get(n, 0), n))
loads = [total(share, live) for share in times.deal(suites, 3, live)]
check("the live record splits the live suites evenly", max(loads) <= 1.2 * sum(loads) / 3, loads)

print(f"\n{failures} failed")
sys.exit(1 if failures else 0)

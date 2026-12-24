"""Recorded run times of the hook test suites, and how they are dealt into CI shares.

scripts/test_hooks.py reads the record, and scripts/record-hook-test-times.py
writes it (ai-config#7285).
"""
import json
import re
from datetime import datetime
from pathlib import Path

RECORD = Path(__file__).resolve().parent.parent / "hook-test-seconds.json"
# Faster suites are left out of the record, and a suite that is not in it,
# such as a new one, counts as this long.
UNRECORDED_S = 5
LINE = re.compile(r"\ufeff?(\S+?)(?:\.\d+)?Z (RUN|PASS|FAIL): hooks/(test-[^/\s]+\.py)")


def load(path=RECORD):
    """{test file name: seconds}."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def deal(names, count, seconds):
    """Deal NAMES into COUNT lists of about equal total time.

    Each name goes to the list with the least time so far, so NAMES should
    come longest first.
    """
    shares, totals = [[] for _ in range(count)], [0] * count
    for name in names:
        least = totals.index(min(totals))
        shares[least].append(name)
        totals[least] += seconds.get(name, UNRECORDED_S)
    return shares


def from_log(text):
    """{test file name: seconds} from a CI job log, RUN line to PASS or FAIL line."""
    began, took = {}, {}
    for line in text.splitlines():
        match = LINE.match(line)
        if not match:
            continue
        at, event, name = datetime.fromisoformat(match[1]), match[2], match[3]
        if event == "RUN":
            began[name] = at
        elif name in began:
            took.setdefault(name, round((at - began[name]).total_seconds()))
    return took

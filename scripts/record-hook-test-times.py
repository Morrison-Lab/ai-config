#!/usr/bin/env python3
"""Rewrite scripts/hook-test-seconds.json from the logs of the hook-tests CI jobs.

scripts/test_hooks.py deals the hook tests into CI shares by these times
(ai-config#7285). Give one log per share, all from one `validate` run:

    gh api repos/O/R/actions/jobs/JOB_ID/logs > share1.log   # and so on
    python3 scripts/record-hook-test-times.py share1.log share2.log share3.log

Run it when the shares drift apart. A stale record costs only balance, since
every suite runs in some share whatever the record says.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import hook_test_times  # noqa: E402


def main(logs, record=hook_test_times.RECORD):
    if not logs:
        print(__doc__, file=sys.stderr)
        return 2
    took = {}
    for log in logs:
        found = hook_test_times.from_log(Path(log).read_text(encoding="utf-8", errors="replace"))
        if not found:
            print(f"error: {log} holds no finished hook test", file=sys.stderr)
            return 1
        took.update(found)
    slow = {name: took[name] for name in sorted(took) if took[name] > hook_test_times.UNRECORDED_S}
    Path(record).write_text(json.dumps(slow, indent=2) + "\n", encoding="utf-8")
    print(f"recorded {len(slow)} of {len(took)} suites; the rest took "
          f"{hook_test_times.UNRECORDED_S} s or less")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

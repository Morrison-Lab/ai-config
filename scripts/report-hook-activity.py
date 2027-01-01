#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Report how often each hook ran, refused, warned or failed on this computer (ai-config#5307).

    python3 scripts/report-hook-activity.py            # everything recorded
    python3 scripts/report-hook-activity.py --days 7

hooks/_run_all.py records each call (scripts/lib/hook_log.py). The report names
the hooks that never said anything, which are the ones to review for removal,
and the hooks that calls waited for most.

"Calls" counts the recorded calls that the hook's entry in hooks/run-all.json
matches today, so a hook added or changed in the period shows more calls than it
saw. A hook with its own entry in hooks/hooks.json is not recorded. An override is
counted only where the command starts with it, not after a quote, `&&` or a new line.
"""
import argparse
import collections
import datetime
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

from hook_log import KINDS, log_path  # noqa: E402
from hook_matcher import matcher_matches  # noqa: E402


def read_lines(path, since):
    """The records of PATH and its `.old` half from SINCE on, and how many lines could not be read."""
    records, bad = [], 0
    for part in (Path(f"{path}.old"), Path(path)):
        if not part.exists():
            continue
        for line in part.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
                if datetime.datetime.fromisoformat(record["at"]) >= since:
                    records.append(record)
            except (ValueError, KeyError, TypeError):
                bad += 1
    return records, bad


def listed_hooks(catalog):
    """Every (event, matcher, script) that the runner starts."""
    return [(event, group.get("matcher") or "", hook["script"])
            for event, groups in catalog["hooks"].items() for group in groups for hook in group["hooks"]]


def rows_for(records, listed):
    """One row per (event, script): its calls, and how many of them it answered in each way."""
    calls = collections.Counter((record["event"], record["tool"]) for record in records)
    said = collections.Counter((record["event"], script, kind)
                               for record in records for script, kind in record["said"].items())
    matchers = collections.defaultdict(set)
    for event, matcher, script in listed:
        matchers[event, script].add(matcher)
    return [{"event": event, "script": script,
             "calls": sum(count for (at, tool), count in calls.items() if at == event
                          and any(matcher_matches(tool, matcher, event) for matcher in found)),
             **{kind: said[event, script, kind] for kind in KINDS}}
            for (event, script), found in matchers.items()]


def report(records, rows):
    """The report's text."""
    out = [f"{len(records)} calls from {records[0]['at']} to {records[-1]['at']}"]
    for event in sorted({record["event"] for record in records}):
        took = [record["ms"] for record in records if record["event"] == event]
        out.append(f"{event}: {len(took)} calls, median wait {statistics.median(took):.0f} ms, longest {max(took)} ms")
    spoke = [row for row in rows if any(row[kind] for kind in KINDS if kind != "not run")]
    out += ["", "Hooks that said something:", "calls\t" + "\t".join(KINDS) + "\thook"]
    out += ["\t".join(str(row[key]) for key in ("calls", *KINDS, "script")) + f" ({row['event']})"
            for row in sorted(spoke, key=lambda row: [-row[kind] for kind in KINDS])]
    silent = [row for row in rows if row["calls"] and row not in spoke]
    out += ["", f"Hooks that ran and never said anything ({len(silent)}):"]
    out += [f"{row['calls']}\t{row['script']} ({row['event']})" + (f", not run {row['not run']}" if row["not run"] else "")
            for row in sorted(silent, key=lambda row: -row["calls"])]
    slow = collections.Counter(script for record in records for script in list(record["slow"])[:1])
    out += ["", "Hooks that were the slowest of a call, and how often:"]
    out += [f"{count}\t{script}" for script, count in slow.most_common(10)]
    used = collections.Counter(name for record in records for name in record["overrides"])
    out += ["", "Overrides that a command started with:"] + ([f"{count}\t{name}" for name, count in used.most_common()] or ["none"])
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=float, help="only the calls of the last DAYS days")
    parser.add_argument("--log", default=log_path(), help="the file to read (default: %(default)s)")
    args = parser.parse_args()
    now = datetime.datetime.now(datetime.timezone.utc)
    since = now - datetime.timedelta(days=args.days) if args.days else datetime.datetime.min.replace(tzinfo=now.tzinfo)
    records, bad = read_lines(args.log, since)
    if bad:
        print(f"{bad} lines of {args.log} could not be read.", file=sys.stderr)
    if not records:
        sys.exit(f"No calls are recorded in {args.log} for this period.")
    catalog = json.loads((ROOT / "hooks" / "run-all.json").read_text(encoding="utf-8"))
    print(report(records, rows_for(records, listed_hooks(catalog))))


if __name__ == "__main__":
    main()

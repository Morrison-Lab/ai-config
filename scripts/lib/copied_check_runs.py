"""Give the check runs that a re-run copied their annotations back (gha#3126).

"Re-run failed jobs" copies the check runs of the other jobs into the new
attempt: a new id, the same start time, and no annotations. The commit's latest
check runs then show none, so a warning in a job that passed disappears though
nobody fixed it. On gha run 52368449353, `tree-lists` had 6 annotations in
attempt 1, and its copy in attempt 2 had 0.

`check-runs?filter=all` lists the older attempts too. A job that really ran
again has a new start time, so its old annotations still do not count.
"""

import re

_RUN_ID = re.compile(r"/actions/runs/(\d+)/")


def _key(run):
    """(workflow run id, job name, start time), or None for a run that no re-run copies."""
    found = _RUN_ID.search(run.get("details_url") or run.get("html_url") or "")
    if not found or not run.get("started_at"):
        return None
    return found.group(1), run.get("name"), run["started_at"]


def _count(run):
    return (run.get("output") or {}).get("annotations_count") or 0


def restore(latest, every):
    """*latest*, with each copy that lost its annotations given the original's id and count.

    *every* is the same commit's check runs with `filter=all`. The id changes
    because a check run's annotations are read by its id.

    Two jobs of one attempt can share a name and a start second. So a check run
    that *latest* holds itself is never an original, and each original is given
    to one copy only: no annotation is counted twice, and none is lost.
    """
    current = {run.get("id") for run in latest}
    originals = {}
    for run in every:
        key = _key(run)
        if key and _count(run) and run["id"] not in current:
            originals.setdefault(key, []).append(run)
    out = []
    for run in latest:
        holder = None
        if not _count(run) and originals.get(_key(run)):
            holder = originals[_key(run)].pop()
        if holder:
            run = {**run, "id": holder["id"],
                   "output": {**(run.get("output") or {}), "annotations_count": _count(holder)}}
        out.append(run)
    return out

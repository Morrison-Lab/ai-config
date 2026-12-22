"""Findings that a job's log prints past GitHub's annotation cap (ai-config#6883).

GitHub keeps at most 10 annotations per step at each level, so a check run with
10 or more at one level may have printed others, and the log of the Actions job
behind it holds every one. The result is cached beside
the run's annotations, since a completed job's log never changes.
"""
import collections
import json
import os
import re
import subprocess

import annotation_cache

STEP_CAP = 10
# Anchored, so a script line the log echoes (`echo "##[error]..."`) is no finding.
LOG_LINE = re.compile(r"^(?:\ufeff?\S+Z )?##\[(warning|error|notice)\](.*)$", re.M)
LOG_LEVEL = {"error": "failure"}  # the log's name for the level the API calls failure


class LogError(Exception):
    pass


def job_id(run):
    """The Actions job behind a check run, from its details_url when it names one.

    The two ids are equal in practice (read on gha and ai-config, 2026-12-22),
    so a run whose URL names no job falls back to its own id.
    """
    named = re.search(r"/job/(\d+)", run.get("details_url") or run.get("html_url") or "")
    return int(named.group(1)) if named else run["id"]


def gh_log(repo, job_id):
    proc = subprocess.run(["gh", "api", f"repos/{repo}/actions/jobs/{job_id}/logs"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise LogError(f"could not read the log of job {job_id}: {proc.stderr.strip()}")
    return proc.stdout


def capped(run, anns):
    """True when a step of an Actions job may have hit the cap."""
    levels = collections.Counter(a["annotation_level"] for a in anns)
    return ((run.get("app") or {}).get("slug") == "github-actions"
            and max(levels.values(), default=0) >= STEP_CAP)


def first_line(message):
    return (message or "").split("\n")[0].strip()


def log_only(log, anns):
    """Counter of (level, message) that the log prints more often than the annotations hold.

    The log spreads a multi-line message over lines, so only first lines are
    compared. A problem matcher annotates part of the line it reads, so an
    annotation left over also accounts for a log line that ends with it.
    """
    printed = collections.Counter(
        (LOG_LEVEL.get(m.group(1), m.group(1)), m.group(2).strip()) for m in LOG_LINE.finditer(log))
    held = collections.Counter((a["annotation_level"], first_line(a["message"])) for a in anns)
    extra, left = printed - held, held - printed
    for (level, message), n in left.items():
        for key in [k for k in extra if message and k[0] == level and k[1].endswith(message)]:
            used = min(n, extra[key])
            extra[key] -= used
            n -= used
    return +extra


def read_extra(repo, run, anns, log=gh_log, cache_dir=None):
    """log_only() for a capped run, from the cache when it is there. Raises LogError."""
    path = None
    if cache_dir is not None and run.get("status") == "completed":
        path = annotation_cache.cache_path(cache_dir, repo, f"{run['id']}.log-only")
        try:
            return collections.Counter({(lv, msg): n for lv, msg, n in json.loads(path.read_text(encoding="utf-8"))})
        except (OSError, ValueError, TypeError):
            pass  # no usable copy, so read the log
    extra = log_only(log(repo, job_id(run)), anns)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp{os.getpid()}")
        tmp.write_text(json.dumps([[lv, msg, n] for (lv, msg), n in extra.items()]), encoding="utf-8")
        os.replace(tmp, path)
    return extra

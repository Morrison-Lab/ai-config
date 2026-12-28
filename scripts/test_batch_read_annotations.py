#!/usr/bin/env python3
"""Tests for batch-read-annotations.py, against a fake API (ai-config#5045)."""
import contextlib
import importlib.util
import io
import json
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "bra", Path(__file__).parent / "batch-read-annotations.py")
bra = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bra)

alog = bra.annotation_log

passes = failures = 0


def check(name, condition):
    global passes, failures
    print(("PASS: " if condition else "FAIL: ") + name)
    passes += bool(condition)
    failures += not condition


def ann(msg, path=".github", line=1, level="notice"):
    return {"annotation_level": level, "path": path, "start_line": line, "message": msg}


def fake_api(anns, remaining=4000, status=None, report=None, fail=False):
    """anns: {run id: [annotation]}; status/report override per run id."""
    calls, budget = [], {"left": remaining}
    runs = [{"id": i, "status": (status or {}).get(i, "completed"),
             "output": {"annotations_count": (report or {}).get(i, len(a))}}
            for i, a in anns.items()]

    def api(path):
        calls.append(path)
        if fail:
            raise bra.ReadError("HTTP 403")
        if path == "rate_limit":
            return {"resources": {"core": {"remaining": budget["left"], "reset": 0}}}
        budget["left"] -= 1
        query = dict(kv.split("=") for kv in path.split("?")[1].split("&"))
        window = slice((int(query["page"]) - 1) * 100, int(query["page"]) * 100)
        if "/commits/" in path:
            return {"check_runs": runs[window]}
        return anns[int(path.split("/check-runs/")[1].split("/")[0])][window]
    return api, calls


def run(argv, api, sleeps=None, cache_dir=None):
    out, err, sleeps = io.StringIO(), io.StringIO(), [] if sleeps is None else sleeps
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = bra.main(["--repo", "o/r", "--sha", "a" * 40] + argv, api=api,
                        sleep=sleeps.append, cache_dir=cache_dir)
    return code, out.getvalue(), err.getvalue()


UBUNTU = '"The ubuntu-latest label will migrate to Ubuntu 26 beginning October 19, 2026."'
NODE = ("Node.js 20 is deprecated. The following actions target Node.js 20 "
        "but are being forced to run on Node.js 24")
RUNS = {
    11: [ann(UBUNTU)] * 3,
    12: [ann(NODE, line=3)],
    13: [ann("Skipping list-item merge splice check"),
         ann("examined 0 files -- the check did not run", level="failure"),
         ann("real problem here", level="warning")],
    14: [ann("x")] * 150,
}

api, calls = fake_api(RUNS)
sleeps = []
code, out, err = run(["--pause", "0.25"], api, sleeps)
check("a full read exits 0, ends with the ids, and groups and counts identical messages",
      code == 0 and out.strip().splitlines()[-1] == "11,12,13,14"
      and "    3  notice   [known: ubuntu-latest migration notice]" in out)
check("every recorded notice is known; an unrecorded one is UNKNOWN at path:line",
      all(f"known: {label}" in out for label, _ in bra.KNOWN)
      and "[UNKNOWN] real problem here\n         at .github:1\n" in out and out.index("[UNKNOWN]") < out.index("[known:"))
check("a check that examined nothing is a real finding (ai-config#5415)",
      "[UNKNOWN] examined 0 files -- the check did not run" in out)
check("runs are paused between, budget read before each, 150 annotations over two pages",
      sleeps == [0.25] * 3 and calls.count("rate_limit") == 4
      and sum("/check-runs/14/" in c for c in calls) == 2)
check("a workflow-file warning about Node.js 20 is not the runner notice",
      bra.known_label(ann(NODE, path=".github/workflows/ci.yml", line=9)) is None)

# The runner notice at .github must not excuse the same message on a real file.
api, _ = fake_api({21: [ann(NODE, path="docs/x.md", line=5), ann(NODE, line=5)]})
code, out, _ = run([], api)
check("a group is known only when every member matches",
      f"[UNKNOWN] {NODE}\n         at docs/x.md:5\n" in out and "known:" not in out)

# An unfinished run and a short read are named and left out of the id list.
api, calls = fake_api({31: [ann("a")], 32: [ann("b")], 33: [ann("c")]},
                      status={31: "in_progress"}, report={32: 2})
code, out, err = run([], api, sleeps := [])
check("unfinished and short-read runs exit 2, named, only complete runs listed, one pause",
      code == 2 and out.strip().splitlines()[-1] == "33"
      and "run 31 (None) is in_progress" in err and "run 32: read 1 annotations, GitHub reports 2" in err
      and not any("/check-runs/31/" in c for c in calls) and sleeps == [1.0])

# A run with no annotations yet can still add some (ai-config#6368).
api, _ = fake_api({34: [], 35: [ann("a")], 36: []}, status={34: "in_progress"})
code, out, err = run([], api)
check("an unfinished run with no annotations yet makes the read incomplete; a finished one does not",
      code == 2 and "INCOMPLETE: run 34 (" in err and "run 36" not in err
      and "read 1 of 1 finished run(s)" in out and out.strip().splitlines()[-1] == "35")

# GitHub can leave `status` behind on a run that ended (ai-config#5637).
for extra, finished in (({"conclusion": "success", "completed_at": "2026-12-27T23:21:45Z"}, True),
                        ({"conclusion": "success"}, False),
                        ({"completed_at": "2026-12-27T23:21:45Z"}, False)):
    stale_api, _ = fake_api({37: [ann("a")]}, status={37: "in_progress"})

    def left_behind(path, api=stale_api, extra=extra):
        data = api(path)
        if "/commits/" in path:
            data["check_runs"] = [dict(r, **extra) for r in data["check_runs"]]
        return data
    code, out, err = run([], left_behind)
    check(f"an in_progress run with {sorted(extra)} is {'read' if finished else 'unfinished'}",
          (code == 0 and out.strip().splitlines()[-1] == "37") if finished
          else (code == 2 and "INCOMPLETE: run 37 (" in err))

# 504 - two listings - run 11 - run 12 = 500; run 13 would leave 499, below the floor.
api, calls = fake_api(RUNS, remaining=504, status={14: "in_progress"})
code, out, err = run(["--floor", "500"], api)
check("the floor stops the read (exit 3), names budget, reset and the unfinished run",
      code == 3 and "STOPPED: 500 core request(s) left, floor 500" in err
      and "run 14 (None) is in_progress" in err and "1 run(s) unread" in err
      and "00:00 UTC" in err and out.strip().splitlines()[-1] == "11,12"
      and not any("/check-runs/13/" in c for c in calls))
code, out, err = run([], fake_api(RUNS, fail=True)[0])
check("a failed read exits 2 and prints no id list", code == 2 and out == "" and "HTTP 403" in err)

# GitHub keeps 10 annotations per step at each level (ai-config#6883).
ACTIONS = {"slug": "github-actions"}
kept = [ann(f"letter {i}\nsecond line", level="failure") for i in range(10)]
anns = kept + [ann("w", level="warning")]
full_log = "\n".join([f"2026-12-17T00:00:00Z ##[error]letter {i}" for i in range(12)]
                    + ["2026-12-17T00:00:00Z ##[warning]w", "2026-12-17T00:00:00Z a plain line"])
check("a run at the cap at one level is capped; one below it, or not an Actions job, is not",
      alog.capped({"app": ACTIONS}, anns) and not alog.capped({"app": ACTIONS}, anns[1:])
      and not alog.capped({"app": {"slug": "other"}}, anns))
check("log_only counts what the log prints beyond the annotations",
      dict(alog.log_only(full_log, anns)) == {("failure", "letter 10"): 1, ("failure", "letter 11"): 1})
check("a script line the log echoes is no finding",
      not alog.log_only('2026-12-17T00:00:00Z \x1b[36;1m  echo "##[error]bad"\x1b[0m', []))
check("a problem matcher's annotation accounts for the whole line it was cut from",
      dict(alog.log_only("\n".join(["##[error]a.ts(1,2): error TS1005: semicolon expected."] * 3),
                         [ann("semicolon expected.", level="failure")] * 2))
      == {("failure", "a.ts(1,2): error TS1005: semicolon expected."): 1})


check("the job id comes from the run's URL, else from its own id",
      alog.job_id({"id": 5, "details_url": "https://github.com/o/r/actions/runs/1/job/77"}) == 77
      and alog.job_id({"id": 5, "details_url": "https://x.org"}) == 5)
asked = []
with contextlib.redirect_stdout(io.StringIO()):
    alog.read_extra("o/r", {"id": 5, "details_url": "https://github.com/o/r/actions/runs/1/job/77"}, [],
                    log=lambda repo, job: asked.append(job) or "")
check("the log is asked for by that job id", asked == [77])


def run_capped(log, cache_dir=None):
    api, _ = fake_api({61: anns})

    def with_app(path):
        data = api(path)
        if "/commits/" in path:
            data = {"check_runs": [dict(r, app=ACTIONS, name="lint") for r in data["check_runs"]]}
        return data
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = bra.main(["--repo", "o/r", "--sha", "a" * 40], api=with_app, sleep=lambda s: None, log=log, cache_dir=cache_dir)
    return code, out.getvalue(), err.getvalue()


code, out, err = run_capped(lambda repo, job: full_log)
check("a capped run lists the log's extra findings and is still read",
      code == 0 and "[LOG ONLY: run 61 (lint)] letter 11" in out and out.strip().splitlines()[-1] == "61")


def no_log(repo, job):
    raise alog.LogError("HTTP 410")


code, out, err = run_capped(no_log)
check("a capped run whose log cannot be read is listed, with a NOTE",
      code == 0 and "NOTE: run 61" in err and "HTTP 410" in err and out.strip().splitlines()[-1] == "61")
with tempfile.TemporaryDirectory() as cache:
    first = run_capped(lambda repo, job: full_log, cache)
    check("a cached re-read of a capped run needs no log", run_capped(no_log, cache) == first and first[0] == 0)

# The cache keyed by check-run id (ai-config#6032).
with tempfile.TemporaryDirectory() as cache:
    api, calls = fake_api(RUNS)
    first = run([], api, cache_dir=cache)
    api, calls = fake_api(RUNS)
    second = run([], api, cache_dir=cache)
    check("a cached re-read spends no annotation or rate-limit calls and gives the same answer",
          first[0] == 0 and second[1] == first[1]
          and not any("/annotations" in c or c == "rate_limit" for c in calls))
    path = Path(cache) / "o__r" / "14.json"
    path.write_text(json.dumps([ann("x")] * 149), encoding="utf-8")
    api, calls = fake_api(RUNS)
    code, out, err = run([], api, cache_dir=cache)
    check("a cached copy whose count disagrees is ignored and replaced by a live read",
          code == 0 and any("/check-runs/14/annotations" in c for c in calls)
          and len(json.loads(path.read_text(encoding="utf-8"))) == 150)
    api, calls = fake_api({41: [ann("y")]}, status={41: "in_progress"})
    run([], api, cache_dir=cache)
    api, calls = fake_api({42: [ann("y"), ann("z")]}, report={42: 3})
    run([], api, cache_dir=cache)
    check("an unfinished run and a short read are never cached",
          not (Path(cache) / "o__r" / "41.json").exists()
          and not (Path(cache) / "o__r" / "42.json").exists())

print(f"\n{passes} passed, {failures} failed")
raise SystemExit(1 if failures else 0)

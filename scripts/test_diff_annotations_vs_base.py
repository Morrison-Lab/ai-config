#!/usr/bin/env python3
"""Tests for diff-annotations-vs-base.py; the fake API pages like GitHub."""
import contextlib
import importlib.util
import io
import tempfile
import threading
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "dav", Path(__file__).parent / "diff-annotations-vs-base.py")
dav = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dav)

passes = failures = 0


def check(name, condition):
    global passes, failures
    print(("PASS: " if condition else "FAIL: ") + name)
    passes += bool(condition)
    failures += not condition


def ann(msg, path=".github", level="failure"):
    return {"annotation_level": level, "path": path, "message": msg}


def fake_api(commits, report_runs=None, report_anns=None, status="completed", calls=None):
    """commits: {sha: [(run name, [annotations])]}; ids are assigned here."""
    runs, anns, rid = {}, {}, 1000
    for sha, spec_runs in commits.items():
        runs[sha] = []
        for name, items in spec_runs:
            rid += 1
            count = len(items) if report_anns is None else report_anns
            runs[sha].append({"id": rid, "name": name, "status": status,
                              "output": {"annotations_count": count}})
            anns[rid] = items

    def api(path):
        if calls is not None:
            calls.append(path)
        query = dict(kv.split("=") for kv in path.split("?")[1].split("&"))
        page, per = int(query["page"]), int(query["per_page"])
        window = slice((page - 1) * per, page * per)
        if "/commits/" in path:
            sha = path.split("/commits/")[1].split("/")[0]
            total = len(runs[sha]) if report_runs is None else report_runs
            return {"total_count": total, "check_runs": runs[sha][window]}
        return anns[int(path.split("/check-runs/")[1].split("/")[0])][window]
    return api


def run(argv, api, cache_dir=None):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = dav.main(argv, api=api, cache_dir=cache_dir)
    return code, out.getvalue()


ARGS = ["--repo", "o/r", "--base", "b" * 40, "--head", "a" * 40]

# An unfinished Dependabot updater run does not hold the comparison (ai-config#6776).
for name, want in (("Dependabot", 0), ("lint", 2)):
    base_api = fake_api({"b" * 40: [("a", [ann("x")]), (name, [])], "a" * 40: [("a", [ann("x")])]})

    def one_pending(path, name=name, base_api=base_api):
        data = base_api(path)
        if "/commits/" in path:
            data["check_runs"] = [dict(r, status="in_progress") if r["name"] == name else r
                                  for r in data["check_runs"]]
        return data
    code, out = run(ARGS, one_pending)
    check(f"an unfinished {name} run on the base exits {want}",
          code == want and ("skipped 1 unfinished Dependabot" in out) == (want == 0))

    def left_behind(path, name=name, one_pending=one_pending):
        data = one_pending(path)
        if "/commits/" in path:
            data["check_runs"] = [dict(r, conclusion="success", completed_at="2026-12-27T23:21:45Z")
                                  for r in data["check_runs"]]
        return data
    code, out = run(ARGS, left_behind)
    check(f"a {name} run GitHub left in_progress after it ended is compared (ai-config#5637)",
          code == 0 and "skipped" not in out)

# A run at GitHub's cap is compared by its log too (ai-config#6883).
tenfold = [ann(f"kept {i}") for i in range(10)]
capped_api = fake_api({"b" * 40: [("lint", tenfold)], "a" * 40: [("lint", tenfold)]})


def actions_api(path):
    data = capped_api(path)
    if "/commits/" in path:
        data["check_runs"] = [dict(r, app={"slug": "github-actions"}) for r in data["check_runs"]]
    return data


def run_log(head_line, unread=False):
    def log(repo, job):
        if unread:
            raise dav.annotation_log.LogError("HTTP 410")
        lines = [f"##[error]kept {i}" for i in range(10)] + ["##[error]past the cap"]
        return "\n".join(lines + ([head_line] if job == 1002 else []))
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = dav.main(ARGS, api=actions_api, log=log)
    return code, out.getvalue()


check("the same findings past the cap on both commits match", run_log("")[0] == 0)
code, out = run_log("##[error]a new one")
check("a new finding past the cap differs", code == 1 and "+head 1 log: a new one" in out)
check("a capped run whose log cannot be read differs", run_log("", unread=True)[0] == 1)

# Same 150 runs in a different order: page 1 alone covers different subsets.
many = [(f"job-{i}", [ann(f"err {i}")]) for i in range(150)]
code, out = run(ARGS, fake_api({"b" * 40: many, "a" * 40: many[::-1]}))
check("every page of check runs is read", code == 0 and "150 runs" in out)

big = [ann(f"line {i}") for i in range(250)]
lint = {"b" * 40: [("lint", big)], "a" * 40: [("lint", big[:249] + [ann("new")])]}
code, out = run(ARGS, fake_api(lint))
check("every page of annotations is read", "250 annotations" in out)
check("a changed annotation on page 3 is untraced", code == 1 and "+head 1" in out)
code, out = run(ARGS + ["--explained", "lint"], fake_api(lint))
check("--explained traces a named difference", code == 0 and "(explained)" in out)

base = [("lock", [ann("waited for /tmp/tmp.rMPYwP4ngD/lock")]),
        ("drops", [ann("Merge d698235d3b56 dropped 1 line")]),
        ("orphans", [ann("orphan-# unused", path="fx/orphan-42911084766.png")])]
head = [("lock", [ann("waited for /tmp/tmp.jS4UtPnKW3/lock")]),
        ("drops", [ann("Merge 4db68a868bcd dropped 1 line")]),
        ("orphans", [ann("orphan-# unused", path="fx/orphan-42912425115.png")])]
code, out = run(ARGS, fake_api({"b" * 40: base, "a" * 40: head}))
check("the three gha#1825 run-to-run values normalize away", code == 0)

delay = "transient error. Retrying in {} (attempt 2/3)..."
code, out = run(ARGS, fake_api({"b" * 40: [("retry", [ann(delay.format("10.20s"))])],
                                "a" * 40: [("retry", [ann(delay.format("10.71s"))])]}))
check("a retry delay normalizes away (ai-config#6972, gha#2564)", code == 0)
check("a count still differs (ai-config#6972)",
      dav.normalize("open issues: 345", dav.DEFAULT_NORMALIZERS)
      != dav.normalize("open issues: 342", dav.DEFAULT_NORMALIZERS))
check("a changed timeout still differs (ai-config#6972)",
      dav.normalize("timeout 5s", dav.DEFAULT_NORMALIZERS)
      != dav.normalize("timeout 300s", dav.DEFAULT_NORMALIZERS))

check("a hex-letter word is not read as a sha",
      dav.normalize("added faced decade", dav.DEFAULT_NORMALIZERS) == "added faced decade")

code, out = run(ARGS + ["--levels", "failure"],
                fake_api({"b" * 40: [("x", [ann("w", level="warning")])],
                          "a" * 40: [("x", [])]}))
check("levels outside --levels are not compared", code == 0)

code, out = run(ARGS, fake_api({"b" * 40: [("x", [])], "a" * 40: [("x", [])]},
                               report_runs=5))
check("a short check-run read exits 2", code == 2 and "incomplete read" in out)

code, out = run(ARGS, fake_api({"b" * 40: [("x", [ann("e")])], "a" * 40: [("x", [ann("e")])]},
                               report_anns=3))
check("a short annotation read exits 2", code == 2 and "incomplete read" in out)

code, out = run(ARGS, fake_api({"b" * 40: [("x", [ann("e")])], "a" * 40: []}))
check("a run name missing on head is a difference", code == 1 and "-head 1" in out)

code, out = run(ARGS + ["--levels", "failures"], fake_api({"b" * 40: [], "a" * 40: []}))
check("an unknown level exits 2 instead of comparing nothing", code == 2)
code, out = run(ARGS, fake_api({"b" * 40: [("x", [])], "a" * 40: [("x", [])]},
                               status="in_progress"))
check("a run not yet completed exits 2", code == 2 and "not completed" in out)

drift = {"b" * 40: [("x", [ann("used 31 MB")])], "a" * 40: [("x", [ann("used 47 MB")])]}
check("--normalize hides a value you name",
      run(ARGS, fake_api(drift))[0] == 1
      and run(ARGS + ["--normalize", r"\d+ MB"], fake_api(drift))[0] == 0)

ids = {"b" * 40: [("x", [ann("size 1234567890")])],
       "a" * 40: [("x", [ann("size 1234567891")])]}
check("--no-default-normalizers keeps a large number",
      run(ARGS, fake_api(ids))[0] == 0
      and run(ARGS + ["--no-default-normalizers"], fake_api(ids))[0] == 1)


def failing_api(path):
    raise dav.ReadError(f"gh api {path} failed: HTTP 502")


code, out = run(ARGS, failing_api)
check("a failed gh call exits 2", code == 2 and "HTTP 502" in out)

# The base tip is read once across PRs through the cache (ai-config#6032).
with tempfile.TemporaryDirectory() as cache:
    calls = []
    shared = {"b" * 40: [("lint", [ann("e")])], "a" * 40: [("lint", [ann("e")])]}
    api = fake_api(shared, calls=calls)
    first = run(ARGS, api, cache)
    n_first = sum("/annotations" in c for c in calls)
    second = run(ARGS, api, cache)
    check("a second comparison of the same commits reads no annotations",
          first[0] == 0 and second == first and n_first == 2
          and sum("/annotations" in c for c in calls) == n_first)

# Check runs are read READERS at a time, in a fixed order (ai-config#7759).
shared = {sha * 40: [(f"job {i}", [ann(f"e{i}")]) for i in range(dav.READERS)] for sha in "ab"}
plain_api = fake_api(shared)
meeting = threading.Barrier(dav.READERS)


def meeting_api(path):
    if "/annotations" in path:
        meeting.wait(timeout=20)  # raises unless READERS reads are in flight together
    return plain_api(path)


check("annotation reads run at the same time, with the same answer",
      run(ARGS, meeting_api) == run(ARGS, plain_api))

many_calls = []
many_api = fake_api({"b" * 40: [(f"job {i}", [ann("e")]) for i in range(90)], "a" * 40: []},
                    calls=many_calls)


def refusing_api(path):
    data = many_api(path)
    if "/annotations" in path:
        time.sleep(0.02)  # as a real read takes time, the first failure is seen before the rest start
        raise dav.ReadError("HTTP 403")
    return data


code, out = run(ARGS, refusing_api)
check("a failed annotation read exits 2 and drops the reads still waiting",
      code == 2 and "HTTP 403" in out
      and sum("/annotations" in c for c in many_calls) < 90)

print(f"\n{passes} passed, {failures} failed")
raise SystemExit(1 if failures else 0)

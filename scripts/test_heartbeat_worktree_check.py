#!/usr/bin/env python3
"""Tests for heartbeat-worktree-check.py, in throwaway repositories."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()
SCRIPT = os.path.join(HERE, "heartbeat-worktree-check.py")
REPORT = "2026-11-04T17:00:00-08:00"


def commit(repo, subject, when):
    """An empty commit in REPO, committed at WHEN."""
    env = dict(os.environ, GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when)
    subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "commit", "-q", "--allow-empty", "-m", subject], check=True, env=env)


def check(*items):
    """The script's exit code and output for ITEMS."""
    done = subprocess.run([sys.executable, SCRIPT, *items], capture_output=True,
                          encoding="utf-8", errors="replace", check=False)
    return done.returncode, done.stdout + done.stderr


def main():
    """Run the cases; 1 when any fails."""
    with tempfile.TemporaryDirectory() as tmp:
        origin, clone, lone = (os.path.join(tmp, name) for name in ("origin", "a=b", "lone"))
        subprocess.run(["git", "init", "-q", "-b", "main", origin], check=True)
        commit(origin, "on main", "2026-11-04T18:00:00-08:00")
        subprocess.run(["git", "clone", "-q", "-b", "main", origin, clone], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", lone], check=True)
        commit(lone, "only here", "2026-11-04T16:00:00-08:00")
        untouched = check(f"{clone}={REPORT}")
        commit(clone, "before the report", "2026-11-04T16:59:00-08:00")
        reported = check(f"{clone}={REPORT}")
        never = check(f"{clone}=never")
        commit(clone, "after the report", "2026-11-04T17:07:53-08:00")
        late = check(f"{clone}={REPORT}", f"{lone}={REPORT}")
        same_moment_utc = check(f"{clone}=2026-11-05T01:07:53Z")
        cases = {
            "main's own later commit is not the agent's": untouched[0] == 0,
            "a commit before the report is covered": reported[0] == 0,
            "with never, every branch commit counts": never[0] == 1 and "before the report" in never[1]
                and "on main" not in never[1],
            "a commit after the report is listed": late[0] == 1 and "after the report" in late[1]
                and "before the report" not in late[1] and "1 of 2 worktree(s)" in late[1],
            "a time in UTC is read as the same moment": same_moment_utc[0] == 0,
            "a time with no offset is refused": check(f"{clone}=2026-11-04T17:00:00")[0] == 2,
            "an argument with no time is refused": check(origin)[0] == 2,
            "a path that is not a repository is refused": check(f"{tmp}={REPORT}")[0] == 2,
            "never needs a default branch to compare with": check(f"{lone}=never")[0] == 2,
        }
    failed = [name for name, passed in cases.items() if not passed]
    for name in failed:
        print(f"FAIL: {name}")
    print(f"{len(cases)} checks, {len(failed)} failure(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

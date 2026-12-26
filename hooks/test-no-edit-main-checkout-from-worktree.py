#!/usr/bin/env python3
"""Tests for no-edit-main-checkout-from-worktree.py (ai-config#1765).

Every case runs the hook as a subprocess against real `git worktree`
fixtures, because the hook reads `.git` files and directories and a mocked
layout would test the mock.
The QUIET cases carry the weight: a guard that denies an edit in the session's
own worktree, or in an unrelated repository, would be switched off within a day.

Run: python3 hooks/test-no-edit-main-checkout-from-worktree.py
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = pathlib.Path(__file__).resolve().parent / "no-edit-main-checkout-from-worktree.py"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def git(cwd: pathlib.Path, *args: str) -> None:
    subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True)


def make_repo(path: pathlib.Path) -> None:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    (path / "a.txt").write_text("x\n", encoding="utf-8")
    git(path, "add", "a.txt")
    git(path, "commit", "-q", "-m", "init")


def run_hook(tool: str, tool_input, cwd, extra_env=None):
    payload = {"tool_name": tool, "tool_input": tool_input, "cwd": str(cwd)}
    env = {k: v for k, v in os.environ.items() if k != "ALLOW_MAIN_CHECKOUT_EDIT"}
    env.update(extra_env or {})
    proc = subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(payload),
        capture_output=True, text=True, env=env,
    )
    return proc.returncode, proc.stdout, proc.stderr


def decision(out: str):
    if not out.strip():
        return None
    return json.loads(out)["hookSpecificOutput"].get("permissionDecision")


def main() -> int:
    failures = 0
    ran = 0

    def check(label: str, ok: bool, detail: str = "") -> None:
        nonlocal failures, ran
        ran += 1
        if ok:
            print(f"OK   {label}")
        else:
            print(f"::error::{label} {detail}", file=sys.stderr)
            failures += 1

    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(os.path.realpath(tmp))
        main_repo = root / "repo"
        make_repo(main_repo)
        wt = root / "wt" / "task"
        sibling = root / "wt" / "other"
        git(main_repo, "worktree", "add", "-q", "-b", "task", str(wt))
        git(main_repo, "worktree", "add", "-q", "-b", "other", str(sibling))
        unrelated = root / "unrelated"
        make_repo(unrelated)
        (main_repo / "sub").mkdir()
        # A submodule-style `.git` file: points at `.git/modules`, not a worktree.
        subm = root / "subm"
        subm.mkdir()
        (subm / ".git").write_text(
            f"gitdir: {main_repo}/.git/modules/subm\n", encoding="utf-8"
        )

        # --- DENY: the incident and its variants -------------------------
        for tool, key in (("Edit", "file_path"), ("Write", "file_path"),
                          ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path")):
            rc, out, err = run_hook(tool, {key: str(main_repo / "a.txt")}, wt)
            check(f"denies {tool} on a main-checkout file",
                  rc == 0 and decision(out) == "deny", f"rc={rc} out={out!r} err={err!r}")

        rc, out, _ = run_hook("Write", {"file_path": str(main_repo / "sub" / "new.txt")}, wt)
        check("denies a NEW file in a main-checkout subdirectory",
              decision(out) == "deny", out)
        rc, out, _ = run_hook("Write", {"file_path": str(main_repo / "no" / "such" / "dir" / "f")}, wt)
        check("denies a file under directories that do not exist yet",
              decision(out) == "deny", out)
        rc, out, _ = run_hook("Edit", {"file_path": os.path.relpath(main_repo / "a.txt", wt)}, wt)
        check("denies a relative path that climbs into the main checkout",
              decision(out) == "deny", out)
        rc, out, _ = run_hook("Edit", {"file_path": str(main_repo / "a.txt")}, wt)
        check("denies from the worktree root", decision(out) == "deny", out)
        (wt / "deep").mkdir()
        rc, out, _ = run_hook("Edit", {"file_path": str(main_repo / "a.txt")}, wt / "deep")
        check("denies when the session cwd is a subdirectory of the worktree",
              decision(out) == "deny", out)
        link = root / "link.txt"
        link.symlink_to(main_repo / "a.txt")
        rc, out, _ = run_hook("Edit", {"file_path": str(link)}, wt)
        check("denies a symlink that resolves into the main checkout",
              decision(out) == "deny", out)

        rc, out, _ = run_hook("Edit", {"file_path": str(main_repo / "a.txt")}, wt)
        reason = json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
        check("reason names the same file under the worktree",
              str(wt / "a.txt") in reason, reason)
        check("reason names the override", "ALLOW_MAIN_CHECKOUT_EDIT=1" in reason, reason)

        # --- QUIET: the cases that keep the guard switched on -------------
        quiet = [
            ("an edit in the session's own worktree", "Edit", {"file_path": str(wt / "a.txt")}, wt),
            ("a relative path inside the worktree", "Edit", {"file_path": "a.txt"}, wt),
            ("a new file in the worktree", "Write", {"file_path": str(wt / "n" / "f.txt")}, wt),
            ("an edit in a sibling worktree", "Edit", {"file_path": str(sibling / "a.txt")}, wt),
            ("an edit in an unrelated repository", "Edit", {"file_path": str(unrelated / "a.txt")}, wt),
            ("an edit outside any repository", "Write", {"file_path": str(root / "loose.txt")}, wt),
            ("a session in the main checkout editing it", "Edit", {"file_path": str(main_repo / "a.txt")}, main_repo),
            ("a session in the main checkout editing a worktree", "Edit", {"file_path": str(wt / "a.txt")}, main_repo),
            ("a session in a submodule-style checkout", "Edit", {"file_path": str(main_repo / "a.txt")}, subm),
            ("a session outside any repository", "Edit", {"file_path": str(main_repo / "a.txt")}, root),
            ("a tool the hook does not guard", "Read", {"file_path": str(main_repo / "a.txt")}, wt),
            ("an edit with no path", "Edit", {}, wt),
        ]
        for label, tool, tool_input, cwd in quiet:
            rc, out, err = run_hook(tool, tool_input, cwd)
            check(f"quiet: {label}", rc == 0 and not out.strip() and not err.strip(),
                  f"rc={rc} out={out!r} err={err!r}")

        rc, out, _ = run_hook("Edit", {"file_path": str(main_repo / "a.txt")}, wt,
                              {"ALLOW_MAIN_CHECKOUT_EDIT": "1"})
        check("quiet: ALLOW_MAIN_CHECKOUT_EDIT=1 lifts the deny", not out.strip(), out)
        rc, out, _ = run_hook("Edit", {"file_path": str(main_repo / "a.txt")}, wt,
                              {"ALLOW_MAIN_CHECKOUT_EDIT": "0"})
        check("ALLOW_MAIN_CHECKOUT_EDIT=0 does not lift the deny",
              decision(out) == "deny", out)

        # --- Fail open on malformed input ---------------------------------
        for bad in ("not-a-dict", 42, ["a"], None):
            rc, out, err = run_hook("Edit", bad, wt)
            check(f"fail open: non-dict tool_input {type(bad).__name__}",
                  rc == 0 and not out.strip() and not err.strip(), f"{rc} {out!r} {err!r}")
        for bad_payload in ("", "{", "[]", "null"):
            proc = subprocess.run([sys.executable, str(HOOK)], input=bad_payload,
                                  capture_output=True, text=True)
            check(f"fail open: payload {bad_payload!r}",
                  proc.returncode == 0 and not proc.stdout.strip() and not proc.stderr.strip(),
                  f"{proc.returncode} {proc.stdout!r} {proc.stderr!r}")
        rc, out, err = run_hook("Edit", {"file_path": str(main_repo / "a.txt")}, root / "gone")
        check("fail open: cwd does not exist", rc == 0 and not out.strip() and not err.strip(),
              f"{rc} {out!r} {err!r}")

        # A worktree whose main checkout was deleted: `.git` file dangling.
        dangling = root / "dangling"
        dangling.mkdir()
        (dangling / ".git").write_text(
            "gitdir: /nonexistent/.git/worktrees/x\n", encoding="utf-8"
        )
        rc, out, err = run_hook("Edit", {"file_path": str(dangling / "f")}, dangling)
        check("fail open: dangling worktree pointer", rc == 0 and not out.strip() and not err.strip(),
              f"{rc} {out!r} {err!r}")

    if failures:
        print(f"::error::{failures} of {ran} case(s) failed", file=sys.stderr)
        return 1
    print(f"All {ran} no-edit-main-checkout-from-worktree cases passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

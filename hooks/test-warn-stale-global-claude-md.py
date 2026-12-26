#!/usr/bin/env python3
"""Test the warn-stale-global-claude-md SessionStart hook (ai-config#6430).

Each case builds a throwaway origin and clone, links a fake
`~/.claude/CLAUDE.md` into the clone, and runs the hook with
AI_CONFIG_CLAUDE_HOME pointing at the fake home.

Case S1 is the 2026-12-03 incident's shape: the clone sits on a feature
branch while origin/main has moved on.

Run:  python3 hooks/test-warn-stale-global-claude-md.py \\
          hooks/warn-stale-global-claude-md.py
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1])
ENV = {k: v for k, v in os.environ.items()
       if (not k.startswith("GIT_") or k == "GIT_EXEC_PATH")
       and k != "AI_CONFIG_NO_AUTO_REFRESH"}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
FAILURES = []


def git(cwd, *args):
    subprocess.run(
        ["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, env=ENV,
    )


def out(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], check=True,
                          capture_output=True, text=True, env=ENV).stdout.strip()


def commit(cwd, text):
    with open(os.path.join(cwd, "CLAUDE.md"), "w", encoding="utf-8") as handle:
        handle.write(text)
    git(cwd, "add", "CLAUDE.md")
    git(cwd, "commit", "-q", "-m", text)


def build(tmp):
    """Return (origin, work, home) with the work checkout current on main."""
    origin = os.path.join(tmp, "origin")
    work = os.path.join(tmp, "work")
    home = os.path.join(tmp, "home")
    os.makedirs(origin)
    os.makedirs(home)
    git(origin, "init", "-q", "-b", "main")
    commit(origin, "v1")
    subprocess.run(["git", "clone", "-q", "-b", "main", origin, work], check=True,
                   capture_output=True, env=ENV)
    return origin, work, home


def run(home, via="AI_CONFIG_CLAUDE_HOME", stdin="{}"):
    env = {k: v for k, v in ENV.items()
           if k not in ("AI_CONFIG_CLAUDE_HOME", "CLAUDE_CONFIG_DIR")}
    env[via] = home
    proc = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True,
                          text=True, env=env, timeout=30)
    if proc.returncode != 0:
        FAILURES.append(f"hook exited {proc.returncode}: {proc.stderr}")
        return ""
    if not proc.stdout.strip():
        return ""
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    if out.get("hookEventName") != "SessionStart":
        FAILURES.append(f"hookEventName is {out.get('hookEventName')!r}")
    return out["additionalContext"]


def expect(name, text, want_warn, needle=None):
    warned = bool(text)
    if warned != want_warn:
        FAILURES.append(f"{name}: warned={warned}, expected {want_warn}: {text!r}")
    elif needle and needle not in text:
        FAILURES.append(f"{name}: missing {needle!r} in {text!r}")
    else:
        print(f"ok   {name}")


def link(home, target):
    os.symlink(target, os.path.join(home, "CLAUDE.md"))


def case_current():
    with tempfile.TemporaryDirectory() as tmp:
        _, work, home = build(tmp)
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("C1 current main is silent", run(home), False)


def case_behind():
    with tempfile.TemporaryDirectory() as tmp:
        origin, work, home = build(tmp)
        commit(origin, "v2")
        commit(origin, "v3")
        git(work, "fetch", "-q")
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("B1 main behind origin warns with count", run(home), True,
               "2 commit(s) behind `origin/main`")


def case_feature_branch():
    with tempfile.TemporaryDirectory() as tmp:
        origin, work, home = build(tmp)
        git(work, "switch", "-q", "-c", "guard/old")
        commit(origin, "v2")
        git(work, "fetch", "-q")
        link(home, os.path.join(work, "CLAUDE.md"))
        text = run(home)
        expect("S1 feature branch behind main warns", text, True, "switch main")
        expect("S1 names the branch", text, True, "`guard/old`")


def case_feature_branch_not_behind():
    with tempfile.TemporaryDirectory() as tmp:
        _, work, home = build(tmp)
        git(work, "switch", "-q", "-c", "topic")
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("S2 off main but not behind still warns", run(home), True,
               "0 commit(s) behind")


def case_not_a_checkout():
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        with open(os.path.join(home, "CLAUDE.md"), "w", encoding="utf-8") as handle:
            handle.write("plain file")
        expect("N1 plain file outside git is silent", run(home), False)


def case_missing():
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        expect("N2 no CLAUDE.md is silent", run(home), False)


def case_no_origin():
    with tempfile.TemporaryDirectory() as tmp:
        repo = os.path.join(tmp, "repo")
        home = os.path.join(tmp, "home")
        os.makedirs(repo)
        os.makedirs(home)
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "v1")
        git(repo, "switch", "-q", "-c", "topic")
        link(home, os.path.join(repo, "CLAUDE.md"))
        expect("N3 checkout with no origin ref is silent", run(home), False)


def case_detached():
    with tempfile.TemporaryDirectory() as tmp:
        _, work, home = build(tmp)
        git(work, "switch", "-q", "--detach")
        link(home, os.path.join(work, "CLAUDE.md"))
        text = run(home)
        expect("D1 detached HEAD warns", text, True, "detached HEAD")
        expect("D1 detached advice names the commits", text, True, "on a branch")


def case_master_default():
    with tempfile.TemporaryDirectory() as tmp:
        origin = os.path.join(tmp, "origin")
        work = os.path.join(tmp, "work")
        home = os.path.join(tmp, "home")
        os.makedirs(origin)
        os.makedirs(home)
        git(origin, "init", "-q", "-b", "master")
        commit(origin, "v1")
        subprocess.run(["git", "clone", "-q", "-b", "master", origin, work], check=True,
                       capture_output=True, env=ENV)
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("M1 current on a master default is silent", run(home), False)
        commit(origin, "v2")
        git(work, "fetch", "-q")
        expect("M2 behind origin/master warns", run(home), True, "`origin/master`")


def case_ahead():
    with tempfile.TemporaryDirectory() as tmp:
        _, work, home = build(tmp)
        commit(work, "local")
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("A1 main ahead of origin is silent", run(home), False)


def case_untracked_in_repo():
    with tempfile.TemporaryDirectory() as tmp:
        _, work, _ = build(tmp)
        git(work, "switch", "-q", "-c", "topic")
        home = os.path.join(work, "dot-claude")
        os.makedirs(home)
        with open(os.path.join(home, "CLAUDE.md"), "w", encoding="utf-8") as handle:
            handle.write("untracked")
        expect("U1 untracked file inside a stale repo is silent", run(home), False)


def case_config_dir():
    with tempfile.TemporaryDirectory() as tmp:
        _, work, home = build(tmp)
        git(work, "switch", "-q", "-c", "topic")
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("E1 CLAUDE_CONFIG_DIR is honoured", run(home, via="CLAUDE_CONFIG_DIR"),
               True, "`topic`")


def case_unknown_count_on_default():
    """R1: on the default branch, a failed count is not staleness (agy review)."""
    with tempfile.TemporaryDirectory() as tmp:
        _, work, home = build(tmp)
        # A ref that verifies but that rev-list cannot walk: a commit whose
        # parent object does not exist. (A blob ref is ignored by rev-list,
        # which counts 0, so it would not reach the failure path.)
        tree = out(work, "rev-parse", "HEAD^{tree}")
        body = (f"tree {tree}\nparent {'1' * 40}\n"
                "author t <t@example.invalid> 0 +0000\n"
                "committer t <t@example.invalid> 0 +0000\n\nbroken\n")
        broken = subprocess.run(
            ["git", "-C", work, "hash-object", "-t", "commit", "-w", "--stdin"],
            # Bytes: text mode writes CRLF on Windows, which git refuses here.
            input=body.encode(), check=True, capture_output=True, env=ENV,
        ).stdout.decode().strip()
        git(work, "update-ref", "refs/remotes/origin/main", broken)
        if subprocess.run(["git", "-C", work, "rev-list", "--count",
                           "HEAD..refs/remotes/origin/main"],
                          capture_output=True, env=ENV).returncode == 0:
            FAILURES.append("R1 fixture: rev-list did not fail")
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("R1 unknown count on main is silent", run(home), False)
        git(work, "switch", "-q", "-c", "topic")
        expect("R2 unknown count off main still warns", run(home), True,
               "an unknown number of")


def case_no_origin_head_and_spaces():
    with tempfile.TemporaryDirectory() as tmp:
        spaced = os.path.join(tmp, "with space")
        os.makedirs(spaced)
        origin, work, home = build(spaced)
        git(work, "remote", "set-head", "origin", "-d")
        commit(origin, "v2")
        git(work, "fetch", "-q")
        link(home, os.path.join(work, "CLAUDE.md"))
        text = run(home)
        expect("H1 unset origin/HEAD falls back to main", text, True,
               "1 commit(s) behind `origin/main`")
        # The message itself contains an apostrophe ("Claude Code's"), so
        # assert the whole quoted command, not just a quote character.
        quoted = shlex.quote(os.path.realpath(work))
        expect("H2 path with a space is quoted", text, True,
               f"git -C {quoted} pull --ff-only")


def case_broken_symlink_and_bad_stdin():
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        link(home, os.path.join(tmp, "nowhere", "CLAUDE.md"))
        expect("N4 broken symlink is silent", run(home, stdin="not json"), False)


def dedicated(tmp):
    """Return (origin, worktree, home): a detached `ai-config-global` one commit behind."""
    origin, work, home = build(tmp)
    top = os.path.join(tmp, "ai-config-global")
    git(work, "worktree", "add", "-q", "--detach", top, "origin/main")
    link(home, os.path.join(top, "CLAUDE.md"))
    commit(origin, "v2")
    return origin, top, home


def expect_head(name, top, origin, same):
    if (out(top, "rev-parse", "HEAD") == out(origin, "rev-parse", "HEAD")) != same:
        FAILURES.append(f"{name}: HEAD {'did not move' if same else 'moved'}")
    else:
        print(f"ok   {name}")


def case_dedicated_refreshes():
    with tempfile.TemporaryDirectory() as tmp:
        origin, top, home = dedicated(tmp)
        expect("G1 a dedicated worktree is updated", run(home), True, "was 1 commit(s) behind")
        expect_head("G1 HEAD is origin's tip", top, origin, True)
        expect("G2 a current dedicated worktree is silent", run(home), False)
        with open(os.path.join(top, "CLAUDE.md"), "a", encoding="utf-8") as handle:
            handle.write("edit")
        expect("G2 a changed file in a current one is silent", run(home), False)
        os.rename(origin, origin + "-gone")
        expect("G3 a failed fetch is reported", run(home), True, "could not be fetched")


def case_dedicated_kept():
    def dirty(top):
        with open(os.path.join(top, "CLAUDE.md"), "a", encoding="utf-8") as handle:
            handle.write("edit")

    def rebasing(top):
        os.makedirs(os.path.join(out(top, "rev-parse", "--absolute-git-dir"), "rebase-merge"))

    def untracked_in_the_way(top):
        with open(os.path.join(top, "NEW.md"), "w", encoding="utf-8") as handle:
            handle.write("mine")

    for name, spoil, needle in (
        ("a changed file", dirty, "a tracked file in it is changed"),
        ("a commit of its own", lambda top: commit(top, "own"), "not known to be contained"),
        ("a rebase under way", rebasing, "a rebase, merge or bisect"),
        ("an untracked file in the way", untracked_in_the_way, "`git checkout` failed"),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            origin, top, home = dedicated(tmp)
            with open(os.path.join(origin, "NEW.md"), "w", encoding="utf-8") as handle:
                handle.write("theirs")
            git(origin, "add", "NEW.md")
            git(origin, "commit", "-q", "-m", "new")
            spoil(top)
            before = out(top, "rev-parse", "HEAD"), out(top, "status", "--porcelain")
            expect(f"K1 {name} is reported", run(home), True, needle)
            if before != (out(top, "rev-parse", "HEAD"), out(top, "status", "--porcelain")):
                FAILURES.append(f"K1 {name}: the checkout changed")


def case_dedicated_opt_out_and_name():
    with tempfile.TemporaryDirectory() as tmp:
        origin, top, home = dedicated(tmp)
        ENV["AI_CONFIG_NO_AUTO_REFRESH"] = "1"
        try:
            expect("O1 the opt-out does not fetch", run(home), False)
            git(top, "fetch", "-q", "origin")
            expect("O1 the opt-out is honoured", run(home), True, "AI_CONFIG_NO_AUTO_REFRESH")
        finally:
            del ENV["AI_CONFIG_NO_AUTO_REFRESH"]
        expect_head("O1 HEAD stays", top, origin, False)
        git(top, "switch", "-q", "-c", "topic")
        expect("O2 a branch in it is only reported", run(home), True, "`topic`")
        expect_head("O2 HEAD stays", top, origin, False)


def main():
    for case in (case_dedicated_refreshes, case_dedicated_kept,
                 case_dedicated_opt_out_and_name, case_current, case_behind, case_feature_branch,
                 case_feature_branch_not_behind, case_not_a_checkout,
                 case_missing, case_no_origin, case_detached, case_master_default,
                 case_ahead, case_untracked_in_repo, case_config_dir,
                 case_unknown_count_on_default, case_no_origin_head_and_spaces,
                 case_broken_symlink_and_bad_stdin):
        case()
    for failure in FAILURES:
        print(f"FAIL {failure}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())

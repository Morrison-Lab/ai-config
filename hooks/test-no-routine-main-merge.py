"""Test no-routine-main-merge on real throwaway repos, so git answers.
Run: python3 hooks/test-no-routine-main-merge.py hooks/no-routine-main-merge.py"""
import datetime
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import sh_path, write_fake_exe  # noqa: E402

HOOK = sys.argv[1]
FAILS = []
LAST = [""]  # the deny reason of the latest run, shown when a case fails


def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          cwd=cwd, check=True, capture_output=True,
                          encoding="utf-8").stdout.strip()


def run(command, cwd, tool="Bash", env_extra=None):
    env = dict(os.environ)
    env.pop("MERGE_MAIN_FOR", None)
    env.update(env_extra or {})
    payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, encoding="utf-8")
    if proc.returncode != 0 or not proc.stdout.strip():
        return "allow" if proc.returncode == 0 else "error:" + proc.stderr
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    LAST[0] = out.get("permissionDecisionReason", "")
    return out["permissionDecision"]


def check(name, got, want):
    if got != want:
        FAILS.append(f"{name}: got {got!r}, want {want!r} ({LAST[0][:300]})")
    LAST[0] = ""


def write(path, text="x\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def commit(cwd, path, text, msg):
    write(os.path.join(cwd, path), text)
    git("add", path, cwd=cwd)
    git("commit", "-q", "-m", msg, cwd=cwd)
    return git("rev-parse", "HEAD", cwd=cwd)


with tempfile.TemporaryDirectory() as root:
    origin = os.path.join(root, "origin")
    os.makedirs(origin)
    git("init", "-q", "-b", "main", cwd=origin)
    commit(origin, "a.txt", "a\n", "init")
    commit(origin, "c.txt", "base\n", "add c")
    repo = os.path.join(root, "repo")
    git("clone", "-q", "-b", "main", origin, repo, cwd=root)
    git("switch", "-q", "-c", "pr", cwd=repo)
    commit(repo, "b.txt", "b\n", "pr work")

    # main moves on with content only, so a merge is routine.
    fix = commit(origin, "d.txt", "d\n", "Fix the widget (#42)")
    other = commit(origin, "e.txt", "e\n", "Unrelated content (#43)")
    git("fetch", "-q", "origin", cwd=repo)

    M = " git merge origin/main"
    deny = [  # (b) that does not hold comes last; a value counts only on the merge.
        M[1:], "git merge --no-edit origin/main", "git merge -m 'sync' origin/main 2>&1 | tail -1",
        "git merge refs/remotes/origin/main", "git merge origin", "git merge origin/HEAD",
        "git pull origin main", "git pull --no-rebase origin main", "git -C . merge origin/main",
        "bash -c 'git merge origin/main'", "cd / && cd " + sh_path(repo) + " &&" + M,
        "MERGE_MAIN_FOR='#99'" + M, "MERGE_MAIN_FOR=" + M, "MERGE_MAIN_FOR=1" + M,
        "MERGE_MAIN_FOR=yes" + M, "MERGE_MAIN_FOR=deadbeefdead" + M, "MERGE_MAIN_FOR='#42' true &&" + M]
    allow = [  # Not main (own remote, a feature branch, no-ops), then (b) holding.
        "git pull", "git pull origin pr", "git merge --abort", "git merge --continue",
        "git log origin/main", "echo" + M, "git merge origin/nosuch",
        f"MERGE_MAIN_FOR={fix[:10]}" + M, "MERGE_MAIN_FOR='#42'" + M, "MERGE_MAIN_FOR=42" + M,
        "MERGE_MAIN_FOR=Morrison-Lab/x#42" + M, "MERGE_MAIN_FOR='#42,#43'" + M]
    for command, want in [(c, "deny") for c in deny] + [(c, "allow") for c in allow]:
        check(command, run(command, repo), want)

    # A branch named */main is not main; a bare pull of an origin/main upstream is.
    git("switch", "-q", "-c", "feat/main", "--track", "origin/main", cwd=repo)
    git("switch", "-q", "-c", "ci/master", "pr", cwd=repo)
    git("branch", "-q", "--set-upstream-to=origin/main", cwd=repo)
    for command, want in [("git merge feat/main", "allow"), ("git pull", "deny"),
                          ("git pull origin", "deny"), ("git pull upstream", "allow")]:
        check(command, run(command, repo), want)
    git("switch", "-q", "pr", cwd=repo)
    git("branch", "-D", "-q", "feat/main", "ci/master", cwd=repo)

    # A session-wide value does not pass by default.
    check("env value", run(M[1:], repo, env_extra={"MERGE_MAIN_FOR": "#42"}), "deny")

    # A commit already on the branch is not a reason to merge.
    pr_sha = git("rev-parse", "HEAD", cwd=repo)
    check("commit on branch", run(f"MERGE_MAIN_FOR={pr_sha[:10]}" + M, repo), "deny")

    # FETCH_HEAD holding main is main; holding the PR branch is not.
    git("fetch", "-q", "origin", "main", cwd=repo)
    check("FETCH_HEAD main", run("git merge FETCH_HEAD", repo), "deny")
    check("fetch then FETCH_HEAD", run("git fetch origin main && git merge FETCH_HEAD", repo), "deny")
    git("push", "-q", "origin", "pr", cwd=repo)
    git("fetch", "-q", "origin", "pr", cwd=repo)
    for command in ["git merge FETCH_HEAD", "git fetch origin pr && git merge FETCH_HEAD"]:
        check("own branch: " + command, run(command, repo), "allow")

    # Server-side updates name no reason.
    check("MCP update", run("", repo, tool="mcp__github__update_pull_request_branch"), "deny")
    for command, want in [("gh pr update-branch 12", "deny"), ("gh api repos/o/r/pulls/12", "allow"),
                          ("gh api -X PUT repos/o/r/pulls/12/update-branch", "deny")]:
        check(command, run(command, repo), want)

    # On main itself, pulling main is fine.
    git("switch", "-q", "main", cwd=repo)
    for command in ["git pull origin main", "git merge origin/main"]:
        check("on main: " + command, run(command, repo), "allow")
    git("switch", "-q", "pr", cwd=repo)

    # Already up to date: nothing changes.
    git("merge", "-q", "--no-edit", "origin/main", cwd=repo)
    check("up to date", run("git merge origin/main", repo), "allow")

    # main moved on and nothing has fetched it yet: the local origin/main is an
    # ancestor of HEAD, but a command that fetches first still brings main in.
    commit(origin, "f.txt", "f\n", "Unfetched content (#44)")
    F = "git fetch origin && git merge "
    for command, want in [("git pull origin main", "deny"), ("git merge origin/main", "allow"),
                          ("git fetch origin main && git merge FETCH_HEAD", "deny"),
                          ("git fetch origin main &&" + M, "deny"), (F + "origin", "deny"),
                          (F + "origin/HEAD", "deny"), (F + "FETCH_HEAD", "deny"),
                          ("git fetch && git merge FETCH_HEAD", "deny"),
                          ("git fetch origin pr && git merge FETCH_HEAD", "allow")]:
        check("unfetched: " + command, run(command, repo), want)
    git("branch", "-q", "--set-upstream-to=origin/main", cwd=repo)
    check("unfetched: bare pull", run("git pull", repo), "deny")
    git("branch", "-q", "--unset-upstream", cwd=repo)
    # A single-branch clone has no local origin/main; a pull still fetches it.
    git("update-ref", "-d", "refs/remotes/origin/main", cwd=repo)
    check("no local ref: pull", run("git pull origin main", repo), "deny")

    # (c): main changed a workflow since the merge base.
    commit(origin, ".github/workflows/ci.yml", "on: push\n", "Add CI")
    git("fetch", "-q", "origin", cwd=repo)
    check("workflow drift", run("git merge origin/main", repo), "allow")
    git("merge", "-q", "--no-edit", "origin/main", cwd=repo)

    # (a): a conflict with main.
    commit(repo, "c.txt", "pr side\n", "pr edits c")
    commit(origin, "c.txt", "main side\n", "main edits c")
    git("fetch", "-q", "origin", cwd=repo)
    check("conflict", run("git merge origin/main", repo), "allow")
    check("conflict pull", run("git pull origin main", repo), "deny")  # fetches first

    # origin/HEAD naming another default branch counts as main.
    git("switch", "-q", "-c", "trunk", "main", cwd=origin)
    commit(origin, "t.txt", "t\n", "trunk work")
    git("fetch", "-q", "origin", cwd=repo)
    git("remote", "set-head", "origin", "trunk", cwd=repo)
    git("switch", "-q", "-c", "pr2", "origin/main", cwd=repo)
    commit(repo, "p2.txt", "p\n", "pr2")
    check("origin/HEAD default", run("git merge origin/trunk", repo), "deny")

    # Redirected repository: fail open.
    check("GIT_DIR", run("GIT_DIR=/nonexistent git merge origin/trunk", repo), "allow")

# (d): a stacked PR whose base merged into main and was deleted (ai-config#6001).
with tempfile.TemporaryDirectory() as root:
    origin = os.path.join(root, "origin")
    os.makedirs(origin)
    git("init", "-q", "-b", "main", cwd=origin)
    commit(origin, "a.txt", "a\n", "init")
    git("switch", "-q", "-c", "stackbase", cwd=origin)
    commit(origin, "s.txt", "s\n", "base work")
    git("switch", "-q", "-c", "other", "main", cwd=origin)
    commit(origin, "o.txt", "o\n", "other work")
    git("switch", "-q", "main", cwd=origin)
    repo = os.path.join(root, "repo")
    git("clone", "-q", "-b", "main", origin, repo, cwd=root)
    git("switch", "-q", "-c", "child", "origin/stackbase", cwd=repo)
    commit(repo, "c.txt", "c\n", "child work")
    M = " git merge origin/main"
    git("merge", "-q", "--no-ff", "-m", "Merge pull request #50 from Morrison-Lab/stackbase",
        "stackbase", cwd=origin)
    git("fetch", "-q", "origin", cwd=repo)
    check("base still on remote", run("MERGE_MAIN_FOR=base:stackbase" + M, repo), "deny")
    git("branch", "-q", "-D", "stackbase", cwd=origin)
    git("update-ref", "-d", "refs/remotes/origin/stackbase", cwd=repo)
    for command, want in [("MERGE_MAIN_FOR=base:stackbase" + M, "allow"),
                          (M[1:], "deny"), ("MERGE_MAIN_FOR=base:" + M, "deny"),
                          ("MERGE_MAIN_FOR=base:main" + M, "deny"),
                          ("MERGE_MAIN_FOR=base:HEAD" + M, "deny"),
                          ("MERGE_MAIN_FOR=base:origin/HEAD" + M, "deny"),
                          ("MERGE_MAIN_FOR=base:nosuch" + M, "deny"),
                          ("MERGE_MAIN_FOR=base:other" + M, "deny")]:
        check("deleted base: " + command, run(command, repo), want)
    # A branch deleted without merging is not (d), even with a stale local ref.
    git("branch", "-q", "-D", "other", cwd=origin)
    check("deleted unmerged base", run("MERGE_MAIN_FOR=base:other" + M, repo), "deny")
    # A fast-forward-merged base leaves only a stale tracking ref; it counts when
    # main has it, including for a child stacked on the base's own tip.
    git("switch", "-q", "-c", "sq", "main", cwd=origin)
    commit(origin, "q.txt", "q\n", "ff base")
    git("switch", "-q", "main", cwd=origin)
    git("fetch", "-q", "origin", cwd=repo)
    git("switch", "-q", "-c", "child2", "origin/sq", cwd=repo)
    commit(repo, "c2.txt", "c2\n", "child2 work")
    git("merge", "-q", "--ff-only", "sq", cwd=origin)
    commit(origin, "m.txt", "m\n", "later main work")
    git("fetch", "-q", "origin", cwd=repo)
    git("branch", "-q", "-D", "sq", cwd=origin)
    check("stale ref on main, child on base tip",
          run("MERGE_MAIN_FOR=base:sq" + M, repo), "allow")
    git("switch", "-q", "child", cwd=repo)
    check("stale ref on main", run("MERGE_MAIN_FOR=base:sq" + M, repo), "allow")
    git("update-ref", "-d", "refs/remotes/origin/sq", cwd=repo)
    check("no trace of base", run("MERGE_MAIN_FOR=base:sq" + M, repo), "deny")
    # A squash merge gives main a new commit, so the stale ref is not on main.
    git("switch", "-q", "-c", "sqx", "main", cwd=origin)
    commit(origin, "x.txt", "x\n", "squash base")
    git("switch", "-q", "main", cwd=origin)
    git("fetch", "-q", "origin", cwd=repo)
    git("merge", "-q", "--squash", "sqx", cwd=origin)
    git("commit", "-q", "-m", "Squash base (#51)", cwd=origin)
    git("fetch", "-q", "origin", cwd=repo)
    git("branch", "-q", "-D", "sqx", cwd=origin)
    check("squash-merged base", run("MERGE_MAIN_FOR=base:sqx" + M, repo), "deny")

    # (e): a head whose pull_request CI never started (ai-config#6389). A stub
    # `gh` answers from JSON files, so the hook's own GitHub reads are tested.
    stub = os.path.join(root, "stub")
    os.makedirs(stub)
    write_fake_exe(stub, "gh", "#!/usr/bin/env python3\n"
          "import os, sys\n"
          "a = ' '.join(sys.argv[1:])\n"
          "n = 'pulls' if '/commits/' in a else 'pr' if '/pulls/' in a else 'runs'\n"
          "p = os.path.join(os.environ['FAKE_GH'], n + '.json')\n"
          "if not os.path.exists(p):\n    sys.exit(1)\n"
          "print(open(p, encoding='utf-8').read())\n"
          "if os.path.exists(p + '.next'):\n    os.replace(p + '.next', p)\n")
    fake = os.path.join(root, "fake")
    os.makedirs(fake)
    gh_env = {"PATH": stub + os.pathsep + os.environ["PATH"], "FAKE_GH": fake}
    git("config", "remote.origin.url", "https://github.com/o/r.git", cwd=repo)
    git("config", "url." + origin + ".insteadOf", "https://github.com/o/r.git", cwd=repo)
    first = git("rev-list", "--max-parents=0", "origin/main", cwd=repo)
    git("switch", "-q", "-c", "nopr", first, cwd=repo)
    UNFILTERED = "name: ci\non:\n  pull_request:\n  push:\njobs: {}\n"

    def stale_head(workflow):
        """Replace the branch's head with an old commit holding `workflow`."""
        git("reset", "-q", "--hard", first, cwd=repo)
        os.environ["GIT_COMMITTER_DATE"] = "2020-01-01T00:00:00Z"
        write(os.path.join(repo, ".github", "workflows", "ci.yml"), workflow)
        git("add", ".github", cwd=repo)
        sha = commit(repo, "np.txt", "np\n", "stale head")
        del os.environ["GIT_COMMITTER_DATE"]
        return sha

    old = stale_head(UNFILTERED)

    def serve(open_pr=True, sha=None, events=(), updated="2020-01-01T00:00:00Z", base="main"):
        prs = [{"number": 7, "state": "open" if open_pr else "closed", "head": {"sha": sha or old},
                "base": {"ref": base}, "updated_at": updated}]
        pr_runs = sum(e == "pull_request" for e in events)
        for name, body in (("pulls", prs), ("runs", {"total_count": pr_runs})):
            write(os.path.join(fake, name + ".json"), json.dumps(body))

    E = "MERGE_MAIN_FOR=no-pr-ci" + M
    serve()
    check("no-pr-ci: stale head, no pull_request run", run(E, repo, env_extra=gh_env), "allow")
    serve(events=["push", "dynamic"])
    check("no-pr-ci: other events only", run(E, repo, env_extra=gh_env), "allow")
    serve(events=["pull_request"])
    check("no-pr-ci: pull_request run exists", run(E, repo, env_extra=gh_env), "deny")
    serve(sha="0" * 40)
    check("no-pr-ci: PR head is another commit", run(E, repo, env_extra=gh_env), "deny")
    serve(open_pr=False)
    check("no-pr-ci: PR closed", run(E, repo, env_extra=gh_env), "deny")
    serve()
    check("no-pr-ci: no prefix", run(M[1:], repo, env_extra=gh_env), "deny")
    check("no-pr-ci: prefix with another token", run("MERGE_MAIN_FOR=no-pr-ci,#99" + M, repo,
                                                      env_extra=gh_env), "deny")
    # no-pr-ci is one token among AND-ed ones: a real named fix beside it passes,
    # and a good fix does not rescue a bad no-pr-ci.
    git("switch", "-q", "main", cwd=origin)
    commit(origin, "w.txt", "w\n", "Fix the gadget (#77)")
    git("fetch", "-q", "origin", cwd=repo)
    check("no-pr-ci with a real fix", run("MERGE_MAIN_FOR='no-pr-ci,#77'" + M, repo,
                                          env_extra=gh_env), "allow")
    serve(events=["pull_request"])
    check("no-pr-ci bad, fix good", run("MERGE_MAIN_FOR='no-pr-ci,#77'" + M, repo,
                                        env_extra=gh_env), "deny")
    serve()
    os.remove(os.path.join(fake, "runs.json"))
    check("no-pr-ci: runs unreadable", run(E, repo, env_extra=gh_env), "deny")
    serve()
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    serve(updated=now)
    check("no-pr-ci: old commit pushed just now", run(E, repo, env_extra=gh_env), "deny")
    serve()
    os.remove(os.path.join(fake, "pulls.json"))
    check("no-pr-ci: PR lookup unreadable", run(E, repo, env_extra=gh_env), "deny")
    serve()
    git("config", "remote.origin.url", "http://127.0.0.1:1/git/o/r", cwd=repo)
    check("no-pr-ci: non-github remote", run(E, repo, env_extra=gh_env), "deny")
    git("config", "remote.origin.url", "https://github.com/o/r.git", cwd=repo)
    # (a) by GitHub's answer: a conflict local git cannot see (ai-config#6463).
    # A plain merge and one whose named fix is not on main both pass on it.
    for label, state, kw, want in [
            ("conflict", {"mergeable": False, "mergeable_state": "dirty"}, {}, "allow"),
            ("mergeable", {"mergeable": True}, {}, "deny"),
            ("not mergeable, no conflict", {"mergeable": False, "mergeable_state": "blocked"}, {}, "deny"),
            ("still computing", {"mergeable": None}, {}, "deny"),
            ("unreadable", None, {}, "deny"),
            ("stacked PR", {"mergeable": False, "mergeable_state": "dirty"}, {"base": "release/x"}, "deny"),
            ("closed PR", {"mergeable": False, "mergeable_state": "dirty"}, {"open_pr": False}, "deny"),
            ("PR head is another commit", {"mergeable": False, "mergeable_state": "dirty"}, {"sha": "0" * 40}, "deny")]:
        serve(events=["pull_request"], **kw)
        write(os.path.join(fake, "pr.json"), json.dumps(state))
        for command in (M[1:], "MERGE_MAIN_FOR='#99'" + M):
            check(f"GitHub says {label}: {command}", run(command, repo, env_extra=gh_env), want)
    # GitHub's first answer is often null; the next read holds the result.
    serve(events=["pull_request"])
    write(os.path.join(fake, "pr.json"), json.dumps({"mergeable": None}))
    write(os.path.join(fake, "pr.json.next"), json.dumps({"mergeable": False, "mergeable_state": "dirty"}))
    check("GitHub says conflict on the second read", run(M[1:], repo, env_extra=gh_env), "allow")
    os.remove(os.path.join(fake, "pr.json"))
    # A head with no pull_request run is by design when every workflow filters.
    for label, wf, want in [
            ("list form", "on: [pull_request, push]\njobs: {}\n", "allow"),
            ("synchronize listed", "on:\n  pull_request:\n    types: [opened, synchronize]\n", "allow"),
            ("branches name the base", "on:\n  pull_request:\n    branches: [main]\n", "allow"),
            ("branch glob ma*", "on:\n  pull_request:\n    branches: ['ma*']\n", "allow"),
            ("branch glob **", "on:\n  pull_request:\n    branches: ['**']\n", "allow"),
            ("branch glob * ", "on:\n  pull_request:\n    branches: ['*']\n", "allow"),
            ("branch glob ?", "on:\n  pull_request:\n    branches: ['mai?']\n", "deny"),
            ("branch glob +", "on:\n  pull_request:\n    branches: ['mai+']\n", "deny"),
            ("branch glob [ ]", "on:\n  pull_request:\n    branches: ['ma[i]n']\n", "deny"),
            ("branch glob ? inside","on:\n  pull_request:\n    branches: ['mai?n']\n", "deny"),
            ("branches bare string", "on:\n  pull_request:\n    branches: 'release/*'\n", "deny"),
            ("negated branch","on:\n  pull_request:\n    branches: ['**', '!main']\n", "deny"),
            ("branch glob mai", "on:\n  pull_request:\n    branches: ['mai']\n", "deny"),
            ("paths filter","on:\n  pull_request:\n    paths: ['src/**']\n", "deny"),
            ("paths-ignore filter", "on:\n  pull_request:\n    paths-ignore: ['*.md']\n", "deny"),
            ("types omit synchronize", "on:\n  pull_request:\n    types: [labeled]\n", "deny"),
            ("other base branch", "on:\n  pull_request:\n    branches: [release]\n", "deny"),
            ("branches-ignore", "on:\n  pull_request:\n    branches-ignore: [dev]\n", "deny"),
            ("push only", "on: push\njobs: {}\n", "deny"),
            ("pull_request_target only", "on:\n  pull_request_target:\n", "deny"),
            ("broken yaml", "on: [unclosed\n", "deny")]:
        old = stale_head(wf)
        serve()
        check("no-pr-ci workflow " + label, run(E, repo, env_extra=gh_env), want)
    # `*` does not cross `/`: a PR against release/x needs release/* or **.
    for pat, want in [("'*'", "deny"), ("'release/*'", "allow"), ("'**'", "allow")]:
        old = stale_head(f"on:\n  pull_request:\n    branches: [{pat}]\n")
        serve(base="release/x")
        check(f"no-pr-ci: base release/x, branches {pat}", run(E, repo, env_extra=gh_env), want)
    old = stale_head(UNFILTERED)
    os.environ["GIT_COMMITTER_DATE"] = "2020-01-01T00:00:00Z"
    git("rm", "-q", "-r", ".github", cwd=repo)
    git("commit", "-q", "-m", "no workflows", cwd=repo)
    del os.environ["GIT_COMMITTER_DATE"]
    serve(sha=git("rev-parse", "HEAD", cwd=repo))
    check("no-pr-ci: no workflows", run(E, repo, env_extra=gh_env), "deny")
    old = stale_head(UNFILTERED)
    commit(repo, "np2.txt", "np2\n", "fresh head")
    serve(sha=git("rev-parse", "HEAD", cwd=repo))
    check("no-pr-ci: fresh head", run(E, repo, env_extra=gh_env), "deny")

if FAILS:
    print("\n".join(FAILS))
    sys.exit(1)
print("no-routine-main-merge: all cases pass")

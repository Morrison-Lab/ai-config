"""Test no-bare-stash-pop on real throwaway repos, so git counts worktrees.
Run: python3 hooks/test-no-bare-stash-pop.py hooks/no-bare-stash-pop.py"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import sh_path  # noqa: E402

HOOK = sys.argv[1]
FAILS = []


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   encoding="utf-8")


def make_repo(root, worktrees):
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    git("init", "-q", "-b", "main", cwd=repo)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
        "--allow-empty", "-m", "init", cwd=repo)
    for n in range(worktrees - 1):
        git("worktree", "add", "-q", "-b", f"wt{n}",
            os.path.join(root, f"wt{n}"), cwd=repo)
    return repo


def run(command, cwd, tool="Bash", env_extra=None):
    env = dict(os.environ)
    env.pop("ALLOW_BARE_STASH_POP", None)
    env.pop("ALLOW_NOOP_STASH", None)
    env.update(env_extra or {})
    payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env,
                          encoding="utf-8")
    if proc.returncode != 0 or not proc.stdout.strip():
        return "allow" if proc.returncode == 0 else "error:" + proc.stderr
    return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]


def check(name, got, want):
    if got != want:
        FAILS.append(f"{name}: got {got!r}, want {want!r}")


with tempfile.TemporaryDirectory() as multi_root, \
        tempfile.TemporaryDirectory() as single_root:
    multi = make_repo(multi_root, worktrees=2)
    single = make_repo(single_root, worktrees=1)
    wt = os.path.join(multi_root, "wt0")
    multi_sh, single_sh = sh_path(multi), sh_path(single)
    # `multi` holds one untracked file, so `stash push -u` there saves it.
    with open(os.path.join(multi, "new.txt"), "w", encoding="utf-8") as fh:
        fh.write("x")
    cases = [
        # Bare takes in a multi-worktree repo are refused, from either worktree.
        ("git stash pop", multi, "deny"),
        ("git stash apply", multi, "deny"),
        ("git stash pop", wt, "deny"),
        ("git stash pop --index", multi, "deny"),
        ("git stash pop -q", multi, "deny"),
        ("git stash && make && git stash pop", multi, "deny"),
        (f"cd {multi_sh} && git stash pop", single_root, "deny"),
        (f"git -C {multi_sh} stash pop", single_root, "deny"),
        ("git -C repo stash pop", multi_root, "deny"),
        ("FOO=1 git stash pop", multi, "deny"),
        ("git stash pop --", multi, "deny"),
        ("git -c a.b=c --no-pager stash pop", multi, "deny"),
        ("env git stash pop", multi, "deny"),
        ("git stash pop 2>&1", multi, "deny"),
        ("git stash pop -q 2>&1 | tail", multi, "deny"),
        ("git stash pop >/dev/null", multi, "deny"),
        ("git stash pop 2>/dev/null", multi, "deny"),
        ("git stash pop > out.txt", multi, "deny"),
        ("git stash pop &>/dev/null", multi, "deny"),
        ("sh -c 'git stash pop'", multi, "deny"),
        ('bash -c "git stash apply"', multi, "deny"),
        (f"(cd {multi_sh} && git stash pop)", single_root, "deny"),
        # An explicit entry is allowed.
        ("git stash pop 'stash@{1}'", multi, "allow"),
        ("git stash apply 0", multi, "allow"),
        ('git stash apply "$sha"', multi, "allow"),
        ("git stash pop -- 'stash@{0}'", multi, "allow"),
        # Other verbs and other commands are not this guard's business.
        ("git stash push -u -m tag", multi, "allow"),
        ("git stash list", multi, "allow"),
        ("git stash drop", multi, "allow"),
        ("git stash show", multi, "allow"),
        ("git status", multi, "allow"),
        ("echo git stash pop", multi, "allow"),
        # A single-worktree repository is allowed; so are overrides.
        ("git stash pop", single, "allow"),
        (f"cd {single_sh} && git stash pop", multi, "allow"),
        ("ALLOW_BARE_STASH_POP=1 git stash pop", multi, "allow"),
        # Fail open outside a repository and on a redirected repository.
        ("git stash pop", multi_root, "allow"),
        ("git --git-dir=/x/.git stash pop", multi, "allow"),
        ("GIT_DIR=/x/.git git stash pop", multi, "allow"),
        ("GIT_WORK_TREE=/x git stash pop", multi, "allow"),
        ("git --work-tree /x stash pop", multi, "allow"),
        ('cd "$X" && git stash pop', multi, "allow"),
        ("git stash pop --help", multi, "allow"),
        ("git stash pop -h", multi, "allow"),
        ("ALLOW_BARE_STASH_POP=1 sh -c 'git stash pop'", multi, "allow"),
        ("git stash pop 2>&1 stash@{0}", multi, "allow"),
        ("git stash apply 1 > log", multi, "deny"),  # known: 1 reads as an fd
        (f"cd {multi_sh} && sh -c 'git stash pop'", single_root, "deny"),
        (f"cd {multi_sh} && git -C ../wt0 stash pop", single_root, "deny"),
        ("git stash pop 2> 'stash@{1}'", multi, "deny"),
        (f"(cd {single_sh} && git stash pop)", multi, "allow"),
    ]
    for command, cwd, want in cases:
        check(f"{command} in {cwd}", run(command, cwd), want)
    check("env override", run("git stash pop", multi,
                              env_extra={"ALLOW_BARE_STASH_POP": "1"}), "allow")
    check("non-shell tool", run("git stash pop", multi, tool="Read"), "allow")
    # A stash that would save nothing is refused (ai-config#936).
    clean, edited, staged = (os.path.join(single_root, n)
                             for n in ("clean", "edited", "staged"))
    for path in (clean, edited, staged):
        os.makedirs(path)
        git("init", "-q", "-b", "main", cwd=path)
        for name in ("a.txt", "b.txt"):
            with open(os.path.join(path, name), "w", encoding="utf-8") as fh:
                fh.write("1")
        git("add", ".", cwd=path)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m",
            "init", cwd=path)
    for path in (edited, staged):
        with open(os.path.join(path, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("2")
    git("add", "a.txt", cwd=staged)
    with open(os.path.join(clean, "u.txt"), "w", encoding="utf-8") as fh:
        fh.write("u")
    saves = [
        ("git stash", clean, "deny"),
        ("git stash -q", clean, "deny"),
        ("git stash push -m tag", clean, "deny"),
        ("git stash save wip", clean, "deny"),
        ("git stash push -- a.txt", clean, "deny"),
        ("git stash push a.txt", clean, "deny"),
        ("git stash push -- b.txt", edited, "deny"),
        (f"git -C {sh_path(clean)} stash", edited, "deny"),
        (f"cd {sh_path(clean)} && git status && git stash push -- a.txt", edited, "deny"),
        ("git stash push -S", edited, "deny"),
        ("git stash", edited, "allow"),
        ("git stash push -- a.txt", edited, "allow"),
        ("git stash push -um tag", clean, "allow"),
        ("git stash push -a", clean, "allow"),
        ("git stash push -S", staged, "allow"),
        ("git stash", staged, "allow"),
        ("git stash push -- *.txt", clean, "allow"),
        ('git stash push -- "$f"', clean, "allow"),
        ("echo 2 > a.txt && git stash", clean, "allow"),
        ("sed -i s/1/2/ a.txt; git stash", clean, "allow"),
        ("git checkout HEAD~1 -- a.txt && git stash", clean, "allow"),
        ("git stash list", clean, "allow"),
        ("git stash --help", clean, "allow"),
        ("ALLOW_NOOP_STASH=1 git stash", clean, "allow"),
        ("git stash", single_root, "allow"),  # not a repository
        ("sh -c 'git stash'", clean, "deny"),
        ("sh -c 'git stash'", edited, "allow"),
        ("echo 2 > a.txt && sh -c 'git stash'", clean, "allow"),
        ("sh -c 'echo 2 > a.txt && git stash'", clean, "allow"),
        ("ALLOW_NOOP_STASH=1 sh -c 'git stash'", clean, "allow"),
        ('echo "$(echo 2 > a.txt)" && git stash', clean, "allow"),
        ('echo "`touch a.txt`" && git stash', clean, "allow"),
        ("git diff --output=a.txt HEAD && git stash", clean, "allow"),
        ("git stash push -m <(echo msg) -- a.txt", edited, "allow"),
    ]
    for command, cwd, want in saves:
        check(f"{command} in {cwd}", run(command, cwd), want)
    check("noop env override", run("git stash", clean,
                                   env_extra={"ALLOW_NOOP_STASH": "1"}), "allow")

    # A worktree whose directory is gone is prunable and is not counted.
    git("worktree", "add", "-q", "-b", "gone", os.path.join(single_root, "g"),
        cwd=single)
    subprocess.run(["rm", "-rf", os.path.join(single_root, "g")], check=True)
    check("prunable", run("git stash pop", single), "allow")

if FAILS:
    print("\n".join(FAILS))
    sys.exit(1)
print("no-bare-stash-pop: all cases pass")

#!/usr/bin/env python3
"""Tests for hooks/no-push-with-personal-identifiers.py (ai-config#5187).

Run: python3 hooks/test-no-push-with-personal-identifiers.py [hook path]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import sh_path  # noqa: E402

isolate_test_process()

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "hooks", "no-push-with-personal-identifiers.py")
NAME = "cf463-" + "07"  # built in two parts so this file holds no identifier


def make_repo(rule_text, with_script=True, baseline="{}"):
    """A repo whose one shared rule holds `rule_text`, with a copy of the real script."""
    d = sh_path(tempfile.mkdtemp())
    os.makedirs(os.path.join(d, "scripts"))
    os.makedirs(os.path.join(d, "shared"))
    os.makedirs(os.path.join(d, "sub"))
    if with_script:
        shutil.copy(os.path.join(ROOT, "scripts", "check-personal-identifiers.py"),
                    os.path.join(d, "scripts"))
    with open(os.path.join(d, "scripts", "personal-identifiers-baseline.json"), "w",
              encoding="utf-8") as f:
        f.write(baseline)
    with open(os.path.join(d, "shared", "rule.md"), "w", encoding="utf-8") as f:
        f.write(rule_text)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=d, check=True)
    subprocess.run(["git", "add", "-A"], cwd=d, check=True)
    return d


def run(command, cwd, raw=None):
    payload = raw if raw is not None else json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd})
    p = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True, text=True)
    if not p.stdout.strip():
        return False
    return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def main():
    dirty = make_repo(f"Run on {NAME}.\n")
    clean = make_repo("Nothing personal.\n")
    stale = make_repo("Nothing personal.\n", baseline='{"shared/rule.md": 1}')
    noscript = make_repo(f"Run on {NAME}.\n", with_script=False)
    broken = make_repo(f"Run on {NAME}.\n", baseline="not json")
    cases = [
        ("dirty tree, plain push is denied", run("git push", dirty), True),
        ("dirty tree, push -u origin is denied", run("git push -u origin x", dirty), True),
        ("dirty tree, git -C form is denied", run(f"git -C {dirty} push", clean), True),
        ("cd into a dirty repo then push is denied",
         run(f"cd {dirty} && git push", clean), True),
        ("relative git -C form is denied",
         run(f"git -C {os.path.basename(dirty)} push", os.path.dirname(dirty)), True),
        ("echo of a push is not a push", run('echo "git push"', dirty), False),
        ("override on another stage does not clear the push",
         run("ALLOW_PERSONAL_IDENTIFIERS=1 true; git push", dirty), True),
        ("override on the first push does not clear a second push",
         run("ALLOW_PERSONAL_IDENTIFIERS=1 git push; git push", dirty), True),
        ("clean -C push first does not hide a dirty cwd push",
         run(f"git -C {clean} push; git push", dirty), True),
        ("both pushes overridden passes",
         run("ALLOW_PERSONAL_IDENTIFIERS=1 git push; ALLOW_PERSONAL_IDENTIFIERS=1 git push",
             dirty), False),
        ("git -c option before push is denied",
         run("git -c core.pager=cat push", dirty), True),
        ("git --no-pager before push is denied", run("git --no-pager push", dirty), True),
        ("two -C options accumulate",
         run(f"git -C {os.path.dirname(dirty)} -C {os.path.basename(dirty)} push", clean),
         True),
        ("quoted -C path is denied", run(f'git -C "{dirty}" push', clean), True),
        ("--git-dir=<dir> redirection is declined",
         run(f"git --git-dir={dirty}/.git push", dirty), False),
        ("--git-dir <dir> redirection is declined",
         run(f"git --git-dir {dirty}/.git push", dirty), False),
        ("--work-tree=<dir> redirection is declined",
         run(f"git --work-tree={dirty} push", dirty), False),
        ("--work-tree <dir> redirection is declined",
         run(f"git --work-tree {dirty} push", dirty), False),
        ("GIT_DIR= prefix redirection is declined",
         run(f"GIT_DIR={dirty}/.git git push", dirty), False),
        ("GIT_WORK_TREE= prefix redirection is declined",
         run(f"GIT_WORK_TREE={dirty} git push", dirty), False),
        ("redirected stage does not hide a later plain push",
         run(f"git --git-dir={clean}/.git push; git push", dirty), True),
        ("push from a subdirectory of a dirty repo is denied",
         run("git push", os.path.join(dirty, "sub")), True),
        ("cd into a subdirectory of a dirty repo then push is denied",
         run("cd sub && git push", dirty), True),
        ("push from a subdirectory of a clean repo passes",
         run("git push", os.path.join(clean, "sub")), False),
        ("clean tree passes", run("git push", clean), False),
        ("stale baseline is denied", run("git push", stale), True),
        ("override prefix passes", run("ALLOW_PERSONAL_IDENTIFIERS=1 git push", dirty), False),
        ("not a push passes", run("git status", dirty), False),
        ("repo without the script passes", run("git push", noscript), False),
        ("missing directory passes", run("git push", "/nonexistent-dir"), False),
        ("script crash (exit 1, no finding) fails open", run("git push", broken), False),
        ("unparseable command fails open", run('git push "unclosed', dirty), False),
        ("bad JSON fails open", run("", dirty, raw="not json"), False),
        ("other tool fails open", run("", dirty, raw=json.dumps(
            {"tool_name": "Edit", "tool_input": {"command": "git push"}, "cwd": dirty})), False),
    ]
    bad = [name for name, got, want in cases if got != want]
    for name, got, want in cases:
        print(("ok   " if got == want else "FAIL ") + name)
    for d in (dirty, clean, stale, noscript, broken):
        shutil.rmtree(d, ignore_errors=True)
    print(f"{len(cases) - len(bad)}/{len(cases)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

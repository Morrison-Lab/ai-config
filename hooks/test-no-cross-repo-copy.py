#!/usr/bin/env python3
"""Tests for hooks/no-cross-repo-copy.py, on throwaway git checkouts in a temp dir.

Run: python3 hooks/test-no-cross-repo-copy.py [hooks/no-cross-repo-copy.py]
"""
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

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-cross-repo-copy.py")
WORKFLOW = "".join(f"      - name: step {i}\n        run: echo running step number {i}\n" for i in range(12))
CALLER = "jobs:\n" + "".join(
    f"  job{i}:\n    uses: Morrison-Lab/gha/.github/workflows/check-{i}.yml@v1\n    secrets: inherit\n"
    for i in range(8))


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def git(*args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                   capture_output=True)


def write(path, content):
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}}


def bash(command, cwd):
    return {"tool_name": "Bash", "cwd": cwd, "tool_input": {"command": command}}


def denied(payload):
    p = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True, text=True)
    out = json.loads(p.stdout) if p.stdout else {}
    return p.returncode, out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


def main():
    fails = 0
    with tempfile.TemporaryDirectory() as tmp:  # checkouts under vendor/: only in-repo paths are exempt
        lds, mcsg = os.path.join(tmp, "vendor", "lds"), os.path.join(tmp, "vendor", "mcsg")
        for repo in (lds, mcsg):
            git("init", "-q", "-b", "main", repo)
        put(os.path.join(lds, ".github", "workflows", "publish.yml"), WORKFLOW)
        put(os.path.join(lds, ".github", "workflows", "callers.yml"), CALLER)
        for name in ("filter.lua", "notes.md"):
            put(os.path.join(lds, name), WORKFLOW)
        git("-C", lds, "add", "-A")
        git("-C", lds, "commit", "-qm", "x")
        git("-C", lds, "worktree", "add", "-q", os.path.join(lds, ".claude", "wt"))
        put(os.path.join(mcsg, "old", "publish.yml"), "name: old\n")
        put(os.path.join(mcsg, "README"), "x\n")
        git("-C", mcsg, "add", "-A")
        git("-C", mcsg, "commit", "-qm", "x")
        git("-C", mcsg, "worktree", "add", "-q", os.path.join(mcsg, ".claude", "wt"))
        dst = os.path.join(mcsg, ".github", "workflows", "publish.yml")
        wt_dst = os.path.join(mcsg, ".claude", "wt", ".github", "workflows", "publish.yml")
        cases = [
            (write(dst, WORKFLOW), True, "a verbatim copy of a sibling repo's file"),
            (write(dst, WORKFLOW.replace("step 3", "step three")), True, "a lightly edited copy"),
            (write(wt_dst, WORKFLOW), True, "a copy written from a linked worktree"),
            (write(os.path.join(lds, ".claude", "wt", "x", "publish.yml"), WORKFLOW), False,
             "a worktree of the same repository is not another repository"),
            (write(os.path.join(mcsg, "other.yml"), WORKFLOW), False, "another name is not judged"),
            (write(os.path.join(mcsg, "old", "publish.yml"), WORKFLOW), False, "a Write over an existing file"),
            (write(dst, "name: x\non: push\n"), False, "a short file is not judged"),
            (write(dst, "# decompose: allow differs per repo\n" + WORKFLOW), False, "the allow comment passes"),
            (write(dst, "name: decompose: allow x\n" + WORKFLOW), True, "the marker outside a comment"),
            (write(os.path.join(mcsg, "filter.lua"), "-- decompose: allow port\n" + WORKFLOW), False,
             "a Lua line comment carries the marker"),
            (write(os.path.join(mcsg, "notes.md"), "# decompose: allow x\n" + WORKFLOW), True,
             "a Markdown heading is not a comment"),
            (write(os.path.join(mcsg, "notes.md"), "<!-- decompose: allow port -->\n" + WORKFLOW), False,
             "a Markdown HTML comment carries the marker"),
            (write(os.path.join(mcsg, ".github", "workflows", "callers.yml"), CALLER), False,
             "a thin gha caller is the decomposed form"),
            (write(os.path.join(mcsg, ".github", "workflows", "callers.yml"),
                   CALLER + "  own:\n    steps:\n      - uses: actions/checkout@v4\n"), True,
             "a caller that also runs its own steps"),
            (write(os.path.join(mcsg, "_extensions", "publish.yml"), WORKFLOW), False, "a vendored path"),
            (write(os.path.join(lds, "x", "publish.yml"), WORKFLOW), False, "a copy within one repository"),
            ({"tool_name": "Edit", "tool_input": {"file_path": dst}}, False, "Edit is not judged"),
        ]
        src = sh_path(os.path.join(lds, ".github", "workflows", "publish.yml"))
        wf = sh_path(os.path.join(mcsg, ".github", "workflows"))
        dst, lds_sh, mcsg_sh = sh_path(dst), sh_path(lds), sh_path(mcsg)
        os.makedirs(wf, exist_ok=True)
        cases += [(bash(cmd, cwd), block, label) for cmd, cwd, block, label in [
            (f"cp {src} {dst}", tmp, True, "cp of a sibling repo's file to a new path"),
            (f"cp {src} {wf}/", tmp, True, "cp into a directory"),
            (f"cd {lds_sh} && cp .github/workflows/publish.yml ../mcsg/x.yml", tmp, True, "cp after a cd"),
            (f"(cd {mcsg_sh}) && cp .github/workflows/publish.yml {wf}/", lds, True,
             "a subshell's cd does not move the caller"),
            (f"install -m 644 {src} {dst}", tmp, True, "install with a mode value"),
            (f"cp -t {wf} {src}", tmp, True, "cp -t target directory"),
            (f"rsync -av -e ssh {src} {dst}", tmp, True, "rsync with an option value"),
            (f"bash -c 'cp {src} {dst}'", tmp, True, "a cp inside bash -c"),
            (f"cd {lds_sh} && bash -c 'cp .github/workflows/publish.yml ../mcsg/x.yml'", tmp, False,
             "a relative path inside bash -c is not judged (documented)"),
            (f"sudo cp {src} {dst}", tmp, True, "a cp behind sudo"),
            (f"cp {src} {dst}  # decompose: allow port to mcsg", tmp, False, "the shell-comment marker passes"),
            (f"cp {src} '{wf}/# decompose: allow x'", tmp, True, "the marker inside a quoted operand"),
            (f"rsync -av {src} me@host:/srv/publish.yml", tmp, False, "a remote destination"),
            (f"cp {src} {mcsg_sh}/old/publish.yml", tmp, False, "cp over an existing file"),
            (f"cp {src} {lds_sh}/x.yml", tmp, False, "cp within one repository"),
            (f"cp {mcsg_sh}/README {lds_sh}/R2", tmp, False, "a short file"),
            (f"cp {src} $DEST/publish.yml", tmp, False, "a destination behind a variable"),
            (f"install -d {src} {wf}/z", tmp, False, "install -d makes directories"),
            ("cp .github/workflows/publish.yml x.yml", None, False, "a relative path with no cwd"),
        ]]
        qwx = f"{mcsg_sh}/_extensions/Morrison-Lab/qwx"
        os.makedirs(qwx, exist_ok=True)
        put(os.path.join(mcsg, "_extensions", "Morrison-Lab", "qwx", "a11y.lua"), "old\n")
        put(os.path.join(mcsg, "_extensions", "Morrison-Lab", "qwx", "ours.lua"), "-- decompose: allow a test\nold\n")
        cases += [(bash(cmd, tmp), block, label) for cmd, block, label in [
            (f"cp {src} {qwx}/new.lua", True, "cp of a new file into a site's qwx"),
            (f"cp {src} {qwx}/a11y.lua", True, "cp over a file of a site's qwx"),
            (f"cp {src} {qwx}/a11y.lua  # decompose: allow a test copy", False, "the marker on a qwx copy"),
            (f"cp {src} {mcsg_sh}/_extensions/qwx/a.lua", False, "an extension in its own repository"),
            (f"cp {src} {mcsg_sh}/_extensions/Morrison-Lab/other/a.lua", False, "an extension the sync has no row for"),
            ("quarto update Morrison-Lab/qwx", True, "quarto update of a synced extension"),
            (f"cd {mcsg_sh} && quarto update extension Morrison-Lab/qwx --no-prompt", True, "quarto update after a cd"),
            ("quarto update Morrison-Lab/rainbow-parens@v1", True, "another synced extension, at a version"),
            ("bash -c 'quarto update Morrison-Lab/racket-doc-links'", True, "quarto update inside bash -c"),
            ("sudo quarto update Morrison-Lab/qwx", True, "quarto update behind sudo"),
            ("quarto update Morrison-Lab/qwx  # decompose: allow the sync is down", False, "the marker on quarto update"),
            ("quarto update Morrison-Lab/callouty-theorem", False, "quarto update of another extension"),
            ("quarto add Morrison-Lab/qwx", False, "a first install"),
            (f"cd {mcsg_sh} && quarto add Morrison-Lab/qwx", True, "quarto add where the site has a copy"),
            (f"cd {lds_sh} && quarto add Morrison-Lab/qwx", False, "a first install after a cd"),
            ("echo quarto update Morrison-Lab/qwx", False, "the command as text"),
        ]]
        lua = f"{qwx}/a11y.lua"
        cases += [
            ({"tool_name": "Edit", "tool_input": {"file_path": lua, "new_string": "x"}}, True, "an Edit of a site's qwx"),
            ({"tool_name": "MultiEdit", "tool_input": {"file_path": lua, "edits": [{"new_string": "x"}]}}, True,
             "a MultiEdit of a site's qwx"),
            ({"tool_name": "Edit", "tool_input": {"file_path": lua, "new_string": "-- decompose: allow a test\nx"}},
             False, "the marker in an Edit"),
            ({"tool_name": "Edit", "tool_input": {"file_path": f"{qwx}/ours.lua", "new_string": "x"}}, False,
             "an Edit of a copy that carries the marker"),
            (write(f"{qwx}/a11y.lua", "short\n"), True, "a Write over a file of a site's qwx"),
            (write(f"{qwx}/a11y.lua", "-- decompose: allow a test copy\n"), False, "the marker in the written file"),
        ]
        for payload, block, label in cases:
            rc, blocked = denied(json.dumps(payload))
            ok = rc == 0 and blocked == block
            print(("  ok      " if ok else "  FAIL    ") + label)
            fails += 0 if ok else 1
    rc, blocked = denied("not json")
    ok = rc == 0 and not blocked
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    print(f"\n{len(cases) + 1 - fails}/{len(cases) + 1} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

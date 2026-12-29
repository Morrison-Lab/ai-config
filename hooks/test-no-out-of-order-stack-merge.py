#!/usr/bin/env python3
"""Tests for hooks/no-out-of-order-stack-merge.py (ai-config#5793).

Run: python3 hooks/test-no-out-of-order-stack-merge.py [hooks/no-out-of-order-stack-merge.py]

A stand-in `gh` answers from a small set of PRs, so the tests stay offline.
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-out-of-order-stack-merge.py")

# number: (base branch, head branch, open?, head repository)
PRS = {
    10: ("main", "feat-a", True, "o/r"),
    11: ("feat-a", "feat-b", True, "o/r"),     # stacked on 10
    20: ("main", "alone", True, "o/r"),
    30: ("release/1.0", "fix-1", True, "o/r"),  # a base no open PR owns
    40: ("main", "feat-a", True, "fork/r"),    # a fork's branch of the same name
    50: ("feat-c", "feat-d", True, "o/r"),     # its base PR, 51, has merged
    51: ("main", "feat-c", False, "o/r"),
    60: ("main", "feat-e", True, "o/r"),
    61: ("feat-e", "feat-f", True, "o/r"),     # 61 and 62 are both stacked on 60
    62: ("feat-e", "feat-g", True, "o/r"),
}
FAKE_GH = f"""#!{sys.executable}
import json, re, sys
PRS = {PRS!r}
def show(n):
    base, head, is_open, home = PRS[n]
    return {{"number": n,
            "base": {{"ref": base, "repo": {{"full_name": "o/r", "default_branch": "main",
                                            "owner": {{"login": "o"}}}}}},
            "head": {{"ref": head, "repo": {{"full_name": home}}}}}}
path = sys.argv[2]
if sys.argv[1] != "api" or not re.match(r"repos/(o/r|[{{]owner[}}]/[{{]repo[}}])/pulls", path):
    sys.exit("unexpected call: " + " ".join(sys.argv[1:]))
one = re.search(r"/pulls/(\\d+)$", path)
if one:
    if int(one.group(1)) not in PRS:
        sys.exit("HTTP 404")
    print(json.dumps(show(int(one.group(1)))))
    sys.exit()
side, ref = re.search(r"state=open&(head|base)=(.*)$", path).groups()
if side == "head":
    owner, ref = ref.split(":", 1)
print(json.dumps([show(n) for n, (base, head, is_open, home) in PRS.items() if is_open
                  and (base == ref if side == "base" else head == ref and home == owner + "/r")]))
"""


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def mcp(num, **fields):
    return {"tool_name": "mcp__github__merge_pull_request",
            "tool_input": {"owner": "o", "repo": "r", "pullNumber": num, **fields}}


def api(num, method="squash"):
    return bash(f"gh api -X PUT repos/o/r/pulls/{num}/merge -f merge_method={method} -f sha={'a' * 40}")


CASES = [
    # (name, payload, a phrase of the denial, or None when it must pass)
    ("a squash of the stacked PR", bash("gh pr merge 11 -R o/r --squash"), "Merge #10 first"),
    ("a merge commit of the stacked PR", bash("gh pr merge 11 -R o/r --merge"), "Merge #10 first"),
    ("the stacked PR, no -R", bash("gh pr merge 11 --merge"), "Merge #10 first"),
    ("the stacked PR through gh api", api(11), "Merge #10 first"),
    ("the stacked PR through MCP", mcp(11), "Merge #10 first"),
    ("auto-merge of the stacked PR", bash("gh pr merge 11 -R o/r --auto --squash"), "Merge #10 first"),
    ("after another command", bash("echo x && gh pr merge 11 -R o/r --merge"), "Merge #10 first"),
    ("inside bash -c", bash("bash -c 'gh pr merge 11 -R o/r --merge'"), "Merge #10 first"),

    ("a squash of the base PR", bash("gh pr merge 10 -R o/r --squash"), "on this PR's branch `feat-a`: #11."),
    ("-s", bash("gh pr merge 10 -R o/r -s"), "on this PR's branch"),
    ("-sd", bash("gh pr merge 10 -R o/r -sd"), "on this PR's branch"),
    ("a rebase of the base PR", bash("gh pr merge 10 -R o/r --rebase"), "A rebase merge of PR 10"),
    ("-r", bash("gh pr merge 10 -R o/r -r"), "A rebase merge of PR 10"),
    ("a squash with two PRs stacked above", bash("gh pr merge 60 -R o/r --squash"),
     "on this PR's branch `feat-e`: #61, #62."),
    ("gh api squash of the base PR", api(10), "on this PR's branch"),
    ("MCP squash of the base PR", mcp(10, merge_method="squash"), "on this PR's branch"),
    ("the second merge of two", bash(
        "gh pr merge 20 -R o/r --squash; gh pr merge 10 -R o/r --squash"), "on this PR's branch"),

    ("a merge commit of the base PR", bash("gh pr merge 10 -R o/r --merge"), None),
    ("gh api merge commit of the base PR", api(10, "merge"), None),
    ("MCP default method on the base PR", mcp(10), None),
    ("--subject that says squash", bash("gh pr merge 10 -R o/r --merge -t squash"), None),
    ("an ordinary squash", bash("gh pr merge 20 -R o/r --squash"), None),
    ("an ordinary gh api squash", api(20), None),
    ("a release branch no open PR owns", bash("gh pr merge 30 -R o/r --squash"), None),
    ("a base whose PR has merged", bash("gh pr merge 50 -R o/r --squash"), None),
    ("a fork's branch of the same name", bash("gh pr merge 40 -R o/r --squash"), None),
    ("the override, stacked PR", bash("ALLOW_STACK_MERGE=1 gh pr merge 11 -R o/r --merge"), None),
    ("the override, squash", bash("ALLOW_STACK_MERGE=1 gh pr merge 10 -R o/r --squash"), None),
    ("a merge only quoted", bash("echo 'gh pr merge 11 -R o/r --merge'"), None),
    ("a merge with no number", bash("gh pr merge -R o/r --squash"), None),
    ("reading a PR", bash("gh pr view 11 -R o/r"), None),
    ("another tool", {"tool_name": "Read", "tool_input": {"file_path": "x"}}, None),
    ("no tool input", {"tool_name": "Bash"}, None),
]


def run(payload, path):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, encoding="utf-8", timeout=30,
                       env={**os.environ, "PATH": path})
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out, p.stderr


def main():
    failed = 0

    def check(name, ok, detail=""):
        nonlocal failed
        failed += not ok
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": {detail}"))

    with tempfile.TemporaryDirectory() as tmp:
        write_fake_exe(tmp, "gh", FAKE_GH)
        path = tmp + os.pathsep + os.environ["PATH"]
        for name, payload, phrase in CASES:
            out, err = run(payload, path)
            if phrase is None:
                check(name, out == {} and not err, f"{out} {err}")
                continue
            reason = out.get("permissionDecisionReason", "")
            check(name, out.get("permissionDecision") == "deny" and phrase in reason
                  and "{" not in reason, f"{out} {err}")

        out, _ = run(bash("gh pr merge 999 -R o/r --squash"), path)
        check("a PR that cannot be read is reported, not denied",
              "permissionDecision" not in out and "was not checked" in out.get("additionalContext", ""), out)

    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True,
                       encoding="utf-8", timeout=30)
    check("unreadable input fails open, on stderr",
          p.returncode == 0 and not p.stdout and "not checked" in p.stderr, p)

    print(f"{len(CASES) + 2 - failed} of {len(CASES) + 2} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for hooks/warn-sweep-pr-without-ask.py (ai-config#4829).

Run: python3 hooks/test-warn-sweep-pr-without-ask.py [hooks/warn-sweep-pr-without-ask.py]
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import run_without, sh_path  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "warn-sweep-pr-without-ask.py")


def run(payload):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, text=True, timeout=20)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"] if p.stdout.strip() else None


def bash(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


def mcp(title, body=""):
    return {"tool_name": "mcp__github__create_pull_request",
            "tool_input": {"title": title, "body": body}}


CASES = [
    ("title says sweep (gh)", bash('gh pr create --title "Sweep: one term per def" --body x'), True),
    ("short -t flag", bash("gh pr create -t 'Sweeping lds for the new rule' -b x"), True),
    ("title=value form", bash('gh pr create --title="sweep lds" --body x'), True),
    ("sweep label", bash('gh pr create --title "Fix defs" --label sweep --body x'), True),
    ("mcp title says sweep", mcp("Sweep existing chapters"), True),
    ("authorized line in body (gh)", bash(
        'gh pr create --title "Sweep: defs" --body "Sweep authorized: Ezra, cmsg_014QLd5M, \'sweep lds\'"'), False),
    ("authorized line in body (mcp)", mcp("Sweep: defs", "x\nSweep authorized: cmsg_014QLd5M"), False),
    ("empty marker still warns", bash('gh pr create --title "Sweep: x" --body "Sweep authorized: "'), True),
    ("glued -t form", bash("gh pr create -tSweep -b x"), True),
    ("comma labels", bash('gh pr create --title Fix --label a,sweep --body x'), True),
    ("later chained command's title is ignored", bash(
        'gh pr create --title fix --body x && gh issue create --title "sweep all"'), False),
    ("sweep title survives a later chained command", bash(
        'gh pr create --title "Sweep defs" --body x && gh issue create --title fix'), True),
    ("heredoc body keeps the marker", bash(
        'gh pr create --title "Sweep defs" --body "$(cat <<EOF\nSweep authorized: cmsg_0123456789\nEOF\n)"'), False),
    ("multi-line quoted body then chain", bash(
        'gh pr create --title "Sweep defs" --body "l1\nSweep authorized: cmsg_0123456789" && echo done'), False),
    ("plain title", bash('gh pr create --title "Fix the definition of bias" --body x'), False),
    ("word inside another word", bash('gh pr create --title "Chimneysweeper notes" --body x'), False),
    ("not a pr create", bash('echo "sweep"'), False),
    ("other tool", {"tool_name": "Read", "tool_input": {"file_path": "/sweep"}}, False),
    ("unbalanced quote falls back, no crash", bash("gh pr create --title 'Sweep it --body x"), True),
    # gh api creates, how a cloud session opens a PR from Bash (the 2026-12-02 \mid PRs).
    ("gh api: sweep in the -f body", bash(
        "gh api repos/O/R/pulls -f title='Replace bare mid' -f head=b -f base=main "
        "-f body='Mechanical sweep of bare mid'"), True),
    ("gh api: sweep in the -F body file", bash(
        "gh api repos/O/R/pulls -f title='Replace bare mid' -f head=b -f base=main -F body=@" + "BODYFILE"),
     True),
    ("gh api: sweep in the title", bash(
        "gh api repos/O/R/pulls -f 'title=Sweep defs' -f head=b -f base=main -f body=x"), True),
    ("gh api: body file with the marker", bash(
        "gh api repos/O/R/pulls -f title='Sweep defs' -f head=b -f base=main -F body=@" + "AUTHFILE"),
     False),
    ("gh api: plain create", bash(
        "gh api repos/O/R/pulls -f title='Fix bias def' -f head=b -f base=main -f body='One fix.'"), False),
    ("gh api: a PATCH of a body is not a create", bash(
        "gh api -X PATCH repos/O/R/pulls/5 -f body='sweep notes'"), False),
    ("gh api: a GET of pulls is not a create", bash(
        "gh api 'repos/O/R/pulls?state=open' --jq '.[].title'"), False),
    # A pass over every instance, not called a sweep (#6477).
    ("gh api: a title about each of the pages of a notes repo", bash(
        "gh api repos/O/lds/pulls -f title='Update each of the pages' -f head=b -f base=main -f body=x"), True),
    ("gh api: a title about every page of a notes repo", bash(
        "gh api repos/O/lds/pulls -f title='Link names on every page' -f head=b -f base=main -f body=x"), True),
    ("gh pr create -R: the same title", bash(
        "gh pr create -R O/lds --title 'Link names on every page' --body x"), True),
    ("the same title in another repo passes", bash(
        "gh api repos/O/tools/pulls -f title='Link names on every page' -f head=b -f base=main -f body=x"), False),
    ("the same title with the marker passes", bash(
        "gh api repos/O/lds/pulls -f title='Link names on every page' -f head=b -f base=main "
        "-f body='Sweep authorized: cmsg_0123456789'"), False),
    ("one instance in a notes repo passes", bash(
        "gh api repos/O/lds/pulls -f title='Link the name on the bias page' -f head=b -f base=main -f body=x"), False),
    ("mcp: the same title", {"tool_name": "mcp__github__create_pull_request", "tool_input": {
        "owner": "O", "repo": "lds", "title": "Fix all remaining instances of the hat", "body": "x"}}, True),
    ("mcp: sweep in the body only", mcp("Replace bare mid", "Mechanical sweep of bare mid"), True),
    ("gh api: sweep in a heredoc body", bash(
        "gh api repos/o/r/pulls -f title=Replace -F body=@- <<'EOF'\nit's a mechanical sweep\nEOF"), True),
    ("gh api: sweep in a substituted heredoc body", bash(
        "gh api repos/o/r/pulls -f title=Replace -f body=\"$(cat <<'EOF'\nit's a mechanical sweep\nEOF\n)\""), True),
    ("gh api: a create that is captured", bash(
        "n=\"$(gh api repos/o/r/pulls -f title='Sweep lds' -f body=x --jq .number)\""), True),
    ("gh api: a comment on the next line is not the body", bash(
        "gh api repos/o/r/pulls -f title=Fix -f body=x\n"
        "gh api repos/o/r/issues/5/comments -f body='a sweep'"), False),
    ("gh pr create behind a wrapper", bash("xargs gh pr create --title 'Sweep lds'"), True),
    ("gh pr create that a comment quotes", bash(
        "gh pr comment 5 --body 'use gh pr create --title sweep'"), False),
    ("gh api: an explicit -X POST is a create", bash(
        "gh api -X POST repos/O/R/pulls -f title='Fix def' -f head=b -f base=main "
        "-f body='Mechanical sweep'"), True),
    ("gh api: the --raw-field= spelling is read", bash(
        "gh api repos/O/R/pulls --raw-field=title='Fix def' -f head=b -f base=main "
        "--raw-field=body='Mechanical sweep'"), True),
    ("gh api: a body that says it is not a sweep passes", bash(
        "gh api repos/O/R/pulls -f title='Fix def' -f head=b -f base=main "
        "-f body='Not a sweep: only the line I edited.'"), False),
    ("gh api: a chained comment's body is not the PR body", bash(
        "gh api repos/O/R/pulls -f title='Fix def' -f head=b -f base=main -f body=x "
        "&& gh api repos/O/R/issues/3/comments -f body='mechanical sweep notes'"), False),
    ("gh api: an env prefix is still read", bash(
        "GH_REPO=O/R gh api repos/O/R/pulls -f title='Sweep defs' -f head=b -f base=main"), True),
    ("gh api: a timeout prefix is still read", bash(
        "timeout 30 gh api repos/O/R/pulls -f title='Sweep defs' -f head=b -f base=main"), True),
    ("gh api: a full API URL is read", bash(
        "gh api https://api.github.com/repos/O/R/pulls -f title='Sweep defs' -f head=b"), True),
    ("gh api: a chained PATCH does not hide the create", bash(
        "gh api repos/O/R/pulls -f title='Sweep defs' -f head=b -f base=main -f body=x "
        "&& gh api -X PATCH repos/O/R/issues/3 -f state=open"), True),
]


def with_files(payload, tmp):
    """Point the BODYFILE and AUTHFILE placeholders at real body files."""
    if payload.get("tool_name") != "Bash":
        return payload
    cmd = payload["tool_input"]["command"]
    cmd = cmd.replace("BODYFILE", sh_path(os.path.join(tmp, "body.md")))
    cmd = cmd.replace("AUTHFILE", sh_path(os.path.join(tmp, "auth.md")))
    return bash(cmd)


def main():
    import tempfile
    tmp = tempfile.mkdtemp()
    with open(os.path.join(tmp, "body.md"), "w", encoding="utf-8") as f:
        f.write("Part of #3567.\n\nMechanical sweep of bare mid in the sources.\n")
    with open(os.path.join(tmp, "auth.md"), "w", encoding="utf-8") as f:
        f.write("Sweep defs.\n\nSweep authorized: cmsg_0123456789, 'sweep lds'\n")
    bad = 0
    for name, payload, expect in CASES:
        got = run(with_files(payload, tmp))
        ok = (got is not None) == expect
        print(("ok  " if ok else "FAIL"), name)
        bad += not ok
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    ok = p.returncode == 0 and not p.stdout.strip()
    print(("ok  " if ok else "FAIL"), "bad stdin fails open")
    bad += not ok
    for name, payload, warns in (("Bash", bash("gh pr create --title 'Sweep lds'"), False),
                                 ("MCP", mcp("Sweep lds"), True)):
        p = run_without(HOOK, "shellcmd.py", payload)
        ok = p.returncode == 0 and "cannot load" in p.stderr and bool(p.stdout.strip()) == warns
        print(("ok  " if ok else "FAIL"), f"no shellcmd.py: {name}")
        bad += not ok
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

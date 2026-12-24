#!/usr/bin/env python3
"""Tests for hooks/no-open-work-in-resolved-thread.py.

Run: python3 hooks/test-no-open-work-in-resolved-thread.py [hooks/no-open-work-in-resolved-thread.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-open-work-in-resolved-thread.py")
RESOLVE = "mcp__hearthbot__set_thread_resolved"
OWN = "cmsg_014QLd5McmoUEgMPRiXeVnjS4BoPcuu2peeai1pGZnWpdv"
OTHER = "cmsg_014QLd5McmoUEgMPRiXeVnjSOTHER"

WAKE = {"type": "user", "message": {"role": "user", "content":
        f'<wake reason="spawn"><thread ts="{OWN}"><message>You are a Thread Session created '
        'by this project</message></thread></wake>'}}
COORD_WAKE = {"type": "user", "message": {"role": "user", "content":
              f'<wake reason="mention"><thread ts="{OWN}"></thread></wake>'}}

_uid = [0]


def resolve(value, thread_id=None, error=False):
    _uid[0] += 1
    uid = f"r{_uid[0]}"
    args = {"resolved": value}
    if thread_id:
        args["thread_id"] = thread_id
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": uid, "name": RESOLVE, "input": args}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid, "is_error": error,
             "content": "denied by hook" if error else "ok"}]}},
    ]


def bash(cmd):
    return ("Bash", {"command": cmd})


API_CREATE = bash("gh api repos/Morrison-Lab/ai-config/pulls -f title=t -f head=b -f base=main")
MCP_CREATE = ("mcp__github__create_pull_request", {"owner": "o", "repo": "r"})

POST = "mcp__hearthbot__post_message"
NOT_CLEAN_TEXT = ("PR is open; I'll merge it once CI is clean.\n\n**Stopping Point**: "
                  "Not a clean stopping point / work remains queued: the lesson PR is open.")
CLEAN_TEXT = "**Stopping Point**: Clean stopping point reached. UMS executed: recorded X."
NOT_CLEAN_POST = (POST, {"text": NOT_CLEAN_TEXT})
CLEAN_POST = (POST, {"text": CLEAN_TEXT})
RESOLVE_CALL = (RESOLVE, {"resolved": True})


QUOTE_TEXT = ("The hook denies a post saying 'Not a clean stopping point' "
              "from a resolved thread.")
QUOTE_POST = (POST, {"text": QUOTE_TEXT})


def post(text, tool=POST):
    _uid[0] += 1
    uid = f"p{_uid[0]}"
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": uid, "name": tool, "input": {"text": text}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid, "content": "{}"}]}},
    ]


def tool_result_with(text):
    _uid[0] += 1
    uid = f"e{_uid[0]}"
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": uid, "name": "mcp__claude-code-remote__get_event",
             "input": {}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid, "content": text}]}},
    ]


def ums_started():
    _uid[0] += 1
    uid = f"s{_uid[0]}"
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": uid, "name": "Skill", "input": {"skill": "ums"}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid, "content": "Launching skill: ums"}]}},
    ]


# (name, (tool, input), transcript entries, should_deny)
CASES = [
    ("gh api create after own resolve denies", API_CREATE, [WAKE, *resolve(True)], True),
    ("MCP create after own resolve denies", MCP_CREATE, [WAKE, *resolve(True)], True),
    ("gh pr create after own resolve denies", bash("git push -u origin b && gh pr create --fill"),
     [WAKE, *resolve(True)], True),
    ("create with -X POST after own resolve denies",
     bash("gh api -X POST repos/o/r/pulls --input body.json"), [WAKE, *resolve(True)], True),
    ("create via thread_id equal to own denies", API_CREATE, [WAKE, *resolve(True, OWN)], True),
    ("reopened after resolve allows", API_CREATE, [WAKE, *resolve(True), *resolve(False)], False),
    ("never resolved allows", API_CREATE, [WAKE], False),
    ("resolve denied by a hook does not count", API_CREATE, [WAKE, *resolve(True, error=True)], False),
    ("resolving another thread does not count", API_CREATE, [WAKE, *resolve(True, OTHER)], False),
    ("coordinator is not checked", API_CREATE, [COORD_WAKE, *resolve(True)], False),
    ("listing PRs is not a create", bash("gh api repos/o/r/pulls?state=open"),
     [WAKE, *resolve(True)], False),
    ("GET with fields is not a create", bash("gh api -X GET repos/o/r/pulls -f state=open"),
     [WAKE, *resolve(True)], False),
    ("commenting on a PR is not a create",
     bash("gh api repos/o/r/pulls/5/comments -f body=x"), [WAKE, *resolve(True)], False),
    ("merging is not a create", bash("gh api -X PUT repos/o/r/pulls/5/merge"),
     [WAKE, *resolve(True)], False),
    ("other tool is not checked", ("Read", {"file_path": "x"}), [WAKE, *resolve(True)], False),
    ("git push after own resolve denies", bash("git push -u origin claude/x"),
     [WAKE, *resolve(True)], True),
    ("git push before any resolve allows", bash("git push -u origin claude/x"), [WAKE], False),
    ("not-clean post after own resolve denies", NOT_CLEAN_POST, [WAKE, *resolve(True)], True),
    ("clean post after own resolve allows", CLEAN_POST, [WAKE, *resolve(True)], False),
    ("resolve after a not-clean post denies", RESOLVE_CALL, [WAKE, *post(NOT_CLEAN_TEXT)], True),
    ("resolve after a later clean post allows", RESOLVE_CALL,
     [WAKE, *post(NOT_CLEAN_TEXT), *post(CLEAN_TEXT)], False),
    ("resolving another thread after a not-clean post allows",
     (RESOLVE, {"resolved": True, "thread_id": OTHER}), [WAKE, *post(NOT_CLEAN_TEXT)], False),
    ("reopening is never denied", (RESOLVE, {"resolved": False}),
     [WAKE, *post(NOT_CLEAN_TEXT), *resolve(True)], False),
    # Regression for the 2026-12-01 order: main PR merged, UMS started, the
    # thread resolved, then UMS committed, pushed and opened its lesson PR.
    ("regression: UMS started, resolved, then push",
     bash("git commit -qm 'ums: lesson' && git push -u origin claude/ums"),
     [WAKE, *ums_started(), *resolve(True)], True),
    ("regression: UMS started, resolved, then lesson PR", API_CREATE,
     [WAKE, *ums_started(), *resolve(True)], True),
    ("regression fixed: reopened before the lesson PR", API_CREATE,
     [WAKE, *ums_started(), *resolve(True), *resolve(False)], False),
    # PR creation shapes (scripts/lib/pr_create.py), each after a resolve.
    ("if-wrapped gh pr create denies", bash("if gh pr create --fill; then echo ok; fi"),
     [WAKE, *resolve(True)], True),
    ("timeout-wrapped gh api create denies",
     bash("timeout 60 gh api repos/o/r/pulls -f title=t -f head=b"), [WAKE, *resolve(True)], True),
    ("gh api create with one repo variable denies",
     bash('gh api "repos/$REPO/pulls" -f title=t'), [WAKE, *resolve(True)], True),
    ("semicolon in a field before the endpoint still denies",
     bash('gh api -f title=t -f body="x;y" repos/o/r/pulls'), [WAKE, *resolve(True)], True),
    ("curl POST to pulls denies",
     bash("curl -X POST https://api.github.com/repos/o/r/pulls -d @b.json"), [WAKE, *resolve(True)], True),
    ("a pulls path inside a comment body is not a create",
     bash("gh api repos/o/r/issues/5/comments -f body='see repos/o/r/pulls'"),
     [WAKE, *resolve(True)], False),
    ("gh pr create inside a commit message is not a create",
     bash('git commit -m "docs; gh pr create usage"'), [WAKE, *resolve(True)], False),
    ("gh pr create in a heredoc body is not a create",
     bash("cat > f.md <<'EOF'\ngh pr create --fill\nEOF"), [WAKE, *resolve(True)], False),
    ("gh pr new (alias) denies", bash("gh pr new -t x"), [WAKE, *resolve(True)], True),
    ("gh pr create inside bash -c denies", bash('bash -c "gh pr create -t x"'),
     [WAKE, *resolve(True)], True),
    ("gh pr create in a backtick substitution denies", bash("echo `gh pr create -t x`"),
     [WAKE, *resolve(True)], True),
    ("curl POST with a repo variable denies",
     bash("curl -X POST https://api.github.com/repos/$REPO/pulls -d @b.json"),
     [WAKE, *resolve(True)], True),
    ("a method in a short cluster denies", bash("gh api -iXPOST repos/o/r/pulls"), [WAKE, *resolve(True)], True),
    ("-X=GET with fields is a read", bash("gh api -X=GET repos/o/r/pulls -f state=open"), [WAKE, *resolve(True)], False),
    ("attached -f field value denies", bash("gh api repos/o/r/pulls -ftitle=x -fhead=b"),
     [WAKE, *resolve(True)], True),
    ("backticked push in a single-quoted commit message is not a push",
     bash("git commit -m 'msg `git push` x'"), [WAKE, *resolve(True)], False),
    ("backticked gh pr create in a heredoc body is not a create",
     bash("gh pr comment 5 --body-file - <<'EOF'\nrun `gh pr create`\nEOF"), [WAKE, *resolve(True)], False),
    ("xargs with options before git push denies", bash("echo a | xargs -n1 git push"),
     [WAKE, *resolve(True)], True),
    ("apostrophes in double quotes do not hide a substitution",
     bash('echo "Don\'t merge yet"\nurl="$(gh pr create --fill)"\necho "PR\'s at done"'),
     [WAKE, *resolve(True)], True),
    ("apostrophe beside a pushing substitution denies", bash('echo "don\'t $(git push) won\'t"'),
     [WAKE, *resolve(True)], True),
    ("escaped backtick in double quotes is literal",
     bash('git commit -m "run \\`git push\\` later"'), [WAKE, *resolve(True)], False),
    ("absolute-path xargs push denies", bash("echo m | /usr/bin/xargs git push o"),
     [WAKE, *resolve(True)], True),
    ("xargs sh -c git push denies", bash("xargs -I{} sh -c 'git push o {}'"),
     [WAKE, *resolve(True)], True),
    ("apostrophe in a comment does not hide a later backtick push",
     bash("echo hi # it's\nx=`git push`"), [WAKE, *resolve(True)], True),
    ("apostrophe in a comment does not hide a quoted $() create",
     bash('# don\'t\necho "url: $(gh pr create -t a -b b)"'), [WAKE, *resolve(True)], True),
    ("quoted paren inside $() does not end it", bash('echo "$(echo ")" ; git push)"'),
     [WAKE, *resolve(True)], True),
    ("xargs -i git push denies", bash("echo o | xargs -i git push o {}"), [WAKE, *resolve(True)], True),
    ("xargs -rI {} git push denies", bash("echo o | xargs -rI {} git push o {}"),
     [WAKE, *resolve(True)], True),
    ("xargs --max-args 1 git push denies", bash("echo o | xargs --max-args 1 git push o"),
     [WAKE, *resolve(True)], True),
    ("xargs bash -lc git push denies", bash("xargs bash -lc 'git push o'"), [WAKE, *resolve(True)], True),
    ("# inside a backtick body does not hide a later push", bash("echo `echo #x` $(git push)"),
     [WAKE, *resolve(True)], True),
    ("# inside a backtick body does not hide a later backtick push",
     bash("echo `echo #x` `git push`"), [WAKE, *resolve(True)], True),
    ("# inside a backtick body does not hide a later create",
     bash("x=`date #now`; y=$(gh pr create -t a -b b)"), [WAKE, *resolve(True)], True),
    ("xargs bash -ce git push denies", bash("xargs bash -ce 'git push o'"), [WAKE, *resolve(True)], True),
    ("xargs bash -c -e git push denies", bash("xargs bash -c -e 'git push o'"),
     [WAKE, *resolve(True)], True),
    ("xargs -J git push denies", bash("echo o | xargs -J % git push o %"), [WAKE, *resolve(True)], True),
    ("# right after a substitution's ) is not a comment",
     bash('u=https://github.com/o/r/blob/$(git rev-parse HEAD)#L10; pr="$(gh pr create -t a -b b)"'),
     [WAKE, *resolve(True)], True),
    ("# right after $(...) does not hide a later quoted push",
     bash('u=$(true)#L1; out="$(git push)"'), [WAKE, *resolve(True)], True),
    ("xargs bash -c -o pipefail git push denies", bash("xargs bash -c -o pipefail 'git push'"),
     [WAKE, *resolve(True)], True),
    ("xargs sh -c gh pr create denies", bash("printf x | xargs sh -c 'gh pr create -t a -b b'"),
     [WAKE, *resolve(True)], True),
    ("xargs timeout sh -c git push denies", bash("xargs -I{} timeout 120 sh -c 'git push origin {}'"),
     [WAKE, *resolve(True)], True),
    ("xargs env bash -c gh pr create denies", bash("ls | xargs env X=1 bash -c 'gh pr create -t a -b b'"),
     [WAKE, *resolve(True)], True),
    ("xargs timeout sh -c git push with $0 bash denies",
     bash("xargs -I{} timeout 60 sh -c 'git push origin \"$1\"' bash {}"), [WAKE, *resolve(True)], True),
    ("xargs nohup sh -c git push denies", bash("xargs -P2 -n1 nohup sh -c 'git push'"),
     [WAKE, *resolve(True)], True),
    ("xargs echo git push is not a push", bash("echo x | xargs echo git push"),
     [WAKE, *resolve(True)], False),
    # git push shapes.
    ("git push inside sh -c denies", bash('sh -c "git push origin b"'), [WAKE, *resolve(True)], True),
    ("xargs git push denies", bash("echo a | xargs git push"), [WAKE, *resolve(True)], True),
    ("unparsable command with a git push denies", bash("git commit -m $'a\\'b' && git push"),
     [WAKE, *resolve(True)], True),
    ("MCP push_files after own resolve denies", ("mcp__github__push_files", {"files": []}),
     [WAKE, *resolve(True)], True),
    ("MCP create_or_update_file after own resolve denies",
     ("mcp__github__create_or_update_file", {"path": "x"}), [WAKE, *resolve(True)], True),
    ("MCP push_files before any resolve allows", ("mcp__github__push_files", {"files": []}),
     [WAKE], False),
    ("git -c push denies", bash("git -c k=v push"), [WAKE, *resolve(True)], True),
    ("git -C quoted path push denies", bash('git -C "/a b" push'), [WAKE, *resolve(True)], True),
    ("timeout-wrapped push denies", bash("timeout 60 git push"), [WAKE, *resolve(True)], True),
    ("absolute-path git push denies", bash("/usr/bin/git push"), [WAKE, *resolve(True)], True),
    ("git push named in quoted text is not a push", bash("echo 'then; git push'"),
     [WAKE, *resolve(True)], False),
    # Only the Stopping Point status line counts as not clean.
    ("post quoting the phrase mid-sentence is allowed after a resolve", QUOTE_POST,
     [WAKE, *resolve(True)], False),
    ("resolve after a post that only quotes the phrase allows", RESOLVE_CALL,
     [WAKE, *post(QUOTE_TEXT)], False),
    ("another MCP post_message is not a thread reply", RESOLVE_CALL,
     [WAKE, *post(NOT_CLEAN_TEXT, tool="mcp__slack__post_message")], False),
    # A tool result that quotes another thread's spawn wake does not make it ours.
    ("spawn wake inside a tool result is not this session's", API_CREATE,
     [COORD_WAKE, *tool_result_with(WAKE["message"]["content"]), *resolve(True, OWN)], False),
]


def _write(path, entries):
    with open(path, "w", encoding="utf-8") as fh:
        for e in entries:
            fh.write(json.dumps(e) + "\n")


def run(tool, tool_input, entries, subagent=None):
    """Run the hook; with `subagent` entries, the call is made inside a subagent
    whose transcript sits under the session's `<id>/subagents/` directory."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "session.jsonl")
        _write(path, entries)
        if subagent is not None:
            sub_dir = os.path.join(tmp, "session", "subagents")
            os.makedirs(sub_dir)
            path = os.path.join(sub_dir, "agent-abc.jsonl")
            _write(path, subagent)
        payload = {"tool_name": tool, "tool_input": tool_input, "transcript_path": path}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                             capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise AssertionError(f"exit {out.returncode}: {out.stderr}")
    if not out.stdout.strip():
        return False
    return json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def main() -> int:
    failures = 0
    for name, (tool, tool_input), entries, want in CASES:
        got = run(tool, tool_input, entries)
        if got != want:
            failures += 1
            print(f"FAIL {name}: deny={got}, want {want}")
        else:
            print(f"ok   {name}")
    # A push made inside a subagent after the session resolved is checked
    # against the session's transcript, not the subagent's own.
    sub_cases = [
        ("subagent push after the session resolved denies", bash("git push -u origin claude/ums"),
         [WAKE, *ums_started(), *resolve(True)], True),
        ("subagent push in an unresolved session allows", bash("git push -u origin claude/ums"),
         [WAKE, *ums_started()], False),
    ]
    for name, (tool, tool_input), entries, want in sub_cases:
        got = run(tool, tool_input, entries, subagent=[{"type": "user", "message": {
            "role": "user", "content": "Record the lesson and open a PR."}}])
        if got != want:
            failures += 1
            print(f"FAIL {name}: deny={got}, want {want}")
        else:
            print(f"ok   {name}")
    # A malformed payload fails open.
    out = subprocess.run([sys.executable, HOOK], input="not json",
                         capture_output=True, text=True, timeout=30)
    if out.returncode != 0 or out.stdout.strip():
        failures += 1
        print("FAIL malformed payload should pass silently")
    total = len(CASES) + 3
    print(f"{total - failures}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Regression test for no-push-without-pr-body-refresh.py (ai-config#5871)."""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-push-without-pr-body-refresh.py")


def prompt(text="go"):
    return {"type": "user", "message": {"content": [{"type": "text", "text": text}]}}


def continuation(text="Check the PR again."):
    """A scheduled check-in: a meta record that opens a real turn."""
    return {"type": "user", "isMeta": True, "promptSource": "sdk",
            "message": {"content": [{"type": "text", "text": text}]}}


def call(name, **inputs):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": name, "input": inputs}]}}


def result():
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}


PUSH = call("Bash", command="git push -u origin claude/x")
PUSH_C = call("Bash", command="git -C /repo push origin HEAD")
MCP_PUSH = call("mcp__github__push_files", owner="o", repo="r", branch="b", files=[])
EDIT_BODY = call("mcp__github__update_pull_request", owner="o", repo="r", pullNumber=1, body="x")
EDIT_TITLE = call("mcp__github__update_pull_request", owner="o", repo="r", pullNumber=1, title="t")
EDIT_OTHER = call("mcp__github__update_pull_request", owner="o", repo="r", pullNumber=1, draft=False)
CREATE = call("mcp__github__create_pull_request", owner="o", repo="r", title="t", head="b", base="main")
GH_EDIT = call("Bash", command="gh pr edit 12 --body-file /tmp/b.md")
GH_EDIT_LABEL = call("Bash", command="gh pr edit 12 --add-label P2")
GH_PATCH = call("Bash", command="gh api -X PATCH repos/o/r/pulls/12 -F body=@b.md")
GH_PATCH_COMMENT = call("Bash", command="gh api -X PATCH repos/o/r/pulls/comments/12 -f body=x")
GIT_LOG = call("Bash", command="git log --oneline -3")
GH_EDIT_MENTIONS_PUSH = call("Bash", command='gh pr edit 12 --body "after a git push, refresh"')
COMMIT_MENTIONS_PUSH = call("Bash", command='git commit -m "explain git push timing"')
ECHO_PUSH = call("Bash", command="echo git push")
CHAINED = call("Bash", command='git push origin b && gh pr edit 12 --body "x"')
CHAINED_REVERSED = call("Bash", command='gh pr edit 12 --body "x" && git push origin b')


def run(records, active=False):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.jsonl")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write("\n".join(json.dumps(r) for r in records))
        payload = json.dumps({"transcript_path": path, "session_id": "s" + str(id(records)),
                              "stop_hook_active": active})
        env = dict(os.environ, TMPDIR=tmp)
        return subprocess.run([sys.executable, HOOK], input=payload, capture_output=True,
                              text=True, env=env, check=True).stdout


def check(label, records, blocks, active=False):
    out = run(records, active)
    got = bool(out.strip()) and json.loads(out).get("decision") == "block"
    assert got == blocks, f"{label}: got {out!r}"
    print(f"PASS: {label}")


check("a push before a scheduled check-in is the earlier turn's (ai-config#6041)",
      [prompt(), PUSH, result(), continuation(), GIT_LOG], False)
check("git push with no body edit blocks", [prompt(), PUSH, result()], True)
check("git -C push with no body edit blocks", [prompt(), PUSH_C, result()], True)
check("MCP push_files with no body edit blocks", [prompt(), MCP_PUSH, result()], True)
check("update_pull_request body after the push is fine", [prompt(), PUSH, result(), EDIT_BODY], False)
check("update_pull_request title after the push is fine", [prompt(), PUSH, result(), EDIT_TITLE], False)
check("update_pull_request without title or body does not count",
      [prompt(), PUSH, result(), EDIT_OTHER], True)
check("create_pull_request after the push is fine", [prompt(), PUSH, result(), CREATE], False)
check("gh pr edit --body-file after the push is fine", [prompt(), PUSH, GH_EDIT], False)
check("gh pr edit --add-label does not count", [prompt(), PUSH, GH_EDIT_LABEL], True)
check("gh api PATCH on pulls/N after the push is fine", [prompt(), PUSH, GH_PATCH], False)
check("gh api PATCH on a review comment does not count", [prompt(), PUSH, GH_PATCH_COMMENT], True)
check("a body edit before the push does not count", [prompt(), EDIT_BODY, PUSH, result()], True)
check("a push in an earlier turn is not this turn's", [prompt(), PUSH, result(), prompt("next")], False)
check("no push is silent", [prompt(), GIT_LOG], False)
check("stop_hook_active never blocks again", [prompt(), PUSH, result()], False, active=True)
check("a body edit whose text mentions git push discharges the push",
      [prompt(), PUSH, GH_EDIT_MENTIONS_PUSH], False)
check("a commit message mentioning git push is not a push", [prompt(), COMMIT_MENTIONS_PUSH], False)
check("a push after a $'...' string blocks",
      [prompt(), call("Bash", command=r"git tag -m $'it\'s done' v1 && git push"), result()], True)
check("a push and then a body write with a $'...' string allows",
      [prompt(), call("Bash", command=r"git push && gh pr edit 1 --body $'it\'s done'"), result()], False)
UNREAD = """cat <<'E O'\nit's\nE O\ngit tag v1 && git push"""
check("a push in a command whose quoting cannot be read blocks",
      [prompt(), call("Bash", command=UNREAD), result()], True)
check("another gh call after an unreadable push does not hide it",
      [prompt(), call("Bash", command=UNREAD + " && gh pr view 1"), result()], True)
check("a body write in the next call clears an unreadable push",
      [prompt(), call("Bash", command=UNREAD), result(),
       call("Bash", command="gh pr edit 1 --body x"), result()], False)
check("echo git push is not a push", [prompt(), ECHO_PUSH], False)
check("a chained push then body edit is fine", [prompt(), CHAINED], False)
check("a chained body edit then push blocks", [prompt(), CHAINED_REVERSED], True)
print("all passed")


def test_wakes_after_a_block():
    """Each later wake is its own turn, so an old one never blocks again (ai-config#5421)."""
    peer = {"type": "user", "origin": {"kind": "peer"}, "message": {"content": "<agent-message>done</agent-message>"}}
    note = {"type": "user", "message": {"content": "<task-notification>x</task-notification>"}}
    for wake in (peer, note, {"type": "user", "message": {"content": '<wake reason="external-event">x</wake>'}}):
        check("a push before a wake is the earlier turn's", [prompt(), PUSH, result(), wake, GIT_LOG], False)


test_wakes_after_a_block()


def note_after(record, project=True, turns=False):
    """The PostToolUse output for one call, in a project thread or an ordinary session."""
    block = record["message"]["content"][0]
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.jsonl")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(prompt() if turns else {"type": "pr-link"}) + "\n")
        payload = json.dumps({"hook_event_name": "PostToolUse", "transcript_path": path,
                              "tool_name": block["name"], "tool_input": block["input"]})
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDE_CODE_PROJECTS_SESSION", "CLAUDE_CODE_ENTRYPOINT")}
        if project:
            env["CLAUDE_CODE_PROJECTS_SESSION"] = "1"
        return subprocess.run([sys.executable, HOOK], input=payload, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=env, check=True).stdout


def test_note_where_the_stop_check_is_blind():
    """A project thread keeps no transcript, so the push itself draws the rule (ai-config#6037)."""
    for label, record, wanted in (
            ("git push", PUSH, True), ("MCP push_files", MCP_PUSH, True),
            ("a body edit then a push", CHAINED_REVERSED, True),
            ("a push then a body edit", CHAINED, False), ("a body edit", GH_EDIT, False),
            ("a commit that mentions git push", COMMIT_MENTIONS_PUSH, False)):
        out = note_after(record)
        got = bool(out) and "title and body" in json.loads(out)["hookSpecificOutput"]["additionalContext"]
        assert got == wanted, f"{label}: {out!r}"
        print(f"PASS: with no transcript, {label} {'draws' if wanted else 'draws no'} note")
    assert not note_after(PUSH, project=False), "an ordinary session has the Stop check"
    assert not note_after(PUSH, turns=True), "a project thread with a transcript has the Stop check"
    print("PASS: a readable transcript leaves the push to the Stop check")


test_note_where_the_stop_check_is_blind()

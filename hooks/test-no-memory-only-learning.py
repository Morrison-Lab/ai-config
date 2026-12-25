#!/usr/bin/env python3
"""Tests for hooks/no-memory-only-learning.py (ai-config#4698).

Run: python3 hooks/test-no-memory-only-learning.py [hooks/no-memory-only-learning.py]
"""
import json
import os
import subprocess
import sys
import tempfile
import uuid

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-memory-only-learning.py")
MEM = "/tmp/claude/memory/team/silo/MEMORY.md"


def user(text):
    return {"type": "user", "message": {"content": [{"type": "text", "text": text}]}}


def tool(name, **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}


def call(name, error, **inp):
    """A tool call and its result, as two records."""
    use = tool(name, **inp)
    use["message"]["content"][0]["id"] = "t1"
    return [use, {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "t1", "is_error": error, "content": "x"}]}}]


def post(text):
    """A project thread's reply, which only this tool delivers (#5075)."""
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "p1", "name": "mcp__hearthbot__post_message",
         "input": {"text": text, "update_type": "result"}}]}}


def say(text):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


# (events, should_block, label)
CASES = [
    ([user("learn this"), tool("Write", file_path=MEM)], True, "memory only"),
    ([user("learn this"), tool("Edit", file_path="/x/memory/a.md")], True, "memory dir edit only"),
    ([user("learn this"), *call("Write", True, file_path=MEM)], False, "the memory write failed (ai-config#5332)"),
    ([user("learn this"), *call("Write", False, file_path=MEM)], True, "the memory write worked"),
    ([user("learn this"), tool("Write", file_path=MEM), *call("Write", True, file_path=MEM)], True,
     "one memory write failed, another did not"),
    ([user("learn this"), tool("Write", file_path=MEM), tool("Write", file_path="/r/ai-config/hooks/x.py")],
     False, "hook written too"),
    ([user("learn this"), tool("Write", file_path=MEM), tool("Write", file_path="/r/ai-config/shared/workflow/a.md")],
     False, "shared fragment written too"),
    ([user("learn this"), tool("Write", file_path=MEM), tool("Edit", file_path="/r/ai-config/skills/ums/SKILL.md")],
     False, "skill written too (write-know-how-into-skills)"),
    ([user("learn this"), tool("Write", file_path=MEM), tool("Edit", file_path="/r/lds/.claude/skills/render/SKILL.md")],
     False, "repo-local skill written too"),
    ([user("learn this"), tool("Write", file_path=MEM), tool("mcp__github__issue_write", title="x")],
     False, "issue filed"),
    ([user("learn this"), tool("Write", file_path=MEM), say("Done.\nMechanism: https://github.com/o/r/pull/1")],
     False, "mechanism cited"),
    ([user("learn this"), tool("Write", file_path=MEM), say("memory only: a one-off device path")],
     False, "memory-only reason stated"),
    ([user("learn this"), tool("Write", file_path=MEM), post("Done.\nMechanism: https://github.com/o/r/pull/1")],
     False, "mechanism cited in a posted reply (#5075)"),
    ([user("learn this"), tool("Write", file_path=MEM), post("memory only: a one-off device path")],
     False, "memory-only reason in a posted reply (#5075)"),
    ([user("learn this"), tool("Write", file_path=MEM), post("Saved it to memory.")],
     True, "a posted reply with no reason (#5075)"),
    ([user("learn this"), tool("Write", file_path=MEM), say("memory only: a one-off device path"), post("Saved it.")],
     True, "a reason in narration the user never sees, before the post"),
    ([user("learn this"), tool("Write", file_path=MEM), post("Saved it."), say("memory only: a one-off device path")],
     True, "a reason in narration the user never sees, after the post"),
    ([user("old"), tool("Write", file_path=MEM), say("ok"), user("next"), say("hi")], False,
     "an earlier turn's memory write is not this turn's"),
    ([user("hi"), say("hello")], False, "no memory write"),
    ([user("learn this"), tool("Write", file_path=MEM),
      tool("Bash", command="echo 'remember to note this in AGENTS.md sometime'")],
     True, "a path mentioned in an echo is not repo work"),
    ([user("learn this"), tool("Write", file_path=MEM),
      tool("TodoWrite", todos=[{"content": "add note to shared/workflow/foo.md"}])],
     True, "a path in a todo item is not repo work"),
    ([user("learn this"), tool("Write", file_path=MEM), tool("Grep", pattern="hooks/x.py")],
     True, "a path in a search pattern is not repo work"),
    ([user("learn this"), tool("Write", file_path=MEM),
      tool("Bash", command="git add hooks/x.py && git commit -m x")],
     False, "a git commit naming a hook is repo work"),
    ([user("learn this"), tool("mcp__memory__memory_write", path="/channel_private/a.md", content="x")],
     True, "a hosted memory-tool write with no repo change"),
    ([user("learn this"), tool("mcp__memory__memory_append", path="/channel_private/a.md", content="x")],
     True, "a hosted memory-tool append with no repo change"),
    ([user("learn this"), tool("mcp__memory__memory_write", path="/channel_private/a.md", content="x"),
      tool("Bash", command="gh api repos/o/r/pulls -f title=t -f head=b -f base=main")],
     False, "a PR opened through the REST API is repo work"),
    ([user("learn this"), tool("mcp__memory__memory_write", path="/channel_private/a.md", content="x"),
      tool("Bash", command="gh api repos/o/r/pulls/5")],
     True, "reading a PR is not repo work"),
    ([user("merge psw#833"), tool("mcp__memory__memory_append", path="/channel_private/a.md", content="x"),
      tool("Bash", command="gh api -X PUT repos/o/r/pulls/833/merge -f merge_method=squash -f sha=1d58d40")],
     True, "merging a PR is not recording a learning"),
    ([user("learn this"), tool("mcp__memory__memory_append", path="/channel_private/a.md", content="x"),
      tool("Bash", command="gh api repos/o/r/issues/5/comments -f body=done")],
     True, "a PR comment is not recording a learning"),
    ([user("learn this"), tool("mcp__memory__memory_append", path="/channel_private/a.md", content="x"),
      tool("Bash", command="gh api repos/o/r/issues -f title=t -f body=b")],
     False, "an issue filed through the REST API is repo work"),
    ([user("learn this"), tool("mcp__memory__memory_write", path="/channel_private/a.md", content="x"),
      say("memory only: a one-off device path")],
     False, "memory-tool write with a stated reason"),
    ([user("learn this"), tool("mcp__memory__memory_read", path="/channel_private/a.md")],
     False, "a memory read is not a write"),
]

# ai-config#6566: which calls file an issue, open a PR or push, after a memory write.
MEMORY_WRITE = tool("mcp__memory__memory_write", path="/channel_private/a.md", content="x")
API = "https://api.github.com/repos/o/r"
CASES += [
    ([user("learn this"), MEMORY_WRITE, tool(name, **inp)], block, f"{label} ({name})")
    for block, label, name, inp in [
        (True, "closing an issue", "mcp__github__issue_write", {"method": "update", "state": "closed"}),
        (False, "filing an issue", "mcp__github__issue_write", {"method": "create", "title": "x"}),
        (False, "filing an issue", "mcp__github__create_issue", {"title": "x"}),
        (False, "issue_write creates by default", "mcp__github__issue_write", {"title": "x"}),
        (False, "pushing files", "mcp__github__push_files", {"branch": "b", "files": []}),
        (True, "a push that names no repo-work path", "Bash", {"command": "git push -u origin b"}),
        (False, "opening a PR", "mcp__github__create_pull_request_with_copilot", {"title": "x"}),
        (False, "deleting a repo file", "mcp__github__delete_file", {"path": "a.md"}),
        (False, "writing a repo file", "mcp__github__create_or_update_file", {"path": "a.md"}),
        (False, "gh issue new", "Bash", {"command": "gh issue new --title t --body-file b.md"}),
        (True, "listing issues with fields", "Bash", {"command": "gh api -X GET repos/o/r/issues -f state=open"}),
        (True, "a command inside an echo", "Bash", {"command": "echo 'gh api repos/o/r/issues -f title=t'"}),
        (False, "--field", "Bash", {"command": "gh api repos/o/r/issues --field title=t"}),
        (False, "--input", "Bash", {"command": "gh api repos/o/r/issues --input body.json"}),
        (False, "gh issue create", "Bash", {"command": "gh issue create --title t --body-file b.md"}),
        (False, "gh pr new, wrapped", "Bash", {"command": "timeout 60 gh pr new --title t --body-file b.md"}),
        (True, "gh issue close", "Bash", {"command": "gh issue close 5"}),
        (False, "curl with data", "Bash", {"command": f"curl -d @b.json {API}/issues"}),
        (True, "curl -G with data", "Bash", {"command": f"curl -G -d state=open {API}/issues"}),
        (True, "curl whose last -X is GET", "Bash", {"command": f"curl -X POST -X GET -d @b.json {API}/pulls"}),
        (True, "curl comment", "Bash", {"command": f"curl -d @b.json {API}/issues/5/comments"}),
    ]
]
CASES += [
    ([user("learn this"), tool(name, **{key: path})], True, f"memory path {path!r} ({name})")
    for name, key, path in [
        ("mcp__memory__memory_write", "path", "channel_private/a.md"),
        ("mcp__memory__memory_append", "path", "./memory/a.md"),
        ("mcp__memory__memory_str_replace", "path", "memories/a.md"),
        ("Write", "file_path", "memory/a.md"),
    ]
]


def run(events):
    path = os.path.join(tempfile.gettempdir(), f"test-nmol-{uuid.uuid4().hex}.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e) + "\n")
    try:
        p = subprocess.run([sys.executable, HOOK], input=json.dumps({"transcript_path": path}),
                           capture_output=True, text=True)
    finally:
        os.remove(path)
    return p.returncode, p.stdout


def main():
    fails = 0
    for events, block, label in CASES:
        rc, out = run(events)
        blocked = '"decision": "block"' in out
        ok = rc == 0 and blocked == block
        print(("  ok      " if ok else "  FAIL    ") + label)
        fails += 0 if ok else 1
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    ok = p.returncode == 0 and not p.stdout
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    total = len(CASES) + 1
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

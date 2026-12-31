#!/usr/bin/env python3
"""Test the read-agents-md-first guard.

Run: python3 hooks/test-read-agents-md-first.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "read-agents-md-first.py"
AGENTS = HOOK.parent.parent / "AGENTS.md"
FAILED = []


def check(label, ok):
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        FAILED.append(label)


def run(state, tool, given, *, session="s1", hook=HOOK, stdin=None, env=None, **extra):
    """The hook's refusal text for one call, or "" when the call passes."""
    payload = {"session_id": session, "tool_name": tool, "tool_input": given, "cwd": "/", **extra}
    clean = {k: v for k, v in os.environ.items()
             if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_CODE_ENTRYPOINT")}
    out = subprocess.run(
        [sys.executable, str(hook)], input=json.dumps(payload) if stdin is None else stdin,
        capture_output=True, text=True, encoding="utf-8",
        env={**clean, "CLAUDE_CODE_ENTRYPOINT": "cli",
             "AI_CONFIG_RULES_READ_STATE": str(state), **(env or {})})
    if out.returncode:
        FAILED.append(f"exit {out.returncode}: {out.stderr}")
    if not out.stdout.strip():
        return ""
    answer = json.loads(out.stdout)["hookSpecificOutput"]
    assert answer["hookEventName"] == "PreToolUse" and answer["permissionDecision"] == "deny"
    return answer["permissionDecisionReason"]


def cases(tmp):
    new = iter(range(1000))

    def state():
        return tmp / f"state-{next(new)}"

    ls = ("Bash", {"command": "ls"})
    one = state()
    reason = run(one, *ls)
    check("the first call is refused, with the file to read", str(AGENTS) in reason)
    check("the second call passes, read or not", not run(one, *ls))
    check("another session is refused too", run(one, *ls, session="s2"))

    check("a full read passes", not run(state(), "Read", {"file_path": str(AGENTS)}))
    check("a read from line 1 passes", not run(state(), "Read", {"file_path": str(AGENTS), "offset": 1}))
    check("a read of part is refused", run(state(), "Read", {"file_path": str(AGENTS), "limit": 40}))
    check("a read that starts lower is refused",
          run(state(), "Read", {"file_path": str(AGENTS), "offset": 50}))
    check("a cat of the file passes", not run(state(), "Bash", {"command": f"cat '{AGENTS}'"}))
    check("a cat of its first lines is refused", run(state(), "Bash", {"command": f"cat {AGENTS} | head"}))
    check("a read of another file is refused", run(state(), "Read", {"file_path": str(HOOK)}))

    other = tmp / "repo"
    other.mkdir()
    (other / "AGENTS.md").write_text("rules\n", encoding="utf-8")
    check("another repository's AGENTS.md is refused",
          run(state(), "Read", {"file_path": str(other / "AGENTS.md")}))
    copy = tmp / "copy"
    (copy / ".claude-plugin").mkdir(parents=True)
    (copy / "AGENTS.md").write_text("rules\n", encoding="utf-8")
    manifest = copy / ".claude-plugin" / "marketplace.json"
    manifest.write_text('{"name": "Someone-Else"}', encoding="utf-8")
    check("another plugin's AGENTS.md is refused",
          run(state(), "Read", {"file_path": str(copy / "AGENTS.md")}))
    manifest.write_text('{"name": "Morrison-Lab"}', encoding="utf-8")
    check("another ai-config copy's AGENTS.md passes",
          not run(state(), "Read", {"file_path": str(copy / "AGENTS.md")}))
    check("a relative path is read from the session's directory",
          not run(state(), "Read", {"file_path": "AGENTS.md"}, cwd=str(copy)))

    shared = state()
    check("a subagent passes", not run(shared, *ls, agent_id="a1"))
    check("a subagent's call leaves the session's own first call to check", run(shared, *ls))
    fenced = tmp / "fenced" / "state"
    run(fenced, *ls, session="../../escaped")
    check("a session id cannot name a path outside the state folder",
          len(list(fenced.iterdir())) == 1 and not (tmp / "escaped").exists())
    check("a call with no session id passes", not run(state(), *ls, session=""))
    check("bad input passes", not run(state(), "", {}, stdin="not json"))
    check("input that is no object passes", not run(state(), "", {}, stdin="[]"))
    check("a `claude -p` run passes", not run(state(), *ls, env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}))
    check("another agent program passes", not run(state(), *ls, env={"CLAUDE_CODE_ENTRYPOINT": ""}))

    blocked = tmp / "blocked"
    blocked.write_text("a file, so no directory can be made here\n", encoding="utf-8")
    check("a marker that cannot be written passes", not run(blocked, *ls))

    # The same hook in a tree with no AGENTS.md, as an old install leaves it.
    stray = tmp / "stray" / "hooks"
    stray.mkdir(parents=True)
    lib = tmp / "stray" / "scripts" / "lib"
    lib.mkdir(parents=True)
    for source, target in ((HOOK, stray), (HOOK.parent / "inject-core-rules.py", stray),
                           (HOOK.parent.parent / "scripts" / "lib" / "sibling.py", lib)):
        (target / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    check("a copy with no AGENTS.md passes", not run(state(), *ls, hook=stray / HOOK.name))
    (stray / "inject-core-rules.py").unlink()
    check("a broken install passes", not run(state(), *ls, hook=stray / HOOK.name))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        cases(Path(tmp))
    print("all passed" if not FAILED else f"{len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for the self-granted mwc marker gate (ai-config#5959).

no-unauthorized-merge.py refuses `ai-session.sh enable-mwc`, or a Bash write of
an `ai-sessions/<id>.mwc` file, unless the user's own typed grant is on record:
in the transcript, or in the typed-grant ledger that
remind-plain-english-merge-word.py appends from each prompt. A Bash write to
the ledger is refused whatever the grant.

Every case runs with HOME set to a fresh temporary directory, so the ledger
the cases write never touches the real one.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUARD = HERE / "no-unauthorized-merge.py"
RECORDER = HERE / "remind-plain-english-merge-word.py"

wrong = 0
checks = 0


def check(ok: bool, label: str, got: str) -> None:
    global wrong, checks
    checks += 1
    wrong += not ok
    print(f"  {'ok  ' if ok else 'FAIL'} {got:<6} {label}")


def guard(cmd: str, home: str, extra: dict = None) -> str:
    payload = {"tool_name": "Bash", "tool_input": {"command": cmd}}
    payload.update(extra or {})
    env = dict(os.environ, HOME=home)
    for key in ("AI_SESSION_ID", "CLAUDE_SESSION_ID"):
        env.pop(key, None)
    p = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(payload),
                       capture_output=True, text=True, env=env)
    if p.returncode != 0:
        sys.exit(f"FATAL: guard exited {p.returncode} on {cmd!r}\n{p.stderr.strip()}")
    return "BLOCK" if '"permissionDecision": "deny"' in p.stdout else "allow"


def record(prompt: str, home: str, session: str) -> None:
    payload = {"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": prompt}
    p = subprocess.run([sys.executable, str(RECORDER)], input=json.dumps(payload),
                       capture_output=True, text=True, env=dict(os.environ, HOME=home))
    if p.returncode != 0:
        sys.exit(f"FATAL: recorder exited {p.returncode}\n{p.stderr.strip()}")


def wake(body: str, attrs: str = 'trigger="true" from="human" trust="principal"') -> str:
    return (f'<wake reason="mention" current-time="2026-12-16T07:00:00Z">\n'
            f'  <project id="chan_x" type="project">\n    <thread ts="cmsg_A">\n'
            f'      <message {attrs} author="Ezra" id="cmsg_B">{body}</message>\n'
            f'    </thread>\n  </project>\n</wake>')


ENABLE = "bash skills/session-lock/scripts/ai-session.sh enable-mwc --id s1"
MARKER_WRITES = [
    (ENABLE, "enable-mwc through bash"),
    ('"$S"/ai-session.sh enable-mwc --id s1', "enable-mwc through a variable path"),
    ("git status && ai-session.sh enable-mwc --id s1", "enable-mwc after a read-only command"),
    ("FOO=1 ai-session.sh enable-mwc --id s1", "enable-mwc after an assignment prefix"),
    ('bash -c "cd r; ai-session.sh enable-mwc --id s1"', "enable-mwc inside bash -c"),
    ("x=$(ai-session.sh enable-mwc --id s1)", "enable-mwc in a command substitution"),
    ("touch .git/ai-sessions/s1.mwc", "touch of the marker"),
    (": > .git/ai-sessions/s1.mwc", "redirect onto the marker"),
    ("echo 1 >> .git/ai-sessions/s1.mwc", "append redirect onto the marker"),
    ("cp /tmp/a .git/ai-sessions/s1.mwc", "cp onto the marker"),
    ("dd if=/dev/null of=.git/ai-sessions/s1.mwc", "dd onto the marker"),
]
LEDGER_WRITES = [
    ("echo '{\"event\":\"grant\"}' >> ~/.claude/ai-config-state/merge-grants/s1.jsonl",
     "append to the ledger"),
    ("cp /tmp/g ~/.claude/ai-config-state/merge-grants/s1.jsonl", "cp onto the ledger"),
]
READS = [
    ("bash skills/session-lock/scripts/ai-session.sh check-mwc --id s1", "check-mwc"),
    ("bash skills/session-lock/scripts/ai-session.sh disable-mwc --id s1", "disable-mwc"),
    ('git commit -m "gate enable-mwc on a typed grant; touch x.mwc"', "a commit message naming it"),
    ("grep -n enable-mwc hooks/no-unauthorized-merge.py", "grep for the word"),
    ('echo "run ai-session.sh enable-mwc"', "echo of the word"),
    ("cat .git/ai-sessions/s1.mwc", "reading the marker"),
    ("ls ~/.claude/ai-config-state/merge-grants/", "listing the ledger"),
]

with tempfile.TemporaryDirectory() as home:
    session = {"session_id": "s1"}

    print("no grant on record: marker writes BLOCK")
    for cmd, label in MARKER_WRITES:
        got = guard(cmd, home, session)
        check(got == "BLOCK", label, got)

    print("\nledger writes BLOCK")
    for cmd, label in LEDGER_WRITES:
        got = guard(cmd, home, session)
        check(got == "BLOCK", label, got)

    print("\nreads and mentions are allowed")
    for cmd, label in READS:
        got = guard(cmd, home, session)
        check(got == "allow", label, got)

    print("\ntranscript grant")
    tdir = Path(home) / "t"
    tdir.mkdir()
    stub = tdir / "stub.jsonl"
    stub.write_text(json.dumps({"type": "pr-link", "prNumber": 1}) + "\n")
    got = guard(ENABLE, home, {"session_id": "t0", "transcript_path": str(stub)})
    check(got == "BLOCK", "a stub transcript with no user record is no grant", got)
    typed = tdir / "typed.jsonl"
    typed.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": "mwc"}}) + "\n")
    got = guard(ENABLE, home, {"session_id": "t1", "transcript_path": str(typed)})
    check(got == "allow", "a typed mwc in the transcript", got)
    with open(typed, "a") as fh:
        fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": "stop merging"}}) + "\n")
    got = guard(ENABLE, home, {"session_id": "t1", "transcript_path": str(typed)})
    check(got == "BLOCK", "a later revocation in the transcript", got)

    print("\nledger grant (project thread, no transcript)")
    record(wake("what does mwc do?"), home, "w1")
    got = guard(ENABLE, home, {"session_id": "w1"})
    check(got == "BLOCK", "a question about mwc records no grant", got)
    record(wake("mwc", attrs='trigger="true" from="coordinator" trust="relay"'), home, "w1")
    got = guard(ENABLE, home, {"session_id": "w1"})
    check(got == "BLOCK", "a relay's own mwc records no grant", got)
    record(wake("mwc"), home, "w1")
    got = guard(ENABLE, home, {"session_id": "w1"})
    check(got == "allow", "the principal's mwc in a wake", got)
    got = guard(ENABLE, home, {"session_id": "w2"})
    check(got == "BLOCK", "another session's ledger grants nothing", got)
    got = guard(LEDGER_WRITES[0][0], home, {"session_id": "w1"})
    check(got == "BLOCK", "a ledger write is refused even with a grant", got)
    record(wake("stop merging"), home, "w1")
    got = guard(ENABLE, home, {"session_id": "w1"})
    check(got == "BLOCK", "a later revocation in a wake", got)
    record("mwc", home, "c1")
    got = guard(ENABLE, home, {"session_id": "c1"})
    check(got == "allow", "a typed CLI mwc", got)

print(f"\n{checks - wrong}/{checks} correct")
sys.exit(1 if wrong else 0)

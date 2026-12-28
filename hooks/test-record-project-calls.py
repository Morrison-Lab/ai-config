#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Tests for hooks/record-project-calls.py and scripts/lib/call_ledger.py (ai-config#6772).

Each case sends real hook events to the recorder, then asks the two hooks that
read its file whether a post passes.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
import call_ledger  # noqa: E402

BASE = {key: value for key, value in os.environ.items()
        if key not in ("CLAUDE_CODE_PROJECTS_SESSION", "CLAUDE_CODE_ENTRYPOINT")}
GONE = os.path.join(tempfile.gettempdir(), "no-such-transcript-6772.jsonl")
READY = "lds#3251 is ready for your merge."
PENDING = "PR lds#3251 is still open."
LIST = "### MERGE ORDER\n\n1. ai-config#6342 is ready for merge.\n2. ai-config#6344 is ready for merge.\n"
READ = "gh api repos/Morrison-Lab/lds/pulls/3251"
OVERLAP = "python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config"
CLEAN = {"stdout": '{"number": 3251, "mergeable": true, "mergeable_state": "clean"}', "stderr": ""}
DIRTY = {"stdout": '{"number": 3251, "mergeable": false, "mergeable_state": "dirty"}', "stderr": ""}
failures = []


def check(name, got, want):
    if got != want:
        failures.append(name)
    print(f"{'ok' if got == want else 'FAIL'}: {name}" + ("" if got == want else f": {got!r}, want {want!r}"))


def run(hook, payload, folder, project=True):
    env = dict(BASE, AI_CONFIG_LEDGER_DIR=folder, TMPDIR=folder)
    if project:
        env["CLAUDE_CODE_PROJECTS_SESSION"] = "1"
    done = subprocess.run([sys.executable, os.path.join(HERE, hook)], text=True, encoding="utf-8", capture_output=True,
                          input=json.dumps({"session_id": "s-1", "transcript_path": GONE, **payload}),
                          env=env, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout


def record(folder, *events, **options):
    """Send each event to the recorder: a string is a prompt, a dict a finished call."""
    for count, event in enumerate(events):
        payload = ({"hook_event_name": "UserPromptSubmit", "prompt": event} if isinstance(event, str)
                   else {"hook_event_name": "PostToolUse", "tool_use_id": f"t{count}", **event})
        out = run("record-project-calls.py", payload, folder, **options)
        assert out == "", out


def bash(command, answer=CLEAN, **more):
    return {"tool_name": "Bash", "tool_input": {"command": command}, "tool_response": answer, **more}


def failed(command, error):
    return {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
            "tool_input": {"command": command}, "error": error}


def verdict(text, folder):
    """"deny", "notice" or "pass" from the hook that judges `text`."""
    hook = "no-merge-list-without-conflict-check.py" if text == LIST else "no-unfetched-pr-state-claim.py"
    out = run(hook, {"hook_event_name": "PreToolUse", "tool_name": "mcp__hearthbot__post_message",
                     "tool_input": {"text": text}}, folder)
    if not out.strip():
        return "pass"
    spec = json.loads(out)["hookSpecificOutput"]
    return spec.get("permissionDecision") or ("notice" if spec.get("additionalContext") else "?")


BROKEN = """
import runpy, sys
sys.path.insert(0, sys.argv[2])
import call_ledger
def fail(payload):
    raise OSError("disk full")
call_ledger.record = fail
runpy.run_path(sys.argv[1], run_name="__main__")
"""


def run_with_broken_record(payload, folder):
    """Run the recorder itself with a `record` that raises, as a full disk would make it."""
    done = subprocess.run([sys.executable, "-c", BROKEN, os.path.join(HERE, "record-project-calls.py"),
                           os.path.dirname(os.path.realpath(call_ledger.__file__))],
                          text=True, encoding="utf-8", capture_output=True, input=json.dumps(payload), timeout=30,
                          env=dict(BASE, AI_CONFIG_LEDGER_DIR=folder, CLAUDE_CODE_PROJECTS_SESSION="1"))
    check("a failed record exits 0 and says so", (done.returncode, done.stdout, "not recorded" in done.stderr),
          (0, "", True))


MCP_READ = {"tool_name": "mcp__github__pull_request_read",
            "tool_input": {"method": "get", "owner": "Morrison-Lab", "repo": "lds", "pullNumber": 3251},
            "tool_response": [{"type": "text", "text": CLEAN["stdout"]}]}
NOTICE = "<task-notification>\n<task-id>b1</task-id>\n</task-notification>"
CASES = [
    ("no record at all: a ready claim passes with a notice", READY, (), "notice"),
    ("calls with no prompt before them are not a whole turn", READY, (bash(READ),), "notice"),
    ("a turn with no read denies", READY, ("status?",), "deny"),
    ("a read of the pull request passes", READY, ("status?", bash(READ)), "pass"),
    ("a read through an MCP tool passes", READY, ("status?", MCP_READ), "pass"),
    ("a read that shows a conflict denies", READY, ("status?", bash(READ, DIRTY)), "deny"),
    ("a read that failed denies", READY, ("status?", failed(READ, "Exit code 1\nHTTP 502")), "deny"),
    ("a read before the person's last message denies", READY, ("status?", bash(READ), "and now?"), "deny"),
    ("a read before a harness notice counts", READY, ("status?", bash(READ), NOTICE), "pass"),
    ("a subagent's read is not this thread's", READY, ("status?", bash(READ, agent_id="a1")), "deny"),
    ("no record at all: a merge list passes with a notice", LIST, (), "notice"),
    ("a merge list with no comparison denies", LIST, ("list them",), "deny"),
    ("a merge list after an overlap run passes", LIST, ("list them", bash(OVERLAP)), "pass"),
    ("an overlap run that broke denies", LIST, ("list them", failed(OVERLAP, "Exit code 2\nboom")), "deny"),
    ("a strict overlap run that found collisions counts", LIST,
     ("list them", failed(OVERLAP + " --strict", "Exit code 1\n2 collisions")), "pass"),
]


def main():
    for name, text, events, want in CASES:
        with tempfile.TemporaryDirectory() as folder:
            record(folder, *events)
            check(name, verdict(text, folder), want)
    with tempfile.TemporaryDirectory() as folder:
        got = []
        for prompt in ("status?", "and now?", "and now?"):
            record(folder, prompt)
            got += [verdict(PENDING, folder), verdict(PENDING, folder)]
        check("the once-per-turn cap starts again with each prompt", got, ["deny", "pass"] * 3)
    with tempfile.TemporaryDirectory() as folder:
        record(folder, "status?", bash(READ), project=False)
        check("outside a project thread nothing is written", os.listdir(folder), [])
    with tempfile.TemporaryDirectory() as folder:
        record(folder, "status?")
        path = os.path.join(folder, "s-1.jsonl")
        if os.name == "posix":
            check("only this account can read the file", oct(os.stat(path).st_mode & 0o777), "0o600")
        run("record-project-calls.py", {"hook_event_name": "UserPromptSubmit", "prompt": "x",
                                        "session_id": "../../up"}, folder)
        check("a session id cannot leave the folder", sorted(os.listdir(folder)), ["s-1.jsonl", "up.jsonl"])
        with open(path, "a", encoding="utf-8") as fh:
            fh.writelines(json.dumps({"n": n}) + "\n" for n in range(10))
        call_ledger.drop_older_half(path)
        with open(path, encoding="utf-8") as fh:
            kept = [json.loads(line) for line in fh]
        check("trimming keeps the prompt and the newer half",
              (kept[0]["type"], [entry["n"] for entry in kept[1:]]), ("user", [5, 6, 7, 8, 9]))
    long_text = call_ledger.clipped("a" * 9_000 + "END", call_ledger.MAX_TEXT)
    check("a long answer keeps both ends", (len(long_text) < 8_100, long_text[0], long_text[-3:]),
          (True, "a", "END"))
    dirty = '"mergeable": false, "mergeable_state": "dirty"'
    clean = '"mergeable": true, "mergeable_state": "clean"'
    half = call_ledger.MAX_TEXT // 2
    for name, state, before, after, want in (
            ("a conflict in the middle", dirty, 9_000, 9_000, "deny"),
            ("a conflict cut by the kept start", '"mergeable": false', half - 9, 9_000, "deny"),
            ("a conflict cut by the kept end", '"mergeable": false', 9_000, half - 9, "deny"),
            ("a clean state in the middle", clean, 9_000, 9_000, "pass")):
        with tempfile.TemporaryDirectory() as folder:
            answer = {"stdout": " " * before + state + " " * after, "stderr": ""}
            record(folder, "status?", bash(READ, answer))
            check(f"a long answer keeps {name}", verdict(READY, folder), want)
    for name, prompt, want in (("the person's prompt that fails to record", "and now?", "notice"),
                               ("a harness notice that fails to record", NOTICE, "pass")):
        with tempfile.TemporaryDirectory() as folder:
            record(folder, "status?", bash(READ))
            run_with_broken_record({"session_id": "s-1", "hook_event_name": "UserPromptSubmit", "prompt": prompt}, folder)
            check(f"{name}: what an older read is worth", verdict(READY, folder), want)
    check("a Bash answer gives both streams",
          call_ledger.response_text({"stdout": "out", "stderr": "err"}), "out\nerr")
    bad = subprocess.run([sys.executable, os.path.join(HERE, "record-project-calls.py")], input="not json",
                         capture_output=True, text=True, encoding="utf-8", timeout=30)
    check("unreadable input records nothing and says so",
          (bad.returncode, bad.stdout, "not recorded" in bad.stderr), (0, "", True))
    print(f"{len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

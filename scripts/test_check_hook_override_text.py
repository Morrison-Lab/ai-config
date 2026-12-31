#!/usr/bin/env python3
"""Tests for check-hook-override-text.py (ai-config#5904)."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

CHECK = Path(__file__).resolve().parent / "check-hook-override-text.py"
POST = "mcp__hearthbot__.*"
FAILURES = []


def run(source, matcher=POST, event="PreToolUse", message=None, name="no-x.md", other=True):
    """The check's (exit code, output) on one hook, beside a clean OTHER hook it always checks."""
    with tempfile.TemporaryDirectory() as folder:
        hooks = Path(folder) / "hooks"
        (hooks / "messages").mkdir(parents=True)
        entry = {"matcher": matcher, "hooks": [{"script": "no-x.py"}]}
        listed = {event: [entry]}
        if other:
            listed.setdefault("PreToolUse", []).append({"matcher": POST, "hooks": [{"script": "no-y.py"}]})
            (hooks / "no-y.py").write_text("", encoding="utf-8")
        (hooks / "hooks.json").write_text(json.dumps({"hooks": listed}), encoding="utf-8")
        (hooks / "no-x.py").write_text(source, encoding="utf-8")
        if message is not None:
            (hooks / "messages" / name).write_text(message, encoding="utf-8")
        done = subprocess.run([sys.executable, str(CHECK), "--root", folder],
                              capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout + done.stderr


def expect(name, got, want):
    if got != want:
        FAILURES.append(f"{name}: got {got!r}, want {want!r}")


OFFER = 'REASON = "Link the PR. ALLOW_X=1 overrides."\n'
CLEAN = 'REASON = "Link the PR and post it again."\n'

expect("a literal that offers it fails", run(OFFER)[0], 1)
expect("a clean message passes", run(CLEAN)[0], 0)
expect("a message file that offers it fails", run(CLEAN, message="Link it.\nALLOW_X=1 overrides.\n")[0], 1)
TEMPLATE = "Link it.\n{override}=1 overrides.\n"
expect("a placeholder offers it", run(CLEAN, message=TEMPLATE)[0], 1)
expect("a placeholder whose value carries the =1 offers it",
       run(CLEAN, message="Link it.\nTo post anyway, use `{override}`.\n")[0], 1)
expect("a second message file is read", run(CLEAN, message=TEMPLATE, name="no-x-second.md")[0], 1)
expect("a file the source names is read", run('FILE = "other.md"\n', message=TEMPLATE, name="other.md")[0], 1)
expect("another hook's file is not read", run(CLEAN, message=TEMPLATE, name="other.md")[0], 0)
expect("an OVERRIDE placeholder counts though its value is not resolved",
       run('OVERRIDE, N = "ALLOW_X", 2\nREASON = f"Link the PR. {OVERRIDE}=1 overrides."\n')[0], 1)
expect("a variable that is no override passes",
       run('REASON = "Run PYTHONUTF8=1 python3 x.py in Bash."\n')[0], 0)
expect("a file tool's hook is checked", run(OFFER, matcher="Write|Edit")[0], 1)
expect("a docstring may name it", run('"""Hook. ALLOW_X=1 overrides."""\n' + CLEAN)[0], 0)
expect("a function docstring may name it",
       run('def f():\n    """Reads ALLOW_X=1 from the environment."""\n' + CLEAN)[0], 0)
expect("implicit concatenation is one text", run('REASON = ("Link it. "\n    "ALLOW_X=1 overrides.")\n')[0], 1)
expect("an f-string's constant is filled in",
       run('NAME = "ALLOW_X"\nREASON = f"Link the PR. {NAME}=1 overrides."\n')[0], 1)
expect("a name joined with + is filled in",
       run('NAME = "ALLOW_X"\nREASON = "Link the PR. " + NAME + "=1 overrides."\n')[0], 1)
expect("the user sets it", run('REASON = "Link it. The user can set ALLOW_X=1 for the session."\n')[0], 0)
for wording in ("Ask the user to set ALLOW_X=1.", "Only the user may set ALLOW_X=1.",
                "Only the user lifts this, with ALLOW_X=1.",
                "Only the user can set this: ALLOW_X=1 for the session."):
    expect(wording, run(f"REASON = {wording!r}\n")[0], 0)
expect("the user is named, but does not set it",
       run('REASON = "Set ALLOW_X=1 only when the user asked for the bare form."\n')[0], 1)
expect("another sentence about the user does not excuse it",
       run('REASON = "The user sets the title. ALLOW_X=1 overrides."\n')[0], 1)
for matcher in ("Bash", "mcp__hearthbot__.*|Bash", "^Bash$|Edit", "PowerShell", "Monitor", "", "*", ".*"):
    expect(f"a shell call can carry it: {matcher!r}", run(OFFER, matcher=matcher)[0], 0)
expect("a Stop hook can read it off an earlier command", run(OFFER, matcher="", event="Stop")[0], 0)
expect("no hook to check is an error", run(OFFER, matcher="Bash", other=False)[0], 2)
expect("a hook that does not parse is an error", run("def (:\n")[0], 2)

code, output = run(OFFER)
expect("the finding names the hook and the sentence",
       "hooks/no-x.py" in output and "ALLOW_X=1 overrides." in output, True)

if FAILURES:
    print("\n".join(FAILURES))
    sys.exit(1)
print("All check-hook-override-text tests passed.")

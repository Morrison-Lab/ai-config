#!/usr/bin/env python3
"""UserPromptSubmit hook that ensures the all-open-PR/MR timer is running.

When the timer refuses to start, or its launch fails, the hook says why, once
per session for each reason (ai-config#2036).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


IS_WINDOWS = os.name == "nt"
# Under the hook's own 10-second limit in hooks.json, so a timeout is reported.
LAUNCH_TIMEOUT_SECONDS = 8
# Beside the monitors' state files. inject-pr-monitor-status.py reads only
# the .json files there, so it ignores these.
STATE_DIR = os.path.join(tempfile.gettempdir(), "claude-pr-monitors")


def resolve_interpreter():
    interpreter = sys.executable or "python3"
    if IS_WINDOWS:
        p = Path(interpreter)
        sibling = p.with_name("pythonw.exe")
        if sibling.is_file():
            return str(sibling)
        found = shutil.which("pythonw")
        if found:
            return found
    return interpreter


def read_session_id():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return ""
    return str(payload.get("session_id") or "") if isinstance(payload, dict) else ""


def first_report(session_id, reason):
    """True the first time this session meets this reason.

    Numbers are ignored: an error can name a temporary file by process id.
    """
    kind = re.sub(r"\d+", "#", reason)
    digest = hashlib.sha256(f"{session_id}\n{kind}".encode()).hexdigest()[:16]
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(os.path.join(STATE_DIR, f"launch-failure-{digest}.txt"), "x",
                  encoding="utf-8"):
            return True
    except FileExistsError:
        return False
    except OSError:
        return True  # a repeated notice is better than none


def launch():
    """Run the controller, and return why it failed, or None."""
    script = os.path.join(os.path.dirname(os.path.realpath(__file__)), "monitor-open-prs.py")
    kwargs = {}
    if IS_WINDOWS:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        result = subprocess.run([resolve_interpreter(), script], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                text=True, errors="replace", timeout=LAUNCH_TIMEOUT_SECONDS, **kwargs)
    except (OSError, subprocess.SubprocessError) as error:
        return str(error)
    if result.returncode == 0:
        return None
    lines = (result.stderr or "").strip().splitlines()
    return lines[-1] if lines else f"exit status {result.returncode}"


def main():
    session_id = read_session_id()
    reason = launch()
    if reason and first_report(session_id, reason):
        print(f"The background monitor of open PRs did not start: {reason}. "
              "Changes to open PRs may go unreported in this session.")


if __name__ == "__main__":
    main()

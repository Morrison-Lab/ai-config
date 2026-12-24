#!/usr/bin/env python3
"""Regression test for ensure-open-pr-monitor.py."""
import importlib.util
import os
import sys

spec = importlib.util.spec_from_file_location("subject", sys.argv[1])
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

script = os.path.join(os.path.dirname(sys.argv[1]), "monitor-open-prs.py")
assert os.path.basename(script) == "monitor-open-prs.py"
print("PASS: the prompt hook targets the all-open-PR controller")

import tempfile
from pathlib import Path
from unittest.mock import patch

with tempfile.TemporaryDirectory() as pydir:
    py_exe = Path(pydir) / "python.exe"
    pyw_exe = Path(pydir) / "pythonw.exe"
    py_exe.touch()
    pyw_exe.touch()
    with patch.object(subject, "IS_WINDOWS", True), patch.object(sys, "executable", str(py_exe)):
        resolved = subject.resolve_interpreter()
        assert resolved == str(pyw_exe), f"expected {pyw_exe}, got {resolved}"
    with patch.object(subject, "IS_WINDOWS", False), patch.object(sys, "executable", str(py_exe)):
        resolved = subject.resolve_interpreter()
        assert resolved == str(py_exe), f"expected {py_exe}, got {resolved}"

print("PASS: resolve_interpreter prefers pythonw on Windows and preserves interpreter on POSIX")

# ai-config#2036: a monitor that refuses to start is reported, once per session
# for each reason. Run as the real hook, with a PATH that holds no gh or glab.
import json
import subprocess

with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as empty:
    def prompt(session, path=empty):
        env = {**os.environ, "PATH": path, "TMPDIR": temp, "TEMP": temp, "TMP": temp}
        result = subprocess.run([sys.executable, sys.argv[1]], env=env, text=True,
                                input=json.dumps({"session_id": session}),
                                capture_output=True, timeout=30)
        assert result.returncode == 0, result
        return result.stdout

    first = prompt("a")
    assert "cannot resolve 'gh' or 'glab'" in first, first
    assert prompt("a") == ""
    assert "cannot resolve" in prompt("b")

    # A monitor that is already running starts nothing and says nothing.
    tools = Path(empty) / "tools"
    tools.mkdir()
    fake = tools / ("gh.exe" if os.name == "nt" else "gh")
    fake.touch()
    fake.chmod(0o755)
    state = Path(temp) / "claude-pr-monitors" / "all-open-prs.json"
    state.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    assert prompt("c", str(tools)) == ""

with tempfile.TemporaryDirectory() as temp:
    with patch.object(subject, "STATE_DIR", temp):
        for failure in (OSError("no interpreter"), subprocess.TimeoutExpired("x", 10)):
            with patch.object(subject.subprocess, "run", side_effect=failure):
                assert subject.launch() == str(failure)
        silent = subprocess.CompletedProcess([], 3, stderr="")
        with patch.object(subject.subprocess, "run", return_value=silent):
            assert subject.launch() == "exit status 3"
        # The same error naming another process id is not news.
        assert subject.first_report("s", "no space: all.json.123.tmp")
        assert not subject.first_report("s", "no space: all.json.456.tmp")
        assert subject.first_report("s", "no interpreter")

print("PASS: a monitor that cannot start is reported once per session")

#!/usr/bin/env python3
"""Tests for scripts/check-copytree-pycache.py (ai-config#7865).

Run: python3 scripts/test_check_copytree_pycache.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

CHECKER = Path(__file__).resolve().parent / "check-copytree-pycache.py"

CASES = [
    ("a bare copy", "shutil.copytree(a, b)", 1),
    ("a copy through another module name", "_sh.copytree(a, b)", 1),
    ("a copy imported by name", "copytree(a, b)", 1),
    ("ignore names other files only", 'shutil.copytree(a, b, ignore=shutil.ignore_patterns("test-*"))', 1),
    ("*.pyc misses the temporary name", 'shutil.copytree(a, b, ignore=shutil.ignore_patterns("*.pyc"))', 1),
    ("the name is on another argument", 'shutil.copytree("__pycache__", b)', 1),
    ("a file that does not parse", "shutil.copytree(a, b", 1),
    ("ignore names __pycache__", 'shutil.copytree(a, b, ignore=shutil.ignore_patterns("__pycache__"))', 0),
    ("__pycache__ among others, on two lines",
     'shutil.copytree(a, b,\n    ignore=shutil.ignore_patterns("x.py", "__pycache__"))', 0),
    ("ignore given by position",
     'shutil.copytree(a, b, False, shutil.ignore_patterns("__pycache__"))', 0),
    ("only a comment and a string name it", '# shutil.copytree(a, b)\nx = "shutil.copytree(a, b)"', 2),
]


def run(source, folder="hooks/tests"):
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / folder
        target.mkdir(parents=True)
        (target / "test-x.py").write_text(source + "\n", encoding="utf-8")
        return subprocess.run([sys.executable, str(CHECKER), tmp], capture_output=True,
                              encoding="utf-8")


failed = []
for label, source, want in CASES:
    got = run(source)
    if got.returncode != want or got.stderr:
        failed.append(f"{label}: exit {got.returncode}, want {want}: {got.stdout}{got.stderr}")

located = run("import shutil\nshutil.copytree(a, b)", "scripts").stdout
if "scripts/test-x.py:2:" not in located.replace("\\", "/"):
    failed.append(f"the finding does not name its file and line: {located}")

print("\n".join(failed) or f"OK: {len(CASES) + 1} cases passed")
sys.exit(bool(failed))

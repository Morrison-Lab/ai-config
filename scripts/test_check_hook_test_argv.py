#!/usr/bin/env python3
"""Tests for scripts/check-hook-test-argv.py (ai-config#2458).

Run: python3 scripts/test_check_hook_test_argv.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

CHECKER = Path(__file__).resolve().parent / "check-hook-test-argv.py"
PUT = 'env = {"PATH": d}\n'

# (what the case shows, test source, whether it is a finding)
CASES = [
    ("a canned shell answer", PUT + r'w("#!/bin/sh\necho 1\n")', True),
    ("a canned answer built with +", PUT + r'w("#!/bin/sh\necho " + answer + "\n")', True),
    ("a canned answer in an f-string", PUT + r'w(f"#!/bin/sh\necho {answer}\n")', True),
    ("a canned Python answer", PUT + r'w("#!/usr/bin/env python3\nprint(1)\n")', True),
    ("installed by write_fake_exe", r'write_fake_exe(d, "gh", "#!/bin/sh\necho 1\n")', True),
    ("arguments read in shell", PUT + r'''w("#!/bin/sh\n[ \"$1\" = pr ] || exit 1\n")''', False),
    ("arguments read as ${1:-}", PUT + r'w("#!/bin/sh\ncase ${1:-} in pr) ;; esac\n")', False),
    ("arguments read in the last part of a +", PUT + r'w("#!/bin/sh\n" + x + "echo $*\n")', False),
    ("arguments read in Python", PUT + r'w("#!/usr/bin/env python3\nimport sys\nprint(sys.argv)\n")', False),
    ("one fake of two reads them", PUT + r'w("#!/bin/sh\nexit 1\n"); w("#!/bin/sh\necho $@\n")', False),
    ("$0 is not an argument", PUT + r'w("#!/bin/sh\necho $0\n")', True),
    ("argv read by the test itself", PUT + "import sys\nsys.argv\n" + r'w("#!/bin/sh\necho 1\n")', True),
    ("a script that never goes on PATH", r'w("#!/bin/sh\necho 1\n")', False),
    ("no script at all", PUT + 'w("echo 1")', False),
    ("a stated reason", PUT + "# argv-not-read: only its failure matters\n" + r'w("#!/bin/sh\nexit 1\n")', False),
    ("an exemption with no reason", PUT + "# argv-not-read:\n" + r'w("#!/bin/sh\nexit 1\n")', True),
]


def check(source):
    """(exit code, output) of the checker over one hook test."""
    with tempfile.TemporaryDirectory() as tmp:
        if source is not None:
            (Path(tmp) / "test-sample.py").write_text(source, encoding="utf-8")
        done = subprocess.run([sys.executable, str(CHECKER), tmp],
                              capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout


def main():
    fails = 0
    for name, source, finding in CASES:
        code, out = check(source)
        ok = code == int(finding) and ("test-sample.py:" in out) == finding
        print(f"  {'ok  ' if ok else 'FAIL'} {name}")
        fails += not ok
    ok = check(None)[0] == 2
    print(f"  {'ok  ' if ok else 'FAIL'} a directory with no hook tests is an error")
    fails += not ok
    print(f"\n{len(CASES) + 1 - fails}/{len(CASES) + 1} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

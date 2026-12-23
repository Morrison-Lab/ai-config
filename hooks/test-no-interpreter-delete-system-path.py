#!/usr/bin/env python3
"""Tests for hooks/no-interpreter-delete-system-path.py (ai-config#5478).

Every case feeds the hook a JSON payload. No interpreter one-liner runs.
"""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "no-interpreter-delete-system-path.py")
HOME = "/home/tester"


def run(command, tool="Bash", raw=None):
    """The hook's deny reason for COMMAND, or '' when it allows."""
    payload = raw if raw is not None else json.dumps(
        {"tool_name": tool, "tool_input": {"command": command}})
    done = subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True, check=True,
                          env={**os.environ, "HOME": HOME})
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


class Denies(unittest.TestCase):
    def check(self, commands):
        for command in commands:
            with self.subTest(command=command):
                self.assertIn("ALLOW_INTERPRETER_DELETE", run(command))

    def test_python(self):
        self.check((
            """python3 -c "import shutil; shutil.rmtree('/home')" """,
            """python -c "import shutil; shutil.rmtree('/')" """,
            """python3.12 -c 'from shutil import rmtree; rmtree("/usr/lib")' """,
            """python3 -I -c "import shutil; shutil.rmtree('/etc', ignore_errors=True)" """,
            """python3 -Ic "import shutil; shutil.rmtree('/etc')" """,
            """python3 -c "import shutil; shutil.rmtree(path='/etc')" """,
            """python3 -c "import shutil; shutil.rmtree(r'/etc/')" """,
            """python3 -c "import shutil; shutil.rmtree('/tmp/../etc')" """,
            """python3 -c "import os; os.remove('/etc/passwd')" """,
            """python3 -c "import os; os.unlink('/etc/passwd')" """,
            """python3 -c "import os; os.rmdir('/opt')" """,
            """python3 -Wignore -c "import shutil; shutil.rmtree('/home')" """,
            """python3 -c "import shutil,os; shutil.rmtree(os.path.expanduser('~'))" """,
            """python3 -c "import shutil,os; shutil.rmtree(os.environ['HOME'])" """,
            """python3 -c "import shutil,pathlib; shutil.rmtree(pathlib.Path.home())" """,
            f"""python3 -c "import shutil; shutil.rmtree('{HOME}')" """,
            """python3 -c "import shutil; shutil.rmtree('$HOME')" """,
            """python3 -c "import shutil
shutil.rmtree('/tmp/mine')
shutil.rmtree('/home')" """,
        ))

    def test_node(self):
        self.check((
            """node -e "require('fs').rmSync('/home',{recursive:true})" """,
            """node -e 'fs.rmSync("/", {recursive: true, force: true})' """,
            """node --eval "require('fs').rmdirSync('/usr')" """,
            """node --eval="require('fs').rmSync('/usr')" """,
            """node -p "fs.promises.rm('/etc', {recursive: true})" """,
            """node -e "require('fs/promises').rm('/etc')" """,
            """node -p -e "fs.rmSync('/home')" """,
            """node -e "fs.rmSync(\\`/etc\\`)" """,
            """node -e "fs.rmSync(require('os').homedir())" """,
            """node -e "fs.rmSync(process.env.HOME)" """,
        ))

    def test_perl_and_ruby(self):
        self.check((
            """perl -e 'use File::Path; rmtree("/home")' """,
            """perl -MFile::Path=remove_tree -e 'remove_tree("/home")' """,
            """perl -MFile::Path -e 'rmtree ["/tmp/x", "/usr"]' """,
            """perl -e 'unlink "/etc/passwd"' """,
            """perl -Mautodie -e 'unlink "/etc/passwd"' """,
            """ruby -rtempfile -e 'FileUtils.rm_rf("/home")' """,
            """ruby -rfileutils -e 'FileUtils.rm_rf("/home")' """,
            """ruby -rfileutils -e "FileUtils.rm_rf '/home'" """,
            """ruby -rfileutils -e 'FileUtils.rm_rf(Dir.home)' """,
            """ruby -e 'File.delete("/etc/passwd")' """,
        ))

    def test_wrapped(self):
        self.check((
            """sudo python3 -c "import shutil; shutil.rmtree('/home')" """,
            """sudo -u root python3 -c "import shutil; shutil.rmtree('/home')" """,
            """X=1 /usr/bin/python3 -c "import shutil; shutil.rmtree('/home')" """,
            """cd /tmp && python3 -c "import shutil; shutil.rmtree('/home')" """,
            """bash -c "python3 -c 'import shutil; shutil.rmtree(\\"/home\\")'" """,
        ))

    def test_an_override_on_another_command_does_not_count(self):
        self.check((
            """echo ALLOW_INTERPRETER_DELETE=1; python3 -c "shutil.rmtree('/home')" """,
        ))


class Allows(unittest.TestCase):
    def test_each_form(self):
        for command in (
            """python3 -c "import shutil; shutil.rmtree('/tmp/mine')" """,
            """python3 -c "import shutil; shutil.rmtree('build')" """,
            """python3 -c "import shutil; shutil.rmtree('/home/tester/proj/build')" """,
            """python3 -c "import shutil; shutil.rmtree('$HOME/proj/build')" """,
            """python3 -c "import shutil,os; shutil.rmtree(os.path.expanduser('~/proj'))" """,
            """python3 -c "import shutil,pathlib; shutil.rmtree(pathlib.Path.home() / 'proj')" """,
            """python3 -c "import shutil,os; shutil.rmtree(os.environ['HOME'] + '/proj')" """,
            """python3 -c "items.remove('/etc')" """,
            """python3 -c "print(open('/etc/hosts').read())" """,
            """python3 -c "print('/etc'); shutil.rmtree('/tmp/x')" """,
            """node -e "fs.rmSync('/tmp/x', {recursive: true}); fs.readdirSync('/etc')" """,
            """node -e "fs.rmSync(process.env.HOME + '/x')" """,
            """node -e "map.delete('/etc')" """,
            """ruby -e 'FileUtils.rm_rf("/tmp/x")' """,
            """perl -e 'print "/etc"' """,
            """echo python3 -c "shutil.rmtree('/home')" """,
            """python3 script.py "shutil.rmtree('/home')" """,
            """git commit -m "refuse python3 -c shutil.rmtree('/home')" """,
            """ALLOW_INTERPRETER_DELETE=1 python3 -c "shutil.rmtree('/home')" """,
        ):
            with self.subTest(command=command):
                self.assertEqual(run(command), "")

    def test_non_shell_tool_and_bad_input(self):
        self.assertEqual(run("""python3 -c "shutil.rmtree('/home')" """, tool="Read"), "")
        for raw in ("not json", "[]", "{}", '{"tool_name": "Bash", "tool_input": null}'):
            with self.subTest(raw=raw):
                self.assertEqual(run("", raw=raw), "")

    def test_a_long_text_is_read_quickly(self):
        for filler in ("rmtree('a', " + "'b', " * 20000, "rmtree(" + " " * 40000,
                       "os . " * 20000, "a" * 100000, "File " * 20000):
            with self.subTest(filler=filler[:12]):
                start = time.monotonic()
                run(f'python3 -c "{filler}"')
                self.assertLess(time.monotonic() - start, 5)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])

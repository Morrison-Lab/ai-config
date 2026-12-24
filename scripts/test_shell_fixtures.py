#!/usr/bin/env python3
"""Tests for scripts/lib/shell_fixtures.py, scripts/lib/zones.py and findbash's
native_bash() and isolated_bash() (ai-config#5704).

These are what the hook suites stand on when they run on Windows, so each case
starts a real process the way a hook or a shell command does.

Run: python3 scripts/test_shell_fixtures.py
"""
import datetime
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import zones  # noqa: E402
from findbash import isolated_bash, native_bash  # noqa: E402
from shell_fixtures import (  # noqa: E402
    interpreter_for, remove_readonly, sh_path, system_env, write_fake_exe)

PY_FAKE = "#!/usr/bin/env python3\nimport sys\nprint('fake', *sys.argv[1:])\nsys.exit(3)\n"
SH_FAKE = "#!/bin/sh\necho \"fake $*\"\nexit 3\n"


class FakeCommands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="fake 100% ")  # a space and a percent
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def assert_ran(self, proc):
        self.assertEqual((proc.returncode, proc.stdout.strip()), (3, "fake pr view"), proc.stderr)

    def test_a_fake_starts_by_its_returned_path(self):
        for name, source in (("gh", PY_FAKE), ("glab", SH_FAKE)):
            with self.subTest(name=name):
                fake = write_fake_exe(self.dir, name, source)
                self.assert_ran(subprocess.run([fake, "pr", "view"], capture_output=True, text=True))

    def test_a_fake_on_path_wins_by_bare_name(self):
        write_fake_exe(self.dir, "gh", PY_FAKE)
        path = os.pathsep.join([str(self.dir), os.environ["PATH"]])
        # The hooks change os.environ or inherit it, and Windows searches the
        # parent's PATH, so patch it here rather than pass env=.
        with mock.patch.dict(os.environ, PATH=path):
            self.assert_ran(subprocess.run(["gh", "pr", "view"], capture_output=True, text=True))

    def test_a_fake_starts_from_a_shell(self):
        write_fake_exe(self.dir, "gh", SH_FAKE)
        bash, system_dirs = isolated_bash()
        env = {**system_env(), "PATH": os.pathsep.join([str(self.dir), *system_dirs])}
        self.assert_ran(subprocess.run([bash, "-c", "gh pr view"], env=env,
                                       capture_output=True, text=True))

    def test_an_unknown_interpreter_is_refused(self):
        for source in ("no first line\n", "#!/usr/bin/perl\n"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                interpreter_for(source)


class Paths(unittest.TestCase):
    def test_sh_path_survives_a_shell_unquoted(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "f").write_text("found", encoding="utf-8")
            proc = subprocess.run([native_bash(), "-c", f"cat {sh_path(Path(tmp, 'f'))}"],
                                  capture_output=True, text=True)
            self.assertEqual(proc.stdout, "found", proc.stderr)

    def test_remove_readonly_takes_a_file_and_a_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp, "tree")
            tree.mkdir()
            for path in (Path(tmp, "file"), tree / "file"):
                path.write_text("x", encoding="utf-8")
                path.chmod(0o444)
            remove_readonly(Path(tmp, "file"))
            remove_readonly(tree)
            self.assertEqual(os.listdir(tmp), [])


class Zones(unittest.TestCase):
    def test_a_missing_zone_reads_as_the_latest_instant(self):
        with mock.patch.object(zones, "ZoneInfo", side_effect=zones.ZoneInfoNotFoundError("none")):
            zone = zones.zone_or_latest("America/Los_Angeles")
        noon = datetime.datetime(2026, 12, 22, 12, tzinfo=zone)
        self.assertEqual(noon.utcoffset(), datetime.timedelta(hours=-12))

    def test_a_known_zone_is_used(self):
        with mock.patch.object(zones, "ZoneInfo", return_value=datetime.timezone.utc) as info:
            self.assertIs(zones.zone_or_latest("Etc/UTC"), datetime.timezone.utc)
        info.assert_called_once_with("Etc/UTC")


if __name__ == "__main__":
    unittest.main()

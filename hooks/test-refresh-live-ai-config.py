#!/usr/bin/env python3
"""Tests for hooks/refresh-live-ai-config.py and scripts/lib/live_copy.py (ai-config#6401).

Everything runs in a temporary directory: a local git repository stands in for
origin, and a fake `plugins/synced/<id>/ai-config` for the copy a session loaded.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = "hooks/refresh-live-ai-config.py"
LAUNCHER = "hooks/_live.py"
LIB = "scripts/lib/live_copy.py"
CHECK = "scripts/lib/snapshot_check.py"
# Prints which copy ran and its arguments, after offering the run to a newer copy.
PROBE = ('import sys\nfrom pathlib import Path\n'
         'sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))\n'
         'from live_copy import rerun_from_newer\n'
         'rerun_from_newer(__file__)\n'
         'print("{name}", *sys.argv[1:])\nsys.exit(3)\n')


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",  # phi-allow
         "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, text=True, env=env).stdout.strip()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fill(root, name):
    """A minimal ai-config tree whose probe script prints NAME."""
    for relative in (HOOK, LAUNCHER, LIB, CHECK):
        write(root / relative, (ROOT / relative).read_text(encoding="utf-8"))
    write(root / "hooks" / "hooks.json", "{}")
    write(root / ".claude-plugin" / "plugin.json", "{}")
    write(root / "scripts" / "probe.py", PROBE.replace("{name}", name))


class LiveCopy(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.origin = self.base / "origin"
        fill(self.origin, "from main")
        git(self.origin, "init", "-q", "-b", "main")
        self.first = self.commit("one")
        self.loaded = self.base / "plugins" / "synced" / "acct" / "ai-config"
        fill(self.loaded, "from the loaded copy")
        self.date(self.loaded, time.time() - 3600)
        self.live = self.base / "live"
        self.env = dict(os.environ, AI_CONFIG_LIVE_DIR=str(self.live),
                        AI_CONFIG_LIVE_URL=str(self.origin), CLAUDE_CODE_REMOTE="true",
                        AI_CONFIG_PLUGINS_DIR=str(self.base / "plugins"))
        for name in ("AI_CONFIG_NO_LIVE_COPY", "AI_CONFIG_LIVE_RERUN"):
            self.env.pop(name, None)

    def commit(self, message):
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "-q", "--allow-empty", "-m", message)
        return git(self.origin, "rev-parse", "HEAD")

    @staticmethod
    def date(root, when):
        os.utime(root / ".claude-plugin", (when, when))

    def python(self, script, *args, stdin="", **env):
        return subprocess.run([sys.executable, str(script), *args], input=stdin, text=True,
                              capture_output=True, env=dict(self.env, **env), timeout=60)

    def refresh(self, *args, **env):
        return self.python(self.loaded / LIB, *args, **env)

    def held(self):
        return json.loads((self.live / "state.json").read_text(encoding="utf-8"))["sha"]

    def hook(self, session="s1", **env):
        payload = {"session_id": session, "hook_event_name": "UserPromptSubmit"}
        done = self.python(self.loaded / HOOK, stdin=json.dumps(payload), **env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout) if done.stdout.strip() else None

    def test_refresh_follows_main_and_reads_origin_once_per_interval(self):
        self.assertEqual(self.refresh().stdout.strip(), self.first)
        self.assertEqual((self.live / "current").resolve().name, self.first)
        second = self.commit("two")
        self.assertEqual(self.refresh().stdout.strip(), self.first)
        self.assertEqual(self.refresh("--now").stdout.strip(), second)
        self.assertEqual((self.live / "current").resolve().name, second)

    def test_refresh_works_where_git_refuses_implicit_bare_repositories(self):
        write(self.base / "gitconfig", "[safe]\n\tbareRepository = explicit\n")
        done = self.refresh(GIT_CONFIG_GLOBAL=str(self.base / "gitconfig"))
        self.assertEqual(done.stdout.strip(), self.first, done.stderr)

    def test_old_snapshots_are_pruned(self):
        self.refresh()
        for n in range(4):
            newest = self.commit(f"more {n}")
            self.refresh("--now")
        kept = {p.name for p in (self.live / "snapshots").iterdir()}
        self.assertEqual(len(kept), 3)
        self.assertIn(newest, kept)
        self.assertNotIn(self.first, kept)

    def test_a_failed_or_unusable_refresh_keeps_the_old_copy(self):
        self.refresh()
        self.assertNotEqual(self.refresh("--now", AI_CONFIG_LIVE_URL=str(self.base / "none")).returncode, 0)
        self.assertEqual(self.held(), self.first)
        self.assertIn("CalledProcessError", (self.live / "last-error").read_text(encoding="utf-8"))
        self.refresh("--now")
        self.assertFalse((self.live / "last-error").exists())
        write(self.origin / "hooks" / "hooks.json", "{not json")
        self.commit("broken")
        self.assertNotEqual(self.refresh("--now").returncode, 0)
        self.assertEqual(self.held(), self.first)
        self.assertFalse(list(self.live.glob("new-*")))

    def test_an_unwritable_note_is_recorded_but_never_hides_the_refresh_error(self):
        self.refresh()
        write(self.live / "use", "a file where the notes directory goes")
        error = self.live / "last-error"
        self.assertNotEqual(self.refresh("--now", "--loaded", str(self.loaded)).returncode, 0)
        self.assertIn("FileExistsError", error.read_text(encoding="utf-8"))
        none = str(self.base / "none")
        done = self.refresh("--now", "--loaded", str(self.loaded), AI_CONFIG_LIVE_URL=none)
        self.assertIn("CalledProcessError", error.read_text(encoding="utf-8"))
        self.assertIn("CalledProcessError", done.stderr)

    def test_a_script_reruns_from_the_newer_copy(self):
        self.refresh()
        done = self.python(self.loaded / "scripts" / "probe.py", "a b", "--flag")
        self.assertEqual((done.stdout.strip(), done.returncode), ("from main a b --flag", 3))
        self.assertIn(self.first[:12], done.stderr)

    def assert_loaded_copy_runs(self, script=None, **env):
        done = self.python(script or self.loaded / "scripts" / "probe.py", **env)
        self.assertEqual(done.stdout.strip(), "from the loaded copy")
        self.assertEqual(done.stderr, "")

    def test_a_script_stays_put_when_it_should(self):
        self.assert_loaded_copy_runs()  # no live copy yet
        self.refresh()
        self.assert_loaded_copy_runs(AI_CONFIG_NO_LIVE_COPY="1")
        checkout = self.base / "checkout"
        fill(checkout, "from the loaded copy")
        self.date(checkout, time.time() - 3600)
        self.assert_loaded_copy_runs(checkout / "scripts" / "probe.py")
        self.date(self.loaded, time.time() + 60)  # synced after the last read of origin
        self.assert_loaded_copy_runs()
        self.date(self.loaded, time.time() - 3600)
        shutil.copy(self.origin / "scripts" / "probe.py", self.loaded / "scripts")  # same files
        done = self.python(self.loaded / "scripts" / "probe.py")
        self.assertEqual((done.stdout.strip(), done.stderr), ("from main", ""))

    def test_a_failing_origin_is_not_read_on_every_prompt(self):
        nowhere = {"AI_CONFIG_LIVE_URL": str(self.base / "none")}
        self.assertNotEqual(self.refresh(**nowhere).returncode, 0)
        waited = self.refresh(**nowhere)
        self.assertEqual((waited.returncode, waited.stdout.strip()), (0, "None"))

    def test_leftovers_of_a_killed_refresh_are_removed(self):
        self.refresh()
        write(self.live / "new-dead" / "tree.tar", "x")
        write(self.live / "state.123", "x")
        (self.live / "current.123").symlink_to(self.live)
        self.refresh("--now")
        self.assertEqual(sorted(p.name for p in self.live.iterdir()),
                         ["current", "lock", "repo.git", "snapshots", "state.json", "tried"])
        self.assertTrue((self.live / "current" / "hooks").is_dir())

    def test_the_hook_refreshes_and_tells_each_session_once(self):
        self.assertIsNone(self.hook())
        deadline = time.time() + 30
        while not (self.live / "state.json").exists() and time.time() < deadline:
            time.sleep(0.1)
        self.assertEqual(self.held(), self.first)
        context = self.hook()["hookSpecificOutput"]["additionalContext"]
        self.assertIn(self.first[:12], context)
        self.assertIsNone(self.hook())
        self.assertIsNotNone(self.hook(session="s2"))

    def test_the_hook_does_nothing_outside_the_cloud_or_when_off(self):
        self.assertIsNone(self.hook(CLAUDE_CODE_REMOTE=""))
        self.assertIsNone(self.hook(AI_CONFIG_NO_LIVE_COPY="1"))
        time.sleep(1)
        self.assertFalse(self.live.exists())

    def launch(self, name="guard.py", **env):
        """Run a hook as hooks.json does, in the loaded copy."""
        where = {"CLAUDE_PLUGIN_ROOT": str(self.loaded), **env}
        done = self.python(self.loaded / LAUNCHER, name, stdin="caf\u00e9", **where)
        return done.stdout.strip(), done.returncode, done.stderr

    GUARD = ("import os, sys\nfrom sibling import NAME\n"
             "print(NAME, sys.stdin.read() == 'caf\\u00e9', os.path.basename(__file__), "
             "os.path.basename(sys.argv[0]), os.environ['CLAUDE_PLUGIN_ROOT'] == "
             "os.path.dirname(os.path.dirname(__file__)))\nsys.exit(2)\n")

    def guards(self, newer=GUARD):
        """A hook that differs only in its sibling module, or runs NEWER on main."""
        for root, name, code in ((self.loaded, "loaded", self.GUARD), (self.origin, "main", newer)):
            write(root / "hooks" / "guard.py", code)
            write(root / "hooks" / "sibling.py", f"NAME = {name!r}\n")
        self.commit("a guard")
        self.refresh("--loaded", str(self.loaded))

    def test_a_hook_runs_from_the_newer_copy_as_if_started_directly(self):
        write(self.loaded / "hooks" / "guard.py", self.GUARD)
        write(self.loaded / "hooks" / "sibling.py", "NAME = 'loaded'\n")
        fine = "True guard.py guard.py True"
        self.assertEqual(self.launch(), (f"loaded {fine}", 2, ""))
        self.guards()
        self.assertEqual(self.launch(), (f"main {fine}", 2, ""))
        for env in ({"CLAUDE_CODE_REMOTE": ""}, {"AI_CONFIG_NO_LIVE_COPY": "1"}):
            self.assertEqual(self.launch(**env), (f"loaded {fine}", 2, ""))
        self.date(self.loaded, time.time())  # the platform synced a new copy
        self.assertEqual(self.launch(), (f"loaded {fine}", 2, ""))

    def test_a_broken_hook_on_main_falls_back_to_the_loaded_one(self):
        for broken in ("import sys\nsys.stdin.read()\nraise ValueError('no')\n", "def (:\n",
                       "print('{}')\nraise ValueError('after output')\n",
                       "print('{}')\nraise SystemExit(1)\n", "import sys\nsys.exit('why')\n"):
            self.guards(newer=broken)
            self.refresh("--now", "--loaded", str(self.loaded))
            output, code, said = self.launch()
            self.assertEqual((output, code), ("loaded True guard.py guard.py True", 2))
            self.assertIn("running the loaded copy", said)

    def test_a_commit_whose_hooks_cannot_load_is_not_used(self):
        """A hook that swallows its import error would allow every call."""
        hook = "try:\n    from shared import deny\nexcept Exception:\n    deny = None\n"
        write(self.origin / "hooks" / "guard.py", hook)
        write(self.origin / "hooks" / "hooks.json",
              '{"hooks": {"PreToolUse": [{"hooks": [{"script": "guard.py"}]}]}}')
        write(self.origin / "scripts" / "lib" / "shared.py", "def deny(): pass\n")
        good = self.commit("a good library")
        self.refresh()
        self.assertEqual(self.held(), good)
        for broken in ("def refuse(): pass\n", "raise ImportError('x')\n", "def (:\n"):
            write(self.origin / "scripts" / "lib" / "shared.py", broken)
            self.commit("a broken library")
            done = self.refresh("--now")
            self.assertIn("guard.py", done.stderr)
            self.assertEqual(self.held(), good)

    def test_an_invalid_byte_reaches_the_hook_as_on_a_direct_start(self):
        self.guards(newer="import sys\nprint(ascii(sys.stdin.read()))\n")
        done = subprocess.run(
            [sys.executable, "-X", "utf8", str(self.loaded / LAUNCHER), "guard.py"],
            input=b"\xff", capture_output=True, env=self.env, timeout=60)
        self.assertEqual(done.stdout.strip(), rb"'\udcff'")

    def test_a_hook_only_the_loaded_copy_has_still_runs(self):
        self.guards()
        write(self.loaded / "hooks" / "retired.py", "print('retired')")
        self.assertEqual(self.launch("retired.py"), ("retired", 0, ""))

    def test_the_refresh_hook_still_serves_the_loaded_copy_when_launched(self):
        self.guards()
        payload = json.dumps({"session_id": "s9", "hook_event_name": "UserPromptSubmit"})
        done = self.python(self.loaded / LAUNCHER, "refresh-live-ai-config.py", stdin=payload,
                           CLAUDE_PLUGIN_ROOT=str(self.loaded))
        self.assertIn(self.held()[:12], done.stdout, done.stderr)

    def test_a_missing_hook_blocks_as_a_direct_start_does(self):
        self.guards()
        done = self.python(self.loaded / LAUNCHER, "nope.py", stdin="{}")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("no hook at", done.stderr)

    def merge_output(self, **env):
        """What the merge gate says about a merge, or None."""
        payload = json.dumps({"tool_name": "Bash",
                              "tool_input": {"command": "gh pr merge 5 -R o/r"}})
        done = self.python(ROOT / "hooks" / "block-merge-from-stale-plugin.py", stdin=payload,
                           **{"AI_CONFIG_SELF_ROOT": str(self.loaded), **env})
        return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else None

    def merge_with_live_gate(self, code, **env):
        """The merge gate's answer after `main` gains a gate running CODE."""
        write(self.origin / "hooks" / "gate.py", code)
        write(self.origin / "hooks" / "hooks.json", json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{
                "type": "command", "script": "gate.py", "timeout": 10,
                "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/gate.py"'}]}]}}))
        self.commit("a new gate")
        self.assertIsNone(self.merge_output(**env))
        self.refresh()
        return self.merge_output(**env)

    def test_a_new_gate_on_main_denies_a_merge(self):
        out = self.merge_with_live_gate(
            'import json;print(json.dumps({"hookSpecificOutput":{"hookEventName":"PreToolUse",'
            '"permissionDecision":"deny","permissionDecisionReason":"new gate"}}))')
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("new gate", out["permissionDecisionReason"])

    def test_a_launched_merge_gate_runs_only_the_gates_the_session_lacks(self):
        out = self.merge_with_live_gate(
            'print(\'{"decision": "block", "reason": "new gate"}\')', AI_CONFIG_SESSION_ROOT=str(self.loaded))
        self.assertIn("new gate", out["permissionDecisionReason"])
        shutil.copy(self.origin / "hooks" / "hooks.json", self.loaded / "hooks")
        self.assertIsNone(self.merge_output(AI_CONFIG_SESSION_ROOT=str(self.loaded)))

    def test_a_crashing_gate_on_main_does_not_block_its_own_fix(self):
        out = self.merge_with_live_gate("raise SystemExit(1)")
        self.assertNotIn("permissionDecision", out)
        self.assertIn("gate.py: exit 1", out["additionalContext"])

    def test_mwr_credits_the_checker_of_either_copy(self):
        checker = "scripts/check-pr-fully-clean.py"
        for root in (self.origin, self.loaded):
            write(root / checker, "")
        self.commit("a checker")
        self.refresh()
        live = self.live / "snapshots" / self.held()
        gate = ROOT / "hooks" / "block-merge-without-clean-checker.py"
        probe = ("import importlib.util, sys\n"
                 "spec = importlib.util.spec_from_file_location('gate', sys.argv[1])\n"
                 "gate = importlib.util.module_from_spec(spec); spec.loader.exec_module(gate)\n"
                 "print(gate.trusted_mwr_checker(sys.argv[2], '/'))\n")
        write(self.base / "probe.py", probe)

        def credited(copy, **env):
            command = f"python3 {copy / checker} 5 -R o/r --mwr"
            done = self.python(self.base / "probe.py", str(gate), command, **env)
            return done.stdout.strip()

        loaded_gate = {"CLAUDE_PLUGIN_ROOT": str(self.loaded)}
        live_gate = {"CLAUDE_PLUGIN_ROOT": str(live), "AI_CONFIG_SESSION_ROOT": str(self.loaded)}
        for env in (loaded_gate, live_gate):
            self.assertEqual([credited(copy, **env) for copy in (self.loaded, live)],
                             ["True", "True"])
            self.assertEqual(credited(self.origin, **env), "False")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])

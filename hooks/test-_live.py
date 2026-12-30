#!/usr/bin/env python3
"""Tests for hooks/_live.py, which starts every Python hook (ai-config#6401)."""
import importlib.util
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "refresh_tests", Path(__file__).with_name("test-refresh-live-ai-config.py"))
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)
LAUNCHER, write = shared.LAUNCHER, shared.write


class Launcher(shared.Fixture):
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

    def test_an_invalid_byte_reaches_the_hook_as_on_a_direct_start(self):
        self.guards(newer="import sys\nprint(ascii(sys.stdin.read()))\n")
        done = subprocess.run(
            [sys.executable, "-X", "utf8", str(self.loaded / LAUNCHER), "guard.py"],
            input=b"\xff", capture_output=True, env=self.env, timeout=60)
        self.assertEqual(done.stdout.strip(), rb"'\udcff'")

    def test_arguments_reach_the_hook_from_every_copy(self):
        code = "import sys\nprint(*sys.argv[1:])\n"
        write(self.loaded / "hooks" / "args.py", code)

        def seen():
            where = {"CLAUDE_PLUGIN_ROOT": str(self.loaded)}
            return self.python(self.loaded / LAUNCHER, "args.py", "a", "b", stdin="", **where).stdout

        self.assertEqual(seen(), "a b\n")
        for newer, says in ((code + "print('main')\n", "a b\nmain\n"),
                            ("raise ValueError\n", "a b\n")):
            write(self.origin / "hooks" / "args.py", newer)
            self.commit("args")
            self.refresh("--now", "--loaded", str(self.loaded))
            self.assertEqual(seen(), says)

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


def denies(reason, extra=""):
    """A hook that refuses with REASON and appends its name to the `ran` file."""
    return ("import json, os, sys\n"
            "open(os.environ['RAN'], 'a').write(os.path.basename(__file__) + '\\n')\n" + extra
            + "print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse',"
            f" 'permissionDecision': 'deny', 'permissionDecisionReason': {reason!r}}}}}))\n")


class JoinedRefusals(shared.Fixture):
    """One refused project post names what every hook refuses (ai-config#6839)."""

    def bind(self, hooks, matcher="mcp__hearthbot__.*"):
        """Register HOOKS, a dict from script name to code, in the loaded copy."""
        for name, code in hooks.items():
            write(self.loaded / "hooks" / name, code)
        for name in ("join_refusals.py", "hook_list.py", "hook_matcher.py"):
            source = Path(__file__).resolve().parents[1] / "scripts" / "lib" / name
            write(self.loaded / "scripts" / "lib" / name, source.read_text(encoding="utf-8"))
        write(self.loaded / "hooks" / "hooks.json", json.dumps({"hooks": {"PreToolUse": [
            {"matcher": matcher, "hooks": [{"script": name} for name in hooks]},
            {"matcher": "Bash", "hooks": [{"script": "bash.py"}]}]}}))
        write(self.loaded / "hooks" / "bash.py", denies("only on Bash"))

    def refused(self, name, tool="mcp__hearthbot__post_message", event="PreToolUse"):
        """What hook NAME prints, and which hooks ran, in order of their names."""
        ran = self.base / "ran"
        write(ran, "")
        payload = json.dumps({"hook_event_name": event, "tool_name": tool,
                              "tool_input": {"text": "caf\u00e9"}})
        done = self.python(self.loaded / LAUNCHER, name, stdin=payload, RAN=str(ran),
                           CLAUDE_PLUGIN_ROOT=str(self.loaded))
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)["hookSpecificOutput"] if done.stdout.strip() else None
        return said, sorted(ran.read_text(encoding="utf-8").split()), done.stderr

    THREE = {"a.py": denies("too long"), "b.py": denies("no link"),
             "quiet.py": "import sys\nsys.stdin.read()\n",
             "c.py": "import sys\nprint('bad caf\u00e9', file=sys.stderr)\nsys.exit(2)\n"}

    def test_each_refusal_names_what_the_others_refuse_once(self):
        self.bind(self.THREE)
        for name, first, other in (("a.py", "too long", "no link"), ("b.py", "no link", "too long")):
            said, ran, _ = self.refused(name)
            self.assertEqual(said["permissionDecision"], "deny")
            reason = said["permissionDecisionReason"]
            self.assertTrue(reason.startswith(first + "\n\nOther checks refuse"), reason)
            for text in (first, other, "bad caf\u00e9"):
                self.assertEqual(reason.count(text), 1, reason)
            self.assertEqual(ran, ["a.py", "b.py"])

    def test_the_newer_copy_joins_too(self):
        self.bind(self.THREE)
        write(self.origin / "hooks" / "a.py", denies("too long, says main"))
        write(self.origin / "hooks" / "b.py", denies("no link, says main"))
        self.commit("newer")
        self.refresh("--loaded", str(self.loaded))
        reason = self.refused("a.py")[0]["permissionDecisionReason"]
        self.assertTrue(reason.startswith("too long, says main\n"), reason)
        self.assertIn("no link, says main", reason)

    def test_the_loaded_copy_that_replaces_a_broken_newer_one_joins_too(self):
        self.bind(self.THREE)
        write(self.origin / "hooks" / "a.py", "raise ValueError\n")
        self.commit("broken")
        self.refresh("--loaded", str(self.loaded))
        reason = self.refused("a.py")[0]["permissionDecisionReason"]
        self.assertTrue(reason.startswith("too long\n"), reason)
        self.assertIn("no link", reason)

    def test_a_lone_refusal_and_a_pass_are_unchanged(self):
        self.bind({"a.py": denies("too long"), "quiet.py": self.THREE["quiet.py"]})
        self.assertEqual(self.refused("a.py")[0]["permissionDecisionReason"], "too long")
        self.assertEqual(self.refused("quiet.py")[:2], (None, []))

    def test_other_tools_and_events_run_no_other_hook(self):
        self.bind(self.THREE, matcher="")
        for where in ({"tool": "Bash"}, {"event": "PostToolUse"}):
            said, ran, _ = self.refused("a.py", **where)
            self.assertEqual((said["permissionDecisionReason"], ran), ("too long", ["a.py"]))

    def test_a_failing_or_slow_hook_is_left_out(self):
        self.bind({"a.py": denies("too long"), "b.py": denies("no link"),
                   "broken.py": "raise ValueError\n", "odd.py": "print('[1]')\n",
                   "slow.py": denies("late", "import time\ntime.sleep(30)\n")})
        started = time.time()
        said, _, stderr = self.refused("a.py")
        self.assertLess(time.time() - started, 9)
        self.assertIn("no link", said["permissionDecisionReason"])
        self.assertNotIn("late", said["permissionDecisionReason"])
        self.assertIn("slow.py left out", stderr)

    def test_a_refusal_that_took_long_itself_waits_for_no_other_hook(self):
        self.bind({"a.py": denies("too long", "import time\ntime.sleep(5.2)\n"),
                   "b.py": denies("no link")})
        said, ran, stderr = self.refused("a.py")
        self.assertEqual((said["permissionDecisionReason"], ran), ("too long", ["a.py"]))
        self.assertIn("b.py left out", stderr)

    def test_a_refusal_stands_when_the_others_cannot_be_listed(self):
        self.bind(self.THREE)
        write(self.loaded / "hooks" / "hooks.json", "{")
        said, _, stderr = self.refused("a.py")
        self.assertEqual(said["permissionDecisionReason"], "too long")
        self.assertIn("other refusals not added", stderr)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])  # scripts/test_hooks.py passes the hook's path

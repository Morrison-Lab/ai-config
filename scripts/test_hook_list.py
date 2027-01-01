#!/usr/bin/env python3
"""Tests for scripts/lib/hook_list.py (ai-config#2406)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
from hook_list import read_hook_list  # noqa: E402


def group(*scripts, **more):
    return {"hooks": [{"script": script} for script in scripts], **more}


class HookList(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.hooks_json = Path(folder.name) / "hooks.json"

    def write(self, name, events):
        text = events if isinstance(events, str) else json.dumps({"_comment": name, "hooks": events})
        self.hooks_json.with_name(name).write_text(text, encoding="utf-8")

    def test_the_runner_entry_gives_way_to_the_hooks_it_starts(self):
        stop, own = [group("s.py")], group("own.py", matcher="Bash")
        self.write("hooks.json", {"Stop": stop, "PreToolUse": [group("_run_all.py"), own]})
        together = [group("a.py", "b.py", matcher="Bash"), group("c.py", matcher="Edit")]
        self.write("run-all.json", {"PreToolUse": together})
        self.assertEqual(read_hook_list(self.hooks_json),
                         {"_comment": "hooks.json", "hooks": {"Stop": stop, "PreToolUse": [*together, own]}})

    def test_the_started_hooks_keep_the_place_of_the_runner_entry(self):
        before, after = group("before.sh"), group("after.sh")
        self.write("hooks.json", {"UserPromptSubmit": [before, group("_run_all.py"), after]})
        self.write("run-all.json", {"UserPromptSubmit": [group("a.py")]})
        self.assertEqual(read_hook_list(self.hooks_json)["hooks"],
                         {"UserPromptSubmit": [before, group("a.py"), after]})

    def test_hooks_that_no_entry_starts_are_not_listed(self):
        self.write("hooks.json", {"Stop": [group("s.py")]})
        self.write("run-all.json", {"Stop": [group("never.py")]})
        self.assertEqual(read_hook_list(str(self.hooks_json))["hooks"], {"Stop": [group("s.py")]})

    def test_a_copy_without_the_second_file_lists_every_hook_in_the_first(self):
        self.write("hooks.json", {"PreToolUse": [group("a.py")]})
        self.assertEqual(read_hook_list(self.hooks_json)["hooks"], {"PreToolUse": [group("a.py")]})

    def test_a_file_that_cannot_be_read_raises(self):
        with self.assertRaises(OSError):
            read_hook_list(self.hooks_json)
        malformed = ("{", "{}", "[]", '{"hooks": []}', '{"hooks": {"PreToolUse": null}}',
                     '{"hooks": {"PreToolUse": {}}}', '{"hooks": {"PreToolUse": [{"hooks": {}}]}}',
                     '{"hooks": {"PreToolUse": ["a.py"]}}',
                     '{"hooks": {"PreToolUse": [{"hooks": ["a.py"]}]}}')
        for text in malformed:
            self.write("hooks.json", text)
            with self.subTest(hooks_json=text), self.assertRaises(ValueError):
                read_hook_list(self.hooks_json)
        self.write("hooks.json", {"PreToolUse": [group("_run_all.py")]})
        for text in (*malformed, '{"hooks": {}}'):
            self.write("run-all.json", text)
            with self.subTest(run_all_json=text), self.assertRaises(ValueError):
                read_hook_list(self.hooks_json)

    def test_this_repository_lists_its_hooks(self):
        events = read_hook_list(ROOT / "hooks" / "hooks.json")["hooks"]
        scripts = {hook["script"] for entry in events["PreToolUse"] for hook in entry["hooks"]}
        self.assertIn("no-unauthorized-merge.py", scripts)


if __name__ == "__main__":
    unittest.main()

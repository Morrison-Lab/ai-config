#!/usr/bin/env python3
"""Tests for scripts/lib/transcript.py (ai-config#5307)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from transcript import transcript_records  # noqa: E402


class TranscriptRecords(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "s.jsonl")
            path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
            return list(transcript_records(path))

    def test_a_repeated_uuid_is_given_once(self):
        first, second = {"uuid": "a", "n": 1}, {"uuid": "b", "n": 2}
        text = "\n".join(json.dumps(r) for r in (first, second, first, second))
        self.assertEqual(self.read(text), [first, second])

    def test_records_without_a_usable_uuid_are_all_kept(self):
        for record in ({"n": 1}, {"uuid": ""}, {"uuid": None}, {"uuid": ["a"]}, {"uuid": 3}):
            self.assertEqual(self.read((json.dumps(record) + "\n") * 2), [record, record])

    def test_a_line_that_is_no_object_is_skipped(self):
        for line in ("", "not json", "[1]", "3", "null", "[" * 100000, '{"cut": '):
            self.assertEqual(self.read(line + '\n{"n": 1}\n'), [{"n": 1}], line[:20])
        self.assertEqual(self.read(b'\xff\n{"n": 1}\n'), [{"n": 1}])

    def test_a_renamed_github_server_gets_the_standard_name(self):
        line = json.dumps({"message": {"content": [{"type": "tool_use", "name": "mcp__github-local__push_files"}]}})
        block = self.read(line)[0]["message"]["content"][0]
        self.assertEqual(block["name"], "mcp__github__push_files")

    def test_an_unreadable_path_raises(self):
        with self.assertRaises(OSError):
            list(transcript_records("/nonexistent/s.jsonl"))


if __name__ == "__main__":
    unittest.main()

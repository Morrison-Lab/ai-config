#!/usr/bin/env python3
"""Tests for scripts/lib/transcript.py (ai-config#5307)."""
import ast
import itertools
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent / "lib"
sys.path.insert(0, str(LIB))
from transcript import transcript_records  # noqa: E402


class TranscriptRecords(unittest.TestCase):
    def read(self, text, **options):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "s.jsonl")
            path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
            return list(transcript_records(path, **options))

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

    def test_space_that_json_refuses_is_stripped(self):
        for line in ('{"n": 1}\u00a0', '{"n": 1}\u2028', '\f{"n": 1}'):
            self.assertEqual(self.read(line + "\n"), [{"n": 1}])

    def test_strict_raises_at_a_line_nested_too_deeply(self):
        # The depth at which Python gives up differs by version, so the parser is a stand-in.
        with mock.patch("json.loads", side_effect=RecursionError):
            self.assertEqual(self.read('{"uuid": "a"}\n'), [])
            with self.assertRaises(RecursionError):
                self.read('{"uuid": "a"}\n', strict=True)

    def test_a_message_that_is_no_object_is_left_out(self):
        for message in ("API error", ["a"], 3, None):
            self.assertEqual(self.read(json.dumps({"n": 1, "message": message})), [{"n": 1}])
        self.assertEqual(self.read('{"message": {}}'), [{"message": {}}])

    def test_a_renamed_github_server_gets_the_standard_name(self):
        line = json.dumps({"message": {"content": [{"type": "tool_use", "name": "mcp__github-local__push_files"}]}})
        block = self.read(line)[0]["message"]["content"][0]
        self.assertEqual(block["name"], "mcp__github__push_files")

    def test_an_unreadable_path_raises(self):
        with self.assertRaises(OSError):
            list(transcript_records("/nonexistent/s.jsonl"))

    def test_without_tool_names_it_still_reads_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "s.jsonl").write_text('{"uuid": "a"}\n' * 2, encoding="utf-8")
            code = ("import sys; sys.modules['tool_names'] = None; sys.path.insert(0, sys.argv[1]); "
                    "from transcript import transcript_records; print(list(transcript_records(sys.argv[2])))")
            done = subprocess.run([sys.executable, "-c", code, str(LIB), str(Path(tmp, "s.jsonl"))],
                                  capture_output=True, encoding="utf-8", check=False)
        self.assertEqual(done.stdout.strip(), "[{'uuid': 'a'}]")
        self.assertIn("cannot load scripts/lib/tool_names.py", done.stderr)

    def test_every_hook_guards_the_import(self):
        """Outside a module-level `try`, a missing reader stops the hook or passes unreported."""
        def imports(nodes):
            return [n for top in nodes for n in ast.walk(top)
                    if isinstance(n, ast.ImportFrom) and n.module == "transcript"]

        bare = []
        for path in (LIB.parent.parent / "hooks").glob("*.py"):
            body = ast.parse(path.read_text(encoding="utf-8")).body
            if imports(n for n in body if not isinstance(n, ast.Try)):
                bare.append(path.name)
        self.assertEqual(bare, [])

    def test_without_the_reader_every_hook_runs_and_says_so(self):
        source = LIB.parent.parent
        names = [p.name for p in (source / "hooks").glob("*.py") if not p.name.startswith("test-")
                 and "from transcript import" in p.read_text(encoding="utf-8")]
        names.remove("handoff-ask-needs-why.py")  # says so once it has a hand-off to check; its suite covers that
        self.assertTrue(names)
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(source / "hooks", Path(tmp, "hooks"),
                            ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(LIB, Path(tmp, "scripts", "lib"), ignore=shutil.ignore_patterns("__pycache__"))
            Path(tmp, "scripts", "lib", "transcript.py").unlink()
            log = Path(tmp, "s.jsonl")
            log.write_text('{"type": "user", "message": {"role": "user", "content": "go"}}\n', encoding="utf-8")
            url = "https://github.com/Morrison-Lab/mds/pull/"
            claims = (f"These are ready to merge:\n\n- [#11]({url}11)\n- [#12]({url}12)\n\n"
                      f"[#11]({url}11) is ready for your review. The macro `\\vbeta` expands to a bold beta.")
            excuses = ("The agent proxy refused stanford.edu with a 403. acm.org is blocking cloud sessions. "
                       "cf463-02 is unreachable. I will wait until it reconnects.\n\n"
                       "For the big-model baseline, please add an OpenRouter key to this environment.\n\n"
                       "Please run `claude plugin update ai-config@Morrison-Lab`.")
            calls = [  # each makes a hook that denies without evidence read the transcript, a post several
                ("Write", {"file_path": "C:/x/lds/chapters/foo.qmd", "content": "::: {#def-foo}\nA foo.\n:::\n"}),
                ("Write", {"file_path": "C:/x/gha/scripts/foo.py", "content": "def foo():\n    return 1\n"}),
                ("mcp__hearthbot__set_thread_resolved", {"resolved": True}),
                ("mcp__hearthbot__post_message", {"text": claims}),
                ("mcp__hearthbot__post_message", {"text": excuses}),
            ]

            def run(case):
                name, (tool, tool_input) = case
                call = {"tool_name": tool, "transcript_path": str(log), "tool_input": tool_input}
                return subprocess.run([sys.executable, str(Path(tmp, "hooks", name))], input=json.dumps(call),
                                      capture_output=True, encoding="utf-8", check=False, cwd=tmp)

            cases = list(itertools.product(names, calls))
            with ThreadPoolExecutor(8) as pool:
                results = list(pool.map(run, cases))
            for (name, (tool, _)), done in zip(cases, results):
                # This one refuses a resolve that it cannot check, whatever the reason (ai-config#6224).
                refuses = name == "no-resolve-with-open-pr.py" and tool.endswith("set_thread_resolved")
                with self.subTest(hook=name, tool=tool):
                    self.assertEqual((done.returncode, done.stdout.count('"deny"')), (0, int(refuses)))
                    self.assertEqual("transcript.py is missing" in done.stdout, refuses)
                    self.assertIn(f"{name[:-3]}: cannot load ", done.stderr.replace(".py: ", ": "))


if __name__ == "__main__":
    unittest.main()

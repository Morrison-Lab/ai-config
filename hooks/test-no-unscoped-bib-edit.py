#!/usr/bin/env python3
"""Tests for hooks/no-unscoped-bib-edit.py (ai-config#5229).

Every case feeds the hook a JSON payload. No command runs and no file changes.
"""
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "no-unscoped-bib-edit.py")

# The shape of the replace behind Morrison-Lab/pds#391 and Morrison-Lab/sds#568.
FIRST_MATCH = """\
from pathlib import Path
p = Path("references.bib")
t = p.read_text(encoding="utf-8")
t = t.replace("  year = {2024},", "  year = {2023},", 1)
p.write_text(t, encoding="utf-8")
"""


def run(tool, inp, raw=None):
    """The hook's deny reason, or '' when it allows."""
    payload = raw if raw is not None else json.dumps({"tool_name": tool, "tool_input": inp})
    done = subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True, encoding="utf-8", check=True)
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


def bash(command):
    return run("Bash", {"command": command})


def heredoc(body, prefix=""):
    return f"{prefix}python3 - <<'PY'\n{body}PY"


class Shell(unittest.TestCase):
    def test_denies_unscoped_substitutions(self):
        for command in (
            "sed -i 's/year = {2024}/year = {2023}/' references.bib",
            "sed -i.bak 's/2024/2023/' references.bib",
            "sed -Ei 's/year *= .*/year = {2023},/' a/references.bib",
            "sed --in-place 's|2024|2023|' references.bib",
            "sed -i -e 's/2024/2023/' references.bib",
            "sed -i --expression='s/2024/2023/' references.bib",
            "sed -i -e's/2024/2023/' references.bib",
            "sed -i '' 's/2024/2023/' references.bib",
            "sed -i '.bak' 's/2024/2023/' references.bib",
            "sed -i '' -e 's/2024/2023/' references.bib",
            "sed -i '/year/ s/2024/2023/' references.bib",
            "sed -i '0,/year = {2024}/s//year = {2023}/' references.bib",
            "sed -i '1,$ s/2024/2023/' references.bib",
            "sed -i 's/{Smith/{Smyth/' references.bib",
            "sed -i 's/{Smith,/{Smyth,/' references.bib",
            "perl -pi -e 's/2024/2023/' references.bib",
            "perl -i -pe 's{2024}{2023}' references.bib",
            "perl -i -pe's/2024/2023/' references.bib",
            "git status && sed -i 's/2024/2023/' references.bib",
            "bash -c \"sed -i 's/2024/2023/' references.bib\"",
        ):
            with self.subTest(command=command):
                self.assertIn("not tied to one entry", bash(command))

    def test_allows_scoped_and_unrelated_commands(self):
        for command in (
            "sed -i '/@book{evans2023,/,/^}/ s/2024/2023/' references.bib",
            "sed -i '/@.*{evans2023,/,/^}/s/2024/2023/' references.bib",
            "sed -i '/{evans2023,/,/^}/ s/2024/2023/' references.bib",
            "sed -i '42s/2024/2023/' references.bib",
            "sed -i '' '42s/2024/2023/' references.bib",
            "sed -i -e'42s/2024/2023/' references.bib",
            "sed -i '40,48 s/2024/2023/' references.bib",
            "sed -i '40,48{s/2024/2023/}' references.bib",
            "sed -i '40,/^}/ s/2024/2023/' references.bib",
            "sed -i 's/@book{evans2023,/@book{evans2004,/' references.bib",
            "perl -0pi -e 's/(@book\\{evans2023,.*?year = \\{)2024/${1}2023/s' references.bib",
            "sed 's/2024/2023/' references.bib",
            "sed -n '1,20p' references.bib",
            "sed -i '/^%/d' references.bib",
            "sed -i 's/2024/2023/' chapter.qmd",
            "grep -n 'year = {2024}' references.bib",
            "git commit -m \"sed -i 's/2024/2023/' references.bib\"",
            "ALLOW_BIB_BULK_EDIT=1 sed -i 's/http:/https:/' references.bib",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command), "")

    def test_message_shows_a_command_the_hook_allows(self):
        reason = bash("sed -i 's/2024/2023/' references.bib")
        shown = [part for part in reason.split("`") if part.startswith("sed -i '")]
        self.assertEqual(len(shown), 1)
        self.assertEqual(bash(shown[0]), "")


class Python(unittest.TestCase):
    def test_denies_a_first_match_replace(self):
        regex = FIRST_MATCH.replace('t.replace("  year = {2024},", "  year = {2023},", 1)',
                                    're.sub(r"year = .2024.", "year = {2023}", t, count=1)')
        self.assertIn("re.sub", regex)
        printed = FIRST_MATCH.replace("t = t.replace(", "print(t.count('@'))\nt = t.replace(")
        self.assertIn("print", printed)
        for text in (FIRST_MATCH, regex, printed):
            with self.subTest(text=text):
                self.assertIn("Python replacement", bash(heredoc(text)))
                self.assertIn("Python replacement",
                              run("Write", {"file_path": "/tmp/fix.py", "content": text}))

    def test_allows_checked_or_unrelated_python(self):
        counted = FIRST_MATCH.replace("t = t.replace(", 'assert t.count("year") == 1\nt = t.replace(')
        keyed = FIRST_MATCH.replace('"  year = {2024},"', '"@book{evans2023,\\n  year = {2024},"')
        for text in (counted, keyed, "# ALLOW_BIB_BULK_EDIT=1\n" + FIRST_MATCH,
                     FIRST_MATCH.replace(".bib", ".yml"),
                     FIRST_MATCH.replace("p.write_text(t, encoding=\"utf-8\")", "print(t)"),
                     FIRST_MATCH.replace("  year = {2024},", "--")
                                .replace("  year = {2023},", "-")):
            with self.subTest(text=text):
                self.assertNotEqual(text, FIRST_MATCH)
                self.assertEqual(bash(heredoc(text)), "")
                self.assertEqual(
                    run("Write", {"file_path": "/tmp/fix.py", "content": text}), "")

    def test_allows_the_override_and_other_files(self):
        self.assertEqual(bash(heredoc(FIRST_MATCH, "ALLOW_BIB_BULK_EDIT=1 ")), "")
        self.assertEqual(run("Write", {"file_path": "/tmp/n.md", "content": FIRST_MATCH}), "")
        self.assertEqual(run("Edit", {"file_path": "references.bib",
                                      "old_string": "year = {2024}",
                                      "new_string": "year = {2023}"}), "")

    def test_many_python_commands_stay_fast(self):
        # Scanning the text once per command took 14 s at 8000 lines.
        # It takes about 0.1 s now, so the 8 s bound leaves room for a slow runner.
        start = time.monotonic()
        self.assertEqual(bash("echo r.bib\n" + "python3 x.py\n" * 2000), "")
        self.assertLess(time.monotonic() - start, 8)

    def test_many_blank_lines_stay_fast(self):
        # A marker pattern took 33 s on 200,000 newlines.
        # It takes about 0.1 s now, so the 4 s bound leaves room for a slow runner.
        start = time.monotonic()
        self.assertTrue(run("Write", {"file_path": "fix.py", "content": FIRST_MATCH + "\n" * 100000}))
        self.assertLess(time.monotonic() - start, 4)

    def test_bad_input_is_allowed(self):
        for raw in ("not json", "[]", "{}", '{"tool_name": "Bash", "tool_input": null}',
                    '{"tool_name": "Write", "tool_input": null}'):
            with self.subTest(raw=raw):
                self.assertEqual(run("", None, raw=raw), "")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])

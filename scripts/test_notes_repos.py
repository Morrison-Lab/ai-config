#!/usr/bin/env python3
"""Tests for scripts/lib/notes_repos.py, the one list of notes repositories.

The list used to be copied into several hooks, and the copies missed lads and
vcods (ai-config#7706). These tests fail when a place that names the lab's
notes repositories names one the list lacks, or when a script or hook grows its
own copy again.
"""
import contextlib
import io
import re
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import notes_repos as nr  # noqa: E402

KNOWN = nr.NOTES_REPOS | set(nr.NOT_PUBLIC_SITES)
REGISTRY_ROW = re.compile(r"^\| `([a-z]+)`[^|]*\| `Morrison-Lab/([a-z]+)`", re.M)
# A line that names this many notes repositories in quotes or a regex is a copy.
COPY_SIZE = 6
# Lists of something other than "the notes repositories", each with the reason.
NOT_COPIES = {
    "hooks/no-repo-not-in-thread-excuse.py": "every lab repository, not only notes",
    "hooks/no-undefined-claim-without-def-search.py": "a fallback, held equal to the list below",
    "scripts/check-unowned-issues.py": "the repositories whose issues are polled",
}


def registry_names(text):
    return {name for row in REGISTRY_ROW.findall(text) for name in row}


def sequence_names(text):
    diagram = re.search(r"^```\n(.*?)^```", text, re.M | re.S).group(1)
    return set(re.findall(r"[a-z]+", re.sub(r"\([^)]*\)", "", diagram)))


def copy_lines(text):
    """The lines that spell out a list of notes repositories."""
    item = re.compile(r"[\"'|: ]([a-z]+)(?=[\"'|) ])")
    return [line for line in text.splitlines()
            if len(set(item.findall(line)) & nr.NOTES_REPOS) >= COPY_SIZE]


def names_without_the_list(hook):
    """The course names a hook uses when scripts/lib cannot be imported."""
    saved = sys.modules.get("notes_repos")
    sys.modules["notes_repos"] = None  # makes the import raise ImportError
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            return runpy.run_path(str(ROOT / "hooks" / hook))["COURSE_NAMES"]
    finally:
        sys.modules["notes_repos"] = saved


def main():
    failures = []

    def check(ok, label):
        print(("ok   " if ok else "FAIL ") + label)
        if not ok:
            failures.append(label)

    registry = registry_names((ROOT / "skills/send-notes/SKILL.md").read_text(encoding="utf-8"))
    sequence = sequence_names((ROOT / "shared/writing/course-sequence.md").read_text(encoding="utf-8"))
    check(len(registry) >= 15 and {"psw", "lads", "vcods"} <= registry, "the registry's rows are read")
    check(len(sequence) >= 10 and {"mcs", "rme", "cie"} <= sequence, "the course diagram is read")
    check(not registry - KNOWN, f"the list holds every registered repository; missing: {sorted(registry - KNOWN)}")
    check(not sequence - nr.COURSE_NOTES,
          f"the list holds every course in the sequence; missing: {sorted(sequence - nr.COURSE_NOTES)}")
    row = "| `new` | `Morrison-Lab/new` | A new course |"
    check(registry_names(row) - KNOWN == {"new"}, "a new registry row is caught")
    check(sequence_names("```\nmcs -> new (a course)\n```\n") - nr.COURSE_NOTES == {"new"},
          "a new course in the sequence is caught")

    check({"lads", "vcods"} <= nr.COURSE_NAMES <= nr.NOTES_REPOS, "lads and vcods are course sites")
    check("ccds" in nr.COURSE_NAMES and "vds" not in nr.COURSE_NAMES,
          "an old name counts as a course only when its repository is one")
    fallback = names_without_the_list("no-undefined-claim-without-def-search.py")
    check(fallback is not nr.COURSE_NAMES and fallback == nr.COURSE_NAMES,
          f"a hook's fallback names every course site; differs by: {sorted(fallback ^ nr.COURSE_NAMES)}")
    check(not nr.NOTES_REPOS & set(nr.NOT_PUBLIC_SITES), "a private repository is not in the list")

    scanned = [p for d in ("hooks", "scripts", "scripts/lib") for p in sorted((ROOT / d).glob("*.py"))
               if not p.name.startswith(("test-", "test_")) and p.name != "notes_repos.py"]
    copies = {p.relative_to(ROOT).as_posix() for p in scanned if copy_lines(p.read_text(encoding="utf-8"))}
    check(len(scanned) > 300, f"hooks and scripts are scanned ({len(scanned)} files)")
    check(not copies - set(NOT_COPIES),
          f"no hook or script holds its own copy; found in: {sorted(copies - set(NOT_COPIES))}")
    check(bool(copy_lines('R = {"lds", "mds", "pds", "sds", "mcs", "rme"}'))
          and bool(copy_lines('R = r"(?:lds|mds|pds|sds|mcs|rme)"'))
          and bool(copy_lines('R = "lds mds pds sds mcs rme".split()')), "a copy as a set, a regex or a split string is caught")
    check(not copy_lines('# such as lds, mds, pds, sds, mcs and rme'), "prose that names some is no copy")

    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

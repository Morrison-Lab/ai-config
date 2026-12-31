#!/usr/bin/env python3
"""Test the warn-new-line-breaks-on-edit guard.

Tests that a `Write`/`Edit` about to place Markdown content on disk with a
new-line-breaks violation (a multi-sentence or unseparated-clause line)
surfaces a PreToolUse warning before the tool runs, while clean content,
non-Markdown targets, never-authored directories, non-Write/Edit tools, and
repos without the vendored checker stay silent. An `Edit` is classified with
its `new_string` spliced into the target file, so the suite also pins the
block-context cases that a fragment read in isolation gets backwards.

Run: python3 hooks/test-warn-new-line-breaks-on-edit.py hooks/warn-new-line-breaks-on-edit.py
"""
import atexit
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath("hooks/warn-new-line-breaks-on-edit.py")
ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
REAL_CHECKER = os.path.join(ROOT, "scripts", "vendor", "gha-check-new-line-breaks.py")
PUSH_HOOK_SRC = os.path.join(os.path.dirname(HOOK), "warn-new-line-breaks-on-push.py")

BAD_CONTENT = "# Bad doc\n\nFirst sentence. Second sentence on the same line.\n"
CLEAN_CONTENT = "# Clean doc\n\nFirst sentence.\nSecond sentence on a new line.\n"


# The hook no longer excludes a `tmp`/`scratchpad` segment by name, but it
# does exclude `node_modules`/`.git`, and an earlier revision excluded `tmp`
# too. `tempfile.mkdtemp()` returns a path under `/tmp` on Linux (and under
# `/var/folders/...` on macOS), so fixtures placed there were scratch on CI
# and in scope locally -- the suite scored 14/14 on macOS and 11/14 on Linux
# from the same commit, with every SHOULD_WARN case short-circuiting before
# it reached the checker. Root the fixtures somewhere with no excluded
# segment regardless, so the suite measures the same thing everywhere and
# stays correct if the excluded set grows again.
FIXTURE_ROOT = tempfile.mkdtemp(prefix="nlb-edit-fixtures-", dir=os.path.expanduser("~"))
atexit.register(shutil.rmtree, FIXTURE_ROOT, ignore_errors=True)


def make_repo(with_checker=True) -> str:
    """Create a throwaway git repository, optionally vendoring the checker."""
    d = tempfile.mkdtemp(prefix="nlb-edit-test-", dir=FIXTURE_ROOT)
    subprocess.run(["git", "init", "-q", "-b", "main", d], check=True)
    if with_checker and os.path.isfile(REAL_CHECKER):
        vendor_dir = os.path.join(d, "scripts", "vendor")
        os.makedirs(vendor_dir, exist_ok=True)
        shutil.copy(REAL_CHECKER, os.path.join(vendor_dir, "gha-check-new-line-breaks.py"))
        # The checker imports its helpers from `../check-common`.
        shutil.copytree(os.path.join(ROOT, "scripts", "check-common"),
                        os.path.join(d, "scripts", "check-common"),
                        ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(d, "docs"), exist_ok=True)
    os.makedirs(os.path.join(d, "tmp"), exist_ok=True)
    os.makedirs(os.path.join(d, "node_modules"), exist_ok=True)
    return d


REPO_WITH_CHECKER = make_repo(with_checker=True)
REPO_NO_CHECKER = make_repo(with_checker=False)


def make_ci_repo(*jobs) -> str:
    """A repository with no checker whose one workflow holds `jobs`."""
    d = make_repo(with_checker=False)
    os.makedirs(os.path.join(d, ".github", "workflows"))
    with open(os.path.join(d, ".github", "workflows", "checks.yml"), "w", encoding="utf-8") as f:
        f.write("jobs:\n" + "".join(jobs))
    return d


GHA = "    uses: Morrison-Lab/gha/.github/workflows/check-"
DIRECT = "  breaks:\n" + GHA + "new-line-breaks.yml@v3\n"
SUITE = "  site:\n" + GHA + "quarto-website.yml@v3\n"
SUITE_OFF = SUITE + "    with:\n      check-new-line-breaks: false\n"
BUNDLED = "    .gha/run-check/run-check.sh check-new-line-breaks NLB_FAIL=true -- python3 x.py\n"
OTHER = "  links:\n" + GHA + "links.yml@v3\n  # uses: Morrison-Lab/gha/check-new-line-breaks@v3\n"
CONTENT = "  content:\n    uses: Morrison-Lab/gha/.github/workflows/content-checks.yml@v3\n"
CONTENT_OFF = make_ci_repo(CONTENT)
with open(os.path.join(CONTENT_OFF, ".github", "content-checks.yml"), "w", encoding="utf-8") as f:
    f.write("checks:\n  check-new-line-breaks: false\n")
CI_WARN = {"direct": make_ci_repo(DIRECT), "suite": make_ci_repo(SUITE),
           "content bundle": make_ci_repo(CONTENT),
           "bundled": make_ci_repo(BUNDLED), "suite off, direct on": make_ci_repo(SUITE_OFF, DIRECT)}
CI_SILENT = {"suite off": make_ci_repo(SUITE_OFF), "bundle off": CONTENT_OFF,
             "another check": make_ci_repo(OTHER)}

# Round-1 finding 4 was that the warning named `scripts/semantic-line-breaks.py`
# in every repo, though the hook fires wherever the checker is vendored. The fix
# guards on that script's existence, and no fixture reached the guarded branch --
# so the same regression would have passed the whole suite. This repo vendors the
# script; REPO_WITH_CHECKER deliberately does not.
REPO_WITH_SEMBR = make_repo(with_checker=True)
os.makedirs(os.path.join(REPO_WITH_SEMBR, "scripts"), exist_ok=True)
with open(
    os.path.join(REPO_WITH_SEMBR, "scripts", "semantic-line-breaks.py"),
    "w",
    encoding="utf-8",
) as _handle:
    _handle.write("# stand-in for the real formatter; never executed\n")

# Self-check, not a style assertion. If the fixture root ever lands somewhere
# the hook classifies as scratch, every SHOULD_WARN case silently passes
# through the skip branch and the suite reports success while measuring
# nothing -- which is exactly how this shipped. Fail here instead, where the
# message says what happened.
_spec = importlib.util.spec_from_file_location("_nlb_edit_hook_under_test", HOOK)
_HOOK_MOD = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_HOOK_MOD)

if _HOOK_MOD.RX_EXCLUDED_PATH.search(os.path.join(REPO_WITH_CHECKER, "docs", "x.md")):
    raise SystemExit(
        "fixture root is path-excluded by the hook under test "
        f"({REPO_WITH_CHECKER}); the suite would pass without exercising "
        "anything. Re-root FIXTURE_ROOT away from node_modules/.git."
    )


def run_hook(payload, cwd=REPO_WITH_CHECKER, hook_path=HOOK):
    proc = subprocess.run(
        [sys.executable, hook_path],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    if proc.returncode != 0:
        sys.exit(f"FATAL: hook exited {proc.returncode} on {payload!r}\n{proc.stderr.strip()}")
    if not proc.stdout.strip():
        return "silent", None
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        sys.exit(f"FATAL: hook emitted non-JSON on stdout ({exc}): {proc.stdout!r}")
    hso = out.get("hookSpecificOutput") or {}
    if "permissionDecision" in hso:
        sys.exit(f"FATAL: hook emitted permissionDecision={hso['permissionDecision']!r}; must only warn")
    verdict = "WARN" if hso.get("additionalContext") else "silent"
    return verdict, out


def write_payload(path, content):
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}}


def seed(path, body):
    """Write `body` to `path` so an Edit has something to splice into."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return path


def replace_all_payload(path, new_string, old_string="REPLACE_ME"):
    payload = edit_payload(path, new_string, old_string)
    payload["tool_input"]["replace_all"] = True
    return payload


def edit_payload(path, new_string, old_string="REPLACE_ME"):
    return {
        "tool_name": "Edit",
        "tool_input": {
            "file_path": path,
            "old_string": old_string,
            "new_string": new_string,
        },
    }


# Block-context fixtures. The hook splices `new_string` over `old_string` in
# the file and classifies the RESULT, so each of these pins a case that
# classifying the fragment alone gets backwards (ai-config#3690 review).
FENCED_DOC = seed(
    os.path.join(REPO_WITH_CHECKER, "docs", "fenced.md"),
    "# Fenced doc\n\n```sh\necho one\nREPLACE_ME\n```\n\nTrailing prose.\n",
)
PROSE_DOC = seed(
    os.path.join(REPO_WITH_CHECKER, "docs", "prose.md"),
    "# Prose doc\n\nOpening line.\nREPLACE_ME\nClosing line.\n",
)
EDIT_DOC = seed(
    os.path.join(REPO_WITH_CHECKER, "docs", "bad.md"),
    "# Bad doc\n\nREPLACE_ME\n",
)
# The first occurrence is inside a fence and the second is prose, so the same
# substituted text is a violation at one and not the other.
MIXED_DOC = seed(
    os.path.join(REPO_WITH_CHECKER, "docs", "mixed.md"),
    "# Mixed doc\n\n```sh\nREPLACE_ME\n```\n\nREPLACE_ME\n",
)


SHOULD_WARN = [
    ("W1", write_payload(os.path.join(REPO_WITH_CHECKER, "docs", "bad.md"), BAD_CONTENT),
     REPO_WITH_CHECKER, "Write with a multi-sentence line warns"),
    ("W2", edit_payload(EDIT_DOC, BAD_CONTENT),
     REPO_WITH_CHECKER, "Edit's new_string with a multi-sentence line warns"),
    ("W3", write_payload(os.path.join(REPO_WITH_CHECKER, "docs", "BAD.MARKDOWN"), BAD_CONTENT),
     REPO_WITH_CHECKER, ".MARKDOWN extension (case-insensitive) warns"),
    # A worktree under a session scratchpad is a full checkout; excluding a
    # `tmp`/`scratchpad` segment by name silenced the hook on it while the
    # push-time sibling still warned on the identical content.
    ("W4", write_payload(os.path.join(REPO_WITH_CHECKER, "tmp", "bad.md"), BAD_CONTENT),
     REPO_WITH_CHECKER, "a tmp/ path inside a checker-vendoring repo warns"),
    # Fragment-only classification read the leading fence as OPENING a code
    # block and skipped every line after it.
    ("W5", edit_payload(FENCED_DOC, "```\n\nFirst sentence. Second sentence on the same line.\n"),
     REPO_WITH_CHECKER, "new_string closing a fence then writing prose warns"),
    # `replace_all` substitutes at every occurrence, and the SAME text can be
    # code at one and prose at another. Inspecting only the first occurrence
    # missed every violation the edit actually introduces at the rest.
    ("W6", replace_all_payload(
        MIXED_DOC, "First sentence. Second sentence on the same line."),
     REPO_WITH_CHECKER, "replace_all sees an occurrence past the first"),
    # A one-line new_string puts the violation on BOTH window boundaries at
    # once, so an off-by-one at either edge flips this case.
    ("W7", edit_payload(
        PROSE_DOC, "First sentence. Second sentence on the same line."),
     REPO_WITH_CHECKER, "a violation exactly on the window boundary warns"),
]
SHOULD_WARN += [
    (f"W3747 {name}", write_payload(os.path.join(repo, "docs", "bad.md"), BAD_CONTENT),
     repo, "a repo whose CI runs the check, with no copy of the checker")
    for name, repo in CI_WARN.items()
]

SHOULD_STAY_SILENT = [
    ("S1", write_payload(os.path.join(REPO_WITH_CHECKER, "docs", "clean.md"), CLEAN_CONTENT),
     REPO_WITH_CHECKER, "clean content stays silent"),
    ("S2", write_payload(os.path.join(REPO_WITH_CHECKER, "docs", "bad.py"), BAD_CONTENT),
     REPO_WITH_CHECKER, "non-Markdown extension stays silent"),
    ("S3", write_payload(os.path.join(REPO_WITH_CHECKER, "node_modules", "bad.md"), BAD_CONTENT),
     REPO_WITH_CHECKER, "node_modules/ path stays silent"),
    ("S4", write_payload(os.path.join(REPO_NO_CHECKER, "docs", "bad.md"), BAD_CONTENT),
     REPO_NO_CHECKER, "repo without vendored checker stays silent"),
    ("S5", {"tool_name": "Read", "tool_input": {"file_path": os.path.join(REPO_WITH_CHECKER, "docs", "bad.md")}},
     REPO_WITH_CHECKER, "non-Write/Edit tool stays silent"),
    ("S6", write_payload(os.path.join(REPO_WITH_CHECKER, "docs", "empty.md"), ""),
     REPO_WITH_CHECKER, "empty content stays silent"),
    ("S7", write_payload("/not/a/git/repo/bad.md", BAD_CONTENT),
     tempfile.gettempdir(), "path outside any git repo stays silent"),
    # Fragment-only classification read this as prose and warned about a
    # line CI will never flag, because the enclosing fence is in the file.
    ("S8", edit_payload(FENCED_DOC, "echo hello. echo goodbye on the same line and this is long."),
     REPO_WITH_CHECKER, "new_string inside an existing fence stays silent"),
    # No splice is possible, so classify nothing rather than guess.
    ("S9", edit_payload(PROSE_DOC, BAD_CONTENT, old_string="NOT_IN_THE_FILE"),
     REPO_WITH_CHECKER, "Edit whose old_string is absent stays silent"),
    # The violation is already on disk, outside the edited region.
    ("S10", edit_payload(
        seed(os.path.join(REPO_WITH_CHECKER, "docs", "preexisting.md"),
             "# Doc\n\nOld line one. Old line two on the same line.\nREPLACE_ME\n"),
        "A single clean sentence."),
     REPO_WITH_CHECKER, "a pre-existing violation outside the edit stays silent"),
    # The control for W6: without replace_all only the first occurrence is
    # substituted, and that one is inside a fence.
    ("S11", edit_payload(
        MIXED_DOC, "First sentence. Second sentence on the same line."),
     REPO_WITH_CHECKER, "without replace_all only the first occurrence counts"),
]
SHOULD_STAY_SILENT += [
    (f"S3747 {name}", write_payload(os.path.join(repo, "docs", "bad.md"), BAD_CONTENT),
     repo, "a repo whose CI does not run the check")
    for name, repo in CI_SILENT.items()
]

NON_COMMAND_PAYLOADS = [
    ({"tool_name": "Write", "tool_input": None}, "null tool_input"),
    ({"tool_name": "Write"}, "absent tool_input"),
    ({"tool_input": {"file_path": "a.md", "content": "x"}}, "absent tool_name"),
    ({"tool_name": "Write", "tool_input": {"file_path": "a.md", "content": 12345}}, "content is not a string"),
]


def test_main():
    wrong = 0
    print("should WARN:")
    for case_id, payload, cwd, desc in SHOULD_WARN:
        got, out = run_hook(payload, cwd=cwd)
        is_ok = got == "WARN"
        if is_ok and out:
            ctx = out.get("hookSpecificOutput", {}).get("additionalContext", "")
            if "sentence" not in ctx:
                is_ok = False
        wrong += not is_ok
        print(f"  {got:<6} {case_id:<4} {desc}")

    print("\nshould STAY SILENT:")
    for case_id, payload, cwd, desc in SHOULD_STAY_SILENT:
        got, _ = run_hook(payload, cwd=cwd)
        wrong += got != "silent"
        print(f"  {got:<6} {case_id:<4} {desc}")

    print("\nnon-command payloads (must fail open silently):")
    for payload, desc in NON_COMMAND_PAYLOADS:
        proc = subprocess.run(
            [sys.executable, HOOK],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            cwd=REPO_WITH_CHECKER,
        )
        got = "silent" if proc.returncode == 0 and not proc.stdout.strip() else "WARN"
        wrong += got != "silent"
        print(f"  {got:<6} {desc}")

    print("\nremediation advice is guarded on the script's existence:")
    sembr_doc = seed(
        os.path.join(REPO_WITH_SEMBR, "docs", "bad.md"), "# Doc\n\nREPLACE_ME\n"
    )
    _, with_sembr = run_hook(
        edit_payload(sembr_doc, BAD_CONTENT), cwd=REPO_WITH_SEMBR
    )
    _, without_sembr = run_hook(
        edit_payload(EDIT_DOC, BAD_CONTENT), cwd=REPO_WITH_CHECKER
    )
    needle = "scripts/semantic-line-breaks.py"
    guarded = [
        ("names the script where the repo vendors it",
         bool(with_sembr) and needle in (
             with_sembr.get("hookSpecificOutput", {}).get("additionalContext", "")
         )),
        ("omits it where the repo does not",
         bool(without_sembr) and needle not in (
             without_sembr.get("hookSpecificOutput", {}).get("additionalContext", "")
         )),
    ]
    for desc, is_ok in guarded:
        wrong += not is_ok
        print(f"  {'ok' if is_ok else 'WRONG':<6} {desc}")

    total = (
        len(SHOULD_WARN)
        + len(SHOULD_STAY_SILENT)
        + len(NON_COMMAND_PAYLOADS)
        + len(guarded)
    )
    print(f"\n{total - wrong}/{total} correct" + ("" if wrong == 0 else f"  ({wrong} WRONG)"))
    return wrong


# ------------------------------------------------------------ mutation harness

MUTATIONS = {
    "M1_write_tool_names": (
        "WRITE_TOOL_NAMES must include Write/Edit",
        [('WRITE_TOOL_NAMES = (\n    "Write", "Edit", "write_to_file", "replace_file_content", "apply_diff",\n)',
          'WRITE_TOOL_NAMES = ()')],
        {case[0] for case in SHOULD_WARN},
    ),
    "M2_md_extension_gate": (
        "the Markdown extension gate must actually match .md/.markdown",
        [(r'RX_MD_PATH = re.compile(r"\.(?:md|markdown)$", re.I)',
          r'RX_MD_PATH = re.compile(r"UNMATCHABLE_EXTENSION_PATTERN$", re.I)')],
        {case[0] for case in SHOULD_WARN},
    ),
    "M3_classify_call_dropped": (
        "violation detection must actually classify prose lines",
        [("        kind = checker.classify_line(content, clause_breaks, clause_min_length)\n        if kind is None:\n            continue",
          "        kind = None\n        if kind is None:\n            continue")],
        {case[0] for case in SHOULD_WARN},
    ),
    # The three above only pin the WARN cases. These pin silent ones, so a
    # regression that widens the hook is caught too (ai-config#3690 review).
    "M4_excluded_path_gate": (
        "the never-authored-directory gate must actually exclude node_modules",
        [('RX_EXCLUDED_PATH = re.compile(\n    r"(?:^|[/\\\\])(?:node_modules|\\.git)(?:[/\\\\]|$)", re.I\n)',
          'RX_EXCLUDED_PATH = re.compile(r"UNMATCHABLE_EXCLUDED_PATH")')],
        {"S3"},
    ),
    "M6_replace_all_ignored": (
        "replace_all must splice at every occurrence, not just the first",
        [('        if not tool_input.get("replace_all"):\n            break',
          '        if True:\n            break')],
        {"W6"},
    ),
    "M7_window_lower_bound": (
        "the edit window's lower bound must include its own first line",
        [("        if not any(lo <= line_no <= hi for lo, hi in ranges):",
          "        if not any(lo < line_no <= hi for lo, hi in ranges):")],
        {"W6", "W7"},
    ),
    "M8_window_upper_bound": (
        "the edit window's upper bound must include its own last line",
        [("        if not any(lo <= line_no <= hi for lo, hi in ranges):",
          "        if not any(lo <= line_no < hi for lo, hi in ranges):")],
        {"W6", "W7"},
    ),
    "M5_splice_dropped": (
        "an Edit must be classified with its new_string spliced into the file",
        [("    old = tool_input.get(\"old_string\") or tool_input.get(\"TargetContent\")\n    if not isinstance(old, str) or not old:",
          "    old = None\n    if not isinstance(old, str) or not old:")],
        {"S8", "S9", "S11"},
    ),
}


def test_mutations():
    with open(HOOK, encoding="utf-8") as handle:
        source = handle.read()

    print("\nmutation tests:")
    mutation_wrong = 0
    for clause, (statement, edits, expected_flips) in MUTATIONS.items():
        mutated = source
        for find, replace in edits:
            count = mutated.count(find)
            if count != 1:
                sys.exit(f"FATAL: anchor not present once in {HOOK} (found {count}):\n{find}")
            mutated = mutated.replace(find, replace)

        # The mutated copy imports its sibling by its OWN directory, through
        # the loader in ../scripts/lib, so the real push hook (needed for
        # `_git_root`/`_find_checker`) must sit alongside it and the loader
        # one level up.
        tree = tempfile.mkdtemp()
        os.makedirs(os.path.join(tree, "hooks"))
        shutil.copytree(os.path.join(os.path.dirname(os.path.dirname(HOOK)), "scripts", "lib"),
                        os.path.join(tree, "scripts", "lib"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        for part in ("vendor", "check-common"):
            shutil.copytree(os.path.join(ROOT, "scripts", part),
                            os.path.join(tree, "scripts", part),
                            ignore=shutil.ignore_patterns("__pycache__"))
        path = os.path.join(tree, "hooks", "warn-new-line-breaks-on-edit.py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(mutated)
        shutil.copy(PUSH_HOOK_SRC, os.path.join(tree, "hooks"))

        try:
            flipped = set()
            for case_id, payload, cwd, _ in SHOULD_WARN:
                got, _ = run_hook(payload, cwd=cwd, hook_path=path)
                if got != "WARN":
                    flipped.add(case_id)
            for case_id, payload, cwd, _ in SHOULD_STAY_SILENT:
                got, _ = run_hook(payload, cwd=cwd, hook_path=path)
                if got != "silent":
                    flipped.add(case_id)
        finally:
            shutil.rmtree(tree, ignore_errors=True)

        ok = flipped == expected_flips
        mutation_wrong += not ok
        note = f"flipped {sorted(flipped)}" if flipped else "flipped nothing"
        print(f"  {'ok  ' if ok else 'WRONG'} {clause:<24} {statement}\n         {note}")

    return mutation_wrong


if __name__ == "__main__":
    w1 = test_main()
    w2 = test_mutations()
    for d in (REPO_WITH_CHECKER, REPO_NO_CHECKER, *CI_WARN.values(), *CI_SILENT.values()):
        shutil.rmtree(d, ignore_errors=True)
    sys.exit(1 if (w1 or w2) else 0)

#!/usr/bin/env python3
"""Tests for hooks/no-one-repo-push.py (ai-config#7498).

Run: python3 hooks/test-no-one-repo-push.py [hooks/no-one-repo-push.py]
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-one-repo-push.py")
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
OLD_RULE = "- Name the page in a link (Ezra, 2026-10-01).\n"
# The line a script wrote into pds's CLAUDE.md on 2026-12-26.
PDS_RULE = ("- **Cross-page references**: the filter finds the page.\n"
            "  In new text, link by the id alone, with no page name (Ezra, 2026-12-26, pds#707).\n")
PLAIN = "print('ok')\n"
MANIFEST = ".github/site-scaffolding.json"
EXT = "_extensions/Morrison-Lab/qwx"
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib", "one_repo.py")


def manifest(text, path="synced.lua"):
    """A sync manifest that lists `path` with this text as its source."""
    return json.dumps({"files": [
        {"path": path, "sha256": hashlib.sha256(text.encode()).hexdigest()}]})


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=ENV)


def write(root, files):
    for path, text in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)


def repo(files, name="pds", site=True, owner="Morrison-Lab"):
    """A clone of `name` whose branch commits `files` on top of origin/main."""
    root = tempfile.mkdtemp()
    git(root, "init", "-q", "-b", "main")
    git(root, "remote", "add", "origin", f"https://github.com/{owner}/{name}.git")
    write(root, {"CLAUDE.md": "# Guide\n\n" + OLD_RULE, "tools/check_old.py": PLAIN,
                 EXT + "/f.lua": "return {}\n", EXT + "/_extension.yml": "version: 1\n",
                 "synced.lua": "return {}\n", MANIFEST: manifest("return {}\n")})
    if site:
        write(root, {"_quarto.yml": "project:\n  type: website\n"})
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "switch", "-q", "-c", "feature")
    write(root, files)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "change")
    return root


def run(root, command="git push -u origin feature", parent="main"):
    """The hook's output, with an open PR against `parent` standing in for GitHub's answer."""
    env = {**os.environ, "NO_OVERSIZED_PR_PUSH_PR_JSON": json.dumps(parent and {"base": {"ref": parent}})}
    out = subprocess.run([sys.executable, HOOK], env=env, capture_output=True, encoding="utf-8", errors="replace", input=json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": root}))
    return out.stdout


GUIDE = "# Guide\n\n" + OLD_RULE
CASES = [
    ("a rule with no home is denied", {"CLAUDE.md": GUIDE + PDS_RULE}, {}, True),
    ("a rule in project memory is denied",
     {".claude/project-memory.md": "Ezra asked for bare links.\n"}, {}, True),
    ("a rule that links ai-config passes",
     {"CLAUDE.md": GUIDE + PDS_RULE + "  Rule: ai-config#7498.\n"}, {}, False),
    ("a rule that cites a psw issue passes",
     {"CLAUDE.md": GUIDE + PDS_RULE + "  See psw#859.\n"}, {}, False),
    ("a rule that links a psw page or issue by address passes",
     {"CLAUDE.md": GUIDE + PDS_RULE + "  See <https://github.com/Morrison-Lab/psw/issues/859>.\n"}, {}, False),
    ("a workflow whose step is an inline script is denied",
     {".github/workflows/x.yml": "jobs:\n  a:\n    steps:\n      - uses: actions/github-script@v7\n"
                                 "        with:\n          script: |\n            1\n"}, {}, True),
    ("a pointer in the next list item does not count",
     {"CLAUDE.md": GUIDE + PDS_RULE + "- Other text, ai-config#1.\n"}, {}, True),
    ("a repo-only reason passes",
     {"CLAUDE.md": GUIDE + PDS_RULE + "  repo-only: only this site has the filter.\n"}, {}, False),
    ("an empty repo-only marker does not count",
     {"CLAUDE.md": GUIDE + PDS_RULE.rstrip() + " repo-only:\n"}, {}, True),
    ("a moved rule passes", {"CLAUDE.md": "# Guide\n\n## Links\n\nNew text.\n\n" + OLD_RULE}, {}, False),
    ("a rule in a page of the notes is not an instruction",
     {"index.md": "Ezra said to read this.\n"}, {}, False),
    ("ai-config itself is the home", {"CLAUDE.md": GUIDE + PDS_RULE}, {"name": "ai-config"}, False),
    ("a rule in gha is still denied", {"CLAUDE.md": GUIDE + PDS_RULE}, {"name": "gha"}, True),
    ("a new check in a notes site is denied", {"tools/check_links.py": PLAIN}, {}, True),
    ("a new check in .github/scripts is denied", {".github/scripts/check-links.sh": "true\n"}, {}, True),
    ("a new check with a repo-only reason passes",
     {"tools/check_calendar.py": "# repo-only: reads this course's calendar\n" + PLAIN}, {}, False),
    ("an edited old check passes", {"tools/check_old.py": PLAIN + PLAIN}, {}, False),
    ("a new test of a check passes", {"tools/tests/test_check_old.py": PLAIN}, {}, False),
    ("a new check outside a notes site is denied too", {"tools/check_links.py": PLAIN}, {"site": False}, True),
    ("another script outside a notes site passes", {"tools/build.py": PLAIN}, {"site": False}, False),
    ("a new filter is denied", {"filters/number.lua": "return {}\n"}, {}, True),
    ("a rule credited across two lines is denied",
     {"CLAUDE.md": GUIDE + "- Link by the id alone (Ezra,\n  2026-12-26).\n"}, {}, True),
    ("a rule credited with no comma is denied",
     {"CLAUDE.md": GUIDE + "- Link by the id alone (Ezra 2026-12-26).\n"}, {}, True),
    ("a typo fixed in an old rule passes",
     {"CLAUDE.md": "# Guide\n\n" + OLD_RULE.replace("in a link", "in each link")}, {}, False),
    ("an old rule that grew passes",
     {"CLAUDE.md": GUIDE + "  A link by the page alone breaks when the page is split in two.\n" * 3}, {}, False),
    ("an R function named check is not a tool", {"R/check_inputs.R": "f <- 1\n"}, {}, False),
    ("a new date on an old rule is denied",
     {"CLAUDE.md": "# Guide\n\n" + OLD_RULE.replace("2026-10-01", "2026-12-26")}, {}, True),
    ("a pointer in a later paragraph of the item counts",
     {"CLAUDE.md": GUIDE + PDS_RULE + "\n  Its home is ai-config#7498.\n"}, {}, False),
    ("a course's data script is not a shared tool", {"tools/make_heart_csv.py": PLAIN}, {}, False),
    ("a composite action is denied",
     {".github/actions/a/action.yml": "runs:\n  using: composite\n"}, {}, True),
    ("a workflow that calls a shared one and runs its own step is denied",
     {".github/workflows/x.yml": "jobs:\n  a:\n    uses: Morrison-Lab/gha/.github/workflows/x.yml@v3\n"
                                 "  b:\n    steps:\n      - run: true\n"}, {}, True),
    ("an edited extension file is denied", {EXT + "/f.lua": "return {1}\n"}, {}, True),
    ("an updated extension passes",
     {EXT + "/f.lua": "return {1}\n", EXT + "/_extension.yml": "version: 2\n"}, {}, False),
    ("a reason below the first lines does not count",
     {"tools/check_x.py": "x = 1\n" * 70 + "# repo-only: late\n"}, {}, True),
    ("a new filter at the root is denied", {"number.lua": "return {}\n"}, {}, True),
    ("a new filter in qwt, its home, passes", {"number.lua": "return {}\n"}, {"name": "qwt"}, False),
    ("a new check in gha, its home, passes", {"tools/check_links.py": PLAIN}, {"name": "gha"}, False),
    ("another owner's repository passes", {"tools/check_links.py": PLAIN}, {"owner": "UCD-SERG"}, False),
    ("a new workflow with its own steps is denied",
     {".github/workflows/x.yml": "jobs:\n  a:\n    steps:\n      - run: true\n"}, {}, True),
    ("a new caller of a shared workflow passes",
     {".github/workflows/x.yml": "jobs:\n  a:\n    uses: Morrison-Lab/gha/.github/workflows/x.yml@v3\n"},
     {}, False),
    ("a page's figure code is not a tool", {"chapters/figure.py": PLAIN}, {}, False),
    ("an edit to a synced copy is denied", {"synced.lua": "return {1}\n"}, {}, True),
    ("a synced copy that matches its source passes",
     {"synced.lua": "return {1}\n", MANIFEST: manifest("return {1}\n")}, {}, False),
    ("a synced extension file that matches its source passes",
     {EXT + "/f.lua": "return {1}\n", MANIFEST: manifest("return {1}\n", EXT + "/f.lua")}, {}, False),
    ("a synced extension file edited here is denied",
     {EXT + "/f.lua": "return {2}\n", MANIFEST: manifest("return {1}\n", EXT + "/f.lua")}, {}, True),
]


def main():
    bad = 0

    def expect(label, got, want):
        nonlocal bad
        if ("deny" in got) != want:
            bad += 1
            print(f"FAIL: {label} (wanted deny={want}): {got[:300]}")

    for label, files, options, want in CASES:
        expect(label, run(repo(files, **options)), want)

    root = repo({"CLAUDE.md": GUIDE + PDS_RULE, "tools/check_links.py": PLAIN})
    both = run(root)
    expect("the message names the rule's line", both if "CLAUDE.md:4:" in both else "", True)
    expect("the message names the check", both if "tools/check_links.py" in both else "", True)
    expect("git -C is followed", run("/", f"git -C {root} push -u origin feature"), True)
    expect("a push from a subfolder is judged", run(os.path.join(root, "tools")), True)
    expect("a relative git -C is read from the session's folder",
           run(os.path.dirname(root), f"git -C {os.path.basename(root)} push -u origin feature"), True)
    expect("the override passes", run(root, "ALLOW_ONE_REPO=1 git push -u origin feature"), False)
    expect("a commit is not a push", run(root, "git commit -m push"), False)
    expect("outside a repository it passes", run(tempfile.mkdtemp()), False)
    for label, args, code, text in (
            ("--fail", ["--base", "origin/main", "--fail"], 1, "::error title=check-one-repo-only,file=CLAUDE.md,line=4::"),
            ("no --fail", ["--base", "origin/main"], 0, "2 finding(s)"),
            ("--ignore", ["--base", "origin/main", "--fail", "--ignore", "tools/"], 1, "1 finding(s)"),
            ("an unknown base", ["--base", "nope", "--fail"], 1, "nothing was checked")):
        ran = subprocess.run([sys.executable, SCRIPT, *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace")
        if ran.returncode != code or text not in ran.stdout:
            bad += 1
            print(f"FAIL: as a script with {label}: {ran.returncode} {ran.stdout[:300]} {ran.stderr[-300:]}")
    git(root, "update-ref", "refs/remotes/origin/parent", "HEAD")
    git(root, "commit", "-q", "--allow-empty", "-m", "stacked")
    expect("a parent branch's finding is not this branch's", run(root, parent="parent"), False)
    expect("nor is it before the pull request opens", run(root, parent=None), False)
    write(root, {"tools/check_more.py": PLAIN})
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "own")
    own = run(root, parent="parent")
    expect("a stacked branch's own finding is denied", own if "check_more" in own else "", True)
    expect("and its parent's is left out", own if "check_links" in own else "", False)
    out = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8", errors="replace")
    expect("bad input fails open", out.stdout, False)
    print("ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

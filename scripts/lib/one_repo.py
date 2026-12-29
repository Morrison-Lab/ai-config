#!/usr/bin/env python3
"""Find what a branch records in one repository only, though other repositories need it.

One rule set for every caller, so they cannot drift (ai-config#7498):
`hooks/no-one-repo-push.py` at a push, `hooks/no-standing-rule-outside-ai-config.py`
at a write, and, run as a script, a pull request check. The pull request is the
gate every change passes through; the hooks only say it earlier.

Shared is the default. `one_repo_findings` reports, in the diff from `base` to HEAD:

* `rule`: a list item or paragraph of an instruction file that credits Ezra,
  is new or newly credited, and links no shared home (ai-config, a psw, psc or
  gha issue or PR, or a psw or psc page). An item that was reworded or moved is not new.
* `tool`: a new check script, Lua filter, composite action, or workflow with
  steps of its own, in a Morrison-Lab repository. A workflow that only calls
  shared ones passes, and so does a test, a vendored extension, and a
  repository that holds the shared copies (HOMES).
* `copy`: an edit to one site's copy of a shared file. That is a file
  `.github/site-scaffolding.json` lists, whose content no longer matches the
  manifest's sha256, or an unlisted file of an installed Morrison-Lab extension changed
  without its `_extension.yml`, which every `quarto update` to a new version changes.

`repo-only: <reason>` in the item, or in the first lines of the file, is the
way past for something that fits one repository alone. For a rule the reason is
Ezra's words naming that repository. A copy has none, because its source is
where the edit belongs; `ALLOW_ONE_REPO=1` before the push clears the hook.

As a script: `python3 one_repo.py --base REF [--fail] [--ignore REGEX]...`, run in
the repository. With no common commit it always exits 1: a check that read
nothing must not look like one that passed.
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys

# "Ezra, 2026-12-03" / "Ezra 2026-12-03" / "Ezra said" / "Ezra's rule" / "Ezra's directive"
ATTRIBUTION_RX = re.compile(
    r"\bEzra(?:,?\s*20\d\d-\d\d-\d\d"
    r"|\s+(?:said|asked|wrote|directed|decided|restated)\b"
    r"|\W{1,2}s (?:rule|directive))"
)
INSTRUCTION_RX = re.compile(
    r"(?:.*/)?(?:CLAUDE|AGENTS|GEMINI|AUTHORING|CONTRIBUTING|REVIEW|copilot-instructions)\.md"
    r"|(?:.*/)?\.github/instructions/[^/]+\.md"
    r"|(?:.*/)?\.claude/.+\.md"
)
TOOL_RX = re.compile(
    r"(?:.*/)?check[-_][^/]+\.(?:py|sh|js|mjs|r|ps1)"
    r"|(?:.*/)?[^/]+\.lua"
    r"|\.github/workflows/[^/]+\.ya?ml"
    r"|(?:.*/)?action\.ya?ml", re.I)
NOT_A_TOOL_RX = re.compile(
    r"(?:.*/)?tests?/.*|(?:.*/)?(?:test[-_][^/]*|[^/]*[-_]test)\.\w+|_extensions/.*"
    r"|R/.*")  # an R package's own functions, such as R/check_inputs.R
OWN_STEP_RX = re.compile(r"^\s*(?:-\s+)?(?:run|script):", re.M)
HOME_RX = re.compile(
    r"ai-config|\b(?:psw|psc|gha)(?:#|/(?:issues|pull)/)\d+"
    r"|morrison-lab\.github\.io/(?:psw|psc)/\S+|repo-only:\s*\S", re.I)
REPO_ONLY_RX = re.compile(r"repo-only:\s*\S", re.I)
VENDORED_RX = re.compile(r"(_extensions/morrison-lab/[^/]+)/.+", re.I)
REMOTE_RX = re.compile(r"[:/]([^/:]+)/([^/:]+?)(?:\.git)?/?$")
NEW_BLOCK_RX = re.compile(r"[-*+] |\d+\. |#{1,6} ")
MANIFEST = ".github/site-scaffolding.json"
HEAD_LINES = 60
SAME_ITEM = 0.6  # the share of an old item that survives in its reworded version
# The repositories whose files the others install, call or link to. Add a new
# shared repository here, or its tools are reported as reaching it alone.
HOMES = {"ai-config", "gha", "qwt", "qwx", "macros", "teaching-tools"}


def git(where, *args):
    """The output of a git command, or None when it fails."""
    done = subprocess.run(["git", *args], cwd=where, capture_output=True, encoding="utf-8", errors="replace", timeout=15)
    return done.stdout if done.returncode == 0 else None


def owner_and_name(where):
    """("morrison-lab", "pds") from the origin remote, or ("", "")."""
    remote = REMOTE_RX.search((git(where, "remote", "get-url", "origin") or "").strip())
    return (remote.group(1).lower(), remote.group(2).lower()) if remote else ("", "")


def blocks(text):
    """[(first line, last line, text)]: each top-level list item, paragraph or heading.

    Indented lines belong to the block above them, blank lines between included.
    """
    found, after_blank = [], True
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            after_blank = True
            continue
        if not found or NEW_BLOCK_RX.match(line) or (after_blank and not line[0].isspace()):
            found.append([number, number, []])
        found[-1][1] = number
        found[-1][2].append(line.strip())
        after_blank = False
    return [(first, last, " ".join(lines)) for first, last, lines in found]


def added_lines(where, base, path):
    """The line numbers at HEAD that the diff adds to a file."""
    diff = git(where, "diff", "-M", "--unified=0", "--no-color", "--no-ext-diff",
               base, "HEAD", "--", path) or ""
    spans = re.findall(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", diff, re.M)
    return {n for start, count in spans
            for n in range(int(start), int(start) + int(count or 1))}


def credited(text):
    """The blocks of a file that credit Ezra."""
    return [block for block in blocks(text) if ATTRIBUTION_RX.search(block[2])]


def credits(text):
    """The dates and phrases that credit Ezra, with spacing and commas dropped."""
    return {re.sub(r"[\s,]+", " ", found) for found in ATTRIBUTION_RX.findall(text)}


def same_rule(text, was):
    """True when a block is a reworded or moved `was` that credits Ezra for nothing more."""
    if not credits(text) <= credits(was):
        return False
    old, new = (re.findall(r"\w+", ATTRIBUTION_RX.sub("", block)) for block in (was, text))
    kept = sum(match.size for match in
               difflib.SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks())
    return kept >= SAME_ITEM * len(old)


def one_repo_rules(where, base):
    """(path, line, text) for each new block that credits Ezra and names no shared home."""
    names = (git(where, "diff", "--name-only", "--no-renames", base, "HEAD", "--", "*.md") or "").splitlines()
    paths = [path for path in names if INSTRUCTION_RX.fullmatch(path)]
    old = [text for path in paths for _, _, text in credited(git(where, "show", f"{base}:{path}") or "")]
    for path in paths:
        added = added_lines(where, base, path)
        for first, last, text in credited(git(where, "show", f"HEAD:{path}") or ""):
            if HOME_RX.search(text) or not added.intersection(range(first, last + 1)):
                continue
            if not any(same_rule(text, was) for was in old):
                yield path, first, text


def holds_tools(where):
    """True for a Morrison-Lab repository whose tools other repositories cannot reach."""
    owner, name = owner_and_name(where)
    return owner == "morrison-lab" and name not in HOMES


def is_one_repo_tool(path, text):
    """True for a tool other repositories could use, with no `repo-only:` reason."""
    if not TOOL_RX.fullmatch(path) or NOT_A_TOOL_RX.fullmatch(path):
        return False
    if path.startswith(".github/workflows/") and not OWN_STEP_RX.search(text):
        return False
    return not REPO_ONLY_RX.search("\n".join(text.splitlines()[:HEAD_LINES]))


def synced_files(where):
    """{path: sha256} of the files the sync manifest at HEAD lists."""
    try:
        entries = json.loads(git(where, "show", f"HEAD:{MANIFEST}") or "{}").get("files", [])
        return {entry["path"]: entry["sha256"] for entry in entries}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}


def one_repo_tools(where, base, synced):
    """The new tools that give no reason to live here."""
    added = git(where, "diff", "--name-only", "--diff-filter=A", "-M", base, "HEAD") or ""
    for path in added.splitlines():
        if path not in synced and TOOL_RX.fullmatch(path):
            if is_one_repo_tool(path, git(where, "show", f"HEAD:{path}") or ""):
                yield path


def new_tool_without_reason(full_path, text):
    """True when writing `text` to `full_path` creates a tool `one_repo_tools` reports."""
    if not full_path or os.path.exists(full_path) or not TOOL_RX.fullmatch(os.path.basename(full_path)) \
            and "/.github/workflows/" not in full_path.replace("\\", "/"):
        return False
    folder = os.path.dirname(os.path.abspath(full_path))
    while not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    root = (git(folder, "rev-parse", "--show-toplevel") or "").strip()
    if not root or not holds_tools(root):
        return False
    path = os.path.relpath(os.path.realpath(full_path), os.path.realpath(root)).replace(os.sep, "/")
    return (is_one_repo_tool(path, text) and path not in synced_files(root)
            and git(root, "check-ignore", "-q", path) is None)


def edited_copies(where, base, synced):
    """The copies of shared files the branch changes to something other than their source."""
    changed = (git(where, "diff", "--name-only", "--diff-filter=AM", base, "HEAD") or "").splitlines()
    for path in changed:
        vendored = VENDORED_RX.fullmatch(path)
        if path in synced:
            done = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=where, capture_output=True, timeout=15)
            if done.returncode == 0 and hashlib.sha256(done.stdout).hexdigest() != synced[path]:
                yield path
        elif vendored and vendored.group(1) + "/_extension.yml" not in changed:
            yield path


def one_repo_findings(where, base):
    """[(kind, path, line, text)] for the diff from the merge base with `base` to HEAD."""
    where = (git(where, "rev-parse", "--show-toplevel") or "").strip() or where
    start = (git(where, "merge-base", base, "HEAD") or "").strip()
    if not start or owner_and_name(where)[1] == "ai-config":
        return []
    synced = synced_files(where)
    found = [("rule", *hit) for hit in one_repo_rules(where, start)]
    if holds_tools(where):
        found += [("tool", path, 1, "") for path in one_repo_tools(where, start, synced)]
        found += [("copy", path, 1, "") for path in edited_copies(where, start, synced)]
    return found


ADVICE = {
    "rule": "This rule from Ezra is recorded in one repository only. Put it in Morrison-Lab/ai-config "
            "(a prose rule in psw), and link that copy here, as `ai-config#N`. "
            "If Ezra named this repository, quote those words: `repo-only: <the words>`.",
    "tool": "This new file reaches one repository only. Put it where the others get it too: "
            "a check, action or workflow in Morrison-Lab/gha, a filter in qwx, site scaffolding in qwt. "
            "If it fits this repository alone, say `repo-only: <why>` in a comment near its top.",
    "copy": "This file is one site's copy of a shared file, so the next sync or `quarto update` overwrites "
            f"this edit. Change it at its source: the repository that {MANIFEST} or the extension's folder names.",
}
RULE_URL = "https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/global-by-default.md"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="git ref the branch is compared with")
    parser.add_argument("--fail", action="store_true", help="exit 1 on a finding")
    parser.add_argument("--ignore", action="append", default=[], metavar="REGEX",
                        help="skip a path that matches from its start; repeatable")
    args = parser.parse_args()
    if not (git(".", "merge-base", args.base, "HEAD") or "").strip():
        print(f"::error title=check-one-repo-only::No common commit with {args.base}, so nothing was checked.")
        return 1
    found = [hit for hit in one_repo_findings(".", args.base)
             if not any(re.match(pattern, hit[1]) for pattern in args.ignore)]
    level = "error" if args.fail else "warning"
    for kind, path, line, _ in found:
        print(f"::{level} title=check-one-repo-only,file={path},line={line}::{ADVICE[kind]} Rule: {RULE_URL}")
    print(f"check-one-repo-only: {len(found)} finding(s).")
    return 1 if found and args.fail else 0


if __name__ == "__main__":
    sys.exit(main())

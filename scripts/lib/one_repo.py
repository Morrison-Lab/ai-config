#!/usr/bin/env python3
"""Find what a branch records in one repository only, though other repositories need it.

One rule set for two callers, so they cannot drift (ai-config#7498):

* `hooks/no-one-repo-push.py` runs it at every `git push` an agent makes.
* gha's `check-one-repo-only` runs this file as a script on a pull request,
  which also covers a push made without an agent.

Shared is the default. `one_repo_findings` reports, in the diff from `base` to HEAD:

* `rule`: a passage added to an instruction file that credits Ezra and links
  no shared home (ai-config, or a psw, psc or gha issue or PR). A passage is
  one list item or paragraph. A line the diff also deletes has moved.
* `tool`: a new script, filter or workflow in a Morrison-Lab notes site (a
  repository with `_quarto.yml` at its root), or a new check script or workflow
  in any other Morrison-Lab repository. A workflow that calls a shared one is a
  caller, so it passes. Tests pass too, and so do the repositories that hold
  the shared copies (HOMES).
* `copy`: a file that `.github/site-scaffolding.json` lists as synced from
  another repository, whose content no longer matches the manifest's sha256.
  The next sync overwrites such an edit.

`repo-only: <why>` in the passage or in the first lines of the file is the way
past for something that fits one repository alone. A synced copy has no way
past, because its source is where the edit belongs.

As a script: `python3 one_repo.py --base REF [--fail]`, run in the repository.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter

# "Ezra, 2026-12-03" / "Ezra said" / "Ezra asked" / "Ezra's rule" / "Ezra's directive"
ATTRIBUTION_RX = re.compile(
    r"\bEzra(?:,\s*20\d\d-\d\d-\d\d"
    r"|\s+(?:said|asked|wrote|directed|decided|restated)\b"
    r"|\W{1,2}s (?:rule|directive))"
)
INSTRUCTION_RX = re.compile(
    r"(?:.*/)?(?:CLAUDE|AGENTS|AUTHORING|copilot-instructions)\.md"
    r"|(?:.*/)?\.github/instructions/[^/]+\.md"
    r"|\.claude/project-memory\.md"
)
TOOL_RX = re.compile(
    r"(?:tools|scripts|filters|\.github/scripts)/.+\.(?:py|sh|js|mjs|R|lua|rkt)"
    r"|[^/]+\.(?:lua|py|js)"
    r"|\.github/workflows/[^/]+\.ya?ml"
)
CHECK_RX = re.compile(
    r"(?:.*/)?check[-_][^/]+\.(?:py|sh|js|mjs|R)|\.github/workflows/[^/]+\.ya?ml"
)
TEST_RX = re.compile(r"(?:.*/)?(?:tests?/.*|(?:test[-_][^/]*|[^/]*[-_]test)\.\w+)")
CALLER_RX = re.compile(r"^\s*(?:-\s+)?uses:\s*Morrison-Lab/(?:gha|ai-config)/", re.M)
HOME_RX = re.compile(r"ai-config|\b(?:psw|psc|gha)#\d+|repo-only:\s*\S", re.I)
REPO_ONLY_RX = re.compile(r"repo-only:\s*\S", re.I)
ITEM_RX = re.compile(r"\s*(?:[-*+]|\d+\.)\s")
MANIFEST = ".github/site-scaffolding.json"
HEAD_LINES = 60
REMOTE_RX = re.compile(r"[:/]([^/:]+)/([^/:]+?)(?:\.git)?/?$")
# The repositories whose files the others install or call.
HOMES = {"ai-config", "gha", "qwt", "qwx", "macros"}


def git(where, *args):
    """The output of a git command, or None when it fails."""
    done = subprocess.run(["git", *args], cwd=where, capture_output=True, text=True,
                          errors="replace", timeout=15)
    return done.stdout if done.returncode == 0 else None


def passages(diff):
    """[(path, first line, [added lines])] for each added list item or paragraph.

    An unchanged or deleted line, a blank line, a heading and a new list item
    each end a passage.
    """
    found, path, header, number, current = [], None, False, 0, None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path, header, current = None, True, None
        elif header and line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            header, current = False, None
            start = re.search(r"\+(\d+)", line)
            number = int(start.group(1)) if start else 0
        elif not header and path and line.startswith("+"):
            text = line[1:]
            if not text.strip() or text.startswith("#"):
                current = None
            else:
                if current is None or ITEM_RX.match(text):
                    current = (path, number, [])
                    found.append(current)
                current[2].append(text)
            number += 1
    return found


def deleted_lines(diff):
    """How often each stripped line text is deleted anywhere in the diff."""
    count, header = Counter(), False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            header = True
        elif line.startswith("@@"):
            header = False
        elif not header and line.startswith("-"):
            count[line[1:].strip()] += 1
    return count


def one_repo_rules(diff):
    """(path, line, text) for each added passage that credits Ezra and names no home."""
    deleted = deleted_lines(diff)
    for path, number, lines in passages(diff):
        if not INSTRUCTION_RX.fullmatch(path) or HOME_RX.search(" ".join(lines)):
            continue
        for offset, text in enumerate(lines):
            if ATTRIBUTION_RX.search(text) and not deleted[text.strip()]:
                yield path, number + offset, text.strip()
                break


def owner_and_name(where):
    """("morrison-lab", "pds") from the origin remote, or ("", "")."""
    remote = REMOTE_RX.search((git(where, "remote", "get-url", "origin") or "").strip())
    return (remote.group(1).lower(), remote.group(2).lower()) if remote else ("", "")


def tool_pattern(where, is_site):
    """The paths that count as a shared kind of tool in this repository, or None."""
    owner, name = owner_and_name(where)
    if owner != "morrison-lab" or name in HOMES:
        return None
    return TOOL_RX if is_site else CHECK_RX


def gives_no_reason(path, text):
    """True for a tool that neither calls a shared workflow nor says `repo-only:`."""
    if path.startswith(".github/workflows/") and CALLER_RX.search(text):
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
    """The new scripts, filters and workflows that give no reason to live here."""
    pattern = tool_pattern(where, git(where, "cat-file", "-e", "HEAD:_quarto.yml") is not None)
    if pattern is None:
        return
    added = git(where, "diff", "--name-only", "--diff-filter=A", "-M", base, "HEAD") or ""
    for path in added.splitlines():
        if path in synced or not pattern.fullmatch(path) or TEST_RX.fullmatch(path):
            continue
        if gives_no_reason(path, git(where, "show", f"HEAD:{path}") or ""):
            yield path


def new_tool_without_reason(full_path, text):
    """True when writing `text` to `full_path` creates a tool `one_repo_tools` reports."""
    if not full_path or os.path.exists(full_path):
        return False
    root = os.path.dirname(os.path.abspath(full_path))
    while not os.path.exists(os.path.join(root, ".git")):
        if root == os.path.dirname(root):
            return False
        root = os.path.dirname(root)
    path = os.path.relpath(os.path.abspath(full_path), root).replace(os.sep, "/")
    pattern = tool_pattern(root, os.path.exists(os.path.join(root, "_quarto.yml")))
    return bool(pattern and pattern.fullmatch(path) and not TEST_RX.fullmatch(path)
                and path not in synced_files(root) and gives_no_reason(path, text))


def edited_copies(where, base, synced):
    """The synced files the branch changes to something other than their source."""
    changed = git(where, "diff", "--name-only", "--diff-filter=AM", base, "HEAD") or ""
    for path in changed.splitlines():
        if path not in synced:
            continue
        done = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=where, capture_output=True, timeout=15)
        if done.returncode == 0 and hashlib.sha256(done.stdout).hexdigest() != synced[path]:
            yield path


def one_repo_findings(where, base):
    """[(kind, path, line, text)] for the diff from the merge base with `base` to HEAD."""
    start = (git(where, "merge-base", base, "HEAD") or "").strip()
    if not start:
        return []
    diff = git(where, "diff", "-M", "--unified=0", "--no-color", "--no-ext-diff",
               start, "HEAD", "--", "*.md") or ""
    synced = synced_files(where)
    rules = [] if owner_and_name(where)[1] == "ai-config" else one_repo_rules(diff)
    found = [("rule", *hit) for hit in rules]
    found += [("tool", path, 1, "") for path in one_repo_tools(where, start, synced)]
    found += [("copy", path, 1, "") for path in edited_copies(where, start, synced)]
    return found


ADVICE = {
    "rule": "This rule from Ezra is recorded in one repository only. Put it in Morrison-Lab/ai-config "
            "(a prose rule in psw), and link that copy here, as `ai-config#N`. "
            "If it fits this repository alone, add `repo-only: <why>` to it.",
    "tool": "This new file reaches one repository only. Put it where the other sites get it too: "
            "a check or workflow in Morrison-Lab/gha, a filter in qwx, site scaffolding in qwt. "
            "If it fits this repository alone, say `repo-only: <why>` in a comment near its top.",
    "copy": f"This file is synced from the repository that {MANIFEST} names, so the next sync "
            "overwrites this edit. Change it in that repository.",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="git ref the branch is compared with")
    parser.add_argument("--fail", action="store_true", help="exit 1 on a finding")
    args = parser.parse_args()
    if git(".", "rev-parse", "--verify", "-q", args.base + "^{commit}") is None:
        print(f"::warning::one-repo check: no commit at {args.base}, so nothing was compared.")
        return 0
    found = one_repo_findings(".", args.base)
    level = "error" if args.fail else "warning"
    for kind, path, line, _ in found:
        print(f"::{level} title=check-one-repo-only,file={path},line={line}::{ADVICE[kind]} "
              "Rule: https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/global-by-default.md")
    print(f"check-one-repo-only: {len(found)} finding(s).")
    return 1 if found and args.fail else 0


if __name__ == "__main__":
    sys.exit(main())

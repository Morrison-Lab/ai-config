#!/usr/bin/env python3
"""PreToolUse warn: a notes page links a label on another lab site by its full URL.

Rule: `shared/writing/definition-crossrefs.md`, "A label on another lab site"
(ai-config#6856). Ezra, 2026-12-17: "we have short forms for cross-repo
hyperlinks now". `cross-site-xrefs.lua` turns `@sds:def-standardization` and
`[text](@sds:def-standardization)` into links, and looks the page up in the
target site's `anchor-index.json`, so the link survives a move there.

It fires when a Write, Edit or MultiEdit adds
`https://morrison-lab.github.io/<site>/<page>.html#<label>` to a `.qmd` file,
in a repository that tracks `cross-site-xrefs.lua`, where `<label>` starts with
a Quarto label prefix. A URL the replaced text already held is not reported.

Why not deny: the short form fails for a site that publishes no `anchor-index.json` or a label it does not list yet (ai-config#6856), and the hook makes no network call to check.

Deliberate limits:
  - A link to a heading's automatic id is not reported.
  - A pull request preview URL is not reported, since its labels may not be
    published yet.
  - A URL in a code span or fence is not reported.
  - Text written through Bash is not read.
  - Fails open on any trouble.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from fences import strip_code  # noqa: E402

FILTER = "cross-site-xrefs.lua"
LABEL_URL = re.compile(
    r"https?://morrison-lab\.github\.io/([\w-]+)/(?!pr-preview/)[\w./-]*"
    r"#((?:def|thm|lem|cor|prp|cnj|exm|exr|rem|sol|sec|fig|tbl|eq)-[\w-]+)", re.I)

# The warning's text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGE = os.path.join(HERE, "messages", "warn-full-url-lab-link.md")


def replaced_and_new(tool, tool_input, path):
    """(the text this call replaces, the text it writes)."""
    if tool == "Write":
        old = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                old = handle.read()
        return old, tool_input.get("content") or ""
    edits = tool_input.get("edits") if tool == "MultiEdit" else [tool_input]
    return ("\n\n".join(e.get("old_string") or "" for e in edits),
            "\n\n".join(e.get("new_string") or "" for e in edits))


def has_filter(path):
    """Whether the repository that holds PATH tracks the cross-site filter."""
    directory = os.path.dirname(os.path.realpath(path))
    while not os.path.isdir(directory):
        directory = os.path.dirname(directory)
    out = subprocess.run(
        ["git", "-C", directory, "ls-files", f":(top,glob)**/{FILTER}"],
        capture_output=True, encoding="utf-8", timeout=5)
    return bool(out.stdout.strip())


def added_labels(payload):
    """The `site:label` of each full lab URL this call adds, in order, once each."""
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input") or {}
    if tool not in ("Write", "Edit", "MultiEdit"):
        return []
    path = os.path.join(payload.get("cwd") or "", tool_input.get("file_path") or "")
    if not path.endswith(".qmd"):
        return []
    old, new = replaced_and_new(tool, tool_input, path)
    found = [m for m in LABEL_URL.finditer(strip_code(new)) if m.group(0) not in old]
    if not found or not has_filter(path):
        return []
    return list(dict.fromkeys(f"{m.group(1).lower()}:{m.group(2)}" for m in found))


def main():
    try:
        labels = added_labels(json.load(sys.stdin))
        if not labels:
            return 0
        with open(MESSAGE, encoding="utf-8") as handle:
            note = handle.read().replace("{links}", ", ".join(f"`@{x}`" for x in labels)).strip()
    except Exception as exc:  # fail open: a warning must never stop an edit
        print(f"warn-full-url-lab-link: not checked ({exc})", file=sys.stderr)
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

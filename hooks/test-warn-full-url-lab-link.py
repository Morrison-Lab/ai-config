#!/usr/bin/env python3
"""Tests for hooks/warn-full-url-lab-link.py (ai-config#6856).

Run: python3 hooks/test-warn-full-url-lab-link.py [hooks/warn-full-url-lab-link.py]
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "warn-full-url-lab-link.py")
SITE = "https://morrison-lab.github.io/"
URL = SITE + "sds/exploratory-descriptive.html#def-standardization"
LINK = f"[standardized]({URL})"
wrong = 0


def run(payload):
    """(the warning or None, stderr) of one hook run."""
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, encoding="utf-8", timeout=20)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    assert "permissionDecision" not in out, "the hook must only warn"
    return out.get("additionalContext"), p.stderr


def check(name, ok, detail=""):
    global wrong
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else f': {detail}'}")


def repo(parent, name, *files):
    """A git repository under PARENT that tracks FILES, each empty."""
    path = os.path.join(parent, name)
    subprocess.run(["git", "init", "-q", "-b", "main", path], check=True)
    for rel in files:
        full = os.path.join(path, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8"):
            pass
    if files:
        subprocess.run(["git", "-C", path, "add", *files], check=True)
    return path


def edit(path, new, old="x"):
    return {"tool_name": "Edit", "tool_input": {"file_path": path, "old_string": old, "new_string": new}}


def write(path, content):
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}}


with tempfile.TemporaryDirectory() as tmp:
    notes = repo(tmp, "notes", "_filters/cross-site-xrefs.lua", "chapters/a.qmd")
    root_filter = repo(tmp, "rootfilter", "cross-site-xrefs.lua")
    plain = repo(tmp, "plain")
    page = os.path.join(notes, "chapters", "a.qmd")
    with open(page, "w", encoding="utf-8") as fh:
        fh.write(f"See {LINK}.\n")

    CASES = [
        # (name, payload, the short forms the warning names, or None)
        ("an edit that adds a full URL", edit(page, LINK), ["@sds:def-standardization"]),
        ("a bare URL", edit(page, URL), ["@sds:def-standardization"]),
        ("a site's top page", edit(page, f"[x]({SITE}mcs/#sec-sets)"), ["@mcs:sec-sets"]),
        ("two labels, one of them twice", edit(page, f"{LINK} {LINK} [y]({SITE}mcs/a/b.html#thm-y)"),
         ["@sds:def-standardization", "@mcs:thm-y"]),
        ("a new page in a new directory", write(os.path.join(notes, "new", "b.qmd"), LINK), ["@sds:def-standardization"]),
        ("a rewrite that adds a second link", write(page, f"{LINK} [y]({SITE}mcs/b.html#thm-y)"), ["@mcs:thm-y"]),
        ("MultiEdit", {"tool_name": "MultiEdit", "tool_input": {"file_path": page, "edits": [
            {"old_string": "a", "new_string": "b"}, {"old_string": "c", "new_string": LINK}]}},
         ["@sds:def-standardization"]),
        ("the filter at the top of the repository", edit(os.path.join(root_filter, "a.qmd"), LINK),
         ["@sds:def-standardization"]),
        ("a path relative to the working directory", {**edit("chapters/a.qmd", LINK), "cwd": notes},
         ["@sds:def-standardization"]),

        ("a URL the replaced text held", edit(page, f"Now {LINK}", old=LINK), None),
        ("a rewrite that keeps its link", write(page, f"Reworded: {LINK}."), None),
        ("the short form", edit(page, "[standardized](@sds:def-standardization)"), None),
        ("a repository without the filter", edit(os.path.join(plain, "a.qmd"), LINK), None),
        ("a heading's automatic id", edit(page, f"[x]({SITE}psw/chapters/notation.html#making-expressions-concise)"), None),
        ("a page with no label", edit(page, f"[x]({SITE}sds/estimation.html)"), None),
        ("a pull request preview", edit(page, f"[x]({SITE}sds/pr-preview/pr-9/estimation.html#def-x)"), None),
        ("another host", edit(page, "[x](https://example.org/sds/a.html#def-x)"), None),
        ("a code span", edit(page, f"`{LINK}`"), None),
        ("a fenced block", edit(page, f"\n```md\n{LINK}\n```\n"), None),
        ("a file that is not a page", edit(os.path.join(notes, "README.md"), LINK), None),
        ("another tool", {"tool_name": "Read", "tool_input": {"file_path": page}}, None),
    ]
    for name, payload, forms in CASES:
        note, err = run(payload)
        named = [x for x in ("@sds:def-standardization", "@mcs:sec-sets", "@mcs:thm-y") if note and f"`{x}`" in note]
        check(name, named == (forms or []) and bool(note) == bool(forms) and not err, (note, err))

note, err = run({"tool_name": "Edit", "tool_input": {"file_path": ["x"]}})
check("trouble fails open and says so", note is None and "not checked" in err, (note, err))

print(f"\n{wrong} wrong")
sys.exit(1 if wrong else 0)

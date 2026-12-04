#!/usr/bin/env python3
"""Self-test for no-view-ask-without-link.py: each case pins one guard."""
import importlib.util
import pathlib
import sys

path = pathlib.Path(__file__).with_name("no-view-ask-without-link.py")
spec = importlib.util.spec_from_file_location("hook", path)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

CASES = [
    ("Please take a look at the preview for lds#3655.", True),
    ("Please take a look at the [preview](https://example.org/pr-preview/pr-1/a.html).", False),
    ("Please look at https://example.org/pr-preview/pr-1/a.html, the preview.", False),
    ("Please take a look at the preview; it isn't up yet, the build is queued.", False),
    ("The PR is ready for you to review.", True),
    ("Check the CI result.", False),
    ("Please view the page.\n\nThe preview is at [link](https://x.org/p).", True),
    ("```\nview the page\n```", False),
    ("Please view `the page`.", False),
    ("Merged the page into main.", False),
    ("I read the file and merged.", False),
    ("The hook failed to read the file.", False),
    ("I need to check the PR before merging.", False),
    ("I had to open the page in a browser to verify.", False),
    ("I am going to review the draft now.", False),
    ("See the PR for details.", False),
    ("I'll open the PR once CI passes.", False),
    ("I reviewed the PR; it is ready for you.", False),
    ("Please see the attached page.", True),
    ("You can open the preview whenever.", True),
    ("Open the deck and tell me what you think.", True),
]

failed = 0
for text, expect_block in CASES:
    got = hook.unlinked_ask(text) is not None
    if got != expect_block:
        failed += 1
        print(f"FAIL expect_block={expect_block}: {text!r}")
print(f"{len(CASES) - failed}/{len(CASES)} passed")
sys.exit(1 if failed else 0)

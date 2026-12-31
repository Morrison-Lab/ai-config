"""The pull requests whose last fully-clean check in a transcript said no.

`hooks/no-ready-before-preview.py` reads this before it lets a merge line
through (ai-config#6662).
"""
import re

CHECKER = "check-pr-fully-clean.py"
# The line that ends each run and names its pull request, so output cut by
# `| tail` keeps it. Base drift alone does not stop a merge line: the one line
# also covers the merge of main that the checker asks for
# (shared/workflow/sync-with-main.md). Drift "and what the user waived" does.
VERDICT_RX = re.compile(
    r"([\w.-]+/[\w.-]+)#(\d+) is (?:(?P<clean>FULLY CLEAN on|CLEAN EXCEPT BASE DRIFT on)"
    r"|NOT fully clean on|CLEAN EXCEPT BASE DRIFT and)\b")


def update_refused(refused, command, output):
    """Apply one Bash result to `refused`, a set of (lower-case owner/name, number)."""
    if CHECKER not in command:
        return
    for verdict in VERDICT_RX.finditer(output):
        change = refused.discard if verdict.group("clean") else refused.add
        change((verdict.group(1).lower(), verdict.group(2)))

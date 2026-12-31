"""The pull requests whose last fully-clean check in a transcript said no.

`hooks/no-ready-before-preview.py` reads this before it lets a merge line
through (ai-config#6662).
"""
import re

CHECKER_RX = re.compile(r"check-pr-fully-clean\.py(?P<args>[^|;&\n]*)")
REPO_ARG_RX = re.compile(r"(?:-R|--repo)[ =]+[\"']?([\w.-]+/[\w.-]+)")
# A small number that is not a pull request.
QUORUM_RX = re.compile(r"--quorum[ =]+\d+")
NUMBER_ARG_RX = re.compile(r"(?<!\S)(\d{1,6})(?!\S)")
# The checker's first line, which names the pull request it is about to read.
START_RX = re.compile(r"^Checking ARDI / fully-clean status for ([\w.-]+/[\w.-]+)#(\d+)", re.M)
NOT_CLEAN_RX = re.compile(r"\bPR is NOT fully clean:")
# Base drift alone does not stop a merge line: the one line also covers the merge
# of main that the checker asks for (shared/workflow/sync-with-main.md).
CLEAN_RX = re.compile(
    r"([\w.-]+/[\w.-]+)#(\d+) is (?:FULLY CLEAN|CLEAN EXCEPT BASE DRIFT) on HEAD\b")


def _named_by_command(command):
    """{(owner/name, number)} from the command's own arguments."""
    refs = set()
    for run in CHECKER_RX.finditer(command):
        repos = REPO_ARG_RX.findall(run.group("args"))
        numbers = NUMBER_ARG_RX.findall(QUORUM_RX.sub("", run.group("args")))
        refs |= {(repo.lower(), number) for repo in repos for number in numbers}
    return refs


def _refused(command, output):
    """{(owner/name, number)} that one Bash result refuses."""
    starts = list(START_RX.finditer(output))
    if starts:
        ends = [s.start() for s in starts[1:]] + [len(output)]
        return {(s.group(1).lower(), s.group(2)) for s, end in zip(starts, ends)
                if NOT_CLEAN_RX.search(output, s.start(), end)}
    # Output cut by `| tail` lost that line, so the command stands in when it
    # names one pull request.
    refs = _named_by_command(command)
    return refs if len(refs) == 1 and NOT_CLEAN_RX.search(output) else set()


def update_refused(refused, command, output):
    """Apply one Bash result to `refused`, a set of (lower-case owner/name, number)."""
    if not CHECKER_RX.search(command):
        return
    refused |= _refused(command, output)
    refused -= {(repo.lower(), number) for repo, number in CLEAN_RX.findall(output)}

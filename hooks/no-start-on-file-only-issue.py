#!/usr/bin/env python3
"""PreToolUse deny: start work on an issue that Ezra asked only to have filed.

On 2026-12-29 Ezra answered "yes, file it", the coordinator told a thread to
count the filed issue (Morrison-Lab/rme#2116) as open work, and eight PRs
followed, each headed "Part of rme#2116" (ai-config#7767). Neither message held
a word that a brief guard looks for, so this reads the issue instead: one that
waits for Ezra's word to start has the label `file-only`.

It denies two calls when an issue they work on has that label:

  - one that opens a PR whose body closes the issue, or says it is part of it
    (WORK below);
  - a thread start, or a message that gives a thread new work, whose line reads
    `Intake: backlog -- <issue>`.

To start the issue after Ezra says so, remove the label, with a comment that
links Ezra's words.

Deliberate limits:
  - An issue that never got the label is not seen. The writer rule and
    remind-start-or-file-on-question.py cover that step.
  - A body that names the issue in other words ("see #5", "from #5") passes.
  - Not seen: a PR opened with no body in the call (`gh pr create --fill`), and
    a `#5` in an Intake line, which names no repository.
  - Any trouble passes the call and prints the reason to stderr.

Writer rule: shared/workflow/start-or-file.md.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MESSAGE = os.path.join(ROOT, "hooks", "messages", "no-start-on-file-only-issue.md")
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))

LABEL = "file-only"
ORG = "Morrison-Lab"
THREAD_TOOLS = re.compile(r"mcp__hearthbot__(?:start_thread|message_thread)$")
LINK = re.compile(r"\[[^\]\n]*\]\((https://github\.com/[^)\s]+)\)")
REF = r"(?:https://github\.com/[\w.-]+/[\w.-]+/issues/\d+|(?:[\w.-]+/)?[\w.-]*#\d+)"
WORK = re.compile(
    r"(?<!not )(?<!n't )\b(?:clos(?:e[sd]?|ing)|fix(?:e[sd]|ing)?|resolv(?:e[sd]?|ing)|part\s+of|towards?"
    r"|address(?:es|ed|ing)?|implement(?:s|ed|ing)?|work(?:s|ing)?\s+on|progress\s+on"
    r"|continu(?:es|ed|ing)|(?:batch|step|slice|piece)\s+(?:\d+\s+)?(?:of|for|in))"
    r"\b:?\s+(?:the\s+)?(?:issues?\s+)?"
    rf"({REF}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+){REF})*)", re.I)
SHORT_REF = re.compile(r"(?<![\w/.-])([A-Za-z][\w.-]*)#(\d+)")


def refs(text, repo):
    """[(repo, number)] in TEXT; `rme#5` names a repository of the lab."""
    from merge_blockers import refs_in
    found = refs_in(SHORT_REF.sub(rf"{ORG}/\1#\2", text), repo or "")
    return [ref for ref in found if ref[0]]


def worked_on(body, repo):
    """The issues that a PR's BODY says it closes or does part of, outside code."""
    from fences import strip_code
    text = LINK.sub(r"\1", strip_code(body))
    return [ref for match in WORK.finditer(text) for ref in refs(match.group(1), repo)]


def taken_from_backlog(tool_input):
    """The issues that an `Intake: backlog` line hands to a thread."""
    from sibling import load_sibling
    intake = load_sibling(__file__, "require-intake-line.py", required=True)
    text = "\n".join(intake._strings(tool_input))
    line = intake.INTAKE_LINE.search(text)
    if not line or intake.NO_NEW_WORK.search(text):
        return []
    body = line.group(1).lstrip("*_ \t")
    return refs(intake.parse(body)["why"], None) if intake.BACKLOG.match(body) else []


def started(payload, overlap):
    """(cwd, issues) that the call starts work on."""
    if THREAD_TOOLS.search(str(payload.get("tool_name") or "")):
        return str(payload.get("cwd") or os.getcwd()), taken_from_backlog(payload["tool_input"])
    call = overlap.opened(payload)
    if not call:
        return None, []
    repo, _, _, body, cwd = call
    return cwd, worked_on(body, repo)


def main() -> int:
    try:
        from sibling import load_sibling
        payload = json.load(sys.stdin)
        if not isinstance(payload.get("tool_input"), dict):
            return 0
        overlap = load_sibling(__file__, "warn-overlapping-open-pr.py", required=True)
        cwd, issues = started(payload, overlap)
        held = []
        for repo, number in dict.fromkeys(issues):
            try:
                issue = overlap.get(cwd, f"repos/{repo}/issues/{number}")
            except Exception as exc:  # the other issues still get read
                print(f"no-start-on-file-only-issue: {repo}#{number} unchecked ({exc!r})", file=sys.stderr)
                continue
            if LABEL in {label["name"] for label in issue["labels"]}:
                held.append(f"- https://github.com/{repo}/issues/{number}: {issue['title']}")
        if not held:
            return 0
        with open(MESSAGE, encoding="utf-8") as fh:
            text = fh.read().strip().replace("{issues}", "\n".join(held))
    except Exception as exc:
        print(f"no-start-on-file-only-issue: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                      "permissionDecision": "deny",
                                      "permissionDecisionReason": text}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())

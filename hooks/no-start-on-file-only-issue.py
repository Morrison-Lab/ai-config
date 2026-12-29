#!/usr/bin/env python3
"""PreToolUse deny: start work on an issue that Ezra asked only to have filed.

On 2026-12-29 Ezra answered "yes, file it", the coordinator told a thread to
count the filed issue (Morrison-Lab/rme#2116) as open work, and eight PRs
followed, each headed "Part of rme#2116" (ai-config#7767). Neither message held
a word that a brief guard looks for, so this reads the issue instead: one that
waits for Ezra's word to start has the label `file-only`.

It denies two calls when an issue they name has that label:

  - one that opens a PR whose text names the issue outside code, HTML comments
    and quoted lines, except where it reads "Related to #N";
  - a thread start, or a message that gives a thread new work, whose line reads
    `Intake: backlog -- <issue>` or `Intake: accurate -- ...; Filed: <issue>`.

The PR half accepts one form rather than listing the phrases that claim work,
because that list has no end ("part of", "step 2 of", "completes", ...). A PR
that only cites the issue is therefore denied once, and the message gives the
form to write.

To start the issue after Ezra says so, remove the label, with a comment that
links Ezra's words.

It checks those two calls and no other route, because the routes to a start have
no end. "Opens a PR" means the calls that warn-overlapping-open-pr.py reads: `gh pr
create`, `gh api`, and the GitHub tools, not `curl` or another client. The rule
and the adversarial reviewer cover every other route.

Deliberate limits:
  - A PR that never names the issue passes, as does one that names it only in a
    commit message. The adversarial reviewer reads the user's words instead.
  - An issue that never got the label is not seen. The writer rule and
    remind-start-or-file-on-question.py cover that step.
  - An agent that removes the label without Ezra's word, and a GitLab issue or
    merge request, are not seen (ai-config#7772). The adversarial reviewer
    reads for the removal.
  - A PR that says "Related to #N" and does the issue's work anyway passes.
    The adversarial reviewer reads for that.
  - Not seen: a PR opened with no body in the call (`gh pr create --fill`, a
    body in a shell variable, a body file that the same command writes), an
    issue named only in the title of a shell command, the body of `gh pr new`,
    and a later edit of the PR's body.
  - A `#5` in an Intake line is read as an issue of the checkout's repository,
    and is not seen outside a checkout.
  - Not bound: edits and pushes before a PR opens, an Agent launch,
    a new session, and an `Intake: pr` or `Intake: not an issue` line that
    hands the work over.
  - A Bash command that also posts a comment is read with the comment's text.
  - Any trouble passes the call and prints the reason to stderr.

Writer rule: shared/workflow/start-or-file.md.
"""
import concurrent.futures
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
REF = r"(?:https://github\.com/[\w.-]+/[\w.-]+/issues/\d+|(?:[\w.-]+/)?[\w.-]*#\d+)"
LINK = re.compile(r"\[[^\]\n]*\]\((https://github\.com/[^)\s]+)\)")
HIDDEN = re.compile(r"<!--.*?-->|^[ \t]*>[^\n]*", re.S | re.M)
RELATED = re.compile(rf"(?<!\bnot )\brelated\s+to:?\s+{REF}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+){REF})*", re.I)
SHORT_REF = re.compile(r"(?<![\w/.-])([A-Za-z][\w.-]*)#(\d+)")


def refs(text, repo):
    """[(repo, number)] in TEXT; `rme#5` names a repository of the lab."""
    from merge_blockers import refs_in
    found = refs_in(SHORT_REF.sub(rf"{ORG}/\1#\2", text), repo or "")
    return [ref for ref in found if ref[0]]


def named(body, repo):
    """The issues that a PR's BODY names in any form but "Related to #N"."""
    from fences import strip_code
    shown = HIDDEN.sub(" ", strip_code(body, swallow_unclosed=True))
    text = re.sub(r"[*<>]", "", LINK.sub(r"\1", shown))
    return refs(RELATED.sub(" ", text), repo)


def handed_over(tool, tool_input, repo):
    """The issues that an `Intake:` line gives a thread to work on."""
    from sibling import load_sibling
    intake = load_sibling(__file__, "require-intake-line.py", required=True)
    text = "\n".join(intake._strings(tool_input))
    line = intake.INTAKE_LINE.search(text)
    no_work = tool.endswith("message_thread") and intake.NO_NEW_WORK.search(text)
    if not line or no_work:
        return []
    body = line.group(1).lstrip("*_ \t")
    fields = intake.parse(body)
    if not intake.BACKLOG.match(body):
        return refs(fields.get("filed", ""), repo)
    # What follows the priority is a note, as in "rme#20, P3 (split from rme#2116)".
    why = fields["why"]
    return refs(re.split(r"\bP[123]\b", why)[0], repo) or refs(why, repo)


def checkout_repo(overlap, cwd):
    """The "owner/name" of the checkout at CWD, or None outside one."""
    try:
        url = overlap.run(cwd, "git", "remote", "get-url", "origin")
    except RuntimeError:  # a session can start above its checkouts
        return None
    found = overlap.ORIGIN.search(url.strip())
    return found.group(1) if found else None


def started(payload, overlap):
    """(cwd, issues) that the call starts work on."""
    tool = str(payload.get("tool_name") or "")
    if THREAD_TOOLS.search(tool):
        cwd = str(payload.get("cwd") or os.getcwd())
        return cwd, handed_over(tool, payload["tool_input"], checkout_repo(overlap, cwd))
    call = overlap.opened(payload)
    if not call:
        return None, []
    repo, _, _, body, cwd = call
    fields = [payload["tool_input"].get(key) or "" for key in ("title", "problem_statement")]
    return cwd, named("\n".join([body, *fields]), repo)


def held_row(overlap, cwd, ref):
    """The message's row for an issue that has the label, or None."""
    repo, number = ref
    try:
        issue = overlap.get(cwd, f"repos/{repo}/issues/{number}")
    except Exception as exc:  # the other issues still get read
        print(f"no-start-on-file-only-issue: {repo}#{number} unchecked ({exc!r})", file=sys.stderr)
        return None
    if "pull_request" in issue or LABEL not in {label["name"] for label in issue["labels"]}:
        return None
    return f"- https://github.com/{repo}/issues/{number}: {issue['title']}"


def main() -> int:
    try:
        from sibling import load_sibling
        payload = json.load(sys.stdin)
        if not isinstance(payload.get("tool_input"), dict):
            return 0
        overlap = load_sibling(__file__, "warn-overlapping-open-pr.py", required=True)
        cwd, issues = started(payload, overlap)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            rows = pool.map(lambda ref: held_row(overlap, cwd, ref), dict.fromkeys(issues))
            held = [row for row in rows if row]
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

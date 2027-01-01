#!/usr/bin/env python3
"""PreToolUse deny: open a PR for, or claim, an issue another open PR already closes.

On 2026-11-16 a session opened teaching-tools#28 with "Closes #13" while
teaching-tools#14 was open for the same issue with a clean review
(ai-config#5714). `warn-pr-create-without-dupe-check.py` had fired, and the
session read past it. The issue itself showed no linked PR: #14 was stacked on
another branch, and GitHub links a closing keyword only when the PR targets the
default branch.

So this reads the text of the repository's open PRs instead of GitHub's links.
It denies when one of them, on another branch, closes an issue that the new
PR's body also closes. A body that names the other PR passes: a stacked PR and
a replacement both do that, and it shows that the other PR was read.

It also denies a claim comment on such an issue, unless the claim names the PR.
On 2026-12-31 a session claimed ai-config#7928, and wrote and tested a fix, two
hours after another session had opened a PR for it (ai-config#7945). Only the
check above caught that, once the work was done. A claim is a comment whose first
line is only "Claimed" or "Claiming this", or opens with "Claimed" or "Claiming"
and says "working on this" or "working on it" in that sentence, or one that
`claim_text.is_claim_text` accepts.

Deliberate limits:
  - Only closing keywords outside code count, as `merge_blockers.closing_refs`
    reads them. "Part of #13" in either body closes nothing.
  - Only the 100 newest open PRs of the repository are read.
  - Not seen: a PR opened by a script, through curl or from a fork, a body that the
    call does not hold yet (`gh pr create --fill`, or a body file that the same
    command writes), the Copilot tool's problem statement, a second PR from the
    same branch into another base, and a closing line added to a PR later.
  - Of claims, these are not seen: one posted by a script, through curl, `glab` or
    inside `$(...)`, one whose body the call does not hold, and a `gh issue comment`
    that names no repository after a `cd`, an `export` or `GH_REPO=`.
  - Any trouble passes the call and prints the reason to stderr.

Writer rule: shared/workflow/pr-on-claim.md.
"""
import json
import os
import re
import shlex
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MESSAGES = os.path.join(ROOT, "hooks", "messages")
COMMENTS_PATH = re.compile(r"/?repos/([^/\s]+/[^/\s]+)/issues/(\d+)/comments")
ISSUE = re.compile(r"(?:https://github\.com/([^/\s]+/[^/\s]+)/issues/|#)?(\d+)")
VALUE_FLAGS = ("-b", "--body", "-F", "--body-file", "-R", "--repo")
# `simple_commands` turns the blank line of a quoted body into `;;`.
CLAIM = re.compile(
    r"\W*claim(?:ed|ing)(?:(?:\W+this)?\W*?(?:$|;;)|\b[^.!?\n]*\bworking on (?:this|it)\b)", re.IGNORECASE | re.MULTILINE)
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))


def closes(body, repo):
    """{(repo, number)} of the issues BODY closes."""
    from fences import strip_code
    from merge_blockers import closing_refs
    return {(name.lower(), number) for name, number in closing_refs(strip_code(body), repo)}


def names(body, repo, number):
    """Whether BODY names PR NUMBER of REPO, by number or by address, outside code."""
    from fences import strip_code
    return re.search(rf"(?:(?<![\w/])#|\b{re.escape(repo)}(?:#|/pull/)){number}(?!\d)",
                     strip_code(body), re.IGNORECASE) is not None


def rivals(pulls, repo, head, body, ours):
    """[(PR number, title, issues)] of the open PULLS that close one of OURS, a set of issues.

    The PR from branch HEAD and the PRs that BODY names are left out.
    """
    found = []
    for pull in pulls if ours else []:
        shared = ours & closes(pull.get("body") or "", repo)
        source = pull["head"]
        # A deleted fork leaves `repo` null.
        own = ((source.get("repo") or {}).get("full_name") or "").lower() == repo.lower()
        if shared and not (own and source["ref"] == head) and not names(body, repo, pull["number"]):
            found.append((pull["number"], pull["title"], sorted(shared)))
    return found


def claims_it(body):
    """Whether BODY, a comment, claims the issue it is posted on."""
    from claim_text import is_claim_text, own_words
    said = own_words(body)
    return CLAIM.match(said) is not None or is_claim_text(said)


def target(args, value):
    """(repo or None, number) of the issue a `gh` call with ARGS comments on, or None.

    VALUE reads a flag's value, as in `no-stale-body-file-post.py`.
    """
    for arg in args[1:] if args[:1] == ["api"] else []:
        path = COMMENTS_PATH.fullmatch(arg)
        if path:
            return path.group(1), int(path.group(2))
    if args[:2] != ["issue", "comment"]:
        return None
    repos = [value(args, i, ["--repo", "-R"]) for i in range(2, len(args))]
    repo = next((name.lstrip("=") for name in repos if name), None)
    for flag, arg in zip(args[1:], args[2:]):
        issue = ISSUE.fullmatch(arg)
        if issue and flag not in VALUE_FLAGS:
            return issue.group(1) or repo, int(issue.group(2))
    return None


def claims(payload, cwd, overlap):
    """Yield (repo, head, body, issues) for each claim comment that the call posts."""
    from shellcmd import simple_commands
    from sibling import load_sibling
    from tool_names import is_shell_tool, shell_command, standard_github_name
    tool, given = str(payload.get("tool_name") or ""), payload["tool_input"]
    if (standard_github_name(tool) or tool) == "mcp__github__add_issue_comment":
        if claims_it(given["body"]):
            repo = f"{given['owner']}/{given['repo']}"
            yield repo, None, given["body"], {(repo.lower(), int(given["issue_number"]))}
        return
    command = shell_command(given) if is_shell_tool(tool) else ""
    if "comment" not in command:
        return
    posts = load_sibling(__file__, "no-stale-body-file-post.py", required=True)
    bodies_of = load_sibling(__file__, "warn-github-math-macro.py", required=True).bodies_of
    elsewhere = False  # whether `gh` may read another repository than the folder's
    for argv in simple_commands(command) or []:
        env, words = posts._peel(argv)
        elsewhere = (elsewhere or words[:1] in (["cd"], ["pushd"], ["export"])
                     or any(name.startswith("GH_REPO=") for name in env))
        issue = (target(words[1:], posts._value)
                 if words and os.path.basename(words[0]) == "gh" else None)
        if not issue:
            continue
        one = {"tool_name": tool, "cwd": cwd, "tool_input": {"command": shlex.join(words)}}
        body = "\n".join(bodies_of(one) or [])
        repo, number = issue
        if not claims_it(body) or not repo and elsewhere:
            continue
        if not repo:
            origin = overlap.run(cwd, "git", "remote", "get-url", "origin").strip()
            repo = overlap.ORIGIN.search(origin).group(1)
        yield repo, None, body, {(repo.lower(), number)}


def refusal(overlap, cwd, repo, head, body, ours, message):
    """The text that refuses one call, or None when no other open PR closes an issue of OURS."""
    found = rivals(overlap.get(cwd, f"repos/{repo}/pulls?state=open&per_page=100"),
                   repo, head, body, ours) if ours else []
    if not found:
        return None
    rows = [f"- https://github.com/{repo}/pull/{number} closes "
            + ", ".join(f"{name}#{issue}" for name, issue in issues) + f": {title}"
            for number, title, issues in found]
    with open(os.path.join(MESSAGES, message), encoding="utf-8") as fh:
        return fh.read().strip().replace("{pulls}", "\n".join(rows))


def main() -> int:
    try:
        from sibling import load_sibling
        payload = json.load(sys.stdin)
        if not isinstance(payload.get("tool_input"), dict):
            return 0
        overlap = load_sibling(__file__, "warn-overlapping-open-pr.py", required=True)
        call = overlap.opened(payload)
        text = None
        if call:
            repo, _, head, body, cwd = call
            text = refusal(overlap, cwd, repo, head, body, closes(body, repo),
                           "no-second-pr-for-issue.md")
        cwd = str(payload.get("cwd") or os.getcwd())
        for claim in () if text else claims(payload, cwd, overlap):
            text = text or refusal(overlap, cwd, *claim, "no-second-pr-for-issue-claim.md")
        if not text:
            return 0
    except Exception as exc:
        print(f"no-second-pr-for-issue: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                      "permissionDecision": "deny",
                                      "permissionDecisionReason": text}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())

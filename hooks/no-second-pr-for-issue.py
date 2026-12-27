#!/usr/bin/env python3
"""PreToolUse deny: open a PR that closes an issue another open PR already closes.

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

Deliberate limits:
  - Only closing keywords outside code count, as `merge_blockers.closing_refs`
    reads them. "Part of #13" in either body closes nothing.
  - Only the 100 newest open PRs of the repository are read.
  - Not seen: a PR opened by a script, through curl or from a fork, a body that the
    call does not hold yet (`gh pr create --fill`, or a body file that the same
    command writes), the Copilot tool's problem statement, a second PR from the
    same branch into another base, and a closing line added to a PR later.
  - Any trouble passes the call and prints the reason to stderr.

Writer rule: shared/workflow/pr-on-claim.md.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MESSAGE = os.path.join(ROOT, "hooks", "messages", "no-second-pr-for-issue.md")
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


def rivals(pulls, repo, head, body):
    """[(PR number, title, issues)] of the open PULLS that close one of BODY's issues."""
    ours = closes(body, repo)
    found = []
    for pull in pulls if ours else []:
        shared = ours & closes(pull.get("body") or "", repo)
        source = pull["head"]
        # A deleted fork leaves `repo` null.
        own = ((source.get("repo") or {}).get("full_name") or "").lower() == repo.lower()
        if shared and not (own and source["ref"] == head) and not names(body, repo, pull["number"]):
            found.append((pull["number"], pull["title"], sorted(shared)))
    return found


def main() -> int:
    try:
        from sibling import load_sibling
        payload = json.load(sys.stdin)
        if not isinstance(payload.get("tool_input"), dict):
            return 0
        overlap = load_sibling(__file__, "warn-overlapping-open-pr.py", required=True)
        call = overlap.opened(payload)
        if not call:
            return 0
        repo, _, head, body, cwd = call
        if not closes(body, repo):
            return 0
        found = rivals(overlap.get(cwd, f"repos/{repo}/pulls?state=open&per_page=100"),
                       repo, head, body)
        if not found:
            return 0
        rows = [f"- https://github.com/{repo}/pull/{number} closes "
                + ", ".join(f"{name}#{issue}" for name, issue in issues) + f": {title}"
                for number, title, issues in found]
        with open(MESSAGE, encoding="utf-8") as fh:
            text = fh.read().strip().replace("{pulls}", "\n".join(rows))
    except Exception as exc:
        print(f"no-second-pr-for-issue: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                      "permissionDecision": "deny",
                                      "permissionDecisionReason": text}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())

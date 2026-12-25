#!/usr/bin/env python3
"""PreToolUse deny: merge a stacked PR out of order, or squash the base of a stack.

Rule: `shared/workflow/surface-merge-order.md` (ai-config#5793).
On 2026-11-17 lds#2777 was squash-merged while its base was the branch of the
open lds#2775, so its commits landed on that branch instead of `main`.
On 2026-11-19 lds#2856 was squash-merged while lds#2860 was stacked on it, and
a squash gives the base PR's commits new ids, so the dependent PR conflicts.

It denies `gh pr merge N`, `gh api -X PUT repos/O/R/pulls/N/merge` and
`mcp__github__merge_pull_request` when GitHub shows that either:

  1. the PR's base is not the default branch, and that base branch is the head
     of an open PR; or
  2. the merge squashes or rebases, and an open PR uses this PR's head branch
     as its base.

`ALLOW_STACK_MERGE=1` before a Bash merge overrides it; an MCP merge has no
override.

Deliberate limits:
  - It reads merges through block-merge-without-clean-checker.py, which refuses
    a merge it cannot tie to a PR, so this hook skips those.
  - A `gh pr merge` with no `-R` is read in the session's directory, not in
    one a `cd` in the same command moved to.
  - `gh pr merge` with no method flag, and a method held in a variable or an
    `--input` file, count as a merge commit.
  - A failed GitHub read denies nothing: the note says the order was not checked.
"""
import json
import os
import subprocess
import sys
from urllib.parse import quote

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from shellcmd import shell_c_expansions, simple_commands, strip_env  # noqa: E402
from sibling import load_sibling  # noqa: E402

OVERRIDE = "ALLOW_STACK_MERGE=1"
REWRITES = ("squash", "rebase")
MESSAGES = os.path.join(HERE, "messages")


def argv_method(argv):
    """The merge method that a `gh pr merge` or `gh api` ARGV names, or None."""
    for tok in argv:
        for method in REWRITES:
            if tok in (f"--{method}", f"--{method}=true", f"merge_method={method}"):
                return method
        # `-s` and `-r`, alone or in a cluster of gh's switches such as `-sd`.
        if argv[1:2] == ["pr"] and tok[:1] == "-" and tok[1:] and set(tok[1:]) <= set("sdr"):
            if "s" in tok:
                return "squash"
            if "r" in tok:
                return "rebase"
    return None


def merges(payload, checker):
    """[(number, repo or None, method or None)] for each merge this call makes."""
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
    if tool == checker.MCP_MERGE_TOOL:
        return [(num, repo, tool_input.get("merge_method"))
                for num, repo, _sha in checker.merge_targets(tool, tool_input) if num]
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return []
    found = []
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            env, rest = strip_env(argv)
            hit = checker._argv_merge(rest)
            if hit and isinstance(hit[0], int) and OVERRIDE not in env:
                found.append((hit[0], hit[1], argv_method(rest)))
    return found


def read(path, cwd):
    """The JSON at PATH on the GitHub API. Raises when it cannot be read."""
    out = subprocess.run(["gh", "api", path], cwd=cwd, capture_output=True,
                         encoding="utf-8", timeout=6)
    if out.returncode:
        raise RuntimeError(f"gh api {path}: {out.stderr.strip()[:200]}")
    return json.loads(out.stdout)


def problem(num, repo, method, cwd):
    """(message file, fields) when this merge breaks a stack, else None."""
    # gh fills `{owner}/{repo}` from the checkout when the command names no repo.
    root = f"repos/{repo or '{owner}/{repo}'}/pulls"
    pr = read(f"{root}/{num}", cwd)
    base, head = pr["base"], pr["head"]
    if base["ref"] != base["repo"]["default_branch"]:
        owner = base["repo"]["owner"]["login"]
        below = read(f"{root}?state=open&head={quote(owner)}:{quote(base['ref'])}", cwd)
        if below:
            return "no-out-of-order-stack-merge-base-open.md", {
                "num": num, "base": base["ref"], "other": below[0]["number"]}
    same_repo = (head.get("repo") or {}).get("full_name") == base["repo"]["full_name"]
    if method in REWRITES and same_repo:
        above = read(f"{root}?state=open&base={quote(head['ref'])}", cwd)
        if above:
            return "no-out-of-order-stack-merge-squash.md", {
                "num": num, "method": method, "head": head["ref"],
                "other": ", ".join(f"#{p['number']}" for p in above)}
    return None


def message(name, fields):
    """The text of hooks/messages/NAME with each `{field}` filled in."""
    with open(os.path.join(MESSAGES, name), encoding="utf-8") as handle:
        text = handle.read()
    for key, value in fields.items():
        text = text.replace("{" + key + "}", str(value))
    return text.strip()


def verdict(payload):
    """The PreToolUse fields to print for PAYLOAD, or None to say nothing."""
    checker = load_sibling(__file__, "block-merge-without-clean-checker.py", required=True)
    for num, repo, method in merges(payload, checker):
        try:
            found = problem(num, repo, method, payload.get("cwd"))
        except Exception as exc:  # an unread stack is unknown, not wrong
            return {"additionalContext":
                    f"no-out-of-order-stack-merge: the stack around PR {num} was not checked ({exc})."}
        if found:
            return {"permissionDecision": "deny",
                    "permissionDecisionReason": message(*found)}
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        out = verdict(payload) if isinstance(payload, dict) else None
    except Exception as exc:  # fail open: a broken hook must not stop every command
        print(f"no-out-of-order-stack-merge: not checked ({exc})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""PreToolUse deny: rerun a workflow run whose head is no longer the PR's head.

Rule: `shared/workflow/self-review-fallback.md` (ai-config#7030).
On 2026-12-22 an agent reran the OpenCode review of ai-config#6995 at a head
another session had just replaced. The review workflow keeps one run per PR,
so the old rerun cancelled the review of the current head, and its
`require-review` check went red.

It denies these calls when GitHub lists open PRs for the run and none of them
is still at the run's `head_sha`:

  - `gh api` on `repos/O/R/actions/runs/ID/rerun` or `.../rerun-failed-jobs`;
  - `gh api` on `repos/O/R/actions/jobs/ID/rerun`;
  - `gh run rerun ID` and `gh run rerun --job ID`;
  - `mcp__github__actions_run_trigger` with a `rerun_*` method.

`ALLOW_STALE_RERUN=1` right before the `gh` call overrides it, inside the quotes
of a `bash -c`; an MCP rerun has no override.

Deliberate limits:
  - Only `pull_request*` and `workflow_dispatch` runs are judged, and not
    `pull_request_target`, which runs on the base branch's commit.
  - GitHub lists no PR for a run from a fork, or once the PR is closed, so
    those reruns pass.
  - A run id or repository held in a shell variable cannot be read, so that
    rerun passes.
  - A `gh run rerun` with no `-R` is read in the session's directory, not in
    one a `cd` in the same command moved to, and an earlier `export GH_REPO=`
    is not read.
  - A failed GitHub read denies nothing: the note says the head was not checked.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from shellcmd import shell_c_expansions, simple_commands  # noqa: E402
from sibling import load_sibling  # noqa: E402

OVERRIDE = "ALLOW_STALE_RERUN=1"
MCP_TOOL = "mcp__github__actions_run_trigger"
MESSAGE = os.path.join(HERE, "messages", "no-stale-head-rerun.md")
API_PATH = re.compile(
    r"(?:https://api\.github\.com)?/?repos/([^/\s$`]+/[^/\s$`]+)/actions/(run|job)s/(\d+)/rerun(?:-failed-jobs)?/?\Z")


def gh_words(args):
    """(positional words, repo or None, job or None) of a `gh run rerun` call.

    gh takes `-R` before or after the subcommand, and a cluster of short
    switches may end in one that takes a value (`-dR o/r`).
    """
    words, repo, job = [], None, None
    rest = iter(args)
    for word in rest:
        name, eq, value = word.partition("=")
        short = re.match(r"-d?([Rj])=?(.*)\Z", word)
        if short:
            name, value, eq = short.group(1), short.group(2), short.group(2)
        elif name not in ("--repo", "--job"):
            words += [] if word.startswith("-") else [word]
            continue
        value = value if eq else next(rest, "")
        if name in ("R", "--repo"):
            repo = value
        else:
            job = value
    return words, repo, job


def gh_reruns(args, repo):
    """[(repo or None, "run" or "job", id)] for the arguments after `gh`."""
    if args[:1] == ["api"]:
        return [m.groups() for m in map(API_PATH.match, args[1:]) if m]
    words, named, job = gh_words(args)
    if words[:2] != ["run", "rerun"]:
        return []
    kind, number = ("job", job) if job else ("run", (words[2:3] or [""])[0])
    repo = named or repo
    # A run's web address is not read, since gh itself takes only a number here.
    # `-R` and GH_REPO also take HOST/OWNER/REPO.
    return [("/".join(repo.split("/")[-2:]) if repo else None, kind, number)] if number.isdigit() else []


def reruns(payload):
    """[(repo or None, "run" or "job", id)] for each rerun this call makes."""
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return []
    if tool == MCP_TOOL:
        run = str(tool_input.get("run_id") or "")
        if not str(tool_input.get("method")).startswith("rerun") or not run.isdigit():
            return []
        return [(f"{tool_input.get('owner')}/{tool_input.get('repo')}", "run", run)]
    command = tool_input.get("command")
    if tool != "Bash" or not isinstance(command, str) or "rerun" not in command:
        return []
    update = load_sibling(__file__, "no-update-branch-on-clean-pr.py", required=True)
    found = []
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            args = update.gh_args(argv)
            prefix = argv[:len(argv) - len(args)] if args else []
            if args and OVERRIDE not in prefix:
                found += gh_reruns(args, update.gh_repo(prefix))
    return found


def read(path, cwd):
    """The JSON at PATH on the GitHub API. Raises when it cannot be read."""
    out = subprocess.run(["gh", "api", path], cwd=cwd, capture_output=True,
                         encoding="utf-8", errors="replace", timeout=8)
    if out.returncode:
        raise RuntimeError(f"gh api {path}: {out.stderr.strip()[:200]}")
    return json.loads(out.stdout)


def stale(repo, kind, number, cwd):
    """The message fields when the run's head is outdated, else None."""
    # gh fills `{owner}/{repo}` from the checkout when the command names no repo.
    root = f"repos/{repo or '{owner}/{repo}'}/actions"
    if kind == "job":
        number = read(f"{root}/jobs/{number}", cwd)["run_id"]
    run = read(f"{root}/runs/{number}", cwd)
    event = run["event"]
    if event == "pull_request_target" or not (
            event.startswith("pull_request") or event == "workflow_dispatch"):
        return None
    # Each entry's head is the PR's head now, not the one the run started on
    # (checked on six older heads of lds#4350, 2026-12-27).
    prs = run.get("pull_requests") or []
    if not prs or any(pr["head"]["sha"] == run["head_sha"] for pr in prs):
        return None
    return {"run": number, "old": run["head_sha"][:8],
            "prs": ", ".join(f"#{pr['number']} (now at {pr['head']['sha'][:8]})" for pr in prs)}


def verdict(payload):
    """The PreToolUse fields to print for PAYLOAD, or None to say nothing."""
    unread = None
    for repo, kind, number in reruns(payload):
        try:
            fields = stale(repo, kind, number, payload.get("cwd"))
        except Exception as exc:  # an unread run is unknown, not outdated
            unread = {"additionalContext":
                      f"no-stale-head-rerun: the head of {kind} {number} was not checked ({exc})."}
            continue
        if fields:
            with open(MESSAGE, encoding="utf-8") as handle:
                text = handle.read()
            for key, value in fields.items():
                text = text.replace("{" + key + "}", str(value))
            return {"permissionDecision": "deny", "permissionDecisionReason": text.strip()}
    return unread


def main():
    try:
        payload = json.load(sys.stdin)
        out = verdict(payload) if isinstance(payload, dict) else None
    except Exception as exc:  # fail open: a broken hook must not stop every command
        print(f"no-stale-head-rerun: not checked ({exc})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

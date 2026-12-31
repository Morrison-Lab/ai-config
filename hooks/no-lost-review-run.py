#!/usr/bin/env python3
"""PreToolUse deny: request a second review of a head, or cancel its last review.

Rule: `shared/workflow/self-review-fallback.md` (ai-config#5699).
On 2026-11-15 an agent pushed to dlg#28, which started a review, then also
dispatched the review workflow. The dispatched run cancelled the first one, and
the agent then cancelled the dispatched run as the duplicate. The PR was left
with no review, and the agent reported one as running.

The review workflows are the files named `REVIEWER-review.yml` or
`REVIEWER-code-review.yml` (or `.yaml`) for the reviewers in REVIEW_NAME, so
`preview.yml` and `dependency-review.yml` are not among them. The hook denies:

  - a dispatch of one for a PR while a `pull_request` run of that workflow at
    the PR's current head is unfinished;
  - a cancel of an unfinished run of one, when the run is at the current head
    of an open PR, or was itself dispatched (GitHub's run record does not say
    which PR a dispatched run reviews).

It reads `gh workflow run FILE`, `gh run cancel ID`, `gh api` on
`.../actions/workflows/FILE/dispatches` and `.../actions/runs/ID/[force-]cancel`,
and `mcp__github__actions_run_trigger`.

`ALLOW_REVIEW_RUN_CHANGE=1` right before the `gh` call overrides it, inside the
quotes of a `bash -c`; an MCP call has no override.

Deliberate limits:
  - A workflow named by its title or number, a PR number in a variable, on
    standard input or in a file, and a run id in a variable are not read, so
    those calls pass.
  - An unfinished dispatched run does not block another dispatch, since nothing
    ties it to a PR.
  - A `/review` comment also starts a review, and is not judged.
  - A `pull_request` run from a fork, or whose PR is closed, may be cancelled.
  - A cancel made by a script, such as `scripts/cancel-superseded.py`, is not
    seen.
  - A command with no `-R` is read in the session's directory, not in one a
    `cd` in the same command moved to, and an earlier `export GH_REPO=` is not
    read.
  - A failed GitHub read denies nothing: the note says what was not checked.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from shellcmd import shell_c_expansions, simple_commands  # noqa: E402
from sibling import load_sibling  # noqa: E402

RERUN = load_sibling(__file__, "no-stale-head-rerun.py", required=True)
UPDATE = load_sibling(__file__, "no-update-branch-on-clean-pr.py", required=True)

OVERRIDE = "ALLOW_REVIEW_RUN_CHANGE=1"
REVIEW_NAME = r"((?:claude|opencode|antigravity|jules)-(?:code-)?review\.ya?ml)"
REVIEW_FILE = re.compile(r"(?:\.github/workflows/)?" + REVIEW_NAME + r"\Z")
API_ROOT = r"(?:https://api\.github\.com)?/?repos/([^/\s$`]+/[^/\s$`]+)/actions/"
API_DISPATCH = re.compile(API_ROOT + r"workflows/" + REVIEW_NAME + r"/dispatches/?\Z")
API_CANCEL = re.compile(API_ROOT + r"runs/(\d+)/(?:force-)?cancel/?\Z")
PR_FIELD = re.compile(r"(?:-[fF]=?|--(?:raw-)?field=)?(?:inputs\[)?pr[_-]number\]?=(\d+)\Z")


def first(pattern, words):
    """The first match of PATTERN at the start of one of WORDS, or None."""
    return next(filter(None, map(pattern.match, words)), None)


def gh_change(args, repo):
    """("dispatch", repo, file, PR), ("cancel", repo, run id), or None."""
    pr = first(PR_FIELD, args)
    if args[:1] == ["api"]:
        dispatch, cancel = first(API_DISPATCH, args), first(API_CANCEL, args)
        if dispatch and pr:
            return ("dispatch", *dispatch.groups(), pr.group(1))
        return ("cancel", *cancel.groups()) if cancel else None
    words, named, _ = RERUN.gh_words(args)
    # `-R` and GH_REPO also take HOST/OWNER/REPO.
    repo = "/".join((named or repo or "").split("/")[-2:]) or None
    if words[:2] == ["workflow", "run"]:
        workflow = first(REVIEW_FILE, words[2:])
        return ("dispatch", repo, workflow.group(1), pr.group(1)) if workflow and pr else None
    if words[:2] == ["run", "cancel"] and words[2:] and words[2].isdigit():
        return ("cancel", repo, words[2])
    return None


def mcp_change(tool_input):
    """The same tuple for an `actions_run_trigger` call."""
    repo, method = f"{tool_input.get('owner')}/{tool_input.get('repo')}", tool_input.get("method")
    if method == "cancel_workflow_run" and str(tool_input.get("run_id")).isdigit():
        return ("cancel", repo, str(tool_input["run_id"]))
    inputs = tool_input.get("inputs")
    if method != "run_workflow" or not isinstance(inputs, dict):
        return None
    workflow = REVIEW_FILE.match(str(tool_input.get("workflow_id")))
    pr = str(inputs.get("pr_number") or inputs.get("pr-number"))
    return ("dispatch", repo, workflow.group(1), pr) if workflow and pr.isdigit() else None


def changes(payload):
    """The tuple of each review dispatch or run cancel this call makes."""
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return []
    if tool == RERUN.MCP_TOOL:
        return [change for change in [mcp_change(tool_input)] if change]
    command = tool_input.get("command")
    if tool != "Bash" or not isinstance(command, str) or not re.search(r"review\.ya?ml|cancel", command):
        return []
    found = []
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            args = UPDATE.gh_args(argv)
            prefix = argv[:len(argv) - len(args)] if args else []
            change = gh_change(args, UPDATE.gh_repo(prefix)) if args and OVERRIDE not in prefix else None
            found += [change] if change else []
    return found


def is_open_at(root, number, sha, cwd):
    """Whether pull request NUMBER is open with SHA as its head now.

    A run's own `pull_requests` list still names a PR after it merges.
    """
    pull = RERUN.read(f"{root}/pulls/{number}", cwd)
    return pull["state"] == "open" and pull["head"]["sha"] == sha


def problem(change, cwd):
    """Why CHANGE would lose or duplicate a review, or None."""
    kind, repo, *rest = change
    # gh fills `{owner}/{repo}` from the checkout when the command names no repo.
    root = f"repos/{repo or '{owner}/{repo}'}"
    if kind == "dispatch":
        workflow, pr = rest
        head = RERUN.read(f"{root}/pulls/{pr}", cwd)["head"]["sha"]
        runs = RERUN.read(f"{root}/actions/workflows/{workflow}/runs?head_sha={head}&per_page=50", cwd)
        active = [run["id"] for run in runs["workflow_runs"]
                  if run["event"] == "pull_request" and run["status"] != "completed"]
        return active and (
            f"Run {active[0]} of {workflow} is already reviewing #{pr} at its current head {head[:8]}. "
            "A second review of the same head repeats that work, and can cancel the run in progress. "
            "Wait for that run's verdict instead.")
    run = RERUN.read(f"{root}/actions/runs/{rest[0]}", cwd)
    # GitHub gives the path as `.github/workflows/FILE`, or with `@ref` after it.
    if run["status"] == "completed" or not REVIEW_FILE.match(run["path"].split("@")[0]):
        return None
    if run["event"] == "workflow_dispatch":
        return (f"Run {rest[0]} is an unfinished review that was started by hand. "
                "Starting it may have cancelled the earlier review of the same PR, so it can be the only one left. "
                "Find the PR it reviews, and leave it running unless another review of that PR's current head is unfinished.")
    prs = [pr["number"] for pr in run.get("pull_requests") or []
           if is_open_at(root, pr["number"], run["head_sha"], cwd)]
    return prs and (
        f"Run {rest[0]} is reviewing #{prs[0]} at its current head {run['head_sha'][:8]}. "
        "Cancelling it can leave that head with no review. Leave it running.")


def verdict(payload):
    """The PreToolUse fields to print for PAYLOAD, or None to say nothing."""
    unread = None
    for change in changes(payload):
        try:
            reason = problem(change, payload.get("cwd"))
        except Exception as exc:  # an unread run is unknown, not a problem
            unread = {"additionalContext": f"no-lost-review-run: {' '.join(map(str, change))} was not checked ({exc})."}
            continue
        if reason:
            return {"permissionDecision": "deny", "permissionDecisionReason":
                    f"{reason}\n\nIf you have checked the runs and still want this call, "
                    f"put `{OVERRIDE}` right before `gh`; an MCP call has no override.\n"
                    "Rule: shared/workflow/self-review-fallback.md (ai-config#5699)."}
    return unread


def main():
    try:
        payload = json.load(sys.stdin)
        out = verdict(payload) if isinstance(payload, dict) else None
    except Exception as exc:  # fail open: a broken hook must not stop every command
        print(f"no-lost-review-run: not checked ({exc})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

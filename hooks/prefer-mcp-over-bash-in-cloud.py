#!/usr/bin/env python3
"""PreToolUse (Bash): in a cloud session, use the GitHub MCP tool, not `gh`.

ai-config#5613 (Ezra, 2026-11-13): a cloud Bash call can prompt for approval,
and an MCP call does not. Only when CLAUDE_CODE_REMOTE=true, DENIES at a
command position (also inside `bash -c`): a `gh pr|issue|run|workflow|release`
subcommand in `MCP_SUBCOMMANDS`. git, `gh api`, `gh auth|search|secret|label`,
`curl`/`wget` and quoted mentions pass. A deny, not a warning, since a warning
gets read past (ai-config#4741). With no MCP tool for the job, prefix the
command with the assignment `ALLOW_BASH_OVER_MCP=1` and say why. Fails open;
silent locally.

`gh api` and `curl` to api.github.com pass since 2026-11-30, when the built-in
GitHub MCP server was retired for the organization: the session instructions
then name `gh api` (REST) as the only route to GitHub, so the matching MCP tool
no longer exists to be preferred (Ezra, 2026-11-30: "daytb" on the question of
passing `gh api`). The porcelain subcommands stay denied, since the harness
refuses them too, and the denial now points at `gh api`.

Since ai-config#6265, scripts/install-github-mcp.sh registers GitHub's official
github-mcp-server at user scope as `github`, so a container built from
references/cloud-setup/cloud-setup.sh has `mcp__github__*` tools again, served
by a local binary through the agent proxy. The denial names both routes.
"""
import json
import os
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from shellcmd import simple_commands, strip_env
except ImportError as exc:
    print(f"prefer-mcp-over-bash-in-cloud: cannot load scripts/lib/shellcmd.py ({exc}); "
          "not gating", file=sys.stderr)
    simple_commands = strip_env = None

OVERRIDE = "ALLOW_BASH_OVER_MCP=1"

# gh subcommand -> the MCP tools that do its job.
GH_MCP = {
    "pr": "mcp__github__pull_request_read / create_pull_request / update_pull_request / "
          "merge_pull_request / add_issue_comment",
    "issue": "mcp__github__issue_read / issue_write / list_issues / add_issue_comment",
    "run": "mcp__github__actions_list / actions_get / get_job_logs / actions_run_trigger",
    "workflow": "mcp__github__actions_list / actions_run_trigger",
    "release": "mcp__github__list_releases / get_latest_release / get_release_by_tag",
}
# The subcommands those tools cover; any other (`pr checkout`, `run watch`,
# `release create`) passes.
MCP_SUBCOMMANDS = {
    "pr": {"view", "list", "create", "edit", "merge", "comment", "review", "diff", "checks",
           "close", "reopen", "ready", "status", "update-branch"},
    "issue": {"view", "list", "create", "edit", "comment", "close", "reopen", "status"},
    "run": {"view", "list", "rerun", "cancel"},
    "workflow": {"run", "list", "view"},
    "release": {"view", "list"},
}
# gh's global flags that take a value and may precede the subcommand.
GH_VALUE_FLAGS = {"-R", "--repo", "--hostname"}
SHELLS = {"bash", "sh", "zsh", "dash"}


def _gh_hit(rest):
    """The MCP replacement for a `gh` argv (program first), or None."""
    args = rest[1:]
    while args and args[0].startswith("-"):
        flag = args[0]
        if flag in GH_VALUE_FLAGS:
            args = args[2:]
        elif flag.startswith(("--repo=", "--hostname=")) or (flag.startswith("-R") and len(flag) > 2):
            args = args[1:]
        else:
            break
    if not args or args[0] not in GH_MCP:
        return None
    sub = args[0]
    verb = args[1] if len(args) > 1 else ""
    if verb not in MCP_SUBCOMMANDS[sub]:
        return None
    return f"gh {sub}", GH_MCP[sub]


def offending(command):
    """`(what, mcp_tools)` for the first Bash use an MCP tool covers, or None."""
    for argv in simple_commands(command) or []:
        env, rest = strip_env(argv)
        if not rest or OVERRIDE in env:
            continue
        prog = os.path.basename(rest[0])
        hit = None
        if prog in SHELLS and "-c" in rest[1:-1]:
            hit = offending(rest[rest.index("-c", 1) + 1])
        elif prog == "gh":
            hit = _gh_hit(rest)
        if hit:
            return hit
    return None


def main() -> int:
    if os.environ.get("CLAUDE_CODE_REMOTE", "").lower() != "true" or simple_commands is None:
        return 0
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(payload, dict):
        return 0
    inp = payload.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    if not isinstance(command, str):
        return 0
    try:
        hit = offending(command)
    except Exception as exc:
        print(f"prefer-mcp-over-bash-in-cloud: {type(exc).__name__}: {exc}; not gating",
              file=sys.stderr)
        return 0
    if not hit:
        return 0
    what, tools = hit
    reason = (
        f"[hook: prefer-mcp-over-bash-in-cloud] This is a cloud session, and `{what}` has an MCP "
        f"equivalent: {tools}. Use the MCP tool instead; it needs no approval prompt "
        "(Ezra, 2026-11-13: cloud sessions use MCP tools rather than Bash wherever possible). "
        "tool-mappings.md maps each gh command. The mcp__github__ tools come from the "
        "official github-mcp-server, registered by scripts/install-github-mcp.sh "
        "(ai-config#6265); if this session has none, use `gh api` (REST) instead. "
        f"Only if neither can do this, prefix `{OVERRIDE}` and say why."
    )
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

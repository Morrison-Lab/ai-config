"""Recognize a tool call that opens a pull request.

Shared by hooks/no-resolve-with-open-pr.py and
hooks/no-open-work-in-resolved-thread.py. Cloud sessions cannot run
`gh pr create` (GraphQL is refused there), so they open PRs with
`gh api repos/<owner>/<repo>/pulls -f title=... -f head=...`; a detector that
knows only `gh pr create` and the MCP tool misses every PR a cloud thread
opens (ai-config#6256 and #6260, 2026-12-01, carried no attribution block
either, so only this detector could have tied them to their thread).
"""
import re

CREATE_PR_TOOL = re.compile(r"^mcp__github__create_pull_request(?:_with_copilot)?$")
CMD_START = r"(?:^|[;&|\n(`]|\$\()\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"
GH_PR_CREATE = re.compile(CMD_START + r"gh\s+pr\s+create\b")
GH_API = re.compile(CMD_START + r"gh\s+api\b([^;&|\n]*)")
PULLS_PATH = re.compile(r"""(?:^|[\s'"/])repos/[^/\s'"]+/[^/\s'"]+/pulls(?=$|[\s'"?])""")
METHOD = re.compile(r"""(?:^|\s)(?:-X\s*|--method[=\s]\s*)['"]?([A-Za-z]+)""")
FIELD_FLAG = re.compile(r"(?:^|\s)(?:-[fF]|--field|--raw-field|--input)(?=[\s=])")


def command_creates_pr(command):
    """True when a shell command opens a PR with gh."""
    command = str(command or "")
    if GH_PR_CREATE.search(command):
        return True
    for m in GH_API.finditer(command):
        rest = m.group(1)
        if not PULLS_PATH.search(rest):
            continue
        method = METHOD.search(rest)
        # gh api sends POST when it has fields and no explicit method.
        if (method.group(1).upper() == "POST") if method else bool(FIELD_FLAG.search(rest)):
            return True
    return False


def creates_pr(tool, args):
    """True when the tool call (name, input dict) opens a PR."""
    if CREATE_PR_TOOL.match(str(tool or "")):
        return True
    if tool == "Bash" and isinstance(args, dict):
        return command_creates_pr(args.get("command"))
    return False

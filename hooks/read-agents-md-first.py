#!/usr/bin/env python3
"""PreToolUse DENY, once per session: the first call came before AGENTS.md was read.

`inject-core-rules.py` tells every session to read AGENTS.md in full before it
acts, and nothing checked that it did. On 2026-11-17 a session skipped the read
and then broke a rule about shell scripts (ai-config#5811).

The hook looks at the first tool call of a session only:

  - a full read of the AGENTS.md of an ai-config plugin or checkout passes: the
    Read tool with no offset or limit, or a Bash command that is only
    `cat <path>`;
  - any other call is refused one time, with the path to read.

Every later call passes, read or not, so the hook costs at most one call and
cannot lock a session out. The project coordinator, an AI agent, chose this
form over refusing until the file is read, while Ezra was away (2026-12-31).

Known limits:

  - calls sent side by side with the first one pass;
  - a session that was already running when this hook arrived, or that moved to
    a new container, is refused once more.

Silent for a subagent, whose brief carries what it needs, and wherever
`inject-core-rules.py` is silent: no AGENTS.md on disk, or an ai-config checkout
under Cursor, which reads the file itself.

The marker lives under `AI_CONFIG_RULES_READ_STATE`, else
`~/.cache/ai-config/rules-read/`. When it cannot be written, the call passes.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

CAT_RX = re.compile(r"""
    \s* cat \s+                             # the command
    (?P<quote> ["']? )                      # an opening quote mark, if any
    (?P<path> [^"'\s;&|<>$`]+ )             # one path, and no second command
    (?P=quote) \s*                          # the same quote mark
""", re.VERBOSE)

REASON = (
    "[hook: read-agents-md-first] This session has not read the lab's shared rules yet. "
    "Read `{agents}` in full now, with the Read tool and no offset or limit. "
    "Then make this call again, if the rules allow it. "
    "This refusal comes once per session (ai-config#5811). "
    "Rule: shared/workflow/read-canonical-doc-before-starting.md."
)


def rules_file(payload, inject):
    """The AGENTS.md that the session was told to read, or None where there is none."""
    checkout = inject.ai_config_root(inject.project_dir(payload).resolve())
    if checkout and os.environ.get("CURSOR_PROJECT_DIR"):
        return None
    root = checkout or inject.plugin_root()
    agents = root / "AGENTS.md"
    return agents if (root / ".claude-plugin").is_dir() and agents.is_file() else None


def path_read(payload):
    """The file that the call reads whole, or None."""
    given = payload.get("tool_input")
    if not isinstance(given, dict):
        return None
    if payload.get("tool_name") == "Read":
        partial = given.get("offset") not in (None, 0, 1) or given.get("limit") is not None
        return None if partial else given.get("file_path")
    if payload.get("tool_name") == "Bash":
        match = CAT_RX.fullmatch(str(given.get("command") or ""))
        return match.group("path") if match else None
    return None


def reads_rules(payload):
    """Whether the call reads the AGENTS.md of any ai-config copy, which may differ from ours."""
    path = path_read(payload)
    if not path:
        return False
    target = Path(str(payload.get("cwd") or ".")) / os.path.expanduser(str(path))
    return target.name == "AGENTS.md" and (target.parent / ".claude-plugin").is_dir()


def first_call(session):
    """Whether this is the session's first call; writes the marker that says so."""
    base = os.environ.get("AI_CONFIG_RULES_READ_STATE")
    root = Path(base) if base else Path.home() / ".cache" / "ai-config" / "rules-read"
    # A hash, so no session id (absolute, or holding "..") can name a path outside root.
    marker = root / hashlib.sha256(session.encode("utf-8")).hexdigest()[:32]
    if marker.exists():
        return False
    try:
        root.mkdir(parents=True, exist_ok=True)
        marker.touch(exist_ok=False)
    except FileExistsError:
        return False
    except OSError as exc:
        print(f"read-agents-md-first: no marker ({exc}); letting the call through", file=sys.stderr)
        return False
    return True


def denial(payload):
    session = str(payload.get("session_id") or "")
    if not session or payload.get("agent_id") or not first_call(session) or reads_rules(payload):
        return None
    from sibling import load_sibling

    inject = load_sibling(__file__, "inject-core-rules.py", required=True)
    agents = rules_file(payload, inject)
    return REASON.format(agents=agents) if agents else None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        reason = denial(payload)
    except Exception as exc:  # a broken install must not cost a session its first call
        print(f"read-agents-md-first: {exc}; letting the call through", file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

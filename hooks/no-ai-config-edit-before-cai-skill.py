#!/usr/bin/env python3
"""PreToolUse deny: after a `cai:` message, run the config-ai skill before changing ai-config.

On 2026-11-10 a session answered a `cai:` message by filing an issue and a PR
without the skill. Its reuse check (Step 2) would have found the rule already in
`memories/preferences.md`, so the PR added a duplicate. Ezra: "do you not
remember the 'cai' skill?" (ai-config#5219).

DENIES a Write, Edit or MultiEdit of a file in an ai-config checkout, and a
`git commit` there, when a user message has a line starting `cai:` (or `ca:`)
and nothing after the latest such message loaded the skill. What counts as
loading it: a Skill call to `config-ai`, `cai` or `ca`, under a plugin prefix or
not; a Read of that skill's SKILL.md, for a session where the skill is not
registered; and the user typing `/cai`.

`no-cai-reply-without-routing.py` makes the reply say where the rule goes. This
hook covers the work itself. A `cai:` that is quoted, fenced or in a code span
does not count, by the same helper that hook uses.

Not covered: a file written through a GitHub API tool, and a change a shell
command makes, until it is committed.
ALLOW_EDIT_BEFORE_CAI_SKILL=1 overrides. Fails open on parse trouble or a
missing helper.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

OVERRIDE = "ALLOW_EDIT_BEFORE_CAI_SKILL"
FILE_TOOLS = frozenset({"Write", "Edit", "MultiEdit"})
SKILL_NAME = re.compile(r"(?:^|:)(?:config-ai|cai|ca)$")
SKILL_FILE = re.compile(r"(?:^|/)skills/(?:config-ai|cai|ca)/SKILL\.md$")
SLASH = re.compile(r"<command-name>/(?:[\w-]+:)?(?:config-ai|cai|ca)</command-name>")
# The only lines worth parsing: parsing a whole long transcript on each edit is slow.
WORTH_PARSING = re.compile(r"cai?\s*:|config-ai|/cai?\b|\"cai?\"", re.I)

REASON = (
    "[hook: no-ai-config-edit-before-cai-skill] The user sent a `cai:` message, and this session "
    "has not run the config-ai skill since. Run it before changing ai-config (Skill tool, "
    "`config-ai`; or Read skills/config-ai/SKILL.md if it is not registered). Its Step 2 looks "
    "for an existing rule to extend, which is the step a duplicate rule skips (ai-config#5219). "
    "Then make this change."
)


def _load(name):
    from sibling import load_sibling
    return load_sibling(__file__, name, required=True)


def loads_skill(block):
    """True for a tool call that puts the config-ai skill in context."""
    if not isinstance(block, dict) or block.get("type") != "tool_use":
        return False
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    if block.get("name") == "Skill":
        return bool(SKILL_NAME.search(str(inp.get("skill") or "")))
    return (block.get("name") == "Read"
            and bool(SKILL_FILE.search(str(inp.get("file_path") or "").replace("\\", "/"))))


def skill_owed(path):
    """True when the latest `cai:` message has no config-ai skill load after it."""
    routing = _load("no-cai-reply-without-routing.py")
    human_text = _load("no-user-correction-without-mechanism.py").human_text
    typed_text = _load("remind-encode-user-correction.py").typed_text
    owed = False
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            if not WORTH_PARSING.search(line):
                continue
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if not isinstance(m, dict) or m.get("isSidechain"):
                continue
            role = m.get("type") or m.get("role")
            if role == "user":
                text = human_text(m) or ""
                if SLASH.search(text):
                    owed = False
                elif routing.CAI.search(typed_text(text)):
                    owed = True
            elif role == "assistant" and owed:
                blocks = (m.get("message") or {}).get("content")
                owed = not any(map(loads_skill, blocks if isinstance(blocks, list) else []))
    return owed


def changes_ai_config(payload):
    """True when the call writes a file in an ai-config checkout or commits in one."""
    in_ai_config = _load("no-standing-rule-outside-ai-config.py").in_ai_config
    inp = payload.get("tool_input") or {}
    if payload.get("tool_name") in FILE_TOOLS:
        path = str(inp.get("file_path") or "")
        return os.path.isabs(path) and in_ai_config(path)
    command = str(inp.get("command") or "")
    if payload.get("tool_name") != "Bash" or "commit" not in command:
        return False
    from shellcmd import commands_with_dir, env_value, git_subcommand, git_target, payload_dir, strip_env
    for argv, cwd in commands_with_dir(command, payload_dir(payload)) or []:
        found = git_subcommand(argv)
        if not found or found[0] != "commit" or env_value(found[2], OVERRIDE):
            continue
        folder = git_target(strip_env(argv)[1], cwd)[1]
        if folder and in_ai_config(os.path.join(folder, "commit")):
            return True
    return False


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path") or ""
        denied = (not os.environ.get(OVERRIDE) and os.path.isfile(path)
                  and changes_ai_config(payload) and skill_owed(path))
    except Exception:
        return 0
    if denied:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

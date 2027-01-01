#!/usr/bin/env python3
"""Hermetic tests for the Codex hook dispatcher."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# As when a Claude Code session starts Codex: the adapter must not pass this on (ai-config#5811).
os.environ["CLAUDE_CODE_ENTRYPOINT"] = "cli"
# The hooks this starts must not write to this account's own records (ai-config#5307).
RECORDS = tempfile.TemporaryDirectory()
os.environ.update(AI_CONFIG_LEDGER_DIR=RECORDS.name, AI_CONFIG_HOOK_LOG=f"{RECORDS.name}/hook-log.jsonl")
ADAPTER = ROOT / "plugins/ai-config/codex-hook-adapter.py"
spec = importlib.util.spec_from_file_location("codex_hook_adapter", ADAPTER)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def run(event: str, payload: dict, env: dict | None = None) -> dict:
    result = subprocess.run(
        [sys.executable, str(ADAPTER), "--event", event],
        input=json.dumps(payload),
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        cwd=ROOT,
        env=os.environ | (env or {}),
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


assert mod.matcher_hits("Bash", "Bash")
assert mod.matcher_hits("Edit|Write|NotebookEdit", "apply_patch")
assert mod.matcher_hits("mcp__github__.*", "mcp__github__pr_comment")
assert not mod.matcher_hits("Bash", "apply_patch")

plugin_manifest = json.loads((ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
assert plugin_manifest["skills"] == "codex-skills"
plugin_hooks = json.loads((ROOT / "plugins/ai-config/codex-hooks.json").read_text(encoding="utf-8"))
assert "${PLUGIN_ROOT}" in json.dumps(plugin_hooks)
assert plugin_manifest["hooks"] == "./plugins/ai-config/codex-hooks.json"
for stop_group in plugin_hooks["hooks"]["Stop"]:
    for stop_hook in stop_group["hooks"]:
        assert "additionalContextLimit" not in stop_hook

failed = mod.run_entry({"command": "exit 2", "timeout": 1}, {})
assert failed and failed["decision"] == "block"
nonblocking_failure = mod.run_entry({"command": "exit 1", "timeout": 1}, {})
assert nonblocking_failure and "systemMessage" in nonblocking_failure
malformed = mod.run_entry({"command": "printf invalid-json", "timeout": 1}, {})
assert malformed and "systemMessage" in malformed

original_manifest = mod.MANIFEST
mod.MANIFEST = ROOT / "does-not-exist-hooks.json"
assert mod.dispatch("PreToolUse", {"tool_name": "Bash"})["decision"] == "block"
with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json", delete=False) as invalid_catalog:
    invalid_catalog.write(json.dumps({"hooks": [{"hooks": [{"command": "", "timeout": 0}]}]}))
    invalid_catalog_path = invalid_catalog.name
mod.MANIFEST = Path(invalid_catalog_path)
assert mod.dispatch("PreToolUse", {"tool_name": "Bash"})["decision"] == "block"
mod.MANIFEST = original_manifest
os.unlink(invalid_catalog_path)

pretool = run("PreToolUse", {
    "session_id": f"test-{os.getpid()}",
    "cwd": str(ROOT),
    "tool_name": "Bash",
    "tool_input": {"command": "echo harmless"},
    "call_id": "harmless",
})
assert isinstance(pretool, dict)
assert "permissionDecision" not in pretool.get("hookSpecificOutput", {})

blocked = run("PreToolUse", {
    "session_id": f"test-{os.getpid()}",
    "cwd": str(ROOT),
    "tool_name": "Bash",
    "tool_input": {"command": "gh pr merge 123"},
    "call_id": "merge",
})
assert blocked["hookSpecificOutput"]["permissionDecision"] == "deny"

# A prompt starts the monitor of open PRs, which would go on polling GitHub after
# this test (ai-config#7829). A state file that names a live process stops that.
with tempfile.TemporaryDirectory() as prompt_tmp:
    monitor_state = Path(prompt_tmp, "claude-pr-monitors", "all-open-prs.json")
    monitor_state.parent.mkdir()
    monitor_state.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    prompt = run("UserPromptSubmit", {
        "session_id": "test",
        "cwd": str(ROOT),
        "prompt": "hello",
        "turn_id": "prompt",
    }, env={name: prompt_tmp for name in ("TMPDIR", "TEMP", "TMP")})
    assert json.loads(monitor_state.read_text(encoding="utf-8"))["pid"] == os.getpid(), \
        "the prompt hooks started a monitor of open PRs"
assert isinstance(prompt, dict)
assert "hookSpecificOutput" in prompt
prompt_context = prompt["hookSpecificOutput"].get("additionalContext", "")
# A machine that can read no Pacific time gets the hook's UTC line instead.
assert re.search(r"Current time -- (local|UTC): ", prompt_context), prompt_context
assert "invalid JSON" not in prompt_context

plain_prompt = mod.run_entry({"command": "printf 'plain-text context'", "timeout": 1},
                             {"hook_event_name": "UserPromptSubmit"})
assert plain_prompt == {"additionalContext": "plain-text context"}

plain_pretool = mod.run_entry({"command": "printf 'plain-text context'", "timeout": 1},
                              {"hook_event_name": "PreToolUse"})
assert plain_pretool and "systemMessage" in plain_pretool and "invalid JSON" in plain_pretool["systemMessage"]

if os.name == "nt":
    sh_cmd = mod.resolve_command('"${CLAUDE_PLUGIN_ROOT}/hooks/inject-local-time.sh"')
    assert "bash" in sh_cmd.lower()

stop = run("Stop", {
    "session_id": "test",
    "cwd": str(ROOT),
    "last_assistant_message": "completed",
    "stop_hook_active": False,
    "turn_id": "stop",
})
assert isinstance(stop, dict)

stop_block = run("Stop", {"session_id": f"stop-block-{os.getpid()}", "cwd": str(ROOT),
                           "last_assistant_message":
                           "I will always do this going forward.",
                           "turn_id": "one"})
assert stop_block.get("decision") == "block"

with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".jsonl", delete=False) as transcript:
    transcript.write(json.dumps({"type": "assistant", "message": {
        "role": "assistant", "content": [{"type": "text",
        "text": "I will always do this going forward."}]}}) + "\n")
    transcript_path = transcript.name
try:
    existing_transcript = run("Stop", {"session_id": f"existing-{os.getpid()}",
        "cwd": str(ROOT), "transcript_path": transcript_path,
        "last_assistant_message": "completed", "turn_id": "existing"})
    assert existing_transcript.get("decision") == "block"
finally:
    os.unlink(transcript_path)

invalid = subprocess.run([sys.executable, str(ADAPTER), "--event", "PreToolUse"],
                         input="not-json", text=True, capture_output=True,
                         cwd=ROOT, check=False)
assert json.loads(invalid.stdout)["decision"] == "block"

original_load_entries = mod.load_entries
original_run_entry = mod.run_entry
mod.load_entries = lambda event: [{"matcher": None, "command": "", "timeout": 1}]
mod.run_entry = lambda entry, payload: {"decision": "block", "reason": "prompt test"}
assert mod.dispatch("UserPromptSubmit", {"prompt": "block me"})["decision"] == "block"
mod.load_entries = original_load_entries
mod.run_entry = original_run_entry
print("Codex hook adapter tests passed")

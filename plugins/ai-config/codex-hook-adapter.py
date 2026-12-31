#!/usr/bin/env python3
"""Dispatch the canonical ai-config hook catalog through Codex hooks.

Codex and Claude use compatible lifecycle names and JSON payloads, but Codex
loads this adapter through the explicit ``hooks`` override in the plugin
manifest, which points to ``plugins/ai-config/codex-hooks.json``.  This keeps
one source of truth in ``hooks/hooks.json`` while translating only the small
matcher and output differences that matter to Codex.  If Codex does not
provide a transcript path for Stop, only the prompt/tool fields present in
that payload and the final assistant message can be reconstructed;
transcript-dependent checks are then necessarily best-effort.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
from hook_list import read_hook_list  # noqa: E402

MANIFEST = ROOT / "hooks" / "hooks.json"
TOOL_ALIASES = {
    "spawn_agent": "Agent",
    "apply_patch": "Edit|Write|NotebookEdit",
}


def load_entries(event: str) -> list[dict[str, Any]]:
    data = read_hook_list(MANIFEST)
    if not isinstance(data, dict):
        raise TypeError("hook catalog root must be a JSON object")
    catalog = data.get("hooks", {})
    if not isinstance(catalog, dict):
        raise TypeError("hook catalog 'hooks' must be an object")
    groups = catalog.get(event, [])
    if not isinstance(groups, list):
        raise TypeError(f"hook catalog event {event!r} must be an array")
    entries: list[dict[str, Any]] = []
    for group in groups:
        if not isinstance(group, dict):
            raise TypeError("hook catalog event groups must be objects")
        matcher = group.get("matcher")
        if matcher is not None and not isinstance(matcher, str):
            raise TypeError("hook catalog matchers must be strings")
        hooks = group.get("hooks", [])
        if not isinstance(hooks, list):
            raise TypeError("hook catalog group hooks must be an array")
        for hook in hooks:
            if not isinstance(hook, dict):
                raise TypeError("hook catalog hook entries must be objects")
            if hook.get("type", "command") != "command":
                continue
            command = hook.get("command")
            if not isinstance(command, str):
                raise TypeError("hook catalog commands must be strings")
            if not command:
                raise TypeError("hook catalog commands must be non-empty")
            timeout = hook.get("timeout", 600)
            if (not isinstance(timeout, (int, float)) or isinstance(timeout, bool)
                    or not math.isfinite(timeout) or timeout <= 0):
                raise TypeError("hook catalog timeouts must be finite positive numbers")
            entries.append({
                "matcher": matcher,
                "command": command,
                "timeout": timeout,
            })
    return entries


def matcher_hits(matcher: str | None, tool_name: str) -> bool:
    if not matcher:
        return True
    if not tool_name:
        return False
    candidates = [tool_name]
    alias = TOOL_ALIASES.get(tool_name)
    if alias:
        candidates.extend(alias.split("|"))
    for candidate in candidates:
        try:
            if re.fullmatch(matcher, candidate):
                return True
        except re.error:
            return candidate == matcher
    return False


def find_windows_bash() -> str:
    for candidate in (
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
        r"C:\Program Files (x86)\Git\bin\bash.exe",
    ):
        if os.path.isfile(candidate):
            return candidate
    return "bash"


def resolve_command(command: str) -> str:
    cmd = (
        command.replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT))
        .replace("${PLUGIN_ROOT}", str(ROOT))
    )
    if os.name == "nt":
        stripped = cmd.strip()
        if stripped.startswith('"'):
            end_quote = stripped.find('"', 1)
            if end_quote != -1:
                prog = stripped[1:end_quote]
                rest = stripped[end_quote + 1:].strip()
                if prog.lower().endswith(".sh"):
                    bash_bin = find_windows_bash()
                    cmd = f'"{bash_bin}" "{prog}" {rest}'.strip()
        else:
            parts = stripped.split(None, 1)
            if parts and parts[0].lower().endswith(".sh"):
                bash_bin = find_windows_bash()
                rest = parts[1] if len(parts) > 1 else ""
                cmd = f'"{bash_bin}" "{parts[0]}" {rest}'.strip()
    return cmd


def run_entry(entry: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any] | None:
    env = os.environ.copy()
    # This program is not Claude Code, even when a Claude Code session started it.
    env.pop("CLAUDE_CODE_ENTRYPOINT", None)
    env.update({
        "AI_CONFIG_ROOT": str(ROOT),
        "CLAUDE_PLUGIN_ROOT": str(ROOT),
        "PLUGIN_ROOT": str(ROOT),
    })
    cwd = payload.get("cwd") or str(ROOT)
    run_kwargs: dict[str, Any] = {
        "input": json.dumps(payload),
        "text": True,
        "capture_output": True,
        "cwd": cwd,
        "env": env,
        "shell": True,
        "timeout": float(entry["timeout"]),
        "check": False,
    }
    if os.name == "nt":
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        result = subprocess.run(
            resolve_command(entry["command"]),
            **run_kwargs,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"systemMessage": f"ai-config hook execution failed: {exc}"}
    if result.stderr:
        print(result.stderr, file=sys.stderr, end="")
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        if result.returncode == 2:
            return {"decision": "block", "reason": f"ai-config hook failed: {detail}"}
        # Codex reserves exit 2 for blocking; other failures are reported but
        # must not deny the tool or turn (the documented hook contract).
        return {"systemMessage": f"ai-config hook failed: {detail}"}
    if not result.stdout.strip():
        return None
    try:
        parsed = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        if payload.get("hook_event_name") == "UserPromptSubmit":
            return {"additionalContext": result.stdout.strip()}
        return {"systemMessage": f"ai-config hook returned invalid JSON: {exc}"}
    if not isinstance(parsed, dict):
        if payload.get("hook_event_name") == "UserPromptSubmit":
            return {"additionalContext": result.stdout.strip()}
        return {"systemMessage": "ai-config hook returned non-object JSON."}
    return parsed


def output_fields(result: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    nested = result.get("hookSpecificOutput")
    nested = nested if isinstance(nested, dict) else {}
    decision = nested.get("permissionDecision") or result.get("decision")
    reason = nested.get("permissionDecisionReason") or result.get("reason")
    context = nested.get("additionalContext") or result.get("additionalContext")
    message = result.get("systemMessage")
    if context is not None and not isinstance(context, str):
        context = str(context)
    if message is not None and not isinstance(message, str):
        message = str(message)
    warning = "\n".join(x for x in (context, message) if x)
    return decision, str(reason) if reason is not None else None, warning or None


def dispatch(event: str, payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(payload)
    payload["hook_event_name"] = event
    transcript_path = None
    if event == "Stop" and not payload.get("transcript_path"):
        last_message = payload.get("last_assistant_message")
        records = []
        if payload.get("prompt"):
            records.append({"type": "user", "message": {"role": "user",
                           "content": [{"type": "text", "text": payload["prompt"]}]}})
        if payload.get("tool_name"):
            records.append({"type": "assistant", "message": {"role": "assistant",
                           "content": [{"type": "tool_use", "name": payload["tool_name"],
                                         "input": payload.get("tool_input") or {}}]}})
        if last_message:
            records.append({"type": "assistant", "message": {"role": "assistant",
                           "content": [{"type": "text", "text": last_message}]}})
        if records:
            transcript = tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", suffix=".jsonl", delete=False)
            transcript.write("\n".join(json.dumps(record) for record in records) + "\n")
            transcript.close()
            transcript_path = transcript.name
            payload["transcript_path"] = transcript_path
    tool_name = str(payload.get("tool_name", ""))
    results = []
    try:
        entries = load_entries(event)
        for entry in entries:
            if event == "PreToolUse" and not matcher_hits(entry["matcher"], tool_name):
                continue
            result = run_entry(entry, payload)
            if result is not None:
                results.append(result)
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return {"decision": "block", "reason":
                f"ai-config hook catalog could not be loaded: {exc}"}
    finally:
        if transcript_path:
            try:
                os.unlink(transcript_path)
            except OSError:
                pass

    decisions: list[str] = []
    reasons: list[str] = []
    warnings: list[str] = []
    for result in results:
        decision, reason, warning = output_fields(result)
        if decision:
            decisions.append(decision)
        if reason:
            reasons.append(reason)
        if warning:
            warnings.append(warning)

    context = "\n\n".join(dict.fromkeys(warnings))
    if event == "PreToolUse":
        output: dict[str, Any] = {
            "hookSpecificOutput": {"hookEventName": "PreToolUse"}
        }
        nested = output["hookSpecificOutput"]
        if any(d in ("deny", "block") for d in decisions):
            nested["permissionDecision"] = "deny"
            nested["permissionDecisionReason"] = "\n".join(dict.fromkeys(reasons)) or "Blocked by ai-config hook."
        if context:
            nested["additionalContext"] = context
        if not nested.keys() - {"hookEventName"}:
            return {}
        return output
    if event == "Stop":
        output = {}
        if any(d in ("deny", "block") for d in decisions):
            output["decision"] = "block"
            output["reason"] = "\n".join(dict.fromkeys(reasons)) or "Continue the turn after ai-config hook feedback."
        if context:
            output["systemMessage"] = context
        return output
    output = {}
    if any(d in ("deny", "block") for d in decisions):
        output["decision"] = "block"
        output["reason"] = "\n".join(dict.fromkeys(reasons)) or "Blocked by ai-config hook."
    if context:
        output["hookSpecificOutput"] = {
            "hookEventName": event,
            "additionalContext": context,
        }
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", choices=("UserPromptSubmit", "PreToolUse", "Stop"), required=True)
    args = parser.parse_args()
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError) as exc:
        print(f"codex-hook-adapter: failed to read payload: {exc}", file=sys.stderr)
        print(json.dumps({"decision": "block", "reason":
                          f"ai-config hook received invalid input: {exc}"}))
        return 0
    if not isinstance(payload, dict):
        print(json.dumps({"decision": "block", "reason":
                          "ai-config hook received a non-object payload."}))
        return 0
    print(json.dumps(dispatch(args.event, payload)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

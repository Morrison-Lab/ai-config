#!/usr/bin/env python3
"""PreToolUse warn: an edit adds a model call whose reply is not schema-constrained.

Rule: `shared/workflow/structured-data-in-structured-formats.md`, section
"Model outputs and machine-read handoffs" (Ezra, 2026-12-17: "should we put a
rule into ai-config to prefer structured data over unstructured wherever
possible?"). When code reads a model's reply, it asks the API or CLI for a
schema-checked reply (OpenRouter and OpenAI `response_format` with
`json_schema`, Gemini `responseSchema`, the Claude Code CLI's `--json-schema`,
Codex `--output-schema`, or forced tool use) instead of parsing free text.

It fires on Write and Edit of a code or workflow file when the added text
holds a model API endpoint, an SDK call, or a headless agent CLI call, and
neither the added text nor the file on disk holds a schema marker or an
opt-out comment `structured-output: none: <reason>`. It warns, never blocks:
a reply meant for a person, such as a review posted as prose, needs no schema,
and the schema may land in a later edit of the same turn.

Deliberate limits:
  - The call and marker lists are lexical. A wrapper that hides the endpoint
    behind a helper is not seen, and a marker anywhere in the file counts for
    every call in it.
  - Only the file being edited is read; a schema built in another module and
    passed in is not seen, so the opt-out comment exists for that case.
  - Fails open on any parse trouble.
"""
import json
import os
import re
import sys

CODE_EXT = (".py", ".sh", ".bash", ".r", ".js", ".mjs", ".cjs", ".ts",
            ".yml", ".yaml")

CALL_PATTERNS = [
    r"chat/completions",
    r"/v1/responses\b",
    r":generateContent\b",
    r":streamGenerateContent\b",
    r"/v1/messages\b",
    r"\bchat\.completions\.create\(",
    r"\bresponses\.create\(",
    r"\bmessages\.create\(",
    r"\bgenerate_content\(",
    r"\bclaude\s+(?:-p|--print)\b",
    r"\bcodex\s+exec\b",
    r"\bopencode\s+run\b",
    r"\bgemini\s+(?:-p|--prompt)\b",
]
CALL = re.compile("|".join(CALL_PATTERNS), re.I)

SCHEMA_PATTERNS = [
    r"response_format", r"json_schema", r"responseSchema", r"response_schema",
    r"responseJsonSchema", r"--json-schema", r"--output-schema",
    r"output_schema", r"tool_choice", r"structured-output:[ \t]*none:[ \t]*\S",
]
SCHEMA = re.compile("|".join(SCHEMA_PATTERNS), re.I)

NOTE_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         "messages", "warn-model-call-without-schema.md")
NOTE_FALLBACK = ("[hook: warn-model-call-without-schema] This edit adds a model "
                 "call with no schema-checked reply; request a schema. "
                 "shared/workflow/structured-data-in-structured-formats.md.")


def note():
    """The warning text, read from NOTE_FILE; NOTE_FALLBACK if unreadable."""
    try:
        with open(NOTE_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError as exc:
        print(f"warn-model-call-without-schema: cannot read {NOTE_FILE} "
              f"({exc}); using the short message", file=sys.stderr)
        return NOTE_FALLBACK


def added_text(name, inp):
    if name == "Write":
        return inp.get("content") or ""
    if name == "Edit":
        return inp.get("new_string") or ""
    return ""


def on_disk(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def decide(payload):
    name = payload.get("tool_name") or ""
    inp = payload.get("tool_input") or {}
    if name not in ("Write", "Edit"):
        return None
    path = inp.get("file_path") or ""
    if not path.lower().endswith(CODE_EXT):
        return None
    new = added_text(name, inp)
    old = inp.get("old_string") or ""
    if len(CALL.findall(new)) <= len(CALL.findall(old)):
        return None
    if SCHEMA.search(new):
        return None
    if name == "Edit" and SCHEMA.search(on_disk(path)):
        return None
    return note()


def main():
    try:
        payload = json.load(sys.stdin)
        note = decide(payload) if isinstance(payload, dict) else None
    except Exception:
        return 0
    if note:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

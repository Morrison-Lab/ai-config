#!/usr/bin/env python3
"""Tests for hooks/warn-model-call-without-schema.py.

Run: python3 hooks/test-warn-model-call-without-schema.py [hooks/warn-model-call-without-schema.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "warn-model-call-without-schema.py")

PY = "/home/user/repo/scripts/adapter.py"
CALL = 'url = "https://openrouter.ai/api/v1/chat/completions"\n'


def run(payload, raw=None):
    p = subprocess.run([sys.executable, HOOK], input=raw if raw is not None else json.dumps(payload),
                       capture_output=True, text=True, timeout=20)
    assert p.returncode == 0, p.stderr
    if not p.stdout.strip():
        return False
    note = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "--json-schema" in note and "structured-output: none:" in note, note
    return True


def write(path, content):
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}}


def edit(path, old, new):
    return {"tool_name": "Edit", "tool_input": {"file_path": path, "old_string": old, "new_string": new}}


def main():
    tmp = tempfile.mkdtemp()
    with_schema = os.path.join(tmp, "with_schema.py")
    with open(with_schema, "w", encoding="utf-8") as f:
        f.write('body = {"response_format": {"type": "json_schema"}}\n')
    without = os.path.join(tmp, "without.py")
    with open(without, "w", encoding="utf-8") as f:
        f.write("import json\n")

    cases = [
        ("write adds an OpenRouter call", write(PY, CALL), True),
        ("write adds an SDK call", write(PY, "r = client.chat.completions.create(model=m)\n"), True),
        ("write adds a Gemini call", write(PY, 'u = base + ":generateContent"\n'), True),
        ("workflow adds claude -p", write("/r/.github/workflows/a.yml", "run: claude -p \"$PROMPT\"\n"), True),
        ("shell adds codex exec", write("/r/run.sh", "codex exec \"$task\"\n"), True),
        ("call with a json_schema response_format",
         write(PY, CALL + 'body["response_format"] = {"type": "json_schema", "json_schema": s}\n'), False),
        ("JSON mode is not a schema",
         write(PY, CALL + 'body["response_format"] = {"type": "json_object"}\n'), True),
        ("tool_choice auto is not forced",
         write(PY, "client.messages.create(tools=t, tool_choice='auto')\n"), True),
        ("tool_choice auto with a named tool later on the line",
         write(PY, "client.messages.create(tool_choice='auto', tools=[{\"name\": \"x\"}])\n"), True),
        ("tool_choice required is forced",
         write(PY, "client.chat.completions.create(tools=t, tool_choice=\"required\")\n"), False),
        ("claude with a flag before -p", write("/r/a.sh", "claude --model opus -p \"$x\"\n"), True),
        ("qmd chunk adds an SDK call", write("/r/notes.qmd", "```{python}\nclient.chat.completions.create(m)\n```\n"), True),
        ("edit deletes the only marker while adding a call",
         edit(with_schema, 'body = {"response_format": {"type": "json_schema"}}', CALL), True),
        ("call with responseSchema", write(PY, CALL.replace("chat/completions", ":generateContent")
                                          + 'cfg = {"responseSchema": s}\n'), False),
        ("claude with --json-schema", write("/r/a.sh", "claude -p --json-schema \"$s\" x\n"), False),
        ("codex with --output-schema", write("/r/a.sh", "codex exec --output-schema s.json x\n"), False),
        ("forced tool use", write(PY, 'client.messages.create(tools=t, tool_choice={"type": "tool", "name": "v"})\n'), False),
        ("opt-out comment with a reason",
         write(PY, "# structured-output: none: the reply is posted to a person\n" + CALL), False),
        ("opt-out comment with no reason", write(PY, "# structured-output: none:\n" + CALL), True),
        ("edit into a file that already asks for a schema", edit(with_schema, "x", CALL), False),
        ("edit into a file with no schema", edit(without, "x", CALL), True),
        ("edit keeps the call count", edit(PY, CALL, CALL + "timeout = 30\n"), False),
        ("prose file is skipped", write("/r/README.md", CALL), False),
        ("no model call", write(PY, "print('hi')\n"), False),
        ("other tool ignored", {"tool_name": "Bash", "tool_input": {"command": "claude -p x"}}, False),
    ]
    failed = 0
    for name, payload, want in cases:
        got = run(payload)
        ok = got == want
        failed += not ok
        print(("PASS" if ok else "FAIL") + ": " + name)
    ok = run(None, raw="not json") is False
    failed += not ok
    print(("PASS" if ok else "FAIL") + ": malformed input fails open")
    print(f"{len(cases) + 1 - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

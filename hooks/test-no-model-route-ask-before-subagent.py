#!/usr/bin/env python3
"""Tests for hooks/no-model-route-ask-before-subagent.py (ai-config#6938).

Run: python3 hooks/test-no-model-route-ask-before-subagent.py [hooks/no-model-route-ask-before-subagent.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(
    HERE, "no-model-route-ask-before-subagent.py")
POST = "mcp__hearthbot__post_message"
ASK = "For the big-model baseline, please add an OpenRouter key to this environment."
failures = []


def call(name, **tool_input):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": name, "input": tool_input}]}}


def run(tool, tool_input, entries=(), transcript=True, env=None):
    with tempfile.TemporaryDirectory() as root:
        path = os.path.join(root, "t.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(entry) + "\n" for entry in entries)
        payload = {"tool_name": tool, "tool_input": tool_input,
                   "transcript_path": path if transcript else ""}
        done = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                              text=True, encoding="utf-8", timeout=30, env={**os.environ, **(env or {})})
    if done.returncode or done.stderr:
        failures.append(f"hook exit {done.returncode}: {done.stderr}")
    return bool(done.stdout) and json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def check(label, got, want):
    print(f"  {'ok  ' if got == want else 'FAIL'}   {label}")
    if got != want:
        failures.append(label)


def main():
    for label, text in (
        ("a key", ASK),
        ("credit", "Could you buy some OpenRouter credit so the trial can finish?"),
        ("a decision-style line", "Add $5 of credit to OpenCode Zen"),
        ("a key to be got", "Could you get an OpenRouter API key?"),
        ("a sign-up", "Please sign up for an OpenAI account and send me the key."),
        ("a stated need", "I need an API key for a model provider before the comparison can run."),
        ("a hand-off", "The trial resumes once you raise the OpenRouter credit limit."),
    ):
        check(f"asks for {label}: denied", run(POST, {"text": text}), True)
    check("on a decision card: denied", run("mcp__hearthbot__request_decision", {
        "question": "How should I get the baseline?",
        "options": [{"label": "Add OpenRouter credit", "consequence": "I run the big model."}]}), True)

    check("after an Agent call with a model: passes",
          run(POST, {"text": ASK}, [call("Agent", model="opus", prompt="x")]), False)
    check("after an Agent call with no model: denied",
          run(POST, {"text": ASK}, [call("Agent", prompt="x")]), True)
    check("with the reason a subagent will not do: passes", run(POST, {
        "text": ASK + " A Claude subagent cannot stand in, because the 1.7B model is what we are testing."}), False)
    for label, text in (
        ("a report", "You added the OpenRouter key, and the trial ran."),
        ("a finding", "OpenRouter's free models share a daily limit per key."),
        ("another key", "Please add a deploy key to the repository."),
        ("a quoted command", "The step is `please add an OpenRouter key`."),
        ("a provider and an ask in two sentences", "We could use OpenRouter for the baseline. Can you add the key?"),
        ("two unrelated sentences", "The OpenRouter key works. Please add a reviewer."),
    ):
        check(f"{label}: passes", run(POST, {"text": text}), False)
    check("another tool: passes", run("Bash", {"command": "echo x", "text": ASK}), False)
    check("no transcript: passes", run(POST, {"text": ASK}, transcript=False), False)
    check("the override: passes", run(POST, {"text": ASK}, env={"ALLOW_MODEL_ROUTE_ASK": "1"}), False)

    done = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True,
                          encoding="utf-8")
    check("bad input: silent, and says so", (done.returncode, done.stdout, bool(done.stderr)), (0, "", True))
    print("\n".join(failures) or "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

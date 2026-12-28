#!/usr/bin/env python3
"""Tests for hooks/no-stuck-without-ai-config-search.py (ai-config#6542).

Run: python3 hooks/test-no-stuck-without-ai-config-search.py
"""
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
spec = importlib.util.spec_from_file_location(
    "hook", os.path.join(HERE, "no-stuck-without-ai-config-search.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

POST = "mcp__hearthbot__post_message"


def user(text):
    return {"type": "user", "message": {"content": [{"type": "text", "text": text}]}}


def tool(name, **args):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": name, "input": args}]}}


def transcript(entries):
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    for entry in entries:
        handle.write(json.dumps(entry) + "\n")
    handle.close()
    return handle.name


NO_SEARCH = [user("tag it"), tool("Bash", command="git push origin v1.1.0")]
SEARCHED = [user("tag it"),
            tool("Bash", command="cd /home/user/ai-config && git grep -il tag origin/main -- skills")]
GREP_TOOL = [user("tag it"), tool("Grep", pattern="tag", path="/root/.claude/plugins/cache/ai-config")]
SEARCH_API = [user("tag it"), tool(
    "Bash", command="gh api -X GET search/code -f q='repo:Morrison-Lab/ai-config tag'")]
LISTED = [user("tag it"), tool("Bash", command="ls /home/user/ai-config/skills; cat /home/user/ai-config/README.md")]
READ_ONE = [user("tag it"), tool("Read", file_path="/home/user/ai-config/README.md")]
NOTICE = [user("tag it"), tool("Grep", pattern="tag", path="/home/user/ai-config"),
          user("<system-reminder>The date changed.</system-reminder>"),
          user("[SYSTEM NOTIFICATION - NOT USER INPUT]\n<task-notification>done</task-notification>")]
STALE = [tool("Grep", pattern="tag", path="/home/user/ai-config"), user("now tag it")]

WEB = [user("add it"), tool("WebSearch", query="github relates to issue API")]
FETCHED = [user("add it"), tool("WebFetch", url="https://docs.github.com/en/graphql")]
HELPED = [user("add it"), tool("Bash", command="gh issue edit --help")]
GH_ONLY = [user("add it"), tool("Bash", command="gh api repos/o/r/issues/1")]
OLD_WEB = [tool("WebSearch", query="x"), user("add it")]
NO_CALL = "I know of no REST call for it, so the link stays as text."

STUCK_TEXT = ("I couldn't create the v1.1.0 tag. Please create it yourself.\n\n"
              "Here is every route I tried from here:")

# (name, text, entries, should_deny)
CASES = [
    ("the 2026-12-07 message, no search", STUCK_TEXT, NO_SEARCH, True),
    ("searched with git grep", STUCK_TEXT, SEARCHED, False),
    ("searched with Grep tool", STUCK_TEXT, GREP_TOOL, False),
    ("searched with gh api search/code", STUCK_TEXT, SEARCH_API, False),
    ("only listed and printed files", STUCK_TEXT, LISTED, True),
    ("only read one file", STUCK_TEXT, READ_ONE, True),
    ("searched before a harness notice", STUCK_TEXT, NOTICE, False),
    ("search before the last user message", STUCK_TEXT, STALE, True),
    ("I'm stuck", "I'm stuck on the proxy.", NO_SEARCH, True),
    ("blocked by the classifier", "The push is blocked by the classifier.", NO_SEARCH, True),
    ("do it yourself", "Could you run it yourself?", NO_SEARCH, True),
    ("ordinary report", "ids, wai and vds are merged.", NO_SEARCH, False),
    ("broad verb, no hand-off", "I could not get the logs, so I read the job page.", NO_SEARCH, False),
    ("broad verb from here", "I can't run the build from here.", NO_SEARCH, True),
    ("code span", "The hook matches `I couldn't create`.", NO_SEARCH, False),
    ("empty", "", NO_SEARCH, False),
    ("no token on this machine (#6411)", "There's no Canvas token on this machine.", NO_SEARCH, True),
    ("the same after a search (#6411)", "There's no Canvas token on this machine.", SEARCHED, False),
    ("no access (#5526)", "I don't have access to each thread's model.", NO_SEARCH, True),
    ("not visible, curly apostrophe (#5526)", "A thread's live model isn\u2019t visible to me.", NO_SEARCH, True),
    ("can't see from here (#5526)", "I can't see each thread's live model from here.", NO_SEARCH, True),
    ("tokens in ordinary prose", "There is no token budget left in this plan.", NO_SEARCH, False),
    ("a token count (#7705 review)", "I don't have a token count for that run.", NO_SEARCH, False),
    ("a token budget (#7705 review)", "I don't have the token budget left.", NO_SEARCH, False),
    ("access to a token count (#7705 review)", "I don't have access to a token count for that run.", NO_SEARCH, False),
    ("access to a token (#7705 review)", "I don't have access to a token for that site.", NO_SEARCH, True),
    ("access to a view (#5526)", "I don't have access to the usage page.", NO_SEARCH, True),
    ("no Canvas token", "I don't have a Canvas token for this.", NO_SEARCH, True),
    ("no login, end of sentence", "I don't have a login.", NO_SEARCH, True),
    ("no API key (#7705 review)", "I don't have an API key for this.", NO_SEARCH, True),
    ("no credentials (#7705 review)", "I don't have credentials for this.", NO_SEARCH, True),
    ("no Canvas credentials", "I do not have any Canvas credentials here.", NO_SEARCH, True),
    ("tokens to spend", "I don't have enough tokens for a second pass.", NO_SEARCH, False),
    ("can't see, no cue", "I can't see a reason to change it.", NO_SEARCH, False),
    ("the 2026-11-03 message, no search (#4917)", NO_CALL, NO_SEARCH, True),
    ("an ai-config search is no web search (#4917)", NO_CALL, SEARCHED, True),
    ("a gh api call is no web search (#4917)", NO_CALL, GH_ONLY, True),
    ("a web search before the last message (#4917)", NO_CALL, OLD_WEB, True),
    ("after a web search (#4917)", NO_CALL, WEB, False),
    ("after a docs fetch (#4917)", NO_CALL, FETCHED, False),
    ("after --help (#4917)", NO_CALL, HELPED, False),
    ("don't know of any (#4917)", "I don\u2019t know of any way to set it.", NO_SEARCH, True),
    ("there is no API for (#4917)", "There is no public API for that setting.", NO_SEARCH, True),
    ("there's no such flag (#4917)", "There's no such flag to skip it.", NO_SEARCH, True),
    ("doesn't have an endpoint (#4917)", "GitHub doesn't have an endpoint for this.", NO_SEARCH, True),
    ("a web search does not back a stuck claim", STUCK_TEXT, WEB, True),
    ("no API call was made (#4917)", "There is no API call to repeat.", NO_SEARCH, False),
    ("no open pull request (#4917)", "There is no open pull request for that issue.", NO_SEARCH, False),
    ("no flag raised (#4917)", "There is no flag on the head.", NO_SEARCH, False),
    ("someone else's access", "Students don't have access to the grading repository.", NO_SEARCH, False),
]


def denied(text, entries, name=POST):
    os.environ.pop(hook.OVERRIDE, None)
    path = transcript(entries)
    try:
        return hook.denial({"tool_name": name, "tool_input": {"text": text},
                            "transcript_path": path}) is not None
    finally:
        os.unlink(path)


def main() -> int:
    wrong = 0
    for name, text, entries, want in CASES:
        got = denied(text, entries)
        ok = got == want
        wrong += not ok
        print(f"  {'ok  ' if ok else 'FAIL'}   {name}")
    if denied(STUCK_TEXT, NO_SEARCH, name="Bash"):
        wrong += 1
        print("  FAIL   non-message tool is ignored")
    if hook.denial({"tool_name": POST, "tool_input": {"text": STUCK_TEXT}}) is not None:
        wrong += 1
        print("  FAIL   no transcript fails open")
    os.environ[hook.OVERRIDE] = "1"
    path = transcript(NO_SEARCH)
    if hook.denial({"tool_name": POST, "tool_input": {"text": STUCK_TEXT}, "transcript_path": path}):
        wrong += 1
        print("  FAIL   override allows")
    os.unlink(path)
    os.environ.pop(hook.OVERRIDE)
    print("all passed" if not wrong else f"{wrong} failed")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

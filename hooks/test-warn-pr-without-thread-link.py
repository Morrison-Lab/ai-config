#!/usr/bin/env python3
"""Tests for hooks/warn-pr-without-thread-link.py (ai-config#4565).

Run: python3 hooks/test-warn-pr-without-thread-link.py [hooks/warn-pr-without-thread-link.py]
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "warn-pr-without-thread-link.py")
REPLY = "mcp__hearthbot__reply"
POST = "mcp__hearthbot__post_message"
A = "https://github.com/Morrison-Lab/gha/pull/201"
B = "https://github.com/Morrison-Lab/gha/pull/202"
C = "https://github.com/Morrison-Lab/macros/pull/7"

# (name, tool, text, expected PRs named in the warning; None = silent)
CASES = [
    ("link, no thread", POST, f"[gha#201]({A}) is green.", ["Morrison-Lab/gha#201"]),
    ("bare URL, no thread", POST, f"Opened {A} today.", ["Morrison-Lab/gha#201"]),
    ("reply tool", REPLY, f"See {A}.", ["Morrison-Lab/gha#201"]),
    ("update_message", "mcp__hearthbot__update_message", f"See {A}.",
     ["Morrison-Lab/gha#201"]),
    ("in-app thread link", POST,
     f"[gha#201]({A}) is owned by [Drive down the backlog](#cmsg_01PWzn3MFaLU13).", None),
    ("thread URL outside the app", POST,
     f"[PR]({A}) and [thread](https://claude.ai/code/project/chan_x?thread=cmsg_01Pz).", None),
    ("thread anchor without parens is not a link", POST,
     f"{A} see #cmsg_01PWzn", ["Morrison-Lab/gha#201"]),
    ("no PR", POST, "Nothing to report.", None),
    ("issue URL is not a PR", POST, "https://github.com/o/r/issues/9 is open.", None),
    ("bare #N is out of scope", POST, "Fixed in #4224.", None),
    ("inline code", POST, f"The URL form is `{A}`.", None),
    ("fenced code", POST, f"```\n{A}\n```\nDone.", None),
    ("tilde fence", POST, f"~~~\n{A}\n~~~\nDone.", None),
    ("unclosed fence", POST, f"```\n{A}\nmore", None),
    ("other tool", "Bash", f"echo {A}", None),
    ("one thread link per list item", POST,
     f"- [a]({A}) -> [t1](#cmsg_01A)\n- [b]({B}) -> [t2](#cmsg_01B)", None),
    ("second item missing its thread", POST,
     f"- [a]({A}) -> [t1](#cmsg_01A)\n- [b]({B})", ["Morrison-Lab/gha#202"]),
    ("one link at the bottom covers only its own item", POST,
     f"- {A}\n- {B}\n- {C} -> [t](#cmsg_01C)",
     ["Morrison-Lab/gha#201", "Morrison-Lab/gha#202"]),
    ("paragraph with thread link in a later sentence", POST,
     f"I opened {A}. It belongs to [the backlog thread](#cmsg_01D).", None),
    ("separate paragraphs", POST,
     f"I opened {A}.\n\nThe thread is [here](#cmsg_01D).", ["Morrison-Lab/gha#201"]),
    ("numbered list", POST, f"1. {A}\n2. {B} [t](#cmsg_01E)", ["Morrison-Lab/gha#201"]),
    ("nested item's thread link covers the parent", POST,
     f"- {A} is the PR\n  - see [thread](#cmsg_01A)", None),
    ("nested numbered item", POST, f"1. {A}\n   1. [t](#cmsg_01A)", None),
    ("CRLF paragraphs", POST,
     f"I opened {A}.\r\n\r\nThe thread is [here](#cmsg_01D).", ["Morrison-Lab/gha#201"]),
    ("CRLF list items", POST, f"- {A}\r\n- {B} [t](#cmsg_01E)", ["Morrison-Lab/gha#201"]),
    ("code span cannot merge two items", POST,
     f"- {A} `code\n- more` [t](#cmsg_01A)", ["Morrison-Lab/gha#201"]),
    ("http scheme", POST, "See http://github.com/o/r/pull/7 now.", ["o/r#7"]),
    ("schemeless is not a mention", POST, "github.com/o/r/pull/7 is green.", None),
    ("ampersand thread param", POST,
     f"{A} [thread](https://claude.ai/code/project/c?x=1&thread=cmsg_01Pz)", None),
    ("PR URL with fragment", POST, f"{A}#issuecomment-1 is open.", ["Morrison-Lab/gha#201"]),
    ("PR URL with query", POST, f"{A}?x=1 is open.", ["Morrison-Lab/gha#201"]),
    ("same PR in two units, one unlinked", POST,
     f"- {A} [t](#cmsg_01A)\n- {A}", ["Morrison-Lab/gha#201"]),
    ("thread link in the same list item", POST,
     f"- done: {A}, thread [t](#cmsg_01A)", None),
    ("duplicate PR named once", POST, f"{A} and again {A}.", ["Morrison-Lab/gha#201"]),
    ("two repos", POST, f"{A} and {C}.",
     ["Morrison-Lab/gha#201", "Morrison-Lab/macros#7"]),
]


def run(tool, text):
    event = {"tool_name": tool, "tool_input": {"text": text}}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(event),
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout


def warned(log, text):
    """The hook's note for *text* after a transcript holding *log*, or "" when it is silent."""
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
        f.write(log)
    event = {"tool_name": POST, "tool_input": {"text": text}, "transcript_path": f.name}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(event),
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    os.unlink(f.name)
    if proc.returncode != 0:
        return f"exit {proc.returncode}: {proc.stderr}"
    return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"] if proc.stdout else ""


def ownership_cases():
    """Only a PR the session saw beside a thread's id is named (ai-config#6907)."""
    def record(kind, text):
        return json.dumps({"type": kind, "message": {"role": kind, "content": [
            {"type": "tool_result", "content": text}]}}) + "\n"

    owned = record("user", f'{{"url": "{A}", "thread_id": "cmsg_01A"}}')
    cases = [
        ("a PR in a thread listing", owned, f"See {A}.", True),
        ("a PR named by its short form", record("user", "gha thread cmsg_01A: Morrison-Lab/gha#201"),
         f"See {A}.", True),
        ("a PR no thread owns", record("user", f"open: {A}"), f"See {A}.", False),
        ("a longer number is another PR", record("user", f"{A}5 cmsg_01A"), f"See {A}.", False),
        ("the agent's own earlier post", record("assistant", f"{A} [t](#cmsg_01A)"), f"See {A}.", False),
        ("the id and the PR in separate records", record("user", A) + record("user", "cmsg_01A"),
         f"See {A}.", False),
    ]
    failures = 0
    for name, log, text, want in cases:
        note = warned(log, text)
        if ("gha#201" in note) != want or note.startswith("exit"):
            failures += 1
            print(f"FAIL ownership, {name}: {note[:120]!r}")
    note = warned(owned, f"See {A} and {B}.")
    if "gha#201" not in note or "gha#202" in note:
        failures += 1
        print(f"FAIL ownership, one of two PRs: {note[:120]!r}")
    return failures


def thread_note_cases():
    """In a thread session the note says never to link the thread itself (ai-config#4843)."""
    url = "https://github.com/Morrison-Lab/macros/pull/1"
    failures = 0
    for log, want in (("You are a Thread Session. <thread ts=\"cmsg_01\">", "never link this thread"),
                      ("<wake>coordinator</wake>", "without linking the project thread")):
        ctx = warned(f"{log}\n{url} cmsg_01\n", f"See {url}.")
        if want not in ctx:
            failures += 1
            print(f"FAIL thread note for {log[:20]!r}: {ctx[:80]!r}")
    return failures


def section_cases():
    """A report on a notes repository's PR links the section it changed (ai-config#4562)."""
    pr = "[lds#7](https://github.com/Morrison-Lab/lds/pull/7)"
    site = "https://morrison-lab.github.io/lds"
    preview = "[section](https://Morrison-Lab.github.io/lds/pr-preview/pr-7/chapters/a.html#sec-b)"

    def record(kind, text):
        return json.dumps({"type": kind, "text": text}) + "\n"

    def called(tool, text):
        return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "name": tool, "input": {"text": text, "body": text}}]}}) + "\n"

    old = "https://github.com/Morrison-Lab/ccds/pull/7"
    cases = [
        ("no section link", "", f"{pr} is open.", True),
        ("a preview section", "", f"{pr} changes {preview}.", False),
        ("a published section", "", f"{pr} changes {site}/chapters/a.html#sec-b.", False),
        ("a page with no anchor", "", f"{pr} changes {site}/chapters/a.html.", True),
        ("an anchor with no id", "", f"{pr} changes [a]({site}/chapters/a.html#).", True),
        ("another site's section", "", f"{pr} changes {site.replace('lds', 'mds')}/a.html#sec-b.", True),
        ("a section link in another paragraph", "", f"{pr} is open.\n\nSee {preview}.", False),
        ("a section link quoted as code", "", f"{pr} is open. Link `{site}/a.html#sec-b`.", True),
        ("an old name of a notes repository", "", old, True),
        ("an old name with the new site's section", "",
         f"{old}: https://morrison-lab.github.io/acc/a.html#sec-b", False),
        ("a repository with no notes", "", f"{A} is open.", False),
        ("another owner's repository", "", "https://github.com/someone/lds/pull/7", False),
        ("a section linked by an earlier post", called(POST, f"{pr}: {preview}"),
         f"{pr} is merged.", False),
        ("a section quoted as code by an earlier post",
         called(POST, f"{pr}: `{site}/a.html#sec-b`"), f"{pr} is merged.", True),
        ("a section linked only in a pull request body",
         called("mcp__github__create_pull_request", f"{pr}: {preview}"), f"{pr} is merged.", True),
        ("a section named only by a tool result", record("user", f"{pr}: {preview}"),
         f"{pr} is merged.", True),
    ]
    failures = 0
    for name, log, text, want in cases:
        note = warned(log, text)
        if ("without linking a rendered section" in note) != want or note.startswith("exit"):
            failures += 1
            print(f"FAIL section, {name}: {note[:120]!r}")
    both = warned(json.dumps({"type": "user", "text": f"{pr} cmsg_01A /pull/7 Morrison-Lab/lds/pull/7"}) + "\n",
                  f"{pr} is open.")
    if "project thread that owns it" not in both or "rendered section" not in both:
        failures += 1
        print(f"FAIL section, both notes: {both[:120]!r}")
    return failures


def main():
    failures = thread_note_cases() + ownership_cases() + section_cases()
    for name, tool, text, expected in CASES:
        code, out = run(tool, text)
        ok = code == 0
        if expected is None:
            ok = ok and out == ""
        else:
            ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""
            named = re.findall(r"`([^`]+)`", ctx.split(" without linking", 1)[0])
            ok = ok and named == expected
        if not ok:
            failures += 1
            print(f"FAIL {name}: code={code} out={out!r}")
    for bad in ("", "not json", "[]", json.dumps({"tool_name": REPLY, "tool_input": []}),
                json.dumps({"tool_name": REPLY, "tool_input": {"text": 5}})):
        proc = subprocess.run([sys.executable, HOOK], input=bad,
                              capture_output=True, text=True)
        if proc.returncode != 0 or proc.stdout:
            failures += 1
            print(f"FAIL malformed input {bad!r}")
    many = "\n".join(f"- https://github.com/o/r/pull/{n}" for n in range(1, 9))
    _, out = run(POST, many)
    if "3 more" not in out or "o/r#6" in out:
        failures += 1
        print("FAIL overflow count")
    print("ok" if not failures else f"{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

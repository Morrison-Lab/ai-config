#!/usr/bin/env python3
"""Tests for hooks/no-question-without-recommendation.py (ai-config#7762).

Run: python3 hooks/test-no-question-without-recommendation.py
"""
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPT = os.path.join(HERE, "no-question-without-recommendation.py")
spec = importlib.util.spec_from_file_location("hook", SCRIPT)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

POST = "mcp__hearthbot__post_message"
CARD = "mcp__hearthbot__request_decision"

# (name, text, should_deny)
CASES = [
    ("should we", "The page is long. Should we split it?", True),
    ("should I, mid-sentence", "Before I go on, should I also fix the older pages?", True),
    ("shall I", "Shall I open the pull request?", True),
    ("do you want me to", "Do you want me to rename it?", True),
    ("would you prefer", "Would you prefer one page or two?", True),
    ("want me to", "Want me to file it?", True),
    ("which option", "Which option fits the course better?", True),
    ("okay to", "Okay to drop the old figure?", True),
    ("bold question", "**Should we split it?**", True),
    ("a question that names a recommendation", "Should we do it, or what do you recommend?", True),
    ("I'd like is not a preference", "I'd like to finish today. Should we split the page?", True),
    ("recommendation only inside a quotation",
     "The review says \"I recommend a split\". Should we do that?", True),
    ("I recommend", "Should we split it? I recommend a split, because the page has 900 lines.", False),
    ("recommendation first", "I recommend a split. Should we do that?", False),
    ("recommendation label", "Should we split it?\n\n**Recommendation:** split it now.", False),
    ("I'd go with", "Which option? I'd go with the first.", False),
    ("curly I'd", "Which option? I\u2019d keep both.", False),
    ("I would", "Which version stays? I would keep the short one.", False),
    ("my pick", "Which approach? My pick is the shared filter.", False),
    ("unless you object", "Should we keep both? I will keep both unless you object.", False),
    ("answered by the next sentence", "Should we split it? Yes, since it has two topics.", False),
    ("answered no, in bold", "Should we split it?\n**No.** It has one topic.", False),
    ("fact question", "Which repo did you mean?", False),
    ("fact question, which version", "Which version of R do you run?", False),
    ("fact question, what", "What should the hook be named?", False),
    ("not a question", "We should split it, and I should start today.", False),
    ("quoted question", "You asked \"should we split it?\", and the split is done.", False),
    ("curly quoted question", "You asked \u201cshould we split it?\u201d and it is done.", False),
    ("blockquoted question", "> Should we split it?\n\nThe split is done.", False),
    ("inline code", "The hook reads `Should we split it?` as a question.", False),
    ("fenced code", "```\nShould we split it?\n```\nThat is the test.", False),
    ("empty", "", False),
    # From the review of ai-config#7765.
    ("recommends and asks in one sentence",
     "I recommend splitting the page; should we split it?", False),
    ("preference before the question, comma", "I'd split the page, should we?", False),
    ("preference in brackets", "Should we split it (I recommend yes)?", False),
    ("should I recommend", "Should I recommend a split?", True),
    ("abbreviation and decimal", "Should we require R 4.5, e.g. in CI?", True),
    ("abbreviation before a capital", "Should we support other shells, e.g. Fish?", True),
    ("wrapped question", "Should we split\nthe page in two?", True),
    ("bold question, answered", "**Should we split it?** Yes, it has two topics.", False),
    ("bold question, answer in bold", "**Should we split it?**\n\n**Yes**, in two.", False),
    ("answer with a dash", "Should we split it? No --- it has one topic.", False),
    ("Both as a determiner", "Should we split it?\nBoth pages are long.", True),
    ("No as a determiner", "Should we split it?\nNo tests cover it.", True),
    ("default branch", "Should we split the page?\nThe default branch is large.", True),
    ("unless you, not a plan", "Should we split it?\nIt stays long unless you cut it.", True),
    ("states a default", "Should we split it?\nI'll default to one page.", False),
]


def denied(tool_input, tool=POST):
    return hook.denial({"tool_name": tool, "tool_input": tool_input}) is not None


def run(stdin):
    env = {k: v for k, v in os.environ.items() if k != hook.OVERRIDE}
    return subprocess.run([sys.executable, "-X", "utf8", SCRIPT], input=stdin,
                          capture_output=True, encoding="utf-8", env=env)


def main() -> int:
    bad = 0
    os.environ.pop(hook.OVERRIDE, None)

    def check(name, ok):
        nonlocal bad
        bad += not ok
        print(("ok   " if ok else "FAIL ") + name)

    for name, text, want in CASES:
        check(name, denied({"text": text}) == want)
    ask = {"text": "Should we split it?"}
    for tool in ("reply", "update_message", "edit_message"):
        check(f"{tool} is read", denied(ask, f"mcp__hearthbot__{tool}"))
    for tool in ("message_thread", "message_coordinator"):
        check(f"{tool} is left alone", not denied(ask, f"mcp__hearthbot__{tool}"))
    card = {"question": "Split the page?", "options": [{"label": "Yes"}, {"label": "No"}]}
    check("card with no index", denied(card, CARD))
    check("card that recommends the first option", not denied({**card, "recommended": 0}, CARD))
    os.environ[hook.OVERRIDE] = "1"
    check("override clears it", not denied(ask))
    os.environ.pop(hook.OVERRIDE)

    r = run("not json")
    check("bad stdin exits 0 silently", r.returncode == 0 and not r.stdout)
    r = run(json.dumps({"tool_name": POST, "tool_input": ask}))
    out = json.loads(r.stdout)["hookSpecificOutput"]
    check("the script denies and quotes the question",
          out["permissionDecision"] == "deny"
          and "Should we split it?" in out["permissionDecisionReason"])
    check("the denial's own advice passes",
          not denied({"text": "Should we split it? I recommend a split, at the cost of one link."}))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

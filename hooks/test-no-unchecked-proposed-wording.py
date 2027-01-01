#!/usr/bin/env python3
"""Tests for hooks/no-unchecked-proposed-wording.py (ai-config#5585).

Run: python3 hooks/test-no-unchecked-proposed-wording.py [hook path]
`GHA_CHECKS_DIR` names a stand-in for gha's checkout, so no case needs the network.
Its first check has a finding on each line that holds BAD, and a warning on one that holds ODD.
The others have them only on a line that also names the check.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()
HOOK = (os.path.realpath(sys.argv[1]) if len(sys.argv) > 1
        else os.path.join(HERE, "no-unchecked-proposed-wording.py"))
RUNNER = """import glob, os, subprocess, sys
args = sys.argv[1:]
NAMES = ["check-avoided-words", "check-bare-yes-no", "check-hybrid-sentences", "check-joined-clauses",
         "check-serial-comma", "check-unexplained-choices", "check-unexplained-contrasts"]
if os.path.exists(__file__ + ".broken"):
    sys.exit("broken")
if "--list" in args:
    print("\\n".join(NAMES + ["check-term-links"]))
    sys.exit()
only = [value for flag, value in zip(args, args[1:]) if flag == "--only"]
assert set(only) <= set(NAMES), only
base = args[args.index("--base-ref") + 1]
changed = subprocess.run(["git", "diff", "--name-only", base, "HEAD"], check=True,
                         capture_output=True, encoding="utf-8").stdout.split()
lines = [line.strip() for name in changed for line in open(name, encoding="utf-8")]
for check in only:
    mine = [line for line in lines if check == NAMES[0] or check in line]
    failed = any("BAD" in line or "CRASH" in line for line in mine)
    print(f"::group::{check}")
    for line in mine:
        if "BAD" in line or "ODD" in line:
            print(f"::{'error' if 'BAD' in line else 'warning'} title={check},line=5::reword {line}")
        if "SKIP" in line:
            print("::warning::Skipping the check: no base.")
        if "CRASH" in line:
            print("Traceback: it broke")
    print("::endgroup::")
    print(f"| {check} | {'FAIL' if failed else 'pass'} |")
"""
NAMES = ["check-avoided-words", "check-bare-yes-no", "check-hybrid-sentences", "check-joined-clauses",
         "check-serial-comma", "check-unexplained-choices", "check-unexplained-contrasts"]
POST = "mcp__hearthbot__post_message"
CARD = "mcp__hearthbot__request_decision"
LEAD = "Proposed wording:"

# name, tool input, whether the hook denies
CASES = [
    ("a block quote after a proposal", {"text": f"{LEAD}\n\n> BAD one"}, True),
    ("with no blank line between them", {"text": f"{LEAD}\n> BAD one"}, True),
    ("a bold lead-in", {"text": f"**{LEAD}**\n\n> BAD one"}, True),
    ("a finding on the second line of the quote", {"text": f"{LEAD}\n\n> Good.\n> BAD two"}, True),
    ("a warning", {"text": f"{LEAD}\n\n> ODD one"}, True),
    ("a lead-in after another sentence",
     {"text": "The current text is vague. Proposed wording:\n\n> BAD one"}, True),
    ("a lead-in that names a quoted section", {"text": 'Proposed wording for the "Setup" section: "BAD one"'}, True),
    ("a quoted passage on the same line", {"text": f'{LEAD} "BAD one"'}, True),
    ("in curly quotation marks", {"text": f"{LEAD} \u201cBAD one\u201d."}, True),
    ("in a list", {"text": f'- {LEAD} "BAD one"'}, True),
    ("the second of two proposals", {"text": f"{LEAD}\n\n> Good.\n\nProposed wording for the title:\n\n> BAD two"}, True),
    ("a card's words to approve", {"to_approve": "> BAD one"}, True),
    ("a card's words to approve, after any line", {"to_approve": "To Ana:\n\n> BAD one"}, True),
    ("a proposal in a card's context", {"context": f"{LEAD}\n\n> BAD one"}, True),
    ("a proposal in a card's details", {"see_more": f"{LEAD}\n\n> BAD one"}, True),
    ("a lead-in that names a file", {"text": "Proposed wording for the `README.md` row (psw 3.1):\n\n> BAD one"}, True),
    ("good wording", {"text": f"{LEAD}\n\n> Good."}, False),
    ("a quote that nobody proposes", {"text": "Ezra, 2026-11-12:\n\n> BAD one"}, False),
    ("a quote of a person's suggestion", {"text": "Ezra said this about the proposal:\n\n> BAD one"}, False),
    ("the wording to be replaced", {"text": f"The current wording:\n\n> BAD one\n\n{LEAD}\n\n> Good."}, False),
    ("the old text under a suggestion", {"text": "I suggest rewording this sentence:\n\n> BAD one"}, False),
    ("the old text under the phrase", {"text": "The proposed wording I am replacing:\n\n> BAD one"}, False),
    ("the old text after a sentence with the phrase",
     {"text": "Proposed wording for the title is below. It replaces this line:\n\n> BAD one"}, False),
    ("the phrase inside a sentence", {"text": "Ana rejected the proposed wording:\n\n> BAD one"}, False),
    ("the phrase with another ending", {"text": "Proposed wording in the review:\n\n> BAD one"}, False),
    ("the old text under a verdict", {"text": "This line should be reworded:\n\n> BAD one"}, False),
    ("someone else's suggestion", {"text": "The reviewer suggests:\n\n> BAD one"}, False),
    ("a quote after a finished sentence", {"text": "Proposed wording follows.\n\n> BAD one"}, False),
    ("a quoted passage in a quoted message", {"text": f'> {LEAD} "BAD one"'}, False),
    ("a check that skips", {"text": f"{LEAD}\n\n> SKIP one"}, False),
    ("a quote that follows another quote's text", {"text": f"{LEAD}\n\nThe log says this.\n\n> BAD one"}, False),
    ("the rest of a post with a proposal", {"text": f"BAD start.\n\n{LEAD}\n\n> Good.\n\nBAD end."}, False),
    ("plain text", {"text": "BAD one"}, False),
    ("a card with a command to approve", {"to_approve": "`BAD one`"}, False),
    ("an empty quote", {"to_approve": ">"}, False),
    ("no text", {"text": None}, False),
    ("a reason", {"text": f"{LEAD}\n\n> BAD one\n\n<!-- prose-checked: quotes the log -->"}, False),
    ("a reason that holds an arrow", {"text": f"{LEAD}\n\n> BAD one\n\n<!-- prose-checked: quotes an a -> b log -->"}, False),
    ("a reason on two lines",
     {"text": f"{LEAD}\n\n> BAD one\n\n<!-- prose-checked: the quote is Ana's,\nso it stays -->"}, False),
    ("a reason of one word", {"text": f"{LEAD}\n\n> BAD one\n\n<!-- prose-checked: fine -->"}, True),
    ("no reason, and text after it", {"text": f"<!-- prose-checked: -->\n\n{LEAD}\n\n> BAD one\n\nTell me more."}, True),
    ("the refusal's own example, unfilled",
     {"to_approve": "> BAD one\n\n<!-- prose-checked: <why the finding does not fit> -->"}, True),
]


def run(given, gha, **env):
    tool = POST if "text" in given else CARD
    done = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_name": tool, "tool_input": given}),
                          capture_output=True, encoding="utf-8", timeout=120, env={**os.environ, "GHA_CHECKS_DIR": gha, **env})
    answer = json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else {}
    return done, answer.get("permissionDecision"), answer.get("permissionDecisionReason", "")


def main() -> int:
    failures = []

    def check(name, ok, detail):
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        if not ok:
            failures.append(name)
            print(f"     {detail}")

    with tempfile.TemporaryDirectory() as gha:
        os.mkdir(os.path.join(gha, "content-checks"))
        runner = os.path.join(gha, "content-checks", "run-content-checks.py")
        with open(runner, "w", encoding="utf-8") as fh:
            fh.write(RUNNER)
        for name, given, denies in CASES:
            done, decision, _ = run(given, gha)
            check(name, done.returncode == 0 and not done.stderr and decision == ("deny" if denies else None),
                  (decision, done.stderr))

        _, _, text = run({"text": f"{LEAD}\n\n> BAD one\n> BAD two\n\n{LEAD}\n\n> BAD one"}, gha)
        check("the refusal names each finding once",
              [line for line in text.splitlines() if line.startswith("- ")]
              == ["- `check-avoided-words`: reword BAD one", "- `check-avoided-words`: reword BAD two"], text)

        _, _, text = run({"text": f"{LEAD}\n\n> " + "\n> ".join(f"BAD {name}" for name in NAMES)}, gha)
        check("each of the seven checks runs, and every finding shows",
              all(f"- `{name}`: reword BAD {name}" in text for name in NAMES), text)
        done, decision, _ = run({"text": f"{LEAD}\n\n> CRASH"}, gha)
        check("a check that breaks passes the post and says so",
              (done.returncode, decision) == (0, None) and "check-avoided-words did not run" in done.stderr, done.stderr)

        with tempfile.TemporaryDirectory() as mine:
            def git(*args):
                return subprocess.run(["git", "-C", mine, "-c", "user.name=x", "-c", "user.email=x", *args],
                                      check=True, capture_output=True, encoding="utf-8", timeout=30).stdout
            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "mine")
            _, decision, _ = run(CASES[0][1], gha, GIT_DIR=os.path.join(mine, ".git"))
            check("an inherited GIT_DIR gets no commit",
                  decision == "deny" and git("log", "--format=%s").split() == ["mine"], (decision, git("log", "--format=%s")))

        with open(runner + ".broken", "w", encoding="utf-8"):
            pass
        done, decision, _ = run(CASES[0][1], gha)
        check("a check that cannot run passes the post and says so",
              (done.returncode, decision) == (0, None) and "content-checks did not run: broken" in done.stderr, done.stderr)
        done, decision, _ = run(CASES[0][1], os.path.join(gha, "missing"))
        check("no gha checkout passes the post and says so",
              (done.returncode, decision) == (0, None) and "could not be fetched" in done.stderr, done.stderr)
    print(f"{len(CASES) + 6 - len(failures)} passed, {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

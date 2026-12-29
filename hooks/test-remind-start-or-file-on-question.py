"""Test the remind-start-or-file-on-question hook.

Run:  python3 hooks/test-remind-start-or-file-on-question.py hooks/remind-start-or-file-on-question.py
"""
import json
import os
import subprocess
import sys

if len(sys.argv) < 2:
    sys.exit(f"Usage: python3 {sys.argv[0]} <path-to-hook>")
HOOK = sys.argv[1]
if not os.path.isfile(HOOK):
    sys.exit(f"FATAL: hook not found at {HOOK}")


def run(prompt=None, raw=None):
    stdin = raw if raw is not None else json.dumps({"prompt": prompt})
    p = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"FATAL: hook exited {p.returncode}\n{p.stderr.strip()}")
    if '"decision"' in p.stdout or "block" in p.stdout.lower():
        sys.exit(f"FATAL: block-shaped output\n{p.stdout}")
    return "REMIND" if p.stdout.strip() else "silent"


REMIND = [
    "Should we move the helper into the shared package?",
    "how should we handle the stale freeze cache",
    "Is it worth adding a check for this?",
    "What do you think about splitting the page?",
    "Can we make the slide automatic",
    "Tell me whether we should use a hook here.",
    "Should the hook warn on this?",
    "How about we split the page?",
    "Is it a good idea to merge these?",
    "Do you recommend adding a check?",
    "Fix the bug. What do you think happened?",
    "What's the best way to test this hook?",
    # "again" alone is not a recurrence question, so this still reminds.
    "Can we run the tests again?",
    "Can we add a recurring job for this?",
]
SILENT = [
    "Please fix the failing test in foo.py and rerun the suite.",
    "Add a reminder hook for this rule and open a PR.",
    "Here is the text:\n```\nshould we do it?\n```\nplease summarize it now",
    "> should we do it?\nSummarize the quote above for me",
    "Explain what `should we` means in this changelog entry.",
    "<system-reminder>how should we do this</system-reminder> run the tests again",
    # Preventing an agent mistake from recurring is owed under UMS (2026-11-24).
    "how can we prevent this mistake from recurring?",
    "How should we stop that from happening again?",
]
wrong = 0
for p in REMIND:
    v = run(p)
    wrong += v != "REMIND"
    print(f"  {v:<7} should remind: {p[:60]}")
for p in SILENT:
    v = run(p)
    wrong += v != "silent"
    print(f"  {v:<7} should be silent: {p[:60]!r}")
for desc, raw in [("empty stdin", ""), ("non-JSON", "not json"), ("list payload", "[1, 2]"),
                  ("non-string prompt", json.dumps({"prompt": 5}))]:
    v = run(raw=raw)
    wrong += v != "silent"
    print(f"  {v:<7} fails open and silent: {desc}")
def output(prompt):
    return subprocess.run([sys.executable, HOOK], input=json.dumps({"prompt": prompt}),
                          capture_output=True, text=True).stdout


for prompt in ["Can we render the decks in CI?", "could we drop the cache step"]:
    ok = "can and should we" in output(prompt)
    wrong += not ok
    print(f"  {'ok' if ok else 'WRONG':<7} can-we asks feasibility and a recommendation: {prompt}")
ok = "can and should we" not in output("Should we drop the cache step?")
wrong += not ok
print(f"  {'ok' if ok else 'WRONG':<7} should-we keeps the plain reminder")

RELAY = ('<coordinator-relay>\n<relay from="coordinator">\n<cited id="cmsg_1" author="user" name="Ezra">\n'
         "  &lt;!-- reply 1 --&gt;\n  &gt; Should they move to the shared theme?\n  \n  {}\n</cited>\n"
         "<note>{}</note>\n</relay>\n</coordinator-relay>")
WAKE = ('<wake reason="mention"><message trigger="true" from="human" trust="principal" author="Ezra">'
        "{}</message></wake>")
FILE_ONLY = [
    "yes, file it",
    "no, file it instead",
    "Could you file it?",
    "can you please file an issue?",
    "Please file it?",
    "file it and label it P3",
    "file it and also label it P3",
    "file an issue about fonts and colors",
    "File an issue for that.",
    "file an issue to fix the typo",
    "just file issues for both",
    "file it, but don't start it",
    "file it. do not start it yet",
    "file it, not start it",
    "file it and do not ever start it",
    "File a follow-up issue.",
    "you should file one issue per page",
    "file it. Start the lds page next.",
    "yes, file it. Make it P3.",
    "file it. Do the lds PR next.",
    "yes, file it. Get back to the lds deck.",
    # The 2026-12-29 message, as a thread and as the coordinator received it.
    RELAY.format("yes, file it", "Please file an rme issue."),
    WAKE.format("&gt; I recommend yes.\n\nyes, file it"),
]
NOT_FILE_ONLY = [
    "file it and start it now",
    "file it, then fix it",
    "File an issue. Then open a PR for it.",
    "file it and go ahead and implement it",
    "file it and address it",
    "file it and take care of it",
    "file it and get started",
    "file it and start moving the figures",
    "yes, file it and move the figures",
    "file that, then rewrite the page",
    "file issues and send PRs",
    "file an issue and a PR for it",
    "should we file it?",
    "so, file it?",
    "Could you file it and fix it?",
    "file it and go ahead and write the page",
    "don't file it",
    "> file it\nwhat did that mean",
    "Add a new file for this.",
    "Rename the file it reads.",
    "Fix the CSS file that breaks the deck.",
    "There's a config file that sets the theme; change it to teal.",
    "never file it",
    "No need to file it.",
    "I don't want to file it.",
    "```\nfile it\n```\nwhat did that mean",
    RELAY.format("carry on", "Please file it."),
]
for prompts, want in ((FILE_ONLY, True), (NOT_FILE_ONLY, False)):
    for prompt in prompts:
        ok = ("file-only" in output(prompt)) == want
        wrong += not ok
        print(f"  {'ok' if ok else 'WRONG':<7} file-only {'reminds' if want else 'silent'}: {prompt[-60:]!r}")
answered = output(RELAY.format("yes, file it", "Should we move the files?"))
ok = "File-only reminder" in answered and "Start-or-file reminder" not in answered
wrong += not ok
print(f"  {'ok' if ok else 'WRONG':<7} an answered question gets the file-only reminder alone")
print("FAIL" if wrong else "ok")
sys.exit(1 if wrong else 0)

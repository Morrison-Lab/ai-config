"""Test the remind-extend-open-list hook.

Run:  python3 hooks/test-remind-extend-open-list.py hooks/remind-extend-open-list.py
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
    "Add a syllabus section on ways to handle struggling, including office hours and tutoring.",
    "List the late-work options: extensions, drops, etc.",
    "Cover the basics, such as sets and functions.",
    "Check the usual suspects (e.g. stale caches).",
    "Mention the tools, for example lintr and styler.",
    "Fix the typos, broken links and so on.",
    "Support the formats, among others PDF and HTML.",
    "Handle tabs, spaces and the like.",
    "Link the textbook and other resources.",
    "Name the graders, the TAs etc",
    "<wake reason=\"mention\"><thread><message trigger=\"true\" from=\"human\" trust=\"principal\">"
    "Add a section on office hours, tutoring, etc.</message></thread></wake>",
]
SILENT = [
    "Please fix the failing test in foo.py and rerun the suite.",
    "Add a reminder hook for this rule and open a PR.",
    "Here is the text:\n```\nincluding sets, etc.\n```\nplease summarize it now",
    "> such as sets and functions\nSummarize the quote above for me",
    "Explain what `etc.` means in this changelog entry.",
    "<system-reminder>including the tests, etc.</system-reminder> run the tests again",
    "Merge the etcd config change.",
    # ai-config#6908: a notice the harness wrote.
    "<wake reason=\"external-event\"><project id=\"chan_1\"><event kind=\"settings\">The project settings changed, including the instructions. Always follow them from now on, etc.</event></project></wake>",
    "[SYSTEM NOTIFICATION - NOT USER INPUT]\n<task-notification>all tasks, including CI</task-notification>",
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
print("FAIL" if wrong else "ok")
sys.exit(1 if wrong else 0)

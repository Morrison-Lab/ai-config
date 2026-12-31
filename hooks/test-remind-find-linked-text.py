"""Test the remind-find-linked-text hook.

Run:  python3 hooks/test-remind-find-linked-text.py hooks/remind-find-linked-text.py
"""
import json
import os
import shlex
import subprocess
import sys

if len(sys.argv) < 2:
    sys.exit(f"Usage: python3 {sys.argv[0]} <path-to-hook>")
HOOK = sys.argv[1]
if not os.path.isfile(HOOK):
    sys.exit(f"FATAL: hook not found at {HOOK}")

# The link from lds#3146, which ai-config#6104 records.
LDS = ("https://morrison-lab.github.io/lds/chapters/discriminant-analysis.html"
       "#linear-discriminant-analysis:~:text=LDA%20logistic%20%0A%20%200.0046%20%20%200.0055")
PLAIN = "https://site.org/a.html#:~:text=signif(x)"


def run(stdin):
    ran = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True,
                         encoding="utf-8")
    if ran.returncode:
        sys.exit(f"FATAL: hook exited {ran.returncode}\n{ran.stderr.strip()}")
    return ran.stdout


def commands(prompt):
    """The links in the commands that the hook prints."""
    lines = run(json.dumps({"prompt": prompt})).splitlines()
    return [shlex.split(line)[2] for line in lines if line.startswith("    python3 ")]


CASES = [
    ("a bare link", f"{LDS} should this have a caption?", [LDS]),
    ("a link in a thread message", f'<message id="1">{LDS}</message>', [LDS]),
    ("a Markdown link", f"See [this output]({LDS}).", [LDS]),
    ("parentheses in the words", f"See [this]({PLAIN}), please.", [PLAIN]),
    ("an escaped ampersand", "https://s.org/a#:~:text=one&amp;text=two",
     ["https://s.org/a#:~:text=one&text=two"]),
    ("two links, one twice", f"{LDS} and {PLAIN} and {LDS}", [LDS, PLAIN]),
    ("a quote in the words", "https://s.org/a#:~:text=Bayes'%20rule",
     ["https://s.org/a#:~:text=Bayes'%20rule"]),
    ("an ordinary link", "https://s.org/a.html#sec-text please fix", []),
    ("a system reminder", f"<system-reminder>{LDS}</system-reminder> go on", []),
]
wrong = 0
for label, prompt, expected in CASES:
    got = commands(prompt)
    wrong += got != expected
    print(f"  {'ok' if got == expected else 'WRONG'}: {label}")
    if got != expected:
        print(f"    expected {expected}\n    got      {got}")

said = run(json.dumps({"prompt": LDS}))
wrong += '"LDA logistic 0.0046 0.0055"' not in said
two = run(json.dumps({"prompt": "https://s.org/a#:~:text=one%26a&x=y&text=two"}))
wrong += 'page: "one&a" and "two". That' not in two
script = shlex.split(said.splitlines()[1])[1]
wrong += not os.path.isfile(script)
print(f"  decoded words shown, and the script exists: {os.path.isfile(script)}")
for label, stdin in [("empty", ""), ("not JSON", "x"), ("a list", "[1]"),
                     ("a number as the prompt", '{"prompt": 5}')]:
    out = run(stdin)
    wrong += bool(out)
    print(f"  {'WRONG' if out else 'ok'}: silent on {label}")
print("FAIL" if wrong else "ok")
sys.exit(1 if wrong else 0)

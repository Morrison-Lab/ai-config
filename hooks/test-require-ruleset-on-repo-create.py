"""Test the require-ruleset-on-repo-create guard.

Run: python3 hooks/test-require-ruleset-on-repo-create.py hooks/require-ruleset-on-repo-create.py

The trigger is assembled from pieces so this file's own text never contains it
as one token (the guard inspects Bash command text).
"""
import json
import subprocess
import sys

HOOK = sys.argv[1]
C = "gh repo " + "create"
APPLY = "examples/branch-rulesets/apply-all.sh"
PAGES = " && gh api -X POST repos/Morrison-Lab/x/pa" + "ges -f 'source[branch]=gh-pages'"

BLOCK = [
    (C + " Morrison-Lab/answer-space --public", "the incident: plain create"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qwt --private", "template create"),
    ("cd /tmp && " + C + " Morrison-Lab/x", "create after cd"),
    ("GH_TOKEN=t " + C + " Morrison-Lab/x", "leading env assignment"),
    (C + " Morrison-Lab/x && " + APPLY + " Morrison-Lab/x", "applier without --apply (dry run)"),
    (C + " Morrison-Lab/x && " + APPLY + " --apply other", "applier names another repo"),
    (C + " Morrison-Lab/x && " + APPLY + " --apply", "applier names no repo"),
    (C + " Morrison-Lab/x && gh api repos/Morrison-Lab/x/rulesets", "ruleset READ is not a write"),
    (C + " Morrison-Lab/x && gh api -X POST repos/Morrison-Lab/y/rulesets --input r.json",
     "ruleset write to another repo"),
    (C, "create with no name (interactive)"),
    (C + " -d 'a desc' Morrison-Lab/x", "value flag before the name"),
    ("bash -c '" + C + " Morrison-Lab/x'", "create wrapped in bash -c"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qwt && " + APPLY + " --apply x=qwt",
     "the data571 incident: site template, ruleset, no Pages"),
    (C + " Morrison-Lab/x --template=Morrison-Lab/qbt && " + APPLY + " --apply x",
     "site template in = form, no Pages"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qwt && " + APPLY + " --apply x"
     " && gh api repos/Morrison-Lab/x/pa" + "ges", "Pages READ is not setup"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qwt && " + APPLY + " --apply x"
     " && gh api -X POST repos/Morrison-Lab/y/pa" + "ges", "Pages for another repo"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qwt && " + APPLY + " --apply x"
     " && gh api -X POST repos/Morrison-Lab/x/pa" + "ges", "empty Pages write sets nothing"),
]

ALLOW = [
    (C + " Morrison-Lab/x --public && " + APPLY + " --apply x", "applier by short name"),
    (C + " Morrison-Lab/x && " + APPLY + " --apply Morrison-Lab/x", "applier by full name"),
    (C + " Morrison-Lab/x && bash " + APPLY + " --apply x", "applier through bash"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qwt --clone && cd x && "
     ".github/scripts/apply-rulesets.sh" + PAGES, "template's own applier, with Pages"),
    (C + " Morrison-Lab/x && gh api -X POST repos/Morrison-Lab/x/rulesets --input r.json",
     "direct ruleset POST"),
    (C + " --help", "help is not a create"),
    ("bash -c '" + C + " Morrison-Lab/x && " + APPLY + " --apply x'", "bash -c with applier"),
    ("echo '" + C + " Morrison-Lab/x'", "quoted in echo"),
    ("grep -n '" + C + "' notes.md", "quoted in grep"),
    ("gh repo view Morrison-Lab/x", "other gh repo subcommand"),
    ("ls", "unrelated"),
    (C + " Morrison-Lab/x --template Morrison-Lab/rpt && " + APPLY + " --apply x",
     "package template needs no Pages"),
]


def run(payload):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                         capture_output=True, text=True, check=False)
    return '"deny"' in out.stdout


def bash(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


def context(payload):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                         capture_output=True, text=True, check=False)
    return "configure-repo" in out.stdout


# An allowed create hands off to configure-repo (2026-12-09, dsa and afl);
# anything else that is allowed carries no such context.
HANDOFF = [ALLOW[0], ALLOW[3]]
NO_HANDOFF = [ALLOW[5], ALLOW[7], ALLOW[10]]


fails = 0
for cmd, why in BLOCK:
    if not run(bash(cmd)):
        fails += 1
        print(f"FAIL (should block): {why}: {cmd}")
for cmd, why in ALLOW:
    if run(bash(cmd)):
        fails += 1
        print(f"FAIL (should allow): {why}: {cmd}")
if not run({"tool_name": "mcp__github__create_repository",
            "tool_input": {"name": "x", "organization": "Morrison-Lab"}}):
    fails += 1
    print("FAIL (should block): MCP create_repository")
if run({"tool_name": "mcp__github__get_me", "tool_input": {}}):
    fails += 1
    print("FAIL (should allow): unrelated MCP tool")

for cmd, why in HANDOFF:
    if not context(bash(cmd)):
        fails += 1
        print(f"FAIL (should name configure-repo): {why}: {cmd}")
for cmd, why in NO_HANDOFF:
    if context(bash(cmd)):
        fails += 1
        print(f"FAIL (should add no context): {why}: {cmd}")

total = len(BLOCK) + len(ALLOW) + 2 + len(HANDOFF) + len(NO_HANDOFF)
print(f"{total - fails} of {total} passed")
sys.exit(1 if fails else 0)

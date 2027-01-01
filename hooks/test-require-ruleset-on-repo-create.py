"""Test the require-ruleset-on-repo-create guard.

Run: python3 hooks/test-require-ruleset-on-repo-create.py hooks/require-ruleset-on-repo-create.py

The trigger is assembled from pieces so this file's own text never contains it
as one token (the guard inspects Bash command text).
"""
import json
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from hook_list import read_hook_list  # noqa: E402
from findbash import native_bash  # noqa: E402

HOOK = sys.argv[1]
C = "gh repo " + "create"
APPLY = "examples/branch-rulesets/apply-all.sh"
# The refusals name the applier by the path it has on this machine (ai-config#6691).
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(HOOK)))
APPLIER = shlex.quote(PLUGIN_ROOT.replace(os.sep, "/") + "/" + APPLY)
ORG = "gh api orgs/Morrison-Lab/repos"
GEN = "gh api repos/Morrison-Lab/qmt/generate"
SITE = C + " Morrison-Lab/x --template Morrison-Lab/qwt"
OWN = " && .github/scripts/apply-rulesets.sh"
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
    (ORG + " -f name=x", "API create in an org, POST implied by the field"),
    (ORG + " -X POST --input body.json", "API create with the name in a body"),
    ("gh api -XPOST /user/repos -fname=x", "API create for the user, attached flags"),
    ("gh api --method=POST https://api.github.com/orgs/Morrison-Lab/repos --field=name=x",
     "API create by full URL, = flags"),
    (GEN + " -f owner=Morrison-Lab -f name=x", "API create from a template"),
    (ORG + " -f name=x && " + APPLY + " --apply x", "API create, even with the applier"),
    (GEN + " -f owner=Morrison-Lab -f name=x" + OWN + " Morrison-Lab/x",
     "API template create, even with the template's applier"),
    ('gh api "repos/$T/generate" -f name=x', "API template create, template in one variable"),
    ('gh api "repos/${T}/generate" -f name=x', "API template create, template in braces"),
    ("gh api graphql -f query='mutation{createRepository(input:{name:\"x\"}){id}}'" + OWN,
     "GraphQL create, even with the template's applier"),
    ("gh api -X POST 'orgs/Morrison-Lab/repos?x=1' -f name=x", "API create with a query string"),
    ("gh api graphql -f query='mutation{createRepository(input:{name:\"x\"}){clientMutationId}}'",
     "GraphQL create"),
    ("gh api 'graphql?x=1' -f query='mutation{createRepository(input:{name:\"x\"}){id}}'",
     "GraphQL create with a query string"),
    ("gh api graphql -f query='mutation{cloneTemplateRepository(input:{name:\"x\"}){clientMutationId}}'",
     "GraphQL create from a template"),
    ("gh api https://api.github.com/graphql -f query='mutation{createRepository(input:{name:\"x\"})"
     "{clientMutationId}}'", "GraphQL create by full URL"),
    (C + " x && " + APPLY + " --apply x", "a bare name lands in the user's account"),
    (C + " x && gh api -X POST repos/Morrison-Lab/x/rulesets --input r.json",
     "a bare name, ruleset written in the organization"),
    (C + " x" + OWN + " Morrison-Lab/x", "a bare name, the template's applier in the organization"),
    (C + " someone/x && " + APPLY + " --apply x", "another owner, applier looks in the organization"),
    (C + " Morrison-Lab/x" + OWN, "the template's applier names no repository"),
    (C + " Morrison-Lab/x" + OWN + " --yes Morrison-Lab/other", "the template's applier names another"),
    (C + " Morrison-Lab/x && " + APPLY + " --apply Morrison-Lab/x", "the applier takes bare names"),
    (C + " me/me && " + C + " me/x && " + APPLY + " --org me --apply x",
     "a repository named like its owner, which only --org names"),
    (C + " Morrison-Lab/x && gh api repos/Morrison-Lab/y/issues -f title=later"
     " -f body='To do: gh api -X POST repos/Morrison-Lab/x/rulesets'", "ruleset path in an issue's text"),
    (C + ' "Morrison-Lab/$NAME" && ' + APPLY + ' --apply "$name"', "two variables that differ in case"),
    (C + ' "Morrison-Lab/${PWD##*/}" && ' + APPLY + ' --apply "${OLDPWD##*/}"',
     "two folder names that differ"),
    (C + ' "${PWD##*/}" && ' + APPLY + ' --apply "${PWD##*/}"', "a folder name with no owner"),
    (C + " Morrison-Lab/x} --private", "a stray brace after the name"),
    (C + ' "x)"', "a stray parenthesis after a bare name"),
    (C + " a\0b/c", "a NUL character in the owner"),
    (C + " -cyp Morrison-Lab/rpt Morrison-Lab/x && " + APPLY + " --apply rpt",
     "applier names the template, -y among the joined flags"),
    (C + ' -d "-tMorrison-Lab/x" Morrison-Lab/y && ' + APPLY + " --apply x",
     "a description that looks like a flag naming the applied repository"),
    ("gh repo new Morrison-Lab/x --public", "the alias of repo create"),
    ("gh.exe repo create Morrison-Lab/x", "the Windows program name"),
    ("repo=Morrison-Lab/x; " + C + ' "$repo"' + OWN + ' "$repo"', "owner hidden in a variable"),
    (C + " -cp Morrison-Lab/rpt Morrison-Lab/x && " + APPLY + " --apply rpt",
     "applier names the template, joined flags"),
    (C + " Morrison-Lab/x -pMorrison-Lab/qwt && " + APPLY + " --apply x",
     "site template in an attached flag, no Pages"),
    (C + " Morrison-Lab/x --template Morrison-Lab/QWT && " + APPLY + " --apply x",
     "site template in another case, no Pages (ai-config#7044)"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qwt/ && " + APPLY + " --apply x",
     "site template with a trailing slash, no Pages (ai-config#7044)"),
    (C + " Morrison-Lab/x --template=https://github.com/Morrison-Lab/qbt.git && " + APPLY + " --apply x",
     "site template by clone URL, no Pages"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qet && " + APPLY + " --apply x",
     "extension template, which publishes an example page, no Pages (ai-config#7388)"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qmt && " + APPLY + " --apply x",
     "manuscript template, no Pages (ai-config#7388)"),
    ('url="$(' + C + ' Morrison-Lab/x --private)"', "create in a quoted substitution (ai-config#7982)"),
    ("url=`" + C + " Morrison-Lab/x`", "create in backticks (ai-config#7982)"),
    ('out="$(' + ORG + ' -f name=x)"', "API create in a quoted substitution (ai-config#7982)"),
    ("timeout 60 " + C + " Morrison-Lab/x", "create behind a wrapper with an argument"),
]

ALLOW = [
    (C + " Morrison-Lab/x --public && " + APPLY + " --apply x", "applier by short name"),
    (C + " other/x && " + APPLY + " --org other --apply x", "applier for another organization"),
    (C + " Morrison-Lab/x && bash " + APPLY + " --apply x", "applier through bash"),
    (SITE + " --clone && cd x" + OWN + " --yes Morrison-Lab/x" + PAGES,
     "template's own applier, with Pages"),
    (C + " Morrison-Lab/x && gh api -X POST repos/Morrison-Lab/x/rulesets --input r.json",
     "direct ruleset POST"),
    (C + " Morrison-Lab/x && gh api -X POST https://api.github.com/repos/Morrison-Lab/x/rulesets --input r.json",
     "direct ruleset POST by full URL"),
    (C + " Morrison-Lab/x && gh api -X POST /repos/Morrison-Lab/x/rulesets --input r.json",
     "direct ruleset POST with a leading slash"),
    (C + " Morrison-Lab/x --clone && cd x" + OWN + " Morrison-Lab/x 2>&1 | tail -5",
     "template's own applier, output piped"),
    (C + " Morrison-Lab/x" + OWN + " Morrison-Lab/x >/dev/null", "output discarded"),
    (C + " Morrison-Lab/x" + OWN + " Morrison-Lab/x &> log.txt", "output to a file"),
    (C + " -cp Morrison-Lab/rpt Morrison-Lab/x && " + APPLY + " --apply x", "joined flags"),
    (C + " Morrison-Lab/213 && " + APPLY + " --apply 213 > log.txt", "a name that is a number"),
    (C + ' "$owner/$name" && ' + APPLY + ' --org "$owner" --apply "$name"', "owner and name in variables"),
    (C + ' "${ORG:-Morrison-Lab}/x"' + OWN + ' "${ORG:-Morrison-Lab}/x"', "owner with a shell default"),
    (C + ' "Morrison-Lab/$name" && ' + APPLY + ' --apply "$name"', "name in a variable"),
    (C + " morrison-lab/X && " + APPLY + " --apply x", "a literal name in another case"),
    (C + ' "Morrison-Lab/${PWD##*/}" && ' + APPLY + ' --apply "${PWD##*/}"', "the folder's name"),
    (C + ' "Morrison-Lab/${PWD##*/}"' + OWN + ' "Morrison-Lab/${PWD##*/}"',
     "the folder's name, template applier"),
    (C + ' "Morrison-Lab/$(basename ~/x)" && ' + APPLY + ' --apply "$(basename ~/x)"',
     "a name from a command that holds a slash"),
    (C + ' "Morrison-Lab/${PWD##*/}" && gh api -X POST "repos/Morrison-Lab/${PWD##*/}/rulesets"'
     " --input r.json", "the folder's name, direct ruleset POST"),
    (C + ' "Morrison-Lab/$(basename "$PWD")" --template Morrison-Lab/qwt && ' + APPLY
     + ' --apply "$(basename "$PWD")" && gh api -X POST "repos/Morrison-Lab/$(basename "$PWD")/pa'
     "ges\" -f 'source[branch]=gh-pages'", "the folder's name from a command, with Pages"),
    (C + ' -d "-t summary" Morrison-Lab/x && ' + APPLY + " --apply x",
     "a description that looks like a flag"),
    (C + ' "morrison-lab/$name" && ' + APPLY + ' --apply "$name"', "a literal owner in another case"),
    (C + " Morrison-Lab/x && bash -euo pipefail " + APPLY + " --apply x",
     "applier through bash with an option that takes a value"),
    (C + " --help", "help is not a create"),
    ("bash -c '" + C + " Morrison-Lab/x && " + APPLY + " --apply x'", "bash -c with applier"),
    ("echo '" + C + " Morrison-Lab/x'", "quoted in echo"),
    ("grep -n '" + C + "' notes.md", "quoted in grep"),
    ("gh repo view Morrison-Lab/x", "other gh repo subcommand"),
    ("ls", "unrelated"),
    (C + " Morrison-Lab/x --template Morrison-Lab/rpt && " + APPLY + " --apply x",
     "package template needs no Pages"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qet && " + APPLY + " --apply x" + PAGES,
     "extension template, with Pages"),
    (C + " Morrison-Lab/x --template Morrison-Lab/qmt && " + APPLY + " --apply x" + PAGES,
     "manuscript template, with Pages"),
    (C + " Morrison-Lab/x --template Morrison-Lab/rpt && env bash /plugin/" + APPLY
     + " --org Morrison-Lab --apply x=rpt", "the form a brief gives (ai-config#6691)"),
    (C + " other/x && bash " + APPLY + " --org other --apply x", "another organization through bash"),
    ("gh api graphql -f query='{viewer{login}} # repos'", "a GraphQL read"),
    ("gh api graphql -f query='{repository(name:\"createRepository\"){id}}'",
     "a GraphQL read that names the mutation"),
    ("gh api graphql -f b='a mutation such as createRepository(' -f query='mutation($b:String!)"
     "{addComment(input:{body:$b}){clientMutationId}}'", "a comment variable about the mutation"),
    ("gh api graphql -f query='mutation{addComment(input:{body:\"see createRepository(\"})"
     "{clientMutationId}}'", "a comment string about the mutation"),
    (SITE + " && " + APPLY + " --apply x && gh api -XPOST repos/Morrison-Lab/x/pa" + "ges -f 'source[branch]=gh-pages'",
     "Pages write with an attached method"),
    (SITE + " && " + APPLY + " --apply x && gh api repos/Morrison-Lab/x/pa" + "ges -f 'source[branch]=gh-pages'",
     "Pages write by gh's default method"),
    (C + " https://github.com/Morrison-Lab/x && " + APPLY + " --apply x", "create by URL"),
    (C + " https://github.com/Morrison-Lab/x.git && " + APPLY + " --apply x", "create by clone URL"),
    (C + " https://github.com/Morrison-Lab/x/ && " + APPLY + " --apply x", "URL with a final slash"),
    (C + " git@github.com:Morrison-Lab/x.git && " + APPLY + " --apply x", "create by SSH URL"),
    (C + " github.com/Morrison-Lab/x && gh api -X POST repos/Morrison-Lab/x/rulesets --input r.json",
     "create by HOST/OWNER/REPO"),
    (ORG + " --paginate", "listing an org's repositories"),
    (ORG + " -X GET -f per_page=100", "listing with a query field"),
    ("gh api repos/Morrison-Lab/x/issues -f title=repos", "another API write"),
    ("echo '" + ORG + " -f name=x'", "API create quoted in echo"),
    ('url="$(' + C + ' Morrison-Lab/x)" && ' + APPLY + " --apply x",
     "applier after a create in a quoted substitution (ai-config#7982)"),
    (C + ' Morrison-Lab/x && out="$(' + APPLY + ' --apply x)"',
     "applier in a quoted substitution (ai-config#7982)"),
    (C + " Morrison-Lab/`basename ~/x` && " + APPLY + " --apply `basename ~/x`",
     "name from backticks that hold a slash"),
    ("echo 'x $(" + C + " Morrison-Lab/x)'", "create in a single-quoted substitution is text"),
]


def output(payload, cloud="false"):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                         capture_output=True, encoding="utf-8", errors="replace", check=False,
                         env={**os.environ, "CLAUDE_CODE_REMOTE": cloud})
    return out.stdout


def reason_text(payload, cloud="false"):
    return json.loads(output(payload, cloud))["hookSpecificOutput"]["permissionDecisionReason"]


def run(payload):
    return '"deny"' in output(payload)


# A refusal has to name the owner, or following it creates the repository elsewhere.
MESSAGES = [
    (ORG + " -f name=x", "gh repo create <owner>/<name> "),
    (C + " x && " + APPLY + " --apply x", "gh repo create <owner>/x "),
    (C + " other/x", "apply-rulesets.sh other/x"),
    (C + ' "$repo"', "gh repo create <owner>/<name> "),
    (C + " other/x", "--org other --apply x"),
    (C + ' "${REPO%/*}/x"', "--org ${REPO%/*} --apply x"),
    (SITE + " && " + APPLY + " --apply x", "repos/Morrison-Lab/x/pages"),
    # ai-config#6947: one refusal names both missing steps.
    (SITE, "without naming its owner and applying a branch ruleset"),
    (SITE, "with no Pages setup in the same command"),
    (C + " other/x", f"{APPLIER} --org other --apply x"),
    (ORG + " -f name=x", f"{APPLIER} --org <owner> --apply <name>"),
]


def bash(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


def context(payload):
    return "configure-repo" in output(payload)


# An allowed create hands off to configure-repo (2026-12-09, dsa and afl);
# anything else that is allowed carries no such context.
HANDOFF = [ALLOW[0], ALLOW[3]]
NO_HANDOFF = [(C + " --help", "help"), ("echo '" + C + " Morrison-Lab/x'", "quoted"),
              ("ls", "unrelated")]


fails = 0
for cmd, why in BLOCK:
    if not run(bash(cmd)):
        fails += 1
        print(f"FAIL (should block): {why}: {cmd}")
for cmd, why in ALLOW:
    if run(bash(cmd)):
        fails += 1
        print(f"FAIL (should allow): {why}: {cmd}")
MCP_BLOCK = ["mcp__github__create_repository", "mcp__github-local__create_repository",
             "mcp__plugin_github_github__create_repository"]
MCP_ALLOW = ["mcp__github__get_me", "mcp__github-local__create_branch"]
for tool in MCP_BLOCK:
    if not run({"tool_name": tool, "tool_input": {"name": "x", "organization": "Morrison-Lab"}}):
        fails += 1
        print(f"FAIL (should block): {tool}")
for tool in MCP_ALLOW:
    if run({"tool_name": tool, "tool_input": {}}):
        fails += 1
        print(f"FAIL (should allow): {tool}")

# ai-config#6997: in the PowerShell tool every create is refused, chained or not.
PS_BLOCK = [
    (C + " Morrison-Lab/x --private", "plain create"),
    (C + " Morrison-Lab/x && " + APPLY + " --apply x", "a chained create"),
    ("$url = " + C + " Morrison-Lab/x --private", "assigned to a variable"),
    ("$url=" + C + " Morrison-Lab/x", "assigned with no spaces"),
    ("${url} = " + C + " Morrison-Lab/x", "assigned to a braced variable"),
    ("[string] $url = " + C + " Morrison-Lab/x", "assigned after a type and a space"),
    ("[string[]]$r.urls[0] += " + C + " Morrison-Lab/x", "added to an element of a property"),
    ("$x = [string]$y = " + C + " Morrison-Lab/x", "assigned twice"),
    ("$x[(1)] = " + C + " Morrison-Lab/x", "assigned to a computed element"),
    ("$x.f(1) += " + C + " Morrison-Lab/x", "added to a method's result"),
    ("Return $x = " + C + " Morrison-Lab/x", "assigned in a return"),
    ("$x = . gh.exe repo create Morrison-Lab/x", "assigned from the dot operator"),
    ("& C:/tools/gh.exe repo create Morrison-Lab/x", "by a path with forward slashes"),
    ("/usr/bin/gh repo create Morrison-Lab/x", "by a Linux path"),
    ("cd D:\\GH\\; " + C + " Morrison-Lab/x", "after a path that ends in a backslash"),
    ("try {" + C + " Morrison-Lab/x} catch { throw }", "in a try block"),
    ('& "C:\\Program Files\\GitHub CLI\\gh.exe" repo create Morrison-Lab/x', "by the call operator"),
    ("$repo = " + ORG + " -X POST -f name=x", "API create"),
    ("$repo = " + ORG + " `\n  -X POST `\r\n  -f name=x", "API create over lines"),
    ('bash.exe -c "' + C + ' Morrison-Lab/x"', "through bash"),
    ('& "C:\\Program Files\\Git\\bin\\bash.exe" -lc "' + C + ' Morrison-Lab/x"', "through bash by its path"),
    ("# don't stop\n" + C + " Morrison-Lab/x", "after a comment with an apostrophe"),
    ("<# don't #> " + C + " Morrison-Lab/x", "after a block comment with an apostrophe"),
    ("$b = @\"\nit's\n\"@\n" + C + " Morrison-Lab/x", "after a here-string with an apostrophe"),
    ("$b = 'it''s'; " + C + " Morrison-Lab/x", "after a doubled quote"),
    ("if ($ok) { " + C + " Morrison-Lab/x }", "in an if block"),
    ("GH.EXE repo create Morrison-Lab/x", "the program name in capitals"),
]
PS_ALLOW = [
    ('gh pr create --title "Deny every create (' + C + ')" --body-file b.md', "in a title"),
    ('gh issue comment 5 --body "The hook (' + C + ') is not strict enough"', "in a comment"),
    ('Select-String -Pattern "gh api|' + C + '" -Path notes.md', "in a search pattern"),
    ('git commit -m "Fix the hook\n' + C + ' is refused now"', "at a line start in a message"),
    ("$body = @'\n" + C + " Morrison-Lab/x\n'@", "in a here-string"),
    ('"' + C + ' Morrison-Lab/x"', "a string that is printed"),
    ('Write-Output "say `"' + C + ' x`" now"', "between escaped quotes"),
    ("# " + C + " Morrison-Lab/x", "in a comment"),
    ('bash -c "' + C + " Morrison-Lab/x && " + APPLY + ' --apply x"', "a full chain through bash"),
    (C + " --help", "help"),
    (ORG + " --paginate", "listing repositories"),
    ("g`\nh repo create Morrison-Lab/x", "a name broken over lines, which PowerShell does not join"),
    ("", "an empty command"),
]


def pwsh(cmd):
    return {"tool_name": "PowerShell", "tool_input": {"command": cmd}}


for cases, refused in ((PS_BLOCK, True), (PS_ALLOW, False)):
    for cmd, why in cases:
        if run(pwsh(cmd)) != refused:
            fails += 1
            print(f"FAIL (PowerShell, should {'block' if refused else 'allow'}): {why}: {cmd}")
if not context(pwsh(PS_ALLOW[8][0])):
    fails += 1
    print("FAIL: a chained create through bash in PowerShell gets no configure-repo hand-off")

# The hook only runs on the tools hooks.json sends it, so the matcher is tested too.
groups = read_hook_list(os.path.join(os.path.dirname(HOOK), "hooks.json"))["hooks"]["PreToolUse"]
matchers = [g["matcher"] for g in groups
            if any(h.get("script") == "require-ruleset-on-repo-create.py" for h in g["hooks"])]
MUST_REACH = MCP_BLOCK + ["Bash", "PowerShell"]
for tool in MUST_REACH:
    if not any(re.fullmatch(m, tool) for m in matchers):
        fails += 1
        print(f"FAIL (hooks.json never sends the hook): {tool}")

# ai-config#6691: every refusal names the applier beside the hook by its full path.
ROOT = os.path.dirname(os.path.dirname(os.path.realpath(HOOK)))
FULL_APPLY = shlex.quote(os.path.join(ROOT, *APPLY.split("/")).replace(os.sep, "/"))
REFUSALS = [(bash(cmd), text) for cmd, text in MESSAGES]
REFUSALS += [(call, FULL_APPLY) for call in (
    bash(C + " other/x"), bash(ORG + " -f name=x"), pwsh(PS_BLOCK[0][0]), {"tool_name": MCP_BLOCK[0]},
    bash(SITE + " && " + APPLY + " --apply x"))]
REFUSALS.append(({"tool_name": MCP_BLOCK[0]}, "--org <owner> --apply <name>"))
REFUSALS.append((pwsh(PS_BLOCK[0][0]), "Run it in the Bash tool"))
for payload, text in REFUSALS:
    if text not in reason_text(payload):
        fails += 1
        print(f"FAIL (refusal should say {text!r}): {payload}")

# The chain the Pages refusal prints must itself pass, wait for the gh-pages
# branch before turning Pages on, and match the guide (ai-config#6947).
reason = reason_text(bash(SITE))
# A cloud session's refusals go into a brief for another computer (ai-config#6691).
cloud_reasons = [reason_text(payload, "true")
                 for payload in (bash(SITE), bash(ORG + " -f name=x"), {"tool_name": MCP_BLOCK[0]})]
chain = [line[2:] for line in reason.split("The whole chain")[1].splitlines() if line.startswith("  ")]
GUIDE = os.path.join(os.path.dirname(HOOK), "..", "shared", "workflow", "repo-templates.md")
with open(GUIDE, encoding="utf-8") as fh:
    guide = [line.strip() for line in fh]
start = next((i for i, line in enumerate(guide) if line.startswith(C) and line.endswith("&&")), 0)
guide_chain = [line.replace("<name>", "x").replace("<template>", "qwt")
               .replace("<plugin root>/" + APPLY, APPLIER)
               for line in guide[start:start + len(chain)]]
order = [next((i for i, line in enumerate(chain) if text in line), -1)
         for text in (C, "apply-all.sh", "branches/gh-pages", "-X POST", "-X PUT")]
# The guide names the templates that the hook refuses without Pages.
with open(HOOK, encoding="utf-8") as fh:
    pages_templates = re.search(r"^PAGES_TEMPLATES = .*$", fh.read(), re.M).group()
guide_pages = next((line for line in guide if line.startswith("- For a site template")), "")
syntax = subprocess.run([native_bash(), "-n", "-c", "\n".join(chain)], capture_output=True, check=False)


def run_chain(reads_before_branch):
    """Runs the printed chain on a fake `gh`; returns (exit status, branch reads, Pages writes).

    The branch read succeeds from call `reads_before_branch` + 1 on, and the
    Pages POST fails, as GitHub's does, while the branch is missing.
    """
    fakes = """
        reads=0
        sleep() { :; }
        applier() { :; }
        gh() {
          case "$*" in
            *branches/gh-pages*) reads=$((reads + 1)); echo read; [ "$reads" -gt "$MISSES" ] ;;
            *"-X POST"*) echo POST; [ "$reads" -gt "$MISSES" ] ;;
            *"-X PUT"*) echo PUT ;;
          esac
        }
    """
    script = fakes + "\n".join(chain).replace(APPLIER, "applier")
    done = subprocess.run([native_bash(), "-c", script], capture_output=True, text=True, check=False,
                          env={**os.environ, "MISSES": str(reads_before_branch)})
    calls = done.stdout.split()
    return done.returncode, calls.count("read"), [c for c in calls if c != "read"]


late_branch, no_branch = run_chain(2), run_chain(1000)
PRINTED = [
    ("the printed applier is a file on this machine", os.path.isfile(shlex.split(APPLIER)[0])),
    ("a cloud refusal prints no path of its own machine",
     all("<plugin root on the host that runs this>/" + APPLY in r and APPLIER not in r
         for r in cloud_reasons)),
    ("the chain turns Pages on once the branch appears", late_branch == (0, 3, ["POST", "PUT"])),
    ("the chain stops waiting and fails if the branch never appears",
     no_branch[0] != 0 and no_branch[1:] == (8, [])),
    ("the printed chain passes the hook", not run(bash("\n".join(chain)))),
    ("the printed chain counts as a create", context(bash("\n".join(chain)))),
    ("the printed chain is valid bash", syntax.returncode == 0),
    ("the printed chain has every step in order", order == [0, 1, 2, 3, 4]),
    ("the guide's chain matches the printed one", guide_chain == chain),
    ("the guide lists the templates the hook does",
     set(re.findall(r"`(\w+)`", guide_pages)) == set(re.findall(r'"(\w+)"', pages_templates))),
]
for why, passed in PRINTED:
    if not passed:
        fails += 1
        print(f"FAIL: {why}: {chain}")

for cmd, why in HANDOFF:
    if not context(bash(cmd)):
        fails += 1
        print(f"FAIL (should name configure-repo): {why}: {cmd}")
for cmd, why in NO_HANDOFF:
    if context(bash(cmd)):
        fails += 1
        print(f"FAIL (should add no context): {why}: {cmd}")

total = (len(BLOCK) + len(ALLOW) + len(MCP_BLOCK) + len(MCP_ALLOW) + len(MUST_REACH)
         + len(PS_BLOCK) + len(PS_ALLOW) + 1
         + len(REFUSALS) + len(HANDOFF) + len(NO_HANDOFF) + len(PRINTED))
print(f"{total - fails} of {total} passed")
sys.exit(1 if fails else 0)

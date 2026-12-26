#!/usr/bin/env python3
"""Test require-intake-line.py.

Run:  python3 hooks/test-require-intake-line.py hooks/require-intake-line.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1]
fails = 0


def verdict(tool, text, env_extra=None, key="instructions"):
    env = dict(os.environ)
    env.pop("ALLOW_NO_INTAKE_LINE", None)
    env.update(env_extra or {})
    payload = {"tool_name": tool, "tool_input": {key: text}}
    r = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout) if r.stdout.strip() else {}
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision")


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS: " if ok else "FAIL: ") + name)


ST = "mcp__hearthbot__start_thread"
MT = "mcp__hearthbot__message_thread"
P1 = ("Fix it.\nIntake: accurate -- the rendered page shows the wrong sign in eq 3; "
      "Filed: Morrison-Lab/lds#3900; Priority: P1")
P2_WHY = ("Fix it.\nIntake: partly accurate -- the caption is stale but the figure is right; "
          "Filed: lds#3901, lds#3902; Priority: P2; Starts-now: nothing open outranks it -- "
          "the lds issue search shows no open P1 or P2")
P2_BARE = ("Fix it.\nIntake: accurate -- the caption is stale on the splines page; "
           "Filed: #3901; Priority: P2")
NOT_ISSUE = "Draft the email.\nIntake: not an issue -- a draft announcement for the class"

check("start_thread without Intake denied", verdict(ST, "Do the thing."), "deny")
check("start_thread with a P1 intake allowed", verdict(ST, P1), None)
check("start_thread with a P2 intake and Starts-now allowed", verdict(ST, P2_WHY), None)
check("start_thread with a P2 intake and no Starts-now denied", verdict(ST, P2_BARE), "deny")
check("not-an-issue intake with a reason allowed", verdict(ST, NOT_ISSUE), None)
check("not-an-issue intake with no reason denied",
      verdict(ST, "x\nIntake: not an issue"), "deny")
check("no issue filed denied",
      verdict(ST, "x\nIntake: accurate -- the page shows the wrong sign; Filed: none; Priority: P1"),
      "deny")
check("an issue URL counts as filed",
      verdict(ST, "x\nIntake: accurate -- the page shows the wrong sign; "
                  "Filed: https://github.com/Morrison-Lab/lds/issues/3900; Priority: P1"), None)
check("inaccurate verdict denied (answer, don't work)",
      verdict(ST, "x\nIntake: inaccurate -- the page already shows the right sign; "
                  "Filed: #1; Priority: P1"), "deny")
check("short evidence denied",
      verdict(ST, "x\nIntake: accurate -- yes; Filed: #1; Priority: P1"), "deny")
check("bad priority denied",
      verdict(ST, "x\nIntake: accurate -- the page shows the wrong sign; Filed: #1; Priority: high"),
      "deny")
check("unknown verdict denied",
      verdict(ST, "x\nIntake: looks fine -- the page shows the wrong sign; Filed: #1; Priority: P1"),
      "deny")
check("message_thread with new work and no Intake denied",
      verdict(MT, "Why-not-new-thread: same PR\nAlso fix the caption.", key="text"), "deny")
check("message_thread with new work and an Intake allowed",
      verdict(MT, "Why-not-new-thread: same PR\n" + P1, key="text"), None)
check("message_thread with No-new-work ignored",
      verdict(MT, "No-new-work: relays the merge sha abc123", key="text"), None)
check("other tools ignored", verdict("Bash", "echo hi", key="command"), None)
check("override allows", verdict(ST, "Do the thing.", {"ALLOW_NO_INTAKE_LINE": "1"}), None)
check("a P3 Starts-now of too few words denied",
      verdict(ST, "x\nIntake: accurate -- the page shows the wrong sign; Filed: #1; "
                  "Priority: P3; Starts-now: idle"), "deny")

EV = "x\nIntake: accurate -- the page shows the wrong sign; "
check("a P2 that jumps ahead of open P1 work denied",
      verdict(ST, EV + "Filed: #5; Priority: P2; Starts-now: it runs before the open P1 work"),
      "deny")
check("an empty-queue claim with no evidence denied",
      verdict(ST, EV + "Filed: #5; Priority: P2; Starts-now: nothing open outranks it"), "deny")
check("a PR ref is not a filed issue",
      verdict(ST, EV + "Filed: see PR #12; Priority: P1"), "deny")
check("a pull URL is not a filed issue",
      verdict(ST, EV + "Filed: https://github.com/o/r/pull/12; Priority: P1"), "deny")
check("Filed: none with a #0 denied", verdict(ST, EV + "Filed: none, #0; Priority: P1"), "deny")
check("#0 alone denied", verdict(ST, EV + "Filed: #0; Priority: P1"), "deny")
check("backlog form with a P1 issue allowed",
      verdict(ST, "Work it.\nIntake: backlog -- Morrison-Lab/lds#120, P1"), None)
check("backlog P3 with no Starts-now denied",
      verdict(ST, "Work it.\nIntake: backlog -- #12, P3"), "deny")
check("backlog P2 with an evidenced empty queue allowed",
      verdict(ST, "Work it.\nIntake: backlog -- #120, P2; Starts-now: nothing open outranks "
                  "or ties it -- the issue search shows no open P1 and no older P2"), None)
for pr in ("PR owner/repo#5", "PRs #5", "PR: #5", "pull #5", "pull request #5", "MR !5",
           "PRs #5, #6", "PR #8 and #9", "[PR] #5"):
    check(f"`Filed: {pr}` is not a filed issue",
          verdict(ST, EV + f"Filed: {pr}; Priority: P1"), "deny")
check("an issue beside a PR still counts",
      verdict(ST, EV + "Filed: #7 (fix in PR #8); Priority: P1"), None)
check("a bold label is read",
      verdict(ST, "x\n**Intake:** not an issue -- a draft of an email"), None)
check("backlog form with no issue denied",
      verdict(ST, "Work it.\nIntake: backlog -- the top issue, P2"), "deny")
check("backlog form with no priority denied",
      verdict(ST, "Work it.\nIntake: backlog -- #120"), "deny")

check("to-intake forward with the ask allowed",
      verdict(MT, "Intake: to intake -- Ezra asks which symbol the notes use for the risk",
              key="text"), None)
check("to-intake forward with no ask denied",
      verdict(MT, "Intake: to intake", key="text"), "deny")
check("to-intake forward with a two-word ask denied",
      verdict(MT, "Intake: to intake -- notation question", key="text"), "deny")
check("to-intake on a thread start denied (a start runs on a filed issue)",
      verdict(ST, "Intake: to intake -- implement the whole feature right now"), "deny")
check("to-intake with fields before the -- denied",
      verdict(MT, "Intake: to intake; Filed: x; Priority: P1 -- four words here ok",
              key="text"), "deny")

# #6774: the optional Tier field of a project that ranks by core and side repos.
BL = "Work it.\nIntake: backlog -- Morrison-Lab/psw#880, P1"
check("no Tier field allowed (the hook cannot see the project)", verdict(ST, BL), None)
check("tier 1 allowed", verdict(ST, BL + "; Tier: 1"), None)
check("tier 2 allowed", verdict(ST, P1 + "; Tier: 2"), None)
check("tier 4 denied", verdict(ST, BL + "; Tier: 4"), "deny")
check("a worded tier denied", verdict(ST, BL + "; Tier: side"), "deny")
check("tier 3 with no Tier-1-clear denied", verdict(ST, BL + "; Tier: 3"), "deny")
check("tier 3 with thin Tier-1-clear denied",
      verdict(ST, BL + "; Tier: 3; Tier-1-clear: none"), "deny")
check("tier 3 with Tier-1-clear evidence allowed",
      verdict(ST, BL + "; Tier: 3; Tier-1-clear: open PRs in csci201, mcs, mcsg, dsc and "
                       "ifp all have a driving thread"), None)
check("Tier-1-clear before Tier still read",
      verdict(ST, BL + "; Tier-1-clear: list_threads shows every core PR owned; Tier: 3"), None)
check("tier 3 on a not-an-issue start still needs Tier-1-clear",
      verdict(ST, NOT_ISSUE + "; Tier: 3"), "deny")
check("a Tier field does not pad a thin not-an-issue reason",
      verdict(ST, "x\nIntake: not an issue -- ab cd; Tier: 1"), "deny")
check("Tier-1-clear with no Tier allowed (nothing to check it against)",
      verdict(ST, BL + "; Tier-1-clear: every core PR has an owner"), None)
check("tier 3 does not excuse a missing Starts-now",
      verdict(ST, "x\nIntake: backlog -- #12, P3; Tier: 3; Tier-1-clear: every core PR "
                  "has an active owner thread"), "deny")

# #6784: the optional Repo-class field of a project that puts notes repos first in a priority.
INFRA = ("Work it.\nIntake: backlog -- Morrison-Lab/gha#2064, P2; Starts-now: nothing open "
         "outranks or ties it -- the org search shows no open P1; Repo-class: infra")
NONE_OPEN = ("; Notes-first: no open, unowned notes-repo issue at P2 -- is:issue is:open label:P2 "
             "-linked:pr repo:Morrison-Lab/lds repo:Morrison-Lab/mds returned none")
check("an infra item with no Notes-first denied", verdict(ST, INFRA), "deny")
check("an infra item handed over in a message denied too", verdict(MT, INFRA), "deny")
check("the query form allowed", verdict(ST, INFRA + NONE_OPEN), None)
check("the query form without the comma allowed",
      verdict(ST, INFRA + NONE_OPEN.replace("open, un", "open un")), None)
for term in ("is:issue ", "is:open ", "label:P2 "):
    check(f"a query with no {term}denied",
          verdict(ST, INFRA + NONE_OPEN.replace(term, "")), "deny")
check("a query naming no repo denied",
      verdict(ST, INFRA + NONE_OPEN.replace("repo:", "")), "deny")
check("a query at another priority denied",
      verdict(ST, INFRA + NONE_OPEN.replace("P2", "P1")), "deny")
check("a claim about another priority than the item's denied",
      verdict(ST, INFRA + NONE_OPEN.replace("issue at P2", "issue at P3")), "deny")
for term in ("is:issue ", "is:open ", "label:P2 ", "repo:"):
    check(f"a query excluding {term}denied",
          verdict(ST, INFRA + NONE_OPEN.replace(term, "-" + term)), "deny")
for a, b in (("is:issue", "is:issues"), ("is:open", "is:opened"), ("label:P2", "label:P20"),
             ("repo:", "notes-repo:")):
    check(f"a query with {b} for {a} denied",
          verdict(ST, INFRA + NONE_OPEN.replace(a, b)), "deny")
for label in ('label:"P2"', "label:p2"):
    check(f"the {label} spelling allowed",
          verdict(ST, INFRA + NONE_OPEN.replace("label:P2", label)), None)
check("a claim with no query denied",
      verdict(ST, INFRA + "; Notes-first: no open, unowned notes-repo issue at P2"), "deny")
check("a bare none denied", verdict(ST, INFRA + "; Notes-first: none"), "deny")
for ref in ("Morrison-Lab/lds#4189", "https://github.com/Morrison-Lab/lds/pull/4189",
            "[the thread](#cmsg_01abc)"):
    check(f"the unblock form naming {ref} allowed",
          verdict(ST, INFRA + f"; Notes-first: unblocks {ref} -- its link check fails on this bug"),
          None)
check("the unblock form naming nothing denied",
      verdict(ST, INFRA + "; Notes-first: unblocks a merge -- its link check fails on this"),
      "deny")
check("the unblock form naming #0 denied",
      verdict(ST, INFRA + "; Notes-first: unblocks #0 -- its link check fails on this"), "deny")
check("Repo-class read in any case",
      verdict(ST, INFRA.replace("infra", "Infra") + NONE_OPEN), None)
check("the unblock form with a thin reason denied",
      verdict(ST, INFRA + "; Notes-first: unblocks lds#4189 -- yes"), "deny")
check("a notes item needs no Notes-first",
      verdict(ST, INFRA.replace("infra", "notes").replace("gha#2064", "lds#4189")), None)
check("another class denied", verdict(ST, INFRA.replace("infra", "tooling")), "deny")
check("no Repo-class allowed (the hook cannot see the project)", verdict(ST, BL), None)
check("the accurate form at P1 is checked too", verdict(ST, P1 + "; Repo-class: infra"), "deny")
check("the accurate form at P1 with its query allowed",
      verdict(ST, P1 + "; Repo-class: infra" + NONE_OPEN.replace("P2", "P1")), None)
check("a not-an-issue start states no priority, so needs no Notes-first",
      verdict(ST, NOT_ISSUE + "; Repo-class: infra"), None)
check("Repo-class does not excuse a missing Starts-now",
      verdict(ST, "x\nIntake: backlog -- #12, P2; Repo-class: infra" + NONE_OPEN), "deny")

# ai-config#6906: work on an open PR that has no issue.
PR = "x\nIntake: pr -- https://github.com/Morrison-Lab/lds/pull/12, "
QUEUE = "; Starts-now: nothing open outranks or ties it -- I read both trackers and none is open"
check("a PR start at P1 allowed", verdict(ST, PR + "P1"), None)
check("a linked PR allowed",
      verdict(ST, "x\nIntake: pr -- [lds#12](https://github.com/Morrison-Lab/lds/pull/12), P1"), None)
check("a merge request allowed",
      verdict(ST, "x\nIntake: pr -- https://gitlab.com/a/b/-/merge_requests/3, P1"), None)
check("a PR start at P2 with an empty queue allowed", verdict(ST, PR + "P2" + QUEUE), None)
check("a PR start at P2 alone denied", verdict(ST, PR + "P2"), "deny")
check("a PR start with no priority denied", verdict(ST, PR.rstrip(", ")), "deny")
check("a bare number in the PR form denied", verdict(ST, "x\nIntake: pr -- lds#12, P1"), "deny")
check("an issue URL in the PR form denied",
      verdict(ST, "x\nIntake: pr -- https://github.com/a/b/issues/12, P1"), "deny")
check("a PR in the backlog form still denied",
      verdict(ST, "x\nIntake: backlog -- https://github.com/a/b/pull/12, P1"), "deny")
check("an infra PR start still needs Notes-first",
      verdict(ST, PR + "P1; Repo-class: infra"), "deny")

r = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8")
check("bad stdin fails open", (r.returncode, r.stdout.strip()), (0, ""))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)

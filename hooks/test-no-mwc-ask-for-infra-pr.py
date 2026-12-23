#!/usr/bin/env python3
"""Tests for hooks/no-mwc-ask-for-infra-pr.py (ai-config#5097).

Run: python3 hooks/test-no-mwc-ask-for-infra-pr.py
"""
import json
import os
import subprocess
import sys
import tempfile

# A project-thread marker in the environment running these tests would turn on
# the no-transcript pass (ai-config#6755); the blind cases set it themselves.
os.environ.pop("CLAUDE_CODE_PROJECTS_SESSION", None)
os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)
PROJECT_ENV = dict(os.environ, CLAUDE_CODE_PROJECTS_SESSION="1")

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "no-mwc-ask-for-infra-pr.py")
POST = "mcp__hearthbot__post_message"
DECIDE = "mcp__hearthbot__request_decision"
COORD = "mcp__hearthbot__message_coordinator"

# (name, tool, text or tool_input, should_deny); the fetch is disabled, so only repo-level infra is decided here.
CASES = [
    ("gha PR waiting on mwc", POST, "Needs your mwc: Morrison-Lab/gha#1628 is clean.", True),
    ("short ref macros", POST, "Type mwc to merge macros#349.", True),
    ("ai-config url", POST, "mwc for https://github.com/Morrison-Lab/ai-config/pull/5097 please.", True),
    ("grant for one PR, ask for another", POST, "gha#1628 merges under the infra grant already. mwc needed for macros#99 too.", True),
    ("comma-joined grant and ask", POST, "Needs mwc for macros#99, though gha#1628 merges under the infra grant already.", True),
    ("one grant covers a list", POST, "Both macros#99 and gha#1628 merge under the infra grant, no mwc needed for either.", False),
    ("infra issue linked beside a content PR", POST,
     "Type mwc to merge lds#2063. See [gha#2320](https://github.com/Morrison-Lab/gha/issues/2320) "
     "and [Morrison-Lab/ai-config#7003](https://github.com/Morrison-Lab/ai-config/issues/7003).", False),
    ("infra issue in the ask's own sentence", POST,
     "Type mwc to merge lds#2063, for [gha#2320](https://github.com/Morrison-Lab/gha/issues/2320).", False),
    ("infra PR asked for by its issues address", POST,
     "Type mwc to merge [gha#2320](https://github.com/Morrison-Lab/gha/issues/2320).", True),
    ("infra PR asked for by its issues address, in bold", POST,
     "Type mwc to merge PR **[gha#2320](https://github.com/Morrison-Lab/gha/issues/2320)**.", True),
    ("infra ref whose link goes to another repo's issue", POST,
     "Your mwc for [gha#2320](https://github.com/Morrison-Lab/lds/issues/1) please.", True),
    ("infra PR link still denied", POST,
     "Type mwc to merge [gha#2320](https://github.com/Morrison-Lab/gha/pull/2320).", True),
    ("d-morrison macros", POST, "Needs mwc: d-morrison/macros#12.", True),
    ("Quarto extension repo", POST, "Type merge quarto-callouty-theorem 39 when ready.", True),
    ("template repo", POST, "Needs mwc: Morrison-Lab/qwt#228.", True),
    ("grant stated", POST, "gha#1628 merges under the infra grant, no mwc needed.", False),
    ("content repo", POST, "Type mwc to merge lds#2063.", False),
    ("no mwc word", POST, "gha#1628 is clean.", False),
    ("no PR ref", POST, "Type mwc when ready.", False),
    ("other owner", POST, "mwc for someone/gha#1.", False),
    ("unrelated tool", "Bash", "mwc gha#1628", False),
    # Typed merge lines (ai-config#6021).
    ("merge line for ai-config", POST, "Please type: merge ai-config 6002 e29c99a2", True),
    ("merge line list, second infra", POST, "merge lds 2922 5416eb2b, gha 2152 d6004d32", True),
    ("merge line with and", POST, "merge lds 2922 and macros #349", True),
    ("merge line, content only", POST, "merge lds 2922 5416eb2b", False),
    ("merge line, infra named elsewhere", POST, "merge lds 2922. gha#2152 is clean.", False),
    ("merge line, grant stated", POST, "No need to merge gha 2152 yourself: it merges under the infra grant.", False),
    ("merge PR word", POST, "I will merge PR 2152 later.", False),
    ("merge line owner/repo", POST, "merge Morrison-Lab/gha 2152", True),
    ("merge line, Oxford comma", POST, "merge lds 2922, rme 1450, and ai-config 6002", True),
    ("merge line, unspaced #", POST, "merge ai-config#6002", True),
    ("merge line list, unspaced #", POST, "merge lds 2922, Morrison-Lab/gha#2152", True),
    ("no text", POST, None, False),
    # Merge questions and cards that say neither mwc nor a merge line (ai-config#6054).
    ("card names caller PRs", DECIDE, {"question": "Merge the six lone-subfloats caller PRs (mds, pds, sds, mcs, psw, rme)?",
                                        "options": [{"label": "Merge all six", "consequence": "I merge them now."},
                                                    {"label": "Hold", "consequence": "Nothing merges."}]}, True),
    ("card names gha PR", DECIDE, {"question": "Merge gha#2174 now?",
                                   "options": [{"label": "Merge", "consequence": "It merges."},
                                               {"label": "Wait", "consequence": "Nothing merges."}]}, True),
    ("card for content PR", DECIDE, {"question": "Merge lds#3057, the figure fix, now?",
                                     "options": [{"label": "Merge", "consequence": "It merges."},
                                                 {"label": "Wait", "consequence": "Nothing merges."}]}, False),
    ("card says the grant", DECIDE, {"question": "Merge the caller PRs under the infra grant, or hold for the sweep?",
                                     "options": [{"label": "Now", "consequence": "They merge."},
                                                 {"label": "After the sweep", "consequence": "They merge later."}]}, False),
    ("card not about merging", DECIDE, {"question": "Which caption wording reads better?",
                                        "options": [{"label": "A", "consequence": "Use A."},
                                                    {"label": "B", "consequence": "Use B."}]}, False),
    ("want me to merge infra", POST, "The workflow PRs are clean. Want me to merge the caller PRs?", True),
    ("needs your go-ahead for gha", POST, "gha#2174 needs your go-ahead to merge.", True),
    ("coordinator relay", COORD, "The caller PRs need Ezra's word before I merge them; please ask him.", True),
    ("coordinator relay infra", COORD, "Shall I merge the caller PRs, or does Ezra want to look first?", True),
    ("content merge ask", POST, "lds#3057 needs your go-ahead to merge.", False),
    ("merged report", POST, "Merged the six caller PRs under the infra grant.", False),
]


def run(tool, text, stdin=None):
    if isinstance(text, dict):
        tool_input = text
    else:
        tool_input = {"text": text} if text is not None else {}
    payload = {"tool_name": tool, "tool_input": tool_input}
    env = dict(os.environ, NO_MWC_INFRA_HOOK_DISABLE_FETCH="1")
    p = subprocess.run([sys.executable, HOOK], input=stdin or json.dumps(payload),
                       capture_output=True, text=True, env=env)
    return p.returncode, p.stdout


FIXED_CARD = {"question": "Can I merge Morrison-Lab/gha#2174?",
              "options": [{"label": "Merge it", "consequence": "I merge Morrison-Lab/gha#2174."},
                          {"label": "Not now", "consequence": "It stays open."}]}
OTHER_CARD = {"question": "Merge gha#2174 now?",
              "options": [{"label": "Merge", "consequence": "It merges."},
                          {"label": "Wait", "consequence": "Nothing merges."}]}


def blind_cases():
    """ai-config#6760, #6755: with no transcript on disk the classifier denial
    that licenses the fixed-form card cannot be seen, so that card alone passes,
    with a notice. A readable transcript with no denial still refuses it."""
    fails = 0
    gone = os.path.join(tempfile.gettempdir(), "no-such-transcript-6760.jsonl")
    fd, empty = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": "go"}}) + "\n")
    # A cloud project thread's file holds only bookkeeping records (ai-config#6770).
    fd, stub = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps({"type": "pr-link", "prNumber": 2174}) + "\n")
    try:
        for name, card, path, base, want_deny, want_notice in (
                ("transcript with no turn: fixed card passes with a notice", FIXED_CARD, stub, PROJECT_ENV, False, True),
                ("transcript with no turn: other infra card still refused", OTHER_CARD, stub, PROJECT_ENV, True, False),
                ("not a project thread: transcript with no turn, fixed card refused", FIXED_CARD, stub, os.environ,
                 True, False),
                ("missing transcript: fixed card passes with a notice", FIXED_CARD, gone, PROJECT_ENV, False, True),
                ("missing transcript: other infra card still refused", OTHER_CARD, gone, PROJECT_ENV, True, False),
                ("readable transcript, no denial: fixed card refused", FIXED_CARD, empty, PROJECT_ENV, True, False),
                ("not a project thread: missing transcript, fixed card refused", FIXED_CARD, gone, os.environ,
                 True, False)):
            payload = {"tool_name": DECIDE, "tool_input": card, "transcript_path": path}
            env = dict(base, NO_MWC_INFRA_HOOK_DISABLE_FETCH="1")
            p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                               capture_output=True, text=True, env=env)
            got_deny = '"permissionDecision": "deny"' in p.stdout
            got_notice = "ai-config#6755" in p.stdout
            ok = p.returncode == 0 and got_deny == want_deny and got_notice == want_notice
            # A refusal in a blind session spells out the card that passes.
            blind = base is PROJECT_ENV and path in (gone, stub)
            ok = ok and ("Can I merge PR?" in p.stdout) == (blind and want_deny)
            print(("  ok      " if ok else "  FAIL    ") + name + ("" if ok else f" {p.stdout!r}"))
            fails += 0 if ok else 1
    finally:
        os.unlink(empty)
        os.unlink(stub)
    return fails


GHA = "https://github.com/Morrison-Lab/gha/pull/2174"
REFUSED = "auto mode blocked my merge as destructive"
# The asks refused on lds#4244 on 2026-12-22 (ai-config#7077), about an infra PR
# this test can classify with no lookup.
FULL_CARD = {"question": f"Can I merge {GHA}?",
             "context": f"You resumed the backlog, and [this fix]({GHA}) passes reviews and checks, but {REFUSED}.",
             "options": [{"label": "Merge it", "consequence": f"I merge {GHA}"},
                         {"label": "Not now", "consequence": "It stays open"}],
             "recommended": 0, "update_type": "ready",
             "see_more": "I counted it under your infra grant because of your Dec 1 \"yes\" on "
                         "[lds#3517](https://github.com/Morrison-Lab/lds/pull/3517).\n\n"
                         "Merging would put commit c077719 on main, which republishes the site."}
LINE_MESSAGE = ("The [preview of gha#2174](https://example.org/pr-2174/) is up.\nTo merge it, type this here:\n\n"
                "```\nmerge gha#2174\n```\n\n"
                "What I tried: my own merge (auto mode refused it) and an approval card (a hook refused it twice).\n"
                "No other way works without your line.")
FIRST_MESSAGE = (f"[gha#2174]({GHA}) is ready for you to merge. To merge it, type:\n\n```\nmerge gha#2174\n```\n\n"
                 "All 14 affected pages now build as PDFs.")
COORD_REPORT = (f"Auto mode refused my merge of {GHA}, so I told Ezra it is open and needs a go-ahead. Please route an "
                "ai-config defect: hooks/no-mwc-ask-for-infra-pr refused a request_decision card.")


def said(sentence, ask="Can I merge gha#2174?"):
    """A message with *sentence* before an ask."""
    return {"text": f"{sentence} {ask}"}


# (name, tool, tool_input, denied when no transcript is readable, denied when a
# transcript shows that auto mode refused gha#2174, denied when one shows nothing)
REFUSAL_CASES = [
    ("the full card with context, see_more and update_type", DECIDE, FULL_CARD, False, False, True),
    ("a message with a copyable line that says the merge was refused", POST, {"text": LINE_MESSAGE},
     False, False, True),
    ("a message with a copyable line that says nothing of a refusal", POST, {"text": FIRST_MESSAGE},
     True, False, True),
    ("a report to the coordinator that names this hook", COORD, {"text": COORD_REPORT}, False, False, False),
    ("a card in other words", DECIDE, dict(OTHER_CARD, context="The classifier denied my merge."), False, False, True),
    ("a card in other words, no statement", DECIDE, OTHER_CARD, True, False, True),
    ("passive wording", POST, said("My merge was blocked by auto mode."), False, False, True),
    ("a second infra PR", POST, said("Auto mode refused my merge.", "Can I merge gha#2174 and macros#99?"),
     True, True, True),
    ("a second PR asked for in see_more", DECIDE, dict(FULL_CARD, see_more="Also merge macros 99."), True, True, True),
    ("a group of PRs beside it", POST,
     said("Auto mode refused my merge.", "Can I merge gha#2174 and the caller PRs?"), True, True, True),
    ("the rest beside it", POST, said("Auto mode refused my merge.", "Can I merge gha#2174 and the rest?"),
     True, True, True),
    ("a second PR asked for as merging", POST,
     said("Auto mode refused my merge.", "Can I merge gha#2174? Please also approve merging macros#99."),
     True, True, True),
    ("a remark about these changes", POST,
     said("Auto mode refused my merge.", "Can I merge gha#2174? Merging these changes only touches CI."),
     False, False, True),
    ("a hyphenated mwc", POST, said("Auto mode refused my merge.", "Does gha#2174 need an mwc-grant?"),
     True, True, True),
    ("an unrelated negation before the statement", POST,
     said("No checks are failing, but auto mode refused my merge."), False, False, True),
    ("the coordinator asked to merge it", COORD, said("Auto mode refused my merge.", "Please merge gha#2174."),
     True, True, True),
    ("every ready one beside it", DECIDE, dict(FULL_CARD, see_more="Yes also means I merge every ready one."),
     True, True, True),
    ("an mwc asked for beside it", POST, said("Auto mode refused my merge.", "Type mwc to merge gha#2174."),
     True, True, True),
    ("another PR's merge was refused", POST, said("Auto mode refused my merge of macros#99."), True, False, True),
    ("a conditional", POST, said("If auto mode refused my merge I would say so."), True, False, True),
    ("a negated statement", POST, said("My merge was not refused by auto mode."), True, False, True),
    ("a hook, not auto mode, refused it", POST, said("A hook refused my merge."), True, False, True),
    ("auto mode refused something else", POST, said("Auto mode refused my push."), True, False, True),
]


def denied_transcript():
    """Records of a session whose merge of gha#2174 the classifier refused."""
    command = "gh api -X PUT repos/Morrison-Lab/gha/pulls/2174/merge -f merge_method=squash"
    why = "Permission for this action was denied by the Claude Code auto mode classifier. Reason: Destructive."
    return [
        {"type": "user", "message": {"role": "user", "content": "go"}},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": command}}]}},
        {"type": "user", "toolDenialKind": "automode-blocked", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "is_error": True,
             "content": [{"type": "text", "text": why}]}]}}]


def refusal_cases():
    """ai-config#7077: one ask about a refused merge passes, whatever its form."""
    fails = 0
    with tempfile.TemporaryDirectory() as tmp:
        shown, silent = os.path.join(tmp, "denied.jsonl"), os.path.join(tmp, "none.jsonl")
        for path, records in ((shown, denied_transcript()), (silent, denied_transcript()[:1])):
            with open(path, "w", encoding="utf-8") as fh:
                fh.writelines(json.dumps(r) + "\n" for r in records)
        for name, tool, tool_input, *wants in REFUSAL_CASES:
            # An empty path is what lds#4244's thread had.
            for where, path, want in zip(("no transcript", "refusal shown", "no refusal shown"),
                                         ("", shown, silent), wants):
                payload = {"tool_name": tool, "tool_input": tool_input, "transcript_path": path}
                p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                                   text=True, env=dict(PROJECT_ENV, NO_MWC_INFRA_HOOK_DISABLE_FETCH="1"))
                spec = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout else {}
                got = spec.get("permissionDecision") == "deny"
                ok = p.returncode == 0 and got == want
                # A blind refusal of an ask says how to ask; a blind pass says what it could not see.
                if ok and not path and got:
                    ok = "Auto mode refused my merge of PR." in spec["permissionDecisionReason"]
                print(("  ok      " if ok else "  FAIL    ") + f"{name} ({where})"
                      + ("" if ok else f" {p.stdout!r}"))
                fails += 0 if ok else 1
    return fails


def main():
    fails = 0
    for name, tool, text, deny in CASES:
        rc, out = run(tool, text)
        ok = rc == 0 and ('"permissionDecision": "deny"' in out) == deny
        print(("  ok      " if ok else "  FAIL    ") + name)
        fails += 0 if ok else 1
    rc, out = run(POST, None, stdin="not json")
    ok = rc == 0 and not out
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    fails += blind_cases()
    fails += refusal_cases()
    total = len(CASES) + 1 + 7 + 3 * len(REFUSAL_CASES)
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

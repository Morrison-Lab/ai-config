#!/usr/bin/env python3
"""Tests for hooks/no-mwc-ask-for-infra-pr.py (ai-config#5097).

Run: python3 hooks/test-no-mwc-ask-for-infra-pr.py
"""
import difflib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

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
    ("ready for you to review and merge", POST,
     "[ai-config#7873](https://github.com/Morrison-Lab/ai-config/pull/7873) is ready for you to review and merge.", True),
    ("ready for you to merge", POST, "gha#2174 is ready for you to merge.", True),
    ("yours to merge", POST, "gha#2174 is clean and yours to merge.", True),
    ("content PR ready to merge", POST, "lds#3057 is ready for you to review and merge.", False),
    ("report of a merge once ready to merge", POST, "I merged gha#2174 once it was ready to merge.", False),
    ("report of a merge, clean to merge", POST, "gha#2174 is clean to merge now, so I am merging it.", False),
    ("infra PR merged once ready", POST, "gha#2174 was ready, so I merged it.", False),
    ("content merge ask", POST, "lds#3057 needs your go-ahead to merge.", False),
    ("merged report", POST, "Merged the six caller PRs under the infra grant.", False),
    # 2026-12-21: a conditional offer over dependency bumps got through.
    ("if you say merge, dependency bumps", POST,
     "The Dependabot bumps are clean.\nIf you say \"merge\", I'll merge the four ready ones.", True),
    ("if you say merge, named in one sentence", POST,
     "If you say merge, I'll merge the four dependency bumps.", True),
    ("say the word, submodule bump", POST, "Say the word and I'll merge the submodule bumps.", True),
    ("conditional offer on content", POST, "If you say merge, I'll merge lds#3057.", False),
    ("bump report", POST, "I merged both dependency bumps.", False),
    ("offer linking infra repo PRs", POST,
     "If you say merge, I'll merge gha#2174 and ai-config#6008.", True),
    ("say merge and I", POST, 'Say "merge" and I\'ll merge the four dependency bumps.', True),
    ("once you say merge", POST, "Once you say merge, I will merge the submodule bumps.", True),
    ("give the word", POST, "If you give the word, I'll merge the dependency bumps.", True),
    ("give the word and merge", POST, "Give the word and I'll merge the lockfile bumps.", True),
    ("pointer bumps", POST, "If you say merge, I'll merge the submodule pointer bumps.", True),
    ("manifest bump ask", POST,
     "The Dependabot bump edits package.json, so it needs your word to merge.", False),
    ("content offer after grant report", POST,
     "I merged the dependabot bumps under the infra grant.\nIf you say merge, I'll merge the chapter rewrite.",
     False),
    ("content PR carrying a bump", POST,
     "lds#3057 adds the section and the submodule bump it needs, so it needs your word to merge.", False),
    ("content card carrying a bump", DECIDE,
     {"question": "Can I merge lds#3057?",
      "options": [{"label": "Merge", "consequence": "Chapter rewrite and its submodule bump land."},
                  {"label": "Wait", "consequence": "Nothing merges."}]}, False),
    ("back reference to content PRs", POST,
     "I merged the submodule bump.\nTwo chapter PRs are clean: lds#1 and lds#2.\nIf you say merge, I'll merge both.",
     False),
    ("back reference to infra PRs", POST,
     "The bumps are clean: gha#2174 and ai-config#6008.\nIf you say merge, I'll merge both.", True),
    ("back reference ignores a later PR", POST,
     "If you say merge, I'll merge both.\ngha#2174 is ready for review.", False),
    ("bump offer before an unrelated PR", POST,
     "If you say \"merge\", I'll merge the dependency bumps.\n"
     "lds#3057 is ready for review.", True),
    # ai-config#7079: a hyphenated name holding "merge" is not a merge ask.
    ("card about the merge-ask hook", DECIDE,
     {"question": "Stop patching the merge-ask hook in Morrison-Lab/ai-config#7078?",
      "options": [{"label": "Stop", "consequence": "The merge-ask hook stays as is."},
                  {"label": "Keep going", "consequence": "One more fix to the merge-gate."}]}, False),
    ("post naming a merge-gate hook", POST, "The merge-gate hook in ai-config#7078 needs your review.", False),
    ("real merge ask beside a merge-ask name", POST,
     "The merge-ask hook is fixed. Shall I merge ai-config#7078?", True),
    ("hyphenated verb ask stays visible", POST, "Shall I merge-and-delete ai-config#7078?", True),
    ("auto-merge ask stays visible", POST, "Shall I auto-merge ai-config#7078?", True),
    ("prefixed auto-merge ask stays visible", POST, "May I have your word to x-auto-merge ai-config#7078?", True),
    ("prefixed merge-and-delete ask stays visible", POST,
     "May I have your word to foo-merge-and-delete ai-config#7078?", True),
    ("re-merge ask stays visible", POST, "May I have your word to re-merge ai-config#7078?", True),
    ("content offer beside landed infra", POST,
     "The CI config PR already landed.\n"
     "If you say merge, I'll merge the chapter rewrite.", False),
]


def run(tool, text, stdin=None, timeout=60):
    if isinstance(text, dict):
        tool_input = text
    else:
        tool_input = {"text": text} if text is not None else {}
    payload = {"tool_name": tool, "tool_input": tool_input}
    env = dict(os.environ, NO_MWC_INFRA_HOOK_DISABLE_FETCH="1")
    try:
        p = subprocess.run([sys.executable, HOOK], input=stdin or json.dumps(payload),
                           capture_output=True, text=True, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", ""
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
    with a notice. A readable transcript with no denial still refuses it.

    Returns (failures, cases run)."""
    fails = ran = 0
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
                ("missing transcript: fixed card with update_type passes with a notice",
                 dict(FIXED_CARD, update_type="needs_you"), gone, PROJECT_ENV, False, True),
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
            ran += 1
    finally:
        os.unlink(empty)
        os.unlink(stub)
    return fails, ran


GHA = "https://github.com/Morrison-Lab/gha/pull/2174"
STATED = f"Auto mode refused my merge of [gha#2174]({GHA})."
# The asks refused on lds#4244 on 2026-12-22 (ai-config#7077), about an infra PR
# this test can classify with no lookup.
FULL_CARD = {"question": f"Can I merge {GHA}?",
             "context": f"You resumed the backlog, and [this fix]({GHA}) passes reviews and checks. {STATED}",
             "options": [{"label": "Merge it", "consequence": f"I merge {GHA}"},
                         {"label": "Not now", "consequence": "It stays open"}],
             "recommended": 0, "update_type": "ready",
             "see_more": "I counted it under your infra grant because of your Dec 1 \"yes\" on "
                         "[lds#3517](https://github.com/Morrison-Lab/lds/pull/3517).\n\n"
                         "Merging would put commit c077719 on main, which republishes the site."}
LINE_MESSAGE = ("The [preview of gha#2174](https://example.org/pr-2174/) is up.\nTo merge it, type this here:\n\n"
                "```\nmerge gha#2174\n```\n\n"
                f"{STATED}\nA hook refused an approval card twice.\n"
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
    ("a card in other words", DECIDE, dict(OTHER_CARD, context=STATED), False, False, True),
    ("a card in other words, no statement", DECIDE, OTHER_CARD, True, False, True),
    # One statement counts where no transcript shows the refusal (ai-config#7084).
    ("the statement in other words", POST, said("My merge was blocked by auto mode."), True, False, True),
    ("the statement with no PR", POST, said("Auto mode refused my merge."), True, False, True),
    ("the statement as a bare address", POST, said(f"Auto mode refused my merge of {GHA}."), False, False, True),
    ("the statement with its reason", POST, said(f"{STATED[:-1]}, as destructive."), False, False, True),
    ("a negation in the sentence before it", POST, said(f"No checks failed. {STATED}"), False, False, True),
    ("the statement asked as a question", POST, said(f"{STATED[:-1]}? No."), True, False, True),
    ("a second infra PR", POST, said(STATED, "Can I merge gha#2174 and macros#99?"),
     True, True, True),
    ("a second PR asked for in see_more", DECIDE, dict(FULL_CARD, see_more="Also merge macros 99."), True, True, True),
    ("a group of PRs beside it", POST,
     said(STATED, "Can I merge gha#2174 and the caller PRs?"), True, True, True),
    ("the rest beside it", POST, said(STATED, "Can I merge gha#2174 and the rest?"),
     True, True, True),
    ("a second PR asked for as merging", POST,
     said(STATED, "Can I merge gha#2174? Please also approve merging macros#99."),
     True, True, True),
    ("a remark about these changes", POST,
     said(STATED, "Can I merge gha#2174? Merging these changes only touches CI."),
     False, False, True),
    ("a second PR named with no merge verb", POST,
     said(STATED, "Can I merge gha#2174? Also macros#99."), True, True, True),
    ("the rest in a sentence of its own", POST,
     said(STATED, "Can I merge gha#2174? Then the rest."), True, True, True),
    ("and the others too", POST,
     said(STATED, "Can I merge gha#2174? And the others too?"), True, True, True),
    ("a remark about the rest of CI", POST,
     said(STATED, "Can I merge gha#2174? Also the rest of CI passes. Then everything is green."),
     False, False, True),
    ("a remark about all checks", POST,
     said(STATED, "Can I merge gha#2174? CI passes and all reviews are clean."),
     False, False, True),
    ("a hyphenated mwc", POST, said(STATED, "Does gha#2174 need an mwc-grant?"),
     True, True, True),
    ("the statement not at the start of its sentence", POST,
     said("No checks are failing, but auto mode refused my merge."), True, False, True),
    ("the coordinator asked to merge it", COORD, said(STATED, "Please merge gha#2174."),
     True, True, True),
    ("every ready one beside it", DECIDE, dict(FULL_CARD, see_more="Yes also means I merge every ready one."),
     True, True, True),
    ("an mwc asked for beside it", POST, said(STATED, "Type mwc to merge gha#2174."),
     True, True, True),
    ("another PR's merge was refused", POST, said("Auto mode refused my merge of macros#99."), True, True, True),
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


# What the stub `gh` answers for `repos/<repo>/issues/<N>`; anything else fails.
ISSUES = {
    "morrison-lab/gha/issues/1": {"number": 1, "pull_request": {"merged_at": "2026-12-22T00:00:00Z"}},
    "morrison-lab/ai-config/issues/7043": {"number": 7043, "pull_request": {"merged_at": "2026-12-22T00:00:00Z"}},
    "morrison-lab/ai-config/issues/6063": {"number": 6063},
    "morrison-lab/gha/issues/2": {"number": 2, "pull_request": {"merged_at": None}},
    "morrison-lab/lds/issues/3057": {"number": 3057, "pull_request": {"merged_at": None}},
    "morrison-lab/gha/issues/3": {"number": 3, "pull_request": None},
    "morrison-lab/gha/issues/4": {"number": 99},
    "morrison-lab/gha/issues/5": {"message": "odd"},
}
STUB = """#!{python}
import json, sys
found = json.loads({table!r}).get(sys.argv[2][len("repos/"):]) if len(sys.argv) == 3 else None
print(json.dumps(found)) if found else sys.exit(1)
"""


def waive_card(question, consequence, other=("Hold it", "It stays open."), label="Waive the check"):
    return {"question": question, "options": [
        {"label": label, "consequence": consequence},
        {"label": other[0], "consequence": other[1]}]}


STATE_CASES = [
    # ai-config#6110: a report about a merge that already happened is no ask.
    ("merged, so it no longer needs you", POST,
     "gha#1 is merged as 7cca351, so it no longer needs you.", False),
    ("merged under the standing `mwc`", POST,
     "https://github.com/Morrison-Lab/ai-config/pull/7043 merged, under the standing `mwc`.", False),
    ("relay: infra merged, content under the user's mwc", COORD,
     "gha#1 already merged.\nlds#7, lds#8 and lds#9 merged under Ezra's mwc.", False),
    # ai-config#6134: a merged PR or an issue named beside a content ask.
    ("content ask beside a merged infra PR", POST, "gha#1 landed.\nlds#3057 needs your mwc.", False),
    ("content ask beside an issue", POST, "This came from ai-config#6063.\nlds#3057 needs your mwc.", False),
    ("card naming a merged infra PR as background", DECIDE,
     {"question": "Merge lds#3057, now that gha#1 is in?",
      "options": [{"label": "Merge", "consequence": "It merges."},
                  {"label": "Wait", "consequence": "Nothing merges."}]}, False),
    ("content ask in an unreadable notes repository", POST, "gha#1 landed.\nlds#404 needs your mwc.", False),
    ("nothing needs you, before a count of merged PRs", POST,
     "Nothing needs you: three more PRs have merged, and ai-config#6008 is in review.", False),
    ("nothing waits on your word", POST, "gha#2 is in review. Nothing waits on your `mwc`.", False),
    ("nothing waits, in its own paragraph", POST, "gha#2 is in review.\n\nNothing waits on your mwc.", False),
    # The guard still refuses each real ask.
    ("nothing needs you, before an ask", POST, "Nothing needs you: gha#2 needs your mwc.", True),
    ("nothing waits, then an exception on the next line", POST,
     "gha#1 is merged.\nNothing waits on your mwc\nexcept gha#2.", True),
    ("a negated nothing waits", POST, "gha#2 is clean. I cannot say that nothing waits on your mwc.", True),
    ("nothing needs you but one", POST, "Nothing needs you but to merge gha#2 with your mwc.", True),
    ("an unreadable notes PR beside an open infra PR", POST, "lds#404 and gha#2 need your mwc.", True),
    ("open infra PR", POST, "gha#2 needs your go-ahead to merge.", True),
    ("open infra PR called merged", POST, "gha#2 is merged, so it no longer needs you.", True),
    ("one merged, one waiting", POST, "gha#1 is merged; gha#2 needs your mwc.", True),
    ("can be merged when you say so", POST, "gha#2 can be merged once it has your mwc.", True),
    ("merged PRs cannot use up the reference cap", POST,
     "Merged: " + ", ".join(["gha#1"] * 9) + ".\ngha#2 needs your mwc.", True),
    ("unnamed infra PRs beside a merged one", POST,
     "gha#1 is merged; the other caller PRs need your word to merge.", True),
    ("merged and open on one card", DECIDE,
     {"question": "Merge gha#1 and gha#2?",
      "options": [{"label": "Merge", "consequence": "They merge."},
                  {"label": "Wait", "consequence": "Nothing merges."}]}, True),
    # An ask about a PR named only through an issue or a merged PR.
    ("the fix for an issue", POST, "The fix for ai-config#6063 is ready; it needs your mwc.", True),
    ("the follow-up to a merged PR", POST, "The follow-up to gha#1 is green and needs your mwc.", True),
    ("the ask in the next sentence", POST, "The follow-up to gha#1 is green. It needs your mwc.", True),
    ("an offer to merge the follow-up", POST,
     "If you say `merge`, I'll merge the follow-up to gha#1.", True),
    ("a merge line for the fix", POST, "OK to merge the fix for ai-config#6063?", True),
    ("bare mwc for the fix", POST, "The fix for ai-config#6063 is ready for mwc.", True),
    ("mwc is needed", POST, "The fix for ai-config#6063 is green. Your mwc is needed.", True),
    ("mwc as a verb", POST, "Can you mwc the fix for ai-config#6063?", True),
    ("merged report beside a bare ask", POST, "gha#1 is merged; the follow-up is ready for mwc.", True),
    ("an unreadable reference is not an open PR", POST,
     "The follow-up to gha#1 (review item#2) needs your mwc.", True),
    ("can be merged with your mwc", POST, "The fix for ai-config#6063 can be merged with your mwc.", True),
    ("the next one merged with your mwc", POST,
     "gha#1 landed; I can get the next one merged with your mwc.", True),
    ("nothing except the follow-up", POST,
     "gha#1 is merged. Nothing waits on your mwc except the follow-up.", True),
    ("a question in report form", POST, "ai-config#6063 merged on your mwc?", True),
    ("a list of links", POST,
     "[gha#1](https://github.com/Morrison-Lab/gha/pull/1) and "
     "[ai-config#7043](https://github.com/Morrison-Lab/ai-config/pull/7043) are merged under your `mwc`.", False),
    ("nothing needs your mwc", POST, "gha#1 is merged, so nothing needs your mwc.", False),
    ("card for the fix of an issue", DECIDE,
     {"question": "Merge the fix for ai-config#6063?",
      "options": [{"label": "Merge", "consequence": "It merges."},
                  {"label": "Wait", "consequence": "Nothing merges."}]}, True),
    # Doubt keeps the denial.
    ("read fails", POST, "gha#404 needs your mwc.", True),
    ("pull_request is null", POST, "gha#3 needs your mwc.", True),
    ("answer is for another number", POST, "gha#4 needs your mwc.", True),
    ("answer has no number", POST, "gha#5 needs your mwc.", True),
    # ai-config#5595, #5777, #6574: `mwc` inside a name is not a grant.
    ("mwc in a skill path", POST,
     "ai-config#6008 edits [the skill](https://github.com/Morrison-Lab/ai-config/blob/main/skills/mwc/SKILL.md).",
     False),
    ("mwc in a hook file name", POST, "gha#2 changes `hooks/enforce-mwc-review-gate.py`.", False),
    ("mwc in a hook name", POST, "gha#2 fixes no-mwc-ask-for-infra-pr.", False),
    ("mwc in a script name", POST, "gha#2 adds mwc-batch.py.", False),
    ("mwc in the skill directory", POST, "gha#2 edits skills/mwc.", False),
    ("a file name beside a real ask", POST, "gha#2 changes mwc-batch.py and needs your mwc.", True),
    ("slash command ask", POST, "gha#2 is waiting on /mwc.", True),
    ("mwc after a slash", POST, "gha#2 waits on your word/mwc.", True),
    ("mwc in backticks", POST, "gha#2 waits on your `mwc`.", True),
    ("mwc in bold", POST, "gha#2 waits on your **mwc**.", True),
    ("mwc in curly quotes", POST, "gha#2: reply \u201cmwc\u201d.", True),
    ("mwc joined to a link by a dash", POST,
     "https://github.com/Morrison-Lab/gha/pull/2\u2014mwc?", True),
    ("mwc before a reference", POST, "Reply mwc:gha#2", True),
    # ai-config#7033: the documented waiver card.
    ("waiver card on an infra PR", DECIDE,
     waive_card("The reviewer's not-clean verdict stands. Waive the check for Morrison-Lab/gha#2?",
                "I merge Morrison-Lab/gha#2"), False),
    ("waiver card that calls the PR infrastructure", DECIDE,
     waive_card("Waive the check on this infra PR?", "I merge https://github.com/Morrison-Lab/gha/pull/2"), False),
    ("waiver card whose question asks about another PR", DECIDE,
     waive_card("Merge gha#6 too?", "I merge Morrison-Lab/gha#2"), True),
    ("waiver card that also asks to merge unnamed PRs", DECIDE,
     waive_card("Waive the check on gha#2, and also merge the other caller PRs?",
                "I merge Morrison-Lab/gha#2"), True),
    ("waiver card beside an ask for unnamed PRs", DECIDE,
     waive_card("Waive the check on gha#2? The other caller PRs need your mwc.",
                "I merge Morrison-Lab/gha#2"), True),
    ("waiver card whose other option asks for unnamed PRs", DECIDE,
     waive_card("Waive the check on gha#2?", "I merge Morrison-Lab/gha#2",
                other=("Hold it", "The other caller PRs need your word.")), True),
    ("waiver card shape around a plain merge question", DECIDE,
     waive_card("gha#2 is clean. Merge it?", "I merge Morrison-Lab/gha#2"), True),
    ("waiver card whose other option names another PR", DECIDE,
     waive_card("Waive the check for gha#2?", "I merge Morrison-Lab/gha#2",
                other=("Hold it", "gha#6 still needs your mwc.")), True),
    ("waiver label with a condition", DECIDE,
     waive_card("Waive?", "I merge Morrison-Lab/gha#2", label="Waive the check after CI"), True),
    ("waiver card whose other option merges", DECIDE,
     waive_card("Waive?", "I merge Morrison-Lab/gha#2", other=("Merge later", "I merge it tomorrow.")), True),
    ("waiver card with a free-form consequence", DECIDE,
     waive_card("Waive?", "I merge Morrison-Lab/gha#2 once CI passes"), True),
    ("waiver card with a third way to merge", DECIDE,
     {"question": "Waive?", "options": [
         {"label": "Waive the check", "consequence": "I merge Morrison-Lab/gha#2"},
         {"label": "Hold it", "consequence": "It stays open."},
         {"label": "Merge when clean", "consequence": "I merge gha#2 when clean."}]}, True),
]


def state_cases():
    """Cases that need GitHub's answer, served by a stub `gh` first on PATH."""
    fails = 0
    with tempfile.TemporaryDirectory() as bindir:
        write_fake_exe(bindir, "gh", STUB.format(python=sys.executable, table=json.dumps(ISSUES)))
        env = dict(os.environ, PATH=bindir + os.pathsep + os.environ.get("PATH", ""))
        env.pop("NO_MWC_INFRA_HOOK_DISABLE_FETCH", None)
        for name, tool, body, deny in STATE_CASES:
            tool_input = body if isinstance(body, dict) else {"text": body}
            p = subprocess.run([sys.executable, HOOK], capture_output=True, text=True, env=env,
                               input=json.dumps({"tool_name": tool, "tool_input": tool_input}))
            ok = p.returncode == 0 and ('"permissionDecision": "deny"' in p.stdout) == deny
            print(("  ok      " if ok else "  FAIL    ") + "state: " + name)
            fails += 0 if ok else 1
    return fails


def docstring_cases():
    """ai-config#6630: a content repo's docstring-only PR needs no word either."""
    spec = importlib.util.spec_from_file_location("mwc_ask_hook", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    merge_hook = hook.load_merge_hook()
    old, sha = '"""Old."""\nx = 1\n', "a" * 40
    fails = 0
    for name, new, infra in (("docstring", '"""New."""\nx = 1\n', True),
                             ("code", '"""New."""\nx = 2\n', False)):
        diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                            "a/src/a.py", "b/src/a.py"))
        diff = "diff --git a/src/a.py b/src/a.py\nindex 1..2 100644\n" + diff
        with mock.patch.dict(os.environ), mock.patch.multiple(
                hook, load_merge_hook=lambda: merge_hook), mock.patch.multiple(
                merge_hook, fetch_pr_changed_paths=lambda *a: (["src/a.py"], sha),
                fetch_pr_text=lambda *a, diff=diff: diff,
                fetch_file_text=lambda *a, new=new: new):
            os.environ.pop("NO_MWC_INFRA_HOOK_DISABLE_FETCH", None)
            why = hook.classify("morrison-lab", "csci201", 120, time.monotonic() + 10)
        ok = bool(why) == infra
        print(("  ok      " if ok else "  FAIL    ") + f"a PR that changes only a {name}: {why}")
        fails += 0 if ok else 1
    return fails


def gitlab_ci_cases():
    """Ezra, 2026-12-31: GitLab CI files need no word, except in mlg (ai-config#7006)."""
    spec = importlib.util.spec_from_file_location("mwc_ask_hook", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    merge_hook = hook.load_merge_hook()
    fails = 0
    for repo, infra in (("pds", True), ("mlg", False)):
        with mock.patch.dict(os.environ), mock.patch.multiple(
                hook, load_merge_hook=lambda: merge_hook), mock.patch.multiple(
                merge_hook, fetch_pr_changed_paths=lambda *a: ([".gitlab-ci.yml"], "a" * 40),
                fetch_pr_text=lambda *a: None, fetch_file_text=lambda *a: None):
            os.environ.pop("NO_MWC_INFRA_HOOK_DISABLE_FETCH", None)
            why = hook.classify("morrison-lab", repo, 15, time.monotonic() + 10)
        ok = bool(why) == infra
        print(("  ok      " if ok else "  FAIL    ") + f"a GitLab CI change in {repo}: {why}")
        fails += 0 if ok else 1
    return fails


def figure_theme_cases():
    """Ezra, 2026-12-29: a .qmd PR that only drops local theme_bw() layers needs no word,
    except in the psw book, whose pages need it for every change (ai-config#7979)."""
    spec = importlib.util.spec_from_file_location("mwc_ask_hook", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    merge_hook = hook.load_merge_hook()
    old = "```{r}\nggplot(d) +\n  geom_point() +\n  theme_bw()\n```\n"
    fails = 0
    for repo, name, new, infra in (
            ("rme", "a theme_bw layer", "```{r}\nggplot(d) +\n  geom_point()\n```\n", True),
            ("psw", "a theme_bw layer", "```{r}\nggplot(d) +\n  geom_point()\n```\n", False),
            ("rme", "a theme_bw layer and a geom", "```{r}\nggplot(d)\n```\n", False)):
        diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                            "a/_subfiles/a.qmd", "b/_subfiles/a.qmd"))
        diff = "diff --git a/_subfiles/a.qmd b/_subfiles/a.qmd\nindex 1..2 100644\n" + diff
        with mock.patch.dict(os.environ), mock.patch.multiple(
                hook, load_merge_hook=lambda: merge_hook), mock.patch.multiple(
                merge_hook, fetch_pr_changed_paths=lambda *a: (["_subfiles/a.qmd"], "a" * 40),
                fetch_pr_text=lambda *a, diff=diff: diff,
                fetch_file_text=lambda *a, new=new: new):
            os.environ.pop("NO_MWC_INFRA_HOOK_DISABLE_FETCH", None)
            why = hook.classify("morrison-lab", repo, 2079, time.monotonic() + 10)
        ok = bool(why) == infra
        print(("  ok      " if ok else "  FAIL    ") + f"a {repo} PR that drops only {name}: {why}")
        fails += 0 if ok else 1
    return fails


def filter_list_cases():
    """psw#1107: a vendored filter plus its line in `_quarto.yml` needs no word."""
    spec = importlib.util.spec_from_file_location("mwc_ask_hook", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    merge_hook = hook.load_merge_hook()
    old = "project:\n  type: website\nformat:\n  pdf:\n    filters:\n      - a/x.lua\n"
    entry = "      # Number the examples.\n      - _extensions/Morrison-Lab/qwx/y.lua\n"
    fails = 0
    for name, new, infra in (
            ("a filter-list entry", old + entry, True),
            ("a filter-list entry and the site type",
             old.replace("website", "book") + entry, False)):
        diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                            "a/_quarto.yml", "b/_quarto.yml"))
        diff = "diff --git a/_quarto.yml b/_quarto.yml\nindex 1..2 100644\n" + diff
        diff += ("diff --git a/CLAUDE.md b/CLAUDE.md\nindex 1..2 100644\n"
                 "--- a/CLAUDE.md\n+++ b/CLAUDE.md\n@@ -1 +1,2 @@\n a\n+b\n")
        with mock.patch.dict(os.environ), mock.patch.multiple(
                hook, load_merge_hook=lambda: merge_hook), mock.patch.multiple(
                merge_hook,
                fetch_pr_changed_paths=lambda *a: (["_quarto.yml", "CLAUDE.md"], "a" * 40),
                fetch_pr_text=lambda *a, diff=diff: diff,
                fetch_file_text=lambda *a, new=new: new):
            os.environ.pop("NO_MWC_INFRA_HOOK_DISABLE_FETCH", None)
            why = hook.classify("morrison-lab", "psw", 1107, time.monotonic() + 10)
        ok = bool(why) == infra
        print(("  ok      " if ok else "  FAIL    ") + f"a PR that changes {name}: {why}")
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
    blind_fails, blind_ran = blind_cases()
    fails += blind_fails
    fails += refusal_cases()
    fails += state_cases()
    fails += docstring_cases()
    fails += filter_list_cases()
    fails += figure_theme_cases()
    fails += gitlab_ci_cases()
    rc, out = run(POST, "a-mwc-" * 30000 + "~", timeout=5)
    print(("  ok      " if rc == 0 else "  FAIL    ") + "a long hyphenated token stays fast")
    fails += 0 if rc == 0 else 1
    total = len(CASES) + 11 + blind_ran + 3 * len(REFUSAL_CASES) + len(STATE_CASES)
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

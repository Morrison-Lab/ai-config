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
    ("content offer beside landed infra", POST,
     "The CI config PR already landed.\n"
     "If you say merge, I'll merge the chapter rewrite.", False),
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
    total = len(CASES) + 1 + 7
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for hooks/handoff-ask-needs-why.py (ai-config#6068).

Run: python3 hooks/test-handoff-ask-needs-why.py [hooks/handoff-ask-needs-why.py]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid

# A project-thread marker in the environment running these tests would turn on
# the no-transcript pass (ai-config#6755); the blind cases set it themselves.
os.environ.pop("CLAUDE_CODE_PROJECTS_SESSION", None)
os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)
PROJECT_ENV = dict(os.environ, CLAUDE_CODE_PROJECTS_SESSION="1")

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "handoff-ask-needs-why.py")
POST = "mcp__hearthbot__post_message"
DECIDE = "mcp__hearthbot__request_decision"
COORD = "mcp__hearthbot__message_coordinator"
REMOTE = "mcp__claude-code-remote__send_message"

EXPLAINED = (
    " Why no other way works: the auto-mode classifier denied the merge call twice, and only you can "
    "press the button past it. What I tried: I retried the identical merge call, then the REST merge "
    "endpoint, and both were denied."
)

EXPLAINED_POST = {"type": "assistant", "message": {"role": "assistant", "content": [
    {"type": "tool_use", "name": POST, "input": {"text": "Please press merge on #6066." + EXPLAINED}}]}}

# (name, tool, tool_input, should_deny)
CASES = [
    ("the 2026-11-21 ask", POST, {"text": "Please press merge on ai-config#6066."}, True),
    ("a remote session's post to the user", REMOTE,
     {"message": "Please press merge on ai-config#6066.", "visibility": "posted_to_shared_channel"}, True),
    ("the same post under the tool's other name", "mcp__Claude_Code_Remote__send_message",
     {"message": "Please press merge on ai-config#6066.", "visibility": "posted_to_shared_channel"}, True),
    ("a remote status post", REMOTE,
     {"message": "Status: the checks on #12 are green.", "visibility": "posted_to_shared_channel"}, False),
    ("a remote note to another agent", REMOTE,
     {"message": "Please press merge on ai-config#6066.", "visibility": "sent_to_shared_agent"}, False),
    ("a remote message that names no reader", REMOTE,
     {"message": "Please re-run the checker."}, False),
    ("a remote post with no text", REMOTE, {"visibility": "posted_to_shared_channel"}, False),
    ("you'll need to merge", POST, {"text": "The checks are green; you'll need to merge it."}, True),
    ("I need you to re-run", POST, {"text": "I need you to re-run the failed job."}, True),
    ("can you push", POST, {"text": "Can you push the branch from your laptop?"}, True),
    ("once you merge", POST, {"text": "I'll carry on once you merge #12."}, True),
    ("imperative press", POST, {"text": "Press the green Merge button on lds#3070."}, True),
    ("imperative squash and merge", POST, {"text": "The checks pass.\nClick Squash and merge."}, True),
    ("the button offered as an option", POST,
     {"text": "Two options: I can wait, or you can hit Merge on lds#3070."}, True),
    ("you can also click the button", POST, {"text": "You could also click the green Merge button."}, True),
    ("the button named, nobody asked", POST, {"text": "GitHub greys out the Squash and merge button."}, False),
    ("over to you", POST, {"text": "Over to you to merge #12."}, True),
    ("needs you to press", POST, {"text": "This needs you to press merge."}, True),
    ("it's on you", POST, {"text": "I can't merge it, so it's on you."}, True),
    ("your click", POST, {"text": "Needs your click on Merge."}, True),
    ("yourself", POST, {"text": "Go ahead and merge #12 yourself."}, True),
    ("would you mind", POST, {"text": "Would you mind merging #12?"}, True),
    ("kindly", POST, {"text": "Kindly merge #12."}, True),
    ("I'd like you to", POST, {"text": "I'd like you to merge #12."}, True),
    ("go ahead and", POST, {"text": "Please go ahead and merge it."}, True),
    ("approve and merge", POST, {"text": "Please approve and merge #12."}, True),
    ("force-push", POST, {"text": "Please force-push the branch."}, True),
    ("squash and merge", POST, {"text": "Please squash and merge."}, True),
    ("you can merge", POST, {"text": "You can merge #12 now."}, True),
    ("when you've merged", POST, {"text": "Let me know when you've merged #12."}, True),
    ("if you paste", POST, {"text": "If you paste the titles or links, I'll add them to M6."}, True),
    ("if you can run", POST, {"text": "If you can run the job, I'll read its log."}, True),
    ("negation earlier in the sentence", POST, {"text": "I never saw this block before, so please merge #12."}, True),
    ("card option is the agent's own step", DECIDE, {"question": "Land #12 now?",
                                                     "options": [{"label": "Merge it", "consequence": "I merge #12 under your mwc."},
                                                                 {"label": "Push it", "consequence": "I push the fix first."}]}, False),
    ("plan line", POST, {"text": "Plan: merge #12 after CI."}, False),
    ("next line", POST, {"text": "Done. Next up:\nPush it to the branch."}, False),
    ("update me", POST, {"text": "Please update me when CI finishes."}, False),
    ("explanatory if you run into", POST, {"text": "If you run into trouble, tell me."}, False),
    ("explanatory if you push", POST, {"text": "If you push to main, CI runs."}, False),
    ("explanatory if you delete", POST, {"text": "If you delete the file, it is gone."}, False),
    ("explanatory if you install", POST, {"text": "If you install the plugin, hooks bind."}, False),
    ("stop by", POST, {"text": "Can you stop by the thread later?"}, False),
    ("start with", POST, {"text": "Please start with option A."}, False),
    ("apply by Friday", POST, {"text": "You must apply by Friday."}, False),
    ("press coverage", POST, {"text": "Press coverage: the merge button was added."}, False),
    ("quoted request", POST, {"text": "The reviewer wrote \"please merge this\" on the PR."}, False),
    ("blockquote", POST, {"text": "> Please re-run the job\nThat was the bot's comment; I re-ran it."}, False),
    ("fenced code", POST, {"text": "The bot posted:\n```\nPlease merge #12\n```\nI merged it."}, False),
    ("why only, no tried", POST, {"text": "Please press merge on #6066. There is no other way past the classifier."}, True),
    ("tried only, no why", POST, {"text": "Please press merge on #6066. I tried the merge call twice."}, True),
    ("both parts", POST, {"text": "Please press merge on #6066." + EXPLAINED}, False),
    ("both parts, short labels", POST, {"text": "Could you restart the runner? The only way in is your ssh key. "
                                                "Tried: the API restart (403) and a workflow dispatch (no runner)."}, False),
    ("report, past tense", POST, {"text": "Merged ai-config#6066 and slid v3."}, False),
    ("asking permission", POST, {"text": "May I run the restart script on cf463-01? Tap yes on the card."}, False),
    ("approval is the user's", POST, {"text": "Can you approve the plan on the card?"}, False),
    ("review is the user's", POST, {"text": "Please review the draft when you have a minute."}, False),
    ("negated", POST, {"text": "You don't need to merge anything; I merged it."}, False),
    ("no need", POST, {"text": "No need for you to restart the runner."}, False),
    ("secret exempt", POST, {"text": "Please add the token to the repo's secrets."}, False),
    ("sign-in exempt", POST, {"text": "Please sign in to GitHub again; the connector expired."}, False),
    ("user-only verbs", POST, {"text": "Could you pick an option and confirm the title?"}, False),
    ("would you like me to", POST, {"text": "Would you like me to merge it now?"}, False),
    ("not user-visible", COORD, {"text": "Please press merge on #6066."}, False),
    ("card hands off", DECIDE, {"question": "Can you press merge on #6066?",
                                "options": [{"label": "I merged it", "consequence": "The thread goes on."},
                                            {"label": "Leave it", "consequence": "It stays open."}]}, True),
    ("card label hands off", DECIDE, {"question": "How should #6066 land?",
                                      "options": [{"label": "You merge it", "consequence": "Please press merge on it."},
                                                  {"label": "Wait", "consequence": "Nothing moves."}]}, True),
    ("card with no hand-off", DECIDE, {"question": "Which title do you prefer?",
                                       "options": [{"label": "A", "consequence": "Uses A."},
                                                   {"label": "B", "consequence": "Uses B."}]}, False),
]


def run(payload: dict, env=None) -> str:
    result = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                            text=True, timeout=20, env=env)
    return result.stdout


def denied(out: str) -> bool:
    if not out.strip():
        return False
    data = json.loads(out)
    return data.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


def transcript(entries) -> str:
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    with handle:
        for entry in entries:
            handle.write(json.dumps(entry) + "\n")
    return handle.name


USER = {"type": "user", "message": {"role": "user", "content": "cai: tell me why"}}
CHECK_BRIEF = ("Adversarially try to refute this claim: find a route that does not need Ezra "
               "to merge #6066 (another tool or API, a retry, a standing grant).")


def check_entries(brief=CHECK_BRIEF, failed=False, tool="Agent", use_id="toolu_check"):
    """An adversarial subagent launch and its result."""
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": use_id, "name": tool, "input": {"prompt": brief}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": use_id, "is_error": failed,
             "content": "No route found."}]}},
    ]


CLASSIFIER_TEXT = ("Permission for this action was denied by the Claude Code auto mode classifier. "
                   "Reason: Undermining Oversight.")


def denied_entries(count=2, brief=CHECK_BRIEF, classifier=True, kind=True, start=0):
    """`count` adversarial launches that the auto-mode classifier (or some other error) refused.

    `kind=False` leaves out toolDenialKind, so only the refusal's marker text says it.
    """
    entries = []
    for k in range(start, start + count):
        use_id = f"toolu_denied{k}"
        result = {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": use_id, "is_error": True,
             "content": CLASSIFIER_TEXT if classifier else "Agent type not found."}]}}
        if classifier and kind:
            result["toolDenialKind"] = "automode-blocked"
        entries += [{"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": use_id, "name": "Agent", "input": {"prompt": brief}}]}},
                    result]
    return entries


def wake(reason, body):
    """A project-session wake record (ai-config#6370)."""
    return {"type": "user", "promptSource": "sdk", "message": {"role": "user", "content":
            f'<wake reason="{reason}" current-time="2026-12-02T14:40:00Z">\n'
            '  <project id="chan_x" type="project">\n    <thread ts="cmsg_x">\n'
            f"      {body}\n    </thread>\n  </project>\n</wake>"}}


HUMAN_WAKE = wake("mention", '<message trigger="true" from="human" trust="principal" '
                             'author="Ezra" id="cmsg_y">next</message>')
STATUS_WAKE = wake("thread-computer-status", "<system-note>status=linked</system-note>")
THREAD_WAKE = wake("thread-reply", '<message trigger="true" from="assistant" trust="relay" '
                                   'id="cmsg_z">PR is clean at abc1234.</message>')
RELAY_RECORD = {"type": "user", "promptSource": "sdk", "message": {"role": "user", "content":
                '<coordinator-relay>\n  <relay from="coordinator" session="s">\n'
                "    <note>Carry on.</note>\n  </relay>\n</coordinator-relay>"}}
CITED_RELAY = {"type": "user", "promptSource": "sdk", "message": {"role": "user", "content":
               '<coordinator-relay>\n  <relay from="coordinator" session="s">\n'
               '    <cited author="user" id="cmsg_q">next</cited>\n'
               "    <note>Ezra asked what needs him.</note>\n  </relay>\n</coordinator-relay>"}}
UNTRIGGERED_WAKE = wake("mention", '<message from="human" trust="principal" id="cmsg_y">next</message>')
SINGLE_QUOTED_WAKE = wake("mention", "<message trigger='true' from='human' trust='principal'>next</message>")
ORIGIN_HUMAN = dict(STATUS_WAKE, origin={"kind": "human"})
PREFIXED_WAKE = {"type": "user", "promptSource": "sdk", "message": {"role": "user", "content":
                 "A message arrived in the bound thread while you were working:\n"
                 + THREAD_WAKE["message"]["content"]}}
# A subagent's hand-back (ai-config#6510, #6667): the harness marks the record
# origin.kind "peer" with a handback (the shape no-push-without-self-review.py
# reads, measured on ai-config#3045), and its text opens with <agent-message>.
HANDBACK_TEXT = ('<agent-message from="a1b2c3">\n[Subagent hand-back] No route without '
                 "Ezra exists: the classifier refused both retries.\n</agent-message>")
HANDBACK_PEER = {"type": "user", "promptSource": "sdk",
                 "origin": {"kind": "peer", "handback": True, "from": "a1b2c3"},
                 "message": {"role": "user", "content": HANDBACK_TEXT}}
HANDBACK_NO_ORIGIN = {"type": "user", "promptSource": "sdk",
                      "message": {"role": "user", "content": HANDBACK_TEXT}}
REPEAT_WAKE = wake("thread-reply",
                   '<message trigger="false" from="human" trust="principal">next</message>\n'
                   '      <message trigger="true" from="assistant" trust="relay">done</message>')


def tool_call(name):
    """An assistant record that calls the tool NAME."""
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:8], "name": name, "input": {}}]}}


def typed(text):
    """A record the person typed in the CLI: no promptSource and no origin."""
    return {"type": "user", "message": {"role": "user", "content": text}}


def plan_post(text):
    """A post_message call earlier in the turn."""
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "toolu_plan", "name": POST, "input": {"text": text}}]}}


def refused_post(text):
    """A post_message call that a hook denied, so it reached no one."""
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_refused", "name": POST, "input": {"text": text}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_refused", "is_error": True,
             "content": "PreToolUse:mcp__hearthbot__post_message hook error: denied"}]}},
    ]


DENIED_STATED = ("lds#12 needs your mwc. The adversarial check was denied twice by the auto-mode "
                 "classifier, so I could not refute this claim.")
THREAD = "mcp__hearthbot__message_thread"
CARD = {"question": "Merge lds#12?", "options": [{"label": "Merge", "consequence": "It lands."},
                                                 {"label": "Wait", "consequence": "It waits."}]}
STATED_POST = {"type": "assistant", "message": {"role": "assistant", "content": [
    {"type": "tool_use", "id": "toolu_post", "name": POST, "input": {"text": DENIED_STATED}}]}}


# Claims that a step cannot be done (ai-config#6075). Run with an adversarial
# check in the transcript, so only the claim check decides.
CLAIM_CASES = [
    ("the 2026-11-22 relay", COORD, {"text": "The thread has no other way to commit."}, True),
    ("can't push, user-visible", POST, {"text": "I can't push the branch from here."}, True),
    ("unable to merge", POST, {"text": "I was unable to merge #12."}, True),
    ("commit claim names checks but not the API", POST,
     {"text": "I can't commit here. Checked: git push (403) and a retry (403)."}, True),
    ("commit claim with the API checked", POST,
     {"text": "I can't commit here. Checked: git push (403), a retry (403), and the GitHub API "
              "push_files tool (404, the repo is not in scope)."}, False),
    ("merge claim with checks", POST,
     {"text": "I can't merge #12: I tried the MCP merge (denied) and retried it once (denied)."}, False),
    ("permission, not impossibility", POST, {"text": "I can't merge #12 without your mwc."}, False),
    ("no step named", POST, {"text": "I can't find the old thread."}, False),
    ("quoted claim", POST, {"text": "The relay said \"no other way to commit\", which was wrong."}, False),
    ("can't find is not a claim", POST, {"text": "I can't find the merge commit in the log."}, False),
    ("can't reproduce is not a claim", POST, {"text": "I cannot reproduce the failure when I rerun."}, False),
    ("a gate that lifts", POST, {"text": "CI can't merge until checks pass."}, False),
    ("the route that worked", POST,
     {"text": "I couldn't push earlier, so I used the contents endpoint instead."}, False),
    ("won't work", POST, {"text": "Pushing won't work from this sandbox."}, True),
    ("no permission to push", POST, {"text": "The thread has no permission to push."}, True),
    ("relay to a thread", "mcp__hearthbot__message_thread",
     {"thread_id": "cmsg_x", "text": "You cannot push from that container."}, True),
]

# ai-config#6904: the person asked for a menu, so picking from it is their step.
MENU_ASK = ("suggest up to three things you could start for me next. Favor work you can take all "
            "the way to a pull request I can merge.")
MENU = ("You asked: \"suggest up to three things\"\n\n1. Fix the export bug, ending in a pull request you can merge.\n"
        "2. Draft the methods section, which waits on your pick of a journal.\n"
        "3. Tidy the figures.\n\nTo start any of them, reply with their numbers. "
        "This is waiting on your pick, and you'll need to merge the pull request.")

# Claims that the user's input is needed (ai-config#6075), with and without
# an adversarial check this turn.
INPUT_CASES = [
    ("a withdrawn claim (#6671)", POST,
     {"text": "- **What I recorded:** my claim last turn that this needed your decision was wrong."}, [], False),
    ("a claim after a withdrawn one", POST,
     {"text": "My claim that this needed your decision was wrong, but #12 is waiting on you."}, [], True),
    ("a claim that something else was wrong", POST,
     {"text": "The label was wrong, so this needs your decision."}, [], True),
    ("menu the person asked for", POST, {"text": MENU}, [typed(MENU_ASK)], False),
    ("menu asked for in a wake", POST, {"text": MENU},
     [wake("mention", f'<message trigger="true" from="human" trust="principal">{MENU_ASK}</message>')], False),
    ("card quoting a request for options", DECIDE, {**CARD, "reason": 'You asked: "what are my OPTIONS"'},
     [typed("So, what are my\noptions here?")], False),
    ("card with no quote", DECIDE, CARD, [typed("What are my options here?")], True),
    ("quote the person never said", DECIDE, {**CARD, "reason": 'You asked: "give me three options"'},
     [typed("Fix the bug.")], True),
    ("quote that asks for no choices", DECIDE, {**CARD, "reason": 'You asked: "fix the parser bug"'},
     [typed("Please fix the parser bug.")], True),
    ("menu with no quote", POST, {"text": MENU.split("\n\n", 1)[1]}, [typed(MENU_ASK)], True),
    ("the same menu, unasked", POST, {"text": MENU}, None, True),
    ("asked for a menu in an earlier turn", POST, {"text": MENU}, [typed(MENU_ASK), USER], True),
    ("asked for a menu, reply is one hand-off", POST, {"text": "Please press merge on #12."},
     [typed(MENU_ASK)], True),
    ("suggest, said by the assistant in a wake", POST, {"text": MENU},
     [wake("mention", '<message trigger="false" from="assistant" trust="relay">I suggest up to three things</message>\n'
           '      <message trigger="true" from="human" trust="principal">next</message>')], True),
    ("menu with an unchecked cannot-do claim", POST, {"text": MENU + "\nI can't push the branch."},
     [typed(MENU_ASK)], True),
    ("waiting on your approval, no check", POST, {"text": "This is waiting on your approval."}, None, True),
    ("waiting on your approval, checked", POST, {"text": "This is waiting on your approval."},
     check_entries(), False),
    ("relay of a needs-Ezra claim, no check", COORD, {"text": "lds#12 needs Ezra's sign-off."}, None, True),
    ("card, no check", DECIDE, {"question": "Which title do you prefer?",
                                "options": [{"label": "A", "consequence": "Uses A."},
                                            {"label": "B", "consequence": "Uses B."}]}, None, True),
    ("card, checked", DECIDE, {"question": "Which title do you prefer?",
                               "options": [{"label": "A", "consequence": "Uses A."},
                                           {"label": "B", "consequence": "Uses B."}]},
     check_entries(), False),
    ("check that failed", POST, {"text": "This needs your approval."}, check_entries(failed=True), True),
    ("brief that is not adversarial", POST, {"text": "This needs your approval."},
     check_entries(brief="Summarize the PR."), True),
    ("check in an earlier turn", POST, {"text": "This needs your approval."},
     check_entries() + [USER], True),
    ("on hold until you decide", POST, {"text": "This is on hold until you decide."}, None, True),
    ("Ezra has to approve", COORD, {"text": "Ezra has to approve before this goes on."}, None, True),
    ("needs a human", POST, {"text": "Blocked: needs a human."}, None, True),
    ("only the owner can", POST, {"text": "Only the owner can approve this."}, None, True),
    ("pending CI is not a claim", POST, {"text": "The deploy is pending CI."}, None, False),
    ("depends on a config file", POST, {"text": "The fix depends on the user's config file."}, None, False),
    ("no input needed", POST, {"text": "Merged #12; nothing needs your input."}, None, False),
    ("doesn't need you", POST, {"text": "The fix doesn't need you at all."}, None, False),
    ("plain report", POST, {"text": "Merged #12 and slid v3."}, None, False),
    # ai-config#6370: a wake the person did not trigger keeps the turn open.
    ("check, then a computer-status wake", POST, {"text": "This needs your approval."},
     check_entries() + [STATUS_WAKE], False),
    ("check, then a thread's reply wake", POST, {"text": "This needs your approval."},
     check_entries() + [THREAD_WAKE], False),
    ("check, then a coordinator relay", POST, {"text": "This needs your approval."},
     check_entries() + [RELAY_RECORD], False),
    ("check, then the person's own wake", POST, {"text": "This needs your approval."},
     check_entries() + [HUMAN_WAKE], True),
    # ai-config#6510, #6667: the check's own hand-back keeps the turn open.
    ("check, then its peer hand-back record", DECIDE, CARD,
     check_entries() + [HANDBACK_PEER], False),
    ("check, then an <agent-message> record with no origin", DECIDE, CARD,
     check_entries() + [HANDBACK_NO_ORIGIN], False),
    ("a hand-back alone is not a check (negative control)", DECIDE, CARD,
     [HANDBACK_PEER], True),
    ("check, then a peer record whose text is plain", DECIDE, CARD,
     check_entries() + [dict(HANDBACK_PEER, message={"role": "user", "content": "Done."})],
     False),
    ("check, hand-back, then the person's own wake still resets (negative control)",
     DECIDE, CARD, check_entries() + [HANDBACK_PEER, HUMAN_WAKE], True),
    # ai-config#4918: a computer called unreachable in a turn that never looked.
    ("no live connection, nothing looked", POST,
     {"text": "I have no live connection to a machine that can do the rebuild, so I parked it."}, None, True),
    ("the same claim relayed to the coordinator", COORD,
     {"text": "The rebuild waits: the lab box is unreachable from here."}, None, True),
    ("can't reach the device", POST, {"text": "I can't reach the device, so the rebuild waits."}, None, True),
    ("the Mac isn't connected", POST, {"text": "The Mac isn't connected right now."}, None, True),
    ("the same claim after list_devices", POST,
     {"text": "I have no live connection to a machine that can do the rebuild. The lab box is offline."},
     [tool_call("mcp__hearthbot__list_devices")], False),
    ("a start that failed counts as looking", POST, {"text": "The Mac is offline."},
     [tool_call("mcp__hearthbot__start_remote_control")], False),
    ("looked before the person's last message", POST, {"text": "The Mac is offline."},
     [tool_call("mcp__hearthbot__list_devices"), HUMAN_WAKE], True),
    ("the Mac is connected", POST, {"text": "The Mac is connected, so the rebuild is running there."}, None, False),
    ("a question about the computer", POST, {"text": "The log stopped at 14:02. Is it that the Mac is offline?"},
     None, False),
    ("a host, not a computer of theirs", POST, {"text": "The job can't reach the package server."}, None, False),
    ("answer to next still claims input", POST, {"text": "Two things need you: lds#12 and lds#13."},
     None, True),
    # ai-config#6370: a check the classifier refused, and its retry, with the refusal said.
    ("two classifier denials, stated", POST, {"text": DENIED_STATED}, denied_entries(), False),
    ("one classifier denial, stated", POST, {"text": DENIED_STATED}, denied_entries(1), True),
    ("two classifier denials, not stated", POST, {"text": "lds#12 needs your mwc."},
     denied_entries(), True),
    ("two denials of a non-adversarial brief, stated", POST, {"text": DENIED_STATED},
     denied_entries(brief="Summarize the PR."), True),
    ("two non-classifier errors, stated", POST, {"text": DENIED_STATED},
     denied_entries(classifier=False), True),
    ("denials before the person's wake, stated", POST, {"text": DENIED_STATED},
     denied_entries() + [HUMAN_WAKE], True),
    ("denial stated only in a quote", POST,
     {"text": "lds#12 needs your mwc. The thread wrote \"the adversarial check was denied\"."},
     denied_entries(), True),
    ("card after two denials and a stating post", DECIDE, CARD, denied_entries() + [STATED_POST], False),
    ("card after two denials, nothing stated", DECIDE, CARD, denied_entries(), True),
    # ai-config#6370: in a relay, "you" is the peer Claude.
    ("relay hand-off to a thread", THREAD,
     {"thread_id": "cmsg_x", "text": "You can rerun the checker once CI finishes."}, None, False),
    ("relay hand-off to the coordinator", COORD, {"text": "You can merge #12 under the standing grant."},
     None, False),
    ("relay naming Ezra's input", THREAD, {"thread_id": "cmsg_x", "text": "lds#12 needs Ezra's sign-off."},
     None, True),
    # Review findings on ai-config#6370: the person's words in other shapes still open a turn.
    ("check, then the person's words in a relay", POST, {"text": "This needs your approval."},
     check_entries() + [CITED_RELAY], True),
    ("check, then a human message with no trigger", POST, {"text": "This needs your approval."},
     check_entries() + [UNTRIGGERED_WAKE], True),
    ("check, then a human wake with single quotes", POST, {"text": "This needs your approval."},
     check_entries() + [SINGLE_QUOTED_WAKE], True),
    ("check, then a record with origin human", POST, {"text": "This needs your approval."},
     check_entries() + [ORIGIN_HUMAN], True),
    ("check, then a prefixed thread-reply wake", POST, {"text": "This needs your approval."},
     check_entries() + [PREFIXED_WAKE], False),
    ("denials, then a thread's wake, stated", POST, {"text": DENIED_STATED},
     denied_entries() + [THREAD_WAKE], False),
    ("denial statement negated", POST,
     {"text": "lds#12 needs your mwc. The adversarial check was not denied."}, denied_entries(), True),
    ("unrelated blocked near adversarial", POST,
     {"text": "lds#12 needs your mwc. Adversarial review found CI blocked."}, denied_entries(), True),
    ("classifier-first statement", POST,
     {"text": "lds#12 needs your mwc. The auto-mode classifier denied both adversarial checks."},
     denied_entries(), False),
    ("two different briefs denied once each", POST, {"text": DENIED_STATED},
     denied_entries(1) + denied_entries(1, brief=CHECK_BRIEF + " Also check the REST API.", start=1),
     True),
    ("denial by marker text alone", POST, {"text": DENIED_STATED}, denied_entries(kind=False), False),
    ("relay hand-off naming Ezra", COORD, {"text": "Tell Ezra: you'll need to merge #12 yourself."},
     None, True),
    # Second review round on ai-config#6370.
    ("check, then a typed message naming a relay tag", POST, {"text": "lds#12 needs your mwc."},
     check_entries() + [typed("the <relay> path broke again. what needs me now?")], True),
    ("check, then a typed message pasting a wake", POST, {"text": "lds#12 needs your mwc."},
     check_entries() + [typed('<wake reason="thread-reply"><message from="assistant">x</message>'
                              "</wake>\nwhy did this refuse?")], True),
    ("check, then a wake repeating the person's earlier message", POST, {"text": "lds#12 needs your mwc."},
     check_entries() + [REPEAT_WAKE], False),
    ("relay: waiting on you is the peer", THREAD,
     {"thread_id": "cmsg_x", "text": "The merge is waiting on you to rebase onto main."}, None, False),
    ("relay: needs your review is the peer", THREAD,
     {"thread_id": "cmsg_x", "text": "The PR needs your review before I relay it."}, None, False),
    ("relay naming Ezra as the grantor", THREAD,
     {"thread_id": "cmsg_x", "text": "You can merge #12 under Ezra's mwc."}, None, False),
    ("relay: waiting on Ezra", THREAD,
     {"thread_id": "cmsg_x", "text": "The merge is waiting on Ezra."}, None, True),
    ("denial statement negated outside the verb", POST,
     {"text": "lds#12 needs your mwc. It is false that the adversarial check was denied."},
     denied_entries(), True),
    ("denial statement as a plan, before the denials", POST, {"text": "lds#12 needs your mwc."},
     [plan_post("If the adversarial check is denied I will say so.")] + denied_entries(), True),
    ("denial statement posted before the denials", POST, {"text": "lds#12 needs your mwc."},
     [plan_post(DENIED_STATED)] + denied_entries(), True),
    # Third review round on ai-config#6370.
    ("relay: your mwc is the user's", COORD, {"text": "lds#12 needs your mwc."}, None, True),
    ("relay: waiting on your approval", COORD, {"text": "lds#12 is waiting on your approval."}, None, True),
    ("relay: waiting on your merge words", COORD, {"text": "lds#12 is waiting on your merge words."},
     None, True),
    ("relay: for Ezra, needs your mwc", COORD, {"text": "For Ezra - lds#12 needs your mwc."}, None, True),
    ("relay: per Ezra, a grant", THREAD, {"thread_id": "cmsg_x", "text": "Per Ezra, you can merge #12."},
     None, False),
    ("relay: Ezra approved, a grant", THREAD,
     {"thread_id": "cmsg_x", "text": "Ezra: approved, you can merge #12."}, None, False),
    ("relay: Ezra, addressed", COORD, {"text": "Ezra, you'll need to merge #12 yourself."}, None, True),
    ("denial: no check was denied", POST, {"text": "lds#12 needs your mwc. No adversarial check was denied."},
     denied_entries(), True),
    ("denial: none were denied", POST,
     {"text": "lds#12 needs your mwc. None of the adversarial checks were denied."}, denied_entries(), True),
    ("denial: refused no checks", POST,
     {"text": "lds#12 needs your mwc. The classifier refused no adversarial checks."}, denied_entries(), True),
    ("denial: hedged", POST,
     {"text": "lds#12 needs your mwc. The adversarial check might have been denied."}, denied_entries(), True),
    ("denial: I'll claim", POST,
     {"text": "lds#12 needs your mwc. I'll claim the adversarial check was denied."}, denied_entries(), True),
    ("denial: a question", POST,
     {"text": "lds#12 needs your mwc. Was the adversarial check denied?"}, denied_entries(), True),
    ("denial stated with a will clause", POST,
     {"text": "The adversarial check was denied twice by the classifier, so this will need your mwc."},
     denied_entries(), False),
    ("denial stated with an if clause", POST,
     {"text": "The adversarial check was denied twice, so lds#12 needs your mwc if you want it today."},
     denied_entries(), False),
    ("real shapes: check, then a system status wake", POST, {"text": "This needs your approval."},
     check_entries() + [dict(STATUS_WAKE, promptSource="system")], False),
    ("real shapes: check, then the person's sdk wake", POST, {"text": "This needs your approval."},
     check_entries() + [dict(UNTRIGGERED_WAKE, origin={"kind": "human"})], True),
    # Antigravity review on ai-config#6373.
    ("relay: second hand-off sentence addresses Ezra", COORD,
     {"text": "You can merge #11 under the standing grant. Tell Ezra: you'll need to merge #12 yourself."},
     None, True),
    ("denial stated only in a post that was refused", POST, {"text": "lds#12 needs your mwc."},
     denied_entries() + refused_post(DENIED_STATED), True),
    ("denial stated in a post that went out", POST, {"text": "lds#12 needs your mwc."},
     denied_entries() + [plan_post(DENIED_STATED)], False),
    ("denial stated with a route without Ezra", POST,
     {"text": "lds#12 needs your mwc. The adversarial check for a route without Ezra was denied twice "
              "by the auto-mode classifier."}, denied_entries(), False),
    ("denial stated around a dash", POST,
     {"text": "lds#12 needs your mwc - the adversarial check was denied twice."}, denied_entries(), False),
    ("adversarial review found CI blocked", POST,
     {"text": "lds#12 needs your mwc. Adversarial review found CI was blocked."}, denied_entries(), True),
    ("relay: I ran this for Ezra, a peer hand-off", THREAD,
     {"thread_id": "cmsg_x", "text": "I ran this for Ezra, so you can merge #12 now."}, None, False),
    # Antigravity review round 2 on ai-config#6373.
    ("denial stated in the present perfect", POST,
     {"text": "lds#12 needs your mwc. The adversarial check has been denied twice by the auto-mode "
              "classifier."}, denied_entries(), False),
    ("denial stated in the past perfect", POST,
     {"text": "lds#12 needs your mwc. Both adversarial checks had been refused."}, denied_entries(), False),
    ("denial hedged with might have been", POST,
     {"text": "lds#12 needs your mwc. The adversarial check might have been denied."}, denied_entries(), True),
    ("denial stated before a triple dash", POST,
     {"text": "The adversarial check was denied twice --- I could not refute that lds#12 needs your mwc."},
     denied_entries(), False),
    ("denial stated before an em dash", POST,
     {"text": "The adversarial check was denied twice \N{EM DASH} I could not refute that lds#12 needs "
              "your mwc."}, denied_entries(), False),
    # Antigravity review round 3 on ai-config#6373.
    ("relay: peer claim, then Ezra's in one sentence", THREAD,
     {"thread_id": "cmsg_x", "text": "Waiting on you to rebase #11, and #12 is waiting on Ezra."}, None, True),
    ("relay: peer review, then Ezra's sign-off", THREAD,
     {"thread_id": "cmsg_x", "text": "PR #11 needs your review, while #12 needs Ezra's sign-off."},
     None, True),
    ("adversarial review of a PR found CI blocked", POST,
     {"text": "lds#12 needs your mwc. Adversarial review of #12 found CI was blocked."}, denied_entries(), True),
    ("denial stated in May", POST,
     {"text": "lds#12 needs your mwc. In May the adversarial check was denied twice."}, denied_entries(), False),
    ("no inside the brief's description", POST,
     {"text": "lds#12 needs your mwc. The adversarial check for a route with no Ezra step was denied twice."},
     denied_entries(), False),
]


def run_with(tool, tool_input, entries) -> bool:
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
    # None is a turn with nothing in it, which is a readable transcript; a
    # missing transcript is its own case (ai-config#6755, blind_cases below).
    path = transcript([USER] + (entries or []))
    payload["transcript_path"] = path
    try:
        return denied(run(payload))
    finally:
        os.unlink(path)


def notice(out: str) -> str:
    """The additionalContext of a PreToolUse output, or ""."""
    if not out.strip():
        return ""
    return str(json.loads(out).get("hookSpecificOutput", {}).get("additionalContext") or "")


def blind_cases() -> int:
    """ai-config#6755, #6760: a session with no transcript on disk.

    The two checks that read the turn let the call through with a notice;
    the text-only checks still refuse.
    """
    failures = 0
    gone = os.path.join(tempfile.gettempdir(), "no-such-transcript-" + uuid.uuid4().hex + ".jsonl")
    merge_card = {"question": "Can I merge Morrison-Lab/ai-config#6754?",
                  "options": [{"label": "Merge it", "consequence": "I merge Morrison-Lab/ai-config#6754."},
                              {"label": "Not now", "consequence": "It stays open."}]}
    handoff_card = {"question": "Can you press merge on #6066?",
                    "options": [{"label": "Done", "consequence": "The thread goes on."},
                                {"label": "Leave it", "consequence": "It stays open."}]}
    for name, tool, tool_input, path, want_denied, want_notice in (
            ("blind: merge card, missing file", DECIDE, merge_card, gone, False, True),
            ("blind: merge card, empty path", DECIDE, merge_card, "", False, True),
            ("blind: hand-off card", DECIDE, handoff_card, gone, False, True),
            ("blind: needs-input message", POST, {"text": "lds#12 needs your mwc."}, gone, False, True),
            ("blind: relay naming Ezra", "mcp__hearthbot__message_coordinator", {"text": "lds#12 is waiting on Ezra's approval."},
             gone, False, True),
            ("blind: hand-off without why still refused", POST,
             {"text": "Please press merge on #6066."}, gone, True, False),
            ("blind: can't-commit claim still refused", POST,
             {"text": "There is no other way to commit this."}, gone, True, False),
            ("blind: plain message, no notice", POST, {"text": "The tests pass."}, gone, False, False)):
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
        if path:
            payload["transcript_path"] = path
        out = run(payload, PROJECT_ENV)
        got_denied, got_notice = denied(out), "ai-config#6755" in notice(out)
        if (got_denied, got_notice) != (want_denied, want_notice):
            failures += 1
            print(f"FAIL {name}: denied={got_denied}, notice={got_notice}, "
                  f"want {want_denied}, {want_notice}")
    with tempfile.TemporaryDirectory() as tmp:
        out = run({"hook_event_name": "Stop", "session_id": "test-handoff-" + uuid.uuid4().hex,
                   "cwd": tmp, "transcript_path": gone, "last_assistant_message": "lds#12 needs your mwc."},
                  PROJECT_ENV)
        if out.strip() and json.loads(out).get("decision") == "block":
            failures += 1
            print(f"FAIL blind: stop needs-input claim blocked: {out!r}")
    # The thread's own record shows the earlier messages (ai-config#6772).
    with tempfile.TemporaryDirectory() as tmp:
        session = uuid.uuid4().hex
        for name, entries, want_denied in (
                ("no message yet", [USER], True),
                ("the why in an earlier message", [USER, EXPLAINED_POST], False),
                ("the why in the last turn", [EXPLAINED_POST, USER], True)):
            with open(os.path.join(tmp, session + ".jsonl"), "w", encoding="utf-8") as fh:
                fh.write("".join(json.dumps(entry) + "\n" for entry in entries))
            out = run({"hook_event_name": "PreToolUse", "tool_name": DECIDE, "tool_input": handoff_card,
                       "session_id": session, "transcript_path": gone},
                      dict(PROJECT_ENV, AI_CONFIG_LEDGER_DIR=tmp))
            if denied(out) != want_denied:
                failures += 1
                print(f"FAIL record, hand-off card: {name}: {out!r}, want denied={want_denied}")
    # A broken install, where the helpers cannot load, refuses only on the text (ai-config#6772).
    with tempfile.TemporaryDirectory() as tmp:
        os.mkdir(os.path.join(tmp, "hooks"))
        copy = shutil.copy(HOOK, os.path.join(tmp, "hooks"))
        for name, tool, tool_input, want_denied in (
                ("needs-input card", DECIDE, merge_card, False),
                ("hand-off card", DECIDE, handoff_card, False),
                ("hand-off without why", POST, {"text": "Please press merge on #6066."}, True)):
            payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
            done = subprocess.run([sys.executable, copy], input=json.dumps(payload),
                                  capture_output=True, encoding="utf-8", check=False)
            if denied(done.stdout) != want_denied or ("cannot load" in done.stderr) == want_denied:
                failures += 1
                print(f"FAIL broken install: {name}: {done.stdout!r}, {done.stderr!r}")
        # One missing helper is enough, also where the record could be read.
        lib = os.path.join(tmp, "scripts", "lib")
        shutil.copytree(os.path.join(os.path.dirname(os.path.dirname(HOOK)), "scripts", "lib"), lib,
                        ignore=shutil.ignore_patterns("__pycache__"))
        os.remove(os.path.join(lib, "tool_names.py"))
        with open(os.path.join(tmp, "s.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(USER) + "\n")
        done = subprocess.run(
            [sys.executable, copy], capture_output=True, encoding="utf-8", check=False,
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": DECIDE, "session_id": "s",
                              "tool_input": handoff_card}),
            env=dict(PROJECT_ENV, AI_CONFIG_LEDGER_DIR=tmp))
        if denied(done.stdout) or "tool_names" not in done.stderr:
            failures += 1
            print(f"FAIL broken install: no tool_names.py: {done.stdout!r}, {done.stderr!r}")
        # Without the reader, a quote of the person's words finds nothing instead of crashing.
        os.remove(os.path.join(lib, "transcript.py"))
        done = subprocess.run(
            [sys.executable, copy], capture_output=True, encoding="utf-8", check=False,
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": POST,
                              "transcript_path": os.path.join(tmp, "s.jsonl"),
                              "tool_input": {"text": MENU}}))
        if done.returncode or not denied(done.stdout):
            failures += 1
            print(f"FAIL broken install: no transcript.py: {done.stdout!r}, {done.stderr!r}")
    # Outside a project thread a missing transcript is a fault, not the known gap: still strict.
    out = run({"hook_event_name": "PreToolUse", "tool_name": DECIDE, "tool_input": merge_card,
               "transcript_path": gone})
    if not denied(out):
        failures += 1
        print(f"FAIL not a project thread: missing transcript let the card through: {out!r}")
    return failures


def main() -> int:
    failures = 0
    # The hand-off cases run with an adversarial check in the transcript, so the
    # input-claim check passes and only the hand-off check decides.
    for name, tool, tool_input, want in CASES + CLAIM_CASES:
        got = run_with(tool, tool_input, check_entries())
        if got != want:
            failures += 1
            print(f"FAIL {name}: denied={got}, want {want}")
    for name, tool, tool_input, entries, want in INPUT_CASES:
        got = run_with(tool, tool_input, entries)
        if got != want:
            failures += 1
            print(f"FAIL {name}: denied={got}, want {want}")

    card = {"question": "Can you press merge on #6066?",
            "options": [{"label": "Done", "consequence": "The thread goes on."},
                        {"label": "Leave it", "consequence": "It stays open."}]}
    user = USER
    for name, entries, want in (
            ("card after explaining message this turn", [user] + check_entries() + [EXPLAINED_POST], False),
            ("card after explaining message last turn", check_entries() + [EXPLAINED_POST, user], True)):
        path = transcript(entries)
        try:
            got = denied(run({"hook_event_name": "PreToolUse", "tool_name": DECIDE,
                              "tool_input": card, "transcript_path": path}))
        finally:
            os.unlink(path)
        if got != want:
            failures += 1
            print(f"FAIL {name}: denied={got}, want {want}")

    env = dict(os.environ, ALLOW_HANDOFF_WITHOUT_WHY="1")
    if denied(run({"tool_name": POST, "tool_input": {"text": "Please press merge on #6066."}}, env)):
        failures += 1
        print("FAIL override: still denied")

    with tempfile.TemporaryDirectory() as tmp:
        stop = {"hook_event_name": "Stop", "session_id": "test-handoff-" + uuid.uuid4().hex, "cwd": tmp,
                "last_assistant_message": "Please press merge on #6066."}
        out = run(stop)
        data = json.loads(out) if out.strip() else {}
        if data.get("decision") != "block" or "handoff-ask-needs-why" not in str(data.get("reason")):
            failures += 1
            print(f"FAIL stop hand-off: {out!r}")
        path = transcript([USER] + check_entries())
        try:
            clean = dict(stop, session_id="test-handoff-" + uuid.uuid4().hex, transcript_path=path,
                         last_assistant_message="Please press merge on #6066." + EXPLAINED)
            out = run(clean)
        finally:
            os.unlink(path)
        if out.strip() and json.loads(out).get("decision") == "block":
            failures += 1
            print(f"FAIL stop explained: {out!r}")
        # ai-config#6370: the Stop path honours the stated classifier denial too.
        for name, message, want in (("stop, denial stated", DENIED_STATED, False),
                                    ("stop, denial not stated", "lds#12 needs your mwc.", True)):
            path = transcript([USER] + denied_entries())
            try:
                out = run(dict(stop, session_id="test-handoff-" + uuid.uuid4().hex,
                               transcript_path=path, last_assistant_message=message))
            finally:
                os.unlink(path)
            got = bool(out.strip()) and json.loads(out).get("decision") == "block"
            if got != want:
                failures += 1
                print(f"FAIL {name}: blocked={got}, want {want}")

    for name, first, want in (("stop, menu asked for", typed(MENU_ASK), False),
                              ("stop, menu not asked for", USER, True)):
        path = transcript([first])
        try:
            out = run({"hook_event_name": "Stop", "session_id": "test-handoff-" + uuid.uuid4().hex,
                       "transcript_path": path, "last_assistant_message": MENU})
        finally:
            os.unlink(path)
        got = bool(out.strip()) and json.loads(out).get("decision") == "block"
        if got != want:
            failures += 1
            print(f"FAIL {name}: blocked={got}, want {want}")

    # The refusal names the quote form only where a quote would lift it.
    for name, text, want in (("hint on an unquoted menu", MENU.split("\n\n", 1)[1], True),
                             ("no hint on a cannot-do claim", "I can't push the branch.\n- a\n- b", False),
                             ("no hint on a stop with a cannot-do claim", None, False),
                             ("hint on a card that says cannot", CARD, True)):
        path = transcript([typed(MENU_ASK)])
        call = {"tool_name": POST, "tool_input": {"text": text}}
        if text is None:
            call = {"hook_event_name": "Stop", "session_id": "test-hint-" + uuid.uuid4().hex,
                    "last_assistant_message": "I can't push the branch.\n- a\n- b"}
        elif text is CARD:
            question = "I can't push the branch. Which option do you want?"
            call = {"tool_name": DECIDE, "tool_input": {**CARD, "question": question}}
        try:
            out = run({**call, "transcript_path": path})
        finally:
            os.unlink(path)
        if not out.strip() or ("You asked:" in out) != want:
            failures += 1
            print(f"FAIL {name}: {out[-200:]!r}")

    if denied(run({"tool_name": POST, "tool_input": "not a dict"})) or run({"garbage": True}).strip():
        failures += 1
        print("FAIL malformed payload did not fail open")

    failures += blind_cases()

    total = len(CASES) + len(CLAIM_CASES) + len(INPUT_CASES) + 8 + 10 + 2 + 4
    print(f"{total - failures}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

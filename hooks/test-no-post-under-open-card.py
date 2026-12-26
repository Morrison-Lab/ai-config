#!/usr/bin/env python3
"""Tests for hooks/no-post-under-open-card.py. Run: python3 hooks/test-no-post-under-open-card.py"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPT = os.path.join(HERE, "no-post-under-open-card.py")
spec = importlib.util.spec_from_file_location("hook", SCRIPT)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

POST = "mcp__hearthbot__post_message"
CARD = "cmsg_014QLd5McmoUEgMPRiXeVnjSLFcQnywzYL4m414aW669zh"
OTHER_CARD = "cmsg_014QLd5McmoUEgMPRiXeVnjS17WLrNgbtAiRN4mvHRLrDR"
passes = failures = 0


def transcript(*lines):
    f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    f.write("".join(lines))
    f.close()
    return f.name


def tool_use(name, tool_input, use_id="toolu_card"):
    block = {"type": "tool_use", "id": use_id, "name": name, "input": tool_input}
    return json.dumps({"type": "assistant", "message": {"content": [block]}}) + "\n"


def tool_result(text, use_id="toolu_card", is_error=False):
    block = {"type": "tool_result", "tool_use_id": use_id, "content": text}
    if is_error:
        block["is_error"] = True
    return json.dumps({"type": "user", "message": {"content": [block]}}) + "\n"


def wake(text, as_block=True):
    content = [{"type": "text", "text": text}] if as_block else text
    return json.dumps({"type": "user", "message": {"content": content}}) + "\n"


def card_posted(card=CARD, use_id="toolu_card", question="Pick?"):
    return (tool_use("mcp__hearthbot__request_decision", {"question": question}, use_id)
            + tool_result(json.dumps({"message_id": card, "note": "Card posted in this thread."}), use_id))


OPEN = transcript(card_posted())
ANSWERED = transcript(card_posted(), wake(f"<system-note>decision_id={CARD}</system-note>"))
ANSWERED_STR = transcript(card_posted(), wake(f"decision_id={CARD}", as_block=False))
ANSWERED_QUEUE = transcript(card_posted(), json.dumps(
    {"type": "queue-operation", "operation": "enqueue",
     "content": f"<wake reason=\"decision-chosen\"><system-note>decision_id={CARD}</system-note></wake>"}) + "\n")
ASSISTANT_QUOTE = transcript(card_posted(), json.dumps(
    {"type": "assistant", "message": {"content": [{"type": "text", "text": f"decision_id={CARD}"}]}}) + "\n")
WITHDRAWN = transcript(card_posted(), tool_use("mcp__hearthbot__close_decision", {"message_id": CARD}, "toolu_c"),
                       tool_result("ok", "toolu_c"))
CLOSE_FAILED = transcript(card_posted(), tool_use("mcp__hearthbot__close_decision", {"message_id": CARD}, "toolu_c"),
                          tool_result("error", "toolu_c", is_error=True))
FAILED = transcript(tool_use("mcp__hearthbot__request_decision", {"question": "Pick?"}),
                    tool_result("error: refused", is_error=True))
QUOTED_ONLY = transcript(tool_use("mcp__hearthbot__post_message", {"text": f'"message_id":"{CARD}"'}, "toolu_p"),
                         tool_result("ok", "toolu_p"))
TWO_ONE_OPEN = transcript(card_posted(CARD, "toolu_a"), wake(f"decision_id={CARD}"),
                          card_posted(OTHER_CARD, "toolu_b"))
NONE = transcript(wake("hello"))
TYPED = ('<wake reason="mention"><project><thread><message trigger="true" from="human" '
         'trust="principal" author="Ezra" id="cmsg_x">the second one</message></thread></project></wake>')
TYPED_ANSWER = transcript(card_posted(), wake(TYPED))
TYPED_BEFORE = transcript(wake(TYPED), card_posted())
TYPED_QUOTED = transcript(card_posted(), tool_use("mcp__hearthbot__read_thread", {}, "toolu_r"),
                          tool_result(TYPED, "toolu_r"))
RELAY_ONLY = transcript(card_posted(), wake('<relay from="coordinator"><note>update</note></relay>'))
RESULT_QUOTE = transcript(card_posted(), tool_use("mcp__hearthbot__read_thread", {}, "toolu_r"),
                          tool_result(f"old wake: decision_id={CARD}", "toolu_r"))


def check(label, cond):
    global passes, failures
    if cond:
        passes += 1
    else:
        failures += 1
        print(f"FAIL: {label}")


def payload(path, tool=POST, tool_input=None):
    return {"tool_name": tool, "tool_input": tool_input or {"text": "update"}, "transcript_path": path}


H = "mcp__hearthbot__"
DENY, PASS = True, False
CASES = [  # (label, transcript, tool, expect a deny)
    ("open card denies a post", OPEN, POST, DENY),
    ("open card denies a checklist update", OPEN, H + "update_progress_checklist", DENY),
    ("open card denies a second card", OPEN, H + "request_decision", DENY),
    ("open card denies an edit", OPEN, H + "edit_message", DENY),
    ("close_decision is never blocked", OPEN, H + "close_decision", PASS),
    ("no_reply_needed is never blocked", OPEN, H + "no_reply_needed", PASS),
    ("a react is never blocked", OPEN, H + "react", PASS),
    ("non-hearthbot tools pass", OPEN, "Bash", PASS),
    ("answered card (text block wake) passes", ANSWERED, POST, PASS),
    ("answered card (string wake) passes", ANSWERED_STR, POST, PASS),
    ("answered card (queue-operation wake) passes", ANSWERED_QUEUE, POST, PASS),
    ("the assistant quoting a decision id does not close the card", ASSISTANT_QUOTE, POST, DENY),
    ("withdrawn card passes", WITHDRAWN, POST, PASS),
    ("failed request_decision opens nothing", FAILED, POST, PASS),
    ("a quoted id in another tool's result opens nothing", QUOTED_ONLY, POST, PASS),
    ("no card passes", NONE, POST, PASS),
    ("a typed message after the card closes it", TYPED_ANSWER, POST, PASS),
    ("a typed message before the card does not close it", TYPED_BEFORE, POST, DENY),
    ("a coordinator relay does not close the card", RELAY_ONLY, POST, DENY),
    ("a typed message quoted in a tool result does not close the card", TYPED_QUOTED, POST, DENY),
    ("a failed close_decision leaves the card open", CLOSE_FAILED, POST, DENY),
    ("a tool result quoting the decision id closes the card (fail open)", RESULT_QUOTE, POST, PASS),
]
for label, path, tool, deny in CASES:
    check(label, (hook.denial(payload(path, tool)) is not None) == deny)
check("denial names the card", CARD in (hook.denial(payload(OPEN)) or ""))
check("the later still-open card is named", OTHER_CARD in (hook.denial(payload(TWO_ONE_OPEN)) or ""))
check("missing transcript fails open", hook.denial(payload("/nonexistent/x.jsonl")) is None)
check("non-dict payload fails open", hook.denial(["x"]) is None)

# ai-config#6487: the same question is posted at most twice between answers.


def withdrawn(card, n, question="Pick?"):
    return (card_posted(card, f"toolu_{n}", question)
            + tool_use("mcp__hearthbot__close_decision", {"message_id": card}, f"toolu_c{n}")
            + tool_result("ok", f"toolu_c{n}"))


def card_reason(path, question="Pick?"):
    return hook.denial(payload(path, H + "request_decision", {"question": question})) or ""


ONCE = withdrawn(CARD, 1)
TWICE = ONCE + withdrawn(OTHER_CARD, 2)
check("a second posting of a question passes", card_reason(transcript(ONCE)) == "")
check("a third posting of a question is denied", "already been posted 2 times" in card_reason(transcript(TWICE)))
check("the denial asks for no option list, which another hook denies",
      "with no list of options" in card_reason(transcript(TWICE)))
check("the denial asks for the question to be named",
      "which question Ezra has to answer" in card_reason(transcript(TWICE)))


def sibling(filename):
    """Another hook of this directory, loaded as a module."""
    spec = importlib.util.spec_from_file_location("sibling", os.path.join(HERE, filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plain = sibling("no-plain-text-choice.py")
waits = sibling("no-unspecified-wait-on-user.py")
WAITS = "The page split waits on your answer to one question: which layout should the page use."
check("the sentence the denial asks for passes no-plain-text-choice",
      plain.denial({"tool_name": POST, "tool_input": {"text": WAITS}}) is None)
check("it passes no-unspecified-wait-on-user too", not waits.find_unspecified(WAITS))
check("a sentence that names no question does not",
      waits.find_unspecified("The page split waits on your answer."))
check("extra spaces do not make it a new question", card_reason(transcript(TWICE), " Pick?\n") != "")
check("a different question passes", card_reason(transcript(TWICE), "Merge it?") == "")
check("a question with no text passes", card_reason(transcript(TWICE), None) == "")
check("a failed posting is not counted", card_reason(transcript(
    ONCE, tool_use(H + "request_decision", {"question": "Pick?"}, "toolu_f"),
    tool_result("refused", "toolu_f", is_error=True))) == "")
check("a typed message starts the count again", card_reason(transcript(TWICE, wake(TYPED))) == "")
check("a tap starts the count again", card_reason(transcript(TWICE, wake(f"decision_id={OTHER_CARD}"))) == "")
check("a coordinator relay does not start it again", card_reason(transcript(
    TWICE, wake('<relay from="coordinator"><note>update</note></relay>'))) != "")
check("other posts pass once the cards are withdrawn", hook.denial(payload(transcript(TWICE))) is None)
REPOSTED = transcript(ONCE, card_posted(OTHER_CARD, "toolu_2"))
reposted = hook.denial(payload(REPOSTED)) or ""
check("a post under a re-posted card is told to leave the card", OTHER_CARD in reposted
      and "do not withdraw" in reposted and "close_decision" not in reposted)
check("a post under a first card still names the withdrawal", "close_decision" in (hook.denial(payload(OPEN)) or ""))
check("no placeholder is left in either text", "{" not in reposted + card_reason(transcript(TWICE)))

os.environ[hook.OVERRIDE] = "1"
check("override passes", hook.denial(payload(OPEN)) is None)
del os.environ[hook.OVERRIDE]
run = lambda stdin: subprocess.run([sys.executable, SCRIPT], input=stdin, capture_output=True, text=True)  # noqa: E731
out = run(json.dumps(payload(OPEN)))
check("cli exits 0 and emits deny", out.returncode == 0 and '"permissionDecision": "deny"' in out.stdout)
check("cli silent when clean", run(json.dumps(payload(ANSWERED))).stdout.strip() == "")
out = run("not json")
check("cli fails open on bad stdin", out.returncode == 0 and out.stdout.strip() == "")

print(f"{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)

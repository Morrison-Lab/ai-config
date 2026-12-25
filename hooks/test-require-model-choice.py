#!/usr/bin/env python3
"""Test require-model-choice.py.

Run:  python3 hooks/test-require-model-choice.py hooks/require-model-choice.py
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1]
TMP = tempfile.mkdtemp(prefix="model-fit-test-")
fails = 0
case_no = 0


def verdict(tool, inp, history=None, default=None, event="PreToolUse"):
    """The hook's decision, with a fresh reason history unless one is named."""
    global case_no
    case_no += 1
    env = dict(os.environ)
    env["AI_CONFIG_MODEL_FIT_HISTORY"] = history or os.path.join(TMP, f"h{case_no}.json")
    env.pop("AI_CONFIG_DEFAULT_THREAD_MODEL", None)
    if default:
        env["AI_CONFIG_DEFAULT_THREAD_MODEL"] = default
    r = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"hook_event_name": event, "tool_name": tool, "tool_input": inp}),
                       capture_output=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout) if r.stdout.strip() else {}
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision")


def ran(tool, inp, history):
    """The PostToolUse call that follows a launch that went through."""
    return verdict(tool, inp, history=history, event="PostToolUse")


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS: " if ok else "FAIL: ") + name)


ST = "mcp__hearthbot__start_thread"
GOOD_SONNET = ("do x\nModel-fit: sonnet -- one-file typo fix in the syllabus page; "
               "Alternative: opus -- deep reasoning is wasted on a one-word edit; "
               "Fable: not the best fit because nothing here needs long careful reading")
GOOD_OPUS = ("do y\nModel-fit: claude-opus-5-5 -- hook parsing must handle the coordinator payload first try; "
             "Alternative: sonnet -- it missed edge cases in the last two hook rewrites here; "
             "Default-fit: the default suits this because the regex and history logic need careful review; "
             "Fable: not the best fit because the reasoning is bounded to one script")

check("Agent without model denied", verdict("Agent", {"prompt": "x"}), "deny")
check("Agent blank model denied", verdict("Agent", {"prompt": "x", "model": " "}), "deny")
check("Task without model denied", verdict("Task", {"prompt": "x"}), "deny")
check("Agent with sonnet silent", verdict("Agent", {"prompt": "x", "model": "sonnet"}), None)

# Thread starts: every requirement, each on its own.
check("start_thread, model and full line, silent", verdict(ST, {"prompt": GOOD_SONNET, "model": "sonnet"}), None)
check("start_thread on the default with Default-fit silent",
      verdict(ST, {"prompt": GOOD_OPUS, "model": "claude-opus-5-5"}), None)
check("start_thread without model denied even with a full line", verdict(ST, {"prompt": GOOD_SONNET}), "deny")
check("start_thread with model but no line denied", verdict(ST, {"prompt": "x", "model": "opus"}), "deny")
check("start_thread whose line names another model denied",
      verdict(ST, {"prompt": GOOD_SONNET, "model": "claude-haiku-5-5"}), "deny")
check("version mismatch denied",
      verdict(ST, {"prompt": GOOD_OPUS.replace("claude-opus-5-5 --", "opus 5.0 --"), "model": "claude-opus-5-5"}),
      "deny")
check("Opus 5.5 spelled out matches claude-opus-5-5[1m]",
      verdict(ST, {"prompt": GOOD_OPUS.replace("claude-opus-5-5 --", "Opus 5.5 --"),
                   "model": "claude-opus-5-5[1m]"}), None)
check("no Alternative denied",
      verdict(ST, {"prompt": "x\nModel-fit: sonnet -- one-file typo fix in the syllabus page; "
                             "Fable: not the best fit because nothing needs careful reading",
                   "model": "sonnet"}), "deny")
check("Alternative that is the pick denied",
      verdict(ST, {"prompt": GOOD_SONNET.replace("Alternative: opus", "Alternative: Sonnet 5.5"),
                   "model": "sonnet"}), "deny")
check("Alternative with no reason denied",
      verdict(ST, {"prompt": GOOD_SONNET.replace(" -- deep reasoning is wasted on a one-word edit", ""),
                   "model": "sonnet"}), "deny")
check("default pick without Default-fit denied",
      verdict(ST, {"prompt": GOOD_OPUS.replace(
          "Default-fit: the default suits this because the regex and history logic need careful review; ", ""),
          "model": "claude-opus-5-5"}), "deny")
check("Default-fit repeating the Model-fit reason denied",
      verdict(ST, {"prompt": GOOD_OPUS.replace(
          "the default suits this because the regex and history logic need careful review",
          "hook parsing must handle the coordinator payload first try"),
          "model": "claude-opus-5-5"}), "deny")
check("bare family `opus` counts as the default",
      verdict(ST, {"prompt": GOOD_OPUS.replace(
          "Default-fit: the default suits this because the regex and history logic need careful review; ", "")
          .replace("claude-opus-5-5 --", "opus --"), "model": "opus"}), "deny")
check("configured default is honored (sonnet default needs Default-fit)",
      verdict(ST, {"prompt": GOOD_SONNET, "model": "sonnet"}, default="claude-sonnet-5-5"), "deny")
check("short reason denied",
      verdict(ST, {"prompt": GOOD_SONNET.replace("one-file typo fix in the syllabus page", "routine"),
                   "model": "sonnet"}), "deny")
check("no Fable field denied",
      verdict(ST, {"prompt": GOOD_SONNET.split("; Fable:")[0], "model": "sonnet"}), "deny")
def fable_pick(field):
    return GOOD_SONNET.replace("Model-fit: sonnet", "Model-fit: fable").replace(
        "Fable: not the best fit because nothing here needs long careful reading", field)


def fable_verdict(field, ask=False):
    if ask:
        os.environ["AI_CONFIG_FABLE_ASK_FIRST"] = "1"
    try:
        return verdict(ST, {"prompt": fable_pick(field), "model": "fable"})
    finally:
        os.environ.pop("AI_CONFIG_FABLE_ASK_FIRST", None)


os.environ.pop("AI_CONFIG_FABLE_ASK_FIRST", None)
check("Fable pick that explains itself needs no yes",
      fable_verdict("Fable: best fit because the proof spans six files at once"), None)
check("Fable pick saying it is not the best fit denied",
      fable_verdict("Fable: not the best fit because nothing here needs long careful reading"), "deny")
check("Fable pick with a yes but no reason denied",
      fable_verdict("Fable: asked, yes given by Ezra at 00:40"), "deny")
check("Fable pick with an empty reason denied",
      fable_verdict("Fable: chosen here, best fit because hard"), "deny")
check("a reason may say another model is not the best fit",
      fable_verdict("Fable: best fit because Opus is not the best fit for six files"), None)
check("an isn't-the-best-fit field denied",
      fable_verdict("Fable: isn't the best fit because nothing here needs it"), "deny")
check("a never-the-best-fit field denied",
      fable_verdict("Fable: never the best fit because nothing here needs it"), "deny")
check("ask-first: Fable pick without a recorded yes denied",
      fable_verdict("Fable: best fit because the proof spans six files at once", ask=True), "deny")
check("ask-first: Fable pick with a recorded yes silent",
      fable_verdict("Fable: asked, yes given by Ezra at 00:40", ask=True), None)
check("ask-first: a field that negates the yes denied",
      fable_verdict("Fable: permission not given yet", ask=True), "deny")
check("ask-first: a yes 'without conditions' is still a yes",
      fable_verdict("Fable: asked, yes given without conditions at 00:40", ask=True), None)
check("ask-first: a yes beside an unrelated 'not' is still a yes",
      fable_verdict("Fable: asked, yes given, not a default choice here", ask=True), None)
check("the template pasted with its placeholders denied",
      verdict(ST, {"prompt": "x\nModel-fit: sonnet -- <why it fits this task, in words>; "
                             "Alternative: opus -- <why it was rejected for this task>; "
                             "Fable: <best fit because ... | not the best fit because ...>",
                   "model": "sonnet"}), "deny")
check("a real reason that mentions <model> in its own words is allowed",
      verdict(ST, {"prompt": GOOD_SONNET.replace(
          "one-file typo fix in the syllabus page", "fix parsing of <model> tags in the prompt template"),
          "model": "sonnet"}), None)
check("a two-word Fable field denied",
      verdict(ST, {"prompt": GOOD_SONNET.replace(
          "Fable: not the best fit because nothing here needs long careful reading", "Fable: not needed"),
          "model": "sonnet"}), "deny")
check("the same reason in Model-fit and Alternative denied",
      verdict(ST, {"prompt": GOOD_SONNET.replace(
          "deep reasoning is wasted on a one-word edit", "one-file typo fix in the syllabus page"),
          "model": "sonnet"}), "deny")

# A corrupt history is set aside visibly, not silently overwritten.
bad_hist = os.path.join(TMP, "corrupt.json")
with open(bad_hist, "w", encoding="utf-8") as fh:
    fh.write("{not json")
env = dict(os.environ, AI_CONFIG_MODEL_FIT_HISTORY=bad_hist)
r = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_name": ST, "tool_input": {
    "prompt": GOOD_SONNET, "model": "sonnet"}}), capture_output=True, encoding="utf-8", env=env)
check("a corrupt history is reported on stderr", "was not a JSON object" in r.stderr, True)
check("and kept beside the new one", os.path.exists(bad_hist + ".corrupt"), True)

# A copied reason is refused on a second, different launch; an identical retry is not.
shared = os.path.join(TMP, "shared.json")
check("first launch is silent", verdict(ST, {"prompt": GOOD_SONNET, "model": "sonnet"}, history=shared), None)
check("another hook denied it, so the corrected launch keeps its reasons (ai-config#6905)",
      verdict(ST, {"prompt": GOOD_SONNET.replace("do x", "do x, fixed"), "model": "sonnet"}, history=shared), None)
check("a PostToolUse call prints no decision",
      ran(ST, {"prompt": GOOD_SONNET, "model": "sonnet"}, shared), None)
check("identical retry of the same launch silent",
      verdict(ST, {"prompt": GOOD_SONNET, "model": "sonnet"}, history=shared), None)
check("another launch copying the reason denied",
      verdict(ST, {"prompt": GOOD_SONNET.replace("do x", "do z"), "model": "sonnet"}, history=shared), "deny")
check("copy that differs only in case and punctuation denied",
      verdict(ST, {"prompt": GOOD_SONNET.replace("do x", "do w").replace(
          "one-file typo fix in the syllabus page", "One-file typo fix, in the syllabus page."),
          "model": "sonnet"}, history=shared), "deny")
fable_hist = os.path.join(TMP, "fable.json")
ran(ST, {"prompt": GOOD_SONNET, "model": "sonnet"}, fable_hist)
check("a Fable reason copied from an earlier launch denied",
      verdict(ST, {"prompt": GOOD_OPUS.split("; Fable:")[0]
                   + "; Fable: not the best fit because nothing here needs long careful reading",
                   "model": "claude-opus-5-5"}, history=fable_hist), "deny")
denied_hist = os.path.join(TMP, "denied.json")
ran(ST, {"prompt": GOOD_SONNET}, denied_hist)
check("a launch with a problem records nothing",
      verdict(ST, {"prompt": GOOD_SONNET.replace("do x", "do v"), "model": "sonnet"}, history=denied_hist), None)

check("create_session without model or line denied",
      verdict("mcp__claude-code-remote__create_session", {"prompt": "x"}), "deny")
check("create_session with a full line and no model silent",
      verdict("mcp__claude-code-remote__create_session", {"prompt": GOOD_SONNET}), None)
check("create_thread is not a start tool", verdict("mcp__hearthbot__create_thread", {"prompt": "x"}), None)
check("message_thread without reason denied", verdict("mcp__hearthbot__message_thread", {"text": "do more"}), "deny")
check("message_thread with reason silent",
      verdict("mcp__hearthbot__message_thread", {"text": "do more\nWhy-not-new-thread: same PR, context needed"}), None)
check("No-new-work line silent",
      verdict("mcp__hearthbot__message_thread", {"text": "pin sha abc\nNo-new-work: head for the runner"}), None)
check("empty Why-not-new-thread denied",
      verdict("mcp__hearthbot__message_thread", {"text": "Why-not-new-thread:"}), "deny")
PREV = "fix https://x.github.io/lds/pr-preview/pr-3589/a.html\nWhy-not-new-thread: same PR"
check("preview link without Preview-scope denied",
      verdict("mcp__hearthbot__message_thread", {"text": PREV}), "deny")
check("preview link with Preview-scope silent",
      verdict("mcp__hearthbot__message_thread",
              {"text": PREV + "\nPreview-scope: the PR added this table"}), None)
check("preview link to the owner of a separate item silent",
      verdict("mcp__hearthbot__message_thread",
              {"text": PREV + "\nPreview-scope: this thread already owns separate issue lds#3600"}), None)
check("preview link with No-new-work silent",
      verdict("mcp__hearthbot__message_thread",
              {"text": "sha for pr-preview/pr-3589\nNo-new-work: sha"}), None)
check("empty Preview-scope before other text denied",
      verdict("mcp__hearthbot__message_thread",
              {"text": PREV + "\nPreview-scope:\nsome other text"}), "deny")
check("empty No-new-work before other text does not exempt a preview message",
      verdict("mcp__hearthbot__message_thread",
              {"text": "pr-preview/pr-3589\nWhy-not-new-thread: x y\nNo-new-work:\nmore text"}), "deny")
check("Bash ignored", verdict("Bash", {"command": "ls"}), None)
check("non-dict input silent", verdict("Agent", "oops"), None)
r = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8")
check("malformed stdin exits 0 quietly", (r.returncode, r.stdout.strip()), (0, ""))
print("failures:", fails)
sys.exit(1 if fails else 0)

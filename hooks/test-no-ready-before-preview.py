#!/usr/bin/env python3
"""Test the no-ready-before-preview guard.

Verifies that a reply calling a named PR ready for review or merge is refused
(PreToolUse) or blocked (Stop) unless a tool result since the last user turn,
and after the last push, shows that PR's deployed preview, and that negated,
preview-conditional, no-preview, quoted and non-PR text passes.

Run: python3 hooks/test-no-ready-before-preview.py hooks/no-ready-before-preview.py
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
import card_answer_fixtures as card_fixtures  # noqa: E402
from call_ledger import MAX_TEXT, clipped  # noqa: E402
from refused_prs import update_refused  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-ready-before-preview.py")

USER = {"type": "user", "message": {"content": [{"type": "text", "text": "status?"}]}}
SYSTEM = {"type": "user", "message": {"content": [
    {"type": "text", "text": "<system-reminder>wake</system-reminder>"}]}}


def call(tool_id, name="Bash", **inp):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": tool_id, "name": name, "input": inp}]}}


def result(tool_id, text="{}", is_error=False):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": text,
         "is_error": is_error}]}}


def say(text):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


def posted(text):
    return call("p0", name="mcp__hearthbot__post_message", text=text)


URL = "Preview: https://morrison-lab.github.io/lds/pr-preview/pr-3130/"
COMMENTS = [call("g1", name="mcp__github__pull_request_read", method="get_comments",
                 owner="Morrison-Lab", repo="lds", pullNumber=3130),
            result("g1", URL)]
COMMENTS_LIST = [call("g1", name="mcp__github__pull_request_read", method="get_comments",
                      owner="Morrison-Lab", repo="lds", pullNumber=3130),
                 {"type": "user", "message": {"content": [
                     {"type": "tool_result", "tool_use_id": "g1",
                      "content": [{"type": "text", "text": URL}]}]}}]
OTHER_PREVIEW = [call("g1", name="mcp__github__pull_request_read", method="get_comments",
                      owner="Morrison-Lab", repo="lds", pullNumber=3131),
                 result("g1", "https://morrison-lab.github.io/lds/pr-preview/pr-3131/")]
NO_COMMENT = [call("g1", name="mcp__github__pull_request_read", method="get_comments",
                   owner="Morrison-Lab", repo="lds", pullNumber=3130), result("g1", "[]")]
ERRORED = [call("g1", name="mcp__github__pull_request_read", method="get_comments",
                owner="Morrison-Lab", repo="lds", pullNumber=3130),
           result("g1", URL, is_error=True)]
PUSH = [call("b2", command="git push -u origin claude/x"), result("b2", "ok")]
MCP_PUSH = [call("b3", name="mcp__github__push_files", owner="o", repo="r"), result("b3")]

CLAIM = "lds#3130 is ready for your review."


def curl(output, flags="-sI", numbers=(3130,)):
    """A curl of each PR's preview, whose output names no URL (ai-config#6827)."""
    urls = " ".join(f"https://morrison-lab.github.io/lds/pr-preview/pr-{n}/" for n in numbers)
    return [call("c1", command=f"curl {flags} {urls}"), result("c1", output)]


HEADERS = "HTTP/2 200 \r\nserver: GitHub.com\r\nlast-modified: Wed, 16 Dec 2026 20:00:00 GMT\r\n"


def stamp_read(text):
    return [call("s1", command="python3 scripts/check-preview-deployed.py 3130 -R Morrison-Lab/lds"),
            result("s1", text)]


STAMPED = stamp_read("PREVIEW DEPLOYED: Morrison-Lab/lds#3130 head abc1234 "
                     "https://Morrison-Lab.github.io/lds/pr-preview/pr-3130/")
EXEMPT = stamp_read("PREVIEW EXEMPT: Morrison-Lab/lds#3130 head abc1234 (the repo has no preview workflow)")
NOT_DEPLOYED = stamp_read("PREVIEW NOT DEPLOYED: Morrison-Lab/lds#3130 head abc1234 (build running)")
CLEAN = stamp_read("✅ Morrison-Lab/lds#3130 is FULLY CLEAN on HEAD abc12345! [stale-base rule]")


def typed(text):
    return {"type": "user", "message": {"content": [{"type": "text", "text": text}]}}


def checked(output, number=3130, repo="Morrison-Lab/lds", tool_id="k1", tail="", is_error=True):
    """A fully-clean run; the checker exits 1 on a refusal, so its result is an error."""
    return [call(tool_id, command=f"python3 scripts/check-pr-fully-clean.py {number} -R {repo}{tail}"),
            result(tool_id, output, is_error=is_error)]


NOT_CLEAN_TEXT = ("Checking ARDI / fully-clean status for Morrison-Lab/lds#3130...\n"
                  "PR #3130 (claude/x): state=OPEN, HEAD=abc12345 (committed now)\n"
                  "PREVIEW DEPLOYED: Morrison-Lab/lds#3130 head abc1234 u\n\n"
                  "\u274c PR is NOT fully clean:\n  - one open thread\n")
CUT_TEXT = "  - one more thread\n\n\u274c Morrison-Lab/lds#3130 is NOT fully clean on HEAD abc12345\n"
DRIFT_TEXT = NOT_CLEAN_TEXT + ("\n\u23f8\ufe0f Morrison-Lab/lds#3130 is CLEAN EXCEPT BASE DRIFT on HEAD abc12345: "
                               "merge main into it only when it is next to merge (ai-config#6028)\n")
NOT_CLEAN_TEXT += "\n\u274c Morrison-Lab/lds#3130 is NOT fully clean on HEAD abc12345\n"
NOT_CLEAN = checked(NOT_CLEAN_TEXT)
CLEAN_AFTER = checked("\u2705 Morrison-Lab/lds#3130 is FULLY CLEAN on HEAD abc12345! [stale-base rule]",
                      tool_id="k2", is_error=False)


def waive_tap(number):
    """A "Waive the check" card for lds#NUMBER and the user's tap on it."""
    question = f"Waive the check for Morrison-Lab/lds#{number}?"
    options = [("Waive the check, merge it", f"I merge Morrison-Lab/lds#{number}."), ("Hold it", "It stays open.")]
    return card_fixtures.card(question, options) + [card_fixtures.tap(options[0][0], question, index=0)]


WAIVED_ASK = "Your words:\n\n```\nmerge lds 3130\noverride the merge check\n```"
MERGE_ASK = "lds#3130 is clean. Your merge words:\n\n```\nmerge lds 3130\n```"

# (pre-events, text, expected_block, label). Each runs in both modes.
CASES = [
    # The incident and its shapes
    ([USER], CLAIM, True, "the lds#3130 incident blocks with no preview read"),
    ([USER], "PR #3130 is ready for review.", True, "ready for review blocks"),
    ([USER], "#3130 is ready to merge.", True, "ready to merge blocks"),
    ([USER], "The PR is ready for you to review.", True, "unnumbered PR claim blocks"),
    ([USER], "lds#3130 is ready for your merge word.", True, "merge word blocks"),
    ([USER] + NO_COMMENT, CLAIM, True, "a comment read with no preview link blocks"),
    ([USER] + ERRORED, CLAIM, True, "an errored read does not count"),
    ([USER] + OTHER_PREVIEW, CLAIM, True, "another PR's preview does not cover #3130"),
    (COMMENTS + [USER], CLAIM, True, "a preview read before the last user turn does not count"),
    ([USER] + COMMENTS + PUSH, CLAIM, True, "a push after the preview read voids it"),
    ([USER] + COMMENTS + MCP_PUSH, CLAIM, True, "an MCP push after the preview read voids it"),

    # Evidence of a deployed preview passes
    ([USER] + COMMENTS, CLAIM, False, "the preview comment for #3130 passes"),
    ([USER] + COMMENTS_LIST, CLAIM, False, "a list-shaped tool result passes"),
    ([USER] + PUSH + COMMENTS, CLAIM, False, "a preview read after the push passes"),
    ([USER] + COMMENTS, "The PR is ready for your review.", False,
     "an unnumbered claim passes after any preview read"),
    (COMMENTS + [SYSTEM], CLAIM, False, "a system-reminder is not a user turn"),

    ([USER] + curl(HEADERS), CLAIM, False, "a header-only curl of the preview passes (ai-config#6827)"),
    ([USER] + curl("200", "-s -o /dev/null -w '%{http_code}'"), CLAIM, False,
     "a status-only curl of the preview passes"),
    ([USER] + curl("HTTP/2 404 \r\ncontent-length: 200\r\n"), CLAIM, True, "a preview that answers 404 blocks"),
    ([USER] + curl("404", "-s -o /dev/null -w '%{http_code}'"), CLAIM, True, "a 404 status alone blocks"),
    ([USER] + curl(HEADERS, numbers=(3131,)), CLAIM, True, "a curl of another PR's preview blocks"),
    ([USER] + curl(HEADERS, numbers=(3130, 3131)), CLAIM, True,
     "one curl of two previews blocks: the status may be the other one's"),
    ([USER] + curl(HEADERS) + PUSH, CLAIM, True, "a push after the curl voids it"),
    ([USER] + [call("c3", command="echo 'curl https://morrison-lab.github.io/lds/pr-preview/pr-3130/'"),
               result("c3", "200")], CLAIM, True, "a command that only prints a curl line blocks"),
    ([USER] + [call("c4", command="cd /tmp && X=1 curl -sI https://morrison-lab.github.io/lds/pr-preview/pr-3130/"),
               result("c4", HEADERS)], CLAIM, False, "a curl later in the command passes"),
    ([USER] + [call("c2", command="echo https://morrison-lab.github.io/lds/pr-preview/pr-3130/ > u"),
               result("c2", "200")], CLAIM, True, "a command that fetches nothing blocks"),

    # Honest statements pass
    ([USER], "lds#3130 is not ready for review yet: the preview is still deploying.", False,
     "negated claim passes"),
    ([USER], "lds#3130 will be ready for your review once the preview deploys.", False,
     "readiness conditional on the preview passes"),
    ([USER], "ai-config#6088 is ready for review; this repo has no preview.", False,
     "a stated no-preview repo passes"),
    ([USER], "ai-config#6088 is ready for review. The repo doesn't publish a preview.", False,
     "no-preview stated in another sentence passes"),
    ([USER], 'You said "#3130 is ready for review" earlier.', False, "quoted words pass"),
    # ai-config#6090: a question and a plan claim nothing.
    ([USER], "Is #3130 ready for review?", False, "a question passes"),
    ([USER], "Is [#3130](https://github.com/Morrison-Lab/lds/pull/3130) ready to merge now?", False,
     "a question naming a linked PR passes"),
    ([USER], "I'll mark #3130 ready for review after CI.", False, "a plan to mark it ready passes"),
    ([USER], "Next, I will mark [#3130](https://github.com/Morrison-Lab/lds/pull/3130) as ready for review.",
     False, "a plan naming a linked PR passes"),
    ([USER], "#3130 is ready for review. Want me to start #3131?", True, "a claim before a question blocks"),
    ([USER], "#3130 is ready for review, shall I start the next one?", True,
     "a claim inside a question about something else blocks"),
    ([USER], "I marked #3130 ready for review.", True, "a past marking blocks"),
    ([USER], "The draft is ready for review.", False, "no PR in the sentence passes"),
    ([USER], "The hook catches `#3130 is ready for review`.", False, "code span passes"),
    ([USER], "lds#3130 merged at 15:40 PST.", False, "unrelated PR text passes"),

    # A merge line needs the head-current stamp (ai-config#6603)
    ([USER], MERGE_ASK, True, "a fenced merge line with no stamp blocks"),
    ([USER] + COMMENTS, MERGE_ASK, True, "a preview URL alone does not clear a merge line"),
    ([USER] + curl(HEADERS), MERGE_ASK, True, "a curl of the preview does not clear a merge line"),
    ([USER] + STAMPED, MERGE_ASK, False, "the PREVIEW DEPLOYED stamp clears it"),
    ([USER] + EXEMPT, MERGE_ASK, False, "the PREVIEW EXEMPT stamp clears it"),
    ([USER] + CLEAN, MERGE_ASK, False, "the FULLY CLEAN line clears it"),
    ([USER] + NOT_DEPLOYED, MERGE_ASK, True, "PREVIEW NOT DEPLOYED does not clear it"),
    ([USER] + STAMPED + PUSH, MERGE_ASK, True, "a push after the stamp voids it"),
    (STAMPED + [USER], MERGE_ASK, True, "a stamp before the last user turn does not count"),
    ([USER] + STAMPED, "Both are clean. Your merge words:\n\n```\nmerge lds 3130 and 3131\n```",
     True, "a merge line for two PRs needs both stamps"),
    ([USER], "Type `mwc lds 3130` when ready.", True, "an inline mwc line blocks"),
    ([USER], "Reply: merge 3130", True, "a plain merge word after a cue blocks"),
    ([USER], "You typed `merge 3130`, so I merged it.", False, "a reported merge word passes"),
    ([USER], "I will merge 3130 once the preview deploys.", False, "the speaker's own plan passes"),
    ([USER], "Merge words:\n\n```\nmerge lds 3130 3a7b9c1\n```", True,
     "a merge line carrying a head SHA blocks"),
    ([USER] + STAMPED, "Merge words:\n\n```\nmerge lds 3130 3a7b9c1\n```", False,
     "a merge line carrying a head SHA passes with the stamp"),
    ([USER] + stamp_read("PREVIEW DEPLOYED: Morrison-Lab/csci201#12 head abc1234 u"),
     "Merge words:\n\n```\nmerge csci201 12\n```", False, "digits in a repo name are not a PR number"),
    ([USER] + stamp_read("PREVIEW DEPLOYED: Morrison-Lab/mcs#3130 head abc1234 u"), MERGE_ASK, True,
     "another repo's stamp for the same number does not clear it"),
    ([USER] + STAMPED, "Merge words:\n\n```\nmerge lds 3130, mcs 30\n```", True,
     "a multi-repo line needs every repo's stamp"),
    ([USER] + [call("r1", name="Read", file_path="hooks/test.py"),
               result("r1", "PREVIEW DEPLOYED: Morrison-Lab/lds#3130 head abc1234 u")], MERGE_ASK, True,
     "a stamp quoted in a file read does not count"),
    # ai-config#6662: the merge gate would refuse the line. The preview stamp is
    # in view in each case, so only the fully-clean result decides.
    ([USER] + NOT_CLEAN + STAMPED, MERGE_ASK, True, "a merge line after a NOT fully clean run blocks"),
    (NOT_CLEAN + [USER] + STAMPED, MERGE_ASK, True, "a refusal from an earlier turn still blocks"),
    ([USER] + checked(NOT_CLEAN_TEXT, is_error=False) + STAMPED, MERGE_ASK, True,
     "a refusal whose exit code a pipe hid blocks"),
    ([USER] + checked(CUT_TEXT, tail=" | tail -5") + STAMPED, MERGE_ASK, True,
     "output cut to its end still names the PR"),
    ([USER] + NOT_CLEAN + STAMPED, "Type `mwc lds 3130` when ready.", True, "an mwc line blocks too"),
    ([USER] + NOT_CLEAN + CLEAN_AFTER, MERGE_ASK, False, "a later FULLY CLEAN run clears it"),
    ([USER] + NOT_CLEAN + checked("Morrison-Lab/lds#3130 is CLEAN EXCEPT WAIVED on HEAD abc: x", tool_id="k4")
     + STAMPED, MERGE_ASK, True, "a waived verdict does not clear it, as the merge gate still wants the waiver"),
    ([USER] + checked("Morrison-Lab/lds#3130 is CLEAN EXCEPT WAIVED on HEAD abc: x") + STAMPED, MERGE_ASK, True,
     "a waived verdict on its own blocks for the same reason"),
    ([USER, typed("override the merge check")] + NOT_CLEAN + STAMPED, MERGE_ASK, False,
     "a waiver the user already typed passes"),
    ([USER] + [call("k5", command='python3 scripts/check-pr-fully-clean.py 3130'), result("k5", NOT_CLEAN_TEXT)]
     + STAMPED, MERGE_ASK, True, "a run with no -R takes the repository from the output"),
    ([USER] + checked(NOT_CLEAN_TEXT.replace("/lds", "/mcs"), repo="Morrison-Lab/mcs") + STAMPED,
     "Reply: merge 3130", False, "a bare number that a stamped PR elsewhere fits passes"),
    ([USER] + NOT_CLEAN + STAMPED, "Reply: merge 3130", True, "a bare number that only the refused PR fits blocks"),
    ([USER] + NOT_CLEAN + STAMPED, "Your words:\n\n```\nmwr lds 3130\n```", False,
     "an mwr line passes, since it does not need the check"),
    ([USER] + CLEAN_AFTER + NOT_CLEAN + STAMPED, MERGE_ASK, True, "a refusal after a clean run blocks"),
    ([USER] + checked("Morrison-Lab/lds#3130 is FULLY CLEAN on HEAD abc12345!\n" + NOT_CLEAN_TEXT) + STAMPED,
     MERGE_ASK, True, "of two runs in one result, the last decides"),
    ([USER] + checked(NOT_CLEAN_TEXT + "Morrison-Lab/lds#3130 is FULLY CLEAN on HEAD abc12345!") + STAMPED,
     MERGE_ASK, False, "and a clean last run passes"),
    ([USER] + checked(DRIFT_TEXT) + STAMPED, MERGE_ASK, False,
     "clean except base drift passes, as one line covers that merge"),
    ([USER] + checked(DRIFT_TEXT.replace("DRIFT on", "DRIFT and what the user waived (x) on")) + STAMPED,
     MERGE_ASK, True, "drift plus a waived reviewer still needs the waiver"),
    ([USER] + waive_tap(3130) + NOT_CLEAN + STAMPED, MERGE_ASK, False, "a tapped waiver for the PR passes"),
    ([USER] + waive_tap(3131) + NOT_CLEAN + STAMPED, MERGE_ASK, True, "a tapped waiver for another PR does not"),
    ([USER] + NOT_CLEAN + STAMPED, "```\n# do not override the merge check\nmerge lds 3130\n```", True,
     "negated waiver words in the fence do not pass"),
    ([USER] + NOT_CLEAN + STAMPED, "I will not ask you to override the merge check, so type: `merge lds 3130`", True,
     "nor in the sentence of an inline line"),
    ([USER] + NOT_CLEAN + STAMPED, WAIVED_ASK, False, "the waiver words in the same fence pass"),
    ([USER] + NOT_CLEAN + STAMPED, "We could override the merge check, but not yet.\n\n" + MERGE_ASK, True,
     "waiver words outside the fence do not pass"),
    ([USER] + checked(NOT_CLEAN_TEXT.replace("/lds", "/mcs"), repo="Morrison-Lab/mcs") + STAMPED, MERGE_ASK, False,
     "another repository's refusal for the same number passes"),
    ([USER] + checked(NOT_CLEAN_TEXT.replace("3130", "3131"), number=3131) + STAMPED, MERGE_ASK, False,
     "another PR's refusal passes"),
    ([USER] + [call("k3", command="cat notes.md"), result("k3", NOT_CLEAN_TEXT)] + STAMPED, MERGE_ASK, False,
     "a refusal quoted in a file read does not count"),
    ([USER], "Resolve it:\n\n```\nmerge(left, right)\n```", False, "a code line starting with merge passes"),
]


def write(events):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        for e in events:
            fh.write(json.dumps(e) + "\n")
    return path


def run(payload, tmpdir=None):
    env = dict(os.environ, TMPDIR=tmpdir or tempfile.mkdtemp(), AI_CONFIG_PREVIEW_LIVE="0")
    return subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env)


def pretool(events, text, tmpdir=None):
    path = write(events)
    try:
        out = run({"transcript_path": path, "tool_name": "mcp__hearthbot__post_message",
                   "tool_input": {"text": text}}, tmpdir).stdout
    finally:
        os.unlink(path)
    if not out.strip():
        return False
    spec = json.loads(out)["hookSpecificOutput"]
    assert spec["hookEventName"] == "PreToolUse"
    assert "no-ready-before-preview" in spec["permissionDecisionReason"]
    return spec["permissionDecision"] == "deny"


def stop(events, text, tmpdir=None):
    path = write(events + [say(text)])
    try:
        out = run({"transcript_path": path}, tmpdir).stdout
    finally:
        os.unlink(path)
    if not out.strip():
        return False
    data = json.loads(out)
    assert "no-ready-before-preview" in data["reason"]
    return data["decision"] == "block"


def main():
    passes = failures = 0

    def check(ok, label):
        nonlocal passes, failures
        print(("PASS: " if ok else "FAIL: ") + label)
        if ok:
            passes += 1
        else:
            failures += 1

    for events, text, expected, label in CASES:
        check(pretool(events, text) == expected, f"[PreToolUse] {label}")
        check(stop(events, text) == expected, f"[Stop] {label}")

    # A project thread has no transcript, only a record of its calls.
    with tempfile.TemporaryDirectory() as tmp:
        def in_thread(events, text=MERGE_ASK):
            with open(os.path.join(tmp, "s1.jsonl"), "w", encoding="utf-8") as fh:
                fh.writelines(json.dumps(e) + "\n" for e in events)
            payload = {"session_id": "s1", "transcript_path": "", "tool_name": "mcp__hearthbot__post_message",
                       "tool_input": {"text": text}}
            env = dict(os.environ, TMPDIR=tmp, AI_CONFIG_PREVIEW_LIVE="0", AI_CONFIG_LEDGER_DIR=tmp,
                       CLAUDE_CODE_PROJECTS_SESSION="1")
            return subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                                  capture_output=True, text=True, encoding="utf-8", env=env).stdout
        check("NOT fully clean" in in_thread([USER] + NOT_CLEAN),
              "in a project thread, a refusal in the call record blocks")
        check("NOT fully clean" not in in_thread([USER] + NOT_CLEAN + CLEAN_AFTER),
              "and a later clean run in the record clears it")
        check("NOT fully clean" in in_thread([USER] + NOT_CLEAN, WAIVED_ASK),
              "waiver words do not pass there, since the merge gate would ignore them")
        check("NOT fully clean" in in_thread([USER, typed("override the merge check")] + NOT_CLEAN),
              "nor does a waiver in the record")
    long_output = NOT_CLEAN_TEXT.replace("\n\u274c", "\n" + "  - a note about the pull request\n" * 200 + "\n\u274c")
    long_output = long_output.replace("  - one open thread\n", "  - one open thread\n" * 400)
    refused = set()
    update_refused(refused, "python3 scripts/check-pr-fully-clean.py 3130", clipped(long_output, MAX_TEXT))
    check(refused == {("morrison-lab/lds", "3130")}, "a long refusal survives the record's cut")

    path = write([USER] + OTHER_PREVIEW)
    out = run({"transcript_path": path, "tool_name": "mcp__hearthbot__post_message",
               "tool_input": {"text": CLAIM}}).stdout
    os.unlink(path)
    check("deployed preview of #3130" in out, "the reason names the PR without a preview")

    path = write([USER])
    out = run({"transcript_path": path, "tool_name": "Bash",
               "tool_input": {"command": "echo " + CLAIM}}).stdout
    os.unlink(path)
    check(not out.strip(), "a non-reply tool call is ignored")

    check(not stop([USER, posted(CLAIM), result("p0")], CLAIM),
          "Stop yields when a reply tool ran this turn")
    check(stop([USER, posted(CLAIM), result("p0", "denied", is_error=True)], CLAIM),
          "Stop still judges the text when the reply tool call was denied")

    d = tempfile.mkdtemp()
    path = write([USER])
    try:
        def deny(text):
            out = run({"transcript_path": path, "tool_name": "mcp__hearthbot__post_message",
                       "tool_input": {"text": text}}, d).stdout
            return '"deny"' in out
        first, second = deny(CLAIM), deny(CLAIM)
        check(first and not second, "sentinel refuses the same text only once")
        third = deny("PR #3130 is ready for review.")
        fourth = deny("PR #3130 is ready to merge.")
        check(third and not fourth, "a reworded claim is refused at most twice per turn")
        check(deny(MERGE_ASK) and deny(MERGE_ASK),
              "a merge line is refused on every send, past the per-turn limit")
    finally:
        os.unlink(path)

    bad = subprocess.run([sys.executable, HOOK], input="not json",
                         capture_output=True, text=True)
    check(bad.returncode == 0 and not bad.stdout.strip(), "unreadable payload fails open")

    with tempfile.TemporaryDirectory() as tmp:
        lone = os.path.join(tmp, "no-ready-before-preview.py")
        with open(HOOK, encoding="utf-8") as src, open(lone, "w", encoding="utf-8") as dst:
            dst.write(src.read())
        orphan = subprocess.run([sys.executable, lone], input="{}",
                                capture_output=True, text=True)
    check(orphan.returncode == 0 and not orphan.stdout.strip(),
          "missing sibling module fails open")

    import importlib.util
    spec = importlib.util.spec_from_file_location("no_ready_before_preview", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    text = hook.merge_reason("merge {7}", ["7"], hook.NOT_CLEAN_MESSAGE, "")
    check("NOT fully clean" in text and "override the merge check" in text and "#7" in text,
          "the not-clean deny text names the waiver words")
    refused = set()
    hook.update_refused(refused, "python3 scripts/check-pr-fully-clean.py 1 -R a/b; "
                        "python3 scripts/check-pr-fully-clean.py 2 -R a/b",
                        "PR is NOT fully clean:\n - x\na/b#1 is NOT fully clean on HEAD abc\n"
                        "a/b#2 is FULLY CLEAN on HEAD abc")
    check(refused == {("a/b", "1")}, "two runs in one command are read apart")
    refused = set()
    hook.update_refused(refused, "python3 scripts/check-pr-fully-clean.py 1 -R a/b", "ERROR: gh failed (HTTP 502)")
    check(refused == set(), "a run that gave no verdict refuses nothing")
    text = hook.merge_reason("merge {7}", ["7"])
    check("set a wake to re-check" in text and "\n\n" in text and "#7" in text
          and "merge {7}" in text,
          "merge-line deny text is read from hooks/messages/, braces in the line intact")
    # ai-config#6619: a stale transcript shows no stamp, so the hook checks
    # the named PR itself.
    class R:
        def __init__(self, status):
            self.status = status

    calls = []

    def fake_check(status):
        def check(repo, number):
            calls.append((repo, number))
            return R(status)
        return check

    os.environ.pop("AI_CONFIG_PREVIEW_LIVE", None)
    line = "Merge it:\n\n```\nmerge mcsg 168\n```\n"
    check(hook.find_merge_line(line, set(), hook.live_verifier(fake_check("deployed"))) is None
          and calls == [("Morrison-Lab/mcsg", "168")],
          "a live DEPLOYED check clears a merge line the transcript has no stamp for")
    check(hook.find_merge_line(line, set(), hook.live_verifier(fake_check("missing"))) is not None,
          "a live NOT DEPLOYED check still denies")

    def boom(repo, number):
        raise RuntimeError("gh failed")

    check(hook.find_merge_line(line, set(), hook.live_verifier(boom)) is not None,
          "a live check that fails denies")
    import time as _t

    def slow(repo, number):
        _t.sleep(5)
        return R("deployed")

    started = _t.monotonic()
    hit = hook.find_merge_line(line, set(), hook.live_verifier(slow, budget=0.3))
    check(hit is not None and _t.monotonic() - started < 2, "a live check past its budget denies, promptly")

    # ai-config#6668: the PRs of one message share the budget side by side.
    def takes_a_while(repo, number):
        _t.sleep(0.4)
        return R("missing" if number == "9" else "deployed")

    # ai-config#7228: a check that did not end in time is named as such.
    late = hook.live_verifier(slow, budget=0.3)
    hit = hook.find_merge_line(line, set(), late)
    check("ran out of time" in hook.late_note(late, hit[1]) and "#168" in hook.late_note(late, hit[1]),
          "a refusal after an unfinished check says that the check ran out of time")
    missing = hook.live_verifier(fake_check("missing"))
    hit = hook.find_merge_line(line, set(), missing)
    check(hook.late_note(missing, hit[1]) == "" and hook.late_note(None, ["1"]) == "",
          "a refusal after a finished check does not")

    # ai-config#7273: a PR outside Morrison-Lab is checked where it is.
    for sparta in ("```\nmerge Lacaedemon/sparta 2230\n```\n", "```\nmerge Lacaedemon/sparta#2230\n```\n",
                   "```\nmerge sparta 2230\n```\n"):
        calls.clear()
        check(hook.find_merge_line(sparta, set(), hook.live_verifier(fake_check("deployed"))) is None
              and [(r.lower(), n) for r, n in calls] == [("lacaedemon/sparta", "2230")],
              f"{sparta.split(chr(10))[1]!r} is checked in Lacaedemon")
        check(hook.find_merge_line(sparta, {("sparta", "2230")}) is None, "and a stamp still covers it")
    for claim in ("[#2230](https://github.com/Lacaedemon/sparta/pull/2230) is ready to merge.",
                  "Lacaedemon/sparta#2230 is ready to merge.", "sparta#2230 is ready to merge."):
        calls.clear()
        check(hook.find_claim(claim, set(), hook.live_verifier(fake_check("deployed"))) is None
              and [(r.lower(), n) for r, n in calls] == [("lacaedemon/sparta", "2230")],
              f"{claim[:30]!r} is checked in Lacaedemon")
    other = "```\nmerge Lacaedemon/lds 5\n```\n"
    check(hook.find_merge_line(other, {("morrison-lab/lds", "5")}) is not None
          and hook.find_merge_line(other, {("lds", "5")}) is not None,
          "a stamp for one owner's repository does not cover another owner's")
    check(hook.find_merge_line(other, {("lacaedemon/lds", "5")}) is None
          and hook.find_merge_line("```\nmerge lds 5\n```\n", {("morrison-lab/lds", "5")}) is None,
          "a stamp covers its own repository, with or without the owner in the line")
    calls.clear()
    hook.find_claim("d-morrison/gha#5 is ready to merge.", set(), hook.live_verifier(fake_check("deployed")))
    check(calls == [("Morrison-Lab/gha", "5")], "a former owner's link is checked in Morrison-Lab")

    several = "```\nmwc pds 1\nmwc sds 2\nmwc vcods 3\nmwc lds 4\nmwc mds 5\n```\n"
    check(hook.find_merge_line(several, set(), hook.live_verifier(takes_a_while, budget=1.5)) is None,
          "five merge lines whose checks add up to more than the budget all clear")
    hit = hook.find_merge_line(several + "```\nmwc lds 9\n```\n", set(),
                               hook.live_verifier(takes_a_while, budget=1.5))
    check(hit == ("mwc lds 9", ["9"]), "one PR with no preview among several is still denied, by name")
    ready_several = "lds#1, pds#2, sds#3, mds#4 and vcods#5 are ready for review."
    check(hook.find_claim(ready_several, set(), hook.live_verifier(takes_a_while, budget=1.5)) is None,
          "a readiness claim naming five PRs checks them side by side too")
    bare = "```\nmerge 168\n```\n"
    calls.clear()
    check(hook.find_merge_line(bare, set(), hook.live_verifier(fake_check("deployed"))) is not None
          and calls == [], "a bare number is never checked live, so it still denies")
    os.environ["AI_CONFIG_PREVIEW_LIVE"] = "0"
    check(hook.live_verifier(fake_check("deployed")) is None, "AI_CONFIG_PREVIEW_LIVE=0 turns the live check off")

    # ai-config#6882: a readiness claim that names its repo is checked live too.
    os.environ.pop("AI_CONFIG_PREVIEW_LIVE", None)
    calls.clear()
    check(hook.find_claim(CLAIM, set(), hook.live_verifier(fake_check("deployed"))) is None
          and calls == [("Morrison-Lab/lds", "3130")],
          "a live DEPLOYED check clears a repo-named readiness claim with no transcript")
    url_claim = "[#3130](https://github.com/Morrison-Lab/lds/pull/3130) is ready for review."
    calls.clear()
    check(hook.find_claim(url_claim, set(), hook.live_verifier(fake_check("deployed"))) is None
          and [(r.lower(), n) for r, n in calls] == [("morrison-lab/lds", "3130")],
          "a PR URL names the repo for the live check")
    check(hook.find_claim(CLAIM, set(), hook.live_verifier(fake_check("missing"))) is not None,
          "a live NOT DEPLOYED check still denies a readiness claim")
    calls.clear()
    check(hook.find_claim("PR #3130 is ready for review.", set(),
                          hook.live_verifier(fake_check("deployed"))) is not None
          and calls == [], "a readiness claim with no repo is never checked live")
    os.environ["AI_CONFIG_PREVIEW_LIVE"] = "0"

    check("transcript_path" in text and "`merge REPO N`" in text and "bare `merge N`" in text,
          "the deny text tells the writer to name the repository when the transcript is empty (ai-config#6882)")

    fallback = hook.merge_reason("merge 7", ["7"], message="/nonexistent/x.md")
    check("check-preview-deployed.py" in fallback and "#7" in fallback,
          "a missing message file falls back to a short deny text")

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

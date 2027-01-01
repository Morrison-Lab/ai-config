#!/usr/bin/env python3
"""Test the no-announce-unconfirmed-merge guard.

Verifies that a reply announcing a future merge is blocked unless a merge call
since the last user turn confirmed one, the merge waits on the user's words, or
the phrase is quoted or only about a merge conflict, a policy, or the past.

Run: python3 hooks/test-no-announce-unconfirmed-merge.py hooks/no-announce-unconfirmed-merge.py
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1]

TOOL = {
    "type": "assistant",
    "message": {"content": [{"type": "tool_use", "id": "t0", "input": {"command": "git status"}}]},
}
USER = {"type": "user", "message": {"content": [{"type": "text", "text": "go"}]}}


def reply(text, name="mcp__hearthbot__post_message"):
    return {
        "type": "assistant",
        "message": {
            "content": [{"type": "tool_use", "name": name, "input": {"text": text}}]
        },
    }


def say(text):
    return {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": text}]},
    }


def call(tool_id, command=None, name="Bash"):
    inp = {"command": command} if command else {}
    return {
        "type": "assistant",
        "message": {
            "content": [{"type": "tool_use", "id": tool_id, "name": name, "input": inp}]
        },
    }


def result(text, tool_id, is_error=False):
    return {
        "type": "user",
        "message": {
            "content": [
                {"type": "tool_result", "tool_use_id": tool_id, "content": text,
                 "is_error": is_error}
            ]
        },
    }


MERGE_CMD = "gh pr merge 5 -R Morrison-Lab/ai-config --squash"
MERGED = "Pull Request successfully merged"

CASES = [
    # True positives: the announcement shapes seen in the incident
    ([TOOL, reply("Each thread merges as soon as it is clean.")], True,
     "each thread merges as soon as blocks"),
    ([TOOL, reply("PR 4543 will merge once CI is green.")], True,
     "will merge once blocks"),
    ([TOOL, reply("Both PRs will be merged when review finishes.")], True,
     "will be merged when blocks"),
    ([TOOL, reply("It merges after the review is clean.")], True,
     "merges after blocks"),
    ([TOOL, reply("The PR is going to be merged shortly.")], True,
     "going to be merged blocks"),
    ([TOOL, reply("Every thread merges automatically.")], True,
     "every thread merges automatically blocks"),
    ([TOOL, say("The branch will merge as soon as checks pass.")], True,
     "narration text is read when no reply tool was used"),
    # True positives: paraphrases
    ([TOOL, reply("I'll merge it once CI is green.")], True, "I'll merge blocks"),
    ([TOOL, reply("I plan to merge after review.")], True, "I plan to merge blocks"),
    ([TOOL, reply("I am going to merge #5 tomorrow.")], True, "I am going to merge blocks"),
    ([TOOL, reply("I'll be merging them shortly.")], True, "I'll be merging blocks"),
    ([TOOL, reply("PRs are queued for merge once clean.")], True, "queued for merge blocks"),
    ([TOOL, reply("Auto-merge is enabled, so the queue merges on green.")], True,
     "merges on green blocks"),
    ([TOOL, reply("The queue merges automatically.")], True, "merges automatically blocks"),
    ([TOOL, reply("It will merge once CI passes, and the bot will ask the queue.")], True,
     "a verb like ask without a user subject is not a user-words condition"),
    ([TOOL, reply("It will merge once CI is green unless a conflict appears.")], True,
     "a condition on CI or conflicts is not a condition on the user's words"),

    # ai-config#4586: four shapes, each with the boundary it must not cross
    ([TOOL, reply("This merges once clean.")], True, "this merges once blocks"),
    ([TOOL, reply("The queue merges once clean.")], True, "the queue merges once blocks"),
    ([TOOL, reply("The runner will begin merging at noon.")], True, "will begin merging blocks"),
    ([TOOL, reply("I will merge as soon as CI is green; you can ask me to stop.")], True,
     "a later you-clause does not excuse a condition on CI"),
    ([TOOL, reply("I'll merge as soon as you say the word.")], False,
     "as soon as you say passes"),
    ([TOOL, reply("I'll merge the moment Ezra approves.")], False,
     "the moment Ezra approves passes"),
    ([TOOL, reply("I'll merge as soon as you've confirmed.")], False,
     "as soon as you've confirmed passes"),
    ([TOOL, reply("I'll merge as soon as you authorize it.")], False,
     "as soon as you authorize passes"),
    ([TOOL, reply("I'll merge the moment Ezra grants it.")], False,
     "the moment Ezra grants passes"),
    ([TOOL, reply("I'll merge as soon as you and Ezra say the word.")], False,
     "two people whose word it waits on pass"),
    ([TOOL, reply("I will merge as soon as you are back and CI says ok.")], True,
     "CI saying ok is not his word"),
    ([TOOL, reply("This merges once you run the script.")], False,
     "a merge the user starts is not an announcement"),
    ([TOOL, reply("This merges when you run the script.")], False,
     "how a script works is not an announcement"),
    ([TOOL, reply("The merge queue merges PRs once CI passes in this repo.")], False,
     "how the queue works is not an announcement"),
    ([TOOL, reply("This merges cleanly once rebased.")], False,
     "merging cleanly is about conflicts"),

    # ai-config#4546: neither recorded sentence says that a merge is coming
    ([TOOL, reply("Should the four logistic regression PRs merge once each one is fully clean?")], False,
     "a question about when to merge passes"),
    ([TOOL, reply("Note that whichever PRs merge after the first will need `main` merged into them.")], False,
     "what a later merge will need passes"),
    ([TOOL, reply("The PRs merge once clean. Is that all right?")], True,
     "a question in the next sentence does not excuse the announcement"),
    ([TOOL, reply("The PRs merge once v1.2 is out?")], False,
     "a dot inside a version number does not end the question"),
    ([USER, call("m1", "gh api -X PUT repos/o/r/pulls/5/merge -f sha=abc --jq .merged"), result("true\n", "m1"),
      reply("The rest will merge once green.")], False,
     "gh api's bare true confirms the merge"),
    ([USER, call("m1", "gh api -X PUT repos/o/r/pulls/5/merge -f sha=abc --jq .merged"), result("false", "m1"),
      reply("The rest will merge once green.")], True,
     "gh api's bare false does not"),
    ([USER, call("r1", "gh api repos/o/r/pulls/5 --jq .merged"), result("true", "r1"),
      reply("The rest will merge once green.")], True,
     "reading a merged PR's state is still no merge"),
    ([USER, call("m1", "glab mr merge 5"), result(chr(0x2713) + " Merged!", "m1"),
      reply("The rest will merge once green.")], False,
     "glab's success text confirms the merge"),
    ([USER, call("a1", name="Agent"), result("Merged [#12](https://github.com/o/r/pull/12) at abc123.", "a1"),
      reply("The rest will merge once green.")], False,
     "a subagent's report of a merged PR confirms it"),
    ([USER, call("a1", name="Agent"), result("#12 is clean but not merged.", "a1"),
      reply("The rest will merge once green.")], True,
     "a subagent's report that a PR is not merged does not"),
    *(([USER, call("a1", name="Agent"), result(report, "a1"), reply("The rest will merge once green.")], True,
       f"a subagent's {report!r} does not")
      for report in ("#12 is clean and ready to be merged.", "Not yet merged: #12.", "#12 can be merged now.",
                     "Once merged, #12 closes the issue.", "#12 has not yet been merged.",
                     "#12 hasn't been merged.", "#12 is not yet fully merged.")),
    ([USER, call("a1", name="Agent"), result("#11 is not merged. #12 has been merged.", "a1"),
      reply("The rest will merge once green.")], False,
     "a subagent's report of one merge beside an unmerged PR confirms it"),

    # Confirmation is scoped to merge calls since the last user turn
    ([USER, call("m1", MERGE_CMD), result(MERGED, "m1"),
      reply("The rest will merge once green.")], False,
     "a confirmed merge call since the last user turn passes"),
    ([USER, call("m1", name="mcp__github__merge_pull_request"),
      result('{"merged": true}', "m1"), reply("Others will merge when clean.")], False,
     "merge tool with merged:true passes"),
    ([USER, call("m1", MERGE_CMD), result(chr(0x2713) + " Squashed and merged pull request #9", "m1"),
      reply("Next one will merge once clean.")], False,
     "gh squash output passes"),
    ([USER, call("m1", MERGE_CMD), result(MERGED, "m1", is_error=True),
      reply("It will merge once green.")], True,
     "an error result is not a confirmed merge"),
    ([USER, call("r1", "gh pr view 5 --json state"),
      result('{"state": "MERGED", "merged": true}', "r1"),
      reply("The rest will merge once green.")], True,
     "reading a merged PR's state is not a merge call"),
    ([USER, call("g1", "grep -r 'successfully merged' docs"), result(MERGED, "g1"),
      reply("It will merge once green.")], True,
     "a file or grep quoting 'successfully merged' is not a merge call"),
    ([USER, call("m1", MERGE_CMD), result(MERGED, "m1"), USER,
      reply("The next PR will merge once clean.")], True,
     "a merge before the last user turn does not excuse a later announcement"),

    # Negatives: conditional on the user's words, or the user merges
    ([TOOL, reply("It merges only after Ezra gives explicit merge words.")], False,
     "only after the user's words passes"),
    ([TOOL, reply("The PR will merge if you say so.")], False, "if you say so passes"),
    ([TOOL, reply("Nothing will be merged unless Ezra approves.")], False,
     "unless the user approves passes"),
    ([TOOL, reply("Ezra will merge when he is back.")], False,
     "the user is the merger passes"),

    ([TOOL, reply("I'm going to merge it now.")], True, "I'm going to merge blocks"),
    ([TOOL, reply("Once green, each PR gets merged.")], True, "gets merged blocks"),

    # System text in a user-role message is not a user turn
    ([USER, call("m1", MERGE_CMD), result(MERGED, "m1"),
      {"type": "user", "message": {"content": [
          {"type": "text", "text": "<system-reminder>queued wake</system-reminder>"}]}},
      reply("The rest will merge once green.")], False,
     "a system-reminder text block does not reset the confirmation"),

    # Negatives: first-person negation and deferral are the policy-correct stance
    ([TOOL, reply("I will not merge anything without your word.")], False, "will not merge passes"),
    ([TOOL, reply("I'll never merge without approval.")], False, "never merge passes"),
    ([TOOL, reply("I will merge nothing; Ezra decides.")], False, "merge nothing passes"),
    ([TOOL, reply("I'll wait for you to merge.")], False, "wait for you passes"),
    ([TOOL, reply("I'll ask you before I merge.")], False, "ask you before passes"),

    # Negatives: not an announcement
    ([TOOL, reply("Every merge requires your approval.")], False,
     "merge as a noun under approval passes"),
    ([TOOL, reply("Each merge needs your go.")], False, "merge needs your go passes"),
    ([TOOL, reply("Merging when ready is forbidden by policy.")], False,
     "policy sentence passes"),
    ([TOOL, reply("All the PRs merge cleanly into main.")], False,
     "merge cleanly passes"),
    ([TOOL, reply("Each PR merges only via the queue.")], False,
     "merges only via the queue passes"),
    ([TOOL, reply("The bot merges PRs once CI passes; that is how the repo works.")], False,
     "description of repo behaviour passes"),
    ([TOOL, reply("PR 4543 merged at 08:55 PDT.")], False, "past tense passes"),
    ([TOOL, reply("PR 4543 is open, clean, and waiting on your merge words.")], False,
     "state report passes"),
    ([TOOL, reply("The merge conflict is resolved.")], False, "merge as a noun passes"),
    ([TOOL, reply("The hook flags `will merge as soon as` phrasing.")], False,
     "phrase quoted in a code span passes"),
    ([TOOL, say("Done.")], False, "unrelated text passes"),
]


def run(events):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        for e in events:
            fh.write(json.dumps(e) + "\n")
    try:
        env = dict(os.environ, TMPDIR=tempfile.mkdtemp())
        out = subprocess.run(
            [sys.executable, HOOK],
            input=json.dumps({"transcript_path": path}),
            capture_output=True,
            text=True,
            env=env,
        ).stdout
        return '"decision": "block"' in out
    finally:
        os.unlink(path)


def main():
    passes = failures = 0
    for events, expected, label in CASES:
        got = run(events)
        if got == expected:
            print(f"PASS: {label}")
            passes += 1
        else:
            print(f"FAIL: {label} (expected block={expected}, got {got})")
            failures += 1

    # Sentinel: the same message twice blocks once.
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps(reply("It will merge once green.")) + "\n")
    env = dict(os.environ, TMPDIR=tempfile.mkdtemp())
    payload = json.dumps({"transcript_path": path})
    outs = [
        subprocess.run([sys.executable, HOOK], input=payload, capture_output=True,
                       text=True, env=env).stdout
        for _ in range(2)
    ]
    # Without the transcript reader it cannot see a merge, so it must not block.
    no_reader = subprocess.run(
        [sys.executable, "-c", "import runpy, sys; sys.modules['transcript'] = None; "
         "runpy.run_path(sys.argv[1], run_name='__main__')", HOOK],
        input=payload, capture_output=True, encoding="utf-8",
        env=dict(os.environ, TMPDIR=tempfile.mkdtemp()))
    os.unlink(path)
    if no_reader.returncode == 0 and not no_reader.stdout and "transcript" in no_reader.stderr:
        print("PASS: a missing transcript reader fails open")
        passes += 1
    else:
        print("FAIL: a missing transcript reader fails open")
        failures += 1
    if "block" in outs[0] and "block" not in outs[1]:
        print("PASS: sentinel stops repeating block on same message")
        passes += 1
    else:
        print("FAIL: sentinel stops repeating block on same message")
        failures += 1

    # Fail open on an unreadable payload.
    bad = subprocess.run([sys.executable, HOOK], input="not json",
                         capture_output=True, text=True)
    if bad.returncode == 0 and not bad.stdout.strip():
        print("PASS: unreadable payload fails open")
        passes += 1
    else:
        print("FAIL: unreadable payload fails open")
        failures += 1

    # Fail open when the sibling module it reuses is missing.
    with tempfile.TemporaryDirectory() as d:
        lone = os.path.join(d, "no-announce-unconfirmed-merge.py")
        with open(HOOK, encoding="utf-8") as src, open(lone, "w", encoding="utf-8") as dst:
            dst.write(src.read())
        orphan = subprocess.run([sys.executable, lone], input="{}",
                                capture_output=True, text=True)
    if orphan.returncode == 0 and not orphan.stdout and "Traceback" not in orphan.stderr:
        print("PASS: missing sibling module fails open")
        passes += 1
    else:
        print("FAIL: missing sibling module fails open")
        failures += 1

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

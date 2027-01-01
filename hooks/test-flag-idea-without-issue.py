"""Test the flag-idea-without-issue guard.

The value is concentrated in the negative cases: a routine OFFER with no
idea-cue, a FLAG that carries no idea-proposal vocabulary, a filing that
happened before an unrelated later idea rather than after it, and a marker
name quoted in a code span must never warn -- a guard that fires on those
gets switched off and takes the incident case with it.

Run: python3 hooks/test-flag-idea-without-issue.py hooks/flag-idea-without-issue.py
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1]

ISSUE_CLI = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "input": {
        "command": "gh issue create --title x --body y"}}]}}
PR_CLI = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "input": {
        "command": "gh pr create --title x --body y"}}]}}
ISSUE_REST = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "input": {
        "command": "gh api repos/Morrison-Lab/lds/issues -f title=x -F body=@b.md"}}]}}
ISSUE_READ = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "input": {
        "command": "gh api \"repos/Morrison-Lab/lds/issues?per_page=5\" --jq '.[].title'"}}]}}
UNRELATED = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "input": {"command": "git status --short"}}]}}


def say(text):
    return {"type": "assistant", "message": {"content": [
        {"type": "text", "text": text}]}}


IDEA = {"uuid": "a", **say("\U0001F4A1 **OFFER** --- we could add a hook.")}
FILED = {"uuid": "b", **ISSUE_CLI}


# (events, should_warn, label)
CASES = [
    # A compaction writes earlier records again (ai-config#5307).
    ([IDEA, FILED, IDEA, FILED], False, "a filed idea that a compaction repeats stays filed"),
    ([FILED, IDEA, FILED], True, "a repeated older filing does not cover a newer idea"),

    # THE MEASURED INCIDENT'S OWN SHAPE: a FLAG proposing two ideas, filed
    # for neither.
    ([say(
        "⚠️ **FLAG** --- qwt lacks the ai-config plugin "
        "declaration, so repos created from it lack it too. We could sweep "
        "existing repos for the missing declaration, and it would help to "
        "add a mechanism to propagate template changes into repos already "
        "created from a template."
    )], True, "a FLAG proposing two ideas with idea-cue vocabulary warns"),

    # An OFFER with idea-proposal vocabulary still warns.
    ([say(
        "\U0001F4A1 **OFFER** --- I can add a mechanism that reruns this "
        "check nightly across every repo in the org."
    )], True, "an OFFER proposing a mechanism warns with no filing"),

    # ROUTINE CONTINUATION OFFERS carry no idea-cue and must not warn -- an
    # OFFER is no longer an unconditional pass.
    ([say(
        "\U0001F4A1 **OFFER** --- want me to merge this now that it's "
        "clean?"
    )], False, "a routine 'want me to merge' OFFER does not warn"),
    ([say(
        "\U0001F4A1 **OFFER** --- I can push this fix now."
    )], False, "a routine 'I can push this fix now' OFFER does not warn"),

    # A FLAG with no idea-proposal vocabulary is a plain heads-up or risk
    # note, not an idea, and must not warn.
    ([say(
        "⚠️ **FLAG** --- the deploy took eleven minutes this run, "
        "about twice the usual time."
    )], False, "a FLAG that names a risk with no proposal does not warn"),
    # A bare "could" naming a risk (not phrase-bound to a proposal) must not
    # warn -- item #4's optional tightening.
    ([say(
        "⚠️ **FLAG** --- heads up, review could take a while given "
        "the size of this diff."
    )], False, "a bare 'could' in a plain time estimate does not warn"),

    # DISCHARGE IS TURN-SCOPED BY ORDERING, NOT A WHOLE-TRANSCRIPT SEARCH.
    ([say(
        "⚠️ **FLAG** --- we could sweep the other repos for the "
        "same gap."
    ), ISSUE_CLI], False,
     "an idea followed by its own filing, later in the same turn, "
     "does not warn"),
    ([say(
        "\U0001F4A1 **OFFER** --- I can build a mechanism to propagate "
        "template changes automatically."
    ), PR_CLI], False,
     "a PR-create call after the OFFER, in the same turn, discharges it"),
    ([ISSUE_CLI, say(
        "⚠️ **FLAG** --- separately, we could sweep the docs repo "
        "for the same gap."
    )], True,
     "an unrelated EARLIER filing does not discharge a LATER, distinct "
     "idea (regression test for whole-transcript search)"),

    # ALREADY-FILED CITATION IN THE SAME MESSAGE DISCHARGES.
    ([say(
        "⚠️ **FLAG** --- we could sweep for the same gap; filed "
        "as #4035."
    )], False, "citing a filed issue number (#N) in the message discharges"),
    ([say(
        "\U0001F4A1 **OFFER** --- I can add the propagation mechanism, "
        "tracked in "
        "https://github.com/Morrison-Lab/ai-config/issues/4036."
    )], False, "citing a filed issue URL in the message discharges"),

    # ORDINARY PROSE AND OTHER TAGS THAT MUST NEVER FIRE.
    ([say("✅ **ANSWER** --- yes, the migration finished cleanly.")],
     False, "an ANSWER box is not a FLAG or OFFER and never warns"),
    ([say(
        "\U0001F4CA **UPDATE** --- three of five checks have completed so "
        "far."
    )], False, "an UPDATE line is not a FLAG or OFFER and never warns"),
    ([UNRELATED, say("All five PRs are clean.")], False,
     "an ordinary recap does not warn"),

    # QUOTATION IS NOT PROPOSAL -- the self-implicating-example mitigation.
    ([say(
        "This corpus tags an optional idea with `\U0001F4A1 **OFFER**` and "
        "a heads-up with `⚠️ **FLAG**`."
    )], False, "marker names quoted in code spans are not live markers"),
    # The corpus's own rule text about this hook, verbatim (minus the link
    # markup), must not self-trigger -- both markers there are backtick-quoted.
    ([say(
        "- **Don't:** raise an idea only as a chat-only `⚠️ **FLAG**` or "
        "`\U0001F4A1 **OFFER**`, or wait for the user to ask whether it is "
        "worth filing, before recording it."
    )], False,
     "report-mistakes-proactively.md's own Don't bullet, quoted "
     "verbatim, does not self-trigger"),

    # BARE-WORD FALSE POSITIVES (mechanism/sweep/improvement/propose/
    # follow-up) -- a status report, a completed sweep, and a negated
    # result must not read as proposals just because they share a word
    # with one.
    ([say(
        "⚠️ **FLAG** --- the retry mechanism in the deploy script "
        "failed twice this run; investigating."
    )], False,
     "a status report naming an existing mechanism does not warn"),
    ([say(
        "⚠️ **FLAG** --- I already ran a sweep of the repo for "
        "TODOs and found three, all pre-existing."
    )], False,
     "a completed, unproductive sweep does not warn"),
    ([say(
        "⚠️ **FLAG** --- performance is roughly the same; no "
        "improvement over the previous run."
    )], False,
     "a negated 'no improvement' result does not warn"),

    # BARE `worth a` FALSE POSITIVES -- a dismissal ("isn't worth a
    # redo/rewrite") or a hedge ("worth a shot") is not a proposal.
    ([say(
        "⚠️ **FLAG** --- the migration script has some rough edges, "
        "but isn't worth a redo at this point."
    )], False, "'isn't worth a redo' does not warn"),
    ([say(
        "⚠️ **FLAG** --- the flaky test might pass now; worth a shot "
        "re-running before we dig further."
    )], False, "'worth a shot re-running' does not warn"),
    ([say(
        "⚠️ **FLAG** --- the module is awkward in places but isn't "
        "worth a rewrite right now."
    )], False, "'isn't worth a rewrite' does not warn"),

    # THE 400-CHARACTER CUE WINDOW IS A KNOWN LIMIT, NOT DESIRED BEHAVIOUR:
    # a cue past MARKER's `body` window goes undetected, and this case
    # documents that gap rather than treating the miss as correct.
    ([say(
        "⚠️ **FLAG** --- " + ("this filler sentence pads the message. " * 12) +
        "we could sweep the archive for stale entries."
    )], False,
     "KNOWN LIMIT: an idea-cue more than 400 characters past the marker "
     "goes undetected, not because it isn't a proposal"),

    # SAME-MESSAGE TEXT + TOOL_USE: a single JSONL line carrying both the
    # FLAG/OFFER text and the filing tool_use in one content array is a
    # same-turn filing, and `>=` (not `>`) must discharge it -- the
    # docstring's own "AT OR AFTER" language requires the boundary to
    # count as discharged.
    ([{"type": "assistant", "message": {"content": [
        {"type": "text", "text": (
            "⚠️ **FLAG** --- we could sweep the docs for stale links."
        )},
        {"type": "tool_use", "input": {
            "command": "gh issue create --title x --body y"}},
    ]}}], False,
     "a FLAG and its filing tool_use in the SAME message discharges "
     "(>= boundary)"),
    # A SWEEP NAMED WITHOUT ITS ISSUE (ai-config#6885), with no marker at all.
    ([say(
        "The rule is in. Rewriting about 110 credits across the notes repos "
        "would be a sweep, so I left them out."
    )], True, "\"would be a sweep\" with no issue warns"),
    ([say("The other pages have it too. That's a separate sweep.")], True,
     "\"that's a separate sweep\" with no issue warns"),
    ([say(
        "Fixing the rest would be a sweep; I changed one page in "
        "[lds#5](https://github.com/Morrison-Lab/lds/pull/5)."
    )], True, "a PR link beside the sweep does not stand in for its issue"),
    ([say(
        "Fixing the rest would be a sweep, tracked in "
        "[lds#5](https://github.com/Morrison-Lab/lds/pull/5)."
    )], True, "\"tracked in\" a PR does not stand in for the sweep's issue"),
    ([say(
        "Fixing the rest would be a sweep.\n\nThe page is done.\n\nSeparately, I filed "
        "[lds#9](https://github.com/Morrison-Lab/lds/issues/9) for a typo."
    )], True, "an issue linked further down does not discharge the sweep"),
    ([say("Fixing the rest would be a sweep."), PR_CLI], True,
     "opening a PR afterwards does not discharge an unfiled sweep"),
    ([say(
        "Fixing the rest would be a sweep: "
        "[lds#4097](https://github.com/Morrison-Lab/lds/issues/4097), "
        "with eight sub-issues."
    )], False, "a sweep with its issue linked beside it does not warn"),
    ([say(
        "Fixing the rest would be a sweep, so I filed it:\n\n"
        "- [lds#4097](https://github.com/Morrison-Lab/lds/issues/4097)"
    )], False, "an issue linked in the next paragraph discharges the sweep"),
    ([say("I opened lds#5 for one page; the rest would be a sweep.")], True,
     "a bare number can be a PR, so it does not discharge"),
    ([say("Fixing the rest would be a sweep."), ISSUE_CLI], False,
     "filing the issue after the reply discharges the sweep"),
    ([say("Fixing the rest would be a sweep."), ISSUE_REST], False,
     "filing it through the REST API discharges the sweep"),
    ([say("Fixing the rest would be a sweep."), ISSUE_READ], True,
     "listing issues through the REST API files nothing"),
    ([say("Changing one page would not be a sweep.")], False,
     "\"would not be a sweep\" does not warn"),
    ([say("The rename was a sweep, and it is finished.")], False,
     "a finished sweep does not warn"),
    ([say("This is a sweep you asked for, so I started it.")], False,
     "a sweep the user asked for does not warn"),
    ([say("Fixing the rest would be an all-repos sweep.")], True,
     "warns: Fixing the rest would be an all-repos sweep."),
    ([say("That would be a separate, repo-wide **sweep**.")], True,
     "warns: That would be a separate, repo-wide **sweep**."),
    ([say("That'll be a sweep.")], True,
     "warns: That'll be a sweep."),
    ([say("Those would be sweeps.")], True,
     "warns: Those would be sweeps."),
    ([say("Neither edit would be a sweep.")], False,
     "does not warn: Neither edit would be a sweep."),
    ([say("I don't think this would be a sweep.")], False,
     "does not warn: I don't think this would be a sweep."),
    ([say("This is a sweep you explicitly asked for, so I started it.")], False,
     "does not warn: This is a sweep you explicitly asked for, so I started it."),
    ([say("This is a sweep Ezra authorized on Tuesday.")], False,
     "does not warn: This is a sweep Ezra authorized on Tuesday."),
    ([say("That would be a hyperparameter sweep.")], False,
     "does not warn: That would be a hyperparameter sweep."),
    ([say("It's a clean sweep.")], False,
     "does not warn: It's a clean sweep."),
    ([say("The hook stops a reply that says something \"would be a sweep\".")], False,
     "does not warn: The hook stops a reply that says something \"would be a sweep\"."),
    ([say("Do not write `that would be a sweep` with no link.")], False,
     "the wording quoted in a code span does not warn"),
]
for _command, _warns in (
    ("gh api -f title=x repos/o/r/issues", False),
    ("gh api \"repos/$OWNER/$REPO/issues\" -f title=x", False),
    ("gh api repos/o/r/issues -f 'body=A & B' -f title=x", False),
    ("gh api repos/o/r/issues --input issue.json", False),
    ("gh api -X PATCH repos/o/r/issues/5 -f title=x", True),
):
    CASES.append(([say("Fixing the rest would be a sweep."), {"type": "assistant", "message": {
        "content": [{"type": "tool_use", "name": "Bash", "input": {"command": _command}}]}}],
        _warns, f"after the sweep, `{_command}` {'files nothing' if _warns else 'files it'}"))
CASES.append(([{"type": "assistant", "message": {"content": [{
    "type": "tool_use", "name": "mcp__hearthbot__post_message",
    "input": {"text": "That would be a sweep. I can run gh issue create later."}}]}}],
    True, "a posted reply that mentions a filing command does not discharge itself"))


def run(events):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        for e in events:
            fh.write(json.dumps(e) + "\n")
    try:
        # Fresh sentinel dir per case, so the once-per-message guard does not
        # make later cases silently pass.
        env = dict(os.environ, TMPDIR=tempfile.mkdtemp())
        out = subprocess.run(
            [sys.executable, HOOK], input=json.dumps({"transcript_path": path}),
            capture_output=True, text=True, env=env,
        ).stdout
        # Fired = blocked with a reason, the part the agent reads (ai-config#4796).
        data = json.loads(out) if out.strip() else {}
        return data.get("decision") == "block" and bool(data.get("reason"))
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
            print(f"FAIL: {label} (expected warn={expected}, got {got})")
            failures += 1

    # The first warning in a turn must block, with the warning as its
    # `reason`, the only part the agent reads (ai-config#4796).
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps(say(
            "\U0001F4A1 **OFFER** --- I can build that mechanism."
        )) + "\n")
    # A fresh sentinel dir, so an earlier run cannot have spent this turn's block.
    with tempfile.TemporaryDirectory() as fresh:
        out = subprocess.run(
            [sys.executable, HOOK], input=json.dumps({"transcript_path": path}),
            capture_output=True, text=True,
            env=dict(os.environ, TMPDIR=fresh),
        ).stdout
    payload = json.loads(out) if out.strip() else {}
    if (payload.get("decision") == "block" and payload.get("reason")
            and payload.get("reason") == payload.get("systemMessage")):
        print("PASS: blocks once, with the warning as the reason the agent reads")
        passes += 1
    else:
        print(f"FAIL: expected a block whose reason carries the warning, got {out!r}")
        failures += 1
    # ...and never blocks a stop that continues an earlier block, so it cannot
    # wedge a session.
    with tempfile.TemporaryDirectory() as fresh:
        again = subprocess.run(
            [sys.executable, HOOK],
            input=json.dumps({"transcript_path": path, "stop_hook_active": True}),
            capture_output=True, text=True,
            env=dict(os.environ, TMPDIR=fresh),
        )
    os.unlink(path)
    # Not vacuous: the hook must run cleanly and still show the user the
    # warning, just without a block, so a crash cannot pass as "no block".
    again_payload = json.loads(again.stdout) if again.stdout.strip() else {}
    if (again.returncode == 0 and again_payload.get("systemMessage")
            and "decision" not in again_payload):
        print("PASS: never blocks a stop that continues an earlier block")
        passes += 1
    else:
        print(f"FAIL: expected a bare systemMessage while stop_hook_active was set: "
              f"rc={again.returncode} {again.stdout!r}")
        failures += 1

    # A reply with both an unfiled idea and an unfiled sweep gets both warnings.
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(say(
            "\U0001F4A1 **OFFER** --- we could add a hook.\n\nThe old pages would be a sweep."
        )) + "\n")
    with tempfile.TemporaryDirectory() as fresh:
        out = subprocess.run(
            [sys.executable, HOOK], input=json.dumps({"transcript_path": path}),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=dict(os.environ, TMPDIR=fresh),
        ).stdout
    os.unlink(path)
    reason = json.loads(out).get("reason", "") if out.strip() else ""
    if "OFFER block" in reason and "would be a sweep" in reason:
        print("PASS: an unfiled idea and an unfiled sweep are both named")
        passes += 1
    else:
        print(f"FAIL: expected both warnings, got {out!r}")
        failures += 1

    # Fires at most once per distinct message.
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps(say(
            "\U0001F4A1 **OFFER** --- I can build that mechanism."
        )) + "\n")
    env = dict(os.environ, TMPDIR=tempfile.mkdtemp())
    first = subprocess.run(
        [sys.executable, HOOK], input=json.dumps({"transcript_path": path}),
        capture_output=True, text=True, env=env,
    ).stdout
    second = subprocess.run(
        [sys.executable, HOOK], input=json.dumps({"transcript_path": path}),
        capture_output=True, text=True, env=env,
    ).stdout
    os.unlink(path)
    if '"systemMessage"' in first and '"systemMessage"' not in second:
        print("PASS: fires at most once per distinct message")
        passes += 1
    else:
        print("FAIL: sentinel dedup did not suppress the repeat")
        failures += 1

    out = subprocess.run(
        [sys.executable, HOOK], input='{"transcript_path": "/nonexistent"}',
        capture_output=True, text=True,
    )
    if out.returncode == 0 and "systemMessage" not in out.stdout:
        print("PASS: fails open on an unreadable transcript")
        passes += 1
    else:
        print("FAIL: should fail open on an unreadable transcript")
        failures += 1

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

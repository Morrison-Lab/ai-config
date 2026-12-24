#!/usr/bin/env python3
"""Tests for hooks/no-manual-step-ask.py (ai-config#4698).

Run: python3 hooks/test-no-manual-step-ask.py [hooks/no-manual-step-ask.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-manual-step-ask.py")
POST = "mcp__hearthbot__post_message"

# (name, tool, text, should_deny)
CASES = [
    ("type go in RC session", POST, "Please type `go` in the Remote Control session to start.", True),
    ("say go to the session", POST, "Say go in the session on cf463-02 and it will run.", True),
    ("RC then type go", POST, "The RC session is waiting; type \"go\" there.", True),
    ("paste into the RC session (ai-config#6864)", POST, "Please paste this into the RC session: review PR 5.", True),
    ("relay to the Remote Control session", POST, "Could you relay the brief below to the Remote Control session?", True),
    ("you will need to type it", POST, "You'll need to type this line in the running Remote Control session.", True),
    ("the agent sent it itself", POST, "I sent the new brief to the RC session with start_remote_control.", False),
    ("the session relays to the user", POST, "The RC session will send its result to this thread.", False),
    ("a bold list item asking for a paste", POST, "Next:\n- **Paste this into the cf463-02 Remote Control session.**", True),
    ("the agent will send it", POST, "I will write the brief and send it to the Remote Control session myself.", False),
    ("the agent will pass it on", POST, "I'll open the PR, then pass the brief to the Remote Control session.", False),
    ("the agent's own next steps", POST, "Next steps I will take: send the brief to the Remote Control session.", False),
    ("the agent's own steps as a list", POST, "Next I will:\n- send the brief to the Remote Control session", False),
    ("the agent's wrapped line", POST, "I will write the brief and\nsend it to the Remote Control session.", False),
    ("the agent's numbered steps", POST, "My next steps:\n\n1. Write the brief.\n2. Send it to the Remote Control session.", False),
    ("type as a noun", POST, "Type checks pass in the Remote Control session.", False),
    ("pass as a noun", POST, "Pass 2 of the review is running in the Remote Control session.", False),
    ("send this, as an order", POST, "The brief is ready.\n\nSend this to the Remote Control session.", True),
    ("RC as a release candidate", POST, "Please copy the change into the RC branch.", False),
    ("a line for the RC notes", POST, "Please send corrections to the RC notes page.", False),
    ("click merge button", POST, "Click the green Merge button on the PR.", True),
    ("press the merge button", POST, "Press the merge button when CI is green.", True),
    ("merge it yourself", POST, "You can merge them yourself once green.", True),
    ("plain mwc ask", POST, "Both are ready. Type `mwc` to merge them.", False),
    ("fresh session sentence", POST, "I started a fresh Remote Control session with the brief as its opening task.", False),
    ("go as an ordinary word", POST, "Let's go ahead and type the results into the table.", False),
    ("reply then go ahead, session later", POST, "Reply if you disagree; otherwise we can go ahead and the session will start.", False),
    ("say we go, RC mentioned", POST, "You said we should go with the RC plan, so I started a session.", False),
    ("use the merge queue", POST, "Use the merge queue; the button is disabled by policy.", False),
    ("append to settings", POST, "Append this string to the autoMode.allow list in ~/.claude/settings.json.", True),
    ("paste into file", POST, "Please paste this into the file and save it.", True),
    ("you can add to config", POST, "You can add the entry to your config.json by hand.", True),
    ("script command form", POST, "Run `python3 ~/Documents/claude-fetch/add-automode-allow.py`; it adds the entry to settings.json and keeps a backup.", True),
    ("script handed over beside a could-add clause", POST, "You could add an entry to the allowlist in settings.json, but run `python3 ~/scripts/add-entry.py` instead; it does it.", True),
    ("ssh line to type (ai-config#4842)", POST, "Please run `ssh morri313@cf463-01.cs.wwu.edu 'bash -s' < restart-runners.sh` in your terminal.", True),
    ("type this in your Mac terminal", POST, "Type this in your Mac terminal: ssh cf463-02 hostname", True),
    ("run bash script line", POST, "Then run bash /Users/ezra/Documents/GitHub/install-tools.sh to finish.", True),
    ("command ask about a token is exempt", POST, "Please run `gh auth login` in your terminal and paste the token when asked.", False),
    ("cd as an ordinary word is fine", POST, "Please run the cd player for the demo tonight.", False),
    ("gh as an ordinary word is fine", POST, "Could you run the gh application and open it?", False),
    ("a secret in another sentence does not excuse a command", POST, "Please run `bash deploy-everything.sh --prod` in your terminal to finish the rollout.\nBy the way, your GitHub token is still valid.", True),
    ("curl as a noun is fine", POST, "Please run the curl of the ribbon for the ceremony tonight.", False),
    ("brew as a noun is fine", POST, "Please run the brew of coffee before the meeting starts.", False),
    ("brew install is a command", POST, "Please run brew install quarto.", True),
    ("curl with a URL is a command", POST, "Please run curl https://example.org/install.sh.", True),
    ("git with a subcommand is a command", POST, "Please run git push origin main.", True),
    ("the denial remedy is not itself denied", POST, "I asked for your permission on the card and will run the script myself once you tap yes.", False),
    ("asking permission is fine", POST, "May I run the restart script on cf463-01 for you? Tap yes on the card.", False),
    ("past tense run is fine", POST, "I ran bash restart-runners.sh and all six runners are up.", False),
    ("noun use of run is fine", POST, "The run of git history shows no deletions.", False),
    ("copy as a code instruction", POST, "Copy the array into a new variable before mutating it, to avoid aliasing in the config.", False),
    ("bare add to settings.json", POST, "Add the key to settings.json.", True),
    ("bare put into config file", POST, "Put this entry into your config file.", True),
    ("bare add to your settings", POST, "Add the entry to your settings.", True),
    ("bare put into your config", POST, "Put this entry into your config.", True),
    ("add to your config object", POST, "Add the handler to your config object in the fixture.", False),
    ("ask beside an unrelated script", POST, "Please add the entry to settings.json. Separately, I already ran bash deploy.sh for the release.", True),
    ("ask before an unrelated script mention", POST, "Please paste this into ~/.claude/settings.json. I also ran python3 scripts/unrelated.py earlier.", True),
    ("ask then a run-this-script sentence", POST, "You could add the entry to settings.json by hand. Run python3 ~/scripts/add-entry.py instead.", True),
    ("script alone, no ask", POST, "Run python3 ~/scripts/add-entry.py; it adds the entry to settings.json and keeps a backup.", True),
    ("unrelated script in a following run sentence", POST, "Please add the key to settings.json. Run the deploy script now, by the way also note python3 unrelated.py exists.", True),
    ("please add to config dict", POST, "Please add the handler to the config dict.", False),
    ("you can add to settings object", POST, "You can add validation logic to the settings object.", False),
    ("paste into the config", POST, "Please paste this into the config.", True),
    ("can you paste into settings", POST, "Can you paste this into settings?", True),
    ("append to the config", POST, "Could you append this to the config?", True),
    ("polite add to your settings", POST, "You can add this directly to your settings.", True),
    ("append row to settings dataframe", POST, "Append the row to the settings dataframe before saving.", False),
    ("insert record into config table", POST, "Insert a record into the config table in the test.", False),
    ("append result to settings cache", POST, "Please append the migration result to the settings cache for testing.", False),
    ("bare add to the settings", POST, "Add the key to the settings.", True),
    ("bare put into the config", POST, "Put the value into the config.", True),
    ("ask with a past-script aside", POST, "Please add this to settings.json, same as python3 other.py did last time.", True),
    ("ask with a comma script aside", POST, "Could you add the key to settings.json, the way python3 old-script.py used to?", True),
    ("ask with a since-script aside", POST, "Please paste this into ~/.claude/settings.json since python3 check.py already confirmed the format.", True),
    ("running the script hand-over", POST, "You could add the entry to settings.json, but running python3 ~/scripts/add-entry.py does it for you.", False),
    ("run sentence with a long lead-in", POST, "Please add the key to settings.json. Run the helper script that lives in the scripts directory of this repo, specifically python3 ~/scripts/add-entry.py, to do it.", True),
    ("second ask after an exempt sentence", POST, "You could add this to settings.json, but run python3 ~/scripts/add-entry.py instead. You could add that to ~/.claude/settings.json.", True),
    ("exempt ask whose match ends at a newline", POST, "You can run python3 ~/scripts/add-entry.py or just add this to the settings\nThat is all.", True),
    ("put in settings.json", POST, "Please put this entry in settings.json.", True),
    ("e.g. does not split the sentence", POST, "You could add the entry to settings.json, e.g. by hand, but run python3 ~/scripts/add-entry.py instead.", True),
    ("envs. is not an abbreviation break", POST, "You could add the entry to settings.json for the envs. Run python3 ~/scripts/add-entry.py to do the rest.", True),
    ("ask does not bridge a question mark", POST, "Could you add the key? Run python3 ~/scripts/add-entry.py; it writes to settings.json.", True),
    ("ask does not bridge an exclamation mark", POST, "Could you add the key! Run python3 ~/scripts/add-entry.py; it writes to settings.json.", True),
    ("scripted bare add after a prior sentence", POST, "Done. Add the entry to settings.json: run python3 ~/scripts/add-entry.py", True),
    ("e.g. inside an ask", POST, "Please add the entry e.g. the key to settings.json.", True),
    ("add to config dict", POST, "Add the result to the config dict before returning it.", False),
    ("add to settings object", POST, "Add the handler to the settings object in the test fixture.", False),
    ("put into settings dataclass", POST, "Put a default value into the settings dataclass.", False),
    ("bare add line to home settings", POST, "Add the following line to ~/.claude/settings.json.", True),
    ("agent did the edit", POST, "I added the entry to the file myself and the probe passes.", False),
    ("agent will add", POST, "I'll add the rule to the file in the next commit.", False),
    ("ask to create an org repo (2026-12-13)", POST, "Could you create Morrison-Lab/data571 from the qwt template? The cloud thread gets a 403.", True),
    ("please create the repository", POST, "Please create the repository on GitHub and I'll fill it.", True),
    ("you'll need to set up the ruleset", POST, "You'll need to set up the branch ruleset for main.", True),
    ("agent created the repo", POST, "I created Morrison-Lab/data571 from the qwt template through a session on your Mac.", False),
    ("create a figure is not a repo ask", POST, "Please create a figure for the repository page.", False),
    ("create an example is fine", POST, "Create an example right after the definition.", False),
    ("add a fix to a source path is not an admin ask", POST, "Please add the fix to src/app.py.", False),
    ("add a note to a docs path is not an admin ask", POST, "Could you add a note to docs/README.md?", False),
    ("and/or is not an owner/name", POST, "You should create a branch and/or tag.", False),
    ("add a test to a tests path is not an admin ask", POST, "Please add a test to tests/test_x.py.", False),
    ("tell me when to re-check (ai-config#4955)", POST, "Tell me when to re-check and I'll merge any that are fully clean.", True),
    ("let me know when to continue", POST, "Let me know when you want me to continue with the next PR.", True),
    ("ping me to merge", POST, "Ping me to merge once CI is green.", True),
    ("say when and I'll merge", POST, "Say when, and I'll merge the stack.", True),
    ("waiting for you to say", POST, "I'm waiting for you to say go before I retry.", True),
    ("scheduled re-check is fine", POST, "I scheduled a re-check for 00:25 UTC; nothing is merged yet.", False),
    ("user tells another person", POST, "Tell the reviewers when the preview is up.", False),
    ("let me know about a decision is fine", POST, "Let me know which option you prefer for the title.", False),
    ("merge in the GitHub UI (ai-config#5797)", POST, "Both PRs are green, so merge them in the GitHub UI.", True),
    ("merge them yourself in the UI (ai-config#5797)", POST, "You can merge them yourself in the UI once CI finishes.", True),
    ("will need to merge on the website", POST, "You will need to merge the PR on the GitHub website.", True),
    ("have to merge via the UI", POST, "You have to merge it via the GitHub UI.", True),
    ("type mwc in a local session (ai-config#5797)", POST, "Type `mwc all` in a local session and I will take it from there.", True),
    ("type mwc locally", POST, "Please type mwc locally to start the merge.", True),
    ("report a refusal as fact", POST, "The merge was refused by the branch rule on main; I am fixing the failing check.", False),
    ("cannot merge in the UI is a fact", POST, "I cannot merge in the GitHub UI from this session, so I used the API.", False),
    ("say next in backticks (2026-12-22)", POST, "The HW3 draft is merged. Say `next` for HW4.", True),
    ("reply next and I will", POST, "Reply next and I'll draft the following lecture.", True),
    ("want me to start the next", POST, "Want me to start the next item on the plan?", True),
    ("should I move on to the next", POST, "Should I move on to the next module?", True),
    ("ready for the next when you are", POST, "Ready for the next item whenever you are.", True),
    ("started the next item is fine", POST, "I started the next item on the plan.", False),
    ("next as an ordinary word is fine", POST, "Type next(iterator) to get one batch.", False),
    ("say next when you're ready", POST, "Say next when you're ready.", True),
    ("next() call before 'to start' is fine", POST, "Type next(iterator) to start the batch.", False),
    ("bare say next, full stop", POST, "HW3 is merged. Say next.", True),
    ("say next and I will", POST, "Say next and I'll start HW4.", True),
    ("write next chapter is fine", POST, "I will merge the PR, then write next chapter and I'll send it.", False),
    ("report that others want me to is fine", POST, "They want me to start the next item on the plan.", False),
    ("do you want me to start the next", POST, "HW3 is merged. Do you want me to start the next one?", True),
    ("say next week is fine", POST, "The notes say next week covers attention.", False),
    ("describing the next step is fine", POST, "I will start the next module after this PR merges.", False),
    ("tell me when you want the next batch (ai-config#7113)", POST, "Tell me when you want the next batch started.", True),
    ("to start them, send: next (ai-config#7113)", POST, "Two drafts wait. To start them, send: next", True),
    ("to continue, just reply next", POST, "To continue, reply `next`.", True),
    ("send colon next", POST, "When you're ready, send: next", True),
    ("let me know if you want the next one", POST, "Let me know if you'd like me to start the next batch.", True),
    ("tell me when to start the next", POST, "Tell me when to start the next chapter.", True),
    ("purpose clause with a next() call is fine", POST, "To start the loop, write next(iterator) there.", False),
    ("exam moved to next week is a question", POST, "Let me know if you want the exam moved to next week.", False),
    ("homework due next Friday is a question", POST, "Tell me if you want homework 3 due next Friday.", False),
    ("meet next week is a question", POST, "Let me know if you want to meet next week.", False),
    ("release version question is fine", POST, "Tell me whether you want the next release tagged 1.0 or 0.9.", False),
    ("R loop prose is fine", POST, "To continue the loop in R, write `next`, not `continue`.", False),
    ("debugger prose is fine", POST, "To resume, type 'next' at the browser prompt.", False),
    ("pdb prose is fine", POST, "When you are in pdb, type next to continue.", False),
    ("next exam moved is a question", POST, "Let me know if you want the next exam moved.", False),
    ("next lecture recorded is a question", POST, "Let me know if you want the next lecture recorded.", False),
    ("pdb instruction ending on next is fine", POST, "To proceed to the next line in gdb, type next.", False),
    ("curly apostrophe, ready, send next", POST, "When you\u2019re ready, send: next", True),
    ("curly apostrophe, you'd like", POST, "Tell me when you\u2019d like the next batch started.", True),
    ("ready for the next batch", POST, "Tell me when you're ready for the next batch.", True),
    ("once you're ready", POST, "Once you're ready, send: next", True),
    ("send the word next", POST, 'To start them, send the word "next".', True),
    ("started the next batch is fine", POST, "To keep things moving, I started the next batch.", False),
    ("unrelated tool","Bash", "Click the Merge button", False),
    ("no text", POST, None, False),
]


def run(tool, text):
    payload = {"tool_name": tool, "tool_input": {"text": text} if text is not None else {}}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True)
    return p.returncode, p.stdout


def run_stop(message, session="s1", extra=None):
    payload = {"hook_event_name": "Stop", "session_id": session, "last_assistant_message": message}
    payload.update(extra or {})
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True)
    return p.returncode, p.stdout


def stop_blocked(out):
    try:
        data = json.loads(out)
    except ValueError:
        return False
    return data.get("decision") == "block" and "no-manual-step-ask" in data.get("reason", "")


# (name, message, should_block)
STOP_CASES = [
    ("stop: merge in the GitHub UI", "Both PRs are green. Merge them in the GitHub UI.", True),
    ("stop: type mwc in a local session", "Type `mwc all` in a local session to merge them.", True),
    ("stop: merge button", "Click the green Merge button.", True),
    ("stop: say next", "The first item is done. Say `next` and I will start the second.", True),
    ("stop: refusal reported as fact", "The merge was refused by the branch rule; I am fixing the failing check.", False),
    ("stop: plain mwc ask", "Both are ready. Type `mwc` to merge them.", False),
    ("stop: ask only inside a fence", "Quoted from the log:\n```\nMerge them in the GitHub UI.\n```\nI merged them myself.", False),
]


def main():
    fails = 0
    for i, (name, message, block) in enumerate(STOP_CASES):
        rc, out = run_stop(message, session=f"case-{os.getpid()}-{i}")
        ok = rc == 0 and stop_blocked(out) == block
        print(("  ok      " if ok else "  FAIL    ") + name)
        fails += 0 if ok else 1
    # A second Stop in the same turn (stop_hook_active) is never blocked, so no loop.
    rc, out = run_stop("Merge them in the GitHub UI.", session=f"loop-{os.getpid()}", extra={"stop_hook_active": True})
    ok = rc == 0 and not stop_blocked(out)
    print(("  ok      " if ok else "  FAIL    ") + "stop: stop_hook_active never blocks")
    fails += 0 if ok else 1
    # The transcript is the fallback when the payload carries no message.
    transcript = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"nmsa-{os.getpid()}.jsonl")
    with open(transcript, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "text", "text": "Merge them yourself in the UI."}]}}) + "\n")
    try:
        rc, out = run_stop(None, session=f"tr-{os.getpid()}", extra={"transcript_path": transcript})
    finally:
        os.remove(transcript)
    ok = rc == 0 and stop_blocked(out)
    print(("  ok      " if ok else "  FAIL    ") + "stop: reads the transcript when no message is given")
    fails += 0 if ok else 1
    for name, tool, text, deny in CASES:
        rc, out = run(tool, text)
        denied = '"permissionDecision": "deny"' in out
        ok = rc == 0 and denied == deny
        print(("  ok      " if ok else "  FAIL    ") + name)
        fails += 0 if ok else 1
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    ok = p.returncode == 0 and not p.stdout
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    total = len(CASES) + len(STOP_CASES) + 3
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

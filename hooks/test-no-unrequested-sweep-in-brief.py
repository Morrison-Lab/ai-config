#!/usr/bin/env python3
"""Tests for hooks/no-unrequested-sweep-in-brief.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-unrequested-sweep-in-brief.py")

THREAD = "mcp__hearthbot__start_thread"
WIDE = ("Move the ids equation-label check into gha. Also label every unlabeled equation "
        "in all the notes repos and roll the check out everywhere.")
# A test run inside a project thread must not take on that thread's handling.
TERMINAL = {k: v for k, v in os.environ.items()
            if k not in ("CLAUDE_CODE_PROJECTS_SESSION", "CLAUDE_CODE_ENTRYPOINT")}
NARROW = "Move the ids equation-label check into gha, and open the PR there."


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def wake(body):
    return user('<wake reason="mention"><project><thread><message trigger="true" from="human" '
                f'trust="principal" author="Ezra">{body}</message></thread></project></wake>')


def relay(cited, note):
    return user(f'<coordinator-relay><relay from="coordinator"><cited author="user">{cited}</cited>'
                f"<note>{note}</note></relay></coordinator-relay>")


def queued(rec, kind="human", mode="prompt"):
    """The same message as `rec`, sent while a turn was running (ai-config#6135)."""
    return {"type": "attachment", "attachment": {
        "type": "queued_command", "commandMode": mode, "origin": {"kind": kind},
        "prompt": rec["message"]["content"]}}


def denies(records, brief, tool=THREAD, field="text", path=None):
    if path is None:
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in records)
        path = fh.name
    payload = {"tool_name": tool, "tool_input": {field: brief}, "transcript_path": path}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=20, env=TERMINAL)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny"


def in_project_thread(brief, transcript=(), ledger=None):
    """What the hook answers in a claude.ai project thread, whose calls only a ledger records."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "transcript.jsonl")
        for name, records in ((path, transcript), (os.path.join(tmp, "s1.jsonl"), ledger)):
            if records is not None:
                with open(name, "w", encoding="utf-8") as fh:
                    fh.writelines(json.dumps(r) + "\n" for r in records)
        payload = {"session_id": "s1", "transcript_path": path, "tool_name": THREAD, "tool_input": {"text": brief}}
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=20,
                           env={**os.environ, "CLAUDE_CODE_PROJECTS_SESSION": "1", "AI_CONFIG_LEDGER_DIR": tmp})
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") or ("warn" if out.get("additionalContext") else "pass")


# All that the transcript file of a project thread was seen to hold.
PR_LINK = {"type": "pr-link", "prNumber": 1}

DO_THAT = wake("do that")
GENERALLY = wake("link this person's name. and name-drops generally?")
CASES = [
    ("the 2026-11-20 brief denies", [DO_THAT], WIDE, True, {}),
    ("the asked step alone passes", [DO_THAT], NARROW, False, {}),
    ("an Agent prompt is a brief", [DO_THAT], WIDE, True, {"tool": "Agent", "field": "prompt"}),
    ("a SendMessage is a brief", [DO_THAT], WIDE, True, {"tool": "SendMessage", "field": "message"}),
    ("a thread message is a brief", [DO_THAT], WIDE, True, {"tool": "mcp__hearthbot__message_thread"}),
    ("a bare sweep word denies", [DO_THAT], "Then sweep lds for the same defect.", True, {}),
    ("a negated sweep passes", [DO_THAT], "Do not sweep existing content.", False, {}),
    ("an offered sweep passes", [DO_THAT],
     "Offer labeling every equation in all the notes repos as a follow-up.", False, {}),
    ("a question passes", [DO_THAT], "Should we roll it out everywhere?", False, {}),
    ("all repos without an edit verb passes", [DO_THAT],
     "Infra has permanent mwc in all repos, so merge once clean.", False, {}),
    ("everywhere with an edit verb denies", [DO_THAT], "Roll the check out everywhere.", True, {}),
    ("everywhere alone passes", [DO_THAT], "The check runs everywhere already.", False, {}),
    ("every remaining PR passes", [DO_THAT], "Fix every remaining PR's CI.", False, {}),
    ("existing content denies", [DO_THAT], "Then bring existing content into line.", True, {}),
    ("a long gap before repos denies", [DO_THAT],
     "Move it to gha, and label all unlabeled equations in the notes repos so the check passes.", True, {}),
    ("a parenthesized repo list denies", [DO_THAT],
     "Then add labels to every unlabeled equation across the notes repos (lds, mds, pds, sds, rme).", True, {}),
    ("repos named one by one deny", [DO_THAT],
     "Add the caller workflow to lds, mds, pds, sds and rme and label the equations it flags.", True, {}),
    ("enable in all repos denies", [DO_THAT], "Then enable it in all six notes repos.", True, {}),
    ("an offer in another clause does not excuse", [DO_THAT],
     "Label every unlabeled equation in all the notes repos, and file an issue for anything you skip.", True, {}),
    # 2026-12-02: a review question ("should we avoid \mid?") plus "go hard" asked for no sweep.
    ("a review question and go hard grant no sweep",
     [wake("should we avoid mid in favor of a semantic macro? go hard")],
     "Record the rule, then sweep pds, lds, sds and mds.", True, {}),
    ("a review question and go hard grant no breadth either",
     [wake("should we avoid mid in favor of a semantic macro? go hard")],
     "Record the rule, then replace the macro across the notes.", True, {}),
    ("across the notes denies", [DO_THAT], "Replace the macro across the notes.", True, {}),
    ("across the repos denies", [DO_THAT], "Update the macro across all repos.", True, {}),
    ("across the sites denies", [DO_THAT], "Fix the heading style across the sites.", True, {}),
    ("throughout the notes denies", [DO_THAT], "Replace the macro throughout the notes.", True, {}),
    ("repo-wide denies", [DO_THAT], "Do a repo-wide replacement of the macro.", True, {}),
    ("across the notes negated passes", [DO_THAT],
     "Do not replace it across the notes; fix only the lines you edit.", False, {}),
    ("across the notes asked for passes", [wake("replace mid across the notes")],
     "Replace mid across the notes.", False, {}),
    # A count is not breadth: a one-file brief says "every bare" or "each instance" too.
    ("every bare in one file passes", [DO_THAT],
     "Replace every bare exp in chapters/_subfiles/logit/_def-odds.qmd with expf.", False, {}),
    ("each instance in one file passes", [DO_THAT],
     "In chapters/bias.qmd, replace each instance of the hat with the macro.", False, {}),
    ("all uses in one file passes", [DO_THAT], "Update all uses of foo in scripts/lib/x.py.", False, {}),
    ("every occurrence of a typo passes", [DO_THAT],
     "Fix every occurrence of the typo in the abstract.", False, {}),
    # A brief that recounts the incident is not an order.
    ("a summary of the incident passes", [DO_THAT],
     "Summarize how a thread replaced the macro across the notes, and what Ezra said.", False, {}),
    ("reading the incident passes", [DO_THAT],
     "Read the incident where an agent replaced the macro across the notes repos.", False, {}),
    # A phrase inside a path or a hyphenated name is not the phrase.
    ("repo-wide in a file name passes", [DO_THAT],
     "Edit the line in docs/repo-wide-settings.md that sets the timeout.", False, {}),
    ("repo-wide in a directory passes", [DO_THAT], "Fix the typo in skills/repo-wide/SKILL.md.", False, {}),
    ("sweep at the end of a file name passes (#6250)", [DO_THAT],
     "Read the CI commands in website-demo-defect-sweep.yml and fix the clip.", False, {}),
    ("an order after a file name is still denied (#6250)", [DO_THAT],
     "Read website-demo-defect-sweep.yml, then sweep the pages for the same defect.", True, {}),
    ("an order in the same clause as a file name is still denied (#6250)", [DO_THAT],
     "Read website-demo-defect-sweep.yml and sweep the pages for the same defect.", True, {}),
    ("a file name that starts with no- is not a negation (#6250)", [DO_THAT],
     "Follow no-sweeps-by-default.md and sweep the pages for the same defect.", True, {}),
    ("an order before a file name is still denied (#6250)", [DO_THAT],
     "Sweep the pages with check-links.py and fix what it finds.", True, {}),
    ("sweep in a branch name passes", [DO_THAT], "Fix the label in the file on claude/sweep-fix.", False, {}),
    # Widening the path or recount exemptions let these orders through (#6355 round 4).
    ("make the changes plus summarize still denies", [DO_THAT],
     "Make the changes across the notes and summarize them in your report.", True, {}),
    ("named repos with make and summarize still deny", [DO_THAT],
     "Make these changes in lds, mds and sds and summarize what you did.", True, {}),
    ("a slashed word in a long repos span still denies", [DO_THAT],
     "Convert every TODO/FIXME comment in all the notes repos.", True, {}),
    ("a mixed slashed scope word still denies", [DO_THAT],
     "Replace the macro across the notes/pages.", True, {}),
    ("sweep at a sentence end still denies", [DO_THAT], "Then fix them all in one sweep.", True, {}),
    # A describing word does not excuse an order to edit.
    ("an order with summarize still denies", [DO_THAT],
     "Replace the macro across the notes and summarize what you changed.", True, {}),
    ("sweep with describe still denies", [DO_THAT],
     "Sweep the existing chapters and describe each edit.", True, {}),
    ("named repos with summarize still deny", [DO_THAT],
     "Replace mid in lds, pds, sds and mds and summarize the diffs.", True, {}),
    ("incident in a name still denies", [DO_THAT],
     "Fix the incident-report template across the notes.", True, {}),
    ("a slash between scope words still denies", [DO_THAT],
     "Replace the macro across the notes/repos.", True, {}),
    ("a hyphenated sweep still denies", [DO_THAT], "Do a full-sweep of the chapters.", True, {}),
    ("a negation in another clause does not excuse", [DO_THAT],
     "Don't stop there: label every equation in all the notes repos.", True, {}),
    ("not only that still denies", [DO_THAT], "Not only that, roll it out everywhere.", True, {}),
    ("an mwc rule with an update passes", [DO_THAT],
     "Infra has permanent mwc in all repos, so update the branch and merge once clean.", False, {}),
    ("driving PRs across repos passes", [DO_THAT],
     "Drive every open PR to clean across all the lab repos and fix CI failures you find.", False, {}),
    ("a coordinator message is a brief", [DO_THAT], WIDE, True, {"tool": "mcp__hearthbot__message_coordinator"}),
    ("remote-control instructions are a brief", [DO_THAT], WIDE, True,
     {"tool": "mcp__hearthbot__start_remote_control", "field": "instructions"}),
    ("a typed backlog skill allows it", [wake("gia")], WIDE, False, {}),
    ("user-named repos allow scope", [wake("roll it out to lds, mds, pds, sds and rme too")],
     "Roll the check out to lds, mds, pds, sds and rme and label the equations it flags.", False, {}),
    ("a user everywhere does not grant a sweep", [wake("make sure CI runs everywhere")], "Then sweep lds.", True, {}),
    ("a user sweep ask allows it", [wake("sweep all the notes repos for unlabeled equations")], WIDE, False, {}),
    ("a user all-repos ask allows it", [wake("label every equation in all repos")], WIDE, False, {}),
    ("a user question does not", [DO_THAT, wake("did I say to sweep?")], WIDE, True, {}),
    ("a user negation does not", [wake("don't sweep, just move the check")], WIDE, True, {}),
    ("a mid-turn sweep ask allows it", [DO_THAT, queued(wake("sweep all the notes repos"))], WIDE, False, {}),
    ("a mid-turn message ends an older grant", [wake("sweep lds"), queued(wake("ok"))], WIDE, True, {}),
    ("a peer's mid-turn message is not the user's",
     [DO_THAT, queued(user("sweep all the notes repos"), kind="peer")], WIDE, True, {}),
    ("a mid-turn message with no origin is not the user's",
     [DO_THAT, queued(user("sweep all the notes repos"), kind=None)], WIDE, True, {}),
    ("a mid-turn coordinator note is not the user's",
     [DO_THAT, queued(relay("do that", "the user wants a sweep"))], WIDE, True, {}),
    ("a coordinator note is not the user's", [relay("do that", "the user wants a sweep")], WIDE, True, {}),
    ("a cited user ask counts", [relay("yes, sweep them all", "relaying")], WIDE, False, {}),
    ("a grant ends at the next message", [wake("sweep lds"), wake("ok")], WIDE, True, {}),
    ("three files in three repos are not a scope", [DO_THAT], "Read lds/foo.qmd, mds/bar.qmd and pds/baz.qmd and fix the clip.", False, {}),
    ("three folders in three repos are", [DO_THAT],
     "Fix the clips in lds/chapters, mds/chapters and pds/chapters.", True, {}),
    ("a slash list of repos is a scope", [DO_THAT], "Label the equations in lds/mds/pds.", True, {}),
    ("repos named with their owner are a scope", [DO_THAT],
     "Fix Morrison-Lab/lds, Morrison-Lab/mds and Morrison-Lab/pds.", True, {}),
    ("a user naming three files grants no scope", [wake("Read lds/foo.qmd, mds/bar.qmd and pds/baz.qmd and fix the clip.")],
     "Label the equations in lds, mds and pds.", True, {}),
    ("lads, vcods and dds are notes repositories (ai-config#7706)", [DO_THAT],
     "Label the equations in lads, vcods and dds.", True, {}),
    ("a negation inside a file name negates nothing", [DO_THAT],
     "Read docs/no.sweep.md and sweep the pages.", True, {}),
    ("nor does a file named for a negation", [DO_THAT],
     "Read docs/no.md and sweep the pages for the same defect.", True, {}),
    ("a negation inside a file name does not excuse a scope", [DO_THAT],
     "Read docs/no.md, then label the equations in lds, mds and pds.", True, {}),
    ("a user order after a file name grants the sweep",
     [wake("Read defect-sweep.yml and sweep all the notes repos")], WIDE, False, {}),
    ("an R script's name is read whole", [DO_THAT],
     "Read defect-sweep.R and defect-sweep.Rmd, then fix the clip.", False, {}),
    ("a capital after a period still starts a sentence", [DO_THAT],
     "Do not wait.Sweep the pages.", True, {}),
    ("a slash list of scope words is a scope", [DO_THAT], "Replace the macro across the notes/repos/sites.", True, {}),
    ("so is a list with another kind of word", [DO_THAT],
     "Replace the macro across the notes/pages/repos and stop there.", True, {}),
    ("a slash list of two scope words is a scope", [DO_THAT], "Replace the macro across the notes/pages.", True, {}),
    ("a slash list late in a long scope is found", [DO_THAT],
     "Fix the macro in every one of the old notes/repos/sites and the repos.", True, {}),
    ("a quoted slash list is a scope", [DO_THAT],
     'Replace the macro in all the "notes/repos/sites" of the lab.', True, {}),
    ("a bracketed slash list is a scope", [DO_THAT],
     "Replace the macro in all the (notes/repos/sites) of the lab.", True, {}),
    ("a file under a folder of scope words is a path", [DO_THAT],
     "Replace the macro across the notes/repos/sites/index.qmd file.", False, {}),
    ("a folder with a scope word in it is a path", [DO_THAT],
     "Replace the macro across the notes/repos/lds folder.", False, {}),
    # 2026-12-03: "and name-drops generally?" became a pass over every lds page (#6477).
    ("a pattern question does not ask for every page", [GENERALLY],
     "Link people's names on every lds page.", True, {}),
    ("'each of the' names every instance too", [GENERALLY],
     "Update each of the pages.", True, {}),
    ("'every one of the' names every instance too", [GENERALLY],
     "Link every one of the names on the page.", True, {}),
    ("a wording that does not open with its verb is left to the reviewer", [GENERALLY],
     "Every name on the page should be linked.", False, {}),
    ("a noun 'links' orders nothing", [GENERALLY], "Read the links on every page.", False, {}),
    ("nor does it in a summary", [GENERALLY], "Summarize the broken links on every page.", False, {}),
    ("turning on a check passes", [GENERALLY],
     "Enable the check that flags every use on changed lines.", False, {}),
    ("a check to flag every use passes", [GENERALLY], "Add a check to flag every use.", False, {}),
    ("a request to read every page asks for no edit", [wake("generally? read every page")],
     "Link every name on every page.", True, {}),
    ("a request for a check asks for no edit", [wake("generally, add a check that flags every use")],
     "Link every name on the page.", True, {}),
    ("a request for the edit, not opened by its verb, asks for it", [wake("generally yes, you can link every name")],
     "Link every name on the page.", False, {}),
    ("changing a check passes", [GENERALLY], "Update the check that flags every use.", False, {}),
    ("installing a hook passes", [GENERALLY], "Install the hook that checks every name.", False, {}),
    ("an order after 'a test for' is still an order", [GENERALLY],
     "Write a test for the hook and replace every mention.", True, {}),
    ("an order with a lead is an order", [GENERALLY],
     "Read the page, then you should also link every name.", True, {}),
    ("a forbidden pass is no order", [GENERALLY], "Do not open a PR and link every name.", False, {}),
    ("'linked' as an adjective orders nothing", [GENERALLY],
     "Read every linked page before you start.", False, {}),
    ("a describing word beside a link order does not make it a recount", [GENERALLY],
     "Describe the page and link every name.", True, {}),
    ("applying a rule for every page builds no check", [GENERALLY],
     "Apply the name-link rule for every page.", True, {}),
    ("building a check for every mention passes", [GENERALLY],
     "Add a check for every mention of a person.", False, {}),
    ("an order after the check it builds is still an order", [GENERALLY],
     "Add a check that flags every use and fix every use on the page.", True, {}),
    ("a check that reads two things passes", [GENERALLY],
     "Add a check that flags every use and every mention.", False, {}),
    ("a pattern question does not ask for every page's edit", [GENERALLY],
     "Add a link to every person's name on the page.", True, {}),
    ("nor for the rest of a page", [GENERALLY], "Fix the link, then update the rest of the page.", True, {}),
    ("the named instance alone passes", [GENERALLY], "Add a link to the name he pointed at.", False, {}),
    ("a check that reads every use passes", [GENERALLY],
     "Add a check that flags every use of a bare name on a changed line.", False, {}),
    ("a pass is still a pass in one PR", [GENERALLY], "Link every name on every lds page in one PR.", True, {}),
    ("or with a render check after it", [GENERALLY], "Link every name on the page and check the render.", True, {}),
    ("or as a rule applied to every page", [GENERALLY], "Apply the name-link rule to every page.", True, {}),
    ("the one other page passes", [GENERALLY], "Change the figure caption on the other page.", False, {}),
    ("one other definition passes", [GENERALLY], "Add the other definition to the chapter.", False, {}),
    ("every reader of a page is not every page", [GENERALLY],
     "Update the link so it works for every reader of the page.", False, {}),
    ("an order that opens with a pattern word is an order", [wake("in general, link every name on the page")],
     "Link every name on the page.", False, {}),
    ("an offer of the rest passes", [GENERALLY], "Offer to edit the rest of the page.", False, {}),
    ("every instance the user asked for passes",
     [wake("whenever you see a hat, use the macro. replace every instance of the hat on this page")],
     "Replace every instance of the hat on the page.", False, {}),
    ("a whenever rule alone asks for no pass", [wake("whenever you name a person, link every mention of them")],
     "Update every mention of a person in the chapter.", True, {}),
    ("a user sweep word allows every instance", [wake("generally? yes, sweep the page")],
     "Replace every instance of the hat on the page.", False, {}),
    ("another tool is not checked", [DO_THAT], WIDE, False, {"tool": "Bash", "field": "command"}),
]


PROJECT_CASES = [
    ("an unasked sweep warns", WIDE, {"ledger": [DO_THAT]}, "warn"),
    ("an asked sweep passes", WIDE, {"ledger": [wake("sweep the notes repos for this")]}, "pass"),
    ("the asked step alone passes", NARROW, {"ledger": [DO_THAT]}, "pass"),
    ("a pass over every instance after a pattern question warns",
     "Link every name on the page.", {"ledger": [GENERALLY]}, "warn"),
    ("bookkeeping records alone are not a transcript", WIDE, {"transcript": [PR_LINK]}, "warn"),
    ("no file at all warns", WIDE, {"transcript": None}, "warn"),
    ("a real transcript still denies", WIDE, {"transcript": [DO_THAT]}, "deny"),
]


def main():
    failed = 0
    for name, brief, files, want in PROJECT_CASES:
        got = in_project_thread(brief, **files)
        if got != want:
            failed += 1
            print(f"FAIL: project thread: {name}: {got}, want {want}")
    for name, records, brief, want, kw in CASES:
        got = denies(records, brief, **kw)
        if got != want:
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want}")
    if denies([], WIDE, path="/nonexistent/transcript.jsonl"):
        failed += 1
        print("FAIL: a missing transcript must fail open")
    with tempfile.TemporaryDirectory() as tmp:
        record = os.path.join(tmp, "t.jsonl")
        with open(record, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(DO_THAT) + "\n")
        for agent, want in (("adversarial-reviewer", False), ("code-editor", True)):
            payload = {"tool_name": "Agent", "transcript_path": record,
                       "tool_input": {"prompt": WIDE, "subagent_type": agent}}
            p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=20, env=TERMINAL)
            if ('"deny"' in p.stdout) != want:
                failed += 1
                print(f"FAIL: a brief for {agent}: want denied={want}")
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or p.stdout.strip():
        failed += 1
        print("FAIL: bad input must fail open")
    total = len(CASES) + len(PROJECT_CASES) + 4
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for hooks/require-self-question-check.py; optional arg: hook path."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "require-self-question-check.py")
SENTENCES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "no-packed-sentences-in-chat.py")
POST = "mcp__hearthbot__post_message"


def wake(*parts):
    """A wake as hearthbot delivers it: each part is markup, or the text of the user's new message."""
    body = "".join(part if part.startswith("<") else message(part) for part in parts)
    return f'<wake reason="mention"><project id="chan_x" type="project"><thread ts="cmsg_a">{body}</thread></project></wake>'


def message(text, trigger="true", trust="principal"):
    """One message of a wake."""
    return f'<message trigger="{trigger}" from="human" trust="{trust}" author="Ezra" id="cmsg_x">{text}</message>'


# Two questions Ezra asked on the day of the rule.
WHY = wake("Why didn't you get it right the first time?")
WHERE = wake("where's the session")
QUEUED = "A message arrived in the bound thread while you were working:\n" + WHY
OLD = message("Why didn't you get it right the first time?", trigger="false")
LATER = wake(OLD, "merge it")
LATER_CI = wake(OLD, '<event source="github">CI passed</event>')
TAP = wake('Chose "Merge it" on the decision card asking "lds#1 is ready.\nShould I merge it?"')
HANDBACK = f'<agent-message from="a1">The fixture is {WHY}</agent-message>'
CI = '<wake reason="external-event"><event source="github">why did CI fail?</event></wake>'
COORDINATOR = '<coordinator-relay><relay from="coordinator">Can this be folded in?</relay></coordinator-relay>'
NOTICE = "<task-notification><result>Is it clean? Yes.</result></task-notification>"
BARE = "I started the thread before reading the rules."
ASKED = "\nShould I have asked myself this? "
NO = BARE + ASKED + "No: only you know which one you meant."
YES = (BARE + "\n**Should I have asked myself this?** Yes: the refusal was a sign.\nI will ask what should have "
       "told me after each refused call.\nI added that question to [the rule](https://github.com/o/r/pull/1)."
       "\nSessions read it before a start, and it works now.")
OLD_YES = (BARE + ASKED + "Yes: the refusal was a sign.\nNext time a call is refused, I ask what should have told me, "
           "in [#1](https://github.com/o/r/pull/1).")
YES_NO_LINK = BARE + ASKED + "Yes: I will be more careful from now on."
# A correction and a cai: from Ezra hold no question, and owe the same check (ai-config#7775).
CAI = wake("cai: always link the thread beside a PR")
KEEP = wake("you keep forgetting to link the thread")
THOUGHT = "\nShould I have thought of this myself? "

# A stub `gh` on PATH answers for these pull requests of o/r and refuses the rest, so no case reaches GitHub.
PULL_FILES = {"1": ["chapters/a.qmd", "AUTHORING.md"], "2": ["chapters/a.qmd", "latex-macros"],
              "3": ["tools/check_pages.py"], "4": [".github/workflows/lint.yml"], "5": ["chapters/checklist.qmd"],
              "6": [".claude/agents/reviewer.md"], "7": ["chapters/check-list.qmd", "data/test-results.csv"],
              "8": [f"chapters/{i}.qmd" for i in range(100)] + ["AGENTS.md"],
              "9": [f"chapters/{i}.qmd" for i in range(100)], "10": [f"chapters/{i}.qmd" for i in range(501)]}
STUB = f"""#!/usr/bin/env python3
import json, sys, time
files = {PULL_FILES!r}
number, page = sys.argv[2].split("/")[4], int(sys.argv[2].split("&page=")[1])
if not sys.argv[2].startswith("repos/o/r/pulls/") or number not in files:
    if number == "408":
        time.sleep(15)
    sys.exit("HTTP 404")
print(json.dumps([dict(filename=name) for name in files[number][100 * (page - 1):100 * page]]))
"""


def yes_to(*links):
    """The full Yes with these links in place of its own."""
    return YES.replace("[the rule](https://github.com/o/r/pull/1)", " and ".join(f"[it]({link})" for link in links))


PR = "https://github.com/o/r/pull/"

# (name, prompts and posts in order, the post judged, denied?, options); a post in
# the list is a (text, update_type) pair of a post that went out; a third item names another
# tool, and a fourth another event.
CASES = [
    ("an answer with no check denies", [WHY], BARE, True, {}),
    ("a cai: with no check denies", [CAI], BARE, True, {}),
    ("a correction with no check denies", [KEEP], BARE, True, {}),
    ("a correction answered with a No passes", [KEEP], BARE + THOUGHT + "No: only you knew that link was wanted.", False, {}),
    ("a correction answered in the question's form passes", [CAI], NO, False, {}),
    ("a correction answered with a Yes and its link passes", [CAI],
     YES.replace("Should I have asked myself this?", "Should I have thought of this myself?"), False, {}),
    ("a correction answered with a Yes and no link denies", [CAI], BARE + THOUGHT + "Yes: I will be more careful.", True, {}),
    ("a correction, then a progress post, keeps it owed", [CAI, ("Looking.", "progress")], BARE, True, {}),
    ("an instruction the correction matcher also matches owes nothing",
     [wake("Render it for the second time with the label.")], BARE, False, {}),
    ("a cai: after a weak match on an earlier line denies",
     [wake("Render it for the second time\ncai: always link the thread.")], BARE, True, {}),
    ("a correction match past 200 characters of its sentence still owes the check",
     [wake("I told you about the " + "very " * 45 + "long label, and you did that again.")], BARE, True, {}),
    ("the documented example, I told you already, denies",
     [wake("I told you already to link the thread.")], BARE, True, {}),
    ("a bare told you that the correction matcher misses owes nothing",
     [wake("I told you about the labels.")], BARE, False, {}),
    ("a strong phrase in one sentence and a weak match in another owe nothing",
     [wake("I was told you need the figures. Render it for the second time with the label.")], BARE, False, {}),
    ("an instruction about the same mistake owes nothing",
     [wake("Don't repeat the same mistake as before with the old code.")], BARE, False, {}),
    ("a complaint about the same mistakes denies", [wake("you made the same mistakes again")], BARE, True, {}),
    ("a cai: in a code span owes nothing", [wake("see `cai: x` in the log, then merge it")], BARE, False, {}),
    ("a correction from a coordinator owes nothing", [COORDINATOR.replace("Can this be folded in?", "cai: link it")],
     BARE, False, {}),
    ("a question with no question mark denies", [WHERE], BARE, True, {}),
    ("a CI wake keeps it owed", [WHY, CI], BARE, True, {}),
    ("a coordinator's message keeps it owed", [WHY, COORDINATOR], BARE, True, {}),
    ("an instruction before the reply keeps it owed", [WHY, wake("merge it")], BARE, True, {}),
    ("a progress post, then a wake, keeps it owed", [WHY, ("Looking.", "progress"), CI], BARE, True, {}),
    ("a No with a reason passes", [WHY], NO, False, {}),
    ("a No with a short reason passes", [WHY], BARE + ASKED + "No: only you know.", False, {}),
    ("a Yes whose only link is in a code span denies", [WHY],
     YES_NO_LINK + " See `https://x.org/a`.", True, {}),
    ("a No with no reason denies", [WHY], BARE + ASKED + "No.", True, {}),
    ("a No whose next paragraph is something else denies", [WHY],
     BARE + ASKED + "No.\n\nThe pull request is ready for you now.", True, {}),
    ("a Yes with a link passes", [WHY], YES, False, {}),
    ("a Yes with no link denies", [WHY], YES_NO_LINK, True, {}),
    ("a Yes that links a content pull request denies", [WHY], yes_to(PR + "2"), True, {}),
    ("a page whose name starts like a check denies", [WHY], yes_to(PR + "5"), True, {}),
    ("a page and a data file named like a check deny", [WHY], yes_to(PR + "7"), True, {}),
    ("a rule file on the second page of files passes", [WHY], yes_to(PR + "8"), False, {}),
    ("a full page of content files denies", [WHY], yes_to(PR + "9"), True, {}),
    ("a pull request with too many files to read denies", [WHY], yes_to(PR + "10"), True, {}),
    ("a read that hangs denies within the hook's 10 seconds", [WHY], yes_to(PR + "408"), True, {"seconds": 10}),
    ("a question back does not get a content pull request past", [WHY], yes_to(PR + "2") + "\nWhich repo do you mean?",
     True, {"kind": "needs_you"}),
    ("an unreadable pull request beside a useful one passes", [WHY], yes_to(PR + "3", PR + "404"), False, {}),
    ("an unreadable one that sorts first passes too", [WHY],
     yes_to("https://github.com/a/a/pull/1", PR + "3"), False, {}),
    ("its files address denies too", [WHY], yes_to(PR + "2/files"), True, {}),
    ("a Partly that links a content pull request denies", [WHY], yes_to(PR + "2").replace("Yes:", "Partly:"), True, {}),
    ("a progress post does not get a content pull request past", [WHY], yes_to(PR + "2"), True, {"kind": "progress"}),
    ("an edit does not get a content pull request past", [WHY], yes_to(PR + "2"), True,
     {"tool": "mcp__hearthbot__edit_message"}),
    ("a pull request that adds a check passes", [WHY], yes_to(PR + "3"), False, {}),
    ("a pull request that changes a workflow passes", [WHY], yes_to(PR + "4"), False, {}),
    ("a pull request that changes an agent definition passes", [WHY], yes_to(PR + "6"), False, {}),
    ("one useful pull request of two passes", [WHY], yes_to(PR + "2", PR + "3"), False, {}),
    ("a content pull request beside an issue passes", [WHY], yes_to(PR + "2", "https://github.com/o/r/issues/9"), False, {}),
    ("a pull request that cannot be read denies", [WHY], yes_to(PR + "404"), True, {}),
    ("a pull request of the rules repository is not read", [WHY],
     yes_to("https://github.com/Morrison-Lab/ai-config/pull/404"), False, {}),
    ("a pull request of a guide, whose pages are rules, is not read", [WHY],
     yes_to("https://github.com/Morrison-Lab/pdv/pull/404"), False, {}),
    ("nor is one under the guide's old name", [WHY], yes_to("https://github.com/Morrison-Lab/vds/pull/404"), False, {}),
    ("a pull request of a course site is read", [WHY], yes_to("https://github.com/Morrison-Lab/lds/pull/404"), True, {}),
    ("a No that links a content pull request passes", [WHY], NO + f" See [it]({PR}2).", False, {}),
    ("a content pull request after the check is settled passes", [WHY, (NO, "result")], yes_to(PR + "2"), False, {}),
    ("a Yes that ends in a bare link denies", [WHY], OLD_YES, True, {}),
    ("a Yes that ends in a bare link, with will, denies", [WHY], OLD_YES.replace("I ask", "I\u2019ll ask"), True, {}),
    ("a Yes that ends in a bare address denies", [WHY],
     OLD_YES.replace("[#1](https://github.com/o/r/pull/1)", "https://github.com/o/r/pull/1"), True, {}),
    ("the old ending with no comma denies", [WHY], OLD_YES.replace(", in [", " in ["), True, {}),
    ("the old ending in parentheses denies", [WHY],
     OLD_YES.replace(", in [#1](https://github.com/o/r/pull/1).", " (in [#1](https://github.com/o/r/pull/1))."), True, {}),
    ("the old ending with should denies", [WHY], OLD_YES.replace("I ask", "I should ask"), True, {}),
    ("the old ending with am going to denies", [WHY], OLD_YES.replace("I ask", "I am going to ask"), True, {}),
    ("a person asked in a link beside a full answer passes", [WHY],
     YES + "\nI will ask the reviewer in [the PR](https://github.com/o/r/pull/2).", False, {}),
    ("the old ending with a word before the link denies", [WHY], OLD_YES.replace("in [", "in PR ["), True, {}),
    ("a link in the middle of the question passes", [WHY],
     BARE + ASKED + "Yes: the refusal.\nI will ask which pages, in [the rule](https://x.org/a), still use it.", False, {}),
    ("a link in the next sentence of the line passes", [WHY], BARE + ASKED
     + "Yes: the refusal.\nI will ask what it needs. I added that, in [the rule](https://x.org/a).", False, {}),
    ("a person asked in a link before the change on one line passes", [WHY], BARE + ASKED
     + "Yes: the refusal.\nI will ask what it needs in [the rule](https://x.org/a) first, and I changed "
     "[the rule](https://x.org/b).", False, {}),
    ("the old ending in bold denies", [WHY],
     OLD_YES.replace("in [#1](https://github.com/o/r/pull/1).", "**in [#1](https://github.com/o/r/pull/1)**."), True, {}),
    ("a Yes that quotes the old ending passes", [WHY],
     YES + "\nI no longer write `I ask it, in [#1](https://x.org/a)`.", False, {}),
    ("a Yes with a link only in the next paragraph denies", [WHY],
     YES_NO_LINK + "\n\nPR: https://github.com/o/r/pull/2", True, {}),
    ("a Partly with no link denies", [WHY], YES_NO_LINK.replace("Yes", "Partly"), True, {}),
    ("a check in a code span denies", [WHY], BARE + "\n`Should I have asked myself this? No: only you know it.`",
     True, {}),
    ("a check in double quotes denies", [WHY],
     BARE + ' Write "Should I have asked myself this? No: only you know it."', True, {}),
    ("a check in curly quotes denies", [WHY],
     BARE + " Write \u201cShould I have asked myself this? No: only you know it.\u201d", True, {}),
    ("a check in an indented block denies", [WHY],
     BARE + "\n\n    Should I have asked myself this? No: only you know it.", True, {}),
    ("the other word order passes", [WHY], NO.replace("asked myself this", "thought of that question myself"),
     False, {}),
    ("a progress post passes", [WHY], BARE, False, {"kind": "progress"}),
    ("a question back to the user passes", [WHY], "Which repo do you mean?", False, {"kind": "needs_you"}),
    ("a needs_you post that asks nothing denies", [WHY], "It waits for your merge.", True, {"kind": "needs_you"}),
    ("a post after the check passes", [WHY, (NO, "result")], BARE, False, {}),
    ("a refused post settles nothing", [WHY, (NO, "result", POST, "PreToolUse")], BARE, True, {}),
    ("another person's question passes", [wake(message("why did it fail?", trust="peer"))], BARE, False, {}),
    ("a tap on a card asks nothing", [TAP], BARE, False, {}),
    ("a wake quoted by an agent asks nothing", [HANDBACK], BARE, False, {}),
    ("a wake with a reminder after it asks", [WHY + "\n<system-reminder>Fired at 1 PM.</system-reminder>"], BARE, True, {}),
    ("a No that quotes its reason passes", [WHY], BARE + ASKED + 'No: "only you know that".', False, {}),
    ("a needs_you post whose only question is the check denies", [WHY], YES_NO_LINK, True, {"kind": "needs_you"}),
    ("a new question after the check denies", [WHY, (NO, "result"), WHERE], BARE, True, {}),
    ("history in an instruction's wake asks nothing", [WHY, (NO, "result"), LATER], "Merged.", False, {}),
    ("history in an event's wake asks nothing", [WHY, (NO, "result"), LATER_CI], "Merged.", False, {}),
    ("a Yes with a relative link passes", [WHY], YES.replace("https://github.com/o/r/pull/1", "shared/x.md"), False, {}),
    ("a quoted earlier check denies", [WHY], BARE + "\n> Should I have asked myself this? No: only you know that.",
     True, {}),
    ("a wake with no words of the user's passes", [CI], BARE, False, {}),
    ("a coordinator's question passes", [COORDINATOR], BARE, False, {}),
    ("another tool passes", [WHY], BARE, False, {"tool": "mcp__hearthbot__react"}),
    ("a reply with no check denies", [WHY], BARE, True, {"tool": "mcp__hearthbot__reply"}),
    ("an update_message with no check denies", [WHY], BARE, True, {"tool": "mcp__hearthbot__update_message"}),
    ("an edit owes no check", [WHY], BARE, False, {"tool": "mcp__hearthbot__edit_message"}),
    ("a check edited in settles it", [WHY, (NO, None, "mcp__hearthbot__edit_message")], BARE, False, {}),
    ("bare text in a project thread asks nothing", ["Is it clean?"], BARE, False, {}),
    ("no idea why passes", [], "My push failed. No idea why yet.", False, {}),
    ("an error code in parentheses passes", [], "My push failed (HTTP 403).", False, {}),
    ("a causeless failure in an edit denies", [], "My second push failed.", True,
     {"tool": "mcp__hearthbot__edit_message"}),
    ("a question about the failure is no cause", [], "My first try was refused. Why did that happen?", True, {}),
    ("that is why passes", [], "It had no Intake line, and that's why my first try was refused.", False, {}),
    ("a cause inside the check passes", [],
     "My first try was refused." + ASKED + "Yes: I had not read the rules, in [them](https://x.org/a).", False, {}),
    ("a failure inside the check needs a cause", [],
     BARE + ASKED + "Yes: my first try was refused, so next time I read [them](https://x.org/a).", True, {}),
    ("a why inside the check is no cause", [],
     "My first try was refused." + ASKED + "No: only you know why.", True, {}),
    ("a reason inside a No check is no cause", [],
     "My first try was refused." + ASKED + "No: only you know the reason.", True, {}),
    ("what a Yes check will ask is no cause", [], "My first try was refused." + ASKED
     + "Yes: the refusal. Next time a call is refused, I ask what caused it, in [it](https://x.org/a).", True, {}),
    ("what a Yes check that repeats the failure will ask is no cause", [], "My first try was refused." + ASKED
     + "Yes: my first try was refused. Next time, I ask what caused it, in [it](https://x.org/a).", True, {}),
    ("what a Yes check in the new form will ask is no cause", [], "My first try was refused." + ASKED
     + "Yes: the refusal.\nI will ask what caused it after each refusal.\nI added it to [it](https://x.org/a).", True, {}),
    ("a cause after a will passes", [], "My first try was refused." + ASKED
     + "Yes: the refusal.\nI will retry, since the token expired.\nI added that to [it](https://x.org/a).", False, {}),
    ("a because after what a Yes check will ask passes", [], "My first try was refused." + ASKED
     + "Yes: the refusal.\nI will ask it early because the token expired.\nI added that to [it](https://x.org/a).",
     False, {}),
    ("a since after next time passes", [], "My first try was refused." + ASKED
     + "Yes: the refusal.\nNext time I renew it first, since the token had expired.\nI added that to [it](https://x.org/a).",
     False, {}),
    ("an as after what a Yes check will ask passes", [], "My first try was refused." + ASKED
     + "Yes: the refusal.\nI will ask for a new token, as the old one was missing.\nI added that to [it](https://x.org/a).",
     False, {}),
    ("a change line that mentions asking passes", [WHY], BARE + ASKED
     + "Yes: the refusal.\nI will ask what a merge needs before I post.\n"
     "I changed the step that applies when I ask for a merge word in [the merge rule](https://x.org/a).", False, {}),
    ("a next time with no comma before a bare link denies", [WHY], BARE + ASKED
     + "Yes: the refusal. Next time I ask what it needs, in [the rule](https://x.org/a).", True, {}),
    ("a from now on with no comma before a bare link denies", [WHY], BARE + ASKED
     + "Yes: the refusal. From now on I ask what it needs, in [the rule](https://x.org/a).", True, {}),
    ("a so before a bare link denies", [WHY], BARE + ASKED
     + "Yes: the refusal. So I will ask what it needs, in [the rule](https://x.org/a).", True, {}),
    ("a now before a bare link denies", [WHY], BARE + ASKED
     + "Yes: the refusal. Now I ask what it needs, in [the rule](https://x.org/a).", True, {}),
    ("a link inside the question counts beside the last one", [WHY], BARE + ASKED
     + "Yes: the refusal. I will ask what [the step I added](https://x.org/b) says, in [the rule](https://x.org/a).",
     False, {}),
    ("an I will ask that does not open its sentence passes", [WHY], BARE + ASKED
     + "Yes: the refusal. When I fixed it, I changed [the step](https://x.org/b), and I will ask what it needs "
     + "in [the rule](https://x.org/a).", False, {}),
    ("a Yes that ends via a bare link denies", [WHY], BARE + ASKED
     + "Yes: the refusal.\nI will ask what it needs, via [the rule](https://x.org/a).", True, {}),
    ("a cause before a will in the same sentence passes", [], "My first try was refused." + ASKED
     + "Yes: the start was refused because the tool will not take a short name.\nI added that to [it](https://x.org/a).",
     False, {}),
    ("a failure in a question with a curly apostrophe is no report", [], BARE + ASKED
     + "Yes: the refusal.\nI\u2019ll ask why my first try was refused.\nI added that to [it](https://x.org/a).", False, {}),
    ("a cause on a later line of a Yes check passes", [], "My first try was refused." + ASKED
     + "Yes: the refusal.\nI will ask what it needs before a start.\nI did not follow [the rule](https://x.org/a), "
     "because I had skipped it.", False, {}),
    ("a No that ends in a link passes", [WHY],
     BARE + ASKED + "No: only you knew.\nI will ask about the rest in [the thread](#cmsg_1).", False, {}),
    ("a No check that repeats the failure gives no cause", [],
     "My first try was refused." + ASKED + "No: my first try was refused; only you know the reason.", True, {}),
    ("a failure and its cause inside a No check pass", [],
     BARE + ASKED + "No: my first try was refused because of an outage.", False, {}),
    ("a cause with a curly apostrophe passes", [], "My push failed. I didn\u2019t read the log.", False, {}),
    ("an unknown cause with a curly apostrophe passes", [], "My push failed. I don\u2019t know yet.", False, {}),
    ("an error in a code span passes", [], "My push failed (`HTTP 403`).", False, {}),
    ("an error in quotes passes", [], 'My push failed ("HTTP 403").', False, {}),
    ("a cause in quotes passes", [], 'My push failed. The log says "missing token".', False, {}),
    ("a question in a queued wake is recorded", [QUEUED], BARE, True, {}),
    ("a refusal with no cause denies", [], "My first try was turned down, so I started it again.", True, {}),
    ("a causeless failure in a progress post denies", [], "My second push failed. Trying again.", True,
     {"kind": "progress"}),
    ("a causeless thread start denies", [], "My first attempt to start the thread was refused.", True, {}),
    ("a refusal told in the past perfect denies", [], "My first try had been refused.", True, {}),
    ("a failure told in the past perfect denies", [], "My first try had failed.", True, {}),
    ("a refusal of the agent denies", [], "I was refused on the first try.", True, {}),
    ("a refusal with its cause passes", [], "My first start was refused because it had no Intake line.", False, {}),
    ("a cause in the next sentence passes", [], "My first start was refused.\nI hadn't read what it needs.", False, {}),
    ("an unknown cause passes when said", [], "My push failed. I do not know why yet.", False, {}),
    ("a cause after since passes", [], "My push was rejected since main had moved.", False, {}),
    ("a cause after a colon passes", [], "My push was rejected: non-fast-forward.", False, {}),
    ("a cause after with passes", [], "My first call failed with a 403.", False, {}),
    ("an unknown cause passes in other words", [], "My push failed. I don't know yet; reading the log.", False, {}),
    ("a semicolon is no cause", [], "My first try was refused; I tried again.", True, {}),
    ("a parenthesis is no cause", [], "My push failed (again).", True, {}),
    ("a colon and the error passes", [], "My push failed: HTTP 403.", False, {}),
    ("a failure told with when denies", [], "When I ran it, my push failed.", True, {}),
    ("a hypothetical failure passes", [], "If my push failed, rerun it.", False, {}),
    ("another first call passes", [], "In the test, the first call failed.", False, {}),
    ("someone else's failure passes", [], "The lint check failed on main.", False, {}),
    ("a post about a failure passes", [], "My post about the failed build is up.", False, {}),
    ("a post that reports another failure passes", [], "My post says the CI job failed.", False, {}),
    ("a quoted refusal passes", [], "> my first try was refused\n\nMerged.", False, {}),
    ("the override passes", [WHY], BARE, False, {"env": {"ALLOW_NO_SELF_QUESTION_CHECK": "1"}}),
]
QUESTIONS = ["did you push it", "when will this be done", "which PR was that", "is the PR merged",
             "did the check pass", "how did that get through review", "ok so what's next",
             "should we merge it", "It failed. Why?", "can you tell me why it failed?", "could you explain that?",
             "what happened", "did ci pass", "has Ezra replied", "is CI green", "who owns this", "how come it failed",
             "what about the other repos", "what time is the meeting", "what branch is this on",
             "what does this do", "Did you push it, please?", "What changed is the config?", "is that ok?", "did the deploy go ok?"]
NOT_QUESTIONS = ["What I want is the shorter page.", "What you need is this file.",
                 "What changed is the configuration.", "What matters is the wording.",
                 "What the page needs is our macro.",
                 "merge 2196", CI, "Do the P2s next.", "When it is clean, merge it.", "What I want is a shorter page.",
                 "what a mess. fix it.", "Where possible, reuse the helper.", "How it works now is fine; merge it.",
                 "how about you just merge it", "can you push that?", "do you mind merging it?", "Merge it, ok?", "please document why we chose this",
                 "can you rename why.md to reason.md?", "Why not.", "is fine by me",
                 "> why did it fail?\n\nmerge it", "run `why?` then merge", COORDINATOR, NOTICE,
                 "<system-reminder>Is it clean?</system-reminder>\nmerge it"]


def run(payload, folder, project, env=None, hook=HOOK, seconds=20):
    """The hook's stdout for one payload."""
    environ = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDE_CODE_PROJECTS_SESSION", "CLAUDE_CODE_ENTRYPOINT")}
    environ.update({"AI_CONFIG_LEDGER_DIR": folder, **({"CLAUDE_CODE_PROJECTS_SESSION": "1"} if project else {})})
    done = subprocess.run([sys.executable, hook], input=payload if isinstance(payload, str) else json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8", timeout=seconds, env={**environ, **(env or {})})
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def prompt(text):
    """A UserPromptSubmit payload."""
    return {"hook_event_name": "UserPromptSubmit", "session_id": "s-1", "prompt": text}


def post(text, kind="result", tool=POST, event="PostToolUse"):
    """A payload for a post."""
    return {"hook_event_name": event, "session_id": "s-1", "tool_name": tool,
            "tool_input": {"text": text, "update_type": kind}}


def deny_reason(events, text, kind="result", tool=POST, env=None, seconds=20):
    """The reason the hook denies this post after these events, or "" when it allows it."""
    with tempfile.TemporaryDirectory() as folder:
        for event in events:
            run(prompt(event) if isinstance(event, str) else post(*event), folder, True)
        out = run(post(text, kind, tool, "PreToolUse"), folder, True, env, seconds=seconds)
    if not out:
        return ""
    answer = json.loads(out)["hookSpecificOutput"]
    assert answer["permissionDecisionReason"], "a deny needs a reason"
    return answer["permissionDecisionReason"] if answer["permissionDecision"] == "deny" else ""


def denies(events, text, kind="result", tool=POST, env=None, seconds=20):
    """True when the hook denies this post after these events."""
    return bool(deny_reason(events, text, kind, tool, env, seconds))


def main():
    """Put the stub `gh` first on PATH and run every case."""
    with tempfile.TemporaryDirectory() as stubs:
        write_fake_exe(stubs, "gh", STUB)
        os.environ["PATH"] = stubs + os.pathsep + os.environ["PATH"]
        return run_cases()


def run_cases():
    """Run every case and report the count."""
    results = [(name, denies(events, text, **kw) == want) for name, events, text, want, kw in CASES]
    with tempfile.TemporaryDirectory() as folder:
        for want, texts in ((True, QUESTIONS), (False, NOT_QUESTIONS)):
            for text in texts:
                out = run(prompt(text), folder, False)
                results.append((f"question={want}: {text[:50]!r}", ("Should I have asked myself this?" in out) == want))
        run(prompt(WHY), folder, False)
        results.append(("a terminal question owes nothing", run(post(BARE, event="PreToolUse"), folder, True) == ""))
        spec = importlib.util.spec_from_file_location("hook", HOOK)
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        results.append(("a missing message file still gives the form", hook.FORM in hook.message("no-such-file")))
        for blank_form in (hook.NO_FORM, hook.YES_FORM):
            results.append((f"the form with its blanks unfilled settles nothing: {blank_form.splitlines()[1]!r}",
                            denies([WHY], blank_form)))
            form = blank_form.replace("<link>", "<https://github.com/o/r/issues/1>").replace(
                "<the name of the rule, check or issue>", "the rule").replace("<reason>", "only you knew").replace(
                "<added, changed or requested> <what>", "added that question").replace(
                "<That rule, hook, check or issue> will <do what: how it raises the question>", "That rule will ask it").replace(
                "<It works now, or what it still waits for>", "It works now").replace(
                "<the sign I missed>", "the refusal was the sign").replace("<when>", "a call is refused").replace(
                "<the general question>", "what it requires")
            name = f"the filled form settles, and the sentence hook passes it: {form.splitlines()[1]!r}"
            results.append((name, not denies([WHY], form) and not run(
                post(form, event="PreToolUse"), folder, True, hook=SENTENCES)))
        results.append(("the sentence hook denies a form on one line", bool(run(
            post(hook.YES_FORM.replace("\n", " "), event="PreToolUse"), folder, True, hook=SENTENCES))))
        blocked = os.path.join(folder, "file")
        open(blocked, "w", encoding="utf-8").close()
        results.append(("a record that cannot be written still reminds",
                        "Should I have asked myself this?" in run(prompt(WHY), blocked, True)))
        reason = deny_reason([CAI], BARE)
        results.append(("a correction's deny quotes its sentence and asks the thought-of form",
                        "Should I have thought of this myself?" in reason
                        and "cai: always link the thread beside a PR" in reason))
        reason = deny_reason([wake("cai: name the page, e.g. the syllabus, in each link")], BARE)
        results.append(("an e.g. does not cut the quoted sentence",
                        "cai: name the page, e.g. the syllabus, in each link" in reason))
        reason = deny_reason([wake("cai: see https://github.com/o/r/blob/main/x.md for the rule")], BARE)
        results.append(("a URL does not cut the quoted sentence",
                        "cai: see https://github.com/o/r/blob/main/x.md for the rule" in reason))
        reason = deny_reason([wake("cai: link threads. Why did it fail?")], BARE)
        results.append(("a question beside a cai: owes the question's check", "Why did it fail?" in reason
                        and "Should I have asked myself this?" in reason))
        reminded = run(prompt("cai: always link the thread beside a PR"), folder, False)
        results.append(("a terminal cai: gets the thought-of reminder", "Should I have thought of this myself?" in reminded))
        legacy = os.path.join(folder, "legacy.question")
        with open(legacy, "w", encoding="utf-8") as fh:
            fh.write("Why did it fail?")
        results.append(("a record from before #7775 reads as a question",
                        hook.read_owed(legacy) == ("Why did it fail?", "question")))
        results.append(("bad input fails open", run("not json", folder, False) == ""))
        nameless = {**post(BARE, event="PreToolUse"), "session_id": ""}
        results.append(("no session id fails open", run(nameless, folder, True) == ""))
    failed = [name for name, ok in results if not ok]
    for name in failed:
        print(f"FAIL: {name}")
    print(f"{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

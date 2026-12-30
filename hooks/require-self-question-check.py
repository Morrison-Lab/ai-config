#!/usr/bin/env python3
"""UserPromptSubmit reminder and PreToolUse deny: an answer says whether the agent should have asked it.

Ezra, 2026-12-28 (ai-config#7723): "Anytime I ask you a question, your response
should include whether you should have thought of that question yourself, and if
so, how you will ask yourself those kinds of questions in the future." The rule
is shared/workflow/ask-it-yourself-first.md.

On UserPromptSubmit, when the user's own words ask a question, it prints the rule
and the form of the line, and records in a small file for the session that a
check is owed. Outside a project thread it only prints. A wake with no message
from the user, another agent's message and a harness notice hold none of the
user's words, and neither do the earlier messages that a wake repeats as history.
In a project thread the user's words come inside the wake's triggering <message>
tag (principal_wake_bodies reads it), so bare text there is the harness's, and a
tap on a decision card holds the agent's words. A question that the coordinator
passes on is not recorded either: the coordinator owes the user that answer. The
file is the hook's own: a project thread has no transcript, and the record of its
calls starts afresh at each turn, so a question would drop out of it before the
answer.

On PreToolUse it DENIES an `mcp__hearthbot__` post_message, reply or update_message
while a check is owed, unless the post
- holds a complete check: "Should I have asked myself this?", then Yes or No with
  a reason, and after a Yes, in the same paragraph, a link to the rule, check or
  issue that will raise the question next time (no-empty-promises.md). It does
  not count a link at the end of a line such as "Next time ..., I ask ..., in
  [link]" (ai-config#7749), and it can't tell whether another link's sentence says
  what was changed; or
- is marked `update_type: progress`; or
- is marked `update_type: needs_you` and asks the user something back.
Only the complete check settles what is owed, and it does so on PostToolUse, once
the post has gone out, so a post that another hook refuses settles nothing.
It DENIES a complete Yes or Partly, whatever the post's update_type, when its only
links are pull requests that change no rule, skill, hook, check or agent
definition, since such a pull request never asks anyone the question (#7749). It
reads their changed files with `gh api`. When it can't, it asks for a link to the
file or an issue instead, which the agent can always give. Not seen: a link beside
the pull request's that leads nowhere useful, and an /issues/N address that
GitHub forwards to a pull request.

It also DENIES a post, progress posts and edits of a message included, that says
the agent's own attempt was refused or failed ("my first try was turned down")
when nothing in the post introduces a cause (a word such as "because", or a
colon, "with" or "as" right after the failure) and the failure is not under an
"if". Ezra had to ask why three times that day. Only the cause is checked: why it
was not prevented, and what prevents it now, are prose the reviewer reads.

It treats a correction or a `cai:` the same way (ai-config#7775: "anytime you get
an idea or correction from any other source, ask yourself 'why didn't I think of
that already?'"). When the user's words hold no question but match the correction
matcher of remind-encode-user-correction.py, it reminds. When the matched
sentence is also a `cai:` or a complaint an instruction does not make (STRONG),
it records that sentence, and the post owes "Should I have thought of this
myself?" in the same form. The other patterns of that matcher also match
ordinary instructions ("for the second time"), so they only remind. An idea given
as a plain instruction carries no such wording, so the reviewer covers it, as it
covers ideas and corrections from reviewers, CI, hooks, other threads and documents.

A terminal reply is not a tool call, so there only the reminder and the reviewer
apply. Whether the Yes or No is honest is the reviewer's to judge.
ALLOW_NO_SELF_QUESTION_CHECK=1 overrides. Fails open on a missing helper or an
unreadable record, and says so on stderr.
"""
import concurrent.futures
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))

OVERRIDE = "ALLOW_NO_SELF_QUESTION_CHECK"
POST = re.compile(r"^mcp__hearthbot__(?:post_message|reply|update_message)$")
# An edit corrects an earlier message, so it owes no check of its own, though one in it settles what is owed.
EDIT = re.compile(r"^mcp__hearthbot__edit_message$")

# A question with no question mark: its first words must have a question's order.
_SUBJECT = r"(?:you|we|i|it|this|that|these|those|they|there|the|my|your|our)\b"
# "What changed is the config" and "What I want is this file" state something.
_STATEMENT = (r"(?!what\s+(?:" + _SUBJECT + r"|(?:happened|broke|failed|changed|matters|happens|follows)"
              r"\s+(?:is|are|was|were)\b))")
ASKS = re.compile(
    r"^\s*(?:(?:so|and|but|ok|okay|wait|also)\b[\s,]*){0,2}" + _STATEMENT + r"(?:"
    r"why\b(?!\s+not\W*$)|how\s+come\b"
    r"|what\s+(?:happened|broke|failed|changed|else|about)\b"
    r"|who\s+\w+\s+" + _SUBJECT +
    r"|(?:what|where|when|who|how|which)(?:'s|'re|'d)\b"
    r"|(?:what|where|when|who|how|which)(?:\s+\w+){0,2}?\s+(?:is|are|was|were|do|does|did|should|will"
    r"|would|can|could|has|have|am)(?:n't)?\s+" + _SUBJECT +
    r"|(?:is|are|was|were|did|does|has)(?:n't)?\s+(?!(?:fine|good|ok|okay|great|done)\b)\w+\s+\w"
    r"|should(?:n't)?\s+" + _SUBJECT +
    r"|(?:do|have)(?:n't)?\s+(?:you|we|they|i)\b)",
    re.I)
POLITE = re.compile(r"\b(?:do|would)\s+you\s+mind\b|^\s*how\s+about\s+you\b", re.I)
# A request for an answer is a question however politely it is put; "ok?" asks for none.
INFORM = re.compile(r"\btell\s+me\b|\b(?:why|explain)\b(?!\.\w)[^?]*\?", re.I)
OK_TAG = re.compile(r"(?:^|[,;])\s*ok(?:ay)?\s*\?\W*$", re.I)
REMINDER_BLOCK = re.compile(r"<system-reminder\b[^>]*>.*?</system-reminder>", re.S)
# A tap on a decision card: the agent wrote the label and the question. The same
# shape as RX_TAP_BODY in block-merge-without-clean-checker.py.
TAP = re.compile(r'\A\s*Chose ".*?" on the decision card asking ".*"\s*\Z', re.S)
# A line the harness puts before a queued wake, as card_answer.py's QUEUED_TAP allows.
LEAD_IN = re.compile(r"\A\s*A message arrived in the bound thread[^\n]*\n")
HARNESS_TAG = re.compile(r"^\s*<(?:wake|[a-z]+(?:-[a-z]+)+)\b", re.I)

CHECK = re.compile(
    r"\bshould\s+I\s+have\s+(?:asked|thought\s+of)\s+(?:myself\s+)?(?:this|that|it|these|those)"
    r"(?:\s+questions?)?(?:\s+myself)?\s*\?[\s*_]*(?P<verdict>yes|no|partly)\b"
    r"(?P<rest>.*?)(?=\n[ \t]*\n|\Z)",
    re.I | re.S)
CODE = re.compile(r"^ {0,3}(```|~~~).*?^ {0,3}\1[^\n]*$|`[^`\n]*`|^ {0,3}>[^\n]*$"
                  r"|^(?: {4}|\t)[^\n]*$|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.M | re.S)
# A blank of the form left as it was, such as "<reason>"; "<https://...>" is a link.
BLANK = re.compile(r"<(?!https?:)[^<>\n]*>")
LINK = re.compile(r"https?://\S+|\]\([^)\s]+\)")
# A sentence that opens with "I ask", or with a lead such as "Next time a call is
# refused, I ask", and whose link follows "in" or "via" and ends the line: "I ask X,
# in [#1](link)" says neither what the link is nor what it does (#7749).
# "I changed what applies when I ask for X in [it](link)" is no such sentence.
# It counts only when the check holds no other link. The hook cannot tell what
# another link names, so "I will ask the reviewer in [the PR](link)" may stand beside
# a full answer.
BARE_IN_LINK = re.compile(
    r"(?P<sentence>(?:^|(?<=[.?!:])(?=[ \t*_]))[ \t*_-]*(?:(?!I\b)\w[^.?!:\n]*,\s+|(?:next\s+time|from\s+now\s+on|so|now)\s+)?"
    r"\bI(?:\s+will|'ll|\s+should|\s+am\s+going\s+to)?\s+ask\b(?:(?![.?!]\s)[^\n])*?"
    r"[\s(*_](?:in|via)\s+(?:\w+\s+){0,2}[*_]*)(?:\[[^\[\]\n]*\]\([^)\s]+\)|<?https?://\S+)[.;)>*_\s]*$", re.I | re.M)

PULL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", re.I)
# A file that a session, a hook or a CI job acts on; a page of notes or its figure is none.
RAISES = re.compile(
    r"(?:^|/)(?:AGENTS|CLAUDE|GEMINI|AUTHORING|CONTRIBUTING|SKILL)\.md$"
    r"|^(?:shared|skills|memories|hooks|commands|agents|\.github|\.claude|\.cursor)/"
    r"|(?:^|/)(?:check|lint|test)[-_][^/]*\.(?:py|r|sh|js|mjs|ts|lua|jl|ya?ml)$", re.I)
GH_SECONDS = 7  # for all the reads of one post together; hooks.json gives the whole hook 10
PAGE = 100  # GitHub's largest page
MAX_PAGES = 5

OWN_FAILURE = re.compile(
    r"\b(?:(?:my|our)\s+(?:own\s+)?(?:(?:first|second|last|earlier|previous|initial)\s+)?"
    r"(?:thread\s+)?(?:try|attempt|start|call|push|post|launch|request|command)"
    r"|the\s+first\s+(?:thread\s+)?(?:try|attempt|start))"
    r"(?:\s+(?:to|at)\b[^.!?\n]{0,40}?)?\s+"
    r"(?:(?:was|were|got|ha[sd]\s+been)\s+(?:\w+\s+)?(?:refused|rejected|denied|turned\s+down|blocked)|(?:ha[sd]\s+)?failed)\b"
    r"|\bI\s+(?:was|got)\s+(?:refused|denied|turned\s+down)\b",
    re.I)
CAUSE = re.compile(
    r"\b(?:because|since|due\s+to|caused?|causes|reason|unknown|missing|lacked|without"
    r"|why\b(?![^.!?\n]*\?)"  # "that is why", "no idea why yet"; not "Why did it fail?"
    r"|(?:had|did|was|were)(?:\s+not|n't)|forgot|skipped|left\s+out"
    r"|(?:do\s+not|don't)\s+(?:yet\s+)?know|not\s+(?:yet\s+)?(?:known|sure))\b", re.I)

# "failed: <error>", "failed with a 403", "failed (HTTP 403)", "refused as main moved".
CAUSE_NEXT = re.compile(r"\s*(?::|\((?:HTTP\s+)?\d{3}\b|\(?(?:with|by|as|after)\b)", re.I)
# The question that a Yes says the agent will ask, "I will ask what caused it", up to the end of its
# sentence or the start of a reason ("because", "due to", "since", ", as"). Only this fixed opening counts: other words about what is to come may hold the cause.
TO_ASK = re.compile(r"(?:\bnext\s+time\b|\bI(?:\s+will|'ll|\s+should|\s+am\s+going\s+to)?\s+ask\b)(?:(?![.?!]\s|\b(?:because|due\s+to|since)\b|,\s+as\b)[^\n])*", re.I)
HYPOTHETICAL = re.compile(r"\b(?:if|whether|unless)\b[^.!?\n]*\Z", re.I)

# One sentence to a line, as no-packed-sentences-in-chat.py requires of a post.
NO_FORM = "Should I have asked myself this?\nNo: <reason>."
YES_FORM = ("Should I have asked myself this?\nYes: <the sign I missed>.\nI will ask <the general question> <when>.\n"
            "I <added, changed or requested> <what> in [<the name of the rule, check or issue>](<link>).\n"
            "<That rule, hook, check or issue> will <do what: how it raises the question>.\n<It works now, or what it still waits for>.")
FORM = f"{NO_FORM}\n\nor, with Partly in place of Yes where it fits,\n\n{YES_FORM}"
# A correction or an idea is not a question, so its check names thinking of it.
THOUGHT_FORM = FORM.replace("Should I have asked myself this?", "Should I have thought of this myself?")
# The texts live in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGES = os.path.join(HERE, "messages", "require-self-question-check-{name}.md")
FALLBACK = "In the reply that answers the user's question, say:\n\n{form}\n\nWhen you report a failure, say what caused it."


def message(name, **fields):
    """The text of one message file, or the fallback when it cannot be read, with its fields filled in."""
    try:
        with open(MESSAGES.replace("{name}", name), encoding="utf-8") as fh:
            text = fh.read().strip()
    except OSError as exc:
        print(f"require-self-question-check: {exc}; using the short text", file=sys.stderr)
        text = FALLBACK
    for field, value in {"form": FORM, "override": OVERRIDE, **fields}.items():
        text = text.replace("{" + field + "}", value)
    return text


def asked(text, polite_request):
    """The first sentence of the user's words that asks something, or None."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text.replace(chr(0x2019), "'")):
        polite = POLITE.search(sentence) or (polite_request.search(sentence) and not ASKS.match(sentence))
        if (polite and not INFORM.search(sentence)) or OK_TAG.search(sentence):
            continue
        if polite:
            return sentence.strip()
        if re.search(r"\?[\s\"')*_]*$", sentence) or ASKS.match(sentence):
            return sentence.strip()
    return None


def told_in_check(check):
    """The words of a check that tell what happened: the sign that a Yes or Partly names.

    A No says why the user had to ask, and "next time" or "I will ask" opens a
    question for later, so neither reports a failure or gives its cause.
    A reason after them, as in "because ...", does give one.
    """
    if check.group("verdict").lower() == "no":
        return " "
    return re.sub(r"\bwhy\b", " ", TO_ASK.sub(" ", check.group(0)), flags=re.I)


def causeless_failure(text, prose):
    """The words that report the agent's own failure in a post that gives no cause, or None.

    A failure counts only in the agent's own prose, while a cause may also stand
    in quotes or code, as in "failed (`HTTP 403`)".
    """
    said = re.sub(r"[`\"\u201c\u201d]", "", text.replace(chr(0x2019), "'"))
    said = CHECK.sub(told_in_check, said)
    if CAUSE.search(said):
        return None
    prose = CHECK.sub(told_in_check, prose.replace(chr(0x2019), "'"))
    explained = {match.group(0) for match in OWN_FAILURE.finditer(said) if CAUSE_NEXT.match(said, match.end())}
    for match in OWN_FAILURE.finditer(prose):
        if match.group(0) not in explained and not HYPOTHETICAL.search(prose[:match.start()]):
            return match.group(0)
    return None


def users_words(prompt, typed_text):
    """What the user typed in this prompt; "" when it holds only agents' or harness text."""
    from push_delete_approval import principal_wake_bodies
    from transcript_meta import is_project_session, strip_injected_text
    if is_project_session():
        bodies = map(html.unescape, principal_wake_bodies(LEAD_IN.sub("", REMINDER_BLOCK.sub("", prompt))))
        return typed_text("\n".join(body for body in bodies if not TAP.match(body)))
    rest = strip_injected_text(prompt)
    return "" if HARNESS_TAG.match(rest) else typed_text(rest)


def find_check(text):
    """The post's check, or None; one that starts in code or in quotes is an example."""
    examples = [match.span() for match in CODE.finditer(text)]
    match = CHECK.search(text)
    while match and any(start <= match.start() < end for start, end in examples):
        match = CHECK.search(text, match.start() + 1)
    return match


def check_problem(text):
    """What is missing from a post's check, or None when it is complete."""
    match = find_check(text)
    if not match:
        return "it does not say whether you should have asked yourself the question"
    rest = BLANK.sub("", match.group("rest"))
    if not re.search(r"\w", LINK.sub(" ", rest)):
        return "its check gives no reason after the Yes or No"
    if match.group("verdict").lower() != "no" and not LINK.search(CODE.sub(" ", rest)):
        return ("its check says Yes or Partly but, in that paragraph, links nothing that will raise the question next "
                "time; change the rule or check, or file the issue, and link it")
    if match.group("verdict").lower() != "no" and not LINK.search(
            BARE_IN_LINK.sub(r"\g<sentence>", CODE.sub(" ", rest).replace(chr(0x2019), "'"))):
        return ("its check links something only at the end of \"I ask ..., in [link]\" or \"via [link]\", which does not say what you changed; say in full sentences "
                "what you changed, how it will act, and whether it works yet")
    return None


def is_rule_repo(repo):
    """Whether nearly every file of this repository is a rule or a check, so its pull requests need no reading."""
    from notes_repos import GUIDES, OLD_NAMES
    owner, name = repo.split("/")
    return owner == "morrison-lab" and (name in ("ai-config", "gha") or OLD_NAMES.get(name, name) in GUIDES)


def raises_question(pull, deadline):
    """Whether pull request (repo, number) changes a file that can raise a question later.

    Raises when the files can't be read by `deadline`, a time.monotonic() value.
    """
    repo, number = pull
    if is_rule_repo(repo):
        return True
    for page in range(1, MAX_PAGES + 1):
        # Files, not pipes: on Windows a timed-out run waits for every child that still holds a pipe.
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            done = subprocess.run(["gh", "api", f"repos/{repo}/pulls/{number}/files?per_page={PAGE}&page={page}"],
                                  stdout=out, stderr=err, timeout=max(deadline - time.monotonic(), 0.01))
            out.seek(0)
            err.seek(0)
            if done.returncode != 0:
                raise RuntimeError(err.read().decode("utf-8", "replace").strip()[:200])
            files = json.loads(out.read().decode("utf-8", "replace"))
        if any(RAISES.search(changed["filename"]) for changed in files):
            return True
        if len(files) < PAGE:
            return False
    raise RuntimeError(f"{repo}#{number} changes {MAX_PAGES * PAGE} files or more, too many to read here")


def pull_problem(text):
    """What is wrong with a complete Yes whose links are all pull requests, or None."""
    match = find_check(text)
    if match.group("verdict").lower() == "no":
        return None
    links = LINK.findall(CODE.sub(" ", match.group("rest")))
    pulls = [PULL.search(link) for link in links]
    if not all(pulls):
        return None
    pulls = sorted({(pull.group(1).lower(), pull.group(2)) for pull in pulls})
    link_instead = "link the rule, skill, hook or check that will ask the question, or an issue that asks for one"
    unread = False
    deadline = time.monotonic() + GH_SECONDS
    with concurrent.futures.ThreadPoolExecutor() as pool:
        for answer in [pool.submit(raises_question, pull, deadline) for pull in pulls]:
            try:
                if answer.result():
                    return None
            except Exception as exc:
                print(f"require-self-question-check: {type(exc).__name__}: {exc}", file=sys.stderr)
                unread = True
    if unread:
        return f"its check links only a pull request whose changed files could not be read; {link_instead}"
    return ("its check links only a pull request that changes no rule, skill, hook, check or agent definition, "
            f"so nothing there will ask the question; {link_instead}")


def owed_path(payload):
    """The file that says which question still needs its check, or "" with no session id."""
    from call_ledger import ledger_path
    path = ledger_path(payload)
    return path[:-len(".jsonl")] + ".question" if path else ""


def deny(reason):
    """The PreToolUse output that refuses the post."""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": "[hook: require-self-question-check] " + reason}})


# The correction matcher was built for a reminder, and some of its patterns match
# ordinary instructions ("for the second time", "you did that ... again"). Only
# these, which an instruction does not use, make the post owe a check; the rest
# only remind.
STRONG = re.compile(
    r"^\s*cai\s*:|\btold\s+you\b|\brepeat(?:ing|ed)?\s+myself\b|\bremind(?:ing)?\s+you\b"
    r"|\byou\s+keep\s+(?:forgetting|ignoring|missing)\b|\byou\b[^.?!\n]{0,40}\bsame\s+mistakes?\b"
    r"|\bnot\s+what\s+I\s+(?:asked|meant|said)\b|\byou\s+(?:misread|misunderstood|misinterpreted)\b",
    re.I | re.M)
# A sentence ends at a mark followed by space, so a URL does not cut it (asked() splits
# the same way), and not after "e.g." or "i.e." (asked() still splits there).
SENTENCE_END = re.compile(r"(?<!\be\.g\.)(?<!\bi\.e\.)(?<=[.!?])\s+|\n", re.I)


def correction_said(words, found):
    """The sentence or line of the user's words that holds this match, up to 200 characters."""
    start = max((end.end() for end in SENTENCE_END.finditer(words, 0, found.start())), default=0)
    after = SENTENCE_END.search(words, found.end())
    return " ".join(words[start:after.start() if after else len(words)].split())[:200]


def correction_in(words, matcher):
    """The sentence of a correction in the user's words, and whether the post owes its check, or None.

    The strong patterns are searched over the whole text first, so a weak match on
    an earlier line does not hide a later `cai:`. A strong match other than `cai:`
    counts only when the reminder's matcher fires in the same sentence, so a bare
    "told you" in an ordinary sentence ("I was told you need it") is no correction,
    even beside a weak match elsewhere.
    """
    if not matcher.search(words):
        return None
    for strong in STRONG.finditer(words):
        said = correction_said(words, strong)
        if strong.group(0).lower().lstrip().startswith("cai") or matcher.search(said):
            return said, True
    return correction_said(words, matcher.search(words)), False


def on_prompt(payload, status, correction):
    """Record a question and return the reminder, or None."""
    words = users_words(str(payload.get("prompt") or ""), correction.typed_text)
    question = asked(words, status.REQUEST)
    kind, owes = "question", True
    if not question:
        found = correction_in(words, correction.MATCHER)
        if not found:
            return None
        (question, owes), kind = found, "correction"
    from transcript_meta import is_project_session
    path = owed_path(payload) if is_project_session() and owes else ""
    if path:
        from call_ledger import private_opener
        try:
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            with open(path, "w", encoding="utf-8", opener=private_opener) as fh:
                json.dump({"kind": kind, "text": question[:200]}, fh)
        except OSError as exc:
            print(f"require-self-question-check: {exc}; only reminding", file=sys.stderr)
    if kind == "correction":
        return message("remind-correction", form=THOUGHT_FORM, said=question)
    return message("remind")


def read_owed(path):
    """What the user said that is owed a check, and whether it was a question or a correction.

    A record written before ai-config#7775 holds the question's text alone.
    """
    with open(path, encoding="utf-8") as fh:
        raw = fh.read()
    try:
        owed = json.loads(raw)
    except ValueError:
        return raw, "question"
    if not isinstance(owed, dict):
        return raw, "question"
    return str(owed.get("text") or ""), str(owed.get("kind") or "question")


def on_post(payload, correction):
    """The denial of this post, or None."""
    given = payload.get("tool_input") or {}
    text = str(given.get("text") or "")
    prose = correction.typed_text(text)
    failure = causeless_failure(text, prose)
    if failure:
        return deny(message("no-cause", failure=failure))
    path = owed_path(payload)
    if not path or not os.path.exists(path):
        return None
    problem = check_problem(text)
    kind = given.get("update_type")
    if problem is None:
        problem = pull_problem(text)
        if problem is None:
            return None
    elif EDIT.match(payload["tool_name"]):
        return None
    elif kind == "progress" or (kind == "needs_you" and re.search(r"\?(?=[\s*_)]|$)", CHECK.sub(" ", prose))):
        return None
    said, owed = read_owed(path)
    if owed == "correction":
        return deny(message("deny-correction", said=said, problem=problem, form=THOUGHT_FORM))
    return deny(message("deny", question=said, problem=problem))


def after_post(payload):
    """Settle what is owed once a post with a complete check has gone out."""
    path = owed_path(payload)
    if path and os.path.exists(path) and check_problem(str((payload.get("tool_input") or {}).get("text") or "")) is None:
        os.remove(path)


def main():
    """Run the hook on the event given on stdin."""
    if os.environ.get(OVERRIDE):
        return 0
    try:
        payload = json.load(sys.stdin)
        from sibling import load_sibling
        correction = load_sibling(__file__, "remind-encode-user-correction.py", required=True)
        out = None
        if payload.get("hook_event_name") == "UserPromptSubmit":
            status = load_sibling(__file__, "no-status-line-answer-to-question.py", required=True)
            out = on_prompt(payload, status, correction)
        elif any(rx.match(str(payload.get("tool_name") or "")) for rx in (POST, EDIT)):
            if payload.get("hook_event_name") == "PostToolUse":
                after_post(payload)
            else:
                out = on_post(payload, correction)
    except Exception as exc:
        print(f"require-self-question-check: {type(exc).__name__}: {exc}; not checked", file=sys.stderr)
        return 0
    if out:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

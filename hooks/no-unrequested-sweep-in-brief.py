#!/usr/bin/env python3
"""PreToolUse deny: a brief widens the user's ask into a sweep they never asked for.

Ezra, 2026-11-20 23:56 PST: he said "do that" to "move the ids equation-label
check into gha", and the coordinator's brief to the new thread also told it to
label every unlabeled equation in all the notes repos and roll the check out
everywhere. His reply: "did I say to sweep?". The PR-side guards
(no-unrequested-sweep-pr.py, warn-sweep-pr-without-ask.py) fire only once PRs
are being opened, after the widened brief has already handed a thread the work;
this guard fires on the brief itself.

DENIES a brief (an Agent/Task launch, SendMessage, thread start, thread or
coordinator message, remote-control instructions, a scheduled send) holding a
widening in a clause (split at , ; :) that is not a question, holds no offer
("offer", "follow-up", "ask the user", "file an issue"), does not recount
past work (a word such as "summarize" or "incident" with every edit verb in
the past tense; never for "sweep"), and has no negation before the phrase,
which must not sit inside a path or file name ("claude/sweep-fix",
"repo-wide-settings.md"; "notes/repos" and "full-sweep" still count).
Both exemptions err toward denying: a plural noun such as "changes" counts as
a present-tense edit verb, and a one-slash path such as "docs/sweep" counts
as the phrase. Widening either one let real orders through (ai-config#6355,
fourth review round), so a wrongly denied brief is reworded instead:
  - "sweep" (kind "sweep");
  - "all|every|each ... repo(s)", "everywhere", "existing content|pages|
    chapters|notes|equations|figures", "across the notes|repos|sites",
    "throughout the notes|repos|sites" or "repo-wide" in a clause with a
    content-edit verb and no PR, CI, merge, hook or branch word (kind
    "scope"; the last three came from the 2026-12-02 \\mid sweep, "did i say
    to sweep mid"; a count such as "every bare" or "each instance" is not
    breadth, since a one-file brief says it too);
  - three or more notes repos named in one sentence with an edit verb and no
    offer, negation or infra word (kind "scope");
  - "all|every|each|other|remaining|rest of ... instance|occurrence|mention|
    use|name|page|chapter" in an order that opens with a content-edit verb
    ("link every name", "... and fix every use") and not in "a check that ..."
    (kind "instances"), but only when the user's latest message holds a
    pattern word ("generally", "whenever", "similarly", "going forward",
    "from now on", "always"). Ezra asked "and name-drops generally?" and two PRs
    linked names on every lds page; he then banned "even single-page sweeps"
    (2026-12-03, ai-config#6477). Without a pattern word the same phrase
    passes, since a one-file order he gave reads the same way.
unless the user's own words since their latest message ask for that kind: a
"sweep" clause or a typed gia/gii/gip/gmd/ardia grants both kinds, an
all-repos/everywhere clause or three named repos grants "scope", and either of
those, or an every-instance clause that is not a question, grants "instances". Read with
user_bodies() from remind-plain-english-merge-word.py, so a coordinator <note>
never counts; a verified decision-card tap mentioning a sweep or all repos
grants both. No agent-side bypass: brief the asked step and offer the rest.
Fails open on a missing transcript, a missing helper or parse trouble.

WARNS instead in a claude.ai project thread, which keeps no transcript
(ai-config#7768). Why not deny: the record of the thread's calls that stands in
for one (scripts/lib/call_ledger.py) can miss a message that arrived while a
turn was running, so the user's ask may be absent from it. The session can also
write that record, so it must not decide what is allowed; here it only leaves
out a needless warning.
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
import card_answer  # noqa: E402
from call_ledger import evidence_path  # noqa: E402
from instance_breadth import EVERY_INSTANCE  # noqa: E402
from notes_repos import NOTES_REPOS  # noqa: E402
from transcript_meta import transcript_readable  # noqa: E402

BRIEF_TOOLS = re.compile(
    r"^(?:Agent|Task|SendMessage|mcp__hearthbot__start_thread|mcp__hearthbot__message_thread"
    r"|mcp__hearthbot__message_coordinator|mcp__hearthbot__start_remote_control"
    r"|mcp__claude-code-remote__send_message|mcp__claude-code-remote__send_later"
    r"|mcp__claude-code-remote__create_session|mcp__Claude_Code_Remote__create_session)$")
BROAD = re.compile(r"\bsweep(?:s|ing)?\b", re.I)
SCOPE = re.compile(
    r"\b(?:all|every|each)\b[^.;:?!\n]{0,80}?\b(?:repos?|repositories)\b|\beverywhere\b"
    r"|\bexisting\s(?:content|pages|chapters|notes|equations|figures)\b"
    # The 2026-12-02 \mid sweep's breadth: "across the notes". A count alone
    # ("every bare", "each instance") is not breadth: a one-file brief says it too.
    r"|\bacross\s+(?:the\s+|all\s+)?(?:notes|repos?|repositories|sites)\b"
    r"|\bthroughout\s+the\s+(?:notes|repos?|sites)\b|\brepo-?wide\b", re.I)
NOTES_REPO = re.compile(rf"\b(?:{'|'.join(sorted(NOTES_REPOS))})\b", re.I)
EDIT_BASES = (
    "label|relabel|fix|convert|update|rewrite|apply|backfill|migrate|rename|replace"
    "|roll|bring|edit|change|add|enable|install|wire|clean|sweep")
EDIT_VERB = re.compile(r"\b(?:" + EDIT_BASES + r")\w*\b", re.I)
# A question or a standing rule about a pattern: it names a kind of thing, not a pass over it.
PATTERN_ASK = re.compile(
    r"\b(?:generally|in\s+general|whenever|similarly|going\s+forward|from\s+now\s+on|always)\b", re.I)
# One order in a clause: it opens with a bare edit verb, after a lead such as "please" or "you should".
ORDER = re.compile(
    r"\s*(?:[-*]\s+)?(?:(?:please|also|now|then|next|first|just|you|we|should|must|to|and)\s+)*"
    r"(?:" + EDIT_BASES + r"|link)\b(?!-)", re.I)
# Where a second order starts: "... and fix every use".
NEXT_ORDER = re.compile(r"\b(?:and|then)\s+(?=(?:" + EDIT_BASES + r"|link)\b)", re.I)
# Naming a check before the phrase makes the phrase what the check reads: "add a check that flags every use".
CHECK_READS = re.compile(
    r"\b(?:check|checker|hook|linter|test|gate|warning)s?\b|\brules?\s+(?:that|which)\b", re.I)
# A standing rule, as opposed to an order: "whenever you name a person, link every mention".
STANDING = re.compile(r"\b(?:whenever|going\s+forward|from\s+now\s+on|always)\b", re.I)
# A clause about PRs, CI or hooks is driving infrastructure, not editing content.
INFRA = re.compile(r"\bPRs?\b|\bCI\b|\bpull\s+requests?\b|\bmerg\w*|\bhooks?\b|\bbranch(?:es)?\b", re.I)
NEGATED = re.compile(r"\b(?:don'?t|do\s+not|never|no|not|stop|without|isn'?t|must\s+not)\b(?!-)", re.I)
# A clause that recounts past work ("summarize how a thread replaced ...") describes
# it rather than ordering it; see recounts().
DESCRIBE = re.compile(r"\b(?:incident|what\s+happened|summari[sz]\w*|describ\w*|recount\w*)\b", re.I)
# A token that is a path or file name: "claude/sweep-fix", "repo-wide-settings.md",
# "skills/repo-wide/SKILL.md". "notes/repos" and "full-sweep" are not.
PATH_TOKEN = re.compile(r"\.\w|_|/.*/|/.*-|-.*/")
# A slashed list of these words is a scope, not a path: "notes/repos/sites" (ai-config#6358).
SCOPE_WORD = r"(?:notes|repos?|repositories|sites?|pages?|chapters?|slides?|figures?|equations?)"
SCOPE_LIST = re.compile(r"(?<![\w/.-])" + SCOPE_WORD + r"(?:/" + SCOPE_WORD + r")+(?![\w/-]|\.\w)", re.I)
# A file extension: lowercase, or one of R's capitalized ones. "done.Then" holds none.
EXTENSION = r"(?:[a-z]{1,8}|R|Rd|Rmd|Rnw|Rproj|RData|MD)\b"
# What follows a repo name that only begins a file name, as in "lds/chapters/foo.qmd".
# "lds/mds/pds", "Morrison-Lab/lds" and "lds/chapters" still name the repo.
FILE_TAIL = re.compile(r"[\w/-]*\." + EXTENSION)
OFFER = re.compile(
    r"\b(?:offer|follow[- ]?up|suggest|propose|ask\s+(?:the\s+user|ezra|him|them)|file\s+an?\s+issue)\w*",
    re.I)
# A typed backlog-run skill asks for many PRs across repos by design (as in no-unrequested-sweep-pr.py).
BACKLOG_SKILL = re.compile(r"(?:^|\s)/?(?:gia|gii|gip|gmd|giardia|ardia|ardiaei)\b", re.I)
REVIEWERS = {"adversarial-reviewer", "ai-config:adversarial-reviewer"}
# A period inside a file name ("defect-sweep.yml") does not end a sentence. Cut there, the
# clause would hold "defect-sweep" with no sign that it is a file (ai-config#6250).
SENTENCE = re.compile(r"(?:[^.!?\n]|(?<=[\w-])\.(?=" + EXTENSION + r"))+[.!?]*")
CLAUSE = re.compile(r"[,;:]")
CARD_BROAD = re.compile(r"\bsweep|\ball\s+(?:the\s+)?(?:notes\s+)?repos|\beverywhere\b", re.I)

REASON = (
    "[hook: no-unrequested-sweep-in-brief] This brief widens the user's ask: it says \"{hit}\", "
    "and nothing the user wrote since their latest message asks for a sweep or that breadth. "
    "Ezra, 2026-11-20: \"did I say to sweep?\", after a brief turned \"do that\" (move one check "
    "into gha) into labeling every equation in all the notes repos. Brief only the step the user "
    "asked for, and put the wider work in the brief as something to offer the user as a follow-up. "
    "Rewording the same sweep to dodge this check is the same failure. See "
    "shared/workflow/no-sweeps-by-default.md."
)

BLIND = (
    "[hook: no-unrequested-sweep-in-brief] This brief says \"{hit}\", and this project thread has no "
    "transcript or record in which to look for the user's ask. Brief that breadth only if the "
    "user's own message asked for it; otherwise brief the asked step and offer the rest. See "
    "shared/workflow/no-sweeps-by-default.md."
)
UNRECORDED = (
    " This is a warning because a project thread keeps no transcript, and its record can miss a "
    "message that came while you were working: go on only if the user's own message asked for it."
)


def load_helpers():
    path = Path(__file__).resolve().parent / "remind-plain-english-merge-word.py"
    spec = importlib.util.spec_from_file_location("_nusib_merge_word", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.user_bodies, module.typed


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def token_at(text, start, end):
    """The whitespace-delimited token around text[start:end], trailing punctuation dropped."""
    left = text.rfind(" ", 0, start) + 1
    right = text.find(" ", end)
    token = text[left:] if right < 0 else text[left:right]
    return token.rstrip(".,;:!?)\"'`")


def outside_paths(text, pattern):
    """The first match of `pattern` that is not inside a path or file name, or None."""
    for match in pattern.finditer(text):
        token = SCOPE_LIST.sub("", token_at(text, match.start(), match.end()))
        if not PATH_TOKEN.search(token):
            return match
    return None


def live(clause, pattern):
    """The first match of `pattern` outside a path or file name, or None when it is negated."""
    match = outside_paths(clause, pattern)
    if match and outside_paths(clause[:match.start()], NEGATED):
        return None
    return match


def recounts(text):
    """True when *text* describes past work: a describing word, and every edit verb past tense.

    "Summarize how a thread replaced the macro across the notes" recounts;
    "Replace the macro across the notes and summarize what you changed" orders.
    """
    verbs = [m.group(0) for m in EDIT_VERB.finditer(text)]
    return bool(DESCRIBE.search(text)) and all(v.lower().endswith("ed") for v in verbs)


def named_repos(sentence):
    """Three or more notes repos named in one sentence, or None; a file in a repo is not the repo."""
    names = {m.group(0).lower() for m in NOTES_REPO.finditer(sentence)
             if not FILE_TAIL.match(sentence, m.end())}
    return ", ".join(sorted(names)) if len(names) >= 3 else None


def widening(text):
    """(kind, phrase) for the first widening in a brief, or None; kind is "sweep" or "scope"."""
    for sentence in SENTENCE.findall(text):
        if sentence.rstrip().endswith("?"):
            continue
        for clause in CLAUSE.split(sentence):
            if OFFER.search(clause):
                continue
            hit = live(clause, BROAD)
            if hit:
                return "sweep", hit.group(0)
            if recounts(clause):
                continue
            hit = live(clause, SCOPE)
            if hit and EDIT_VERB.search(clause) and not INFRA.search(clause):
                return "scope", hit.group(0)
        names = named_repos(sentence)
        if names and EDIT_VERB.search(sentence) and not (
                OFFER.search(sentence) or recounts(sentence)
                or outside_paths(sentence, NEGATED) or INFRA.search(sentence)):
            return "scope", names
    return None


def orders_every_instance(clause):
    """The phrase in one clause that orders an edit of every instance, or None.

    Only an order that opens with its verb counts ("link every name", "... and
    fix every use"). Other wordings are left to the reviewer: matching a verb
    anywhere took a new exemption for each noun and participle it met.
    """
    if OFFER.search(clause) or not live(clause, EVERY_INSTANCE):
        return None
    for part in NEXT_ORDER.split(clause):
        hit = outside_paths(part, EVERY_INSTANCE)
        if hit and ORDER.match(part) and not CHECK_READS.search(part[:hit.start()]):
            return hit.group(0)
    return None


def every_instance(text):
    """The first phrase in a brief that orders an edit of every instance, or None."""
    for sentence in SENTENCE.findall(text):
        if sentence.rstrip().endswith("?"):
            continue
        for clause in CLAUSE.split(sentence):
            phrase = orders_every_instance(clause)
            if phrase:
                return phrase
    return None


def asks_every_instance(clause):
    """Whether the user's clause asks for an edit of every instance, in any word order."""
    hit = live(clause, EVERY_INSTANCE)
    return bool(hit and (EDIT_VERB.search(clause) or re.search(r"\blink\b", clause, re.I))
                and not CHECK_READS.search(clause[:hit.start()]))


def user_grants(text, typed):
    """The kinds of breadth the user's words ask for: a subset of {"sweep", "scope", "instances"}."""
    text = typed(text)
    if BACKLOG_SKILL.search(text):
        return {"sweep", "scope", "instances"}
    kinds = set()
    for sentence in SENTENCE.findall(text):
        if sentence.rstrip().endswith("?"):
            continue
        if named_repos(sentence) and not outside_paths(sentence, NEGATED):
            kinds.update({"scope", "instances"})
        for clause in CLAUSE.split(sentence):
            if live(clause, BROAD):
                kinds.update({"sweep", "scope", "instances"})
            elif live(clause, SCOPE):
                kinds.update({"scope", "instances"})
            elif asks_every_instance(clause) and not STANDING.search(sentence):
                kinds.add("instances")
    return kinds


def prompt_text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return None
    return "\n".join(b.get("text", "") for b in content
                     if isinstance(b, dict) and b.get("type") == "text")


def granted(transcript_path, user_bodies, typed):
    """The kinds of breadth the user's latest message asks for, plus "pattern" if it holds a pattern word."""
    cards_pending, cards, grant, seen = {}, {}, set(), set()
    with open(transcript_path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict) or rec.get("isSidechain"):
                continue
            card_answer.track_cards(rec, cards_pending, cards)
            queued = card_answer.queued_human_prompt(rec)  # sent while a turn was running
            if (rec.get("type") != "user" and not queued) or rec.get("isMeta") or rec.get("isCompactSummary"):
                continue
            msg = rec.get("message")
            text = queued or prompt_text(msg.get("content") if isinstance(msg, dict) else None)
            if not text:
                continue
            taps = card_answer.answers_in_record(rec, cards)
            relayed = "<coordinator-relay" in text
            bodies = [b for b in user_bodies(text) if b.strip() and not (relayed and b.strip() in seen)]
            if not bodies and not taps:
                continue
            seen.update(b.strip() for b in bodies)
            grant = set().union(*(user_grants(b, typed) for b in bodies))
            if any(PATTERN_ASK.search(typed(b)) for b in bodies):
                grant.add("pattern")
            if any(CARD_BROAD.search(t) for t in taps):
                grant |= {"sweep", "scope", "instances"}
    return grant


def decide(payload):
    """(reason, whether to deny) for a brief that widens the ask, else None."""
    if not BRIEF_TOOLS.match(payload.get("tool_name") or ""):
        return None
    tool_input = payload.get("tool_input")
    # A read-only reviewer edits nothing, so its brief cannot order a sweep (ai-config#6842).
    if isinstance(tool_input, dict) and tool_input.get("subagent_type") in REVIEWERS:
        return None
    text = "\n".join(strings(tool_input))
    hit, instance = widening(text), every_instance(text)
    if not hit and not instance:
        return None
    transcript = payload.get("transcript_path") or payload.get("transcriptPath")
    path = evidence_path({**payload, "transcript_path": transcript})
    if path is None:
        # An every-instance phrase matters only after a pattern word, which nothing here can show.
        return (BLIND.format(hit=hit[1]), False) if hit else None
    if not os.path.isfile(path):
        return None
    grant = granted(path, *load_helpers())
    if hit and hit[0] not in grant:
        phrase = hit[1]
    elif instance and "pattern" in grant and "instances" not in grant:
        phrase = instance
    else:
        return None
    reason = REASON.format(hit=phrase)
    if transcript_readable(transcript):
        return reason, True
    return reason + UNRECORDED, False


def main():
    try:
        payload = json.load(sys.stdin)
        found = decide(payload) if isinstance(payload, dict) else None
    except Exception:
        return 0
    if found:
        reason, deny = found
        answer = ({"permissionDecision": "deny", "permissionDecisionReason": reason} if deny
                  else {"additionalContext": reason})
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **answer}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

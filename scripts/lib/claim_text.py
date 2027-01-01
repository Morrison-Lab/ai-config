"""Read a forge comment for a claim on an issue or pull request.

The text half of the deconflict deny hook (ai-config#6386), which lands in
a follow-up PR as `hooks/no-claim-over-other-dev.py`. It decides:

- whether the agent's own comment claims the item: `claim-pr`'s working-on
  clause plus a hold-off request;
- whether another developer's comment does: a first-person "I'll take
  this", or another agent's claim that names its session;
- whether a comment opens as a claim, with or without a hold-off request;
- whether a later comment releases a claim.

The comments above each pattern state its rules; the cases are in
`scripts/test_claim_text.py`.
"""
from __future__ import annotations

import re

# A person's own claim, first person. Other people's comments are read with
# this, not the agent cues, so "Is anyone working on this?" is no claim.
# The verb must take the item as its object, so "I'll take a look" is no claim.
# The object must end the clause or take a listed continuation, so "I'll take
# this offline", "taking this into account" and "I'll handle this in review"
# are not claims. "I'm on it" and "Assigning myself" stand alone. An offer
# ("I can take it") or "I'll fix it" (often a typo, not the item) is not one.
_ME = (r"\b(?:I['\u2019]?ll|I will|I['\u2019]?m|I am)\s+"
       r"(?:(?:still|now|actively|again)\s+)?(?:going to\s+)?")
_OBJ_END = (r"(?:\s+(?:one|issue|pr|task|on|over))?"
            r"(?=\s*[.!]*\s*$|\s+(?:now|today|tomorrow|next|this week"
            r"|for now)\b)")
PERSON_CLAIM = re.compile(
    _ME + r"(?:take|taking|work on|working on|grab|grabbing|handle|handling"
    r"|pick(?:ing)? up|own|owning|take care of|taking care of)"
    r"\s+(?:this|it)" + _OBJ_END
    + r"|" + _ME + r"pick(?:ing)? (?:this|it) up" + _OBJ_END
    + r"|\bI['\u2019]?m on it(?=\s*[.!]*\s*$)"
    r"|^\s*(?:I['\u2019]?ve |I have |I )?assign(?:ed|ing)? myself"
    r"(?:\s+(?:to (?:this|it)|now))?(?=\s*[.!]*\s*$)"
    r"|^\s*(?:please |can you |could you )?assign (?:this|it) to me"
    r"(?=\s*[.!]*\s*$)",
    re.I)
# The agent's own claim, `claim-pr`'s invariant: a working-on clause and a
# hold-off request. "I'll hold off until you finish" and "Taking this to the
# user" are coordination, not claims; neither is "working on this review".
# ardi posts "Driving this PR to clean", so a "to clean" tail is allowed.
# The subject is judged on the whole sentence, before any clause split, so an
# appositive ("Alice, the author, is working on this") keeps its subject. It
# must be absent ("Working on this"), "I", or this agent ("Claude Code CLI
# (local session) is"); "Thanks for working on this", "Alice is working on
# this" and "Copilot is working on this" are coordination.
OWN_VERB = re.compile(
    r"\b(?:working on|driving|taking|grabbing|claiming)\s+(?:this|it)"
    r"(?:\s+(?:pr|issue)\s+to clean)?"
    r"(?:\s+(?:one|issue|pr|task|on|over))?", re.I)
# Case-sensitive outside the (?i:) groups, so a name word must be capitalized:
# "Claude Code confirms Alice is" has a lowercase verb and is a relay.
_ADVERB = r"(?:\s+(?i:still|now|again))?"
_LABEL = r" \([^)]*\)"
_SELF = (r"(?i:I['\u2019]?m|I am)|Claude(?: [A-Z0-9][\w.-]*)*(?:"
         + _LABEL + r")?\s+is")
OWN_SUBJECT = re.compile(r"^(?:(?:" + _SELF + r")" + _ADVERB + r")?$")
# Another developer's agent may be any tool, but then the session label is
# required, so "Alice is working on this" stays a relay.
AGENT_SUBJECT = re.compile(
    r"^(?:(?:" + _SELF + r"|[A-Z][\w.-]*(?: [A-Z0-9][\w.-]*)*" + _LABEL
    + r"\s+is)" + _ADVERB + r")?$")
# No agent's name is longer. Without a limit, a text that repeats a claim took quadratic time.
MAX_SUBJECT = 200
OWN_VERB_END = re.compile(
    r"^(?:\s*[.!]*\s*$|\s*[,;:()\u2013\u2014]|\s+-{1,3}\s"
    r"|\s+(?:now|today|tomorrow|next|this week|for now)\b)", re.I)
OWN_HOLD_OFF = re.compile(r"\bplease (?:hold|back|paws) off\b", re.I)
# The retired forms, which stand alone: "paws off until I'm done".
OWN_DONE = re.compile(
    r"\b(?:back|paws) off until (?:I['\u2019]?m |I am )done\b", re.I)
AGENT_MARKER = re.compile(r"\(AI agent\)", re.I)
# A negation cancels a claim only inside the same clause, before the claim.
NEGATION = re.compile(r"\bnot\b|n['\u2019]t\b|\bno longer\b|\banymore\b",
                      re.I)
# A dot between two word characters ("Opus 5.5", "claude.ai") ends nothing.
SENTENCE = re.compile(r"(?:[^.!?\n]|(?<=\w)\.(?=\w))+[.!?]?")
SPACES = re.compile(r"[^\S\n]+")
SPACE_AFTER_DOT = re.compile(r"(?<=[a-z])\.(?=[A-Z])")
CLAUSE_SPLIT = re.compile(r"[,;:()]|\s-{2,3}\s|\s-\s|\s*[\u2013\u2014]\s*")
# A conditional sentence ("If nobody else does, I'll take this") is an offer.
CONDITIONAL = re.compile(r"^(?:if|once(?!\s+(?:again|more))|when|unless)\b",
                         re.I)
# How agent sessions open a claim in practice: "Claimed: working on this now",
# "Claiming this issue; one pull request to follow", "Taking this one". Of the
# newest 1,500 comments in ai-config, gha and psw on 2026-12-31, `is_claim_text`
# read 8 as claims and this pattern 120, none of them a release (ai-config#7949).
# Only the start of the comment counts. The lookaheads leave out the ordinary
# sentences that open with the same words, so
# "Working on this showed a second bug", "Claimed: 40% faster" and "Claimed by
# Alice" are not claims. "Claimed by session 12; working on it" is one.
# The name in _SELF stays case-sensitive, as OWN_SUBJECT's comment says.
OPENING_CLAIM = re.compile(
    r"(?m)^\W*(?:(?i:claimed(?:\s+(?:this|it)(?:\s+(?:one|issue))?)?)"
    r"(?=\W*$|\s*[:.,;\u2013\u2014-](?!\s*(?:\d|nobody\b|no[ -]one\b))|\s+(?:for|from)\b"
    r"|\s+(?:in|on)\b(?!\s+(?:[#\d]|error\b))"
    r"|(?i:\b[^.!?\n]*\bworking on (?:this|it)\b))"
    r"|(?i:I['\u2019]ll claim|I will claim|claiming)\b(?!\W*(?i:(?:that|to|credit|was|is|would)\b|an?\s+\d+(?:%|x\b)"
    r"|(?:this|it)(?:\s+(?:one|issue))?\s+(?:is|was|has|does|would|will|works|means)\b))"
    r"|(?:(?:" + _SELF + r")\s+)?(?i:(?:(?:still|now)\s+)?"
    r"(?:working on|taking|starting on|picking up|grabbing)\s+"
    r"(?:this|it|(?:step|part|item)\s+\d+)(?:\s+(?:one|issue|now|today))*"
    r"(?=\s*(?:$|[.,:;(\u2013\u2014]|-{2,3})"
    r"|\s+(?:in|on(?!\s+(?:is|was|would|will|may|could|should)\b)|from|for(?!\s+granted)"
    r"|with|together\s+with|next)\b)))")
FIRST_SENTENCE = re.compile(r"[^.!?\n]*")
# The author's own release in that sentence, and not "the unclaimed part".
RELEASES_IT = re.compile(
    r"(?:[,;:\u2013\u2014-]|\band|\bbut)\s*(?:(?:now|then|so)\s+)?(?:I(?:['\u2019]m| am)\s+)?"
    r"(?:releas(?:ed|ing)|unclaiming)\s+(?:my claim|this|it)\b", re.I)
# A release is meant to be the person's own: "I'm releasing this", "unclaiming".
# Read through claiming_sentences, so a question or a negated release ("I'm
# not unclaiming this") releases nothing.
# "Release" may only take "issue" after its object: "I'll release this one"
# on a release-tracking issue means publishing. With no subject, only the
# -ing or -ed form is a status ("Dropping this"); a bare verb is an
# instruction to someone else ("Bob, drop this one").
# Who or what a phrase is about is otherwise not judged, because a list
# of exceptions would never end. So "Bob is no longer working on this", "no
# longer taking this approach", "Released it" for publishing, and "feel free
# to grab it" about a file all release. None of the newest 1,600 comments in
# ai-config and gha on 2027-01-01 used one of these four (ai-config#6405).
# A bare "unclaimed" releases too, as in "Point 2 stays unclaimed".
_MY_CLAIM = r"my claim(?: (?:on|to) (?:this|it)(?: (?:one|issue|pr|task))?)?"
_REL_OBJ = (r" (?:" + _MY_CLAIM + r"|myself|(?:this|it)(?: (?:one|issue|pr|task))?)"
            r"(?=\s*[.!]*\s*$)")
_RELEASE_OBJ = (r" (?:" + _MY_CLAIM + r"|myself|(?:this|it)(?: issue)?)"
                r"(?=\s*[.!]*\s*$)")
RELEASE = re.compile(
    r"\bunclaim(?:ed|ing)?\b"
    r"|(?:\bI(?:'|\u2019)?(?:m|ll|ve)?|\bI (?:am|will|have))\s*"
    r"(?:releas(?:e|ed|ing)" + _RELEASE_OBJ
    + r"|(?:drop(?:ped|ping)?|unassign(?:ed|ing)?)" + _REL_OBJ + r")"
    r"|^\s*(?:releas(?:ed|ing)" + _RELEASE_OBJ
    + r"|(?:drop(?:ped|ping)|unassign(?:ed|ing))" + _REL_OBJ + r")"
    r"|(?:hold|paws|back)[ -]off released"
    # "no longer working on this alone" shares the work; any other
    # continuation ("this issue", "it so feel free to grab it") releases.
    r"|\bno longer (?:working on|taking) (?:this|it)\b"
    r"(?!\s+(?:alone|solo|by myself|on my own|with)\b)"
    r"|\bnot (?:working on|taking) (?:this|it) any ?more(?=\s*[.!]*\s*$)"
    r"|\b(?:can(?:'|\u2019)?t|won(?:'|\u2019)?t|cannot) get to (?:this|it)"
    r"(?=\s*[.!]*\s*$)"
    r"|\bfree to (?:take|grab) (?:this|it)(?: over| on)?(?=\s*[.!]*\s*$)"
    # Anchored, so "It's all yours to review first" and "The PR is free to
    # merge once CI passes" release nothing.
    r"|\b(?:it['\u2019]?s|it is|this is) all yours(?: now)?"
    r"(?=\s*[.!]*\s*$)"
    r"|\bpr is free(?: to take| for anyone)?(?=\s*[.!]*\s*$)", re.I)


def statements(body):
    """Each sentence of BODY that is no question or condition, with single spaces.

    The patterns take quadratic time on a long run of spaces (ai-config#7953).
    """
    for sentence in SENTENCE.findall(SPACES.sub(" ", body or "")):
        text = sentence.strip()
        if text and not text.endswith("?") and not CONDITIONAL.search(text):
            yield text


def claiming_sentences(body, pattern):
    """True when a statement (not a question) has an un-negated match.

    A negation cancels a match only in the same clause and before it, so
    "I'm working on it, don't merge yet" is still a claim.
    """
    for text in statements(body):
        for clause in CLAUSE_SPLIT.split(text):
            m = pattern.search(clause)
            if m and not NEGATION.search(clause[:m.start()]):
                return True
    return False


def own_working(body, subjects=OWN_SUBJECT):
    """True when a statement says an agent of `subjects` is working on it."""
    for text in statements(body):
        for m in OWN_VERB.finditer(text):
            if m.start() > MAX_SUBJECT:
                break
            subject = text[:m.start()].strip()
            if (subjects.search(subject)
                    and OWN_VERB_END.search(text[m.end():])):
                return True
    return False


def is_claim_text(body, subjects=OWN_SUBJECT):
    """An agent comment: `claim-pr`'s working-on plus hold-off."""
    return (claiming_sentences(body, OWN_DONE)
            or (own_working(body, subjects)
                and claiming_sentences(body, OWN_HOLD_OFF)))


def is_opening_claim(body):
    """An agent comment that claims the item, in `claim-pr`'s words or its own.

    A release in the opening sentence ("Claimed in error; releasing my claim") wins.
    """
    # `own_words` leaves a blank line where it drops a quoted one.
    body = SPACES.sub(" ", body or "").lstrip()
    if not OPENING_CLAIM.match(body):
        return bool(is_claim_text(body))
    return not RELEASES_IT.search(FIRST_SENTENCE.match(body).group())


def is_person_claim(body):
    """Another developer's comment: first-person, or an agent's claim."""
    if AGENT_MARKER.search(body or ""):
        return is_claim_text(body, AGENT_SUBJECT)
    return claiming_sentences(body, PERSON_CLAIM)


def own_words(body):
    """A comment without its quotes and code: blockquotes, fences, code.

    A quote reply of someone's claim is not the replier's claim.
    """
    kept, fence = [], None
    for line in (body or "").splitlines():
        stripped = line.lstrip()
        marker = re.match(r"(`{3,}|~{3,})", stripped)
        if fence:
            run = marker.group(1) if marker else ""
            if run[:1] == fence[0] and len(run) >= len(fence):
                fence = None
            continue
        if marker:
            fence = marker.group(1)
            continue
        if stripped.startswith(">") or line.startswith(("    ", "\t")):
            continue
        kept.append(re.sub(r"`[^`]*`", " ", line))
    return "\n".join(kept)


def is_release(body):
    """True when a comment releases the author's claim.

    A release also counts in a sentence a missing space joined to the one
    before ("I couldn't fix it.I'm releasing this.").
    """
    return (claiming_sentences(body, RELEASE)
            or claiming_sentences(SPACE_AFTER_DOT.sub(". ", body or ""),
                                  RELEASE))

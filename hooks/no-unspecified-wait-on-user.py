#!/usr/bin/env python3
"""PreToolUse guard: "waiting on you" must say what the user has to do.

Ezra, 2026-12-04 00:50 PST, after the coordinator posted "waiting on you for
mds#960 and pds#569": "waiting on me to do what?", then `cai`: "whenever you
say a thread is waiting on me, always specify what it's waiting for me to
do". The coordinator had also said the Hammond thread was waiting on him when
it was not. A bare "waiting on you" costs the reader a hunt for the action,
and when no action exists it is false.

The condition is decidable from the outgoing text:

    a paragraph says something is waiting on / for / awaiting the user
    AND that paragraph names no action for the user (type a merge word,
        tap a card, answer, reply, approve, choose, decide) and no
        negation ("not waiting on you")

Quoted text, code spans and blockquote lines are a report of someone's words
and are skipped. Runs on the outgoing hearthbot text tools (post_message,
reply, update_message, edit_message, message_thread, message_coordinator),
because a relay to the coordinator reaches the person in the coordinator's
summary. In the last two, "you" is the agent that reads the message, so only a
wait on Ezra by name counts (ai-config#6491). The honest forms are "type `merge repo#N` in that PR's thread",
"answer the decision card", or "this is not waiting on you".

Under a lead-in such as "Both are waiting on you:", which names no action, each
bullet that names a PR or issue number needs its own. Bullets that name none are not judged,
since they are often the steps of one action.

There is no override variable. Fails OPEN on any parse trouble.
"""
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from sibling import load_sibling

    _offer = load_sibling(__file__, "no-offer-to-file.py", "no_offer_to_file", required=True)
    strip_code = _offer.strip_code
except Exception:
    sys.exit(0)

TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_thread|message_coordinator)$"
)
RELAY_RX = re.compile(r"^mcp__hearthbot__(?:message_thread|message_coordinator)$")

# A phrase saying that something waits on the user. The gap in the first line's phrase holds
# no second wait verb, so "not waiting on CI, waiting on you" is read as two waits.
WAIT_RX = re.compile(r"""
    \b (?: wait(?:s|ing)? | await(?:s|ing)? ) \b    # the wait verb
      (?: (?! \b a?wait ) [^.!?] ){0,30}?           # a gap in the same sentence
      \b (?:on|for) \s+ (?:you|ezra) \b             # "on you", "for Ezra"
  | \b awaiting \s+ (?: your | ezra\W?s ) \b        # "awaiting your review"
  | \b wait(?:s|ing)? \s+ (?:on|for) \s+ (?: your | ezra\W?s ) \b   # "waiting on your input"
""", re.I | re.VERBOSE)
# The same, where "you" is an agent, so only Ezra by name counts.
RELAY_WAIT_RX = re.compile(r"""
    \b (?: wait(?:s|ing)? | await(?:s|ing)? ) \b    # the wait verb
      (?: (?! \b a?wait ) [^.!?] ){0,30}?           # a gap in the same sentence
      \b (?:on|for) \s+ ezra \b                     # "on Ezra", "for Ezra's review"
  | \b awaiting \s+ ezra\W?s \b                     # "awaiting Ezra's review"
""", re.I | re.VERBOSE)
# A negation counts only in the same clause, so any mark but emphasis ends its reach.
NEGATION_RX = re.compile(r"""
    (?: \bnot | n't | \bno\ longer | \bnever ) [\s*_]+    # "not", "isn't", "no longer"
      (?: \w+ [\s*_]+ ){0,2} $                            # at most two words, then the wait
  | \b (?: nothing | no\ one | none | nobody | no ) [\s*_]+    # a negative subject
      (?: (?! (?: so|and|but|because|while|until|which|that|than|except ) \b )  # no new clause
          [\w#'-]* \w [\s*_]+                             # a word, such as "follow-up"
      ){0,5} $                                            # at most five, then the wait
""", re.I | re.VERBOSE)
NEGATED_END_RX = re.compile(r"\bnot\s+(?:on|for)\s+\S+$", re.I)
# An action is a verb with its object ("tap the decision card", "answer the question"),
# not a bare word such as "card" or "reply" (the review of ai-config#6488).
# Code is stripped before the match, so TYPED marks a typing verb followed by code: a
# span ("type `merge x#1`") or, after a colon, a fenced block. The verb opens a clause
# or follows "to" or the like, so "the return type is `str`" is not marked.
TYPED = "\x00"
TYPED_CODE_RX = re.compile(r"""
    (                                                       # kept, and TYPED goes after it
      (?: ^ | [^\w\s] | \b (?:to|please|and|then|just|by) ) # the start of a clause, or "to"
      [ \t]* \b typ(?:e|ing) \b                             # the typing verb
      [^.!?\n`]{0,60}?                                      # "this here", in one sentence
    )
    (?= : [ \t]* \n \s* (?: ``` | ~~~ )                     # a colon, then a fenced block
      | ` (?! `` ) )                                        # or a code span
""", re.I | re.M | re.VERBOSE)
ACTION_RX = re.compile(r"""
    \x00                                                    # TYPED: a verb and its code
  | \b typ(?:e|ing) \b [^.!?\n]{0,40}                       # "type ... merge"
      (?: \b merge \b
        | \b in \s+ (?:that|its|the|this) \b .{0,30} \b thread \b )  # "type ... in its thread"
  | \b merge \s+ (?:word|line) \b                           # "your merge word"
  | \b merge \s+ `? [\w.-]+ \# \d+                          # "merge mds#960"
  | \b no\ action \b                                        # "no action from you"
  | \b (?: tap|tapping|click|pick|choose|select ) \b        # "tap the option"
      [^.!?\n]{0,40} \b (?:option|card|button) \b
  | \b answer(?:ing)? \b [^.!?\n]{0,40}                     # "answer which", "answer the card"
      \b (?: question|card|whether|if|which|what|who|when|where|why|how ) \b
  | \b answer(?:ing)? \s* : [^.!?\n]* \?                    # "answer: should we split it?"
  | \b pr-preview/                                          # a preview's address
  | \b (?: look|check|view|open|review|see ) \b [^.!?\n]{0,60}   # "check the Home page"
      (?: \b preview \b | \b decision \s+ card \b | https?://
        | (?<!\bthe\ ) (?<!\bthis\ ) (?<!\bthat\ ) (?<!\ba\ ) \b page \b )  # not "the page"
""", re.I | re.VERBOSE)
# The curly quotes are written as escapes: the repo keeps non-ASCII punctuation out of source.
QUOTED_RX = re.compile(
    r'"[^"\n]*"|\N{LEFT DOUBLE QUOTATION MARK}[^\N{RIGHT DOUBLE QUOTATION MARK}\n]*'
    r'\N{RIGHT DOUBLE QUOTATION MARK}|^[ \t]*>.*$',
    re.M,
)
LIST_ITEM_RX = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")
# In a relay, "Ezra, ..." speaks to him; "Ezra, 2026-12-04" cites him.
TO_EZRA_RX = re.compile(r"""
    [\s*_]* (?: (?:hi|hey) \s+ )?    # emphasis and a greeting
    ezra [,:] \s+                    # his name, set off from the sentence
    (?! \d )                         # but no date
""", re.I | re.VERBOSE)
NUMBERED_REF_RX = re.compile(r"#\d+|/(?:pull|issues|merge_requests)/\d+")

REASON = (
    "[hook: no-unspecified-wait-on-user] This message says something is waiting on the user "
    "(\"{phrase}\") and names no action for them. Say what they have to do: type "
    "`merge <repo>#N` in that PR's thread, tap a decision card, or answer a named question. "
    "If no action exists, say it is not waiting on them (Ezra, 2026-12-04: \"whenever you "
    "say a thread is waiting on me, always specify what it's waiting for me to do\"). "
    "shared/workflow/name-what-the-user-must-do.md."
)


def user_wait(prose, wait_rx):
    """The first phrase saying that something waits on the user, or None. Negated ones pass."""
    if TO_EZRA_RX.match(prose):
        wait_rx = WAIT_RX
    for match in wait_rx.finditer(prose):
        if NEGATED_END_RX.search(match.group(0)):
            continue
        if not NEGATION_RX.search(prose[max(0, match.start() - 80):match.start()]):
            return match.group(0)
    return None


def find_unspecified(text, wait_rx=WAIT_RX):
    """The first waiting-on-the-user phrase in an item with no action, or None.

    Code is stripped from the whole message first, so a fence holding a blank line does not
    split.
    Each paragraph and each list item is judged on its own, so an action on one list item
    does not excuse another item that only says it is waiting.
    A lead-in that ends in a colon is judged with the first item that follows it.
    When the lead-in says that something waits on the user and names no action, each
    later list item that names a PR or issue is judged with it too.
    """
    prose_all = QUOTED_RX.sub(" ", strip_code(TYPED_CODE_RX.sub(r"\1" + TYPED, text)))
    items = []
    lead = None
    chunk = ""
    for raw in re.split(r"\n\s*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])", prose_all):
        before, chunk = chunk, " ".join(raw.split())
        listed = bool(LIST_ITEM_RX.match(raw))
        if items and items[-1].endswith(":"):
            acts = ACTION_RX.search(before)
            lead = user_wait(before, wait_rx) if listed and not acts else None
            items[-1] += " " + chunk
            continue
        if not listed:
            lead = None
        elif lead and NUMBERED_REF_RX.search(chunk) and not ACTION_RX.search(chunk):
            return lead
        items.append(chunk)
    for prose in items:
        phrase = user_wait(prose, wait_rx)
        if phrase and not ACTION_RX.search(prose):
            return phrase
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not TOOL_RX.match(str(payload.get("tool_name") or "")):
            return 0
        inp = payload.get("tool_input")
        text = inp.get("text") if isinstance(inp, dict) else None
        if not isinstance(text, str) or not text.strip():
            return 0
        wait_rx = RELAY_WAIT_RX if RELAY_RX.match(payload["tool_name"]) else WAIT_RX
        phrase = find_unspecified(text, wait_rx)
    except Exception:
        return 0
    if not phrase:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": REASON.replace("{phrase}", phrase.strip()),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

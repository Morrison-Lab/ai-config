"""The text of each verified decision-card answer in a transcript (ai-config#5839).

Ezra, 2026-11-18: "you're asking for too much work from me". Threads asked him to type
"sweep" or "open the PR in <repo>" right after he had tapped a decision card that chose
exactly that, because the PR hooks read only typed words. A card tap is his answer to the
card's question, with the standing of a reply he wrote, so the hooks that gate an act on
the user's words count it as his word for the act the card named.

A tap counts only when the platform vouches for it:

- the cloud wake for a tap: `<wake reason="decision-chosen">` whose principal trigger
  message reads `Chose "<option>" on the decision card asking "<question>"`, beside the
  platform's note that it verified the tap came from the member's own client; or
- a coordinator relay's `<cited author="user">` entry with that same body, which the
  server copies from the member's message (a relay's `<note>` never counts).

When the transcript also holds the `request_decision` call that posted the card (matched by
the `message_id` its result returned and the wake's `decision_id`), the chosen option's
consequence line is added, since that line is usually where the card names the act.

An option that declines (No, Not now, Skip, Stop, Later, File it, Wait, Hold, Cancel) yields
nothing: choosing it is not a request for the act. A tap is never a merge grant: the mwc
gates read typed words only, by design. `hooks/block-merge-without-clean-checker.py` reads
taps through `answers_in_prompt`, `prompt_text` and `track_cards` for one other purpose, a
waiver of the fully-clean check, on its own stricter terms (ai-config#5892). That waiver
stands in for the checker's pass and leaves the merge grant as it was.
`hooks/block-redo-denied-write-via-other-tool.py` reads a "Merge it" tap on the same strict
terms to release its retry guard after a classifier-denied merge (ai-config#6263); that too
leaves the merge grant as it was.
"""
import html
import re

# A tap wake is top-level: one quoted inside another wake (a PR comment in an external-event wake) is not
# one. The harness may put a line before it ("A message arrived in the bound thread while you were working:").
TAP_WAKE = re.compile(r'(?:\A|\n)\s*<wake\b[^>]*\breason="decision-chosen"[^>]*>(.*?)</wake>', re.S)
PRINCIPAL = re.compile(
    r'<message\b(?=[^>]*\bfrom="human")(?=[^>]*\btrust="principal")'
    r'(?=[^>]*\btrigger="true")[^>]*>(.*?)</message>', re.S)
# A `queue-operation` record names no origin, so its text must open with the tap's own wake: a wake
# further in could be one that another session's message quotes.
QUEUED_TAP = re.compile(r'\A\s*(?:A message arrived in the bound thread[^\n]*\n\s*)?'
                        r'<wake\b[^>]*\breason="decision-chosen"')
VERIFIED = re.compile(r"platform verified the tap came from that member", re.I)
DECISION_ID = re.compile(r"<system-note>\s*decision_id=([\w-]+)\s*</system-note>")
OPTION_INDEX = re.compile(r"<system-note>\s*option_index=(\d+)\s*</system-note>")
RELAY = re.compile(r"<coordinator-relay\b.*?</coordinator-relay>", re.S)
NOTE = re.compile(r"<note\b[^>]*>.*?</note>", re.S)
CITED = re.compile(r'<cited\b(?=[^>]*\bauthor="user")[^>]*>(.*?)</cited>', re.S)
CHOSE = re.compile(r'\A\s*Chose "(.+?)" on the decision card asking "(.+)"\s*\Z', re.S)
DECLINE = re.compile(
    r"\A\W*(?:no\b|not\b|none\b|don'?t\b|do\s+not\b|skip|stop|later\b|wait|hold|cancel|"
    r"leave\b|keep\s+(?:it\s+)?as\b|file\b|defer)", re.I)
REQUEST_DECISION = re.compile(r"request_decision\Z")


def _chose(body):
    """(option, question) from a card-answer body, or None."""
    m = CHOSE.match(html.unescape(body))
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def answers_in_prompt(prompt):
    """[(option, question, decision_id or None, option_index or None)] in one prompt's text."""
    found = []
    for wake in TAP_WAKE.finditer(prompt or ""):
        before = prompt[:wake.start()]
        if len(re.findall(r"<wake\b", before)) != len(re.findall(r"</wake>", before)):
            continue  # nested inside another wake
        inner = wake.group(1)
        if not VERIFIED.search(inner):
            continue
        did, idx = DECISION_ID.search(inner), OPTION_INDEX.search(inner)
        for body in PRINCIPAL.findall(inner):
            pair = _chose(body)
            if pair:
                found.append((*pair, did and did.group(1), idx and int(idx.group(1))))
    for relay in RELAY.finditer(prompt or ""):
        for body in CITED.findall(NOTE.sub(" ", relay.group(0))):
            pair = _chose(body)
            if pair:
                found.append((*pair, None, None))
    return found


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(_text(b.get("content")) if b.get("type") == "tool_result" else str(b.get("text") or "")
                         for b in content if isinstance(b, dict))
    return ""


def _prompt(content):
    """A user record's prompt text; "" for a record holding a tool result, which the agent can fill."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list) or any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return ""
    return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text")


prompt_text = _prompt


def card_text(option, question, consequence=""):
    """The words a tap stands for, or "" when the option declines."""
    if DECLINE.match(option):
        return ""
    return " ".join(p for p in (option + ".", question, consequence) if p).strip()


def record_prompt(rec):
    """The prompt text a record carries: a user record's content, or a mid-turn `queued_command`.

    A tap that lands while the agent is working arrives as an `attachment` record of type
    `queued_command` (origin `human`), not as a user record; reading only user records
    dropped it (measured 2026-11-24 in a lds project thread: the PR guard denied the repos
    the tap had just named). A peer-origin or task-notification queued command is not the
    member's, so it yields "".

    Some sessions store a mid-turn tap only as a `queue-operation` record with operation
    `remove` (measured 2026-11-20, ai-config#5989).
    """
    if rec.get("type") == "queue-operation":
        content = rec.get("content")
        tap = rec.get("operation") == "remove" and isinstance(content, str) and QUEUED_TAP.match(content)
        return content if tap else ""
    att = rec.get("attachment") if isinstance(rec.get("attachment"), dict) else None
    if att is not None:
        if att.get("type") != "queued_command" or att.get("commandMode") == "task-notification" \
                or (att.get("origin") or {}).get("kind") == "peer":
            return ""
        return _prompt(att.get("prompt"))
    msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    return _prompt(msg.get("content"))


def queued_human_prompt(rec):
    """The text of a message the user sent while a turn was running, or "" for any other record.

    Such a message is an `attachment` record of type `queued_command` with origin `human`, not
    a user record, so a reader that keeps only user records never sees it (ai-config#6135).
    Unlike record_prompt, a missing origin yields "", since the text can grant a permission.
    A tap in a `queue-operation` record counts too; answers_in_prompt still verifies it.
    """
    if rec.get("type") == "queue-operation":
        return record_prompt(rec)
    att = rec.get("attachment")
    if rec.get("type") != "attachment" or not isinstance(att, dict) or att.get("isMeta"):
        return ""
    origin = att.get("origin")
    if not isinstance(origin, dict) or origin.get("kind") != "human":
        return ""
    return record_prompt(rec)


def answers_in_record(rec, cards):
    """Card-answer texts in one transcript record; `cards` maps a card's message_id to its input."""
    out = []
    for option, question, did, idx in answers_in_prompt(record_prompt(rec)):
        consequence = ""
        opts = (cards.get(did) or {}).get("options") if did else None
        if isinstance(opts, list) and idx is not None and idx < len(opts) and isinstance(opts[idx], dict):
            if str(opts[idx].get("label") or "").strip() == option:
                consequence = str(opts[idx].get("consequence") or "")
        text = card_text(option, question, consequence)
        if text:
            out.append(text)
    return out


def track_cards(rec, pending, cards):
    """Record request_decision calls (`pending`: tool_use id -> input) and, from their results,
    the message_id each card was posted as (`cards`: message_id -> input)."""
    msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    content = msg.get("content")
    if not isinstance(content, list):
        return
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "tool_use" and REQUEST_DECISION.search(str(b.get("name") or "")):
            pending[b.get("id")] = b.get("input") if isinstance(b.get("input"), dict) else {}
        elif b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
            m = re.search(r'"message_id"\s*:\s*"([\w-]+)"', _text(b.get("content")))
            if m:
                cards[m.group(1)] = pending.pop(b.get("tool_use_id"))

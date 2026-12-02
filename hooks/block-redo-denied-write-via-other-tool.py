#!/usr/bin/env python3
"""PreToolUse deny: do not redo a classifier-denied GitHub write through another tool (ai-config#5121).

2026-11-08: a cloud thread's `gh api` POST and PATCH closing gha#1631 and
gha#1635 were denied by the auto-mode permission classifier. The same writes
then succeeded through `mcp__github__add_issue_comment` and
`mcp__github__issue_write`. `remind-retry-before-declaring-blocked.py` keys on
the identical command and only reminds, so a different tool reaching the same
target was invisible to it, and Ezra's standing rule (ai-config#4960: report a
classifier denial, do not push past it) was broken by the tool switch alone.

WHAT IT DOES
------------
Matched on `Bash` and `mcp__github__.*`. It reads the session transcript for
calls the classifier denied (the sibling's own `is_classifier_denial`),
normalizes each to (repo, issue-or-PR number, verb), and DENIES a later write
with the same number and verb, through any tool, while that denial is live.
The tool-independent key is the point: `gh api -X PATCH .../issues/1631 -f
state=closed`, `gh issue close 1631` and `issue_write(method=update,
state=closed)` are all (repo, 1631, close).

Verbs: comment, close, reopen, edit, merge, review. A comment and a close are
different actions, so a denied close does not block a comment.

A denial is live until one of these:

  * the permission layer later let a call with the same target and verb
    through (the goal was reached, so a further write is a new action);
  * a typed message from the user, after the denial, that names the number and
    carries a go-ahead word (retry, go ahead, proceed, do it, redo, try again,
    yes, approve, allow, ok to, daytb), or that opens a clause with the denied
    action's own verb ("post the agy verdict on gha 2115" for a comment,
    ai-config#5852), with or without "#". A negated clause ("don't retry
    1631") does not release it. Only a user-role text block counts: not a
    tool result, not the assistant's words, not a system reminder, and not a
    relayed message from another agent. A `<cited author="user">` entry in a
    relay counts, because the server copies the user's words into it;
  * a typed bare go-ahead answering a canonical ask (ai-config#6092);
  * a tap of a go-ahead option on a card whose question is a canonical ask.

THE BARE GO-AHEAD (ai-config#6092)
----------------------------------
Ezra had to type "go ahead with 6260 and 465" to repeat an answer the ask had
already scoped (2026-12-02). Two reviews of free-text matching found it leaking
both ways (a "yes" to "should I comment on #6260?" released a merge; "go ahead
with the former" released both PRs), so both sides are closed forms instead:

  * The ask is the agent's most recent DELIVERED message to the user before
    the reply: in a project thread, its last hearthbot `post_message` or
    `request_decision` whose result was not an error (a silent `edit_message`
    or another server's post never counts, and a `post_widget` replaces any
    earlier ask); elsewhere, its last text block. It must come after the
    denial and END with a question that is only a lead and the targets:
    "Go ahead with ai-config#6260 and mlg#465?", "Merge #6260?", "Finish
    ai-config PR 6260?", or a link to the PR as a target. Each target must
    be a whole ref ("not #6260" or "closing 6260" is not one), and a ref's
    repository must match the denied target's. "Go ahead with" covers a
    denied act on each named number only when the user wrote nothing
    between that denial and the ask (anything they wrote may have declined
    it, so it then needs its own verb); a verb covers its own act ("finish" for a
    merge). A box rule or Stopping Point line after the question is skipped. A question earlier in the message, a quoted one, or a
    list followed by "Merge both?" is not an ask, by design.
  * The reply is made only of go-ahead words ("yes", "go ahead", "ok, do
    it", "daytb", "merge them", "finish both please"), with nothing else in
    it, so it cannot narrow, pick or decline, and it must be the member's
    first words after the ask ("no, leave it" then "yes" does not release).
    An act verb counts only for its own act ("merge" never releases a
    close). A `<task-notification>` in a CLI prompt is a subagent's text,
    never the member's. It must be the member's own
    typed words: a relayed `<cited>` entry answered whoever relayed it.
  * A tap releases only when its option label is such a reply (the
    consequence is ignored), on a card whose question is a canonical ask. A
    tap answers its own card only, never the latest message. A label that
    names the number itself ("Retry close of #1631") is read by the
    numbered rule, as before.

Only the member's own words in a project wake count: the body of a
`from="human" trust="principal" trigger="true"` message and `<cited
author="user">` entries, not the wake's ids and timestamps, which can hold any
digit string. A tap counts only as `scripts/lib/card_answer.py` reads it
(verified, top level).

WHY THIS DENIES WHERE THE SIBLING INJECTS
-----------------------------------------
The sibling is deliberately inject-only: reporting a denial is right, and only
the premature claim of permanence is wrong. A tool switch is different. It is
not a report and not a claim, it is the act the rule forbids, and the user
cannot see it happen before it lands. A deny is the only thing that stops it.
The reminder still runs for every denied command; this hook adds the
cross-tool block for GitHub writes.

WHAT IT DOES NOT DO
-------------------
Where the number cannot be parsed (a GraphQL mutation, a shell variable in the
URL, a `gh` call with no number) the call is not tied to any target, so
nothing is recorded and nothing is denied; the reminder is the fallback.
Where the repository is unknown on either side (`gh issue close 1631` with no
`-R`), the repository is treated as a wildcard, so the call still matches on
number and verb. That errs toward blocking, and a typed go-ahead releases it.

A user's own rejection, a permission-rule refusal and a hook refusal are not
classifier denials and record nothing, the sibling's reasoning exactly: they
are decisions to respect or deterministic answers, not samples.

Fails OPEN and SILENT on any parse trouble, a missing transcript or a missing
helper library. A deny that fired on a broken parse would be switched off.
"""
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.realpath(__file__))


_LIB = os.path.join(os.path.dirname(_HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = None


def _load(name, filename):
    """Import a hyphenated sibling module, or None (scripts/lib/sibling.py)."""
    return load_sibling(__file__, filename, name) if load_sibling else None


try:
    import card_answer
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/card_answer.py "
          f"({_exc}); card taps release nothing", file=sys.stderr)
    card_answer = None

_REMIND = _load("_sib_retry", "remind-retry-before-declaring-blocked.py")
_MERGE = _load("_sib_merge", "block-merge-without-clean-checker.py")
if _REMIND is None or _MERGE is None:
    print(f"{os.path.basename(__file__)}: a sibling hook is missing; not gating",
          file=sys.stderr)
try:
    from shellcmd import simple_commands, strip_env, shell_c_expansions
except Exception as _exc:
    print(f"block-redo-denied-write-via-other-tool: cannot load "
          f"scripts/lib/shellcmd.py ({_exc}); not gating", file=sys.stderr)
    simple_commands = strip_env = shell_c_expansions = None

SHELL_TOOLS = frozenset({"Bash", "bash", "PowerShell", "run_command"})

RX_ENDPOINT = re.compile(
    r"(?:^|/)repos/([^/\s]+/[^/\s]+)/(issues|pulls)/(\d+)"
    r"(/comments|/merge|/reviews)?/?(?:[?#].*)?$")
RX_URL_NUM = re.compile(r"/(?:pull|issues)/(\d+)(?:[/?#].*)?$")
RX_STATE = re.compile(r"""["']?state["']?\s*[:=]\s*["']?(closed|open)\b""")

GH_VERBS = {"close": "close", "comment": "comment", "reopen": "reopen",
            "edit": "edit", "merge": "merge", "review": "review"}

# tool -> (verb or None for "decide from input", number keys)
MCP_VERBS = {
    "mcp__github__add_issue_comment": "comment",
    "mcp__github__add_reply_to_pull_request_comment": "comment",
    "mcp__github__merge_pull_request": "merge",
    "mcp__github__enable_pr_auto_merge": "merge",
    "mcp__github__pull_request_review_write": "review",
    "mcp__github__issue_write": None,
    "mcp__github__update_pull_request": None,
}

RX_GO = re.compile(
    r"\b(?:retry|re-?run|go\s+ahead|proceed|do\s+it|redo|try\s+again|"
    r"approved?|allow(?:ed)?|ok(?:ay)?\s+to|yes|daytb|"
    r"do\s+as\s+you\s+think\s+best)\b", re.IGNORECASE)
# A bare go-ahead: a whole reply made only of these words (ai-config#6092).
BARE_CORE = frozenset(
    "yes yep yeah y ok okay sure go do daytb proceed retry try redo approve "
    "approved allow allowed".split())
# Words that may join a core word but never stand for one. Thanks may join
# only a core word that is more than an acknowledgement: "yes, thanks" is a
# go-ahead, "ok, thanks" is not.
BARE_FILLER = frozenset("please it them both all ahead again thanks thank "
                        "you".split())
BARE_ACK = frozenset("ok okay sure y".split())
# Trailing lines that follow a question but are not part of it: a box rule
# and the Stopping Point line.
RX_TRAILER = re.compile(r"\s*(?:[=\-_*]{3,}\s*$|\**Stopping Point\b)",
                        re.IGNORECASE)
RX_REPLY_WORD = re.compile(r"[a-z]+")
# The agent's own user-facing messages in a project thread. An edit is
# silent and changes an older message, so it is never the ask; a widget
# asks its own question, so it replaces any earlier ask.
ASK_TOOLS = re.compile(
    r"\Amcp__hearthbot__(?:post_message|request_decision|post_widget)\Z")
# One target in a canonical ask, matched against a whole piece of the list:
# "#6260", "ai-config#6260", "Morrison-Lab/ai-config#6260",
# "ai-config PR 6260", or a link whose text is one of those and whose URL is
# that pull request or issue.
RX_REF_TEXT = re.compile(
    r"(?:(?:(?P<owner>[\w.-]+)/)?(?P<repo>[\w.-]+))?#(?P<num>\d{1,7})"
    r"|(?P<repo2>[\w.-]+)\s+PR\s+#?(?P<num2>\d{1,7})")
RX_REF_LINK = re.compile(
    r"\[(?P<text>[^\]\n]{1,80})\]\(https://github\.com/(?P<owner>[\w.-]+)/"
    r"(?P<repo>[\w.-]+)/(?:pull|issues)/(?P<num>\d{1,7})\)")
RX_REF_SPLIT = re.compile(r"\s*(?:,\s*and\s+|,\s*|\s+and\s+)")
# The final sentence of an ask, after stripping emphasis.
RX_LAST_LINE_STRIP = re.compile(r"\A[\s*_]+|[\s*_]+\Z")
ASK_LEADS = {
    None: r"go\s+ahead\s+with",
    "merge": r"merge|finish",
    "close": r"close",
    "reopen": r"reopen",
    "comment": r"post\s+(?:it|that|the\s+comment)\s+on|comment\s+on",
    "edit": r"edit|update",
    "review": r"approve|review",
}
# A project wake opens a prompt (or a line of one), never a mid-line mention.
# A curly opening quote, written by code point (ASCII-only source).
LQUOTE = chr(0x201C)
RX_WAKE = re.compile(r"(?:\A|\n)\s*<wake\b", re.IGNORECASE)
RX_PRINCIPAL_BODY = re.compile(
    r'<message\b(?=[^>]*\bfrom="human")(?=[^>]*\btrust="principal")'
    r'(?=[^>]*\btrigger="true")[^>]*>(.*?)</message>',
    re.IGNORECASE | re.DOTALL)
# An innermost <cited> element (no <cited> tag inside it): its attributes
# and body. Unrolled, so it scans linearly.
RX_CITED_INNER = re.compile(
    r"<cited\b([^>]*)>([^<]*(?:<(?!/?cited\b)[^<]*)*)</cited>", re.IGNORECASE)
MAX_CITED_DEPTH = 8  # a real relay nests <cited> at most once or twice
RX_AUTHOR_USER = re.compile(r'\sauthor="user"', re.IGNORECASE)
# A coordinator relay: the only place a member's cited words come from.
RX_RELAY_BLOCK = re.compile(
    r"<coordinator-relay\b[^>]*>.*?</coordinator-relay>",
    re.IGNORECASE | re.DOTALL)
# A wake's external event (a PR comment, CI output): third-party text.
RX_EVENT = re.compile(r"<event\b[^>]*>.*?</event>", re.IGNORECASE | re.DOTALL)
RX_NOTE = re.compile(r"<note\b[^>]*>.*?</note>", re.IGNORECASE | re.DOTALL)
RX_TAP_WAKE = re.compile(
    r'<wake\b[^>]*\breason="decision-chosen"[^>]*>.*?</wake>',
    re.IGNORECASE | re.DOTALL)
RX_NEGATED = re.compile(
    r"\b(?:don'?t|do\s+not|never|not|won'?t|shouldn'?t|wouldn'?t|can'?t|"
    r"cannot|couldn'?t|isn'?t|aren'?t|without|stop)\b", re.IGNORECASE)
RX_CLAUSE_START = re.compile(r"[.!?;\n]")
# The denied action's own verb, typed as an imperative (ai-config#5852).
ACTION_VERBS = {
    verb: re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
    for verb, words in {
        "comment": r"post|comment|reply|add",
        "close": r"close",
        "reopen": r"reopen",
        "edit": r"edit|update|change",
        "merge": r"merge",
        "review": r"review|approve|submit",
    }.items()
}
# What may precede that verb in its clause: nothing, or politeness and
# sequencing words. Anything else ("did you", "why not") is not an order.
IMPERATIVE_LEAD_WORDS = frozenset(
    {"please", "pls", "ok", "okay", "now", "then", "and", "so", "just",
     "go", "ahead"})
RX_LEAD_SPLIT = re.compile(r"[\s,]+")


def _is_imperative_lead(lead):
    """True when *lead* holds only politeness and sequencing words."""
    words = [w for w in RX_LEAD_SPLIT.split(lead.lower()) if w]
    return all(w in IMPERATIVE_LEAD_WORDS for w in words)
RX_STRIP = re.compile(
    r"<system-reminder>.*?</system-reminder>"
    r"|<note\b[^>]*>.*?</note>"
    r"|<cited\b[^>]*author=\"(?!user\")[^\"]*\"[^>]*>.*?</cited>"
    r"|<message\b[^>]*trust=\"relay\"[^>]*>.*?</message>"
    r"|<task-notification\b[^>]*>.*?</task-notification>",
    re.IGNORECASE | re.DOTALL)
# The canonical ask that names the act, for the deny text.
ASK_EXAMPLE = {"merge": "Merge", "close": "Close", "reopen": "Reopen",
               "comment": "Comment on", "edit": "Edit", "review": "Approve"}

DENY_TEXT = (
    "The auto-mode classifier already denied a `{verb}` of {target} in this "
    "session, through {was}. This call, through `{tool}`, redoes the same "
    "action by another route. Ezra's standing rule is to report a classifier "
    "denial and ask, not to push past it by switching tools (ai-config#5121, "
    "#4960). Tell the user what was denied and ask for a go-ahead, once. The "
    "deny lifts when the user types a message that names {num} with a "
    "go-ahead word or opens with the action's own verb (\"{verb} ... {num}\"); "
    "the number may be written with or without \"#\". If the user has "
    "already typed such a message, it should have released this deny: "
    "report the gap rather than asking them to type again (ai-config#5852). "
    "A bare go-ahead (\"go ahead\", \"yes\", \"daytb\", \"merge them\", or a "
    "tapped go-ahead on that card) also releases it when your last message to "
    "the user, sent after the denial, ENDS with a question that is only the "
    "act and the targets, such as \"{ask} {target}?\", and the go-ahead is "
    "their first reply to it. \"Go ahead with {target}?\" works too, but "
    "only when the user has written nothing since the denial "
    "(ai-config#6092). A "
    "relayed description from another agent does not count.")


def _num(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _repo_of(tool_input):
    owner, name = tool_input.get("owner"), tool_input.get("repo")
    return f"{owner}/{name}".lower() if owner and name else None


def _mcp_targets(tool, tool_input):
    if tool not in MCP_VERBS:
        return []
    num = _num(tool_input.get("issue_number") or tool_input.get("pullNumber")
               or tool_input.get("pull_number"))
    if num is None:
        return []
    verb = MCP_VERBS[tool]
    if verb is None:
        state = str(tool_input.get("state") or "").lower()
        if tool == "mcp__github__issue_write" and \
                tool_input.get("method") != "update":
            return []
        verb = {"closed": "close", "open": "reopen"}.get(state, "edit")
    return [(_repo_of(tool_input), num, verb)]


def _flag(args, names):
    return _MERGE._flag_value(args, names)


def _gh_api(args):
    method = None
    for i, tok in enumerate(args):
        if tok in ("-X", "--method", "--request") and i + 1 < len(args):
            method = args[i + 1].upper()
        elif tok.startswith(("--method=", "--request=")):
            method = tok.split("=", 1)[1].upper()
        elif tok.startswith("-X") and len(tok) > 2:
            method = tok[2:].upper()
    for tok in args:
        m = RX_ENDPOINT.search(tok.strip("'\""))
        if not m:
            continue
        repo, num, tail = m.group(1).lower(), int(m.group(3)), m.group(4)
        if repo.startswith("{") or "{" in repo:
            repo = None
        if method not in ("POST", "PATCH", "PUT", "DELETE"):
            fields = any(t in ("-f", "-F", "--field", "--raw-field", "--input")
                         for t in args)
            if not fields:
                return []
            method = "POST"
        if tail == "/merge":
            return [(repo, num, "merge")] if method == "PUT" else []
        if tail == "/reviews":
            return [(repo, num, "review")]
        if tail == "/comments":
            return [(repo, num, "comment")] if method == "POST" else []
        state = RX_STATE.search(" ".join(args))
        verb = ({"closed": "close", "open": "reopen"}[state.group(1)]
                if state else "edit")
        return [(repo, num, verb)] if method in ("PATCH", "POST") else []
    return []


def _shell_targets(tool_input):
    command = _MERGE._shell_command(tool_input)
    if command is None:
        return []
    out = []
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            rest = strip_env(argv)[1]
            if not rest or _MERGE._basename(rest[0]) != "gh":
                continue
            i = 1
            while i < len(rest) and rest[i].startswith("-"):
                i += 2 if rest[i] in ("-R", "--repo") else 1
            if rest[i:i + 1] == ["api"]:
                out.extend(_gh_api(rest[i + 1:]))
                continue
            if rest[i:i + 1] not in (["issue"], ["pr"]) or i + 2 > len(rest):
                continue
            verb = GH_VERBS.get(rest[i + 1])
            if not verb:
                continue
            args = rest[i + 2:]
            repo = _MERGE._known_repo(
                _flag(args, ("-R", "--repo")) or _flag(rest[1:i], ("-R", "--repo")))
            num = _MERGE._gh_pr_number(args)
            if num is None:
                for tok in args:
                    m = RX_URL_NUM.search(tok)
                    if m:
                        num = int(m.group(1))
            if num is None:
                continue
            repo = repo.lower() if repo else None
            out.append((repo, num, verb))
            if verb == "close" and any(
                    t in ("-c", "--comment") or t.startswith("--comment=")
                    for t in args):
                out.append((repo, num, "comment"))
    return out


def targets(tool, tool_input):
    """[(repo|None, number, verb)] for every write this call performs."""
    if not isinstance(tool_input, dict):
        return []
    if tool in SHELL_TOOLS:
        if simple_commands is None or _MERGE is None:
            return []
        return _shell_targets(tool_input)
    return _mcp_targets(tool, tool_input)


def _same(a, b):
    """Same number and verb; repo compared only when both are known."""
    if a[1] != b[1] or a[2] != b[2]:
        return False
    return a[0] is None or b[0] is None or a[0] == b[0]


def _text_of(block):
    content = block.get("content")
    if isinstance(content, list):
        content = " ".join(
            c.get("text") or "" for c in content if isinstance(c, dict))
    return content if isinstance(content, str) else ""


def _top_level_wakes(text):
    """The text of each top-level wake, with any wake nested in it removed.

    A wake quoted inside another (a PR comment in an external-event wake) is
    third-party text, as `scripts/lib/card_answer.py` treats it.
    """
    out, depth, start, keep = [], 0, 0, []
    for m in re.finditer(r"<wake\b|</wake>", text, re.IGNORECASE):
        opening = not m.group(0).startswith("</")
        if opening:
            if depth == 0:
                start, keep = m.end(), []
            elif depth == 1:
                keep.append(text[start:m.start()])
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                keep.append(text[start:m.start()])
                out.append("".join(keep))
            elif depth == 1:
                start = m.end()
    return out


def _member_words(prompt, relay=False):
    """(own, cited): the member's own words in one user prompt, no tap wake.

    A project wake's attributes and system notes carry ids and timestamps
    with arbitrary digits, so only its human message bodies are *own*, and
    the `<cited author="user">` entries of relays are *cited*: the member's
    words, but an answer to whoever relayed them, not to this thread's ask.
    Plain prompts (the CLI) are kept whole as *own*, minus reminders and
    relayed agent text. A `<coordinator-relay>` element, in a wake or not,
    gives only *cited*: its tag attributes and the coordinator's own text are
    not the member's. A record whose origin is a relay (`relay=True`) gives
    nothing but those cited words. An external event and a nested wake are
    third-party text and give nothing.
    """
    text = RX_TAP_WAKE.sub(" ", prompt)
    has_wake = bool(RX_WAKE.search(text))
    parts = _top_level_wakes(text) if has_wake else [text]
    own, cited = [], []
    for part in parts:
        if has_wake:
            part = RX_EVENT.sub(" ", part)
        cited += [_relay_cited(m.group(0))
                  for m in RX_RELAY_BLOCK.finditer(part)]
        if relay:
            continue
        rest = RX_RELAY_BLOCK.sub(" ", part)
        if has_wake:
            own += [m.group(1) for m in RX_PRINCIPAL_BODY.finditer(rest)]
        else:
            own.append(rest)
    return (RX_STRIP.sub(" ", "\n".join(own)),
            RX_STRIP.sub(" ", "\n".join(cited)))


def _relay_cited(block):
    """The `<cited author="user">` bodies of one relay, as one string.

    Innermost elements resolve first, so another author's `<cited>` nested in
    the user's is dropped rather than read as the user's words.
    """
    found = []

    def _resolve(m):
        if RX_AUTHOR_USER.search(m.group(1)):
            found.append(m.group(2))
        return " "
    block = RX_NOTE.sub(" ", block)
    for _ in range(MAX_CITED_DEPTH):
        block, n = RX_CITED_INNER.subn(_resolve, block)
        if not n:
            return "\n".join(found)
    return ""  # nested past any real relay: read none of it


def _taps(prompt):
    """[(option, question)] for each verified tap in *prompt*."""
    if card_answer is None:
        return []
    return [(option, question) for option, question, _did, _idx
            in card_answer.answers_in_prompt(prompt)]


def _ask_text(tool_input):
    """The user-visible words of a thread message or card the agent sent."""
    if not isinstance(tool_input, dict):
        return ""
    parts = [str(tool_input.get(k) or "") for k in ("text", "question")]
    return "\n".join(p for p in parts if p)


def _words(own, cited):
    """goahead entries for one prompt's typed and relayed words."""
    out = []
    if own.strip():
        out.append(("typed", own, own))
    if cited.strip():
        out.append(("cited", cited, cited))
    return out


def scan(path):
    """Return (denials, allowed, goahead, asks).

    denials   [(index, tool, target)] every classifier-denied write target
    allowed   [(index, target)] every write target the layer let through
    goahead   [(index, kind, go_text, num_text)] the member's words. kind is
              "typed" (own words; both texts the same), "cited" (relayed in
              a `<cited author="user">` entry) or "tap" (go_text is the
              tapped option's label; num_text the card's question)
    asks      [(index, text)] the agent's delivered messages to the user:
              thread posts and cards when the session has any, else its text
              blocks
    """
    uses, denials, allowed, goahead = {}, [], [], []
    thread_asks, text_asks, ask_calls = [], [], {}

    def _skip_member(i, prompt):
        return

    def _member(i, prompt, relay=False):
        # A background task's report is a subagent's words, whatever it
        # quotes: drop the whole prompt rather than strip its tags.
        if not isinstance(prompt, str) \
                or "<task-notification" in prompt.lower():
            return
        for option, question in _taps(prompt):
            goahead.append((i, "tap", option, question))
            if not card_answer.DECLINE.match(option):
                both = f"{option} {question}"
                goahead.append((i, "tapnum", option, both))
        for kind, go, num in _words(*_member_words(prompt, relay)):
            goahead.append((i, kind, go, num))

    for i, rec in enumerate(_MERGE._records(path)):
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        role = rec.get("type") or (rec.get("message") or {}).get("role")
        origin = rec.get("origin") if isinstance(rec.get("origin"), dict) else {}
        # A coordinator relay carries the member's cited words, which the
        # numbered rule reads; any other notification or peer is not theirs.
        if origin.get("kind") in ("task-notification", "peer") \
                and origin.get("subkind") != "projects-relay":
            member = _skip_member  # not the member's words; still scan tools
        elif origin.get("subkind") == "projects-relay":
            def member(i, prompt):  # only its cited words count
                _member(i, prompt, relay=True)
        else:
            member = _member
        if role == "attachment" and card_answer is not None:
            member(i, card_answer.record_prompt(rec))
            continue
        content = (rec.get("message") or {}).get("content", rec.get("content"))
        if role in ("user", "USER_INPUT") and isinstance(content, str):
            member(i, content)
            continue
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            kind = b.get("type")
            if kind == "tool_use":
                name = b.get("name") or ""
                if ASK_TOOLS.search(name):
                    ask_calls[b.get("id")] = (i, _ask_text(b.get("input")))
                hits = targets(name, b.get("input") or {})
                if hits:
                    uses[b.get("id")] = (i, name, hits)
            elif kind == "tool_result":
                ask = ask_calls.pop(b.get("tool_use_id"), None)
                if ask and not b.get("is_error"):
                    thread_asks.append(ask)
                seen = uses.get(b.get("tool_use_id"))
                if not seen:
                    continue
                at, name, hits = seen
                if _REMIND.is_classifier_denial(rec, b):
                    denials.extend((at, name, t) for t in hits)
                elif _REMIND.permitted(rec, b):
                    allowed.extend((at, t) for t in hits)
            elif kind == "text" and role in ("user", "USER_INPUT"):
                member(i, b.get("text") or "")
            elif kind == "text" and role == "assistant":
                text_asks.append((i, str(b.get("text") or "")))
    return denials, allowed, goahead, (thread_asks or text_asks)


def _clause_before(text, pos):
    """The text from the start of *pos*'s clause up to *pos*."""
    before = text[:pos]
    starts = [s.end() for s in RX_CLAUSE_START.finditer(before)]
    return before[starts[-1]:] if starts else before


def _imperative(text, verb):
    """True when a clause of *text* opens with the denied action's own verb.

    "post the agy verdict on gha 2115" names the action and its target, which
    is as plain a go-ahead as "retry 2115" (ai-config#5852). Only a clause
    that OPENS with the verb counts (after "please", "ok", "now", "then",
    "and", "so", "just", "go ahead and"), so "did you close 1631?" and "why
    not merge 1631" do not release.
    """
    rx = ACTION_VERBS.get(verb)
    if rx is None:
        return False
    for m in rx.finditer(text):
        lead = _clause_before(text, m.start())
        if _is_imperative_lead(lead):
            return True
    return False


def _names(num, text):
    return re.search(rf"(?<!\d){num}(?!\d)", text) is not None


def _is_go(text, verb):
    """A go-ahead word in an unnegated clause, or the action's own imperative."""
    for m in RX_GO.finditer(text):
        if not RX_NEGATED.search(_clause_before(text, m.start())):
            return True
    return bool(verb) and _imperative(text, verb)


def _parse_ref(piece):
    """(repo or None, number) for one whole target piece, else None."""
    m = RX_REF_LINK.fullmatch(piece)
    if m:
        inner = _parse_ref(m.group("text"))
        num = int(m.group("num"))
        if inner is None or inner[1] != num \
                or (inner[0] and inner[0] != m.group("repo").lower()):
            return None
        return m.group("repo").lower(), num
    m = RX_REF_TEXT.fullmatch(piece)
    if not m:
        return None
    if m.group("num"):
        repo = m.group("repo")
        return (repo.lower() if repo else None), int(m.group("num"))
    return m.group("repo2").lower(), int(m.group("num2"))


def _last_sentence(text):
    """The final sentence of *text*: its last non-blank line, past any
    earlier sentence on that line, with emphasis stripped."""
    lines = [ln for ln in str(text).splitlines() if ln.strip()
             and not RX_TRAILER.match(ln)]
    if not lines:
        return ""
    line = lines[-1]
    if line.lstrip().startswith(">"):
        return ""
    parts = re.split(r"(?<=[.!?:])\s+", line.strip())
    return RX_LAST_LINE_STRIP.sub("", parts[-1])


def _asks_for(target, verb, text, generic=True):
    """True when *text* ends with a canonical ask naming *target*.

    The ask is the last sentence of the message (a card's question): only a
    lead ("Go ahead with", or the denied act's verb from ASK_LEADS) and a
    list of targets, each a whole ref such as "ai-config#6260", "#6260",
    "ai-config PR 6260" or a link to that PR, then "?". A question earlier
    in the message is not what a reply answers, so it never counts. The
    target's repository must match the ref's when both are known. With
    *generic* False, only the act's own verb is a lead (see ``released``).
    """
    repo, num = target[0], target[1]
    short = repo.split("/")[-1] if repo else None
    options = ([ASK_LEADS[None]] if generic else []) + (
        [ASK_LEADS[verb]] if ASK_LEADS.get(verb) else [])
    if not options:
        return False
    leads = "|".join(options)
    sentence = _last_sentence(text).strip("\"'" + LQUOTE + chr(0x201D))
    m = re.fullmatch(rf"(?:{leads})\s+(.{{1,600}}?)(?:\s+now)?\s*\?", sentence,
                     re.IGNORECASE)
    if not m:
        return False
    refs = []
    for piece in RX_REF_SPLIT.split(m.group(1).strip()):
        ref = _parse_ref(piece.strip())
        if ref is None:
            return False
        refs.append(ref)
    return any(n == num and (r is None or short is None or r == short)
               for r, n in refs)


def _bare_go(text, verb=None):
    """True when *text* is made only of go-ahead words ("yes, go ahead").

    The act's own verb counts ("merge them" for a merge), another act's
    never does, and a core go-ahead word or the act's verb must be present.
    """
    lowered = text.lower()
    if re.search(r"[^a-z\s,.!']", lowered):
        return False
    acts = {"merge": {"merge", "finish"}}.get(verb, {verb} if verb else set())
    words = RX_REPLY_WORD.findall(lowered)
    if not words or not all(w in BARE_CORE or w in BARE_FILLER or w in acts
                            for w in words):
        return False
    strong = [w for w in words if (w in BARE_CORE or w in acts)
              and (w not in BARE_ACK
                   or not {"thanks", "thank"} & set(words))]
    return bool(strong) and words != ["do"]


def released(target, after, goahead, verb=None, asks=()):
    """True when the member, after index *after*, went ahead with *target*.

    * typed or relayed words name its number with a go-ahead (a go-ahead
      word in an unnegated clause, or a clause that opens with the denied
      action's own verb, see ``_imperative``); a tapped option that does not
      decline is read the same way when its label names the number;
    * a tapped option whose label is a bare go-ahead, on a card whose
      question is a canonical ask naming *target*;
    * typed words that are a bare go-ahead, when the agent's latest
      delivered message before them came after the denial and ends with a
      canonical ask naming *target* (ai-config#6092).

    "Go ahead with" names no act, so it counts only when the member said
    nothing at all between the denial and the ask (or the tap): words in
    between may have declined this act, and then only the act's own verb
    ("Close ai-config PR 6260?") releases it.
    """
    num = target[1]

    def quiet(hi):
        return not any(after < g_at < hi for g_at, *_r in goahead)

    for at, kind, go_text, num_text in goahead:
        if at <= after:
            continue
        if kind == "tap":
            if _bare_go(go_text, verb) \
                    and _asks_for(target, verb, num_text, quiet(at)):
                return True
            continue
        if kind == "tapnum":
            # The label carries its own scope: "Retry close of #1631".
            if _names(num, go_text) and _is_go(go_text, verb):
                return True
            continue
        if _names(num, go_text):
            if _is_go(go_text, verb):
                return True
            continue
        if kind != "typed" or not _bare_go(go_text, verb):
            continue
        prior = [(i, t) for i, t in asks if i < at]
        if not prior:
            continue
        ask_at, ask = max(prior, key=lambda a: a[0])
        # The reply must be the member's first words after the ask: "no,
        # leave it" then "yes" may be confirming the decline.
        if any(ask_at < g_at < at for g_at, *_r in goahead):
            continue
        if ask_at > after and _asks_for(target, verb, ask, quiet(ask_at)):
            return True
    return False


def live_denial(target, denials, allowed, goahead, asks=()):
    """The (index, tool, target) denial that still blocks *target*, else None."""
    for at, tool, denied in sorted(denials, key=lambda d: d[0]):
        if not _same(target, denied):
            continue
        if any(i > at and _same(target, t) for i, t in allowed):
            continue
        if released(denied, at, goahead, denied[2], asks):
            continue
        return at, tool, denied
    return None


def deny(reason):
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}


def main() -> int:
    if _REMIND is None or _MERGE is None:
        return 0
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    tool = payload.get("tool_name") or payload.get("toolName") or ""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = payload.get("toolInput")
    try:
        mine = targets(tool, tool_input)
    except Exception:
        return 0
    if not mine:
        return 0
    path = payload.get("transcript_path") or ""
    if not path or not os.path.isfile(path):
        return 0
    try:
        denials, allowed, goahead, asks = scan(path)
    except Exception:
        return 0
    for target in mine:
        try:
            hit = live_denial(target, denials, allowed, goahead, asks)
        except Exception:
            return 0
        if hit:
            _at, was, denied = hit
            repo = denied[0] or target[0]
            if repo:  # drop a host prefix ("github.com/owner/repo")
                repo = "/".join(repo.split("/")[-2:])
            name = f"{repo}#{denied[1]}" if repo else f"#{denied[1]}"
            print(json.dumps(deny(DENY_TEXT.format(
                verb=denied[2], target=name, was=f"`{was}`", tool=tool,
                num=f"#{denied[1]}",
                ask=ASK_EXAMPLE.get(denied[2], "Go ahead with")))))
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

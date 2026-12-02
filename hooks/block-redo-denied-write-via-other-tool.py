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

A denial is live until one of two things:

  * the permission layer later let a call with the same target and verb
    through (the goal was reached, so a further write is a new action), or
  * a typed message from the user, after the denial, that names the number and
    carries a go-ahead word (retry, go ahead, proceed, do it, redo, try again,
    yes, approve, allow, ok to), or that opens a clause with the denied
    action's own verb ("post the agy verdict on gha 2115" for a comment,
    ai-config#5852), with or without "#". A negated clause ("don't retry
    1631") does not release it. Only a user-role text block counts: not a
    tool result, not the assistant's words, not a system reminder, and not a
    relayed message from another agent. A `<cited author="user">` entry in a
    relay counts, because the server copies the user's words into it.

  * a typed bare go-ahead ("go ahead", "yes", "do it", "daytb", "merge
    them", "finish both") answering an ask for the act on the number
    (ai-config#6092). The ask is the agent's most recent DELIVERED message
    to the user before the go-ahead: in a project thread, its last hearthbot
    `post_message` or `request_decision` whose result was not an error (a
    silent `edit_message` never counts); elsewhere, its last text block. It
    must come after the denial and hold a question naming the number and
    the act ("Merge #6260?", "Go ahead with ai-config#6260 and mlg#465?").
    The reply must hold no digit, no denied target's repo name and no
    narrowing word ("only", "just the", "first", "except"), so it answers
    exactly what was asked. A relayed `<cited>` entry answered whoever
    relayed it, so it never takes this path. Ezra had to type "go ahead with
    6260 and 465" to repeat an answer the ask already scoped (2026-12-02).

  * a tapped card option that is itself a go-ahead and narrows nothing, on
    a card whose question asks for the act on the number. A tap answers its
    own card only, never the latest message.

Only the member's own words in a project wake count: the body of the
`trust="principal"` message and `<cited author="user">` entries, not the
wake's ids and timestamps, which can hold any digit string. A tap counts only
as `scripts/lib/card_answer.py` reads it (verified, top level), and an option
that declines ("Hold", "No", "Not now") releases nothing even when the card's
question says "go ahead".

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
# A bare reply that holds any digit names its own scope ("go ahead with 42").
RX_ANY_DIGIT = re.compile(r"\d")
# A go-ahead that narrows the ask is not a go-ahead for all of it
# ("just the first", "only that one", "all but the gha one"), ai-config#6092.
RX_NARROWED = re.compile(
    r"\b(?:only|just\s+(?:the|one|that|this)|first|second|third|last|"
    r"one\s+of|either|except|but\s+not|all\s+but|other\s+than|"
    r"instead|unless|wait|hold|later)\b", re.IGNORECASE)
# The agent's own user-facing messages in a project thread. An edit is
# silent and changes an older message, so it is never the ask.
ASK_TOOLS = re.compile(r"\Amcp__hearthbot__(?:post_message|request_decision)\Z")
# Sentences of an ask; a dot inside a URL or a ref is not a boundary.
RX_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
RX_ASK_GO = r"go\s+ahead|proceed|retry|try\s+again"
# A project wake opens a prompt (or a line of one), never a mid-line mention.
RX_WAKE = re.compile(r"(?:\A|\n)\s*<wake\b", re.IGNORECASE)
RX_PRINCIPAL_BODY = re.compile(
    r'<message\b(?=[^>]*\bfrom="human")(?![^>]*\btrust="(?:relay|peer)")'
    r'[^>]*>(.*?)</message>', re.IGNORECASE | re.DOTALL)
RX_CITED_USER = re.compile(
    r'<cited\b(?=[^>]*\bauthor="user")[^>]*>(.*?)</cited>',
    re.IGNORECASE | re.DOTALL)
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
        "merge": r"merge|finish",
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
    r"|<note>.*?</note>"
    r"|<cited\b[^>]*author=\"(?!user\")[^\"]*\"[^>]*>.*?</cited>"
    r"|<message\b[^>]*trust=\"relay\"[^>]*>.*?</message>",
    re.IGNORECASE | re.DOTALL)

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
    "the user, sent after the denial, asked a question naming {num} and the "
    "act, such as \"{verb} {num}?\" (ai-config#6092). A "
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


def _member_words(prompt):
    """(own, cited): the member's own words in one user prompt, no tap wake.

    A project wake's attributes and system notes carry ids and timestamps
    with arbitrary digits, so only its human message bodies are *own*, and
    the `<cited author="user">` entries of relays are *cited*: the member's
    words, but an answer to whoever relayed them, not to this thread's ask.
    Plain prompts (the CLI) are kept whole as *own*, minus reminders and
    relayed agent text.
    """
    text = RX_TAP_WAKE.sub(" ", prompt)
    if not RX_WAKE.search(text):
        return RX_STRIP.sub(" ", text), ""
    own = [m.group(1) for m in RX_PRINCIPAL_BODY.finditer(text)]
    cited = [m.group(1)
             for m in RX_CITED_USER.finditer(RX_NOTE.sub(" ", text))]
    return (RX_STRIP.sub(" ", "\n".join(own)),
            RX_STRIP.sub(" ", "\n".join(cited)))


def _taps(prompt, cards):
    """[(option_text, card_text)] for each tap in *prompt* that does not decline.

    option_text is the tapped label and its consequence; card_text is the
    card's question and that consequence, where the number and act are named.
    """
    if card_answer is None:
        return []
    out = []
    for option, question, did, idx in card_answer.answers_in_prompt(prompt):
        if card_answer.DECLINE.match(option):
            continue
        consequence = ""
        opts = (cards.get(did) or {}).get("options") if did else None
        if isinstance(opts, list) and idx is not None and idx < len(opts) \
                and isinstance(opts[idx], dict) \
                and str(opts[idx].get("label") or "").strip() == option:
            consequence = str(opts[idx].get("consequence") or "")
        out.append((f"{option}. {consequence}".strip(),
                    f"{question}\n{consequence}".strip()))
    return out


def _ask_text(tool_input):
    """The user-visible words of a thread message or card the agent sent."""
    if not isinstance(tool_input, dict):
        return ""
    parts = [str(tool_input.get(k) or "") for k in ("text", "question")]
    options = tool_input.get("options")
    for opt in options if isinstance(options, list) else []:
        if isinstance(opt, dict):
            parts += [str(opt.get("label") or ""),
                      str(opt.get("consequence") or "")]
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
              tapped option and its consequence; num_text the card's
              question and that consequence)
    asks      [(index, text)] the agent's delivered messages to the user:
              thread posts and cards when the session has any, else its text
              blocks
    """
    uses, denials, allowed, goahead = {}, [], [], []
    thread_asks, text_asks, ask_calls = [], [], {}
    pending, cards = {}, {}

    def member(i, prompt):
        for go, num in _taps(prompt, cards):
            goahead.append((i, "tap", go, num))
        for kind, go, num in _words(*_member_words(prompt)):
            goahead.append((i, kind, go, num))

    for i, rec in enumerate(_MERGE._records(path)):
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        if card_answer is not None:
            card_answer.track_cards(rec, pending, cards)
        role = rec.get("type") or (rec.get("message") or {}).get("role")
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
                text_asks.append((i, b.get("text") or ""))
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


def _asks_for(num, verb, text):
    """True when a question in *text* names *num* and the denied act.

    The question is a sentence ending in "?" that names the number and
    either the act's own verb ("merge", "finish" for a merge) or a go-ahead
    phrase ("go ahead with #6260?"). A status line that merely mentions the
    number, or a question about another act on it ("post a comment on
    #6260?" for a denied merge), is not an ask for the act.
    """
    rx_verb = ACTION_VERBS.get(verb)
    verbs = rf"{rx_verb.pattern}|{RX_ASK_GO}" if rx_verb else RX_ASK_GO
    rx = re.compile(rf"\b(?:{verbs})\b", re.IGNORECASE)
    for sentence in RX_SENTENCE.split(text):
        sentence = sentence.strip().rstrip("*_)` ")
        if sentence.endswith("?") and _names(num, sentence) \
                and rx.search(sentence):
            return True
    return False


def _narrowed(text, repos):
    """True when a bare reply picks among the asked targets."""
    if RX_NARROWED.search(text) or RX_ANY_DIGIT.search(text):
        return True
    return any(re.search(rf"(?<![\w-]){re.escape(r)}(?![\w-])", text, re.I)
               for r in repos)


def released(num, after, goahead, verb=None, asks=(), denied_nums=(),
             repos=()):
    """True when the member, after index *after*, went ahead with *num*.

    Three ways, each checked against the member's own words:

    * typed or relayed words name *num* with a go-ahead (a go-ahead word in
      an unnegated clause, or a clause that opens with the denied action's
      own verb, see ``_imperative``);
    * a tapped option is itself a go-ahead and narrows nothing, on a card
      whose question asks for the act on *num* (``_asks_for``);
    * typed words are a bare go-ahead, holding no digit, no target's repo
      name and no narrowing word, and the agent's latest delivered message
      before them came after the denial and asks for the act on *num*
      (ai-config#6092). A relayed `<cited>` entry answered whoever relayed
      it, and a tap answered its own card, so neither takes this path.
    """
    for at, kind, go_text, num_text in goahead:
        if at <= after:
            continue
        if kind == "tap":
            if _names(num, num_text) and _asks_for(num, verb, num_text) \
                    and _is_go(go_text, verb) \
                    and not RX_NARROWED.search(go_text):
                return True
            continue
        if _names(num, go_text):
            if _is_go(go_text, verb):
                return True
            continue
        if kind != "typed" or not _is_go(go_text, verb) \
                or any(_names(n, go_text) for n in denied_nums) \
                or _narrowed(go_text, repos):
            continue
        prior = [(i, t) for i, t in asks if i < at]
        if not prior:
            continue
        ask_at, ask = max(prior, key=lambda a: a[0])
        if ask_at > after and _asks_for(num, verb, ask):
            return True
    return False


def live_denial(target, denials, allowed, goahead, asks=()):
    """The (index, tool, target) denial that still blocks *target*, else None."""
    denied_nums = {d[2][1] for d in denials}
    repos = {d[2][0].split("/")[-1] for d in denials if d[2][0]}
    for at, tool, denied in sorted(denials, key=lambda d: d[0]):
        if not _same(target, denied):
            continue
        if any(i > at and _same(target, t) for i, t in allowed):
            continue
        if released(denied[1], at, goahead, denied[2], asks, denied_nums,
                    repos):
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
        hit = live_denial(target, denials, allowed, goahead, asks)
        if hit:
            _at, was, denied = hit
            repo = denied[0] or target[0]
            name = f"{repo}#{denied[1]}" if repo else f"#{denied[1]}"
            print(json.dumps(deny(DENY_TEXT.format(
                verb=denied[2], target=name, was=f"`{was}`", tool=tool,
                num=f"#{denied[1]}"))))
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

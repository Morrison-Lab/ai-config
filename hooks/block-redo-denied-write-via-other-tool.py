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
    ai-config#5852), with or without "#". The number must be named, so "yes" alone does
    not release every standing denial, and a negated clause ("don't retry
    1631") does not release it. Only a user-role text block counts: not a
    tool result, not the assistant's words, not a system reminder, and not a
    relayed message from another agent. A `<cited author="user">` entry in a
    relay counts, because the server copies the user's words into it.

A denied MERGE is also released by a verified decision-card tap
(ai-config#6263), on the terms `tapped_merges` lists: the card was posted in
this transcript, the tapped label is "Merge it" (or just "Merge"), its
consequence is exactly "I merge <owner/repo#N>", and another option declines.
Before this, a thread whose fully clean infra merge the classifier refused had
no permitted way to get the typed go-ahead: the infra-ask hooks refused the
card and the message that would ask for it. Those hooks now call
`live_merge_denials` and allow an ask about a PR whose merge this session was
refused, so the one clean path is: no retry (this hook refuses even the
identical call), a message saying what was tried, then that card (or a fenced
typed line). `only_denied_named` sets the terms: every PR the ask names has a
live denial, it holds no blanket grant word, and no other number sits in a
sentence that asks.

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
    r"approved?|allow(?:ed)?|ok(?:ay)?\s+to|yes)\b", re.IGNORECASE)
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
    "A relayed description from another agent does not count.")
# realpath, not abspath: the plugin registers hooks through a symlinked path.
MERGE_PATH_MESSAGE = os.path.join(_HERE, "messages", "block-redo-denied-merge-path.md")
MERGE_PATH_FALLBACK = ("For a merge, ask on a \"Merge it\" card whose consequence "
                       "is \"I merge {target}\" (ai-config#6263).")


def merge_path_text(target):
    """The merge-specific tail of the deny text, read from hooks/messages/."""
    try:
        with open(MERGE_PATH_MESSAGE, encoding="utf-8") as fh:
            return " " + " ".join(fh.read().split()).format(target=target)
    except (OSError, KeyError, ValueError, IndexError):
        return " " + MERGE_PATH_FALLBACK.format(target=target)
RX_TAP_WAKE = re.compile(r"<wake\b[^>]*\breason\s*=\s*[\"']?decision-chosen", re.IGNORECASE)
RX_MERGE_LABEL = re.compile(r"\A\s*merge(?:\s+it)?[\s.]*\Z", re.IGNORECASE)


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


def _typed(text):
    """*text* without the parts the user did not type.

    A decision-card tap body (`Chose "<label>" on the decision card asking
    "<question>"`) is dropped too: the agent wrote the label and the question,
    so a question worded as a go-ahead ("Merge gha#2271?") must not release a
    denial when he taps "Hold it". Taps count only through `tapped_merges`,
    on its strict terms (ai-config#6263).
    """
    if RX_TAP_WAKE.search(text):
        # A tap wake is never typed words. Dropping the whole record, not just
        # the tap body inside it, means a question carrying its own
        # `</message>` cannot leak its tail into the typed text.
        return ""
    text = RX_STRIP.sub(" ", text)
    typed = getattr(_MERGE, "_typed_text", None)
    return typed(text) if typed else text


def scan(path):
    """Return (denials, allowed, goahead).

    denials   [(index, tool, target)] every classifier-denied write target
    allowed   [(index, target)] every write target the layer let through
    goahead   [(index, text)] every user-role text block, stripped
    """
    uses, denials, allowed, goahead = {}, [], [], []
    for i, rec in enumerate(_MERGE._records(path)):
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        role = rec.get("type") or (rec.get("message") or {}).get("role")
        content = (rec.get("message") or {}).get("content", rec.get("content"))
        if role in ("user", "USER_INPUT") and isinstance(content, str):
            goahead.append((i, _typed(content)))
            continue
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            kind = b.get("type")
            if kind == "tool_use":
                name = b.get("name") or ""
                hits = targets(name, b.get("input") or {})
                if hits:
                    uses[b.get("id")] = (i, name, hits)
            elif kind == "tool_result":
                seen = uses.get(b.get("tool_use_id"))
                if not seen:
                    continue
                at, name, hits = seen
                if _REMIND.is_classifier_denial(rec, b):
                    denials.extend((at, name, t) for t in hits)
                elif _REMIND.permitted(rec, b):
                    allowed.extend((at, t) for t in hits)
            elif kind == "text" and role in ("user", "USER_INPUT"):
                goahead.append((i, _typed(b.get("text") or "")))
    return denials, allowed, goahead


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


def released(num, after, goahead, verb=None):
    """True when a user text after index *after* names *num* with a go-ahead.

    A go-ahead is a go-ahead word in a clause with no negation, or a clause
    that opens with the denied action's own verb (see ``_imperative``).
    """
    rx_num = re.compile(rf"(?<!\d){num}(?!\d)")
    for at, text in goahead:
        if at <= after or not rx_num.search(text):
            continue
        for m in RX_GO.finditer(text):
            if not RX_NEGATED.search(_clause_before(text, m.start())):
                return True
        if verb and _imperative(text, verb):
            return True
    return False


def _card_options(cards, did, idx, option):
    """The tapped card's options when the tap matches its option at *idx*, else None."""
    card = cards.get(did) if did else None
    opts = card.get("options") if isinstance(card, dict) else None
    if not isinstance(opts, list) or idx is None or idx >= len(opts):
        return None
    if not all(isinstance(o, dict) for o in opts):
        return None
    if str(opts[idx].get("label") or "").strip() != option:
        return None
    return opts


def _tap_targets(opts, idx, option):
    """[(repo, number, "merge")] a tapped merge card names, or [] when it does not qualify."""
    if not RX_MERGE_LABEL.match(option):
        return []
    if not any(_MERGE._declines(o) for j, o in enumerate(opts) if j != idx):
        return []
    named = str(opts[idx].get("consequence") or "")
    if not _MERGE.RX_WAIVE_CONSEQUENCE.match(named):
        return []
    return [((m.group(1) or m.group(3)).lower(), int(m.group(2) or m.group(4)), "merge")
            for m in _MERGE.RX_CARD_PR.finditer(named)]


def tapped_merges(path):
    """[(index, (repo, number, "merge"))] for each verified tap asking to merge.

    A tap counts only when ALL of these hold (ai-config#6263):

    * `scripts/lib/card_answer.py` reads it as a verified tap in a user record
      or a queued human command, never in the agent's own words;
    * this transcript holds the `request_decision` call that posted the card,
      and the tapped label is that card's option at the tapped index;
    * the label is "Merge it" or "Merge" and nothing else;
    * its consequence is exactly "I merge <owner/repo#N>" (more refs joined
      by a comma or "and"), the waiver's fixed form, so no condition hides in it;
    * another option declines ("Hold it", "No", "Not now"), so he had a way
      to say no.

    The tap releases only this retry guard. It is not a merge grant: the mwc
    and checker gates still decide whether the merge may run.
    """
    ca = getattr(_MERGE, "card_answer", None)
    if ca is None:
        return []
    pending, cards, found = {}, {}, []
    for i, rec in enumerate(_MERGE._records(path)):
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        ca.track_cards(rec, pending, cards)
        role = rec.get("type") or (rec.get("message") or {}).get("role")
        if role not in ("user", "USER_INPUT", "attachment"):
            continue
        for option, _q, did, idx in ca.answers_in_prompt(ca.record_prompt(rec)):
            opts = _card_options(cards, did, idx, option)
            if opts is not None:
                found.extend((i, t) for t in _tap_targets(opts, idx, option))
    return found


def live_denial(target, denials, allowed, goahead, taps=()):
    """The (index, tool, target) denial that still blocks *target*, else None."""
    for at, tool, denied in sorted(denials, key=lambda d: d[0]):
        if not _same(target, denied):
            continue
        if any(i > at and _same(target, t) for i, t in allowed):
            continue
        if released(denied[1], at, goahead, denied[2]):
            continue
        # A tap names owner/repo#N, so it releases only a denial whose
        # repository is known and equal: a repo-less `gh pr merge N` denial
        # cannot say the tapped PR is the one refused.
        if denied[0] is not None and any(i > at and t == denied for i, t in taps):
            continue
        return at, tool, denied
    return None


def live_merge_denials(path):
    """{(repo or None, number)} of PR merges the classifier refused in this
    transcript that nothing has released yet.

    The infra-ask hooks (no-mwc-ask-for-infra-pr, no-merge-ask-in-post-message,
    handoff-ask-needs-why) call this to let a thread ask for the go-ahead the
    deny above requires (ai-config#6263). Returns an empty set on any trouble,
    so a sibling that cannot read the transcript keeps its own deny.
    """
    if _REMIND is None or _MERGE is None or simple_commands is None:
        return set()
    try:
        if not path or not os.path.isfile(path):
            return set()
        denials, allowed, goahead = scan(path)
        merges = [d for d in denials if d[2][2] == "merge"]
        if not merges:
            return set()
        taps = tapped_merges(path)
        return {(d[2][0], d[2][1]) for d in merges
                if live_denial(d[2], denials, allowed, goahead, taps)}
    except Exception:
        return set()


RX_PR_REF = re.compile(
    r"(?<![\w.-])(?:https?://)?(?:github\.com/)?([\w.-]+)/([\w.-]+)/(?:pull|pulls|issues)/(\d+)"
    r"|(?<![\w/.#-])(?:([\w.-]+)/)?([A-Za-z][\w.-]*)#(\d+)\b"
    r"|(?<![\w/.#-])(?:([\w.-]+)/)?([A-Za-z][\w.-]*)\s+(?:PR|pull request|issue)\s*#?(\d+)\b"
    r"|(?<![\w/.#-])(?:PR|pull request|issue)\s*#?(\d+)\b"
    r"|(?<![\w#/])#(\d+)\b", re.IGNORECASE)
# Words that can stand before "PR N" without naming a repository ("merge PR 45").
REPO_STOPWORDS = frozenset(
    "a an and another any merge my of on or other our that the this to your".split())


def _pr_ref_matches(text):
    """[(match, (owner or None, repo or None, number))] for each PR reference."""
    found = []
    for m in RX_PR_REF.finditer(text):
        g = m.groups()
        if g[2]:
            ref = (g[0].lower(), g[1].lower(), int(g[2]))
        elif g[5]:
            ref = (g[3].lower() if g[3] else None, g[4].lower(), int(g[5]))
        elif g[8]:
            repo = g[7].lower()
            if repo in REPO_STOPWORDS:
                ref = (None, None, int(g[8]))
            else:
                ref = (g[6].lower() if g[6] else None, repo, int(g[8]))
        else:
            ref = (None, None, int(g[9] or g[10]))
        found.append((m, ref))
    return found


def pr_refs(text):
    """[(owner or None, repo or None, number)] for each PR reference in *text*.

    Forms: a pull or issues URL (with or without github.com), `owner/repo#N`,
    `repo#N`, `repo PR N`, and a bare `#N` or `PR N` (owner and repo None).
    """
    return [ref for _, ref in _pr_ref_matches(text)]


def _ref_denied(ref, denied):
    """True when *ref* is one of the *denied* (repo or None, number) merges.

    A known repository must match by owner (when the ref names one) and short
    name. A denial with no repository (`gh pr merge 2271` with no -R) matches
    only a bare `#N`, since it cannot say which repository was refused.
    """
    owner, repo, num = ref
    for drepo, dnum in denied:
        if dnum != num:
            continue
        if drepo is None:
            if repo is None:
                return True
            continue
        downer, dname = drepo.split("/", 1)
        if repo is None:
            continue
        if repo == dname and owner in (None, downer):
            return True
    return False


# A blanket merge grant or a merge of more than the named PRs.
RX_BLANKET = re.compile(
    r"\b(?:mwc|maw|mwrs?|merge[- ]at[- ]will|merge[- ]when[- ](?:confident|ready))\b"
    r"|\b(?:every|all|the rest|remaining|other|ready)\b(?:\s+[\w-]+){0,2}?\s+"
    r"(?:prs?|pull requests?)\b"
    r"|\b(?:the rest|everything|all of them)\b", re.IGNORECASE)
RX_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
# A sentence that asks for something, as opposed to one reporting what was tried.
RX_ASK_SENTENCE = re.compile(
    r"\?\s*$|\b(?:go-?ahead|go ahead|can i|may i|ok(?:ay)? to|approve|permission"
    r"|please|let me|want me|shall i|should i|merge it)\b", re.IGNORECASE)
# Dates and clock times are numbers that name no PR.
RX_NOT_A_PR_NUMBER = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?|\b\d{1,2}:\d{2}\b")
# A standalone number of any length, which could name a PR in a form pr_refs
# does not parse ("macros 45"). A number touching a letter, as in a version
# (v3) or a hex SHA (f9863d1), is not matched.
RX_NUMBER = re.compile(r"(?<![\w.])\d+(?![\w])")


def only_denied_named(text, denied):
    """True when *text* asks about the *denied* merges and nothing else.

    It must name at least one PR, every PR it names (in any form pr_refs
    reads) must be denied, by repository and number, and it must hold no
    blanket grant word ("mwc", "merge-at-will", "every ready PR"). In each
    sentence that asks (a question, or "go-ahead", "please", "can I" and the
    like), every other number must also be a denied PR's number, once dates
    and times are set aside, so a PR in a form the parser misses
    cannot ride along (ai-config#6263). Sentences that report what was tried
    may hold any number: an HTTP status, a run id, a count.
    """
    if not denied or not isinstance(text, str) or RX_BLANKET.search(text):
        return False
    refs = pr_refs(text)
    if not refs or not all(_ref_denied(r, denied) for r in refs):
        return False
    numbers = {n for _, n in denied}
    for sentence in RX_SENTENCE_SPLIT.split(text):
        if not RX_ASK_SENTENCE.search(sentence):
            continue
        rest = sentence
        for m, _ in reversed(_pr_ref_matches(sentence)):
            rest = rest[:m.start()] + " " + rest[m.end():]
        rest = RX_NOT_A_PR_NUMBER.sub(" ", rest)
        if not all(int(m.group(0)) in numbers for m in RX_NUMBER.finditer(rest)):
            return False
    return True


def names_denied_merge(text, path):
    """True when *text* asks only about PRs with a live classifier merge denial."""
    if not isinstance(text, str) or not text:
        return False
    return only_denied_named(text, live_merge_denials(path))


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
        denials, allowed, goahead = scan(path)
        taps = tapped_merges(path) if any(
            d[2][2] == "merge" for d in denials) else []
    except Exception:
        return 0
    for target in mine:
        hit = live_denial(target, denials, allowed, goahead, taps)
        if hit:
            _at, was, denied = hit
            repo = denied[0] or target[0]
            name = f"{repo}#{denied[1]}" if repo else f"#{denied[1]}"
            text = DENY_TEXT.format(
                verb=denied[2], target=name, was=f"`{was}`", tool=tool,
                num=f"#{denied[1]}")
            if denied[2] == "merge":
                text += merge_path_text(name)
            print(json.dumps(deny(text)))
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

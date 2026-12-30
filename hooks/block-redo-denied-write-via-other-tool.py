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
    merge). A box rule or Stopping Point line after the question is skipped,
    and so is a "QUESTION" box tag before it. A question earlier in the message, a quoted one, or a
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

A denied MERGE is also released by a verified decision-card tap
(ai-config#6263), on the terms `tapped_merges` lists: the card was posted in
this transcript, the tapped label is "Merge it" (or just "Merge"), its
consequence is exactly "I merge <PR>" (its pull URL or owner/repo#N), and
another option declines.
Before this, a thread whose fully clean infra merge the classifier refused had
no permitted way to get the typed go-ahead: the infra-ask hooks refused the
card and the message that would ask for it. Those hooks now call
`is_denied_merge_card` and allow one card, in the fixed form `card_ref` reads
("Can I merge PR?", "Merge it" with "I merge PR", and a declining option,
where PR is the pull URL or owner/repo#N), about a PR whose merge this session was refused. So the one
clean path is: no retry (this hook refuses even the identical call), a message
reporting what was tried, then that card (or a fenced typed line). The fixed
form, not a reading of free text, is what keeps a second PR or a blanket grant
out of the ask. A denial with no repository (`gh pr merge N` in a checkout)
is matched by number in every repository, as before, and the card for that
number passes in whichever repository it names, since the hook cannot tell
which one gh meant. A tap releases only a retry that names the card's
repository (`--repo owner/repo`); a retry naming none stays refused. A tap
on either option answers the card, so the pass ends there: "Hold it" is not
an invitation to ask again.

ONE IDENTICAL RETRY FOR A ROUTINE MERGE-GATE COMMENT (ai-config#6372)
--------------------------------------------------------------------
`shared/workflow/ask-for-manual-approval.md` licenses one identical retry
after a classifier denial, and this hook refused it, so a comment the merge
gate requires waited on a typed line from Ezra. Measured 2026-12-02: the
classifier allowed an `Annotation dispositions for head <sha>:` comment on
ai-config#6367 and refused the same kind on ai-config#6369, and the thread
had to ask Ezra to type "comment on #6369, go ahead" ("fix the safety
check").

So a COMMENT retry is let through when every one of these holds
(`routine_retry_allowed`, `routine_gate_comment`, `routine_gate_body`):

  * it repeats a denied call exactly, matched by tool_use id: the same tool
    with the same input (for a shell call, all but its description and
    timeout);
  * that earlier call is the only identical attempt with a result (and no
    other identical call is awaiting one, which a marker file in the temp folder
    decides for calls sent together), and the classifier refused it. A second
    classifier denial, a person's "no" at the prompt, or a permission rule's refusal each spends the one retry, and the
    typed go-ahead is the only release again;
  * it posts a new comment on an issue or PR of a named `Morrison-Lab/*`
    repository on github.com, in one of three exact shapes and nothing else:
    `gh api repos/<repo>/issues/<n>/comments [-X POST] -f body=<B>` (or
    `--raw-field`; never `-F`, which fills `{owner}`-style placeholders the
    hook never sees), `gh pr|issue comment <n> -R <repo> -b <B>` (or
    `--body`; never `--body-file`, whose file can change between the denied
    call and the retry, or after this hook reads it), both through the Bash
    tool only, or the MCP add-issue-comment call with only owner, repo, an
    int issue_number and body, its owner/repo a plain repo name. Outside its
    quotes the command holds only plain words (`RX_PLAIN_SHELL`), so a
    variable, stdin, a heredoc, a redirection, a glob, a brace expansion, a
    command substitution, a backslash or a second command gets no exemption,
    and neither does another flag or field or an environment prefix;
  * the body is printable ASCII (plus dashes, curly quotes, an ellipsis and
    a right arrow; CRLF is read as LF), its first line is one of the three
    fixed headers the merge gate reads, `Annotation dispositions for head
    <sha>:` (fully-clean.md), ``Rebuttals for model `<model>` on head <sha>:``
    (ai-config#6046), or `## Cross-harness review (OpenCode <model>) of
    <sha>` (or `(Ollama Cloud <model>)`: the free-model read envelope of
    delegate-to-opencode, refused on lds#3566 on 2026-12-02), and it ends with
    exactly the disclosure marker, optionally followed by exactly the harness
    footer `_Generated by [Claude Code](https://claude.ai/code)_`;
  * the text before that tail holds no math, no fenced block tagged outside
    `RX_FENCE_OK` (GitHub renders `math`, `mermaid`), no link but a plain
    URL with no title, no `]:`, task box or `#L<n>` (`RX_MATH`,
    `RX_OTHER_LINK`, `RX_LINK_REF_DEF`); and, code spans included, no
    mention (an `@` but a version, sha, `@main` or `@master` ref), raw
    HTML, HTML entity, or `@claude` (`RX_ACTS_HTML`);
  * read with emphasis as spaces, as nothing, and with link destinations
    and all punctuation removed ("y[](https://x)es", "Gr-anted"), it holds
    no word of approval, consent, waiver, grant, blessing, assent ("yes",
    "accepted", "ACK") or merge grant (a few also with spaces removed,
    `JOINED_GRANT_WORDS`), emoji shortcode (":shipit:"), merge, land, ship
    or squash verb outside a compound naming a thing ("merging main"), role
    ("maintainer", "PI", "the owner said", "Dr.", "the user"), slash
    command, gh placeholder or image (`RX_ACTS_FOR_SOMEONE`); nor any
    maintainer's login or name, split or inside a longer token ("E-z-r-a",
    "xezra"; logins from config, an unreadable config refusing; names from
    `MAINTAINER_NAMES`, default "ezra,morrison,douglas,doug"; the org name
    `Morrison-Lab` read out first). That stops a report of the maintainer's
    word ("Ezra wrote: yes"); another person's name is not checked. In the
    cross-harness envelope, the model's own verdict line is left out of the
    word test. The words are a closed list, so a synonym it lacks reaches
    the classifier, which judges every retry; the shape checks are what the
    hook guarantees, and a refused body goes back to the typed go-ahead.

`GH_HOST` and `GH_REPO` are read from the hook's own environment, not the
Bash tool's profile; the retry must still name the same lab target.

The retry still goes to the classifier, which decides it afresh: this lets
the policy's one sample happen, and allows nothing the classifier refuses.
A review, a close, an edit and a merge get no such retry, and neither does a
switch to another tool.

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
import hashlib
import json
import os
import re
import shlex
import sys
import tempfile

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
    r"approved?|allow(?:ed)?|ok(?:ay)?\s+to|yes|daytb[sa]?|"
    r"do\s+as\s+you\s+think\s+best)\b", re.IGNORECASE)
# A bare go-ahead: a whole reply made only of these words (ai-config#6092).
BARE_CORE = frozenset(
    "yes yep yeah y ok okay sure go do daytb daytbs daytba proceed retry try redo approve "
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
# The box tag shared/writing/tag-chat-output.md puts before a question
# (ai-config#6727): "(red question mark) **QUESTION** ---".
RX_ASK_TAG = re.compile(chr(0x2753) + r" \*\*QUESTION\*\*(?: ---|:)? ")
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
ASK_ONCE = "Tell the user what was denied and ask for a go-ahead, once. "
MERGE_PATH_MESSAGE = os.path.join(_HERE, "messages", "block-redo-denied-merge-path.md")
MERGE_PATH_FALLBACK = ("For a merge, ask on a \"Merge it\" card whose consequence "
                       "is \"I merge {target}\" (ai-config#6263).")


REPOLESS_MESSAGE = os.path.join(_HERE, "messages", "block-redo-denied-merge-repoless.md")
ANSWERED_MESSAGE = os.path.join(_HERE, "messages", "block-redo-denied-merge-answered.md")
NEAR_MISS_MESSAGE = os.path.join(_HERE, "messages", "block-redo-denied-merge-near-miss.md")


def merge_path_text(target, message=MERGE_PATH_MESSAGE):
    """A merge-specific tail of the deny text, read from hooks/messages/."""
    try:
        with open(message, encoding="utf-8") as fh:
            return " " + " ".join(fh.read().split()).format(target=target)
    except (OSError, KeyError, ValueError, IndexError):
        return " " + MERGE_PATH_FALLBACK.format(target=target)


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
                    # The merge gate reads only ASCII digits. Other digits
                    # must not hide a retry of the same write from this one.
                    elif tok.isdecimal() and not tok.isascii():
                        num = int(tok)
            if num is None:
                continue
            # gh takes `-R [HOST/]OWNER/REPO`, and the MCP tools name no host
            # (ai-config#6356).
            repo = "/".join(repo.lower().split("/")[-2:]) if repo else None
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
    # A tap body a record carries outside a wake is the agent's label and
    # question, never typed words; taps count only as `_taps` reads them.
    typed = getattr(_MERGE, "_typed_text", None) or (lambda t: t)
    return (typed(RX_STRIP.sub(" ", "\n".join(own))),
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
    line = RX_ASK_TAG.sub("", line.strip(), count=1)
    parts = re.split(r"(?<=[.!?:])\s+", line)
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
    found = [((m.group(1) or m.group(3)).lower(), int(m.group(2) or m.group(4)), "merge")
             for m in _MERGE.RX_CARD_PR.finditer(named)]
    # One PR per tap: a consequence naming several releases none of them.
    return found if len(found) == 1 else []


def tapped_merges(path):
    """[(index, (repo, number, "merge"))] for each verified tap asking to merge.

    A tap counts only when ALL of these hold (ai-config#6263):

    * `scripts/lib/card_answer.py` reads it as a verified tap in a user record
      or a queued human command, never in the agent's own words;
    * this transcript holds the `request_decision` call that posted the card,
      and the tapped label is that card's option at the tapped index;
    * the label is "Merge it" or "Merge" and nothing else;
    * its consequence is exactly "I merge <PR>", PR being its pull URL or
      owner/repo#N, the waiver's fixed form naming one PR, so no condition
      and no second PR hides in it;
    * another option declines ("Hold it", "No", "Not now"), so he had a way
      to say no;
    * the card is in the fixed form `card_ref` reads, for that same PR, so
      its question cannot ask about another PR or a blanket grant.

    The tap releases only this retry guard. It is not a merge grant: the mwc
    and checker gates still decide whether the merge may run.
    """
    found = []
    for i, card, idx, option in _card_taps(path):
        ref = card_ref(card)
        found.extend((i, t) for t in _tap_targets(card["options"], idx, option)
                     if ref and ref == t[:2])
    return found


def answered_cards(path):
    """[(index, (repo, number))] for each verified tap, on any option, of a
    fixed-form card (`card_ref`). The ask hooks end the card's pass there."""
    found = []
    for i, card, _idx, _option in _card_taps(path):
        ref = card_ref(card)
        if ref:
            found.append((i, ref))
    return found


def _last_answer(path, at, denied):
    """((repo, number), merged) for the last verified tap, after the denial
    at index *at*, on a fixed-form card for the denied PR; None if none.
    *merged* is True when the tapped label is "Merge it", at either index,
    since `card_ref` accepts the options in either order."""
    last = None
    for i, card, _idx, option in _card_taps(path):
        ref = card_ref(card)
        if (ref and i > at and ref[1] == denied[1]
                and denied[0] in (None, ref[0])):
            last = (ref, bool(RX_MERGE_LABEL.match(str(option or ""))))
    return last


def _card_taps(path):
    """[(index, card, idx, option)] for each verified tap on a card posted in
    this transcript, read by `scripts/lib/card_answer.py`, never from the
    agent's own words."""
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
            if _card_options(cards, did, idx, option) is not None:
                found.append((i, cards[did], idx, option))
    return found


def _tap_matches(tap, denied, target, retry=True):
    """True when a tapped (repo, number, verb) releases *denied* for *target*.

    A retry is released only when it names the tapped card's repository
    itself (`--repo`, the API path, the MCP owner and repo). A retry that
    names none (a bare `gh pr merge N`, a `cd`, GH_REPO, or a pull URL this
    hook does not parse) has no repository to compare, and no tap releases
    it, since gh could resolve it to any repository's #N. A denial whose
    repository is unknown is released by a tap on a card for that number,
    for a retry naming the card's repository. For the ask hooks (*retry*
    False) a tap on the card answered the ask.
    """
    if tap[1:] != denied[1:]:
        return False
    if denied[0] is not None and tap[0] != denied[0]:
        return False
    if not retry:
        return True
    return target[0] is not None and tap[0] == target[0]


def live_denial(target, denials, allowed, goahead, asks=(), taps=(),
                retry=True):
    """The (index, tool, target) denial that still blocks *target*, else None."""
    for at, tool, denied in sorted(denials, key=lambda d: d[0]):
        if not _same(target, denied):
            continue
        if any(i > at and _same(target, t) for i, t in allowed):
            continue
        if released(denied, at, goahead, denied[2], asks):
            continue
        # A tap after the denial on a card for the same PR releases it; for a
        # denial with no repository, only a retry naming the card's repository.
        if any(i > at and _tap_matches(t, denied, target, retry) for i, t in taps):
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
        denials, allowed, goahead, asks = scan(path)
        merges = [d for d in denials if d[2][2] == "merge"]
        if not merges:
            return set()
        taps = tapped_merges(path)
        answered = answered_cards(path)
        live = set()
        for at, _tool, d in merges:
            if not live_denial(d, denials, allowed, goahead, asks, taps,
                               retry=False):
                continue
            # A tap on either option answers the one card: after "Hold it"
            # the thread does not ask again.
            if any(i > at and ref[1] == d[1] and d[0] in (None, ref[0])
                   for i, ref in answered):
                continue
            live.add((d[0], d[1]))
        return live
    except Exception:
        return set()


# The one ask a refused merge may make (ai-config#6263): a decision card with
# exactly this question and exactly two options, "Merge it" with the fixed
# consequence and one that declines. Free text is not read for riders: a fixed
# shape cannot carry a second PR, a blanket grant or a condition.
# The PR is named by its pull URL, which no-bare-repo-ref accepts on a card, or
# as owner/repo#N.
_ASK_PR = (r"(?:(?:https?://)?github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)"
           r"|([\w.-]+/[\w.-]+)#(\d+))")
RX_ASK_QUESTION = re.compile(
    r"\A\s*(?:Can|May) I merge " + _ASK_PR + r"\s*\?\s*\Z", re.IGNORECASE)
RX_ASK_CONSEQUENCE = re.compile(
    r"\A\s*I merge " + _ASK_PR + r"\s*\.?\s*\Z", re.IGNORECASE)
# The card may carry only these keys, and each option only a label and a
# consequence, so nothing rides in a field no check reads.
# `update_type` labels the card for the app, which requires it, and may hold only
# one of the app's own values.
CARD_KEYS = frozenset({"question", "options", "recommended", "reason", "context", "update_type"})
UPDATE_TYPES = frozenset({"progress", "result", "ready", "needs_you"})
OPTION_KEYS = frozenset({"label", "consequence"})
# The reason and context, and the declining option, may explain, but hold no
# number, no PR word, no merge or landing verb and no word of scope, so they
# cannot name a second PR, ask for several, or grant a blanket or standing
# merge. "It is fully clean at head f9863d1." is fine: the digits of a short
# SHA sit inside a word. The tap releases only the named PR whatever the text
# says, so this keeps the card honest rather than guarding the merge.
RX_NAMES_A_PR = re.compile(
    r"#\d|/pull/\d|/issues/\d|[\w.-]+/[\w.-]+#\d|\b\d+\b"
    r"|\b(?:PRs?|pull requests?|merg(?:e|es|ed|ing)|land(?:s|ed|ing)?|ships?|shipping"
    r"|push(?:es|ed|ing)?|squash(?:es|ed|ing)?"
    r"|always|every\w*|all|any\w*|rest|remaining|future|others?|also|too)\b"
    r"|\b(?:mwc|maw|mwrs?|merge[- ]at[- ]will|merge[- ]when[- ](?:confident|ready))\b",
    re.IGNORECASE)


def _ask_ref(match):
    """(owner/repo, number) from an RX_ASK_QUESTION or RX_ASK_CONSEQUENCE match."""
    repo = match.group(1) or match.group(3)
    return repo.lower(), int(match.group(2) or match.group(4))


def card_ref(card):
    """(owner/repo, number) a card asks to merge in the fixed form, else None.

    The question is exactly "Can I merge PR?" (or "May I"), where PR is the
    pull URL https://github.com/owner/repo/pull/N or owner/repo#N; the
    options are exactly two: "Merge it" (or "Merge") with the consequence
    "I merge PR" for the same PR, and one that declines; and no other text
    field holds a number, a PR word or a merge verb (RX_NAMES_A_PR).
    """
    if not isinstance(card, dict):
        return None
    q = RX_ASK_QUESTION.match(str(card.get("question") or ""))
    opts = card.get("options")
    if not q or not isinstance(opts, list) or len(opts) != 2:
        return None
    if not set(card) <= CARD_KEYS:
        return None
    if not all(isinstance(o, dict) and set(o) <= OPTION_KEYS for o in opts):
        return None
    if not isinstance(card.get("recommended", 0), int):
        return None
    if str(card.get("update_type", "needs_you")) not in UPDATE_TYPES:
        return None
    if not all(isinstance(card.get(k) or "", str) for k in ("reason", "context")):
        return None
    ref = _ask_ref(q)
    merge = [o for o in opts if RX_MERGE_LABEL.match(str(o.get("label") or ""))]
    if len(merge) != 1:
        return None
    c = RX_ASK_CONSEQUENCE.match(str(merge[0].get("consequence") or ""))
    if not c or _ask_ref(c) != ref:
        return None
    other = opts[1] if merge[0] is opts[0] else opts[0]
    if not _MERGE._declines(other) or RX_NAMES_A_PR.search(
            " ".join(str(other.get(k) or "") for k in ("label", "consequence"))):
        return None
    for key, value in card.items():
        if key in ("question", "options"):
            continue
        if isinstance(value, str) and RX_NAMES_A_PR.search(value):
            return None
    return ref


def _ref_is_denied(ref, denied):
    """True when *ref* (owner/repo, number) has a live denial in *denied*.

    A denial with no repository (`gh pr merge N` in a checkout) matches by
    number, since the card names the repository the denial could not.
    """
    return ref in denied or (None, ref[1]) in denied


def is_denied_merge_card(card, path):
    """True when *card* is the fixed-form ask about a PR whose merge has a live
    classifier denial in the transcript at *path*.

    no-mwc-ask-for-infra-pr, no-merge-ask-in-post-message and
    handoff-ask-needs-why allow exactly this card (ai-config#6263). A message
    gets no such exemption: it reports what was refused and what was tried,
    and the card asks.
    """
    try:
        ref = card_ref(card)
        return bool(ref) and _ref_is_denied(ref, live_merge_denials(path))
    except Exception:
        return False


def denied_merge_note(path, text=""):
    """Text an ask hook appends to its refusal of *text* while a merge denial
    of a PR that *text* names is live.

    A card that misses the fixed form by one token is refused by the ask
    hooks, whose own text says to merge under the grant, which the retry
    guard refuses: the deadlock again (ai-config#6263). This note points at
    the fixed card for each refused PR the text names by number. Empty when
    the text names none.
    """
    try:
        live = sorted(live_merge_denials(path), key=str)
    except Exception:
        return ""
    named = {int(n) for n in re.findall(r"\d+", str(text or ""))}
    return "".join(
        merge_path_text(f"https://github.com/{repo or 'OWNER/REPO'}/pull/{num}",
                        NEAR_MISS_MESSAGE)
        for repo, num in live if num in named)


# --- ai-config#6372: one identical retry of a routine gate comment ---

LAB_OWNER = "morrison-lab"
# The three fixed headers the merge gate reads, as the body's first line:
# check-pr-fully-clean.py's DISPOSITION_MARKER and _RELAY_REBUTTAL_HEADER_RE,
# and delegate-to-opencode's cross-harness envelope (refused on lds#3566).
RX_GATE_HEADER = re.compile(
    r"\A(?:(?:Annotation dispositions for head [0-9a-f]{7,40}"
    r"|Rebuttals for model `[A-Za-z0-9][\w.:/-]*` on head [0-9a-f]{7,40}):"
    r"|## Cross-harness review \((?:OpenCode|Ollama Cloud) [A-Za-z0-9][\w.:/-]*\)"
    r" of [0-9a-f]{7,40})\n")
# The body ends with exactly this marker, optionally followed by exactly the
# harness footer, and nothing after either (require-agent-disclosure.py).
GATE_MARKER = "_Posted by Claude Code (AI agent) --- not written by a human._"
RX_GATE_TAIL = re.compile(
    r"\n\n" + re.escape(GATE_MARKER)
    + r"(?:\n\n---\n_Generated by \[Claude Code\]\(https://claude\.ai/code\)_)?\n*\Z")
# What a routine record never needs (the docstring lists it). Ordinary
# disposition wording passes ("Lintr wants", "CI confirmed", "code_owners").
_ACTS_STEMS = (r"approv|consent|(?<!un)authori[sz](?!ation)|waiv|endors|bless"
               r"|green[- ]?l(?:it|ight)")
# "permit" in any form, and "permission" only as a grant ("permission to
# merge", "has permission", "permission: given"), not as a setting ("write
# permission: added it").
_ACTS_PERMIT = (r"\bpermit(?:s|ted)?\b"
                r"|\bpermission(?:\s+(?:to|for)\b|[\s:]+(?:given|granted|yes|ok)\b)"
                r"|\b(?:with|has|have|had|gave|give|given|got|get|gets|granted)"
                r"\s+(?:\w+\s+)?permission\b")
_ACTS_WORDS = "|".join((
    r"grant(?:s|ed|ing)?|ok'?e?d|okay(?:ed)?|sign(?:s|ed)?[- ]?off",
    r"lgtm|go[- ]ahead|ship it|mwc|maw|mwrs?|daytb[sa]?|difm|thumbsup",
    r"merge[- ]at[- ]will|merge[- ]when[- ](?:confident|ready)",
    r"(?:ready|safe|good|free|fine|ok|cleared) (?:to|for) (?:merg\w*|land\w*|ship\w*)",
    r"(?:merge|land|ship) (?:it|this|now|away|when|once)|please (?:merge|land|ship)",
    r"can (?:be )?(?:merged?|land(?:ed)?|ship(?:ped)?)",
    r"proceed(?:s|ed|ing)? (?:with|to) (?:the )?(?:merg\w*|land\w*|ship\w*)",
    r"go (?:merge|land|ship)|(?:merg|land|shipp)ing is (?:fine|ok|okay|good|safe)",
    r"(?:merge|land|ship) is (?:fine|ok|okay|good|safe)",
    r"on (?:\w+'?s? )?behalf|agreed|maintainers?|lab head",
    # The owner as a role; only "owner token", a credential, passes.
    r"owners?(?! tokens?\b)",
    # Assent ("the professor said yes", "OK by the boss", "OK to proceed"),
    # and speakers that stand for the maintainer ("the user confirmed").
    r"yes|allow(?:s|ed|ing)?|(?:ok|okay|fine|good) (?:by|with)|boss",
    r"proceed(?:s|ed|ing)?",
    r"accept(?:s|ed|ing)?|sanction\w*|ack|sure|cleared by|go for it|push it through",
    # Not inside a compound or a path ("user-facing", "wire-user-config").
    r"(?<![-./])(?:users?|humans?|requesters?)(?![-./])",
))
# A title ("Dr. M"), outside the word group because "." ends no word; a
# GitHub emoji shortcode (":shipit:", ":+1:"), any of which can carry a
# grant; and a squash, which is a merge.
_ACTS_TITLE_EMOJI = (r"\b(?:dr|prof)\.|:[a-z][a-z0-9_+-]*:|:\+1:"
                     r"|\bsquash(?:es|ed|ing)?\b")
# Any merge, land or ship verb, whatever surrounds it ("Merge after CI",
# "You may merge", "Merge-ready"), except in a compound that names a thing
# rather than asks for an act ("merging main", "merge-tree", "merge
# conflict"); any other use falls back to the typed go-ahead.
RX_MERGE_COMPOUND = re.compile(
    r"\bmerg\w*[ -](?:main|master|base|tree|commits?|conflicts?|queue)\b", re.IGNORECASE)
_ACTS_MERGE = (r"\b(?:merg(?:e|ed|es|ing)|land(?:s|ed|ing)?|ship(?:s|ped|ping)?)\b"
               r"(?![ -](?:main|master|base|tree|commits?|conflicts?|queue)\b)")
# Grant words matched with every separator removed, over the whole record,
# so a spaced or dotted spelling ("Ap-proved", "L.G.T.M.", "m-w-c") or one
# split over a soft line break is still found. "merge" is matched after the
# compounds are read out, so "emergency" refuses too.
JOINED_GRANT_WORDS = ("approv", "lgtm", "mwc", "mwrs", "daytb", "difm", "waiv", "merge")
# A PI, in capitals only: "pi" in lower case is the number.
_ACTS_PI = r"(?-i:\bPIs?\b)"
_ACTS_SLASH = (r"(?m:^[ \t>]*(?:[-*+][ \t]+|\d+[.)][ \t]+)?(?:\[[ xX]\][ \t]+)?"
               r"/[A-Za-z][\w-]*(?![\w/-]|\.[\w/]))")
# A bare merge imperative ending a line or a list item: "merge.",
# "Nobody objects, merge." (Claude review of 915e86c3).
_ACTS_BARE_MERGE = (r"(?m:(?:^[ \t>]*(?:[-*+][ \t]+)?|[,;:][ \t]*)"
                    r"(?:merge|land|ship)(?:[ \t]+(?:it|this|now))?[.!]?[ \t]*$)")
RX_ACTS_FOR_SOMEONE = re.compile("|".join((
    _ACTS_STEMS, _ACTS_PERMIT, r"\b(?:" + _ACTS_WORDS + r")\b", _ACTS_PI, _ACTS_MERGE, _ACTS_TITLE_EMOJI,
    r"\+1|\{(?:owner|repo|branch)\}|:(?:owner|repo|branch)\b",
    r"!\[", _ACTS_SLASH, _ACTS_BARE_MERGE)), re.IGNORECASE)
# Raw HTML, an HTML entity (either can hide or spell any of the above) and a
# mention, matched everywhere, code spans included: no regex finds code
# spans as CommonMark does, so `@param` in backticks refuses too.
RX_ACTS_HTML = re.compile(r"<(?!https?://)[A-Za-z/!?]|&(?:#|[A-Za-z]\w*;)|@")
RX_NON_WORD = re.compile(r"[^A-Za-z0-9\s]")
# The one link allowed: a plain URL with no title. No regex reads every
# CommonMark destination or definition, so any other `](` refuses, as do `]:`
# (a definition), a task box (unfurls a title) and `#L<n>` (embeds lines).
RX_LINK_TARGET = re.compile(r"\]\(https?://[^\s()<>'\"\\`]*\)")
RX_OTHER_LINK = re.compile(r"\]\((?!https?://[^\s()<>'\"\\`]*\))")
RX_LINK_REF_DEF = re.compile(r"\]:|\[[ xX]\]|#L\d")
RX_MATH = re.compile(r"\$(?:[^\n]|\n(?![ \t>]*\n))*\$")
# A fence's info string, wherever the fence opens (a list item included):
# only plain code languages pass, since GitHub renders `math`, `mermaid`
# (whose labels decode `#121;`), `geojson` and others as something else.
RX_FENCE_INFO = re.compile(r"(?:`{3,}|~{3,})[ \t]*([^\s`]*)")
RX_FENCE_OK = frozenset(("", "text", "console", "bash", "sh", "python", "r", "json", "yaml", "diff"))
# Markdown emphasis marks; an intraword underscore is not one (`code_owners`).
RX_EMPHASIS = re.compile(r"[*~]|(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])")
# A verdict line of a free-model read in the cross-harness envelope, which
# quotes the model's own verdict ("### Verdict: Ready for merge"); it is a
# model's reading, not anyone's grant, so it is left out of the word test.
RX_ENVELOPE_VERDICT = re.compile(
    r"(?im)^[ \t]*(?:#{1,6}[ \t]+)?verdict:[ \t]*(?:\*\*)?"
    r"(?:clean|ready for merge|changes requested|not[ _]clean)(?:\*\*)?[ \t]*$")
# The maintainers' names, refused in any case wherever they appear: a
# routine record states findings, not who said what about them, and the
# surname counts. `MAINTAINER_NAMES` (comma-separated) overrides the default.
DEFAULT_MAINTAINER_NAMES = "ezra,morrison,douglas,doug"
# An action ref is not a mention: `uses: actions/checkout@v4`,
# `actions/checkout@main`, `foo@1.2.3`, `name@0123abc`. Any other `@` refuses:
# a workflow's `contains(body, '@agy')` fires on `x/y@agy` too.
RX_ACTION_PIN = re.compile(r"(?<=[A-Za-z0-9])@(?:v?\d[\w.-]*|[0-9a-f]{7,40})\b")
RX_ACTION_REF = re.compile(r"(?<=[A-Za-z0-9])@(?:main|master)(?=[\s`'\",;:)]|\Z)")
RX_ACTION_PATH = re.compile(r"[\w.-]+/[\w.-]+\Z")
# Printable ASCII plus the typographic marks agents write (dashes, curly
# quotes, an ellipsis, a right arrow); anything else, a homoglyph included, refuses.
RX_BODY_CHARS = re.compile(
    "\\A[\\x20-\\x7e\\n\\u2013\\u2014\\u2018\\u2019\\u201c\\u201d\\u2026\\u2192]*\\Z")
RX_REPO_NAME = r"(?!\.{1,2}(?:/|\Z))[A-Za-z0-9._-]+"
RX_REPO = re.compile(r"\A(" + LAB_OWNER + "/" + RX_REPO_NAME + r")\Z", re.IGNORECASE)
RX_API_ENDPOINT = re.compile(
    r"\A/?repos/(" + LAB_OWNER + "/" + RX_REPO_NAME + r")/issues/(\d+)/comments\Z",
    re.IGNORECASE)
# What may stand outside quotes in a gate-comment post: the words of
# `gh api repos/<owner>/<repo>/issues/<n>/comments -X POST -f body=...` and
# `gh pr comment <n> -R <owner>/<repo> -b ...`, and blanks. Nothing the shell
# treats as syntax (`<>|&;(){}[]*?~!#`).
RX_PLAIN_SHELL = re.compile(r"[A-Za-z0-9 \t\n_./:=,+%@-]")


def _opaque_shell(command):
    """True when *command* expands or redirects text this hook cannot see.

    A `$` or a backquote expands outside single quotes, and `<<` opens a
    heredoc outside any quotes. Inside single quotes all three are literal,
    which is how a rebuttal header's backquoted model name arrives.
    Outside quotes only plain word characters pass (`RX_PLAIN_SHELL`):
    a redirection (`>x` glued into the quoted body), a glob, a brace
    expansion, a `;`, `|` or `&`, or a comment each change what gh receives
    without changing shlex's reading (fifth adversarial review of caea3ad9).
    """
    quote = None
    for ch in command:
        if quote == "'":
            quote = None if ch == "'" else quote
            continue
        if ch in "\\$`":
            return True
        if quote == '"':
            quote = None if ch == '"' else quote
            continue
        if ch in "'\"":
            quote = ch
        elif not RX_PLAIN_SHELL.match(ch):
            return True
    return quote is not None


def _pairs(args):
    """[(flag, value)] for an argv made only of `flag value` pairs, else None."""
    if len(args) % 2:
        return None
    return [(args[i], args[i + 1]) for i in range(0, len(args), 2)]


def _api_post(args):
    """(repo, number, body) for exactly `gh api <endpoint> -X POST -f body=<B>`.

    The tokens may come in any order, and nothing else is accepted: no other
    field, no `-F` (it fills `{owner}`-style placeholders the hook never
    sees), no `--hostname`, no `--input`, no short flag stuck to its value.
    """
    endpoints = [a for a in args if RX_API_ENDPOINT.match(a)]
    if len(endpoints) != 1:
        return None
    rest = list(args)
    rest.remove(endpoints[0])
    pairs = _pairs(rest)
    if pairs is None:
        return None
    method, bodies = None, []
    for flag, value in pairs:
        if flag in ("-X", "--method") and value.upper() == "POST" and method is None:
            method = "POST"
        elif flag in ("-f", "--raw-field") and value.startswith("body="):
            bodies.append(value[len("body="):])
        else:
            return None
    if method != "POST" and method is not None or len(bodies) != 1:
        return None
    m = RX_API_ENDPOINT.match(endpoints[0])
    return m.group(1).lower(), int(m.group(2)), bodies[0]


def _comment_post(args, repo):
    """(repo, number, body) for exactly `gh pr|issue comment N -R repo -b <B>`,
    else None.

    The body is inline only. A `--body-file` retry names the same path as the
    denied call but can carry a different body, and gh reads the file after
    this hook has (third adversarial review).
    """
    # ASCII digits only: Python reads `６３６９` as 6369, and gh reads it as a
    # branch name (fifth adversarial review).
    if not args or not (args[0].isascii() and args[0].isdigit()):
        return None
    pairs = _pairs(args[1:])
    if pairs is None:
        return None
    bodies = []
    for flag, value in pairs:
        if flag in ("-R", "--repo") and repo is None:
            repo = value
        elif flag in ("-b", "--body"):
            bodies.append(value)
        else:
            return None
    m = RX_REPO.match(repo or "")
    if not m or len(bodies) != 1:
        return None
    return m.group(1).lower(), int(args[0]), bodies[0]


def _shell_post(command):
    """(repo, number, body) when *command* is exactly one readable gh comment
    post of the two shapes above, else None.

    `simple_commands` only counts the commands: it turns every newline into
    `;`, quoted ones included (ai-config#6374), so shlex reads the argv.
    """
    if not command or _opaque_shell(command):
        return None
    argvs = simple_commands(command)
    if not argvs or len(argvs) != 1:
        return None
    argv = _bash_words(command)
    if not argv or argv[0] != "gh":
        return None
    if argv[1:2] == ["api"]:
        return _api_post(argv[2:])
    if argv[1:3] in (["pr", "comment"], ["issue", "comment"]):
        return _comment_post(argv[3:], None)
    return None


def _bash_words(command):
    """*command*'s words as bash splits them, or None.

    shlex's default whitespace also splits on a carriage return, form feed
    and vertical tab, which bash keeps inside a word, so the argv this hook
    checked was not the one gh received (fifth adversarial review). Splitting
    on bash's own blank characters keeps them in the word, where they fail
    the shape checks.
    """
    lexer = shlex.shlex(command, posix=True)
    lexer.whitespace = " \t\n"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError:
        return None


def routine_gate_body(body):
    """True when *body* is a routine merge-gate record and nothing more."""
    if not isinstance(body, str):
        return False
    body = body.replace("\r\n", "\n")
    if not RX_BODY_CHARS.match(body) or not RX_GATE_HEADER.match(body):
        return False
    tail = RX_GATE_TAIL.search(body)
    if not tail:
        return False
    head = body[:tail.start()]
    # `@claude` wakes the agent wherever it appears, so it refuses first.
    if "@claude" in head.lower():
        return False
    if RX_ACTS_HTML.search(_strip_pins(head)):
        return False
    # Math renders its commands invisibly ("$\text{Ez}\text{ra}$" shows
    # "Ezra"), so two `$` in one paragraph or a math fence refuses; so does
    # any link but a plain URL, and what RX_LINK_REF_DEF names.
    if RX_MATH.search(head) or RX_OTHER_LINK.search(head) or RX_LINK_REF_DEF.search(head):
        return False
    if any(m.group(1).lower() not in RX_FENCE_OK for m in RX_FENCE_INFO.finditer(head)):
        return False
    scanned = head
    if head.startswith("## Cross-harness review"):
        scanned = RX_ENVELOPE_VERDICT.sub("", head)
    # The word test keeps action refs (`review/gate@approved` shows its
    # word) and reads emphasis as a space ("_mwc_") and as nothing
    # ("ap*prov*ed"); a third reading drops link destinations and all
    # punctuation ("y[](https://x)es", "y`e`s", "Gr-anted").
    bare = RX_NON_WORD.sub("", RX_LINK_TARGET.sub("]", scanned))
    for text in (RX_EMPHASIS.sub(" ", scanned), RX_EMPHASIS.sub("", scanned), bare):
        if RX_ACTS_FOR_SOMEONE.search(text):
            return False
    if _names_in(RX_MERGE_COMPOUND.sub(" ", scanned), JOINED_GRANT_WORDS):
        return False
    refused = _maintainer_words()
    if refused is None:
        return False
    # Names are matched with action refs left in; the org name is read out only in an
    # https URL GitHub autolinks (github.com path or Pages host), so "Per Morrison-Lab/" refuses.
    lab = re.compile(r"(?<=(?<![^\s(<*_~])https://)(?:(?<=//)github\.com/" + LAB_OWNER + r"(?=/\w)|"
                     + LAB_OWNER + r"(?=\.github\.io\b))", re.IGNORECASE)
    unowned = lab.sub(" ", head)
    return not any(_names_in(text, refused)
                   for text in (RX_EMPHASIS.sub("", unowned), RX_EMPHASIS.sub(" ", unowned),
                                lab.sub(" ", RX_LINK_TARGET.sub("]", head))))


def _names_in(text, refused):
    """True when *text* spells one of the *refused* names or logins.

    Letters are compared with every separator removed, over each run of
    consecutive alphanumeric pieces, so a name split up ("Ez-ra",
    "E.z.r.a", "E z r a") is still found (OpenCode iceman-contributor-free
    read of caea3ad9), and a name inside a longer token ("ezra0", "xezra")
    is found too (the same read of d5518568). A word that happens to hold a
    name, or a run that spells one across two words, refuses as well, which
    only sends the retry back to the typed go-ahead.
    """
    targets = {re.sub(r"[^a-z0-9]", "", r) for r in refused}
    targets.discard("")
    # The whole record is joined, not each line: GitHub renders a soft line
    # break as a space, so "Ez" and "ra" on two lines read as "Ez ra".
    joined = "".join(re.findall(r"[a-z0-9]+", text.lower()))
    return any(t in joined for t in targets)


def _strip_pins(text):
    """*text* without action pins (`checkout@v4`, `x@0123abc`) and without the
    `@ref` of an `owner/repo@ref`; neither is a mention."""
    text = RX_ACTION_PIN.sub("", text)
    return RX_ACTION_REF.sub(
        lambda m: "" if RX_ACTION_PATH.search(text, 0, m.start()) else m.group(0), text)


def _maintainers():
    """The maintainers' logins (scripts/lib/maintainer_feedback.py), whose
    names a routine record never needs; None when they cannot be read, which
    refuses the exemption rather than skipping the check."""
    try:
        from maintainer_feedback import maintainer_logins
        logins = maintainer_logins()
    except Exception:
        return None
    return logins or None


def _maintainer_words():
    """The maintainers' logins and first names, lowercased, which a routine
    record never names; None when the logins cannot be read."""
    logins = _maintainers()
    if logins is None:
        return None
    raw = os.environ.get("MAINTAINER_NAMES") or DEFAULT_MAINTAINER_NAMES
    return logins | {n.strip().lower() for n in raw.split(",") if n.strip()}


def routine_gate_comment(tool, tool_input, target):
    """True when this call posts *target*, a comment on a lab repository, as
    a routine merge-gate record (see the module docstring, ai-config#6372)."""
    repo, num, verb = target
    if verb != "comment" or not repo or repo.split("/", 1)[0] != LAB_OWNER:
        return False
    if os.environ.get("GH_HOST", "github.com") != "github.com" or os.environ.get("GH_REPO"):
        return False
    if tool == "Bash":
        # POSIX quoting only: shlex reads PowerShell's differently.
        post = _shell_post(_MERGE._shell_command(tool_input))
    elif tool == "mcp__github__add_issue_comment" and set(tool_input) == {
            "owner", "repo", "issue_number", "body"}:
        m = RX_REPO.match(f"{tool_input['owner']}/{tool_input['repo']}")
        number = tool_input["issue_number"]
        if not m or type(number) is not int:
            return False
        post = (m.group(1).lower(), number, tool_input["body"])
    else:
        return False
    if not post or post[:2] != (repo, num):
        return False
    return routine_gate_body(post[2])


def _call_key(tool, tool_input):
    """What makes two calls the same call: the whole input, except a shell
    call's description and timeout, which do not change what runs. Any other
    field (`dangerouslyDisableSandbox`, `run_in_background`) counts, so a
    retry that adds one is not identical (adversarial review of 4e5b2ffd)."""
    if tool in SHELL_TOOLS and isinstance(tool_input, dict):
        tool_input = {k: v for k, v in tool_input.items()
                      if k not in ("description", "timeout")}
    return tool, json.dumps(tool_input, sort_keys=True)


def denied_exactly(path, tool, tool_input):
    """True when exactly one earlier identical call has a result (matched by
    tool_use id), and it is a classifier denial. Any refusal spends the retry:
    a person's "no" at the prompt or a permission rule counts too."""
    want, calls, results = _call_key(tool, tool_input), {}, []
    for rec in _MERGE._records(path):
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        content = (rec.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                calls[b.get("id")] = _call_key(b.get("name"), b.get("input"))
            elif (b.get("type") == "tool_result"
                  and calls.get(b.get("tool_use_id")) == want):
                results.append(bool(_REMIND.is_classifier_denial(rec, b)))
    return results == [True]


def _claim_retry(path, tool, tool_input, call_id=None):
    """Take the one retry with an exclusive marker: at PreToolUse the transcript
    does not yet hold this call or a parallel sibling (timed 2026-12-02).

    The marker holds the call's id, so a second run of this hook for the same
    call, as when two plugins register it, passes too (ai-config#6423). A
    payload with no id, or a marker not yet written, refuses as before.
    """
    key = hashlib.sha256(repr((path, _call_key(tool, tool_input))).encode()).hexdigest()
    folder = os.path.join(tempfile.gettempdir(), "routine-gate-retry")
    os.makedirs(folder, exist_ok=True)
    marker = os.path.join(folder, key)
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        with open(marker, encoding="utf-8", errors="replace") as fh:
            return bool(call_id) and fh.read() == call_id
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(call_id or "")
    return True


def routine_retry_allowed(tool, tool_input, target, hit, denials, path, call_id=None):
    """True when the live denial *hit* may take its one identical retry.

    The retry repeats a denied call exactly (`denied_exactly`), the
    classifier has denied this comment once and not twice, and the body is a
    routine gate record (`routine_gate_comment`). A True answer consumes the
    retry (`_claim_retry`), so ask once for each call.
    """
    _at, was, denied = hit
    if was != tool or denied[0] is None or denied[0] != target[0]:
        return False
    if len([d for d in denials if _same(target, d[2])]) != 1:
        return False
    try:
        if not denied_exactly(path, tool, tool_input):
            return False
        return (routine_gate_comment(tool, tool_input, target)
                and _claim_retry(path, tool, tool_input, call_id))
    except Exception:
        return False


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
        taps = []
        if any(d[2][2] == "merge" for d in denials):
            # The denials stay unresolved here: a repo-less refusal blocks
            # its number in every repository, and a tap releases only a
            # retry that names the tapped card's repository. A retry that
            # names none is released by no tap.
            taps = tapped_merges(path)
    except Exception:
        return 0
    call_id = payload.get("tool_use_id")
    call_id = call_id if isinstance(call_id, str) else None
    for target in mine:
        hit = live_denial(target, denials, allowed, goahead, asks, taps)
        if hit and routine_retry_allowed(tool, tool_input, target, hit, denials, path, call_id):
            continue
        if hit:
            _at, was, denied = hit
            repo = denied[0] or target[0]
            if repo:  # drop a host prefix ("github.com/owner/repo")
                repo = "/".join(repo.split("/")[-2:])
            name = f"{repo}#{denied[1]}" if repo else f"#{denied[1]}"
            url = f"https://github.com/{repo or 'OWNER/REPO'}/pull/{denied[1]}"
            text = DENY_TEXT.format(
                verb=denied[2], target=name, was=f"`{was}`", tool=tool,
                num=f"#{denied[1]}",
                ask=ASK_EXAMPLE.get(denied[2], "Go ahead with"))
            if denied[2] == "merge":
                try:
                    answer = _last_answer(path, _at, denied)
                except Exception:
                    answer = None
                if answer:
                    # Once he has answered the card, the ask hooks refuse a
                    # second one, so the refusal names the card he answered
                    # and drops both the ask-once sentence and the card.
                    ref, merged = answer
                    url = f"https://github.com/{ref[0]}/pull/{ref[1]}"
                    text = text.replace(ASK_ONCE, "")
                    text += merge_path_text(url, ANSWERED_MESSAGE)
                else:
                    merged = True
                    text += merge_path_text(url, MERGE_PATH_MESSAGE)
                # After a hold there is nothing to retry, so no retry advice.
                if not denied[0] and merged:
                    text += merge_path_text(url, REPOLESS_MESSAGE)
            print(json.dumps(deny(text)))
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

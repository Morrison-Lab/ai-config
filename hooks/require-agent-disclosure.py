#!/usr/bin/env python3
"""PreToolUse guard: a forge comment an agent posts must disclose that it did.

A comment posted through `gh`/`glab` under the account holder's credentials
carries THEIR login, avatar and `MEMBER` association, and reads as
`type: User` -- so nothing in the API distinguishes it from a comment they
typed. `memories/gh-cli.md` records auditors making exactly that mistake. The
forge cannot say it; the body has to.

See `shared/workflow/disclose-agent-authorship.md` for the rule and the marker.

A body this hook has read and found unmarked is DENIED, on the MCP comment tools
(ai-config#4966) and on Bash (ai-config#5856). Bash used to warn only. On
2026-11-18 a comment signed "(an AI agent)" went out past the warning, read as
unanswered feedback from the account holder, and blocked a merge they had
already ordered; the fix was one resend. `ALLOW_UNDISCLOSED_COMMENT=1` on the
command lifts the Bash denial.

A body this hook CANNOT read still only draws a note: `--editor`, `$VAR`, stdin
from another program, a file that is not on disk yet, or one the same command
names elsewhere, since that part may rewrite it. A file the same command writes
from a heredoc is read from the heredoc.

MARKER, not emoji. The disclosure marker deliberately avoids the robot emoji:
`scripts/check-pr-fully-clean.py` matches that emoji as a `REVIEW_BODY_MARKERS`
entry, so a disclosed claim comment would be admitted into the fully-clean
verdict scan as a finding-free review. This hook therefore looks for the prose
marker and, separately, points out a body that discloses with the emoji.

EXEMPT: a body whose WHOLE content is a command addressed to another bot
(`@dependabot rebase`, the review re-request `ardi` mandates). The test is the
audience -- a machine parses that body -- not the length, so the pattern is
anchored to the whole body rather than to its first token.

The corpus declares a SECOND exemption this guard does not implement: a comment
posted under a genuine bot token, where the forge already reports `type: Bot`
and the marker adds nothing. Whether a token is an app's or a person's is not in
the command text, so no lexical check can decide it -- which is why the rule
carries it and the instrument does not. The visible consequence is that
`skills/claude-agent-workflow/SKILL.md`'s in-workflow reply needs the marker or
the override.

PER SEGMENT, not per call. A batched round posting several comments in one
Bash call is the encouraged shape (`shared/workflow/efficient-pr-babysitting.md`),
so one disclosed body must not vouch for an undisclosed sibling. Each
command-position segment is judged on its own text.

Covers the Bash CLI forms and the `mcp__github__*` comment tools, since a
remote/web session has no `gh` at all and MCP is its only path there
(`CLAUDE.md`, "Skills that call gh/glab: fall back to tool-mappings.md").
That second half needs a SECOND registration: `hooks.json` matches hooks by
tool name, so an entry under `Bash` alone never reaches an MCP call however
many MCP tool names this file lists.

Fails OPEN: any parse problem returns 0 with no output.
"""
import json
import os
import pathlib
import re
import shlex
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    import shellcmd
except Exception as _exc:  # broken install: say so, then allow
    print(f"require-agent-disclosure: cannot load scripts/lib ({_exc}); "
          "not evaluating Bash calls", file=sys.stderr)
    shellcmd = None

# --- what counts as posting a comment ---------------------------------------
#
# Every question below is asked of a command's ARGV, never of its text
# (ai-config#2189). The pattern-matching version read a flag spelled inside a
# quoted value as a flag, so `-f title="Fix -m flag parsing" -f body="..."`
# took `flag` as the body, and it had to guess whether a value opening with
# `---` was the next option. Once the shell's quoting is undone, a value is one
# token that a flag consumes, and neither question arises.
#
# A command that only QUOTES another one (`echo 'gh pr comment ...'`) holds it
# as one token of a different program, so it never fires either. This corpus
# quotes these commands constantly.

# The value-taking options of each command this reads, short and long together.
# Anything else is a boolean, whose next token is left to be read on its own.
_REPO = {"-R", "--repo", "--hostname"}
_BODY = {"-b", "--body", "-m", "--message"}
_BODY_FILE = {"-F", "--body-file", "--description-file"}
_COMMENT_OPTS = _REPO | _BODY | _BODY_FILE | {"--comment"}
_CLOSE_OPTS = _REPO | {"-c", "--comment", "-r", "--reason", "--duplicate-of"}
# Not gated on `glab` or `gh`: `--form` is glab's, and naming both sets once is
# what keeps them from drifting apart.
_FIELDS = {"-f", "-F", "--field", "--raw-field", "--form"}
_API_OPTS = _FIELDS | {
    "-X", "--method", "--input", "-H", "--header", "-q", "--jq", "-t",
    "--template", "--hostname", "--cache", "-p", "--preview"}

# The comment-bearing endpoints. GitHub's reply route,
# `/pulls/{n}/comments/{id}/replies`, already contains `/comments`.
API_COMMENT_TARGET_RE = re.compile(
    r"/comments|/notes|/discussions", re.IGNORECASE)
# `mutation` beside the name separates executing a mutation from naming one.
GRAPHQL_COMMENT_RE = re.compile(
    r"\bmutation\b.*(?:addDiscussionComment|addComment)",
    re.IGNORECASE | re.DOTALL)
_NOT_A_CREATE = {"GET", "HEAD", "PATCH", "PUT", "DELETE"}
# `glab mr note` has subcommands that post nothing.
_GLAB_NOTE_READS = {"list", "resolve", "delete", "update"}


def parse_options(argv, takes_value):
    """`(positionals, [(flag, value)])` for one command's arguments.

    Follows pflag, which both `gh` and `glab` use: a long option takes `=value`
    or the next token, and a short one takes the rest of its own token (with or
    without `=`) or the next one. A value-taking option consumes the next token
    WHATEVER it looks like, as pflag does. A boolean's value is None.
    """
    words, options = [], []
    i = 0
    while i < len(argv):
        token = argv[i]
        i += 1
        if token == "--":
            words.extend(argv[i:])
            break
        if len(token) < 2 or not token.startswith("-"):
            words.append(token)
            continue
        if token.startswith("--"):
            flag, eq, value = token.partition("=")
            if eq:
                options.append((flag, value))
                continue
            rest = ""
        else:
            # A short cluster: booleans until the first value-taking letter.
            at = 1
            while at < len(token) - 1 and "-" + token[at] not in takes_value:
                options.append(("-" + token[at], None))
                at += 1
            flag, rest = "-" + token[at], token[at + 1:]
        if flag not in takes_value:
            options.append((flag, None))
        elif rest:
            options.append((flag, rest.removeprefix("=")))
        elif i < len(argv):
            options.append((flag, argv[i]))
            i += 1
        else:
            options.append((flag, None))
    return words, options


def _last(options, flags):
    """The last value given to any of *flags*, which is the one pflag keeps."""
    values = [v for f, v in options if f in flags and v is not None]
    return values[-1] if values else None


def _named_post(words, options):
    """The `(body, path)` a named comment verb posts, or None when it posts none.

    `body` is the inline text and `path` a body file; both are None for a body
    this check cannot see, such as one typed in an editor.
    """
    body, path = _last(options, _BODY), _last(options, _BODY_FILE)
    program, noun, verb = (words + ["", "", ""])[:3]
    if program == "gh" and verb == "comment":
        return body if body is not None else _last(options, {"--comment"}), path
    if program == "gh" and noun == "pr" and verb == "review":
        # `gh pr review 12 --approve` posts no prose, so there is nothing to
        # disclose, and `--comment` is a boolean there.
        return (body, path) if (body, path) != (None, None) else None
    if program == "glab" and words[3:4] and words[3] in _GLAB_NOTE_READS:
        return None
    if program == "glab":
        return body, path
    # A close or a reopen comments only when `--comment` is given. NOT `gh pr
    # merge`: its `--body` is the merge commit's, and it has no `--comment`.
    if not any(f in ("-c", "--comment") for f, _v in options):
        return None
    return _last(options, {"-c", "--comment"}), None


def _api_post(words, options):
    """`(body, path)` of a raw API comment post, or None when it is not one."""
    endpoint = words[2] if len(words) > 2 else ""
    method = _last(options, {"-X", "--method"}) or ""
    if method.upper() in _NOT_A_CREATE:
        # `gh api` infers POST from a field, so only an explicit method can
        # rule a comment out.
        return None
    fields = [v.partition("=")[::2] for f, v in options
              if f in _FIELDS and v is not None]
    bodies = [value for name, value in fields if name == "body"]
    from_input = any(f == "--input" for f, _v in options)
    if endpoint == "graphql":
        # A payload in `--input` hides its mutation, so nothing here can say
        # whether it comments; "cannot read the body" is true of it either way.
        queries = [value for name, value in fields if name == "query"]
        if not from_input and not any(map(GRAPHQL_COMMENT_RE.search, queries)):
            return None
        if not bodies:
            # A body written inside the query text is not parsed out of it.
            disclosed = [q for q in queries if discloses(q)]
            return (disclosed[-1] if disclosed else None), None
    elif not API_COMMENT_TARGET_RE.search(endpoint):
        # The ENDPOINT, not the command: an issue whose body mentions the
        # `/comments` route is still an issue.
        return None
    if not bodies:
        return (None, None) if from_input else None
    # `@file` is the read-from-file sigil.
    if bodies[-1].startswith("@"):
        return None, bodies[-1][1:].strip("\"'")
    return bodies[-1], None


def comment_post(argv):
    """`(body, path)` when *argv* posts a forge comment by any route, else None."""
    if argv[:1] == ["function"]:
        argv = argv[2:]
    _env, argv = shellcmd.strip_env(argv)
    if not argv or argv[0] not in ("gh", "glab"):
        return None
    if argv[1:2] == ["api"]:
        return _api_post(*parse_options(argv, _API_OPTS))
    # The verb decides which options take a value, so find it with the options
    # every verb shares.
    words, _options = parse_options(argv, _REPO)
    program, noun, verb = (words + ["", "", ""])[:3]
    if noun not in (("pr", "issue") if program == "gh" else ("mr", "issue")):
        return None
    if program == "glab":
        takes_value = _COMMENT_OPTS if verb in ("note", "comment") else None
    else:
        takes_value = {
            "comment": _COMMENT_OPTS,
            "review": _REPO | _BODY | _BODY_FILE if noun == "pr" else None,
            "close": _CLOSE_OPTS,
            "reopen": _CLOSE_OPTS,
        }.get(verb)
    if takes_value is None:
        return None
    words, options = parse_options(argv, takes_value)
    # `gh pr comment --delete-last` deletes a comment rather than posting one.
    if any(f in ("--delete-last", "--delete") for f, _v in options):
        return None
    return _named_post(words, options)


# A heredoc body is prose when it is being WRITTEN and is the comment body when
# it is being PIPED (`--body-file -`, `$(cat <<EOF)`). So it is lifted out of
# the command before parsing -- otherwise a doc-writing heredoc quoting
# `gh pr comment` fires -- and handed back to the command that opened it.

# The required marker, matched loosely enough to survive an agent-name swap
# ("Posted by Codex (AI agent) ...") but tightly enough not to match prose that
# merely mentions agents.
# The WHOLE marker, not its prefix. Matching `posted by ... (ai agent)` alone
# meant `_Posted by Claude Code (AI agent) bogus` satisfied the check, and
# `<marker> forged` did too -- so the guard could be discharged by text that is
# not the marker. The agent name stays substitutable; the rest is fixed.
MARKER_RE = re.compile(
    r"posted by .{0,40}\(ai agent\)[^\n]{0,12}not written by a human",
    re.IGNORECASE)

ROBOT = "\U0001f916"
# Only a body that both carries the emoji AND reads as an attribution is
# disclosing with the wrong marker. A body merely MENTIONING the emoji
# ("the robot badge broke") discloses nothing, and telling its author to swap
# markers would replace the one applicable instruction with an inapplicable one.
# `\b` on both sides: without it "CI regenerated the snapshots" and "badge
# rewritten" matched, and because this branch returns before MISSING, a body
# that carried the emoji incidentally AND omitted the marker was told to swap
# markers rather than to add one -- the inapplicable advice this branch exists
# to avoid giving.
_ATTRIB = r"\b(?:posted|generated|written|authored)\b"
EMOJI_DISCLOSURE_RE = re.compile(
    ROBOT + r"[^\n]{0,80}" + _ATTRIB + r"|" + _ATTRIB + r"[^\n]{0,80}" + ROBOT,
    re.IGNORECASE,
)

# Whole-body commands addressed to another bot. Anchored to the WHOLE body:
# `[^"']*` after the handle would swallow unbounded prose, exempting a comment
# that merely opens with a bot handle and then addresses a human at length.
#
# The review-re-request handle is assembled rather than written contiguously.
# NOT because spelling it in a source file would summon the bot -- that reasoning
# is false, and `shared/workflow/disclose-agent-authorship.md` refutes it: the
# gate reads comment, review and issue BODIES
# (`contains(github.event.comment.body, ...)`), not file contents, and the handle
# already appears hundreds of times across this corpus's markdown.
# The concatenation is kept for a narrower reason: this string is a matcher
# whose whole job is to recognise that handle, and a future edit that moves it
# into a comment body -- an error message, a posted note -- would carry the live
# handle with it. Assembling it makes that move visible.
_BOT_HANDLES = "|".join(["dependabot", "renovate", "copilot", "cl" + "aude"])
# The command vocabulary these bots actually accept. An earlier version allowed
# any 40 characters of word-or-hyphen after the handle, which admitted
# `@dependabot rebase please humans` -- human-directed prose taking an exemption
# meant for a body no human reads. A closed vocabulary is narrower than the real
# grammar, and that is the safe direction for a warn-only guard: an unlisted bot
# command draws a note rather than escaping one.
_BOT_VERBS = (
    r"rebase|recreate|merge|squash and merge|cancel merge|reopen|close"
    r"|ignore this (?:major|minor|patch) version|ignore this dependency"
    r"|show [\w./-]+ ignore conditions|unignore [\w./-]+"
    r"|review|retry"
)
_BOT_BODY = r"@(?:" + _BOT_HANDLES + r")\s+(?:" + _BOT_VERBS + r")\s*"

# Tested against the BODY itself, never against a command holding it: a `"` in the
# body would close the quoted argument early and hand prose the exemption.
BOT_BODY_RE = re.compile(r"^\s*" + _BOT_BODY + r"$", re.IGNORECASE)

# The MCP path denies (ai-config#4966), so its exemption is narrower: a bare
# command to the Claude review workflow is NOT exempt there. The workflow reads
# the comment's author, and check-pr-fully-clean.py counted an unmarked `/review`
# on macros#327 as maintainer feedback newer than the last push.
_BOT_BODY_NOT_CLAUDE = (
    r"@(?:" + "|".join(h for h in _BOT_HANDLES.split("|") if h != "cl" + "aude")
    + r")\s+(?:" + _BOT_VERBS + r")\s*")
MCP_BOT_BODY_RE = re.compile(r"^\s*" + _BOT_BODY_NOT_CLAUDE + r"$", re.IGNORECASE)

# The attribution footer the Claude Code harness requires as the final lines of
# every comment (ai-config#3759). It may follow the marker; anything else may not.
HARNESS_FOOTER_RE = re.compile(
    r"\n+-{3,}[ \t]*\n_Generated by \[Claude Code\]\(https://claude\.ai/code[^)\s]*\)_[ \t]*\Z")


# MCP comment-posting tools.
#
# NOT derived from `tool-mappings.yml`, and the earlier claim that it named four
# of these was a miscount: that registry maps OPERATIONS, and `add_issue_comment`
# appears under two of them (COMMENT_PR and COMMENT_ISSUE), so counting rows
# double-counts one tool. It names two of the five --- `add_issue_comment` and
# `add_reply_to_pull_request_comment` --- plus COMMENT_DISCUSSION, whose row said
# no MCP tool existed until this change corrected it. `pull_request_review_write`
# and `add_comment_to_pending_review` have no operation of their own.
#
# So this list is wider than the registry by construction. Re-derive it against
# the server's tool list rather than against that file.
MCP_POST_TOOLS = (
    "mcp__github__add_issue_comment",
    "mcp__github__add_comment_to_pending_review",
    "mcp__github__add_reply_to_pull_request_comment",
    "mcp__github__pull_request_review_write",
    "mcp__github__discussion_comment_write",
)

MARKER_TEXT = "_Posted by Claude Code (AI agent) --- not written by a human._"
SEE = "See shared/workflow/disclose-agent-authorship.md."

MISSING = (
    "This posts a forge comment with no agent-disclosure marker. A comment "
    "posted through `gh`/`glab` carries the account holder's own login and "
    "reads as `type: User`, so nothing distinguishes it from one they typed. "
    "End the body with:\n\n    " + MARKER_TEXT + "\n\n"
    "Exempt: a body that is wholly a command to another bot "
    "(`@dependabot rebase`). " + SEE
)
UNREADABLE = (
    "This posts a forge comment whose body this check cannot read (it comes "
    "from a file, an editor, or a variable), or it is a command this check "
    "could not split into words and that may post one. If it posts a comment, "
    "confirm the body ends with the "
    "agent-disclosure marker:\n\n    " + MARKER_TEXT + "\n\n" + SEE
)
EMOJI = (
    "This forge comment discloses with the robot emoji. Use the prose marker "
    "instead:\n\n    " + MARKER_TEXT + "\n\n"
    "scripts/check-pr-fully-clean.py matches the robot emoji as a "
    "REVIEW_BODY_MARKERS entry, so a comment carrying it is admitted into the "
    "fully-clean verdict scan as a review. Admission is not the whole story -- the "
    "comment must also name the head SHA to count -- but the emoji removes the "
    "one filter standing between a claim comment and that scan. " + SEE
)


OVERRIDE = re.compile(r"\bALLOW_UNDISCLOSED_COMMENT=1\b")
OVERRIDE_NOTE = "\n\nOverride: ALLOW_UNDISCLOSED_COMMENT=1 before the command. (ai-config#5856)"


# Placeholder standing in for a heredoc body. Carries no shell separator, so it
# stays with the ONE command that opened it.
SLOT = "\x00HEREDOC{}\x00"
SLOT_RE = re.compile(r"\x00HEREDOC(\d+)\x00")


def strip_heredocs(command):
    """Remove heredoc BODIES, keeping the opener tail and a body placeholder.

    Only the body is prose. The opener line's tail is still shell and routinely
    carries the very command being looked for -- piping a heredoc into
    `--body-file -` is the idiomatic way to post a multi-line body. Same
    reasoning, and the same lesson, as `warn-pr-create-without-dupe-check.py`.

    Returns (stripped_text, bodies). A plain strip was not enough: the body a
    command consumes has to stay attached to THAT command, or a doc-writing
    heredoc quoting the marker vouches for a bare comment elsewhere in the call.

    An opener whose terminator never comes is left as text, and so is a `<<` in
    quotes, in a comment or in arithmetic (ai-config#7314). When a quote stays
    open, `shellcmd` cannot tell those apart, and each `<<` counts as an opener.
    """
    out, bodies, pos = [], [], 0
    text_openers = shellcmd.text_heredoc_openers(command)
    while pos < len(command):
        newline = command.find("\n", pos)
        end = len(command) if newline < 0 else newline
        line, next_line, slots = command[pos:end], end + 1, ""
        # One line can open several heredocs, whose bodies follow in order.
        for opener in shellcmd.RX_HEREDOC_OPEN.finditer(line):
            quoted = pos + opener.start() in text_openers
            close = None if quoted else _heredoc_end(opener, command, next_line)
            if close is None:
                continue
            slots += " " + SLOT.format(len(bodies))
            bodies.append(command[next_line:close.start()])
            line = line.replace(opener.group(0), "", 1)
            next_line = close.end()
        out.append(line + slots)
        if slots:
            # What follows the terminator on its own line, such as `)"`, is shell.
            pos = next_line
            continue
        if newline >= 0:
            out.append("\n")
        pos = end + 1
    return "".join(out), bodies


def _heredoc_end(opener, command, start):
    """The match closing the heredoc *opener* opens at *start*, or None.

    Bash wants the terminator alone on its line. An indented one, or one that a
    `)` or a quote follows, is accepted when no exact one exists: reading a body
    that bash would reject costs less here than losing the command after it.
    """
    word = re.escape(shellcmd.heredoc_delimiter(opener))
    loose = re.compile(r"^[ \t]*" + word + r"(?=[ \t]*(?:[)\"'`]|$))", re.M)
    return (shellcmd.heredoc_terminator(opener).search(command, start)
            or loose.search(command, start))


def bodies_for(text, bodies):
    """The heredoc bodies *text* actually opened."""
    return "\n".join(bodies[int(i)] for i in SLOT_RE.findall(text)
                      if int(i) < len(bodies))


# `shellcmd` splits and dequotes with `shlex`, which reads neither `$'...'` nor
# a substitution: `--body $(cat f)` would end the command at the parenthesis.
# So those two are rewritten first into plain quoted words, and each
# substitution's own text is returned to be read as a command in its turn.
_ANSI_C_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}
_ANSI_C_RE = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.DOTALL)
_MAX_NESTING = 5
# `shell_tokens` turns every newline into `;`, quoted ones too, so a quoted
# newline travels through it as this private-use character.
_QUOTED_NEWLINE = "\ue000"
# `strip_heredocs` has already taken every heredoc out, and `shell_tokens` would
# read a `<<` that is left (a shift, or one inside quotes) as opening another.
_LEFT_SHIFT = "\ue001"


def _close_paren(text, i):
    """Index of the `)` closing the substitution whose text starts at *i*."""
    depth, in_double = 1, False
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 1
        elif ch == '"':
            in_double = not in_double
        elif in_double:
            if text.startswith("$(", i):
                i = _close_paren(text, i + 2)
        elif ch == "'":
            i = text.find("'", i + 1)
            if i < 0:
                return len(text)
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if not depth:
                return i
        i += 1
    return len(text)


def _substitution_at(text, i, in_double):
    """`(inner command, index after it)` for a substitution at *i*, or None.

    A process substitution, `<(...)` or `>(...)`, is one only outside quotes.
    """
    if text.startswith("$(" if in_double else ("$(", "<(", ">("), i):
        end = _close_paren(text, i + 2)
        return text[i + 2:end], end + 1
    if text[i] == "`":
        m = re.compile(r"`((?:[^`\\]|\\.)*)`", re.DOTALL).match(text, i)
        if m:
            return re.sub(r"\\([`\\$])", r"\1", m.group(1)), m.end()
    return None


def _ansi_c(m):
    """The quoted plain word an ANSI-C `$'...'` string stands for."""
    return shlex.quote(re.sub(
        r"\\(.)", lambda e: _ANSI_C_ESCAPES.get(e.group(1), e.group(1)),
        m.group(1), flags=re.DOTALL))


def plain_words(text):
    """`(text shlex can split, [substituted commands])`."""
    out, inner = [], []
    i, in_double = 0, False
    braces = 0  # how many unquoted `${` are open; a `#` in one starts no comment
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            out.append(text[i:i + 2])
            i += 2
            continue
        found = _substitution_at(text, i, in_double)
        if found:
            command, i = found
            inner.append(command)
            # Kept as one word holding a `$`, so a body built from it still
            # reads as one this check cannot see.
            word = "$(" + command + ")"
            word = (re.sub(r'(["\\])', r"\\\1", word) if in_double
                    else shlex.quote(word))
            out.append(word.replace("\n", _QUOTED_NEWLINE))
            continue
        if ch == '"':
            in_double = not in_double
        elif not in_double:
            quoted = _ANSI_C_RE.match(text, i)
            if quoted:
                out.append(_ansi_c(quoted).replace("\n", _QUOTED_NEWLINE))
                i = quoted.end()
                continue
            if ch == "'":
                end = text.find("'", i + 1)
                end = len(text) if end < 0 else end + 1
                out.append(text[i:end].replace("\n", _QUOTED_NEWLINE))
                i = end
                continue
            if text.startswith("$$", i):
                out.append("$$")
                i += 2
                continue
            if shellcmd.RX_BRACE_EXPANSION.match(text, i):
                braces += 1
            elif ch == "}" and braces:
                braces -= 1
            # An escaped character is one two-character piece of `out`, so it
            # never counts as the blank or separator a comment follows.
            if ch == "#" and not braces and (not out or out[-1] in tuple(" \t\n;&|(")):
                end = text.find("\n", i)
                i = len(text) if end < 0 else end
                continue
        out.append(_QUOTED_NEWLINE if in_double and ch == "\n" else ch)
        i += 1
    return "".join(out), inner


def commands(text, nesting=0):
    """`(argvs, unparsed)`: every command *text* runs, substitutions included.

    `unparsed` holds each piece `shellcmd` could not split, so that a command
    this module misreads is reported rather than passed over.
    """
    try:
        plain, inner = plain_words(text)
    except RecursionError:
        return [], [text]
    split = shellcmd.simple_commands(plain.replace("<<", _LEFT_SHIFT))
    unparsed = [text] if split is None else []
    found = [[word.replace(_QUOTED_NEWLINE, "\n").replace(_LEFT_SHIFT, "<<")
              for word in argv] for argv in split or []]
    if nesting >= _MAX_NESTING:
        return found, unparsed + inner
    for command in inner:
        deeper, failed = commands(command, nesting + 1)
        found += deeper
        unparsed += failed
    return found, unparsed


# For text that could not be split into words, no pattern can say where a command
# starts. So this asks only whether both words of a post occur anywhere, and
# accepts false alarms: the result is a request to look, never a denial.
_CLI_RE = re.compile(r"\b(?:gh|glab)\b")
_POST_VERB_RE = re.compile(
    r"\b(?:comments?|notes?|reviews?|close|reopen|discussions|graphql)\b")


def may_post(text):
    """True when unsplittable *text* could hold a comment post."""
    return bool(_CLI_RE.search(text) and _POST_VERB_RE.search(text))


def discloses(text):
    """True when *text* ENDS with the disclosure marker.

    Anchored at the end rather than searched, because the marker's whole job is
    to be the last thing a reader sees. A marker followed by further prose reads
    as a quotation of the convention rather than as a disclosure, and a marker
    in a trailing shell comment is not in the body at all.
    """
    # A heredoc body arrives with its terminator line still attached, so strip a
    # trailing all-caps delimiter before anchoring -- otherwise a blank line
    # before `EOF` reads as the body continuing past the marker.
    # Delimiters are case-free in shell (`<<'eof'` is as valid as `<<'EOF'`),
    # and `strip_heredocs` accepts both -- so stripping only an uppercase
    # terminator warned on a compliant lowercase-delimited body.
    text = HARNESS_FOOTER_RE.sub("", text.rstrip())
    text = re.sub(r"\n[ \t]*[A-Za-z_][A-Za-z0-9_]*[ \t]*$", "", text)
    tail = text.rstrip().rstrip("\"'").rstrip()
    m = None
    for m in MARKER_RE.finditer(tail):
        pass
    if m is None:
        return False
    # A blank line after the marker, or a long trailing run, means the body
    # continues past the disclosure -- which reads as quoting the convention
    # rather than as disclosing. A SINGLE newline plus a short run is tolerated
    # deliberately: a trailing signature or a wrapped marker line is common, and
    # refusing it would warn on compliant comments, which is the costlier error
    # for a warn-only guard.
    # Only the marker's own closing punctuation may follow -- `._`, a quote, a
    # heredoc terminator already stripped above. The previous 60-character
    # allowance was there for a trailing signature, and it also admitted
    # `<marker> forged`, which is the whole point of anchoring.
    after = tail[m.end():].strip()
    return bool(re.fullmatch(r"[.\s_*'\"`)\]]*", after))


# A comment body is prose. Anything larger is not one, and reading it would
# trade a cheap check for an expensive one on a file that cannot be the body.
MAX_BODY_FILE_BYTES = 1 << 20


def file_body(path):
    """Return the text of a literal body-file path, or None.

    `--editor`, `$VAR` and `--body-file -` name no text on disk, but
    `--body-file <literal path>` is a file already written, and CLAUDE.md's
    PowerShell-safety section pushes authors to exactly that shape.

    None means "not resolvable here", never "carries no marker". Every failure
    path -- a variable in the path, stdin, a glob, a missing file, an oversized
    one, an unreadable one -- falls back to the caller's existing UNREADABLE
    advisory rather than asserting anything about text this never read.
    """
    if not path or path == "-":
        return None
    # A path this cannot resolve statically is exactly the unreadable case.
    # A `~` is only expanded at the start; Windows short names hold one inside.
    if path.startswith("~") or any(ch in path for ch in "$*?"):
        return None
    try:
        candidate = pathlib.Path(path)
        if not candidate.is_file():
            return None
        if candidate.stat().st_size > MAX_BODY_FILE_BYTES:
            return None
        return candidate.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None


def judge_text(text):
    """Return a warning for a body that was read, or None."""
    if discloses(text):
        return None
    return EMOJI if EMOJI_DISCLOSURE_RE.search(text) else MISSING


def body_from(path, stripped, bodies):
    """The text `path` will hold when the post runs, or None when this cannot tell.

    A file the command names a second time may be rewritten before the post, so
    its text on disk is not evidence, unless that other place is a redirect from
    a heredoc, whose text is in hand.
    """
    if not path or stripped.count(path) < 2:
        return file_body(path)
    writes = [line for line in stripped.split("\n")
              if re.search(r">\s*[\"']?" + re.escape(path) + r"[\"']?(?=[\s;&|)]|$)", line)]
    if stripped.count(path) == 2 and len(writes) == 1 and len(SLOT_RE.findall(writes[0])) == 1:
        return bodies_for(writes[0], bodies)
    return None


def judge_post(body, path, heredoc, read=file_body):
    """Return a warning for one comment post, or None.

    `read` turns a body file's path into its text.

    `heredoc` is supplied ONLY when this command opened one. Passing every
    heredoc body to every command let a doc-writing heredoc that merely QUOTED
    the marker vouch for a bare comment posted later in the same call.
    """
    if body is not None:
        if BOT_BODY_RE.match(body.strip()) or discloses(body):
            return None
        if not SLOT_RE.search(body):
            # A `$` anywhere means text this never saw may hold the marker.
            found = judge_text(body)
            return UNREADABLE if found == MISSING and "$" in body else found
    if heredoc:
        # Unreadable BY FLAG (`--body-file -`) and in hand all the same.
        return judge_text(heredoc)
    text = read(path)
    return UNREADABLE if text is None else judge_text(text)


def verdict_bash(command):
    """Return a warning string for a Bash command, or None."""
    if shellcmd is None:
        return None
    stripped, bodies = strip_heredocs(command)
    found_commands, unparsed = commands(stripped)
    warnings = [UNREADABLE] if any(
        map(may_post, unparsed)) else []
    for argv in found_commands:
        post = comment_post(argv)
        if post is None:
            continue
        found = judge_post(*post, bodies_for(" ".join(argv), bodies),
                           lambda path: body_from(path, stripped, bodies))
        if found and found not in warnings:
            warnings.append(found)
    return "\n\n".join(warnings) or None


def verdict_mcp(tool_name, tool_input):
    """Return a warning string for an MCP comment tool, or None."""
    if tool_name not in MCP_POST_TOOLS:
        return None
    body = tool_input.get("body")
    if not isinstance(body, str):
        # `pull_request_review_write` submits without a body on some methods,
        # and a body we never saw is not a body we can judge.
        return None
    if MCP_BOT_BODY_RE.match(body):
        return None
    # `discloses`, not `MARKER_RE.search`. The end-anchoring fix landed on the
    # Bash path and not here -- on the easier case, where the raw body is
    # already in hand -- so the MCP route accepted a marker followed by more
    # human prose. That is the population this branch exists for: a remote
    # session has no `gh`, so MCP is its only route.
    if discloses(body):
        return None
    if EMOJI_DISCLOSURE_RE.search(body):
        return EMOJI
    return MISSING


def verdict(command):
    """Bash-only entry point, kept for the test suite and for callers."""
    return verdict_bash(command)


def _read_payload() -> tuple[dict, bool]:
    """Parse payload from sys.argv (--dry-run / --simulate) or sys.stdin."""
    args = sys.argv[1:]
    is_dry_run = "--dry-run" in args or "--simulate" in args
    if is_dry_run:
        positional = [a for a in args if not a.startswith("-")]
        if positional:
            raw_cmd = positional[0].strip()
            if raw_cmd.startswith("{") and raw_cmd.endswith("}"):
                try:
                    return json.loads(raw_cmd), True
                except Exception:
                    pass
            return {"tool_name": "Bash", "tool_input": {"command": raw_cmd}}, True

    try:
        payload = json.load(sys.stdin)
        return (payload if isinstance(payload, dict) else {}), is_dry_run
    except Exception as exc:
        print(f"require-agent-disclosure: unreadable hook input ({exc})",

              file=sys.stderr)
        return {}, is_dry_run


def main() -> int:
    payload, is_dry_run = _read_payload()
    if not payload:
        return 0
    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    cmd_str = ""
    if tool_name in ("Bash", "bash", "run_command", "execute_command", "terminal", "shell"):
        cmd_str = tool_input.get("command") or tool_input.get("CommandLine") or tool_input.get("cmd") or tool_input.get("script") or ""
        reason = verdict_bash(cmd_str)
    else:
        reason = verdict_mcp(tool_name, tool_input)
    if not reason:
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0
    read_unmarked = tool_name not in MCP_POST_TOOLS and (MISSING in reason or EMOJI in reason) and not OVERRIDE.search(cmd_str)
    if read_unmarked:
        reason += OVERRIDE_NOTE
    if tool_name in MCP_POST_TOOLS or read_unmarked:
        # A reminder is context sessions read past (ai-config#4741, #4966), and
        # the resend is one call.
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
        return 0
    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": reason,
        },
    }
    if not os.environ.get("ANTIGRAVITY_AGENT"):
        out["systemMessage"] = (
            "This forge comment may not disclose that an agent posted it. "
            "Comments posted through `gh`/`glab` carry your own login and read "
            "as `type: User`. " + SEE
        )
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

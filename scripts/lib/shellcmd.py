"""Split a shell command string into simple-command argv lists, and classify
each as a `git` invocation.

WHY THIS MODULE EXISTS
----------------------
This splitter was copied into EIGHT hooks before the module was written:

    hooks/flag-add-a-outside-pathspec.py       hooks/no-clobbering-push.py
    hooks/flag-reset-hard-uncommitted-work.py  hooks/no-delete-branch-under-stacked-pr.py
    hooks/flag-stale-adjacent-comment.py       hooks/no-unreviewed-pr.py
    hooks/remind-ci-crosscheck-sim-verdict.py  hooks/warn-nonglobal-substitution.py

That set was derived from the CONSTANT, not from the function name; before
the migration the two queries gave 8 files and 7:

    grep -rlF '_SHELL_OPS = set("();|&")' hooks/
    grep -rl  "def _simple_commands"      hooks/

`remind-ci-crosscheck-sim-verdict.py` spells its copy `simple_commands`, so an
identifier search misses it and a migration keyed on that search would leave
one behind. The loop variable differs between copies too (`t` in some, `tok`
in others), which is why a use-site grep is the wrong query as well.

The bodies were identical, and so was the heredoc defect `_heredoc_free`
fixes below -- which is the argument for a module rather than a ninth copy.
The six that only add context now import `simple_commands` from here
(ai-config#3178). The two that can REFUSE (`no-clobbering-push.py` denies,
`no-unreviewed-pr.py` blocks) need the operators between commands as well as
the argv, so they walk `shell_tokens` themselves. Three later copies
(`guard-slide-major-tag.py`, `no-binary-file-read.py`,
`no-interpreter-heredoc.py`) moved here too, so the first grep now finds only
this file. This module is where the fix landed and where new callers import
from.

WHY AN ARGV SPLIT RATHER THAN A REGEX
-------------------------------------
The false positives that matter to a corpus about git workflow are all QUOTING
failures. This repo writes `git commit` and `git push` constantly inside commit
messages, issue bodies, heredocs, and prose, and a line-oriented scan cannot
tell a quoted example from an executed command --
`shared/writing/examples-are-scanned.md` names exactly that hazard, and an argv
split is the "teach the checker about code regions" fix it prescribes. `shlex`
in POSIX mode already knows the quoting rules, so a caller asking "is `git push`
the command word of some simple command" gets the answer without accreting one
regex clause per quoting shape.

THREE LIMITS, ALL INHERITED FROM THE EIGHT COPIES
--------------------------------------------------
The heredoc pre-pass and the newline rewrite run on RAW TEXT, ahead of `shlex`.
State what that costs here rather than letting the argv-split argument imply
otherwise -- this docstring is the contract ai-config#3178 migrates the copies
onto, two of which can refuse.

  * A `<<` in quotes, in a comment or in arithmetic opens no heredoc
    (ai-config#7314). But `_live_heredocs` is no full parser. It reads
    `let y=1<<2` as a heredoc, as bash does. Inside a `case` in a quoted
    `$(...)`, a quoted `<<` can still be taken for a live one. When a quote or a
    bracket stays open, EVERY `<<` is taken for a heredoc. What follows such a
    `<<`, up to its delimiter, is blanked. A hook that searches with
    `RX_HEREDOC_OPEN` itself has no quote state at all.

  * The NEWLINE REWRITE is quote-blind, so a newline
    INSIDE a quoted argument (a multi-line `-m` message) arrives in the token
    as `;`. The command boundaries are unaffected; the argument's TEXT is not,
    so a caller must never present a rejoined argv as the user's original,
    and a caller that needs the text reads it from the raw command.

    Keeping such a newline was tried and dropped (ai-config#6374). Hooks parse
    a nested script's token a second time, and with its line breaks kept, that
    second parse hid commands from the hooks that deny: after `cat <<EOF 2>&1`
    in a `bash -c`, in a heredoc fed to a nested shell, and in an `env -S`
    text that ends in a newline.

  * WHEN THAT REWRITE CONSUMES THE WHOLE TOKEN, the boundary moves too. This
    is the case the two above do not cover, and the one that breaks the tidy
    "only arguments are affected" reading. The separator test is
    `set(tok) <= _SHELL_OPS`, so an argument that DEQUOTES to nothing but
    separator characters becomes a separator: it disappears from the argv and
    splits the command in half.

        simple_commands("git commit -m 'a' -m '" LF "' && git push")
        ->  [['git', 'commit', '-m', 'a', '-m'], ['git', 'push']]
        simple_commands("git commit -m ';' && git push")
        ->  [['git', 'commit', '-m'], ['git', 'push']]

    A caller can therefore see a command that the shell would not run:

        git commit -m x && echo '" LF "' git push

    splits so that `git push` -- really an argument to `echo` -- reads as a
    command. That is the FALSE POSITIVE direction.

    IT ALSO RUNS THE OTHER WAY, and the earlier revision of this section said
    it did not. A separator-only token landing between `git` and its
    subcommand ORPHANS the subcommand, hiding a real command. The value of any
    `GIT_VALUE_OPTS` global option is an arbitrary string, so:

        git commit -m wip && git -C '&' push --force origin main
        ->  [..., ['git', 'commit', '-m', 'wip'], ['git', '-C'],
             ['push', '--force', 'origin', 'main']]

    `git_subcommand(['git', '-C'])` returns `None` because `-C` consumes a
    token that is not there, and `['push', ...]` fails the `rest[0] != "git"`
    test. The push is gone. The same hole opens through the newline rewrite
    this limit is named for: `git commit -m x && git -C '" LF "' push` is
    silent too. Both were measured, and the shell really does tokenize them
    that way -- git rejects `&` for not existing as a path, not for being
    malformed.

    Reachability is poor: it needs a path composed only of `();|&` or a bare
    newline, so no real workflow produces one, and every sibling carrying the
    same `_SHELL_OPS` test is equally blind. It is stated because a limits
    section that says "this cannot hide a command from you" is the sentence a
    later reader relies on, and that sentence was wrong.

The first two fail toward silence or toward a mangled argument. The third
fails BOTH ways -- a phantom command and a hidden one -- and is stated
separately for that reason.
"""
from __future__ import annotations

import os
import re
import shlex

# `<<WORD`, `<<'WORD'`, `<<-"WORD"`, then the body up to a terminator that `<<-`
# allows to be tab-indented. The NEWLINE AFTER the terminator is deliberately
# outside the match -- see `_heredoc_free`.
# The OPENER only. Finding the terminator needs the `-` flag, which a single
# pattern cannot branch on, so `_heredoc_free` scans for it.
#
# The delimiter class is not `\w+`. A shell delimiter is an ordinary word, so
# `END-MSG` and `EOF.1` are legal and common, and `\w` matches neither --- the
# opener then went unrecognized, the body was left as live text, and a heredoc
# merely CONTAINING `git commit && git push` was refused. A false DENY on a
# harmless call is the direction README calls worse than a missing hook.
# The lookbehind is what tells a heredoc from a HERE-STRING. `cat <<< word`
# carries no body, but without the guard the pattern matched its SECOND and
# THIRD `<` as an opener and blanked everything after it as a body -- so a
# `git commit ... && git push` chain written after a here-string was erased
# and the guard went silent. Measured: `cat <<< word` rendered as `cat < << `.
#
# The blank class is `[ \t]` rather than `\s` for grammar fidelity only: POSIX
# lets BLANKS separate `<<` from its delimiter word, and a newline there is a
# syntax error rather than an opener. It fixes no measured defect --- the body
# scan below frames each line from the match's own end, so a straddling match
# corrupts nothing --- and a mutation restoring `\s` kills no case. Read that
# survivor as an unmotivated-by-a-bug change, not as missing coverage.
#
# The pattern has no quote state, so a search with it also finds a `<<` inside a
# message; `_heredocs` leaves those out. Widening the pattern to every delimiter
# spelling (`E"O"F`, `'E O'`) let it eat the quote that ends the message in
# `-m 'fix <<'\''EOF'\'' x' && git push`, which hid the push. So those spellings
# stay misread, and `heredoc_delimiter` only reinterprets what the pattern
# already matches (ai-config#3321).
#
# Group 4 is any carriage return directly after the word. Bash does not treat CR
# as a blank, so in a command with CRLF line endings the delimiter IS `EOF\r`
# (ai-config#5371). It is a group of its own so that group 3 stays the plain
# word for the hooks that import this pattern.
RX_HEREDOC_OPEN = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)([^\s'\"<>&|;()`$]+)\2(\r*)")

# No `export` alternative here on purpose. `shlex` splits `export FOO=1` into
# TWO tokens, so an `export`-prefixed assignment never reaches this pattern as
# one word -- `strip_env` stops at the `export` token instead, since the
# builtin runs no command. A `(?:export\s+)?` group here was unreachable, and a
# mutation removing it left the suite green, which is how it was found.
ENV_ASSIGNMENT = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*=")

# Wrappers that RUN the command following them, so `git` is not argv[0] even
# though a git command is exactly what executes. Taken from
# `hooks/no-push-without-self-review.py`, which is the tested in-repo
# implementation of this classification; keeping a narrower set here would mean
# a guard silently disagreeing with the guard it is paired against.
COMMAND_WRAPPERS = {"env", "command", "nohup", "time", "exec", "builtin",
                    "sudo", "timeout", "stdbuf", "nice", "ionice", "doas"}

# Shell keywords that can open a simple command. Dropping these is a regression
# rather than a simplification: the splitter below breaks on `;` and `&&`, so
# the keyword becomes argv[0] of the segment holding the git command, and
# `skills/push/SKILL.md` prescribes a retry loop whose body starts with `do`.
SHELL_KEYWORDS = {"!", "{", "}", "(", ")", "if", "then", "elif", "else", "fi",
                  "while", "until", "do", "done", "for", "case", "esac"}

# An unexpanded `$GIT` / `${GIT}` program token; shlex leaves it literal.
GIT_VARIABLE = re.compile(r"\A\$\{?GIT\}?\Z")

# The programs that `strip_env` finds behind a wrapper or a path. `gh` and `glab`
# are here because guards read posts and merges from them (ai-config#7314).
UNWRAPPED_PROGRAMS = frozenset({"git", "gh", "glab"})
# A wrapper's option whose value can read `git`: `sudo -u git`, `env -C ~/src/git`.
# In `-ug` the value is attached (user `g`), so the next word is no value.
RX_WRAPPER_VALUE_OPTION = re.compile(r"-[^-=ugCD]*[ugCD]|--(?:user|group|chdir|unset)")

# How far past a wrapper to look for one of those programs. Six covers
# `sudo -u name -H git`, and bounds the scan so an unrelated command running
# git much later on the line is not mistaken for a wrapped one.
WRAPPER_ARG_WINDOW = 6

_SHELL_OPS = set("();|&")
# What `shlex` joins into one token with `punctuation_chars`, and a newline.
_PUNCTUATION = _SHELL_OPS | set("<>\n")
# `&&`, `||` or a pipe at the end of a run of operator characters.
_RX_JOINER = re.compile(r"(&&|\|[|&]?)\s*\Z")

# `git`'s own global options that consume the FOLLOWING token, skipped before
# the subcommand is read so `git -C /repo commit` classifies as `commit`. The
# `--opt=value` inline spellings need no entry: they are one token, and the
# generic single-step branch handles them. `--exec-path` is NOT here: its
# value is optional and only ever attached, and a bare `--exec-path` prints
# the path and exits, so `git --exec-path /x push` pushes nothing.
# `--config-env k=ENV` and `--attr-source <tree-ish>` do take a separated
# value. `--exec-path`, `--config-env` and `--attr-source` were measured on
# git 2.43 (ai-config#5391, #5392), where `--super-prefix` is an unknown
# option.
GIT_VALUE_OPTS = frozenset({"-C", "-c", "--git-dir", "--work-tree",
                            "--namespace", "--config-env", "--attr-source"})


def heredoc_delimiter(opener):
    r"""The delimiter word a `RX_HEREDOC_OPEN` match names.

    A backslash outside quotes only quotes the next character, so the body of
    `<<\EOF` ends at `EOF`. Every caller of the pattern reads the word here.
    """
    word = opener.group(3)
    return word if opener.group(2) else re.sub(r"\\(.)", r"\1", word)


def heredoc_terminator(opener):
    """A pattern for the line that ends the heredoc `opener` opens.

    Nothing may follow the delimiter. Bash requires the terminator line to
    match exactly --- verified directly: a body line `EOF  ` does not close the
    heredoc, the body continues past it. Accepting trailing whitespace read
    such a line as the terminator, so the rest of the body was parsed as live
    commands and a harmless call was refused.

    A carriage return directly after the word is part of the delimiter, so in
    CRLF text the body ends at `EOF\\r`; missing that hid every later command
    (ai-config#5371). After anything else, `EOF\\r` is an ordinary body line.
    """
    indent = r"[\t]*" if opener.group(1) else ""
    word = heredoc_delimiter(opener) + opener.group(4)
    return re.compile("^" + indent + re.escape(word) + "$", re.M)


# Text in which no character opens or closes anything for `_live_heredocs`.
_RX_PLAIN = re.compile(r"""[^\\'"`$(){}#<\n]+""")
_RX_BRACKET = re.compile(r"[()]")


def _arithmetic_end(command, start):
    """Where the `((...))` or `$((...))` at `start` ends, or `None` when none is there.

    A `<<` in it is a shift. Only nine brackets deep are read, so that a long
    run of brackets costs little. `((a) | b)` is a subshell.
    """
    if not command.startswith(("((", "$(("), start):
        return None
    depth = 0
    for mark in _RX_BRACKET.finditer(command, start):
        if depth > 9:
            return None
        depth += 1 if mark[0] == "(" else -1
        if depth == 1 and mark[0] == ")":
            return mark.end() + 1 if command.startswith(")", mark.end()) else None
    return None


def _bodies(command, openers, pos):
    """`([(start, end) of each body], end of the last terminator line)`.

    The bodies follow each other from `pos`, in the order of `openers`. One with
    no terminator runs to the end of the input, as the shell reads it.
    """
    spans = []
    for opener in openers:
        hit = heredoc_terminator(opener).search(command, pos)
        spans.append((pos, hit.start() if hit else len(command)))
        pos = min(hit.end() + 1, len(command)) if hit else len(command)
    return spans, pos


def _live_heredocs(command):
    """`_heredocs`, read with the shell's quoting; `None` when a quote or bracket stays open.

    A `<<` opens no heredoc in quotes, in a comment or in `((...))`. A `$(...)`
    or a backtick substitution inside double quotes starts unquoted text again,
    as in `-m "$(cat <<EOF`. `nest` holds what is open, innermost last: `"`, a
    backtick, `{` for `${`, `(` for a subshell, or `$(` for a `(` inside a word,
    whose `)` does not end the word. A `#` starts a comment only at `word_start`.

    The `)` of a `case` pattern inside `$(...)` is read as closing it.
    """
    found, openers, nest = [], [], []
    i, n, word_start = 0, len(command), 0
    while i < n:
        plain = _RX_PLAIN.match(command, i)
        if plain:
            i = plain.end()
            if command[i - 1] in " \t;&|":
                word_start = i
            continue
        ch, inner = command[i], nest[-1] if nest else ""
        if ch == "\\":
            if word_start == i and command.startswith("\n", i + 1):
                word_start = i + 2
            i += 2
            continue
        if ch == "\n" and openers and inner != '"':
            spans, end = _bodies(command, openers, i + 1)
            found.append((openers, i, spans, end))
            openers, i, word_start = [], end, end
            continue
        arithmetic = _arithmetic_end(command, i) if inner != '"' or ch == "$" else None
        if arithmetic:
            i = arithmetic
            if ch == "(":
                word_start = i
            continue
        if ch == '"' or ch == "`":
            if inner == ch:
                nest.pop()
            else:
                nest.append(ch)
                word_start = i + 1
        elif command.startswith("$$", i):
            i += 1
        elif command.startswith("${", i):
            nest.append("{")
            i += 1
        elif command.startswith("$(", i):
            nest.append("$(")
            i += 1
            word_start = i + 1
        elif ch == "}" and inner == "{":
            nest.pop()
        elif inner == '"':
            pass
        elif ansi_c := RX_ANSI_C_STRING.match(command, i):
            i = ansi_c.end()
            continue
        elif ch == "'":
            i = command.find("'", i + 1)
            if i == -1:
                return None
        elif ch == "(":
            nest.append("$(" if i and command[i - 1] in "<>=?*+@!" else "(")
            word_start = i + 1
        elif ch == ")":
            # With no bracket open, it ends a `case` pattern.
            if inner not in ("(", "$(") or nest.pop() == "(":
                word_start = i + 1
        elif ch == "\n":
            word_start = i + 1
        elif ch == "#" and inner != "{" and i == word_start:
            i = (RX_TICK_COMMENT_END if "`" in nest else RX_COMMENT_END).match(command, i).end()
            continue
        elif ch == "<" and inner != "{":
            opener = RX_HEREDOC_OPEN.match(command, i)
            if opener:
                openers.append(opener)
                i = opener.end()
                continue
        i += 1
    if nest:
        return None
    if openers:
        found.append((openers, n, [], n))
    return found


def _blind_heredocs(command):
    """`_heredocs` with every `<<` taken for an opener, for text that `_live_heredocs` cannot read."""
    found, pos = [], 0
    while (opener := RX_HEREDOC_OPEN.search(command, pos)) is not None:
        line_end = command.find("\n", opener.end())
        line_end = len(command) if line_end == -1 else line_end
        openers = []
        while opener is not None and opener.start() < line_end:
            openers.append(opener)
            opener = RX_HEREDOC_OPEN.search(command, opener.end())
        spans, pos = _bodies(command, openers, line_end + 1) if line_end < len(command) else ([], line_end)
        found.append((openers, line_end, spans, pos))
    return found


def _heredocs(command):
    """`(openers, end of their line, body spans, where the text goes on)` per line with heredocs.

    ONE LINE MAY OPEN SEVERAL HEREDOCS: `cat <<A > f1 && cat <<B > f2` queues
    two bodies, which follow back to back in the order of the openers.
    """
    live = _live_heredocs(command)
    return _blind_heredocs(command) if live is None else live


def text_heredoc_openers(command):
    """Where the `<<` that open no heredoc start: quoted ones, comments and shifts.

    For a hook that searches with `RX_HEREDOC_OPEN` itself. Those in a heredoc
    body are left out, and so are all of them when the quoting cannot be read.
    """
    live = _live_heredocs(command)
    if live is None:
        return frozenset()
    openers = {opener.start() for line in live for opener in line[0]}
    bodies = [span for line in live for span in line[2]]
    return frozenset(m.start() for m in RX_HEREDOC_OPEN.finditer(command)
                     if m.start() not in openers and not any(a <= m.start() < b for a, b in bodies))


# Stands for the Nth heredoc of a command, in private-use characters that no
# command holds.
_HEREDOC_MARK = "\ue000{}\ue001 "
_RX_HEREDOC_MARK = re.compile("\ue000([0-9]+)\ue001 ?")


def _heredoc_free(command, marked=False):
    """Blank heredoc BODIES, leaving the surrounding shell intact.

    With `marked`, each opener is followed by a `_HEREDOC_MARK` that numbers it.

    The substitution is `" << "`, with the spaces, and they are load-bearing.
    Substituting a bare `"<<"` -- what the eight former copies of it did --
    leaves `<<` flush against the newline that the caller then rewrites to `;`.
    `shlex` with `punctuation_chars=True` emits that run as the SINGLE token
    `<<;`, whose character set is not a subset of `_SHELL_OPS` (which has no
    `<`), so the separator is swallowed and the following command is absorbed
    into the previous one's argv:

        git commit -F - <<'EOF'      ->  [['git','commit','-F','-',
        msg                                '<<;','git','push']]
        EOF
        git push

    Two commands read as one. `_comment_free` keeps those two operators
    apart as well, for a caller that writes the text in its `for_shlex` form.
    Adding `<` to `_SHELL_OPS` is the wrong repair:
    it would split `sort x > out` into two commands as well.

    THE TERMINATOR IS ANCHORED, and loosely matching it was a false-DENY
    source. The old pattern accepted `[ \t]*<delim>` anywhere, so an indented
    `EOF` INSIDE a body closed the heredoc early and the rest of the body was
    parsed as live commands. The shell is stricter: `<<` requires the
    terminator at column 0, and only `<<-` strips indentation, tabs alone.
    Both spellings are honoured here.

    An unterminated heredoc runs to the end of the input, as the shell reads
    it, so everything after the opener is body.
    """
    out, pos, number = [], 0, 0
    for openers, line_end, _, after in _heredocs(command):
        # THE REST OF THE OPENER'S LINE IS NOT BODY, and dropping it was a
        # bypass: `git commit -F - <<'EOF' && git push` runs the push.
        for opener in openers:
            out += [command[pos:opener.start()], " << "]
            if marked:
                out.append(_HEREDOC_MARK.format(number))
            number += 1
            pos = opener.end()
        # The opener line's newline is kept and the terminator's is not: a second
        # becomes `;;` once newlines are `;`, which ends a `case` arm
        # (ai-config#3178).
        out.append(command[pos:line_end + 1])
        pos = after
    return "".join([*out, command[pos:]])


RX_COMMENT_END = re.compile(r"[^\n]*")
RX_TICK_COMMENT_END = re.compile(r"(?:\\.|[^\n`\\]|\\(?=\n|\Z))*")


RX_CONTINUATION = re.compile(r"\\\r?\n")
# A `$'...'` string, which may hold an escaped quote.
RX_ANSI_C_STRING = re.compile(r"\$'(?:[^'\\]|\\.)*'", re.DOTALL)

# How deep `_expansion_end` follows one expansion into the next.
MAX_EXPANSION_DEPTH = 50
# Text inside `$(...)` after which a `)` or a quote may be no syntax: a `case`
# statement's patterns, and a heredoc body that `_heredoc_free` left in place.
RX_UNCLEAR = re.compile(r"(?<![^\s;|&(`])case\s|(?<!<)<<[ \t]*\$?['\"]")
# A `${...}` that gives a default or another value: `${d:-x}`, `${a[0]=x}`.
RX_VALUE_EXPANSION = re.compile(r"\$\{!?(?:\w+|[@*#?$!-])(?:\[[^]]*\])?:?[-=+?]")
# A whole unquoted `${...}` on one line that runs no command, as in `${line%% #*}`. No
# `#` in one starts a comment (ai-config#7314). Any other `${...}` is not matched, and
# a `#` after a blank in it still counts as a comment: following every nesting of
# quotes, substitutions and comments in there hid commands that were seen before.
# regex-safe[0ef09f79]: each branch starts with another character; worst case 100k-char default of `$name`s 0.01s, hook timeout 10s
RX_PLAIN_EXPANSION = re.compile(r"""
    (?<!\$) \$\{ (?![\s|])          # not `$$` and a brace; not bash 5.3's `${ cmd; }`
    (?: [^{}()<>`'"\\$\n]           # a plain character, a `#` or a blank included
      | \\[^\n] | '[^'\n]*' | "[^"\\`$\n]*"
      | \$\w | \$\{ (?![\s|]) [^{}()<>`'"\\$\n]* \}
    )* \}""", re.VERBOSE)
RX_TICK_STRING = re.compile(r"`(?:[^`\\]|\\.)*`", re.DOTALL)


def _expansion_end(text, start, close, in_string=False, depth=0):
    """Index just past the `close` of what opened before `start`; `None` if that is not clear.

    `close` is `)` for `$(...)` or a subshell, `}` for `${...}`, and `"` for a
    double-quoted string. Each holds the others, and each has its own double
    quotes, as in bash: the inner ones of `"$(echo "it's")"` do not end the
    outer string. A `)` in a comment closes nothing.

    The answer is also `None`, rather than a guess, at `RX_UNCLEAR`, and at an
    apostrophe in a `${...}` that is itself in double quotes (`in_string`): in
    `"${x:-it's}"` bash pairs it, and `bash --posix` and dash take it as text.
    """
    if depth > MAX_EXPANSION_DEPTH:
        return None
    i = start
    single_quotes = close != '"' and not in_string
    while i is not None and i < len(text):
        ch = text[i]
        if ch == close:
            return i + 1
        ansi_c = RX_ANSI_C_STRING.match(text, i) if single_quotes else None
        if ch == "\\":
            i += 2
        elif ansi_c:
            i = ansi_c.end()
        elif ch == "'" and single_quotes:
            i = text.find("'", i + 1) + 1 or None
        elif ch == "'" and in_string:
            return None
        elif ch == "`":
            tick = RX_TICK_STRING.match(text, i)
            i = tick.end() if tick else None
        elif ch == '"':
            i = _expansion_end(text, i + 1, '"', depth=depth + 1)
        elif text.startswith(("$(", "${"), i):
            i = (_expansion_end(text, i + 2, ")", depth=depth + 1) if text[i + 1] == "("
                 else _expansion_end(text, i + 2, "}", not single_quotes, depth + 1))
        elif close != ")":
            i += 1
        elif ch == "(":
            i = _expansion_end(text, i + 1, ")", depth=depth + 1)
        elif ch == "#" and (i == start or text[i - 1].isspace() or text[i - 1] in _SHELL_OPS):
            i = RX_COMMENT_END.match(text, i).end()
        elif RX_UNCLEAR.match(text, i):
            return None
        else:
            i += 1
    return None


def _quoted_expansion_end(command, i):
    """Index just past the `$(...)`, `${...}` or backtick expansion at `i`, inside double quotes."""
    if command[i] == "`":
        tick = RX_TICK_STRING.match(command, i)
        return tick.end() if tick else None
    if command[i + 1] == "(":
        return _expansion_end(command, i + 2, ")")
    return _expansion_end(command, i + 2, "}", in_string=True)


def _is_arithmetic(text):
    """Whether the `$(...)` expansion `text` is arithmetic, `$((...))`, which runs no command."""
    return text.startswith("$((") and _expansion_end(text, 3, ")") == len(text) - 1


def _substitution_bodies(text, quoted=True):
    """The commands that the expansion `text` runs, in order: one for `$(...)` or backticks.

    A `${...}` or an arithmetic expansion runs the ones written inside it. A
    substitution inside a returned body is left there, for a reading of that body.
    """
    if text[0] == "`":
        return [re.sub(r'\\([\\`$"])' if quoted else r"\\([\\`$])", r"\1", text[1:-1])]
    if text[1] == "(" and not _is_arithmetic(text):
        return [text[2:-1]]
    bodies, i = [], 2
    while i < len(text):
        if text[i] == "`" or text.startswith("$(", i):
            end = _quoted_expansion_end(text, i) or len(text)
            bodies += _substitution_bodies(text[i:end])
            i = end
        else:
            i += 2 if text[i] == "\\" else 1
    return bodies


def _as_subshell(body):
    """`body` as a ` ( ... ) ` that `shlex` can read, or nothing when it cannot read it.

    A quoted `")"` in `body` reads as an operator (the third limit in the
    module docstring). Parentheses are added to match each such one, so that it
    does not close a subshell of the command around `body`.
    """
    commands = _comment_free(body, for_shlex=True, lift=True)
    tokens = tokens_of(commands)
    if not tokens:
        return ""
    depth = lowest = 0
    for ch in "".join(filter(is_operator_token, tokens)):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        lowest = min(lowest, depth)
    return f" {'( ' * (1 - lowest)}{commands}{' )' * (1 - lowest + depth)} "


def _escaped_for_shlex(text):
    """`text` with its continued lines joined, escaped so that `shlex` keeps it in one word.

    Inside double quotes `shlex` undoes exactly these two escapes, so the word
    it returns holds the expansion as it was written. Only a `${...}` with a
    default loses its own double quotes, so that `"${d:-"/usr"}"` still reads as
    `${d:-/usr}` to a hook that looks up the default. An escaped quote
    or backslash loses its escape there, as in bash, so a second reading of
    `bash -c "chown me ${d:-\\"/usr\\"}"` finds the path.
    """
    if RX_VALUE_EXPANSION.match(text):
        text = re.sub(r'\\(["\\])|(\\.)|"', lambda m: m.group(1) or m.group(2) or "", text, flags=re.DOTALL)
    joined = re.sub(r"(\\\\)|\\\r?\n", lambda m: m.group(1) or " ", text)
    return re.sub(r'(["\\])', r"\\\1", joined)


def _ends_operator(before, pair):
    """True when PAIR starts a new operator after the operator character BEFORE.

    PAIR is the next operator character and the one after it. A new operator
    starts where a redirection meets a parenthesis or the end of a command, as
    in `<(`, `)>`, `)&>` and `;<`.
    """
    if not before or before in "&|":
        return False
    if pair == "&>":
        return before in "()\n"
    return pair[0] not in "&|" and (before in "<>") != (pair[0] in "<>")


def _comment_free(command, for_shlex=False, nested_quotes=True, lift=False):
    """Drop unquoted `#` comments, keeping the newlines that terminate them.

    With `for_shlex`, the text is also put in a form that `shlex` can read:

    - A backslash that continues a line is written with its newline as a blank.
      One that is itself escaped, or that ends a comment, continues nothing, and
      joining there hid the next line's command.
    - A `$'...'` string that holds a `\\'` is written as `'[...]'`. `shlex` ends
      it at the escaped quote, and then fails, or takes the next command for
      quoted text when a later quote closes what it thinks is open (ai-config#7037).
    - An expansion inside double quotes (`"$(...)"`, `"${...}"` or backticks) has
      its own quotes escaped. `shlex` pairs quotes flat, so an inner `"` ended
      the outer string: `"$(printf "%s" "fix; git push later")"` read as a push,
      and an apostrophe in there could hide the push after it (ai-config#7037).
      When the end of one is not clear, the whole command is read with its
      quotes paired flat (`nested_quotes=False`), the clear expansions too. That
      can show a push that bash does not run, and a guess from a part of the
      command hid real ones.
      A clear expansion is text in its word.
    - Two unquoted operators such as the `<` and `(` of `<(ls)` get a blank
      between them. `shlex` joins them into one token, so the splitters saw
      no subshell open there, or close at the `)>` of `(ls)>f` (ai-config#7995).

    With `lift` as well, the commands that bash runs inside such an expansion
    are also written as a subshell before the command that holds them, which
    is when bash runs them: `cd a && x="$(git push)"` becomes
    `cd a && (git push) && x="$(git push)"` (ai-config#7972). The operator is
    written again, so the holder still follows the one it followed. That holds
    for `|` too: after a `;`, an `export` in a pipeline would seem to reach the
    commands after it. `stdin_shell_scripts`, which needs the pipelines as
    written, reads the command without `lift` as well. Those in
    unquoted backticks are copied too, and the holder's own copy is quoted so
    that an operator in it splits nothing. Unquoted `$(...)` needs no such
    copy, because its parentheses already split it.

    `simple_commands` turns a newline into `;` so a script's second line is
    seen as its own command. A `#` comment must therefore be removed BEFORE
    that rewrite: afterwards the comment's terminating newline is a `;`, and
    `shlex` with its default `commenters` of `#` discarded everything from the
    `#` to the end of the WHOLE input rather than to the end of its line.
    (`shell_tokens` now turns shlex's comments off, so a `#`
    this leaves in place stays part of its word.)
    Measured: `git commit -m x # note` followed by `git push` returned no
    commands past the comment, so the guard went silent on exactly the chain
    it exists to refuse.

    THE SCAN IS OVER THE WHOLE COMMAND, NOT PER LINE, and that is the
    correction rather than a detail. A first version reset quote state at
    every newline, which is wrong for the input shape this module's own
    docstring already anticipates: a double-quoted `-m` message spans
    physical lines, so a body line beginning `#` read as an unquoted comment
    and the rest of the command -- closing quote, `&&`, and the push -- was
    deleted with it. That failed OPEN, since `simple_commands` then returns
    `None` and the caller allows.

    A comment begins only where a TOKEN begins: at the start, after
    whitespace, or immediately after a shell operator character. The last is
    not a nicety --- `shlex` starts a new token straight after `&&`, `;`, `|`
    or `)`, so `git commit -m x &&#note` comments out the rest with no space
    anywhere, and a whitespace-only rule leaves that spelling open while
    closing the one beside it.

    Backslash escapes the following character outside single quotes, so it
    consumes that character rather than only itself. Skipping just the
    backslash let `\"` toggle quote state, and an odd number of them before a
    `#` corrupted the balance into the same fail-open deletion. An escaped
    blank (`a\\ #b`) is part of its word, so a `#` after it starts nothing.

    The `)` that closes a `$(` ends a substitution inside a word, not the
    word: `$(git rev-parse HEAD)#L10` is one word, and reading its `#` as a
    comment hid every command after it. Unquoted parentheses are tracked to
    tell that `)` from a subshell's; a `(` after `$`, `<`, `>` or `=` (a
    substitution, a process substitution, an array) opens one inside a word.
    A `case` pattern's `)` inside `$(...)` is read as closing it, so a `#`
    right after that substitution is still taken as a comment.

    A `#` in a plain `${...}` starts no comment: see `RX_PLAIN_EXPANSION`.

    A comment inside backticks ends at the closing backtick, not at the end of
    the line, because the shell cuts the substitution's text out first. Reading
    on to the newline hid every command after it (ai-config#6334).
    """
    single = double = tick = False
    parens = []  # one entry per open unquoted `(`: True when it is `$(`
    word_end = True  # whether a token may start at the next character
    expansion_end = 0  # where the last plain `${...}` ends
    out = []
    start = 0  # where in `out` the current simple command starts
    joiner = ";"  # the operator before it
    mark = 0  # where in `out` the text after the last operator starts
    pattern = False  # whether a `case` pattern follows: nothing is lifted to there
    run = None  # where in `command` the current run of operator characters starts
    operator = ""  # the character just before this one, when it is an unquoted operator
    i = 0
    n = len(command)

    def lift_before(text, quoted):
        """Write what the expansion `text` runs before the current command; how many were written."""
        nonlocal start, mark
        bodies = filter(None, map(_as_subshell, _substitution_bodies(text, quoted)))
        out[start:start] = lifted = [body + joiner + " " for body in bodies]
        start, mark = start + len(lifted), mark + len(lifted)
        return len(lifted)

    while i < n:
        ch = command[i]
        if run is not None and ch not in _PUNCTUATION:
            # `>&` and `<(` are runs that `shell_tokens` keeps inside a command.
            ops = command[run:i]
            if not set("<>") & set(ops):
                before = "".join(out[mark:-len(ops)]).strip()
                words = before.split()
                pattern = (";;" in ops or ";&" in ops or words[-1:] == ["in"] and "case" in words
                           or pattern and (not before or ops == "|" and before != "esac"))
                if not pattern:
                    if before or ops.strip():
                        joined_by = _RX_JOINER.search(ops)
                        joiner = joined_by[1] if joined_by else ";"
                    start = len(out)
                mark = len(out)
            run = None
        before_ch, operator = operator, ""
        joined = RX_CONTINUATION.match(command, i) if for_shlex else None
        if joined:
            out.append(" ")
            i = joined.end()
            continue
        if ch == "\\" and not single and i + 1 < n:
            out.append(ch)
            out.append(command[i + 1])
            i += 2
            word_end = False
            continue
        starts = word_end
        word_end = False
        ansi_c = None if single or double else RX_ANSI_C_STRING.match(command, i)
        if ansi_c:
            text = ansi_c.group()
            out.append("'[...]'" if for_shlex and r"\'" in text else text)
            i = ansi_c.end()
            continue
        if double and nested_quotes and (ch == "`" or command.startswith(("$(", "${"), i)):
            end = _quoted_expansion_end(command, i)
            if end is None:
                return _comment_free(command, for_shlex, nested_quotes=False)
            text = command[i:end]
            if lift:
                lift_before(text, quoted=True)
            out.append(_escaped_for_shlex(text) if for_shlex else text)
            i = end
            continue
        if ch == "'" and not double:
            single = not single
        elif ch == '"' and not single:
            double = not double
        elif single or double or i < expansion_end and ch == "#":
            pass
        elif ch == "$" and i >= expansion_end and (found := RX_PLAIN_EXPANSION.match(command, i)):
            expansion_end = found.end()
        elif ch == "`":
            closed = None if tick or not lift else RX_TICK_STRING.match(command, i)
            if closed and lift_before(closed.group(), quoted=False):
                out.append(f'"{_escaped_for_shlex(closed.group())}"')
                i, word_end = closed.end(), False
                continue
            tick = not tick
            word_end = tick
        elif ch == "(":
            parens.append(i > 0 and command[i - 1] in "$<>=")
            word_end = True
        elif ch == ")":
            word_end = not (parens and parens.pop())
        elif ch.isspace() or ch in _SHELL_OPS:
            word_end = True
        elif ch == "#":
            if starts:
                end = RX_TICK_COMMENT_END if tick else RX_COMMENT_END
                i = end.match(command, i).end()
                continue
        if lift and run is None and not (single or double) and ch in _PUNCTUATION:
            run = i
        if for_shlex and not (single or double) and ch in _PUNCTUATION:
            out.append(" " + ch if _ends_operator(before_ch, command[i:i + 2]) else ch)
            operator = ch
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def shell_tokens(command, lift=False):
    """The dequoted `shlex` token stream of `command`; `None` on a parse error.

    This is the shared front half of every split here: heredoc bodies
    blanked, backslash-continued lines joined, unquoted `#` comments dropped,
    unquoted newlines turned into `;`, then `shlex` in punctuation-aware mode.
    A control-operator run arrives as one token whose characters are all in
    `_SHELL_OPS` (`&&`, `);`, `)&&(`). A caller that needs more than an argv
    per command (the operator before or after each one, the subshell it runs
    in, a `case` pattern's `)`) walks these tokens itself rather than
    repeating the preprocessing (ai-config#3178).

    A command inside `"$(...)"` or backticks is text in its word here. With
    `lift`, it also appears in a subshell before the command that holds it
    (see `_comment_free`).
    """
    return tokens_of(live_text(command, lift))


def live_text(command, lift=False):
    """`command` without heredoc bodies and comments, in a form `shlex` can read.

    `shell_tokens` splits this text. A caller that needs the text and the
    tokens of one reading splits the text with `tokens_of`, since a second
    pass over a blanked heredoc would take the next word for its delimiter.
    """
    # ORDER MATTERS, and the natural order is wrong. Joining continuations
    # first lets a heredoc BODY line ending in a backslash eat its own
    # terminator, after which `_heredoc_free` closes at some later occurrence of
    # the delimiter word -- or never -- and everything between is swallowed.
    # Measured: `git commit -F - <<EOF / a \\ / EOF / git push` lost the push
    # entirely, so the guard went silent. A heredoc body is literal text and a
    # backslash in it continues nothing, so it must be removed BEFORE the
    # continuation join runs over what remains.
    command = _heredoc_free(command)
    return _comment_free(command, for_shlex=True, lift=lift)


def tokens_of(text, quoted_newlines=False):
    """The `shlex` tokens of `live_text` output; `None` on a parse error.

    Each newline becomes a `;`, also in a quoted word, unless `quoted_newlines`
    keeps those in words, for a caller that reads a word's text.
    """
    try:
        if quoted_newlines:
            lex = shlex.shlex(text, posix=True, punctuation_chars="();<>|&\n")
            lex.whitespace = " \t\r"
        else:
            lex = shlex.shlex(text.replace("\n", ";"), posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        # `_comment_free` removed every comment above; left to shlex, a `#`
        # inside a word (`i.sh#v2`, `s#a#b#`, `$#`, `${#A}`) would end the
        # command there and hide everything after it.
        lex.commenters = ""
        return [token.replace("\n", ";") if set(token) <= _SHELL_OPS | set("<>\n") else token
                for token in lex]
    except ValueError:
        return None


def is_operator_token(token):
    """True when `token` is a control-operator run such as `&&` or `);`."""
    return bool(token) and set(token) <= _SHELL_OPS


def simple_commands(command, lift=False):
    """Split `command` into simple-command argv lists; `None` on a parse error.

    Join backslash-continued lines, blank heredoc bodies, turn unquoted
    newlines into `;`, then let `shlex` split and dequote. The tokens come back
    DEQUOTED, so a quoted `"git push"` arrives as one token inside some other
    command's argv rather than as its own simple command.

    With `lift`, a command that bash runs inside `"$(...)"` or backticks is in the
    list too, before the command that holds it, and the holder's word still shows
    it as written (ai-config#7972). So `git commit -m "$(git push)"` is a push and
    then a commit, and `git commit -m '$(git push)'` is only a commit. Not seen:
    one in an unquoted heredoc's body, and one in a command whose quotes are not
    clear (see `_comment_free`).
    It is off by default because it can mislead a caller that carries something
    from one command to the next: an assignment in a substitution does not reach
    the commands after it. Such a caller needs `simple_commands_with_scope`.

    Subshell nesting is FLATTENED here: `(cd /a && ls)` comes back as two
    argv lists indistinguishable from `cd /a && ls`, because the `(` and `)`
    tokens are separators and are dropped with the rest. A caller that models
    shell STATE rather than asking which programs ran needs the distinction,
    since a `cd` inside a subshell moves that subshell and never the parent;
    `simple_commands_with_scope` is the same split with each argv paired with
    the subshell it runs in.
    """
    with_scope = simple_commands_with_scope(command, lift)
    if with_scope is None:
        return None
    return [argv for _scope, argv in with_scope]


# A redirection, one parenthesis, or a run of other operators, in a token that
# `shlex` made of operator characters alone: `)>&`, `<(`, `)&&(`.
_RX_OPERATOR_PART = re.compile(r"""
    [<>&|]*[<>][<>&|]*   # a redirection, with the & or | of `2>&1`, `&>` and `>|`
    | [()]               # one parenthesis
    | [;&|]+             # what ends a command
""", re.VERBOSE)


def whole_commands(command):
    """`simple_commands`, with each unquoted substitution kept inside its command.

    `simple_commands` splits at every parenthesis, so of `gh api -F b=$(cat f) x`
    it makes `gh api -F b=$`, `cat f` and `x`. A caller that reads a command's
    ARGUMENTS needs this split instead: `cat f`, then `gh api -F b=$() x`.
    `$((...))`, `<(...)`, `>(...)` and an array's `=(...)` are kept in the same
    way. What is inside comes back as commands of its own, before the command
    that holds it, so the last argv is the last command of the line.
    An array's elements are no command, and are left out.

    Text right after a `)` is a word of its own: `$(pwd)/x` gives `$()`, `/x`.
    A `case` pattern's `)` inside a substitution ends that substitution early.
    As in every split here, a quoted word of operator characters alone
    (`--title ';'`) is taken for the operator.
    `None` on a parse error.
    """
    tokens = shell_tokens(command)
    return None if tokens is None else _whole_commands(tokens)


def _whole_commands(tokens):
    """`whole_commands` of a command that is already split into TOKENS."""
    found, outer, words = [], [], []

    def end_command():
        nonlocal words
        in_array = outer and outer[-1] and outer[-1][-1][-1:] == "="
        if words and not in_array:
            found.append(words)
        words = []

    for token in tokens:
        if not token or not set(token) <= _SHELL_OPS | {"<", ">"}:
            words.append(token)
            continue
        for part in _RX_OPERATOR_PART.findall(token):
            if part == "(":
                if not words or words[-1][-1:] not in ("$", "<", ">", "="):
                    end_command()
                outer.append(words)
                words = []
            elif part == ")":
                end_command()
                words = outer.pop() if outer else []
                if words:
                    words[-1] += "()"
            elif part[0] in ";&|" and not set(part) & {"<", ">"}:
                end_command()
            else:
                words.append(part)
    end_command()
    while outer:
        words = outer.pop()
        end_command()
    return found


def commands_with_heredocs(command, lift=False):
    """`whole_commands`, each as `(argv, texts)` with the heredocs it holds.

    For a hook that reads what a command posts or commits: in
    `cat > f <<A && gh pr comment 5 --body-file - <<B`, only the second text
    belongs to `gh`. A heredoc in a quoted substitution belongs to the command
    that holds the quotes, as in `gh pr comment 5 --body "$(cat <<A ...)"`, and
    one in an unquoted `$(...)` or an earlier pipe stage to the command in there.

    A heredoc for a group, as in `(gh ...) <<A`, belongs to no command.

    `lift` is `simple_commands`'s: the `gh` of `url="$(gh pr create <<A ...)"`
    is then a command too, and the text belongs to it and to the holder. A
    caller that follows `cd` or an override leaves it off, since a lifted
    command reads as one that runs in the same shell.
    A text is as written, so the tabs that `<<-` strips are still in it.
    `None` on a parse error.
    """
    texts = [body for _, bodies in _heredocs_by_line(command) for body in bodies]
    tokens = tokens_of(_comment_free(_heredoc_free(command, marked=True), for_shlex=True, lift=lift),
                       quoted_newlines=True)
    if tokens is None:
        return None
    found = []
    for words in _whole_commands(tokens):
        numbers = [int(n) for word in words for n in _RX_HEREDOC_MARK.findall(word)]
        argv = [_RX_HEREDOC_MARK.sub("", word) for word in words
                if not _RX_HEREDOC_MARK.fullmatch(word)]
        found.append((argv, [texts[n] for n in numbers if n < len(texts)]))
    return found


def words_in_order(command, *words):
    """Whether `command` holds the whole words `words`, in that order and in any case.

    A text search for a guard whose `simple_commands` returned `None`, so that a
    command it cannot read (a heredoc whose delimiter is `'E O'`) is not
    taken for one with nothing in it (ai-config#7037). It reads quoted text and
    comments too, so ask it only after the parser has failed. Any case, so that
    `git` finds each program word `git_subcommand` knows, `$GIT` and `${GIT}` too.
    """
    at = 0
    for word in words:
        found = re.compile(rf"(?<![\w-]){re.escape(word)}(?![\w-])", re.IGNORECASE).search(command, at)
        if found is None:
            return False
        at = found.end()
    return True


def simple_commands_with_scope(command, lift=False):
    """`simple_commands`, each argv paired with the SUBSHELL IT RUNS IN.

    A scope is the tuple of subshell ids from the caller's own shell down to
    the command, so `(0,)` is the caller's shell and `len(scope) - 1` is the
    nesting depth. Every `(` allocates a FRESH id, so two sibling subshells
    at the same depth carry different scopes and a caller can tell that the
    second inherited from the parent rather than from the first.

    Parens are read one character at a time rather than by net count, because
    a single separator token can both close and open: `shlex` emits `);` and
    `)&&(` as one token each, and only the ordered read gives `)&&(` a new id
    on the far side. The per-token net count this replaced got the depth
    right and the identity wrong.

    `{ ... }` grouping is NOT nesting for this purpose and is not counted: it
    runs in the current shell, so a `cd` inside one does move the caller.
    """
    toks = shell_tokens(command, lift)
    if toks is None:
        return None
    cmds, cur, scope, cur_scope, opened = [], [], [0], (0,), 0
    for tok in toks:
        if is_operator_token(tok):
            if cur:
                cmds.append((cur_scope, cur))
                cur = []
            for ch in tok:
                if ch == "(":
                    opened += 1
                    scope.append(opened)
                elif ch == ")" and len(scope) > 1:
                    scope.pop()
        else:
            if not cur:
                cur_scope = tuple(scope)
            cur.append(tok)
    if cur:
        cmds.append((cur_scope, cur))
    return cmds


def _unwrapped_program(token):
    """The name in `UNWRAPPED_PROGRAMS` that `token` runs, or None."""
    if token.startswith("-") or ENV_ASSIGNMENT.match(token):
        return None
    name = "git" if GIT_VARIABLE.match(token) else os.path.basename(token)
    return name if name in UNWRAPPED_PROGRAMS else None


def _wrapped_program_at(words, i):
    """Whether `words[i]`, some way after a wrapper, is the program it runs.

    Not when it is an option's value or stands right before such a program, as
    both `git` and `/tmp/git` do in `sudo -u git flock /tmp/git git push`. For
    `gh` and `glab` a subcommand or an option must follow, so that `sudo pkill gh`
    and `sudo rm -r /srv/gh /srv/x` stay what they are.
    """
    name, following = _unwrapped_program(words[i]), " ".join(words[i + 1:i + 2])
    if not name or RX_WRAPPER_VALUE_OPTION.fullmatch(words[i - 1]) or _unwrapped_program(following):
        return False
    return name == "git" or bool(re.match(r"-|[a-z-]+\Z", following))


def strip_env(argv):
    """`(env, argv_with_program_first)` for one simple command.

    Adapted from `hooks/no-push-without-self-review.py`'s `_strip_env`, which is
    the tested in-repo implementation. Leading env assignments, command
    wrappers, and shell keywords are peeled off, and the program token is
    normalized to its basename -- so `/usr/bin/git push`, `timeout 60 git push`,
    `{ git commit -m x; }`, and `sudo -u me git push` all resolve to a `git`
    first token, as they do for the guard this one is paired against. `gh` and
    `glab` are found the same way.

    `env` is the list of assignment TOKENS, in order, and never contains an
    `export` word --- a caller trusting otherwise would strip a prefix that
    cannot be present.

    An `export` token STOPS the scan and yields no program, because the
    builtin runs nothing: `export FOO=1 git push` exports three names and
    invokes no git. Peeling it as though it were a wrapper is what made this
    return `git push` for a command that never pushes.
    """
    rest, env, after_wrapper = list(argv), [], False
    while rest:
        tok = rest[0]
        if ENV_ASSIGNMENT.match(tok):
            env.append(tok)
            rest = rest[1:]
            after_wrapper = False
            continue
        # `export` RUNS NOTHING, so it is a stop rather than a peel. It is a
        # builtin whose arguments are names and assignments, so
        # `export FOO=1 git push` exports the three names `FOO`, `git` and
        # `push` and invokes no git at all -- verified against bash, which
        # produced no git output for it. Peeling the word (and then the
        # assignment after it) left `git push` as the command and refused a
        # call that never happens. Nothing after `export` in this simple
        # command can be a git invocation, so return no program at all.
        if tok == "export":
            return env, []
        # By basename, as command_program does: `/usr/bin/timeout 60 git push`
        # runs the push too (ai-config#6340).
        if os.path.basename(tok) in COMMAND_WRAPPERS:
            after_wrapper = True
            rest = rest[1:]
            continue
        if tok in SHELL_KEYWORDS:
            after_wrapper = False
            rest = rest[1:]
            continue
        # A wrapper's own arguments, so `env -i`, `timeout 5` and `sudo -u me`
        # do not stop the scan before `git`. Enumerating each wrapper's option
        # grammar would be its own parser, so instead look ahead a bounded
        # distance for a known program and drop what precedes it. Nothing is
        # consumed unless one is actually found, so a wrapper running something
        # else is left alone. `nice mycommand git push` therefore reads as a
        # push (ai-config#3321), and that is kept: stopping at the first bare
        # word instead missed the real pushes in `nohup setsid git push` and
        # `nohup > log git push`, and no list of programs that run their
        # arguments is ever complete.
        if after_wrapper and not _unwrapped_program(tok):
            window = range(1, min(1 + WRAPPER_ARG_WINDOW, len(rest)))
            hit = next((i for i in window if _wrapped_program_at(rest, i)), None)
            if hit is not None:
                rest = rest[hit:]
                continue
        break
    program = _unwrapped_program(rest[0]) if rest else None
    return env, [program, *rest[1:]] if program else rest


def env_value(env_tokens, name):
    r"""The value assigned to `name` by `env_tokens`, or `None`.

    The LAST assignment wins, as the shell does. Tokens arrive already
    `export`-free, because `strip_env` stops at an `export` token rather than
    peeling it.

    That is not a gap in the `ALLOW_MERGE` escape valve, though
    `hooks/no-unauthorized-merge.py`'s anchor does accept a
    `(?:export\s+)?` prefix. The one-line spelling it accepts runs no command
    at all --- `export ALLOW_MERGE=1 git merge main` exports the names
    `git`, `merge` and `main` --- so there is nothing for an escape valve to
    authorize. The spellings that DO carry the value into a git invocation
    are the bare `ALLOW_MERGE=1 git merge ...` prefix, which arrives here as
    an assignment token, and a separate `export ALLOW_MERGE=1;` statement,
    whose effect on a later simple command is outside what a single argv can
    show.
    """
    value = None
    for tok in env_tokens:
        key, sep, val = tok.partition("=")
        if sep and key == name:
            value = val
    return value


def words_from(argv, program):
    """ARGV from the word that names PROGRAM on, or `[]`.

    For a hook that only reads text: it also finds the program behind a wrapper
    that `strip_env` does not know, as in `xargs gh pr comment`, and in
    `echo gh`, which runs nothing.
    """
    return next((argv[i:] for i, word in enumerate(argv) if os.path.basename(word) == program), [])


def git_subcommand(argv):
    """`(subcommand, rest, env)` when `argv` is a `git` invocation, else `None`.

    `env` is the leading assignment tokens, so a caller can read an override
    prefix scoped to THIS command rather than to any segment of the line.
    `rest` is everything after the subcommand word.

    The subcommand is returned VERBATIM for the caller to compare with `==`,
    which is what keeps a caller from repeating `no-unshipped-commit.py`'s
    measured bug: a `\\b` word boundary sits happily between `commit` and `-`,
    so a `git\\s+commit\\b` scan matched `git commit-tree` and
    `git commit-graph write`.
    """
    env, rest = strip_env(argv)
    if not rest or rest[0] != "git":
        return None
    i = 1
    while i < len(rest) and rest[i].startswith("-"):
        i += 2 if rest[i] in GIT_VALUE_OPTS else 1
    if i >= len(rest):
        return None  # bare `git`, or global options only
    return rest[i], rest[i + 1:], env


def resolve_cd_target(rest: list[str], cur_dir: str | None) -> str | None:
    """The directory a `cd`, `pushd`, or `popd` leaves the shell in.

    `rest` is one simple command's argv, `strip_env`-normalized, whose first
    token is `cd`, `pushd`, or `popd`. `cur_dir` is where the shell stood
    before it. `None` comes back when the move is INDETERMINATE rather than
    absent -- `cd -` goes to `OLDPWD`, `popd` pops a stack this scan does not
    simulate, and a `$VAR` target expands at runtime -- so a caller must
    treat `None` as "somewhere I cannot name", never as "unchanged".

    Moved here from `hooks/no-push-without-self-review.py`, which now
    imports it, so one implementation serves every caller
    (ai-config#3177).
    """
    cmd_name = rest[0]
    if cmd_name == "popd":
        # `popd -n` suppresses the directory change, leaving cur_dir untouched.
        if any(tok.startswith("-") and "n" in tok and tok != "-" for tok in rest[1:]):
            return cur_dir
        # Without a full dirstack simulation across commands, popd without -n clears the hint.
        return None

    # For `cd` and `pushd`: parse flags and positional directory target.
    i = 1
    target = None
    suppress_chdir = False
    while i < len(rest):
        tok = rest[i]
        if tok == "--":
            # End of options; next token (if present) is the target directory.
            if i + 1 < len(rest):
                target = rest[i + 1]
            break
        if tok == "-":
            # `cd -` switches to OLDPWD, which is indeterminate without shell state.
            return None
        if tok.startswith("+") or (tok.startswith("-") and tok[1:].isdigit()):
            # `pushd +N` or `pushd -N` rotates the directory stack.
            return None
        if tok.startswith("-"):
            # Flags like -P, -L, -e, -@ for cd, or -n for pushd
            if cmd_name == "pushd" and "n" in tok:
                suppress_chdir = True
            i += 1
            continue
        target = tok
        break

    if cmd_name == "pushd" and suppress_chdir:
        # `pushd -n <dir>` rotates/modifies stack without changing current working directory.
        return cur_dir

    if target is None:
        # Bare `cd` or `cd -P` with no directory defaults to $HOME (~).
        # For pushd with no args, it swaps top 2 stack entries (indeterminate -> None).
        if cmd_name == "pushd":
            return None
        target = "~"

    # Expand ~ and ~/path
    if target == "~" or target.startswith("~/"):
        target = os.path.expanduser(target)
    elif target.startswith("$HOME/") or target == "$HOME" or target.startswith("${HOME}/") or target == "${HOME}":
        home = os.path.expanduser("~")
        if target in ("$HOME", "${HOME}"):
            target = home
        elif target.startswith("$HOME/"):
            target = os.path.join(home, target[len("$HOME/"):])
        elif target.startswith("${HOME}/"):
            target = os.path.join(home, target[len("${HOME}/"):])
    elif "$" in target or "`" in target:
        # Unexpanded shell variables/substitutions cannot be resolved statically.
        return None

    # Before `isabs`: on Windows under Python 3.13, `isabs("/c/Users/x")` is
    # False, so a Git Bash drive path was joined onto `cur_dir` and then
    # normalized into a drive-less path nothing downstream could repair.
    target = native_path(target)
    is_abs = os.path.isabs(target) or bool(re.match(r"^[A-Za-z]:[/\\]", target))
    was_windows_drive_forward = bool(re.match(r"^[A-Za-z]:/", target or "")) or (
        bool(re.match(r"^[A-Za-z]:/", cur_dir or "")) and not is_abs
    )
    resolved = os.path.normpath(target if is_abs or cur_dir is None else os.path.join(cur_dir, target))
    if was_windows_drive_forward:
        resolved = resolved.replace("\\", "/")
    return resolved


def move_dir(rest, cur):
    """The directory a `cd`, `pushd` or `popd` argv leaves the shell in.

    `resolve_cd_target`, plus one rule a caller tracking a directory across
    commands needs: `cur` is None while the directory is unknown, and an
    unknown directory plus a relative move stays unknown.
    Moved from `hooks/flag-commit-a-sweeps-submodule.py` (ai-config#1731).
    """
    target = resolve_cd_target(rest, cur)
    if target is None or (cur is None and not os.path.isabs(target)):
        return None
    return target


_LEAD_KEYWORDS = {"then", "do", "else", "elif", "if", "while", "until",
                  "time", "!"}


def _starts_with_cd(piece):
    """True if the pipeline stage `piece` is a cd, pushd or popd, after any
    leading shell keywords (`then cd x`)."""
    words = piece.split()
    while words and words[0] in _LEAD_KEYWORDS:
        words.pop(0)
    return bool(words) and words[0] in ("cd", "pushd", "popd")


_QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
_SEGMENTS = re.compile(r"&&|\|\||[;\n(){}]")
_PIPE_OR_JOB = re.compile(r"([|&])")


def unreachable_cd(command):
    """True if a `cd`, `pushd` or `popd` in `command` runs in a subshell of
    its own, so its directory never reaches the commands after it: a stage of
    a pipeline (`cd /x | cat`, which bash forks) or a backgrounded one
    (`cd /x &`). Read from the text with the quoted strings blanked.
    A caller passes the result as `walk_dirs`'s `ignore_cd`, so any such form
    makes it ignore EVERY directory change in the command and check the
    starting directory instead (the warn side).
    Moved from `hooks/flag-commit-a-sweeps-submodule.py` (ai-config#1731)."""
    text = _QUOTED.sub(" ", command)
    text = re.sub(r"[0-9]*[<>]&[0-9-]*|&>>?", " ", text)  # 2>&1, &>f
    for segment in _SEGMENTS.split(text):
        parts = _PIPE_OR_JOB.split(segment)  # piece, op, piece, ...
        stages = parts[0::2]
        ops = parts[1::2]
        for pos, piece in enumerate(stages):
            if not _starts_with_cd(piece):
                continue
            if "|" in ops:
                return True
            if pos < len(ops) and ops[pos] == "&":
                return True
    return False


def walk_dirs(cmds, start, ignore_cd=False, skip=None, move=move_dir):
    """Yield `(argv, env, rest, cur_dir)` for each simple command in `cmds`.

    `cmds` is `simple_commands_with_scope` output, `start` the directory the
    line starts in (None when unknown), and `cur_dir` the directory the shell
    stands in when that command runs.
    Each subshell starts from its parent's directory, and a `cd` inside it
    never reaches the parent.
    A `cd`, `pushd` or `popd` is yielded with the directory it starts from,
    then moves its own scope, unless `ignore_cd` (a line whose `cd` runs in a
    forked pipeline stage or background job).
    A command for which `skip(argv)` is true is neither yielded nor moves.
    `move(rest, cur)` computes each move; a caller that can see the
    filesystem passes one that keeps `cur` when the target does not exist,
    since a failed `cd` leaves the shell where it was.
    Moved from `hooks/flag-commit-a-sweeps-submodule.py` so every hook that
    needs "where does this command run" calls one walk (ai-config#1731).
    """
    dirs = {(0,): start}

    def dir_of(scope):
        while scope not in dirs:
            scope = scope[:-1]
        return dirs[scope]

    for scope, argv in cmds:
        if skip is not None and skip(argv):
            continue
        env, rest = strip_env(argv)
        cur = dir_of(scope)
        yield argv, env, rest, cur
        if rest and rest[0] in ("cd", "pushd", "popd") and not ignore_cd:
            dirs[scope] = move(rest, cur)


def payload_dir(payload):
    """The directory a tool call's command starts in: `tool_input.Cwd`, then
    the payload's `cwd`, then this process's own directory, which can be a
    different repository from the one the command runs in (ai-config#2026)."""
    inp = payload.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    return next((c for c in (inp.get("Cwd"), payload.get("cwd"))
                 if isinstance(c, str) and os.path.isabs(c)), os.getcwd())


def git_target(rest, cur):
    """`(rest, dir)`: `rest` without git's global options, and the directory
    they make git act in.

    `rest` is an argv whose first token is `git`, and `cur` is where the shell
    stands (None when unknown). `dir` is None when the repository cannot be
    named from the text: an unknown `cur`, a `-C` holding an unexpanded
    variable, or a `--git-dir`/`--work-tree` redirect. A caller that reports
    what a repository holds should then stay silent rather than read another
    one (ai-config#2026).
    """
    i = 1
    while i < len(rest) and rest[i].startswith("-"):
        opt = rest[i]
        if opt.split("=")[0] in ("--git-dir", "--work-tree"):
            cur = None
        elif opt == "-C" and i + 1 < len(rest):
            cur = move_dir(["cd", "--", rest[i + 1]], cur)
        i += 2 if opt in GIT_VALUE_OPTS else 1
    return ["git", *rest[i:]], cur


def commands_with_dir(command, start):
    """`[(argv, dir)]` for each simple command in `command`, or None when it
    does not parse.

    `dir` is where the shell stands when that command runs, and None when the
    text does not say (`cd "$d"`, `cd -`). A `cd` in a forked pipeline stage
    or a background job makes the later directories unknown too.
    """
    cmds = simple_commands_with_scope(command)
    if cmds is None:
        return None
    move = (lambda _rest, _cur: None) if unreachable_cd(command) else move_dir
    return [(argv, cur) for argv, _env, _rest, cur
            in walk_dirs(cmds, start, move=move)]


# A SHELL specifically, which is a narrower question than "an interpreter".
# Only a shell's `-c` takes a nested COMMAND LINE. `python -c` takes Python
# SOURCE, where `git push` is a syntax error rather than a push, so re-testing
# a Python `-c` argument under shell semantics invents commands nobody ran.
# The distinction is `hooks/no-empty-promise.py`'s, which spent four review
# rounds on this class and is the reference implementation.
#
# Wider than the reference in two ways it was measured to need. `ash` is the
# default shell on Alpine and the busybox applet, and `mksh`/`pdksh` take `-c`
# identically; a bypass guard's coverage is decided by its weakest spelling.
# And a version suffix is an ordinary way to name a binary -- the reference
# allows one for `python[\d.]*` and for no shell, so `/bin/bash-5.2 -c` walked
# past it.
SHELL_PROGRAM = re.compile(
    r"\A(?:[\w.@/-]*/)?(?:ash|bash|dash|ksh|mksh|pdksh|sh|zsh)(?:-?[\d.]+)?\Z",
    re.I)

# `busybox sh -c ...` names the shell in ARGV[1]. The applet is the program as
# far as the kernel is concerned and the shell as far as this question is.
_MULTICALL = re.compile(r"\A(?:[\w.@/-]*/)?busybox\Z", re.I)

# A `-c`-shaped flag hands a command STRING to the shell.
#
# WIDER than the reference implementation's `-[a-z]*c`, which anchors the `c`
# last and so reads `-ec` and misses `-cx`. Short options cluster in any order
# and every shell here spells `-c` as one letter, so a cluster CONTAINING `c`
# sets it: `bash -cx 'git push'` really pushes.
#
# A LOWERCASE `c` is required, and any case is allowed around it. `-C` alone is
# `noclobber`, a different option taking no command, and matching it
# case-insensitively produced a hard refusal on `bash -C <file>`, which runs a
# FILE by that name and pushes nothing. But dropping case-insensitivity from
# the whole cluster went too far the other way: `bash -cC '<cmd>'` really runs
# `<cmd>`, and an all-lowercase cluster arm cannot express "contains a
# lowercase `c`" (ai-config#1973 review, round 2 finding 8).
#
# `--command` was carried over from the reference implementation and removed:
# no shell in SHELL_PROGRAM accepts it (`bash --command x` reports "invalid
# option"), so it only ever produced a false DENY. Reusing a pattern
# structurally without checking that each element transfers is exactly what
# `shared/workflow/check-purpose-before-reusing.md` is about.
#
# `+` is accepted alongside `-` because every shell here spells its `set`
# options both ways.
#
# `-check` is deliberately matched, unlike in the reference implementation:
# bash parses it as `-c -h -e -c -k`, so it really is a `-c`. Over-detecting a
# flag is bounded here because the PROGRAM is checked first AND the scan stops
# at the script operand -- without that second stop, `bash script.sh -c "x"`
# was refused for a `-c` belonging to the script's own argv (round 2 finding
# 5).
DASH_C_FLAG = re.compile(r"\A[-+][A-Za-z]*c[A-Za-z]*\Z")

# Tokens that may precede the program without changing what runs.
#
# `setsid` is the ONLY addition over COMMAND_WRAPPERS. An earlier version of
# this comment named `sudo` and `stdbuf` as additions too; both are already
# members, and `stdbuf` never appeared in the literal at all (ai-config#1973
# review, round 2 finding 6). The wording had been written against
# `hooks/no-empty-promise.py`'s `_EXEC_PREFIX`, which lists a different set.
_DESCENT_SKIPPABLE = COMMAND_WRAPPERS | {"setsid"}


def command_program(argv):
    """Index of ARGV's program token, for the purpose of finding a SHELL.

    Not a general program resolver, and the summary used to read as one. When
    the wrapper look-ahead finds no shell, this returns the index of the
    wrapper's first ARGUMENT rather than of the program:
    `command_program(["timeout", "5", "git", "push"])` is 1, which is `"5"`.
    That is harmless to the only caller, which rejects a non-shell
    immediately, and would mislead any other.

    Leading `VAR=value` assignments and wrappers are skipped. A wrapper with
    its own arguments (`sudo -u me bash`, `timeout 5 bash`, `env -i bash`) is
    handled by looking ahead a bounded distance for a shell rather than by
    modelling each wrapper's option grammar -- the same trick `strip_env` uses,
    and nothing is consumed unless a shell is actually found.
    """
    index, after_wrapper = 0, False
    while index < len(argv):
        token = argv[index]
        if ENV_ASSIGNMENT.match(token):
            index += 1
            after_wrapper = False
            continue
        # A shell KEYWORD is not the program. `strip_env` has skipped these
        # since the constant was introduced, and its comment says why: the
        # splitter breaks on `;` and `&&`, so the keyword lands at argv[0] of
        # the segment carrying the command. Omitting the same skip here made
        # every keyword-wrapped nesting invisible to the descent --
        # `{ sh -c "git push --force origin main"; }`, `if true; then sh -c
        # "..."; fi` and `for i in 1; do sh -c "..."; done` were each SILENT
        # while their unwrapped forms denied (ai-config#1973 review, round 4
        # finding 1, reproduced independently by the @claude review of #3645).
        if token in SHELL_KEYWORDS:
            index += 1
            after_wrapper = False
            continue
        # Basename first. The membership test used to be an exact string while
        # SHELL_PROGRAM allows a path prefix, so `/bin/sh -c` was followed and
        # `/usr/bin/env bash -c` was not -- measured silent on both guards
        # while really running the push (ai-config#1973 review, round 2).
        if os.path.basename(token) in _DESCENT_SKIPPABLE:
            index += 1
            after_wrapper = True
            continue
        if after_wrapper:
            window = argv[index:index + WRAPPER_ARG_WINDOW]
            hit = next((offset for offset, candidate in enumerate(window)
                        if SHELL_PROGRAM.match(candidate)
                        or _MULTICALL.match(candidate)), None)
            if hit is not None:
                index += hit
        break
    if index < len(argv) and _MULTICALL.match(argv[index]):
        index += 1
    return index


def nested_shell_commands(argv):
    """Every token in ARGV that a shell there might be handed as a command.

    STOP MODELLING THE OPTION GRAMMAR. Three rounds of review found three
    separate holes in it, each a real push executing while both guards stayed
    silent: an operand assumed adjacent to `-c`; an option's VALUE read as the
    script operand (`bash -o pipefail -c`); a `+`-prefixed set option read the
    same way (`bash +x -c`), and a value-taking option AFTER the `-c`
    (`bash -c -O extglob`) whose value was returned as the command. Each fix
    named the next gap in its own comment. `bash --`, `bash -oc` and
    `bash --command` were the over-blocks the same modelling produced.

    The enumeration is not finishable, and it does not have to be, because
    over-detection here is nearly free. A candidate that is not really a
    command line is handed to the caller's own analysis, which finds no `git`
    in it and reports nothing. The cost of a wrong guess is one wasted scan;
    the cost of a missed one is an unguarded destructive command. So when the
    program is a shell and a `-c`-shaped flag appears anywhere in its argv,
    every token after the PROGRAM is a candidate, except the `-c`-shaped
    tokens themselves.

    Stated that precisely because the shorter "EVERY later token" is wrong in
    both directions, and this sentence is the whole specification of the
    design. Tokens BEFORE the flag are candidates too:

        >>> nested_shell_commands(["bash", "-o", "pipefail", "-c", "git push"])
        ['-o', 'pipefail', 'git push']

    and a second `-c` AFTER the flag is not one (round 4 finding 13).

    Returns a list, possibly empty, in argv order.

    What this over-detects, stated rather than discovered later: `bash -- -c
    "<cmd>"` runs no `<cmd>` (the `--` makes `-c` the script name and bash
    exits 127), and `bash script.sh -c "<cmd>"` hands `-c "<cmd>"` to the
    script's own argv. Both are scanned, and both cost only a scan unless the
    token really does carry a gated command -- in which case blocking a command
    that executes nothing is the cheap error.
    """
    split_string = _env_split_string(argv)
    index = command_program(argv)
    if index >= len(argv) or not SHELL_PROGRAM.match(argv[index]):
        return split_string
    rest = argv[index + 1:]
    if not any(DASH_C_FLAG.match(token) for token in rest):
        return split_string
    return split_string + [
        token for token in rest if not DASH_C_FLAG.match(token)]


# `env -S` / `--split-string` takes ONE argument and splits it into a command
# line itself, so `env -S 'bash -c "<cmd>"'` really execs that shell -- but the
# whole invocation is a single already-quoted token, and `command_program`
# skips `env` as a bare wrapper and then finds no shell. The descent never
# reached it, and `env -S 'bash -c "git push --force origin main"'` ran the
# push while the guard stayed silent (ai-config#1973 review, round 4 finding 5,
# reproduced independently by the @claude review of #3645).
#
# Both spellings, attached and detached, and `-vS` style clusters: `env` reads
# `-S` anywhere in a short cluster.
_ENV_PROGRAM = re.compile(r"\A(?:[\w.@/-]*/)?env\Z")
_SPLIT_STRING_ATTACHED = re.compile(r"\A(?:-[A-Za-z]*S|--split-string=)(.+)\Z")
_SPLIT_STRING_BARE = re.compile(r"\A(?:-[A-Za-z]*S|--split-string)\Z")


def _env_split_string(argv):
    """The command lines `env -S` would split out of ARGV, in argv order.

    Over-detects on purpose, like the rest of this module: a token that is not
    really a command line costs one wasted scan, while a missed one is an
    unguarded destructive command.

    The `env` is looked for in a WINDOW from the head rather than at `argv[0]`
    alone. Testing only the head asked whether `env` was typed first, which is
    a different question from whether `env` runs: every one of `command`,
    `sudo`, `nohup` and `exec` is already in `COMMAND_WRAPPERS`, which
    `command_program` skips two functions up, so the module knew those words
    were transparent while this function did not -- and `command env -S "bash
    -c '<push>'"` ran the push with both guards silent, where the bare `env -S`
    spelling denied (ai-config#3645 pre-merge gate, finding 3).

    A window rather than a wrapper-by-wrapper skip, for the reason
    `nested_shell_commands` gives at length: the enumeration is not finishable
    and does not have to be, because a wrong guess costs one scan of a token
    that carries no gated command.
    """
    start = next((position for position, token
                  in enumerate(argv[:1 + WRAPPER_ARG_WINDOW])
                  if _ENV_PROGRAM.match(os.path.basename(token))), None)
    if start is None:
        return []
    out = []
    for position, token in enumerate(argv[start + 1:], start=start + 1):
        attached = _SPLIT_STRING_ATTACHED.match(token)
        if attached:
            out.append(attached.group(1))
        elif _SPLIT_STRING_BARE.match(token) and position + 1 < len(argv):
            out.append(argv[position + 1])
    return out


def shell_c_expansions(command, max_depth=3, lift=False):
    """`command` first, then every command line reachable via a shell's `-c`.

    WHY THIS EXISTS
    ---------------
    A hook that tokenizes and compares exact tokens is bypassed outright by
    wrapping the gated command in an interpreter's `-c` argument. `shlex`
    collapses the embedded command into ONE opaque token, so `argv[0]` is the
    interpreter and every head-token comparison fails immediately.

    Measured on `main` (ai-config#1973): `git push --force origin main` fed to
    `hooks/no-clobbering-push.py` denies, and `sh -c "git push --force origin
    main"` produces no output and is silently allowed. That is the direction
    `shared/principles/fail-fast.md` calls the dangerous one -- a silent
    discharge rather than an over-warn.

    HOW TO USE IT
    -------------
    Analyse each returned string SEPARATELY. Do not concatenate their argv
    lists: a nested `-c` argument is a DIFFERENT SHELL, so its `cd` moves that
    shell and not the caller's.

    A caller that resolves anything against a WORKING DIRECTORY must go
    further than that, and `hooks/no-clobbering-push.py` records what happens
    when it does not: this function cannot tell a nested shell what directory
    it starts in, because that depends on the `cd`s the outer shell ran first.
    A verdict that depends on a directory is therefore unsound for a nested
    piece, and evaluating one anyway fabricated a warning quoting an unrelated
    repository's commits. Use nested pieces only for verdicts decidable from
    the command TEXT.

    With `lift`, a shell inside `"$(...)"` or backticks is found too (see
    `simple_commands`).

    THE FAILURE DIRECTION INVERTS WHEN THIS IS COPIED INTO A GUARD
    --------------------------------------------------------------
    In `hooks/no-empty-promise.py`, where this descent was extracted from, each
    give-up point fails CLOSED -- the worst case is a promise that does not
    discharge. In a guard the identical give-up point fails OPEN. So the limits
    below are not the reference's limits with a different label on them; they
    are holes, and each one is a command that runs while the guard is silent.

    LIMITS
    ------
    A shell function, an `eval`, a command assembled from a variable, a remote
    command sent by `ssh`, a `-c` operand built by expansion, and any shell not
    in SHELL_PROGRAM all yield nothing extra.

    So does an interpreter that SHELLS OUT rather than taking a command line:
    `python3 -c "import os; os.system('git push --force origin main')"` and
    `perl -e "system(q(...))"` run the push and yield nothing here. That is
    deliberate -- a Python `-c` argument is SOURCE, and reading it as shell
    once made a bare path inside it look like an execution -- but it is named
    because the issue this closes is titled around an interpreter's `-c`, and
    a reader could otherwise take the silence for coverage (round 4
    finding 9).

    So does a wrapper chain longer than `WRAPPER_ARG_WINDOW` tokens --
    `sudo -u me -H -E -i -n bash -c "<push>"` measured silent -- and a wrapper
    the set does not know, such as `flock /tmp/x bash -c` or
    `git bisect run sh -c`. `bash -s` reads its script from stdin, which is not
    in the argv at all; `stdin_shell_scripts` below covers that one.
    Each of these is a HOLE rather than a design boundary, and they are named
    here because the previous version of this section listed only the first
    group and so read as exhaustive (ai-config#1973 review, round 2
    finding 9).

    So does a `-c` nested more than `max_depth` levels deep. Measured at the
    default of 3: one, two and three levels of `bash -c` reach the push, four
    and five do not. It is listed among the holes rather than only under
    BOUNDS below, because a reader auditing coverage reads the enumerated
    list and a cap named elsewhere as a performance knob does not register as
    a bypass (ai-config#3645 pre-merge gate, finding 8).

    BOUNDS
    ------
    `max_depth` and the `seen` set bound the walk, and neither is what makes it
    terminate. The operand is NOT always a substring of its parent, which this
    paragraph claimed until round 2 of ai-config#1973's review: `simple_commands`
    returns DEQUOTED tokens, so `bash -c "git commit -m \\"x\\""` yields
    `git commit -m "x"`, which its parent does not contain. What is true, and
    is what makes the recursion finite, is that dequoting never lengthens and
    the program plus its `-c` are always consumed, so each operand is strictly
    shorter than the text it came from. The bounds cap work on adversarial
    input rather than preventing a loop. `max_depth` is nonetheless a real
    hole, and it is named as one in LIMITS above: raising it is nearly free
    for the `deny_only`, network-free lexical pass both guards run, and the
    default stays at 3 only because nothing has yet been measured past it.

    An unparseable piece yields no children and does not discard the pieces
    already found.
    """
    found = [command]
    seen = {command}
    frontier = [(command, 0)]
    while frontier:
        text, depth = frontier.pop(0)
        if depth >= max_depth:
            continue
        argvs = simple_commands(text, lift)
        if argvs is None:
            continue  # unparseable: no children, and the rest still stands
        for argv in argvs:
            for nested in nested_shell_commands(argv):
                if nested in seen:
                    continue
                seen.add(nested)
                found.append(nested)
                frontier.append((nested, depth + 1))
    return found


# A redirection operator as `shell_tokens` leaves it: `>`, `>>`, `>&`, `&>`,
# `>|`, `<`, `<<<`. A process substitution (`<(`) is not one.
_REDIRECTION = re.compile(r"\A(?=.*[<>])[<>&|]+\Z")


def without_redirections(argv):
    """ARGV without its redirections: operator, target and descriptor number.

    `git push origin main > log 2>&1` tokenizes with `>`, `log`, `2`, `>&` and
    `1` as words of the push, and none of them is an argument git receives.

    A bare `<<` has no target left to drop, because `_heredoc_free` blanked the
    delimiter word along with the body. Quoting is gone by now, so a quoted
    `">"` argument is read as an operator, and in `push origin 2 > log` the
    `2` is read as a descriptor.
    """
    out, i = [], 0
    while i < len(argv):
        following = argv[i + 1] if i + 1 < len(argv) else ""
        if argv[i].isdigit() and _REDIRECTION.match(following):
            i += 1
        elif argv[i] == "<<":
            i += 1
        elif _REDIRECTION.match(argv[i]):
            i += 2
        else:
            out.append(argv[i])
            i += 1
    return out


# Shell options whose value is the next word, so it is not a script operand.
_SHELL_VALUE_OPT = re.compile(r"[-+][A-Za-z]*[oO]|--rcfile|--init-file")
_STDIN_OPERANDS = {"-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"}
_DASH_S_FLAG = re.compile(r"\A-[A-Za-z]*s[A-Za-z]*\Z")


def _after_shell_options(argv):
    """(mode, words) for a shell in ARGV: what says where it reads commands from.

    The mode is `c` or `s` for that flag, with the words after it. Otherwise it
    is empty, and the words start at the script operand, or there are none.
    Returns None when ARGV runs no shell.
    """
    argv = without_redirections(argv)
    index = command_program(argv)
    if index >= len(argv) or not SHELL_PROGRAM.match(argv[index]):
        return None
    rest = argv[index + 1:]
    while rest and rest[0].startswith(("-", "+")) and rest[0] not in _STDIN_OPERANDS:
        if rest[0] == "--":
            return "", rest[1:]
        if DASH_C_FLAG.match(rest[0]):
            return "c", rest[1:]
        if _DASH_S_FLAG.match(rest[0]):
            return "s", rest[1:]
        rest = rest[2 if _SHELL_VALUE_OPT.fullmatch(rest[0]) else 1:]
    return "", rest


def _runs_stdin_as_script(argv):
    """True when ARGV is a shell that reads its commands from stdin.

    `bash`, `bash -s`, `bash -x` and `bash /dev/stdin` do. `bash script.sh`
    and `bash -c "..."` run something else and leave stdin as data.
    """
    mode, rest = _after_shell_options(argv) or ("c", [])
    return mode == "s" or not mode and (not rest or rest[0] in _STDIN_OPERANDS)


def _pipelines(command, lift=False):
    """The pipelines of COMMAND, each a list of argv; `[]` on a parse error.

    `lift` is `shell_tokens`'s. A substitution copied out of a later stage
    splits its pipeline in two, so a caller that needs both reads both.
    """
    pipelines, stages, cur = [], [], []
    for tok in shell_tokens(command, lift) or []:
        if not is_operator_token(tok):
            cur.append(tok)
            continue
        if cur:
            stages.append(cur)
            cur = []
        # A newline after `|` arrives as `|;` and continues the pipeline.
        if tok.rstrip(";") not in ("|", "|&") and stages:
            pipelines.append(stages)
            stages = []
    if cur:
        stages.append(cur)
    if stages:
        pipelines.append(stages)
    return pipelines


def _heredocs_by_line(command):
    """`(opening line, [body, ...])` for each line that opens a heredoc."""
    for openers, line_end, spans, _ in _heredocs(command):
        if spans:
            line_start = command.rfind("\n", 0, openers[0].start()) + 1
            yield command[line_start:line_end], [command[start:end] for start, end in spans]


_ECHO_FLAG = re.compile(r"-[neE]+")
_PRINTF_CONVERSION = re.compile(r"%[^A-Za-z%]*[A-Za-z]")


def _printed_text(argv):
    """What `echo` or `printf` in ARGV writes, roughly; `None` for others."""
    argv = without_redirections(argv)
    index = command_program(argv)
    if index >= len(argv):
        return None
    program, words = os.path.basename(argv[index]), argv[index + 1:]
    if program == "echo":
        while words and _ECHO_FLAG.fullmatch(words[0]):
            words = words[1:]
        text = " ".join(words)
    elif program == "printf":
        text = _printf_text(words[1:] if words[:1] == ["--"] else words)
    else:
        return None
    return text.replace("\\n", "\n")


def _printf_text(words):
    """WORDS as `printf` writes them: the format, reused until they run out."""
    if not words:
        return ""
    form, args = words[0], words[1:]
    if not args or not _PRINTF_CONVERSION.search(form):
        return form
    text = ""
    while args:
        text += _PRINTF_CONVERSION.sub(
            lambda _: args.pop(0) if args else "", form)
    return text


def stdin_shell_scripts(command, lift=False):
    """`(script, shell argv)` for each script COMMAND feeds a shell on stdin.

    `shell_c_expansions` reads a shell's `-c` operand. The same command also
    runs from a heredoc (`bash <<EOF`), a here-string (`bash <<< "..."`), and
    a pipe from a heredoc, a here-string, `echo` or `printf`, which
    `shell_tokens` blanks or leaves as one word (ai-config#1890).

    Text that reaches no shell in its own pipeline is data and is not
    returned, so `cat <<EOF` and `gh issue create --body-file - <<EOF` yield
    nothing. As with `shell_c_expansions`, analyse each script separately and
    draw only conclusions the text alone decides.

    Not seen, and accepted as such: a script written to a file first
    (`cat > f <<EOF` then `bash f`), `source /dev/stdin`, `ssh host bash`, a
    group (`{ echo ...; } | sh`), a process substitution, and a heredoc whose
    command starts on an earlier line. The guards built on this stop
    accidents, not evasion.
    """
    found = []

    def shell_in(stages):
        return next((argv for argv in stages if _runs_stdin_as_script(argv)),
                    None)

    for line, bodies in _heredocs_by_line(command):
        remaining = iter(bodies)
        for stages in _pipelines(line):
            shell = shell_in(stages)
            for word in (word for argv in stages for word in argv):
                body = next(remaining, None) if word == "<<" else None
                if shell and body is not None:
                    found.append((body, shell))

    plain = _pipelines(command)
    lifted = [stages for stages in _pipelines(command, lift=True) if stages not in plain] if lift else []
    for stages in plain + lifted:
        shell = shell_in(stages)
        if shell is None:
            continue
        for index, argv in enumerate(stages):
            found += [(argv[at + 1], shell) for at, word in enumerate(argv[:-1])
                      if word == "<<<"]
            printed = _printed_text(argv)
            if printed and index < stages.index(shell):
                found.append((printed, shell))
    return found


def _command_string(argv):
    """The word after a shell's own `-c` in ARGV, as a list; `[]` when it has none.

    In `bash script.sh -c x`, the `-c` is the script's, and nothing runs `x`.
    """
    mode, rest = _after_shell_options(argv) or ("", [])
    return rest[:1] if mode == "c" else []


def commands_run(command, levels=4):
    """`whole_commands` of `command` and of each shell in it, `levels` shells deep.

    A shell's text is its `-c` operand or what it reads on stdin.
    A text that cannot be parsed adds nothing.

    For a hook that CREDITS a command with having run, so it reads only the
    word right after `-c`. A guard that refuses a command uses
    `nested_shell_commands`, which reads every word that might be one.
    """
    found = whole_commands(command) or []
    scripts = [script for words in found for script in _command_string(words)]
    scripts += [script for script, _ in stdin_shell_scripts(command)]
    if levels:
        for script in scripts:
            found += commands_run(script, levels - 1)
    return found


# `/c/...` (Git Bash / MSYS) or `/cygdrive/c/...` (Cygwin): a drive letter as
# the first path segment. Group 1 is the letter, group 2 the remainder.
_RX_POSIX_DRIVE = re.compile(r"\A/(?:cygdrive/)?([A-Za-z])(?=/|\Z)(.*)\Z", re.S)


def native_path(path, is_windows=None):
    """PATH in a form native Windows `git.exe` and `subprocess` can open.

    A hook's command text comes from the Bash tool, which on Windows is Git
    Bash, so a `cd` or `git -C` target is spelled `/c/Users/...`. The hook
    itself runs under native Windows Python and calls native `git.exe`, and
    neither reads that form: measured, `git -C /c/Users/x rev-parse HEAD`
    exits 128 with "cannot change to '/c/Users/x'", and
    `subprocess.run(..., cwd="/c/Users/x")` raises `NotADirectoryError`
    (WinError 267). A push guard that resolves a push in that directory then
    either refuses a reviewed push or fails open, depending on the guard.

    Only the drive-letter forms are rewritten (`/c/x` and `/cygdrive/c/x`
    become `C:/x`). Every single-letter first segment counts, `/a/b`
    included: Git Bash mounts each drive at `/<letter>` (`mount` lists
    `C: on /c`, `D: on /d`), so in the shell that wrote the command `/a/b`
    already means `A:/b`, not a directory named `a`.

    Other absolute MSYS paths (`/tmp`, `/usr`) resolve through the MSYS
    mount table, which this cannot read, so they are returned unchanged --
    and that is NOT harmless: on Python 3.13 a caller's `os.path.isabs` still
    calls them relative and joins them onto the current directory, a wrong
    reading this helper does not fix (ai-config#3874). Off Windows the path is
    always returned unchanged, since `/c/...` is then an ordinary directory.
    `None` passes through.
    """
    if path is None:
        return None
    if is_windows is None:
        is_windows = os.name == "nt"
    if not is_windows:
        return path
    match = _RX_POSIX_DRIVE.match(path)
    if not match:
        return path
    return f"{match.group(1).upper()}:{match.group(2) or '/'}"

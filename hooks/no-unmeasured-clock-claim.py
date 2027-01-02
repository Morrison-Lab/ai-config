#!/usr/bin/env python3
"""Stop-hook guard: catch stating a local clock time nobody measured.

`shared/workflow/timestamp-local-recaps.md`, which `AGENTS.md`'s "Timestamp
recaps in local time" links, already requires running the clock fresh for
every recap, and says why: "Each reading expires immediately:
run the command fresh for every recap rather than extrapolating elapsed time
from a prior reading."

The rule is consulted at read time and broken at composition time, which is why
re-reading it does not reach the moment it breaks. A recap's timestamp is
written last, in a message otherwise full of measured facts, and the session
usually *did* measure the clock once -- at session start, from the
`UserPromptSubmit` hook. That single honest reading is precisely what licenses
the invented one: the memory of having consulted a clock obscures that the
measurement expired, so an extrapolated time feels remembered rather than
guessed. `CLAUDE.md` names that mechanism outright.

The condition is exactly decidable from the transcript, which is what makes
this a hook rather than another sentence in the rule:

    message states a Pacific clock time  AND  no clock read since the current
    turn began

What counts as a clock read is deliberately broad -- any `date` invocation, the
PowerShell fallback the rule prescribes for Git Bash, or the `UserPromptSubmit`
hook line that carries "Current time -- local:". The last one matters: when the
harness has just injected a real reading, quoting it is correct and must not
trip this.

Deliberately narrow on the claim side. It fires only on a time carrying an
explicit Pacific marker (`PDT`/`PST`/`PT`), because that is the form a recap
uses to assert "now". An ISO/UTC timestamp read out of an API response, a
duration, and a time inside a quoted log line are all left alone -- those are
reported data rather than a claim about the present.

Warns rather than blocks. A wrong timestamp misleads a later reader but breaks
nothing, and a guard that blocks a whole recap over one field would be switched
off, taking the real cases with it (see `algorithmatize-checks`'s "Limits").

The carve-out for the injected reading is value-aware, and has to be. Tracking
only *whether* a reading happened discharges the guard for any claimed time in
that turn, however far from what was actually measured -- which is the failure
this guard exists to catch, arriving through the guard itself (ai-config#1848:
an injected `14:48:23 PDT` and a recap stating `15:22 PDT`, silent). So when the
reading is one whose value is readable, the claim is compared against it: a time
running AHEAD of the last measurement cannot have been observed, and one far
behind it has expired. Quoting the reading, which the rule prescribes, stays
correct and stays silent.

A `date` invocation that PRINTS one Pacific time is compared the same way, from
its own output (ai-config#3675): a stamp worked out from a reading taken half an
hour earlier in the same turn runs ahead of it. When the output holds no such
time, or several, or the command asked for another moment (`date -d`), no value
exists to compare against and the invocation discharges by position. A reading
from an earlier turn never discharges a claim; the warning quotes it, since
that is usually what the invented time was worked out from.

A `date` whose output is only ever CAPTURED does not discharge, and that
distinction is the whole of ai-config#2991. A command of the shape
`t=$(TZ=... date ...); cat >> notebook.md <<EOF ... EOF` reads the clock and
puts the value in a file, so the value never reaches the transcript and the
session never sees it -- which is exactly how four recaps came to be stamped
from a sense of elapsed work while a real `date` sat in each of those turns.
A reading you cannot quote is not a reading. So a capture-only invocation is
held pending its own `tool_result`: a result carrying a clock-shaped time
discharges it, a result whose content cannot be parsed discharges it too (fail
open on shape), and a readable result with no time in it leaves the claim
unmeasured. A result that never appears at all leaves it unmeasured as well,
which is not a fail-open case but the definition -- output absent from the
transcript is output the session could not have quoted. Correlating by
`tool_use_id` keeps this narrow: only the output of a command already
identified as a clock read is consulted, so an ordinary `Read` of a file full
of timestamps still supplies nothing.

The second check is for a relative age ("46 minutes ago"). An age is a
difference of two times, so a clock read alone does not support it: the time of
the event has to be read in the same turn too. The age is unmeasured when
the turn read neither the age itself nor a timestamp besides the clock's own
(ai-config#3455, from an age reported as "~3 hours" that was 46 minutes,
computed from a timestamp that an earlier turn had read).

People can word an age in endless ways, so this check reads only the plain
forms in `RX_AGE` and does not try for the rest. Known misses, accepted because
it only warns: other wordings ("46m ago", "two weeks ago"), a clock read that
prints the time twice, and a file that happens to contain the same age.

Fails OPEN on any parse trouble, and fires at most once per distinct message,
so it cannot wedge a session.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

_AGENT_NOTICE_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _AGENT_NOTICE_LIB not in sys.path:
    sys.path.insert(0, _AGENT_NOTICE_LIB)
from agent_notice import stop_notice  # noqa: E402 -- reaches the agent (ai-config#4796)
try:
    from tool_names import posted_text  # ai-config#5075
except ImportError as _exc:  # broken install: a thread's posts are not read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)

    def posted_text(_block):
        return None
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript_meta import (
        is_hook_feedback, is_reminder_only, is_skill_load_meta)
except Exception as _exc:  # broken install: degrade, do not fail open silently
    print(f"no-unmeasured-clock-claim: cannot load "
          f"scripts/lib/transcript_meta.py ({_exc}); a mid-turn skill load "
          f"will wrongly expire a fresh clock reading",
          file=sys.stderr)

    def is_skill_load_meta(entry):  # noqa: D103 -- fail-open fallback
        return False

    is_hook_feedback = is_reminder_only = is_skill_load_meta

# A claim about the present, in the form the recap convention prescribes.
# The Pacific marker is required: it is what distinguishes "it is now 18:52 PT"
# from an ISO timestamp quoted out of an API response.
RX_CLAIM = re.compile(
    r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?\s*(?:AM|PM)?\s*"
    r"(?:PDT|PST|\bPT\b)",
    re.I,
)

# Context directly preceding a timestamp indicating a historical action or artifact conversion
# (e.g. "merged at 14:51 PT", "committed at 18:19 PDT"), rather than a present-time recap claim (#2661).
# Must have an explicit preposition ("at", "on", "in", "since", "from", etc.) and not cross sentence boundaries.
RX_PAST_CONTEXT = re.compile(
    r"\b(?:merged|closed|created|committed|pushed|failed|passed|started|finished|ran|dated|recorded|received|sent|authored|opened|landed|tagged)\s+(?:at|on|in|since|from|before|until|between)\s+[^.!?;\n]{0,35}$",
    re.I,
)

# UTC-to-local conversions in historical summaries or merge reports (e.g. "... 21:51 UTC (14:51 PT)").
RX_UTC_CONVERT = re.compile(
    r"\bUTC\s*(?:[/]\s*|\(\s*|\s+at\s+)[^.!?;\n]{0,25}$",
    re.I,
)

# Any fresh reading of the wall clock. Covers the bash form the rule
# prescribes, a bare `date`, and the PowerShell fallback for Git Bash.
# The lookbehind excludes a word character and a hyphen, so `apt-get update`
# and git's `--date=format-local` are not read as clock reads, while a bare
# `date` -- which reaches this scan JSON-quoted, as `"date"` -- still is.
# The lookahead does the same on the right, so `npm install date-fns` is not a
# clock read either (ai-config#1967).
RX_CLOCK_READ = re.compile(
    r"(?<![\w-])date(?![\w-])"
    r"|\bTZ=[A-Za-z_]+/[A-Za-z_]+\s+date\b"
    r"|ConvertTimeBySystemTimeZoneId"
    r"|\[DateTime\]::UtcNow",
    re.I,
)

# `date` asked for another moment than now, whose output is not a reading.
RX_OTHER_MOMENT = re.compile(r"\bdate\b[^;&|\n]*?\s(?:-[a-zA-Z]*[drvj]|--date|--reference)\b")

# A clock-shaped time anywhere in a `date` command's own output. Deliberately
# looser than RX_CLAIM: `date` prints in many formats, and the only question
# here is whether SOMETHING the session could have quoted reached the
# transcript. It is applied to the result of a command already identified as a
# clock read, never to arbitrary tool output.
RX_VISIBLE_TIME = re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b")

# The HEAD of a `VAR=$(...)` / ``VAR=`...` `` -- the shape that hides a reading
# in a variable. Only the head is matched here: where the substitution ENDS is
# decided by walking it (`_capture_assigns` below), because a character class
# that excludes parentheses stops at the first one a format string contains,
# and `date "+%H:%M (%Z)"` contains two. The assignment then goes unrecognized,
# its text stays in the segment, and the read reads as printed -- discharging
# the guard on exactly the capture-only shape it exists to catch. The head
# must open a shell word: at the start of the segment, or after whitespace, a
# separator, or an opening parenthesis. Without that bound, `NAME=$(` inside a
# quoted argument (`echo "stamp=$(date +%H:%M)"`) reads as an assignment, the
# read is blanked out of a segment that in fact prints it, and the guard is
# left to the tool-result fallback to discharge.
RX_CAPTURE_HEAD = re.compile(r"(?<![^\s;&|(])([A-Za-z_]\w*)=(\$\(|`)")

# A heredoc operator and its delimiter word, quoted or not.
RX_HEREDOC = re.compile(r"""<<-?\s*(['"]?)(\w+)\1""")

# Stdout sent to a file, rather than to the transcript. Excludes a named
# descriptor other than stdout (`2>` through `9>`) and a descriptor duplication
# (`>&2`, caught by the lookahead on what FOLLOWS the operator). Descriptor 1
# is stdout, so `1>` and `1>>` redirect exactly as a bare `>` and `>>` do and
# must not be excluded. Nor may a preceding `&` be: `&>` and `&>>` send stdout
# AND stderr to the file, so a `&` in the lookbehind would read the combined
# redirect as a print and discharge the guard on exactly the #2991 shape.
RX_STDOUT_REDIRECT = re.compile(r"(?<![2-9<>])>>?\s*(?![&>])\S")

# Where one command in a compound command ends and the next begins.
RX_SEGMENT_SPLIT = re.compile(r";|&&|\|\|")

# `echo`/`printf` of a captured variable, which puts the value back on stdout.
# The span between the command and the variable may not cross a REAL `|` or
# `&` (a pipe hands the echo to another command, and `echo foo | grep $t` does
# not print the variable), but the same characters inside a quoted argument
# (`echo "a|b $t"`) are text, so the search runs over `_mask_quoted_operators`
# rather than the raw segment. A `;` cannot be a boundary here at all, since
# `_split_command` already split on it, so any `;` left is quoted.
RX_PRINTED_VAR = r"\b(?:echo|printf|print)\b[^;&|\n]*\$\{?%s\b"

# A command that puts its arguments, or its standard input, back on stdout, so
# a clock read substituted into one of them reaches the transcript. Any other
# head (`gh pr comment --body "$(date ...)"`, `curl -d`, `git commit -m`)
# consumes the value without printing it, and the read is then settled by
# the command's own tool result rather than by position.
REPRINTING_HEADS = frozenset({"echo", "printf", "print", "cat", "tee"})
RX_ENV_ASSIGN_HEAD = re.compile(r"[A-Za-z_]\w*=")

# The harness's own injected reading. Quoting this is correct, so it counts as
# a measurement -- otherwise the guard would fire on the one case the rule
# explicitly tells you to trust. Supports both Claude Code's "Current time -- local:"
# (via inject-local-time.sh) and Antigravity/Gemini CLI's "<ADDITIONAL_METADATA>\nThe current local time is:".
RX_HOOK_CLOCK = re.compile(
    r"Current time\s*--\s*local:|The current local time is:",
    re.I,
)

# The value that line carries. The example is deliberately written with
# placeholders rather than a real timestamp: a literal one would match the
# regex directly below it, so reading, grepping, or diffing THIS FILE during
# ordinary work would inject a fabricated reading into the transcript the
# guard scans. `shared/writing/examples-are-scanned.md` names exactly that.
# Shape: "Current time -- local: <YYYY-MM-DD> <HH:MM:SS> <PDT|PST>" or ISO string.
RX_HOOK_CLOCK_VALUE = re.compile(
    r"(?:Current time\s*--\s*local:\s*\d{4}-\d{2}-\d{2}\s+|"
    r"The current local time is:\s*\d{4}-\d{2}-\d{2}[T\s])"
    r"([01]?\d|2[0-3]):([0-5]\d)",
    re.I,
)

# How far a stated time may sit from the last measured one and still read as
# quoting it. Raised from 2 to 5 minutes (#2661) to accommodate multi-step turns
# where commands/subagents run for several minutes before the final recap is emitted.
TOLERANCE_MIN = 5

# Only a claim running AHEAD of the last measurement is fired on, and the
# asymmetry is deliberate rather than an oversight.
#
# Ahead is decidable: the turn cannot have run forward of the clock, so a time
# later than the last reading was not observed. Behind is not. A past time read
# off an artifact -- a merge timestamp, a committer date, a job's `startedAt` --
# is exactly what this guard's own warning text tells you to do, and it is
# indistinguishable by value from a stale recap. Firing on it would flag the
# prescribed behavior, and a guard that flags what the rule requires gets
# switched off, taking the real cases with it.
RX_FUTURE_REFERENCE = re.compile(
    r"\b(?:check(?:ing)?\s+back|check\s*-?\s*in|schedul\w*|wake\s*up|"
    r"wakeup|fires?\s+at|due\s+at|runs?\s+at|will\s+run|next\s+run|"
    r"re-?arm\w*|poll\w*\s+again)\b",
    re.I,
)


# A relative age, such as "46 minutes ago" or "an hour old".
RX_AGE = re.compile(
    r"\b(?P<amount>\d+(?:\.\d+)?|an?|one|two|three|a few|several)\s+"
    r"(?P<unit>minute|min|hour|hr|day)s?\s+(?P<form>ago|old)\b",
    re.I,
)

AGE_NUMBERS = {"a": "1", "an": "1", "one": "1", "two": "2", "three": "3"}

# How a script may print each unit after a number.
AGE_UNITS = {"minute": "m|mins?|minutes?", "hour": "h|hrs?|hours?", "day": "d|days?"}

# "Close it once it is 14 days old" states a limit, not an age.
RX_AGE_LIMIT = re.compile(
    r"\b(?:after|at least|at most|before|if|once|over|than|under|unless|until|when)\b[^.!?;\n]{0,40}$",
    re.I,
)

# Text that is quoted rather than claimed: fenced code, a code span, a
# blockquote line, or words in double quotes.
RX_QUOTED = re.compile(
    r"```.*?(?:```|\Z)|`[^`\n]*`|^[ \t]*>[^\n]*|\"[^\"\n]*\"", re.S | re.M)

# A date with a time of day: ISO 8601, `git log`, `ls -l`, or epoch seconds
# from 2020 to 2033, so that most other ten-digit numbers do not count.
RX_STAMP = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}"
    r"|\b[A-Z][a-z]{2} +\d{1,2} +\d{2}:\d{2}"
    r"|\b1[6-9]\d{8}\b"
)
# An age in days needs only the date.
RX_DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}(?!\d)|" + RX_STAMP.pattern)


def _lands_mid_turn(record):
    """True for hook feedback or a bare reminder, which opens no turn.

    A background task's notice does open one, since the agent may have been
    idle for hours before it (ai-config#5421).
    """
    if "[SYSTEM NOTIFICATION" in str(record.get("message")):
        return False
    return is_hook_feedback(record) or is_reminder_only(record)


def _is_typed(record):
    """True when a user record is a prompt rather than text the harness wrote.

    This guard's own warning is harness text, and it quotes the age it warns about.
    """
    return not (is_hook_feedback(record) or is_reminder_only(record))


def _turn_sources(path, turn_start):
    """Return (outputs, prompts) of the current turn.

    `outputs` lists (text, came_from_a_clock_read) for each tool result.
    """
    outputs, prompts, clock_ids = [], [], set()
    agy = _AgyPairing()
    for i, record in _iter_records(path):
        if is_skill_load_meta(record):
            continue
        # Earlier turns are read only for their calls: a background task that
        # started there can report its result in this one.
        in_turn = i >= turn_start
        role = record.get("type")
        content = (record.get("message") or {}).get("content")
        if content is None:
            content = record.get("content")
        if role in ("PLANNER_RESPONSE", "GENERIC", "TOOL_RESPONSE"):
            content = agy.blocks(i, record)
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        for block in content if isinstance(content, list) else ():
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "tool_use" and RX_CLOCK_READ.search(json.dumps(block.get("input") or {})):
                clock_ids.add(block.get("id"))
            elif kind == "tool_result" and in_turn:
                outputs.append((_result_text(block) or "",
                                block.get("tool_use_id") in clock_ids))
            elif (kind == "text" and in_turn and role in ("user", "USER_INPUT")
                  and _is_typed(record)):
                prompts.append(block.get("text") or "")
    return outputs, prompts


def _age_key(age):
    """Return (amount, unit) of an RX_AGE match, with "an hour" equal to "1 hour"."""
    amount, unit = age.group("amount").lower(), age.group("unit").lower()
    return AGE_NUMBERS.get(amount, amount), {"min": "minute", "hr": "hour"}.get(unit, unit)


def _age_was_read(claim, outputs, prompts):
    """Whether the turn read something that supports the age in `claim`."""
    amount, unit = _age_key(claim)
    texts = prompts + [text for text, _ in outputs]
    if any(_age_key(age) == (amount, unit) for text in texts for age in RX_AGE.finditer(text)):
        return True
    # A script may print the bare amount: "age: 46m". Only digits count in the
    # output, since "a day" and "an hour" are ordinary words there.
    if amount[0].isdigit():
        bare = re.compile(rf"(?<![\d.]){re.escape(amount)}\s*(?:{AGE_UNITS[unit]})\b", re.I)
        if any(bare.search(text) for text in texts):
            return True
    stamp = RX_DAY if unit == "day" else RX_STAMP
    # One stamp from `date` is the present, which is only half of an age.
    return any(len(stamp.findall(text)) > from_clock for text, from_clock in outputs)


def age_finding(path, turn_start, text):
    """Describe the first relative age in `text` that this turn did not read."""
    prose = RX_QUOTED.sub(lambda m: " " * len(m.group(0)), text)
    claims = [m for m in RX_AGE.finditer(prose)
              if m.group("form").lower() == "ago"
              or not RX_AGE_LIMIT.search(prose[:m.start()])]
    if not claims:
        return ""
    outputs, prompts = _turn_sources(path, turn_start)
    for claim in claims:
        if not _age_was_read(claim, outputs, prompts):
            return (f"Age reminder: Your message says \"{claim.group(0)}\", and no tool "
                    "output in this turn holds the time of the event it is about. "
                    "Read the event's own time and the clock now, and subtract, or "
                    "state the time instead of the age.")
    return ""


def _claim_minutes(claim):
    """Minutes-of-day for a matched claim, or None if it does not parse."""
    m = re.match(
        r"\s*([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?\s*(AM|PM)?",
        claim, re.I)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2))
    meridiem = (m.group(3) or "").upper()
    if meridiem == "PM" and hour != 12:
        hour += 12
    elif meridiem == "AM" and hour == 12:
        hour = 0
    return hour * 60 + minute


def _hhmm(minutes):
    """Minutes-of-day as a clock time."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _printed_minutes(output):
    """The one Pacific time in a clock read's output, or None.

    Two different times mean the output holds more than the clock (a log line,
    an event's own time), and nothing says which one is the present.
    """
    times = {_claim_minutes(m.group(0)) for m in RX_CLAIM.finditer(output or "")}
    return times.pop() if len(times) == 1 else None


def _skew(claimed, measured):
    """Signed minutes from measured to claimed, shortest way around the clock.

    Positive means the claim runs ahead of the measurement.
    """
    diff = (claimed - measured) % 1440
    return diff - 1440 if diff > 720 else diff


def _mask_nested(line):
    """`line` with every character inside a quoted, substituted, or grouped
    span replaced by a space, so an operator there is not a boundary."""
    out = []
    stack = []
    escaped = False
    for ch in line:
        top = stack[-1] if stack else None
        inside = bool(stack)
        if escaped:
            escaped = False
        elif top == "'":
            if ch == "'":
                stack.pop()
        elif ch == "\\":
            escaped = True
        elif top in ('"', "`"):
            if ch == top:
                stack.pop()
        elif ch in ("'", '"', "`", "(", "{"):
            stack.append(ch)
        elif top == "(" and ch == ")":
            stack.pop()
        elif top == "{" and ch == "}":
            stack.pop()
        out.append(" " if inside else ch)
    return "".join(out)


def _split_command(command):
    """`[(segment, heredoc bodies fed by that segment), ...]`.

    A heredoc body is lifted out of the command text and attached to the
    segment whose redirection decides where its expansions go, so a `date`
    inside one is not read as a command of its own.
    """
    lines = command.split("\n")
    kept = []
    bodies_at = {}
    i = 0
    while i < len(lines):
        idx = len(kept)
        kept.append(lines[i])
        for m in RX_HEREDOC.finditer(lines[i]):
            i += 1
            body = []
            while i < len(lines) and lines[i].strip() != m.group(2):
                body.append(lines[i])
                i += 1
            bodies_at.setdefault(idx, []).append("\n".join(body))
        i += 1
    out = []
    for idx, line in enumerate(kept):
        masked = _mask_nested(line)
        parts = []
        prev = 0
        for m in RX_SEGMENT_SPLIT.finditer(masked):
            parts.append(line[prev:m.start()])
            prev = m.end()
        parts.append(line[prev:])
        for k, part in enumerate(parts):
            last = k == len(parts) - 1
            out.append((part, bodies_at.get(idx, []) if last else []))
    return out


def _head_word(segment):
    """The first word of `segment` after any leading `NAME=value` env
    assignments, or "" when nothing follows them.

    The value is walked rather than matched with `\\S*`, because a quoted
    value may carry a space (`LC_ALL="en US" echo ...`) and the word after
    it is still the head. An unquoted substitution in the value
    (`FOO=$(bar baz) echo ...`) is skipped whole, by the same walkers the
    capture scan uses, so its inner space does not end the value early.
    """
    i = 0
    n = len(segment)
    while True:
        while i < n and segment[i].isspace():
            i += 1
        m = RX_ENV_ASSIGN_HEAD.match(segment, i)
        if not m:
            break
        i = m.end()
        quote = None
        while i < n and (quote or not segment[i].isspace()):
            ch = segment[i]
            if quote != "'" and segment.startswith("$(", i):
                stop = _substitution_end(segment, i + 2)
                i = n if stop is None else stop
                continue
            if quote != "'" and ch == "`":
                stop = _backtick_end(segment, i + 1)
                i = n if stop is None else stop
                continue
            if quote is None and ch in ("'", '"'):
                quote = ch
            elif quote and ch == quote:
                quote = None
            elif ch == "\\" and quote != "'":
                i += 1
            i += 1
    j = i
    while j < n and not segment[j].isspace():
        j += 1
    return segment[i:j]


def _mask_substitutions(text):
    """`text` with everything inside a `$(...)` or backtick substitution
    replaced by spaces, quotes left in place.

    A substitution expands inside double quotes too, so only a single-quoted
    span shields one. Where each substitution ends is decided by
    `_substitution_end` and `_backtick_end`, so a quote or parenthesis inside
    it is read the way the capture walk reads it. An unterminated one masks
    to the end of the text.
    """
    out = []
    quote = None
    escaped = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if escaped:
            escaped = False
        elif quote == "'":
            if ch == "'":
                quote = None
        elif ch == "\\":
            escaped = True
        elif quote == '"' and ch == '"':
            quote = None
        elif quote is None and ch in ("'", '"'):
            quote = ch
        elif text.startswith("$(", i):
            stop = _substitution_end(text, i + 2)
            stop = n if stop is None else stop
            out.append(" " * (stop - i))
            i = stop
            continue
        elif ch == "`":
            stop = _backtick_end(text, i + 1)
            stop = n if stop is None else stop
            out.append(" " * (stop - i))
            i = stop
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _mask_quoted(text, chars):
    """`text` with each character in `chars` that sits inside a single- or
    double-quoted span replaced by a space, everything else left in place.

    Only the quotes are spans here: a redirect inside a brace group or a
    substitution (`{ date > f; }`) is a real redirect, so `_mask_nested`'s
    wider masking would hide exactly what this is used to find.
    """
    out = []
    quote = None
    escaped = False
    for ch in text:
        if escaped:
            escaped = False
        elif quote == "'":
            if ch == "'":
                quote = None
        elif ch == "\\":
            escaped = True
        elif quote == '"':
            if ch == '"':
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        out.append(" " if quote and ch in chars else ch)
    return "".join(out)


def _mask_quoted_operators(text):
    """`text` with each `;`, `&`, or `|` inside a quoted, substituted, or
    grouped span replaced by a space, everything else left in place.

    `_mask_nested` blanks whole spans, which would hide the variable this is
    used to find; this keeps the variable and blanks only the operator
    characters that could otherwise be read as a command boundary.
    """
    masked = _mask_nested(text)
    return "".join(
        " " if m == " " and o in ";&|" else o for o, m in zip(text, masked))


def _substitution_end(text, pos):
    """Index just past the `)` closing a `$(` whose body starts at `pos`.

    Depth is counted rather than matched, and quoting and backslash escapes are
    honoured the way `_mask_nested` honours them, so a parenthesis inside a
    quoted format string neither opens nor closes the substitution. None when
    the substitution is unterminated.
    """
    depth = 1
    stack = []
    escaped = False
    for i in range(pos, len(text)):
        ch = text[i]
        top = stack[-1] if stack else None
        if escaped:
            escaped = False
        elif top == "'":
            if ch == "'":
                stack.pop()
        elif ch == "\\":
            escaped = True
        elif top == '"':
            if ch == '"':
                stack.pop()
        elif ch in ("'", '"'):
            stack.append(ch)
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1
    return None


def _backtick_end(text, pos):
    """Index just past the backtick closing a span whose body starts at `pos`.

    A backslash escapes the next character, so an escaped backtick does not
    close the span. None when the span is unterminated.
    """
    escaped = False
    for i in range(pos, len(text)):
        ch = text[i]
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "`":
            return i + 1
    return None


def _capture_assigns(segment):
    """`[(name, body, start, end), ...]` for each capture assignment.

    `start`/`end` bound the whole `NAME=$(...)` or ``NAME=`...` ``, so the
    caller can blank it out of the segment; `body` is what the substitution
    runs. An unterminated substitution is skipped, and a head found INSIDE a
    span already claimed is skipped too, so a nested assignment is not reported
    a second time.
    """
    out = []
    consumed = 0
    for m in RX_CAPTURE_HEAD.finditer(segment):
        if m.start() < consumed:
            continue
        if m.group(2) == "$(":
            end = _substitution_end(segment, m.end())
        else:
            end = _backtick_end(segment, m.end())
        if end is None:
            continue
        out.append((m.group(1), segment[m.end():end - 1], m.start(), end))
        consumed = end
    return out


def _blank(segment, spans):
    """`segment` with each `(_, _, start, end)` span replaced by a space."""
    out = []
    prev = 0
    for _name, _body, start, end in spans:
        out.append(segment[prev:start])
        out.append(" ")
        prev = end
    out.append(segment[prev:])
    return "".join(out)


def _capture_only(command):
    """True when `command` reads the clock and no read's value reaches stdout.

    A value reaches stdout when a segment carrying the read, or an
    `echo`/`printf` of the variable holding it, is not redirected to a file.
    """
    segments = _split_command(command)
    assigns = [_capture_assigns(segment) for segment, _ in segments]
    captured = set()
    for spans in assigns:
        for name, body, _start, _end in spans:
            if RX_CLOCK_READ.search(body):
                captured.add(name)
    saw_read = bool(captured)
    for (segment, bodies), spans in zip(segments, assigns):
        # A `>` inside a quoted format string (`date "+%H:%M -> Checkpoint"`)
        # is text, not a redirect, so the search runs over the segment with
        # quoted `<` and `>` blanked.
        prints = not RX_STDOUT_REDIRECT.search(_mask_quoted(segment, "<>"))
        rest = _blank(segment, spans)
        # A read at the top level of the segment prints on its own. One inside
        # an inline substitution, or in a heredoc body, prints only when the
        # command consuming it reprints its input (`echo "$(date ...)"`,
        # `cat <<EOF`); `gh pr comment --body "$(date ...)"` swallows it, and
        # that read is settled by the tool result instead.
        direct = bool(RX_CLOCK_READ.search(_mask_substitutions(rest)))
        inline = not direct and bool(RX_CLOCK_READ.search(rest))
        in_body = any(RX_CLOCK_READ.search(body) for body in bodies)
        if direct or inline or in_body:
            saw_read = True
            if prints and (direct or _head_word(segment) in REPRINTING_HEADS):
                return False
        if not prints:
            continue
        unquoted = _mask_quoted_operators(rest)
        for var in captured:
            if re.search(RX_PRINTED_VAR % re.escape(var), unquoted):
                return False
    return saw_read


def _result_text(block):
    """Best-effort text of a `tool_result`, or None when it cannot be read."""
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [p.get("text") for p in content
                 if isinstance(p, dict) and isinstance(p.get("text"), str)]
        return "\n".join(parts)
    return None


RX_AGY_BG_START = re.compile(
    r"Tool is running as a background task with task id:\s*(\S+)")
RX_AGY_BG_DONE = re.compile(
    r'Task id "([^"]+)" (finished|was canceled) with result:\r?\n(.*?)'
    r'(?=\r?\n(?:Task id "|</' + r'SYSTEM_MESSAGE>)|\Z)',
    re.S,
)
AGY_SYS_MSG_SEP = "\n\nThe following is a <" + "SYSTEM_MESSAGE>"


def _resolve_transcript_path(path):
    if path and os.path.basename(path) == "transcript.jsonl":
        full = os.path.join(os.path.dirname(path), "transcript_full.jsonl")
        if os.path.isfile(full):
            return full
    return path


def _agy_unwrap_args(raw_args):
    if isinstance(raw_args, str):
        try:
            raw_args = json.loads(raw_args)
        except Exception:
            return {}
    if not isinstance(raw_args, dict):
        return {}
    out = dict(raw_args)
    for wrapper_key in ("args", "arguments", "input", "parameters", "params"):
        nested = out.get(wrapper_key)
        if isinstance(nested, str):
            try:
                nested = json.loads(nested)
            except Exception:
                nested = None
        if isinstance(nested, dict):
            out.update(nested)
            break
    for k, v in list(out.items()):
        if isinstance(v, str) and len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            try:
                out[k] = json.loads(v)
            except Exception:
                pass
    return out


def _iter_records(path):
    """Yield (index, record) from JSONL `path`, sorted by `step_index` when present."""
    path = _resolve_transcript_path(path)
    raw_recs = list(enumerate(transcript_records(path), 1))
    if any(isinstance(r.get("step_index"), int) for _, r in raw_recs):
        raw_recs.sort(key=lambda it: (it[1]["step_index"] if isinstance(it[1].get("step_index"), int) else it[0], it[0]))
    for idx, (_position, m) in enumerate(raw_recs, 1):
        yield idx, m


class _AgyPairing:
    """Turn Antigravity records into Claude-style blocks, pairing results with calls."""

    def __init__(self):
        self.pending_ids = []
        self.step_to_tid = {}
        self.bg_tasks = {}

    def blocks(self, i, m):
        """Return the tool_use or tool_result blocks of record `m`, at index `i`."""
        if m.get("type") == "PLANNER_RESPONSE":
            return self._calls(i, m)
        return self._results(m)

    def _calls(self, i, m):
        if not isinstance(m.get("tool_calls"), list):
            return []
        blocks = []
        self.pending_ids.clear()
        self.step_to_tid.clear()
        step_idx = m.get("step_index")
        for idx, tc in enumerate(m["tool_calls"]):
            if not isinstance(tc, dict):
                continue
            tid = tc.get("id") or f"agy_tc_{i}_{idx}"
            raw_args = tc.get("args") or tc.get("arguments") or tc.get("input") or {}
            blocks.append({
                "type": "tool_use",
                "id": tid,
                "name": tc.get("name") or "",
                "input": _agy_unwrap_args(raw_args),
            })
            if isinstance(step_idx, int):
                self.step_to_tid[step_idx + 1 + idx] = tid
            else:
                self.pending_ids.append(tid)
        return blocks

    def _results(self, m):
        content = m.get("content")
        content = content if isinstance(content, str) else ""
        primary = content.split(AGY_SYS_MSG_SEP, 1)[0]
        step_idx = m.get("step_index")
        tid = m.get("tool_call_id") or m.get("tool_use_id")
        if not tid:
            if isinstance(step_idx, int):
                tid = self.step_to_tid.pop(step_idx, None)
            elif self.pending_ids:
                tid = self.pending_ids.pop(0)
        blocks = []
        started = RX_AGY_BG_START.search(primary)
        if tid and started:
            self.bg_tasks[started.group(1).strip()] = tid
        else:
            # A result with no known call keeps a `tool_use_id` of None.
            blocks.append({"type": "tool_result", "tool_use_id": tid, "content": primary})
        if 'Task id "' in content:
            for done in RX_AGY_BG_DONE.finditer(content):
                bg_tid = self.bg_tasks.pop(done.group(1), None)
                if bg_tid:
                    blocks.append({
                        "type": "tool_result",
                        "tool_use_id": bg_tid,
                        "content": done.group(3),
                    })
        return blocks


def scan(path):
    """Return (opaque_clock_idx, turn_start_idx, text, measured_minutes).

    `turn_start` is the index of the most recent real user prompt, which is
    where the current turn begins. It is deliberately NOT the previous
    assistant text block: an assistant turn normally emits narration, then
    tool calls, then the recap, so keying on text blocks put the window
    boundary INSIDE the current turn and expired a reading taken at its top
    (ai-config#1917 -- it fired even on a turn that ran `date` itself).

    `opaque_clock_idx` is the latest `date` invocation that printed, which
    discharges by position when its value cannot be read.
    `measured` is `(index, minutes)` for the most recent reading whose value is
    readable, or None: an injected reading, or a `date` whose output holds
    exactly one Pacific time (ai-config#3675). It carries its index because
    a value with no position reopens the very bug this guard was fixed for: a
    session-start reading restated as "now" many turns later would discharge by
    numeric proximity alone.

    The injected marker is honoured ONLY in a user/system turn, which is how
    the harness delivers it. A `tool_result` quoting the same marker is ignored
    entirely -- neither a value nor a position -- because this file and its
    tests both quote it, so an ordinary `Read` of either would otherwise
    discharge the guard or inject a fabricated reading. The one exception is a
    `tool_result` belonging to a capture-only clock read, tracked by
    `tool_use_id` in `pending`: that output is the reading itself, and nothing
    a file happens to contain can reach it. `readable` tracks the same way
    every clock read that asks for the present, to take its value.
    """
    last_clock = -1
    turn_start = -1
    measured = None
    text = ""
    # A project thread replies through `post_message` calls; once one is posted,
    # plain text is narration nobody sees (ai-config#5075).
    posts = False
    pending = {}
    readable = set()
    agy = _AgyPairing()
    for i, m in _iter_records(path):
            role = m.get("type")

            if role in ("USER_INPUT", "EPHEMERAL_MESSAGE"):
                if role == "USER_INPUT":
                    turn_start = i
                content = m.get("content")
                if isinstance(content, str) and RX_HOOK_CLOCK.search(content):
                    got = RX_HOOK_CLOCK_VALUE.search(content)
                    if got:
                        measured = (i, int(got.group(1)) * 60 + int(got.group(2)))
                    else:
                        last_clock = i
                continue

            if role == "PLANNER_RESPONSE":
                content = m.get("content")
                if isinstance(content, str) and content.strip():
                    text = content
                blocks = agy.blocks(i, m)
                if not blocks:
                    continue
            elif role in ("GENERIC", "TOOL_RESPONSE"):
                blocks = agy.blocks(i, m)
                if not blocks:
                    continue
            else:
                blocks = None

            # A loaded skill body arrives as a `type: "user"` entry with
            # `isMeta: true` and a `sourceToolUseID`. It was never typed by
            # the person, so it must not advance `turn_start` (which would
            # expire a reading taken just before the skill loaded, in the
            # still-current turn) NOR be scanned for the harness's own
            # injected-clock-reading marker below -- a skill body that
            # happens to quote that marker's text (e.g. this hook's own
            # docstring, or this repo's README) would otherwise manufacture
            # a fake `measured` reading and silently defeat the guard for a
            # real unmeasured claim made afterward in the same turn
            # (ai-config#3860). `isMeta` alone is not this test: a
            # scheduled check-in continuation also carries `isMeta: true`
            # but no `sourceToolUseID`, and it IS a genuine new turn with
            # real elapsed time -- see scripts/lib/transcript_meta.py for
            # the transcript survey that pins the discriminator.
            if role == "user" and is_skill_load_meta(m):
                continue

            # The UserPromptSubmit hook's reading does NOT arrive as a user
            # turn. It is its own record: type "attachment", carrying the text
            # under `attachment.content` / `attachment.stdout`, with neither a
            # `message` nor a top-level `content`. Measured against a live
            # transcript 2026-08-22 -- the record's own keys are `hookEvent`
            # and `hookName`, and it is emitted AFTER the prompt record it
            # belongs to. Reading only user turns made the whole
            # injected-reading carve-out inert: `measured` stayed None however
            # recently the harness had supplied a real value, so the guard
            # fired on exactly the case the rule tells you to trust.
            if role == "attachment":
                att = m.get("attachment") or {}
                if isinstance(att, dict):
                    blob = ""
                    for field in ("content", "stdout"):
                        val = att.get(field)
                        if isinstance(val, str):
                            blob += val + "\n"
                    if RX_HOOK_CLOCK.search(blob):
                        got = RX_HOOK_CLOCK_VALUE.search(blob)
                        if got:
                            measured = (
                                i, int(got.group(1)) * 60 + int(got.group(2)))
                        else:
                            last_clock = i
                continue

            if blocks is None:
                blocks = (m.get("message") or {}).get("content")
            if blocks is None:
                blocks = m.get("content") or []
            if isinstance(blocks, str):
                # A bare string is a real user prompt, so it opens a new turn.
                # Restricted to `user` deliberately: a transcript also carries
                # `attachment`, `last-prompt`, `custom-title` and similar
                # records, which belong to the turn already open. Advancing
                # past one of those expires the injected reading that arrives
                # beside it. (A loaded skill body, `isMeta: true`, is also
                # not a real prompt -- handled by the early `continue` above,
                # ai-config#3860.)
                if role == "user" and not _lands_mid_turn(m):
                    turn_start = i
                if role != "assistant" and RX_HOOK_CLOCK.search(blocks):
                    got = RX_HOOK_CLOCK_VALUE.search(blocks)
                    if got:
                        measured = (i, int(got.group(1)) * 60 + int(got.group(2)))
                    else:
                        last_clock = i
                continue
            if not isinstance(blocks, list):
                continue
            # A user-role message carrying a `text` block is a real prompt and
            # opens a new turn. One carrying only `tool_result` blocks is this
            # turn's own tool output, which opens nothing -- that distinction is
            # the whole fix: the window must start where the USER spoke, not
            # wherever the assistant last emitted text. (A loaded skill body,
            # `isMeta: true`, also carries a `text` block but was never typed
            # by the person -- handled by the early `continue` above,
            # ai-config#3860.)
            if role == "user" and not _lands_mid_turn(m) and any(
                    isinstance(b, dict) and b.get("type") == "text"
                    for b in blocks):
                turn_start = i
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                btype = b.get("type")
                posted = posted_text(b) if role == "assistant" else None
                if posted is not None:
                    if posted.strip() or not posts:  # an empty post hides nothing
                        text = posted
                    posts = True
                if btype == "tool_use":
                    inp = b.get("input") or {}
                    blob = (b.get("name") or "") + " " + json.dumps(inp)
                    if RX_CLOCK_READ.search(blob):
                        command = (inp.get("command") or inp.get("CommandLine")
                                   or inp.get("cmd") or inp.get("script"))
                        command = command if isinstance(command, str) else ""
                        if b.get("id") and not RX_OTHER_MOMENT.search(command):
                            readable.add(b["id"])
                        if command and _capture_only(command):
                            # The value went into a variable and never into the
                            # transcript. Only this call's own output can
                            # discharge it, so hold it pending (#2991).
                            if b.get("id"):
                                pending[b["id"]] = i
                        else:
                            last_clock = i
                # A tool_result is deliberately not scanned for the injected
                # marker at all, by value or by position. File content echoed
                # into one is not a reading of the clock, whatever it quotes,
                # and this file and its tests both quote it -- so counting it
                # would let an ordinary `Read` of this hook discharge the guard.
                # A real `date` run is still caught, on its tool_use above --
                # except for the capture-only shape, whose own result is
                # consulted here and nowhere else.
                elif btype == "tool_result":
                    tid = b.get("tool_use_id")
                    if tid in pending:
                        out = _result_text(b)
                        if out is None or RX_VISIBLE_TIME.search(out):
                            last_clock = i
                        pending.pop(tid, None)
                    if tid in readable:
                        readable.discard(tid)
                        value = _printed_minutes(_result_text(b))
                        if value is not None:
                            measured = (i, value)
                elif btype == "text":
                    if role == "assistant" and b.get("text", "").strip():
                        if not posts:
                            text = b["text"]
                    elif role != "assistant" and RX_HOOK_CLOCK.search(
                            b.get("text", "")):
                        got = RX_HOOK_CLOCK_VALUE.search(b.get("text", ""))
                        if got:
                            measured = (
                                i, int(got.group(1)) * 60 + int(got.group(2)))
                        else:
                            last_clock = i
    return last_clock, turn_start, text, measured


def clock_finding(last_clock, turn_start, text, measured):
    """Describe the first Pacific clock time in `text` that nobody measured."""
    hits = list(RX_CLAIM.finditer(text))

    # A `date` invocation inside this turn whose value could not be read makes
    # the claim measured: position is all this branch has. The comparison is
    # inclusive because the injected read arrives ON the prompt line that opens
    # the turn, so `>` would expire a reading taken at the very moment the turn
    # began. A later reading with a value is compared below instead.
    value_is_latest = measured is not None and measured[0] >= last_clock
    if last_clock >= 0 and last_clock >= turn_start and not value_is_latest:
        return ""

    unmeasured_hit = None
    detail = ""

    for hit in hits:
        start, end = hit.start(), hit.end()
        prefix = text[max(0, start - 60):start]
        line_start = text.rfind("\n", 0, start) + 1
        line_end = text.find("\n", end)
        if line_end == -1:
            line_end = len(text)
        local_line = text[line_start:line_end]

        if RX_UTC_CONVERT.search(prefix) or RX_PAST_CONTEXT.search(prefix):
            continue

        if RX_FUTURE_REFERENCE.search(local_line):
            # A scheduled check-in states a time that has not happened yet, and
            # CLAUDE.md requires stating it. It is ahead of the clock by
            # design, not by invention.
            continue

        # A value is usable only when the reading it came from is itself in this
        # turn. An older one has expired exactly as a `date` invocation would have.
        if measured is not None and measured[0] >= turn_start:
            claimed = _claim_minutes(hit.group(0))
            if claimed is None:
                continue  # fail open on a claim shape we cannot compare
            skew = _skew(claimed, measured[1])
            if skew <= TOLERANCE_MIN:
                # Quoting the reading, or within tolerance.
                continue
            detail = (
                f"the last measured reading in this transcript is "
                f"{_hhmm(measured[1])}, so the stated time runs {skew} minutes ahead "
                f"of it and cannot have been observed"
            )
            unmeasured_hit = hit
            break
        else:
            detail = (
                "no clock read appears in this transcript since your previous message")
            if measured is not None:
                detail += (f" (the last readable one, from an earlier turn, was "
                           f"{_hhmm(measured[1])}; a time worked out from it is a guess)")
            unmeasured_hit = hit
            break

    if not unmeasured_hit:
        return ""
    return (f"Timestamp reminder: Your message states Pacific time \"{unmeasured_hit.group(0).strip()}\" "
            f"and {detail}. Run 'TZ=America/Los_Angeles date \"+%Y-%m-%d %H:%M %Z\"' "
            "fresh for recaps; cite artifacts for past times.")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path") or ""
        last_clock, turn_start, text, measured = scan(path)
        warning = (clock_finding(last_clock, turn_start, text, measured)
                   or age_finding(path, turn_start, text))
    except Exception:
        return 0  # fail open
    if not warning:
        return 0

    key = hashlib.sha256(text.encode()).hexdigest()[:16]
    sentinel = os.path.join(tempfile.gettempdir(), f".claude-clock-claim-{key}")
    if os.path.exists(sentinel):
        return 0
    try:
        with open(sentinel, "w", encoding="utf-8"):
            pass
    except Exception:
        pass

    # A `Stop` hook's `reason` is read only alongside `"decision": "block"`,
    # and a `systemMessage` reaches only the user; either alone makes a
    # detector that fires where nobody can act on it, indistinguishable from
    # one that never fires. stop_notice blocks once per turn with the warning
    # as the reason the agent reads (ai-config#4796).
    # Single-line message avoids emitting multi-line "Stop says:" blocks in Claude Code.
    print(stop_notice(payload, warning, "no-unmeasured-clock-claim"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

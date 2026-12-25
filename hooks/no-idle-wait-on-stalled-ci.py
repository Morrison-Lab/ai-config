#!/usr/bin/env python3
"""PreToolUse deny: a message that waits on stalled CI needs a local check run first.

Ezra, 2026-12-02, Machine Learning course project: "cai: when CI is offline or
backlogged, run the checks yourself to continue making progress" (ai-config#6397).
That day pull_request CI in lds and pds stalled for hours, and threads sat
waiting, or reported the missing CI as a blocker, while every check the runs
would have made could run in their own containers.

The miss is visible in two places a hook can read: the message says the work
waits on CI that is stalled, queued, backlogged, offline or never started, and
the transcript shows no local check run for the latest pushed head: none
since the push before the latest one (checks usually run just before a push),
or none at all when the session never pushed twice. A local check run is a
segment of a Bash (or device_bash) command that starts by running a program
(python3, Rscript, quarto, a script path ...) and, outside quoted strings
(a quoted plain path, such as "tools/run_local_checks.py", is read, and the
code of -c or -e counts only when it calls a check, as in
Rscript -e "devtools::check()"), runs a repository's local check runner, a check or test script, a render, a
test suite, a linter or the spell checker, in a call no hook or permission
prompt refused. A segment that only reads CI or the forge (any gh command,
check-pr-fully-clean) is not one, and `echo typos` or a commit message is not
one either. Checks a Remote Control session or a subagent ran are invisible
here; the pragma below covers them.

DENIES an mcp__hearthbot__ post_message, reply, update_message, edit_message,
message_coordinator or message_thread whose text says it waits on CI, or that
CI is stalled, while no such run exists. A wait on CI that is running normally
matches too, on purpose: checks that ran before the push count, so the deny
then fires only on a head that no local check covers, which the
verify-before-push rule forbids anyway. Fenced and inline code and blockquotes are
not read. The deny is fixed by running the checks, so it is not capped.

A thread with nothing to check locally (no repository, or a check that needs a
CI-only secret or runner) says why in the message, in a line
`<!-- no-local-checks: <reason of four or more words> -->`, which the app does
not show. Fails open on parse trouble or a missing transcript.

The deny does not make local results a merge gate: they unblock iteration
only, and never stand in for CI in the fully-clean gate
(shared/workflow/run-checks-when-ci-stalls.md).
"""
import json
import os
import re
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from tool_names import standard_lines  # ai-config#7004, #4390
except ImportError as _exc:  # broken install: a repeated line counts twice
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator|message_thread)$")

CI = (r"(?:CI|checks?|runners?|workflows?|workflow runs?|GitHub Actions|Actions"
      r"|builds?|pipelines?)")
# The stall word sits right after the CI noun and a present-tense link, so
# "checks are down to one", "all green, nothing queued" and "were stuck
# earlier" do not match.
# "have not started failing" and "are not running reliably" describe how the
# checks run, not that they never started, so a following -ing or -ly word
# cancels a not-started form.
NOT_HOW = r"(?!\s+\w+(?:ing|ly)\b)"
STALLED = (
    r"(?:backlogged|backed up|stalled|offline|down(?!\s+to\b)|queued|pending|jammed|saturated"
    r"|stuck"
    r"|(?:has|have)(?:n't| not) (?:yet )?(?:started|run)" + NOT_HOW
    + r"|never (?:started|ran)" + NOT_HOW
    + r"|not (?:yet )?(?:started|running)" + NOT_HOW
    + r"|did(?:n't| not) (?:start|run|trigger|fire)" + NOT_HOW + r")"
)
LINK = (r"(?:\s+(?:is|are|has been|have been|(?:seems?|appears?) to be|seems?|appears?"
        r"|remains?|still|still is|is still|are still))?")
WAIT_RX = re.compile(
    r"\b(?:waiting|wait|waits|blocked|stuck|holding|held|parked)\s+(?:on|for|by)\s+"
    r"(?:the\s+|its\s+|their\s+|a\s+)?"
    r"(?:(?:pending|stalled|queued|required|review|status|remaining)\s+)?"
    + CI + r"\b",
    re.IGNORECASE)
# "not waiting on CI" and "not currently waiting on CI" report no wait: a
# negation, with at most one of these adverbs between, cancels the phrase.
# "not just waiting on CI" still waits, so the adverbs are listed.
NEGATED_RX = re.compile(
    r"(?:\bnot|n't|\bno longer|\bno|\bnever)\s+"
    r"(?:(?:currently|still|actually|really|even|yet|now|presently)\s+)?$",
    re.IGNORECASE)
NEGATION_WINDOW = 40
STALL_RX = re.compile(r"\b" + CI + r"\b" + LINK + r"\s+" + STALLED + r"\b", re.IGNORECASE)
PRAGMA_RX = re.compile(r"<!--\s*no-local-checks:([^>]*)-->", re.IGNORECASE)
PRAGMA_MIN_WORDS = 4


def has_pragma(text):
    """True when a no-local-checks pragma gives a reason of four or more words."""
    return any(len(m.group(1).split()) >= PRAGMA_MIN_WORDS for m in PRAGMA_RX.finditer(text))

# A segment of a Bash command counts as a local check only when the segment
# itself runs a program (so `echo typos`, `ls hooks/test-x.py` and a commit
# message do not), and only for what is outside quotes.
# A lone & (a background job) ends a segment too; `2>&1` splits harmlessly.
SEGMENT_SPLIT_RX = re.compile(r"&&|\|\||[;|&\n]")
# A double-quoted string may hold escaped quotes (\"); a single-quoted one cannot.
QUOTED_RX = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
RUNNERS = {"python", "python3", "Rscript", "R", "bash", "sh", "quarto", "pytest",
           "typos", "make", "npm", "julia"}
RUNNER_PATHS = ("./", "tools/", "scripts/", "hooks/")
TARGET_RUNNERS = {"make", "npm"}
TARGET_VALUE_OPTIONS = {"-C", "--directory", "-f", "--file", "--makefile", "--prefix",
                        "-w", "--workspace"}
PYTHON_RX = re.compile(r"^python\d(?:\.\d+)?$")
WRAPPERS = {"env", "nice", "command", "time", "sudo", "uvx", "(", "{"}
# `uv run pytest`, `poetry run pytest`: the program follows `run` and its options.
RUN_WRAPPERS = {"uv", "poetry", "pipenv", "pdm", "hatch"}
CD_OPTIONS = {"-L", "-P", "-e", "-@", "-Pe", "-eP"}
ASSIGN_RX = re.compile(r"^[A-Za-z_]\w*=")
LOCAL_CHECK_RX = re.compile(
    r"run_local_checks|run-local-validation|run-check\.sh|tools/tests/|hooks/test-"
    r"|(?<![\w-])check[-_][\w-]+\.(?:py|sh|R)\b|(?<![\w-])test[-_][\w-]+\.py\b"
    r"|\bquarto\s+(?:render|check)\b|\bpytest\b|\bR\s+CMD\s+check\b"
    r"|devtools::(?:check|test)|testthat::|lintr::lint|rcmdcheck::|quarto::quarto_render"
    r"|pytest\.main|\btypos\b"
    r"|\bnpm\s+(?:test\b|run\s+(?:test|lint|check)[\w:-]*)|\bmake\s+(?:check|test)\b"
)
# A segment that only reads CI does not run a check. A segment that starts
# with gh never names a runner, so a gh call inside a check's own
# arguments does not discount the check.
NOT_LOCAL_RX = re.compile(r"check-pr-fully-clean")
# The script inside `bash -c '...'` is classified as a command of its own.
SHELLS = {"bash", "sh"}
SHELL_C_FLAGS = {"-c", "-lc", "-ec", "-xc"}
SHELL_VALUE_OPTIONS = {"-o", "-O", "--rcfile", "--init-file"}
# A NUL byte cannot appear in a shell command, so a placeholder cannot be forged.
PLACEHOLDER_RX = re.compile("^\x00Q(\\d+)\x00$")
PLAIN_PATH_RX = re.compile(r"^[\w./-]+$")
CODE_FLAGS = {"-c", "-e", "--eval", "-E"}
# A call in -c or -e code that runs checks.
CODE_CHECK_RX = re.compile(
    r"devtools::(?:check|test)\b|testthat::test_\w+|lintr::lint\w*|rcmdcheck::rcmdcheck"
    r"|quarto::quarto_render|pytest\.main")
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
# Wrapper options that take a value (timeout -s KILL, env -u VAR, sudo -u USER,
# uv run --with PKG).
WRAPPER_VALUE_OPTIONS = {"-s", "--signal", "-k", "--kill-after", "-u", "--unset", "-g",
                         "--user", "--group", "--with", "--python", "-p", "--project",
                         "--directory", "--from"}
BASH_TOOLS = {"Bash", "mcp__remote-devices__device_bash"}

FENCE_RX = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)
CODE_RX = re.compile(r"`[^`\n]*`")
QUOTE_LINE_RX = re.compile(r"^\s*>.*$", re.MULTILINE)

MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                       "messages", "no-idle-wait-on-stalled-ci.md")
FALLBACK = (
    "[hook: no-idle-wait-on-stalled-ci] This message waits on stalled CI (\"{phrase}\") "
    "with no local check run since {since}. Run the checks locally and keep working. "
    "ai-config#6397."
)


def prose(text):
    """The text with fenced code, blockquote lines and code spans blanked."""
    text = FENCE_RX.sub(" ", text)
    text = QUOTE_LINE_RX.sub(" ", text)
    return CODE_RX.sub(" ", text)


def stalled_phrase(text):
    """The first stalled-CI phrase in the message's prose, or None."""
    body = prose(text)
    for rx in (WAIT_RX, STALL_RX):
        for match in rx.finditer(body):
            before = body[max(0, match.start() - NEGATION_WINDOW):match.start()]
            if not NEGATED_RX.search(before):
                return match.group(0)
    return None


def result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


REFUSAL_RX = re.compile(
    r"^(?:PreToolUse:\S+ hook error|Permission to use \S+ (?:has been|was) denied"
    r"|The user doesn't want to proceed|Hook PreToolUse:\S+ denied)",
    re.IGNORECASE)


def refused(block):
    """True when a tool_result is a hook or permission refusal, not a run.

    A check that ran and failed with "Permission denied" in its output still ran,
    so only a refusal's own opening counts.
    """
    if not block.get("is_error"):
        return False
    return bool(REFUSAL_RX.match(result_text(block).lstrip()))


def skip_options(toks, i):
    """The index past a wrapper's options, and past their values where they take one."""
    while i < len(toks) and toks[i].startswith("-"):
        i += 2 if toks[i] in WRAPPER_VALUE_OPTIONS else 1
    return i


def program_tokens(toks):
    """The tokens from a segment's program on, past cd, env, assignments and wrappers.

    A token parser rather than one regex, so no input can make the match backtrack.
    """
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok == "cd":
            i += 1
            while i < len(toks) and toks[i] in CD_OPTIONS:
                i += 1
            i += 1  # the directory
        elif tok in RUN_WRAPPERS and i + 1 < len(toks) and toks[i + 1] == "run":
            i = skip_options(toks, i + 2)
        elif tok == "timeout":
            i = skip_options(toks, i + 1) + 1  # the options, then the duration
        elif tok in WRAPPERS:
            i = skip_options(toks, i + 1)
        elif ASSIGN_RX.match(tok) or tok == "--":
            i += 1
        else:
            break
    return toks[i:]


def mask_quotes(command):
    """The command with each quoted string replaced by a placeholder token, and the strings.

    Operators and program names inside quotes then cannot split a segment or
    count as a run; only a `bash -c` script is looked inside.
    """
    quoted = []

    def keep(match):
        quoted.append(match.group(0)[1:-1])
        return f" \x00Q{len(quoted) - 1}\x00 "

    return QUOTED_RX.sub(keep, command), quoted


def is_push(toks):
    toks = program_tokens(toks)
    if not toks or toks[0].rsplit("/", 1)[-1] != "git":
        return False
    i = 1
    while i < len(toks) and toks[i].startswith("-"):
        i += 2 if toks[i] in GIT_VALUE_OPTIONS else 1
    return i < len(toks) and toks[i] == "push"


def is_check(toks):
    toks = program_tokens(toks)
    if not toks:
        return False
    program = toks[0]
    base = program.rsplit("/", 1)[-1]
    # A versioned interpreter (python3.12) runs like python3, and a check
    # script run by any path (/abs/tools/run_local_checks.py) runs itself.
    runs = (base in RUNNERS or bool(PYTHON_RX.match(base)) or program.startswith(RUNNER_PATHS)
            or ("/" in program and bool(LOCAL_CHECK_RX.search(base))))
    if base in TARGET_RUNNERS:
        # make -C dir check, npm --prefix pkg test: drop the options, so the
        # target follows the program.
        toks = [toks[0]] + skip_target_options(toks[1:])
    bare = " ".join(toks)
    return runs and bool(LOCAL_CHECK_RX.search(bare)) and not NOT_LOCAL_RX.search(bare)


def skip_target_options(args):
    """The arguments of make or npm with their options and option values left out."""
    out = []
    i = 0
    while i < len(args):
        if args[i] in TARGET_VALUE_OPTIONS:
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            out.append(args[i])
            i += 1
    return out


def shell_script(toks, quoted):
    """The script of a `bash [options] -c '<script>'` segment, or None."""
    toks = program_tokens(toks)
    if len(toks) < 3 or toks[0].rsplit("/", 1)[-1] not in SHELLS:
        return None
    i = 1
    while i < len(toks) and toks[i] not in SHELL_C_FLAGS and toks[i].startswith("-"):
        i += 2 if toks[i] in SHELL_VALUE_OPTIONS else 1
    if i + 1 >= len(toks) or toks[i] not in SHELL_C_FLAGS:
        return None
    return quoted_text(toks[i + 1], quoted)


def quoted_text(tok, quoted):
    """The quoted string a placeholder token stands for, or None."""
    match = PLACEHOLDER_RX.match(tok)
    index = int(match.group(1)) if match else -1
    return quoted[index] if 0 <= index < len(quoted) else None


def unquote_paths(toks, quoted):
    """The tokens with each quoted plain path or word put back, unquoted.

    `python3 "tools/run_local_checks.py"` runs the check; a quoted string with
    spaces or code in it (a commit message, a `-c` script) stays masked.
    """
    out = []
    for n, tok in enumerate(toks):
        # The code argument of python -c or Rscript -e is never a path it runs.
        # Its code still runs a check when it calls one, as in
        # Rscript -e "devtools::check()".
        code_arg = n > 0 and toks[n - 1] in CODE_FLAGS
        text = quoted_text(tok, quoted)
        call = CODE_CHECK_RX.search(text) if code_arg and text is not None else None
        if call:
            out.append(call.group(0))
        elif text is not None and not code_arg and PLAIN_PATH_RX.match(text):
            out.append(text)
        else:
            out.append(tok)
    return out


def classify(command, depth=0):
    """The kinds, in order, of the push and check segments of one Bash command."""
    masked, quoted = mask_quotes(command)
    kinds = []
    for segment in SEGMENT_SPLIT_RX.split(masked):
        toks = segment.split()
        # A shell comment runs nothing, so a check name in one does not count.
        comment = next((n for n, tok in enumerate(toks) if tok.startswith("#")), None)
        toks = toks[:comment]
        script = shell_script(toks, quoted)
        if script is not None and depth < 3:
            kinds.extend(classify(script, depth + 1))
        elif is_push(toks):
            kinds.append("push")
        elif is_check(unquote_paths(toks, quoted)):
            kinds.append("check")
    return kinds


def transcript_events(path):
    """[[kinds, ran]] for each Bash call with a push or check segment, in order."""
    pending = {}
    events = []
    with open(path, encoding="utf-8") as fh:
        for line in standard_lines(fh):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            msg = entry.get("message")
            blocks = msg.get("content") if isinstance(msg, dict) else None
            for block in blocks if isinstance(blocks, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and block.get("name") in BASH_TOOLS:
                    kinds = classify(str((block.get("input") or {}).get("command") or ""))
                    if kinds:
                        pending[block.get("id")] = len(events)
                        events.append([kinds, True])
                elif block.get("type") == "tool_result":
                    idx = pending.pop(block.get("tool_use_id"), None)
                    if idx is not None and refused(block):
                        events[idx][1] = False
    return events


def checked_for_last_push(events):
    """(checked, pushes): whether a local check covers the latest pushed head, and the push count.

    The usual order is check, then push, so a check counts when it ran after the
    push before the latest one (before the latest push or after it). With no
    push yet, any check counts.
    """
    flat = [kind for kinds, ran in events if ran for kind in kinds]
    pushes = [i for i, kind in enumerate(flat) if kind == "push"]
    start = pushes[-2] + 1 if len(pushes) > 1 else 0
    checked = any(kind == "check" for kind in flat[start:])
    return checked, len(pushes)


def denial(payload):
    if not isinstance(payload, dict):
        return None
    if not TOOL_RX.match(str(payload.get("tool_name") or "")):
        return None
    inp = payload.get("tool_input")
    text = (inp.get("text") or inp.get("message")) if isinstance(inp, dict) else None
    if not isinstance(text, str) or not text.strip() or has_pragma(prose(text)):
        return None
    phrase = stalled_phrase(text)
    path = payload.get("transcript_path")
    if not phrase or not path or not os.path.isfile(path):
        return None
    checked, pushes = checked_for_last_push(transcript_events(path))
    if checked:
        return None
    # With one push or none, the window runs from the start of the session.
    since = "the push before your last one" if pushes > 1 else "the session began"
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            template = fh.read().strip()
    except OSError:
        template = FALLBACK
    return template.replace("{phrase}", phrase.strip()).replace("{since}", since)


def main():
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

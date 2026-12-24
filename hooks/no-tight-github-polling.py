#!/usr/bin/env python3
"""PreToolUse (Bash, Monitor, mcp__github__.*): deny polling that drains the GitHub budget.

ai-config#5970: CI watchers polling every few seconds emptied the shared hourly
GitHub budget twice on 2026-11-19. Denies (#4741), below `AI_CONFIG_GH_POLL_FLOOR`
(120 s): `gh pr checks --watch`, `gh run watch`, `watch` on a GitHub call, and
`while`/`until` or sleeping `for` loops calling GitHub. A retry `for` over at most
five literal words, a `for` with no sleep, and a non-literal `sleep` pass, and so
does a `for` over distinct literal words whose every GitHub call uses the loop
variable: it reads each item once (ai-config#6909).
`ALLOW_GITHUB_POLL=1` overrides; `AI_CONFIG_NO_GITHUB_POLL_GUARD=1` disables.
Writer and reviewer layers: shared/workflow/monitor-pushed-heads.md and
.claude/agents/adversarial-reviewer.md. Fails open, reporting on stderr.

It also denies a GitHub read identical to one this session made less than
`AI_CONFIG_GH_REPEAT_COOLDOWN` (120 s) ago: the same MCP read tool with the
same arguments, or the same `gh` read command. Check-run annotation reads (the
annotations endpoint, `batch-read-annotations.py`, `summarize-pr-annotations.sh`)
get `AI_CONFIG_GH_ANNOTATION_COOLDOWN` (1800 s), since a completed run's
annotations never change; the runner saw them re-read several times per head.
A batch read whose output says INCOMPLETE gets the 120 s cooldown instead, so it can
run again once the unfinished runs are done (ai-config#6368).
A variable the command sets in plain text (`S=abc`, or the words of a `for`)
is replaced by its value first, one read per `for` word, so reads of different
items through one variable name differ (ai-config#7279).
Any GitHub write, or `git push`, clears the log, so a read after a write
passes. PreToolUse only checks the log; the PostToolUse registration writes
it, so a call that another hook denied, which never ran, starts no cooldown
(ai-config#6648). `ALLOW_REPEAT_GITHUB_READ=1` overrides a Bash read; an MCP read has no
prefix and passes once the cooldown has run.
"""
import hashlib
import itertools
import json
import os
import re
import sys
import tempfile
import time

_LIB = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "scripts", "lib")
sys.path.insert(0, _LIB)
try:
    from shellcmd import simple_commands
except ImportError as exc:
    print(f"no-tight-github-polling: cannot load scripts/lib/shellcmd.py ({exc}); "
          "not gating", file=sys.stderr)
    simple_commands = None

NAME = "no-tight-github-polling"
POLL_OVERRIDE = "ALLOW_GITHUB_POLL=1"
SHELLS = {"bash", "sh", "zsh", "dash"}
LOOPS = {"while", "until", "for"}
KEYWORDS = {"!", "{", "}", "if", "then", "elif", "else", "fi", "do", "done", "time"}
WRAPPERS = {"env", "command", "nohup", "exec", "builtin", "sudo", "timeout", "nice", "doas"}
ASSIGNMENT = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*=")
WRAPPER_ARG = re.compile(r"\A(?:-.*|[\d.]+[smhd]?)\Z")
WRAPPER_VALUE_FLAGS = {"-u", "-g", "-n", "-s", "-k", "-C"}  # `sudo -u me`
GH_VALUE_FLAGS = {"-R", "--repo", "--hostname"}
# gh subcommands that call the API (not `auth`, `config`, `alias`, `extension`).
GH_API_SUBS = {"api", "pr", "run", "issue", "workflow", "release", "repo", "search",
               "cache", "status", "label", "secret", "variable", "ruleset", "gist"}
GH_API_HOST = re.compile(r"(?:https?://)?api\.github\.com(?:/|$)", re.I)
GH_SCRIPTS = re.compile(r"(?:^|/)(?:check-pr-fully-clean\.py|batch-read-annotations\.py|"
                        r"summarize-pr-annotations\.sh)$")
REPEAT_OVERRIDE = "ALLOW_REPEAT_GITHUB_READ=1"
# (subcommand, verbs) that only read; `api` is judged by its method, `search` always reads.
GH_READ_VERBS = {"pr": {"view", "list", "checks", "diff", "status"}, "run": {"view", "list"},
                 "issue": {"view", "list", "status"}, "workflow": {"view", "list"},
                 "release": {"view", "list"}, "repo": {"view", "list"}, "label": {"list"},
                 "cache": {"list"}}
ANNOTATION_SCRIPTS = re.compile(r"(?:^|/)(?:batch-read-annotations\.py|"
                                r"summarize-pr-annotations\.sh)$")
ANNOTATION_PATH = re.compile(r"check-runs/\d+/annotations(?:$|[/?])")
MCP_PREFIX = "mcp__github__"
MCP_READ = re.compile(r"\A(?:get_|list_|search_)|\A(?:pull_request_read|issue_read|"
                      r"actions_get|actions_list)\Z")
SLEEP_ARG = re.compile(r"\A(\d+(?:\.\d+)?)([smhd]?)\Z")
UNIT = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
VARIABLE = re.compile(r"\$(?:(\w+)|\{(\w+)\})")
MAX_EXPANSIONS = 1000  # one argv in nested loops; past it, the text is compared as written


def _peel(argv):
    """`(assignments, argv from the program on)`, keywords and wrappers dropped."""
    rest, env = list(argv), []
    while rest:
        tok = rest[0]
        if ASSIGNMENT.match(tok):
            env.append(tok)
        elif os.path.basename(tok) in WRAPPERS:
            rest = rest[1:]
            while rest and (WRAPPER_ARG.match(rest[0]) or ASSIGNMENT.match(rest[0])):
                rest = rest[2:] if rest[0] in WRAPPER_VALUE_FLAGS else rest[1:]
            continue
        elif tok not in KEYWORDS:
            break
        rest = rest[1:]
    return env, rest


def _gh_parts(rest):
    """`(subcommand, args after it)` for a `gh` argv, skipping global flags."""
    args = rest[1:]
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in GH_VALUE_FLAGS else args[1:]
    return (args[0], args[1:]) if args else (None, [])


def _flag_value(args, names, default):
    """The value of `--flag N`, `--flag=N` or `-fN` for any of `names`, else default."""
    for i, arg in enumerate(args):
        for name in names:
            joined = name + ("=" if name.startswith("--") else "")
            if arg == name and i + 1 < len(args):
                text = args[i + 1]
            elif arg.startswith(joined) and len(arg) > len(joined):
                text = arg[len(joined):]
            else:
                continue
            return float(text) if re.fullmatch(r"\d+(?:\.\d+)?", text) else default
    return default


def _watch_target(rest):
    """For `watch [opts] cmd...`: `(interval, inner argvs)`."""
    args, i = rest[1:], 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in ("-n", "--interval") else 1
    inner = simple_commands(" ".join(args[i:])) or []  # `watch` runs `sh -c`
    return _flag_value(args[:i], ["--interval", "-n"], 2.0), inner


def is_github_call(rest):
    """Whether one peeled argv calls the GitHub API."""
    if not rest:
        return False
    prog = os.path.basename(rest[0])
    if prog == "gh":
        return _gh_parts(rest)[0] in GH_API_SUBS
    if prog in ("curl", "wget"):
        return any(GH_API_HOST.match(a) for a in rest[1:])
    if prog == "watch":
        return any(is_github_call(_peel(a)[1]) for a in _watch_target(rest)[1])
    return any(GH_SCRIPTS.search(tok) for tok in rest[:2])


def _sleep_seconds(rest):
    """Seconds a `sleep` argv waits; None when not a literal."""
    matches = [SLEEP_ARG.match(arg) for arg in rest[1:]]
    if not all(matches):
        return None
    return sum(float(m.group(1)) * UNIT[m.group(2)] for m in matches)


def _watcher(rest, floor):
    """A sentence for a `gh ... watch` or `watch` faster than `floor`, else None."""
    prog, (sub, args) = os.path.basename(rest[0]), _gh_parts(rest)
    if prog == "gh" and sub == "pr" and args[:1] == ["checks"] and "--watch" in args:
        what, iv = "gh pr checks --watch", _flag_value(args, ["--interval", "-i"], 10.0)
    elif prog == "gh" and sub == "run" and args[:1] == ["watch"]:
        what, iv = "gh run watch", _flag_value(args, ["--interval", "-i"], 3.0)
    elif prog == "watch" and is_github_call(rest):
        what, iv = "watch", _watch_target(rest)[0]
    else:
        return None
    return f"`{what}` polls GitHub every {iv:g} s" if iv < floor else None


def _frame(argv):
    """A loop frame for an argv starting `while`, `until` or `for`."""
    words = argv[3:] if argv[0] == "for" and argv[2:3] == ["in"] else None
    literal = words is not None and not any(c in w for w in words for c in "$`{*?")
    return {"loop": argv[0], "words": len(words) if literal else None, "slept": 0.0,
            "unknown": False, "calls": False, "cond": 0,
            "var": argv[1] if literal and len(set(words)) == len(words) else None}


def _uses(var, rest):
    """Whether an argv expands `$var` or `${var}` outside an output redirect's target."""
    pattern = re.compile(r"\$(?:" + re.escape(var) + r"\b|\{" + re.escape(var) + r"\})")
    return any(pattern.search(arg) for prev, arg in zip(["", *rest], rest)
               if not re.fullmatch(r"&?>[>&|]*", prev))


def _judge(f, floor):
    """A sentence for a closed loop frame that polls GitHub too fast, else None."""
    if not f["calls"] or f["unknown"]:
        return None
    short = f["words"] is not None and f["words"] <= 5
    if f["loop"] == "for" and (f["slept"] == 0 or short or f["var"]):
        return None  # a batch over items, or a short retry
    if f["slept"] < floor:
        return f"a `{f['loop']}` loop calls GitHub with {f['slept']:g} s of sleep per pass"
    return None


def poll_violation(command, floor, depth=0):
    """A sentence naming the too-fast GitHub poll in `command`, or None.

    Each loop is judged on its own body, between its keyword and its `done`, and
    a `sleep` inside an `if` counts for nothing, since it may not run every pass.
    """
    stack = []
    for argv in simple_commands(command) or []:
        i, skip = 0, False
        while i < len(argv) and argv[i] in KEYWORDS | LOOPS:
            tok = argv[i]
            if tok in LOOPS:
                stack.append(_frame(argv[i:]))
                skip = tok == "for"  # the rest is its word list
            elif tok == "done" and stack:
                done = stack.pop()
                why = _judge(done, floor)
                if why:
                    return why
                if stack:
                    if done["calls"]:
                        stack[-1].update(calls=True, var=None)
                    if stack[-1]["cond"] == 0:  # an inner loop under an `if` may not run
                        stack[-1]["slept"] += done["slept"]
                        stack[-1]["unknown"] |= done["unknown"]
            elif tok in ("if", "fi") and stack:
                stack[-1]["cond"] += 1 if tok == "if" else -1
            i += 1
        env, rest = _peel(argv[i:])
        if POLL_OVERRIDE in env:
            return None
        if skip or not rest:
            continue
        top = stack[-1] if stack else None
        prog = os.path.basename(rest[0])
        if prog in SHELLS and "-c" in rest[1:-1] and depth < 3:
            body = rest[rest.index("-c", 1) + 1]
            inner = poll_violation(body, floor, depth + 1)
            if inner:
                return inner
            if top and any(is_github_call(_peel(a)[1]) for a in simple_commands(body) or []):
                top.update(calls=True, var=None)
            continue
        why = _watcher(rest, floor)
        if why:
            return why
        if top and prog == "sleep" and top["cond"] == 0:
            secs = _sleep_seconds(rest)
            top["unknown"] |= secs is None
            top["slept"] += secs or 0.0
        elif top and is_github_call(rest):
            top["calls"] = True
            if top["var"] and not _uses(top["var"], rest):
                top["var"] = None  # the same read every pass: a poll, not a batch
    for f in reversed(stack):  # a loop with no `done`
        why = _judge(f, floor)
        if why:
            return why
    return None


def _api_read_path(args):
    """The path of a `gh api` call that reads (GET), else None."""
    method, path, field, it = None, "", False, iter(args)
    for arg in it:
        if arg in ("-X", "--method"):
            method = next(it, "").upper()
        elif arg.startswith("-X"):
            method = arg[2:].upper()  # `-XDELETE`
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1].upper()
        elif arg in ("-f", "--raw-field", "-F", "--field", "--input"):
            field = True  # gh sends a POST when fields are given with no method
            next(it, None)
        elif arg[:2] in ("-f", "-F") or arg.startswith(("--raw-field=", "--field=", "--input=")):
            field = True  # `-fbody=x`
        elif arg in ("-H", "--header", "-q", "--jq", "-t", "--template", "--hostname",
                     "--cache", "-p", "--preview"):
            next(it, None)
        elif not arg.startswith("-") and not path:
            path = arg
    return path if (method or ("POST" if field else "GET")) == "GET" else None


def classify(rest):
    """For one peeled argv: ("read", key, annotation) or ("write",), else None."""
    prog = os.path.basename(rest[0]) if rest else ""
    key = " ".join(rest)
    if prog == "git":
        return ("write",) if rest[1:2] == ["push"] else None
    if prog != "gh":
        if any(ANNOTATION_SCRIPTS.search(tok) for tok in rest[:2]):
            return ("read", key, True)
        return None
    sub, args = _gh_parts(rest)
    if sub == "api":
        path = _api_read_path(args)
        if path is not None and path.strip("/") == "rate_limit":
            return None  # free, and the advice for a denied read
        return ("write",) if path is None else ("read", key, bool(ANNOTATION_PATH.search(path)))
    if sub == "search" or (args[:1] and args[0] in GH_READ_VERBS.get(sub, ())):
        return ("read", key, False)
    if sub in GH_API_SUBS and not (sub == "run" and args[:1] == ["watch"]):
        return ("write",)
    return None


def _learn(values, env, rest):
    """Update VALUES, variable name to its possible texts, from one peeled argv."""
    if rest[:1] == ["for"] and rest[2:3] == ["in"]:
        known = _frame(rest)["words"]
        values[rest[1]] = rest[3:] if known else None
    elif not rest:  # `S=abc` alone; in front of a command it sets nothing for its arguments
        for name, _, text in (assignment.partition("=") for assignment in env):
            values[name] = None if re.search(r"[$`]", text) else [text]


def _expansions(values, rest):
    """REST once per combination of the values its variables are known to take."""
    names = {a or b for arg in rest for a, b in VARIABLE.findall(arg)}
    names = sorted(name for name in names if values.get(name))
    combinations = 1
    for name in names:
        combinations *= len(values[name])
    if not names or combinations > MAX_EXPANSIONS:
        return [rest]
    out = []
    for texts in itertools.product(*(values[name] for name in names)):
        chosen = dict(zip(names, texts))
        out.append([VARIABLE.sub(lambda m: chosen.get(m[1] or m[2], m[0]), arg) for arg in rest])
    return out


def bash_reads(command, depth=0):
    """`(reads, wrote)` for a Bash command; reads are `(key, annotation)` pairs."""
    reads, wrote, values = [], False, {}
    for argv in simple_commands(command) or []:
        env, rest = _peel(argv)
        _learn(values, env, rest)
        if not rest:
            continue
        if os.path.basename(rest[0]) in SHELLS and "-c" in rest[1:-1] and depth < 3:
            inner, inner_wrote = bash_reads(rest[rest.index("-c", 1) + 1], depth + 1)
            reads = reads + ([] if REPEAT_OVERRIDE in env else inner)
            wrote = wrote or inner_wrote
            continue
        for expanded in _expansions(values, rest):
            cls = classify(expanded)
            if cls and cls[0] == "write":
                wrote = True
            elif cls and REPEAT_OVERRIDE not in env:
                reads.append(cls[1:])
    return reads, wrote


def _cooldowns():
    return (float(os.environ.get("AI_CONFIG_GH_REPEAT_COOLDOWN", "120")),
            float(os.environ.get("AI_CONFIG_GH_ANNOTATION_COOLDOWN", "1800")))


def _load(session, now):
    """`(path, log)` for the session's read log, entries past every cooldown dropped."""
    digest = hashlib.sha256(session.encode()).hexdigest()[:16]
    path = os.path.join(tempfile.gettempdir(), f".claude-github-reads-{digest}.json")
    try:
        with open(path, encoding="utf-8") as fh:
            log = json.load(fh)
    except (FileNotFoundError, ValueError):  # no log yet, or a torn one: start fresh
        log = {}
    horizon = max(_cooldowns())
    log = {} if not isinstance(log, dict) else {
        k: t for k, t in log.items() if isinstance(t, (int, float)) and now - t < horizon}
    return path, log


def repeat_violation(session, reads, now):
    """A sentence naming a too-soon identical read, else None. Reads the log only."""
    cooldown, ann_cooldown = _cooldowns()
    _path, log = _load(session, now)
    for key, annotation in reads:
        limit = ann_cooldown if annotation else cooldown
        if key in log and now - log[key] < limit:
            kind = "check-run annotation read" if annotation else "GitHub read"
            return (f"this identical {kind} ran {now - log[key]:.0f} s ago in this session "
                    f"(cooldown {limit:g} s): `{key[:200]}`")
    return None


def record(session, reads, wrote, now, incomplete=False):
    """Log the reads of a call that ran; a write clears the log first.

    An INCOMPLETE annotation read is dated back, so that it blocks a repeat only
    for the plain read cooldown (ai-config#6368).

    Called from PostToolUse, which fires only for a call that ran, so a call
    another hook denied never starts a cooldown (ai-config#6648)."""
    path, log = _load(session, now)
    if wrote:
        log = {}
    cooldown, ann_cooldown = _cooldowns()
    early = max(0.0, ann_cooldown - cooldown) if incomplete else 0.0
    log.update({key: now - early if annotation else now for key, annotation in reads})
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(log, fh)
    os.replace(tmp, path)


def _calls(payload):
    """`(session, reads, wrote)` for this tool call, or None when it touches no GitHub."""
    tool, inp = payload.get("tool_name") or "", payload.get("tool_input") or {}
    session = str(payload.get("session_id") or "no-session")
    if tool == "Bash" and isinstance(inp.get("command"), str):
        reads, wrote = bash_reads(inp["command"])
    elif tool.startswith(MCP_PREFIX) and MCP_READ.search(tool[len(MCP_PREFIX):]):
        reads, wrote = [(f"{tool} {json.dumps(inp, sort_keys=True)}", "annotation" in tool)], False
    elif tool.startswith(MCP_PREFIX):
        reads, wrote = [], True
    else:
        return None
    return (session, reads, wrote) if reads or wrote else None


def _repeat(payload):
    """The repeat-read deny sentence for this tool call, else None."""
    calls = _calls(payload)
    if not calls or calls[2]:
        return None  # a call that also writes clears the log once it runs, as before
    return repeat_violation(calls[0], calls[1], time.time())


def _deny_repeat(why):
    reason = (
        f"[hook: {NAME}] Denied: {why}. Every session on the account shares one 5,000-request "
        "hourly GitHub budget, and repeated reads helped empty it twice on 2026-11-19 "
        "(ai-config#5970). Reuse the earlier result; a completed run's annotations do not "
        "change, so read them once per head. To wait for CI, subscribe to the PR or schedule "
        "a wake instead of re-reading; `gh api rate_limit` (free) shows the budget left. If "
        f"the data must be fresh now, a Bash read can take the prefix `{REPEAT_OVERRIDE}`; "
        "say why. Any GitHub write or `git push` clears the log.")
    out = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
           "permissionDecisionReason": reason}
    print(json.dumps({"hookSpecificOutput": out}))


def main() -> int:
    if simple_commands is None or os.environ.get("AI_CONFIG_NO_GITHUB_POLL_GUARD") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        if payload.get("hook_event_name") == "PostToolUse":
            calls = _calls(payload)
            if calls:
                output = json.dumps(payload.get("tool_response"))
                record(*calls, time.time(), incomplete="INCOMPLETE: run " in output)
            return 0
        floor = float(os.environ.get("AI_CONFIG_GH_POLL_FLOOR", "120"))
        command = (payload.get("tool_input") or {}).get("command")
        why = (payload.get("tool_name") in ("Bash", "Monitor") and isinstance(command, str)
               and poll_violation(command, floor))
        repeat = None if why else _repeat(payload)
    except Exception as exc:  # fail open, but say so
        print(f"{NAME}: {type(exc).__name__}: {exc}; not gating", file=sys.stderr)
        return 0
    if repeat:
        _deny_repeat(repeat)
    if not why:
        return 0
    reason = (
        f"[hook: {NAME}] Denied: {why}, faster than the {floor:g} s floor. Every session on "
        "the account shares one 5,000-request hourly GitHub budget, and tight CI watchers in "
        "parallel threads emptied it twice on 2026-11-19, pausing every merge "
        "(ai-config#5970). Instead, subscribe to the PR's activity or schedule one wake for "
        f"when CI should be done, or poll no faster than every {floor:g} s (for example "
        f"`gh pr checks N --watch --interval {floor:g}`), and check `gh api rate_limit` "
        "(free) first. See shared/workflow/monitor-pushed-heads.md. If a tight poll is truly "
        f"needed, prefix `{POLL_OVERRIDE}` and say why.")
    out = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
           "permissionDecisionReason": reason}
    print(json.dumps({"hookSpecificOutput": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""PreToolUse warning: `gh pr merge N` with no passing fully-clean run for N.

## The failure this exists for

On 2026-10-08 a session merged ai-config#4383 and ai-config#4396 under the
standing ai-config `mwc` grant. The decision rested on `gh pr checks`,
`mergeStateStatus`, and a hand-parse of the latest review-data JSON.
`scripts/check-pr-fully-clean.py` ran only afterwards, when a Stop hook
objected to the "fully clean" wording. Both PRs happened to be clean, but the
merge ran ahead of the instrument that authorizes it (ai-config#4399).

`no-unauthorized-merge.py` gates PERMISSION to merge. Nothing at PreToolUse
tied the merge to CLEANLINESS, and the Stop-time siblings
(`no-stale-pr-status.py`, `no-incomplete-check-enumeration.py`) only see the
prose claim after the fact, not the merge command itself.

## The condition

Decidable from the transcript, so a hook rather than a rule to remember:

    the command merges PR N   (`gh pr merge N`, or the MCP merge tool)
    AND NOT  some earlier Bash call ran `scripts/check-pr-fully-clean.py N`
             whose result shows the "is FULLY CLEAN" line
             AND that call came AFTER the last `git push` in the transcript
    AND NOT  the whole command is exactly
                 [cd <path> &&] python3 [<path>/]scripts/check-pr-fully-clean.py N
                 [-R o/r | --repo o/r | --repo=o/r] [2>&1] && gh pr merge N [flags]
             (whitespace free, a newline allowed after `&&`; N explicit and
             equal). Any other shape -- a `;`, `||` or `|` join, `--help`, a
             missing number, an extra segment -- discharges nothing.

The evidence is POSITIVE only. An empty result, a backgrounded run ("Command
running in background with ID: ...") and a result that merely lacks an error
say nothing about the verdict, so silence is never read as success.

Also recognised as a merge: `gh api -X PUT|--method PUT .../pulls/N/merge`
(a trailing `/` or a query string is allowed).

A push moves the head, and a clean verdict measures one head, so a run before
the last push proves nothing about the head being merged.

## Why WARN and not deny

The sibling guards split the same way: `no-unauthorized-merge.py` denies
because merging without permission is irreversible AND decidable from the
command alone. This one's evidence is a transcript inference, and the
transcript is a lossy witness: the clean run may have happened in another
session or terminal (a peer's PR, a resumed session), a record may omit the
exit status, and a push by another session cannot be seen at all. Denying on
an inference that can be wrong in both directions teaches the operator to set
an escape variable by reflex, which disarms the guard for the cases where it
is right. A warning costs one line and names the command to run. It is
intended to be promoted to a deny once its false-positive rate is measured.

## Command position, not substring

The merge is recognised only as the command word of a simple command (via
`scripts/lib/shellcmd.py`), so `echo "gh pr merge 5"`, a commit message, or a
heredoc body that merely names the command is inert. A merge, a push or a run
that bash runs inside `"$(...)"` or backticks counts (ai-config#7982). A PRIOR run counts (via
the transcript) only when `check-pr-fully-clean.py` is the command word or an
interpreter's first operand and its result shows the FULLY CLEAN line; a
`grep`, `cat` or `echo` that names it is not a run. A run and a `git push` in
ONE command are ordered by their position in the text when both sit in the
same expansion piece (`git push && check N` credits the run as after the push,
`check N && git push` leaves it stale); push and run in different `bash -c`
pieces are treated as unordered, so the push makes the run stale.
A `{owner}/{repo}` placeholder or any repo token containing `{` is unknown
and matches any repo, as a missing `-R` does.

LIMITS
------
* A result carries no cwd, so a clean run in one worktree is credited for a
  merge from another. The PR number (and `-R`, when both name one) is the
  only key.
* A merge naming no PR number (`gh pr merge` on the current branch, or a
  branch name) cannot be tied to a number, so any post-push clean run
  discharges it.
* A "NOT fully clean" line vetoes a lone run's result even beside a FULLY
  CLEAN line. With several runs in one command, each is credited by the PR
  its own "<repo>#N is FULLY CLEAN" line names; a run whose number is a shell
  variable or absent is credited only for the PRs the output names.
* Pushes are recognised from `git push` in Bash and from the GitHub MCP tools
  `push_files`, `create_or_update_file`, `delete_file` and
  `update_pull_request_branch`. Other routes that move a head are not seen:
  `gh api` writes to refs or contents, the GitHub web UI, a push by another
  session or the `@claude` agent, and `gh pr update-branch`.
* A merge whose own command pushes first makes every earlier run stale.
* Env-prefixed (`FOO=1 python3 ...`), `timeout`-wrapped, `python`, `uv run`
  and other wrapper forms are not the strict in-command form (the transcript
  path still sees a prior run through the usual runner rules).
* Other merge routes (GraphQL `mergePullRequest`, `glab`, `gh pr merge` via a
  shell function or alias) are not recognised; `no-unauthorized-merge.py`
  covers those for permission, and this hook covers only the routes above.

Fails OPEN on any trouble reading the payload or transcript, printing
nothing; a broken `shellcmd` import writes one line to STDERR. Nothing but the
warning is ever written to stdout.
"""
import json
import os
import re
import shlex
import sys

try:
    _LIB = os.path.join(
        os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import (simple_commands, git_subcommand, strip_env,
                          shell_c_expansions)
except Exception as _exc:  # broken install: degrade silently, never block
    print(f"warn-merge-without-fully-clean: cannot load "
          f"scripts/lib/shellcmd.py ({_exc}); no warning will be emitted",
          file=sys.stderr)
    simple_commands = git_subcommand = strip_env = shell_c_expansions = None

try:
    from tool_names import standard_lines  # ai-config#7004
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

SHELL_TOOLS = frozenset({
    "Bash", "bash", "PowerShell", "run_command", "execute_command",
    "terminal", "shell",
})
MCP_MERGE_TOOL = "mcp__github__merge_pull_request"
# GitHub MCP tools that move a PR branch's head, so they stale earlier runs.
MCP_PUSH_TOOLS = frozenset({
    "mcp__github__push_files", "mcp__github__create_or_update_file",
    "mcp__github__delete_file", "mcp__github__update_pull_request_branch",
})
INSTRUMENT = "check-pr-fully-clean.py"

RUNNERS = frozenset({
    "python", "python3", "py", "python3.11", "python3.12", "python3.13",
    "uv", "uvx", "poetry", "pdm", "hatch", "pipenv", "rye", "pixi",
})
NOT_A_FILE = frozenset({"-c", "--command", "-m", "--module",
                        "-h", "--help", "-V", "--version"})
RUNNER_SUBCOMMANDS = frozenset({"run", "exec"})

# gh global/subcommand options that take a separate value.
GH_VALUE_FLAGS = frozenset({"-R", "--repo", "-t", "--subject", "-b", "--body",
                            "-F", "--body-file", "--match-head-commit",
                            "-A", "--author-email"})
# Options of scripts/check-pr-fully-clean.py that take a separate value, from
# its parse_args() (a test derives this set from the script and compares).
INSTRUMENT_VALUE_FLAGS = frozenset({"--quorum", "--from-json", "-R", "--repo", "--annotations-read", "--annotations-base", "--reviewer-out-of-quota",
                                   "--waive-reviewer", "--waive-check-run", "--waiver-words"})
RX_PR_NUM = re.compile(r"^\d+$")
RX_PR_URL = re.compile(r"/pull/(\d+)(?:[/?#].*)?$")
# Only a line ending in the "[stale-base rule]" marker counts: a checker older
# than ai-config#5144 prints the same line without it and lacks the stale-base
# rule (ai-config#5146, ai-config#5148).
RX_CLEAN_LINE = re.compile(r"\bis FULLY CLEAN\b[^\n]*\[stale-base rule\]")
RX_NOT_CLEAN = re.compile(r"NOT fully clean", re.IGNORECASE)
# The instrument prints
# "<owner>/<repo>#<N> is FULLY CLEAN on HEAD <sha>! [stale-base rule]".
RX_ATTRIBUTED = re.compile(r"#(\d+) is FULLY CLEAN\b[^\n]*\[stale-base rule\]")
RX_API_MERGE = re.compile(r"(?:^|/)repos/([^/]+/[^/]+)/pulls/(\d+)/merge/?(?:\?.*)?$")
SHELL_OPS = frozenset("();|&")
RX_AGY_BG_START = re.compile(
    r"Tool is running as a background task with task id:\s*(\S+)")
RX_AGY_BG_DONE = re.compile(
    r'Task id "([^"]+)" (finished|was canceled) with result:\r?\n(.*?)'
    r'(?=\r?\n(?:Task id "|</SYSTEM_MESSAGE>)|\Z)',
    re.S,
)
RX_AGY_NONZERO_EXIT = re.compile(
    r"^[ \t]*(?:the[ \t]+)?command exited with code [1-9]\d*\b", re.I | re.M)
AGY_SYS_MSG_SEP = "\n\nThe following is a <SYSTEM_MESSAGE>"

NOTE = (
    "About to merge {target}, but this session has no passing "
    "`scripts/{instrument}` run for it after the last push.\n"
    "`gh pr checks`, `mergeStateStatus` and a hand-read review verdict are "
    "not the instrument: on 2026-10-08 two ai-config PRs were merged on those "
    "alone and the instrument ran only afterwards (ai-config#4399). A clean "
    "verdict also measures one head, so a run from before your last push does "
    "not count.\n"
    "Run it, see exit 0 on the current head, then merge:\n\n"
    "    python3 scripts/{instrument} {num}{repo}\n"
)


def _basename(token):
    return os.path.basename(token.strip("'\"").replace("\\", "/"))


def _known_repo(value):
    """*value* unless it is empty or a `{owner}/{repo}` placeholder (unknown)."""
    return None if not value or "{" in value else value


def _flag_value(args, names):
    """Value of the first `-R x` / `--repo=x` style flag in *args*, or None."""
    for i, tok in enumerate(args):
        for name in names:
            if tok == name and i + 1 < len(args):
                return args[i + 1]
            if tok.startswith(name + "="):
                return tok[len(name) + 1:]
            if len(name) == 2 and tok.startswith(name) and len(tok) > 2 \
                    and not tok.startswith("--"):
                return tok[2:]
    return None


def _pr_number(args, value_flags=GH_VALUE_FLAGS):
    """The PR number named by positional operands in *args*, or None.

    *value_flags* are the options of the command being parsed that take a
    separate value, whose value must not be read as the PR number.
    """
    skip = False
    for tok in args:
        if skip:
            skip = False
            continue
        if tok in value_flags:
            skip = True
            continue
        if tok.startswith("-"):
            continue
        if RX_PR_NUM.match(tok):
            return int(tok)
        m = RX_PR_URL.search(tok)
        if m:
            return int(m.group(1))
    return None


# `gh pr merge` options that make the call merge nothing: `--disable-auto`
# cancels an auto-merge, and `-h`/`--help` prints usage (ai-config#5406).
NON_MERGE_FLAGS = frozenset({"--disable-auto", "-h", "--help"})


def _merges_nothing(args, value_flags=GH_VALUE_FLAGS):
    """True when *args* carry an option in NON_MERGE_FLAGS.

    A flag's separate value (`--body --help`) and anything after `--` are
    operands, not options, so they never count.
    """
    skip = False
    for tok in args:
        if skip:
            skip = False
            continue
        if tok == "--":
            return False
        if tok in value_flags:
            skip = True
            continue
        if tok in NON_MERGE_FLAGS:
            return True
    return False


def _gh_merge(rest):
    """(number|None, repo|None) when argv `rest` is `gh pr merge ...`."""
    if not rest or _basename(rest[0]) != "gh":
        return None
    i = 1
    while i < len(rest) and rest[i].startswith("-"):  # global flags
        i += 2 if rest[i] in GH_VALUE_FLAGS else 1
    if rest[i:i + 1] == ["api"]:
        return _gh_api_merge(rest[i + 1:])
    if rest[i:i + 2] != ["pr", "merge"]:
        return None
    args = rest[i + 2:]
    if _merges_nothing(args) or _merges_nothing(rest[1:i]):
        return None
    # gh also accepts -R/--repo before the subcommand (`gh -R o/r pr merge 12`).
    repo = (_flag_value(args, ("-R", "--repo"))
            or _flag_value(rest[1:i], ("-R", "--repo")))
    return _pr_number(args), _known_repo(repo)


def _is_put(args):
    """True when *args* carry an explicit PUT method (`-X PUT`, `-XPUT`, ...)."""
    for i, tok in enumerate(args):
        if tok in ("-X", "--method") and i + 1 < len(args):
            if args[i + 1].upper() == "PUT":
                return True
        elif tok.startswith("--method="):
            if tok[9:].upper() == "PUT":
                return True
        elif tok.startswith("-X") and tok[2:].upper() == "PUT":
            return True
    return False


def _gh_api_merge(args):
    """(number, repo) for `gh api -X PUT repos/<o>/<r>/pulls/<N>/merge`."""
    if not _is_put(args):
        return None
    for tok in args:
        m = RX_API_MERGE.search(tok)
        if m:
            return int(m.group(2)), _known_repo(m.group(1))
    return None


def _instrument_run(rest):
    """(number|None, repo|None) when argv `rest` RUNS the instrument."""
    if not rest:
        return None
    head = _basename(rest[0])
    if head == INSTRUMENT:
        args = rest[1:]
    elif head in RUNNERS:
        args = None
        for j, tok in enumerate(rest[1:], 1):
            if tok in NOT_A_FILE or tok[:2] in ("-c", "-m"):
                return None
            if tok.startswith("-") or tok in RUNNER_SUBCOMMANDS:
                continue
            if _basename(tok) == INSTRUMENT:
                args = rest[j + 1:]
            break
        if args is None:
            return None
    else:
        return None
    return (_pr_number(args, INSTRUMENT_VALUE_FLAGS),
            _known_repo(_flag_value(args, ("-R", "--repo"))))


def _resolve_transcript_path(path):
    """Prefer sibling `transcript_full.jsonl` when `path` is `transcript.jsonl`.

    Antigravity writes both `transcript.jsonl` (which truncates long `content`
    fields and double-encodes `tool_calls[].args` strings) and
    `transcript_full.jsonl` (untruncated JSON fields, raw args) in the same
    logs directory. Note that very long single tool outputs spilled to
    `steps/<N>/output.txt` by the platform remain truncated in both files,
    failing safely toward warning unless read back.
    """
    if path and os.path.basename(path) == "transcript.jsonl":
        full = os.path.join(os.path.dirname(path), "transcript_full.jsonl")
        if os.path.isfile(full):
            return full
    return path


def _agy_unwrap_args(args):
    """Unwrap JSON-encoded string values from compact `transcript.jsonl` args."""
    if not isinstance(args, dict):
        return {}
    out = {}
    for k, v in args.items():
        if isinstance(v, str) and len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            try:
                v = json.loads(v)
            except Exception:
                pass
        out[k] = v
    return out


def _agy_is_error(rec, text):
    """True when an Antigravity tool result or task output represents an error."""
    if rec.get("status") == "ERROR":
        return True
    if not isinstance(text, str):
        return False
    if "Encountered error in tool execution:" in text:
        return True
    # Match exit status only in the wrapper header before the command's own
    # stdout/stderr body (`\n\nCommand output:` in current Antigravity or
    # `\nOutput:` in pre-2026-10-20 transcripts), accounting for any leading
    # `Created At:` / `Completed At:` lines.
    header = text.split("\n\nCommand output:", 1)[0].split("\nOutput:", 1)[0]
    return bool(RX_AGY_NONZERO_EXIT.search(header))


def records(path):
    resolved = _resolve_transcript_path(path)
    raw_recs = []
    with open(resolved, encoding="utf-8", errors="ignore") as fh:
        for line_no, line in enumerate(standard_lines(fh)):
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if isinstance(rec, dict):
                raw_recs.append((line_no, rec))
    if any(isinstance(r.get("step_index"), int) for _, r in raw_recs):
        raw_recs.sort(key=lambda item: (
            item[1]["step_index"] if isinstance(item[1].get("step_index"), int)
            else item[0],
            item[0],
        ))
    agy_pending_ids = []
    agy_step_to_tid = {}
    agy_bg_tasks = {}
    for line_no, rec in raw_recs:
        rtype = rec.get("type")
        content = rec.get("content")
        step_idx = rec.get("step_index")
        blocks = []
        if rtype == "PLANNER_RESPONSE" and isinstance(rec.get("tool_calls"), list):
            # Safe to clear on each PLANNER_RESPONSE because raw_recs is sorted
            # by step_index above before iteration.
            agy_pending_ids.clear()
            agy_step_to_tid.clear()
            for idx, tc in enumerate(rec["tool_calls"]):
                if not isinstance(tc, dict):
                    continue
                tid = tc.get("id") or f"agy_tc_{line_no}_{idx}"
                raw_args = (tc.get("args") or tc.get("arguments")
                            or tc.get("input") or {})
                blocks.append({
                    "type": "tool_use",
                    "id": tid,
                    "name": tc.get("name") or "",
                    "input": _agy_unwrap_args(raw_args),
                })
                if isinstance(step_idx, int):
                    agy_step_to_tid[step_idx + 1 + idx] = tid
                else:
                    agy_pending_ids.append(tid)
        elif rtype in ("GENERIC", "TOOL_RESPONSE"):
            primary = content if isinstance(content, str) else ""
            if AGY_SYS_MSG_SEP in primary:
                primary = primary.split(AGY_SYS_MSG_SEP, 1)[0]
            tid = rec.get("tool_call_id") or rec.get("tool_use_id")
            if not tid:
                if isinstance(step_idx, int):
                    tid = agy_step_to_tid.pop(step_idx, None)
                elif agy_pending_ids:
                    tid = agy_pending_ids.pop(0)
            if tid:
                m_bg = RX_AGY_BG_START.search(primary)
                if m_bg:
                    agy_bg_tasks[m_bg.group(1).strip()] = tid
                else:
                    blocks.append({
                        "type": "tool_result",
                        "tool_use_id": tid,
                        "is_error": _agy_is_error(rec, primary),
                        "content": primary,
                    })
        if isinstance(content, str) and 'Task id "' in content:
            for m_done in RX_AGY_BG_DONE.finditer(content):
                task_id, outcome, body = (
                    m_done.group(1), m_done.group(2), m_done.group(3))
                tid = agy_bg_tasks.pop(task_id, None)
                if tid:
                    is_err = (outcome != "finished"
                              or _agy_is_error(rec, body))
                    blocks.append({
                        "type": "tool_result",
                        "tool_use_id": tid,
                        "is_error": is_err,
                        "content": body,
                    })
        if blocks:
            rec = dict(rec, _agy_blocks=blocks)
        yield rec


def _blocks(record):
    if isinstance(record.get("_agy_blocks"), list):
        return record["_agy_blocks"]
    content = (record.get("message") or {}).get("content") or record.get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def _credited(runs, block):
    """[(seq, number, repo)] the result *block* credits among *runs*.

    POSITIVE evidence only: an "is FULLY CLEAN" line. When the result names
    PRs ("<repo>#N is FULLY CLEAN"), a run is credited for each such N it
    asked about -- and a run whose number is unknown (a shell variable, or
    absent) is credited for exactly the PRs the output names. With no
    per-PR naming, every run is credited (an unknown number still covers
    no named PR), but only when no NOT-clean line is present. A lone run is also vetoed by a
    NOT-clean line beside a clean one. Silence is never success.
    """
    text = _result_text(block)
    if not RX_CLEAN_LINE.search(text):
        return []
    named = {int(n) for n in RX_ATTRIBUTED.findall(text)}
    notclean = bool(RX_NOT_CLEAN.search(text))
    if named:
        if len(runs) == 1 and notclean:
            return []
        out = []
        for seq, num, repo in runs:
            if num is None:
                out.extend((seq, n, repo) for n in sorted(named))
            elif num in named:
                out.append((seq, num, repo))
        return out
    if notclean:
        return []
    return list(runs)  # _covers refuses an unknown number for a named PR


def _shell_command(tool_input):
    """The command text under whichever key the harness uses."""
    if not isinstance(tool_input, dict):
        return None
    cmd = (tool_input.get("command") or tool_input.get("CommandLine")
           or tool_input.get("cmd") or tool_input.get("script"))
    return cmd if isinstance(cmd, str) and cmd.strip() else None


def _events(command):
    """Events in *command* as (event, piece), event None for a `git push`
    else (num, repo) for an instrument run.

    `piece` numbers the expansion the event came from: 0 for the command
    itself, then each nested `bash -c` operand. Events within one piece are
    in text order; events in different pieces are not ordered at all, since
    the expansions are listed outer-first rather than in execution order.
    """
    events = []
    for piece, line in enumerate(shell_c_expansions(command, lift=True)):
        for argv in simple_commands(line, lift=True) or []:
            _env, rest = strip_env(argv)
            parsed = git_subcommand(argv)
            if parsed and parsed[0] == "push":
                events.append((None, piece))
            run = _instrument_run(rest)
            if run is not None:
                events.append((run, piece))
    return events


def scan(path):
    """Return (last_push_seq, [(seq, number, repo)] of credited instrument runs)."""
    last_push = -1
    pending = {}  # tool_use_id -> [(seq, number, repo), ...]
    passing = []
    for seq, rec in enumerate(records(path)):
        for b in _blocks(rec):
            kind = b.get("type")
            if kind == "tool_use" and b.get("name") in MCP_PUSH_TOOLS:
                last_push = max(last_push, seq)
            elif kind == "tool_use" and b.get("name") in SHELL_TOOLS:
                cmd = _shell_command(b.get("input") or {})
                if not isinstance(cmd, str):
                    continue
                try:
                    events = _events(cmd)
                    pushes = [(i, p) for i, (e, p) in enumerate(events) if e is None]
                    if pushes:
                        # A push AFTER a run in the same text makes that run
                        # stale; a push BEFORE it leaves the run fresh.
                        last_push = max(last_push, seq - 0.5)
                    if rec.get("isSidechain"):
                        continue  # a subagent's reading is not this session's
                    for i, (e, p) in enumerate(events):
                        if e is None:
                            continue
                        stale = any(pp != p or pi > i for pi, pp in pushes)
                        pending.setdefault(b.get("id"), []).append(
                            (seq - 1 if stale else seq, *e))
                except Exception:
                    continue
            elif kind == "tool_result" and b.get("tool_use_id") in pending:
                passing.extend(_credited(pending.pop(b["tool_use_id"]), b))
    return last_push, passing


def _covers(run, num, repo):
    _seq, rnum, rrepo = run
    if num is not None and rnum != num:  # an unknown run number covers nothing
        return False
    if repo and rrepo and repo.lower() != rrepo.lower():
        return False
    return True


def _push_before_merge(command):
    """True when *command* runs a `git push` ahead of a `gh pr merge`, which
    makes every earlier instrument run stale.

    Order is known only within one expansion piece; push and merge in different
    `bash -c` pieces are treated as unordered, so the push conservatively
    stales earlier runs.
    """
    events = []
    for piece, line in enumerate(shell_c_expansions(command, lift=True)):
        for argv in simple_commands(line, lift=True) or []:
            parsed = git_subcommand(argv)
            if parsed and parsed[0] == "push":
                events.append(("push", piece))
            elif _gh_merge(strip_env(argv)[1]):
                events.append(("merge", piece))
    pushes = [(i, p) for i, (k, p) in enumerate(events) if k == "push"]
    merges = [(i, p) for i, (k, p) in enumerate(events) if k == "merge"]
    if not pushes or not merges:
        return False
    return any(pp != mp or pi < mi for pi, pp in pushes for mi, mp in merges)


def _strict_chain_discharged(command):
    """True only for exactly `[cd P &&] python3 [P/]scripts/<instrument> N
    [-R o/r | --repo o/r | --repo=o/r] [2>&1] && gh pr merge N [flags]`, N
    explicit and equal in both.

    Whitespace between tokens is free, including a newline after `&&`. Every
    other shape (a leading `||`, `--help`, a missing number, an extra segment,
    a `;`, `|` or `||` join, a `git push`) is not this form and discharges
    nothing: the general case was too easy to fool, so there is only this one.
    """
    text = re.sub(r"&&[ \t]*\r?\n\s*", "&& ", command.strip())
    if "\n" in text or "\r" in text:
        return False
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        toks = list(lex)
    except ValueError:
        return False
    groups = [[]]
    for tok in toks:
        if tok == "&&":
            groups.append([])
        elif tok and set(tok) <= SHELL_OPS:
            return False
        else:
            groups[-1].append(tok)
    if len(groups) == 3:
        cd = groups.pop(0)
        if len(cd) != 2 or cd[0] != "cd":
            return False
    if len(groups) != 2:
        return False
    inst, merge = groups
    if inst[-3:] == ["2", ">&", "1"]:
        inst = inst[:-3]  # a trailing 2>&1 on the instrument
    if len(inst) < 3 or inst[0] != "python3":
        return False
    script = inst[1]
    if script != "scripts/" + INSTRUMENT and not script.endswith(
            "/scripts/" + INSTRUMENT):
        return False
    if not RX_PR_NUM.match(inst[2]):
        return False
    tail = inst[3:]
    if not tail:
        repo = None
    elif len(tail) == 2 and tail[0] in ("-R", "--repo"):
        repo = tail[1]
    elif len(tail) == 1 and tail[0].startswith("--repo="):
        repo = tail[0][7:]
    else:
        return False
    run = (int(inst[2]), _known_repo(repo))
    if merge[:3] != ["gh", "pr", "merge"]:
        return False
    hit = _gh_merge(merge)
    if hit is None or hit[0] != run[0]:  # explicit AND equal
        return False
    return _covers((0, run[0], run[1]), hit[0], hit[1])


def _bash_merge_targets(command):
    """[(number|None, repo|None)] merges in a shell command, unless the whole
    command is the strict instrument-then-merge form.

    That form is read from the words alone, so a second merge, or a push, inside
    a quoted `$(...)` in one of them keeps it from discharging anything."""
    targets = []
    for line in shell_c_expansions(command, lift=True):
        for argv in simple_commands(line, lift=True) or []:
            hit = _gh_merge(strip_env(argv)[1])
            if hit:
                targets.append(hit)
    if (len(targets) == 1 and _strict_chain_discharged(command)
            and not _push_before_merge(command)):
        return []
    return targets


def _merge_targets(tool, tool_input):
    """[(number|None, repo|None)] for every merge this call performs."""
    if tool == MCP_MERGE_TOOL:
        num = tool_input.get("pullNumber") or tool_input.get("pull_number")
        owner, name = tool_input.get("owner"), tool_input.get("repo")
        repo = f"{owner}/{name}" if owner and name else None
        try:
            return [(int(num), repo)]
        except (TypeError, ValueError):
            return [(None, repo)]
    command = _shell_command(tool_input)
    if not isinstance(command, str):
        return []
    return _bash_merge_targets(command)


def main() -> int:
    if simple_commands is None:
        return 0
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    tool = payload.get("tool_name") or payload.get("toolName") or ""
    if tool and tool not in SHELL_TOOLS and tool != MCP_MERGE_TOOL:
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = payload.get("toolInput")
    if not isinstance(tool_input, dict):
        return 0

    try:
        targets = _merge_targets(tool, tool_input)
    except Exception:
        return 0
    if not targets:
        return 0

    path = payload.get("transcript_path") or ""
    if not path or not os.path.isfile(path):
        return 0
    try:
        last_push, passing = scan(path)
    except Exception:
        return 0
    fresh = [r for r in passing if r[0] > last_push]
    if tool != MCP_MERGE_TOOL and _push_before_merge(
            _shell_command(tool_input) or ""):
        fresh = []  # the merge's own command pushes first: all runs are stale

    missing = [(n, r) for n, r in targets
               if not any(_covers(run, n, r) for run in fresh)]
    if not missing:
        return 0

    num, repo = missing[0]
    target = f"PR #{num}" if num is not None else "a PR (number not named)"
    note = NOTE.format(target=target, instrument=INSTRUMENT,
                       num=num if num is not None else "<N>",
                       repo=f" -R {repo}" if repo else " -R <owner>/<repo>")
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                  "additionalContext": note}}
    if not os.environ.get("ANTIGRAVITY_AGENT"):
        out["systemMessage"] = (
            f"Merging {target} with no passing {INSTRUMENT} run after the "
            f"last push in this session.")
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

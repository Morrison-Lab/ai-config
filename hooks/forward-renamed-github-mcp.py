#!/usr/bin/env python3
"""PreToolUse, PostToolUse: run the GitHub guards when the GitHub MCP server has another name.

ai-config#6986. The GitHub guards are bound in hooks/hooks.json to
`mcp__github__...`, the names a server registered as `github` gives its tools.
On Ezra's Windows PC the same server is registered as `github-local`, so its
merge tool is `mcp__github-local__merge_pull_request`, which 24 of the 27 hooks
bound to a merge did not match, `no-unauthorized-merge.py` among them.

## What it does

For a call to a GitHub MCP tool under another server name, it finds every hook
in hooks.json that is bound to the standard name (`mcp__github__<tool>`) but
not to the name in the call, runs each one with the standard name in the
payload, and returns their combined answer: any deny denies, then any ask
asks, an allow says nothing, and the notes are joined. A hook whose own matcher
already covers the other name (such as `mcp__.*`) is left to the harness, so
nothing runs twice.

The transcript those hooks read is a temporary copy with the same names
standardized, so that an issue search made through the renamed server counts
as evidence, as it does under the standard name. The copy's path is the same on
every call of a session, since some hooks key a one-time lock or warning on it,
and a subagent's copy sits below a copy of its parent session's transcript,
where some hooks look for it.

A tool counts as a GitHub tool when its server name contains `github`,
`Github`, `GitHub` or `GITHUB`, or when it is `merge_pull_request` or
`enable_pr_auto_merge` on any server.

A new guard needs nothing for this: bind it to `mcp__github__...` alone
(shared/workflow/hook-first-push.md).

## When it cannot do its job

If hooks.json or scripts/lib/hook_matcher.py cannot be read, or the transcript
cannot be copied, a PreToolUse call is denied, since the guards would not run,
or would miss what the transcript says about this server's calls. One forwarded hook
that crashes or runs out of time is reported on stderr and does not decide the
call, which is what the harness does with it under the standard name. Input
that is not JSON passes, as it does in the hooks themselves.

## Limits

* A connector whose server name does not contain `github` (one named by an id)
  is covered for the two merge tools only.
* Hooks that run on other tools or events, such as Bash or Stop, and read the
  transcript for GitHub calls still know only the standard name. For example,
  `block-redo-denied-write-via-other-tool.py` does not refuse a `gh pr comment`
  that repeats a comment denied through the renamed server (ai-config#7004).
* A one-time lock keyed on the transcript's path is kept apart from the one the
  same hook takes when the harness runs it on the original path.
"""
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.realpath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_ROOT, "scripts", "lib"))
try:
    from hook_matcher import matcher_matches
except ImportError as _exc:
    matcher_matches = None
    _IMPORT_ERROR = str(_exc)

STANDARD = "mcp__github__"
MERGE_TOOLS = frozenset({"merge_pull_request", "enable_pr_auto_merge"})
# A tool_use record's own name field. A name quoted in prose has escaped quotes
# around it inside the JSON line, so it is left alone.
NAME_FIELD = re.compile(r'("name"\s*:\s*")(mcp__[A-Za-z0-9_-]+)(")')
# Antigravity records the server apart from the tool, in a call_mcp_tool record,
# and its short transcript puts escaped quotes around the value.
SERVER_FIELD = re.compile(r'("(?:ServerName|serverName|server)"\s*:\s*(?P<open>"(?:\\")?))'
                          r'[\w -]{0,80}(?i:github)[\w -]{0,80}(?P<close>(?:\\")?")')
# An "allow" is not passed on: it would skip the harness's permission prompt on
# the word of one hook among many.
RANK = {"deny": 2, "ask": 1}
# Under the 90 s that hooks.json gives this hook, past which the harness would
# drop every answer, and over the longest timeout of a forwarded hook (60 s).
DEADLINE_S = 80
FOLDER_PREFIX = "ai-config-renamed-github-"
FOLDER_NAME = re.compile(re.escape(FOLDER_PREFIX) + "[0-9a-f]{24}")
KEEP_COPIES_S = 86400
# How old a copy still in use may be: a parallel call of this session wrote it.
PARALLEL_CALL_S = 10


def standard_name(tool):
    """`mcp__github__<tool>` for a GitHub tool under another server name, else None."""
    if not isinstance(tool, str) or not tool.startswith("mcp__") or tool.startswith(STANDARD):
        return None
    server, sep, action = tool[len("mcp__"):].rpartition("__")
    if not sep or not server or not action:
        return None
    if "github" in server.lower() or action in MERGE_TOOLS:
        return STANDARD + action
    return None


def hooks_to_run(catalog, event, tool, standard):
    """Catalog entries bound to the standard name and not to the name in the call."""
    out = []
    for group in catalog["hooks"].get(event, []):
        matcher = group.get("matcher") or ""
        if (matcher_matches(standard, matcher, event)
                and not matcher_matches(tool, matcher, event)):
            out.extend(group["hooks"])
    return out


def _standardize(match):
    name = standard_name(match.group(2))
    return match.group(1) + (name or match.group(2)) + match.group(3)


def standardized_line(line):
    if "mcp__" in line:
        line = NAME_FIELD.sub(_standardize, line)
    if "call_mcp_tool" in line:
        line = SERVER_FIELD.sub(r"\1github\g<close>", line)
    return line


def copy_folder(path):
    """A private folder for this transcript's copy, the same on every call."""
    key = hashlib.sha256(os.path.abspath(path).encode("utf-8", "surrogateescape")).hexdigest()[:24]
    folder = os.path.join(tempfile.gettempdir(), FOLDER_PREFIX + key)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    if os.path.islink(folder) or (hasattr(os, "getuid") and os.stat(folder).st_uid != os.getuid()):
        raise OSError(f"{folder} belongs to someone else")
    return folder


def remove_old_copies(keep):
    """Drop the copies of sessions that made no forwarded call for a day."""
    parent = os.path.dirname(keep)
    for name in os.listdir(parent):
        folder = os.path.join(parent, name)
        if not FOLDER_NAME.fullmatch(name) or folder == keep or os.path.islink(folder):
            continue
        try:
            if time.time() - os.path.getmtime(folder) > KEEP_COPIES_S:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:  # another call removed it first
            continue


def write_copy(source, target):
    """Copy a transcript with standard names, replacing `target` in one step."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    handle, partial = tempfile.mkstemp(dir=os.path.dirname(target))
    try:
        with open(source, encoding="utf-8", errors="surrogateescape", newline="") as src, \
                open(handle, "w", encoding="utf-8", errors="surrogateescape", newline="") as dst:
            for line in src:
                dst.write(standardized_line(line))
        replace_file(partial, target)
    except OSError:
        os.unlink(partial)
        raise


def replace_file(partial, target):
    """Move `partial` over `target`, which Windows refuses while a reader has it open.

    After a second of tries, a copy written in the last few seconds stays: a
    parallel call of this session made it from the same transcript. An older one
    could lack a later denial or grant, so it is an error.
    """
    for _ in range(20):
        try:
            os.replace(partial, target)
            return
        except PermissionError as exc:
            problem = exc
            time.sleep(0.05)
    if not os.path.isfile(target) or time.time() - os.path.getmtime(target) > PARALLEL_CALL_S:
        raise problem
    print(f"forward-renamed-github-mcp: {target} is in use ({problem}); "
          "the hooks read the copy already there", file=sys.stderr)
    os.unlink(partial)


def standardized_transcript(path):
    """The path of a copy of the transcript with standard GitHub tool names.

    None when there is no transcript to copy; an OSError when there is one and it
    cannot be copied, since the original would hide this server's calls.
    """
    if not isinstance(path, str) or not os.path.isfile(path):
        return None
    path = os.path.abspath(path)
    beside, name = os.path.split(path)
    folder = copy_folder(path)
    os.utime(folder)
    remove_old_copies(folder)
    if os.path.basename(beside) == "subagents":
        # <dir>/<session>/subagents/<agent>.jsonl, below <dir>/<session>.jsonl
        session = os.path.dirname(beside)
        copy = os.path.join(folder, os.path.basename(session), "subagents", name)
        if os.path.isfile(session + ".jsonl"):
            write_copy(session + ".jsonl", os.path.join(folder, os.path.basename(session) + ".jsonl"))
    else:
        copy = os.path.join(folder, name)
        full = os.path.join(beside, "transcript_full.jsonl")
        if name == "transcript.jsonl" and os.path.isfile(full):
            write_copy(full, os.path.join(folder, "transcript_full.jsonl"))
        session = os.path.splitext(name)[0]
        if os.path.isdir(os.path.join(beside, session)):
            link_beside(os.path.join(beside, session), os.path.join(folder, session))
    write_copy(path, copy)
    return copy


def link_beside(source, link):
    """Link what sits beside the original, such as its subagents' transcripts."""
    try:
        os.symlink(source, link)
    except FileExistsError:  # a parallel call linked it first
        return
    except OSError as exc:  # Windows without the symlink privilege
        print(f"forward-renamed-github-mcp: {source} not linked ({exc})", file=sys.stderr)


def run_hook(hook, text, cwd):
    """One hook's answer as a dict, {} when it says nothing or fails."""
    script = hook["script"]
    argv = [sys.executable, os.path.join(_HERE, script)]
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=_ROOT)
    try:
        proc = subprocess.run(argv, input=text, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", cwd=cwd, env=env, timeout=hook.get("timeout", 60))
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"forward-renamed-github-mcp: {script} did not finish: {exc}", file=sys.stderr)
        return {}
    if proc.returncode == 2:
        return {"decision": "block", "reason": proc.stderr.strip() or f"{script} refused this call."}
    if proc.stderr.strip():
        print(proc.stderr.strip(), file=sys.stderr)
    if proc.returncode != 0:
        print(f"forward-renamed-github-mcp: {script} exited {proc.returncode}", file=sys.stderr)
        return {}
    if not proc.stdout.strip():
        return {}
    try:
        answer = json.loads(proc.stdout)
    except ValueError as exc:
        print(f"forward-renamed-github-mcp: {script} printed invalid JSON: {exc}", file=sys.stderr)
        return {}
    return answer if isinstance(answer, dict) else {}


def combine(event, answers):
    """One hook answer from many: the strictest decision, with every note joined."""
    decision, reasons, notes, messages = None, {}, [], []
    merged = {}
    for answer in answers:
        inner = answer.get("hookSpecificOutput")
        inner = inner if isinstance(inner, dict) else {}
        said = inner.get("permissionDecision") or answer.get("decision")
        said = "deny" if said == "block" else said
        if said in RANK:
            reason = inner.get("permissionDecisionReason") or answer.get("reason")
            if reason:
                reasons.setdefault(said, []).append(str(reason))
            if RANK[said] > RANK.get(decision, 0):
                decision = said
        if inner.get("additionalContext"):
            notes.append(str(inner["additionalContext"]))
        if answer.get("systemMessage"):
            messages.append(str(answer["systemMessage"]))
        if isinstance(inner.get("updatedInput"), dict):
            merged["updatedInput"] = inner["updatedInput"]
        if answer.get("continue") is False:
            merged["stop"] = str(answer.get("stopReason") or "")
    out = {}
    inner = {"hookEventName": event}
    reason = "\n\n".join(dict.fromkeys(reasons.get(decision, [])))
    if decision and event == "PreToolUse":
        inner["permissionDecision"] = decision
        inner["permissionDecisionReason"] = reason
    elif decision == "deny":
        out["decision"] = "block"
        out["reason"] = reason
    if "updatedInput" in merged and decision != "deny":
        inner["updatedInput"] = merged["updatedInput"]
    if notes:
        inner["additionalContext"] = "\n\n".join(dict.fromkeys(notes))
    if len(inner) > 1:
        out["hookSpecificOutput"] = inner
    if messages:
        out["systemMessage"] = "\n\n".join(dict.fromkeys(messages))
    if "stop" in merged:
        out["continue"] = False
        out["stopReason"] = merged["stop"]
    return out


def cannot_check(event, tool, why):
    text = (f"BLOCKED: `{tool}` is a GitHub tool under a server name the GitHub guards are not "
            f"bound to, and the hook that runs them for it failed: {why}.\n\n"
            "Try the call once more. If it fails again, free disk space or repair the ai-config "
            "plugin install, or register the server as `github` (scripts/install-github-mcp.sh) "
            "so the guards run directly.")
    if event != "PreToolUse":
        return {"systemMessage": text}
    return combine(event, [{"decision": "block", "reason": text}])


def answer_for(payload, start):
    """The combined answer for one hook payload, {} when there is nothing to say."""
    tool = payload.get("tool_name")
    standard = standard_name(tool)
    if standard is None:
        return {}
    event = payload.get("hook_event_name") or "PreToolUse"
    if matcher_matches is None:
        return cannot_check(event, tool, _IMPORT_ERROR)
    try:
        with open(os.path.join(_HERE, "hooks.json"), encoding="utf-8") as fh:
            hooks = hooks_to_run(json.load(fh), event, tool, standard)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return cannot_check(event, tool, f"hooks.json is unreadable ({exc!r})")
    if not hooks:
        return {}
    cwd = payload.get("cwd")
    cwd = cwd if isinstance(cwd, str) and os.path.isdir(cwd) else None
    forwarded = dict(payload, tool_name=standard)
    try:
        copy = standardized_transcript(payload.get("transcript_path"))
    except OSError as exc:
        return cannot_check(event, tool, f"the transcript could not be copied ({exc})")
    if copy:
        forwarded["transcript_path"] = copy
    text = json.dumps(forwarded)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(hooks))
    runs = {pool.submit(run_hook, hook, text, cwd): hook["script"] for hook in hooks}
    done, late = concurrent.futures.wait(runs, timeout=max(0, start + DEADLINE_S - time.monotonic()))
    for run in late:
        print(f"forward-renamed-github-mcp: {runs[run]} was still running", file=sys.stderr)
    return combine(event, [run.result() for run in runs if run in done])


def main():
    start = time.monotonic()
    try:
        # Not json.load(sys.stdin): a Windows code page cannot decode every payload.
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except ValueError as exc:
        print(f"forward-renamed-github-mcp: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        answer = answer_for(payload, start)
    except Exception as exc:  # an exit code of 1 would let the call pass unchecked
        answer = cannot_check(payload.get("hook_event_name") or "PreToolUse",
                              payload.get("tool_name"), repr(exc))
    if answer:
        print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)  # a hook past the deadline must not hold up the answer

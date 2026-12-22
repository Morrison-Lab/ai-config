#!/usr/bin/env python3
"""PreToolUse, PostToolUse: run the GitHub guards when the GitHub MCP server has another name.

ai-config#6986. The GitHub guards are bound in hooks/hooks.json to
`mcp__github__...`, the names a server registered as `github` gives its tools.
On Ezra's Windows PC the same server is registered as `github-local`, so its
merge tool is `mcp__github-local__merge_pull_request`, which 23 of the 26 hooks
bound to a merge did not match, `no-unauthorized-merge.py` among them.

## What it does

For a call to a GitHub MCP tool under another server name, it finds every hook
in hooks.json that is bound to the standard name (`mcp__github__<tool>`) but
not to the name in the call, runs each one with the standard name in the
payload, and returns their combined answer: any deny denies, then any ask
asks, an allow says nothing, and the notes are joined. A hook whose own matcher already covers the
other name (such as `mcp__.*`) is left to the harness, so nothing runs twice.

The transcript those hooks read is a temporary copy with the same names
standardized, so that an issue search made through the renamed server counts
as evidence, as it does under the standard name.

A tool counts as a GitHub tool when its server name contains `github` in any
case, or when it is `merge_pull_request` or `enable_pr_auto_merge` on any
server.

A new guard needs nothing for this: bind it to `mcp__github__...` alone
(shared/workflow/hook-first-push.md).

## When it cannot do its job

If hooks.json or scripts/lib/hook_matcher.py cannot be read, a PreToolUse call
is denied, since passing it would skip every guard at once. One forwarded hook
that crashes or runs out of time is reported on stderr and does not decide the
call, which is what the harness does with it under the standard name.

## Limits

* A connector whose server name does not contain `github` (one named by an id)
  is covered for the two merge tools only.
* Hooks that run on other events or tools and read the transcript for GitHub
  calls (`no-unfetched-pr-state-claim.py`, `no-unreviewed-pr.py`) still know
  only the standard name.
"""
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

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
# An "allow" is not passed on: it would skip the harness's permission prompt on
# the word of one hook among many.
RANK = {"deny": 2, "ask": 1}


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


def standardized_transcript(path, folder):
    """A copy of the transcript in `folder` with standard GitHub tool names, or None.

    It keeps the file's name, which some hooks read the session id from, and
    links what sits beside the original (the subagent transcripts).
    """
    if not isinstance(path, str) or not os.path.isfile(path):
        return None
    copy = os.path.join(folder, os.path.basename(path))
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as src, \
                open(copy, "w", encoding="utf-8", errors="surrogateescape") as dst:
            for line in src:
                dst.write(NAME_FIELD.sub(_standardize, line) if "mcp__" in line else line)
    except OSError as exc:
        print(f"forward-renamed-github-mcp: transcript not copied ({exc}); "
              "the hooks read the original", file=sys.stderr)
        return None
    stem = os.path.splitext(os.path.basename(path))[0]
    for name in (stem, "transcript_full.jsonl"):
        beside = os.path.join(os.path.dirname(os.path.abspath(path)), name)
        link = os.path.join(folder, name)
        if os.path.exists(beside) and not os.path.lexists(link):
            try:
                os.symlink(beside, link)
            except OSError as exc:  # Windows without the symlink privilege
                print(f"forward-renamed-github-mcp: {name} not linked ({exc})", file=sys.stderr)
    return copy


def run_hook(hook, text, cwd):
    """One hook's answer as a dict, {} when it says nothing or fails."""
    script = hook["script"]
    path = os.path.join(_HERE, script)
    argv = [sys.executable, path] if script.endswith(".py") else [shutil.which("bash") or "bash", path]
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
            "Repair the ai-config plugin install, or register the server as `github` "
            "(scripts/install-github-mcp.sh) so the guards run directly.")
    if event != "PreToolUse":
        return {"systemMessage": text}
    return combine(event, [{"decision": "block", "reason": text}])


def answer_for(payload):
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
    with tempfile.TemporaryDirectory(prefix="github-mcp-", ignore_cleanup_errors=True) as folder:
        forwarded = dict(payload, tool_name=standard)
        copy = standardized_transcript(payload.get("transcript_path"), folder)
        if copy:
            forwarded["transcript_path"] = copy
        text = json.dumps(forwarded)
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(hooks)) as pool:
            answers = list(pool.map(lambda hook: run_hook(hook, text, cwd), hooks))
    return combine(event, answers)


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        print(f"forward-renamed-github-mcp: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    answer = answer_for(payload) if isinstance(payload, dict) else {}
    if answer:
        print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())

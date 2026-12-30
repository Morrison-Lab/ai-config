"""Add what the other checks refuse to a post that one check refused.

Claude Code shows one refusal per call, so a post with three problems was sent
four times (ai-config#6839). When a hook refuses a project post, hooks/_live.py
calls `joined` here. It runs the other hooks that hooks.json binds to the same
tool, on the same payload, and adds their refusals to the first one's text.
Each hook keeps its own registration and answer, so whichever refusal is shown
names every problem, and a post that no hook refuses costs nothing extra.

A hook that fails, or is still running after SECONDS, is left out and named on
stderr. It decides nothing here: the harness started it on this call as well.
A hook that refuses only once per session may already have done so there, and is
then missing here.
"""
import concurrent.futures
import json
import os
import subprocess
import sys
import time

from hook_list import read_hook_list
from hook_matcher import matcher_matches

EVENT = "PreToolUse"
# Set for the hooks started here, so that they do not start the others again.
RUNNING = "AI_CONFIG_JOINING_REFUSALS"
# Counted from the refusing hook's own start, and below the 10 s that hooks.json
# gives the quickest of these hooks: past that, the harness drops its refusal.
SECONDS = 5
WORKERS = 16
HEADING = ("Other checks refuse this post too. "
           "Fix every finding, here and above, before you send it again.")


def other_hooks(root, tool, name):
    """The Python hooks bound to TOOL, except NAME, each once and in order."""
    listed = read_hook_list(os.path.join(root, "hooks", "hooks.json"))
    groups = listed["hooks"].get(EVENT, [])
    found = [hook["script"] for group in groups
             if matcher_matches(tool, group.get("matcher") or "", EVENT)
             for hook in group["hooks"] if hook["script"].endswith(".py")]
    return [script for script in dict.fromkeys(found) if script != name]


def refusal(answer):
    """The reason in a hook's printed ANSWER when it is a deny, else None."""
    try:
        said = json.loads(answer)["hookSpecificOutput"]
        if said["permissionDecision"] == "deny":
            return said["permissionDecisionReason"]
    except (ValueError, KeyError, TypeError):
        pass  # it printed nothing, or something that is not a decision
    return None


def ask(root, script, payload, env, deadline):
    """SCRIPT's refusal of PAYLOAD, or None."""
    command = [sys.executable, "-X", "utf8", os.path.join(root, "hooks", "_live.py"), script]
    left = deadline - time.monotonic()
    try:
        if left <= 0:
            raise subprocess.TimeoutExpired(command, SECONDS)
        done = subprocess.run(command, input=payload, capture_output=True, env=env, timeout=left)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"join_refusals: {script} left out ({type(exc).__name__})", file=sys.stderr)
        return None
    if done.returncode == 2:
        return done.stderr.decode("utf-8", "replace").strip() or f"{script} refused this post."
    return refusal(done.stdout)


def joined(root, name, payload, answer, env, started):
    """ANSWER, which hook NAME printed for PAYLOAD, with the other hooks' refusals added.

    STARTED is the time.monotonic() at which NAME began.
    """
    first, call = refusal(answer), json.loads(payload)
    if first is None or call.get("hook_event_name") != EVENT:
        return answer
    deadline = started + SECONDS
    env = dict(env, **{RUNNING: "1"})
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        said = list(pool.map(lambda script: ask(root, script, payload, env, deadline),
                             other_hooks(root, call["tool_name"], name)))
    others = [reason for reason in dict.fromkeys(said) if reason]
    if not others:
        return answer
    whole = json.loads(answer)
    whole["hookSpecificOutput"]["permissionDecisionReason"] = "\n\n".join([first, HEADING, *others])
    return json.dumps(whole).encode("ascii")

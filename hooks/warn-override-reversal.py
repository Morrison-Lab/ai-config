#!/usr/bin/env python3
"""PreToolUse warn: a command uses an override the agent told the user it would not use.

ai-config#3817 (2026-09-20): over three turns an agent told the user it would
not use `ALLOW_UNREVIEWED_PUSH=1`, then used it on the fourth. The new reason
may have been sound, but the user had been told otherwise and was never asked.

It WARNS, never blocks, when both hold:
  - the command uses an override: an `ALLOW_...=`
    assignment before a command or in an `export`, or `--force`, `-f` or
    `--no-verify` on `git push`, or `-n` or `--no-verify` on `git commit`;
  - the latest reply in the transcript that names that override says, in the
    first person, that the agent will not use it ("I won't use `--force`").

A later reply that names the override without refusing it, or a later message
from the user that names it, settles the matter, so the warning stops.

Why not deny: in the measured case (ai-config#3817) the new reason may have been sound.
A hook cannot tell a sound reversal, or one the user agreed to, from a silent one.

NOT READ, by choice: a refusal in other words ("I'll wait for the review"), a
refusal posted through a tool call, an override set in a script file, bundled
short flags (`git push -uf`), and these flags on other git subcommands.
In the transcript, only the long flag names count (`--force`, not `-f`), and
only the first override in a refused list ("I won't use A or B" reads A).
Silent without a readable transcript, such as in a claude.ai project thread,
whose transcript holds no turns (ai-config#6755).
"""
from __future__ import annotations

import itertools
import json
import os
import re
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from agent_notice import context_notice
    from card_answer import record_prompt
    from shellcmd import (SHELL_KEYWORDS, git_subcommand, shell_c_expansions,
                          simple_commands, strip_env)
    from tool_names import is_shell_tool, shell_command
    from transcript_meta import is_real_user_turn, strip_injected_text
except Exception as _exc:  # broken install: say so, then allow
    print(f"warn-override-reversal: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    simple_commands = None
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

VARIABLE = re.compile(r"(ALLOW_[A-Z0-9_]+)=(?!0?$)")
GIT_FLAGS = {
    "push": {"--force": "--force", "-f": "--force", "--no-verify": "--no-verify"},
    "commit": {"--no-verify": "--no-verify", "-n": "--no-verify"},
}

# "I won't use X", "We will not be passing the `X`", "I'm not going to set X".
# The name must follow the verb directly, so "I will not use the old script, I
# will use X instead" is no refusal of X. A quote mark just before "I" marks
# the agent quoting its earlier words, which is no new refusal.
REFUSAL = (
    r"(?<![\"\u201c])\b(?i:(?:I|we)\s*(?:won['\u2019]t"
    r"|(?:will|shall|would|am|are|['\u2019](?:ll|m|re|d))\s*(?:not|never))\s+"
    r"(?:be\s+|going\s+to\s+)?"
    r"(?:us(?:e|ing)|set(?:ting)?|pass(?:ing)?|add(?:ing)?|reach(?:ing)?\s+for)\s+"
    r"(?:(?:the|that|this|any|an?)\s+)?)[`*\"']*(?:git\s+(?:push|commit)\s+)?"
)


def overrides_used(command: str) -> set[str]:
    """The names of the overrides that `command` puts into effect."""
    found = set()
    for text in shell_c_expansions(command):
        for argv in simple_commands(text) or []:
            env, _ = strip_env(argv)
            words = list(itertools.dropwhile(SHELL_KEYWORDS.__contains__, argv))
            words = words[1:] if words[:1] == ["export"] else env
            found.update(m.group(1) for m in map(VARIABLE.match, words) if m)
            git = git_subcommand(argv)
            if git:
                flags = GIT_FLAGS.get(git[0], {})
                found.update(flags[w] for w in git[1] if w in flags)
    return found


def spoken(entry: dict) -> str:
    """The text a person or the agent wrote in one transcript record, or ""."""
    if entry.get("isSidechain") or entry.get("isCompactSummary"):
        return ""
    if entry.get("type") == "attachment":  # a message typed while the agent worked
        return strip_injected_text(record_prompt(entry))
    if entry.get("type") != "assistant" and not is_real_user_turn(entry):
        return ""
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    texts = [content] if isinstance(content, str) else [
        b.get("text") for b in (content if isinstance(content, list) else [])
        if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(strip_injected_text(t) for t in texts if isinstance(t, str))


def refused(names: set[str], path: str) -> set[str]:
    """The overrides in `names` whose latest mention is the agent refusing them."""
    named = {n: re.compile(r"(?<![\w-])" + re.escape(n) + r"(?![\w-])") for n in names}
    refusal = {n: re.compile(REFUSAL + rx.pattern) for n, rx in named.items()}
    standing = set()
    for entry in transcript_records(path):
        text = spoken(entry)
        for name, rx in named.items():
            if not rx.search(text):
                continue
            if entry.get("type") == "assistant" and refusal[name].search(text):
                standing.add(name)
            else:
                standing.discard(name)
    return standing


def main() -> int:
    if simple_commands is None:
        return 0
    try:
        payload = json.load(sys.stdin)
        if not is_shell_tool(payload.get("tool_name")):
            return 0
        names = overrides_used(shell_command(payload.get("tool_input") or {}))
        path = payload.get("transcript_path") or ""
        if not names or not os.path.isfile(path):
            return 0
        broken = sorted(refused(names, path))
    except Exception as exc:  # a warning must never break the command
        print(f"warn-override-reversal: {type(exc).__name__}: {exc}; "
              "not evaluating", file=sys.stderr)
        return 0
    if broken:
        shown = " and ".join(f"`{n}`" for n in broken)
        print(context_notice(
            f"You told the user you would not use {shown}, and this command uses it. "
            "Your reason may have changed, but the user was relying on what you said. "
            "Say in your reply that you are reversing it and why, and give the user "
            "the choice before acting when the step cannot be undone. "
            "See shared/workflow/no-empty-promises.md (ai-config#3817)."))
    return 0


if __name__ == "__main__":
    sys.exit(main())

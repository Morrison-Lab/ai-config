#!/usr/bin/env python3
"""PreToolUse: a comment wakes a review bot when it means to, and only then.

Two ways a forge comment does the wrong thing to a bot, both decided by plain
string tests in the workflows that listen:

  1. ai-config#6438. A review starts on a comment that BEGINS with `/review`
     (`startsWith`, .github/workflows/claude-review.yml). On
     Morrison-Lab/lds#3633 an answer to a review ended with a `/review` line,
     so no review ran, and nothing said so.
  2. ai-config#6421. The bots named in MENTION start on a comment that holds
     their name ANYWHERE (`contains`, antigravity-review.yml, jules-review.yml,
     gha's claude.yml), code spans and quotes included. On ai-config#6375 a
     review quoted a bot's name in a code span; the bot woke and pushed a
     competing fix.

Denies a PR or issue comment, review or reply that

  1. has `/review` alone on a line, when the comment does not begin with it, or
  2. holds a bot's name, when no line begins with that name.

Lines in code, quotes and HTML comments do not count as commands, so an
example of a command passes test 1 and does not make test 2 pass. A line that
begins with the name is how a comment calls the bot; a name in running text is
a mention, which wakes the bot all the same.

Which calls post a comment, and their bodies, come from
`no-unlinked-style-guide-citation.py`; a body it cannot read passes. There is
no override: a comment can always name the bot without its at-sign, and
`/review` can always be a comment of its own. Fails open on any parse trouble.

Writer rules: skills/ard/SKILL.md, memories/mention-triggers.md.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))

# No trailing boundary: the workflows test contains(body, name), so a longer
# name that begins with a bot's name wakes that bot too.
MENTION = re.compile(r"@(?:claude|antigravity|agy|jules)", re.I)
REVIEW_BODY = re.compile(r"/review(?:\s|$)")
REVIEW_LINE = re.compile(r"^[ \t]*/review[ \t]*$", re.M)
QUOTE_OR_COMMENT = re.compile(r"<!--.*?-->|^[ \t]*>[^\n]*$", re.S | re.M)

# The refusal texts live in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGES = os.path.join(HERE, "messages")
FALLBACK = {
    "review": ("[hook: no-misfired-bot-command] `/review` starts a review only as the first text "
               "of a comment. Post it as a comment of its own (ai-config#6438)."),
    "mention": ("[hook: no-misfired-bot-command] {names} anywhere in a comment wakes that bot, in "
                "code too. Write the name without its at-sign (ai-config#6421)."),
}


def deny_text(kind, names=""):
    """The refusal for `kind`, read from its file; FALLBACK if that is missing."""
    path = os.path.join(MESSAGES, f"no-misfired-bot-command-{kind}.md")
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip().replace("{names}", names)
    except OSError as exc:
        print(f"no-misfired-bot-command: cannot read {path} ({exc}); "
              "using the short refusal", file=sys.stderr)
        return FALLBACK[kind].replace("{names}", names)


def problem(body, code):
    """The refusal for one comment body, or None."""
    prose = code.sub(" ", QUOTE_OR_COMMENT.sub(" ", body))
    if REVIEW_LINE.search(prose) and not REVIEW_BODY.match(body):
        return deny_text("review")
    named = {name.lower() for name in MENTION.findall(body)}
    called = {name for name in named
              if re.search(r"^[ \t]*" + re.escape(name), prose, re.I | re.M)}
    if named - called:
        return deny_text("mention", ", ".join(f"`{name}`" for name in sorted(named - called)))
    return None


def denial(payload):
    from sibling import load_sibling
    posts = load_sibling(__file__, "no-unlinked-style-guide-citation.py")
    tool_input = payload.get("tool_input")
    if posts is None or not isinstance(tool_input, dict):
        return None
    tool = str(payload.get("tool_name") or "")
    if tool.lower() in posts.BASH_TOOLS:
        bodies = posts.bash_bodies(str(tool_input.get("command") or ""),
                                   str(payload.get("cwd") or os.getcwd()))
    elif posts.MCP_TOOL.search(tool):
        bodies = posts.strings(tool_input)
    else:
        return None
    return next(filter(None, (problem(body, posts.CODE) for body in bodies)), None)


def main() -> int:
    try:
        reason = denial(json.load(sys.stdin))
    except Exception as exc:
        print(f"no-misfired-bot-command: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    if reason:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())

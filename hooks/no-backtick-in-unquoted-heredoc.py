#!/usr/bin/env python3
"""PreToolUse: refuse a live backtick in the body of an unquoted heredoc.

With an unquoted delimiter (`<<EOF`) the shell expands the body, so a Markdown
code span in it runs as a command and leaves its output, usually nothing.
On 2026-09-04 that emptied every code span in 21 issue, PR and comment bodies
(ai-config#3230), the second time with the rule loaded.

Denies when a heredoc opens with an unquoted delimiter and its body holds a
backtick that no backslash escapes. The refusal can always be met: quote the
delimiter when the text is literal, escape the backtick, or write `$(...)`
when the substitution is meant, which does the same thing as backticks.
So there is no override.

What passes, by design:
  - `$VAR` and `$(...)`, which are how a wanted expansion is written;
  - an opener inside a quoted string or a comment, which opens nothing;
  - a heredoc with no closing line, whose body cannot be told from the rest;
  - a delimiter spelled in pieces (`E"O"F`), which RX_HEREDOC_OPEN misreads.

Fails open on any parse trouble.

Writer rule: memories/claude-code-bash-tool.md.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))

LIVE_BACKTICK = re.compile(r"(?<!\\)(?:\\\\)*`")


def inside_quotes(text):
    """Whether the shell is still in a quoted string or a comment after `text`.

    A `$(` inside double quotes starts a command of its own, so the opener in
    `"$(cat <<EOF` is live.
    """
    from shellcmd import RX_BRACE_EXPANSION
    stack = []
    i = 0
    while i < len(text):
        char, top = text[i], stack[-1] if stack else None
        if top == "'":
            if char == "'":
                stack.pop()
        elif char == "\\":
            i += 1
        elif text.startswith("$(", i):
            stack.append("(")
            i += 1
        elif char == '"':
            stack.pop() if top == '"' else stack.append('"')
        elif top == '"':
            pass
        elif text.startswith("$$", i):
            i += 1
        elif RX_BRACE_EXPANSION.match(text, i):
            stack.append("{")
            i += 1
        elif char == "}" and top == "{":
            stack.pop()
        elif char in "'(":
            stack.append(char)
        elif char == ")" and top == "(":
            stack.pop()
        elif char == "#" and top != "{" and (i == 0 or text[i - 1] in " \t\n;&|("):
            end = text.find("\n", i)
            if end == -1:
                return True
            i = end
        i += 1
    return bool(stack) and stack[-1] in "'\""


def live_span(command):
    """(delimiter, body line) for the first live backtick, or None."""
    from shellcmd import RX_HEREDOC_OPEN, heredoc_delimiter, heredoc_terminator
    outside = ""  # the command without its heredoc bodies
    pos = 0
    while True:
        end = command.find("\n", pos)
        if end == -1:
            return None
        line = command[pos:end + 1]
        openers = [m for m in RX_HEREDOC_OPEN.finditer(line)
                   if not inside_quotes(outside + line[:m.start()])]
        outside += line
        pos = end + 1
        for opener in openers:
            closer = heredoc_terminator(opener).search(command, pos)
            if closer is None:
                return None
            body = command[pos:closer.start()]
            unquoted = not opener.group(2) and "\\" not in opener.group(3)
            tick = LIVE_BACKTICK.search(body) if unquoted else None
            if tick:
                start = body.rfind("\n", 0, tick.end()) + 1
                return heredoc_delimiter(opener), body[start:].split("\n", 1)[0].strip()
            pos = min(closer.end() + 1, len(command))


def main() -> int:
    try:
        from tool_names import is_shell_tool, shell_command
        payload = json.load(sys.stdin)
        if not is_shell_tool(payload.get("tool_name")):
            return 0
        found = live_span(shell_command(payload.get("tool_input")))
    except Exception as exc:
        print(f"no-backtick-in-unquoted-heredoc: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    if found:
        word, line = found
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"[hook: no-backtick-in-unquoted-heredoc] The heredoc `<<{word}` is unquoted, so the "
                f"shell runs each backtick span in its body as a command:\n\n    {line[:200]}\n\n"
                f"Literal text: open it with `<<'{word}'`, or write the text with the Write tool and "
                "pass the path. A substitution you want: write `$(...)`. (ai-config#3230)")}},
            sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())

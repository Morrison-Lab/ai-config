#!/usr/bin/env python3
"""PreToolUse warning: a command that stops programs by name.

Rule: `memories/shell.md`, "Stop a process by its own handle, not by image name".
On 2026-10-03 a session ran `taskkill //F //IM python3.exe` to stop one server
it had started, on a machine where other sessions had python3 running too
(ai-config#4267).

It warns on four forms, in Bash or PowerShell:

  - `killall <name>`
  - `pkill <pattern>` with none of `-f`, `-P` and `-F`
  - `taskkill /IM <name>`, with one slash, two (Git Bash) or a hyphen
  - `Stop-Process -Name <name>`, and its alias `spps`

Why not deny: a deny would misfire on a name only this session uses (ai-config#4267),
and the command does not say what else the name matches.

Deliberate limits:
  - `pkill -f` passes: with a specific pattern it is the recorded fallback when
    no handle exists.
  - `Get-Process <name> | Stop-Process` and a `kill` of PIDs that `pgrep` or
    `pidof` found by name are not seen.
Fails open: trouble is named on stderr and warns of nothing.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from pwshcmd import pwsh_commands  # noqa: E402
from shellcmd import shell_c_expansions, simple_commands, strip_env  # noqa: E402

# The arguments that make each program stop by name, or that stop it from doing so.
BY_NAME = {"taskkill": re.compile(r"(?://?|-)im$", re.I),
           "stop-process": re.compile(r"-(?:n(?:a(?:me?)?)?|processname)(?::|$)", re.I)}
BY_NAME["spps"] = BY_NAME["stop-process"]
NOT_BY_NAME = {"killall": re.compile(r"-[lV]$|--(?:list|version|help)$"),
               # A flag, alone or after lowercase ones, but not a signal name such as -PIPE.
               "pkill": re.compile(r"-[a-z0-9]*[fFPV](?![A-Z])|--(?:full|parent|pidfile|version|help)\b")}
MESSAGE = (
    "[hook: warn-kill-by-name] `{command}` stops every program with that name, "
    "including ones that another session or the user started. "
    "Stop your own by its handle: `TaskStop` with the background task's id, "
    "or `kill` with the PID you saved at launch. "
    "If you have neither, list the matches first and check that each one is yours. "
    "Keep the command's output visible, so that a miss and an error can be told apart "
    "(memories/shell.md, ai-config#4267).")


def stops_by_name(argv):
    program = re.sub(r"\.exe$", "", re.split(r"[/\\]", argv[0])[-1].lower())
    if program in BY_NAME:
        return any(BY_NAME[program].match(arg) for arg in argv[1:])
    return program in NOT_BY_NAME and len(argv) > 1 and not any(
        NOT_BY_NAME[program].match(arg) for arg in argv[1:])


def commands(tool, text):
    if tool == "PowerShell":
        return pwsh_commands(text)
    return [strip_env(argv)[1] for line in shell_c_expansions(text)
            for argv in simple_commands(line) or []]


def main():
    try:
        payload = json.load(sys.stdin)
        text = (payload.get("tool_input") or {}).get("command") or ""
        found = next((argv for argv in commands(payload.get("tool_name"), text)
                      if argv and stops_by_name(argv)), None)
    except Exception as exc:
        print(f"warn-kill-by-name: not checked ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 0
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": MESSAGE.replace("{command}", " ".join(found)[:200])}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

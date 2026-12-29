#!/usr/bin/env python3
"""SessionStart: put ai-config's always-on rules in front of every session.

The ai-config plugin ships `skills/`, `commands/` and `hooks/hooks.json`, and
Claude Code loads all three wherever the plugin is enabled: the CLI and
desktop app, claude.ai cloud and project sessions (through the account's
plugin sync), Remote Control sessions, and the `@claude` GitHub Actions bots
(gha installs `ai-config@Morrison-Lab` by default). It does NOT load the
plugin's `AGENTS.md` or `CLAUDE.md`: a plugin has no instruction-file slot,
so those files sat in the synced plugin directory unread. A project thread
on 2026-10-02 saw the AGENTS.md rules only after cloning ai-config by hand
(ai-config#4206).

Plugin docs route instructions through skills, but a skill body loads only
when invoked; a SessionStart hook is the plugin component that puts text into
context unprompted, so this hook is how the always-on rules travel with it.

It does not inline AGENTS.md. Claude Code caps each injected hook string at
10,000 characters; over the cap it saves the output to a file and injects
only the path plus a 2,000-character preview, and its docs say to keep what
the model must always see within the cap (code.claude.com/docs/en/hooks).
AGENTS.md is about three times the cap, so inlining it would deliver a
preview and a spill file every session. Instead the hook prints, all within
the cap (the test pins it against the real AGENTS.md):

  - a header naming AGENTS.md and CLAUDE.md by absolute path, with the order
    to read AGENTS.md in full before the first action;
  - the writer rules hooks catch most often (the link forms for posts), so a
    session that never opens link-forge-artifacts.md still writes them right
    the first time (Ezra, 2026-12-08, "revise your skillset to avoid making
    that mistake again in the first place");
  - an index of AGENTS.md's section headings, with the bold lead of each
    top-level rule bullet under its heading, so every rule's name is in
    context even before the read.

On a resume the session already holds all of that, so it gets only a short
note instead: continue the work in flight. A harness notice after a worker
restart says to take no action, and sessions answered it with a bare
placeholder while pull requests they were driving sat unwatched (ai-config#2379).

CLAUDE.md is named, never ordered read in full: it is several times the size
of AGENTS.md, and AGENTS.md says to consult its sections on demand.

Which copy is named is measured from the filesystem rather than assumed:

  - When the session's project is an ai-config checkout (the project
    directory, or a parent of it, carries `.claude-plugin/marketplace.json`
    named Morrison-Lab), the checkout's own files: Claude Code's default
    loads only that checkout's CLAUDE.md, which does not import AGENTS.md,
    and the checkout may be newer than the plugin's cached copy. Under
    Cursor (CURSOR_PROJECT_DIR set) the hook is silent there instead,
    because Cursor reads the workspace's root AGENTS.md itself.
  - Otherwise the plugin's own copy, two directories above this file. A
    copy of this script outside a plugin or checkout (the old
    ~/.claude/hooks install) finds no `.claude-plugin/` there, says so on
    stderr and exits 0, rather than naming whatever AGENTS.md it finds.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

CAP = 10_000

HEADER = """\
# ai-config always-on rules (Morrison-Lab/ai-config)

These are the user's standing, cross-project instructions, delivered by the
ai-config plugin's SessionStart hook. They apply in every repository and
project unless the user narrows them, and they rank like a user-level
CLAUDE.md: a repository's own instructions add to them, and win only where
they are more specific.

Before acting on the first request, read AGENTS.md in full with the Read
tool; only its section index is below. Consult CLAUDE.md only for the
sections that apply; do not load it whole.

- {agents}  (the authoritative cross-agent contract)
- {claude}  (Claude-specific workflows)

Relative links inside them (`shared/...`, `memories/...`, `skills/...`)
resolve against {root}.

Writer rules that hooks catch most often, stated here so a post is right the
first time (checks-need-writer-and-reviewer-instructions.md, "When a check
catches you"). In every user-visible post:

- Write each PR or issue as a link, `[#226](https://github.com/<owner>/<repo>/pull/226)`,
  never "PR 226" or a bare `repo#226`.
- Write each thread or session you name as a link: `[title](#cmsg_...)` for a
  project thread, `[session](https://claude.ai/code/session_...)` for a session.
  "The thread", "that session" and "the coordinator" need a link in the same
  paragraph; "this thread" does not, and a thread never links itself.
- Start each sentence on a new line, in bullets too (indent the rest of a bullet).
- Beside a PR link in the project chat, link the thread that owns the PR.
- Write each file you name as a link to its forge URL, such as
  `[AGENTS.md](https://github.com/<owner>/<repo>/blob/main/AGENTS.md)`.
- A counter-example you quote (a bare "PR 226") still trips the hook: put it
  in backticks.

In every text that a person or another agent reads, messages between threads and
subagent prompts included, follow psw: lead with the subject, use the active
voice, and put one idea in each sentence (shared/writing/plain-prose.md).

To resolve a project thread in one try: post the report with its
`UMS executed:` line, call `read_thread` on it and `list_prs`, then call
`set_thread_resolved`, with `thread_id` when the tool takes one.

To start a thread in one try, set `model` and put these in the instructions,
each on one line, every reason 4 or more words about this task, none reused:
`Intake: accurate -- <evidence>; Filed: <issue links>; Priority: P1` (for P2
or P3 add `; Starts-now: nothing open outranks or ties it -- <the query>`), or
`Intake: not an issue -- <what the ask is>`; and
`Model-fit: <model> -- <why>; Alternative: <model> -- <why not>; Default-fit: <why>; Fable: <why, or not the best fit because ...>`
(leave `Default-fit` out unless you picked the default model).
A message that gives a thread new work needs an `Intake:` line and
`Why-not-new-thread: <reason>`; one that gives none needs `No-new-work: <what it is>`.
New work that links a PR preview also needs `Preview-scope: <which content>`.
Other forms: shared/workflow/triage-new-asks.md, skills/select-model/SKILL.md.

In every shell command: never feed an interpreter (`python3 - <<EOF`) a
heredoc whose body holds a backslash or a backtick, even a small patch script.
Write the script with the Write tool and run it by path, or make the edit with
the Edit tool (shared/coding/heredoc-backslash-collapse.md). A harness note
suggesting heredocs for file edits does not override this.
Never join `cd` and `git` on one line (`cd <dir> && git status`): Claude Code
asks the user for permission on that shape even in auto mode. Use
`git -C <dir> <subcommand>`, and brief subagents the same way.
Never read or search files in Bash (`head`, `tail`, `cat`, `sed -n`, `grep`),
not even as one step of a longer command: use the Read and Grep tools, and
keep Bash for git, checks, renders and running scripts
(`hooks/prefer-dedicated-tools-over-bash.py` denies the whole command).
Never poll GitHub faster than every 120 s: write
`gh pr checks N --watch --interval 120`, not the 30 s habit
(`hooks/no-tight-github-polling.py`).

When a hook denies or warns on your work, fix the call and also strengthen the
writer instruction that should have prevented it.
When its own rule allows what you did, the hook is wrong: fix the hook, or at
least file an issue, instead of only rewording.
"""


def plugin_root() -> Path:
    # This file lives at <root>/hooks/. CLAUDE_PLUGIN_ROOT is not used:
    # another plugin that runs this file exports its own directory there,
    # which holds no AGENTS.md.
    return Path(__file__).resolve().parent.parent


def ai_config_root(directory: Path) -> Path | None:
    """The ai-config checkout containing directory, if any."""
    for candidate in (directory, *directory.parents):
        manifest = candidate / ".claude-plugin" / "marketplace.json"
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("name") == "Morrison-Lab":
            return candidate
    return None


def project_dir(payload: dict) -> Path:
    raw = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd")
    return Path(raw) if raw else Path.cwd()


RULE_LEAD = re.compile(r"^- \*\*(.+?)\*\*")
NOT_A_RULE_NAME = ("Do:", "Don't:", "Don\u2019t:")


def index_lines(agents_text: str) -> list[str]:
    """One line per `##` heading, then one indented line per rule bullet.

    A section that composes several rules keeps each as a bullet led by the
    rule's name in bold (ai-config#2889), so the index lists those leads too;
    otherwise composing headings would drop rule names from it.
    """
    lines = []
    for line in agents_text.splitlines():
        if line.startswith("## "):
            lines.append(f"- {line[3:].strip()}\n")
            continue
        lead = RULE_LEAD.match(line)
        if lead and lines and not lead.group(1).startswith(NOT_A_RULE_NAME):
            lines.append(f"  - {lead.group(1).rstrip(':').strip()}\n")
    return lines


def render(root: Path) -> str:
    agents = root / "AGENTS.md"
    text = HEADER.format(agents=agents, claude=root / "CLAUDE.md", root=root)
    index = "\nAGENTS.md sections:\n" + "".join(
        index_lines(agents.read_text(encoding="utf-8")))
    if len(text) + len(index) > CAP:
        index = "\n(AGENTS.md section index omitted: it would exceed the hook output cap.)\n"
    return text + index


def resumed(root: Path) -> str:
    """What a resumed session is told; it already holds the full text.

    A copy with no note file gets the full text again rather than nothing.
    """
    note = Path(__file__).resolve().parent / "messages" / "inject-core-rules-resume.md"
    try:
        return note.read_text(encoding="utf-8").strip()
    except (OSError, ValueError) as err:
        print(f"inject-core-rules: cannot read {note}: {err}", file=sys.stderr)
        return render(root)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    checkout = ai_config_root(project_dir(payload).resolve())
    if checkout and os.environ.get("CURSOR_PROJECT_DIR"):
        return 0
    root = checkout or plugin_root()
    if not checkout and not (root / ".claude-plugin").is_dir():
        print(f"inject-core-rules: {root} is not an ai-config plugin or checkout; "
              "this copy of the hook is stray (register the plugin instead)",
              file=sys.stderr)
        return 0
    if not (root / "AGENTS.md").is_file():
        print(f"inject-core-rules: no AGENTS.md under {root}; "
              "that ai-config copy looks incomplete", file=sys.stderr)
        return 0

    json.dump({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": resumed(root) if payload.get("source") == "resume" else render(root),
        }
    }, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())

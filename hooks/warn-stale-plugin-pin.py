#!/usr/bin/env python3
"""SessionStart: warn when this session's ai-config plugin pin lags the marketplace or origin.

WHY THIS EXISTS (ai-config#2439)
--------------------------------
Claude Code runs a plugin's hooks from a per-scope PINNED cache snapshot,
`~/.claude/plugins/cache/<marketplace>/ai-config/<sha>/`, recorded in
`~/.claude/plugins/installed_plugins.json`. The pin does not advance when the
marketplace clone updates, so a merged hook fix can sit unrun for weeks:
measured 2026-08-27 (a project pin 25 days stale), 2026-09-21 (a merged guard
absent from every pin while the session made the exact mistake it guards),
and 2026-10-08 (a user pin of `6a4f97ebfc79` refusing pushes that main had
stopped refusing).

Nothing surfaced the lag. `shared/workflow/keep-checkouts-fresh.md` documents
the manual check and `scripts/check-hook-delivery.py` reports missing hooks,
but both run only when a session already suspects the cache. This hook runs
the comparison at every session start, where the remedy is cheapest.

WHAT IT COMPARES
----------------
Each `ai-config@<marketplace>` entry that applies to this session -- the
`user` scope, and any `project`/`local` scope whose `projectPath` is this
session's directory, an ancestor of it, or another checkout of its repository -- against the HEAD of the local
marketplace clone `~/.claude/plugins/marketplaces/<marketplace>`.

Project and local pins for OTHER folders are listed too, in a second
paragraph, compared with the clone only (`other_stale`), and pointed at
`scripts/update-plugin-pins.py`, which updates every pin from its own folder.
Without that paragraph a pin in a folder opened rarely is never reported.

When a main checkout and its linked worktrees each have a pin of one scope,
both lists leave out all but the first in the file, which is the one that
Claude Code loads and updates (`scripts/lib/plugin_pins.py`, ai-config#6742).

It also reads the tip of origin's default branch with one `git ls-remote`
in the clone (ai-config#5309 step 2; #3589, #3149). It does not fetch. The
clone advances only when the marketplace is updated, so in #3149 it was 51
commits behind origin, and a comparison with the clone alone called a pin
that matched it current. When origin answers, a pin that does not contain
origin's tip is reported even when it matches the clone or is ahead of it.
When origin does not answer in time (no network, no remote), the comparison
falls back to the clone and says so on stderr. All origin reads together get
at most 6 seconds, inside the hook's registered 10-second timeout
(AI_CONFIG_REMOTE_BUDGET overrides the 6, for tests).

Origin is not read for a user-scope pin in a cloud session
(CLAUDE_CODE_REMOTE=true) unless AI_CONFIG_NO_AUTO_REFRESH is set, because
there `refresh-stale-plugin-pin-cloud.py` updates the marketplace and the
user-scope pin at the same session start. That hook leaves project and local
pins alone, so origin is still read for those. AI_CONFIG_NO_REMOTE_CHECK=1
turns the origin read off everywhere.

Without an origin reading, a pin that is AHEAD of the clone (the clone, not
the pin, is behind) is not reported. A pin cannot warn about itself: this hook runs only from pins
that already contain it, so a pin that predates it stays silent until it is
updated once by hand.

It never blocks and always exits 0. A missing or unreadable record means
there is nothing to compare (no plugin install, or a non-Claude harness), and
that case is reported on stderr rather than as a warning.

`AI_CONFIG_PLUGINS_DIR` overrides `~/.claude/plugins` for tests.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from plugin_pins import enclosing_repository, repository, used_instead  # noqa: E402

PLUGIN = "ai-config"
DEFAULT_REMOTE_BUDGET = 6.0
UPDATER = Path(__file__).resolve().parent.parent / "scripts" / "update-plugin-pins.py"
_deadline: float | None = None


def plugins_dir() -> Path:
    override = os.environ.get("AI_CONFIG_PLUGINS_DIR")
    if override:
        return Path(override)
    return Path.home() / ".claude" / "plugins"


def session_dir(payload: dict) -> Path:
    for candidate in (payload.get("cwd"), os.environ.get("CLAUDE_PROJECT_DIR")):
        if candidate:
            return Path(candidate)
    return Path.cwd()


def applies(entry: dict, here: Path) -> bool:
    scope = entry.get("scope")
    if scope == "user":
        return True
    project = entry.get("projectPath")
    if scope not in ("project", "local") or not project:
        return False
    try:
        here.resolve().relative_to(Path(project).resolve())
    except ValueError:  # a worktree elsewhere still uses its main checkout's record
        return repository(Path(project)) == enclosing_repository(here)
    return True


def git(clone: Path, *args: str, quiet: bool = False,
        timeout: float = 5, silent_codes: tuple[int, ...] = ()) -> str | None:
    """Run git in the clone; None on failure.

    A failure is printed on stderr unless `quiet` is set or its exit code is
    in `silent_codes` (an expected "no" answer, such as exit 1 from
    `merge-base --is-ancestor`)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(clone), *args],
            capture_output=True, text=True, timeout=timeout,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.TimeoutExpired) as err:
        print(f"warn-stale-plugin-pin: git {' '.join(args)} in {clone}: {err}",
              file=sys.stderr)
        return None
    if out.returncode != 0:
        if not quiet and out.returncode not in silent_codes:
            print(f"warn-stale-plugin-pin: git {' '.join(args)} in {clone}: "
                  f"{out.stderr.strip()}", file=sys.stderr)
        return None
    return out.stdout.strip()


def pin_is_current(clone: Path, pin: str, head: str) -> bool:
    """True when the pin is HEAD, or HEAD is its ancestor (the clone lags)."""
    return head.startswith(pin) or is_ancestor(clone, head, pin)


def behind(clone: Path, pin: str, head: str) -> str:
    count = git(clone, "rev-list", "--count", f"{pin}..{head}", quiet=True)
    if count is None:
        return "an unknown number of commits (the pin is not in the clone)"
    return f"{count} commit(s)"


def remote_budget() -> float:
    raw = os.environ.get("AI_CONFIG_REMOTE_BUDGET")
    if not raw:
        return DEFAULT_REMOTE_BUDGET
    try:
        return float(raw)
    except ValueError:
        print(f"warn-stale-plugin-pin: AI_CONFIG_REMOTE_BUDGET={raw!r} is not "
              f"a number; using {DEFAULT_REMOTE_BUDGET}", file=sys.stderr)
        return DEFAULT_REMOTE_BUDGET


def refresh_covers(entry: dict) -> bool:
    """True when the cloud refresh hook updates this pin at session start."""
    return (os.environ.get("CLAUDE_CODE_REMOTE") == "true"
            and not os.environ.get("AI_CONFIG_NO_AUTO_REFRESH")
            and entry.get("scope") == "user")


def origin_tip(clone: Path) -> str | None:
    """The tip of origin's default branch, or None when it cannot be read."""
    global _deadline
    if _deadline is None:
        _deadline = time.monotonic() + remote_budget()
    remaining = min(5.0, _deadline - time.monotonic())
    if remaining <= 0.5:
        print(f"warn-stale-plugin-pin: no time left to read origin for "
              f"{clone}; compared with the local clone only", file=sys.stderr)
        return None
    out = git(clone, "ls-remote", "origin", "HEAD", timeout=remaining)
    if not out:
        print(f"warn-stale-plugin-pin: could not read origin's default branch "
              f"for {clone}; compared with the local clone only",
              file=sys.stderr)
        return None
    return out.split()[0]


def has_commit(clone: Path, rev: str) -> bool:
    """True when the clone holds `rev` as a commit."""
    return git(clone, "cat-file", "-e", f"{rev}^{{commit}}",
               quiet=True) is not None


def is_ancestor(clone: Path, older: str, newer: str) -> bool:
    """True when `older` is an ancestor of `newer` in the clone.

    A commit the clone does not hold is not an ancestor of anything in it:
    that is the expected case for origin's tip when the clone lags, so it
    is answered False without a message. `git cat-file -e` gives a missing
    commit and an unreadable one the same exit code, so both read as
    missing. Once both commits are found, any merge-base error other than
    its exit-1 "no" is printed."""
    if not (has_commit(clone, older) and has_commit(clone, newer)):
        return False
    return git(clone, "merge-base", "--is-ancestor", older, newer,
               silent_codes=(1,)) is not None


def clone_lags(clone: Path, head: str, tip: str | None) -> bool:
    """True when origin's tip is neither the clone's HEAD nor its ancestor."""
    if tip is None or head == tip:
        return False
    return not is_ancestor(clone, tip, head)


def other_stale(record: dict, here: Path, root: Path) -> list[str]:
    """Project and local pins for OTHER folders that lag the marketplace clone.

    They never load in this session, so `stale_lines` skips them, and they
    are reported only when a session starts in their own folder. A folder
    opened rarely keeps its pin for weeks: on 2026-12-09 a Mac carried nine
    project pins at one old commit while the user pin was current, and no
    session had said so. This lists them with no origin read (the budget
    belongs to the pins this session runs), compared with the clone only.
    """
    found = []
    plugins = record.get("plugins", {})
    if not isinstance(plugins, dict):
        return found
    for key, entries in sorted(plugins.items()):
        name, _, marketplace = key.partition("@")
        if name != PLUGIN or not marketplace or not isinstance(entries, list):
            continue
        clone = root / "marketplaces" / marketplace
        head = git(clone, "rev-parse", "HEAD", quiet=True)
        if head is None:
            continue
        for entry in entries:
            if (not isinstance(entry, dict) or entry.get("scope") == "user"
                    or applies(entry, here)
                    or used_instead(entry, entries)):
                continue
            pin = entry.get("gitCommitSha") or ""
            if pin and pin_is_current(clone, pin, head):
                continue
            project = entry.get("projectPath") or "?"
            gone = "" if Path(project).is_dir() else ", folder gone"
            found.append(f"{project} ({pin[:12] or 'no commit'}{gone})")
    return found


def stale_lines(record: dict, here: Path, root: Path) -> list[str]:
    lines = []
    plugins = record.get("plugins", {})
    if not isinstance(plugins, dict):
        print("warn-stale-plugin-pin: installed_plugins.json 'plugins' is "
              "not an object", file=sys.stderr)
        return lines
    for key, entries in sorted(plugins.items()):
        name, _, marketplace = key.partition("@")
        if name != PLUGIN or not marketplace or not isinstance(entries, list):
            continue
        clone = root / "marketplaces" / marketplace
        head = git(clone, "rev-parse", "HEAD", quiet=True)
        if head is None:
            print(f"warn-stale-plugin-pin: no git clone at {clone}; "
                  f"cannot compare {key}", file=sys.stderr)
            continue
        mine = [e for e in entries
                if isinstance(e, dict) and applies(e, here)
                and not used_instead(e, entries)]
        if not mine:
            continue
        remote = os.environ.get("AI_CONFIG_NO_REMOTE_CHECK") != "1"
        read = remote and not all(refresh_covers(e) for e in mine)
        origin = origin_tip(clone) if read else None
        for entry in mine:
            tip = None if refresh_covers(entry) else origin
            lagging = clone_lags(clone, head, tip)
            pin = entry.get("gitCommitSha") or ""
            has_tip = bool(pin and tip) and (tip.startswith(pin)
                                             or is_ancestor(clone, tip, pin))
            current = bool(pin) and pin_is_current(clone, pin, head)
            in_clone = bool(pin) and has_commit(clone, pin)
            if has_tip and (current or not in_clone):
                continue
            if current and not lagging:
                continue
            scope = entry.get("scope", "?")
            flag = "" if scope == "user" else f" --scope {scope}"
            where = entry.get("projectPath") or "user scope"
            shown = pin[:12] if pin else "no recorded commit"
            if current:
                relation = ("matching" if head.startswith(pin)
                            else "ahead of")
                state = (f"{relation} the marketplace clone at {head[:12]}, "
                         f"which has not been updated: origin's default "
                         f"branch is at {tip[:12]}. ")
            else:
                count = (behind(clone, pin, head) if pin
                         else "an unknown number of commits")
                state = (f"{count} behind the marketplace clone at "
                         f"{head[:12]}"
                         + (f", which itself lags origin at {tip[:12]}. "
                            if lagging else ". "))
            lines.append(
                f"- {key}, {scope} scope ({where}): pinned to {shown}, "
                + state
                + f"Run `claude plugin marketplace update {marketplace}`, then "
                f"`claude plugin update {key}{flag}`"
                + ("" if scope == "user" else " from that directory")
                + "."
            )
    return lines


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            payload = {}
    except (ValueError, OSError):
        payload = {}
    root = plugins_dir()
    path = root / "installed_plugins.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0
    except (OSError, ValueError) as err:
        print(f"warn-stale-plugin-pin: cannot read {path}: {err}",
              file=sys.stderr)
        return 0
    if not isinstance(record, dict):
        print(f"warn-stale-plugin-pin: {path} is not a JSON object",
              file=sys.stderr)
        return 0
    here = session_dir(payload)
    lines = stale_lines(record, here, root)
    others = other_stale(record, here, root)
    if not lines and not others:
        return 0
    parts = []
    if lines:
        parts.append(
            "STALE PLUGIN PIN (ai-config#2439): this session runs ai-config hooks "
            "from a cached snapshot older than the marketplace clone or its "
            "origin, so "
            "hook fixes merged since then are NOT running here. A guard that "
            "refuses something already fixed on main is most likely this, not a "
            "live bug.\n"
            + "\n".join(lines)
            + "\nRestart the session afterwards to load the new snapshot.")
    if others:
        parts.append(
            f"STALE PLUGIN PINS IN OTHER FOLDERS: {len(others)} project- or "
            "local-scope ai-config pin(s) on this machine lag the marketplace "
            "clone, and a session in that folder can load it: "
            + "; ".join(others)
            + ". Update them all now, without asking the user (Ezra, "
            "2026-12-08: \"always do that instead of asking me to\"): run "
            f"`python3 {UPDATER}`, "
            "which updates every ai-config pin from its own folder and "
            "reports folders that no longer exist without deleting them.")
    text = "\n\n".join(parts)
    json.dump({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": text,
        }
    }, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())

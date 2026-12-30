#!/usr/bin/env python3
"""Check that this repo's hooks are registered with the harness, and repair it.

The Claude Code plugin (`.claude-plugin/plugin.json`) is the supported path
on a fresh machine: its loader auto-discovers `hooks/hooks.json` at the
plugin root and registers every hook it names, no separate step needed.

This script covers the non-plugin path instead, and its `--fix` only ever
edits `settings.json` -- it does not place the hook *scripts* onto disk.
`bootstrap.sh` used to symlink `hooks/` into `~/.claude` for that, but no
longer does (see its header comment), so this path currently only helps on a
machine whose `~/.claude/hooks` already holds the scripts some other way
(by hand: the plugin is the replacement,
[#2352](https://github.com/Morrison-Lab/ai-config/issues/2352)).
Editing a user's harness config as a side effect of installing skills is a
separate concern from placing files, which is the same objection that kept
`git config --global fetch.prune` out of bootstrap (ai-config#901) -- so
registration stays explicit and opt-in here rather than automatic anywhere.

Why hooks at all, given the rules are already written down: each one here
mechanizes a rule that was violated in a session where it was loaded and
readable. The rule is consulted at read time; the violation happens at
composition time, in the closing paragraph of a long message, where no rule is
in view. Prose is necessary and demonstrably not sufficient -- see
ai-config#907 for the three worked cases.

Per `shared/principles/fail-fast.md` this always prints a count. A bare
"nothing to do" would otherwise mean either "all registered" or "examined
nothing", and the second is exactly what a wrong path or an unreadable
settings file produces.

## Statuses

  registered   the event names this hook's command -- it will run
  missing      the repo ships it; settings.json does not name it
  stale        settings.json names the script by a path that no longer exists
  outdated     a command this script wrote has the old form, or a shorter
               timeout than the repo's (ai-config#7496); a command written
               any other way reads as registered

Exit code is 0 when everything is registered, 1 otherwise, so it can gate CI.
`--fix` merges the missing entries in and brings the outdated ones up to date,
backing the file up first. That raises a timeout shortened by hand too; a
longer one, or none, stays. It never changes a command it did not write. It refuses to
register a hook whose script is not on disk, because that registration is
itself the outage described below.

A hook that an older manifest bound once per tool, and that this one binds
under a single name list, is reported as DOUBLED, since both groups would fire
it. `--fix` removes the narrower binding (ai-config#7232), also when only its
timeout is shorter than the repo's. A copy of a hook that the user edited in any
other way is never removed. It is listed as KEPT, and `--fix` does not add the
merged binding over one that is the only copy on some tool.

## `--check`

The statuses above are all keyed on `hooks/hooks.json`, so they can only speak
about hooks this repo ships, at the path this script would itself write. That
is the narrower of the two questions. `--check` asks the wider one: for every
hook the settings files actually register, does the path in its command
resolve?

It matters because an unresolvable path is not an inert guard. `python3` exits
2 on a file it cannot open, and exit 2 is the `PreToolUse` deny signal, so one
stale absolute path denies every tool call its matcher names -- and from inside
the session that is indistinguishable from the guard legitimately firing. See
[#2392](https://github.com/Morrison-Lab/ai-config/issues/2392) for the two
measured occurrences, the second of which lost `Bash` and `Write`/`Edit`
together and so had no self-repair path left.

`--check` exits 1 when any registered path is missing. A command whose path
interpolates a variable this process cannot expand (`${CLAUDE_PLUGIN_ROOT}` is
set by the plugin loader, not by the shell) is reported as skipped rather than
missing: not checkable here is not the same finding as not present.

`--check` also prints RETIRED for a hook this repo ships but `hooks/hooks.json`
no longer registers, when a settings file still does. Unregistering a hook here
does not reach a settings file, so the guard keeps firing there
(ai-config#7466). It is a notice and never changes the exit code, since binding
such a hook by hand can be deliberate.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from plugin_overlap import enabled_ai_config_plugins  # noqa: E402
from hook_list import read_hook_list  # noqa: E402
from hook_matcher import fast_path_names  # noqa: E402
import hook_paths as hp  # noqa: E402
from hook_paths import check_settings  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / "hooks" / "hooks.json"


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_HOME", Path.home() / ".claude"))


def load_manifest() -> list[dict]:
    """Flatten hooks/hooks.json (native plugin-hooks schema) to a flat entry list.

    The file is the native Claude Code plugin-hooks schema so the plugin loader
    reads it directly: ``hooks`` is an object keyed by event, each value a list
    of groups ``{matcher?, hooks: [{script, timeout, if?, ...}]}``. This
    reconstructs the flat ``{script, event, matcher?, timeout?, if?}`` entries
    the rest of this file consumes. Each hook entry preserves a ``script`` key
    precisely so this needs nothing from the plugin-only ``command`` field.
    """
    if not MANIFEST.is_file():
        sys.exit(f"FATAL: manifest not found at {MANIFEST}")
    try:
        data = read_hook_list(MANIFEST)
    except (OSError, ValueError) as exc:
        sys.exit(f"FATAL: the hook list at {MANIFEST} cannot be read: {exc}")
    hooks = data.get("hooks")
    if not isinstance(hooks, dict) or not hooks:
        sys.exit(f"FATAL: {MANIFEST} declares no hooks, or `hooks` is not the "
                 "native object-keyed-by-event schema")
    entries: list[dict] = []
    for event, groups in hooks.items():
        for group in groups:
            matcher = group.get("matcher")
            for hook in group.get("hooks", []):
                script = hook.get("script")
                if not script:
                    sys.exit(f"FATAL: a {event} hook entry in {MANIFEST} has no "
                             "`script` key; install-hooks.py needs it to build "
                             "the settings.json command.")
                entry = {"script": script, "event": event}
                if matcher:
                    entry["matcher"] = matcher
                if hook.get("timeout"):
                    entry["timeout"] = hook["timeout"]
                if hook.get("if"):
                    entry["if"] = hook["if"]
                entries.append(entry)
    if not entries:
        sys.exit(f"FATAL: {MANIFEST} declares no hooks")
    return entries


def load_settings(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        # a malformed settings.json silently disables EVERY setting in it, so
        # this must abort rather than be repaired blind
        sys.exit(f"FATAL: {path} is not valid JSON ({exc}). Fix it by hand "
                 "first -- a broken settings.json disables all of its settings.")


# The command prefix this script wrote before ai-config#5468, and the one it
# writes now. Without the flag, Windows decodes the payload in its ANSI
# code page, so the hook cannot parse it and fails open.
OLD_PYTHON = 'python3 "'
NEW_PYTHON = 'python3 -X utf8 "'


def command_for(entry: dict) -> str:
    """The command string as it appears in settings.json.

    Uses `$HOME/.claude` when that is where the hooks actually live, so the
    same settings.json works on every machine this repo is installed on. When
    CLAUDE_HOME points somewhere else, emit that literal path instead --
    writing `$HOME/.claude` there would register a command that does not exist.
    """
    default = Path.home() / ".claude"
    cdir = claude_dir()
    base = "$HOME/.claude" if cdir.resolve() == default.resolve() else str(cdir)
    rel = f'"{base}/hooks/{entry["script"]}"'
    return rel if entry["script"].endswith(".sh") else f"python3 -X utf8 {rel}"


def enabled_ai_config_plugin(settings: dict) -> str | None:
    """Return the name of an enabled ai-config plugin in this settings.json.

    The plugin loader reads `hooks/hooks.json` directly whenever the plugin is
    enabled, so registering the same hooks here as well double-registers every
    one: the two paths carry different command strings
    (`${CLAUDE_PLUGIN_ROOT}/...` vs `$HOME/.claude/...`), so Claude Code keeps
    both and each hook fires twice.

    Best-effort by design: this inspects only the settings.json this script
    reads, so it catches the common case (plugin enabled in the same file) and
    can miss a project-level enablement. It has no false positives. The
    matching itself lives in `scripts/lib/plugin_overlap.py`; the README
    caveat covers what this cannot see.
    """
    enabled = enabled_ai_config_plugins(settings)
    return enabled[0] if enabled else None


def is_ours(hook: dict, entry: dict) -> bool:
    """Whether the hook's command is one this script wrote for the entry.

    Another hook can hold the script's name, such as `my-<script>`. Its
    command and its timeout are not ours to change.
    """
    command = hook.get("command", "").replace(OLD_PYTHON, NEW_PYTHON, 1)
    return command == command_for(entry)


def find_entry(settings: dict, entry: dict) -> dict | None:
    """The hook that runs the entry's script: ours if there is one, else the first."""
    named = []
    for group in settings.get("hooks", {}).get(entry["event"], []):
        if entry.get("matcher") and group.get("matcher") != entry["matcher"]:
            continue
        for hook in group.get("hooks", []):
            if entry["script"] in hook.get("command", ""):
                named.append(hook)
    return next((hook for hook in named if is_ours(hook, entry)),
                named[0] if named else None)


def classify(settings: dict, entry: dict, hooks_dir: Path) -> str:
    found = find_entry(settings, entry)
    if found is None:
        return "missing"
    if not (hooks_dir / entry["script"]).exists():
        return "stale"
    old_command = found["command"].startswith(OLD_PYTHON)
    if is_ours(found, entry) and (old_command or short_timeout(found, entry)):
        return "outdated"
    return "registered"


def short_timeout(found: dict, entry: dict) -> bool:
    """Whether FOUND gives the hook less time than ENTRY does (ai-config#7496).

    A hook that times out lets the call through. A longer time, or none, is
    the user's own choice and stays. So does a timeout that is not a number,
    which Claude Code itself has to judge.
    """
    given = found.get("timeout")
    is_number = isinstance(given, (int, float)) and not isinstance(given, bool)
    return is_number and 0 < given < entry.get("timeout", 0)


def upgrade_entry(settings: dict, entry: dict) -> None:
    """Bring an entry an earlier version of this script wrote up to date.

    Only `classify`'s "outdated" entries come here, and those are all ours.
    """
    found = find_entry(settings, entry)
    found["command"] = command_for(entry)
    if short_timeout(found, entry):
        found["timeout"] = entry["timeout"]


def hook_for(entry: dict) -> dict:
    """The hook object this script writes for a manifest entry."""
    hook = {"type": "command", "command": command_for(entry)}
    if entry.get("if"):
        hook["if"] = entry["if"]
    if entry.get("timeout"):
        hook["timeout"] = entry["timeout"]
    return hook


def written_here(hook: dict, entry: dict) -> bool:
    """Whether this hook is one this script wrote for this entry, unedited.

    An older manifest may have given it a shorter timeout.
    """
    current = {**hook, "command":
               hook.get("command", "").replace(OLD_PYTHON, NEW_PYTHON, 1)}
    if short_timeout(hook, entry):
        current["timeout"] = entry["timeout"]
    return current == hook_for(entry)


def overlapping_bindings(settings: dict, entry: dict) -> list[tuple]:
    """(names, group, hook) for each binding of the script on the entry's tools."""
    event = entry["event"]
    wide = fast_path_names(entry.get("matcher") or "", event) or frozenset()
    found = []
    for group in settings.get("hooks", {}).get(event, []):
        names = wide & (fast_path_names(group.get("matcher") or "", event) or frozenset())
        found += [(names, group, hook) for hook in group.get("hooks", [])
                  if names and entry["script"] in hook.get("command", "")]
    return found


def user_copies(settings: dict, entry: dict, entries: list[dict]) -> tuple[list, set]:
    """The user's own copies of a hook that share a tool with another binding.

    Returns the (names, group, hook) triples to report, and the tools that
    only a user's copy covers. Adding the entry would fire the hook again on
    those tools, undoing an edit such as an `if` filter or a disabled stub.
    """
    siblings = [e for e in entries
                if (e["event"], e["script"]) == (entry["event"], entry["script"])]
    bound = overlapping_bindings(settings, entry)
    own = [b for b in bound if not any(written_here(b[2], e) for e in siblings)]
    ours = {name for b in bound if b not in own for name in b[0]}
    alone = {name for b in own for name in b[0]} - ours
    if len(bound) == 1 and bound[0][1].get("matcher") == entry.get("matcher"):
        return [], alone
    return own, alone


def superseded_bindings(settings: dict, entries: list[dict]) -> list[tuple]:
    """Bindings of a hook that a wider name list in the manifest replaces.

    The manifest once bound some hooks under one group per tool, and now binds
    them once under `Write|Edit|NotebookEdit` (ai-config#7232). The harness runs
    every matching group, so leaving the old ones would fire each hook twice.
    Only a hook this script wrote counts, under a matcher naming fewer of the
    same tools that the manifest no longer declares for that script. The wide
    group must hold this script's own hook too: a user's edited or disabled
    copy there does not cover the tools the old ones cover.
    Returns (group, hook, entry) triples, once per hook.
    """
    declared = {(e["event"], e["script"], e.get("matcher")) for e in entries}
    found, seen = [], set()
    for entry in entries:
        event, script = entry["event"], entry["script"]
        wide = fast_path_names(entry.get("matcher") or "", event)
        groups = settings.get("hooks", {}).get(event, [])
        if not wide or not any(written_here(hook, entry) for group in groups
                               if group.get("matcher") == entry["matcher"]
                               for hook in group.get("hooks", [])):
            continue
        for group in groups:
            matcher = group.get("matcher") or ""
            names = fast_path_names(matcher, event)
            if not names or not names < wide or (event, script, matcher) in declared:
                continue
            for hook in group.get("hooks", []):
                if written_here(hook, entry) and id(hook) not in seen:
                    seen.add(id(hook))
                    found.append((group, hook, entry))
    return found


def remove_superseded(settings: dict, entries: list[dict]) -> int:
    """Drop the superseded bindings, and any group that leaves empty."""
    found = superseded_bindings(settings, entries)
    for group, hook, entry in found:
        group["hooks"] = [h for h in group["hooks"] if h is not hook]
        if not group["hooks"]:
            groups = settings["hooks"][entry["event"]]
            groups[:] = [g for g in groups if g is not group]
        print(f"  removed {entry['script']} from the {group['matcher']} group; "
              f"the {entry['matcher']} group covers it")
    return len(found)


def report_user_copies(settings: dict, rows: list[tuple], copies: list[tuple]) -> int:
    """Print each user copy kept; return how many held entries leave a tool bare."""
    uncovered = 0
    for (entry, status), (_, own, _) in zip(rows, copies):
        for _, group, _ in own:
            print(f"  KEPT      your own copy of {entry['script']} under "
                  f"{group['matcher']}; another binding may fire on the same tools")
        if status != "held":
            continue
        covered = {n for names, _, _ in overlapping_bindings(settings, entry) for n in names}
        bare = fast_path_names(entry["matcher"], entry["event"]) - covered
        uncovered += bool(bare)
        print(f"            so the {entry['matcher']} binding is not added"
              + (f", and nothing covers {', '.join(sorted(bare))}" if bare else "")
              + ". Delete your copy and re-run with --fix to get it.")
    return uncovered


def add_entry(settings: dict, entry: dict) -> None:
    hook = hook_for(entry)
    groups = settings.setdefault("hooks", {}).setdefault(entry["event"], [])
    want_matcher = entry.get("matcher")
    for group in groups:
        if group.get("matcher") == want_matcher:
            group.setdefault("hooks", []).append(hook)   # preserve siblings
            return
    new = {"hooks": [hook]}
    if want_matcher:
        new["matcher"] = want_matcher
    groups.append(new)


def settings_files(cdir: Path) -> list[Path]:
    """The settings files the harness merges, in the order it reads them."""
    return [p for p in (cdir / "settings.json", cdir / "settings.local.json")
            if p.is_file()]


def check_interpreters(rows: list[dict]) -> int:
    """Run each distinct interpreter against a path it is registered with.

    Every check above this one is this process asking the filesystem a
    question. That is the wrong process: the harness spawns the hook command,
    and the interpreter *it* resolves may not see the same filesystem we do.
    On Windows a bare `python3` commonly resolves to the Microsoft Store App
    Execution Alias, which cannot read `%APPDATA%\\Claude` -- so every path
    above reports `ok` while every hook denies every tool call
    ([#3624](https://github.com/Morrison-Lab/ai-config/issues/3624)).

    Probes against a path that already resolved, so a `blind` verdict cannot
    be a missing file wearing a different label. One probe per distinct
    interpreter spelling rather than per hook: the answer is a property of the
    interpreter, and a hundred identical subprocesses would only be slower.

    **Every row lands in exactly one bucket, and every bucket is printed.** The
    accounting is the feature rather than the bookkeeping: an unreported row
    is one this check could not speak about while the closing line says
    everything is fine, which is the failure #3624 is a case of. Each
    unprobeable row carries *its own* reason -- a plugin-root path, a command
    naming no script, an interpreter `-c` cannot ask anything of -- because
    asserting one cause for all of them is the same error in miniature.

    Returns the number of interpreters observed **blind** -- and only those.
    `blind` is something this function watched happen: the interpreter ran,
    and reported a file that is right there as absent. Every other verdict
    means the probe reached no answer at all, and an absent answer is not a
    finding: `unlaunchable` in particular says only that the name did not
    resolve *here*, while the harness spawns hooks through its own shell --
    which is exactly the mismatch #3624 is about, so reading it backwards and
    failing the install would be the same error pointed the other way.
    """
    # A probe target must be a path that already resolved, and it need not come
    # from the row being explained: the question is what this interpreter can
    # see, not what it can see of one particular hook.
    representative: dict[str, str] = {}
    unprobeable: dict[tuple[str, str], str] = {}
    probeable_rows = 0
    unprobeable_rows = 0
    direct = 0
    already_failing = 0
    for row in rows:
        interp = hp.interpreter_token(row["command"])
        if not interp:
            # A `.sh` hook is registered as a bare quoted path and runs itself,
            # so there is no interpreter to ask. Counted, not dropped.
            direct += 1
            continue
        if row["status"] == "ok":
            probeable_rows += 1
            representative.setdefault(interp, row["path"])
        elif row["status"] == "skipped":
            reason = ("its script path expands only in the plugin loader, so "
                      "there is no path here to probe it against"
                      if row["path"] else
                      "this command names no script, so there is no path to "
                      "probe it against")
            unprobeable_rows += 1
            # Keyed by (interpreter, reason) rather than by interpreter alone.
            # `skipped` has two causes, so keying on the interpreter would keep
            # the first row's reason and silently print it over a second row
            # that does not share it -- which is the "one cause asserted for
            # all of them" error, moved from the string into the dict key.
            unprobeable.setdefault((interp, reason), row["command"])
        else:
            # `missing` is already a finding, reported above with its own
            # remedy. Counted here so the distribution stays whole.
            already_failing += 1

    verdicts = {i: hp.probe_interpreter(i, p)
                for i, p in representative.items()}
    # Counts only interpreters that actually answered. `unlaunchable`,
    # `timeout`, `unknown` and `skipped` produced no observation, and counting
    # them would defeat the reason this line exists -- a check that examined
    # nothing and a check that found nothing print the same absence otherwise.
    answered = sum(1 for v in verdicts.values() if v in ("ok", "blind"))
    blind = sorted(i for i, v in verdicts.items() if v == "blind")
    unanswered = {i: v for i, v in verdicts.items()
                  if v in ("unlaunchable", "timeout", "unknown")}
    not_python = sorted(i for i, v in verdicts.items() if v == "skipped")
    still_unprobed = {key: command for key, command in unprobeable.items()
                      if key[0] not in representative}

    print(f"  probed {answered} interpreter(s) against a hook path they are "
          "registered with")
    if answered and not blind:
        print("  every one of them could read it")

    for interp in blind:
        print()
        print(f"  BLIND    {interp}")
        print(f"           ran, and reported {representative[interp]} absent")
        print("           -- that file exists; the interpreter cannot see it.")

    for interp, verdict in sorted(unanswered.items()):
        label = {"unlaunchable": "NO EXEC", "timeout": "TIMEOUT",
                 "unknown": "UNKNOWN"}[verdict]
        detail = {
            "unlaunchable": "could not be launched from this process",
            "timeout": "launched, then did not answer before the deadline",
            "unknown": ("neither reported the file present nor reported it "
                        "absent"),
        }[verdict]
        print()
        print(f"  {label:<8} {interp}")
        print(f"           {detail}")

    for interp in not_python:
        print()
        print(f"  NOT PY   {interp}")
        print("           not a Python interpreter, so `-c` cannot ask it "
              "whether")
        print("           it can read a file; probe it by hand if its hooks "
              "are Python")

    for (interp, reason), command in sorted(still_unprobed.items()):
        print()
        print(f"  UNPROBED {interp}")
        print(f"           {command}")
        print(f"           {reason}")

    if blind:
        print()
        print("An interpreter that cannot read its own hook scripts is the")
        print("same outage as a missing path, and harder to see: every path")
        print("above resolves. On Windows this is the Microsoft Store")
        print("`python3` App Execution Alias -- turn it off under Settings >")
        print("Apps > Advanced app settings > App execution aliases, or put a")
        print("real Python ahead of WindowsApps on PATH. See ai-config#3624.")
    elif unanswered or not_python or still_unprobed:
        print()
        print("Not findings: the rows above reached no verdict, so they are")
        print("neither evidence of a working interpreter nor of a broken one.")

    # The distribution, in ROWS. An earlier version summed the per-interpreter
    # bucket sizes against `len(rows)` and so reported "3 of 81" on a healthy
    # install, because every hook sharing one `python3` spelling collapses to
    # one interpreter: the shortfall a dropped row would cause was invisible
    # against a baseline shortfall of 78. Counting rows against rows makes the
    # line mean something, and the mismatch branch below can then only fire on
    # a real bookkeeping bug.
    seen_rows = probeable_rows + unprobeable_rows + direct + already_failing
    print(f"  {len(rows)} registered command(s): {probeable_rows} probeable, "
          f"{unprobeable_rows} unprobeable, {direct} run a script directly, "
          f"{already_failing} already reported above")
    if seen_rows != len(rows):
        print(f"  WARNING: {len(rows) - seen_rows} registered command(s) fell "
              "into no bucket; this check cannot speak for them")
    return len(blind)


def drifted_copies(rows: list[dict], hooks_dir: Path = REPO / "hooks",
                   copy_dir: Path | None = None) -> list[dict]:
    """Registered scripts that are copies of a repo hook with other content.

    A copy in the user hooks directory (``<claude dir>/hooks``, where the
    retired symlink install and manual copies put them) that shares a repo
    hook's file name but not its bytes is a stale guard still firing
    (ai-config#3094). Only that directory is examined: a same-named script
    elsewhere, such as a project's own ``hooks/``, is not known to be a copy,
    and advising a refresh would overwrite it. A path resolving to the repo's
    own file is not a copy either.
    """
    copy_dir = (copy_dir or claude_dir() / "hooks").resolve()
    found = []
    for row in rows:
        if row["status"] != "ok" or not row["path"]:
            continue
        registered = Path(row["path"])
        if registered.resolve().parent != copy_dir:
            continue
        repo_copy = hooks_dir / registered.name
        if not repo_copy.is_file():
            continue
        if registered.resolve() == repo_copy.resolve():
            continue
        try:
            same = registered.read_bytes() == repo_copy.read_bytes()
        except OSError as exc:
            sys.exit(f"error: cannot compare {registered} with {repo_copy}: {exc}")
        if not same:
            found.append(dict(row, repo_copy=repo_copy))
    return found


def retired_registrations(rows: list[dict], shipped: set[str],
                          hooks_dir: Path = REPO / "hooks",
                          copy_dir: Path | None = None) -> list[dict]:
    """Registered repo hooks that the manifest no longer registers.

    ``shipped`` holds the script names in the manifest. A row counts when its
    script is this checkout's own file or sits in the user hooks directory
    under a repo hook's name, the same two places `drifted_copies` trusts.
    """
    copy_dir = (copy_dir or claude_dir() / "hooks").resolve()
    found = []
    for row in rows:
        if row["status"] != "ok" or not row["path"]:
            continue
        registered = Path(row["path"])
        repo_copy = hooks_dir / registered.name
        if registered.name in shipped or not repo_copy.is_file():
            continue
        resolved = registered.resolve()
        if resolved == repo_copy.resolve() or resolved.parent == copy_dir:
            found.append(row)
    return found


def check_registered_paths() -> int:
    """Report every registered hook whose script path does not resolve.

    Reads the settings files rather than the manifest, so it also sees hooks
    this repo does not ship -- which is the point: the outage is caused by the
    binding, whoever wrote it.
    """
    cdir = claude_dir()
    files = settings_files(cdir)
    if not files:
        print(f"FATAL: no settings.json or settings.local.json under {cdir}, "
              "so nothing is registered and every guard in this corpus is "
              "inert. This is the zero case, not a clean one.")
        return 1

    rows = []
    for path in files:
        for row in check_settings(load_settings(path)):
            row["settings"] = path
            rows.append(row)

    for row in rows:
        if row["status"] not in ("missing", "skipped"):
            continue
        where = f"{row['event']}/{row['matcher']}" if row["matcher"] else row["event"]
        if row["status"] == "missing":
            print(f"  MISSING  {row['path']}")
            print(f"           registered on {where} in {row['settings']}")
        elif row["status"] == "skipped":
            reason = "unexpandable variable" if row["path"] else "no script token found"
            print(f"  SKIPPED  {row['command']}")
            print(f"           registered on {where} in {row['settings']} ({reason})")

    drifted = drifted_copies(rows)
    for row in drifted:
        where = f"{row['event']}/{row['matcher']}" if row["matcher"] else row["event"]
        print(f"  DRIFTED  {row['path']}")
        print(f"           differs from {row['repo_copy']}; registered on {where} "
              f"in {row['settings']}")

    retired = retired_registrations(rows, {e["script"] for e in load_manifest()})
    for row in retired:
        where = f"{row['event']}/{row['matcher']}" if row["matcher"] else row["event"]
        print(f"  RETIRED  {row['path']}")
        print(f"           hooks/hooks.json no longer registers it; registered on "
              f"{where} in {row['settings']}")

    counts = {s: sum(1 for r in rows if r["status"] == s)
              for s in ("ok", "missing", "skipped")}
    print()
    print(f"examined {len(rows)} registered hook command(s) in "
          + ", ".join(str(p) for p in files))
    print(f"  ok={counts['ok']} missing={counts['missing']} "
          f"skipped={counts['skipped']} drifted={len(drifted)} "
          f"retired={len(retired)}")

    blind = check_interpreters(rows)

    if drifted:
        print()
        print("A drifted copy is the code that runs: a fix merged here is not in")
        print("force until the copy is refreshed from this checkout. Refresh it;")
        print("do not delete it, since the registration would then deny every")
        print("call its matcher names (ai-config#3094).")
    if retired:
        print()
        print("A retired hook still fires wherever a settings file names it.")
        print("Remove its entry from that file unless you bound it on purpose")
        print("(ai-config#7466).")
    if not counts["missing"] and not blind and not drifted:
        print()
        print("Every registered hook path resolves.")
        return 0
    if not counts["missing"]:
        return 1
    print()
    print("A registered path that does not resolve is not an inert guard:")
    print("python3 exits 2 on a file it cannot open, and exit 2 is the")
    print("PreToolUse deny signal, so each line above denies every tool call")
    print("its matcher names. Fix the install or drop the binding; see")
    print("ai-config#2392.")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fix", action="store_true",
                    help="register the missing hooks and update the outdated ones "
                         "(backs settings.json up first)")
    ap.add_argument("--check", action="store_true",
                    help="verify every registered hook path resolves, and exit "
                         "non-zero naming the ones that do not")
    ap.add_argument("--force", action="store_true",
                    help="with --fix, register the hooks even though an "
                         "ai-config plugin is enabled (every hook then fires "
                         "twice)")
    args = ap.parse_args()

    if args.check:
        return check_registered_paths()

    entries = load_manifest()
    cdir = claude_dir()
    settings_path = cdir / "settings.json"
    settings = load_settings(settings_path)
    if (plugin := enabled_ai_config_plugin(settings)):
        print(f"WARNING: the '{plugin}' plugin is enabled in {settings_path}; it\n"
              "  already loads these hooks directly. Registering them here too "
              "makes every\n  hook fire twice -- the plugin and settings.json "
              "paths carry different command\n  strings, so Claude Code keeps "
              "both. Use one path, not both (see README).\n")
        if args.fix and not args.force:
            print("REFUSING --fix: nothing was written. Pass --force to "
                  "register the hooks anyway (ai-config#3145).")
            return 2
    hooks_dir = cdir / "hooks"

    rows = [(e, classify(settings, e, hooks_dir)) for e in entries]
    copies = [(e, *user_copies(settings, e, entries)) for e in entries]
    rows = [(e, "held" if status == "missing" and alone else status)
            for (e, status), (_, _, alone) in zip(rows, copies)]
    width = max(len(e["script"]) for e in entries)
    for entry, status in rows:
        mark = {"registered": "ok", "missing": "MISSING", "stale": "STALE",
                "outdated": "OUTDATED", "held": "HELD"}[status]
        print(f"  {mark:<9} {entry['script']:<{width}}  {entry['event']}")

    counts = {s: sum(1 for _, st in rows if st == s)
              for s in ("registered", "missing", "stale", "outdated", "held")}
    print(f"\nexamined {len(rows)} hook(s) declared in hooks/hooks.json against "
          f"{settings_path}")
    print(f"  registered={counts['registered']} missing={counts['missing']} "
          f"stale={counts['stale']} outdated={counts['outdated']} held={counts['held']}")

    superseded = superseded_bindings(settings, entries)
    for group, _, entry in superseded:
        print(f"  DOUBLED   {entry['script']} is also bound under "
              f"{group['matcher']}, so it fires twice")
    uncovered = report_user_copies(settings, rows, copies)

    if not (counts["missing"] or counts["stale"] or counts["outdated"]
            or superseded or uncovered):
        print("\nAll hooks registered.")
        return 0

    if not args.fix:
        print("\nRe-run with --fix to register the missing hooks, "
              "add `-X utf8` or the longer timeout to the outdated ones, "
              "and remove the doubled ones.")
        print("Note --fix only edits settings.json and never places the "
              "scripts themselves. On a fresh machine, install the Claude "
              "Code plugin instead (it registers the full catalog with no "
              "separate step); this path only helps if ~/.claude/hooks "
              "already holds the scripts some other way.")
        return 1

    backup = settings_path.with_suffix(f".json.bak-{int(time.time())}")
    if settings_path.is_file():
        shutil.copy2(settings_path, backup)
        print(f"\nbacked up {settings_path} -> {backup}")
    else:
        settings_path.parent.mkdir(parents=True, exist_ok=True)

    added = 0
    for entry, status in rows:
        if status == "missing":
            script = hooks_dir / entry["script"]
            if not script.exists():
                print(f"  REFUSED {entry['script']} -- no script at {script}.")
                print("          Registering it would deny every tool call its "
                      "matcher names,")
                print("          since python3 exits 2 on a missing file and "
                      "exit 2 is the")
                print("          PreToolUse deny signal (#2392).")
                continue
            add_entry(settings, entry)
            added += 1
            print(f"  registered {entry['script']} on {entry['event']}")
        elif status == "outdated":
            upgrade_entry(settings, entry)
            print(f"  updated {entry['script']} on {entry['event']}")
        elif status == "stale":
            print(f"  STALE {entry['script']} names a path that does not exist "
                  "-- left alone; fix the install, not settings.json")

    remove_superseded(settings, entries)
    settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    print(f"\nadded {added} hook(s) to {settings_path}")
    print("Hooks connect at session start -- restart before expecting them to run.")
    # a stale entry is still broken after --fix, and --fix deliberately does not
    # touch it, so it must keep the exit code non-zero. Without the stale term
    # a stale-only run returns 0 == 0 and reports success over broken hooks --
    # the pass-path-equals-failure-path shape this file's own docstring cites.
    return 0 if added == counts["missing"] and counts["stale"] == 0 and not uncovered else 1


if __name__ == "__main__":
    sys.exit(main())

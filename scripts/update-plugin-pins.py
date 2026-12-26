#!/usr/bin/env python3
"""Update every ai-config plugin pin on this machine, each from its own folder.

Usage: update-plugin-pins.py [--dry-run] [--marketplace NAME]

Claude Code records one install per scope in
`~/.claude/plugins/installed_plugins.json`. A project-scope install loads in
place of the user-scope one inside its folder, and `claude plugin update`
moves only the pin of the scope it is given, for the folder it runs in. So
`claude plugin update ai-config@Morrison-Lab` from the home folder leaves
every project pin where it was: on 2026-12-09 a Mac had a current user pin
and ten project pins, nine of them at one old commit.

This script:

1. runs `claude plugin marketplace update <marketplace>` once;
2. for each `ai-config@<marketplace>` entry, runs
   `claude plugin update ai-config@<marketplace> --scope <scope>`
   with the entry's `projectPath` as the working directory (user scope runs
   from the home folder);
3. prints one line per entry: the scope, the folder, the pin before and
   after, or the error. A `projectPath` that no longer exists is reported as
   `gone` and skipped; nothing is deleted.

It exits 1 when any update failed, so a caller cannot read a partial run as
done. `--dry-run` prints the commands without running them.
`AI_CONFIG_PLUGINS_DIR` overrides `~/.claude/plugins` and `CLAUDE_BIN` the
`claude` executable, for tests.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PLUGIN = "ai-config"


def plugins_dir() -> Path:
    override = os.environ.get("AI_CONFIG_PLUGINS_DIR")
    return Path(override) if override else Path.home() / ".claude" / "plugins"


LATEST = re.compile(r"already at the latest version \(([0-9a-f]{7,40})\)")


def load_entries(marketplace: str) -> list[dict]:
    path = plugins_dir() / "installed_plugins.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    entries = record.get("plugins", {}).get(f"{PLUGIN}@{marketplace}", [])
    if not isinstance(entries, list):
        raise SystemExit(f"error: {path}: {PLUGIN}@{marketplace} is not a list")
    return [e for e in entries if isinstance(e, dict)]


def pins(marketplace: str) -> dict[tuple[str, str], str]:
    """(scope, projectPath) -> gitCommitSha, read fresh from the record."""
    return {(e.get("scope", "user"), e.get("projectPath") or ""):
            (e.get("gitCommitSha") or "")[:12]
            for e in load_entries(marketplace)}


def run(cmd: list[str], cwd: Path, dry: bool) -> tuple[bool, str]:
    if dry:
        return True, f"would run in {cwd}: {' '.join(cmd)}"
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                             timeout=300)
    except (OSError, subprocess.TimeoutExpired) as err:
        return False, str(err)
    text = (out.stdout + out.stderr).strip().splitlines()
    return out.returncode == 0, text[-1] if text else f"exit {out.returncode}"


def unmoved(pin: str, msg: str) -> bool:
    """True when `claude plugin update` says "already at the latest version (<sha>)" for another pin.

    Run in a worktree folder it can answer for a different install record, and the
    folder's own pin keeps loading the old snapshot (ai-config#6742).
    """
    latest = LATEST.search(msg)
    return bool(latest) and not pin.startswith(latest.group(1)) and not latest.group(1).startswith(pin)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--marketplace", default="Morrison-Lab")
    args = parser.parse_args(argv)
    claude = os.environ.get("CLAUDE_BIN", "claude")
    key = f"{PLUGIN}@{args.marketplace}"
    home = Path.home()

    ok, msg = run([claude, "plugin", "marketplace", "update", args.marketplace],
                  home, args.dry_run)
    print(f"marketplace  {'ok' if ok else 'FAILED'}  {msg}")
    all_ok = ok
    before = pins(args.marketplace)
    for scope, project in sorted(before):
        where = Path(project) if project else home
        label = f"{scope:<8} {project or '~ (user)'}"
        if scope != "user" and not where.is_dir():
            print(f"{label}  gone  pin {before[(scope, project)]} kept; folder no longer exists")
            continue
        cmd = [claude, "plugin", "update", key]
        if scope != "user":
            cmd += ["--scope", scope]
        ok, msg = run(cmd, where, args.dry_run)
        after = before[(scope, project)] if args.dry_run else pins(args.marketplace).get(
            (scope, project), "?")
        if ok and unmoved(after, msg):
            ok, msg = False, f"the pin did not move, and the update answered for another install record: {msg}"
        all_ok = all_ok and ok
        state = "ok" if ok else "FAILED"
        print(f"{label}  {state}  {before[(scope, project)]} -> {after}  ({msg})")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

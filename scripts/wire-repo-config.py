#!/usr/bin/env python3
"""Wire a repository so every agent that opens it finds ai-config's rules.

Usage: wire-repo-config.py [--check] [--enable-plugin] REPO_DIR [REPO_DIR ...]

User-level wiring (scripts/wire-user-config.py, run by bootstrap.sh, and the
claude.ai account plugin sync) covers the surfaces the user controls. A
repository also gets opened where neither reaches: a teammate's checkout,
Codex cloud, Copilot's coding agent, Jules, Cursor background agents. This
writes what those surfaces read from the repository itself (ai-config#4206):

  AGENTS.md              a marked block pointing every agent at ai-config's
                         AGENTS.md, appended to the repo's own file (or a new
                         file holding only the block).
  CLAUDE.md              the same block, when the repo has a CLAUDE.md that
                         does not import AGENTS.md: Claude Code reads only
                         CLAUDE.md when one exists.
  .claude/settings.json  registers the Morrison-Lab marketplace, so Claude
                         Code offers the plugin to anyone who trusts the repo,
                         with `autoUpdate: true`, so the project-scope copy a
                         clone installs keeps up with main (third-party
                         marketplaces do not auto-update by default). An
                         `autoUpdate` already set either way is kept.
  .Rbuildignore          in an R package (a DESCRIPTION at the root), anchored
                         entries for the top-level paths above, so
                         `R CMD check` raises no NOTE about them
                         (non-standard top-level files, hidden directories).
                         Existing patterns that already match a path are kept
                         and nothing is added for it.

The plugin itself is enabled in the repo only with `--enable-plugin`. Where
the account sync or a user-level enable already loads it, a second,
project-enabled copy fires every hook twice -- the case wire-user-config.py
refuses -- so a repo opts in only when its sessions are known to lack both.

Every merge keeps what is there. An existing marketplace entry is kept, an
`ai-config@*` entry already in `enabledPlugins` is the repo's own choice, and
a block is replaced in place between its markers rather than duplicated (an
unterminated block is an error, not a second copy). ai-config itself, or any
directory inside it, is refused, since it loads its own files.

It also reports, but does not write, a missing gha review pair: a workflow
calling `Morrison-Lab/gha`'s `claude.yml` and one calling its
`claude-code-review.yml`. A repo without them has no automated reviewer, so
its PRs stall or get routed around (ai-config#6537). The callers carry
repo-specific inputs, so add them by the `configure-repo` skill's step 3, not
from a template here. A missing pair counts as unwired.

It also reports, but does not change, a wired file that the repo's own
.gitignore hides: a plain `git add -A` leaves such a file out of the commit
(ai-config#4252). The report prints the `git add -f` that adds it, and the file
counts as unwired until git tracks it.

In an R package whose CI checks the version, it prints what that check wants
(ai-config#4239) and leaves DESCRIPTION and NEWS alone. The two kinds of check
want opposite things: gha's `version-check.yml` fails a PR that changes the
version, and older per-repo checks fail one that does not.

`--check` writes nothing and exits 1 when any repo is unwired.
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from ai_config_wiring import (  # noqa: E402
    MARKETPLACE, PLUGIN, ensure_auto_update, is_ai_config, splice_block)
from fences import strip_fences  # noqa: E402
from plugin_overlap import ai_config_entries  # noqa: E402

BEGIN = "<!-- ai-config:begin (managed by Morrison-Lab/ai-config scripts/wire-repo-config.py) -->"
END = "<!-- ai-config:end -->"
BLOCK = f"""{BEGIN}
## Cross-project agent rules (ai-config)

This repository follows the maintainer's cross-project agent rules in
[Morrison-Lab/ai-config](https://github.com/Morrison-Lab/ai-config).
If your harness has not already loaded them (Claude Code loads them through
the ai-config plugin), read
[AGENTS.md](https://github.com/Morrison-Lab/ai-config/blob/main/AGENTS.md)
before starting work, and follow it alongside this file.
This file's own instructions add to those rules, and win only where they are
more specific.

Also follow [*Principles of Scientific Computing*](https://morrison-lab.github.io/psc/)
(source: <https://github.com/Morrison-Lab/psc>) for code and, for prose,
[*Principles of Scientific Writing*](https://morrison-lab.github.io/psw/)
(source: <https://github.com/Morrison-Lab/psw>).
{END}
"""


# A Claude Code import: `@AGENTS.md` or `@./AGENTS.md` at the start of a line
# (an import inside a code span or fence is not read as one, so fenced
# blocks are stripped before matching).
IMPORTS_AGENTS = re.compile(r"^@(?:\./)?AGENTS\.md\s*$", re.MULTILINE)


def load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise SystemExit(f"error: {path} is not valid JSON: {err}")
    if not isinstance(settings, dict):
        raise SystemExit(f"error: {path} is not a JSON object")
    return settings


def settings_change(repo: Path, enable_plugin: bool) -> tuple[str, dict | None]:
    """(message, new settings or None when nothing to write)."""
    settings = load_settings(repo / ".claude" / "settings.json")
    markets = settings.get("extraKnownMarketplaces")
    if markets is not None and not isinstance(markets, dict):
        raise SystemExit("error: extraKnownMarketplaces is not a JSON object")
    explicit = ai_config_entries(settings)
    want_market = MARKETPLACE not in (markets or {})
    entry = (markets or {}).get(MARKETPLACE)
    want_auto = not want_market and isinstance(entry, dict) and "autoUpdate" not in entry
    want_plugin = enable_plugin and not explicit
    if not want_market and not want_auto and not want_plugin:
        state = ", ".join(f"{k}={v}" for k, v in sorted(explicit.items())) or "not enabled here"
        return f"ok    .claude/settings.json registers {MARKETPLACE} (plugin: {state})", None
    done = []
    if want_market or want_auto:
        try:
            ensure_auto_update(settings.setdefault("extraKnownMarketplaces", {}))
        except ValueError as err:
            raise SystemExit(f"error: {err}")
        done.append(f"register {MARKETPLACE} with autoUpdate" if want_market
                    else f"turn on autoUpdate for {MARKETPLACE}")
    if want_plugin:
        enabled = settings.get("enabledPlugins")
        if enabled is not None and not isinstance(enabled, dict):
            raise SystemExit("error: enabledPlugins is not a JSON object")
        settings.setdefault("enabledPlugins", {})[PLUGIN] = True
        done.append(f"enable {PLUGIN}")
    return f"write .claude/settings.json: {', '.join(done)}", settings


def block_change(repo: Path, name: str) -> tuple[str, str | None]:
    path = repo / name
    current = path.read_text(encoding="utf-8") if path.exists() else ""
    if BLOCK in current:
        return f"ok    {name} already points at ai-config", None
    # An unclosed fence runs to end of file (CommonMark), so swallow it too.
    outside_code = strip_fences(current, swallow_unclosed=True)
    if name == "CLAUDE.md" and (not current or IMPORTS_AGENTS.search(outside_code)):
        return f"ok    {name} absent or imports AGENTS.md; nothing to add", None
    try:
        updated = splice_block(current, BLOCK, BEGIN, END)
    except ValueError as err:
        raise SystemExit(f"error: {path}: {err}")
    verb = "refresh" if BEGIN in current else ("new file with" if not current else "append")
    return f"write {name}: {verb} the ai-config block", updated


# Top-level paths this script writes or appends to; an R package must keep them
# out of its build, or R CMD check reports them as non-standard files.
WIRED_PATHS = ("AGENTS.md", "CLAUDE.md", ".claude")


def rbuildignore_matches(patterns: list[str], path: str) -> bool:
    """True when an .Rbuildignore pattern excludes `path`.

    R reads each non-empty line, untrimmed, as a Perl regex matched
    case-insensitively against the path relative to the package root
    (`tools:::inRbuildignore`). Python's `re` stands in for PCRE; anchors,
    escapes and character classes, which is what .Rbuildignore files use,
    behave the same in both. A pattern `re` cannot compile (a syntax error,
    an oversized repeat, runaway nesting) is skipped rather
    than treated as a match, so it can cost a redundant entry, never a
    missing one.
    """
    for pattern in patterns:
        try:
            if re.search(pattern, path, re.IGNORECASE):
                return True
        except (re.error, OverflowError, RecursionError):
            continue
    return False


def rbuildignore_change(repo: Path, will_exist: set[str]) -> tuple[str, str | None]:
    """Anchored entries for the wired paths an R package does not yet ignore."""
    if not (repo / "DESCRIPTION").is_file():
        return "ok    .Rbuildignore not needed (no DESCRIPTION)", None
    path = repo / ".Rbuildignore"
    try:
        # newline="" keeps CRLF files as they are, so only new lines change.
        current = ""
        if path.exists():
            with path.open(encoding="utf-8", newline="") as f:
                current = f.read()
    except UnicodeDecodeError as err:
        raise SystemExit(f"error: {path} is not UTF-8: {err}")
    # Like R: drop empty lines only; a space is part of the pattern.
    # readLines splits on LF, CRLF and CR only, unlike str.splitlines().
    patterns = [line for line in re.split(r"\r\n|\r|\n", current) if line]
    missing = [name for name in WIRED_PATHS
               if name in will_exist and not rbuildignore_matches(patterns, name)]
    if not missing:
        return "ok    .Rbuildignore already excludes the wired files", None
    eol = re.search(r"\r\n|\r|\n", current)
    eol = eol.group() if eol else "\n"
    sep = "" if not current or current.endswith(("\n", "\r")) else eol
    added = "".join(f"^{re.escape(name)}${eol}" for name in missing)
    return f"write .Rbuildignore: exclude {', '.join(missing)}", current + sep + added


REVIEW_CALLERS = ("claude.yml", "claude-code-review.yml")


def ci_text(repo: Path) -> str:
    """Every GitHub workflow and the GitLab CI file, without comment lines."""
    paths = sorted((repo / ".github" / "workflows").glob("*.y*ml"))
    paths += [p for p in [repo / ".gitlab-ci.yml"] if p.is_file()]
    lines = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in paths)
    return "\n".join(ln for ln in lines.splitlines() if not ln.lstrip().startswith("#"))


def version_gate_note(repo: Path) -> str | None:
    """What an R package's version check wants from the wiring PR, or None."""
    if not (repo / "DESCRIPTION").is_file():
        return None
    text = ci_text(repo)
    if "Morrison-Lab/gha/.github/workflows/version-check.yml@" in text:
        return ("note  gha's version-check fails a PR that changes the version: "
                "leave Version in DESCRIPTION alone")
    if re.search(r"version[-_. ]check", text, re.IGNORECASE):
        return ("note  CI checks the package version: read that job, and if it wants a "
                "bump, raise Version in DESCRIPTION and add a NEWS bullet that copies "
                "the file's own heading, marker and spacing")
    return None


def missing_review_callers(repo: Path) -> list[str]:
    """The gha review workflows no file in .github/workflows calls."""
    calls = ci_text(repo)
    return [name for name in REVIEW_CALLERS
            if f"Morrison-Lab/gha/.github/workflows/{name}@" not in calls]


def hidden_by_gitignore(repo: Path, names: list[str]) -> list[str]:
    """The names git ignores and does not track. None outside a git checkout."""
    if not any((p / ".git").exists() for p in (repo.resolve(), *repo.resolve().parents)):
        return []
    # check-ignore leaves tracked files out unless it gets --no-index:
    # https://git-scm.com/docs/git-check-ignore#_description
    result = subprocess.run(["git", "-C", str(repo), "check-ignore", "--", *names],
                            capture_output=True, encoding="utf-8")
    if result.returncode not in (0, 1):  # 1 means that no name is ignored
        raise SystemExit(f"error: git check-ignore failed in {repo}: {result.stderr.strip()}")
    return result.stdout.splitlines()


def wire(repo: Path, check: bool, enable_plugin: bool) -> bool:
    """Wire one repo. Returns True when it was already fully wired."""
    if is_ai_config(repo.resolve()):
        print(f"{repo}: skip  ai-config loads its own rules")
        return True
    settings_msg, settings = settings_change(repo, enable_plugin)
    docs = [block_change(repo, name) for name in ("AGENTS.md", "CLAUDE.md")]
    will_exist = {name for name, (_, text) in zip(("AGENTS.md", "CLAUDE.md"), docs)
                  if text is not None or (repo / name).exists()}
    if settings is not None or (repo / ".claude").exists():
        will_exist.add(".claude")
    ignore_msg, ignore = rbuildignore_change(repo, will_exist)
    for msg in (settings_msg, *(m for m, _ in docs), ignore_msg):
        if check and msg.startswith("write"):
            msg = "todo" + msg[len("write"):]
        print(f"{repo}: {msg}")
    missing = missing_review_callers(repo)
    if missing:
        print(f"{repo}: todo  add gha review callers for {', '.join(missing)} "
              "(skills/configure-repo step 3; not written here)")
    wired = [".claude/settings.json"]
    for name, (_, text) in zip(("AGENTS.md", "CLAUDE.md"), docs):
        if text is not None or ((repo / name).exists() and BEGIN in (repo / name).read_text(encoding="utf-8")):
            wired.append(name)
    if (repo / "DESCRIPTION").exists():
        wired.append(".Rbuildignore")
    hidden = hidden_by_gitignore(repo, wired)
    if hidden:
        print(f"{repo}: todo  .gitignore hides {', '.join(hidden)}; "
              f"run: git -C {shlex.quote(str(repo))} add -f {' '.join(hidden)}")
    already_wired = (settings is None and ignore is None and not missing and not hidden
                     and all(text is None for _, text in docs))
    note = version_gate_note(repo)
    if note and not already_wired:
        print(f"{repo}: {note}")
    if check:
        return already_wired
    if settings is not None:
        path = repo / ".claude" / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    for name, (_, text) in zip(("AGENTS.md", "CLAUDE.md"), docs):
        if text is not None:
            (repo / name).write_text(text, encoding="utf-8")
    if ignore is not None:
        with (repo / ".Rbuildignore").open("w", encoding="utf-8", newline="") as f:
            f.write(ignore)
    return already_wired


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="report only; exit 1 when any repo is unwired")
    parser.add_argument("--enable-plugin", action="store_true",
                        help="also enable ai-config@Morrison-Lab in the repo's settings")
    parser.add_argument("repos", nargs="+", type=Path)
    args = parser.parse_args(argv)
    all_wired = True
    for repo in args.repos:
        if not repo.is_dir():
            raise SystemExit(f"error: {repo} is not a directory")
        all_wired = wire(repo, args.check, args.enable_plugin) and all_wired
    return 1 if args.check and not all_wired else 0


if __name__ == "__main__":
    sys.exit(main())

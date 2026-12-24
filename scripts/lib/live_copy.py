#!/usr/bin/env python3
"""A copy of ai-config's `main` that a running cloud session keeps current (ai-config#6401).

Claude Code loads a plugin once, at session start, and a cloud project thread
lives for days, so a hook or checker fix that merges meanwhile never reaches it.
On 2026-12-22 a thread's account-synced copy was six days old.

The copy lives in `~/.claude/ai-config-live/`, never under `~/.claude/plugins/`:
the platform owns that directory, and overwriting it was the strongest suspect
when cloud threads stopped starting (ai-config#6720).

    repo.git/           a bare, depth-1 clone
    snapshots/<sha>/    one read-only tree per commit; the newest KEEP stay
    current             a link to the newest snapshot, swapped in one step
    state.json          {"sha": ..., "checked_at": <epoch seconds>}
    use/<copy>          which snapshot is newer than that loaded copy, for hooks/_live.py
    tried               touched before each read of origin, so a failing one waits too
    last-error          why the last read failed; absent when it worked

`refresh()` updates it. `newer_than(root)` names the snapshot that should stand
in for the plugin copy at ROOT, and `rerun_from_newer()` lets a script hand its
run to that snapshot. A checkout, a worktree or any other ROOT outside
`~/.claude/plugins/` is never replaced.

AI_CONFIG_NO_LIVE_COPY=1 turns all of it off. AI_CONFIG_LIVE_DIR,
AI_CONFIG_LIVE_URL and AI_CONFIG_PLUGINS_DIR override the locations, for tests.
"""
from __future__ import annotations

import argparse
import contextlib
import filecmp
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

URL = "https://github.com/Morrison-Lab/ai-config"
MAX_AGE = 300  # seconds between two reads of origin
KEEP = 3  # snapshots kept, so a run that started on an older one can finish
MAX_PACKS = 30  # fetched packs kept in repo.git before it is cloned afresh
# What a session runs or reads first; a difference here is what makes a copy newer.
COMPARED = ("AGENTS.md", "hooks", "scripts")
SHA = re.compile(r"\A[0-9a-f]{40}\Z")
RERUN_GUARD = "AI_CONFIG_LIVE_RERUN"


def live_dir() -> Path:
    override = os.environ.get("AI_CONFIG_LIVE_DIR")
    return Path(override) if override else Path.home() / ".claude" / "ai-config-live"


def _plugins_dir() -> Path:
    override = os.environ.get("AI_CONFIG_PLUGINS_DIR")
    return Path(override) if override else Path.home() / ".claude" / "plugins"


def off() -> bool:
    return bool(os.environ.get("AI_CONFIG_NO_LIVE_COPY"))


def state() -> dict:
    """The recorded state, or {} when there is none that can be read."""
    try:
        data = json.loads((live_dir() / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    good = (isinstance(data, dict) and SHA.match(str(data.get("sha")))
            and isinstance(data.get("checked_at"), (int, float)))
    return data if good else {}


def is_plugin_copy(root: Path) -> bool:
    """True when ROOT is a copy Claude Code loaded: synced, or a cache snapshot."""
    plugins = _plugins_dir().resolve()
    root = Path(root).resolve()
    return any(plugins / kind in root.parents for kind in ("synced", "cache"))


def _files(root: Path) -> set[Path]:
    """The compared files under ROOT, relative to it, without bytecode."""
    found = set()
    for name in COMPARED:
        top = root / name
        for path in [top] if top.is_file() else top.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                found.add(path.relative_to(root))
    return found


def _same(one: Path, other: Path) -> bool:
    names = _files(one)
    return names == _files(other) and all(
        filecmp.cmp(one / name, other / name, shallow=False) for name in names)


def newer_than(root: Path) -> Path | None:
    """The live snapshot to use instead of the plugin copy at ROOT, or None.

    `main` only moves forward, so a snapshot of what origin held after ROOT was
    written is at least as new as ROOT, and newer when their files differ.
    `.claude-plugin` dates ROOT, since no run writes there.
    """
    known = state()
    if off() or not known or not is_plugin_copy(root):
        return None
    snapshot = live_dir() / "snapshots" / known["sha"]
    try:
        written = (Path(root) / ".claude-plugin").stat().st_mtime
    except OSError:
        return None
    if known["checked_at"] <= written or not (snapshot / "hooks" / "hooks.json").is_file():
        return None
    return None if _same(Path(root), snapshot) else snapshot


def _note(root: Path) -> Path:
    return live_dir() / "use" / str(Path(root).resolve()).replace(os.sep, "-")


def note_newer(root: Path) -> None:
    """Record for hooks/_live.py which snapshot is newer than the plugin copy at ROOT.

    Comparing the copies takes about a tenth of a second, too long to repeat in
    every hook, so the background refresh does it once.
    """
    note = _note(root)
    snapshot = newer_than(root)
    if snapshot is None:
        note.unlink(missing_ok=True)
        return
    note.parent.mkdir(parents=True, exist_ok=True)
    temporary = note.with_name(f"{note.name}.{os.getpid()}")
    written = (Path(root) / ".claude-plugin").stat().st_mtime
    temporary.write_text(json.dumps({"sha": snapshot.name, "written": written}), encoding="utf-8")
    os.replace(temporary, note)


def rerun_from_newer(script: str) -> None:
    """Replace this process with SCRIPT's copy in the newer snapshot, if there is one.

    Says so on stderr, so a verdict that differs from the last run's is explained.
    """
    path = Path(script).resolve()
    root = path.parent.parent
    try:
        snapshot = None if os.environ.get(RERUN_GUARD) else newer_than(root)
    except OSError as exc:  # not the script's own failure, so not its exit code
        print(f"NOTE: live copy not read ({exc}); running the loaded {path.name}", file=sys.stderr)
        return
    target = snapshot and snapshot / path.relative_to(root)
    if not target or not target.is_file():
        return
    print(f"NOTE: running {path.name} from ai-config main at {snapshot.name[:12]}, "
          f"since the plugin copy this session loaded is older (ai-config#6401)",
          file=sys.stderr, flush=True)
    env = dict(os.environ, **{RERUN_GUARD: "1"})
    os.execve(sys.executable, [sys.executable, str(target), *sys.argv[1:]], env)


def _git(*args: str, timeout: int = 60) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(name, None)
    done = subprocess.run(["git", *args], check=True, capture_output=True, text=True,
                          timeout=timeout, env=env)
    return done.stdout


def _fetch(url: str, sha: str) -> Path:
    """Write SHA's tree to snapshots/SHA and return it."""
    base = live_dir()
    target = base / "snapshots" / sha
    if target.is_dir():
        return target
    repo = base / "repo.git"
    if not (repo / "HEAD").is_file():
        _git("init", "--quiet", "--bare", str(repo))
    # `safe.bareRepository=explicit` refuses a bare repository named with `-C`.
    _git("--git-dir", str(repo), "fetch", "--quiet", "--depth=1", "--no-tags", url, sha,
         timeout=120)
    target.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="new-", dir=base))
    try:
        _git("--git-dir", str(repo), "archive", f"--output={work / 'tree.tar'}", sha)
        with tarfile.open(work / "tree.tar") as tar:
            tar.extractall(work / "tree", filter="data")
        # A tree without a readable hook list is not a usable plugin copy.
        json.loads((work / "tree" / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        checked = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("snapshot_check.py")),
             str(work / "tree")], capture_output=True, text=True, timeout=60, cwd=work)
        if checked.returncode != 0:
            raise RuntimeError(f"{sha[:12]} not used: {checked.stdout}{checked.stderr}")
        os.replace(work / "tree", target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return target


def _write_state(sha: str, checked_at: float) -> None:
    base = live_dir()
    temporary = base / f"state.{os.getpid()}"
    temporary.write_text(json.dumps({"sha": sha, "checked_at": checked_at}), encoding="utf-8")
    os.replace(temporary, base / "state.json")


def _point_current_at(target: Path) -> None:
    link = live_dir() / f"current.{os.getpid()}"
    link.symlink_to(target)
    os.replace(link, live_dir() / "current")


def _prune(sha: str) -> None:
    snapshots = [p for p in (live_dir() / "snapshots").iterdir() if p.name != sha]
    snapshots.sort(key=lambda p: p.stat().st_ctime, reverse=True)
    for old in snapshots[KEEP - 1:]:
        shutil.rmtree(old, ignore_errors=True)


def _clean() -> None:
    """Remove what a killed refresh left, and a repo.git grown past MAX_PACKS.

    Call it only under the lock, when no other refresh is running.
    """
    base = live_dir()
    for left in (*base.glob("new-*"), *base.glob("state.[0-9]*"), *base.glob("current.[0-9]*")):
        shutil.rmtree(left, ignore_errors=True) if left.is_dir() and not left.is_symlink() \
            else left.unlink()
    if len(list((base / "repo.git" / "objects" / "pack").glob("*.pack"))) > MAX_PACKS:
        shutil.rmtree(base / "repo.git")


def _tried_within(max_age: float) -> bool:
    try:
        return time.time() - (live_dir() / "tried").stat().st_mtime < max_age
    except OSError:
        return False


def refresh(max_age: float = MAX_AGE) -> str | None:
    """Bring the live copy to origin's `main`; the commit it holds, or None.

    Reads origin at most once per MAX_AGE seconds, whether or not the read
    works, and only one process at a time does it. Raises when git or the disk
    fails, leaving the old copy.
    """
    if off():
        return None
    if _tried_within(max_age):
        return state().get("sha")
    import fcntl
    base = live_dir()
    base.mkdir(parents=True, exist_ok=True)
    with open(base / "lock", "w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return state().get("sha")
        if _tried_within(max_age):  # another process read origin while this one waited
            return state().get("sha")
        (base / "tried").touch()
        _clean()
        # Dated before the read: `main` can move during the fetch.
        checked_at = time.time()
        url = os.environ.get("AI_CONFIG_LIVE_URL", URL)
        sha = _git("ls-remote", url, "refs/heads/main").split("\t")[0]
        if not SHA.match(sha):
            raise RuntimeError(f"no main branch at {url}")
        target = _fetch(url, sha)
        _point_current_at(target)
        _write_state(sha, checked_at)
        _prune(sha)
        (base / "last-error").unlink(missing_ok=True)
    return sha


def _record(error: Exception) -> None:
    """Keep the reason: the hook runs this detached, so its stderr goes nowhere."""
    detail = getattr(error, "stderr", None) or ""
    with contextlib.suppress(OSError):  # an unwritable directory must not hide ERROR
        (live_dir() / "last-error").write_text(
            f"{type(error).__name__}: {error}\n{detail}", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Refresh the live copy of ai-config main.")
    parser.add_argument("--now", action="store_true", help="read origin even if it was read recently")
    parser.add_argument("--loaded", type=Path, help="the plugin copy to compare it with")
    options = parser.parse_args()
    failure = None
    try:
        print(refresh(max_age=0 if options.now else MAX_AGE))
    except Exception as exc:
        failure = exc
    try:  # compared even after a failed refresh, which keeps the old copy
        if options.loaded:
            note_newer(options.loaded)
    except Exception as exc:
        failure = failure or exc
    if failure:
        _record(failure)
        raise failure

#!/usr/bin/env python3
"""PreToolUse guard: run the pinned CC Safety Net release on every tool call.

CC Safety Net (https://github.com/kenryu42/cc-safety-net, MIT) parses a
command and refuses destructive ones: `rm -rf` of the root, the home
directory or the current tree, `git reset --hard`, `git push --force`,
`git clean -f`, `git stash clear`, `git branch -D`, `curl ... | bash`,
`dd` and `mkfs` on a device, and reads of SSH keys, `.env` files and cloud
credentials, including inside `bash -c` or `python -c`. Ezra chose to adopt
it as the base layer for every agent, with ai-config hooks only for the
gaps it leaves (ai-config#5317, #5474, 2026-11-12).

This hook runs the release `cc-safety-net.pin.json` names, never a newer
one. On the first call on a machine it fetches that release's npm tarball
with `npm pack --ignore-scripts`, checks the tarball's sha512 against the
pinned `integrity`, and unpacks it into
`${XDG_CACHE_HOME:-~/.cache}/ai-config/cc-safety-net/<version>/`. The
package has no runtime dependencies, so nothing else is installed and no
package script runs. Each call then hands the hook payload to
`node <package>/dist/bin/cc-safety-net.js hook --coding-cli` and passes
its answer through unchanged: a deny is a deny.

The catalog reaches Claude Code directly and Codex, Cursor and Antigravity
through their adapters, so this one entry covers every agent ai-config
configures.

FAILS OPEN, VISIBLY, when CC Safety Net cannot run: no `node` (it needs
Node.js 22 or later), no `npm` for the first fetch, a failed or mismatched
download, a crash, or a timeout. The tool call then proceeds and the agent
is told, once per session, that the base guard did not run and why. The
other ai-config guards still run. Failing closed instead would stop
every tool call on a machine without Node.js.

A failed fetch is recorded in the cache, and no fetch is tried again for
`FETCH_BACKOFF` seconds, so a machine that cannot reach the npm registry
pays the fetch's wait once an hour rather than on every tool call.

A tarball whose sha512 differs from the pin is never unpacked or run.

The child runs with `CC_SAFETY_NET_PROJECT_TIGHTEN_ONLY=1`, so a
`.cc-safety-net/policy.json` committed to a repository the agent works in
can add blocks but cannot turn any off.

Set `AI_CONFIG_CC_SAFETY_NET=off` in the agent's environment to turn the
hook off. It must be set where the agent starts, since a variable set on a
command line never reaches the hook. `AI_CONFIG_CC_SAFETY_NET_CACHE`
overrides the cache directory (the self-test uses it).

TWO DENIES CAN BE LIFTED. The first, by the user's typed words only
(ai-config#6117), is a sole `git.push-delete` deny of a lease-pinned delete push to a full
`https://github.com` URL, after the user types `approve-push-delete <key>`
on a line of its own. The deny names the key, and
`scripts/lib/push_delete_approval.py` has the rules.

The second is a sole `cwd.session-unusable` deny of a Bash call that is
exactly `pwd` (ai-config#7643). CC Safety Net refuses every call once the
session's working folder is gone, which also stops Claude Code's own
recovery: given a Bash call in a missing folder, Claude Code does not run
it, and moves the shell to a folder that exists. Measured on 2.1.358 with
the real CLI. A subagent isolated in a worktree that is gone is not moved:
Claude Code tells it to report instead. Only Claude Code was measured, and
`pwd` changes nothing where an agent does run it. Every other call stays
refused, with a hint that names `pwd`.

The child runs with `CC_SAFETY_NET_NO_UPDATE_CHECK=1`. CC Safety Net keeps
its own audit log of each decision, with secrets redacted, in
`~/.cc-safety-net/logs/` (mode 0600).

To move the pin: pick a release, run `hooks/test-run-cc-safety-net.py`
with `CC_SAFETY_NET_LIVE=1` against it, compare its blocked-command list
with the gaps recorded on #5317, then set `version` and `integrity`
together.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN_FILE = HERE / "cc-safety-net.pin.json"
OFF_VAR = "AI_CONFIG_CC_SAFETY_NET"
CACHE_VAR = "AI_CONFIG_CC_SAFETY_NET_CACHE"
FETCH_TIMEOUT = 120
FETCH_BACKOFF = 3600
RUN_TIMEOUT = 30
CHILD_ENV = {
    "CC_SAFETY_NET_NO_UPDATE_CHECK": "1",
    "CC_SAFETY_NET_PROJECT_TIGHTEN_ONLY": "1",
}


class Unavailable(Exception):
    """CC Safety Net cannot run; the message says why."""


def cache_root() -> Path:
    override = os.environ.get(CACHE_VAR)
    if override:
        return Path(override)
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "ai-config" / "cc-safety-net"


def load_pin() -> dict:
    pin = json.loads(PIN_FILE.read_text(encoding="utf-8"))
    for key in ("package", "version", "integrity"):
        if not isinstance(pin.get(key), str) or not pin[key]:
            raise Unavailable(f"{PIN_FILE.name} has no {key}")
    if not pin["integrity"].startswith("sha512-"):
        raise Unavailable(f"{PIN_FILE.name} integrity is not sha512")
    return pin


def sha512_integrity(path: Path) -> str:
    digest = hashlib.sha512(path.read_bytes()).digest()
    return "sha512-" + base64.b64encode(digest).decode("ascii")


def fetch_tarball(pin: dict, dest: Path) -> Path:
    npm = shutil.which("npm")
    if not npm:
        raise Unavailable("npm is not on PATH, so the pinned release cannot be fetched")
    spec = f"{pin['package']}@{pin['version']}"
    try:
        proc = subprocess.run(
            [npm, "pack", spec, "--ignore-scripts", "--loglevel=error",
             "--pack-destination", str(dest)],
            capture_output=True, text=True, timeout=FETCH_TIMEOUT, cwd=dest,
        )
    except subprocess.TimeoutExpired:
        raise Unavailable(f"npm pack {spec} timed out after {FETCH_TIMEOUT}s") from None
    if proc.returncode != 0:
        raise Unavailable(f"npm pack {spec} failed: {npm_reason(proc)}")
    tarballs = sorted(dest.glob("*.tgz"))
    if len(tarballs) != 1:
        raise Unavailable(f"npm pack {spec} left {len(tarballs)} tarballs, expected 1")
    return tarballs[0]


def npm_reason(proc: subprocess.CompletedProcess) -> str:
    """The line of npm's output that names the error, such as a FetchError."""
    lines = [line.strip() for line in (proc.stderr or proc.stdout or "").splitlines()]
    lines = [line for line in lines if line]
    named = [line for line in lines if "Error:" in line]
    return (named or lines or [f"exit {proc.returncode}, no output"])[0][:300]


def unpack(tarball: Path, dest: Path) -> None:
    with tarfile.open(tarball, "r:gz") as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dest, filter="data")
            return
        root = dest.resolve()
        for member in tar.getmembers():
            target = (dest / member.name).resolve()
            inside = target == root or root in target.parents
            if not inside or not (member.isfile() or member.isdir()):
                raise Unavailable(f"tarball member {member.name!r} is unsafe")
        tar.extractall(dest)


def install(pin: dict, version_dir: Path) -> None:
    version_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=version_dir.parent))
    try:
        tarball = fetch_tarball(pin, staging)
        got = sha512_integrity(tarball)
        if got != pin["integrity"]:
            raise Unavailable(
                f"the downloaded {pin['package']}@{pin['version']} tarball has "
                f"integrity {got}, not the pinned {pin['integrity']}; it was not run")
        unpacked = staging / "unpacked"
        unpacked.mkdir()
        unpack(tarball, unpacked)
        (unpacked / "INTEGRITY").write_text(pin["integrity"] + "\n", encoding="utf-8")
        try:
            os.rename(unpacked, version_dir)
        except OSError:
            if not ready(version_dir, pin):
                raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def ready(version_dir: Path, pin: dict) -> bool:
    marker = version_dir / "INTEGRITY"
    entry = version_dir / "package" / "dist" / "bin" / "cc-safety-net.js"
    return (marker.is_file() and entry.is_file()
            and marker.read_text(encoding="utf-8").strip() == pin["integrity"])


def entry_point(pin: dict) -> Path:
    version_dir = cache_root() / pin["version"]
    if not ready(version_dir, pin):
        if version_dir.exists():
            raise Unavailable(
                f"{version_dir} exists but does not hold the pinned release; "
                "remove it so the hook can fetch the release again")
        failed = version_dir.with_name(version_dir.name + ".fetch-failed")
        recent_failure(failed)
        try:
            install(pin, version_dir)
        except Unavailable as exc:
            record_failure(failed, str(exc))
            raise
        failed.unlink(missing_ok=True)
    return version_dir / "package" / "dist" / "bin" / "cc-safety-net.js"


def recent_failure(failed: Path) -> None:
    """Raise the recorded reason if a fetch failed under FETCH_BACKOFF ago."""
    try:
        record = json.loads(failed.read_text(encoding="utf-8"))
        age = time.time() - float(record["time"])
        reason = str(record["error"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    if 0 <= age < FETCH_BACKOFF:
        wait = int(FETCH_BACKOFF - age) // 60 + 1
        raise Unavailable(f"{reason} (fetch not retried for another {wait} min; "
                          f"delete {failed} to retry now)")


def record_failure(failed: Path, reason: str) -> None:
    try:
        failed.write_text(json.dumps({"time": time.time(), "error": reason}),
                          encoding="utf-8")
    except OSError:
        pass


def run(entry: Path, payload: bytes) -> subprocess.CompletedProcess:
    node = shutil.which("node")
    if not node:
        raise Unavailable("node is not on PATH (CC Safety Net needs Node.js 22 or later)")
    env = dict(os.environ, **CHILD_ENV)
    try:
        proc = subprocess.run(
            [node, str(entry), "hook", "--coding-cli"],
            input=payload, capture_output=True, timeout=RUN_TIMEOUT, env=env,
        )
    except subprocess.TimeoutExpired:
        raise Unavailable(f"CC Safety Net timed out after {RUN_TIMEOUT}s") from None
    if proc.returncode not in (0, 2):
        tail = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no output"]
        raise Unavailable(f"CC Safety Net exited {proc.returncode}: {tail[0]}")
    return proc


def warn_once(session_id: str, why: str) -> None:
    """Tell the agent the base guard did not run, once per session."""
    key = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]
    marker = cache_root() / "warned" / key
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        with open(marker, "x", encoding="utf-8"):
            pass
    except FileExistsError:
        return
    except OSError:
        pass
    message = (
        "hooks/run-cc-safety-net.py: the CC Safety Net base guard did not run "
        f"on this tool call, so its checks were skipped: {why}. The other "
        "ai-config guards still ran. Fix the cause before relying on it "
        "(ai-config#5474); this note appears once per session.")
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "additionalContext": message}}))


def fill_empty_cwd(payload: bytes) -> bytes:
    """Give a payload whose `cwd` is "" this process's working directory.

    CC Safety Net 2.7.12 fails closed on `"cwd": ""`, denying even
    `git status`, and the Cursor adapter sends that when Cursor names no
    project directory. A missing `cwd` key it handles, so only "" changes.
    """
    try:
        data = json.loads(payload)
    except ValueError:
        return payload
    if not isinstance(data, dict) or data.get("cwd") != "":
        return payload
    data["cwd"] = os.getcwd()
    return json.dumps(data).encode("utf-8")


def _approval_module():
    """scripts/lib/push_delete_approval.py; an import error keeps the deny."""
    lib = str(HERE.parent / "scripts" / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import push_delete_approval
    return push_delete_approval


def _typed_readers():
    """The merge hooks' transcript readers, the one copy of the typed rule."""
    from sibling import load_sibling
    module = load_sibling(__file__, "block-merge-without-clean-checker.py",
                          "_sib_bmwcc_csn", required=True)
    return module._records, module._blocks, module._typed_text


def _bash_command(data: dict) -> str:
    if data.get("tool_name") != "Bash":
        return ""
    command = (data.get("tool_input") or {}).get("command")
    return command if isinstance(command, str) else ""


def _hook_spec(stdout: bytes):
    """The `hookSpecificOutput` dict on CC Safety Net's stdout, or None."""
    try:
        spec = json.loads(stdout)["hookSpecificOutput"]
    except (ValueError, KeyError, TypeError):
        return None
    return spec if isinstance(spec, dict) else None


def _is_deny(proc: subprocess.CompletedProcess) -> bool:
    """Whether CC Safety Net denied: exit 2, or exit 0 with a JSON deny.

    The pinned 2.7.12 release denies a `git push --delete` with exit 0 and
    `permissionDecision: deny` on stdout (checked against the real release),
    so requiring exit 2 alone would never lift its deny. An allow, an ask or
    a crash is not a deny and is never rewritten.
    """
    if proc.returncode == 2:
        return True
    spec = _hook_spec(proc.stdout) if proc.returncode == 0 else None
    return bool(spec) and spec.get("permissionDecision") == "deny"


def _deny_text(proc: subprocess.CompletedProcess) -> str:
    """CC Safety Net's deny as plain text: the JSON reason decoded, and stderr.

    The raw JSON escapes each newline, so `\\n\\nRule:` would hide the
    `Rule:` line from a word-boundary match; decode the reason first.
    """
    spec = _hook_spec(proc.stdout)
    out = (str(spec.get("permissionDecisionReason") or "") if spec
           else proc.stdout.decode("utf-8", "replace"))
    # A line both streams carry is one line, so a repeated `Rule:` is not a
    # second rule (ai-config#6124).
    seen = {line.strip() for line in out.splitlines()}
    err = [line for line in proc.stderr.decode("utf-8", "replace").splitlines()
           if line.strip() not in seen]
    return out + "\n" + "\n".join(err)


def push_delete_override(data: dict, proc: subprocess.CompletedProcess):
    """The note to print when a typed approval lifts this push-delete deny.

    Returns `(allow, text)`, or None to keep the deny unchanged. Lifts only
    a deny whose one rule is `git.push-delete`, on a lease-pinned delete push,
    that the user typed `approve-push-delete <key>` for (ai-config#6117):
    then `allow` is True and `text` is the note. When the command
    qualifies but no approval was typed, `allow` is False and `text` is
    the hint to add to the deny, naming the key the user would type. An
    error raised here keeps the deny: `main` passes Safety Net's answer on.
    """
    command = _bash_command(data)
    if not command or not _is_deny(proc):
        return None
    said = _deny_text(proc)
    if "git.push-delete" not in said:
        return None
    approval = _approval_module()
    if not (approval.sole_push_delete_deny(said)
            and approval.leased_delete_push(command)):
        return None
    key = approval.approval_key(command)
    path = data.get("transcript_path")
    records, blocks, typed_text = _typed_readers()
    if path and approval.typed_approval(
            records(path), blocks, typed_text, key, time.time()):
        return True, (
            f"run-cc-safety-net: the user typed `{approval.PREFIX} {key}` "
            "for this exact lease-pinned delete push, so CC Safety Net's "
            "git.push-delete deny was lifted for it (ai-config#6117).")
    return False, (
        "This is a lease-pinned delete push. The user can approve exactly "
        f"this command by typing `{approval.PREFIX} {key}` in this session; "
        f"it is then allowed for {approval.WINDOW // 60} minutes "
        "(ai-config#6117). Ask them, quoting the command. Do not type the "
        "approval yourself or change the command.")


LOST_FOLDER_RULE = "cwd.session-unusable"
LOST_FOLDER_COMMAND = "pwd"
LOST_FOLDER_ALLOWED = (
    "run-cc-safety-net: this session's working folder is gone, so only `pwd` "
    "is let through (ai-config#7643). Read the answer: if it says the shell "
    "moved to another folder, go on from there; if not, report it.")
LOST_FOLDER_HINT = (
    "One call is allowed (ai-config#7643): a Bash call whose whole command is "
    "`pwd`. In the main session of Claude Code it moves the shell to a folder "
    "that exists, and later calls are checked as usual. If you gave this call "
    "a folder of its own, correct that folder instead. If the deny comes back "
    "after `pwd`, report it to the user, or to the agent that started you.")


def lost_folder_recovery(data: dict, proc: subprocess.CompletedProcess):
    """`(allow, text)` for a deny made only because the working folder is gone.

    Returns None for any other answer. `allow` is True for the one command
    `LOST_FOLDER_COMMAND`; otherwise `text` is the hint to add to the deny.
    """
    if not _is_deny(proc):
        return None
    if not _approval_module().sole_rule_deny(_deny_text(proc), LOST_FOLDER_RULE):
        return None
    if _bash_command(data).strip() == LOST_FOLDER_COMMAND:
        return True, LOST_FOLDER_ALLOWED
    return False, LOST_FOLDER_HINT


def main() -> int:
    payload = sys.stdin.buffer.read()
    if os.environ.get(OFF_VAR, "").lower() == "off":
        return 0
    payload = fill_empty_cwd(payload)
    try:
        session_id = str(json.loads(payload or b"{}").get("session_id") or "")
    except (ValueError, AttributeError):
        session_id = ""
    if not session_id:
        # A payload without a session id would share one marker forever;
        # key it by day so the notice still comes back.
        session_id = "unknown-" + time.strftime("%Y-%m-%d")
    try:
        proc = run(entry_point(load_pin()), payload)
    except (Unavailable, OSError, ValueError, tarfile.TarError) as exc:
        warn_once(session_id, str(exc))
        return 0
    # Every byte is composed before any is written, and any error while
    # composing passes CC Safety Net's own answer through unchanged, so the
    # paths that lift a deny can never turn a deny into a crash (exit 1 does
    # not block) or a half-written reply.
    try:
        stdout, stderr, code = answer(payload, proc)
    except Exception as exc:
        stdout, stderr, code = proc.stdout, proc.stderr + (
            f"{os.linesep}run-cc-safety-net: the check for a deny to lift failed ({exc}); "
            f"CC Safety Net's answer stands{os.linesep}").encode("utf-8"), proc.returncode
    sys.stdout.buffer.write(stdout)
    sys.stderr.buffer.write(stderr)
    return code


def answer(payload: bytes, proc: subprocess.CompletedProcess):
    """`(stdout, stderr, exit code)` to send for CC Safety Net's `proc`."""
    try:
        data = json.loads(payload or b"{}")
    except ValueError:
        data = None
    verdict = None
    if isinstance(data, dict):
        verdict = push_delete_override(data, proc) or lost_folder_recovery(data, proc)
    if verdict and verdict[0]:
        out = json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "additionalContext": verdict[1]}})
        return (out + os.linesep).encode("utf-8"), b"", 0
    if not verdict:
        return proc.stdout, proc.stderr, proc.returncode
    stderr = proc.stderr
    if proc.returncode == 2:
        stderr += (os.linesep + verdict[1] + os.linesep).encode("utf-8")
    return add_hint(proc.stdout, verdict[1]), stderr, proc.returncode


def add_hint(stdout: bytes, hint: str) -> bytes:
    """`stdout` with `hint` appended to its JSON deny reason, if it has one."""
    if _hook_spec(stdout) is None:
        return stdout
    out = json.loads(stdout)
    spec = out["hookSpecificOutput"]
    spec["permissionDecisionReason"] = (
        str(spec.get("permissionDecisionReason") or "") + " " + hint)
    return json.dumps(out).encode("utf-8")


if __name__ == "__main__":
    sys.exit(main())

import sys
import json
import subprocess
import os
import re
import tempfile
import time
import traceback
import urllib.parse
import contextlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

try:
    import fcntl
except ImportError:  # Windows, where msvcrt locks a file instead
    fcntl = None
    import msvcrt

def _int_env(name, default):
    """Read an integer config value from the environment, falling back to
    `default` (with a stderr diagnostic) on a missing or malformed value ---
    never crashing on a bad override."""
    val = os.environ.get(name)
    if val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        print(f"claude-hook-adapter: invalid {name}={val!r}, using default {default}", file=sys.stderr)
        return default

# invoke_subagent fanout cap: the maximum number of subagents accepted in a
# single Subagents list before the tool call is denied outright.
SUBAGENT_FANOUT_CAP = _int_env("AGY_ADAPTER_FANOUT_CAP", 50)
# PreInvocation context-injection caps: per-message byte cap, cumulative
# byte cap across all injected messages, and the maximum number of
# injectSteps entries emitted.
PRE_INVOCATION_MSG_BYTE_CAP = _int_env("AGY_ADAPTER_MSG_BYTE_CAP", 10000)
PRE_INVOCATION_TOTAL_BYTE_CAP = _int_env("AGY_ADAPTER_TOTAL_BYTE_CAP", 30000)
PRE_INVOCATION_MSG_CAP = _int_env("AGY_ADAPTER_MSG_CAP", 20)
# Maximum worker threads for parallel hook execution (must be >= 1)
MAX_WORKERS = max(1, _int_env("AGY_ADAPTER_MAX_WORKERS", 16))

def run_hook_command(cmd, claude_payload, cwd, timeout_val):
    # A timeout or a launch exception returns None, and every caller below
    # treats that the same way native Claude Code treats a PreToolUse hook
    # timeout: the hook is skipped and execution continues as if it had
    # never run (fail-open), not as a denial. This mirrors Claude Code's own
    # documented behavior rather than diverging from it, since command hooks
    # there only block via an explicit exit-code-2 (or JSON deny) response,
    # never via failing to answer at all.
    try:
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        result = subprocess.run(
            cmd, 
            shell=True, 
            input=json.dumps(claude_payload), 
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            # Antigravity is not Claude Code, even when a Claude Code session started it.
            env={k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_ENTRYPOINT"},
            cwd=cwd,
            timeout=timeout_val,
            **kwargs
        )
        if result.returncode != 0:
            err_msg = result.stderr.strip() if result.stderr else f"process exited with code {result.returncode}"
            print(f"claude-hook-adapter: hook failed: {err_msg}", file=sys.stderr)
        elif result.stderr:
            print(f"claude-hook-adapter: hook stderr: {result.stderr.strip()}", file=sys.stderr)
        return result
    except subprocess.TimeoutExpired:
        print(f"claude-hook-adapter: hook timed out after {timeout_val}s", file=sys.stderr)
        return None
    except Exception as exc:
        print(f"claude-hook-adapter: execution of hook failed: {exc}", file=sys.stderr)
        return None

def matches_tool(matcher_pattern, tool_name):
    # An absent or empty matcher means "match every tool call", per Claude
    # Code's documented PreToolUse matcher semantics: a hook group with no
    # matcher applies to all tools, the same as an explicit "*".
    if not matcher_pattern:
        return True
    if matcher_pattern == "*":
        return True
    if matcher_pattern == tool_name:
        return True
    try:
        return bool(re.fullmatch(matcher_pattern, tool_name))
    except re.error as exc:
        print(f"claude-hook-adapter: invalid matcher pattern {matcher_pattern!r}: {exc}", file=sys.stderr)
        return False

# Claude Code's `isolation` mode enum, as read by
# hooks/flag-unassigned-worktree.py.
RECOGNIZED_ISOLATION_MODES = ("worktree", "remote")

def normalize_isolation(raw_workspace):
    """Map Antigravity's Workspace concept onto Claude Code's `isolation`
    enum, or return None when the value isn't a recognized isolation mode.

    Antigravity's Workspace values ("inherit", "branch", "share") differ
    from Claude Code's `isolation` mode ("worktree", "remote"). "branch"
    creates an isolated branched workspace, which satisfies worktree isolation.
    """
    if not isinstance(raw_workspace, str):
        return None
    normalized = raw_workspace.strip().lower()
    if normalized == "branch":
        return "worktree"
    return normalized if normalized in RECOGNIZED_ISOLATION_MODES else None

def parse_timeout(val):
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None

# Default timeout (seconds) applied to any hook entry that doesn't specify
# its own "timeout" -- shared by every call site that resolves a hook's
# runnable command.
DEFAULT_HOOK_TIMEOUT = 30.0

def find_windows_bash():
    for candidate in (
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
        r"C:\Program Files (x86)\Git\bin\bash.exe",
    ):
        if os.path.isfile(candidate):
            return candidate
    return "bash"

def resolve_cmd_and_timeout(hook, repo_root):
    """Extract the runnable command and effective timeout from a single
    hook entry, or return None when the entry has nothing runnable to skip
    it.

    `script` is a bare basename in hooks.json, never a runnable command
    line -- `command` is the canonical field for this adapter to execute.
    (`script` is still load-bearing for install-hooks.py's non-plugin path,
    per hooks.json's own header, so it is not a legacy field -- just not
    runnable here.) A `script`-only entry is admitted here as runnable but
    will fail as a shell command unless it happens to also be one.
    """
    cmd = hook.get("command") or hook.get("script")
    if not cmd:
        return None
    cmd = cmd.replace("${CLAUDE_PLUGIN_ROOT}", repo_root)
    if os.name == "nt":
        stripped = cmd.strip()
        if stripped.startswith('"'):
            end_quote = stripped.find('"', 1)
            if end_quote != -1:
                prog = stripped[1:end_quote]
                rest = stripped[end_quote + 1:].strip()
                if prog.lower().endswith(".sh"):
                    bash_bin = find_windows_bash()
                    cmd = f'"{bash_bin}" "{prog}" {rest}'.strip()
        else:
            parts = stripped.split(None, 1)
            if parts and parts[0].lower().endswith(".sh"):
                bash_bin = find_windows_bash()
                rest = parts[1] if len(parts) > 1 else ""
                cmd = f'"{bash_bin}" "{parts[0]}" {rest}'.strip()
    timeout_val = parse_timeout(hook.get("timeout"))
    if timeout_val is None:
        timeout_val = DEFAULT_HOOK_TIMEOUT
    return cmd, timeout_val

def _clean_path(raw):
    """Normalize a candidate path string, decoding file:// URIs and stripping
    whitespace, or returning None if empty or invalid."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    p = raw.strip()
    if p.startswith("file://"):
        p = urllib.parse.unquote(p[7:]).strip()
    return p if p else None

def extract_cwd(payload, tool_args=None):
    """Resolve the working directory from tool arguments, Antigravity payload
    fields (cwd, workspacePaths, workspace), or fall back to os.getcwd().
    
    The hook subprocess's cwd and the payload's own `cwd` field must be the
    caller's working directory, never repo_root (which is ai-config's own
    checkout location, used only to locate hooks.json and hook scripts).
    A guard hook (e.g. hooks/no-unshipped-commit.py or
    hooks/no-clobbering-push.py) reads `payload.get("cwd")` or evaluates git
    state in its working directory, so omitting cwd forces hooks onto fallback
    heuristics or evaluates the wrong repository.
    """
    if isinstance(tool_args, dict):
        p = _clean_path(tool_args.get("Cwd") or tool_args.get("cwd"))
        if p:
            return p

    if isinstance(payload, dict):
        for key in ("cwd", "Cwd", "workingDirectory", "currentWorkingDirectory", "workspacePath", "workspace"):
            p = _clean_path(payload.get(key))
            if p:
                return p

        ws_paths = payload.get("workspacePaths") or payload.get("workspaces")
        if isinstance(ws_paths, str):
            p = _clean_path(ws_paths)
            if p:
                return p
        elif isinstance(ws_paths, list):
            for item in ws_paths:
                if isinstance(item, str):
                    p = _clean_path(item)
                    if p:
                        return p
                elif isinstance(item, dict):
                    p = _clean_path(item.get("path") or item.get("uri"))
                    if p:
                        return p

    return os.getcwd()

def extract_hook_list(groups_or_hooks):
    """Support grouped ({'hooks': [...]}), flat ([{'command': ...}]), and single group dicts."""
    if isinstance(groups_or_hooks, dict):
        groups_or_hooks = [groups_or_hooks]
    elif not isinstance(groups_or_hooks, list):
        return []
    out = []
    for item in groups_or_hooks:
        if isinstance(item, dict):
            if "hooks" in item and isinstance(item["hooks"], list):
                out.extend(item["hooks"])
            elif "command" in item or "script" in item:
                out.append(item)
            else:
                print(f"claude-hook-adapter: ignoring unrecognized hook item: {item}", file=sys.stderr)
    return out

def find_repo_root(start_file=None):
    """Derive the repository root directory containing `hooks/hooks.json`.

    Supports:
    1. Standard layout: 3 levels above `start_file` (or `__file__`), resolving
       any symlinks via realpath.
    2. Staged runtime layout: `hooks/` symlinked into the plugin directory
       containing `start_file` (or `__file__`).
    3. Staged runtime layout: `.ai-config-repo`, `.repo`, or `repo` symlinks
       in the plugin directory.
    4. Environment variable override (`AI_CONFIG_ROOT` or `CLAUDE_PLUGIN_ROOT`).
    """
    target_file = start_file or __file__

    # 1. Standard layout: realpath(__file__) -> plugins/ai-config/claude-hook-adapter.py
    candidate = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(target_file))))
    if os.path.isfile(os.path.join(candidate, "hooks", "hooks.json")):
        return candidate

    # 2. Staged layout: `hooks/` directory next to the adapter
    adapter_dir = os.path.dirname(os.path.realpath(target_file))
    staged_hooks = os.path.join(adapter_dir, "hooks")
    if os.path.isdir(staged_hooks) and os.path.isfile(os.path.join(staged_hooks, "hooks.json")):
        real_hooks = os.path.realpath(staged_hooks)
        parent_candidate = os.path.dirname(real_hooks)
        if os.path.isfile(os.path.join(parent_candidate, "hooks", "hooks.json")):
            return parent_candidate

    # 3. Staged layout: symlinked repo pointer
    for link_name in (".ai-config-repo", ".repo", "repo"):
        staged_repo = os.path.join(adapter_dir, link_name)
        if os.path.exists(staged_repo):
            repo_candidate = os.path.realpath(staged_repo)
            if os.path.isfile(os.path.join(repo_candidate, "hooks", "hooks.json")):
                return repo_candidate

    # 4. Environment override.
    # realpath, not abspath, for the same reason branches 1-3 use it: the
    # value here is CLAUDE_PLUGIN_ROOT, which is exactly the symlinked path
    # this function exists to resolve. The isfile check above passes against
    # the unresolved value because the filesystem walks the symlink, so a
    # lexically collapsed return would be a root that does not contain the
    # hooks/hooks.json just verified to be there (ai-config#2981).
    for env_var in ("AI_CONFIG_ROOT", "CLAUDE_PLUGIN_ROOT"):
        val = os.environ.get(env_var)
        if val and os.path.isfile(os.path.join(val, "hooks", "hooks.json")):
            return os.path.realpath(val)

    return candidate

def refresh_session_heartbeat(session_id: str | None, repo_root: str | None = None):
    """Touch the heartbeat timestamp in .git/ai-sessions/<session_id>.session.

    In Antigravity on Windows, sessions have an empty pid= in their registration file.
    When long operations (e.g. Quarto renders or CI suites) run for >30 minutes,
    no-unauthorized-merge's is_session_alive() check fails because time.time() - heartbeat > 1800.
    Updating heartbeat on every PreInvocation and PreToolUse keeps the active session alive.
    """
    if not session_id:
        return
    import time
    from pathlib import Path
    try:
        now_ts = str(int(time.time()))
        dirs = []
        for p in (os.getcwd(), repo_root):
            if not p:
                continue
            try:
                out = subprocess.check_output(
                    ["git", "rev-parse", "--git-common-dir"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    cwd=p,
                ).strip()
                cp = Path(out)
                if not cp.is_absolute():
                    cp = (Path(p) / cp).resolve()
                if cp not in dirs:
                    dirs.append(cp)
            except Exception:
                pass
            pg = Path(p) / ".git"
            if pg.is_dir() and pg.resolve() not in dirs:
                dirs.append(pg.resolve())

        clean_sid = re.sub(r"[^A-Za-z0-9._-]", "_", session_id)
        for cd in dirs:
            reg_dir = cd / "ai-sessions"
            if not reg_dir.exists():
                continue
            sess_file = reg_dir / f"{clean_sid}.session"
            if sess_file.is_file():
                lines = sess_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                new_lines = []
                updated = False
                for line in lines:
                    if line.startswith("heartbeat="):
                        new_lines.append(f"heartbeat={now_ts}")
                        updated = True
                    else:
                        new_lines.append(line)
                if not updated:
                    new_lines.append(f"heartbeat={now_ts}")
                sess_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    except Exception as exc:
        print(f"claude-hook-adapter: heartbeat refresh failed: {exc}", file=sys.stderr)

def _cleanup_stale_warning_files(warn_dir: Path, max_age_seconds: int = 86400):
    """Remove orphaned warning queue files older than max_age_seconds (default 24h).

    Excludes .lock files: lock files must persist indefinitely because unlinking
    an active flock file creates a new inode on subsequent opens, breaking mutual exclusion
    against concurrent holders.
    """
    try:
        now = time.time()
        for p in warn_dir.glob("warnings-*"):
            try:
                if p.name.endswith(".lock"):
                    continue
                if now - p.stat().st_mtime > max_age_seconds:
                    p.unlink(missing_ok=True)
            except Exception:
                pass
    except Exception:
        pass

def _get_pending_warnings_dir() -> Path:
    """Return directory for cross-event pending warnings, scoped per user.

    Ensures the directory is not a symlink, is owned by the current user,
    and has restrictive (0700) permissions to prevent multi-user eavesdropping.
    """
    uid = os.getuid() if hasattr(os, "getuid") else None
    uid_suffix = f"-{uid}" if uid is not None else ""
    base = Path(tempfile.gettempdir()) / f"agy-pending-warnings{uid_suffix}"
    try:
        if base.exists():
            # If the directory is a symlink or owned by another user, refuse it
            # and fall back to an isolated mkdtemp directory.
            if base.is_symlink() or (uid is not None and base.stat().st_uid != uid):
                base = Path(tempfile.mkdtemp(prefix=f"agy-pending-warnings{uid_suffix}-"))
            else:
                try:
                    os.chmod(base, 0o700)
                except Exception:
                    pass
        else:
            base.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                os.chmod(base, 0o700)
            except Exception:
                pass
        _cleanup_stale_warning_files(base)
    except Exception:
        pass
    return base

def _get_pending_warnings_file(session_id: str | None) -> Path:
    clean_sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(session_id or "global"))[:64]
    return _get_pending_warnings_dir() / f"warnings-{clean_sid}.json"

# How long a caller waits for the lock on Windows, whose lock call does not block.
WINDOWS_LOCK_TIMEOUT_S = 10.0

def _lock_fd(fd: int):
    """Take the exclusive lock on an open file, waiting for another holder."""
    if fcntl:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return
    # Windows has no fcntl; without this branch two hooks there wrote the
    # pending warnings at once (ai-config#5704).
    deadline = time.monotonic() + WINDOWS_LOCK_TIMEOUT_S
    while True:
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)

def _unlock_fd(fd: int):
    if fcntl:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return
    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

@contextlib.contextmanager
def _advisory_warnings_lock(warn_file: Path):
    """Exclusive flock context manager protecting both record and drain operations."""
    lock_file = warn_file.with_name(f"{warn_file.name}.lock")
    lock_fd = None
    try:
        try:
            lock_fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o600)
            try:
                _lock_fd(lock_fd)
            except Exception as exc:
                print(f"claude-hook-adapter: pending warnings are not locked: {exc}", file=sys.stderr)
        except Exception:
            lock_fd = None
        yield
    finally:
        if lock_fd is not None:
            try:
                _unlock_fd(lock_fd)
            except Exception:
                pass
            try:
                os.close(lock_fd)
            except Exception:
                pass

def _format_warning_entry(entry: dict, prefix_style: str = "bracket") -> str:
    """Combine additionalContext and systemMessage from an advisory warning entry.

    prefix_style:
      - 'bracket': '[hook_id] msg' (used in Stop systemMessage)
      - 'label': 'Warning from hook_id: msg' (used in PreInvocation ephemeral messages)
    """
    hook_id = entry.get("hook_id", "PreToolUse hook")
    ctx = entry.get("additionalContext", "").strip()
    sys_msg = entry.get("systemMessage", "").strip()
    if ctx and sys_msg and ctx != sys_msg:
        body = f"{ctx}\n\n{sys_msg}"
    else:
        body = ctx or sys_msg
    if not body:
        return ""
    if prefix_style == "label":
        return f"Warning from {hook_id}: {body}"
    return f"[{hook_id}] {body}"

def _record_pending_warnings(session_id: str | None, warnings: list[dict]):
    """Persist advisory PreToolUse warnings so they reach the model on the next turn.

    Uses an exclusive lock file and a process-unique temporary file to prevent
    races and collisions when multiple tool calls execute concurrently.
    """
    if not session_id or not warnings:
        return
    try:
        warn_file = _get_pending_warnings_file(session_id)
        with _advisory_warnings_lock(warn_file):
            existing = []
            if warn_file.is_file():
                try:
                    data = json.loads(warn_file.read_text(encoding="utf-8"))
                    if isinstance(data, list):
                        existing = data
                except Exception:
                    existing = []
            existing.extend(warnings)
            if len(existing) > 50:
                existing = existing[-50:]

            # Process-unique temporary file in the same directory for atomic replace
            tmp_file = warn_file.with_name(f"{warn_file.name}.{os.getpid()}.tmp")
            tmp_file.write_text(json.dumps(existing), encoding="utf-8")
            os.replace(tmp_file, warn_file)
    except Exception as exc:
        print(f"claude-hook-adapter: failed to record pending warnings: {exc}", file=sys.stderr)

def _drain_pending_warnings(session_id: str | None) -> list[dict]:
    """Retrieve and clear all pending advisory warnings for the session atomically.

    Acquires the exclusive flock before renaming to prevent races where a concurrent
    record operation might read existing warnings and resurrect them after drain.
    """
    if not session_id:
        return []
    try:
        warn_file = _get_pending_warnings_file(session_id)
        with _advisory_warnings_lock(warn_file):
            if not warn_file.is_file():
                return []
            # Atomically rename to process-unique file while holding lock so parallel writes create a fresh warn_file
            drain_file = warn_file.with_name(f"{warn_file.name}.drain.{os.getpid()}")
            try:
                os.replace(warn_file, drain_file)
            except (FileNotFoundError, OSError):
                return []

        try:
            data = json.loads(drain_file.read_text(encoding="utf-8"))
        except Exception:
            data = []
        finally:
            try:
                drain_file.unlink(missing_ok=True)
            except Exception:
                pass
        return data if isinstance(data, list) else []
    except Exception as exc:
        print(f"claude-hook-adapter: failed to drain pending warnings: {exc}", file=sys.stderr)
        return []

def main():
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"claude-hook-adapter: failed to read payload: {exc}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        print(json.dumps({"decision": "allow"}))
        return

    # Determine Antigravity event type
    event_type = None
    if isinstance(payload.get("toolCall"), dict):
        event_type = "PreToolUse"
    elif payload.get("terminationReason") is not None:
        event_type = "Stop"
    elif isinstance(payload.get("invocationNum"), (int, float)) and not isinstance(payload.get("invocationNum"), bool):
        event_type = "PreInvocation"

    if not event_type:
        print(json.dumps({"decision": "allow"}))
        return

    repo_root = find_repo_root()
    claude_hooks_json_path = os.path.join(repo_root, "hooks", "hooks.json")
    
    if not os.path.exists(claude_hooks_json_path):
        print(f"claude-hook-adapter: {claude_hooks_json_path} not found", file=sys.stderr)
        if event_type == "PreInvocation":
            print(json.dumps({"injectSteps": []}))
        elif event_type == "Stop":
            print(json.dumps({}))
        else:
            print(json.dumps({"decision": "allow"}))
        return

    try:
        # This file also runs from a copy outside the repository it reads.
        sys.path.insert(0, os.path.join(repo_root, "scripts", "lib"))
        from hook_list import read_hook_list
        hooks_def = read_hook_list(claude_hooks_json_path)
    except Exception as exc:
        print(f"claude-hook-adapter: failed to load {claude_hooks_json_path}: {exc}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        if event_type == "PreInvocation":
            print(json.dumps({"injectSteps": []}))
        elif event_type == "Stop":
            print(json.dumps({}))
        else:
            print(json.dumps({"decision": "allow"}))
        return

    # Common fields for Claude payload
    transcript_path = payload.get("transcriptPath") or payload.get("transcript_path")
    session_id = (
        payload.get("conversationId")
        or payload.get("conversation_id")
        or payload.get("sessionId")
        or payload.get("session_id")
        or payload.get("sessionID")
    )
    if not session_id and isinstance(transcript_path, str):
        m = re.search(r"[/\\](?:brain|conversations)[/\\]([0-9a-fA-F-]{36})", transcript_path)
        if m:
            session_id = m.group(1)
    if not transcript_path and session_id:
        app_data = os.environ.get("ANTIGRAVITY_APP_DATA") or os.path.expanduser("~/.gemini/antigravity")
        candidate_tp = os.path.join(app_data, "brain", session_id, ".system_generated", "logs", "transcript.jsonl")
        if os.path.isfile(candidate_tp):
            transcript_path = candidate_tp

    if session_id and event_type in ("PreToolUse", "PreInvocation"):
        refresh_session_heartbeat(session_id, repo_root)

    if event_type == "PreToolUse":
        tool_call = payload.get("toolCall") or {}
        tool_name = tool_call.get("name", "")
        args = tool_call.get("args") or {}
        tool_cwd = extract_cwd(payload, args)
        
        pre_tool_groups = hooks_def.get("hooks", {}).get("PreToolUse", [])
        tasks_to_run = []
        
        if tool_name == "run_command":
            bash_payload = {
                "tool_name": "Bash",
                "tool_input": {"command": args.get("CommandLine", "")},
                "cwd": tool_cwd,
            }
            if transcript_path:
                bash_payload["transcript_path"] = transcript_path
            if session_id:
                bash_payload["session_id"] = session_id
                bash_payload["conversation_id"] = session_id
            for group in pre_tool_groups:
                if matches_tool(group.get("matcher", ""), "Bash"):
                    # Avoid duplicate execution: run_command in Antigravity already
                    # directly invokes enforce-mwc-review-gate.py via plugins/ai-config/hooks.json.
                    hooks = [
                        h for h in extract_hook_list(group)
                        if "enforce-mwc-review-gate.py" not in h.get("command", "")
                        and h.get("script") != "enforce-mwc-review-gate.py"
                    ]
                    if hooks:
                        tasks_to_run.append((hooks, bash_payload, tool_cwd, "run_command"))

        elif tool_name == "invoke_subagent":
            # Dual-case lookup, like every other args.get(...) or
            # args.get(...) fallback in this file -- an explicit None check
            # rather than `or`, since a present-but-falsy value (e.g. an
            # empty list) must not be treated as absent.
            raw_subagents = args.get("Subagents")
            if raw_subagents is None:
                raw_subagents = args.get("subagents")
            if raw_subagents is None:
                # Antigravity's native invoke_subagent tool passes single-subagent
                # arguments flat in args ({TypeName, Role, Prompt, Model, Workspace})
                # rather than wrapped under a Subagents list (ai-config#4795).
                if any(
                    args.get(k) is not None
                    for k in ("TypeName", "typeName", "Prompt", "prompt", "Role", "role")
                ):
                    raw_subagents = [args]
                else:
                    reason = "invoke_subagent missing required 'Subagents' argument"
                    print(json.dumps({"decision": "deny", "reason": reason}))
                    return
            if isinstance(raw_subagents, dict):
                raw_subagents = [raw_subagents]
            elif isinstance(raw_subagents, str):
                try:
                    parsed_sub = json.loads(raw_subagents)
                    raw_subagents = [parsed_sub] if isinstance(parsed_sub, dict) else parsed_sub
                except Exception as exc:
                    reason = f"invoke_subagent received malformed JSON string for Subagents: {exc}"
                    print(json.dumps({"decision": "deny", "reason": reason}))
                    return
            if raw_subagents is not None and not isinstance(raw_subagents, list):
                reason = f"invoke_subagent Subagents argument must be a list (received {type(raw_subagents).__name__})"
                print(json.dumps({"decision": "deny", "reason": reason}))
                return
            subagents = raw_subagents or []
            if len(subagents) > SUBAGENT_FANOUT_CAP:
                reason = f"invoke_subagent exceeded maximum supported fanout limit of {SUBAGENT_FANOUT_CAP} subagents (received {len(subagents)})"
                print(json.dumps({"decision": "deny", "reason": reason}))
                return
            for idx, sub in enumerate(subagents):
                if not isinstance(sub, dict):
                    reason = f"invoke_subagent Subagents item at index {idx} must be an object (received {type(sub).__name__})"
                    print(json.dumps({"decision": "deny", "reason": reason}))
                    return
                agent_name = sub.get("TypeName") or sub.get("typeName") or f"subagent_{idx}"
                raw_workspace = sub.get("Workspace") or sub.get("workspace")
                agent_payload = {
                    "tool_name": "Agent",
                    "tool_input": {
                        "subagent_type": sub.get("TypeName") or sub.get("typeName"),
                        "isolation": normalize_isolation(raw_workspace),
                        "model": sub.get("Model") or sub.get("model"),
                        # The raw Antigravity Workspace value, preserved for
                        # any downstream consumer that wants it -- it is not
                        # the same concept as `isolation` above, so it is
                        # kept under its own key rather than overloaded onto
                        # the Claude Code enum field.
                        "workspace": raw_workspace,
                        "prompt": sub.get("Prompt") or sub.get("prompt")
                    },
                    "cwd": tool_cwd,
                }
                if transcript_path:
                    agent_payload["transcript_path"] = transcript_path
                for group in pre_tool_groups:
                    if matches_tool(group.get("matcher", ""), "Agent"):
                        tasks_to_run.append((extract_hook_list(group), agent_payload, tool_cwd, f"invoke_subagent ({agent_name})"))

        elif tool_name == "send_message":
            send_payload = {
                "tool_name": "SendMessage",
                "tool_input": {
                    "recipient": args.get("Recipient") or args.get("recipient"),
                    "message": args.get("Message") or args.get("message")
                },
                "cwd": tool_cwd,
            }
            if transcript_path:
                send_payload["transcript_path"] = transcript_path
            for group in pre_tool_groups:
                if matches_tool(group.get("matcher", ""), "SendMessage"):
                    tasks_to_run.append((extract_hook_list(group), send_payload, tool_cwd, "send_message"))

        elif tool_name == "define_subagent":
            task_payload = {
                "tool_name": "Task",
                "tool_input": {
                    "name": args.get("name") or args.get("Name"),
                    "description": args.get("description") or args.get("Description"),
                    "system_prompt": args.get("system_prompt") or args.get("systemPrompt") or args.get("SystemPrompt")
                },
                "cwd": tool_cwd,
            }
            if transcript_path:
                task_payload["transcript_path"] = transcript_path
            for group in pre_tool_groups:
                if matches_tool(group.get("matcher", ""), "Task"):
                    tasks_to_run.append((extract_hook_list(group), task_payload, tool_cwd, "define_subagent"))

        elif tool_name == "call_mcp_tool":
            raw_server = args.get("ServerName") or args.get("serverName") or args.get("server") or ""
            raw_sub_tool = args.get("ToolName") or args.get("toolName") or args.get("tool") or ""
            server = raw_server.strip() if isinstance(raw_server, str) else str(raw_server).strip()
            sub_tool = raw_sub_tool.strip() if isinstance(raw_sub_tool, str) else str(raw_sub_tool).strip()
            mcp_args = args.get("Arguments") or args.get("arguments") or {}
            if isinstance(mcp_args, str):
                try:
                    mcp_args = json.loads(mcp_args)
                except Exception as exc:
                    print(f"claude-hook-adapter: failed to parse call_mcp_tool Arguments: {exc}", file=sys.stderr)
            if not isinstance(mcp_args, dict):
                mcp_args = {}
            claude_tool_name = f"mcp__{server}__{sub_tool}" if server and sub_tool else "call_mcp_tool"
            mcp_payload = {
                "tool_name": claude_tool_name,
                "tool_input": mcp_args,
                "cwd": tool_cwd,
            }
            if transcript_path:
                mcp_payload["transcript_path"] = transcript_path
            for group in pre_tool_groups:
                if matches_tool(group.get("matcher", ""), claude_tool_name):
                    tasks_to_run.append((extract_hook_list(group), mcp_payload, tool_cwd, f"call_mcp_tool ({claude_tool_name})"))

        elif tool_name == "write_to_file":
            raw_file_path = args.get("TargetFile") or args.get("target_file") or args.get("targetFile") or args.get("path") or ""
            file_path = _clean_path(str(raw_file_path)) if raw_file_path else ""
            content = args.get("CodeContent") or args.get("code_content") or args.get("content") or ""
            write_payload = {
                "tool_name": "Write",
                "tool_input": {
                    "file_path": file_path,
                    "content": content,
                },
                "cwd": tool_cwd,
            }
            if transcript_path:
                write_payload["transcript_path"] = transcript_path
            for group in pre_tool_groups:
                if matches_tool(group.get("matcher", ""), "Write"):
                    tasks_to_run.append((extract_hook_list(group), write_payload, tool_cwd, "write_to_file"))

        elif tool_name == "replace_file_content":
            raw_file_path = args.get("TargetFile") or args.get("target_file") or args.get("targetFile") or args.get("path") or ""
            file_path = _clean_path(str(raw_file_path)) if raw_file_path else ""
            old_string = args.get("TargetContent") or args.get("target_content") or args.get("targetContent") or ""
            new_string = args.get("ReplacementContent") or args.get("replacement_content") or args.get("replacementContent") or ""
            edit_payload = {
                "tool_name": "Edit",
                "tool_input": {
                    "file_path": file_path,
                    "old_string": old_string,
                    "new_string": new_string,
                },
                "cwd": tool_cwd,
            }
            if transcript_path:
                edit_payload["transcript_path"] = transcript_path
            for group in pre_tool_groups:
                if matches_tool(group.get("matcher", ""), "Edit"):
                    tasks_to_run.append((extract_hook_list(group), edit_payload, tool_cwd, "replace_file_content"))

        else:
            generic_payload = {
                "tool_name": tool_name,
                "tool_input": args,
                "cwd": tool_cwd,
            }
            if transcript_path:
                generic_payload["transcript_path"] = transcript_path
            for group in pre_tool_groups:
                if matches_tool(group.get("matcher", ""), tool_name):
                    tasks_to_run.append((extract_hook_list(group), generic_payload, tool_cwd, tool_name))

        # Execute PreToolUse hooks in parallel; preserve deterministic output order
        system_messages = []
        deny_response = None

        flattened_hooks = []
        for hooks_list, c_payload, cwd, desc in tasks_to_run:
            if session_id:
                c_payload.setdefault("session_id", session_id)
                c_payload.setdefault("sessionId", session_id)
                c_payload.setdefault("conversation_id", session_id)
                c_payload.setdefault("conversationId", session_id)
            if transcript_path:
                c_payload.setdefault("transcript_path", transcript_path)
            for hook in hooks_list:
                resolved = resolve_cmd_and_timeout(hook, repo_root)
                if resolved is None:
                    continue
                cmd, timeout_val = resolved
                hook_id = hook.get("script") or cmd
                flattened_hooks.append((cmd, c_payload, cwd, timeout_val, desc, hook_id))

        def _run_single_pre_tool(entry):
            idx, (cmd, c_payload, cwd, timeout_val, desc, hook_id) = entry
            res = run_hook_command(cmd, c_payload, cwd, timeout_val)
            return idx, desc, hook_id, res

        results = [None] * len(flattened_hooks)
        if len(flattened_hooks) == 1:
            results[0] = _run_single_pre_tool((0, flattened_hooks[0]))
        elif len(flattened_hooks) > 1:
            workers = min(MAX_WORKERS, len(flattened_hooks))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                for idx, desc, hook_id, res in executor.map(_run_single_pre_tool, enumerate(flattened_hooks)):
                    results[idx] = (idx, desc, hook_id, res)

        pending_warnings = []
        for item in results:
            if item is None:
                continue
            idx, desc, hook_id, result = item
            if result and result.returncode == 0 and result.stdout:
                try:
                    hook_out = json.loads(result.stdout)
                    # systemMessage is a top-level field Claude Code hooks
                    # may return on every event, shown to the user rather
                    # than fed back to the model; surface it regardless
                    # of the deny/allow decision below (via stderr or reason).
                    if hook_out.get("systemMessage"):
                        system_messages.append(str(hook_out.get("systemMessage")))
                    hso = hook_out.get("hookSpecificOutput", {})
                    if hso.get("permissionDecision") == "deny" and deny_response is None:
                        base_reason = hso.get("permissionDecisionReason", "Denied by Claude Code hook")
                        reason = f"[{desc}] {base_reason}" if desc != "run_command" else base_reason
                        deny_response = {"decision": "deny", "reason": reason}
                    ctx = hso.get("additionalContext") or hook_out.get("additionalContext")
                    sys_msg = hook_out.get("systemMessage")
                    if ctx:
                        print(f"Warning from {hook_id}: {ctx}", file=sys.stderr)
                    if ctx or sys_msg:
                        pending_warnings.append({
                            "hook_id": hook_id,
                            "desc": desc,
                            "additionalContext": str(ctx) if ctx else "",
                            "systemMessage": str(sys_msg) if sys_msg else "",
                        })
                except Exception as exc:
                    print(f"claude-hook-adapter: failed to parse output: {exc}", file=sys.stderr)

        if deny_response is not None:
            if system_messages:
                combined_msgs = "\n\n".join(system_messages)
                deny_response["reason"] = f"{deny_response['reason']}\n\n{combined_msgs}"
            print(json.dumps(deny_response))
            return

        if pending_warnings:
            _record_pending_warnings(session_id, pending_warnings)

        allow_response = {"decision": "allow"}
        if system_messages:
            print(f"claude-hook-adapter [allow]: {' '.join(system_messages)}", file=sys.stderr)
        print(json.dumps(allow_response))
        return

    elif event_type == "Stop":
        stop_groups = hooks_def.get("hooks", {}).get("Stop", [])
        stop_cwd = extract_cwd(payload)
        stop_payload = {
            "termination_reason": payload.get("terminationReason"),
            "fully_idle": payload.get("fullyIdle"),
            "error": payload.get("error"),
            "cwd": stop_cwd,
        }
        if transcript_path:
            stop_payload["transcript_path"] = transcript_path
        if session_id:
            stop_payload["session_id"] = session_id
            stop_payload["sessionId"] = session_id
            stop_payload["conversation_id"] = session_id
            stop_payload["conversationId"] = session_id
            
        hooks_to_run = extract_hook_list(stop_groups)
        warn_messages = []
        for hook in hooks_to_run:
            resolved = resolve_cmd_and_timeout(hook, repo_root)
            if resolved is None:
                continue
            cmd, timeout_val = resolved

            result = run_hook_command(cmd, stop_payload, stop_cwd, timeout_val)
            if result and result.returncode == 0 and result.stdout:
                try:
                    hook_out = json.loads(result.stdout)
                    decision = str(hook_out.get("decision", "")).strip().lower()
                    if decision in ("block", "deny"):
                        reason = hook_out.get("reason", "Blocked by Stop hook")
                        print(json.dumps({"decision": "continue", "reason": reason}))
                        return
                    # Claude Code's documented hook-output shape nests
                    # additionalContext under hookSpecificOutput (as the
                    # PreToolUse branch above reads it); accept both the
                    # top-level and nested forms, preferring whichever is
                    # present.
                    hso = hook_out.get("hookSpecificOutput") or {}
                    nested_context = hso.get("additionalContext") if isinstance(hso, dict) else None
                    msg = hook_out.get("systemMessage") or hook_out.get("additionalContext") or nested_context
                    if msg:
                        warn_messages.append(str(msg))
                except Exception as exc:
                    print(f"claude-hook-adapter: failed to parse output: {exc}", file=sys.stderr)

        # Collect any pending warnings from allowed PreToolUse hooks that
        # were not yet consumed by a PreInvocation step.
        pending = _drain_pending_warnings(session_id)
        for w in pending:
            formatted = _format_warning_entry(w, prefix_style="bracket")
            if formatted and formatted not in warn_messages:
                warn_messages.append(formatted)

        # A warn-only Stop hook (no block/deny decision) still allows the
        # agent to stop, but its message is forwarded via the top-level
        # systemMessage field -- shown to the user in Antigravity's
        # interface on every event, independent of `decision` -- rather
        # than dropped after only reaching stderr. No warning still allows
        # stopping via the standard empty JSON object.
        if warn_messages:
            combined = "\n\n".join(warn_messages)
            if len(combined.encode("utf-8")) > PRE_INVOCATION_TOTAL_BYTE_CAP:
                raw_bytes = combined.encode("utf-8")[:PRE_INVOCATION_TOTAL_BYTE_CAP]
                combined = raw_bytes.decode("utf-8", errors="ignore")
            print(json.dumps({"systemMessage": combined}))
        else:
            print(json.dumps({}))
        return

    elif event_type == "PreInvocation":
        ups_groups = hooks_def.get("hooks", {}).get("UserPromptSubmit", [])
        # Antigravity's documented PreInvocation payload carries no prompt
        # text at all (invocationNum, initialNumSteps, conversationId,
        # workspacePaths, transcriptPath, artifactDirectoryPath, modelName),
        # so "prompt" / "userPrompt" / "message" and this "messages" scan
        # are defensive fallbacks for a payload shape this adapter has not
        # observed in production, not a documented field. The scan only
        # accepts an entry explicitly authored by the user; it never falls
        # back to the last entry regardless of role, since that can silently
        # substitute the model's own prior turn for the user's prompt.
        prompt_val = payload.get("prompt") or payload.get("userPrompt") or payload.get("message") or ""
        if not prompt_val and isinstance(payload.get("messages"), list):
            for msg in reversed(payload["messages"]):
                if isinstance(msg, dict) and msg.get("role") in ("user", "human"):
                    prompt_val = msg.get("content") or msg.get("text") or ""
                    break

        if isinstance(prompt_val, list):
            prompt_val = " ".join(str(p.get("text", p) if isinstance(p, dict) else p) for p in prompt_val)
        elif not isinstance(prompt_val, str):
            prompt_val = str(prompt_val)

        inv_cwd = extract_cwd(payload)
        ups_payload = {
            "prompt": prompt_val,
            "invocation_num": payload.get("invocationNum"),
            "initial_num_steps": payload.get("initialNumSteps"),
            "cwd": inv_cwd,
        }
        if transcript_path:
            ups_payload["transcript_path"] = transcript_path
        if session_id:
            ups_payload["session_id"] = session_id
            ups_payload["sessionId"] = session_id
            ups_payload["conversation_id"] = session_id
            ups_payload["conversationId"] = session_id

        injected_messages = []
        total_injected_bytes = 0

        # Inject pending warnings from allowed PreToolUse hooks so the model
        # sees advisory warnings (e.g. require-agent-disclosure.py) on its next turn.
        pending = _drain_pending_warnings(session_id)
        for w in pending:
            formatted = _format_warning_entry(w, prefix_style="label")
            if formatted:
                raw_bytes = formatted.encode("utf-8")[:PRE_INVOCATION_MSG_BYTE_CAP]
                chunk = raw_bytes.decode("utf-8", errors="ignore")
                chunk_bytes = len(chunk.encode("utf-8"))
                if total_injected_bytes + chunk_bytes <= PRE_INVOCATION_TOTAL_BYTE_CAP:
                    injected_messages.append(chunk)
                    total_injected_bytes += chunk_bytes

        hooks_to_run = extract_hook_list(ups_groups)
        flattened_ups = []
        for hook in hooks_to_run:
            resolved = resolve_cmd_and_timeout(hook, repo_root)
            if resolved is None:
                continue
            cmd, timeout_val = resolved
            flattened_ups.append((cmd, timeout_val))

        def _run_single_ups(entry):
            idx, (cmd, timeout_val) = entry
            res = run_hook_command(cmd, ups_payload, inv_cwd, timeout_val)
            return idx, res

        ups_results = [None] * len(flattened_ups)
        if len(flattened_ups) == 1:
            ups_results[0] = _run_single_ups((0, flattened_ups[0]))
        elif len(flattened_ups) > 1:
            workers = min(MAX_WORKERS, len(flattened_ups))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                for idx, res in executor.map(_run_single_ups, enumerate(flattened_ups)):
                    ups_results[idx] = (idx, res)

        for item in ups_results:
            if item is None:
                continue
            if len(injected_messages) >= PRE_INVOCATION_MSG_CAP:
                break
            idx, result = item
            if result and result.returncode == 0 and result.stdout:
                text_out = result.stdout.strip()
                if text_out:
                    try:
                        parsed = json.loads(text_out)
                        if isinstance(parsed, dict):
                            # Also read the nested hookSpecificOutput form
                            # (Claude Code's documented shape, per the
                            # PreToolUse branch above), preferring whichever
                            # is present.
                            hso = parsed.get("hookSpecificOutput") or {}
                            nested_context = hso.get("additionalContext") if isinstance(hso, dict) else None
                            text_out = parsed.get("systemMessage") or parsed.get("additionalContext") or nested_context or ""
                    except Exception as exc:
                        # Not valid JSON -- fall back to the raw text as-is
                        # (text_out is left unchanged). Plain text is the
                        # documented and intentional output of several
                        # UserPromptSubmit hooks, so it is not an adapter
                        # error and must not be reported on stderr: the
                        # Antigravity hook runner treats that diagnostic as
                        # a hook failure and can repeatedly retry the
                        # invocation.
                        pass
                    # A parsed field (systemMessage / additionalContext / the
                    # nested hookSpecificOutput.additionalContext) is not
                    # guaranteed to be a string -- a hook may return a dict,
                    # list, or number here. Coerce defensively, mirroring the
                    # str(...) coercion the PreToolUse and Stop branches above
                    # already apply to their own systemMessage /
                    # additionalContext reads, so a non-string value renders
                    # as its Python repr instead of crashing the byte-capping
                    # logic below with an uncaught AttributeError (which,
                    # unlike the json.loads() above, was not wrapped in a
                    # try/except and so previously killed this whole process
                    # with no JSON emitted at all).
                    if text_out and not isinstance(text_out, str):
                        text_out = str(text_out)
                    if text_out:
                        try:
                            # Cap single injected message at
                            # PRE_INVOCATION_MSG_BYTE_CAP (UTF-8 bytes) and
                            # cumulative bytes at
                            # PRE_INVOCATION_TOTAL_BYTE_CAP.
                            raw_bytes = text_out.encode("utf-8")[:PRE_INVOCATION_MSG_BYTE_CAP]
                            chunk = raw_bytes.decode("utf-8", errors="ignore")
                            chunk_bytes = len(chunk.encode("utf-8"))
                            if total_injected_bytes + chunk_bytes <= PRE_INVOCATION_TOTAL_BYTE_CAP:
                                injected_messages.append(chunk)
                                total_injected_bytes += chunk_bytes
                            elif total_injected_bytes < PRE_INVOCATION_TOTAL_BYTE_CAP:
                                remaining_bytes = PRE_INVOCATION_TOTAL_BYTE_CAP - total_injected_bytes
                                encoded_trimmed = chunk.encode("utf-8")[:remaining_bytes]
                                trimmed_chunk = encoded_trimmed.decode("utf-8", errors="ignore")
                                if trimmed_chunk:
                                    injected_messages.append(trimmed_chunk)
                                    total_injected_bytes += len(trimmed_chunk.encode("utf-8"))
                                if total_injected_bytes >= PRE_INVOCATION_TOTAL_BYTE_CAP:
                                    # The cap is exactly full: no further
                                    # hook output can fit, since
                                    # remaining_bytes only shrinks from here.
                                    break
                                if not trimmed_chunk:
                                    # The remaining budget was too small to
                                    # hold even one code point of THIS chunk
                                    # (a boundary landing mid a multi-byte
                                    # UTF-8 character -- errors="ignore"
                                    # drops the incomplete tail, yielding an
                                    # empty trimmed_chunk that must NOT be
                                    # appended as an empty ephemeralMessage
                                    # step). A later hook whose output
                                    # starts with a narrower code point may
                                    # still fit the 1-3 leftover bytes, so
                                    # skip this chunk rather than ending the
                                    # loop.
                                    continue
                            else:
                                # Cap already exactly full; nothing more can
                                # fit.
                                break
                        except Exception as exc:
                            print(f"claude-hook-adapter: failed to accumulate PreInvocation message: {exc}", file=sys.stderr)

        if injected_messages:
            steps = [{"ephemeralMessage": msg} for msg in injected_messages[:PRE_INVOCATION_MSG_CAP]]
            print(json.dumps({"injectSteps": steps}))
        else:
            print(json.dumps({"injectSteps": []}))
        return

if __name__ == "__main__":
    main()

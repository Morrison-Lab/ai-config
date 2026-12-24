#!/usr/bin/env python3
"""Run one hook, from the newer copy of ai-config `main` when this session has one.

    python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" <hook>.py [argument ...]

A cloud thread loads the plugin once and lives for days, so a hook fixed on
`main` kept its old behaviour there until a restart (ai-config#6401). Every
Python hook in hooks.json starts through this file. It reads the note that
`scripts/lib/live_copy.py` leaves for the loaded copy, and runs the named hook
from the snapshot that note names, or from this directory when there is none.
Matchers, timeouts and new hooks still come from the list the session loaded.

When the newer hook raises, or exits with a code other than 0 or 2, its stdout is
dropped and the loaded one runs on the same input. A hook that catches its own
import error and allows the call looks like success from here, so
`scripts/lib/snapshot_check.py` refuses a commit whose hooks cannot load before
any session uses it. A logic error on `main` is caught by neither. A hook that
`main` no longer has also runs from here, and so do the ones in LOADED_ONLY.
AI_CONFIG_SESSION_ROOT tells the hook which copy the session loaded.

About 120 hooks start on each Bash call, so this file imports only what every
run needs and reads the note itself instead of importing live_copy.
"""
import json
import os
import sys
import types

# The first names files for the session to read later, and an old snapshot is
# deleted. The second starts each of its hooks through this file.
LOADED_ONLY = {"inject-core-rules.py", "forward-renamed-github-mcp.py"}
HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(HERE)


def newer_hook(name):
    """The path of NAME in the newer copy, or None."""
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true" or os.environ.get("AI_CONFIG_NO_LIVE_COPY"):
        return None
    live = os.environ.get("AI_CONFIG_LIVE_DIR") or os.path.expanduser("~/.claude/ai-config-live")
    try:
        with open(os.path.join(live, "use", ROOT.replace(os.sep, "-")), encoding="utf-8") as f:
            note = json.load(f)
        # A note written for an earlier copy at this path does not count.
        if note["written"] != os.stat(os.path.join(ROOT, ".claude-plugin")).st_mtime:
            return None
        target = os.path.join(live, "snapshots", note["sha"], "hooks", name)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"_live: {type(exc).__name__}: {exc}; using the loaded copy", file=sys.stderr)
        return None
    return target if os.path.isfile(target) else None


def run(path):
    """Run the hook at PATH as if it had been started directly."""
    sys.argv = [path, *sys.argv[2:]]
    sys.path[0] = os.path.dirname(path)
    with open(path, "rb") as f:
        code = compile(f.read(), path, "exec")
    module = types.ModuleType("__main__")
    module.__file__ = path
    sys.modules["__main__"] = module
    exec(code, module.__dict__)


def failure(path):
    """Run the hook at PATH; why it failed, or None. SystemExit 0 and 2 pass through."""
    try:
        run(path)
    except SystemExit as exc:
        if exc.code in (None, 0, 2):
            raise
        return f"exit {exc.code}"
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def main():
    name, arguments = os.path.basename(sys.argv[1]), sys.argv[2:]
    loaded = os.path.join(HERE, name)
    newer = None if name in LOADED_ONLY else newer_hook(name)
    if newer is None:
        if not os.path.isfile(loaded):
            # As Python does for a missing script: 2, so that a guard does not allow.
            print(f"_live: no hook at {loaded}", file=sys.stderr)
            sys.exit(2)
        run(loaded)
        return
    import io
    payload = sys.stdin.buffer.read()
    # As a direct start under `-X utf8` decodes it.
    sys.stdin = io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8", errors="surrogateescape")
    loaded_env = dict(os.environ)
    os.environ["AI_CONFIG_SESSION_ROOT"] = ROOT
    os.environ["CLAUDE_PLUGIN_ROOT"] = os.path.dirname(os.path.dirname(newer))
    # Held back, so that a hook failing after it printed cannot spoil the
    # loaded hook's answer.
    stdout, held = sys.stdout, io.BytesIO()
    sys.stdout = io.TextIOWrapper(held, encoding="utf-8", errors="surrogateescape",
                                  write_through=True)
    failed = None
    try:
        failed = failure(newer)
    finally:
        if failed is None:
            stdout.buffer.write(held.getvalue())
            stdout.flush()
        sys.stdout = stdout
    if failed is None:
        return
    print(f"_live: {name} from ai-config main failed ({failed}); running the loaded copy",
          file=sys.stderr)
    import subprocess
    sys.exit(subprocess.run([sys.executable, "-X", "utf8", loaded, *arguments],
                            input=payload, env=loaded_env).returncode)


if __name__ == "__main__":
    main()

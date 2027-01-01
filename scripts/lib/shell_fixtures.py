"""Fixtures for tests that hand a hook or script a shell command.

`sh_path` spells a fixture's path as a command line may, and `write_fake_exe`
puts a fake command on PATH in a form this platform can start.

A test's fake `gh` is a script whose first line names its interpreter. POSIX
starts that directly. Windows does not: CreateProcess given `gh` looks for
`gh.exe` and nothing else, so `subprocess.run(["gh", ...])` skips the fake and
finds the real `gh`, or raises FileNotFoundError, and the test then says
nothing about the hook (ai-config#5503). A `gh.cmd` beside the script is not
found either.

So on Windows this also writes `<name>.exe`, a console launcher (the kind pip
builds for entry points) that runs the script with the interpreter its first
line names. The script itself stays beside it for Git Bash, which does read
that line.
"""
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from .findbash import native_bash
except ImportError:  # loaded with scripts/lib itself on sys.path
    from findbash import native_bash


def sh_path(path):
    """`path` as an unquoted word of a shell command.

    An unquoted backslash is an escape to a shell, so `cd C:\\tmp\\x` goes to
    `C:tmpx`. A test that pastes a native Windows path into a command is
    testing a command that names no such directory.
    """
    return Path(path).as_posix()


def run_without(hook, missing, payload):
    """The finished run of HOOK on PAYLOAD in a copy of the plugin that lacks
    `scripts/lib/<missing>`, as on a broken install."""
    hooks = Path(hook).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        for folder in (hooks, hooks.parent / "scripts" / "lib"):
            shutil.copytree(folder, Path(tmp, folder.relative_to(hooks.parent)),
                            ignore=shutil.ignore_patterns("__pycache__", missing))
        return subprocess.run([sys.executable, str(Path(tmp, "hooks", Path(hook).name))],
                              input=json.dumps(payload), capture_output=True, encoding="utf-8",
                              check=False, timeout=20)


def system_env():
    """What a child needs from the machine when a test gives it its own environment.

    Nothing on POSIX. Windows starts neither node nor python without its
    system root.
    """
    if os.name != "nt":
        return {}
    keep = ("SYSTEMROOT", "TEMP", "TMP", "PATHEXT")
    return {k: v for k, v in os.environ.items() if k.upper() in keep}


def remove_readonly(path):
    """Delete a file or a tree that holds read-only files.

    Git writes its objects read-only. POSIX deletes those anyway, since the
    directory decides; Windows refuses until the file itself is writable.
    """
    def unlock_and_retry(func, name, _):
        os.chmod(name, stat.S_IWRITE)
        func(name)

    if os.path.isdir(path):
        shutil.rmtree(path, onerror=unlock_and_retry)
        return
    os.chmod(path, stat.S_IWRITE)
    os.remove(path)


def ignores_permissions():
    """Whether this process reads whatever the mode bits or ACLs say (root)."""
    return getattr(os, "geteuid", lambda: 1)() == 0


def deny_read(path):
    """Make a file unreadable, or a directory unlistable. Undo with `allow_read`.

    Windows ignores the mode bits, so there this denies the one right by ACL.
    Denying more (`RX`) also takes the right `allow_read` needs.
    """
    if os.name == "nt":
        _drop_backup_privilege()
        # *S-1-1-0 is Everyone, in any display language
        _icacls(path, "/deny", "*S-1-1-0:(RD)")
    else:
        os.chmod(path, 0)


def allow_read(path):
    """Undo `deny_read`."""
    if os.name == "nt":
        _icacls(path, "/remove:d", "*S-1-1-0")
    else:
        os.chmod(path, 0o755 if os.path.isdir(path) else 0o644)


def _drop_backup_privilege():
    """Give up this process's right to list a directory whatever its ACL says.

    An administrator holds it, and Git Bash switches it on for everything it
    starts, so a denied directory was still listed on a CI runner
    (ai-config#5704). Later children inherit the loss.
    """
    import ctypes
    from ctypes import wintypes

    class TokenPrivilege(ctypes.Structure):  # TOKEN_PRIVILEGES holding one entry
        _fields_ = [("count", wintypes.DWORD), ("luid", wintypes.DWORD * 2),
                    ("attributes", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    security.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p]
    security.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    security.AdjustTokenPrivileges.argtypes = [
        wintypes.HANDLE, wintypes.BOOL, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]

    token_adjust_privileges, se_privilege_removed = 0x20, 0x4
    token = wintypes.HANDLE()
    entry = TokenPrivilege(count=1, attributes=se_privilege_removed)
    if not security.OpenProcessToken(
            kernel.GetCurrentProcess(), token_adjust_privileges, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # Adjusting also succeeds for a process that never held the privilege.
        if not (security.LookupPrivilegeValueW(None, "SeBackupPrivilege", ctypes.byref(entry.luid))
                and security.AdjustTokenPrivileges(token, False, ctypes.byref(entry), 0, None, None)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(token)


def _icacls(path, *args):
    done = subprocess.run(["icacls", str(path), *args], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"icacls {path} {args}: {done.stdout}{done.stderr}")


def interpreter_for(source):
    """The argv prefix that runs `source` on Windows, from its first line."""
    first = source.split("\n", 1)[0]
    if not first.startswith("#!"):
        raise ValueError(f"a fake command needs a #! first line, not {first!r}")
    # posix=False keeps the backslashes of a Windows interpreter path.
    words = [w.strip("\"'") for w in shlex.split(first[2:], posix=False)]
    names = [os.path.basename(w.replace("\\", "/")).lower() for w in words]
    if any(n.startswith("python") for n in names):
        return [sys.executable]
    if any(n in ("sh", "bash", "sh.exe", "bash.exe") for n in names):
        return [native_bash()]
    raise ValueError(f"no known interpreter in {first!r}")


def write_fake_exe(directory, name, source):
    """Write `source` as the command `name` in `directory`; return its path.

    The returned path is what a caller may hand to subprocess as argv[0].
    """
    script = Path(directory) / name
    script.write_text(source, encoding="utf-8", newline="\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if os.name != "nt":
        return str(script)
    return _write_launcher(script, [*interpreter_for(source), script.as_posix()])


def _write_launcher(script, argv):
    try:
        from pip._vendor.distlib.scripts import ScriptMaker
    except ImportError:
        from distlib.scripts import ScriptMaker
    maker = ScriptMaker(None, str(script.parent))
    maker.clobber = True
    maker.variants = {""}
    # The launcher splits this path at a space unless it is quoted.
    maker.executable = f'"{sys.executable}"' if " " in sys.executable else sys.executable
    # distlib fills this template with %-formatting, hence the doubled percents.
    maker.script_template = (
        "import subprocess, sys\n"
        f"sys.exit(subprocess.run({argv!r} + sys.argv[1:]).returncode)\n"
    ).replace("%", "%%")
    maker.make(f"{script.name} = fake:main")
    launcher = script.with_name(script.name + ".exe")
    if not launcher.is_file():
        raise RuntimeError(f"distlib wrote no {launcher}")
    return str(launcher)

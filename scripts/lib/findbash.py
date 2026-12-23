"""Locate a bash that can actually run a given shell script.

Probed, never named. `shutil.which("bash")` finding *a* bash proves nothing on
Windows, where the first entry on PATH is often the WSL launcher: it runs, sees
the checkout as `/mnt/c/...`, and reports "not inside a git repository" -- so a
script that resolves its own registry through `git rev-parse` fails under it
while a Git Bash two entries later works fine. Invoking the `.sh` directly is
worse still: on Windows a shell script is not a valid executable image and
raises `OSError: [WinError 193]`, which is how the merge guard's MWC test
section came to abort before running a single one of its cases.

The probe IS the requirement: run the script's own cheapest read-only
subcommand and keep the first shell that exits 0.
"""
import functools
import os
import shutil
import subprocess
import sys

# Ordered by specificity: an explicit override, then PATH, then the usual
# Git-for-Windows locations, then the POSIX default.
CANDIDATES = (
    r"C:\Program Files\Git\bin\bash.exe",
    r"C:\Program Files (x86)\Git\bin\bash.exe",
    "/bin/bash",
)


def find_bash(script, probe_args=("list",), cwd=None, timeout=60):
    """Return a bash able to run `script` with `probe_args`, or None.

    `probe_args` must name a read-only subcommand: the probe really runs it.
    """
    return probe_bash((str(script), *probe_args), cwd=cwd, timeout=timeout)


def probe_bash(args, cwd=None, timeout=60, env=None):
    """Return the first candidate bash for which `bash *args` exits 0, or None.

    `env`, when given, is the probe's whole environment, so a caller can check
    that a candidate sees a PATH it sets.
    """
    tried = []
    for cand in (os.environ.get("AI_SESSION_BASH"), shutil.which("bash"), *CANDIDATES):
        if not cand or cand in tried:
            continue
        tried.append(cand)
        try:
            proc = subprocess.run(
                [cand, *args],
                capture_output=True, cwd=cwd, timeout=timeout, env=env)
        except (OSError, subprocess.SubprocessError):
            continue
        if proc.returncode == 0:
            return cand
    return None


@functools.lru_cache(maxsize=None)
def native_bash():
    """The bash that sees this checkout at its native path; exits when none can.

    A bare "bash" handed to subprocess on Windows is the WSL launcher in
    System32, whatever PATH says, because CreateProcess searches System32
    before PATH (ai-config#3724, ai-config#5503). So probe for a bash that
    can find this very file.
    """
    here = os.path.abspath(__file__).replace(os.sep, "/")
    found = probe_bash(("-c", 'test -f "$1"', "bash", here))
    if found is None:
        sys.exit("error: no bash here can see this checkout's paths; "
                 "set AI_SESSION_BASH to one that can (Git Bash on Windows)")
    return found


def isolated_bash():
    """`(bash, system_dirs)` for a test that gives bash a PATH of its own.

    `system_dirs` holds the directories of `cat`, `tar` and the other tools a
    script expects. On Windows, `Git\\bin\\bash.exe` is a launcher that puts
    Git's own directories ahead of PATH, so a test's fake `curl` would lose to
    the real one; `Git\\usr\\bin\\bash.exe` is the shell itself and keeps PATH
    as given.
    """
    bash = native_bash()
    if os.name != "nt":
        return bash, ["/usr/bin", "/bin"]
    bin_dir = os.path.dirname(os.path.abspath(bash))
    if os.path.basename(os.path.dirname(bin_dir)).lower() != "usr":
        bin_dir = os.path.join(os.path.dirname(bin_dir), "usr", "bin")
    shell = os.path.join(bin_dir, "bash.exe")
    if not os.path.isfile(shell):
        sys.exit(f"error: found {bash} but no {shell}; "
                 "set AI_SESSION_BASH to Git for Windows' own bash")
    return shell, [bin_dir]

"""Which absolute paths an agent must not change or delete wholesale.

Shared by `hooks/no-recursive-chown-system-path.py` (ai-config#5333) and
`hooks/no-interpreter-delete-system-path.py` (ai-config#5478), so the two
guards protect the same places.
"""
from __future__ import annotations

import os
import re

TOP_LEVEL = {"bin", "boot", "dev", "etc", "home", "lib", "lib32", "lib64", "libx32",
             "media", "mnt", "opt", "proc", "root", "run", "sbin", "srv", "sys",
             "tmp", "usr", "var", "Applications", "Library", "System", "Users",
             "Volumes", "cores", "private"}
SYSTEM_TREES = ("/usr", "/etc", "/bin", "/sbin", "/lib", "/lib32", "/lib64",
                "/libx32", "/boot", "/var/lib", "/var/log", "/var/spool",
                "/System", "/Library", "/var/db",
                # root's home on macOS, where `~root` expands to it rather
                # than to the top-level `/root` (ai-config#5494).
                "/var/root")
USR_LOCAL_CORE = {"bin", "sbin", "etc", "lib", "libexec", "include", "share"}
APP_TREES = ("/var/lib", "/var/log", "/var/spool")
WEB_ROOTS = ("/usr/share/nginx/html",)
VAR_CORE = {"dpkg", "apt", "rpm", "dnf", "yum", "pacman", "systemd", "sudo",
            "polkit-1", "PackageKit", "ucf"}


def shell_path(path):
    """PATH as a shell writes it, so the operands of a command compare with it.

    The harness and `os.path` name a directory natively, which on Windows is
    `C:\\Users\\me` where Git Bash says `/c/Users/me`. A path that is already
    POSIX comes back unchanged, and None stays None.
    """
    if path is None:
        return None
    if os.sep == "\\":
        path = path.replace("\\", "/")
    drive = re.match(r"([A-Za-z]):[/\\]", path)
    if drive:
        path = f"/{drive.group(1).lower()}/" + path[3:].replace("\\", "/")
    return path


def protected_path_reason(path, home, weak=False):
    """Why PATH is protected, or `None`.

    A WEAK path counts only as the root, a system tree or the home directory:
    `$OUT/dist` with OUT unset is `/dist`, which is no reason to refuse.
    """
    if path == "/":
        return "the filesystem root"
    # macOS keeps the user's files on a volume it mounts below `/System`, and
    # resolving `/home/me` or `/Users/me` can name them there (ai-config#7730).
    path, home = (re.sub(r"\A/System/Volumes/Data(?=/.)", "", p) if p else p for p in (path, home))
    # On macOS `/etc`, `/tmp` and `/var` are links into `/private`.
    path = re.sub(r"\A/private(?=/(?:etc|tmp|var)(?:/|\Z))", "", path)
    parts = path.split("/")
    if path.startswith("/usr/local/") and (len(parts) > 4 or parts[3] not in USR_LOCAL_CORE):
        return None
    if any(path == root or path.startswith(root + "/") for root in WEB_ROOTS):
        return None
    for tree in APP_TREES:
        depth = tree.count("/") + 1
        if path.startswith(tree + "/") and parts[depth] not in VAR_CORE:
            return None
    for tree in SYSTEM_TREES:
        if path == tree or path.startswith(tree + "/"):
            return f"inside the system tree `{tree}`"
    if home and (path == home or home.startswith(path + "/")):
        return "the home directory or a directory that contains it"
    if len(parts) == 2 and parts[1] in TOP_LEVEL and not weak:
        return "a top-level directory"
    return None

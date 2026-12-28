#!/usr/bin/env python3
"""Tests for .cursor/install.sh, run against stub tools in a scratch HOME.

No package is installed: every tool the script calls is a stub that logs its
arguments, so the cases check what the script asks for (ai-config#6481).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash") or "bash"
PATH_LINE = 'export PATH="$HOME/.local/venv/bin:$HOME/.local/bin:$PATH"'
GUARD = "case $- in *i*) ;; *) return;; esac\n"

LOG_STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$STUB_LOG"
{extra}
"""
PYTHON_STUB = """#!/bin/sh
case "$1 $2" in
  "-c import sysconfig"*) echo "$STUB_STDLIB" ;;
  "-m venv") mkdir -p "$3/bin"; cp "$0" "$3/bin/python3" ;;
  "-m pip") echo "$0 $*" >> "$STUB_LOG" ;;
  "--version "*) echo "Python 3.0.0" ;;
esac
"""


def system_path(tmp: Path, npm: str) -> str:
    """The system's command folders, without their npm when a case wants none."""
    folders = [Path("/usr/bin"), Path("/bin")]
    if npm != "missing":
        return os.pathsep.join(map(str, folders))
    linked = tmp / "sysbin"
    linked.mkdir()
    for tool in (t for folder in folders for t in folder.iterdir()):
        if tool.name != "npm" and not (linked / tool.name).is_symlink():
            (linked / tool.name).symlink_to(tool)
    return str(linked)


def scenario(tmp: Path, managed: bool, drop_pin: str = "", times: int = 1, npm: str = "empty"):
    """Run the script `times` times; return (result, log lines, home).

    `npm` is "empty" (no package installed yet), "installed" (`npm ls` finds
    the pinned markdownlint-cli2) or "missing" (no npm command).
    """
    repo, home, stubs, stdlib = (tmp / n for n in ("repo", "home", "stubs", "stdlib"))
    for d in (repo / ".cursor", repo / ".github/workflows", home, stubs, stdlib):
        d.mkdir(parents=True)
    shutil.copy(REPO / ".cursor/install.sh", repo / ".cursor/install.sh")
    for name in (".github/workflows/validate.yml", ".pre-commit-config.yaml"):
        text = (REPO / name).read_text(encoding="utf-8")
        if drop_pin:
            text = text.replace(drop_pin, "moved-elsewhere ")
        (repo / name).write_text(text, encoding="utf-8")
    log = tmp / "log"
    log.write_text("", encoding="utf-8")
    (repo / "bootstrap.sh").write_text('echo bootstrap >> "$STUB_LOG"\n', encoding="utf-8")
    if managed:
        (stdlib / "EXTERNALLY-MANAGED").write_text("", encoding="utf-8")
    (home / ".bashrc").write_text(GUARD, encoding="utf-8")

    version = next(
        line.split("=", 1)[1]
        for line in (repo / ".cursor/install.sh").read_text(encoding="utf-8").splitlines()
        if line.startswith("QUARTO_VERSION=")
    )
    extras = {
        "git": "", "sudo": "", "apt-get": "", "python": "", "pip3": "",
        "quarto": f"echo {version}",
        "npm": '[ "$1" = ls ] && exit 1; exit 0' if npm == "empty" else "",
    }
    if npm == "missing":
        del extras["npm"]
    for name, extra in extras.items():
        (stubs / name).write_text(LOG_STUB.format(extra=extra), encoding="utf-8")
        (stubs / name).chmod(0o755)
    (stubs / "python3").write_text(PYTHON_STUB, encoding="utf-8")
    (stubs / "python3").chmod(0o755)

    env = {
        "HOME": str(home),
        "PATH": f"{stubs}{os.pathsep}{system_path(tmp, npm)}",
        "STUB_LOG": str(log),
        "STUB_STDLIB": str(stdlib),
    }
    result = None
    for _ in range(times):
        result = subprocess.run(
            [BASH, str(repo / ".cursor/install.sh")],
            env=env, capture_output=True, text=True, encoding="utf-8", check=False,
        )
    return result, log.read_text(encoding="utf-8").splitlines(), home


def main() -> int:
    if os.name == "nt":
        print("skipped: Cursor's cloud machines, which run this script, are Linux")
        return 0
    failures: list[str] = []

    def check(label: str, ok: bool, detail: object = "") -> None:
        print(f"{'ok  ' if ok else 'FAIL'} {label}")
        if not ok:
            failures.append(label)
            print(f"     {detail}")

    with tempfile.TemporaryDirectory() as d:
        result, log, home = scenario(Path(d), managed=True, times=2)
        pips = [line for line in log if "-m pip install" in line]
        check("externally managed: exits 0", result.returncode == 0, result.stderr)
        check("externally managed: pip runs in the virtual environment",
              len(pips) == 2 and all(p.startswith(f"{home}/.local/venv/bin/python3") for p in pips), log)
        check("externally managed: no --break-system-packages or --user",
              not any("--break-system-packages" in p or "--user" in p for p in pips), pips)
        check("all three pins and pre-commit are installed",
              all(name in pips[0] for name in ("pyyaml==", "pytest==", "markdown-it-py==", "pre-commit")), pips)
        npms = [line for line in log if line.startswith("npm install")]
        check("markdownlint-cli2 is installed at its pin, under the user's own prefix",
              len(npms) == 2 and all("markdownlint-cli2@" in n and f"--prefix {home}/.local " in n for n in npms), log)
        check("the plugin submodule is fetched", "git submodule update --init --recursive" in log, log)
        check("bootstrap runs", log.count("bootstrap") == 2, log)
        check("nothing goes through sudo or apt", not any(line.startswith(("sudo", "apt-get")) for line in log), log)
        check("two runs add one PATH line and keep the rest of .bashrc",
              (home / ".bashrc").read_text(encoding="utf-8") == PATH_LINE + "\n" + GUARD,
              (home / ".bashrc").read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as d:
        result, log, home = scenario(Path(d), managed=False)
        pips = [line for line in log if "-m pip install" in line]
        check("ordinary Python: pip installs with --user and no virtual environment",
              result.returncode == 0 and len(pips) == 1 and "--user" in pips[0]
              and not (home / ".local/venv").exists(), (result.stderr, log))

    with tempfile.TemporaryDirectory() as d:
        result, log, _ = scenario(Path(d), managed=True, npm="installed")
        check("markdownlint-cli2 already at its pin is not installed again",
              result.returncode == 0 and any(line.startswith("npm ls") for line in log)
              and not any(line.startswith("npm install") for line in log), (result.stderr, log))

    with tempfile.TemporaryDirectory() as d:
        result, log, _ = scenario(Path(d), managed=True, npm="missing")
        check("without npm the script warns and still finishes",
              result.returncode == 0 and "npm is not installed" in result.stderr
              and "bootstrap" in log, (result.stderr, log))

    for pin in ("pyyaml==", "pytest==", "markdown-it-py==", "markdownlint-cli2@"):
        with tempfile.TemporaryDirectory() as d:
            result, log, _ = scenario(Path(d), managed=True, drop_pin=pin)
            check(f"a missing {pin} pin stops the script before any install",
                  result.returncode != 0 and "no pin matching" in result.stderr
                  and not any("install" in line for line in log), (result.stderr, log))

    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

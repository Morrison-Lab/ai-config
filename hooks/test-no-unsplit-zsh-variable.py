#!/usr/bin/env python3
"""Tests for hooks/no-unsplit-zsh-variable.py (ai-config#4199).

Run: python3 hooks/test-no-unsplit-zsh-variable.py [hooks/no-unsplit-zsh-variable.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-unsplit-zsh-variable.py")

DENY = [
    # The 2026-10-01 command.
    'for p in "4190 70db779d" "4193 1c2d3e4f"; do set -- $p; gh pr view "$1"; done',
    'r="804 MERGED"; set -- $r; echo "$2"',
    "set -- ${r}",
    "set -- first $r",
    "set $r",
    "set - $r",
    "set -e -- $r",
    "while read -r line; do\n  set -- $line\n  echo $1\ndone < f",
    'files="a.md b.md"; for f in $files; do wc -l "$f"; done',
    "files=$(git diff --name-only)\nfor f in $files; do echo $f; done",
    'files="$(git diff --name-only)"; for f in $files; do echo $f; done',
    "files=`ls`; for f in $files; do echo $f; done",
    'list="a"; list+=" b"; for x in $list; do echo $x; done',
    "names=(a b); names=$(ls); for n in $names; do echo $n; done",
    'if true; then ids="1 2"; for i in ${ids}; do echo $i; done; fi',
    "if true; then set -- $r; else set -- a; fi",
    "if true; then set -- a; else set -- $r; fi",
    "echo it\\'s; set -- $r; echo it\\'s",
    'local names="a b"; for n in $names; do echo $n; done',
    "emulate sh -c 'true'; set -- $r",
    "set \\\n  -- $r",
    "set -a && parts='a b'; set -- $parts",
    "typeset -a out && r='a b' && set -- $r",
    "r='a b'; read -ra parts <<< $r; set -- $r",
    "emulate -L zsh && bash x; set -- $r",
    "unsetopt shwordsplit; set -- $r",
    "unsetopt  shwordsplit; set -- $r",
    "echo shwordsplit; set -- $r",
    "set -- $r; emulate sh",
]
QUIET = [
    'r="804 MERGED"; set -- ${=r}; echo "$2"',
    "files=$(ls); for f in ${(f)files}; do echo $f; done",
    "files=(a.md b.md); set -- $files",
    'files=(a.md b.md); for f in $files; do echo "$f"; done',
    'files=(a.md b.md); for f in "${files[@]}"; do echo "$f"; done',
    "read -rA parts; set -- $parts",
    "typeset -a parts; set -- $parts",
    'set -- "$r"',
    "set -- $argv",
    "set -- a b",
    "set -euo pipefail; echo $r",
    "p=abc; set -- $p",
    "set -A arr a b; set -- $arr",
    "set -A arr $r",
    "set -o $option",
    "n=$((1 + 2)); for i in $n; do echo $i; done",
    'dir="/tmp/My Documents"; for d in $dir /usr; do ls -d "$d"; done',
    "for f in $(ls); do echo $f; done",
    "for f in a b; do echo $f; done",
    "dir=$(pwd); for f in $dir/*.md; do echo $f; done",
    "for f in $files; do echo $f; done",
    'x="$1"; for f in $x; do echo $f; done',
    "setopt sh_word_split; set -- $r",
    "emulate sh; set -- $r",
    "set -eo shwordsplit; set -- $r",
    "set -euo pipefail -o shwordsplit; set -- $r",
    'read -r -A parts <<< "$r"; set -- $parts',
    "typeset -r -a parts; set -- $parts",
    "emulate -LR sh; set -- $r",
    "set -A parts a b; set -- $parts",
    "bash -c 'set -- $r'",
    "bash -s <<'EOF'\nset -- $r\nEOF",
    "# set -- $r\ntrue",
    "git commit -m 'explain set -- $var'",
    "echo set -- $r",
    "echo 'first; set -- $r'",
    'echo "a \\" b; set -- $r"',
    "local -a parts; set -- $parts",
    "declare -a parts; set -- $parts",
    "emulate bash; set -- $r",
    "emulate ksh; set -- $r",
    "for d in $path; do echo $d; done; set -- $fpath",
    "ALLOW_ZSH_UNSPLIT=1; set -- $r",
    'dir="/tmp/My Documents"; set -- "$dir"',
    'dir="/tmp/My Documents"; set -- "${dir}"; for d in "$dir"; do ls "$d"; done',
    "",
]

failures = total = 0


def check(ok, label):
    global failures, total
    total += 1
    failures += not ok
    print(("PASS" if ok else "FAIL") + f": {label}")


def run(stdin, **shells):
    env = {k: v for k, v in os.environ.items() if k not in ("SHELL", "CLAUDE_CODE_SHELL")}
    return subprocess.run([sys.executable, HOOK], input=stdin, text=True, capture_output=True,
                          encoding="utf-8", check=True, env={**env, **shells})


def payload(command):
    return json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                       "tool_input": {"command": command}})


def denies(done):
    if not done.stdout:
        return False
    return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


for cases, expected in ((DENY, True), (QUIET, False)):
    for command in cases:
        done = run(payload(command), SHELL="/bin/zsh")
        check(denies(done) is expected and not done.stderr,
              f"{'denies' if expected else 'quiet'} {command!r} {done.stderr}")

check(not run(payload(DENY[0]), SHELL="/bin/bash").stdout, "bash splits, so bash is quiet")
check(not run(payload(DENY[0])).stdout, "an unknown shell is quiet")
check(denies(run(payload(DENY[0]), SHELL="/bin/bash", CLAUDE_CODE_SHELL="/opt/homebrew/bin/zsh")),
      "CLAUDE_CODE_SHELL wins over SHELL")
check(not run(payload(DENY[0]), SHELL="/bin/zsh", CLAUDE_CODE_SHELL="/bin/bash").stdout,
      "CLAUDE_CODE_SHELL=bash is quiet under a zsh login shell")
reason = json.loads(run(payload(DENY[0]), SHELL="/bin/zsh").stdout)[
    "hookSpecificOutput"]["permissionDecisionReason"]
check("`set -- $p`" in reason and "`${=p}`" in reason and "`${(f)p}`" in reason
      and '`"$p"`' in reason, "the denial names the form, both fixes and the quoted form")
broken = run("not json", SHELL="/bin/zsh")
check(not broken.stdout and "not checked" in broken.stderr, "a bad payload is named on stderr")

print(f"{total - failures}/{total} passed")
sys.exit(1 if failures else 0)

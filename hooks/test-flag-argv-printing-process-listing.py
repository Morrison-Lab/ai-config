#!/usr/bin/env python3
"""Tests for flag-argv-printing-process-listing.py.

Run: python3 hooks/test-flag-argv-printing-process-listing.py

The silent cases are as load-bearing as the firing ones: the remedy the
warning recommends (`pgrep -f`, `ps -o pid,comm`) must not itself draw the
warning, or the guard teaches nothing.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                    "flag-argv-printing-process-listing.py")
FAILURES = []


def run(command, tool="Bash", env_extra=None):
    payload = {"tool_name": tool, "tool_input": {"command": command}}
    env = dict(os.environ)
    env.pop("ANTIGRAVITY_AGENT", None)
    env.update(env_extra or {})
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, text=True, timeout=30, env=env)
    if p.returncode != 0 or p.stderr.strip():
        FAILURES.append(f"{command!r}: rc={p.returncode} stderr={p.stderr!r}")
    return p.stdout.strip()


def check(command, want_fire, **kw):
    got = run(command, **kw)
    if bool(got) != want_fire:
        FAILURES.append(f"{command!r}: expected "
                        f"{'fire' if want_fire else 'silence'}, got "
                        f"{'fire' if got else 'silence'}")
        return None
    if got:
        out = json.loads(got)
        hso = out.get("hookSpecificOutput", {})
        if hso.get("hookEventName") != "PreToolUse" or not hso.get("additionalContext"):
            FAILURES.append(f"{command!r}: malformed output {out!r}")
        if "permissionDecision" in hso:
            FAILURES.append(f"{command!r}: a warn hook must not set permissionDecision")
        return out
    return None


# ------------------------------------------------------------- the real case
check('ps -eo pid,etime,command | grep -E "itpm2|curl" | grep -v grep', True)

# ------------------------------------------------------------------ fires
for cmd in [
    "ps aux",
    "ps aux | grep curl",
    "ps ax",
    "ps x",
    "ps -aux",
    "ps -ef",
    "ps -eF",
    "ps -f -p 123",
    "ps -o pid,args",
    "ps -opid,cmd",
    "ps -o pid= -o args=",
    "ps --format pid,command",
    "ps --format=pid,args",
    "ps -O args",
    "ps axce",
    "ps -C curl -o pid,args",
    "pgrep -af curl",
    "pgrep -a -f curl",
    "pgrep --list-full curl",
    "pstree -a",
    "pstree -ap 1",
    "top -bc -n1",
    "top -b -n 1 -c",
    "cat /proc/1234/cmdline",
    "tr '\\0' ' ' < /proc/$pid/cmdline",
    "sudo ps aux",
    "timeout 5 ps aux",
    "watch -n1 ps aux",
    "FOO=1 ps -ef",
    "bash -c 'ps aux | grep curl'",
    "sleep 1; ps -ef | head",
    "if true; then ps aux; fi",
    # review round 1 (measured on procps-ng 4.0.4): -O preloads `command`
    "ps -O rss -e",
    "ps -e -O pid",
    "ps O rss",
    # BSD `e` prints environments even under an explicit -o format
    "ps axe -o pid,comm",
    "ps -e -o pid,comm e",
    "ps -e eo pid,comm",
    # wrappers that run the listing
    "pgrep -f curl | xargs ps -fp",
    "pgrep -f curl | xargs ps -o pid,args -p",
    "setsid ps aux",
    "flock /tmp/l ps aux",
    "sudo -u me ps aux",
    # command substitutions, quoted or not
    'out="$(ps -eo pid,args)"; echo "$out"',
    "printf '%s\\n' \"$(pgrep -af curl)\"",
    'echo "$(ps aux)"',
    "echo `ps aux`",
    "echo $(ps aux)",
    # remote and container listings print into the same transcript
    "ssh host ps aux",
    "ssh host 'ps aux'",
    "ssh -i key -p 22 host 'ps -ef | grep curl'",
    "docker exec c ps aux",
    "kubectl exec p -- ps aux",
    "docker exec c sh -c 'ps aux'",
    "busybox ps",
    "busybox ps -o pid,args",
    # per-thread /proc paths
    "cat /proc/1234/task/1235/cmdline",
    # review round 2 (measured on procps-ng 4.0.4)
    "ps -e --context",
    "ps -e -o%a",
    "ps aux > out",
    "ps aux 2>/dev/null | grep curl",
    "top -b -n1 --cmdline-toggle",
    "grep curl /proc/1/cmdline",
    "timeout 5 ps aux",
    "ssh -p 22 host ps aux",
    # review round 3 (measured): a dashless PID list switches to BSD output
    "ps 1234",
    "ps aux | awk '{print $12}'",
    # review round 7: a tester fed a /proc file on stdin prints it
    "xargs -0 -n1 echo < /proc/1/environ",
    # review round 8 (measured): a dashed BSD cluster with trailing letters
    "ps -auxf",
    "ps -aufx",
    "ps -ux",
    # ai-config#4408: a heredoc body that runs
    "cat <<EOF\nlist: $(ps aux)\nEOF",
    "cat <<-EOF\n\tlist: `ps aux`\n\tEOF",
    "cat <<EOF\ndon't miss $(ps aux)\nEOF",
    "cat <<'A' <<B\nplain\nA\n$(ps aux)\nB",
    "bash <<'EOF'\nps aux\nEOF",
    "cat <<'EOF' | bash\necho $(ps aux)\nEOF",
    # review round 9 (measured): an unquoted $(...) operand must not cut argv
    "ps -p $(pgrep -f probe) -o pid,etime,command",
    "ps -p $(cat /tmp/probe.pid) -o pid,etime,args",
    "ps -p $(pgrep -f probe) -f",
    "ps -q $(pgrep -f probe) -o args=",
    "ps -p `pgrep -f probe` -o args",
    "grep curl <(ps aux)",
    "xargs -0 printf '%s\\n' < /proc/1/environ",
    "cat /proc/$pid/cmdline",
    "ps aux | grep foo | awk '{print $2}'",
    'ps "$pid"',
    "ps 12,34",
    # no-value wrapper flags and env assignments do not hide the lister
    "sudo -E ps aux",
    "sudo -n ps -ef",
    "xargs -0 ps -fp",
    "pgrep -f x | xargs -r ps -o pid,args -p",
    "watch -d ps aux",
    "env FOO=1 ps -ef",
    "sudo -u me -E ps aux",
    # review round 4: a K=V option value, and exec past global options
    "ssh -o StrictHostKeyChecking=no host ps aux",
    "docker exec -e FOO=bar c ps aux",
    "kubectl -n ns exec pod -- ps aux",
    "docker compose exec web ps aux",
    "ssh -v host ps aux",
    "ps 2 2>/dev/null",
    "ps aux 2>/dev/null",
    # review round 5: another command's discard does not silence this one
    "nohup curl -s https://x >/dev/null 2>&1 & sleep 1; ps aux | grep curl",
    "curl -s https://x > /dev/null & ps -eo pid,etime,command | grep curl",
    "ps -eo pid,etime,command | grep curl; make >/dev/null",
    "ps aux | grep curl && wc -l f",
    # a filter alone still prints the matched lines
    "ps aux | grep curl",
    "ps aux | grep curl | head",
]:
    check(cmd, True)

# ----------------------------------------------------------------- silent
for cmd in [
    "pgrep -f curl",
    "pgrep -fl curl",
    "pkill -f curl",
    "ps",
    "ps -e",
    "ps -p 123",
    "ps -C curl",
    "ps -eo pid,etime,comm",
    "ps -o pid,comm -p 123",
    "ps -ef -o pid,comm",
    "ps axc",
    "ps axo pid,comm",
    "top -b -n1",
    "pstree -p",
    'echo "ps aux"',
    'git commit -m "never run ps aux on a shared host"',
    'git commit -m "see /proc/1/cmdline"',
    "ls /proc/1",
    "grep -rn 'ps -ef' docs/",
    # review round 1: a letter inside an attached value is not an option
    "ps -Cx",
    "ps -Cxterm",
    "ps -pxx",
    "ps -Ux",
    # existence tests on /proc files print no contents
    "[ -e /proc/$pid/cmdline ] && echo alive",
    "test -r /proc/1/environ",
    "ls /proc/*/cmdline",
    "grep -l curl /proc/*/cmdline",
    # container CLIs outside `exec`, and single-quoted text, run nothing
    "docker ps -a",
    "docker ps --format '{{.ID}}'",
    "echo '$(ps aux)'",
    "busybox ps -o pid,comm",
    # ai-config#4408: a heredoc body that runs nothing
    "cat <<EOF\nrun ps aux to list processes\nEOF",
    "cat <<EOF\nescaped \\$(ps aux) text\nEOF",
    "cat <<\\EOF\nnever $(ps aux)\nEOF",
    "cat <<EOF\nnot expanded here: <(ps aux)\nEOF",
    "cat <<EOF\npids: $(pgrep -f worker)\nEOF",
    "cat <<'A' <<B\n$(ps aux)\nA\nplain\nB",
    # review round 2: quoted heredoc bodies and comments run nothing
    "git commit -m \"$(cat <<'EOF'\nWarn when `ps aux` prints argv\nEOF\n)\"",
    "git commit -F - <<'EOF'\nWarn on `ps aux` listings\nEOF",
    "gh pr create --body \"$(cat <<'EOF'\nRemedy: replace `ps -ef` with `pgrep -f`.\nEOF\n)\"",
    "cat > notes.md <<'EOF'\nnever run $(ps aux) here\nEOF",
    "ls  # avoid `ps aux` here",
    # a wrapper's walk stops at a program that is not a wrapper
    "sudo docker ps -f name=web",
    "timeout 10 docker ps -af status=exited",
    "ssh host docker ps -f name=x",
    "timeout 5 grep ps file",
    "sudo grep -n ps file",
    # BSD `c` swaps argv for the name in every column
    "ps -ef c",
    "ps -e -o pid,cmd c",
    "ps -e -o pid,args c",
    # existence tests behind a wrapper, and a /proc path used as a pattern
    "timeout 5 test -r /proc/1/environ",
    "rg -n /proc/1/cmdline hooks",
    # `top -c` reverses the toprc state; plain batch mode is the default-off case
    "top -b -n1",
    # review round 3: -N takes no value; own argv is not another's
    "ps -N -C bash",
    "cat /proc/self/cmdline",
    "cat /proc/$$/cmdline",
    "ps -p 1234",
    "ps -p $pid -o pid,comm",
    # review round 4: output that never reaches the transcript
    "ps -ef | grep -c marker",
    "ps aux | wc -l",
    "cat /proc/1/cmdline | wc -c",
    "ps aux >/dev/null",
    "ps aux > /dev/null 2>&1",
    "ps aux | grep curl | wc -l",
    "pgrep -af x | grep -q curl",
    # the session's own environment is out of scope
    "cat /proc/self/environ",
    "cat /proc/$$/environ",
    "ps --help all",
    "ps --version",
    "ps $$",
    "echo /proc/1/cmdline",
    "ps -axo pid,comm",
    "ps -p $(pgrep -f probe) -o pid,etime,comm",
    # review round 9: message text behind a wrapper is not a command
    'timeout 60 git commit -m "Warn on argv listings.\n\nps aux and ps -ef print argv."',
    'env GIT_EDITOR=true git commit -m "Docs.\n\nps -ef prints argv"',
    'timeout 60 gh pr comment 5 --body "Measured.\nps aux leaked a token"',
    # a /proc path given as a search pattern
    "git grep -n '/proc/$pid/cmdline'",
    "grep -rn -e '/proc/1/cmdline' hooks",
    "make >/dev/null; ps aux | wc -l",
    "ps aux 2>&1 | wc -l",
    "ps -p 1 2>/dev/null",
    "ps -o pid,comm -p $pid 2>&1",
]:
    check(cmd, False)

# ------------------------------------------------- bounded on pathological input
import time
for n in (2000, 16000):
    start = time.monotonic()
    run("echo " + "$( " * n)
    elapsed = time.monotonic() - start
    if elapsed > 5:
        FAILURES.append(f"unclosed $( x{n} took {elapsed:.1f}s (bound 5s)")

# --------------------------------------------------------- tool and payload
check("ps aux", False, tool="Read")
for bad in ["not-a-dict", 42, ["a"], None]:
    p = subprocess.run([sys.executable, HOOK],
                       input=json.dumps({"tool_name": "Bash", "tool_input": bad}),
                       capture_output=True, text=True, timeout=30)
    if p.returncode != 0 or p.stdout.strip() or p.stderr.strip():
        FAILURES.append(f"tool_input={bad!r}: expected silent rc=0, got "
                        f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}")
p = subprocess.run([sys.executable, HOOK], input="not json",
                   capture_output=True, text=True, timeout=30)
if p.returncode != 0 or p.stdout.strip():
    FAILURES.append("malformed stdin should fail open silently")

# ------------------------------------------------- the quoted command is exact
out = check("ps aux 2>/dev/null", True)
if out is not None and "`ps aux` lists" not in out["hookSpecificOutput"]["additionalContext"]:
    FAILURES.append("redirect tokens leaked into the quoted command")

# ---------------------------------------------------------- output channels
out = check("ps aux", True)
if out is not None and "systemMessage" not in out:
    FAILURES.append("systemMessage missing outside Antigravity")
out = check("ps aux", True, env_extra={"ANTIGRAVITY_AGENT": "1"})
if out is not None and "systemMessage" in out:
    FAILURES.append("systemMessage must be omitted under Antigravity")

if FAILURES:
    print(f"{len(FAILURES)} failure(s):")
    for f in FAILURES:
        print("  -", f)
    sys.exit(1)
print("all flag-argv-printing-process-listing tests passed")

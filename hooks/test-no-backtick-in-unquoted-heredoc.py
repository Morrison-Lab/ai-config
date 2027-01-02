#!/usr/bin/env python3
"""Tests for hooks/no-backtick-in-unquoted-heredoc.py (ai-config#3230).

`bash` itself settles the DENY and PASS cases marked `run`: the body must lose
its code span in bash exactly when the hook denies.

Run: python3 hooks/test-no-backtick-in-unquoted-heredoc.py [hook path]
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = (os.path.realpath(sys.argv[1]) if len(sys.argv) > 1
        else os.path.join(HERE, "no-backtick-in-unquoted-heredoc.py"))
SPAN = "The branch `zz-none` records it."

# (name, command, denied, settle it with bash)
CASES = [
    ("the incident: a code span in an unquoted body", f"cat <<EOF\n{SPAN}\nEOF", True, True),
    ("a script fed to python", f"python3 - <<PY\nprint('''{SPAN}''')\nPY", True, True),
    ("<<- with a tab-indented closer", f"cat <<-EOF\n\t{SPAN}\n\tEOF", True, True),
    ("inside a command substitution", f'echo "$(cat <<EOF\n{SPAN}\nEOF\n)"', True, True),
    ("the second heredoc of one line", f"cat <<'A' - <<B\nplain\nA\n{SPAN}\nB", True, True),
    ("after an earlier body with a lone apostrophe",
     f"cat <<'A'\ndon't\nA\ncat <<B\n{SPAN}\nB", True, True),
    ("after a comment with an apostrophe", f"# don't\ncat <<B\n{SPAN}\nB", True, True),
    ("after a hash that follows an inner expansion", f"y=${{x%% ${{z}} #*}}; cat <<B\n{SPAN}\nB", True, True),
    ("after a hash in an expansion", f"y=${{x%% #*}}; cat <<B\n{SPAN}\nB", True, True),
    ("after a comment that follows an expansion", f"y=${{x%% #*}} # don't\ncat <<B\n{SPAN}\nB", True, True),
    ("after a comment in backticks in an expansion", f"x=${{y:-`: a # it's`}}\ncat <<B\n{SPAN}\nB", True, True),
    ("after a comment that follows a process id and a brace", f"echo $${{x # }} don't\ncat <<B\n{SPAN}\nB", True, True),
    ("two backslashes leave the backtick live", "cat <<EOF\na \\\\`zz-none` zz\nEOF", True, False),
    ("a quoted delimiter", f"cat <<'EOF'\n{SPAN}\nEOF", False, True),
    ("a double-quoted delimiter", f'cat <<"EOF"\n{SPAN}\nEOF', False, True),
    ("a backslashed delimiter", f"cat <<\\EOF\n{SPAN}\nEOF", False, True),
    ("escaped backticks", "cat <<EOF\nThe branch \\`zz-none\\` records it.\nEOF", False, True),
    ("a variable only", "cat <<EOF\n$HOME and $(echo x)\nEOF", False, False),
    ("a backtick after the body", "cat <<EOF\nplain\nEOF\necho `echo x`", False, False),
    ("an opener in a single-quoted message",
     f"echo 'see cat <<EOF\n{SPAN}\nEOF\n'", False, True),
    ("an opener in a comment", "# cat <<EOF\necho `echo x`\n# EOF\nEOF=1", False, False),
    ("a here-string", "cat <<< word\necho `echo x`\nword", False, False),
    ("a shift in arithmetic", "echo $((1<<2))\necho `echo x`", False, False),
    ("no heredoc", "echo `echo x`", False, False),
]


def decision(tool, command):
    done = subprocess.run(
        [sys.executable, "-X", "utf8", HOOK], encoding="utf-8", capture_output=True, check=True,
        input=json.dumps({"tool_name": tool, "tool_input": {"command": command}}))
    if done.stderr:
        return "error: " + done.stderr
    if not done.stdout:
        return None
    return json.loads(done.stdout)["hookSpecificOutput"]


def main():
    wrong = 0

    def check(name, ok):
        nonlocal wrong
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        wrong += not ok

    bash = shutil.which("bash")
    for name, command, denied, run in CASES:
        got = decision("Bash", command)
        check(name, got is None if not denied
              else isinstance(got, dict) and got["permissionDecision"] == "deny")
        if run and bash and os.name == "posix":
            out = subprocess.run([bash, "-c", command], capture_output=True, text=True, check=False)
            check(f"  bash agrees: {name}", ("`zz-none`" not in out.stdout) == denied)
    reason = decision("Bash", CASES[0][1])["permissionDecisionReason"]
    check("the refusal shows the line and the fix", SPAN in reason and "<<'EOF'" in reason)
    check("another tool passes", decision("Write", CASES[0][1]) is None)
    print(f"{'FAILED' if wrong else 'passed'}: {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

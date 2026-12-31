#!/usr/bin/env python3
"""Tests for hooks/no-satisfied-waiter.py (ai-config#3880).

Run: python3 hooks/test-no-satisfied-waiter.py [hooks/no-satisfied-waiter.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-satisfied-waiter.py")
LOOP = "; do sleep 5; done"

# Each runs in a folder that holds `log` ("Reviewed-Commit: abc exit$ 1 $-", "exit 0", and
# the text `$(echo exit)`), `other` ("nothing here"), `sub/log` ("deep"), `big`
# (over the size cap, "exit" first), an empty `-x` and `grep`, `semicolon` ("no;way"),
# `colon` ("exit:u", "exit1"), "exit" in `1log`, `[l]og` and `l{o,x}g` and, where
# there are such, a pipe `fifo`.
# HOME is that folder too, and HERE stands for its path.
DENY = [
    # The 2026-09-22 command, with the transcript's name set on the same line.
    f't=log; until grep -q "Reviewed-Commit" "$t"{LOOP}; echo "VERDICT PRESENT"',
    f"until grep -q Reviewed-Commit log{LOOP}",
    f"while ! grep -q Reviewed-Commit log{LOOP}",
    f"until grep -q Reviewed-Commit log 2>/dev/null{LOOP}",
    f"until grep -q Reviewed-Commit log &> /dev/null{LOOP}",
    f"until grep Reviewed-Commit log{LOOP}",
    "until grep -q Reviewed-Commit log\ndo\n  echo waiting\n  sleep 5\ndone\necho finished",
    f"until grep -qE '^exit [0-9]+$' log{LOOP}",
    f"until grep -qi -F reviewed-commit log{LOOP}",
    f'until grep -q "ex[i]t" log{LOOP}',
    f"until grep -q -e exit log{LOOP}",
    f"until grep -q -- exit log{LOOP}",
    f"until grep -q -e exit -- log{LOOP}",
    f"until grep -q exit -- log{LOOP}",
    f"until egrep -q 'exit|done' log{LOOP}",
    *([f"until /usr/bin/grep -q exit log{LOOP}"] if os.path.exists("/usr/bin/grep") else []),
    f"until grep -q exit other log{LOOP}",
    f"until grep -q exit ~/log{LOOP}",
    "until grep -q exit log; do if true; then sleep 5; fi; done",
    f'until grep -q exit "$HOME/log"{LOOP}',
    f't=log; until grep -q exit "${{t}}"{LOOP}',
    f'p=exit; until grep -q "$p" log{LOOP}',
    f"until grep -q '^exit' \"$HOME/log\"{LOOP}; echo 'finished'",
    f'echo "it\'s on"; until grep -q exit "$HOME/log"{LOOP}; echo "it\'s over"',
    f"until grep -q deep sub/log{LOOP}",
    f"cd HERE/sub && until grep -q deep log{LOOP}",
    f"sleep 30; until grep -q exit log{LOOP}",
    f"echo waiting; until grep -q exit log{LOOP}",
    f"(until grep -q exit log{LOOP}) && echo finished",
    f"timeout 600 bash -c 'until grep -q exit log{LOOP}'",
    f"cd HERE/sub && timeout 600 bash -c 'until grep -q deep log{LOOP}'",
    f"timeout 600 bash -c 'until grep -q exit log{LOOP}' 2>&1",
]
QUIET = [
    f"until grep -q '^VERDICT' log{LOOP}",  # false now, so the loop does wait
    f"while ! grep -q '^VERDICT' log{LOOP}",
    f"timeout 600 bash -c 'until grep -q VERDICT log{LOOP}'",
    f"while grep -q exit log{LOOP}",  # waits for text to go away
    f"until ! grep -q exit log{LOOP}",
    f"until grep -q exit missing{LOOP}",
    f"until grep -q exit log missing{LOOP}",
    f"until grep -q exit .{LOOP}",
    f"until grep -rq exit .{LOOP}",
    f"until grep -q exit lo*{LOOP}",
    f"until grep -q exit [l]og{LOOP}",  # a file has that name, and the shell reads `log`
    f"until grep -q exit l{{o,x}}g{LOOP}",
    f'p=exit; until grep -q "$p:u" colon{LOOP}',  # zsh changes the case of `$p`
    f'p=exit; until grep -q "$p[1]" colon{LOOP}',
    f"_=log; until grep -q exit $_{LOOP}",  # the shell sets `_` again
    f"until grep -q ex[i]t log{LOOP}",  # the shell may turn it into a file's name
    f"until grep -q 'no\nway' semicolon{LOOP}",
    f'until grep -q exit "$unknown"{LOOP}',
    f't=$(ls -t | tail -1); until grep -q exit "$t"{LOOP}',
    f't="$(echo log)"; until grep -q exit "$t"{LOOP}',
    f'until grep -q "$(echo exit)" log{LOOP}',
    f"until grep -q exit log && grep -q x other{LOOP}",
    f"until grep exit log | grep -q 1{LOOP}",
    f"until tail -1 log | grep -q exit{LOOP}",
    f"until [ -f log ]{LOOP}",
    f"until grep -q exit < log{LOOP}",
    f"until grep -q -f log log{LOOP}",
    f"until grep -qz exit log{LOOP}",  # an option that the hook does not list
    f"until grep -q{LOOP}",
    f"until grep -q exit log -x{LOOP}",  # `-x` is an option here, not the file
    # The shell leaves these dollar signs alone, so `grep` looks for `$p` itself.
    f"p=exit; until grep -q '$p' log{LOOP}",
    f'p=exit; until grep -q "\\$p" log{LOOP}',
    f'until grep -q "exit\\$" log{LOOP}',  # here `$` is the end of the line
    f"p=exit # it's set\nuntil grep -q '$p' log{LOOP}",
    f"p=exit; echo a;# it's set\nuntil grep -q '$p' log{LOOP}",
    f'p=exit; until grep -q "$-" log{LOOP}',
    # One string and a quote mark, so no loop runs.
    f"echo $'a\\'; until grep -q exit log{LOOP}; echo b' \\'",
    f"until grep -qe exit log{LOOP}",  # an option that the hook does not list
    f"t=log; bash -c 'until grep -q exit $t{LOOP}'",  # `t` was not exported
    # What the loop reads was set in a way that the hook does not follow.
    f"t=log; printf -v t other; until grep -q exit $t{LOOP}",
    f"t=log; printf -vt other; until grep -q exit $t{LOOP}",
    f"t=log; echo $[t=5]; until grep -q exit $t{LOOP}",
    f't=; echo ${{t:=VERDICT}}; until grep -q "$t" log{LOOP}',
    f"HOME=sub; until grep -q exit ~/log{LOOP}",
    f"PATH=/nonexistent; until grep -q exit log{LOOP}",
    f"export LC_ALL=C; until grep -q exit log{LOOP}",
    f"until /no/such/grep -q exit log{LOOP}",
    f"until ./grep -q exit log{LOOP}",  # another program with the same name
    f"HOME=sub bash -c 'until grep -q exit ~/log{LOOP}'",
    # Outside the one form that the hook reads.
    f'export t=log; until grep -q exit "${{t}}"{LOOP}',
    f"bash -c 'until grep -q exit log{LOOP}' > out",
    f't=log; bash -c "until grep -q exit $t{LOOP}"',
    f"bash -c 't=log; until grep -q exit \"$t\"{LOOP}'",
    f"bash -c 'until grep -q exit $HOME/log{LOOP}'",
    f"until grep -q exit log{LOOP} > log",  # emptied before the first `grep`
    f"until grep -q exit log{LOOP} > /dev/null.log",
    f"until grep -q exit 1log{LOOP} >&1log",
    f"(until grep -q exit log{LOOP}) &> log",
    f"until grep -q exit log{LOOP} < <(truncate -s0 log)",
    f"set -P; until grep -q exit log{LOOP}",
    f"cd -P HERE/sub; until grep -q deep log{LOOP}",
    f"cd missing; until grep -q exit log{LOOP}",
    f"cd HERE/sub/..; until grep -q exit log{LOOP}",
    f"cd HERE/sub sub; until grep -q deep log{LOOP}",
    f"t=log; echo $((t=5)); until grep -q exit $t{LOOP}",
    f"t=log; r=t; echo ${{!r:=x}}; until grep -q exit $t{LOOP}",
    f"t=; until grep -q $t exit log{LOOP}",
    f"t='a b'; until grep -q $t log{LOOP}",
    f't="~/log"; until grep -q exit "$t"{LOOP}',
    f"RANDOM=exit; until grep -q $RANDOM log{LOOP}",
    f't=other; bash -c "t=log; until grep -q exit $t{LOOP}"',
    f"cd sub; until grep -q deep log{LOOP}",  # `CDPATH` may lead elsewhere
    f"path=HERE; until grep -q exit log{LOOP}",  # zsh sets `PATH` from it
    f"env -C sub bash -c 'until grep -q exit log{LOOP}'",
    f"bash -c 'until grep -q exit log{LOOP}' name",
    f"bash -c 'until grep -q $(echo exit) log{LOOP}'",
    # The file can change while the first wait still runs.
    f"until grep -q nope log{LOOP}; until grep -q exit log{LOOP}",
    f"bash -c 'until grep -q nope log{LOOP}'; until grep -q exit log{LOOP}",
    # An earlier command can empty the file or write it again.
    f": > log; until grep -q exit log{LOOP}",
    f"bash -c 'rm -f log'; until grep -q exit log{LOOP}",
    f"rm -f log; until grep -q exit log{LOOP}",
    f"./job > log 2>&1 & until grep -q exit log{LOOP}",
    f"echo start > log; until grep -q exit log{LOOP}",
    f"./job & bash -c 'until grep -q exit log{LOOP}'",
    f"echo a || until grep -q exit log{LOOP}",
    f't="$(./restart)"; until grep -q exit log{LOOP}',
    f'export t="$(./restart)"; until grep -q exit log{LOOP}',
    f'echo "started $(./restart)"; until grep -q exit log{LOOP}',
    f"echo `./restart`; until grep -q exit log{LOOP}",
    # A folder change that the loop does not see.
    f"(cd HERE/sub); until grep -q deep log{LOOP}",
    f"cd HERE/sub & until grep -q deep log{LOOP}",
    f"cd HERE/sub &\nuntil grep -q deep log{LOOP}",
    f"cd HERE/sub && echo a & until grep -q deep log{LOOP}",
    f"t=$(cd HERE/sub && echo); until grep -q deep log{LOOP}",
    f"cd HERE/sub || exit 1; until grep -q deep log{LOOP}",
    # Files that are not searched.
    f"until grep -q exit big{LOOP}",
    f"until grep -q exit fifo{LOOP}",
    # Loops that are not waits, and text that only shows one.
    "until grep -q exit log; do echo x >> log; done",
    "until grep -q exit log; do ./step; done; sleep 5",
    "until grep -q exit log; do echo sleep; done",
    "while read -r line; do grep -q exit log; sleep 1; done < log",
    "until grep -q exit log; sleep 5; do echo waiting; done",  # `sleep` ends the condition
    "for i in $(seq 60); do grep -q exit log && break; sleep 5; done",
    "while true; do if grep -q exit log; then break; fi; sleep 5; done",
    "grep -q exit log && echo finished",
    f"git commit -m 'until grep -q exit log{LOOP}'",
    f"echo 'until grep -q exit log{LOOP}'",
    f"cat <<'EOF'\nuntil grep -q exit log{LOOP}\nEOF",
    "until grep -q 'exit log; do sleep 5; done",  # an open quote does not parse
    f"ALLOW_SATISFIED_WAITER=1; until grep -q exit log{LOOP}",
]


def run(payload, folder):
    """`(exit status, stdout, stderr)` of the hook on PAYLOAD."""
    env = {**os.environ, "HOME": folder, "USERPROFILE": folder}
    done = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), env=env, cwd=folder,
                          capture_output=True, encoding="utf-8", check=False)
    return done.returncode, done.stdout, done.stderr


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def main():
    results = []

    def check(name, passed):
        results.append(passed)
        if not passed:
            print(f"FAIL: {name}")

    with tempfile.TemporaryDirectory() as made:
        # The form that a shell command on Windows can hold too.
        folder = os.path.realpath(made).replace(os.sep, "/")
        write(os.path.join(folder, "-x"), "")
        write(os.path.join(folder, "grep"), "")
        write(os.path.join(folder, "log"),
              "Reviewed-Commit: abc exit$ 1 $-\nexit 0\n$(echo exit)\n")
        write(os.path.join(folder, "big"), "exit\n")
        os.truncate(os.path.join(folder, "big"), 20_000_001)
        if hasattr(os, "mkfifo"):
            os.mkfifo(os.path.join(folder, "fifo"))
        write(os.path.join(folder, "other"), "nothing here\n")
        write(os.path.join(folder, "semicolon"), "no;way\n")
        write(os.path.join(folder, "colon"), "exit:u\nexit1\n")
        for name in ("1log", "[l]og", "l{o,x}g"):
            write(os.path.join(folder, name), "exit\n")
        os.mkdir(os.path.join(folder, "sub"))
        write(os.path.join(folder, "sub", "log"), "deep\n")

        def call(command, tool="Bash"):
            command = command.replace("HERE", folder)
            return run({"tool_name": tool, "tool_input": {"command": command},
                        "cwd": folder}, folder)

        for command in DENY:
            status, out, err = call(command)
            check(f"deny {command!r} {err}", status == 0 and '"deny"' in out)
        for command in QUIET:
            check(f"quiet {command!r}", call(command) == (0, "", ""))
        check("Monitor is read too", '"deny"' in call(DENY[1], "Monitor")[1])
        check("other tools are not", call(DENY[1], "PowerShell") == (0, "", ""))
        out = call(DENY[0])[1]
        check("the reason names the grep", "until `grep -q Reviewed-Commit $t`" in out)
        check("the reason never shows the line, which can hold a secret", "abc" not in out)
        check("the reason comes from its message file",
              "a marker file that the job writes" in out)
        check("the reason names the override", "ALLOW_SATISFIED_WAITER=1;" in out)
        status, out, err = run([], folder)
        check("trouble denies nothing and says so",
              status == 0 and out == "" and "not gating" in err)

    print(f"{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())

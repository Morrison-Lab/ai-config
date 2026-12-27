#!/usr/bin/env python3
"""Regression tests for no-credential-file-read.py (ai-config#4780)."""
import json
import os
import subprocess
import sys
import tempfile

SUBJECT = sys.argv[1]
HOME = tempfile.mkdtemp()
# expanduser reads USERPROFILE on Windows, where Git Bash sets HOME to match it.
ENV = dict(os.environ, HOME=HOME, USERPROFILE=HOME)


def run(tool, inp, cwd=HOME):
    payload = json.dumps({"tool_name": tool, "tool_input": inp, "cwd": cwd})
    proc = subprocess.run([sys.executable, SUBJECT], input=payload,
                          capture_output=True, text=True, env=ENV, check=False)
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout.strip() and json.loads(proc.stdout)
    return out and out["hookSpecificOutput"]["permissionDecision"] or None


DENIED = [
    "cat ~/.config/canvas/token",
    "sed 's/token: .*/token: REDACTED/' ~/.config/canvas/token",
    "cat $HOME/.netrc", 'cat "$HOME/.netrc"', "cat < ~/.netrc",
    "head -n 3 ~/.config/gh/hosts.yml | tail -1",
    "cd /tmp && grep login ~/.netrc", "grep -v x ~/.netrc", "grep -e x ~/.netrc",
    "cat .netrc",  # relative to cwd, which is HOME here
    "base64 ~/.ssh/id_ed25519",
    "FOO=1 cat ~/.aws/credentials",
    "(cat ~/.git-credentials)",
    "echo $(cat ~/.netrc)",
    "echo `cat ~/.netrc`",
    'printf "%s" "$(cat ~/.config/canvas/token)"',
    "echo ALLOW_CREDENTIAL_READ=1; cat ~/.netrc",
    "cat $XDG_CONFIG_HOME/canvas/token",
    "cat ~/.config/myapp/api_token.json",
    # ai-config#5443: wrappers, cd, more readers, more stores
    'bash -c "cat ~/.netrc"', "sh -c 'head ~/.netrc'", 'eval "cat ~/.netrc"',
    "sudo bash -lc 'ls && cat ~/.netrc'", "env -S 'cat ~/.netrc'",
    "xargs cat ~/.netrc < /dev/null", "xargs -n 1 /bin/cat ~/.netrc",
    "ls | xargs bash -c 'cat ~/.netrc' _", "xargs -I {} env A=1 sh -c 'head ~/.netrc'",
    "cd ~/.config/canvas && cat token", "cd /tmp; cd ~; cat .netrc",
    "bash -c 'cd ~/.config/canvas && cat token'",
    "cp ~/.netrc /dev/stdout", "paste ~/.netrc", "column -t ~/.netrc", "fold ~/.netrc",
    "cat ~/.env", "cat ~/.claude/.credentials.json",
    "cat ~/.config/gcloud/legacy_credentials/me/adc.json",
    "timeout 5 cp ~/.netrc /dev/stdout", "xargs -P 4 -n 1 -I {} cp ~/.netrc /dev/stdout",
    "timeout 5 xargs cat ~/.netrc", "xargs timeout 5 cat ~/.netrc", "timeout 5 xargs sh -c 'cat ~/.netrc'",
    "/usr/bin/timeout 5 cat ~/.netrc", "/usr/bin/xargs cat ~/.netrc", "command /usr/bin/xargs -n 1 cat ~/.netrc",
    "/usr/bin/xargs -P 4 /bin/sh -c 'cat ~/.netrc'", "/usr/bin/env A=1 /bin/bash -c 'cat ~/.netrc'",
    "setsid cat ~/.netrc", "flock /tmp/l cat ~/.netrc", "watch -n 5 cat ~/.netrc",
    "< ~/.netrc cat", "2>/dev/null cat ~/.netrc", "echo \"$(<~/.netrc)\"", "echo $(< ~/.netrc)",
    "ALLOW_CREDENTIAL_READ=1 cd ~/.config/canvas && cat token",  # it lifts one command, and `cd` still moves
    "nice -n 5 timeout -k 5 10 bash -c 'cat ~/.netrc'", "xargs -P 4 -n 1 -I {} timeout -k 5 10 cat ~/.netrc",
    "timeout 5 cat ~/.netrc", "nice -n 5 /bin/cat ~/.netrc", "sudo -u me cat ~/.netrc",
    "while read f; do cat ~/.netrc; done", "if true; then head ~/.netrc; fi",
    "grep -L x ~/.netrc notes.md", "grep --color x ~/.netrc",
    # a `cd` this cannot resolve, or one in a subshell, leaves HOME, the starting directory
    'cd "$X" && cat .netrc', "(cd /tmp && ls); cat .netrc", "pushd /tmp; popd; cat .netrc",
    "cat ~/.netrc > /tmp/copy", "grep -C 3 x ~/.netrc", "cut -d= -f1 ~/.config/canvas/token",
]
ALLOWED = [
    'curl -H "Authorization: Bearer $(cat ~/.config/canvas/token)" https://x',
    "TOKEN=$(cat ~/.config/canvas/token) python3 upload.py",
    "test -s ~/.config/canvas/token && echo present",
    "cat ~/.ssh/id_ed25519.pub",
    "cat README.md",
    "ls -l ~/.config/canvas/",
    "ALLOW_CREDENTIAL_READ=1 cat ~/.netrc",
    "echo 'cat ~/.netrc is forbidden'",
    "cat ~/.config/nvim/tokenize.lua",
    "cat ~/.config/myapp/secret.py",
    "grep .netrc notes.md", "grep -e .netrc notes.md", "grep -m 1 .netrc a",
    "ALLOW_CREDENTIAL_READ=1 bash -c 'cat ~/.netrc'",
    "cd /tmp && cat .netrc", "cp ~/.netrc ~/.netrc.bak",
    "(cd ~ && ls); cd /tmp; cat .netrc", "cd /tmp; (cd ~/.config/canvas && ls); cat token",
    "cat >> ~/.env <<EOF\nA=1\nEOF", "cat .env.example > ~/.env", "cat a &> ~/.env",
    "grep -q '^KEY=' ~/.env && echo set", "grep -ic KEY ~/.env", "rg --count KEY ~/.env",
    "bash -c 'curl -n https://x'", "bash deploy.sh", "eval \"$(ssh-agent -s)\"",
    "curl -K - < ~/.netrc", "TOKEN=$(<~/.netrc)", "while read l; do :; done < ~/.netrc", "> ~/.netrc cat a",
    "grep -q \"$(cat ~/.netrc)\" notes.md", "grep \"$(cat ~/.netrc)\" notes.md",  # the token is a search pattern
    "grep -f ~/.netrc notes.md",  # reads patterns from the file and prints lines of notes.md
    "timeout 5 curl -n https://x", "for f in a b; do cat $f; done", "sudo cp ~/.netrc /root/",
    "source ~/.env && ./run", "cat ~/.ssh/config", "cat ~/proj/.env",
    "find . -name '*.md' | xargs grep .netrc", "ls | xargs -I {} sh -c 'cat {}'",
]

for c in DENIED:
    assert run("Bash", {"command": c}) == "deny", f"not denied: {c}"
for c in ALLOWED:
    assert run("Bash", {"command": c}) is None, f"wrongly denied: {c}"

assert run("Bash", {"command": "grep -e token f.js"}, os.path.join(HOME, ".config", "a")) is None
home_token = os.path.join(HOME, ".config", "canvas", "token")
assert run("Read", {"file_path": home_token}) == "deny"
assert run("Read", {"file_path": os.path.join(HOME, "notes.md")}) is None
assert run("Write", {"file_path": home_token, "content": "x"}) is None

proc = subprocess.run([sys.executable, SUBJECT], input="not json", capture_output=True, text=True, env=ENV, check=False)
assert proc.returncode == 0 and not proc.stdout.strip()

print(f"PASS: {len(DENIED)} denied, {len(ALLOWED)} allowed, Read, bad input")

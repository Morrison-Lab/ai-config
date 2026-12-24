#!/usr/bin/env python3
"""Tests for hooks/block-project-memory-write.py.

Run: python3 hooks/test-block-project-memory-write.py [hooks/block-project-memory-write.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "block-project-memory-write.py")
STORE_DIR = "/tmp/claude/memory/team/silo"
STORE = STORE_DIR + "/"

# (payload, should_block, label)
CASES = [
    ({"tool_name": "Write", "tool_input": {"file_path": STORE + "feedback-x.md"}}, True, "write a memory file"),
    ({"tool_name": "Edit", "tool_input": {"file_path": STORE + "feedback-x.md"}}, True, "edit a memory file"),
    ({"tool_name": "MultiEdit", "tool_input": {"file_path": STORE + "a.md"}}, True, "multi-edit a memory file"),
    ({"tool_name": "Write", "tool_input": {"file_path": STORE + "MEMORY.md"}}, False, "the MEMORY.md index is allowed"),
    ({"tool_name": "Write", "tool_input": {"file_path": "/home/user/lds/.claude/project-memory.md"}}, False,
     "a tracked repo file is allowed"),
    ({"tool_name": "Write", "tool_input": {"file_path": "/home/user/ai-config/memories/x.md"}}, False,
     "ai-config memories/ is allowed"),
    ({"tool_name": "Read", "tool_input": {"file_path": STORE + "feedback-x.md"}}, False, "reading is allowed"),
    ({"tool_name": "Bash", "tool_input": {"command": "python3 -I split_index.py idx.txt " + STORE_DIR}}, True,
     "bash: a script given the store directory (#5485)"),
    ({"tool_name": "Bash", "tool_input": {"command": "echo x > " + STORE_DIR + "/a.md"}}, True,
     "bash: a redirect into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "echo x >> " + STORE_DIR + "/a.md"}}, True,
     "bash: an append into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "echo x | tee -a " + STORE_DIR + "/a.md"}}, True,
     "bash: tee into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "cp notes.md " + STORE_DIR + "/"}}, True,
     "bash: cp into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "cp -t " + STORE_DIR + " a.md b.md"}}, True,
     "bash: cp -t into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "cd /tmp && mv a.md " + STORE_DIR + "/a.md"}}, True,
     "bash: mv into the store after cd"),
    ({"tool_name": "Bash", "tool_input": {"command": "rsync -a notes/ " + STORE_DIR}}, True,
     "bash: rsync into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "sed -i s/a/b/ " + STORE_DIR + "/a.md"}}, True,
     "bash: sed -i on a store file"),
    ({"tool_name": "Bash", "tool_input": {"command": "if true; then FOO=1 python3 w.py " + STORE_DIR + "/a.md; fi"}}, True,
     "bash: a script behind a keyword and an assignment"),
    ({"tool_name": "Bash", "tool_input": {"command": "cat " + STORE_DIR + "/a.md"}}, False,
     "bash: cat reads the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "ls " + STORE_DIR + " && grep -r x " + STORE_DIR + " | head"}}, False,
     "bash: ls and grep read the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "cat " + STORE_DIR + "/a.md > /home/user/lds/notes.md"}}, False,
     "bash: a redirect out of the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "cat " + STORE_DIR + "/a.md 2>/dev/null | python3 -I count.py"}}, False,
     "bash: a script reading the store on stdin"),
    ({"tool_name": "Bash", "tool_input": {"command": "mv " + STORE_DIR + "/a.md /home/user/lds/.claude/a.md"}}, False,
     "bash: mv out of the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "rm " + STORE_DIR + "/a.md"}}, False,
     "bash: rm in the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "cp /home/user/x/MEMORY.md " + STORE_DIR + "/"}}, False,
     "bash: the index copied into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "echo x > " + STORE_DIR + "/MEMORY.md"}}, False,
     "bash: a redirect to the index"),
    ({"tool_name": "Bash", "tool_input": {"command": "sed -n 1,5p " + STORE_DIR + "/a.md"}}, False,
     "bash: sed without -i reads"),
    ({"tool_name": "Bash", "tool_input": {"command": "git commit -m 'stop > " + STORE_DIR + "/a.md writes'"}}, False,
     "bash: a store path quoted in a message"),
    ({"tool_name": "Bash", "tool_input": {"command": "python3 x.py /home/user/memory/teams/a.md"}}, False,
     "bash: another directory with a longer name"),
    ({"tool_name": "Bash", "tool_input": {"command": "echo 'unclosed > " + STORE_DIR + "/a.md"}}, False,
     "bash: an unparsable command fails open"),
    ({"tool_name": "Bash", "tool_input": {"command": "echo hi"}}, False,
     "bash: a Bash call that names no store path"),
    ({"tool_name": "Bash", "tool_input": {"command": "grep -n '>' " + STORE_DIR + "/a.md"}}, False,
     "bash: a quoted > is a pattern, not a redirect"),
    ({"tool_name": "Bash", "tool_input": {"command": "grep -c \">>\" " + STORE_DIR + "/a.md"}}, False,
     "bash: a double-quoted >> is a pattern"),
    ({"tool_name": "Bash", "tool_input": {"command": "echo x > \"" + STORE_DIR + "/a.md\""}}, True,
     "bash: a redirect to a quoted target"),
    ({"tool_name": "Bash", "tool_input": {"command": "cp MEMORY.md " + STORE_DIR + "/notes.md"}}, True,
     "bash: the index copied to another name"),
    ({"tool_name": "Bash", "tool_input": {"command": "cp MEMORY.md " + STORE_DIR + "/me.github.io"}}, False,
     "bash: the index copied into a directory with a dot in its name"),
    ({"tool_name": "Bash", "tool_input": {"command": "cp -rt " + STORE_DIR + " a"}}, True,
     "bash: cp -rt into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "cp -t" + STORE_DIR + " a"}}, True,
     "bash: cp -t joined to the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "rsync -rt " + STORE_DIR + "/ /home/user/out"}}, False,
     "bash: rsync -t out of the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "rsync -rt notes/ " + STORE_DIR}}, True,
     "bash: rsync -t into the store"),
    ({"tool_name": "Bash", "tool_input": {"command": "timeout 5 python3 w.py " + STORE_DIR}}, True,
     "bash: a script behind timeout"),
]


def run(stdin):
    p = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True)
    return p.returncode, p.stdout


def main():
    fails = 0
    for payload, block, label in CASES:
        rc, out = run(json.dumps(payload))
        blocked = '"permissionDecision": "deny"' in out
        ok = rc == 0 and blocked == block
        print(("  ok      " if ok else "  FAIL    ") + label)
        fails += 0 if ok else 1
    rc, out = run("not json")
    ok = rc == 0 and not out
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    total = len(CASES) + 1
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

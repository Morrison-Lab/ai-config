#!/usr/bin/env python3
"""Tests for hooks/no-dropped-image-mark-in-cloud.py (ai-config#3975).

Run: python3 hooks/test-no-dropped-image-mark-in-cloud.py [hook path]
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = (os.path.realpath(sys.argv[1]) if len(sys.argv) > 1
        else os.path.join(HERE, "no-dropped-image-mark-in-cloud.py"))
IMAGE = "![plot](https://example.org/plot.png)"
KEPT = "![plot](https://github.com/user-attachments/assets/1)"

DENIED = [
    ("an image on another host", IMAGE),
    ("a relative image", "See ![plot](images/plot.png) here."),
    ("a reference-style image", "![plot][fig]"),
    ("a negated group in a code span", "The pattern `(?![a-z])x` matches."),
    ("a shell test in a fence", "```bash\nif ![ -f x ]; then\n```"),
    ("a mark on a later line", "First line.\n\n" + IMAGE),
    ("a kept image beside a lost one", KEPT + " and " + IMAGE),
]
PASSED = [
    ("an image GitHub hosts", KEPT),
    ("a GitHub alert", "> [!NOTE]\n> Text."),
    ("a mark, a space, then a bracket", "if ! [ -f x ]; then"),
    ("a plain link", "[plot](https://example.org/plot.png)"),
    ("a mark at the end of a line, then a bracket", "Done!\n[plot](x)"),
]


def run(tool, tool_input, cwd=HERE, remote="true"):
    """The deny reason for one call, or None."""
    env = {**os.environ, "CLAUDE_CODE_REMOTE": remote}
    done = subprocess.run(
        [sys.executable, "-X", "utf8", HOOK], encoding="utf-8", errors="replace",
        capture_output=True, check=True, env=env,
        input=json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": cwd}))
    if done.stderr:
        return "stderr: " + done.stderr
    if not done.stdout:
        return None
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


def main():
    wrong = 0

    def check(name, got, denied):
        nonlocal wrong
        ok = (got or "").startswith("[hook: no-dropped") if denied else got is None
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        wrong += not ok

    with tempfile.TemporaryDirectory() as tmp:
        def post_file(body, remote="true"):
            with open(os.path.join(tmp, "b.md"), "w", encoding="utf-8") as fh:
                fh.write(body)
            command = "gh api repos/o/r/issues/5/comments -F body=@b.md"
            return run("Bash", {"command": command}, tmp, remote)

        for name, body in DENIED:
            check(name, post_file(body), True)
        for name, body in PASSED:
            check(name, post_file(body), False)
        check("outside a cloud session", post_file(IMAGE, remote=""), False)

    reason = run("Bash", {"command": f"gh pr comment 5 --body '{IMAGE}'"})
    check("the reason quotes the line", reason if IMAGE in (reason or "") else None, True)
    for name, tool, tool_input, denied in [
        ("a new pull request", "Bash", {"command": f"gh pr create --title x --body '{IMAGE}'"}, True),
        ("a description edit", "Bash",
         {"command": f"gh api repos/o/r/pulls/5 -X PATCH -f body='{IMAGE}'"}, True),
        ("a heredoc body", "Bash",
         {"command": f"gh pr comment 5 --body-file - <<'EOF'\n{IMAGE}\nEOF"}, True),
        ("a commit message", "Bash", {"command": f"git commit -m '{IMAGE}'"}, False),
        ("a post through MCP", "mcp__github__add_issue_comment", {"body": IMAGE}, False),
        ("a file write", "Write", {"content": IMAGE}, False),
    ]:
        check(name, run(tool, tool_input), denied)

    print(f"{'FAILED' if wrong else 'passed'}: {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

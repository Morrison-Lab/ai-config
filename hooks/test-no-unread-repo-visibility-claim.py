#!/usr/bin/env python3
"""Tests for hooks/no-unread-repo-visibility-claim.py (ai-config#7348).

Run: python3 hooks/test-no-unread-repo-visibility-claim.py [hook path]
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = (os.path.realpath(sys.argv[1]) if len(sys.argv) > 1
        else os.path.join(HERE, "no-unread-repo-visibility-claim.py"))
BAD = "Morrison-Lab/lds is public."

DENIED = [
    ("a plain claim", BAD),
    ("a claim inside a longer sentence", "The notes in o/r are fine, since o/r is now public and free."),
    ("a linked name", "[o/r](https://github.com/o/r) is public."),
    ("a link under another text", "[the notes](https://github.com/o/r) is already public."),
    ("a bare address", "https://github.com/o/r is public, so link it."),
    ("a name in a code span", "`o/r` is public."),
    ("a bold name", "**o/r** is public"),
    ("a name in brackets", "We use o/r (public) here."),
    ("an apposition", "The code is in o/r, a public repository."),
    ("a relative clause", "It lives in o/r, which is public."),
    ("the name last", "See the public repo o/r for it."),
    ("the name last, as an address", "See the public GitHub repository at https://github.com/o/r."),
    ("a public repository", "o/r is a public repository."),
    ("a claim wrapped over two lines", "The repository o/r\nis public."),
    ("a claim in a list item", "- first\n- o/r is public\n- last"),
    ("a star bullet after a negated one", "* Do not merge yet\n* o/r is public"),
    ("a clone address", "https://github.com/o/r.git is public."),
    ("its visibility", "o/r's visibility is public."),
    ("a repository that stays public", "o/r stays public."),
    ("a repository that remains public", "o/r remains public."),
    ("a negation after the claim", "o/r is public, so do not hide it."),
    ("a negation in another sentence", "That was not checked. o/r is public."),
    ("a claim after a closed fence", "```\nx\n```\no/r is public."),
]
PASSED = [
    ("no repository named", "The repository is public."),
    ("public data", "o/r is public data."),
    ("a public function", "o/r has a public function."),
    ("a denial of it", "o/r is not public."),
    ("a private repository", "o/r is private."),
    ("a plan", "o/r will be public in May."),
    ("a condition", "Check whether o/r is public."),
    ("a condition with a noun", "Post it once the repository o/r is public."),
    ("a question", "Is it true that o/r is public?"),
    ("a file", "The helper in lib/names.py is public."),
    ("a longer path", "The page at a/b/c is public."),
    ("and/or", "Say if each and/or is public."),
    ("a claim shown in a code span", "The hook denies `o/r is public`."),
    ("a claim shown in a fence", "```\no/r is public.\n```\n"),
    ("a quoted claim", "> o/r is public.\n\nThat was wrong."),
    ("a correction", "o/r was public, and is now private."),
    ("a corrected statement", "I said o/r was public, but it is private."),
    ("a statement called untrue", "It is not true that o/r is public."),
    ("a check that did not happen", "I didn't check that o/r is public."),
    ("whether or not", "Say whether or not o/r is public."),
    ("a condition with an address", "If the repo at o/r is public, link it."),
    ("a condition that says GitHub", "If the GitHub repository o/r is public, link it."),
    ("an assumption", "Assuming o/r is public, link it."),
    ("an instruction to make one", "Create a public repo o/r first."),
    ("a branch", "The branch origin/main is public."),
    ("an endpoint", "GET api/users (public) returns 200, and v1/health is public."),
    ("an issue link", "https://github.com/o/r/issues/5 is public."),
]


def run(tool, tool_input, cache, cwd=HERE, override=None):
    """The hook's deny text for one call, or None."""
    env = {k: v for k, v in os.environ.items() if k != "ALLOW_REPO_PUBLIC_CLAIM"}
    env["AI_CONFIG_REPO_VISIBILITY"] = cache
    if override:
        env["ALLOW_REPO_PUBLIC_CLAIM"] = override
    done = subprocess.run(
        [sys.executable, "-X", "utf8", HOOK], encoding="utf-8", capture_output=True, check=True,
        env=env, input=json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": cwd}))
    if done.stderr:
        return "stderr: " + done.stderr
    if not done.stdout:
        return None
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


def record(cache, repo, private, age=0):
    with open(os.path.join(cache, repo.lower().replace("/", "__") + ".json"), "w",
              encoding="utf-8") as fh:
        json.dump({"private": private, "read_at": time.time() - age}, fh)


def main():
    wrong = 0

    def check(name, got, denied, holds=""):
        nonlocal wrong
        ok = (got is None) if not denied else (
            bool(got) and got.startswith("[hook: no-unread-repo-visibility-claim]")
            and holds in got and "{" not in got)
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        wrong += not ok

    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as cache:
        comment = "mcp__github__add_issue_comment"
        for name, body in DENIED:
            check(name, run(comment, {"body": body}, cache), True)
        for name, body in PASSED:
            check(name, run(comment, {"body": body}, cache), False)

        with open(os.path.join(tmp, "m.md"), "w", encoding="utf-8") as fh:
            fh.write(BAD)
        for name, command, denied in [
            ("git commit -m", f"git commit -m '{BAD}'", True),
            ("git commit -am after a cd", f"git add . && git commit -am '{BAD}'", True),
            ("git -C with a second -m", f"git -C x commit -m Title -m '{BAD}'", True),
            ("git commit -F", "git commit -F m.md", True),
            ("git commit from a heredoc", f"git commit -F - <<'EOF'\nTitle\n\n{BAD}\nEOF", True),
            ("git commit from a substitution", f"git commit -m \"$(cat <<'EOF'\n{BAD}\nEOF\n)\"", True),
            ("a pull request body file", "gh api repos/o/r/pulls -f title=x -F body=@m.md", True),
            ("gh pr create", f"gh pr create --title x --body '{BAD}'", True),
            ("gh issue comment", f"gh issue comment 5 --body '{BAD}'", True),
            ("an override before the command", f"ALLOW_REPO_PUBLIC_CLAIM=1 git commit -m '{BAD}'", False),
            ("the override named in the message",
             f"git commit -m 'Add ALLOW_REPO_PUBLIC_CLAIM=1 now. {BAD}'", True),
            ("the override on a line of the message",
             f"git commit -m 'Add it.\n\nALLOW_REPO_PUBLIC_CLAIM=1 is there. {BAD}'", True),
            ("the override in a heredoc message",
             f"git commit -F - <<'EOF'\nALLOW_REPO_PUBLIC_CLAIM=1 x\n{BAD}\nEOF", True),
            ("the override set to 0", f"ALLOW_REPO_PUBLIC_CLAIM=0 git commit -m '{BAD}'", True),
            ("the override after another variable",
             f"git add . && A=b ALLOW_REPO_PUBLIC_CLAIM=1 git commit -m '{BAD}'", False),
            ("a commit continued on the next line", f"git commit \\\n  -m '{BAD}'", True),
            ("a continued commit with a heredoc", f"git commit \\\n  -F - <<'EOF'\n{BAD}\nEOF", True),
            ("an echo", f"echo '{BAD}'", False),
            ("a heredoc for a file", f"cat > x <<'EOF'\n{BAD}\nEOF\ngit commit -m ok", False),
            ("a message file that is missing", "git commit -F none.md", False),
        ]:
            check(name, run("Bash", {"command": command}, cache, tmp), denied)
        for tool, key in [("create_or_update_file", "message"), ("push_files", "message"),
                          ("merge_pull_request", "commit_message"), ("merge_pull_request", "commit_title")]:
            check(f"{tool}'s {key}", run(f"mcp__github__{tool}", {key: BAD}, cache), True)
        check("a file write", run("Write", {"content": BAD}, cache), False)
        check("the override in the environment", run(comment, {"body": BAD}, cache, override="1"), False)

        check("no read: says so", run(comment, {"body": BAD}, cache), True, "has not been read")
        record(cache, "morrison-lab/LDS", False)
        check("a read of public, in any case", run(comment, {"body": BAD}, cache), False)
        check("another repository", run(comment, {"body": BAD + " o/r is public."}, cache), True, "o/r")
        record(cache, "Morrison-Lab/lds", False, age=25 * 3600)
        check("a read from yesterday", run(comment, {"body": BAD}, cache), True, "has not been read")
        record(cache, "Morrison-Lab/lds", True)
        check("a read of private", run(comment, {"body": BAD}, cache), True, "says it is private")

    print(f"{'FAILED' if wrong else 'passed'}: {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

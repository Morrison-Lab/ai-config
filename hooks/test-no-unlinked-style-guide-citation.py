#!/usr/bin/env python3
"""Tests for hooks/no-unlinked-style-guide-citation.py (ai-config#6579).

Run: python3 hooks/test-no-unlinked-style-guide-citation.py
"""
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
spec = importlib.util.spec_from_file_location(
    "hook", os.path.join(HERE, "no-unlinked-style-guide-citation.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

SITE = "https://morrison-lab.github.io/psc/chapters/coding-style.html"
DEEP = f"{SITE}#sec-precompute-conditions"
BLOB = "https://github.com/Morrison-Lab/psc/blob/main/chapters/coding-style/avoid-nesting.qmd"

# The review that prompted the rule (UCD-SERG/serodynamics#323, 2026-12-09).
SERO_323 = ("More suggestions in the same spirit, mostly from the lab rule that every "
            f"`if()` / `while()` condition is a named value ([psc]({BLOB}), enforced by "
            "`lms`'s `bare_condition_linter()`) and that calls are not nested.")

# (name, body, should_deny)
CASES = [
    ("serodynamics#323 review summary", SERO_323, True),
    ("inline comment, no link", "Name the condition before the `if()`, as the lab style asks.", True),
    ("lab's coding style, no link", "The lab's coding style forbids nested calls.", True),
    ("psc rule, no link", "psc asks for every condition to be named.", True),
    ("site page with no anchor", f"See [the coding style]({SITE}).", True),
    ("blob link alone", f"See {BLOB}.", True),
    ("lab manual page, no anchor",
     "Per https://ucd-serg.github.io/lab-manual/coding-style.html this is wrong.", True),
    ("deep link to the section",
     f"Name the condition first, as [the lab style asks]({DEEP}).", False),
    ("lab manual deep link",
     "See [the lab manual](https://ucd-serg.github.io/lab-manual/coding-style.html#sec-x).", False),
    ("pinned source lines", f"{BLOB.replace('/main/', '/abc123/')}#L41-L50 states it.", False),
    ("deep link plus a shallow one", f"[rule]({DEEP}), also {SITE}.", True),
    ("no guide mentioned", "Name this variable `n_draws_ok` so the test reads.", False),
    ("psc as a repository", "I opened a psc PR for the linter: Morrison-Lab/psc#205.", False),
    ("psc issue number", "Tracked in psc#119.", False),
    ("psc issue url", "Tracked in https://github.com/Morrison-Lab/psc/issues/119 as well.", False),
    ("mention in a code span", "The string `lab style` appears in the fixture.", False),
    ("blob link in a fence", f"```\n{BLOB}\n```", False),
    ("tidyverse style guide", "The tidyverse style guide prefers `<-`.", False),
    ("link to the lms directory", "The rule's linter is in "
     "https://github.com/Morrison-Lab/psc/tree/main/lms.", False),
    ("link to a linter's source", "`bare_condition_linter()` "
     "(https://github.com/Morrison-Lab/psc/blob/main/lms/R/bare_condition_linter.R) flags it.",
     False),
    ("psc PR for a new linter", "Opened a psc PR that adds a linter for this rule: "
     "https://github.com/Morrison-Lab/psc/pull/205.", False),
    ("guide has no rule", "Not a style issue; psc has no rule on this.", False),
    ("guide says nothing", "I checked psc and the section says nothing.", False),
    ("per psc", "Per psc, name conditions first.", True),
    ("psc says not to nest", "psc says not to nest calls here.", True),
    ("anchor starting with a digit", f"[rule]({SITE}#1-intro) applies.", False),
]


def denied(body, tool="mcp__github__add_comment_to_pending_review", key="body"):
    os.environ.pop(hook.OVERRIDE, None)
    return hook.denial({"tool_name": tool, "tool_input": {key: body}}) is not None


def bash(command, cwd=None):
    os.environ.pop(hook.OVERRIDE, None)
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    if cwd:
        payload["cwd"] = cwd
    return hook.denial(payload) is not None


def main() -> int:
    wrong = 0

    def check(name, ok):
        nonlocal wrong
        wrong += not ok
        print(f"  {'ok  ' if ok else 'FAIL'}   {name}")

    for name, body, want in CASES:
        check(name, denied(body) == want)

    bad = "Name it first, as the lab style asks."
    good = f"Name it first, as [the lab style asks]({DEEP})."
    api = "gh api repos/UCD-SERG/serodynamics/pulls/323"
    check("gh api comment -f body", bash(f"{api}/comments -f body='{bad}' -f path=R/x.R"))
    check("gh api comment -f body, linked", not bash(f"{api}/comments -f body='{good}'"))
    check("gh api reply", bash(f"{api}/comments/4853726164/replies -f body='{bad}'"))
    check("gh api issue comment",
          bash(f"gh api repos/o/r/issues/5/comments --raw-field body='{bad}'"))
    check("gh api edit of a review comment",
          bash(f"gh api -X PATCH repos/o/r/pulls/comments/99 -f body='{bad}'"))
    check("gh api not a comment endpoint", not bash(f"gh api repos/o/r/issues/5 -f body='{bad}'"))
    check("gh api GET passes", not bash(f"{api}/comments --jq '.[].body'"))
    check("gh pr comment --body", bash(f"gh pr comment 5 --body '{bad}'"))
    check("gh pr review --body=", bash(f"gh pr review 5 --comment --body='{bad}'"))
    check("gh issue comment, linked", not bash(f"gh issue comment 5 -b '{good}'"))
    check("override", not (os.environ.update({hook.OVERRIDE: "1"}) or hook.denial(
        {"tool_name": "Bash", "tool_input": {"command": f"gh pr comment 5 -b '{bad}'"}})))
    os.environ.pop(hook.OVERRIDE, None)

    with tempfile.TemporaryDirectory() as tmp:
        review = {"event": "COMMENT", "body": "Two suggestions.",
                  "comments": [{"path": "R/a.R", "line": 3, "body": good},
                               {"path": "R/a.R", "line": 9, "body": bad}]}
        with open(os.path.join(tmp, "review.json"), "w", encoding="utf-8") as fh:
            json.dump(review, fh)
        check("review --input, one unlinked inline comment",
              bash(f"{api}/reviews --input review.json", cwd=tmp))
        review["comments"][1]["body"] = good
        with open(os.path.join(tmp, "review.json"), "w", encoding="utf-8") as fh:
            json.dump(review, fh)
        check("review --input, all linked", not bash(f"{api}/reviews --input review.json", cwd=tmp))
        with open(os.path.join(tmp, "body.md"), "w", encoding="utf-8") as fh:
            fh.write(SERO_323)
        check("-F body=@file", bash(f"{api}/reviews -F body=@body.md -f event=COMMENT", cwd=tmp))
        check("--body-file", bash("gh pr comment 5 --body-file body.md", cwd=tmp))
        check("--body-file= attached", bash("gh pr comment 5 --body-file=body.md", cwd=tmp))
        check("unreadable file passes", not bash(f"{api}/reviews -F body=@missing.md", cwd=tmp))
    heredoc = f"{api}/reviews --input - <<'EOF'\n" + json.dumps({"body": bad}) + "\nEOF"
    check("--input - from a heredoc", bash(heredoc))
    check("chained after cd", bash(f"cd /tmp && gh pr comment 5 --body '{bad}'"))
    subst = "gh pr comment 5 --body \"$(cat <<'EOF'\n" + bad + "\nEOF\n)\""
    check("--body from a heredoc substitution", bash(subst))
    subst_ok = "gh pr comment 5 --body \"$(cat <<'EOF'\n" + good + "\nEOF\n)\""
    check("--body from a heredoc substitution, linked", not bash(subst_ok))
    check("-F body= from a heredoc substitution", bash(
        f"{api}/reviews -F body=\"$(cat <<'EOF'\n{bad}\nEOF\n)\" -f event=COMMENT"))
    deep_ok = f"ok {DEEP}"
    check("git commit heredoc before a linked post", not bash(
        f"git commit -F - <<'EOF'\nfollows psc style\nEOF\ngh pr comment 1 --body '{deep_ok}'"))
    check("cat heredoc before an unrelated post", not bash(
        "cat > f <<'EOF'\npsc says x\nEOF\ngh pr comment 1 --body 'looks good'"))
    check("continued gh command, heredoc on a later line", bash(
        "gh pr comment 5 \\\n  --body \"$(cat <<'EOF'\n" + bad + "\nEOF\n)\""))
    check("continued gh api review, --input - on a later line", bash(
        f"{api}/reviews \\\n  --input - <<'EOF'\n" + json.dumps({"body": bad}) + "\nEOF"))
    check("gh word earlier on a git commit line", not bash(
        f"echo 'see gh docs'; git commit -F - <<'EOF'\n{bad}\nEOF\ngh pr comment 5 --body hi"))
    for name, prefix in [
            ("quoted ; before the heredoc", "gh pr comment 5 --body-file - --repo 'a;b' <<'EOF'"),
            ("quoted & in a title", "gh pr comment 5 -R \"A & B\" --body \"$(cat <<'EOF'"),
            ("quoted env value", "GH_REPO=\"o r\" gh pr comment 5 --body-file - <<'EOF'"),
            ("command prefix", "command gh pr comment 5 --body-file - <<'EOF'"),
            ("absolute gh path", "/usr/bin/gh pr comment 5 --body-file - <<'EOF'"),
            ("after then", "if true; then gh pr comment 5 --body-file - <<'EOF'")]:
        tail = "\nEOF\n)\"" if "$(cat" in prefix else "\nEOF"
        check(name, bash(prefix + "\n" + bad + tail))
    check("git commit -m with a quoted ; gh", not bash(
        f"git commit -m 'x; gh y' -F - <<'EOF'\n{bad}\nEOF\ngh pr comment 5 --body hi"))
    check("git commit -m with a quoted newline gh", not bash(
        f"git commit -m 'x\ngh y' -F - <<'EOF'\n{bad}\nEOF\ngh pr comment 5 --body hi"))
    check("issue word does not excuse a citation",
          bash("gh pr comment 1 --body 'psc style rule: this issue is a violation'"))
    check("the second of two posts on a line, each with a heredoc", bash(
        "gh pr comment 5 --body-file - <<'A'; gh pr comment 6 --body-file - <<'B'\n"
        f"looks good\nA\n{bad}\nB"))
    check("the post on the line of another command's heredoc", bash(
        f"cat > f <<'EOF' && gh pr comment 5 --body '{bad}'\nx\nEOF"))
    check("heredoc on a non-posting command passes",
          not bash(f"cat <<'EOF' > notes.md\n{bad}\nEOF"))
    allow = f"{hook.OVERRIDE}=1 "
    check("the override before gh passes", not bash(f"{allow}gh pr comment 5 --body '{bad}'"))
    check("the override covers one command", bash(
        f"{allow}gh pr comment 5 --body '{bad}' && gh pr comment 6 --body '{bad}'"))
    check("the override inside a body is text", bash(f"gh pr comment 5 --body '{allow}{bad}'"))
    check("gh -R before the subcommand", bash(f"gh -R o/r pr comment 5 --body '{bad}'"))
    check("gh pr --repo before comment", bash(f"gh pr --repo o/r comment 5 --body '{bad}'"))
    check("attached -b", bash(f"gh pr comment 5 -b'{bad}'"))
    check("other tool ignored", hook.denial(
        {"tool_name": "Write", "tool_input": {"content": bad}}) is None)
    check("MCP review write with linked comments only", hook.denial({
        "tool_name": "mcp__github__pull_request_review_write",
        "tool_input": {"body": "ok", "comments": [{"body": good}]}}) is None)
    check("MCP review with an unlinked comment", hook.denial({
        "tool_name": "mcp__github__pull_request_review_write",
        "tool_input": {"body": "ok", "comments": [{"body": bad}]}}) is not None)

    with tempfile.TemporaryDirectory() as tmp:
        sub = os.path.join(tmp, "docs")
        os.makedirs(sub)
        with open(os.path.join(sub, "b.md"), "w", encoding="utf-8") as fh:
            fh.write(bad)
        check("--body-file after cd", bash("cd docs && gh pr comment 5 --body-file b.md", cwd=tmp))

    with tempfile.TemporaryDirectory() as tmp:
        root = os.path.join(tmp, "psc")
        os.makedirs(os.path.join(root, "chapters", "coding-style"))
        with open(os.path.join(root, "chapters", "coding-style.qmd"), "w", encoding="utf-8") as fh:
            fh.write("## Avoid nesting\n\n{{< include coding-style/avoid-nesting.qmd >}}\n")
        with open(os.path.join(root, "chapters", "coding-style", "avoid-nesting.qmd"), "w",
                  encoding="utf-8") as fh:
            fh.write("### Name conditions {#sec-precompute-conditions}\n")
        old = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = root
        reason = hook.denial({"tool_name": "mcp__github__add_issue_comment",
                              "tool_input": {"body": f"See {BLOB}."}}) or ""
        if old is None:
            os.environ.pop("CLAUDE_PROJECT_DIR")
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = old
        check("suggestion names the including page and the section",
              "psc/chapters/coding-style.html#sec-precompute-conditions" in reason)
        check("refusal read from hooks/messages", "ALLOW_UNLINKED_STYLE_CITATION" in reason)

    print(f"{'FAILED' if wrong else 'passed'}: {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

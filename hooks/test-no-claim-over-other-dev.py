#!/usr/bin/env python3
"""Tests for no-claim-over-other-dev.py (ai-config#6386).

Each case runs the hook as a subprocess with `gh` replaced by a fake
(DECONFLICT_GH_CMD) that serves canned forge responses. The fake is a
fixture, so these cases show the hook's decisions given those responses, not
what the real forge returns (shared/workflow/fixtures-are-not-evidence.md).

The negatives carry the weight: this guard DENIES, and a claim comment is a
routine step of `claim-pr`, `gi` and `st`.

Run: python3 hooks/test-no-claim-over-other-dev.py [hooks/no-claim-over-other-dev.py]
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HERE = os.path.dirname(os.path.realpath(__file__))
SUBJECT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    HERE, "no-claim-over-other-dev.py")

BASE = "repos/Morrison-Lab/test-repo/issues/5"
NOW = "2026-12-02T18:00:00Z"
FAKE_GH = """\
import json, os, sys
data = json.load(open(os.environ["FAKE_GH_DATA"], encoding="utf-8"))
path = sys.argv[-1].split("?")[0]
if os.environ.get("FAKE_GH_FAIL"):
    sys.stderr.write("HTTP 502 simulated")
    sys.exit(1)
for needle, resp in data:
    if path == needle:
        print(json.dumps(resp))
        sys.exit(0)
print("[]")
"""
CLAIM = "Claude Code is working on this --- please hold off.\\n\\n_Posted by Claude Code (AI agent)._"

FAILURES = []
COUNT = [0]


def user(login, kind="User"):
    return {"login": login, "type": kind}


def item(assignees=(), author="me-login", pr=False):
    out = {"number": 5, "user": user(author),
           "assignees": [user(a) for a in assignees]}
    if pr:
        out["pull_request"] = {"url": "x"}
    return out


def comment(login, body, at="2026-12-01T12:00:00Z", kind="User"):
    return {"user": user(login, kind), "body": body, "created_at": at,
            "html_url": f"https://github.com/x/y/issues/5#{at}"}


def xref_pr(login, state="open", number=9, body="Closes #5"):
    return {"event": "cross-referenced", "source": {"issue": {
        "number": number, "state": state, "user": user(login),
        "pull_request": {"url": "x"}, "title": "Fix it", "body": body,
        "html_url": f"https://x/pull/{number}"}}}


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def gh_claim(number=5, kind="issue", body=CLAIM, repo="-R Morrison-Lab/test-repo"):
    return bash(f'gh {kind} comment {number} {repo} -b "{body}"')


def run(name, payload, expect, *, issue=None, timeline=(), comments=(),
        env=None, gh_fail=False, needle=None, files=None, origin=None,
        self_user=True):
    """expect: None (silent) | 'deny' | 'ctx' (additionalContext only)."""
    COUNT[0] += 1
    with tempfile.TemporaryDirectory() as tmp:
        if origin:
            subprocess.run(["git", "init", "-q", "-b", "main", tmp], check=True)
            subprocess.run(["git", "-C", tmp, "remote", "add", "origin",
                            origin], check=True)
        for rel, content in (files or {}).items():
            with open(os.path.join(tmp, rel), "w", encoding="utf-8") as fh:
                fh.write(content)
        fake = os.path.join(tmp, "fake_gh.py")
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write(FAKE_GH)
        data = [["user", {"login": "me-login"}],
                [f"{BASE}/timeline", list(timeline)],
                [f"{BASE}/comments", list(comments)],
                [BASE, issue if issue is not None else item()]]
        data_path = os.path.join(tmp, "data.json")
        with open(data_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        full_env = {k: v for k, v in os.environ.items()
                    if k != "ALLOW_CLAIM_OVER_OTHER_DEV"}
        full_env.update({
            "DECONFLICT_GH_CMD": shlex.join([sys.executable, fake]),
            "DECONFLICT_NOW": NOW,
            "DECONFLICT_SELF_LOGINS": "me-login",
            "FAKE_GH_DATA": data_path,
        })
        if gh_fail:
            full_env["FAKE_GH_FAIL"] = "1"
        if not self_user:
            data.pop(0)
            full_env["DECONFLICT_SELF_LOGINS"] = ""
            with open(data_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
        full_env.update(env or {})
        payload = {**payload, "cwd": tmp}
        r = subprocess.run([sys.executable, SUBJECT], input=json.dumps(payload),
                           capture_output=True, text=True, env=full_env,
                           timeout=60)
    out = json.loads(r.stdout) if r.stdout.strip() else None
    spec = (out or {}).get("hookSpecificOutput", {})
    got = ("deny" if spec.get("permissionDecision") == "deny"
           else "ctx" if spec.get("additionalContext") else None)
    text = spec.get("permissionDecisionReason") or spec.get("additionalContext") or ""
    if got != expect or (needle and needle not in text):
        FAILURES.append(f"{name}: expected {expect!r}"
                        f"{' with ' + repr(needle) if needle else ''}, got "
                        f"{got!r}\n  stdout={r.stdout[:400]!r}\n"
                        f"  stderr={r.stderr[:400]!r}")


def main():
    # `gh api`, the form cloud sessions use (ai-config#7949).
    api = f"gh api {BASE}/comments "
    alice = item(assignees=["alice"])
    run("gh api, readable body", bash(api + "-f body='Claimed: working on this now.'"),
        "deny", issue=alice, needle="assigned to alice")
    run("gh api, body file", bash(api + "-F body=@claim.md --jq .html_url"), "deny",
        issue=alice, files={"claim.md": "Claimed: working on this now.\n"})
    run("gh api, JSON input", bash(api + "-X POST --input in.json"), "deny", issue=alice,
        files={"in.json": json.dumps({"body": "Taking this one."})})
    run("gh api, placeholder repository",
        bash("gh api repos/{owner}/{repo}/issues/5/comments -f body='Taking this one.'"),
        "deny", issue=alice, origin="https://github.com/Morrison-Lab/test-repo.git")
    run("gh api, repository in a variable",
        bash("gh api \"repos/$REPO/issues/5/comments\" -f body='Taking this one.'"),
        "ctx", issue=alice, needle="cannot tell which repository",
        origin="https://github.com/Morrison-Lab/test-repo.git")
    run("gh api, owner in a variable",
        bash("gh api \"repos/$O/psw/issues/5/comments\" -f body='Taking this one.'"),
        "ctx", issue=alice, needle="cannot tell which repository",
        origin="https://github.com/Morrison-Lab/test-repo.git")
    run("gh api, single-quoted body with code",
        bash(api + "-f body='Claimed: fixing `foo` in $HOME.\n\nOne pull request.'"), "deny", issue=alice)
    run("gh api, single quotes around the field",
        bash(api + "-f 'body=Claimed: fixing `foo`.'"), "deny", issue=alice)
    run("gh api, double-quoted body with code",
        bash(api + '-f body="Claimed: fixing `foo`."'), "ctx", issue=alice)
    from api_comment_post import api_comment_posts
    posts = api_comment_posts(f"url=$({api}-f body='Claimed.')", ".")
    COUNT[0] += 1
    if len(posts) != 1:
        FAILURES.append(f"gh api in a substitution is listed once: {posts!r}")
    run("gh api, after another command", bash("ls && " + api + "-f body='Taking this one.'"),
        "deny", issue=alice)
    run("gh api, body built at run time", bash(api + '-f body="$(cat x)"'), "ctx", issue=alice)
    run("gh api, a literal @file under -f", bash(api + "-f body=@claim.md"), None,
        issue=alice, files={"claim.md": "Claimed: working on this now.\n"})
    run("gh api, no claim", bash(api + "-f body='The fix is merged.'"), None, issue=alice)
    run("gh api, nobody holds it", bash(api + "-f body='Taking this one.'"), None)
    run("gh api, a read", bash(api + "--jq length"), None, issue=alice)
    run("gh api, a GET with fields", bash(api + "-X GET -f body='Taking this one.'"), None,
        issue=alice)
    run("gh api, quoted in another command",
        bash(f"echo \"{api}-f body='Taking this one.'\""), None, issue=alice)
    run("gh api, override in the prefix",
        bash("ALLOW_CLAIM_OVER_OTHER_DEV=1 " + api + "-f body='Taking this one.'"), None,
        issue=alice)
    # Denials: each signal of another developer.
    run("assigned to another dev", gh_claim(), "deny",
        issue=item(assignees=["alice"]), needle="assigned to alice")
    # Only the text in hooks/messages/ carries "Do instead"; the short
    # fallback does not, so a missing or broken message file turns this red.
    run("refusal text is read from hooks/messages", gh_claim(), "deny",
        issue=item(assignees=["alice"]), needle="Do instead")
    run("PR another dev opened", gh_claim(kind="pr"), "deny",
        issue=item(author="alice", pr=True), needle="pull request alice opened")
    run("open linked PR by another dev", gh_claim(), "deny",
        timeline=[xref_pr("alice")], needle="open PR #9 by alice")
    run("recent claim comment by another dev", gh_claim(), "deny",
        comments=[comment("alice", "I'll take this one")],
        needle="alice said they are taking it")
    # Both is_person_claim and is_release fire on this body, so swapping the
    # two checks in live_claim turns this case red.
    run("a claim outranks release words in one comment", gh_claim(), "deny",
        comments=[comment("alice", "Unclaiming the old task. "
                          "I'll take this.")])
    run("MCP comment tool", {"tool_name": "mcp__github__add_issue_comment",
                             "tool_input": {"owner": "Morrison-Lab",
                                            "repo": "test-repo",
                                            "issue_number": 5,
                                            "body": "Working on this --- please hold off."}},
        "deny", issue=item(assignees=["alice"]))
    run("--repo= form", gh_claim(repo="--repo=Morrison-Lab/test-repo"), "deny",
        issue=item(assignees=["alice"]))

    run("heredoc claim body", bash(
        "gh issue comment 5 -R Morrison-Lab/test-repo --body \"$(cat <<'EOF'\n"
        "Claude Code is working on this --- please hold off.\nEOF\n)\""),
        "deny", issue=item(assignees=["alice"]))
    run("CRLF heredoc claim body", bash(
        "gh issue comment 5 -R Morrison-Lab/test-repo --body \"$(cat <<'EOF'\r\n"
        "Claude Code is working on this --- please hold off.\r\nEOF\r\n)\""),
        "deny", issue=item(assignees=["alice"]))
    run("agent claim under another login", gh_claim(), "deny",
        comments=[comment("alice", "Working on this --- please hold off. "
                          "_Posted by Claude Code (AI agent)._")])
    run("override on another segment does not count",
        bash('ALLOW_CLAIM_OVER_OTHER_DEV=1 true && gh issue comment 5 '
             '-R Morrison-Lab/test-repo -b "Working on this, please hold off"'),
        "deny", issue=item(assignees=["alice"]))
    run("override text inside the body does not count",
        bash('gh issue comment 5 -R Morrison-Lab/test-repo -b "Working on this, please hold '
             'off.\nALLOW_CLAIM_OVER_OTHER_DEV=1 x"'),
        "deny", issue=item(assignees=["alice"]))
    run("-R inside the body is not the repo",
        bash('gh issue comment 5 -b "Working on this, please hold off, see -R other/repo" '
             '-R Morrison-Lab/test-repo'),
        "deny", issue=item(assignees=["alice"]))
    run("null timeline event", gh_claim(), "deny",
        timeline=[None, xref_pr("alice")])
    run("body file with Markdown backticks is read",
        bash("gh issue comment 5 -R Morrison-Lab/test-repo "
             "--body-file claim.md"),
        "deny", issue=item(assignees=["alice"]),
        files={"claim.md": "Working on this (`hooks/x.py`) --- please hold off."})
    run("single-quoted body with $HOME is literal",
        bash("gh issue comment 5 -R Morrison-Lab/test-repo "
             "-b 'Working on this --- please hold off. See $HOME/x.'"),
        "deny", issue=item(assignees=["alice"]))
    run("own claim with a negated later clause",
        gh_claim(body="Working on this --- please hold off; don't push here."),
        "deny", issue=item(assignees=["alice"]))
    run("release-like words are not a release", gh_claim(), "deny",
        comments=[comment("alice", "I'll take this one"),
                  comment("alice", "I'll handle the release notes after",
                          at="2026-12-01T13:00:00Z")])
    # One end-to-end case per kind; the wording cases are in
    # scripts/test_claim_text.py.
    run("emitter claim on another dev's PR", gh_claim(
        kind="pr", body="Claude Code CLI (local session) is working on this "
        "\u2014 please hold off until I'm done."), "deny",
        issue=item(author="alice", pr=True))
    run("release", gh_claim(), None,
        comments=[comment("alice", "I will take this."),
                  comment("alice", "I couldn't fix it.I'm releasing this.",
                          at="2026-12-01T13:00:00Z")])
    run("a deferral is not a release", gh_claim(), "deny",
        comments=[comment("alice", "I will take this."),
                  comment("alice", "Can't get to this today, will finish "
                          "it tomorrow.", at="2026-12-01T13:00:00Z")])
    run("another dev's agent claim", gh_claim(), "deny",
        comments=[comment("alice", "Codex CLI (local session) is working on "
                          "this --- please hold off until I'm done. "
                          "_Posted by Alice (AI agent)._")])
    run("another dev's agent relay is no claim", gh_claim(), None,
        comments=[comment("alice", "Bob is working on this --- please hold "
                          "off. _(AI agent)_")])
    run("-R with a github.com host",
        gh_claim(repo="-R github.com/Morrison-Lab/test-repo"), "deny",
        issue=item(assignees=["alice"]))

    # Silent: nothing another developer holds, or not a claim.
    run("person comment is no claim", gh_claim(), None,
        comments=[comment("alice", "I'll take a look at the logs tomorrow")])
    run("own question is no claim",
        gh_claim(body="Can we hold off on this until v2?"), None,
        issue=item(assignees=["alice"]))
    run("unassigned, no signals", gh_claim(), None)
    run("assigned to self", gh_claim(), None,
        issue=item(assignees=["me-login", "alice"]))
    run("owner alias counts as self", gh_claim(), None,
        issue=item(assignees=["dem-extra1"]))
    run("own PR", gh_claim(kind="pr"), None, issue=item(pr=True))
    run("not a claim", gh_claim(body="Thanks, looks good."), None,
        issue=item(assignees=["alice"]))
    run("closed linked PR", gh_claim(), None,
        timeline=[xref_pr("alice", state="closed")])
    run("linked PR by self", gh_claim(), None, timeline=[xref_pr("me-login")])
    run("released claim", gh_claim(), None,
        comments=[comment("alice", "I'll take this one"),
                  comment("alice", "Releasing this, no longer working on it",
                          at="2026-12-01T13:00:00Z")])
    run("stale claim", gh_claim(), None,
        comments=[comment("alice", "I'll take this one",
                          at="2026-11-01T12:00:00Z")])
    run("bot assignee and bot claim ignored", gh_claim(), None,
        issue=item(assignees=["copilot"]),
        comments=[comment("github-actions[bot]", "please hold off",
                          kind="Bot")])
    run("override env prefix",
        bash('ALLOW_CLAIM_OVER_OTHER_DEV=1 gh issue comment 5 '
             '-R Morrison-Lab/test-repo -b "please hold off"'),
        None, issue=item(assignees=["alice"]))
    run("override in environment", gh_claim(), None,
        issue=item(assignees=["alice"]),
        env={"ALLOW_CLAIM_OVER_OTHER_DEV": "1"})
    run("unrelated command", bash("gh issue view 5"), None,
        issue=item(assignees=["alice"]))
    run("own coordination is no claim",
        gh_claim(kind="pr", body="Alice is working on this --- please hold "
                 "off."), None, issue=item(author="alice", pr=True))
    run("person phrase is no claim", gh_claim(), None,
        comments=[comment("alice", "> I'll take this one\nWhy?")])
    run("own body file quoting a claim is no claim",
        bash("gh pr comment 5 -R Morrison-Lab/test-repo -F q.md"), None,
        issue=item(author="alice", pr=True),
        files={"q.md": "The old template:\n\n```\nWorking on this --- "
               "please hold off.\n```\n\nIt should name the session."})
    run("continued -R line is read", bash(
        "gh issue comment 5 \\\n  -R Morrison-Lab/test-repo \\\n"
        "  --body \"Working on this --- please hold off.\""),
        "deny", issue=item(assignees=["alice"]),
        origin="https://github.com/Other/elsewhere.git")
    run("<<- heredoc claim is read", bash(
        "gh issue comment 5 -R Morrison-Lab/test-repo --body \"$(cat <<-'EOF'\n"
        "\tWorking on this --- please hold off.\n\tEOF\n)\""),
        "deny", issue=item(assignees=["alice"]))
    run("conditional offer is no claim", gh_claim(), None,
        comments=[comment("alice", "If nobody else does, I'll take this.")])
    xref = xref_pr("alice", body="Closes #5. Related: Morrison-Lab/test-repo#5")
    xref["source"]["issue"]["repository_url"] = (
        "https://api.github.com/repos/other/repo")
    run("cross-repo PR closing its own #5 holds nothing", gh_claim(), None,
        timeline=[xref])
    xref = xref_pr("alice", body="Closes Morrison-Lab/test-repo#5")
    xref["source"]["issue"]["repository_url"] = (
        "https://api.github.com/repos/other/repo")
    run("cross-repo PR closing this #5 holds it", gh_claim(), "deny",
        timeline=[xref])
    run("-F claim file is read", bash(
        "gh issue comment 5 -R Morrison-Lab/test-repo -F c.md"),
        "deny", issue=item(assignees=["alice"]),
        files={"c.md": "Working on this --- please hold off."})
    run("--body-file named inside a body is not a flag", bash(
        'gh issue comment 5 -R Morrison-Lab/test-repo '
        '-b "Thanks. Next time use --body-file notes.md"'),
        None, issue=item(assignees=["alice"]))
    run("--body= with spaces warns", bash(
        'gh issue comment 5 -R Morrison-Lab/test-repo '
        '--body="Working on this --- please hold off."'),
        "ctx", issue=item(assignees=["alice"]), needle="could not be read")
    run("open PR that only mentions the issue holds nothing",
        gh_claim(), None, timeline=[xref_pr("alice", body="See also #5")])
    run("gh in a comment after an apostrophe still counts", bash(
        "# don't x\ngh issue comment 5 -R Morrison-Lab/test-repo "
        "-b 'Working on this, please hold off'"),
        "deny", issue=item(assignees=["alice"]))
    run("glued single-quote body warns", bash(
        "gh issue comment 5 -R Morrison-Lab/test-repo "
        "-b 'I'\\''m working on this, please hold off'"),
        "ctx", issue=item(assignees=["alice"]), needle="could not be read")
    run("unknown self login fails open", gh_claim(), "ctx",
        issue=item(assignees=["alice"]), self_user=False,
        needle="invoking user's login")
    run("gh quoted inside another body is not a post",
        bash('git commit -m "done; gh issue comment 5 '
             '-R Morrison-Lab/test-repo -b \'please hold off\'"'),
        None, issue=item(assignees=["alice"]))

    # Warnings and visible fail-open.
    run("unreadable body warns",
        bash("gh issue comment 5 -R Morrison-Lab/test-repo -F body.md"),
        "ctx", issue=item(assignees=["alice"]), needle="could not be read")
    run("variable body warns",
        bash('gh issue comment 5 -R Morrison-Lab/test-repo --body "$BODY"'),
        "ctx", issue=item(assignees=["alice"]), needle="could not be read")
    run("python heredoc then a variable body warns", bash(
        "python3 - <<'EOF'\nprint('please hold off')\nEOF\n"
        'gh issue comment 5 -R Morrison-Lab/test-repo --body "$BODY"'),
        "ctx", issue=item(assignees=["alice"]), needle="could not be read")
    run("cat heredoc plus a substitution warns", bash(
        "gh issue comment 5 -R Morrison-Lab/test-repo --body \"$(cat <<'EOF'\n"
        "Looks good.\nEOF\n) $(date)\""),
        "ctx", issue=item(assignees=["alice"]), needle="could not be read")
    run("unparseable -R fails open, not origin",
        gh_claim(repo="-R ghe.example.com/O/R"), "ctx",
        needle="cannot tell which repository",
        origin="https://github.com/Morrison-Lab/test-repo.git")
    run("origin names the repo when -R is absent", gh_claim(repo=""), "deny",
        issue=item(assignees=["alice"]),
        origin="https://github.com/Morrison-Lab/test-repo.git")
    run("gh failure fails open visibly", gh_claim(), "ctx", gh_fail=True,
        needle="could not check")
    run("no repo fails open visibly", gh_claim(repo=""), "ctx",
        needle="cannot tell which repository")

    total = COUNT[0]
    for failure in FAILURES:
        print("FAIL", failure)
    print(f"{total - len(FAILURES)}/{total} passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())

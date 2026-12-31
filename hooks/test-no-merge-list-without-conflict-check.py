#!/usr/bin/env python3
"""Tests for hooks/no-merge-list-without-conflict-check.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile

# A project-thread marker in the environment running these tests would turn on
# the no-transcript pass (ai-config#6755); the blind cases set it themselves.
os.environ.pop("CLAUDE_CODE_PROJECTS_SESSION", None)
os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)
PROJECT_ENV = dict(os.environ, CLAUDE_CODE_PROJECTS_SESSION="1")

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-merge-list-without-conflict-check.py")
POST = "mcp__hearthbot__post_message"
TWO_READY = (
    "### MERGE ORDER\n\n"
    "1. [ai-config#6342](https://github.com/Morrison-Lab/ai-config/pull/6342) is ready for merge.\n"
    "2. [ai-config#6344](https://github.com/Morrison-Lab/ai-config/pull/6344) is ready for merge.\n"
)


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def call(cid, command):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": cid, "name": "Bash", "input": {"command": command}}]}}


def result(cid, text="ok", error=False):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": cid, "content": text, "is_error": error}]}}


def transcript(*records):
    fh = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    with fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    return fh.name


def run(text, records=(), tool=POST, env=None):
    path = transcript(user("list the merge order"), *records)
    try:
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(
            {"tool_name": tool, "tool_input": {"text": text}, "transcript_path": path}),
            capture_output=True, text=True, timeout=20, env={**os.environ, **(env or {})})
    finally:
        os.unlink(path)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny", out.get("permissionDecisionReason", "")


OVERLAP = (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config"), result("c1"))
CASES = [
    ("two PRs listed with no comparison deny", TWO_READY, (), True, {}),
    ("two ready PRs in prose deny",
     "ai-config#6342 is ready for merge, and ai-config#6344 is ready for merge too.", (), True, {}),
    ("a merge list heading with two bare refs denies",
     "Merge list: #6342 then #6344.", (), True, {}),
    ("message_coordinator is checked", TWO_READY, (), True, {"tool": "mcp__hearthbot__message_coordinator"}),
    ("an overlap run for the repo passes", TWO_READY, OVERLAP, False, {}),
    # pr-overlap.py requires -R, so a run without one compared nothing.
    ("an overlap run with no -R denies", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py"), result("c1")), True, {}),
    ("a pairwise merge-tree passes", TWO_READY,
     (call("c1", "git merge-tree --write-tree origin/a origin/b"), result("c1")), False, {}),
    ("an overlap run for another repo denies", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/lds"), result("c1")), True, {}),
    ("an overlap run that errored denies", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config"), result("c1", "boom", True)),
     True, {}),
    ("an overlap run before the user's last message denies", TWO_READY,
     (*OVERLAP, user("and now?")), True, {}),
    # ai-config#6640: a record the harness adds mid-turn is not the user's turn.
    ("an overlap run before a task notification counts", TWO_READY,
     (*OVERLAP, user("<task-notification>\n<task-id>b1</task-id>\n</task-notification>")), False, {}),
    ("an overlap run before a system reminder counts", TWO_READY,
     (*OVERLAP, user("<system-reminder>\nA file changed.\n</system-reminder>")), False, {}),
    ("an overlap run before an isMeta record counts", TWO_READY,
     (*OVERLAP, {**user("Stop hook feedback: link each PR."), "isMeta": True}), False, {}),
    ("one PR is not a list",
     "[ai-config#6342](https://github.com/Morrison-Lab/ai-config/pull/6342) is ready for merge.",
     (), False, {}),
    ("the same PR named twice is one PR",
     "ai-config#6342 is ready for merge. Link: [#6342](https://github.com/x/ai-config/pull/6342) is ready for merge.",
     (), False, {}),
    ("unverified states pass",
     "ai-config#6342 and ai-config#6344 are ready for merge, cross-PR conflicts unverified.", (), False, {}),
    ("two PRs named without merge wording pass", "I opened #6342 and #6344 today.", (), False, {}),
    ("a negated claim passes", "#6342 and #6344 are not ready for merge yet.", (), False, {}),
    ("one PR linked under a URL of another repo name is still one PR",
     "[ai-config#6342](https://github.com/o/r/pull/6342) is ready for merge.", (), False, {}),
    ("a code span passes", "The hook catches `#6342 is ready for merge, #6344 is ready for merge`.", (), False, {}),
    ("another tool passes", TWO_READY, (), False, {"tool": "Bash"}),
    ("the override passes", TWO_READY, (), False,
     {"env": {"ALLOW_MERGE_LIST_WITHOUT_CONFLICT_CHECK": "1"}}),
    # Review round 1 of ai-config#6359: the unverified escape under a heading.
    ("a MERGE ORDER list that says conflicts are unverified passes",
     "### MERGE ORDER\n\n1. lds#3501\n2. lds#3502\n\nCross-PR conflicts unverified.", (), False, {}),
    ("a merge order line that says conflicts are unverified passes",
     "Merge order: lds#3501 then lds#3502, cross-PR conflicts unverified.", (), False, {}),
    # Refs that are mentioned, not listed.
    ("a closes-ref beside one ready PR passes",
     "#3501 is ready for merge (closes #3490).", (), False, {}),
    ("a closes-ref after a semicolon passes",
     "lds#3501 is ready for merge; it closes lds#3490.", (), False, {}),
    ("one list item with a closes-ref is one PR",
     "### MERGE ORDER\n\n1. [lds#3501](https://github.com/Morrison-Lab/lds/pull/3501), closes lds#3490.",
     (), False, {}),
    ("naming the merge-list gate is not a merge list",
     "I filed ai-config#6330 for the merge-list gate, as ai-config#6324 asked.", (), False, {}),
    ("the merge queue is not a merge list",
     "lds#3501 left the merge queue; lds#3502 still needs review.", (), False, {}),
    # Proxy runs do not count as a comparison.
    ("reading pr-overlap.py does not count", TWO_READY,
     (call("c1", "cat scripts/pr-overlap.py"), result("c1")), True, {}),
    ("mentioning pr-overlap.py does not count", TWO_READY,
     (call("c1", "echo 'todo: run pr-overlap.py'"), result("c1")), True, {}),
    ("merge-tree --help does not count", TWO_READY,
     (call("c1", "git merge-tree --help | head"), result("c1")), True, {}),
    ("merge-tree without --write-tree and two heads does not count", TWO_READY,
     (call("c1", "git merge-tree origin/a"), result("c1")), True, {}),
    # Multi-repo runs and --strict.
    ("one overlap run with two -R flags covers both repos",
     "### MERGE ORDER\n\n1. lds#3501\n2. mlg#12\n",
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/lds -R Morrison-Lab/mlg"),
      result("c1")), False, {}),
    ("a --strict run that found collisions counts", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py --strict -R Morrison-Lab/ai-config"),
      result("c1", "Exit code 1\nCollisions: ai-config#6342 x ai-config#6344 share a.md", error=True)),
     False, {}),
    # Review round 2 of ai-config#6359.
    ("a merge-tree that found a conflict counts", TWO_READY,
     (call("c1", "git merge-tree --write-tree origin/a origin/b"),
      result("c1", "Exit code 1\nabc123\nCONFLICT (content): Merge conflict in a.md", error=True)),
     False, {}),
    ("a --strict run that could not examine the repo does not count", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py --strict -R Morrison-Lab/ai-config"),
      result("c1", "Exit code 2\npr-overlap: COULD NOT EXAMINE Morrison-Lab/ai-config: HTTP 403", error=True)),
     True, {}),
    ("a --strict run whose negative control failed does not count", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py --strict -R Morrison-Lab/ai-config"),
      result("c1", "Exit code 2\nnegative control FAILED; refusing to report any result", error=True)),
     True, {}),
    ("an overlap run under python3 -I counts", TWO_READY,
     (call("c1", "python3 -I scripts/pr-overlap.py -R Morrison-Lab/ai-config"), result("c1")), False, {}),
    ("an overlap run executed by path counts", TWO_READY,
     (call("c1", "./scripts/pr-overlap.py -R Morrison-Lab/ai-config"), result("c1")), False, {}),
    ("an unverified aside about another PR does not excuse the list",
     "Merge order:\n1. lds#3501\n2. lds#3502\n\nSeparately, mlg#90 is still in review.\n\n"
     "(The conflicts for mlg#90 are unverified.)", (), True, {}),
    ("'as well as' lists both PRs",
     "lds#3501 as well as lds#3502 are ready for merge.", (), True, {}),
    ("a loose list under MERGE ORDER denies",
     "### MERGE ORDER\n\n1. lds#3501\n\n2. lds#3502\n", (), True, {}),
    ("a table under MERGE ORDER denies",
     "### MERGE ORDER\n\n| PR | state |\n|---|---|\n| lds#3501 | clean |\n| lds#3502 | clean |\n", (), True, {}),
    ("a heading then a lead line denies",
     "### MERGE ORDER\n\nIn order:\n1. lds#3501\n2. lds#3502\n", (), True, {}),
    ("a stacked item names the stacked PR",
     "### MERGE ORDER\n\n1. lds#3501\n2. stacked on lds#3501: lds#3502\n", (), True, {}),
    ("'can merge now' with an unrelated earlier PR passes",
     "lds#3501 can merge now. Earlier today lds#3480 merged.", (), False, {}),
    ("'in this order' about other work passes",
     "I fixed the hooks in this order. Then I filed the notes.\n\nlds#3501 is ready for merge.", (), False, {}),
    ("bare refs after a run over two repos deny", "Merge list: #6342 then #6344.",
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/lds -R Morrison-Lab/mlg"), result("c1")),
     True, {}),
    ("a negated group phrase passes",
     "lds#3501 and lds#3502 are not both ready yet.", (), False, {}),
    ("bare refs after a run over one repo pass", "Merge list: #6342 then #6344.", OVERLAP, False, {}),
    ("a --strict run that hit a usage error does not count", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py --strict -R Morrison-Lab/ai-config"),
      result("c1", "usage: pr-overlap.py ... error: bad", error=True)), True, {}),
    # List shapes the first version missed.
    ("a 'ready for your mwc:' lead with bullets denies",
     "Ready for your mwc:\n- lds#3501\n- lds#3502\n", (), True, {}),
    ("'both await your merge word' denies",
     "lds#3501 is clean. lds#3502 is clean. Both await your merge word.", (), True, {}),
    ("'can merge now, in that order' denies",
     "lds#3501 and lds#3502 can merge now, in that order.", (), True, {}),
    ("two repos' PRs with one number are two PRs",
     "lds#12 is ready for merge, and mlg#12 and mlg#13 are ready for merge.", (), True, {}),
    # ai-config#6649: PRs of different repositories cannot conflict with each other.
    ("one PR in each of two repos passes",
     "lds#12 is ready for merge, and mlg#12 is ready for merge.", (), False, {}),
    ("a merge order with one PR per repo passes",
     "### MERGE ORDER\n\n1. csci201#126\n2. ifp#17\n", (), False, {}),
    ("a bare number may be of either repo", "Merge list: lds#12 then #13.", (), True, {}),
    # ai-config#6364: the edges left after ai-config#6359.
    ("an unverified note about another PR right after the list does not excuse it",
     "Merge order:\n1. lds#3501\n2. lds#3502\n\nmlg#90: conflicts not yet checked.", (), True, {}),
    ("an unverified note about another PR in a group window does not excuse it",
     "lds#3501 and lds#3502 are clean. mlg#90 has conflicts not yet checked. Both await your merge word.",
     (), True, {}),
    ("an unverified note that names every listed PR excuses the list",
     "Merge order:\n1. lds#3501\n2. lds#3502\n\nConflicts between lds#3501 and lds#3502 are unverified.",
     (), False, {}),
    ("an unverified note on one item leaves the other two",
     "Merge order:\n1. lds#3501\n2. lds#3502\n3. lds#3503, conflicts not yet checked", (), True, {}),
    ("an exit 1 from a later part of the command does not count", TWO_READY,
     (call("c1", "git merge-tree --write-tree origin/a origin/b && false"),
      result("c1", "Exit code 1\nabc123\nCONFLICT (content): Merge conflict in a.md", error=True)), True, {}),
    ("a merge-tree with a redirect still counts", TWO_READY,
     (call("c1", "cd x; git merge-tree --write-tree origin/a origin/b 2>&1\n"),
      result("c1", "Exit code 1\nabc123\nCONFLICT (content): Merge conflict in a.md", error=True)), False, {}),
    ("a --help run does not count", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config --help"), result("c1")), True, {}),
    ("a run through uv counts", TWO_READY,
     (call("c1", "uv run scripts/pr-overlap.py -R Morrison-Lab/ai-config"), result("c1")), False, {}),
    ("a bullet after a finished one-PR order is not in it",
     "Merge order: lds#3501.\n\n- lds#3490 still needs a fix.", (), False, {}),
    ("a list after a bold lead that names a PR denies",
     "**Merge order after lds#3400**\n\n1. lds#3501\n2. lds#3502", (), True, {}),
    ("an unverified note that links its tracking issue excuses the list",
     "Merge order:\n1. lds#3501\n2. lds#3502\n\nCross-PR conflicts are unverified; that check is tracked in #6330.",
     (), False, {}),
    ("an unverified note about another repo's PR of the same number does not excuse it",
     "Merge order:\n1. lds#3501\n2. lds#3502\n\nmlg#3502 has conflicts not yet checked.", (), True, {}),
    ("an exit 1 from a comparison continued over two lines counts", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config \\\n  --strict"),
      result("c1", "Exit code 1\nCollisions: ai-config#6342 x ai-config#6344 share a.md", error=True)),
     False, {}),
    ("an unverified note that names another PR last does not excuse the list",
     "Merge order:\n1. lds#3501\n2. lds#3502\n\nConflicts are unverified for mlg#90.", (), True, {}),
    ("a second note about an excused PR does not excuse the others",
     "Merge order:\n1. lds#3501\n2. lds#3502\n3. lds#3503\n\nlds#3501 has conflicts not yet checked. "
     "Conflicts are unverified for lds#3501.", (), True, {}),
    ("an unverified note that links its tracking issue by URL excuses the list",
     "Merge order:\n1. lds#3501\n2. lds#3502\n\nConflicts are unverified, tracked in "
     "[#6330](https://github.com/Morrison-Lab/ai-config/issues/6330).", (), False, {}),
    ("a bullet after a finished one-PR order with a linked PR is not in it",
     "Merge order: [lds#3501](https://github.com/Morrison-Lab/lds/pull/3501).\n\n"
     "- lds#3490 still needs a fix.", (), False, {}),
    ("a list after a bold lead sentence that names a PR denies",
     "**Merge order after lds#3400.**\n\n1. lds#3501\n2. lds#3502", (), True, {}),
    ("a list after a colon lead that goes on past its PR denies",
     "Merge order: lds#3400, then these.\n\n1. lds#3501\n2. lds#3502", (), True, {}),
    ("a bullet after a finished bold one-PR order is not in it",
     "**Merge order:** lds#3501.\n\n- lds#3490 still needs a fix.", (), False, {}),
    ("a --help on a continued line does not count", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config \\\n  --help"), result("c1")),
     True, {}),
    ("a repository named on a continued line counts", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py \\\n  -R Morrison-Lab/ai-config"), result("c1")), False, {}),
    ("an exit 1 from a part before && does not count", TWO_READY,
     (call("c1", "git diff --quiet && git merge-tree --write-tree origin/a origin/b"),
      result("c1", "Exit code 1", error=True)), True, {}),
    ("an exit 1 after a single & does not count", TWO_READY,
     (call("c1", "git merge-tree --write-tree origin/a origin/b & false"),
      result("c1", "Exit code 1", error=True)), True, {}),
    ("an exit 1 after a finished && list counts", TWO_READY,
     (call("c1", "true && true; git merge-tree --write-tree origin/a origin/b"),
      result("c1", "Exit code 1\nabc123\nCONFLICT (content): Merge conflict in a.md", error=True)), False, {}),
    ("a list after a heading that names a PR denies",
     "### Merge order after lds#3400\n\n1. lds#3501\n2. lds#3502", (), True, {}),
]


ALERT = "> [!IMPORTANT]\n> Merge order: #6342, then this PR.\n\nWhat changes.\n"
READY_SENTENCES = "ai-config#6342 is ready for merge, and ai-config#6344 is ready for merge too."
COMMENT = "mcp__github__add_issue_comment"
# ai-config#6361: (name, tool, input, records, want a denial)
GITHUB_CASES = [
    ("an MCP comment with a merge list denies", COMMENT, {"body": TWO_READY}, (), True),
    ("an MCP comment after an overlap run passes", COMMENT, {"body": TWO_READY}, OVERLAP, False),
    ("an alert in a new PR body denies", "mcp__github__create_pull_request", {"body": ALERT}, (), True),
    ("a merge order in an issue's own text passes", "mcp__github__issue_write", {"body": TWO_READY}, (), False),
    ("ready sentences on GitHub are no list", COMMENT, {"body": READY_SENTENCES}, (), False),
    ("list items that call PRs ready on GitHub deny", COMMENT,
     {"body": "Status:\n\n1. ai-config#6342 is ready for merge.\n2. ai-config#6344 is ready for merge."}, (), True),
    ("a ready list item for this PR counts", COMMENT,
     {"body": "Status:\n\n1. ai-config#6342 is ready for merge.\n2. This PR is ready for merge."}, (), True),
    ("a second PR noted in one ready list item is not listed", COMMENT,
     {"body": "1. ai-config#6342 is ready for merge (supersedes ai-config#6300)."}, (), False),
    ("an ordinary quotation on GitHub passes", COMMENT,
     {"body": "> Merge order: #6342, then #6344.\n\nDone."}, (), False),
    ("gh pr comment --body denies", "Bash",
     {"command": "gh pr comment 6344 -R o/r --body 'Merge order: #6342, then #6344.'"}, (), True),
    ("gh api PATCH of a PR body from a file denies", "Bash",
     {"command": "gh api -X PATCH repos/o/r/pulls/6344 -F body=@{file}"}, (), True),
    ("the leading override passes", "Bash",
     {"command": "ALLOW_MERGE_LIST_WITHOUT_CONFLICT_CHECK=1 gh pr comment 1 --body 'Merge order: #2, then #3.'"},
     (), False),
    ("a command that posts nothing passes", "Bash", {"command": "echo 'Merge order: #2, then #3.'"}, (), False),
]


def run_github(tool, tool_input, records):
    path = transcript(user("post it"), *records)
    with tempfile.TemporaryDirectory() as folder:
        body = os.path.join(folder, "body.md")
        with open(body, "w", encoding="utf-8") as fh:
            fh.write(ALERT)
        if "command" in tool_input:
            command = tool_input["command"].replace("{file}", body.replace(os.sep, "/"))
            tool_input = {"command": command}
        try:
            p = subprocess.run([sys.executable, HOOK], input=json.dumps(
                {"tool_name": tool, "tool_input": tool_input, "transcript_path": path}),
                capture_output=True, encoding="utf-8", errors="replace", timeout=20)
        finally:
            os.unlink(path)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny", out.get("permissionDecisionReason", "")


def main():
    failed = 0
    for name, tool, tool_input, records, want in GITHUB_CASES:
        got, reason = run_github(tool, tool_input, records)
        if got != want or (ALERT in tool_input.values() and "this PR" not in reason):
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want}: {reason[:200]}")
    for name, text, records, want, kw in CASES:
        got, _ = run(text, records, **kw)
        if got != want:
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want}")
    denied, reason = run(TWO_READY)
    if not (denied and "ai-config#6342" in reason and "pr-overlap.py" in reason and "ai-config#6330" in reason):
        failed += 1
        print(f"FAIL: the reason names the PRs and the fix: {reason!r}")
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or p.stdout.strip():
        failed += 1
        print("FAIL: bad input must fail open")
    # ai-config#6755: no transcript on disk (a claude.ai project thread), so no
    # comparison can be seen. The list passes with a notice; a single PR, which
    # is no list, gets none.
    gone = os.path.join(tempfile.gettempdir(), "no-such-transcript-6755.jsonl")
    for name, text, path, env, want_deny, want_notice in (
            ("missing transcript: a list passes with a notice", TWO_READY, gone, PROJECT_ENV, False, True),
            ("empty transcript_path: a list passes with a notice", TWO_READY, "", PROJECT_ENV, False, True),
            ("missing transcript: one PR gets no notice", "ai-config#6342 is ready for merge.", gone,
             PROJECT_ENV, False, False),
            ("not a project thread: missing transcript still denies", TWO_READY, gone, None, True, False)):
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(
            {"tool_name": POST, "tool_input": {"text": text}, "transcript_path": path}),
            capture_output=True, text=True, timeout=20, env=env)
        out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
        got_notice = "ai-config#6755" in str(out.get("additionalContext") or "")
        got_deny = out.get("permissionDecision") == "deny"
        if p.returncode != 0 or got_deny != want_deny or got_notice != want_notice:
            failed += 1
            print(f"FAIL: {name}: {p.stdout!r} {p.stderr!r}")
    total = len(CASES) + len(GITHUB_CASES) + 6
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

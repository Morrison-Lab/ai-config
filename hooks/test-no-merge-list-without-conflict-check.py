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
    # ai-config#1533: two PRs were called disjoint from memory, twice.
    ("'disjoint, merge in any order' denies",
     "lds#3501 and lds#3502 are disjoint, so merge them in any order.", (), True, {}),
    ("'either order works' denies", "For lds#3501 and lds#3502, either order works.", (), True, {}),
    ("'no merge-order constraint' denies",
     "There is no merge-order constraint between lds#3501 and lds#3502.", (), True, {}),
    ("'order does not matter' denies", "lds#3501, lds#3502: the order does not matter.", (), True, {}),
    ("'touch different files' denies", "lds#3501 and lds#3502 touch different files.", (), True, {}),
    ("'do not conflict' denies", "lds#3501 and lds#3502 do not conflict.", (), True, {}),
    ("'does not conflict with' another PR denies", "lds#3501 does not conflict with lds#3502.", (), True, {}),
    ("'do not conflict with each other' denies",
     "lds#3501 and lds#3502 do not conflict with each other.", (), True, {}),
    ("'in any order' alone denies", "Merge lds#3501 and lds#3502 in any order.", (), True, {}),
    ("'in either order' before its list denies",
     "You can merge these in either order.\n\n- lds#3501\n- lds#3502\n", (), True, {}),
    ("'disjoint files' denies", "lds#3501 and lds#3502 change disjoint files.", (), True, {}),
    ("a curly apostrophe denies", "lds#3501 and lds#3502 don\u2019t conflict.", (), True, {}),
    ("'cannot conflict' denies", "lds#3501 and lds#3502 cannot conflict.", (), True, {}),
    ("'does not conflict with PR #N' denies",
     "#3501 does not conflict with PR #3502.", (), True, {}),
    ("no conflict with a linked PR denies",
     "lds#3501 does not conflict with [the fix](https://github.com/Morrison-Lab/lds/pull/3502).", (), True, {}),
    ("two linked PRs called disjoint deny",
     "[lds#3501](https://github.com/Morrison-Lab/lds/pull/3501) and "
     "[lds#3502](https://github.com/Morrison-Lab/lds/pull/3502) are disjoint.", (), True, {}),
    ("'do not conflict with one another' denies",
     "lds#3501 and lds#3502 do not conflict with one another.", (), True, {}),
    ("'with main or each other' denies",
     "lds#3501 and lds#3502 do not conflict with main or each other.", (), True, {}),
    ("a free order after an overlap run passes",
     "ai-config#6342 and ai-config#6344 are disjoint, so merge them in any order.", OVERLAP, False, {}),
    ("no conflict with main says nothing of the pair",
     "lds#3501 and lds#3502 do not conflict with `main`.", (), False, {}),
    ("'not disjoint' passes", "lds#3501 and lds#3502 are not disjoint.", (), False, {}),
    ("'cannot be merged in any order' passes",
     "lds#3501 and lds#3502 cannot be merged in any order.", (), False, {}),
    ("an open question about the pair passes",
     "I have not checked whether lds#3501 and lds#3502 are disjoint.", (), False, {}),
    ("an open question about two linked PRs passes",
     "I have not checked whether [lds#3501](https://github.com/Morrison-Lab/lds/pull/3501) and "
     "[lds#3502](https://github.com/Morrison-Lab/lds/pull/3502) are disjoint.", (), False, {}),
    ("'do not merge in any order' passes",
     "Do not merge lds#3501 and lds#3502 in any order.", (), False, {}),
    ("a question passes", "Can I merge lds#3501 and lds#3502 in any order?", (), False, {}),
    ("no conflict with a linked main passes",
     "lds#3501 and lds#3502 do not conflict with "
     "[main](https://github.com/Morrison-Lab/lds/tree/main).", (), False, {}),
    ("tests that run in any order pass",
     "lds#3501 and lds#3502: the tests pass in any order.", (), False, {}),
    ("a free-order list said to be unverified passes",
     "Merge these in any order (cross-PR conflicts unverified):\n\n- lds#3501\n- lds#3502\n", (), False, {}),
    ("'go in any order' denies", "lds#3501 and lds#3502 go in any order.", (), True, {}),
    ("'can land in either order' denies",
     "lds#3501 and lds#3502 can land in either order.", (), True, {}),
    ("a plan to check the pair passes",
     "I will check that lds#3501 and lds#3502 do not conflict.", (), False, {}),
    ("'does not conflict with the PR #N' denies",
     "lds#3501 does not conflict with the PR #3502.", (), True, {}),
    ("'with main or #N' denies",
     "lds#3501 does not conflict with main or lds#3502.", (), True, {}),
    ("no conflict with a bare main passes",
     "lds#3501 and lds#3502 do not conflict with main.", (), False, {}),
    ("no conflict with something else passes",
     "The rules in lds#3501 and lds#3502 do not conflict with the style guide.", (), False, {}),
    ("'disjoint from main' passes",
     "lds#3501 and lds#3502 are disjoint from main.", (), False, {}),
    ("a list is not excused by 'unverified' said of another PR",
     "Merge order:\n1. lds#3501\n2. lds#3502\n\n"
     "Separately, the conflicts for mlg#90 are unverified.", (), True, {}),
    ("'disjoint from each other' denies",
     "lds#3501 and lds#3502 are disjoint from each other.", (), True, {}),
    ("'disjoint (checked)' denies",
     "lds#3501 and lds#3502 are disjoint (checked).", (), True, {}),
    ("tests that go in any order pass",
     "The tests in lds#3501 and lds#3502 go in any order.", (), False, {}),
    ("a free order in the next sentence passes",
     "Merge lds#3501 and lds#3502 today. The two hooks load in any order.", (), False, {}),
    ("a free order called unverified in the next paragraph passes",
     "lds#3501 and lds#3502 merge in any order.\n\nCross-PR conflicts unverified.", (), False, {}),
    ("'unverified' said of other PRs denies",
     "lds#3501 and lds#3502 merge in any order.\n\n"
     "For lds#3510, cross-PR conflicts are unverified.", (), True, {}),
    ("disjoint events in course text pass", "lds#3501 and lds#3502 define disjoint events.", (), False, {}),
    ("disjoint PRs of two repositories pass", "lds#3501 and mlg#330 are disjoint.", (), False, {}),
    ("the quoted phrase passes",
     "The hook now reads \"lds#3501 and lds#3502 are disjoint\" as a claim.", (), False, {}),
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
]


def main():
    failed = 0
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
    total = len(CASES) + 6
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

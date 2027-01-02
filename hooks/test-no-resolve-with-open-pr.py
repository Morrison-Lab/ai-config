#!/usr/bin/env python3
"""Tests for hooks/no-resolve-with-open-pr.py (ai-config#6224).

A fake `gh` on PATH answers the search and PR reads from a JSON fixture, so the
tests make no network call.

Run: python3 hooks/test-no-resolve-with-open-pr.py [hooks/no-resolve-with-open-pr.py]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-resolve-with-open-pr.py")
RESOLVE = "mcp__hearthbot__set_thread_resolved"
OWN = "cmsg_014QLd5McmoUEgMPRiXeVnjS4BoPcuu2peeai1pGZnWpdv"
OTHER = "cmsg_014QLd5McmoUEgMPRiXeVnjSOTHER"

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
fx = json.load(open(os.environ["FAKE_GH_FIXTURE"], encoding="utf-8"))
args = sys.argv[1:]
if fx.get("fail"):
    sys.stderr.write("HTTP 401\n"); sys.exit(1)
if "search/issues" in args:
    if fx.get("search_refused"):
        sys.stderr.write("You have exceeded a secondary rate limit\n"); sys.exit(1)
    page = int([a for a in args if a.startswith("page=")][0].split("=")[1])
    print(json.dumps(fx["search"][page - 1])); sys.exit(0)
path = args[1]
state = fx.get("pulls", {}).get(path)
if state is None:
    sys.stderr.write("HTTP 404\n"); sys.exit(1)
print(json.dumps({"state": "closed" if state != "open" else "open", "merged": state == "merged",
                  "body": fx.get("bodies", {}).get(path, "")}))
'''


def body(tid):
    return ("<!-- claude-projects-attribution: {} -->\n_Requested by **Ezra** · "
            f"[project thread](https://claude.ai/code/project/chan_X?thread={tid})_")


def item(n, tid):
    return {"html_url": f"https://github.com/Morrison-Lab/mlg/pull/{n}", "body": body(tid)}


def page(items, total=None, incomplete=False):
    return {"total_count": len(items) if total is None else total,
            "incomplete_results": incomplete, "items": items}


WAKE = {"type": "user", "message": {"role": "user", "content":
        f'<wake reason="spawn"><thread ts="{OWN}"><message>You are a Thread Session created '
        'by this project</message></thread></wake>'}}
# A coordinator's wake names a thread but carries no Thread Session marker.
COORD_WAKE = {"type": "user", "message": {"role": "user", "content":
              f'<wake reason="mention"><thread ts="{OWN}"></thread></wake>'}}


GH_API_CREATE = "gh api repos/Morrison-Lab/ai-config/pulls -f title=t -f head=b -f base=main"


def created(n, uid="c1", extra="", via_bash=False, command="gh pr create --fill"):
    use = ({"type": "tool_use", "id": uid, "name": "Bash", "input": {"command": command}}
           if via_bash else
           {"type": "tool_use", "id": uid, "name": "mcp__github__create_pull_request", "input": {}})
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [use]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid,
             "content": f'{{"url":"https://github.com/Morrison-Lab/ai-config/pull/{n}"{extra}}}'}]}},
    ]


def created_bare(n, uid="c9", command=None):
    use = {"type": "tool_use", "id": uid, "name": "Bash",
           "input": {"command": command or GH_API_CREATE + " --jq .number"}}
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [use]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid, "content": f"{n}\n"}]}},
    ]


STACKED = ',"body":"Stacked on https://github.com/Morrison-Lab/ai-config/pull/5"'
PULL = "repos/Morrison-Lab/ai-config/pulls/"


EMPTY = {"search": [page([])]}

# (name, tool_input, transcript entries, fixture, should_deny)
CASES = [
    ("own thread owns an open PR", {"resolved": True}, [WAKE],
     {"search": [page([item(336, OWN)])]}, True),
    ("own thread owns no open PR", {"resolved": True}, [WAKE],
     {"search": [page([item(9, OTHER)])]}, False),
    ("thread_id argument owns an open PR", {"resolved": True, "thread_id": OTHER}, [WAKE],
     {"search": [page([item(9, OTHER)])]}, True),
    ("thread_id argument owns none, own thread does", {"resolved": True, "thread_id": OTHER}, [WAKE],
     {"search": [page([item(336, OWN)])]}, False),
    ("gh fails: unknown denies", {"resolved": True}, [WAKE], {"fail": True}, True),
    ("incomplete_results denies", {"resolved": True}, [WAKE],
     {"search": [page([], incomplete=True)]}, True),
    ("short read denies", {"resolved": True}, [WAKE],
     {"search": [page([item(9, OTHER)], total=150)]}, True),
    ("second page is read", {"resolved": True}, [WAKE],
     {"search": [page([item(i, OTHER) for i in range(100)], total=101),
                 page([item(500, OWN)], total=101)]}, True),
    ("no own thread and no thread_id denies", {"resolved": True}, [], EMPTY, True),
    ("PR created here and still open denies (index lag)", {"resolved": True},
     [WAKE, *created(77)], {**EMPTY, "pulls": {"repos/Morrison-Lab/ai-config/pulls/77": "open"}}, True),
    ("PR created here and merged allows", {"resolved": True},
     [WAKE, *created(77)], {**EMPTY, "pulls": {"repos/Morrison-Lab/ai-config/pulls/77": "merged"}}, False),
    ("PR created here unreadable denies", {"resolved": True},
     [WAKE, *created(77)], EMPTY, True),
    ("coordinator without thread_id has no own thread: denies", {"resolved": True}, [COORD_WAKE],
     EMPTY, True),
    ("coordinator's created PRs do not block another thread's resolve",
     {"resolved": True, "thread_id": OWN}, [COORD_WAKE, *created(77)],
     {**EMPTY, "pulls": {PULL + "77": "open"}}, False),
    ("only the created PR's own URL counts, not one its body links", {"resolved": True},
     [WAKE, *created(77, extra=STACKED)],
     {**EMPTY, "pulls": {PULL + "77": "merged", PULL + "5": "open"}}, False),
    ("PR created with gh pr create in Bash and open denies", {"resolved": True},
     [WAKE, *created(78, via_bash=True)], {**EMPTY, "pulls": {PULL + "78": "open"}}, True),
    # ai-config#6256 and #6260 were opened this way, with no attribution block.
    ("PR created with gh api in Bash and open denies", {"resolved": True},
     [WAKE, *created(79, via_bash=True, command=GH_API_CREATE)],
     {**EMPTY, "pulls": {PULL + "79": "open"}}, True),
    ("gh api create filtered to a bare number and open denies", {"resolved": True},
     [WAKE, *created_bare(80)], {**EMPTY, "pulls": {PULL + "80": "open"}}, True),
    # A UMS subagent opened the PR before the resolve; only its own
    # transcript, under t/subagents/, shows the create.
    ("PR created inside a subagent and open denies", {"resolved": True},
     [WAKE, {"__subagent__": created(81, uid="s1", via_bash=True, command=GH_API_CREATE)}],
     {**EMPTY, "pulls": {PULL + "81": "open"}}, True),
    ("gh placeholder repo is not recorded", {"resolved": True},
     [WAKE, *created_bare(82, command="gh api repos/{owner}/{repo}/pulls -f title=t --jq .number")],
     {**EMPTY, "pulls": {"repos/{owner}/{repo}/pulls/82": "open"}}, False),
    ("non-numeric total_count denies", {"resolved": True}, [WAKE],
     {"search": [{"total_count": "lots", "incomplete_results": False, "items": []}]}, True),
    ("string message entry does not crash the read", {"resolved": True},
     [WAKE, {"type": "user", "message": "plain"}], EMPTY, False),
    ("resolved false is not checked", {"resolved": False}, [WAKE], {"fail": True}, False),
    ("other tool is not checked", None, [WAKE], {"fail": True}, False),
]


SESSION = "session_01VDkNzpFp44"
BLIND = {"CLAUDE_CODE_PROJECTS_SESSION": "1", "CLAUDE_CODE_REMOTE_SESSION_ID": "cse_01VDkNzpFp44"}


def session_body(tid, session=SESSION):
    return body(tid) + f"\n\nhttps://claude.ai/code/{session}"


def linked(n):
    return {"type": "pr-link", "sessionId": "s", "prNumber": n,
            "prUrl": f"https://github.com/Morrison-Lab/ai-config/pull/{n}"}


def session_item(n, tid, session=SESSION):
    return {"html_url": f"https://github.com/Morrison-Lab/mlg/pull/{n}", "body": session_body(tid, session)}


R = {"resolved": True}
REFUSED = {"search_refused": True}
OURS = {"bodies": {PULL + "77": session_body(OWN)}}
SAW_77 = "ai-config/pull/77"
# ai-config#7844: search is refused, and reads of single PRs still work.
# (name, tool_input, transcript entries, fixture, env, text the denial holds, text it does not)
REFUSED_CASES = [
    ("search refused: an open PR created here is named", R, [WAKE, *created(77)],
     {**REFUSED, "pulls": {PULL + "77": "open"}}, {}, [SAW_77, "secondary rate limit", "may be others"], []),
    ("search refused: a merged PR created here still denies", R, [WAKE, *created(77)],
     {**REFUSED, "pulls": {PULL + "77": "merged"}}, {}, ["secondary rate limit", "retry"], [SAW_77]),
    ("search refused: no known PR still denies", R, [WAKE], REFUSED, {}, ["secondary rate limit", "retry"], []),
    ("search refused: the known PR cannot be read", R, [WAKE, *created(77)], REFUSED, {}, ["retry"], [SAW_77]),
    ("search refused, another thread_id: our open PR is not named", {**R, "thread_id": OTHER},
     [WAKE, *created(77)], {**REFUSED, "pulls": {PULL + "77": "open"}}, {}, ["retry"], [SAW_77]),
    ("search refused, blind: an open pr-link PR is named", R, [linked(77)],
     {**REFUSED, **OURS, "pulls": {PULL + "77": "open"}}, BLIND, [SAW_77, "may be others"], []),
    ("search refused, blind: a merged pr-link PR still denies", R, [linked(77)],
     {**REFUSED, **OURS, "pulls": {PULL + "77": "merged"}}, BLIND, ["retry"], [SAW_77]),
    ("search refused, blind, another thread_id: our open PR is not named", {**R, "thread_id": OTHER},
     [linked(77)], {**REFUSED, **OURS, "pulls": {PULL + "77": "open"}}, BLIND, ["retry"], [SAW_77]),
]
# ai-config#6651: a cloud project thread, whose transcript holds no turn.
# (name, transcript entries, fixture, env, should_deny)
BLIND_CASES = [
    ("blind: no PR of this session is open", [], {"search": [page([item(9, OTHER)])]}, BLIND, False),
    ("blind: an open PR links this session", [], {"search": [page([session_item(9, OWN)])]}, BLIND, True),
    ("blind: an open PR links a session with a longer id", [],
     {"search": [page([session_item(9, OTHER, SESSION + "X")])]}, BLIND, False),
    ("blind: a pr-link PR not yet in search is open", [linked(77)],
     {**EMPTY, "pulls": {PULL + "77": "open"}, "bodies": {PULL + "77": session_body(OWN)}}, BLIND, True),
    ("blind: a pr-link PR of another session is not ours", [linked(77)],
     {**EMPTY, "pulls": {PULL + "77": "open"}, "bodies": {PULL + "77": body(OTHER)}}, BLIND, False),
    ("blind: a merged pr-link PR allows", [linked(77)],
     {**EMPTY, "pulls": {PULL + "77": "merged"}, "bodies": {PULL + "77": session_body(OWN)}}, BLIND, False),
    ("blind: a merged PR names the thread, whose older PR is open", [linked(77)],
     {"search": [page([item(336, OWN)])], "pulls": {PULL + "77": "merged"},
      "bodies": {PULL + "77": session_body(OWN)}}, BLIND, True),
    ("blind: a pr-link PR that cannot be read denies", [linked(77)], EMPTY, BLIND, True),
    ("blind: own thread_id, a pr-link PR not yet in search is open", [linked(77)],
     {**EMPTY, "pulls": {PULL + "77": "open"}, "bodies": {PULL + "77": session_body(OWN)}, "arg": OWN}, BLIND, True),
    ("blind: another thread_id, this session's PR is open", [],
     {"search": [page([session_item(9, OWN)])], "arg": OTHER}, BLIND, False),
    ("blind: gh fails", [], {"fail": True}, BLIND, True),
    ("blind: no session id", [], EMPTY, {"CLAUDE_CODE_PROJECTS_SESSION": "1"}, True),
    ("session id outside a project thread", [], EMPTY,
     {"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_01VDkNzpFp44"}, True),
    ("a coordinator with a readable transcript still denies", [COORD_WAKE], EMPTY, BLIND, True),
]


def run(tool_input, entries, fixture, tmp, extra_env=None):
    fx = os.path.join(tmp, "fx.json")
    with open(fx, "w", encoding="utf-8") as fh:
        json.dump(fixture, fh)
    tpath = os.path.join(tmp, "t.jsonl")
    sub_dir = os.path.join(tmp, "t", "subagents")
    shutil.rmtree(os.path.join(tmp, "t"), ignore_errors=True)
    main_entries = [e for e in entries if "__subagent__" not in e]
    with open(tpath, "w", encoding="utf-8") as fh:
        for e in main_entries:
            fh.write(json.dumps(e) + "\n")
    for e in entries:
        if "__subagent__" in e:
            os.makedirs(sub_dir, exist_ok=True)
            with open(os.path.join(sub_dir, "agent-x.jsonl"), "w", encoding="utf-8") as fh:
                for sub in e["__subagent__"]:
                    fh.write(json.dumps(sub) + "\n")
    name = RESOLVE if tool_input is not None else "mcp__hearthbot__post_message"
    payload = {"tool_name": name, "tool_input": tool_input or {"text": "hi"}, "transcript_path": tpath}
    # The session running these tests may itself be a cloud project thread.
    base = {k: v for k, v in os.environ.items() if k not in (
        "CLAUDE_CODE_PROJECTS_SESSION", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_REMOTE_SESSION_ID")}
    env = {**base, **(extra_env or {}), "PATH": f"{tmp}{os.pathsep}{os.environ.get('PATH', '')}",
           "FAKE_GH_FIXTURE": fx}
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                         capture_output=True, text=True, env=env, timeout=60)
    if out.returncode != 0:
        raise AssertionError(f"hook exited {out.returncode}: {out.stderr}")
    return '"deny"' in out.stdout, out.stdout


def main() -> int:
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        write_fake_exe(tmp, "gh", FAKE_GH.replace("#!/usr/bin/env python3", f"#!{sys.executable}", 1))
        cases = [(*case, None) for case in CASES]
        cases += [(name, {**R, **({"thread_id": fixture["arg"]} if "arg" in fixture else {})}, entries, fixture, want, env) for name, entries, fixture, env, want in BLIND_CASES]
        for name, tool_input, entries, fixture, want, env in cases:
            got, out = run(tool_input, entries, fixture, tmp, env)
            ok = got == want
            failures += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": {out}"))
        for name, tool_input, entries, fixture, env, holds, lacks in REFUSED_CASES:
            denied, out = run(tool_input, entries, fixture, tmp, env)
            ok = denied and all(t in out for t in holds) and not any(t in out for t in lacks)
            failures += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": {out}"))
    total = len(cases) + len(REFUSED_CASES)
    print(f"{total - failures}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

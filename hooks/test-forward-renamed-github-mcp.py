#!/usr/bin/env python3
"""Tests for forward-renamed-github-mcp.py (ai-config#6986).

The first half runs the forwarder over small stand-in hooks, to pin which hooks
run, what they are given and how their answers combine. The second half runs it
over the real hooks.json.
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOOK = Path(sys.argv[1]).resolve()
ROOT = HOOK.parent.parent
FAILED = 0
PASSED = 0


def check(name, ok, detail=""):
    global FAILED, PASSED
    if ok:
        PASSED += 1
        print(f"PASS: {name}")
    else:
        FAILED += 1
        print(f"FAIL: {name} {detail}")


TEMP = tempfile.mkdtemp()


def run(hook, payload, **env):
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    proc = subprocess.run([sys.executable, str(hook)], input=text, capture_output=True, text=True,
                          encoding="utf-8", env=dict(os.environ, TMPDIR=TEMP, TEMP=TEMP, TMP=TEMP, **env))
    return proc.returncode, (json.loads(proc.stdout) if proc.stdout.strip() else {}), proc.stderr


def decision(answer):
    return answer.get("hookSpecificOutput", {}).get("permissionDecision")


def pre(tool, **extra):
    return dict({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {}}, **extra)


# Stand-in hooks. Each run writes its name and the payload it got to a file of
# its own under `log`: they run at the same time, and on Windows two processes
# appending to one file can overwrite each other (ai-config#5704). The rename
# keeps a half-written record out of sight.
RECORD = '''import json, os, sys, time
p = json.load(sys.stdin)
record = os.path.join(os.path.dirname(os.path.realpath(__file__)), "log", f"{time.time_ns()}-{os.getpid()}")
with open(record + ".part", "w", encoding="utf-8") as fh:
    t = p.get("transcript_path")
    p["ran_in"], p["ran_root"] = os.getcwd(), os.environ.get("CLAUDE_PLUGIN_ROOT")
    fh.write(json.dumps([os.path.basename(__file__), p, open(t, encoding="utf-8").read() if t else None]))
os.replace(record + ".part", record + ".json")
'''


def say(inner):
    return RECORD + f"print(json.dumps({{'hookSpecificOutput': dict({{'hookEventName': 'PreToolUse'}}, **{inner!r})}}))\n"


STANDINS = {
    "all.py": RECORD,
    "note.py": say({"additionalContext": "a note"}),
    "deny.py": say({"permissionDecision": "deny", "permissionDecisionReason": "denied here"}),
    "ask.py": say({"permissionDecision": "ask", "permissionDecisionReason": "asked here"}),
    "allow.py": say({"permissionDecision": "allow", "updatedInput": {"a": 1}}),
    "exit2.py": RECORD + "print('refused on stderr', file=sys.stderr)\nsys.exit(2)\n",
    "crash.py": RECORD + "raise RuntimeError('broken')\n",
    "slow.py": RECORD + "import time\ntime.sleep(30)\n",
    "stop.py": RECORD + "print(json.dumps({'continue': False, 'stopReason': 'stop here', 'systemMessage': 'told'}))\n",
    "wide.py": RECORD,
    "post.py": RECORD + "print(json.dumps({'decision': 'block', 'reason': 'seen after'}))\n",
}
GROUPS = [
    ("PreToolUse", "mcp__github__.*", ["all.py"]),
    ("PreToolUse", "mcp__github__note_tool|Bash", ["note.py"]),
    ("PreToolUse", "mcp__github__deny_tool", ["note.py", "ask.py", "deny.py"]),
    ("PreToolUse", "mcp__github__ask_tool", ["ask.py", "note.py"]),
    ("PreToolUse", "mcp__github__allow_tool", ["allow.py"]),
    ("PreToolUse", "mcp__github__exit_tool", ["exit2.py"]),
    ("PreToolUse", "mcp__github__crash_tool", ["crash.py", "note.py"]),
    ("PreToolUse", "mcp__github__slow_tool", ["slow.py", "note.py"]),
    ("PreToolUse", "mcp__github__stop_tool", ["stop.py"]),
    ("PreToolUse", "mcp__.*", ["wide.py"]),
    ("PostToolUse", "mcp__github__.*|Bash", ["post.py"]),
]


def fixture(folder):
    root = Path(folder)
    (root / "hooks" / "log").mkdir(parents=True)
    (root / "scripts" / "lib").mkdir(parents=True)
    shutil.copy(HOOK, root / "hooks" / HOOK.name)
    shutil.copy(ROOT / "hooks" / "_live.py", root / "hooks")
    for name in ("hook_answers.py", "hook_list.py", "hook_matcher.py", "tool_names.py"):
        shutil.copy(ROOT / "scripts" / "lib" / name, root / "scripts" / "lib")
    for name, body in STANDINS.items():
        (root / "hooks" / name).write_text(body, encoding="utf-8")
    events = {}
    for event, matcher, scripts in GROUPS:
        events.setdefault(event, []).append({"matcher": matcher, "hooks": [
            {"type": "command", "script": s, "timeout": 2 if s == "slow.py" else 20} for s in scripts]})
    (root / "hooks" / "hooks.json").write_text(json.dumps({"hooks": events}), encoding="utf-8")
    return root / "hooks" / HOOK.name


with tempfile.TemporaryDirectory() as tmp:
    hook = fixture(tmp)
    log = hook.parent / "log"

    def calls():
        records = []
        for path in sorted(log.glob("*.json")):
            records.append(json.loads(path.read_text(encoding="utf-8")))
            path.unlink()
        return records

    _, out, _ = run(hook, pre("mcp__github-local__other_tool"))
    ran = calls()
    check("only hooks bound to the standard name run; a wide one is left to the harness",
          [c[0] for c in ran] == ["all.py"], ran)
    check("the hook is given the standard name", ran[0][1]["tool_name"] == "mcp__github__other_tool")
    check("silent hooks give a silent answer", out == {}, out)

    for tool in ("mcp__github__other_tool", "mcp__slack__post", "Bash", "mcp__github-local", "mcp__", None):
        _, out, _ = run(hook, pre(tool))
        check(f"{tool}: nothing is forwarded", out == {} and not calls(), out)

    for tool in ("mcp__GitHub__note_tool", "mcp__GITHUB__note_tool", "mcp__plugin_github_github__note_tool",
                 "mcp__my__github__note_tool"):
        _, out, _ = run(hook, pre(tool))
        check(f"{tool} is forwarded",
              out.get("hookSpecificOutput", {}).get("additionalContext") == "a note", out)
    calls()
    for tool in ("merge_pull_request", "enable_pr_auto_merge"):
        run(hook, pre(f"mcp__0f3a__{tool}"))
        check(f"{tool} on any server is forwarded", [c[0] for c in calls()] == ["all.py"])
    (Path(tmp) / "work").mkdir()
    run(hook, pre("mcp__github-local__other_tool", cwd=str(Path(tmp) / "work")))
    ((_, given, _),) = calls()
    check("a hook runs in the call's folder", os.path.samefile(given["ran_in"], Path(tmp) / "work"), given)
    check("a hook is told the plugin's root", os.path.samefile(given["ran_root"], tmp), given)
    _, out, _ = run(hook, pre("mcp__github-local__stop_tool"))
    calls()
    check("a stop and a message to the user are passed on", out.get("continue") is False
          and out.get("stopReason") == "stop here" and out.get("systemMessage") == "told", out)
    run(hook, pre("mcp__0f3a__get_me"))
    check("another tool on an unrelated server is not", not calls())

    _, out, _ = run(hook, pre("mcp__github-local__deny_tool"))
    check("a deny beats an ask", decision(out) == "deny", out)
    check("only the deny's reason is given",
          out["hookSpecificOutput"]["permissionDecisionReason"] == "denied here", out)
    check("a note survives a deny", out["hookSpecificOutput"]["additionalContext"] == "a note", out)
    _, out, _ = run(hook, pre("mcp__github-local__ask_tool"))
    check("an ask asks", decision(out) == "ask", out)
    _, out, _ = run(hook, pre("mcp__github-local__allow_tool"))
    check("an allow does not skip the permission prompt, and its rewrite is kept",
          decision(out) is None and out["hookSpecificOutput"]["updatedInput"] == {"a": 1}, out)
    _, out, _ = run(hook, pre("mcp__github-local__exit_tool"))
    check("exit 2 denies with its stderr", decision(out) == "deny"
          and "refused on stderr" in out["hookSpecificOutput"]["permissionDecisionReason"], out)
    _, out, err = run(hook, pre("mcp__github-local__crash_tool"))
    said = out["hookSpecificOutput"]["additionalContext"]
    check("a crash is reported and decides nothing", decision(out) is None and "crash.py exited" in said, out)
    check("the other hooks still answer", said.startswith("a note\n\n"), out)
    _, out, err = run(hook, pre("mcp__github-local__slow_tool"))
    check("a timeout is reported and decides nothing",
          decision(out) is None and "slow.py did not finish" in out["systemMessage"], out)
    quick = hook.with_name("quick.py")
    text = hook.read_text(encoding="utf-8")
    quick.write_text(text.replace("DEADLINE_S = 130", "DEADLINE_S = 1"), encoding="utf-8")
    catalog_file = hook.with_name("hooks.json")
    catalog_text = catalog_file.read_text(encoding="utf-8")
    catalog_file.write_text(catalog_text.replace('"timeout": 2}', '"timeout": 20}'), encoding="utf-8")
    began = time.monotonic()
    _, out, err = run(quick, pre("mcp__github-local__slow_tool"))
    check("past the deadline a hook that got too little time refuses, and the others are heard",
          time.monotonic() - began < 15 and decision(out) == "deny"
          and "slow.py did not get its full time" in out["hookSpecificOutput"]["permissionDecisionReason"]
          and out["hookSpecificOutput"]["additionalContext"] == "a note", (out, err))
    catalog_file.write_text(catalog_text, encoding="utf-8")

    _, out, _ = run(hook, {"hook_event_name": "PostToolUse", "tool_name": "mcp__github-local__x"})
    check("PostToolUse hooks run, and a block is a block",
          out.get("decision") == "block" and out.get("reason") == "seen after", out)
    calls()

    transcript = Path(tmp) / "session-1.jsonl"
    lines = [
        {"message": {"content": [{"type": "tool_use", "name": "mcp__github-local__search_issues"}]}},
        {"message": {"content": [{"type": "text", "text": 'say "name": "mcp__github-local__x" \u00e9'}]}},
        {"message": {"content": [{"type": "tool_use", "name": "mcp__slack__post"}]}},
        {"name": "call_mcp_tool", "args": {"ServerName": "slack", "ToolName": "post"}},
        {"name": "call_mcp_tool", "args": {"ServerName": "github-local", "ToolName": "get_commit"}},
        {"name": "call_mcp_tool", "args": {"ServerName": '"github-local"', "ToolName": '"get_commit"'}},
        {"name": "call_mcp_tool", "args": {"serverName": "GitHub"}},
        {"name": "call_mcp_tool", "args": {"server": "my-github"}},
    ]
    before = "".join(json.dumps(ln, ensure_ascii=False) + "\n" for ln in lines)
    transcript.write_text(before, encoding="utf-8")
    (Path(tmp) / "session-1" / "subagents").mkdir(parents=True)
    run(hook, pre("mcp__github-local__other_tool", transcript_path=str(transcript)))
    ((_, given, read),) = calls()
    seen = [json.loads(ln) for ln in read.splitlines()]
    check("the hook reads standard tool names",
          seen[0]["message"]["content"][0]["name"] == "mcp__github__search_issues", seen)
    check("prose and other tools are unchanged", seen[1:4] == lines[1:4], seen)
    check("a server recorded apart from its tool gets the standard name",
          [ln["args"] for ln in seen[4:]] == [
              {"ServerName": "github", "ToolName": "get_commit"},
              {"ServerName": '"github"', "ToolName": '"get_commit"'},
              {"serverName": "github"}, {"server": "github"}], seen)
    beside = Path(given["transcript_path"]).with_name("session-1")
    check("the subagents' transcripts are reachable beside the copy",
          os.name == "nt" or (beside / "subagents").is_dir(), beside)
    check("the copy keeps the session's file name",
          Path(given["transcript_path"]).name == "session-1.jsonl"
          and given["transcript_path"] != str(transcript))
    check("the original is unchanged", transcript.read_text(encoding="utf-8") == before)
    first = given["transcript_path"]
    old = Path(TEMP) / ("ai-config-renamed-github-" + "0" * 24)
    others = [Path(TEMP) / "github-mcp-server", Path(TEMP) / "ai-config-renamed-github-notes"]
    for folder in (old, *others):
        folder.mkdir()
        os.utime(folder, (0, 0))
    transcript.write_text(before + json.dumps({"last": 1}) + "\n", encoding="utf-8")
    run(hook, pre("mcp__github-local__other_tool", transcript_path=str(transcript)))
    ((_, given, read),) = calls()
    check("the copy has the same path on every call", given["transcript_path"] == first)
    check("the copy is refreshed on every call", read.endswith('{"last": 1}\n'), read)
    check("a day-old copy is removed", not old.exists())
    check("no other folder is removed", all(folder.exists() for folder in others))
    check("the copy is private", os.name == "nt" or Path(first).parent.stat().st_mode & 0o077 == 0)

    agent = Path(tmp) / "session-1" / "subagents" / "agent-1.jsonl"
    agent.write_text(before, encoding="utf-8")
    run(hook, pre("mcp__github-local__other_tool", transcript_path=str(agent)))
    ((_, given, read),) = calls()
    copy = Path(given["transcript_path"])
    parent = copy.parent.parent.with_name("session-1.jsonl")
    check("a subagent's copy keeps its place below its session",
          copy.parts[-3:] == agent.parts[-3:] and "mcp__github__search_issues" in read, copy)
    check("the parent session's copy has standard names",
          "mcp__github__search_issues" in parent.read_text(encoding="utf-8"))

    blocked = Path(tmp) / "blocked.jsonl"
    blocked.write_text(before, encoding="utf-8")
    run(hook, pre("mcp__github-local__other_tool", transcript_path=str(blocked)))
    folder = Path(calls()[0][1]["transcript_path"]).parent
    shutil.rmtree(folder)
    folder.write_text("in the way", encoding="utf-8")
    _, out, _ = run(hook, pre("mcp__github-local__other_tool", transcript_path=str(blocked)))
    check("a transcript that cannot be copied denies", decision(out) == "deny" and not calls(), out)
    folder.unlink()
    if os.name != "nt":
        elsewhere = Path(tmp) / "elsewhere"
        elsewhere.mkdir()
        folder.symlink_to(elsewhere)
        _, out, _ = run(hook, pre("mcp__github-local__other_tool", transcript_path=str(blocked)))
        check("a linked copy folder is refused",
              decision(out) == "deny" and not calls() and not list(elsewhere.iterdir()), out)
        folder.unlink()

    short = Path(tmp) / "antigravity" / "transcript.jsonl"
    short.parent.mkdir()
    for file in (short, short.with_name("transcript_full.jsonl")):
        file.write_text(before, encoding="utf-8")
    run(hook, pre("mcp__github-local__other_tool", transcript_path=str(short)))
    ((_, given, _),) = calls()
    full = Path(given["transcript_path"]).with_name("transcript_full.jsonl")
    check("the full transcript beside a short one has standard names too",
          "mcp__github__search_issues" in full.read_text(encoding="utf-8"))

    _, out, err = run(hook, pre("mcp__github-local__deny_tool", tool_input={"b": "\u201chi\u201d"}),
                      PYTHONIOENCODING="cp1252")
    check("a curly quote under a Windows code page does not skip the guards", decision(out) == "deny", err)
    check("the text arrives intact", calls()[0][1]["tool_input"] == {"b": "\u201chi\u201d"})
    gone = str(Path(tmp) / "gone.jsonl")
    code, out, err = run(hook, pre("mcp__github-local__other_tool", transcript_path=gone))
    calls()
    check("a hook is given a missing transcript's own path", code == 0 and "gone.jsonl" in err, err)

    code, out, _ = run(hook, "not json")
    check("unreadable input passes", code == 0 and out == {})
    (hook.parent / "hooks.json").write_text("{", encoding="utf-8")
    _, out, _ = run(hook, pre("mcp__github-local__other_tool"))
    check("an unreadable hooks.json denies", decision(out) == "deny", out)
    _, out, _ = run(hook, pre("mcp__github__other_tool"))
    check("the standard name never depends on it", out == {}, out)
    lib = hook.parent.parent / "scripts" / "lib"
    for name in ("hook_answers.py", "hook_list.py", "hook_matcher.py", "tool_names.py"):
        lib.joinpath(name).rename(lib / "away")
        _, out, _ = run(hook, pre("mcp__github-local__other_tool"))
        check(f"a missing {name} denies", decision(out) == "deny" and name[:-3] in json.dumps(out), out)
        _, out, _ = run(hook, pre("mcp__github__other_tool"))
        check(f"a missing {name} leaves the standard name alone", out == {}, out)
        (lib / "away").rename(lib / name)

# The real catalog.
spec = importlib.util.spec_from_file_location("forwarder", HOOK)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
catalog = mod.read_hook_list(ROOT / "hooks" / "hooks.json")

with tempfile.TemporaryDirectory() as tmp:
    target, partial = Path(tmp) / "copy", Path(tmp) / "partial"
    target.write_text("earlier", encoding="utf-8")
    partial.write_text("new", encoding="utf-8")
    real_replace, real_sleep = mod.os.replace, mod.time.sleep
    tries = []

    def refuse(*_):
        tries.append(1)
        raise PermissionError("in use")

    mod.time.sleep = lambda _: None
    mod.os.replace = refuse
    mod.replace_file(str(partial), str(target))
    check("a copy that stays in use is read as it is",
          target.read_text(encoding="utf-8") == "earlier" and not partial.exists() and len(tries) > 1)
    partial.write_text("new", encoding="utf-8")
    os.utime(target, (time.time() - 60,) * 2)
    try:
        mod.replace_file(str(partial), str(target))
        refused = False
    except PermissionError:
        refused = True
    check("an older copy in use is not read", refused)
    tries.clear()
    mod.os.replace = lambda a, b: real_replace(a, b) if len(tries) > 5 else refuse()
    mod.replace_file(str(partial), str(target))
    check("a copy in use for a moment is replaced", target.read_text(encoding="utf-8") == "new")
    mod.os.replace, mod.time.sleep = real_replace, real_sleep

    if hasattr(os, "getuid"):
        real_uid = os.getuid
        mod.os.getuid = lambda: real_uid() + 1
        try:
            mod.copy_folder(str(target))
            refused = False
        except OSError:
            refused = True
        mod.os.getuid = real_uid
        check("another user's copy folder is refused", refused)
        os.rmdir(mod.copy_folder(str(target)))

    def broken(*_):
        raise RuntimeError("can't start new thread")

    real_answer, mod.answer_for = mod.answer_for, broken
    real_stdin, sys.stdin = sys.stdin, io.TextIOWrapper(io.BytesIO(json.dumps(pre("mcp__github-local__x")).encode()))
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        mod.main()
    sys.stdin, mod.answer_for = real_stdin, real_answer
    check("an unexpected failure denies", decision(json.loads(said.getvalue())) == "deny", said.getvalue())

bound = 0
for event, groups in catalog["hooks"].items():
    for group in groups:
        matcher = group.get("matcher") or ""
        if "mcp__github__" not in matcher:
            continue
        for entry in group["hooks"]:
            bound += 1
            plain = f'python3 -X utf8 "${{CLAUDE_PLUGIN_ROOT}}/hooks/_live.py" {entry["script"]}'
            check(f"{entry['script']} is a command the forwarder reproduces",
                  entry["command"] == plain and "if" not in entry, entry["command"])
            check(f"{entry['script']} is on an event the forwarder is bound to",
                  event in ("PreToolUse", "PostToolUse"), event)
check("the real catalog has hooks to forward", bound > 20, bound)

for tool in ("merge_pull_request", "create_pull_request", "add_issue_comment", "push_files",
             "issue_write", "pull_request_review_write"):
    renamed, standard = f"mcp__github-local__{tool}", f"mcp__github__{tool}"

    def firing(name):
        return [h["script"] for g in catalog["hooks"]["PreToolUse"]
                if mod.matcher_matches(name, g.get("matcher") or "", "PreToolUse") for h in g["hooks"]]

    extra = [h["script"] for h in mod.hooks_to_run(catalog, "PreToolUse", renamed, standard)]
    check(f"{tool}: the renamed server gets the same hooks, each once",
          sorted(firing(renamed) + extra) == sorted(firing(standard) + ([HOOK.name] if HOOK.name not in firing(standard) else [])),
          set(firing(standard)) ^ set(firing(renamed) + extra))
    check(f"{tool}: this hook is bound to the renamed server", HOOK.name in firing(renamed))

env_home = tempfile.mkdtemp()
os.environ["HOME"] = env_home
_, out, err = run(HOOK, pre("mcp__github-local__merge_pull_request", session_id="s", cwd=env_home,
                            tool_input={"owner": "Morrison-Lab", "repo": "lds", "pullNumber": 1}))
check("an unauthorized merge through a renamed server is denied", decision(out) == "deny", (out, err[-500:]))
check("the denial is about the merge, not a broken forwarder",
      "server name the GitHub guards" not in json.dumps(out) and "merge" in json.dumps(out).lower(), out)
_, out, err = run(HOOK, pre("mcp__github-local__get_me", session_id="s", cwd=env_home))
check("a plain read through a renamed server passes", decision(out) is None, (out, err[-500:]))
shutil.rmtree(env_home, ignore_errors=True)

shutil.rmtree(TEMP, ignore_errors=True)
print(f"\n{PASSED} passed, {FAILED} failed")
sys.exit(1 if FAILED else 0)

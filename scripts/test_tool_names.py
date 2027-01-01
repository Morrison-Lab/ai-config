#!/usr/bin/env python3
"""Tests for scripts/lib/tool_names.py.

Each case pins one tool spelling or input shape (ai-config#4266); a spelling
missing here is a tool call some hook silently ignores. Unmeasured names are
marked in the module.

A later section runs each hook that imports the module from a directory
without it, and pins what the hook still does on such a broken install.

The last section checks that hooks count a GitHub call in the transcript made
through a renamed MCP server, and looks for hooks that read names raw (ai-config#7004).

Run:  python3 scripts/test_tool_names.py
"""
import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))

import tool_names  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok    {label}")
    else:
        print(f"  FAIL  {label}: got {got!r}, want {want!r}")
        failures.append(label)


for name in ("Agent", "Task", "invoke_subagent", "dispatch_agent",
             "run_agent", "spawn_agent", "collaboration.spawn_agent"):
    check(f"{name} launches a subagent", tool_names.is_subagent_tool(name), True)
for name in ("Write", "Edit", "MultiEdit", "NotebookEdit", "write_to_file",
             "write_file", "edit_file", "create_file", "replace_file_content",
             "apply_patch", "str_replace_editor"):
    check(f"{name} writes a file", tool_names.is_write_tool(name), True)
for name in ("Bash", "PowerShell", "run_command", "execute_command",
             "terminal", "shell"):
    check(f"{name} runs a shell command", tool_names.is_shell_tool(name), True)
for name in ("Read", "Skill", "SendMessage", "", None, 3):
    check(f"{name!r} is none of the three",
          (tool_names.is_subagent_tool(name), tool_names.is_write_tool(name),
           tool_names.is_shell_tool(name)),
          (False, False, False))

deep = "[" * 100000
W, C, B = (tool_names.write_target, tool_names.shell_command,
           tool_names.subagent_brief)
for label, fn, inp, want in (
    ("write target from file_path", W, {"file_path": "/a/b"}, "/a/b"),
    ("write target from Antigravity's TargetFile", W, {"TargetFile": "/c"}, "/c"),
    ("write target from Path", W, {"Path": "/e"}, "/e"),
    ("write target from Cursor's filePath", W, {"filePath": "/d"}, "/d"),
    ("write target missing", W, {"content": "x"}, ""),
    ("write target of a non-dict", W, "x", ""),
    ("shell command from command", C, {"command": "git status"}, "git status"),
    ("shell command from Antigravity's CommandLine", C, {"CommandLine": "ls"}, "ls"),
    ("brief from prompt and description", B,
     {"prompt": "fix it", "description": "short"}, "fix it short"),
    ("brief from an invoke_subagent Subagents list", B,
     {"Subagents": [{"Prompt": "record in ai-config", "Role": "r"}]},
     "record in ai-config r"),
    ("brief from a Subagents JSON list", B,
     {"Subagents": '[{"Prompt": "run ums"}]'}, "run ums"),
    ("brief from a Subagents JSON object", B,
     {"Subagents": '{"Prompt": "run ums"}'}, "run ums"),
    ("brief from a Subagents dict", B, {"Subagents": {"Prompt": "run ums"}}, "run ums"),
    ("brief from a Subagents JSON string literal", B,
     {"Subagents": '"run ums"'}, "run ums"),
    ("brief from a Subagents string that is not JSON", B,
     {"Subagents": "run ums"}, "run ums"),
    ("brief from a Subagents string too deep to parse", B, {"Subagents": deep}, deep),
    ("brief from a list of strings", B, {"subagents": ["a", "b"]}, "a b"),
    ("brief of a non-dict", B, None, ""),
):
    check(label, fn(inp), want)


def run_hook(hook_dir, name, payload):
    proc = subprocess.run(
        [sys.executable, "-I", os.path.join(hook_dir, name)],
        input=json.dumps(payload), capture_output=True, text=True, timeout=30,
        # The hooks' once-only sentinels live in the temp dir; keep them in
        # this run's own directory so a rerun starts fresh.
        env=dict(os.environ, TMPDIR=hook_dir))
    return proc.returncode, proc.stdout, proc.stderr


HOOKS = os.path.join(os.path.dirname(HERE), "hooks")
tmp = tempfile.mkdtemp()
try:
    for name in ("remind-record-standing-guidance.py",
                 "require-ums-before-resolve.py", "remind-ums-after-error.py"):
        shutil.copy(os.path.join(HOOKS, name), tmp)
    transcript = os.path.join(tmp, "t.jsonl")
    with open(transcript, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "user", "message": {"content": [
            {"type": "text", "text": "From now on always link every PR in tables."}]}}) + "\n")
        fh.write(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Agent",
             "input": {"prompt": "Record this rule in ai-config."}}]}}) + "\n")

    rc, out, err = run_hook(tmp, "remind-record-standing-guidance.py",
                            {"prompt": "From now on always link every PR in tables.",
                             "transcript_path": transcript})
    check("broken install: remind-record exits 0", rc, 0)
    check("broken install: remind-record names the missing module",
          "tool_names.py" in err, True)
    check("broken install: remind-record still judges the new message",
          "Standing-guidance reminder" in out, True)

    # With the reader but without this module, the earlier message is read and
    # no call counts as recording, so the `Agent` call above settles nothing.
    partial = os.path.join(tmp, "partial")
    os.makedirs(os.path.join(partial, "scripts", "lib"))
    os.mkdir(os.path.join(partial, "hooks"))
    shutil.copy(os.path.join(HOOKS, "remind-record-standing-guidance.py"), os.path.join(partial, "hooks"))
    shutil.copy(os.path.join(HERE, "lib", "transcript.py"), os.path.join(partial, "scripts", "lib"))
    rc, out, err = run_hook(os.path.join(partial, "hooks"), "remind-record-standing-guidance.py",
                            {"prompt": "thanks, carry on with the next step",
                             "transcript_path": transcript})
    check("no tool_names.py: remind-record still reminds (no call counts as recording)",
          (rc, "Standing-guidance reminder" in out), (0, True))

    # A transcript with no tool call, which a working install denies: only
    # the hook's own guard, not a swallowed exception, keeps it from denying.
    no_tools = os.path.join(tmp, "u.jsonl")
    with open(no_tools, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "user", "message": {"content": [
            {"type": "text", "text": "fix the bug"}]}}) + "\n")
    rc, out, err = run_hook(tmp, "require-ums-before-resolve.py",
                            {"tool_name": "mcp__hearthbot__set_thread_resolved",
                             "tool_input": {"resolved": True, "thread_id": "x"},
                             "transcript_path": no_tools})
    check("broken install: require-ums exits 0 and does not deny",
          (rc, "deny" in out), (0, False))
    check("broken install: require-ums names the missing module",
          "tool_names.py" in err, True)
    said = json.loads(out or "{}")
    check("broken install: the resolve call tells the user and the model",
          ("did not load" in said.get("systemMessage", ""),
           "did not load" in said.get("hookSpecificOutput", {}).get("additionalContext", "")),
          (True, True))

    rc, out, err = run_hook(tmp, "require-ums-before-resolve.py",
                            {"prompt": '<event source="github" kind="pull_request.closed">'
                                       '{"merged": true}</event>'})
    check("broken install: the merge reminder says the resolve check is off",
          "did not load" in out, True)

    # ai-config#3740: the Fable reason check must not switch off with the module.
    shutil.copy(os.path.join(HOOKS, "no-fable-subagent.py"), tmp)
    for name in ("Agent", "spawn_agent"):
        rc, out, err = run_hook(tmp, "no-fable-subagent.py",
                                {"tool_name": name,
                                 "tool_input": {"model": "fable", "prompt": "x"}})
        check(f"broken install: no-fable-subagent still denies an unexplained Fable {name}",
              (rc, '"deny"' in out), (0, True))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ai-config#7004: a GitHub call made through a renamed server counts.
G = tool_names.standard_github_name
for tool, want in (
    ("mcp__github-local__issue_read", "mcp__github__issue_read"),
    ("mcp__plugin_github_github__issue_read", "mcp__github__issue_read"),
    ("mcp__GitHub__issue_read", "mcp__github__issue_read"),
    ("mcp__0f3a__merge_pull_request", "mcp__github__merge_pull_request"),
    # Split at the last `__` (ai-config#7038).
    ("mcp__my__github__merge_pull_request", "mcp__github__merge_pull_request"),
    ("mcp__reports__v2__merge_pull_request", "mcp__github__merge_pull_request"),
    ("mcp__other__github__status", "mcp__github__status"),
    ("mcp__github-local__a__b", "mcp__github__b"),
    ("mcp__github__issue_read", None), ("mcp__slack__post", None),
    ("mcp__github-local", None), ("Bash", None), (None, None),
):
    check(f"standard GitHub name of {tool}", G(tool), want)
renamed_line = '{"type": "tool_use", "name": "mcp__github-local__get_commit"}'
check("a tool_use line gets the standard name",
      list(tool_names.standard_lines([renamed_line, "Bash"])),
      [renamed_line.replace("github-local", "github"), "Bash"])

# A compacted transcript repeats its earlier lines under the same `uuid` (ai-config#4390).
FIRST, SECOND = json.dumps({"uuid": "a", "n": 1}), json.dumps({"uuid": "b", "n": 2})
check("a line whose uuid was already read becomes an empty line, so line numbers hold",
      list(tool_names.standard_lines([FIRST, SECOND, FIRST, SECOND, renamed_line])),
      [FIRST, SECOND, "\n", "\n", renamed_line.replace("github-local", "github")])
# These count, pair or list events, so each of their transcript loops goes through it.
for hook, loops in (
    ("no-push-without-self-review", 2), ("no-unreviewed-pr", 1),
):
    with open(os.path.join(HOOKS, hook + ".py"), encoding="utf-8") as fh:
        check(f"{hook} reads each transcript record once", len(re.findall(r"^ *for line in standard_lines\(", fh.read(), re.M)), loops)
for label, line in (
    ("a line with no uuid", json.dumps({"n": 1})),
    ("a line with an empty uuid", json.dumps({"uuid": ""})),
    ("a line with a uuid that is not text", json.dumps({"uuid": 3})),
    ("a line that only quotes a uuid deeper down", json.dumps({"message": {"uuid": "a"}})),
    ("a line that is not JSON", '{"uuid": "a", '),
    ("a line whose JSON is a list", '["uuid"]'),
):
    check(f"{label} is kept when it repeats", list(tool_names.standard_lines([FIRST, line, line])),
          [FIRST, line, line])
quoted = json.dumps({"text": renamed_line})
for name, inp, want in (
    ("mcp__hearthbot__post_message", {"text": "hi"}, "hi"),
    ("mcp__hearthbot__reply", {"text": "hi"}, "hi"),
    ("mcp__hearthbot__post_message", {}, ""),
    ("mcp__hearthbot__post_message", None, ""),
    ("mcp__hearthbot__message_coordinator", {"text": "hi"}, None),
    ("mcp__hearthbot__no_reply_needed", {}, None),
    ("Bash", {"text": "hi"}, None), (None, {"text": "hi"}, None),
):
    check(f"text posted to the user by {name} {inp}",
          tool_names.posted_text({"type": "tool_use", "name": name, "input": inp}), want)
POST = {"type": "tool_use", "name": "mcp__hearthbot__post_message", "input": {"text": "hi"}}
for label, records, want in (
    ("a nested post", [{"type": "assistant", "message": {"content": [POST]}}], True),
    ("a flat post", [{"role": "assistant", "content": [POST]}], True),
    ("text only", [{"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}}], False),
    ("a user record", [{"type": "user", "message": {"content": [POST]}}], False),
    ("odd records", [None, {"type": "assistant", "message": "x"}, {"type": "assistant", "content": "x"}], False),
):
    check(f"posts_replies: {label}", tool_names.posts_replies(records), want)
check("a text block posts nothing", tool_names.posted_text({"type": "text", "text": "hi"}), None)
check("a name quoted in text is left alone", tool_names.standard_line(quoted), quoted)
antigravity = '{"name": "call_mcp_tool", "args": {"ServerName": "github-local"}}'
for server, want in (("github-local", "github"), ("github.local", "github"), ("My.GitHub 2", "github"),
                     ("slack.local", "slack.local"), ("https://github.com/o/r.git", "https://github.com/o/r.git")):
    for line in (antigravity, antigravity.replace('"github-local"', '"\\"github-local\\""')):
        check(f"Antigravity's server name {server} is standardized in {line}",
              tool_names.standard_line(line.replace("github-local", server)), line.replace("github-local", want))
both = '{"name": "call_mcp_tool", "args": {"ServerName": "slack", "text": "github"}}'
check("github in a later field does not name the server", tool_names.standard_line(both), both)

import pr_create  # noqa: E402

check("a renamed create call opens a PR", pr_create.creates_pr("mcp__github-local__create_pull_request", {}), True)
check("a renamed file write pushes", pr_create.pushes("mcp__github-local__push_files", {}), True)
check("another server's push_files does not push", pr_create.pushes("mcp__other__push_files", {}), False)

# Imported afresh: a reload keeps old names, which would hide a missing fallback.
sys.modules["tool_names"] = None  # what a missing module looks like to `import`
del sys.modules["pr_create"]
broken = importlib.import_module("pr_create")
check("broken install: pr_create still sees the standard create call, and only that",
      [broken.creates_pr(f"mcp__{server}__create_pull_request", {}) for server in ("github", "github-local")],
      [True, False])
sys.modules.update(tool_names=tool_names, pr_create=pr_create)


def load_hook(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(HOOKS, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass looks its module up there
    spec.loader.exec_module(module)
    return module


def use(name, inp, ident="t"):
    return {"type": "assistant", "timestamp": "2026-12-01T00:00:00Z", "message": {
        "role": "assistant", "content": [{"type": "tool_use", "id": ident, "name": name, "input": inp}]}}


def result(text, ident="t"):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": ident, "content": text}]}}


PROMPT = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "go"}]}}
PULL = {"owner": "o", "repo": "r", "pullNumber": 5}
PR_URL = "https://github.com/o/r/pull/5"
SHA = "a" * 40
CLEAN = [use("Bash", {"command": "review"}, "c"), result(f"### Verdict: Ready for merge\nReviewed-Commit: {SHA}", "c")]
MEMORY = [use("Write", {"file_path": "/p/memory/x.md", "content": "x"}, "m"), result("ok", "m")]
PREVIEW = [use("Bash", {"command": "curl x"}, "p"),
           result("https://morrison-lab.github.io/r/pr-preview/pr-5/", "p")]


def names_of(records):
    return [b.get("name") for r in records for b in (r.get("message") or {}).get("content") or []
            if isinstance(b, dict)]


# (hook, what it reads, the GitHub action, its input, its result, records before it)
READERS = [
    ("no-unmeasured-clock-claim", lambda m, p: names_of(r for _, r in m._iter_records(p)),
     "get_commit", {}, "ok", []),
    ("flag-idea-without-issue", lambda m, p: m._last_create_index(p), "create_pull_request", {}, "ok", []),
    ("flag-unread-commit-citation", lambda m, p: m._discharged_since(p, 0), "get_commit", {"sha": SHA}, "ok", []),
    # Its own reader, for when the sibling hook it borrows one from is missing.
    ("flag-unread-commit-citation", lambda m, p: setattr(m, "_iter_records", None) or m._discharged_since(p, 0),
     "get_commit", {"sha": SHA}, "ok", []),
    ("no-final-head-unread-checks", lambda m, p: m.reads_this_turn(p)[0],
     "pull_request_read", dict(PULL, method="get_check_runs"), "ok", []),
    ("no-idle-stop-with-open-pr", lambda m, p: m.scan(p), "create_pull_request", {}, PR_URL, []),
    ("no-macro-claim-without-definition", lambda m, p: m.defined_names(p),
     "get_file_contents", {}, r"\newcommand{\foo}{x} \def\bar{y}", []),
    ("no-memory-only-learning", lambda m, p: m.owed(p), "issue_write", {}, "ok", MEMORY),
    ("no-owner-silence-while-pr-waits", lambda m, p: m.scan(p), "create_pull_request", {}, "ok",
     [use("mcp__hearthbot__react", {})]),  # it reads only a project thread (ai-config#6136)
    ("no-ready-before-preview", lambda m, p: m.turn_state(p), "push_files", {}, "ok", PREVIEW),
    ("no-unchecked-empty-pr-claim", lambda m, p: m.scan(p), "pull_request_read", PULL, "ok", []),
    ("no-unfetched-pr-state-claim", lambda m, p: m.turn_reads(p), "pull_request_read", PULL, "ok", []),
    ("no-unreviewed-pr", lambda m, p: m.scan(p), "create_pull_request", dict(PULL, title="x"), PR_URL, []),
    ("remind-mergeability-on-status", lambda m, p: m.scan(p), "pull_request_read", dict(PULL, method="get"), "ok", []),
    ("remind-ums-after-error", lambda m, p: m.scan(p), "push_files",
     {"files": [{"path": "memories/x.md", "content": "x"}]}, "ok", []),
    ("require-guide-rules", lambda m, p: m.chapters_read(p, ["psc"]), "get_file_contents",
     {"owner": "Morrison-Lab", "repo": "psc", "path": "chapters/coding-style/_naming.qmd"}, "ok", []),
    ("require-psw-rules", lambda m, p: m.chapters_read(p), "get_file_contents",
     {"owner": "Morrison-Lab", "repo": "psw", "path": "chapters/summary.qmd"}, "ok", []),
    ("warn-agent-spawn-without-backlog-check", lambda m, p: m.has_query(p), "search_issues", {}, "ok", []),
    ("warn-human-review-before-clean-verdict", lambda m, p: m.clean_since_last_push(p), "push_files", {}, "ok", CLEAN),
    ("warn-merge-without-fully-clean", lambda m, p: names_of(m.records(p)), "push_files", {}, "ok", []),
    ("warn-pr-create-without-dupe-check", lambda m, p: m.transcript_has_dupe_check(p),
     "list_pull_requests", {}, "ok", []),
    ("warn-pr-create-without-dupe-check", lambda m, p: m.transcript_has_issue_dupe_check(p),
     "search_issues", {"query": "x"}, "ok", []),
    ("warn-stale-issue-edit", lambda m, p: names_of(m.load_entries(p)), "issue_write", {}, "ok", []),
]
with tempfile.TemporaryDirectory() as tmp:
    for hook, read, action, inp, said, before in READERS:
        seen = {}
        for server in ("github", "github-local", "other"):
            module = load_hook(hook)  # afresh, since one hook counts across scans
            path = os.path.join(tmp, "t.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                for record in [PROMPT, *before, use(f"mcp__{server}__{action}", inp), result(said)]:
                    fh.write(json.dumps(record) + "\n")
            seen[server] = repr(read(module, path))
        check(f"{hook}: a renamed {action} reads like the standard one", seen["github-local"], seen["github"])
        check(f"{hook}: the {action} call matters to that reading", seen["other"] != seen["github"], True)
        with open(path, "w", encoding="utf-8") as fh:
            for record in [PROMPT, *before, use(f"mcp__github__{action}", inp), result(said)]:
                fh.write(json.dumps(record) + "\n")
        sys.modules["tool_names"] = None
        try:
            broken_reading = repr(read(load_hook(hook), path))
        finally:
            sys.modules["tool_names"] = tool_names
        check(f"broken install: {hook} still reads a standard {action}", broken_reading, seen["github"])

# Without the module, each of them still runs and says what is missing.
with tempfile.TemporaryDirectory() as tmp:
    hooks, lib = os.path.join(tmp, "hooks"), os.path.join(tmp, "scripts", "lib")
    shutil.copytree(HOOKS, hooks, ignore=shutil.ignore_patterns("test-*", "__pycache__"))
    shutil.copytree(os.path.join(HERE, "lib"), lib, ignore=shutil.ignore_patterns("tool_names.py", "__pycache__"))
    for hook in sorted({row[0] for row in READERS}):
        rc, out, err = run_hook(hooks, hook + ".py", {})
        with open(os.path.join(hooks, hook + ".py"), encoding="utf-8") as fh:
            reporter = hook if "from tool_names import" in fh.read() else "transcript"
        check(f"broken install: {hook} still runs and names the missing module",
              (rc, f"{reporter}.py: cannot load scripts/lib/tool_names.py" in err), (0, True))
    transcript = os.path.join(tmp, "t.jsonl")
    with open(transcript, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(PROMPT) + "\n")
    rc, out, err = run_hook(hooks, "require-psw-rules.py", {
        "tool_name": "Write", "transcript_path": transcript,
        "tool_input": {"file_path": "C:/x/lds/chapters/foo.qmd", "content": "::: {#def-foo}\nA foo.\n:::\n"}})
    check("broken install: require-psw-rules still denies", (rc, '"deny"' in out), (0, True))

# A hook that names a GitHub tool and reads a transcript goes through
# `standard_lines` or `transcript_records`, or is listed here with the reason it need not.
OWN_CALL = "compares the name with the call it runs on, which the forwarder standardizes"
ELSEWHERE = "reads the transcript through a hook that standardizes it"
EXEMPT = {
    "block-merge-without-clean-checker": ELSEWHERE,
    "block-redo-denied-write-via-other-tool": ELSEWHERE,
    "flag-self-authored-verdict-echo": OWN_CALL,
    "flag-unmeasured-timestamp": OWN_CALL,
    "forward-renamed-github-mcp": "standardizes each line of the copy it makes",
    "no-unauthorized-merge": OWN_CALL,
    "no-update-branch-on-clean-pr": OWN_CALL,
    "warn-merge-without-cross-harness-review": ELSEWHERE,
    "warn-title-only-issue-edit": ELSEWHERE,
    "warn-unmeasured-capability-claim": OWN_CALL,
}
# Not seen: a name put together from parts or imported, and a second, raw read in a
# hook that also uses either. The reviewer rule covers those.
GITHUB_NAME = re.compile(r"mcp__[(?:|\w-]*github")


def names_github_tool(tree):
    """True when a string other than a docstring names a GitHub MCP tool."""
    bodies = [n.body for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))]
    docstrings = {id(body[0].value) for body in bodies if body and isinstance(body[0], ast.Expr)}
    return any(isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
               and GITHUB_NAME.search(n.value) for n in ast.walk(tree))


def raw_reader(source):
    """True when a hook's source names a GitHub tool and reads a transcript without a shared reader."""
    tree = ast.parse(source)
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return "transcript" in source and not called & {"standard_lines", "transcript_records"} and names_github_tool(tree)


check("the audit sees a raw reader", raw_reader('T = r"^mcp__(?:github|x)__a"\nopen(transcript)'), True)
check("the audit passes a docstring", raw_reader('"""mcp__github__a"""\nopen(transcript)'), False)
check("the audit sees GitHub named after another server",
      raw_reader('T = r"^mcp__(?:ccd_pr|github)__a"\nopen(transcript)'), True)
check("the audit is not satisfied by a comment",
      raw_reader('T = "mcp__github__a"\nopen(transcript)  # TODO standard_lines(fh)'), True)
check("the audit passes a standard_lines reader",
      raw_reader('T = "mcp__github__a"\nstandard_lines(open(transcript))'), False)
check("the audit passes a transcript_records reader",
      raw_reader('T = "mcp__github__a"\ntranscript_records(transcript)'), False)
raw = set()
for file in sorted(os.listdir(HOOKS)):
    if file.endswith(".py") and not file.startswith("test-"):
        with open(os.path.join(HOOKS, file), encoding="utf-8") as fh:
            if raw_reader(fh.read()):
                raw.add(file[:-3])
check("every hook that looks for GitHub calls in a transcript uses a shared reader "
      "(shared/workflow/hook-first-push.md), and EXEMPT is current", raw, set(EXEMPT))

if failures:
    print(f"\n{len(failures)} failure(s)")
    sys.exit(1)
print("\nall tests passed")

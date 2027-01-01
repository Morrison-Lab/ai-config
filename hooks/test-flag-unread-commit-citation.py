"""Test the flag-unread-commit-citation guard.

The positive case is the 2026-09-09 measurement (ai-config#3471, verbatim in
shape): a case entry citing two commits with a narrative reconstructed from
`git log --oneline` alone, with neither patch actually opened.

The negative cases decide whether the guard survives: a citation discharged
by `git show`/`git diff`/`git cat-file`/`git log -p`/`gh api .../commits/<sha>`
/`gh api .../pulls/N/commits`/`mcp__github__get_commit`, a citation inside a
fenced or indented-log-output block, a `Reviewed-Commit:`/`HEAD=` trailer, a
short hex token with no cue, and a read that happened in a PREVIOUS turn
(which must still fire -- the window is the current turn only).

Run: python3 hooks/test-flag-unread-commit-citation.py hooks/flag-unread-commit-citation.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = sys.argv[1]
# Run from a project thread, the suite must not read that thread's own state.
os.environ.pop("CLAUDE_CODE_PROJECTS_SESSION", None)
os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)

MARKER = "_Posted by Claude Code (AI agent) --- not written by a human._"

# Two real-shaped SHAs from the measurement, cited with the backtick cue
# real case entries use.
CITED_BOTH = (
    "`2d37c48` added `pkg::fn()` support and `08f5a73` narrowed it after a "
    "hand-traced case."
)
FULL = "2d37c48a1b2c3d4e5f6789012345678901234ab"
CITED_ONE = f"Fixed by `{FULL}` per the diff."


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def edit(path, text):
    return {"tool_name": "Edit", "tool_input": {"file_path": path, "new_string": text}}


def mcp_commit(tool, **kw):
    return {"tool_name": tool, "tool_input": kw}


def say(text):
    return {"type": "assistant", "message": {"content": [
        {"type": "text", "text": text}]}}


def tool_use(name, command=None, **extra):
    inp = dict(extra)
    if command is not None:
        inp["command"] = command
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t1", "name": name, "input": inp}]}}


PROMPT = {"type": "user", "message": {"content": "record what these commits did"}}
NEXT_TURN = {"type": "user", "content": "and the memory entry?"}

ONELINE = tool_use("Bash", command="git log --oneline -20")
SHOW_BOTH = [
    tool_use("Bash", command="git show 2d37c48"),
    tool_use("Bash", command="git show 08f5a73"),
]
SHOW_ONE = tool_use("Bash", command="git show 2d37c48")
DIFF_ONE = tool_use("Bash", command="git diff 2d37c48^..2d37c48")
CATFILE_ONE = tool_use("Bash", command="git cat-file -p 2d37c48")
LOG_PATCH_ONE = tool_use("Bash", command="git log -p -1 2d37c48")
LOG_BARE_ONE = tool_use("Bash", command="git log 2d37c48")  # no -p: must not discharge
GH_API_COMMIT_ONE = tool_use(
    "Bash", command="gh api repos/Morrison-Lab/ai-config/commits/2d37c48")
GH_API_PR_COMMITS = tool_use(
    "Bash", command="gh api repos/Morrison-Lab/ai-config/pulls/3471/commits")
MCP_GET_COMMIT = tool_use(
    "mcp__github__get_commit", owner="Morrison-Lab", repo="ai-config", sha="2d37c48")
MCP_LIST_COMMITS = tool_use(
    "mcp__github__list_commits", owner="Morrison-Lab", repo="ai-config", pullNumber=3471)

CASES = [
    # --- the measurement, and its shape --------------------------------------
    ([PROMPT, say("Looking at the log."), ONELINE],
     bash(f'gh issue comment 96 --body "{CITED_BOTH}\n\n{MARKER}"'), True,
     "#3471: both SHAs cited after only `git log --oneline` warns"),
    ([PROMPT, ONELINE],
     edit("memory/rampp-cases.md", CITED_BOTH), True,
     "#3471: the same shape via a memory-file Edit warns"),

    # --- git log --oneline never discharges -----------------------------------
    ([PROMPT, ONELINE],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), True,
     "git log --oneline listing the SHA is not a read"),
    ([PROMPT, LOG_BARE_ONE],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), True,
     "git log <sha> with no -p flag is not a read"),

    # --- real reads discharge --------------------------------------------------
    ([PROMPT] + SHOW_BOTH,
     bash(f'gh issue comment 96 --body "{CITED_BOTH}\n\n{MARKER}"'), False,
     "git show on both cited SHAs discharges"),
    ([PROMPT, SHOW_ONE],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "git show on the one cited SHA discharges (prefix match)"),
    ([PROMPT, DIFF_ONE],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "git diff naming the SHA discharges"),
    ([PROMPT, CATFILE_ONE],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "git cat-file naming the SHA discharges"),
    ([PROMPT, LOG_PATCH_ONE],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "git log -p naming the SHA discharges"),
    ([PROMPT, GH_API_COMMIT_ONE],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "gh api repos/.../commits/<sha> discharges"),
    ([PROMPT, GH_API_PR_COMMITS],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "gh api repos/.../pulls/N/commits broadly discharges"),
    ([PROMPT, MCP_GET_COMMIT],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "mcp__github__get_commit naming the SHA discharges"),
    ([PROMPT, MCP_LIST_COMMITS],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "mcp__github__list_commits broadly discharges"),

    # --- window is the CURRENT turn only ---------------------------------------
    ([PROMPT] + SHOW_BOTH + [NEXT_TURN],
     bash(f'gh issue comment 96 --body "{CITED_BOTH}\n\n{MARKER}"'), True,
     "a read in a PREVIOUS turn does not discharge a citation in this turn"),

    # --- fenced / indented evidence is not a claim ------------------------------
    ([PROMPT, ONELINE],
     edit("memory/rampp-cases.md",
          "```\n2d37c48 added pkg::fn() support\n08f5a73 narrowed it\n```"), False,
     "SHAs inside a fenced code block are quoted evidence, not a claim"),
    ([PROMPT, ONELINE],
     edit("memory/rampp-cases.md",
          "The excerpt:\n\n    2d37c48 added pkg::fn() support\n    08f5a73 narrowed it\n"), False,
     "SHAs inside an indented git-log-shaped block are quoted evidence"),

    # --- reporting rather than asserting -----------------------------------------
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "Reviewed commit: 2d37c48a1b2c3d4e5f6"'), False,
     "a Reviewed-Commit: trailer reports position, not a claim"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "HEAD=2d37c48a1b2c3d4e5f6 after the reset."'), False,
     "a HEAD= assignment reports position, not a claim"),

    # --- short hex token needs a cue ---------------------------------------------
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "the counter hit deadbee times today."'), False,
     "a bare 7-char hex-looking word with no cue is silent"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "commit deadbee fixed the race."'), True,
     "a 7-char token preceded by the word commit has a cue and fires"),

    # --- pure-digit runs are not SHA candidates -----------------------------------
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "processed 1234567 rows in the batch."'), False,
     "a pure-digit 7+ run has no hex letter and is not a SHA candidate"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "reviewed 12345678 lines across the diff."'), False,
     "an 8+ digit pure-numeric run needs no cue but still has no hex letter, "
     "so it is not a SHA candidate either"),

    # --- NotebookEdit is genuinely reachable (2nd-round adversarial review:
    #     a registered-but-dead matcher, since RX_DOC_EXTENSION omitted
    #     .ipynb) ----------------------------------------------------------
    ([PROMPT, ONELINE],
     {"tool_name": "NotebookEdit", "tool_input": {
         "notebook_path": "/repo/memory/case-notebook.ipynb",
         "new_source": CITED_BOTH}}, True,
     "a NotebookEdit to a .ipynb target is in scope (RX_DOC_EXTENSION "
     "includes .ipynb, since that is the only extension NotebookEdit "
     "ever targets)"),

    # --- out of scope -------------------------------------------------------------
    ([PROMPT, ONELINE],
     {"tool_name": "Write", "tool_input": {
         "file_path": "/tmp/scratch/notes.md", "content": CITED_BOTH}}, False,
     "a write under /tmp/ is scratch, not a durable artifact"),
    ([PROMPT, ONELINE],
     {"tool_name": "Bash", "tool_input": {"command": "echo hello"}}, False,
     "a non-posting Bash command is out of scope"),
    ([PROMPT, ONELINE],
     bash("gh api repos/Morrison-Lab/ifp/issues/124/comments "
          """--jq '.[] | .user.login + " " + .updated_at'"""), False,
     "#7651: a gh api GET of an issue's comments posts nothing"),
    ([PROMPT, ONELINE],
     bash("gh api repos/Morrison-Lab/ifp/issues/124/comments "
          "-F body=@not-on-disk.md"), True,
     "#7651: the same route with a body field is still a post"),
    ([PROMPT, ONELINE],
     {"tool_name": "Edit", "tool_input": {
         "file_path": "/repo/.github/workflows/ci.yml",
         "new_string": "uses: actions/checkout@2d37c48a1b2c3d4e5f6789012345678901234ab"}},
     False, "adversarial review: a GitHub Actions SHA pin in a .yml file is "
            "out of scope -- it can never be discharged (the object lives "
            "in another repository) and the doc-extension scope excludes it"),
    ([PROMPT, ONELINE],
     {"tool_name": "Edit", "tool_input": {
         "file_path": "hooks/flag-unread-commit-citation.py",
         "new_string": "# see `2d37c48` and `08f5a73`"}},
     False, "adversarial review: this hook's own .py source is out of scope, "
            "so its docstring's example SHAs never self-trigger it"),

    # --- adversarial review: reporting/position-report prose is not a claim ------
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "clean at head `14817d4b`"'), False,
     "adversarial review: \"clean at head `X`\" reports position, not a claim"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "MERGED (squash, `462de02b`)"'), False,
     "adversarial review: \"MERGED (squash, `X`)\" reports position, not a claim"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "pushed at `ae58121f`"'), False,
     "adversarial review: \"pushed at `X`\" reports position, not a claim"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "Committed `2d37c48a1b2c3d4e5f6`"'), False,
     "adversarial review: \"Committed `X`\" reports position, not a claim"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "`2d37c48` broke the build."'), True,
     "an ordinary assertion (no reporting-context phrase) still fires"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "pushed at `2d37c48` -- it deletes the guard"'),
     True, "adversarial review round 2: a status phrase that OPENS the "
           "sentence and is followed by a real assertion still fires -- "
           "a position report ends at the SHA, this one does not"),
    ([PROMPT, ONELINE],
     bash('gh pr comment 155 --body "the regression was committed `2d37c48` and broke the regex"'),
     True, "adversarial review round 2: \"committed `X` and broke...\" "
           "still fires (text follows the SHA)"),

    # --- adversarial review: git show/diff -s/--stat/--oneline is not a read -----
    ([PROMPT, tool_use("Bash", command="git show -s --format=%s 2d37c48")],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), True,
     "adversarial review: git show -s (no patch) does not discharge"),
    ([PROMPT, tool_use("Bash", command="git show --stat 2d37c48")],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), True,
     "adversarial review: git show --stat (no patch) does not discharge"),
    ([PROMPT, tool_use("Bash", command="git show 2d37c48")],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "plain git show (default includes the patch) still discharges"),
    ([PROMPT, tool_use("Bash", command="git diff --stat 2d37c48^..2d37c48")],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), True,
     "adversarial review: git diff --stat (no patch) does not discharge"),
    ([PROMPT, tool_use("Bash", command="git show --format=fuller 2d37c48")],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "git show --format=fuller still prints the patch and must still "
     "discharge"),
    ([PROMPT, tool_use("Bash", command="git show --format=%h 2d37c48")],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "adversarial review round 3: git show --format=%h ALSO still prints "
     "the patch (real git prints the patch for every --format= value; only "
     "-s/--no-patch suppresses it) -- a one-line-shaped format value is not "
     "a no-patch signal, unlike round 2's premise"),
    ([PROMPT, tool_use("Bash", command="git show -p --stat 2d37c48")],
     bash(f'gh pr comment 155 --body "{CITED_ONE}"'), False,
     "adversarial review round 2: an explicit -p wins over a co-occurring "
     "--stat (real git still prints the patch)"),

    # --- adversarial review: a single hand-written indented claim still fires ----
    ([PROMPT, ONELINE],
     edit("memory/rampp-cases.md",
          "Investigating:\n\n    2d37c48a is where it broke, per my reading.\n"),
     True, "adversarial review round 2: a lone indented hand-written claim "
           "STARTING with a bare hex run (the exact fixture that failed to "
           "distinguish pre-fix from post-fix behaviour in round 1) is not "
           "silenced -- caught because the line ends in sentence-final "
           "punctuation, not the --oneline shape"),
    ([PROMPT, ONELINE],
     edit("memory/rampp-cases.md",
          "    2d37c48a is where pkg::fn() support went in.\n"
          "    08f5a73b is where it was narrowed.\n"), True,
     "adversarial review round 2: an indented HAND-WRITTEN two-line claim "
     "(each line ends in a period, unlike --oneline output) is not "
     "silenced merely for having two bare-hex-prefixed lines -- this is "
     "the ai-config#3471 measurement's own shape, written as a list"),

    # --- adversarial review: an unreadable comment body still warns --------------
    ([PROMPT, ONELINE],
     bash("gh pr comment 155 --body-file -"), True,
     "adversarial review: --body-file - (stdin, unreadable) warns when "
     "nothing read a commit in this turn"),
    ([PROMPT, tool_use("Bash", command="git show 2d37c48")],
     bash("gh pr comment 155 --body-file -"), False,
     "an unreadable body is silent once SOME commit-reading command ran "
     "in this turn"),

    # --- the imported MCP_POST_TOOLS set is the WIDE one, not the local
    #     fallback tuple (adversarial review: a silent narrowing here would
    #     drop coverage with no test noticing) --------------------------------
    ([PROMPT, ONELINE],
     mcp_commit("mcp__github__pull_request_review_write", owner="Morrison-Lab",
                repo="ai-config", pullNumber=3471, method="create",
                body=CITED_ONE), True,
     "mcp__github__pull_request_review_write is covered via the imported "
     "(wide) MCP_POST_TOOLS, not the narrower local fallback tuple"),

    # --- Antigravity transcript shapes (#4797) -------------------------------
    ([{"type": "USER_INPUT", "content": "record commits", "step_index": 1},
      {"type": "PLANNER_RESPONSE", "content": "", "step_index": 2,
       "tool_calls": [{"id": "tc1", "name": "run_command",
                       "args": {"CommandLine": "git log --oneline -20"}}]}],
     {"tool_name": "run_command",
      "tool_input": {"CommandLine": f'gh issue comment 96 --body "{CITED_BOTH}\n\n{MARKER}"'}},
     True,
     "#4797: Antigravity run_command git log --oneline does not discharge commit citation"),
    ([{"type": "USER_INPUT", "content": "record commits", "step_index": 1},
      {"type": "PLANNER_RESPONSE", "content": "", "step_index": 2,
       "tool_calls": [
           {"id": "tc1", "name": "run_command", "args": {"CommandLine": "git show 2d37c48"}},
           {"id": "tc2", "name": "run_command", "args": {"CommandLine": "git show 08f5a73"}},
       ]}],
     {"tool_name": "run_command",
      "tool_input": {"CommandLine": f'gh issue comment 96 --body "{CITED_BOTH}\n\n{MARKER}"'}},
     False,
     "#4797: Antigravity PLANNER_RESPONSE run_command git show on both SHAs discharges"),
    ([{"type": "USER_INPUT", "content": "record commits", "step_index": 1},
      {"type": "PLANNER_RESPONSE", "content": "", "step_index": 2,
       "tool_calls": [
           {"id": "tc1", "name": "run_command", "args": {"CommandLine": "git show 2d37c48"}},
           {"id": "tc2", "name": "run_command", "args": {"CommandLine": "git show 08f5a73"}},
       ]},
      {"type": "USER_INPUT", "content": "next turn", "step_index": 3}],
     {"tool_name": "edit_file",
      "tool_input": {"Path": "memory/rampp-cases.md", "Replacement": CITED_BOTH}},
     True,
     "#4797: Antigravity USER_INPUT advances turn_start so prior-turn git show does not discharge"),
    # --- ai-config#7993 ---------------------------------------------------------
    ([PROMPT], bash(f'gh pr comment 9 --body "Annotation dispositions for head {FULL}:"'), False,
     "the annotation note names its head and claims nothing about it"),
    ([PROMPT], bash(f'gh pr comment 9 --body "Annotation dispositions for head {FULL}: it deletes the guard."'),
     True, "a claim on the same line as the note's head is still judged"),
    *(([PROMPT, tool_use("Bash", command=f"git -C /tmp/x {verb} {FULL}")],
       bash(f'gh pr comment 9 --body "{CITED_ONE}"'), want, f"git -C <dir> {verb}")
      for verb, want in (("show", False), ("diff", False), ("cat-file -p", False),
                         ("log -p -1", False), ("log --oneline", True))),
    *(([PROMPT, tool_use("Bash", command=f"git -C {folder} show {FULL}")],
       bash(f'gh pr comment 9 --body "{CITED_ONE}"'), False, f"git -C {folder} show")
      for folder in ('"/a b/r"', "'/a b'", '"$HOME"/r', '~/"My Repos"/x', r"/a\ b")),
]


def write_transcript(events):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        for e in events:
            fh.write(json.dumps(e) + "\n")
    return path


def run(events, payload, extra_args=()):
    tpath = write_transcript(events) if events else ""
    tmpdir = tempfile.mkdtemp()
    try:
        full = dict(payload, transcript_path=tpath, cwd=os.getcwd())
        env = dict(os.environ, TMPDIR=tmpdir)
        env.pop("ANTIGRAVITY_AGENT", None)
        r = subprocess.run(
            [sys.executable, HOOK, *extra_args], input=json.dumps(full),
            capture_output=True, text=True, env=env)
        assert r.returncode == 0, f"hook exited {r.returncode}: {r.stderr}"
        assert "permissionDecision" not in r.stdout, "guard must never block"
        if not r.stdout.strip():
            return {}
        return json.loads(r.stdout)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
        if tpath:
            os.unlink(tpath)


def fired(out):
    if not out:
        return False
    hso = out.get("hookSpecificOutput") or {}
    return bool(hso.get("additionalContext")) or bool(out.get("systemMessage"))


def check_dry_run():
    out = run([PROMPT, ONELINE],
              bash(f'gh issue comment 96 --body "{CITED_BOTH}"'), ("--dry-run",))
    again = run([PROMPT, ONELINE],
               bash(f'gh issue comment 96 --body "{CITED_BOTH}"'), ("--dry-run",))
    ok = fired(out) and fired(again)
    quiet = run([PROMPT], bash("git status"), ("--dry-run",))
    ok = ok and quiet == {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}
    print(f"{'ok  ' if ok else 'FAIL'}  --dry-run warns without a sentinel, and "
          f"reports an empty PreToolUse payload when silent")
    return 0 if ok else 1


def check_sentinel():
    tpath = write_transcript([PROMPT, ONELINE])
    tmpdir = tempfile.mkdtemp()
    try:
        full = dict(bash(f'gh issue comment 96 --body "{CITED_BOTH}"'),
                    transcript_path=tpath, cwd=os.getcwd())
        env = dict(os.environ, TMPDIR=tmpdir)
        env.pop("ANTIGRAVITY_AGENT", None)
        first = subprocess.run([sys.executable, HOOK], input=json.dumps(full),
                               capture_output=True, text=True, env=env).stdout
        second = subprocess.run([sys.executable, HOOK], input=json.dumps(full),
                                capture_output=True, text=True, env=env).stdout
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
        os.unlink(tpath)
    ok = "systemMessage" in first and not second.strip()
    print(f"{'ok  ' if ok else 'FAIL'}  warns once per distinct (transcript, body, sha)")
    return 0 if ok else 1


def check_unreadable_sentinel_distinguishes_calls():
    """Round 2: two DIFFERENT unreadable posts in one transcript both warn
    (keying on the tool payload, not the unreadable "" body -- the prior
    keying collapsed every unreadable post in a transcript onto one
    sentinel, silencing all but the first)."""
    tpath = write_transcript([PROMPT, ONELINE])
    tmpdir = tempfile.mkdtemp()
    try:
        env = dict(os.environ, TMPDIR=tmpdir)
        env.pop("ANTIGRAVITY_AGENT", None)
        first = dict(bash("gh pr comment 155 --body-file -"),
                     transcript_path=tpath, cwd=os.getcwd())
        second = dict(bash("gh issue comment 96 --body-file -"),
                      transcript_path=tpath, cwd=os.getcwd())
        out1 = subprocess.run([sys.executable, HOOK], input=json.dumps(first),
                              capture_output=True, text=True, env=env).stdout
        out2 = subprocess.run([sys.executable, HOOK], input=json.dumps(second),
                              capture_output=True, text=True, env=env).stdout
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
        os.unlink(tpath)
    ok = "systemMessage" in out1 and "systemMessage" in out2
    print(f"{'ok  ' if ok else 'FAIL'}  two DIFFERENT unreadable posts in one "
          f"transcript both warn (round 2)")
    return 0 if ok else 1


def check_project_thread():
    """A project thread has no transcript: reads come from its call record."""
    results = []
    for events, agent, want in (([PROMPT, ONELINE], {}, True), ([PROMPT, *SHOW_BOTH], {}, False),
                                (None, {}, False), ([PROMPT, ONELINE], {"agent_id": "a1"}, False)):
        with tempfile.TemporaryDirectory() as folder:
            if events:
                os.rename(write_transcript(events), os.path.join(folder, "s1.jsonl"))
            env = dict(os.environ, TMPDIR=folder, AI_CONFIG_LEDGER_DIR=folder,
                       CLAUDE_CODE_PROJECTS_SESSION="1")
            env.pop("ANTIGRAVITY_AGENT", None)
            payload = dict(bash(f'gh issue comment 96 --body "{CITED_BOTH}"'), session_id="s1",
                           **agent, transcript_path=os.path.join(folder, "none.jsonl"), cwd=os.getcwd())
            out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                                 capture_output=True, encoding="utf-8", env=env)
            results.append(("systemMessage" in out.stdout) == want and not out.stderr)
    ok = all(results)
    print(f"{'ok  ' if ok else 'FAIL'}  a project thread is judged by its call record, "
          f"and not at all without one or in a subagent {results}")
    return 0 if ok else 1


def check_malformed_stdin():
    r = subprocess.run([sys.executable, HOOK], input="not json",
                       capture_output=True, text=True)
    ok = r.returncode == 0 and not r.stdout.strip()
    print(f"{'ok  ' if ok else 'FAIL'}  malformed stdin fails open and silent")
    return 0 if ok else 1


def check_output_shape():
    out = run([PROMPT, ONELINE], bash(f'gh issue comment 96 --body "{CITED_BOTH}"'))
    hso = out.get("hookSpecificOutput") or {}
    ok = (hso.get("hookEventName") == "PreToolUse"
          and "permissionDecision" not in out
          and "2d37c48" in (hso.get("additionalContext") or "")
          and "systemMessage" in out)
    print(f"{'ok  ' if ok else 'FAIL'}  fire shape: PreToolUse additionalContext "
          f"names the SHA, no permissionDecision, systemMessage present")
    return 0 if ok else 1


def main():
    failures = 0
    failures += check_output_shape()
    failures += check_dry_run()
    failures += check_sentinel()
    failures += check_unreadable_sentinel_distinguishes_calls()
    failures += check_project_thread()
    failures += check_malformed_stdin()
    case_failures = 0
    for events, payload, want, label in CASES:
        got = fired(run(events, payload))
        ok = got == want
        if not ok:
            case_failures += 1
        print(f"{'ok  ' if ok else 'FAIL'}  fire={got!s:5} want={want!s:5}  {label}")
    failures += case_failures
    print(f"\n{len(CASES) - case_failures}/{len(CASES)} cases passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for hooks/warn-partial-validation-before-push.py.

Every case drives the hook the way the harness does -- a JSON payload on
stdin, a real transcript file on disk -- rather than calling `scan` directly,
so the payload shape is part of what is pinned. `memories/claude-code-hooks.md`
records a probe that read only stdout and so could not tell an allow from a
crash; the runner here reads the EXIT STATUS first and fails loudly on a
non-zero one before interpreting anything.

The `cwd` handed to the hook is a throwaway repository holding a
`scripts/run-local-validation.py`, never this checkout: a clean validation run
leaves a stamp here, which would silence every case (ai-config#3698).
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import sh_path  # noqa: E402

isolate_test_process()

HOOKS_DIR = os.path.dirname(os.path.realpath(__file__))
HOOK = os.path.join(HOOKS_DIR, "warn-partial-validation-before-push.py")
sys.path.insert(0, os.path.join(os.path.dirname(HOOKS_DIR), "scripts", "lib"))
import validation_stamp  # noqa: E402


def git(root, *args):
    subprocess.run(["git", "-C", root, "-c", "user.name=t",
                    "-c", "user.email=t@example.com", *args],
                   check=True, capture_output=True)


def make_repo(root=None, runner=True):
    """A repository with one commit, and the runner's file when `runner`."""
    root = sh_path(root or tempfile.mkdtemp())
    os.makedirs(os.path.join(root, "scripts", "deep"), exist_ok=True)
    name = "run-local-validation.py" if runner else "other.py"
    with open(os.path.join(root, "scripts", name), "w", encoding="utf-8") as fh:
        fh.write("pass\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "one")
    return root


REPO = make_repo()

PASSED = []
FAILED = []


def transcript(commands, sidechain=False, antigravity=False):
    """Write a transcript whose records carry `commands`."""
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        for cmd in commands:
            if antigravity:
                rec = {
                    "type": "GENERIC",
                    "source": "MODEL",
                    "tool_calls": [
                        {"name": "run_command",
                         "function": {"arguments": json.dumps({"command": cmd})}},
                    ],
                }
            else:
                rec = {
                    "type": "assistant",
                    "isSidechain": sidechain,
                    "message": {"content": [
                        {"type": "tool_use", "name": "Bash",
                         "input": {"command": cmd}},
                    ]},
                }
            fh.write(json.dumps(rec) + "\n")
    return path


def run(command, commands, sidechain=False, antigravity=False,
        transcript_path=None, cwd=REPO, env=None, tool_name="Bash",
        agent_id=None):
    """Return (partial_note_fired, payload_or_none); the no-run note does
    not set the flag (use nudged()). Raises on a crashed hook."""
    path = transcript_path
    made = None
    if path is None:
        made = path = transcript(commands, sidechain=sidechain,
                                 antigravity=antigravity)
    try:
        payload = {
            "tool_name": tool_name,
            "tool_input": {"command": command},
            "transcript_path": path,
            "cwd": cwd,
        }
        if agent_id:
            payload["agent_id"] = agent_id
        child_env = dict(os.environ)
        child_env.pop("ANTIGRAVITY_AGENT", None)
        child_env.update(env or {})
        proc = subprocess.run(
            [sys.executable, HOOK], input=json.dumps(payload),
            capture_output=True, text=True, env=child_env,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "FATAL: hook exited %s on %r\nstderr: %s"
                % (proc.returncode, command, proc.stderr))
        out = proc.stdout.strip()
        if not out:
            return False, None
        parsed = json.loads(out)
        return _context(parsed).startswith(PARTIAL_LEAD), parsed
    finally:
        if made:
            os.unlink(made)


# `run()[0]` is True only for the partial note, so a positive case proves a
# checker was COUNTED; "not counted" is `nudged()` (#3533), "nothing" `silent()`.
PARTIAL_LEAD = "This session ran "
NO_RUN_LEAD = "No clean run of "


def _context(out):
    return ((out or {}).get("hookSpecificOutput") or {}).get(
        "additionalContext", "")


def nudged(*args, **kwargs):
    """True when the hook's context is the no-run note."""
    _, out = run(*args, **kwargs)
    return _context(out).startswith(NO_RUN_LEAD)


def silent(*args, **kwargs):
    """True when the hook printed nothing at all."""
    _, out = run(*args, **kwargs)
    return out is None


def check(label, cond):
    (PASSED if cond else FAILED).append(label)
    print(("PASS: " if cond else "FAIL: ") + label)


CHECKER = "python3 scripts/check-ascii-punctuation.py"
CHECKER2 = "python3 scripts/check-links.py"
DERIVED = "python3 scripts/run-local-validation.py --base origin/main"
PUSH = "git push origin my-branch"


def main():
    # --- the case the hook exists for ------------------------------------
    fired, out = run(PUSH, [CHECKER, CHECKER2])
    check("warns on a push after hand-run checkers only", fired)
    ctx = ((out or {}).get("hookSpecificOutput") or {}).get("additionalContext", "")
    check("...and the warning is surfaced as additionalContext",
          isinstance(ctx, str) and bool(ctx.strip()))
    check("...and as a systemMessage the operator sees",
          bool(((out or {}).get("systemMessage") or "").strip()))
    check("...and names run-local-validation.py in the context",
          "run-local-validation.py" in ctx)
    check("...and names a checker it actually saw",
          "check-ascii-punctuation.py" in ctx)
    check("...and declares the right event",
          ((out or {}).get("hookSpecificOutput") or {}).get("hookEventName")
          == "PreToolUse")

    # --- COMMAND POSITION, not substring ---------------------------------
    # Both directions were wrong in the first cut: a command that merely NAMED
    # the derivation silenced the guard, and one that merely named a checker
    # counted as having run it.
    check("a grep NAMING the derivation does not count as having run it",
          run('grep -r "run-local-validation.py" memories/ && ' + PUSH, [CHECKER])[0])
    # `cat hooks/warn-partial-validation-before-push.py` was the first spelling
    # here and was VACUOUS: that command's text never contains the derivation's
    # own name, so it passed with the substring bug present. Paging the
    # derivation's source does contain it, and fails under that mutation.
    check("...nor does paging the derivation's own source",
          run("sed -n '1,50p' scripts/run-local-validation.py && " + PUSH, [CHECKER])[0])
    check("a grep NAMING a checker does not count as having run it",
          nudged(PUSH,
                  ['grep -rn "scripts/check-ascii-punctuation.py" README.md']))
    check("a direct (non-interpreter) checker invocation still counts",
          run(PUSH, ["./scripts/check-links.py"])[0])
    check("an interpreter flag before the script does not hide it",
          run(PUSH, ["python3 -u scripts/check-links.py"])[0])

    # --- the ways it must stay silent ------------------------------------
    check("warns with the no-run note when nothing ran at all (#3533)",
          nudged(PUSH, ["git status", "ls"]))
    _, out = run(PUSH, [])
    check("...and it names the --changed run as the command to use",
          "run-local-validation.py --changed" in _context(out))
    check("...and tells the operator too",
          "--changed" in ((out or {}).get("systemMessage") or ""))
    check("the partial note names the --changed run as well",
          "run-local-validation.py --changed"
          in _context(run(PUSH, [CHECKER])[1]))
    sweep = "python3 scripts/run-local-validation.py --changed"
    check("silent when a sweep runs before the push in its own command",
          silent(sweep + " && " + PUSH, [CHECKER, sweep + " && " + PUSH]))
    check("...but not when it runs after the push",
          nudged(PUSH + " && " + sweep, [PUSH + " && " + sweep]))
    heredoc = "git commit -F - <<'EOF'\n    " + sweep + "\nEOF\n" + PUSH
    check("...nor when it is quoted in a heredoc body", nudged(heredoc, [heredoc]))
    check("silent on a command that is not a push",
          silent("git status", [CHECKER]))
    check("silent on a commit, which is not a push",
          silent("git commit -m x", [CHECKER]))
    check("silent on a word merely containing push",
          silent("git log --grep=push", [CHECKER]))
    check("silent on prose about pushing inside a commit message",
          silent('git commit -m "please push later"', [CHECKER]))
    check("silent in a repo with no run-local-validation.py to point at",
          silent(PUSH, [CHECKER], cwd=tempfile.gettempdir()))
    check("...and the no-run note stays silent there too",
          silent(PUSH, [], cwd=tempfile.gettempdir()))

    # --- wrappers hiding the real program --------------------------------
    # Each of these is a GENUINE run of a checker. Missing one makes the hook
    # nag a session that did the work, which erodes trust faster than a miss.
    for spelling, label in (
        ("uv run scripts/check-links.py", "uv run"),
        ("poetry run scripts/check-links.py", "poetry run"),
        ('bash -c "python3 scripts/check-links.py"', "bash -c"),
        ("env python3 scripts/check-links.py", "env"),
        ("python3 -u scripts/check-links.py", "an interpreter flag"),
        ("./scripts/check-links.py", "a direct exec"),
        ("make check && python3 scripts/check-links.py", "a chained command"),
    ):
        check("a checker run via " + label + " counts as run",
              run(PUSH, [spelling])[0] is True)

    # Inside `-c`, a RUN and a READ can sit in one token. Without expansion
    # the whole string is opaque and its basename is whatever came last, so
    # the `cat` below was counted as a run of check-y.
    fired, out = run(PUSH, [
        'bash -c "python3 scripts/check-x.py && cat scripts/check-y.py"'])
    ctx = ((out or {}).get("hookSpecificOutput") or {}).get("additionalContext", "")
    check("inside -c, the run counts", fired and "check-x.py" in ctx)
    check("...and the read beside it does not", fired and "check-y.py" not in ctx)

    for spelling, label in (
        ("uv run scripts/run-local-validation.py", "uv run"),
        ("python3 /repo/scripts/run-local-validation.py", "an absolute path"),
    ):
        check("a sweep via " + label + " before the push silences the hook",
              silent(spelling + " && " + PUSH, [CHECKER]))
    for option in ("--list", "--only links", "--skip=tests", "--help"):
        check(f"a sweep with {option} before the push covers nothing",
              run(f"python3 scripts/run-local-validation.py {option} && " + PUSH, [CHECKER])[0])
    check("a --changed sweep before the push covers it",
          silent("python3 scripts/run-local-validation.py --changed && " + PUSH, [CHECKER]))
    check("...but one inside bash -c is not seen (accepted cost)",
          run('bash -c "python3 scripts/run-local-validation.py" && ' + PUSH, [CHECKER])[0])
    check("a push wrapped in bash -c is still seen as a push",
          run('bash -c "git push origin main"', [CHECKER])[0])

    # --- readers do not count, whatever they are reading -----------------
    for reader, label in (
        ('grep -rn "scripts/check-links.py" README.md', "grep"),
        ("cat scripts/check-links.py", "cat"),
        ("sed -n '1,50p' scripts/check-links.py", "sed"),
        ("git log --oneline scripts/check-links.py", "git log"),
        # A blacklist of readers never listed these, so each SILENCED the
        # guard. A whitelist of runners rejects them without knowing them.
        ("flake8 scripts/check-links.py", "an unlisted linter"),
        ("pylint --rcfile=x.cfg scripts/check-links.py", "pylint"),
        ("some-linter --file=scripts/check-links.py", "a --file= argument"),
    ):
        check("a checker merely READ by " + label + " does not count",
              nudged(PUSH, [reader]))

    # THE severe case: a runner NAMED as an argument to a reader. A Python
    # file's own text contains "python3" constantly, so this is ordinary.
    check("grep python3 <derivation> does not silence the hook",
          run("grep python3 scripts/run-local-validation.py && " + PUSH, [CHECKER])[0])
    check("...and does not credit a checker either",
          nudged(PUSH, ["grep python3 scripts/check-links.py"]))

    # An interpreter running CODE or a MODULE is not running this file.
    for spelling, label in (
        ("python3 -c scripts/run-local-validation.py", "-c with a bare path"),
        ('python3 -c "print(1)" scripts/run-local-validation.py', "-c passthrough"),
        ("python3 -m pytest scripts/run-local-validation.py", "-m"),
        # CPython accepts the flag ATTACHED to its argument (`python3 -mpip`),
        # and exact-token matching missed that spelling entirely.
        ("python3 -munittest scripts/run-local-validation.py", "an attached -m"),
        ("python3 -cpass scripts/run-local-validation.py", "an attached -c"),
        # The interpreter prints and exits; the file argument is never reached.
        ("python3 --version scripts/run-local-validation.py", "--version"),
        ("python3 -V scripts/run-local-validation.py", "-V"),
        ("python3 --help scripts/run-local-validation.py", "--help"),
        ("python3 --python=scripts/run-local-validation.py other.py",
         "a --flag= value"),
    ):
        check("the sweep named via " + label + " does not silence the hook",
              run(spelling + " ; " + PUSH, [CHECKER])[0])

    # The severe direction: a redirect that OVERWRITES the derivation must
    # never read as having run it.
    check("a redirect onto the derivation does not silence the hook",
          run("echo oops > scripts/run-local-validation.py && " + PUSH, [CHECKER])[0])
    check("...nor does a linter pointed at it",
          run("flake8 scripts/run-local-validation.py && " + PUSH, [CHECKER])[0])

    # --- the cwd gate walks up to the repo root ---------------------------
    check("fires from a SUBDIRECTORY of the protected repo",
          run(PUSH, [CHECKER], cwd=os.path.join(REPO, "scripts"))[0])
    check("...and from a deeper one",
          run(PUSH, [CHECKER], cwd=os.path.join(REPO, "scripts", "deep"))[0])

    # A nested clone must not inherit its parent's answer.
    nest = make_repo()
    inner = make_repo(os.path.join(nest, "vendor", "other"), runner=False)
    check("fires in the outer repo that has the script",
          run(PUSH, [CHECKER], cwd=nest)[0])
    check("...and NOT in a nested repo that does not",
          silent(PUSH, [CHECKER], cwd=inner))

    bare = os.path.join(nest, "mirror.git")
    subprocess.run(["git", "init", "-q", "-b", "main", "--bare", bare], check=True)
    check("...nor in a nested BARE repo",
          silent(PUSH, [CHECKER], cwd=os.path.join(bare, "refs")))

    # --- the tool_name gate ------------------------------------------------
    for name in ("Bash", "bash", "run_command", "execute_command", "terminal",
                 "shell", "PowerShell", ""):
        check("accepts tool_name " + (name or "(empty)"),
              run(PUSH, [CHECKER], tool_name=name)[0])
    check("ignores a tool that carries no shell command",
          silent(PUSH, [CHECKER], tool_name="Read"))

    # --- push spellings that must still fire -----------------------------
    for spelling in (
        "git push",
        "git push -u origin feature",
        "git push --force-with-lease --force-if-includes origin f",
        "git -C " + REPO + " push origin main",
        "git -C scripts push origin main",
        "git --git-dir /repo/dotgit push origin main",
        "git -c user.name=x push",
        "git --no-pager push",
        "cd scripts && git push origin main",
        "GIT_DIR=/x git push origin main",
    ):
        fired, _ = run(spelling, [CHECKER])
        check("fires on: " + spelling, fired)

    # --- scope ------------------------------------------------------------
    check("a subagent's checkers do not count as this session's habit",
          nudged(PUSH, [CHECKER], sidechain=True))
    check("a push inside a subagent gets the no-run note",
          nudged(PUSH, ["ls"], agent_id="abc123"))
    check("...and not the parent's checkers",
          nudged(PUSH, [CHECKER], agent_id="abc123"))
    check("an Antigravity-shaped transcript is read, not silently skipped",
          run(PUSH, [CHECKER], antigravity=True)[0])
    fired, out = run(PUSH, [CHECKER], env={"ANTIGRAVITY_AGENT": "1"})
    check("under ANTIGRAVITY_AGENT the context is still emitted",
          fired and bool(((out or {}).get("hookSpecificOutput") or {})
                         .get("additionalContext", "").strip()))
    check("...and systemMessage is omitted, which that harness requires",
          fired and "systemMessage" not in (out or {}))
    _, out = run(PUSH, ["ls"], env={"ANTIGRAVITY_AGENT": "1"})
    check("...and the no-run note keeps its context and drops systemMessage",
          _context(out).startswith(NO_RUN_LEAD)
          and "systemMessage" not in (out or {}))

    # --- the stamp decides, for the worktree pushed from (#3698) ----------
    stamped = make_repo()
    linked = sh_path(tempfile.mkdtemp())
    git(stamped, "worktree", "add", "-q", "--detach", linked)
    with open(os.path.join(linked, "new.txt"), "w", encoding="utf-8") as fh:
        fh.write("x\n")
    git(linked, "add", "-A")
    git(linked, "commit", "-qm", "two")
    check("a run named in the transcript without a stamp does not silence it",
          run(PUSH, [CHECKER, DERIVED], cwd=stamped)[0])
    for args in ("--only x", "--list"):
        check("...nor does a run with " + args + " (#5428)",
              nudged(PUSH, ["python3 scripts/run-local-validation.py " + args],
                     cwd=stamped))
    validation_stamp.write(stamped, validation_stamp.tree(stamped))
    check("silent once a clean run covers HEAD",
          silent(PUSH, [CHECKER], cwd=stamped))
    check("...inside a subagent too",
          silent(PUSH, [CHECKER], cwd=stamped, agent_id="abc123"))
    check("...and with no transcript",
          silent(PUSH, [], cwd=stamped, transcript_path="/nonexistent/path.jsonl"))
    check("that run does not cover a push from ANOTHER worktree",
          run(PUSH, [CHECKER, DERIVED], cwd=linked)[0])
    check("...reached with -C",
          run("git -C " + linked + " push origin b", [CHECKER], cwd=stamped)[0])
    check("...or with cd",
          run("cd " + linked + " && " + PUSH, [CHECKER], cwd=stamped)[0])
    check("a push into the covered worktree is silent from the other one",
          silent("git -C " + stamped + " push origin b", [CHECKER], cwd=linked))
    git(stamped, "commit", "-qm", "reworded", "--allow-empty")
    check("a new commit with the same content keeps the coverage",
          silent(PUSH, [CHECKER], cwd=stamped))
    with open(os.path.join(stamped, "new.txt"), "w", encoding="utf-8") as fh:
        fh.write("y\n")
    git(stamped, "add", "-A")
    git(stamped, "commit", "-qm", "three")
    check("a commit made after the run is not covered",
          run(PUSH, [CHECKER, DERIVED], cwd=stamped)[0])

    # --- degraded inputs fail open and silent -----------------------------
    check("the no-run note when the transcript path does not exist",
          nudged(PUSH, [], transcript_path="/nonexistent/path.jsonl"))
    check("silent when the push's directory does not exist",
          silent("git -C /nonexistent/dir push", [CHECKER]))

    proc = subprocess.run([sys.executable, HOOK], input="not json",
                          capture_output=True, text=True)
    check("malformed stdin exits 0 with no output",
          proc.returncode == 0 and not proc.stdout.strip())

    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        fh.write("{not json\n")
        fh.write(json.dumps({
            "type": "assistant",
            "message": {"content": [
                {"type": "tool_use", "name": "Bash",
                 "input": {"command": CHECKER}}]},
        }) + "\n")
    try:
        fired, _ = run(PUSH, [], transcript_path=path)
        check("an unparseable transcript line is skipped, not fatal", fired)
    finally:
        os.unlink(path)

    # --- negative control -------------------------------------------------
    # A suite that only ever saw one answer would agree with a hook that
    # always fired, or never did.
    check("negative control: both outcomes were exercised",
          any(lbl.startswith(("warns on", "fires on")) for lbl in PASSED)
          and any(lbl.startswith("silent") for lbl in PASSED))

    print("\n%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

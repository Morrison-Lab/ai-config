#!/usr/bin/env python3
"""Tests for warn-claim-without-comments-read.py.

The core case is the one that motivated this hook: `gh issue view N` with NO
`--comments`/`--json comments` must NOT discharge the reminder. Reading the
body alone is exactly the failure Lacaedemon/sparta#1544 measured.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = os.path.join(HERE, "warn-claim-without-comments-read.py")

spec = importlib.util.spec_from_file_location("hook", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

failures = []


def check(label, got, want):
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def write_transcript(commands, tool_name="Bash"):
    """Build a transcript file whose tool_use blocks carry `commands`.

    A command of None writes a bare tool_use with no input, which is how an
    MCP call with no command text appears -- combine with `mcp_input` when
    the block needs a real payload dict.
    """
    fh = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False,
                                     encoding="utf-8")
    for cmd in commands:
        block = {"type": "tool_use", "name": tool_name, "input": {}}
        if isinstance(cmd, tuple):
            block["input"] = cmd[1]
        elif cmd is not None:
            block["input"] = {"command": cmd}
        fh.write(json.dumps({"message": {"content": [block]}}) + "\n")
    fh.close()
    return fh.name


def write_mcp_transcript(entries):
    """entries: list of (tool_name, input_dict)."""
    fh = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False,
                                     encoding="utf-8")
    for name, inp in entries:
        block = {"type": "tool_use", "name": name, "input": inp}
        fh.write(json.dumps({"message": {"content": [block]}}) + "\n")
    fh.close()
    return fh.name


def run_hook(command, transcript_path="", cwd=None):
    """Run the hook end-to-end; return its stdout."""
    payload = json.dumps({
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "transcript_path": transcript_path,
        "cwd": cwd or HERE,
    })
    proc = subprocess.run([sys.executable, HOOK], input=payload,
                          capture_output=True, text=True, timeout=10)
    return proc.stdout.strip()


CLAIM_BODY = ("Claude Code CLI (local session) is working on this --- "
              "please hold off until I'm done.")
NON_CLAIM_BODY = "Thanks for the report, this looks like a duplicate of #12."

# --------------------------------------------------------------- find_claim_targets

check("gh issue comment matches, captures number",
      [t[:2] for t in hook.find_claim_targets(
          f'gh issue comment 1544 --body "{CLAIM_BODY}"')],
      [("1544", "gh")])
check("glab issue note matches, captures number",
      [t[:2] for t in hook.find_claim_targets(
          f'glab issue note 1544 --message "{CLAIM_BODY}"')],
      [("1544", "glab")])
check("gh pr comment does not match (out of scope)",
      list(hook.find_claim_targets('gh pr comment 5 --body "hi"')), [])
check("prose mentioning the command mid-sentence does not match",
      list(hook.find_claim_targets("echo 'run gh issue comment 5 when ready'")),
      [])
check("heredoc body quoting it at line start does not match",
      list(hook.find_claim_targets(
          "cat > /tmp/body.md <<'EOF'\n"
          "gh issue comment 5 --body x\n"
          "EOF")),
      [])
check("issue comment as substring of another word does not match",
      list(hook.find_claim_targets("gh issue commentfoo 5")), [])
check("no number present does not match",
      list(hook.find_claim_targets('gh issue comment "$N" --body x')), [])
check("-R owner/repo between the verb and the number still matches",
      [t[:2] for t in hook.find_claim_targets(
          'gh issue comment -R owner/repo 1544 --body "hi"')],
      [("1544", "gh")])
check("--repo owner/repo between the verb and the number still matches",
      [t[:2] for t in hook.find_claim_targets(
          'gh issue comment --repo owner/repo 1544 --body "hi"')],
      [("1544", "gh")])
check("glab -R owner/repo between the verb and the number still matches",
      [t[:2] for t in hook.find_claim_targets(
          'glab issue note -R owner/repo 1544 --message "hi"')],
      [("1544", "glab")])
check("two claim-posts in one chained command both surface",
      [t[:2] for t in hook.find_claim_targets(
          'gh issue comment 1544 --body "x" && glab issue note 999 --message "y"')],
      [("1544", "gh"), ("999", "glab")])

# ------------------------------------------------------------- CLAIM_CUE

check("claim wording: is working on this",
      bool(hook.CLAIM_CUE.search(CLAIM_BODY)), True)
check("claim wording: claiming this",
      bool(hook.CLAIM_CUE.search("Claiming this issue, will start shortly.")),
      True)
check("claim wording: picking this up",
      bool(hook.CLAIM_CUE.search("Picking this up now.")), True)
check("claim wording: grabbing this",
      bool(hook.CLAIM_CUE.search("Grabbing this one.")), True)
check("claim wording: taking this",
      bool(hook.CLAIM_CUE.search("I'm taking this issue.")), True)
check("claim wording: please hold off",
      bool(hook.CLAIM_CUE.search("please hold off on pushing")), True)
check("non-claim body does not match cue",
      bool(hook.CLAIM_CUE.search(NON_CLAIM_BODY)), False)
check("plain status update does not match cue",
      bool(hook.CLAIM_CUE.search("Fixed in the latest push, tests are green.")),
      False)

# --------------------------------------------------------- extract_glab_note_body

# Direct unit coverage for the glab body extractor: a mutation that made it
# always return None (unreadable) passed the end-to-end suite below silently,
# because an unreadable body still warns regardless of content -- only a
# correctly-extracted NON-claim body proves the extractor actually read the
# text rather than defaulting to "can't tell".
check("glab -m literal extracts the claim body",
      hook.extract_glab_note_body(f'-m "{CLAIM_BODY}"', HERE), CLAIM_BODY)
check("glab --message literal extracts a non-claim body",
      hook.extract_glab_note_body(f'--message "{NON_CLAIM_BODY}"', HERE),
      NON_CLAIM_BODY)
_glab_file_fh = tempfile.NamedTemporaryFile(
    "w", suffix=".md", delete=False, encoding="utf-8")
_glab_file_fh.write(NON_CLAIM_BODY)
_glab_file_fh.close()
check("glab -F <file> reads the body from disk",
      hook.extract_glab_note_body(f"-F {_glab_file_fh.name}",
                                   os.path.dirname(_glab_file_fh.name)),
      NON_CLAIM_BODY)
os.unlink(_glab_file_fh.name)
check("glab -F - (stdin) is unreadable",
      hook.extract_glab_note_body("-F -", HERE), None)
check("glab with no body flag at all is unreadable",
      hook.extract_glab_note_body("--yes", HERE), None)

# ------------------------------------------------------- command_reads_comments

check("gh issue view --comments discharges",
      hook.command_reads_comments("gh issue view 1544 --comments", "1544"),
      True)
check("gh issue view with NO --comments does NOT discharge (core case)",
      hook.command_reads_comments("gh issue view 1544", "1544"),
      False)
check("gh issue view --json comments discharges",
      hook.command_reads_comments(
          'gh issue view 1544 --json comments', "1544"),
      True)
check("gh issue view --json title,comments discharges (field order)",
      hook.command_reads_comments(
          'gh issue view 1544 --json title,comments', "1544"),
      True)
check("gh issue view --json comments,title discharges (field order)",
      hook.command_reads_comments(
          'gh issue view 1544 --json comments,title', "1544"),
      True)
check("gh issue view --json bodyComments does NOT discharge (substring trap)",
      hook.command_reads_comments(
          'gh issue view 1544 --json bodyComments', "1544"),
      False)
check("gh issue view --json state does NOT discharge",
      hook.command_reads_comments('gh issue view 1544 --json state', "1544"),
      False)
check("gh issue view for a DIFFERENT issue number does not discharge",
      hook.command_reads_comments("gh issue view 999 --comments", "1544"),
      False)
# ai-config review: `-c` is the documented short form of `--comments` on
# both gh and glab (`gh issue view --help`, docs.gitlab.com/cli/issue/view).
# A regex recognizing only the long form left this compliant read invisible.
check("gh issue view -c (short form) discharges",
      hook.command_reads_comments("gh issue view 1544 -c", "1544"), True)
check("glab issue view --comments discharges",
      hook.command_reads_comments("glab issue view 1544 --comments", "1544"),
      True)
check("glab issue show --comments discharges (documented alias)",
      hook.command_reads_comments("glab issue show 1544 --comments", "1544"),
      True)
check("glab issue view -c (short form) discharges",
      hook.command_reads_comments("glab issue view 1544 -c", "1544"), True)
check("glab issue view with no --comments does NOT discharge",
      hook.command_reads_comments("glab issue view 1544", "1544"),
      False)
check("gh api .../issues/N/comments GET discharges",
      hook.command_reads_comments(
          "gh api repos/o/r/issues/1544/comments", "1544"),
      True)
check("gh api .../issues/N/comments with a body flag does NOT discharge "
      "(that's a POST, not a GET)",
      hook.command_reads_comments(
          'gh api repos/o/r/issues/1544/comments -f body="hi"', "1544"),
      False)
check("-R owner/repo between gh issue view and the number still discharges",
      hook.command_reads_comments(
          "gh issue view -R owner/repo 1544 --comments", "1544"),
      True)
check("--repo owner/repo between glab issue view and the number still "
      "discharges",
      hook.command_reads_comments(
          "glab issue view --repo owner/repo 1544 --comments", "1544"),
      True)
check("gh api --paginate before the endpoint still discharges",
      hook.command_reads_comments(
          "gh api --paginate repos/o/r/issues/1544/comments", "1544"),
      True)
check("gh api -X GET before the endpoint discharges",
      hook.command_reads_comments(
          "gh api -X GET repos/o/r/issues/1544/comments", "1544"),
      True)
check("gh api -X GET is case-insensitive (gh itself accepts lowercase)",
      hook.command_reads_comments(
          "gh api -X get repos/o/r/issues/1544/comments", "1544"),
      True)
# ai-config review: an earlier revision tolerated ANY -X value, so
# `gh api -X POST ... --input body.json` (a comment POST, not a read) was
# misread as a discharging GET. -X is now scoped to GET only.
check("gh api -X POST does NOT discharge (that's a write, not a read)",
      hook.command_reads_comments(
          "gh api -X POST repos/o/r/issues/1544/comments --input body.json",
          "1544"),
      False)
check("gh api -X DELETE does NOT discharge",
      hook.command_reads_comments(
          "gh api -X DELETE repos/o/r/issues/1544/comments/999", "1544"),
      False)
# ai-config#4182: a PR read through the PR commands went unseen.
for command, expected, label in [
    ("gh pr view 1544 --comments", True, "gh pr view --comments discharges"),
    ("gh pr view 1544 --json title,comments", True,
     "gh pr view --json comments discharges"),
    ("gh pr view 1544", False, "a plain gh pr view does NOT discharge"),
    ("gh pr view 999 --comments", False,
     "gh pr view of another number does not discharge"),
    ("gh api repos/o/r/pulls/1544/comments", True,
     "gh api .../pulls/N/comments GET discharges"),
    ("gh api --paginate repos/o/r/pulls/1544/reviews", True,
     "gh api .../pulls/N/reviews GET discharges"),
    ("gh api repos/o/r/pulls/999/reviews", False,
     "reviews of another PR do not discharge"),
    ("gh api repos/o/r/pulls/1544", False,
     "the PR object alone does NOT discharge"),
    ("gh api -X POST repos/o/r/pulls/1544/reviews --input body.json", False,
     "posting a review does NOT discharge"),
    ("gh api repos/o/r/pulls/1544/reviews -f event=APPROVE", False,
     "approving with -f event does NOT discharge"),
    ("gh api repos/o/r/pulls/1544/reviews --method POST", False,
     "--method POST after the path does NOT discharge"),
    ("gh api repos/o/r/pulls/1544/reviews/9 -X DELETE", False,
     "deleting a review does NOT discharge"),
    ("gh api repos/o/r/pulls/1544/reviews --method GET -f per_page=100", True,
     "a named GET with a query field discharges"),
    ("gh api -X GET repos/o/r/issues/1544/comments -F per_page=100", True,
     "a GET named before the path discharges"),
]:
    check(label, hook.command_reads_comments(command, "1544"), expected)
check("prose quoting the qualifying view does not discharge",
      hook.command_reads_comments(
          "echo 'run gh issue view 1544 --comments first'", "1544"),
      False)
check("empty command does not discharge",
      hook.command_reads_comments("", "1544"), False)

# ------------------------------------------------------------- mcp_reads_comments

check("mcp issue_read method=get_comments, matching /issues/N path discharges",
      hook.mcp_reads_comments(
          "mcp__github__issue_read",
          {"method": "get_comments", "owner": "o", "repo": "r",
           "issue_number": 1544},
          "1544"),
      True)
check("mcp issue_read method=get (plain view) does NOT discharge",
      hook.mcp_reads_comments(
          "mcp__github__issue_read",
          {"method": "get", "issue_number": 1544},
          "1544"),
      False)
check("mcp issue_read for a different issue number does not discharge",
      hook.mcp_reads_comments(
          "mcp__github__issue_read",
          {"method": "get_comments", "issue_number": 999},
          "1544"),
      False)
check("cursor-mapped name ending in issue_read discharges",
      hook.mcp_reads_comments(
          "some_prefix_issue_read",
          {"method": "get_comments", "number": 1544},
          "1544"),
      True)
check("mcp issue_read for issue A with unrelated issue B URL in payload does not discharge B (ai-config#3845)",
      hook.mcp_reads_comments(
          "mcp__github__issue_read",
          {"method": "get_comments", "issue_number": 42,
           "related": "https://github.com/o/r/issues/1544"},
          "1544"),
      False)
check("mcp issue_read using url field parsed structurally discharges target (ai-config#3845)",
      hook.mcp_reads_comments(
          "mcp__github__issue_read",
          {"method": "get_comments",
           "url": "https://api.github.com/repos/o/r/issues/1544/comments"},
          "1544"),
      True)
check("mcp issue_read fallback without structural target field still discharges (ai-config#3845)",
      hook.mcp_reads_comments(
          "mcp__github__issue_read",
          {"method": "get_comments", "custom_target": "/issues/1544"},
          "1544"),
      True)
check("unrelated mcp tool does not discharge",
      hook.mcp_reads_comments("mcp__github__get_me", {}, "1544"), False)

# ai-config#3992: the number a claim names can be a pull request, and the MCP
# route to a PR's conversation is `pull_request_read`, not `issue_read`.
for _method in ("get_comments", "get_review_comments", "get_reviews"):
    check(f"mcp pull_request_read method={_method} for pullNumber N discharges N (ai-config#3992)",
          hook.mcp_reads_comments(
              "mcp__github__pull_request_read",
              {"method": _method, "owner": "o", "repo": "r", "pullNumber": 106},
              "106"),
          True)
check("mcp pull_request_read method=get (plain view) does NOT discharge",
      hook.mcp_reads_comments(
          "mcp__github__pull_request_read",
          {"method": "get", "owner": "o", "repo": "r", "pullNumber": 106},
          "106"),
      False)
check("mcp pull_request_read method=get_diff does NOT discharge",
      hook.mcp_reads_comments(
          "mcp__github__pull_request_read",
          {"method": "get_diff", "owner": "o", "repo": "r", "pullNumber": 106},
          "106"),
      False)
check("mcp pull_request_read for a different pullNumber does not discharge",
      hook.mcp_reads_comments(
          "mcp__github__pull_request_read",
          {"method": "get_comments", "owner": "o", "repo": "r", "pullNumber": 107},
          "106"),
      False)
check("mcp pull_request_read with no recoverable number does not discharge",
      hook.mcp_reads_comments(
          "mcp__github__pull_request_read",
          {"method": "get_comments", "owner": "o", "repo": "r"},
          "106"),
      False)
check("the first target key present decides: a non-integer pullNumber does not fall through to `number`",
      hook.mcp_reads_comments(
          "mcp__github__pull_request_read",
          {"method": "get_comments", "pullNumber": True, "number": 106},
          "106"),
      False)
check("a different pullNumber is not rescued by a later `number` key naming the claim",
      hook.mcp_reads_comments(
          "mcp__github__pull_request_read",
          {"method": "get_comments", "pullNumber": 107, "number": 106},
          "106"),
      False)
check("cursor-mapped name ending in pull_request_read discharges",
      hook.mcp_reads_comments(
          "some_prefix_pull_request_read",
          {"method": "get_comments", "pullNumber": 106},
          "106"),
      True)

# --------------------------------------------------------- transcript_has_comments_read

no_read = write_transcript(["git status", "gh issue view 1544"])
with_comments = write_transcript(["gh issue view 1544 --comments"])
with_json_comments = write_transcript(
    ['gh issue view 1544 --json comments,title'])
with_glab_comments = write_transcript(["glab issue view 1544 --comments"])
with_api_get = write_transcript(["gh api repos/o/r/issues/1544/comments"])
with_wrong_number = write_transcript(["gh issue view 999 --comments"])
with_mcp_comments = write_mcp_transcript(
    [("mcp__github__issue_read",
      {"method": "get_comments", "issue_number": 1544})])
with_mcp_plain_view = write_mcp_transcript(
    [("mcp__github__issue_read", {"method": "get", "issue_number": 1544})])
prose_comments = write_transcript(
    ["echo 'remember to run gh issue view 1544 --comments'"])

check("no qualifying read in transcript",
      hook.transcript_has_comments_read(no_read, "1544"), False)
check("gh issue view --comments in transcript discharges",
      hook.transcript_has_comments_read(with_comments, "1544"), True)
check("gh issue view --json comments in transcript discharges",
      hook.transcript_has_comments_read(with_json_comments, "1544"), True)
check("glab issue view --comments in transcript discharges",
      hook.transcript_has_comments_read(with_glab_comments, "1544"), True)
check("gh api GET in transcript discharges",
      hook.transcript_has_comments_read(with_api_get, "1544"), True)
check("a read of a DIFFERENT issue number does not discharge",
      hook.transcript_has_comments_read(with_wrong_number, "1544"), False)
check("mcp get_comments in transcript discharges",
      hook.transcript_has_comments_read(with_mcp_comments, "1544"), True)
check("mcp plain get (view, not comments) does NOT discharge",
      hook.transcript_has_comments_read(with_mcp_plain_view, "1544"), False)
check("prose quoting the qualifying read does not discharge",
      hook.transcript_has_comments_read(prose_comments, "1544"), False)

# Fail-open cases.
check("missing transcript path fails open",
      hook.transcript_has_comments_read("", "1544"), True)
check("nonexistent transcript fails open",
      hook.transcript_has_comments_read("/nonexistent/xyz.jsonl", "1544"),
      True)

# --------------------------------------------------------------- end-to-end

fires = run_hook(f'gh issue comment 1544 --body "{CLAIM_BODY}"', no_read)
check("end-to-end fires: claim posted, only the BODY was read (core case)",
      bool(fires), True)
if fires:
    try:
        payload = json.loads(fires)
        ctx = payload["hookSpecificOutput"]["additionalContext"]
        check("warning names the issue number", "#1544" in ctx, True)
        check("warning names the comments query",
              "gh issue view 1544 --comments" in ctx, True)
        check("event name is PreToolUse",
              payload["hookSpecificOutput"]["hookEventName"], "PreToolUse")
    except (ValueError, KeyError) as exc:
        failures.append(f"end-to-end output not well-formed: {exc}")

check("end-to-end silent when comments were read",
      run_hook(f'gh issue comment 1544 --body "{CLAIM_BODY}"', with_comments),
      "")
check("end-to-end silent on a non-claim comment even with no prior read",
      run_hook(f'gh issue comment 1544 --body "{NON_CLAIM_BODY}"', no_read),
      "")
check("end-to-end silent on an unrelated command",
      run_hook("git status", no_read), "")
check("end-to-end silent on prose merely mentioning the command",
      run_hook("echo 'gh issue comment 1544 --body hi'", no_read), "")
check("end-to-end silent when only a DIFFERENT issue's comments were read",
      bool(run_hook(f'gh issue comment 1544 --body "{CLAIM_BODY}"',
                    with_wrong_number)),
      True)

glab_fires = run_hook(f'glab issue note 1544 --message "{CLAIM_BODY}"', no_read)
check("end-to-end fires for glab issue note too",
      bool(glab_fires), True)
check("end-to-end silent for glab when comments were read",
      run_hook(f'glab issue note 1544 --message "{CLAIM_BODY}"',
               with_glab_comments),
      "")
check("end-to-end silent on a non-claim glab comment even with no prior read",
      run_hook(f'glab issue note 1544 --message "{NON_CLAIM_BODY}"', no_read),
      "")

# ------------------------------------------------- end-to-end: -R / --repo

check("end-to-end fires for a -R-qualified claim with no prior read",
      bool(run_hook(
          f'gh issue comment -R owner/repo 1544 --body "{CLAIM_BODY}"',
          no_read)),
      True)
with_r_qualified_comments = write_transcript(
    ["gh issue view -R owner/repo 1544 --comments"])
check("end-to-end silent for a -R-qualified claim once a -R-qualified "
      "read of the SAME issue happened",
      run_hook(f'gh issue comment -R owner/repo 1544 --body "{CLAIM_BODY}"',
               with_r_qualified_comments),
      "")
os.unlink(with_r_qualified_comments)

# --------------------------------------------- end-to-end: multi-target

# The commit that fixed the -R/--repo gap also claims multi-target coverage
# for the notes.append(...)/"\n\n".join(notes) aggregation in main() -- not
# just that find_claim_targets() identifies both, but that BOTH warnings
# actually reach stdout from one Bash call.
multi_fires = run_hook(
    f'gh issue comment 1544 --body "{CLAIM_BODY}" && '
    f'glab issue note 999 --message "{CLAIM_BODY}"',
    no_read)
check("end-to-end: two claim-posts chained in one command both fire",
      bool(multi_fires), True)
if multi_fires:
    try:
        payload = json.loads(multi_fires)
        ctx = payload["hookSpecificOutput"]["additionalContext"]
        check("multi-target warning names the first issue", "#1544" in ctx, True)
        check("multi-target warning names the second issue", "#999" in ctx, True)
    except (ValueError, KeyError) as exc:
        failures.append(f"multi-target end-to-end output not well-formed: {exc}")

with_both_read = write_transcript([
    "gh issue view 1544 --comments",
    "glab issue view 999 --comments",
])
check("end-to-end: two claim-posts chained in one command, both discharged, "
      "silent",
      run_hook(
          f'gh issue comment 1544 --body "{CLAIM_BODY}" && '
          f'glab issue note 999 --message "{CLAIM_BODY}"',
          with_both_read),
      "")
os.unlink(with_both_read)

# --------------------------------------------------------- unreadable body

# `--body-file` naming a path that does not exist on disk: the extractor
# returns None (unreadable), and per the module's stated precedent (mirroring
# flag-unmeasured-timestamp.py's UNREADABLE handling) the hook still warns
# rather than assuming the comment is compliant.
unreadable_fires = run_hook(
    "gh issue comment 1544 --body-file /nonexistent/claim-body.txt", no_read)
check("end-to-end fires on an unreadable --body-file body",
      bool(unreadable_fires), True)
if unreadable_fires:
    try:
        payload = json.loads(unreadable_fires)
        ctx = payload["hookSpecificOutput"]["additionalContext"]
        check("unreadable-body warning names the issue number",
              "#1544" in ctx, True)
        check("unreadable-body warning says the body cannot be read",
              "cannot read" in ctx, True)
    except (ValueError, KeyError) as exc:
        failures.append(f"unreadable end-to-end output not well-formed: {exc}")

check("end-to-end silent for an unreadable body once comments were read",
      run_hook("gh issue comment 1544 --body-file /nonexistent/claim-body.txt",
               with_comments),
      "")

# `--body-file -` (stdin) is unreadable by flag, same treatment.
stdin_fires = run_hook("gh issue comment 1544 --body-file -", no_read)
check("end-to-end fires on a stdin (-) body", bool(stdin_fires), True)

# ------------------------------------------------- malformed / non-Bash inputs

proc = subprocess.run(
    [sys.executable, HOOK],
    input=json.dumps({"tool_name": "Bash", "tool_input": "oops"}),
    capture_output=True, text=True, timeout=10)
check("non-dict tool_input exits 0", proc.returncode, 0)
check("non-dict tool_input prints no traceback",
      "Traceback" in proc.stderr, False)

proc = subprocess.run(
    [sys.executable, HOOK],
    input=json.dumps({"tool_name": "Read", "tool_input": {}}),
    capture_output=True, text=True, timeout=10)
check("non-Bash tool ignored", proc.stdout.strip(), "")

proc = subprocess.run([sys.executable, HOOK], input="not json",
                      capture_output=True, text=True, timeout=10)
check("malformed input exits 0", proc.returncode, 0)
check("malformed input prints nothing to stdout", proc.stdout.strip(), "")

for literal in ("123", "null", "[1,2]", '"a string"'):
    proc = subprocess.run([sys.executable, HOOK], input=literal,
                          capture_output=True, text=True, timeout=10)
    check(f"non-dict payload {literal} exits 0", proc.returncode, 0)
    check(f"non-dict payload {literal} prints no traceback",
          "Traceback" in proc.stderr, False)

# ------------------------------------------- interspersed flags (pflag default)
#
# gh/glab are cobra/pflag programs whose flag sets are interspersed, so a flag
# may legally precede the positional issue number. Matching the number right
# after the verb missed a real claim in one direction and failed to credit a
# real comments-read in the other. Both are pinned here because a regression
# would be silent: the hook would simply say nothing.

check("a claim with --body BEFORE the number is still found",
      [t[0] for t in hook.find_claim_targets(
          'gh issue comment --body "claiming this one" 1544')],
      ["1544"])
check("a glab note with -m BEFORE the number is still found",
      [t[0] for t in hook.find_claim_targets(
          'glab issue note -m "claiming this one" 77')],
      ["77"])
check("a comments read with --comments BEFORE the number discharges",
      hook.command_reads_comments("gh issue view --comments 1544", "1544"), True)
check("a comments read with --json BEFORE the number discharges",
      hook.command_reads_comments("gh issue view --json comments 1544", "1544"), True)
check("a glab read with -c BEFORE the number discharges",
      hook.command_reads_comments("glab issue view -c 77", "77"), True)

# The core case, restated against the new tokenizer: reading only the BODY
# must still not discharge, however the flags are ordered.
check("a plain view with a flag before the number still does not discharge",
      hook.command_reads_comments("gh issue view --json title,state 1544", "1544"),
      False)

# _positional_number's own contract.
check("a boolean flag is not mistaken for a value-taking one",
      hook._positional_number(" --comments 1544"), "1544")
check("a value-taking flag's value is skipped",
      hook._positional_number(' --body "1234" 1544'), "1544")
check("an =-joined flag carries its own value",
      hook._positional_number(" --repo=owner/name 1544"), "1544")
check("a non-digit positional stops the scan",
      hook._positional_number(" https://github.com/o/r/issues/1544"), None)
# The stop has to be a STOP, not a skip: a number later in the same command
# (a flag value, another argument) must not be adopted as the target. Without
# a trailing number this case passes whether the scan stops or continues.
check("a number AFTER a non-digit positional is not adopted",
      hook._positional_number(' https://github.com/o/r/issues/1544 --body "x" 999'),
      None)
check("no positional at all yields None",
      hook._positional_number(" --comments"), None)

# --------------------------------------------------------------- -b body form
#
# `-b` is gh's documented short form of `--body`. The shared extractor knows
# only the long form, so without the local fallback a `-b` body read as
# UNREADABLE and warned on ordinary, non-claim comments purely from flag
# spelling -- a false positive independent of what the comment says.

check("a -b body that is NOT a claim is read, so nothing fires",
      bool(hook.CLAIM_CUE.search(
          hook._first_group(hook.RX_B_BODY_LITERAL.search(
              ' -b "Duplicate of an earlier report; closing."')))),
      False)
check("a -b body that IS a claim is read as one",
      bool(hook.CLAIM_CUE.search(
          hook._first_group(hook.RX_B_BODY_LITERAL.search(
              ' -b "Claiming this, please hold off."')))),
      True)
check("a single-quoted -b body is read too",
      hook._first_group(hook.RX_B_BODY_LITERAL.search(" -b 'claiming this'")),
      "claiming this")
check("-b inside a longer word is not read as the flag",
      hook.RX_B_BODY_LITERAL.search(' --verb "x"'), None)

# End-to-end, so the fallback's WIRING into main() is covered and not just the
# pattern: exercising the regex alone left "drop the -b fallback" surviving
# mutation. A -b claim with no comments read must warn; a -b non-claim must
# not (before the fallback it warned, as an unreadable body).
check("a -b claim with no comments read warns, end to end",
      bool(run_hook(f'gh issue comment 1544 -b "{CLAIM_BODY}"', no_read)), True)
check("a -b NON-claim body does not warn, end to end",
      run_hook(f'gh issue comment 1544 -b "{NON_CLAIM_BODY}"', no_read), "")

# ------------------------------------------- escaped quotes inside a body
#
# RX_TOKEN's double-quoted branch has to be escape-aware, like the body-literal
# patterns beside it. A naive [^"]* stops at an escaped quote and mis-splits the
# rest of the command, which measured two ways: a real claim went unrecognized,
# and -- worse -- a number quoted INSIDE the body was adopted as the target.

check("an escaped quote in the body does not hide the claim",
      [t[0] for t in hook.find_claim_targets(
          'gh issue comment --body "Per note \\"see comment 1600\\" above, claiming this" 1544')],
      ["1544"])
check("a number quoted inside the body is not adopted as the target",
      [t[0] for t in hook.find_claim_targets(
          'gh issue comment --body "See \\" 1600 for context" 1544')],
      ["1544"])
check("an unterminated quote still yields the positional, without raising",
      [t[0] for t in hook.find_claim_targets(
          'gh issue comment --body "oops 1544')],
      ["1544"])

# ------------------------------------------- glab pagination flags take values
#
# glab issue view/show paginates. With -p treated as boolean, its page number
# stood where the positional issue number belongs, so a real --comments read of
# the right issue went uncredited.

check("glab -p before the number still discharges",
      hook.command_reads_comments("glab issue view -p 2 --comments 1544", "1544"), True)
check("glab --per-page before the number still discharges",
      hook.command_reads_comments("glab issue view --per-page 50 --comments 1544", "1544"), True)
check("the page number itself is not read as the issue",
      hook._positional_number(" -p 2 --comments 1544"), "1544")

for path in (no_read, with_comments, with_json_comments, with_glab_comments,
             with_api_get, with_wrong_number, with_mcp_comments,
             with_mcp_plain_view, prose_comments):
    os.unlink(path)

if failures:
    print("FAILED:")
    for line in failures:
        print("  " + line)
    sys.exit(1)
print("all tests passed")

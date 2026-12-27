"""Tests for warn-stale-issue-edit.py.

Four acceptance cases from ai-config#2282, plus the near-misses a warn-only
guard has to let through:

  - open: VIEW_ISSUE + FETCH after the request, result OPEN -> silent
  - closed/superseded: latest view result is CLOSED -> warn
  - stale-check: both checks exist, but only BEFORE the request -> warn
  - non-issue task: no forge issue in user prose -> silent

Command-position / heredoc / mapping-name cases pin that a GitHub MCP
VIEW_ISSUE spelling discharges and that prose quoting `gh issue view` does
not. Payload-shape checks satisfy `scripts/check-hook-output-shape.py`.

Run: python3 hooks/test-warn-stale-issue-edit.py hooks/warn-stale-issue-edit.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

if len(sys.argv) < 2:
    sys.exit(f"Usage: python3 {sys.argv[0]} <path-to-hook>")
HOOK = os.path.realpath(sys.argv[1])
# The hook marks each note it gave in the temp folder: keep those marks here.
MARKS = tempfile.TemporaryDirectory()

import importlib.util

spec = importlib.util.spec_from_file_location("subject", HOOK)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

failures = 0


def check(label, got, want):
    global failures
    if got != want:
        print(f"FAIL: {label}: got {got!r}, want {want!r}")
        failures += 1
    else:
        print(f"PASS: {label}")


def user(text):
    return {"type": "user", "message": {"content": [{"type": "text", "text": text}]}}


def tool(name, inp, tool_id=None):
    block = {"type": "tool_use", "name": name, "input": inp}
    if tool_id:
        block["id"] = tool_id
    return {"type": "assistant", "message": {"content": [block]}}


def result(text, tool_use_id=None):
    block = {"type": "tool_result", "content": text}
    if tool_use_id:
        block["tool_use_id"] = tool_use_id
    return {"type": "user", "message": {"content": [block]}}


def write_transcript(entries):
    fh = tempfile.NamedTemporaryFile(
        "w", suffix=".jsonl", delete=False, encoding="utf-8",
    )
    for entry in entries:
        fh.write(json.dumps(entry) + "\n")
    fh.close()
    return fh.name


def run_hook(transcript_path, tool_name="Write", extra_input=None, agent_id=None):
    inp = {"file_path": "hooks/example.py", "content": "x"}
    if extra_input:
        inp.update(extra_input)
    payload = json.dumps({
        "tool_name": tool_name,
        "tool_input": inp,
        "transcript_path": transcript_path,
        "hook_event_name": "PreToolUse",
        **({"agent_id": agent_id} if agent_id else {}),
    })
    env = {k: v for k, v in os.environ.items() if k != "ANTIGRAVITY_AGENT"}
    env["TMPDIR"] = MARKS.name
    proc = subprocess.run(
        [sys.executable, HOOK],
        input=payload,
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    if proc.returncode != 0:
        return {"_exit": proc.returncode, "_stderr": proc.stderr}
    if not proc.stdout.strip():
        return {}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"_raw": proc.stdout}


def warned(payload):
    if not payload:
        return False
    extra = (payload.get("hookSpecificOutput") or {}).get("additionalContext")
    return bool(payload.get("systemMessage") or extra)


def kind_of(payload):
    msg = payload.get("systemMessage") or ""
    extra = (payload.get("hookSpecificOutput") or {}).get("additionalContext") or ""
    blob = msg + "\n" + extra
    if "CLOSED" in blob:
        return "closed"
    if "predate" in blob or "stale (predates" in blob:
        return "stale"
    if warned(payload):
        return "missing"
    return "silent"


ISSUE_URL = (
    "Implement https://github.com/Morrison-Lab/ai-config/issues/2282 "
    "on Morrison-Lab/ai-config."
)
NAMING = user(ISSUE_URL)
VIEW = tool("Bash", {"command": "gh issue view 2282 --json state,title,body"}, "v1")
VIEW_OPEN = result('{"state":"OPEN","title":"Guard"}', "v1")
VIEW_CLOSED = result('{"state":"CLOSED","title":"already done"}', "v1")
FETCH = tool("Bash", {"command": "git fetch origin main"}, "f1")


# ---------------------------------------------------------------------------
# find_issue_ref
# ---------------------------------------------------------------------------

check(
    "GitHub issue URL",
    subject.find_issue_ref(ISSUE_URL)["number"],
    "2282",
)
check(
    "GitHub URL owner/repo",
    (subject.find_issue_ref(ISSUE_URL)["owner"],
     subject.find_issue_ref(ISSUE_URL)["repo"]),
    ("Morrison-Lab", "ai-config"),
)
check(
    "GitLab issue URL",
    subject.find_issue_ref(
        "Please implement https://gitlab.com/acme/proj/-/issues/44"
    )["number"],
    "44",
)
check(
    "owner/repo#N shorthand",
    subject.find_issue_ref("Look at ucdavis/rampp#140 before coding")["number"],
    "140",
)
check(
    "implement #N",
    subject.find_issue_ref("implement #99 on this repo")["number"],
    "99",
)
check(
    "implement 2-factor is not an issue",
    subject.find_issue_ref("implement 2-factor auth on the login page"),
    None,
)
check(
    "implementing a dated sentence is not an issue",
    subject.find_issue_ref("implementing 2026-08-26 the remaining slice"),
    None,
)
check(
    "fixes 3 bugs is not an issue",
    subject.find_issue_ref("this PR fixes 3 bugs in the parser"),
    None,
)
check(
    "issue #2282 with hash counts",
    subject.find_issue_ref("please grab issue #2282")["number"],
    "2282",
)
check(
    "issue 2 weeks ago is not an issue ref",
    subject.find_issue_ref("the issue 2 weeks ago is still open"),
    None,
)
check(
    "fix #12 counts",
    subject.find_issue_ref("please fix #12 in this repo")["number"],
    "12",
)
check(
    "pull URL is not an issue",
    subject.find_issue_ref(
        "Review https://github.com/Morrison-Lab/ai-config/pull/2317"
    ),
    None,
)
check(
    "URL wins over later shorthand recurrences",
    subject.find_issue_ref(
        ISSUE_URL + " Recurred as ucdavis/bcs#266 and ucdavis/rampp#140."
    )["number"],
    "2282",
)
check("plain status prose", subject.find_issue_ref("fix the README typo"), None)

stems = subject.load_mapping_stems()
check(
    "VIEW_ISSUE mapping yields an MCP stem",
    bool(stems["view_mcp"]) and stems["view_mcp"].startswith("mcp__"),
    True,
)
check(
    "VIEW_ISSUE mapping yields a CLI stem containing 'issue view'",
    "issue view" in stems["view_cli"],
    True,
)
check(
    "FETCH mapping yields a git fetch stem",
    stems["fetch_cli"].startswith("git fetch"),
    True,
)


# ---------------------------------------------------------------------------
# command-position / heredoc
# ---------------------------------------------------------------------------

issue = {"number": "2282", "owner": "Morrison-Lab", "repo": "ai-config"}
check(
    "gh issue view at command position",
    subject.command_views_issue("gh issue view 2282", issue, stems["view_cli"]),
    True,
)
check(
    "glab issue view at command position",
    subject.command_views_issue("glab issue view 2282", issue, stems["view_cli"]),
    True,
)
check(
    "wrong issue number does not view",
    subject.command_views_issue("gh issue view 99", issue, stems["view_cli"]),
    False,
)
check(
    "prose mentioning gh issue view does not view",
    subject.command_views_issue(
        "echo 'run gh issue view 2282 first'", issue, stems["view_cli"],
    ),
    False,
)
check(
    "heredoc body quoting gh issue view does not view",
    subject.command_views_issue(
        "cat <<'EOF' > /tmp/x.md\ngh issue view 2282\nEOF",
        issue,
        stems["view_cli"],
    ),
    False,
)
check(
    "gh api REST issue read at command position views",
    subject.command_views_issue(
        'gh api "repos/Morrison-Lab/ai-config/issues/2282"',
        issue,
        stems["view_cli"],
    ),
    True,
)
check(
    "gh api REST read of a longer issue number does not view",
    subject.command_views_issue(
        'gh api "repos/Morrison-Lab/ai-config/issues/22820"',
        issue,
        stems["view_cli"],
    ),
    False,
)
check(
    "gh api REST comments sub-resource does not view",
    subject.command_views_issue(
        'gh api "repos/Morrison-Lab/ai-config/issues/2282/comments"',
        issue,
        stems["view_cli"],
    ),
    False,
)
check(
    "gh api REST timeline sub-resource does not view",
    subject.command_views_issue(
        'gh api "repos/Morrison-Lab/ai-config/issues/2282/timeline"',
        issue,
        stems["view_cli"],
    ),
    False,
)
check(
    "gh api REST labels sub-resource does not view",
    subject.command_views_issue(
        'gh api "repos/Morrison-Lab/ai-config/issues/2282/labels"',
        issue,
        stems["view_cli"],
    ),
    False,
)
check(
    "trailing comment naming the target number does not view",
    subject.command_views_issue(
        "gh issue view 99  # this may also relate to 2282",
        issue,
        stems["view_cli"],
    ),
    False,
)
check(
    "piped grep naming the target number does not view",
    subject.command_views_issue(
        "gh issue view 99 --json body -q .body | grep 2282",
        issue,
        stems["view_cli"],
    ),
    False,
)
check(
    "flag value ending in the target number does not view",
    subject.command_views_issue(
        "gh issue view 99 -R Morrison-Lab/ai-config-2282",
        issue,
        stems["view_cli"],
    ),
    False,
)
check(
    "gh issue view of the target number with trailing flags still views",
    subject.command_views_issue(
        "gh issue view 2282 -R Morrison-Lab/ai-config",
        issue,
        stems["view_cli"],
    ),
    True,
)
check(
    "glab issue show of the target number with trailing flags still views",
    subject.command_views_issue(
        "glab issue show 2282 --output json",
        issue,
        stems["view_cli"],
    ),
    True,
)
check(
    "git fetch at command position",
    subject.command_fetches_remote("git fetch origin main", stems["fetch_cli"]),
    True,
)
check(
    "git ls-remote at command position",
    subject.command_fetches_remote(
        "git ls-remote --heads origin main", stems["fetch_cli"],
    ),
    True,
)
check(
    "echo git fetch does not fetch",
    subject.command_fetches_remote("echo git fetch origin", stems["fetch_cli"]),
    False,
)
check(
    "MCP issue_read with issue_number views",
    subject.mcp_views_issue(
        stems["view_mcp"],
        {"issue_number": 2282, "method": "get"},
        issue,
        stems["view_mcp"],
    ),
    True,
)
check(
    "MCP issue_read of a different number does not view",
    subject.mcp_views_issue(
        stems["view_mcp"],
        {"issue_number": 99, "method": "get"},
        issue,
        stems["view_mcp"],
    ),
    False,
)
check(
    "unrelated MCP tool does not view",
    subject.mcp_views_issue(
        "mcp__github__get_me",
        {"issue_number": 2282},
        issue,
        stems["view_mcp"],
    ),
    False,
)
check(
    "issue_read method=get_comments is not VIEW_ISSUE",
    subject.mcp_views_issue(
        stems["view_mcp"],
        {"issue_number": 2282, "method": "get_comments"},
        issue,
        stems["view_mcp"],
    ),
    False,
)
check(
    "issue_read method=get_labels is not VIEW_ISSUE",
    subject.mcp_views_issue(
        stems["view_mcp"],
        {"issue_number": 2282, "method": "get_labels"},
        issue,
        stems["view_mcp"],
    ),
    False,
)
check(
    "issue_read with no method field still views (fallback tool shape)",
    subject.mcp_views_issue(
        stems["view_mcp"],
        {"issue_number": 2282},
        issue,
        stems["view_mcp"],
    ),
    True,
)
check(
    "issue_read of a different issue does not view merely because the "
    "target number appears in an unrelated field",
    subject.mcp_views_issue(
        stems["view_mcp"],
        {
            "issue_number": 99,
            "method": "get",
            "body": "This may also relate to 2282.",
        },
        issue,
        stems["view_mcp"],
    ),
    False,
)
check(
    "issue_read of a different issue does not view when target URL appears in an unrelated field",
    subject.mcp_views_issue(
        stems["view_mcp"],
        {
            "issue_number": 99,
            "method": "get",
            "body": "See https://github.com/o/r/issues/2282",
        },
        issue,
        stems["view_mcp"],
    ),
    False,
)
check(
    "glab issue show is an alias for glab issue view",
    subject.command_views_issue("glab issue show 2282", issue, stems["view_cli"]),
    True,
)
check(
    "glab TTY-style 'closed • ...' summary line counts as closed",
    subject.result_is_closed("closed • closed by @someone Aug 26, 2026"),
    True,
)


# ---------------------------------------------------------------------------
# End-to-end: the four acceptance cases
# ---------------------------------------------------------------------------

non_issue = write_transcript([user("Fix the typo in README.md")])
out = run_hook(non_issue)
check("non-issue task is silent", warned(out), False)
check("non-issue emits no permissionDecision", "permissionDecision" in out, False)

missing = write_transcript([NAMING])
out = run_hook(missing)
check("issue-driven edit with no checks warns", warned(out), True)
check("missing-check kind", kind_of(out), "missing")
check(
    "missing-check systemMessage is a non-empty string",
    isinstance(out.get("systemMessage"), str) and bool(out.get("systemMessage")),
    True,
)
check(
    "missing-check additionalContext is present",
    bool((out.get("hookSpecificOutput") or {}).get("additionalContext")),
    True,
)
check("missing-check never denies", "permissionDecision" in out, False)

open_ok = write_transcript([NAMING, VIEW, VIEW_OPEN, FETCH])
out = run_hook(open_ok)
check("open issue with fresh view+fetch is silent", warned(out), False)

closed = write_transcript([NAMING, VIEW, VIEW_CLOSED, FETCH])
out = run_hook(closed)
check("closed issue warns", warned(out), True)
check("closed-check kind", kind_of(out), "closed")
check(
    "closed additionalContext names CLOSED",
    "CLOSED" in ((out.get("hookSpecificOutput") or {}).get("additionalContext") or ""),
    True,
)

stale = write_transcript([VIEW, VIEW_OPEN, FETCH, NAMING])
out = run_hook(stale)
check("checks before the request warn as stale", warned(out), True)
check("stale-check kind", kind_of(out), "stale")
check(
    "stale systemMessage mentions predate",
    "predate" in (out.get("systemMessage") or ""),
    True,
)

two_factor = write_transcript([
    user("Please implement 2-factor auth on the login form."),
])
out = run_hook(two_factor)
check("implement 2-factor does not arm the write guard", warned(out), False)

closed_then_open = write_transcript([
    NAMING,
    VIEW,
    VIEW_CLOSED,
    tool("Bash", {"command": "gh issue view 2282 --json state"}, "v2"),
    result('{"state":"OPEN"}', "v2"),
    FETCH,
])
out = run_hook(closed_then_open)
check("latest view OPEN after an earlier CLOSED is silent", warned(out), False)

jq_closed = write_transcript([
    NAMING,
    tool("Bash", {"command": "gh issue view 2282 --jq .state"}, "jq1"),
    result("CLOSED\n", "jq1"),
    FETCH,
])
out = run_hook(jq_closed)
check("bare jq CLOSED counts as closed", kind_of(out), "closed")

quoted_in_body = write_transcript([
    NAMING,
    tool("Bash", {"command": "gh issue view 2282"}, "b1"),
    result(
        "title:\tGuard\nstate:\tOPEN\n--\n"
        "The matcher must not treat a body that quotes "
        '{"state": "closed"} as the issue state.\n',
        "b1",
    ),
    FETCH,
])
out = run_hook(quoted_in_body)
check("OPEN header with closed JSON in the body is silent", warned(out), False)

followup_shorthand = write_transcript([
    NAMING,
    VIEW,
    VIEW_OPEN,
    FETCH,
    user("look at ucdavis/rampp#140 for the incident"),
])
out = run_hook(followup_shorthand)
check(
    "incidental owner/repo#N follow-up does not retarget",
    warned(out),
    False,
)

followup_issue_word = write_transcript([
    NAMING,
    VIEW,
    VIEW_OPEN,
    FETCH,
    user("see issue #140 for context"),
])
out = run_hook(followup_issue_word)
check(
    "incidental issue #N follow-up does not retarget",
    warned(out),
    False,
)

same_issue_restatement = write_transcript([
    NAMING,
    VIEW,
    VIEW_OPEN,
    FETCH,
    user("yes, implement #2282 as discussed"),
])
out = run_hook(same_issue_restatement)
check(
    "restating the same issue number does not stale the checks",
    warned(out),
    False,
)

weeks_ago = write_transcript([
    user("the issue 2 weeks ago is why this broke"),
])
out = run_hook(weeks_ago)
check("issue 2 weeks ago does not arm the write guard", warned(out), False)


# ---------------------------------------------------------------------------
# isMeta entries (a loaded skill body) are not user prose (ai-config#3860)
# ---------------------------------------------------------------------------

def meta_user(text, tool_use_id="toolu_x"):
    """Shape of a loaded-skill-body transcript entry (ai-config#3860)."""
    return {
        "type": "user",
        "isMeta": True,
        "sourceToolUseID": tool_use_id,
        "message": {"role": "user", "content": [{"type": "text", "text": text}]},
    }


# Real entry shape from the transcript named in the issue: a loaded skill's
# body, injected as isMeta, quoting an issue URL the user never typed.
SKILL_BODY_TEXT = (
    "Base directory for this skill: C:\\Users\\dougm\\.claude\\skills\\mwc\n"
    "... https://github.com/Morrison-Lab/ai-config/issues/3021 ..."
)

check(
    "is_user_prose rejects an isMeta entry",
    subject.is_user_prose(meta_user(SKILL_BODY_TEXT)),
    False,
)
check(
    "is_user_prose accepts the identical text from a real user entry",
    subject.is_user_prose(user(SKILL_BODY_TEXT)),
    True,
)

skill_meta_only = write_transcript([meta_user(SKILL_BODY_TEXT)])
out = run_hook(skill_meta_only)
check(
    "a loaded skill body (isMeta user entry) does not arm the guard",
    warned(out),
    False,
)

skill_body_as_real_user = write_transcript([user(SKILL_BODY_TEXT)])
out = run_hook(skill_body_as_real_user)
check(
    "the identical text as a genuine user message still warns (control)",
    warned(out),
    True,
)


def scheduled_continuation(text, prompt_id="p1"):
    """Shape of a scheduled check-in continuation (ScheduleWakeup/cron fire),
    delivered through a queue enqueue/dequeue pair: `isMeta: true` but NO
    `sourceToolUseID`, often carrying `promptSource: "sdk"`. Verified against
    real transcripts under ~/.claude/projects -- see
    scripts/lib/transcript_meta.py. A genuine new turn with real elapsed
    time, and must still count as user prose (ai-config#3860 coordinator
    review finding)."""
    return {
        "type": "user",
        "isMeta": True,
        "promptId": prompt_id,
        "promptSource": "sdk",
        "message": {"role": "user", "content": text},
    }


SCHEDULED_TEXT = (
    "Check status on Morrison-Lab/ai-config#2070 (head 7ecc61d7). "
    "Drive it to fully-clean per ARDI."
)

check(
    "is_user_prose accepts a scheduled check-in continuation "
    "(isMeta, no sourceToolUseID)",
    subject.is_user_prose(scheduled_continuation(SCHEDULED_TEXT)),
    True,
)

scheduled = write_transcript([scheduled_continuation(SCHEDULED_TEXT)])
out = run_hook(scheduled)
check(
    "a scheduled check-in continuation naming an issue/PR still arms the "
    "guard (ai-config#3860 coordinator review finding)",
    warned(out),
    True,
)


# ---------------------------------------------------------------------------
# Hook feedback and preambles are not user prose (ai-config#3914)
# ---------------------------------------------------------------------------

HOOK_PROSE = (
    "Measured 2026-08-19 on ucdavis/bcs#651 at a5f4f3f2: "
    "`gh pr checks` printed 21 rows, all passing, while the "
    "commit endpoint returned 24 runs."
)

STOP_HOOK_FEEDBACK_TEXT = "Stop hook feedback:\n" + HOOK_PROSE
STOP_HOOK_FEEDBACK_ENTRY = {
    "type": "user",
    "message": {"role": "user", "content": [
        {"type": "text", "text": STOP_HOOK_FEEDBACK_TEXT}
    ]},
}

check(
    "is_user_prose rejects Stop hook feedback entry (ai-config#3914)",
    subject.is_user_prose(STOP_HOOK_FEEDBACK_ENTRY),
    False,
)
check(
    "find_issue_ref returns None on Stop hook feedback text (ai-config#3914)",
    subject.find_issue_ref(STOP_HOOK_FEEDBACK_TEXT),
    None,
)

HOOK_BRACKET_ENTRY = {
    "type": "user",
    "message": {"role": "user", "content": [
        {"type": "text", "text": "[hook: no-incomplete-check-enumeration] " + HOOK_PROSE}
    ]},
}
check(
    "is_user_prose rejects [hook: <name>] entry (ai-config#3914)",
    subject.is_user_prose(HOOK_BRACKET_ENTRY),
    False,
)

PRE_TOOL_USE_ENTRY = {
    "type": "user",
    "message": {"role": "user", "content": [
        {"type": "text", "text": "PreToolUse:Write hook additional context:\n" + HOOK_PROSE}
    ]},
}
check(
    "is_user_prose rejects PreToolUse hook additional context entry (ai-config#3914)",
    subject.is_user_prose(PRE_TOOL_USE_ENTRY),
    False,
)

# Harness meta shape (isMeta: True, no sourceToolUseID, no promptSource)
HARNESS_META_ENTRY = {
    "type": "user",
    "isMeta": True,
    "message": {"role": "user", "content": [
        {"type": "text", "text": HOOK_PROSE}
    ]},
}
check(
    "is_user_prose rejects harness meta entry without preamble (ai-config#3914)",
    subject.is_user_prose(HARNESS_META_ENTRY),
    False,
)

# End-to-end: a transcript containing only hook feedback does NOT arm the write guard
stop_hook_transcript = write_transcript([STOP_HOOK_FEEDBACK_ENTRY])
out = run_hook(stop_hook_transcript)
check(
    "Stop hook feedback quoting an issue does not arm the write guard (ai-config#3914)",
    warned(out),
    False,
)

# End-to-end retargeting check: user names issue #2282, fresh checks are performed,
# then another hook fires citing ucdavis/bcs#651. The session must NOT retarget
# to ucdavis/bcs#651 and must stay clean/silent for #2282!
RETARGET_PREVENTION_TRANSCRIPT = write_transcript([
    NAMING,
    tool("Bash", {"command": "gh issue view 2282"}, "v1"),
    result("title: foo\nstate: open\n", "v1"),
    FETCH,
    STOP_HOOK_FEEDBACK_ENTRY,
])
out = run_hook(RETARGET_PREVENTION_TRANSCRIPT)
check(
    "hook feedback does not retarget the session away from the user's issue (ai-config#3914)",
    warned(out),
    False,
)


# ---------------------------------------------------------------------------
# Mapping MCP spelling, GitLab, ls-remote; unrelated tools stay silent
# ---------------------------------------------------------------------------

mcp_view = tool(stems["view_mcp"], {"issue_number": 2282, "method": "get"}, "m1")
mcp_open = result('{"state": "OPEN"}', "m1")
mapped = write_transcript([NAMING, mcp_view, mcp_open, FETCH])
out = run_hook(mapped)
check(
    "VIEW_ISSUE MCP stem from tool-mappings.yml discharges the view half",
    warned(out),
    False,
)

glab = write_transcript([
    user("Implement https://gitlab.com/acme/proj/-/issues/44"),
    tool("Bash", {"command": "glab issue view 44"}, "g1"),
    result("State: open", "g1"),
    tool("Bash", {"command": "git ls-remote --heads origin main"}, "l1"),
])
out = run_hook(glab)
check("glab view + git ls-remote is silent", warned(out), False)

glab_show_closed = write_transcript([
    user("Implement https://gitlab.com/acme/proj/-/issues/44"),
    tool("Bash", {"command": "glab issue show 44"}, "g2"),
    result("closed • closed by @someone Aug 26, 2026", "g2"),
    tool("Bash", {"command": "git ls-remote --heads origin main"}, "l2"),
])
out = run_hook(glab_show_closed)
check("glab issue show discharges the view half", kind_of(out), "closed")

comments_only = write_transcript([
    NAMING,
    tool(
        stems["view_mcp"],
        {"issue_number": 2282, "method": "get_comments"},
        "c1",
    ),
    result('[{"body": "a comment"}]', "c1"),
    FETCH,
])
out = run_hook(comments_only)
check(
    "issue_read method=get_comments does not discharge VIEW_ISSUE",
    warned(out),
    True,
)

wrong_n = write_transcript([
    NAMING,
    tool("Bash", {"command": "gh issue view 99 --json state"}, "w1"),
    result('{"state":"OPEN"}', "w1"),
    FETCH,
])
out = run_hook(wrong_n)
check("view of a different issue number still warns", warned(out), True)

wrong_n_trailing_target = write_transcript([
    NAMING,
    tool(
        "Bash",
        {"command": "gh issue view 99  # this may also relate to 2282"},
        "w2",
    ),
    result('{"state":"OPEN"}', "w2"),
    FETCH,
])
out = run_hook(wrong_n_trailing_target)
check(
    "view of a wrong number with the target trailing on the line still warns",
    warned(out),
    True,
)

heredoc_tx = write_transcript([
    NAMING,
    tool("Bash", {
        "command": "cat <<'EOF' > notes.md\ngh issue view 2282\ngit fetch origin\nEOF",
    }),
])
out = run_hook(heredoc_tx)
check("heredoc quoting the checks does not discharge", warned(out), True)

out = run_hook(missing, tool_name="Bash")
check("Bash (not a write) stays silent even with an issue", warned(out), False)

out = run_hook(write_transcript([NAMING]), tool_name="Edit")
check("Edit is a write tool and warns", warned(out), True)

out = run_hook(write_transcript([NAMING]), tool_name="NotebookEdit")
check("NotebookEdit is a write tool and warns", warned(out), True)

out = run_hook(open_ok, tool_name="StrReplace")
check("Cursor StrReplace on a fresh-checked issue is silent", warned(out), False)

# ---------------------------------------------------------------------------
# Inside a subagent the agent's own transcript decides (ai-config#3026)
# ---------------------------------------------------------------------------

def with_subagent(parent, own):
    """A parent transcript with one subagent's file stored beside it."""
    path = write_transcript(parent)
    if own is not None:
        folder = os.path.join(path[:-len(".jsonl")], "subagents")
        os.makedirs(folder)
        os.replace(write_transcript(own), os.path.join(folder, "agent-a1.jsonl"))
    return path


BRIEF = user("Implement https://github.com/Morrison-Lab/ai-config/issues/3001")
VIEW_OWN = tool("Bash", {"command": "gh issue view 3001 --json state"}, "s1")
OPEN_OWN = result('{"state":"OPEN"}', "s1")

out = run_hook(with_subagent([NAMING], [BRIEF, VIEW_OWN, OPEN_OWN, FETCH]), agent_id="a1")
check("a subagent that checked its own issue is not asked about the parent's", warned(out), False)

out = run_hook(with_subagent([NAMING, VIEW, VIEW_OPEN, FETCH], [BRIEF]), agent_id="a1")
check("a subagent that checked nothing is warned, whatever the parent did", kind_of(out), "missing")
check("...about the issue its brief names", "#3001" in out.get("systemMessage", ""), True)

out = run_hook(with_subagent([NAMING], [user("Fix the typo in README.md")]), agent_id="a1")
check("a brief naming no issue is silent though the parent's request names one", warned(out), False)

out = run_hook(with_subagent([NAMING], None), agent_id="a1")
check("a subagent whose transcript cannot be found is silent", warned(out), False)

out = run_hook(with_subagent([NAMING], [BRIEF, VIEW_OWN, OPEN_OWN, FETCH]))
check("the same parent, with no agent_id, is still warned", warned(out), True)

# Fail open on a missing transcript rather than warning with no evidence.
out = run_hook("/no/such/transcript.jsonl")
check("missing transcript fails open (silent)", warned(out), False)

# Mutation-style: a warn payload must not look like a Stop-hook reason-only
# emit, which the harness discards.
missing_payload = run_hook(write_transcript([NAMING]))
check(
    "warn payload has no reason-without-decision",
    "reason" in missing_payload and "decision" not in missing_payload,
    False,
)


# Heredoc stripping & bounding tests (ai-config#2536)
check(
    "strip_heredocs removes normal heredoc body",
    subject.strip_heredocs("cat <<EOF > out.txt\ngh issue view 2282\nEOF\ngit fetch"),
    "cat  > out.txt\ngit fetch",
)
check(
    "strip_heredocs removes indented heredoc body",
    subject.strip_heredocs("cat <<- EOF\nbody\n  EOF\ngit fetch"),
    "cat \ngit fetch",
)
check(
    "strip_heredocs strips body of unterminated opener to EOF",
    subject.strip_heredocs("cat <<EOF > out.txt\nline1\nline2"),
    "cat  > out.txt\n",
)
check(
    "strip_heredocs preserves trailing content on terminator line",
    subject.strip_heredocs("cat <<EOF > out.txt\nbody line\nEOF; echo done\ngit fetch"),
    "cat  > out.txt\n; echo done\ngit fetch",
)
check(
    "command_views_issue sees issue view chained onto terminator line",
    subject.command_views_issue(
        "cat <<EOF > out.txt\nbody line\nEOF; gh issue view 2282\ngit fetch",
        issue,
        stems["view_cli"],
    ),
    True,
)
check(
    "strip_heredocs handles chained heredocs across terminator lines",
    subject.strip_heredocs(
        "cat <<EOF1 > a\nbody1\nEOF1; cat <<EOF2 > b\nbody2\nEOF2; echo done\ngit fetch"
    ),
    "cat  > a\n; cat  > b\n; echo done\ngit fetch",
)

# Performance test for unterminated openers (ai-config#2536)
# Benchmarks both single large command (800 openers) and 20-command 1.9MB scenario
import time

bad_cmd = "echo start\n" + "cat <<EOF\nhello\n" * 800 + "echo end\n"
t0 = time.perf_counter()
subject.strip_heredocs(bad_cmd)
elapsed = time.perf_counter() - t0
check("strip_heredocs on 800 unterminated openers runs in under 0.05s", elapsed < 0.05, True)

# Issue #2536 adversarial scenario: 20 commands of ~95KB (1.9MB total)
cmd_95k = "echo start\n" + "cat <<EOF\nhello\n" * 6000 + "echo end\n"
t0 = time.perf_counter()
for _ in range(20):
    subject.strip_heredocs(cmd_95k)
elapsed_total = time.perf_counter() - t0
check("strip_heredocs on 20x95KB (1.9MB) adversarial input runs in under 0.2s", elapsed_total < 0.2, True)

# ---------------------------------------------------------------------------
# One note per issue and check state (ai-config#6396)
# ---------------------------------------------------------------------------


def append(path, *entries):
    with open(path, "a", encoding="utf-8") as fh:
        for entry in entries:
            fh.write(json.dumps(entry) + "\n")


repeat = write_transcript([NAMING])
check("first edit gets the note", kind_of(run_hook(repeat)), "missing")
check("the next edit in the same state is silent", kind_of(run_hook(repeat)), "silent")
append(repeat, FETCH)
check("a fetch alone is a new state: one more note", kind_of(run_hook(repeat)), "missing")
check("and then silent again", kind_of(run_hook(repeat)), "silent")
append(repeat, VIEW, VIEW_CLOSED)
check("a closed issue still speaks", kind_of(run_hook(repeat)), "closed")
append(repeat, user("Now implement https://github.com/Morrison-Lab/ai-config/issues/9999"))
check("another issue gets its own note", warned(run_hook(repeat)), True)
check("another transcript gets its own note",
      kind_of(run_hook(write_transcript([NAMING]))), "missing")

if failures:
    sys.exit(f"{failures} failure(s)")
print("All tests passed.")

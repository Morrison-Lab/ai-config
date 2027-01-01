#!/usr/bin/env python3
"""Regression tests for no-unshipped-commit.py."""
import importlib.util
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

spec = importlib.util.spec_from_file_location("subject", sys.argv[1])
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)


def transcript(commands):
    handle, path = tempfile.mkstemp()
    with os.fdopen(handle, "w") as stream:
        for command in commands:
            record = {"type": "assistant", "message": {"content": [{
                "type": "tool_use", "name": "Bash", "input": {"command": command}
            }]}}
            stream.write(json.dumps(record) + "\n")
    return path


def timestamped_transcript(pairs):
    """Records carrying their own timestamps, written in the given FILE order.

    A context compaction replays earlier records, appending them below newer
    ones while they keep their original timestamps, so file order and time
    order disagree (`memories/claude-code-transcripts.md`).
    """
    handle, path = tempfile.mkstemp()
    with os.fdopen(handle, "w") as stream:
        for stamp, command in pairs:
            record = {"type": "assistant", "timestamp": stamp, "message": {"content": [{
                "type": "tool_use", "name": "Bash", "input": {"command": command}
            }]}}
            stream.write(json.dumps(record) + "\n")
    return path


def antigravity_transcript(commands, assistant_text=""):
    handle, path = tempfile.mkstemp()
    with os.fdopen(handle, "w") as stream:
        for command in commands:
            record = {
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": command}}],
            }
            stream.write(json.dumps(record) + "\n")
        if assistant_text:
            text_record = {
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "content": assistant_text,
            }
            stream.write(json.dumps(text_record) + "\n")
    return path


def openai_transcript(commands):
    handle, path = tempfile.mkstemp()
    with os.fdopen(handle, "w") as stream:
        for command in commands:
            record = {
                "role": "assistant",
                "tool_calls": [{
                    "type": "function",
                    "function": {"name": "execute_command", "arguments": json.dumps({"command": command})}
                }]
            }
            stream.write(json.dumps(record) + "\n")
    return path


unshipped = transcript(["git commit -m hook"])
pushed = transcript(["git commit -m hook", "git push origin branch"])
pr_opened = transcript(["git commit -m hook", "gh pr create --fill"])
multiline_unshipped = transcript(["git add -A\ngit commit -m hook"])
multiline_pushed = transcript(["git commit -m hook", "git add .\ngit push origin branch"])

antigravity_unshipped = antigravity_transcript(["git commit -m hook"])
antigravity_pushed = antigravity_transcript(["git commit -m hook", "git push origin branch"])
antigravity_text = antigravity_transcript(["git commit -m x"], assistant_text="Antigravity done.")
handle, antigravity_generic = tempfile.mkstemp()
with os.fdopen(handle, "w") as stream:
    stream.write(json.dumps({"source": "MODEL", "type": "GENERIC", "content": "tool stdout content"}) + "\n")

openai_unshipped = openai_transcript(["git commit -m hook"])
openai_pushed = openai_transcript(["git commit -m hook", "git push origin branch"])

# Test malformed line resilience
handle, malformed_path = tempfile.mkstemp()
with os.fdopen(handle, "w") as stream:
    stream.write("not valid json\n")
    stream.write(json.dumps({"type": "assistant", "message": {"content": [{
        "type": "tool_use", "name": "Bash", "input": {"command": "git commit -m x"}
    }]}}) + "\n")

# Test last_assistant_text
handle, text_path = tempfile.mkstemp()
with os.fdopen(handle, "w") as stream:
    stream.write(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": "git commit -m x"}},
        {"type": "text", "text": "Done with task."}
    ]}}) + "\n")

handle, reply_path = tempfile.mkstemp()
with os.fdopen(handle, "w") as stream:
    stream.write(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "text", "text": "internal narration nobody saw"},
        {"type": "tool_use", "name": "mcp__hearthbot__post_message", "input": {"text": "delivered reply text"}},
    ]}}) + "\n")


# --- ai-config#1806: a quoted example must not arm the guard -----------------
# A corpus about git workflow quotes git commands in issue and PR bodies
# constantly. The heredoc body is written to a file, so nothing in it runs.
QUOTED_EXAMPLE = """cat > /tmp/iss.md <<'EOF'
Its prescribed opening move:

```bash
git commit --allow-empty -m "start: <issue title> (refs #<N>)"
```
EOF
gh issue create --repo o/r --title x --body-file /tmp/iss.md"""

# The MIRROR case, and the reason the strip is scoped to file redirects: this
# heredoc really does execute, so it must still arm. A fix that blinded the
# guard here would trade a false positive for a hole -- the population-shrink
# trap of ai-config#1803.
EXECUTED_HEREDOC = """bash <<'EOF'
git commit -m real
EOF"""

# A quoted example followed later by a REAL commit must still arm, so the
# strip cannot swallow the rest of the command.
QUOTED_THEN_REAL = """cat > /tmp/n.md <<'EOF'
git commit -m quoted
EOF
git commit -m real"""

# A file-redirect heredoc whose body quotes a PUSH must not DISCHARGE either:
# the strip has to be symmetric, or quoting `git push` in an issue body would
# clear a genuinely pending commit.
QUOTED_PUSH_DOES_NOT_DISCHARGE = """cat > /tmp/n.md <<'EOF'
git push origin main
EOF
gh issue create --repo o/r --title x --body-file /tmp/n.md"""

quoted_example = transcript([QUOTED_EXAMPLE])
executed_heredoc = transcript([EXECUTED_HEREDOC])
quoted_then_real = transcript([QUOTED_THEN_REAL])
quoted_push = transcript(["git commit -m hook", QUOTED_PUSH_DOES_NOT_DISCHARGE])

# --- ai-config#1807 review round 1: two false NEGATIVES in the first fix ----
# Both let a real unpushed commit past the guard, which is strictly worse than
# the false positive being fixed: that one over-blocked, these under-block.

# A heredoc-start line can redirect AND still execute its body. Testing only
# for "a redirect somewhere on the line" classified these as data.
EXECUTED_WITH_FILE_REDIRECT = """bash <<'EOF' > /tmp/log
git commit -m real
EOF"""

# `2>&1` is fd duplication, not a file write at all.
EXECUTED_WITH_FD_DUP = """bash <<'EOF' 2>&1
git commit -m real
EOF"""

# bash terminates a plain `<<TAG` only on a line EQUAL to TAG. An indented
# decoy is body text to bash, but `.strip()` accepted it as a terminator,
# ending the strip early and exposing a quoted `git push` -- which then
# discharged a genuinely pending commit. The mirror of QUOTED_PUSH above.
INDENTED_DECOY_TERMINATOR = """cat > /tmp/n.md <<'EOF'
  EOF
git push origin main
EOF
gh issue create --repo o/r --title x --body-file /tmp/n.md"""

# `<<-TAG` strips leading TABS, so a tab-indented terminator is real.
TAB_TERMINATOR_IS_REAL = """cat > /tmp/n.md <<-'EOF'
git commit -m quoted
\tEOF"""

executed_redirect = transcript([EXECUTED_WITH_FILE_REDIRECT])
executed_fd_dup = transcript([EXECUTED_WITH_FD_DUP])
indented_decoy = transcript(["git commit -m hook", INDENTED_DECOY_TERMINATOR])
tab_terminator = transcript([TAB_TERMINATOR_IS_REAL])

# --- ai-config#1807 review round 2: the same class, one token to the right --
# WRITER and REDIRECT were matched against the WHOLE line, so a `cat`/`tee`
# or a redirect belonging to a DIFFERENT command in the same pipeline or list
# satisfied them. Both hide a real commit.
PIPED_TO_SHELL = """cat <<'EOF' | bash 2>&1
git commit -m real
EOF"""

SEPARATOR_THEN_SHELL = """cat notes.txt > /tmp/x; bash <<'EOF'
git commit -m real
EOF"""

# The positive side of the same scoping: a writer reached through `&&` is
# still a writer, so this must stay quoted rather than arming.
WRITER_AFTER_SEPARATOR = """cd /x && cat > /tmp/i.md <<'EOF'
git commit -m quoted
EOF"""

piped_to_shell = transcript([PIPED_TO_SHELL])
separator_then_shell = transcript([SEPARATOR_THEN_SHELL])
writer_after_separator = transcript([WRITER_AFTER_SEPARATOR])

# --- ai-config#1807 review round 3: a `<<<` HERESTRING is not a heredoc -----
# `HEREDOC_START.search()` could begin matching at the SECOND `<`, reading
# `cat <<< hello` as a heredoc tagged `hello`. A herestring has no body and no
# terminator, so the terminator search ran off the end and swallowed every
# remaining line -- unbounded trailing text, strictly worse than rounds 1-2,
# which lost one heredoc body each.
HERESTRING_BAREWORD = """cat <<< hello > /tmp/f
git commit -m real"""

HERESTRING_QUOTED = """cat <<< "literal" > /tmp/out
git commit -m real"""

herestring_bareword = transcript([HERESTRING_BAREWORD])
herestring_quoted = transcript([HERESTRING_QUOTED])

# --- ai-config#1963: `\b` treats the hyphen as a word boundary ---------------
# `git\s+commit\b` matched `git commit-tree`, git plumbing that writes a commit
# object and moves no ref -- so nothing is ever pushed, `pending` was never
# cleared, and every later Stop blocked on a fully-pushed branch. All three
# commands below are spelled out in one suite because the defect is exactly
# that the guard could not tell them apart.
COMMIT_TREE = 'git commit-tree "$tree" -p "$BASE" -m "synthetic"'
COMMIT_GRAPH = "git commit-graph write --reachable"
REAL_COMMIT = "git commit -m real"

# The mirror of the population-shrink trap: the lookahead must not blind the
# guard to a real commit sharing a command with plumbing. The `git commit-tree`
# here came from a `git merge-tree` negative control, which is the shape that
# produced the original report.
PLUMBING_THEN_REAL = 'git commit-tree "$t" -p "$b" -m x\ngit commit -m real'

# PUSH carries the same lookahead for symmetry. No hyphenated `git push-*`
# exists today, so this pins the mirror bug rather than a live one: a
# hypothetical sibling must not DISCHARGE a genuinely pending commit.
PUSH_SIBLING_DOES_NOT_DISCHARGE = "git push-mirror --all"

commit_tree = transcript([COMMIT_TREE])
commit_graph = transcript([COMMIT_GRAPH])
real_commit = transcript([REAL_COMMIT])
plumbing_then_real = transcript([PLUMBING_THEN_REAL])
push_sibling = transcript([REAL_COMMIT, PUSH_SIBLING_DOES_NOT_DISCHARGE])

# --- ai-config#2365 / #2395: an env-prefixed push must discharge -------------
# `ALLOW_UNREVIEWED_PUSH=1 git push` is the sibling pre-push guard's own
# documented override spelling; a session whose every push carries it was
# blocked on every Stop, and only a no-op plain push silenced it.
env_prefixed_push = transcript([
    "git commit -m hook",
    "ALLOW_UNREVIEWED_PUSH=1 git push origin HEAD",
])
env_prefixed_commit = transcript([
    "GIT_AUTHOR_DATE='2026-01-01T00:00:00' git commit -m hook",
])
two_env_push = transcript([
    "git commit -m hook",
    "A=1 B=2 git push origin HEAD",
])
# The discriminating anchor probe: `git push` IS present, preceded by an
# env-shaped token, but the whole thing sits mid-`echo` -- dropping the
# segment anchor from PUSH makes this discharge, so the case pins the
# anchor rather than merely restating the tolerance.
env_word_not_push = transcript([
    "git commit -m hook",
    "echo ALLOW_UNREVIEWED_PUSH=1 git push is the spelling",
])
# The anchor rewrite ((?:^|[;&|\n])\s* instead of (?:^|[;&|\n]\s*)) also
# admits leading whitespace before an unprefixed command -- deliberate, and
# pinned here so the widening is documented rather than incidental.
leading_ws_push = transcript([
    "git commit -m hook",
    "  git push origin HEAD",
])
env_prefixed_create = transcript([
    "git commit -m hook",
    "GH_TOKEN=x gh pr create --fill",
])

try:
    assert subject.pending_commit(unshipped) == "git commit -m hook"
    assert subject.pending_commit(pushed) is None
    assert subject.pending_commit(pr_opened) is None
    assert subject.pending_commit(multiline_unshipped) == "git add -A\ngit commit -m hook"
    assert subject.pending_commit(multiline_pushed) is None
    assert subject.pending_commit(malformed_path) == "git commit -m x"
    assert subject.last_assistant_text(text_path) == "Done with task."
    for path in (unshipped, text_path):  # a line that is JSON but no record (ai-config#5307)
        with open(path, encoding="utf-8") as fh:
            lines = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("null\n" + lines)
    assert subject.pending_commit(unshipped) == "git commit -m hook"
    assert subject.last_assistant_text(text_path) == "Done with task."
    assert subject.last_assistant_text(reply_path) == "delivered reply text"
    assert subject.pending_commit(quoted_example) is None, "a quoted example must not arm"
    assert subject.pending_commit(executed_heredoc) is not None, "an executed heredoc must still arm"
    assert subject.pending_commit(quoted_then_real) is not None, "a real commit after a quoted one must arm"
    assert subject.pending_commit(quoted_push) is not None, "a quoted push must not discharge"
    assert subject.pending_commit(env_prefixed_push) is None, \
        "an env-prefixed push must discharge (ai-config#2365/#2395)"
    assert subject.pending_commit(env_prefixed_commit) is not None, \
        "an env-prefixed commit must still arm"
    assert subject.pending_commit(two_env_push) is None, \
        "several env assignments before the push still discharge"
    assert subject.pending_commit(env_word_not_push) is not None, \
        "prose mentioning the env token mid-command is not a push"
    assert subject.pending_commit(leading_ws_push) is None, \
        "a leading-whitespace push still discharges (documented widening)"
    assert subject.pending_commit(env_prefixed_create) is None, \
        "an env-prefixed gh pr create discharges too (CREATE symmetry)"
    assert subject.pending_commit(executed_redirect) is not None, "bash <<EOF > file still executes"
    assert subject.pending_commit(executed_fd_dup) is not None, "2>&1 is not a file write"
    assert subject.pending_commit(indented_decoy) is not None, "an indented decoy is not a terminator"
    assert subject.pending_commit(tab_terminator) is None, "<<- strips leading tabs"
    assert subject.pending_commit(piped_to_shell) is not None, "a heredoc piped to a shell executes"
    assert subject.pending_commit(separator_then_shell) is not None, "another command's redirect is not this heredoc's"
    assert subject.pending_commit(writer_after_separator) is None, "a writer reached through && is still a writer"
    assert subject.pending_commit(herestring_bareword) is not None, "<<< is a herestring, not a heredoc"
    assert subject.pending_commit(herestring_quoted) is not None, "a quoted herestring operand is not a tag"
    assert subject.pending_commit(commit_tree) is None, "git commit-tree moves no ref, so it cannot arm"
    assert subject.pending_commit(commit_graph) is None, "git commit-graph write is not a commit"
    assert subject.pending_commit(real_commit) is not None, "a plain git commit must still arm"
    assert subject.pending_commit(plumbing_then_real) is not None, "plumbing must not hide a real commit beside it"
    assert subject.pending_commit(push_sibling) is not None, "a hyphenated push sibling must not discharge"
    assert subject.pending_commit(antigravity_unshipped) == "git commit -m hook", "antigravity unshipped commit must arm"
    assert subject.pending_commit(antigravity_pushed) is None, "antigravity push must discharge"
    assert subject.last_assistant_text(antigravity_text) == "Antigravity done."
    assert subject.last_assistant_text(antigravity_generic) == "", "Antigravity GENERIC tool result is not assistant prose"
    assert subject.pending_commit(openai_unshipped) == "git commit -m hook", "openai unshipped commit must arm"
    assert subject.pending_commit(openai_pushed) is None, "openai push must discharge"
finally:
    os.unlink(unshipped)
    os.unlink(pushed)
    os.unlink(pr_opened)
    os.unlink(multiline_unshipped)
    os.unlink(multiline_pushed)
    os.unlink(antigravity_unshipped)
    os.unlink(antigravity_pushed)
    os.unlink(antigravity_text)
    os.unlink(antigravity_generic)
    os.unlink(openai_unshipped)
    os.unlink(openai_pushed)
    os.unlink(malformed_path)
    os.unlink(text_path)
    os.unlink(reply_path)
    os.unlink(quoted_example)
    os.unlink(executed_heredoc)
    os.unlink(quoted_then_real)
    os.unlink(quoted_push)
    os.unlink(executed_redirect)
    os.unlink(executed_fd_dup)
    os.unlink(indented_decoy)
    os.unlink(tab_terminator)
    os.unlink(piped_to_shell)
    os.unlink(separator_then_shell)
    os.unlink(writer_after_separator)
    os.unlink(herestring_bareword)
    os.unlink(herestring_quoted)
    os.unlink(commit_tree)
    os.unlink(commit_graph)
    os.unlink(real_commit)
    os.unlink(plumbing_then_real)
    os.unlink(push_sibling)
    os.unlink(env_prefixed_push)
    os.unlink(env_prefixed_commit)
    os.unlink(two_env_push)
    os.unlink(env_word_not_push)
    os.unlink(leading_ws_push)
    os.unlink(env_prefixed_create)
print("PASS: an unshipped commit blocks, while push and PR creation discharge it")
print("PASS: a heredoc written to a file is quoted text; an executed heredoc still arms")
print("PASS: a redirect does not make a heredoc data, and only bash's own terminator ends one")
print("PASS: WRITER and REDIRECT are scoped to the segment that owns the heredoc")
print("PASS: a <<< herestring is not mistaken for a heredoc")
print("PASS: commit-tree and commit-graph are not commits, while a plain commit still arms")
print("PASS: an env-prefixed push discharges; an env-prefixed commit still arms")
print("PASS: Antigravity and OpenAI/Codex transcript records are recognized")


def antigravity_transcript(tool_calls):
    handle, path = tempfile.mkstemp()
    with os.fdopen(handle, "w") as stream:
        stream.write(json.dumps({"type": "PLANNER_RESPONSE", "tool_calls": tool_calls}) + "\n")
    return path

def combine_transcripts(paths):
    handle, outpath = tempfile.mkstemp()
    with os.fdopen(handle, "w") as out:
        for p in paths:
            with open(p, encoding="utf-8") as inc:
                out.write(inc.read())
    return outpath

ag_commit = antigravity_transcript([{"name": "run_command", "args": {"CommandLine": "git commit -m \"fix\""}}])
ag_commit_truncated = antigravity_transcript([{"name": "run_command", "args": {"CommandLine": "\"git commit -m \\\"fix\\\"\\n"}}])
ag_push = antigravity_transcript([{"name": "run_command", "args": {"CommandLine": "git push origin main"}}])

try:
    assert subject.pending_commit(ag_commit) == "git commit -m \"fix\""
    assert subject.pending_commit(ag_commit_truncated) == 'git commit -m "fix"\n'
    combined = combine_transcripts([ag_commit_truncated, ag_push])
    try:
        assert subject.pending_commit(combined) is None
    finally:
        os.unlink(combined)
finally:
    os.unlink(ag_commit)
    os.unlink(ag_commit_truncated)
    os.unlink(ag_push)

print("PASS: Antigravity PLANNER_RESPONSE parses and correctly discharges")


# --- ai-config#2727: the verdict comes from repository state ------------------
# The transcript scan reconstructed history, so a commit deliberately dropped
# on review advice -- `git reset --hard HEAD~1`, a rebase that drops it --
# left `pending` set forever with no commit left to push, and every later
# Stop blocked on a fully-pushed branch: three consecutive misfires in the
# measured session. The scan now only gates WHETHER to look (a real commit
# ran this session); `git rev-list --count @{u}..HEAD` answers. These cases
# need real repositories, because the question is one only git can answer.

import shutil
import subprocess


BASH_BIN = "bash"
if sys.platform == "win32":
    for _cand in [r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"]:
        if os.path.exists(_cand):
            BASH_BIN = _cand
            break
    _real_mkdtemp = tempfile.mkdtemp
    tempfile.mkdtemp = lambda *a, **kw: _real_mkdtemp(*a, **kw).replace(os.sep, "/")


def gitrepo(*steps):
    """A temp repo with `origin` pointing at a fresh bare remote.

    Global and system git config are cut off, so ambient `commit.gpgsign`
    or `core.hooksPath` cannot leak into the fixtures.
    """
    root = tempfile.mkdtemp()
    bare = tempfile.mkdtemp()
    env = dict(os.environ,
               GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
               GIT_TERMINAL_PROMPT="0")
    subprocess.run(["git", "init", "-q", "-b", "main", "--bare", bare], check=True, env=env)

    def run(cmd, cwd=None):
        result = subprocess.run(
            [BASH_BIN, "-c", cmd], cwd=cwd or root, capture_output=True,
            text=True, env=env)
        assert result.returncode == 0, f"{cmd!r} failed: {result.stderr}"

    run("git init -q -b main .")
    run("git config user.email t@t && git config user.name t")
    bare_clean = bare.replace(os.sep, "/")
    for step in steps:
        run(step.replace("BARE", bare_clean))
    return root, bare, run


BASE = "git commit --allow-empty -m base"
HOOK = "git commit --allow-empty -m hook"

dropped_root, dropped_bare, _ = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    HOOK,
    "git reset --hard HEAD~1",  # dropped on review advice
)
unpushed_root, unpushed_bare, _ = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    HOOK,
)
pushed_root, pushed_bare, _ = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    HOOK,
    "git push -q origin main",
)
no_upstream_root, _, _ = gitrepo(BASE, HOOK)
plain_push_root, plain_push_bare, _ = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q origin main",  # no -u, so no upstream is configured
)
scoped_root, scoped_bare, _ = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    "git commit --allow-empty -m human-wip",  # not this session's commit
)
behind_root, behind_bare, run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
)

# Advance origin/main beyond local HEAD from a second clone, then let the
# subject repo learn about it: the branch is strictly behind, never ahead.
# `-b main` is load-bearing: a bare repo's HEAD symref still points at git's
# compiled-in default branch, which the first push never created there, so a
# plain clone checks out an unborn branch and the later `push origin main`
# fails with `src refspec main does not match any` (caught by this PR's own
# CI). Cloning the known branch sidesteps the advertised HEAD entirely.
other = tempfile.mkdtemp()
clone_cmd = ("git clone -q -b main " + behind_bare.replace(os.sep, "/") + " ."
             " && git config user.email t@t && git config user.name t"
             " && git commit --allow-empty -m ahead && git push -q origin main")
subprocess.run([BASH_BIN, "-c", clone_cmd], cwd=other, check=True,
               env=dict(os.environ,
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
                        GIT_TERMINAL_PROMPT="0"))
run("git fetch -q origin")

no_commit = transcript(["echo hello", "git status"])
# Fresh fixtures: the `unshipped`/`pushed` paths defined above were unlinked
# by that block's finally, and a scan of a missing file reports no commit.
commit_only = transcript(["git commit -m hook"])
commit_and_push = transcript(["git commit -m hook", "git push origin main"])

# main() end-to-end harness: a private TMPDIR, so the sentinel the hook
# writes lands inside a directory this suite removes afterwards.
hook = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                    "no-unshipped-commit.py")
hook_tmp = tempfile.mkdtemp()
hook_env = dict(os.environ, TMPDIR=hook_tmp,
                GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")

def run_hook(payload):
    return subprocess.run(
        [sys.executable, hook], input=json.dumps(payload),
        capture_output=True, text=True, cwd=hook_tmp, env=hook_env)

try:
    # THE #2727 regression: the transcript shows a commit with no later push,
    # but the commit was dropped -- repository state says nothing is unshipped.
    assert subject.decide(dropped_root, commit_only) == "", \
        "a dropped commit must not block (ai-config#2727)"
    # An unpushed session commit blocks, naming the derived count.
    _reason = subject.decide(unpushed_root, commit_only)
    assert _reason and _reason.startswith("1 commit(s) on HEAD are not on its upstream"), _reason
    # A pushed session commit allows, as before.
    assert subject.decide(pushed_root, commit_and_push) == ""
    # No upstream and no discharge in sight: genuinely never pushed, still blocks.
    _reason = subject.decide(no_upstream_root, commit_only)
    assert _reason and "no upstream" in _reason, _reason
    # A plain push (no -u) leaves @{u} undefined but discharges via the transcript.
    assert subject.decide(plain_push_root, commit_and_push) == ""
    # Session scoping: unpushed commits this session never made are not its debt.
    assert subject.decide(scoped_root, no_commit) == "", \
        "a session that never committed is not blocked for pre-existing commits"
    # Repository state outranks the transcript: a push command that never
    # landed does not discharge.
    _reason = subject.decide(unpushed_root, commit_and_push)
    assert _reason and _reason.startswith("1 commit(s)"), _reason
    # Ahead-only semantics: a branch behind its upstream counts 0 ---
    # staleness is not unshippedness.
    assert subject.unpushed_count(behind_root) == 0
    assert subject.decide(behind_root, commit_only) == ""
    # main() end-to-end: the payload's cwd drives the verdict, and the
    # sentinel keys on the derived reason (fires once, skips the repeat).
    # Runs before the detach below, which un-defines this repo's upstream.
    # Paused (ai-config#3911): the same unpushed state, with the user's latest
    # prompt "pause", stays silent, so the session can end without a push.
    # Runs first, so the sentinel below has not yet been written.
    _paused = transcript(["git commit -m hook"])
    with open(_paused, "a", encoding="utf-8") as _fh:
        _fh.write(json.dumps({"type": "user", "message": {"content": "pause"}}) + "\n")
    assert run_hook({"transcript_path": _paused, "cwd": unpushed_root}).stdout.strip() == "", \
        "a paused session must not be asked to push (ai-config#3911)"
    os.unlink(_paused)
    _payload = {"transcript_path": commit_only, "cwd": unpushed_root}
    _out = run_hook(_payload)
    _block = json.loads(_out.stdout)
    assert _block["decision"] == "block", _out.stdout + _out.stderr
    assert _block["reason"].startswith("1 commit(s) on HEAD"), _out.stdout
    # Identical state: the sentinel suppresses the repeat.
    assert run_hook(_payload).stdout.strip() == "", "sentinel did not suppress"
    # A pushed state clears the verdict on the same transcript.
    assert run_hook({"transcript_path": commit_only, "cwd": pushed_root}).stdout.strip() == ""
    # No transcript_path: silent, whatever the repo state.
    assert run_hook({"cwd": unpushed_root}).stdout.strip() == ""
    # No remote at all: genuinely undefined, since there is nothing to fall
    # back to either (ai-config#3739's fix only fires when a remote exists).
    assert subject.unpushed_count(no_upstream_root) is None
    run("git checkout -q --detach HEAD", unpushed_root)
    # A detached HEAD has no upstream, but now falls back to the remote's
    # default branch (ai-config#3739): 1 commit sits ahead of origin/main.
    assert subject.unpushed_count(unpushed_root) == 1
    # No cwd in the payload: repository state is unknowable, so the verdict
    # falls back to the transcript scan (the old behaviour, both directions).
    _fallback = subject.decide("", commit_only)
    assert _fallback.endswith(subject.PUSH_REMEDY), _fallback
    assert "no later push or PR creation" in _fallback, _fallback
    assert subject.decide("", commit_and_push) == ""

    # --- ai-config#2737: multi-worktree and branch-switch unshipped detection -
    # A session commit made in another worktree (cross-checkout) or on a branch
    # since checked out away was previously invisible to the single cwd check.
    # decide() now inspects linked worktrees and switched local branches
    # touched in the session, ignoring abandoned/unrelated worktrees and branches.
    wt_root, wt_bare, wt_run = gitrepo(
        BASE,
        "git remote add origin BARE",
        "git push -q -u origin main",
    )
    wt2 = tempfile.mkdtemp()
    wt_run(f"git worktree add -q -b feat2 {wt2} main")
    wt_run("git push -q -u origin feat2", cwd=wt2)
    wt_run(HOOK, cwd=wt2)

    # An abandoned/leftover worktree from a prior session with unpushed commits
    abandoned_wt = tempfile.mkdtemp()
    wt_run(f"git worktree add -q -b abandoned {abandoned_wt} main")
    wt_run("git commit --allow-empty -m abandoned_commit", cwd=abandoned_wt)

    sw_root, sw_bare, sw_run = gitrepo(
        BASE,
        "git remote add origin BARE",
        "git push -q -u origin main",
        "git checkout -q -b feat-sw",
        "git push -q -u origin feat-sw",
        HOOK,
        "git checkout -q main",
    )

    sw_dropped_root, sw_dropped_bare, sw_dropped_run = gitrepo(
        BASE,
        "git remote add origin BARE",
        "git push -q -u origin main",
        "git checkout -q -b feat-drop",
        "git push -q -u origin feat-drop",
        HOOK,
        "git reset --hard HEAD~1",
        "git checkout -q main",
    )

    # Repository with an old, unrelated local branch holding unpushed commits
    unrelated_root, unrelated_bare, unrelated_run = gitrepo(
        BASE,
        "git remote add origin BARE",
        "git push -q -u origin main",
        "git checkout -q -b old-unrelated",
        "git push -q -u origin old-unrelated",
        HOOK,
        "git checkout -q main",
    )

    wt2_transcript = transcript([f"git worktree add -b feat2 {wt2} main", f"git -C {wt2} commit -m hook"])
    wt_clean_transcript = transcript(["git commit -m hook", "git push origin main"])
    sw_transcript = transcript(["git checkout -b feat-sw", "git commit -m hook", "git checkout main"])
    sw_dropped_transcript = transcript(["git checkout -b feat-drop", "git commit -m hook", "git checkout main"])
    unrelated_pushed_transcript = transcript(["git commit -m hook", "git push origin main"])

    try:
        # Cross-checkout: payload cwd is clean, but linked worktree wt2 was touched and has unpushed commit.
        _wt_reason = subject.decide(wt_root, wt2_transcript)
        assert _wt_reason and "worktree" in _wt_reason and "feat2" in _wt_reason, _wt_reason
        assert _wt_reason.startswith("1 commit(s) on worktree"), _wt_reason

        # An abandoned worktree not touched in this session must not block.
        assert subject.decide(wt_root, wt_clean_transcript) == "", \
            "an abandoned worktree not touched in the session must not block"

        # Pushing wt2 discharges the multi-worktree debt.
        wt_run("git push -q origin feat2", cwd=wt2)
        assert subject.decide(wt_root, wt2_transcript) == ""

        # Branch switch: payload cwd is on clean main, but feat-sw was touched and has unpushed commits.
        _sw_reason = subject.decide(sw_root, sw_transcript)
        assert _sw_reason and "branch 'feat-sw'" in _sw_reason, _sw_reason
        assert _sw_reason.startswith("1 commit(s) on branch 'feat-sw'"), _sw_reason

        # Dropped commit on switched branch: clean.
        assert subject.decide(sw_dropped_root, sw_dropped_transcript) == ""

        # Old unrelated branch with unpushed commits is ignored if session never touched it.
        assert subject.decide(unrelated_root, unrelated_pushed_transcript) == "", \
            "an old unrelated branch must not block a session that never touched it"

        # If current session has unpushed commits on HEAD, only HEAD is named, not the unrelated branch.
        _head_reason = subject.decide(unrelated_root, commit_only)
        assert "old-unrelated" not in _head_reason

        # Nested subdirectory cwd inside worktree correctly blocks when unpushed.
        wt_run(HOOK, cwd=wt_root)
        subdir = os.path.join(wt_root, "nested", "sub")
        os.makedirs(subdir, exist_ok=True)
        assert subject.decide(subdir, commit_only) != "", "cwd in nested subdirectory inside worktree must be recognized as relevant"

        # Touched ancestor directory (e.g. shared parent) must NOT falsely match an untouched sibling worktree.
        parent_dir = os.path.dirname(wt2)
        parent_transcript = transcript([f"cd {parent_dir}", "git commit -m hook", "git status"])
        try:
            assert subject.decide(wt_root, parent_transcript) != "", "wt_root unpushed should block"
            assert "wt2" not in subject.decide(wt_root, parent_transcript), "untouched sibling wt2 must not match via parent dir"
        finally:
            os.unlink(parent_transcript)
    finally:
        for _p in (wt_root, wt_bare, wt2, abandoned_wt, sw_root, sw_bare, sw_dropped_root, sw_dropped_bare,
                   unrelated_root, unrelated_bare):
            shutil.rmtree(_p, ignore_errors=True)
        for _p in (wt2_transcript, wt_clean_transcript, sw_transcript, sw_dropped_transcript, unrelated_pushed_transcript):
            os.unlink(_p)

    # --- ai-config#2422: another tool's dormant worktree is not this
    # session's debt. A leftover Antigravity/Cursor worktree whose PR has
    # already squash-merged still holds local commits no remote carries, and
    # a session cannot always safely delete it. Visiting one to read its
    # state used to make it relevant, so every Stop blocked on a debt this
    # session never incurred --- three consecutive firings in the measured
    # 2026-09-02 case. Relevance is now scoped to the calls that COMMITTED.
    dormant_root, dormant_bare, dormant_run = gitrepo(
        BASE,
        "git remote add origin BARE",
        "git push -q -u origin main",
    )
    # A dormant branch whose remote still exists: an ordinary ahead-by-one.
    dormant_wt = tempfile.mkdtemp()
    dormant_run(f"git worktree add -q -b agy-dormant {dormant_wt} main")
    dormant_run("git push -q -u origin agy-dormant", cwd=dormant_wt)
    dormant_run("git commit --allow-empty -m dormant-leftover", cwd=dormant_wt)
    # A dormant branch whose PR squash-merged and whose remote branch was
    # then deleted: `@{u}` no longer resolves, so the count is undefined and
    # the old code blocked via the pending-plus-undefined path instead.
    gone_wt = tempfile.mkdtemp()
    dormant_run(f"git worktree add -q -b agy-gone {gone_wt} main")
    dormant_run("git push -q -u origin agy-gone", cwd=gone_wt)
    dormant_run("git push -q origin --delete agy-gone", cwd=gone_wt)
    dormant_run("git commit --allow-empty -m gone-leftover", cwd=gone_wt)
    dormant_run("git fetch -q --prune origin", cwd=gone_wt)

    # A `cd` persists across tool calls, so a session that visits a dormant
    # worktree and then commits its own work `cd`s back first --- which is
    # what makes the visit stop counting.
    visit_only = transcript([
        f"cd {dormant_wt} && git status",
        f"git -C {gone_wt} log -1 --oneline",
        f"cd {dormant_root} && git commit -m hook",
        "git push origin main",
    ])
    visit_then_pending = transcript([
        f"cd {gone_wt} && git log -1 --oneline",
        f"cd {dormant_root} && git commit -m hook",
    ])
    commit_in_dormant = transcript([
        f"cd {dormant_wt} && git status",
        f"git -C {dormant_wt} commit -m hook",
    ])
    # The `cd` that persists: the commit call names no directory of its own,
    # so the shell's running directory is what attributes it. Dropping that
    # carry-forward silently disabled the linked-worktree scan for a commit
    # the session unambiguously made itself.
    cd_then_commit_later = transcript([
        f"cd {dormant_wt}",
        "git add -A",
        "git commit -m mine",
    ])
    # `git checkout -` switches back while naming no branch, so it has to
    # supersede the dormant branch rather than leave it standing.
    checkout_back = transcript([
        "git checkout agy-dormant && git log -1",
        "git checkout -",
        "git commit -m mine",
        "git push origin main",
    ])
    # The SAME-CALL spelling of the case above, which the multi-call fixture
    # cannot see: supersession has to read the text before the commit, not
    # only whole earlier calls, or the inspect-then-return route stays open
    # whenever it is written as one call. The directory half already read it
    # that way, so the two halves disagreed about a shape this corpus writes
    # routinely.
    checkout_back_same_call = transcript([
        "git checkout agy-dormant && git log -1",
        "git checkout - && git commit -m mine",
    ])
    # The whole round trip in ONE call. Supersession is decided by the LAST
    # head-moving command before the commit, not by all of them at once:
    # unioning every match let the named checkout outvote the `git checkout -`
    # that superseded it, so the branch the session only inspected claimed the
    # commit anyway --- ai-config#2422's own false block, spelled inline.
    checkout_back_whole_round_trip = transcript([
        "git checkout agy-dormant && git log -1 && git checkout - && git commit -m mine",
    ])
    # The same two head-moving commands in one EARLIER call, with the commit
    # in the next one. The carry has to fold in source order too, or the
    # inspected branch survives the return and is carried into the commit.
    checkout_back_two_moves_earlier = transcript([
        "git checkout agy-dormant && git log -1 && git checkout -",
        "git commit -m mine",
    ])
    # The `git checkout <base> && git pull --ff-only && git checkout -b <new>`
    # opening this corpus writes constantly. The shell ends on the new branch,
    # so the base must not be carried into the commit --- a base that happens
    # to sit ahead of its upstream would otherwise block every Stop in the
    # session over a branch nothing was committed on. `agy-dormant` stands in
    # for that ahead-of-upstream base, since this repo's `main` is pushed.
    base_then_new_branch = transcript([
        "git checkout agy-dormant && git pull --ff-only && git checkout -b fix-x",
        "git commit -m mine",
    ])
    # `git worktree add -b` creates the branch in a SECOND checkout and leaves
    # this shell's HEAD where it stood, so it must not displace the branch the
    # commit actually landed on --- doing so would fail open on a real
    # unshipped commit and name one the shell never entered in its place.
    worktree_add_b_keeps_branch = transcript([
        "git checkout agy-dormant && git log -1",
        f"git worktree add -b side {gone_wt}-side main && git commit -m mine",
    ])
    # The other direction on that axis, and the conductor shape this corpus
    # writes constantly: a session that creates subagent worktrees and then
    # commits its OWN work. Contributing each created name additively made it
    # permanent, since only a later head-moving switch removes one, so any
    # subagent's unpushed commit blocked this session's every Stop --- a debt
    # it never incurred. Two adds, because one is indistinguishable from a
    # carry that happens to match nothing.
    worktree_adds_then_own_commit = transcript([
        f"git worktree add -b agy-dormant {dormant_wt} main",
        f"git worktree add -b agy-gone {gone_wt} main",
        "git commit -m mine",
    ])
    # The SAME-CALL spelling of that shape, which the multi-call fixture
    # cannot see: the created branch and its checkout sit in the very call
    # that commits, so the call's own text is what a false attribution reads.
    # An additive branch source blocked here on a checkout the shell never
    # entered, and the two spellings have to agree.
    worktree_add_then_own_commit_same_call = transcript([
        f"git worktree add -b agy-dormant {dormant_wt} main && git commit -m mine",
    ])
    # The positive control on the same axis: entering the created checkout is
    # what attributes a commit to it, and the directory axis is what sees
    # that. Dropping the branch contribution must not cost this block.
    worktree_add_then_cd_in = transcript([
        f"git worktree add -b agy-dormant {dormant_wt} main && cd {dormant_wt} && git commit -m mine",
    ])
    # `git branch` names a branch without switching to it, so a commit that
    # follows one lands wherever the shell already stood. Reading these as
    # switches made `git branch -d agy-dormant` --- the cleanup a
    # squash-merged leftover invites --- claim the next commit, and a delete
    # git refuses as unmerged left the session blocked on a branch it never
    # committed on.
    branch_delete_attributes_nothing = transcript([
        "git branch -d agy-dormant",
        "git commit -m mine",
    ])
    branch_contains_attributes_nothing = transcript([
        "git branch --contains agy-dormant",
        "git commit -m mine",
    ])
    # The other direction on the same axis: `git branch` moves HEAD nowhere,
    # so it must not CLEAR a genuinely carried branch either.
    branch_subcommand_keeps_branch = transcript([
        "git checkout agy-dormant && git log -1",
        "git branch -d some-other",
        "git commit -m mine",
    ])
    # A call can commit, move, and commit again. Attributing only the first
    # match left the second unclaimed, so an unshipped commit went unreported
    # and the Stop was allowed --- fail-open, and invisible to every fixture
    # that puts one commit in a call.
    two_commits_one_call = transcript([
        f"cd {dormant_root} && git commit -m mine && cd {dormant_wt} && git commit -m mine",
    ])
    # A `cd` AFTER the commit in the same call names where the shell ends up,
    # never where it stood when the commit ran. Attributing the commit to it
    # is the same false attribution to a merely-visited directory that the
    # whole of ai-config#2422 is about.
    commit_then_cd_away = transcript([
        f"cd {dormant_root}",
        f"git commit -m mine && cd {dormant_wt}",
    ])
    # `git checkout -p` stages hunks and switches nothing, and
    # `git worktree add <path> <branch>` creates a second checkout while
    # leaving this one where it stood. Neither may clear the carried branch:
    # doing so drops the switched-branch detection of ai-config#2737.
    patch_mode_keeps_branch = transcript([
        "git checkout agy-dormant && git log -1",
        "git checkout -p",
        "git commit -m mine",
    ])
    worktree_add_keeps_branch = transcript([
        "git checkout agy-dormant && git log -1",
        f"git worktree add {gone_wt}-extra main",
        "git commit -m mine",
    ])
    # `git checkout-index` is plumbing that copies files out of the index and
    # moves HEAD nowhere --- the hyphenated-sibling trap this file already
    # records for `git commit-tree`, now on the switch side.
    checkout_index_keeps_branch = transcript([
        "git checkout agy-dormant && git log -1",
        "git checkout-index -a -f",
        "git commit -m mine",
    ])
    # A bare `cd` goes home, `pushd` moves, and `popd` moves somewhere this
    # scan cannot name. All three leave the dormant worktree behind, and none
    # of them names a directory the way `cd <dir>` does.
    bare_cd_moves_home = transcript([
        f"cd {dormant_wt}",
        "cd",
        "git commit -m mine",
    ])
    pushd_supersedes = transcript([
        f"cd {dormant_wt}",
        f"pushd {dormant_root}",
        "git commit -m mine",
    ])
    popd_supersedes = transcript([
        f"cd {dormant_wt}",
        "popd",
        "git commit -m mine",
    ])
    # A `cd` inside `( ... )` moves the SUBSHELL and dies with it, so the
    # parent shell never left. `(cd <other-worktree> && git status)` is the
    # routine way to read another checkout without leaving your own, and
    # reading it as a move let a merely-visited dormant worktree claim a
    # commit made later somewhere else.
    subshell_cd = transcript([
        f"(cd {dormant_wt} && git status)",
        "git commit -m mine",
    ])
    subshell_cd_semicolon = transcript([
        f"( cd {dormant_wt}; git log -1 )",
        "git commit -m mine",
    ])
    # Negative control on the same axis: a `cd` OUTSIDE the parens still
    # moves the shell, so the subshell skip narrowed the tracking rather
    # than disabling it. The shell ends up in the dormant worktree here, and
    # the commit that follows genuinely lands there.
    subshell_beside_real_cd = transcript([
        f"cd {dormant_wt} && (cd {dormant_root} && git status)",
        "git commit -m mine",
    ])
    # The other half of the same axis: a commit that shares the subshell
    # really did run in the directory the subshell moved to, so it is
    # attributed there rather than dying with the parens. Skipping every
    # `cd` above depth 0 answered only the parent-shell half and left this
    # commit attributed to no directory at all, so an unshipped commit made
    # in another checkout via the one-liner went unreported.
    subshell_commit_inside = transcript([
        f"(cd {dormant_wt} && git add -A && git commit -m mine)",
    ])
    # Two SIBLING subshells share a nesting depth and share nothing else: the
    # first one's `cd` dies at its own `)`, so the second opens from the
    # parent shell and the commit inside it lands where the parent stood.
    # Keying the directory on depth alone carried the visited worktree
    # across the boundary and blocked the Stop for a commit made elsewhere,
    # which is ai-config#2422's own false-block failure respelt.
    sibling_subshell_commit = transcript([
        f"(cd {dormant_wt} && git status) && (git add -A && git commit -m mine)",
    ])
    # A recorded call can be TRUNCATED mid-subshell, leaving the `(` unclosed
    # --- `unwrap_command` exists for exactly that text. The parent shell
    # still never entered the parens, so the carry between calls must read
    # the caller's own shell rather than the subshell the text stopped in.
    truncated_subshell_cd = transcript([
        f"(cd {dormant_wt} && git log --oneline -5",
        "git commit -m mine",
    ])
    # `git checkout [<tree-ish>] -- <paths>` restores files and moves HEAD
    # nowhere, so it must not clear the carried branch --- reading the
    # pathspec as a branch name replaced `agy-dormant` with `README.md` and
    # lost the switched-branch attribution of ai-config#2737.
    pathspec_keeps_branch = transcript([
        "git checkout agy-dormant && git log -1",
        "git checkout -- README.md",
        "git commit -m mine",
    ])
    treeish_pathspec_keeps_branch = transcript([
        "git checkout agy-dormant && git log -1",
        "git checkout main -- README.md",
        "git commit -m mine",
    ])
    # The `--`-less form is NOT decidable from the command text: git resolves
    # it as a ref when one exists and as a path otherwise, and both spellings
    # are legal branch names. It reads as a switch, which clears the carried
    # branch and names one no worktree holds, so the guard falls silent
    # rather than blocking --- the direction ai-config#2422 requires.
    bare_path_checkout_falls_open = transcript([
        "git checkout agy-dormant && git log -1",
        "git checkout README.md",
        "git commit -m mine",
    ])
    # A `git -C` AFTER the commit reads another repository without running
    # the commit there --- the `cd`-after-the-commit misattribution spelled
    # with a different flag.
    commit_then_git_c_away = transcript([
        f"cd {dormant_root}",
        f"git commit -m mine && git -C {dormant_wt} log -1",
    ])
    # And a `git -C` BEFORE it, in the same call, is the inspect-then-commit
    # shape: the commit still runs where the shell stood.
    git_c_before_commit = transcript([
        f"cd {dormant_root}",
        f"git -C {dormant_wt} log -1 && git commit -m mine",
    ])
    # A compaction replays the first record below the second, carrying its
    # original timestamp, so the last `cd` IN FILE ORDER is one the session
    # left minutes earlier. Sorting by each record's own timestamp is what
    # keeps the commit attributed to where the shell actually stood.
    replay_commands = [
        f"cd {dormant_wt} && git status",
        f"cd {dormant_root}",
        f"cd {dormant_wt} && git status",
        "git commit -m mine",
    ]
    replayed_cd = timestamped_transcript(list(zip(
        ["2026-09-03T10:00:00.000Z", "2026-09-03T10:01:00.000Z",
         "2026-09-03T10:00:00.000Z", "2026-09-03T10:02:00.000Z"],
        replay_commands)))
    unstamped_replay = transcript(replay_commands)
    try:
        # Reading a dormant foreign worktree is not committing in it.
        assert subject.decide(dormant_root, visit_only) == "", "a dormant foreign worktree the session only visited must not block (ai-config#2422)"
        # The same holds when the transcript still carries a pending commit
        # and the visited worktree's upstream is gone, which is the shape the
        # undefined-count branch of decide() reports on.
        assert subject.decide(dormant_root, visit_then_pending) == "", "a visited squash-merged worktree must not block via the undefined-count path (ai-config#2422)"
        # Negative control: committing in that same worktree still blocks, so
        # the scoping narrowed the check rather than disabling it.
        _d_reason = subject.decide(dormant_root, commit_in_dormant)
        assert "agy-dormant" in _d_reason, _d_reason
        assert _d_reason.startswith("1 commit(s) on worktree"), _d_reason
        # Negative control: a `cd` in an EARLIER call still attributes the
        # commit, so the narrowing did not blind the worktree scan.
        _cd_reason = subject.decide(dormant_root, cd_then_commit_later)
        assert "agy-dormant" in _cd_reason, _cd_reason
        assert _cd_reason.startswith("1 commit(s) on worktree"), _cd_reason
        # Inspecting a dormant branch and switching back with `git checkout -`
        # leaves it unattributed, the branch-side twin of the `cd` route.
        assert subject.decide(dormant_root, checkout_back) == "", \
            "a dormant branch switched away from with `git checkout -` must not block (ai-config#2422)"
        # The same, written as one call: supersession reads the text before
        # the commit, not only whole earlier calls.
        assert subject.decide(dormant_root, checkout_back_same_call) == "", \
            "`git checkout - && git commit` must supersede the inspected branch (ai-config#2422)"
        # `git worktree add -b` creates a branch in a SECOND checkout and
        # contributes NOTHING to the carry, in either position: it neither
        # names a branch a commit beside it lands on nor clears the one the
        # shell is actually standing on. Asserted directly because a `decide`
        # fixture cannot separate "contributed nothing" from "contributed a
        # name that happened to match no worktree".
        assert subject.branches_after(
            "git worktree add -b side /tmp/s main",
            {"feature"}) == {"feature"}, "an add names a branch in another checkout, not this one"
        assert subject.branches_after(
            "git checkout - && git worktree add -b side /tmp/s main",
            {"feature"}) == set(), "an add after a clearing switch adds nothing back"
        # The whole round trip in one call, and the same two moves in one
        # earlier call: the LAST move before the commit decides, so the
        # inspected branch is superseded in both spellings.
        for _name, _t in (("one call", checkout_back_whole_round_trip),
                          ("two moves, earlier call", checkout_back_two_moves_earlier)):
            assert subject.decide(dormant_root, _t) == "", \
                f"`git checkout -` must supersede an earlier named checkout ({_name}, ai-config#2422)"
        # A base branch checked out, pulled, and then left for a new branch is
        # not the branch the commit lands on.
        assert subject.decide(dormant_root, base_then_new_branch) == "", \
            "a base branch left for a new one must not claim the commit (ai-config#2422)"
        # A `git worktree add -b` in the committing call must not displace the
        # branch the commit landed on.
        _wtb_reason = subject.decide(dormant_root, worktree_add_b_keeps_branch)
        assert "agy-dormant" in _wtb_reason, _wtb_reason
        # Nor may it claim a commit for the checkout it created: the shell
        # never entered it, so this session owes nothing there.
        assert subject.decide(dormant_root, worktree_adds_then_own_commit) == "", \
            "created subagent worktrees must not claim this session's own commit (ai-config#2422)"
        assert subject.decide(dormant_root, worktree_add_then_own_commit_same_call) == "", \
            "the same-call spelling must not claim it either (ai-config#2422)"
        # Negative control: a `cd` into the created checkout still attributes
        # the commit to it, so the narrowing did not disable the block.
        _wtcd_reason = subject.decide(dormant_root, worktree_add_then_cd_in)
        assert "agy-dormant" in _wtcd_reason, _wtcd_reason
        assert _wtcd_reason.startswith("1 commit(s) on worktree"), _wtcd_reason
        # `git branch` names a branch without moving HEAD, so no commit may
        # be attributed to one it merely mentions.
        for _name, _t in (("git branch -d", branch_delete_attributes_nothing),
                          ("git branch --contains", branch_contains_attributes_nothing)):
            assert subject.decide(dormant_root, _t) == "", \
                f"`{_name}` names a branch without committing on it (ai-config#2422)"
        # Negative control on that axis: it must not clear a carried branch
        # either, or the switched-branch attribution of ai-config#2737 is lost.
        _b_reason = subject.decide(dormant_root, branch_subcommand_keeps_branch)
        assert "agy-dormant" in _b_reason, _b_reason
        # Every commit in a call is attributed, not only the first.
        _two_reason = subject.decide(dormant_root, two_commits_one_call)
        assert "agy-dormant" in _two_reason, _two_reason
        assert _two_reason.startswith("1 commit(s) on worktree"), _two_reason
        # A `cd` after the commit in the same call attributes nothing.
        assert subject.decide(dormant_root, commit_then_cd_away) == "", \
            "a `cd` AFTER the commit must not attribute the commit to where the shell ended up (ai-config#2422)"
        # Negative controls on the branch axis: neither a patch-mode checkout
        # nor a `git worktree add` moves HEAD, so the carried branch stands.
        for _name, _t in (("git checkout -p", patch_mode_keeps_branch),
                          ("git worktree add", worktree_add_keeps_branch),
                          ("git checkout-index", checkout_index_keeps_branch)):
            _reason = subject.decide(dormant_root, _t)
            assert "agy-dormant" in _reason, f"{_name}: {_reason}"
        # Bare `cd`, `pushd` and `popd` all move the shell off the dormant
        # worktree while naming it nowhere.
        for _name, _t in (("cd", bare_cd_moves_home), ("pushd", pushd_supersedes),
                          ("popd", popd_supersedes)):
            assert subject.decide(dormant_root, _t) == "", \
                f"`{_name}` must supersede the visited worktree (ai-config#2422)"
        # A subshell `cd` never moves the parent shell, in either spelling.
        for _name, _t in (("&&", subshell_cd), (";", subshell_cd_semicolon)):
            assert subject.decide(dormant_root, _t) == "", \
                f"a subshell `cd` ({_name}) must not claim a later commit (ai-config#2422)"
        # Negative control: the `cd` outside the parens still moves the shell,
        # so the commit beside it is still attributed to where it landed.
        _sb_reason = subject.decide(dormant_root, subshell_beside_real_cd)
        assert "agy-dormant" in _sb_reason, _sb_reason
        # And a commit INSIDE the parens is attributed to the subshell's own
        # directory rather than lost with it.
        _si_reason = subject.decide(dormant_root, subshell_commit_inside)
        assert "agy-dormant" in _si_reason, _si_reason
        # A commit in the NEXT subshell along did not run in the one before
        # it, however equal their nesting depths.
        assert subject.decide(dormant_root, sibling_subshell_commit) == "", \
            "a sibling subshell must not inherit the previous one's `cd` (ai-config#2422)"
        # An unclosed `(` leaves the text ending inside the subshell, which
        # the parent shell never entered.
        assert subject.decide(dormant_root, truncated_subshell_cd) == "", \
            "a truncated subshell `cd` must not claim a later commit (ai-config#2422)"
        # A pathspec checkout moves HEAD nowhere, so the carried branch stands.
        for _name, _t in (("git checkout -- <path>", pathspec_keeps_branch),
                          ("git checkout <tree-ish> -- <path>", treeish_pathspec_keeps_branch)):
            _reason = subject.decide(dormant_root, _t)
            assert "agy-dormant" in _reason, f"{_name}: {_reason}"
        # The undecidable `--`-less form falls open rather than blocking.
        assert subject.decide(dormant_root, bare_path_checkout_falls_open) == "", \
            "an undecidable `git checkout <path>` must fall open, not block (ai-config#2422)"
        # A `git -C` after the commit, and one before it in the same call,
        # each name a repository the commit did not run in.
        for _name, _t in (("after", commit_then_git_c_away),
                          ("before", git_c_before_commit)):
            assert subject.decide(dormant_root, _t) == "", \
                f"a `git -C` {_name} the commit must not attribute it (ai-config#2422)"
        # File order is not time order after a compaction replay.
        assert subject.decide(dormant_root, replayed_cd) == "", \
            "a replayed `cd` carrying an older timestamp must not claim a later commit"
        # Negative control: the same commands with no timestamps have no total
        # order to impose, so file order stands and the replayed `cd` does
        # claim the commit --- which is what the sort above is fixing.
        _u_reason = subject.decide(dormant_root, unstamped_replay)
        assert "agy-dormant" in _u_reason, _u_reason
    finally:
        for _p in (dormant_root, dormant_bare, dormant_wt, gone_wt):
            shutil.rmtree(_p, ignore_errors=True)
        shutil.rmtree(f"{gone_wt}-extra", ignore_errors=True)
        shutil.rmtree(f"{gone_wt}-side", ignore_errors=True)
        for _p in (visit_only, visit_then_pending, commit_in_dormant,
                   cd_then_commit_later, checkout_back,
                   checkout_back_same_call,
                   checkout_back_whole_round_trip,
                   checkout_back_two_moves_earlier, base_then_new_branch,
                   worktree_add_b_keeps_branch,
                   branch_delete_attributes_nothing,
                   branch_contains_attributes_nothing,
                   branch_subcommand_keeps_branch, two_commits_one_call,
                   commit_then_cd_away,
                   patch_mode_keeps_branch, worktree_add_keeps_branch,
                   checkout_index_keeps_branch,
                   bare_cd_moves_home, pushd_supersedes, popd_supersedes,
                   subshell_cd, subshell_cd_semicolon, subshell_beside_real_cd,
                   subshell_commit_inside, sibling_subshell_commit,
                   pathspec_keeps_branch, treeish_pathspec_keeps_branch,
                   bare_path_checkout_falls_open,
                   commit_then_git_c_away, git_c_before_commit,
                   replayed_cd, unstamped_replay):
            os.unlink(_p)
finally:
    for _root in (dropped_root, unpushed_root, pushed_root, no_upstream_root,
                  plain_push_root, scoped_root, behind_root, other,
                  dropped_bare, unpushed_bare, pushed_bare, plain_push_bare,
                  scoped_bare, behind_bare):
        shutil.rmtree(_root, ignore_errors=True)
    for _path in (no_commit, commit_only, commit_and_push):
        os.unlink(_path)
    shutil.rmtree(hook_tmp, ignore_errors=True)

# --- ai-config#3739: no-upstream/detached-HEAD fallback, and a sentinel that
# no longer keys on the reply's own wording -------------------------------
noupstream_root, noupstream_bare, noupstream_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
)
noupstream_run("git checkout -q --detach HEAD")

feature_root, feature_bare, feature_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    "git checkout -q -b feature",  # no upstream for feature
)

reworded_root, reworded_bare, reworded_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    HOOK,  # one unshipped commit
)

commit_only_3739 = transcript(["git commit -m hook"])


def write_transcript_with_reply(path, reply_text):
    """(Re)write `path` with a commit plus a trailing reply of `reply_text`.

    Writing to a FIXED path (rather than a fresh tempfile per call) is the
    point: the transcript_path, the derived reason, and the repo state all
    stay identical across two calls, and only the reply's wording changes.
    """
    with open(path, "w", encoding="utf-8") as stream:
        stream.write(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash",
             "input": {"command": "git commit -m hook"}}]}}) + "\n")
        stream.write(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "text", "text": reply_text}]}}) + "\n")


hook_tmp2 = tempfile.mkdtemp()
hook_env2 = dict(os.environ, TMPDIR=hook_tmp2,
                 GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")


def run_hook2(payload):
    return subprocess.run(
        [sys.executable, hook], input=json.dumps(payload),
        capture_output=True, text=True, cwd=hook_tmp2, env=hook_env2)


try:
    # Detached HEAD exactly at origin/main, clean tree: nothing to ship, so
    # the no-upstream fallback must not block.
    assert subject.decide(noupstream_root, commit_only_3739) == "", \
        "a detached HEAD sitting exactly on origin/main must not block (ai-config#3739)"
    assert subject.unpushed_count(noupstream_root) == 0

    noupstream_run("git commit --allow-empty -q -m extra")
    _reason = subject.decide(noupstream_root, commit_only_3739)
    assert _reason and _reason.startswith("1 commit(s) on HEAD are not on its upstream"), _reason
    assert subject.unpushed_count(noupstream_root) == 1

    # A branch with no upstream at all (never pushed), sitting exactly on the
    # remote's default branch: zero commits beyond it, so no block.
    assert subject.decide(feature_root, commit_only_3739) == "", \
        "a no-upstream branch with nothing beyond origin/main must not block"
    assert subject.unpushed_count(feature_root) == 0

    # The sentinel used to key on sha256(path + reason + last_assistant_text
    # (path)); a differently-worded reply produced a fresh key every time, so
    # an unchanged unshipped state re-blocked on every Stop. The transcript
    # path, the reason, and the repo state all stay IDENTICAL across the two
    # calls below -- only the trailing reply text differs -- and the second
    # call must now be suppressed.
    _reply_handle, _reply_path = tempfile.mkstemp()
    os.close(_reply_handle)
    write_transcript_with_reply(_reply_path, "First reply, worded one way.")
    _payload = {"transcript_path": _reply_path, "cwd": reworded_root}
    _first = run_hook2(_payload)
    _block = json.loads(_first.stdout)
    assert _block["decision"] == "block", _first.stdout + _first.stderr
    assert _block["reason"].startswith("1 commit(s) on HEAD"), _first.stdout

    write_transcript_with_reply(_reply_path, "A completely different reply.")
    _second = run_hook2(_payload)
    assert _second.stdout.strip() == "", \
        "a differently-worded reply over an unchanged state must not re-block: " + _second.stdout

    # #4010 review: push the reported commit, then make a NEW one at the same
    # count. The reason text is identical ("1 commit(s) on HEAD ..."), so only
    # the commit fingerprint in the key can make this block again.
    reworded_run("git push -q origin HEAD")
    assert run_hook2(_payload).stdout.strip() == "", "a fully pushed state must not block"
    reworded_run("git commit --allow-empty -q -m second-unshipped")
    _third = run_hook2(_payload)
    assert _third.stdout.strip(), \
        "a new unshipped commit at the same count must block again, but the hook was silent"
    assert json.loads(_third.stdout)["decision"] == "block", \
        "a new unshipped commit at the same count must block again: " + _third.stdout
finally:
    for _root in (noupstream_root, noupstream_bare, feature_root, feature_bare,
                  reworded_root, reworded_bare):
        shutil.rmtree(_root, ignore_errors=True)
    os.unlink(commit_only_3739)
    if os.path.exists(_reply_path):
        os.unlink(_reply_path)
    shutil.rmtree(hook_tmp2, ignore_errors=True)

print("PASS: no-upstream and detached-HEAD fall back to the remote's default branch (ai-config#3739)")
print("PASS: the sentinel no longer keys on the reply's own wording, so an unchanged state stays suppressed (ai-config#3739)")

# Verify that hooks/no-unshipped-commit.py's fallback constants stay in sync with scripts/lib/git_cmd.py
lib_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if lib_dir not in sys.path:
    sys.path.insert(0, lib_dir)
import git_cmd  # noqa: E402

# Read raw hook text to extract inline fallback values before import overwrite
with open(sys.argv[1], "r", encoding="utf-8") as f:
    hook_code = f.read()

# Assert inline fallback definitions match git_cmd definitions
import re  # noqa: E402
m_env = re.search(r'_ENV = r"([^"]+)"', hook_code)
assert m_env and m_env.group(1) == r"(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*", "fallback _ENV drifted"
assert git_cmd._ENV == r"(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"

m_flags = re.search(r'_GIT_FLAGS = \(\s*(.*?)\s*\n\)', hook_code, re.DOTALL)
assert m_flags, "could not parse fallback _GIT_FLAGS"
# Extract and concatenate all raw strings within _GIT_FLAGS definition
hook_git_flags = "".join(re.findall(r'r"([^"]+)"', m_flags.group(1)))
git_cmd_flags = git_cmd._GIT_FLAGS
assert hook_git_flags == git_cmd_flags, f"fallback _GIT_FLAGS drifted: {hook_git_flags} != {git_cmd_flags}"

# Test fallback exception branch logs warning to stderr on import failure
import subprocess  # noqa: E402
hook_abs = os.path.realpath(sys.argv[1])
proc = subprocess.run(
    [sys.executable, "-c",
     f"import sys; sys.modules['git_cmd'] = None; "
     f"g = {{'__file__': {repr(hook_abs)}}}; "
     f"exec(compile(open({repr(hook_abs)}).read(), {repr(hook_abs)}, 'exec'), g)"],
    input="",
    stderr=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)
assert "cannot load scripts/lib/git_cmd.py" in proc.stderr, f"expected warning on stderr, got: {proc.stderr}"
assert "using fallback regexes" in proc.stderr, f"expected 'using fallback regexes' on stderr, got: {proc.stderr}"
assert "import of git_cmd halted" in proc.stderr, f"expected import error in stderr, got: {proc.stderr}"

print("PASS: a dropped commit no longer blocks, while unpushed work still does (ai-config#2727)")
print("PASS: the derived count names itself, and state outranks a transcript discharge")
print("PASS: no-upstream falls back to the transcript, and staleness is not unshippedness")
print("PASS: without a cwd the verdict falls back to the transcript scan")
print("PASS: main() blocks on the payload cwd's state once, then the sentinel holds")
print("PASS: multi-worktree cross-checkout and branch-switch unpushed commits block accurately (ai-config#2737)")
print("PASS: another tool's dormant worktree blocks only when this session committed in it (ai-config#2422)")
print("PASS: fallback regexes in hook match scripts/lib/git_cmd.py and stderr diagnostic logs on failure")

# --- ai-config#4109: pre-push review in flight suppresses unpushed commit block ---
rev_root, rev_bare, rev_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    "git checkout -q -b feat-rev",
    "git commit --allow-empty -m 'unpushed commit'",
)
rev_head = subject._rev_parse(rev_root, "HEAD")
assert rev_head is not None
assert subject.unpushed_count(rev_root) == 1

# Case 1: Plain transcript with unpushed commit -> decide blocks
plain_ts = transcript(["git commit -m 'unpushed commit'"])
assert subject.is_pre_push_review_in_flight(rev_root, plain_ts) is False
reason = subject.decide(rev_root, plain_ts)
assert "1 commit(s) on HEAD are not on its upstream" in reason, reason

# Case 2: Reviewer dispatched in background (async launch stub), no verdict yet
# -> is_pre_push_review_in_flight is True, decide() returns "" (stays quiet)
h_async, path_async = tempfile.mkstemp()
with os.fdopen(h_async, "w") as stream:
    # 1. Commit
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "git commit -m 'unpushed commit'"}}]}
    }) + "\n")
    # 2. Dispatch Agent
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t2", "name": "Agent", "input": {"subagent_type": "adversarial-reviewer", "prompt": "Review changes on HEAD"}}]}
    }) + "\n")
    # 3. Async launch result (Remote Control / background launch stub)
    stream.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t2", "content": "Async agent launched successfully.\nagentId: a29a955ac15b38f72"}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_async) is True
assert subject.decide(rev_root, path_async) == ""

# Case 3: Reviewer verdict arrives as a task-notification / handback
# -> is_pre_push_review_in_flight is False, decide() blocks because commit is unpushed
h_verdict, path_verdict = tempfile.mkstemp()
with open(path_async, "r", encoding="utf-8") as src, os.fdopen(h_verdict, "w") as dst:
    dst.write(src.read())
    # Subagent handback notification arrives
    dst.write(json.dumps({
        "type": "user",
        "origin": {"kind": "task-notification", "task_id": "a29a955ac15b38f72"},
        "sender": "a29a955ac15b38f72",
        "content": f"### Verdict: Ready for merge\n\nReviewed-Commit: {rev_head}\n"
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_verdict) is False
reason_after = subject.decide(rev_root, path_verdict)
assert "1 commit(s) on HEAD are not on its upstream" in reason_after, reason_after

# Case 3b (ai-config#3270): the verdict on HEAD is BLOCKING. The push guard
# refuses every push until the findings are fixed, so demanding a push of the
# reviewed commit deadlocks the turn while the fix round runs; stay quiet.
def blocking_verdict_ts(reviewed):
    h, p = tempfile.mkstemp()
    with open(path_async, "r", encoding="utf-8") as src, os.fdopen(h, "w") as dst:
        dst.write(src.read())
        dst.write(json.dumps({
            "type": "user",
            "origin": {"kind": "task-notification", "task_id": "a29a955ac15b38f72"},
            "sender": "a29a955ac15b38f72",
            "content": f"### Verdict: Needs more work\n\nReviewed-Commit: {reviewed}\n"
        }) + "\n")
    return p

path_blocking = blocking_verdict_ts(rev_head)
assert subject.is_pre_push_review_in_flight(rev_root, path_blocking) is False
assert subject.is_push_held_by_blocking_review(path_blocking, cwd=rev_root) is True
# The guard refuses every push while the verdict is blocking, so a branch
# whose tip the verdict did not read is held too (no deadlock there either).
assert subject.is_push_held_by_blocking_review(path_blocking, cwd=rev_root, branch="main") is True
assert subject.decide(rev_root, path_blocking) == ""
# The push guard refuses on any blocking verdict, so a report with no
# Reviewed-Commit line (or a malformed one) holds the push too.
h_nofp, path_nofp = tempfile.mkstemp()
with open(path_async, "r", encoding="utf-8") as src, os.fdopen(h_nofp, "w") as dst:
    dst.write(src.read())
    dst.write(json.dumps({
        "type": "user",
        "origin": {"kind": "task-notification", "task_id": "a29a955ac15b38f72"},
        "sender": "a29a955ac15b38f72",
        "content": "### Verdict: Needs more work\n\nNo fingerprint here.\n"
    }) + "\n")
assert subject.is_push_held_by_blocking_review(path_nofp, cwd=rev_root) is True
assert subject.decide(rev_root, path_nofp) == ""
# Control: a LATER clean verdict on HEAD releases the hold, and the ordinary
# demand to push returns.
h_later, path_later = tempfile.mkstemp()
with open(path_blocking, "r", encoding="utf-8") as src, os.fdopen(h_later, "w") as dst:
    dst.write(src.read())
    dst.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t9", "name": "Agent", "input": {"subagent_type": "adversarial-reviewer", "prompt": "Review changes on HEAD"}}]}
    }) + "\n")
    dst.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t9", "content": f"### Verdict: Ready for merge\n\nReviewed-Commit: {rev_head}\n"}]}
    }) + "\n")
assert subject.is_push_held_by_blocking_review(path_later, cwd=rev_root) is False
reason_later = subject.decide(rev_root, path_later)
assert "1 commit(s) on HEAD are not on its upstream" in reason_later, reason_later
# A commit made AFTER the blocking verdict moves HEAD past the reviewed
# commit: the hook demands again, and asks for a fresh review rather than a
# push the guard would refuse.
mv_root, _mv_bare, mv_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    "git checkout -q -b feat-mv",
    "git commit --allow-empty -m 'reviewed commit'",
)
mv_reviewed = subject._rev_parse(mv_root, "HEAD")
mv_run("git commit --allow-empty -m 'fix commit'")
h_mv, path_mv = tempfile.mkstemp()
with os.fdopen(h_mv, "w") as dst:
    dst.write(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "m1", "name": "Bash", "input": {"command": "git commit -m 'reviewed commit'"}}]}}) + "\n")
    dst.write(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "m2", "name": "Agent", "input": {"subagent_type": "adversarial-reviewer", "prompt": "Review changes on HEAD"}}]}}) + "\n")
    dst.write(json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "m2", "content": f"### Verdict: Needs more work\n\nReviewed-Commit: {mv_reviewed}\n"}]}}) + "\n")
    dst.write(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "m3", "name": "Bash", "input": {"command": "git commit -m 'fix commit'"}}]}}) + "\n")
assert subject.is_push_held_by_blocking_review(path_mv, cwd=mv_root) is False
reason_mv = subject.decide(mv_root, path_mv)
assert "2 commit(s) on HEAD are not on its upstream" in reason_mv, reason_mv
assert "re-dispatch the reviewer" in reason_mv, reason_mv
assert "Push the branch" not in reason_mv, reason_mv
# A blocking verdict on branch A holds branch B's unrelated unpushed commit:
# the guard would refuse B's push too, so demanding it is the #3270 deadlock.
ab_root, _ab_bare, ab_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    "git checkout -q -b feat-a",
    "git commit --allow-empty -m 'reviewed on A'",
)
ab_reviewed = subject._rev_parse(ab_root, "HEAD")
ab_run("git checkout -q main")
ab_run("git checkout -q -b feat-b")
ab_run("git commit --allow-empty -m 'unrelated on B'")
h_ab, path_ab = tempfile.mkstemp()
with os.fdopen(h_ab, "w") as dst:
    dst.write(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "git commit -m 'unrelated on B'"}}]}}) + "\n")
    dst.write(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "b2", "name": "Agent", "input": {"subagent_type": "adversarial-reviewer", "prompt": "Review changes on feat-a"}}]}}) + "\n")
    dst.write(json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "b2", "content": f"### Verdict: Needs more work\n\nReviewed-Commit: {ab_reviewed}\n"}]}}) + "\n")
assert subject.is_push_held_by_blocking_review(path_ab, cwd=ab_root) is True
assert subject.decide(ab_root, path_ab) == ""
# An amend after the verdict rewrites the reviewed commit rather than
# building on it; the branch reflog still shows it was replaced, so the
# review is owed again rather than held.
ab_run("git checkout -q feat-a")
ab_run("git commit -q --amend --allow-empty -m 'amended fix on A'")
assert subject.is_push_held_by_blocking_review(path_ab, cwd=ab_root) is False
with open(path_ab, "a", encoding="utf-8") as dst:
    dst.write(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "b3", "name": "Bash", "input": {"command": "git commit --amend -m 'amended fix on A'"}}]}}) + "\n")
reason_amend = subject.decide(ab_root, path_ab)
assert "re-dispatch the reviewer" in reason_amend, reason_amend
os.unlink(path_ab)
for _p in (path_blocking, path_nofp, path_later, path_mv):
    os.unlink(_p)

# Case 4: Errored dispatch -> not in flight
h_err, path_err = tempfile.mkstemp()
with os.fdopen(h_err, "w") as stream:
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "git commit -m 'unpushed commit'"}}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t2", "name": "Agent", "input": {"subagent_type": "adversarial-reviewer", "prompt": "Review changes on HEAD"}}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t2", "is_error": True, "content": "Rate limit exceeded"}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_err) is False
assert "1 commit(s) on HEAD are not on its upstream" in subject.decide(rev_root, path_err)

# Case 5: New commit after an earlier review round -> not in flight until re-dispatched
h_recommit, path_recommit = tempfile.mkstemp()
with open(path_verdict, "r", encoding="utf-8") as src, os.fdopen(h_recommit, "w") as dst:
    dst.write(src.read())
    dst.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t3", "name": "Bash", "input": {"command": "git commit -m 'second commit'"}}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_recommit) is False
assert "1 commit(s) on HEAD are not on its upstream" in subject.decide(rev_root, path_recommit)

# Case 6: Multi-worktree isolation
# An in-flight review on worktree B must NOT suppress an unpushed commit block on worktree A.
# A subsequent commit on worktree A must NOT cancel worktree B's in-flight review.
wt_iso_root, wt_iso_bare, wt_iso_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    HOOK,
)
wt_iso_b = tempfile.mkdtemp()
wt_iso_run(f"git worktree add -q -b feat-iso-b {wt_iso_b} main")
wt_iso_run("git push -q -u origin feat-iso-b", cwd=wt_iso_b)
# A message of its own: an empty commit made in the same second as worktree
# A's, on the same parent with the same message, would have the same SHA.
wt_iso_run("git commit --allow-empty -m hook-iso-b", cwd=wt_iso_b)

iso_b_head = subject._rev_parse(wt_iso_b, "HEAD")
iso_a_head = subject._rev_parse(wt_iso_root, "HEAD")
assert iso_b_head is not None and iso_a_head is not None
assert iso_b_head != iso_a_head

h_iso, path_iso = tempfile.mkstemp()
with os.fdopen(h_iso, "w") as stream:
    # 1. Commit on worktree A
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_a1", "name": "Bash", "input": {
            "cwd": wt_iso_root, "command": "git commit -m 'hook in a'"
        }}]}
    }) + "\n")
    # 2. Commit on worktree B
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_b1", "name": "Bash", "input": {
            "cwd": wt_iso_b, "command": "git commit -m 'hook in b'"
        }}]}
    }) + "\n")
    # 3. Dispatch review for worktree B
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_b2", "name": "Agent", "input": {
            "cwd": wt_iso_b, "subagent_type": "adversarial-reviewer",
            "prompt": f"Review branch feat-iso-b commit {iso_b_head}"
        }}]}
    }) + "\n")
    # 4. Async launch result for worktree B
    stream.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t_b2", "content": "agentId: agent-iso-b"}]}
    }) + "\n")

# Review is in flight for worktree B, but NOT for worktree A
assert subject.is_pre_push_review_in_flight(wt_iso_b, path_iso, branch="feat-iso-b", session_cwd=wt_iso_root) is True
assert subject.is_pre_push_review_in_flight(wt_iso_root, path_iso, branch="main", session_cwd=wt_iso_root) is False

# Worktree A still blocks in decide()
reason_iso = subject.decide(wt_iso_root, path_iso)
assert reason_iso and "commit(s)" in reason_iso, reason_iso

# Subsequent commit on worktree A does NOT cancel worktree B's in-flight review
h_iso2, path_iso2 = tempfile.mkstemp()
with open(path_iso, "r", encoding="utf-8") as src, os.fdopen(h_iso2, "w") as dst:
    dst.write(src.read())
    dst.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_a2", "name": "Bash", "input": {
            "cwd": wt_iso_root, "command": "git commit -m 'second commit in a'"
        }}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(wt_iso_b, path_iso2, branch="feat-iso-b", session_cwd=wt_iso_root) is True
assert subject.is_pre_push_review_in_flight(wt_iso_root, path_iso2, branch="main", session_cwd=wt_iso_root) is False

# Case 7: OMO flat records and ambiguity poisoning
# Unrelated tool output with verdict text does not clear in-flight status
h_omo, path_omo = tempfile.mkstemp()
with os.fdopen(h_omo, "w") as stream:
    # 1. Commit
    stream.write(json.dumps({
        "type": "tool_use", "tool_name": "bash",
        "tool_input": {"command": "git commit -m 'unpushed commit'"}
    }) + "\n")
    # 2. OMO tool use for reviewer dispatch
    stream.write(json.dumps({
        "type": "tool_use", "tool_name": "task",
        "tool_input": {"subagent_type": "adversarial-reviewer", "prompt": "Review changes on HEAD"}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_omo) is True

# 3. Unrelated tool output with verdict text
h_omo_unrelated, path_omo_unrelated = tempfile.mkstemp()
with open(path_omo, "r", encoding="utf-8") as src, os.fdopen(h_omo_unrelated, "w") as dst:
    dst.write(src.read())
    dst.write(json.dumps({
        "type": "tool_use", "tool_name": "bash",
        "tool_input": {"command": "git status"}
    }) + "\n")
    dst.write(json.dumps({
        "type": "tool_result", "tool_name": "bash",
        "tool_output": f"### Verdict: Ready for merge\n\nReviewed-Commit: {rev_head}\n"
    }) + "\n")

# Unrelated tool output must NOT clear the in-flight review status
assert subject.is_pre_push_review_in_flight(rev_root, path_omo_unrelated) is True

# 4. Ambiguity poisoning: a second pending task dispatch poisons the tool name
h_omo_poison, path_omo_poison = tempfile.mkstemp()
with open(path_omo_unrelated, "r", encoding="utf-8") as src, os.fdopen(h_omo_poison, "w") as dst:
    dst.write(src.read())
    # Second task tool_use before first has returned
    dst.write(json.dumps({
        "type": "tool_use", "tool_name": "task",
        "tool_input": {"subagent_type": "adversarial-reviewer", "prompt": "Review changes round 2"}
    }) + "\n")
    # Result arrives, but queue was ambiguous so name is poisoned
    dst.write(json.dumps({
        "type": "tool_result", "tool_name": "task",
        "tool_output": f"### Verdict: Ready for merge\n\nReviewed-Commit: {rev_head}\n"
    }) + "\n")

# Poisoned queue must not clear in-flight status
assert subject.is_pre_push_review_in_flight(rev_root, path_omo_poison) is True

# 5. Clean, unambiguous OMO reviewer result DOES clear in-flight status
h_omo_clean, path_omo_clean = tempfile.mkstemp()
with open(path_omo, "r", encoding="utf-8") as src, os.fdopen(h_omo_clean, "w") as dst:
    dst.write(src.read())
    dst.write(json.dumps({
        "type": "tool_result", "tool_name": "task",
        "tool_output": f"### Verdict: Ready for merge\n\nReviewed-Commit: {rev_head}\n"
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_omo_clean) is False

# Case 8: Switched-away branch within the same worktree directory
# A generic review dispatch after switching branches must not suppress an
# unreviewed, unpushed commit on a switched-away branch.
sw_iso_root, sw_iso_bare, sw_iso_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    "git checkout -q -b feat-a",
    "git push -q -u origin feat-a",
    HOOK,
    "git checkout -q main",
)
h_sw, path_sw = tempfile.mkstemp()
with os.fdopen(h_sw, "w") as stream:
    # 1. Commit on feat-a
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_sw1", "name": "Bash", "input": {
            "cwd": sw_iso_root, "command": "git checkout -b feat-a && git commit -m 'commit on feat-a'"
        }}]}
    }) + "\n")
    # 2. Switch to main
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_sw2", "name": "Bash", "input": {
            "cwd": sw_iso_root, "command": "git checkout main"
        }}]}
    }) + "\n")
    # 3. Generic review dispatch on main (does not name feat-a or feat-a's commit)
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_sw3", "name": "Agent", "input": {
            "cwd": sw_iso_root, "subagent_type": "adversarial-reviewer",
            "prompt": "Review the current diff for bugs"
        }}]}
    }) + "\n")

# Review is in flight for main, but NOT for feat-a
assert subject.is_pre_push_review_in_flight(sw_iso_root, path_sw, branch="feat-a", session_cwd=sw_iso_root) is False
assert subject.is_pre_push_review_in_flight(sw_iso_root, path_sw, branch="main", session_cwd=sw_iso_root) is True

# decide() must STILL block because feat-a has an unpushed, unreviewed commit
reason_sw = subject.decide(sw_iso_root, path_sw)
assert reason_sw and "feat-a" in reason_sw, reason_sw

# Case 9: Interleaved branch switch in sibling worktree directory (ai-config#4109 round 3)
# An interleaved Bash call in another worktree (wt_b running git checkout -b feat-a)
# must not corrupt branches_by_dir for root, which would cause a generic reviewer
# dispatch in root (on main) to be misattributed to feat-a and falsely suppress
# feat-a's unreviewed, unpushed commit.
wt_interleave_root, wt_interleave_bare, wt_interleave_run = gitrepo(
    BASE,
    "git remote add origin BARE",
    "git push -q -u origin main",
    "git checkout -q -b feat-a",
    "git push -q -u origin feat-a",
    HOOK,
    "git checkout -q main",
)
wt_interleave_b = tempfile.mkdtemp()
wt_interleave_run(f"git worktree add -q -b feat-b {wt_interleave_b} main")
wt_interleave_run(HOOK, cwd=wt_interleave_b)

h_interleave, path_interleave = tempfile.mkstemp()
with os.fdopen(h_interleave, "w") as stream:
    # 1. Commit on feat-a in root
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_int1", "name": "Bash", "input": {
            "cwd": wt_interleave_root, "command": "git checkout -b feat-a && git commit -m 'commit on feat-a'"
        }}]}
    }) + "\n")
    # 2. Switch to main in root
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_int2", "name": "Bash", "input": {
            "cwd": wt_interleave_root, "command": "git checkout main"
        }}]}
    }) + "\n")
    # 3. Interleaved tool call in sibling worktree wt_b switching to feat-a
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_int3", "name": "Bash", "input": {
            "cwd": wt_interleave_b, "command": "git checkout -b feat-a"
        }}]}
    }) + "\n")
    # 4. Generic review dispatch in root (on main; does not name feat-a)
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_int4", "name": "Agent", "input": {
            "cwd": wt_interleave_root, "subagent_type": "adversarial-reviewer",
            "prompt": "Review the current diff for bugs"
        }}]}
    }) + "\n")

# Review is in flight for main in root, but NOT for feat-a
assert subject.is_pre_push_review_in_flight(wt_interleave_root, path_interleave, branch="feat-a", session_cwd=wt_interleave_root) is False
assert subject.is_pre_push_review_in_flight(wt_interleave_root, path_interleave, branch="main", session_cwd=wt_interleave_root) is True

# decide() must STILL block because feat-a has an unpushed, unreviewed commit
reason_interleave = subject.decide(wt_interleave_root, path_interleave)
assert reason_interleave and "feat-a" in reason_interleave, reason_interleave

print("PASS: pre-push review in flight suppresses unpushed commit block until verdict arrives (ai-config#4109)")

# ai-config#4499: invoke_subagent with fallback reviewer recognized in-flight
h_agy, path_agy = tempfile.mkstemp()
with os.fdopen(h_agy, "w") as stream:
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy1", "name": "Bash", "input": {"command": "git commit -m 'unpushed commit'"}}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy2", "name": "invoke_subagent", "input": {
            "Subagents": [{
                "TypeName": "research",
                "Role": "Adversarial Code Reviewer",
                "Prompt": "Perform adversarial code review on HEAD"
            }]
        }}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t_agy2", "content": "Tool is running as a background task with task id: task-999"}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_agy) is True
assert subject.decide(rev_root, path_agy) == ""

# Same with JSON-encoded Subagents string
h_agy_json, path_agy_json = tempfile.mkstemp()
with os.fdopen(h_agy_json, "w") as stream:
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy3", "name": "Bash", "input": {"command": "git commit -m 'unpushed commit'"}}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy4", "name": "invoke_subagent", "input": {
            "Subagents": json.dumps([{
                "TypeName": "research",
                "Role": "Adversarial Code Reviewer",
                "Prompt": "Perform adversarial review on HEAD"
            }])
        }}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t_agy4", "content": "Tool is running as a background task with task id: task-998"}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_agy_json) is True
assert subject.decide(rev_root, path_agy_json) == ""

# Negative control: invoke_subagent with non-review prompt does NOT suppress
h_agy_neg, path_agy_neg = tempfile.mkstemp()
with os.fdopen(h_agy_neg, "w") as stream:
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy5", "name": "Bash", "input": {"command": "git commit -m 'unpushed commit'"}}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy6", "name": "invoke_subagent", "input": {
            "Subagents": [{
                "TypeName": "research",
                "Role": "Doc Searcher",
                "Prompt": "Search documentation for API parameters"
            }]
        }}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t_agy6", "content": "Tool is running as a background task with task id: task-997"}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_agy_neg) is False
assert "1 commit(s) on HEAD are not on its upstream" in subject.decide(rev_root, path_agy_neg)

# Multi-subagent negative control: cross-contamination between distinct subagents must NOT suppress
h_agy_split, path_agy_split = tempfile.mkstemp()
with os.fdopen(h_agy_split, "w") as stream:
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy7", "name": "Bash", "input": {"command": "git commit -m 'unpushed commit'"}}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy8", "name": "invoke_subagent", "input": {
            "Subagents": [
                {"TypeName": "general-purpose", "Prompt": "Search documentation for API parameters"},
                {"Role": "Documentation Retrieval Agent", "Prompt": "Please write a self-review summary of my quarterly performance"}
            ]
        }}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t_agy8", "content": "Tool is running as a background task with task id: task-998"}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_agy_split) is False
assert "1 commit(s) on HEAD are not on its upstream" in subject.decide(rev_root, path_agy_split)

# Multi-subagent positive: genuine reviewer alongside unrelated subagent suppresses in-flight
h_agy_multi, path_agy_multi = tempfile.mkstemp()
with os.fdopen(h_agy_multi, "w") as stream:
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy9", "name": "Bash", "input": {"command": "git commit -m 'unpushed commit'"}}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "t_agy10", "name": "invoke_subagent", "input": {
            "Subagents": [
                {"TypeName": "general-purpose", "Prompt": "Search documentation for API parameters"},
                {"TypeName": "research", "Role": "Adversarial Reviewer", "Prompt": "Perform adversarial code review on HEAD"}
            ]
        }}]}
    }) + "\n")
    stream.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t_agy10", "content": "Tool is running as a background task with task id: task-999"}]}
    }) + "\n")

assert subject.is_pre_push_review_in_flight(rev_root, path_agy_multi) is True
assert subject.decide(rev_root, path_agy_multi) == ""

print("PASS: invoke_subagent reviewer in flight suppresses unpushed commit block (ai-config#4499)")

# ai-config#4120: _collect_worktrees_and_branches deduplicates list_worktrees
calls = []
orig_list_worktrees = subject.list_worktrees


def tracking_list_worktrees(d):
    calls.append(d)
    return orig_list_worktrees(d)


subject.list_worktrees = tracking_list_worktrees
try:
    # 1. When cwd and session_cwd belong to the same repo worktrees, list_worktrees is called only once
    del calls[:]
    other_b, wt_p = subject._collect_worktrees_and_branches(wt_interleave_root, wt_interleave_b, "main")
    assert len(calls) == 1, f"Expected 1 list_worktrees call, got {len(calls)}: {calls}"
    assert "feat-a" in other_b

    # 2. When cwd and session_cwd are identical, list_worktrees is called only once
    del calls[:]
    other_b, wt_p = subject._collect_worktrees_and_branches(wt_interleave_root, wt_interleave_root, "main")
    assert len(calls) == 1, f"Expected 1 list_worktrees call, got {len(calls)}: {calls}"

    # 3. When session_cwd is None, list_worktrees is called only once
    del calls[:]
    other_b, wt_p = subject._collect_worktrees_and_branches(wt_interleave_root, None, "main")
    assert len(calls) == 1, f"Expected 1 list_worktrees call, got {len(calls)}: {calls}"

    # 4. When session_cwd is in a subdirectory of a known worktree, list_worktrees is called only once
    del calls[:]
    sub_dir = os.path.join(wt_interleave_root, "some_sub_dir")
    os.makedirs(sub_dir, exist_ok=True)
    other_b, wt_p = subject._collect_worktrees_and_branches(wt_interleave_root, sub_dir, "main")
    assert len(calls) == 1, f"Expected 1 list_worktrees call for worktree subdirectory, got {len(calls)}: {calls}"

    # 5. When session_cwd belongs to a different repo, its branches do not leak into other_branches
    del calls[:]
    other_b, wt_p = subject._collect_worktrees_and_branches(rev_root, wt_interleave_root, "main")
    assert len(calls) == 2, f"Expected 2 list_worktrees calls across different repos, got {len(calls)}: {calls}"
    assert "feat-a" not in other_b, f"session_cwd branch 'feat-a' must not leak into other_branches: {other_b}"
finally:
    subject.list_worktrees = orig_list_worktrees

print("PASS: _collect_worktrees_and_branches deduplicates list_worktrees across same-repo paths (ai-config#4120)")

# Case 10: Handback fallback runs when reviewer tool_result has empty text content
h_empty_ts = tempfile.mkdtemp()
ts_empty_path = os.path.join(h_empty_ts, "transcript.jsonl")
guard_obj = subject._load_review_guard()
sub_empty_dir = guard_obj._subagents_dir(ts_empty_path)
os.makedirs(sub_empty_dir, exist_ok=True)

with open(os.path.join(sub_empty_dir, "agent-xyz.meta.json"), "w", encoding="utf-8") as f:
    json.dump({"toolUseId": "call_empty_1", "agentType": "adversarial-reviewer"}, f)

with open(os.path.join(sub_empty_dir, "agent-xyz.jsonl"), "w", encoding="utf-8") as f:
    f.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "name": "SubagentHandback", "input": {
            "message": f"### Verdict: Ready for merge\n\nReviewed-Commit: {rev_head}\n"
        }}]}
    }) + "\n")

with open(ts_empty_path, "w", encoding="utf-8") as f:
    f.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "call_empty_1", "name": "Agent", "input": {
            "subagent_type": "adversarial-reviewer", "prompt": "review HEAD"
        }}]}
    }) + "\n")
    f.write(json.dumps({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "call_empty_1", "content": ""}]}
    }) + "\n")

scanner_empty = subject._TranscriptScanner(
    guard_obj, ts_empty_path, rev_head, rev_root, "main", set(), rev_root, "main", set()
)
with open(ts_empty_path, encoding="utf-8") as f:
    for line in f:
        scanner_empty.scan_record(json.loads(line))

assert scanner_empty.is_in_flight() is False, "Empty tool_result with handback report must register verdict"
print("PASS: empty-content tool_result resolves handback verdict cleanly (ai-config#4120)")

# ai-config#4130: shell_dir_after normalizes Windows drive paths with backslashes
win_path = r"C:\path\to\repo"
resolved_win = subject.shell_dir_after(f"cd {win_path}", r"C:\other")
assert resolved_win == win_path or (resolved_win and resolved_win.replace("/", "\\") == win_path), f"Unexpected resolved dir: {resolved_win}"
print("PASS: shell_dir_after handles Windows backslashes in cd target (ai-config#4130)")

# ai-config#4130: pre-push review in flight detected when prompt names worktree or runs from root checkout
h_wt_ts = tempfile.mkdtemp()
ts_wt_path = os.path.join(h_wt_ts, "transcript.jsonl")
wt_dir = os.path.join(rev_root, "worktrees", "feature-worktree")
with open(ts_wt_path, "w", encoding="utf-8") as f:
    f.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "c_wt_1", "name": "Bash", "input": {
            "command": f'git -C "{wt_dir}" commit -m "fix something"'
        }}]}
    }) + "\n")
    f.write(json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "c_wt_2", "name": "Agent", "input": {
            "subagent_type": "adversarial-reviewer",
            "prompt": f"Review changes in {wt_dir}"
        }}]}
    }) + "\n")

scanner_wt = subject._TranscriptScanner(
    guard_obj, ts_wt_path, rev_head, wt_dir, "feat-wt", set(), rev_root, "main", {wt_dir}
)
with open(ts_wt_path, encoding="utf-8") as f:
    for line in f:
        scanner_wt.scan_record(json.loads(line))

assert scanner_wt.is_in_flight() is True, f"Review dispatch naming worktree path must be in-flight (commit_seq={scanner_wt.last_commit_seq}, dispatch_seq={scanner_wt.last_dispatch_seq}, verdict_seq={scanner_wt.last_verdict_seq})"
print("PASS: review dispatch naming worktree in prompt recognized in-flight (ai-config#4130)")

# A hand-back discharges the in-flight review only when a harness-written field
# names its sender and that sender is this session's reviewer (ai-config#3045).
# Shapes measured on a web-thread transcript, 2026-10-07.
with open(ts_wt_path, encoding="utf-8") as f:
    wt_base_lines = [json.loads(line) for line in f]
wt_agent = "a8d857ccd03ac2d06"
wt_report = f"[Subagent hand-back]\n### Verdict: Ready for merge\n\nReviewed-Commit: {rev_head}\n"
wt_result = {"type": "user", "message": {"content": [{
    "type": "tool_result", "tool_use_id": "c_wt_2",
    "content": f"Async agent launched. agentId: {wt_agent}"}]}}


def wt_enqueue(sender):
    return {"type": "queue-operation", "operation": "enqueue",
            "content": f'<agent-message from="{sender}">\n{wt_report}'}


def wt_attachment(sender):
    return {"type": "attachment", "attachment": {
        "type": "queued_command", "prompt": wt_report,
        "origin": {"kind": "peer", "from": sender, "senderTaskId": sender,
                   "handback": True, "body": wt_report}}}


def wt_in_flight(extra):
    sc = subject._TranscriptScanner(
        guard_obj, ts_wt_path, rev_head, wt_dir, "feat-wt", set(), rev_root, "main", {wt_dir}
    )
    for rec in wt_base_lines + extra:
        sc.scan_record(rec)
    return sc.is_in_flight()


assert wt_in_flight([wt_enqueue(wt_agent), wt_result]) is False, \
    "an enqueued hand-back written before the dispatch result must discharge"
print("PASS: enqueued hand-back before the dispatch result discharges (ai-config#3045)")

assert wt_in_flight([wt_result, wt_attachment(wt_agent)]) is False, \
    "an attachment hand-back from the tracked reviewer must discharge"
print("PASS: attachment hand-back from the tracked reviewer discharges (ai-config#3045)")

assert wt_in_flight([wt_result, wt_enqueue("aUNTRACKED00000000")]) is True, \
    "an enqueued hand-back from an untracked sender must not discharge"
print("PASS: enqueued hand-back from an untracked sender is refused (ai-config#3045)")

assert wt_in_flight([wt_enqueue("aUNTRACKED00000000"), wt_result]) is True, \
    "a queued hand-back from an untracked sender must stay refused when an id registers"
print("PASS: queued untracked hand-back stays refused after the result (ai-config#3045)")

wt_assistant = {"type": "assistant", "sender": wt_agent, "message": {"content": [
    {"type": "text", "text": wt_report}]}}
assert wt_in_flight([wt_result, wt_assistant]) is True, \
    "an assistant record naming the reviewer as sender must not discharge"
print("PASS: assistant record naming the reviewer is refused (ai-config#3045)")

wt_no_sender = {"type": "attachment", "attachment": {
    "type": "queued_command", "prompt": wt_report,
    "origin": {"kind": "peer", "handback": True, "body": wt_report}}}
assert wt_in_flight([wt_no_sender, wt_result]) is True, \
    "a peer hand-back naming no sender must not discharge"
print("PASS: peer hand-back naming no sender is refused (ai-config#3045)")

# The omo transcript shape registers reviewer ids through its own branch, which
# must also release a hand-back queued before the dispatch result.
h_omo_hb, path_omo_hb = tempfile.mkstemp()
with open(path_omo, "r", encoding="utf-8") as src, os.fdopen(h_omo_hb, "w") as dst:
    dst.write(src.read())
    dst.write(json.dumps(wt_enqueue("omo123abc")) + "\n")
    dst.write(json.dumps({
        "type": "tool_result", "tool_name": "task",
        "tool_output": "task_id: omo123abc"
    }) + "\n")
assert subject.is_pre_push_review_in_flight(rev_root, path_omo_hb) is False, \
    "an omo dispatch result must release a hand-back queued before it"
print("PASS: omo dispatch result releases a queued hand-back (ai-config#3045)")

assert wt_in_flight([wt_result, wt_attachment("aUNTRACKED00000000")]) is True, \
    "an attachment hand-back from an untracked sender must not discharge"
print("PASS: attachment hand-back from an untracked sender is refused (ai-config#3045)")

wt_bare = {"type": "user", "message": {"role": "user", "content": [
    {"type": "text", "text": wt_report}]}}
assert wt_in_flight([wt_result, wt_bare]) is True, \
    "a bare hand-back marker with no harness-written sender must not discharge"
print("PASS: bare hand-back marker with no sender is refused (ai-config#3045)")

wt_quoted = {"type": "user", "message": {"content": [{
    "type": "tool_result", "tool_use_id": "c_wt_read", "content": wt_report}]}}
assert wt_in_flight([wt_result, wt_quoted]) is True, \
    "a Read result quoting a hand-back must not discharge"
print("PASS: Read result quoting a hand-back is refused (ai-config#3045)")

# --- ai-config#4913: the session stands outside any repository ---------------
# The commit was made in a scratch clone, so that clone decides the verdict.
OUTSIDE = tempfile.mkdtemp()


def outside_verdict(target):
    recorded = transcript([f"git -C {target} commit -m x"])
    try:
        return subject.decide(OUTSIDE, recorded)
    finally:
        os.unlink(recorded)


def scratch_clone(*steps):
    return gitrepo(BASE, "git remote add origin BARE", "git push -q -u origin main",
                   "git checkout -q -b topic",
                   "echo a > a && git add a && git commit -q -m work", *steps)[0]


SQUASH_MERGED = ("git push -q -u origin topic",
                 "git checkout -q main && git merge -q --squash topic",
                 "git commit -q -m squashed && git push -q origin main",
                 "git checkout -q topic && git push -q origin --delete topic")
gone_branch = scratch_clone(*SQUASH_MERGED)
assert subject.unpushed_count(gone_branch) is None, "the fixture's upstream must be gone"
assert outside_verdict(gone_branch) == "", \
    "a squash-merged branch deleted on the remote must not block"
_after_merge = scratch_clone(*SQUASH_MERGED,
                             "echo b > b && git add b && git commit -q -m later")
assert "undefined" in outside_verdict(_after_merge), \
    "a commit made after the merge is not shipped, so it still blocks"
_closed_unmerged = scratch_clone("git push -q -u origin topic",
                                 "git push -q origin --delete topic")
assert "undefined" in outside_verdict(_closed_unmerged), \
    "a branch deleted without merging is not shipped, so it still blocks"
assert outside_verdict(scratch_clone("git push -q -u origin topic")) == "", \
    "a pushed scratch clone must not block"
assert outside_verdict(os.path.join(OUTSIDE, "deleted-clone")) == "", \
    "a deleted scratch clone must not block"
_never_pushed = scratch_clone()
_reason = outside_verdict(_never_pushed)
assert f"1 in '{_never_pushed}'" in _reason, _reason
_no_remote = gitrepo(BASE, HOOK)[0]
assert "undefined" in outside_verdict(_no_remote), \
    "a clone with no remote cannot be shown shipped, so it still blocks"
assert "undefined" in outside_verdict("relative/clone"), \
    "a relative path cannot be placed, so it still blocks"
_unnamed = transcript(["git commit -m x"])
assert "undefined" in subject.decide(OUTSIDE, _unnamed), \
    "a commit that names no directory still blocks"
os.unlink(_unnamed)
print("PASS: outside a repository, the clone committed in decides (ai-config#4913)")

#!/usr/bin/env python3
"""PreToolUse deny: a merge list needs a cross-PR conflict check in the same turn.

Ezra, 2026-12-02: before listing a PR as ready for merge, check its conflicts
with the PRs merging ahead of it. shared/workflow/surface-merge-order.md
records the rule (ai-config#6324); this is its gate (ai-config#6330).

no-unfetched-pr-state-claim.py already refuses a "ready" claim with no read of
that PR's own mergeability. That read compares the PR with main only. Two PRs
can each be clean against main and still conflict with each other, and only a
comparison of the PRs with one another shows it (batch-merge-and-resolve.md).

The miss is decidable from the transcript:

    the message calls two or more distinct PRs ready or waiting on a merge,
        lists them under a "Merge order" line or a ready/mwc lead ending in a
        colon, or ties them together ("in that order", "both ready")
    AND no tool call since the last user turn compared PRs with each other:
        a `scripts/pr-overlap.py` run, through python or by path, whose -R
        flags name each repo the message names (the script requires -R; a
        bare #N needs a run over exactly one repo), or a
        `git merge-tree --write-tree` of two heads

DENIES an mcp__hearthbot__ reply, post_message, update_message, edit_message,
message_coordinator or message_thread in that case, and a GitHub comment,
review or PR body (`gh`, `gh api` or an MCP tool, ai-config#6361). On GitHub
only a list, list items that call PRs ready, or a group phrase counts, not
prose sentences that call PRs ready, and "this PR" in a list names the PR it is
posted on. One PR alone is not a
list, and nor is one PR in each of several repositories: two PRs of different
repositories cannot conflict (ai-config#6649). A ref after "closes", "fixes", "see", "stacked on" and the like is a
mention, not a listed PR, and in a list item (a bullet, a number or a table
row) only the first ref is the listed PR. Saying the cross-PR conflicts are
unverified passes for the sentence, list or group it is said of, or only for
the PRs its sentence names, and a sentence calling the state unverified passes
too, as in the sibling hook. Text in code
spans, fences, quotes and blockquotes is a quotation, not a claim, but a
GitHub alert (`> [!IMPORTANT]`) is the author's own text. A call
whose result is an error does not count, except exit 1 from
pr-overlap.py --strict or git merge-tree --write-tree as the command's last
part and not after `&&` or `||`, which is how each reports the conflicts it
found. A `--help` run compares
nothing.

Limits, by design or not yet covered:
- Reading or mentioning pr-overlap.py does not count, and nor does a
  merge-tree run that names no two heads; a merge-tree run is not tied to
  the listed PRs, so the adversarial-reviewer section re-merges the pairs.
- A comparison a subagent ran is not in this transcript. Say the conflicts
  are unverified, or run the comparison here.
- A body built in the shell, or an issue's own text, is not read. The shared
  reader knows older names of GitHub's review tools, which no matcher here binds.
- A list phrased in none of the shapes above passes; the audit catches it.
- A group phrase reaches back two sentences, so PRs named earlier than that pass.

In a claude.ai project thread, which keeps no transcript on disk, when
`transcript_path` names no readable file (transcript_meta.transcript_readable;
elsewhere a missing transcript is still judged strictly), the hook reads the
calls that record-project-calls.py wrote down (ai-config#6772). With no such
record either, a list passes with a notice naming the check the hook could not
see (ai-config#6755).

ALLOW_MERGE_LIST_WITHOUT_CONFLICT_CHECK=1 overrides. Fails open on parse
trouble or when the sibling module cannot load.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

OVERRIDE = "ALLOW_MERGE_LIST_WITHOUT_CONFLICT_CHECK"
TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator|message_thread)$"
)
# A line that opens a merge list: a "Merge order" heading or lead-in, or a
# line about merging or readiness that ends in a colon before its list.
LIST_LEAD_RX = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]*)?\W*[ \t]*merge[ -](?:order|list|sequence)\b"
    r"|\b(?:ready|mwc|merge word|to merge|for merge|mergeable)\b[^\n]*:[ \t]*$",
    re.I | re.M,
)
LIST_ITEM_RX = re.compile(r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+\S|\|)")
# Wording that ties several PRs named anywhere in the message to merging.
GROUP_RX = re.compile(
    r"\bin (?:that|this) order\b|\bboth (?:are )?(?:ready|clean|mergeable)\b"
    r"|\bawait(?:s|ing)? (?:your|his|ezra's) merge word\b|\bcan (?:both )?merge now\b",
    re.I,
)
# A ref after one of these words is mentioned, not listed: "closes #3490".
SIDE_REF_RX = re.compile(
    r"\b(?:closes|closed|fixes|fixed|resolves|resolved|see|per|(?<!well )as|filed|from"
    r"|stacked on|on top of|based on)\s+"
    r"(?:\[[^\]]*\]\([^)]*\)|(?:[\w.-]+/)?[\w.-]*#\d+|https://\S+)",
    re.I,
)
# "This PR" in a list on GitHub; no PR has the number 0.
THIS_PR_RX = re.compile(r"\bthis (?:PR|pull request)\b", re.I)
THIS_PR = "#0"
ALERT_RX = re.compile(r"^[ \t]*>[ \t]*\[!\w+\][^\n]*(?:\n[ \t]*>[^\n]*)*", re.M)
QUOTE_MARK_RX = re.compile(r"^[ \t]*>[ \t]?", re.M)
# GitHub writes that hold a comment, a review or a PR body, not an issue's text.
MCP_PR_BODY_RX = re.compile(r"^mcp__github__(?:create|update)_pull_request$")
GH_PR_BODY = {("pr", "create"), ("pr", "edit")}
API_PR_BODY_RX = re.compile(r"(?:^|/)repos/[^/]+/[^/]+/pulls(?:/\d+)?/?$")
# Saying the comparison was not made passes, as in the sibling hook.
CONFLICTS_UNVERIFIED_RX = re.compile(
    r"\bconflicts?\b[^.\n]{0,40}\b(?:unverified|not (?:yet )?(?:checked|verified|compared))\b"
    r"|\bunverified\b[^.\n]{0,40}\bconflicts?\b",
    re.I,
)
# A pr-overlap.py run, not a read or a mention of the file.
OVERLAP_RX = re.compile(
    r"""
    (?: \b (?: python (?: 3 (?: \. \d+ )? )? | uv \s+ run ) (?: \s+ -[\w-]+ )* \s+  # with any flags, such as -I
        (?: \S* / )?
      | (?: ^ | [;&|(] \s* ) \S* /                                              # by path, starting a command
    ) pr-overlap\.py \b
    ( [^|;&\n]* )                                                               # its arguments
    """,
    re.M | re.VERBOSE,
)
HELP_RX = re.compile(r"(?:^|\s)(?:-h|--help)(?=\s|$)")
# What ends a part of a command, so that the exit status is a later part's.
PART_END_RX = re.compile(r"[;|\n]|&&|(?<!>)&(?!>)")  # not the & of 2>&1 or &>file
# The rest of a lead that says its whole order in one line: "Merge order: #12."
ORDER_DONE_RX = re.compile(r"[ \t*_]*[.!][ \t*_]*$")
# A part that runs only if the one before it in the same list lets it.
CHAINED_RX = re.compile(r"(?:&&|\|\|)[^;\n]*$")
SENTENCE_BREAK_RX = re.compile(r"(?<=[.!?])\s+|\n")
# Claude Code starts a failed Bash result with its exit status.
EXIT_RX = re.compile(r"^\s*Exit code (\d+)")
# A pairwise comparison: merge-tree --write-tree with two operands.
MERGE_TREE_RX = re.compile(
    r"\bgit\b[^|;&\n]*\bmerge-tree\s+(?:--\S+\s+)*--write-tree\s+(?:--\S+\s+)*[^\s-]\S*\s+[^\s-]\S*"
)
REPO_FLAG_RX = re.compile(r"(?:-R|--repo)[ =]['\"]?[\w.-]+/([\w.-]+)")
MESSAGE = os.path.join(HERE, "messages", "no-merge-list-without-conflict-check.md")
FALLBACK = (
    "[hook: no-merge-list-without-conflict-check] This message lists {prs} for "
    "merge, and nothing this turn compared them with each other. Run "
    "`python3 scripts/pr-overlap.py -R <owner>/<repo>` or a pairwise "
    "`git merge-tree --write-tree` of their heads first. ai-config#6330."
)


try:
    from call_ledger import evidence_path
    from transcript_meta import missing_transcript_context
except Exception as _exc:  # broken install: judge as before
    print(f"no-merge-list-without-conflict-check: cannot load scripts/lib ({_exc})",
          file=sys.stderr)
    missing_transcript_context = None

    def evidence_path(payload):  # noqa: D103 -- assume readable, as before ai-config#6755
        return payload.get("transcript_path") or ""


class BlindNotice:
    """denial()'s answer when no transcript is readable: let the call through with a notice."""

    def __init__(self, path):
        self.path = path


def _sibling():
    from sibling import load_sibling
    return load_sibling(__file__, "no-unfetched-pr-state-claim.py",
                        "no_unfetched_pr_state_claim", required=True)


def _list_block(prose, start, sib):
    """The lead line holding `start`, plus the list items that follow it.

    Blank lines between items (a loose list) and a second lead line before
    the first item ("### MERGE ORDER" then "In order:") stay in the block. A
    lead that is only a colon and one PR ("Merge order: #12.") ends at a blank
    line, and a list after that is about something else."""
    lines = prose[start:].split("\n")
    head = prose[prose.rfind("\n", 0, start) + 1:start] + lines[0]
    items = []
    ref = sib.REF_RX.search(head)
    complete = (ref and head[:ref.start()].rstrip(" \t*_").endswith(":")
                and ORDER_DONE_RX.match(head, ref.end()))
    for line in lines[1:]:
        if LIST_ITEM_RX.match(line):
            items.append(line)
        elif not line.strip():
            if complete and not items:
                break
        elif not items and line.rstrip().endswith(":"):
            head += "\n" + line
        else:
            break
    return head, items


def _window(prose, start, end):
    """The sentence around a match plus the two sentences before it, so that
    "Both await your merge word" reaches the PRs named just before it, while
    a PR named after it ("Earlier today #12 merged") stays out."""
    sentences = [m.span() for m in re.finditer(r"[^.!?\n]+(?:[.!?]+|\n|$)", prose)]
    idx = next((i for i, (a, b) in enumerate(sentences) if a <= start < b), None)
    if idx is None:
        return prose[start:end]
    first = sentences[max(idx - 2, 0)][0]
    return prose[first:sentences[idx][1]]


def _unexcused(refs, scope, sib):
    """`refs` without the PRs whose conflicts `scope` calls unverified.

    A sentence that names PRs speaks for those only, and one that names none
    speaks for every listed PR. An unlisted number after the claim, as in
    "unverified; tracked in #12", is not what the sentence is about."""
    for sentence in SENTENCE_BREAK_RX.split(scope):
        claim = CONFLICTS_UNVERIFIED_RX.search(sentence)
        if not claim:
            continue
        about = sib.claim_refs(sentence[:claim.end()])
        about |= {ref for ref in sib.claim_refs(sentence) if _named_in(ref, refs)}
        refs = {ref for ref in refs if not _named_in(ref, about)} if about else set()
    return refs


def _named_in(ref, others):
    """Whether `others` holds the same PR; a bare number may be of any repo."""
    repo, number = ref
    return any(number == n and (repo == r or None in (repo, r)) for r, n in others)


def github_bodies(payload):
    """Each comment, review or PR body the call would post to GitHub."""
    from sibling import load_sibling
    from tool_names import is_shell_tool, shell_command, standard_github_name
    posts = load_sibling(__file__, "no-unlinked-style-guide-citation.py", required=True)
    tool, inp = str(payload.get("tool_name") or ""), payload.get("tool_input")
    if not isinstance(inp, dict):
        return []
    if is_shell_tool(tool):
        return posts.bash_bodies(shell_command(inp), str(payload.get("cwd") or os.getcwd()),
                                 more_verbs=GH_PR_BODY, more_paths=API_PR_BODY_RX,
                                 override=OVERRIDE)
    name = standard_github_name(tool) or tool
    if MCP_PR_BODY_RX.match(name) or posts.MCP_TOOL.match(name):
        return list(posts.strings(inp))
    return []


def github_refs(body, sib):
    """The PRs a GitHub body lists for merge."""
    body = ALERT_RX.sub(lambda m: QUOTE_MARK_RX.sub("", m[0]), body)
    return listed_prs(body, sib, github=True)


def _item_refs(item, own, sib):
    """The one PR a list item names; later refs on its line are notes about it."""
    item = THIS_PR_RX.sub(own, item)
    first = sib.REF_RX.search(item)
    return sib.claim_refs(item[first.start():first.end()]) if first else set()


def listed_prs(text, sib, github=False):
    """{(repo or None, number)} the message lists for merge."""
    prose = sib.QUOTED_RX.sub(" ", sib.strip_code(text))
    prose = SIDE_REF_RX.sub(" ", prose)
    # A link's URL names its PR; the label would add a second ref to the same one.
    prose = re.sub(r"\[[^\]]*\]\((https://[^)\s]*)\)", r" \1 ", prose)
    refs = set()
    own = THIS_PR if github else r"\g<0>"  # in chat, "this PR" stays as it is
    for m in (*sib.MERGE_READY_RX.finditer(prose), *sib.READY_CONTEXT_RX.finditer(prose)):
        # On GitHub a sentence may call a PR ready, but a list of them is a merge list.
        line = prose[prose.rfind("\n", 0, m.start()) + 1:].split("\n", 1)[0]
        if github and not LIST_ITEM_RX.match(line):
            continue
        if sib._negated(prose, m.start()):
            continue
        sentence = sib.sentence_around(prose, m.start(), m.end())
        if sib.UNVERIFIED_RX.search(sentence) or CONFLICTS_UNVERIFIED_RX.search(sentence):
            continue
        refs |= _item_refs(line, own, sib) if github else sib.claim_refs(sentence)
    for m in LIST_LEAD_RX.finditer(prose):
        head, items = _list_block(prose, m.start(), sib)
        # "Cross-PR conflicts unverified" in the block or the paragraph right
        # after it covers this list only, not another list in the message.
        block_end = prose.find(items[-1], m.start()) + len(items[-1]) if items else m.end()
        after = prose[block_end:].lstrip("\n").split("\n\n", 1)[0]
        listed = sib.claim_refs(THIS_PR_RX.sub(own, head))
        for item in items:
            listed |= _item_refs(item, own, sib)
        refs |= _unexcused(listed, "\n".join([head, *items, after]), sib)
    for m in GROUP_RX.finditer(prose):
        if sib._negated(prose, m.start()):
            continue
        window = _window(prose, m.start(), m.end())
        refs |= _unexcused(sib.claim_refs(window), window, sib)
    return refs


def _distinct(refs):
    """Collapse a bare #N into the repo-qualified ref with the same number."""
    named = {n for r, n in refs if r}
    return {(r, n) for r, n in refs if r or n not in named}


def _comparable(refs):
    """The refs that share a repo with another ref; every ref when one names no repo."""
    repos = [r for r, _ in refs]
    if None in repos:
        return refs
    return {(r, n) for r, n in refs if repos.count(r) > 1}


def turn_checks(path, sib):
    """(repos an overlap run covered, any_repo) since the last user turn."""
    calls, errored = {}, {}
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                try:
                    m = json.loads(line)
                except Exception:
                    continue
                if not isinstance(m, dict):
                    continue
                if sib._is_user_turn(m):
                    calls, errored = {}, {}
                for b in sib._blocks(m):
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                        cmd = inp.get("command")
                        if isinstance(cmd, str):
                            # A backslash at a line's end continues the command.
                            calls[b.get("id")] = cmd.replace("\\\n", " ").rstrip()
                    elif b.get("type") == "tool_result" and b.get("is_error"):
                        errored[b.get("tool_use_id")] = _result_text(b.get("content"))
    except Exception:
        pass
    repos, any_repo = set(), False
    for cid, cmd in calls.items():
        if cid in errored and not _found_conflicts(cmd, errored[cid]):
            continue
        if MERGE_TREE_RX.search(cmd):
            any_repo = True
        for run in overlap_runs(cmd):
            # pr-overlap.py requires -R and takes it more than once.
            repos.update(f.lower() for f in REPO_FLAG_RX.findall(run.group(1)))
    return repos, any_repo


def overlap_runs(cmd):
    """The matches of the pr-overlap.py runs in `cmd` that compare anything."""
    return [run for run in OVERLAP_RX.finditer(cmd) if not HELP_RX.search(run.group(1))]


def _result_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def _found_conflicts(cmd, result):
    """An errored call that still compared the PRs: exit 1 is how both
    `pr-overlap.py --strict` (collisions) and `git merge-tree --write-tree`
    (a conflicted merge) report what they found. Any other exit code, such as
    pr-overlap.py's 2 for a repo it could not examine, compared nothing. The
    status is the comparison's own only when nothing follows it, and when no
    `&&` or `||` before it could have kept it from running."""
    m = EXIT_RX.search(result)
    if not m or m.group(1) != "1":
        return False
    runs = [run for run in overlap_runs(cmd) if "--strict" in run.group(1)]
    runs += MERGE_TREE_RX.finditer(cmd)
    return any(not PART_END_RX.search(cmd, run.end())
               and not CHAINED_RX.search(cmd[:run.start()]) for run in runs)


def unchecked(refs, repos, any_repo):
    """The listed PRs whose repo no comparison covered."""
    if any_repo:
        return set()
    if not repos:
        return refs
    # A bare #N names no repo, so only a run over exactly one repo can cover it.
    bare_covered = len(repos) == 1
    return {(r, n) for r, n in refs if (r and r not in repos) or (not r and not bare_covered)}


def reason_for(missing):
    prs = ", ".join("this PR" if f"#{n}" == THIS_PR else f"{r or ''}#{n}"
                    for r, n in sorted(missing, key=lambda x: (x[0] or "", int(x[1]))))
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            template = fh.read().strip()
    except Exception:
        template = FALLBACK
    return template.replace("{prs}", prs)


def denial(payload):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if TOOL_RX.match(str(payload.get("tool_name") or "")):
        inp = payload.get("tool_input")
        text = inp.get("text") if isinstance(inp, dict) else None
        if not isinstance(text, str) or not text.strip():
            return None
        sib = _sibling()
        listed = listed_prs(text, sib)
    else:
        bodies = github_bodies(payload)
        if not bodies:
            return None
        sib = _sibling()
        listed = set().union(*(github_refs(body, sib) for body in bodies))
    refs = _comparable(_distinct(listed))
    # A list is two or more PRs; _distinct already folded a bare #N into the
    # repo-qualified ref with its number, so lds#12 and mlg#12 count as two.
    if len(refs) < 2:
        return None
    path = evidence_path(payload)
    if path is None:
        # No transcript, no evidence either way (ai-config#6755): say so and let it through.
        return BlindNotice(payload.get("transcript_path") or "")
    repos, any_repo = turn_checks(path, sib)
    missing = unchecked(refs, repos, any_repo)
    return reason_for(missing) if missing else None


def main():
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if isinstance(reason, BlindNotice):
        print(missing_transcript_context(
            "no-merge-list-without-conflict-check",
            "a cross-PR conflict check (scripts/pr-overlap.py or git merge-tree --write-tree)",
            "compare the listed PRs with each other before listing them for merge, "
            "or say their cross-PR conflicts are unverified.", reason.path))
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

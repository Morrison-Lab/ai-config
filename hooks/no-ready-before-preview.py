#!/usr/bin/env python3
"""Guard: don't call a PR ready for review before its preview has deployed.

Ezra, 2026-11-23: "cai: don't tell me a PR is ready for review when its
preview isn't finished deploying". A project thread told him lds#3130 was
ready for his review while the "Quarto Preview Deploy" run was still in
progress, so the PR carried no preview link and he had to ask where it was.
For a repo that publishes a preview, the rendered preview is what he reviews;
a PR without one is not ready for him yet.

The condition is decidable from the transcript:

    the reply says a named PR is ready for review or merge
    AND no tool result since the last user turn, and after the last push,
        shows that PR's deployed preview

Evidence of a deployed preview is a successful tool result whose text holds a
preview URL for that PR number (`pr-preview/pr-N`, `previews/pr-N`), which the
deploy workflow posts only once the deploy finishes. A `curl` of one PR's own
preview URL that answered 200 counts too, though its output holds no URL: a
coordinator with no GitHub access has no other read (ai-config#6827). A memory note or an
earlier turn does not count, and neither does evidence older than a push,
since a push starts a new deploy. When the transcript shows none and the
sentence names the PR with its repository (`lds#3130`, `.../lds/pull/3130`),
the hook runs scripts/lib/preview_deploy.py's check itself, as it does for a
merge line, since a cloud thread's payload can carry no transcript
(ai-config#6882).

Escapes, each an honest statement rather than a claim of readiness:

  * the sentence is negated ("not ready for review yet");
  * the sentence makes readiness wait on the preview ("ready once the preview
    deploys", "after the preview finishes");
  * the message says the repo publishes no preview ("this repo has no
    preview").

A merge line is held to a stricter bar (Ezra, 2026-12-09: "don't give me
merge lines when the up-to-date preview build isn't deployed",
ai-config#6603). A reply that hands the user a merge line for a PR -- a
fenced or asked-for `merge mcs 275`, `mwc lds 25`, `merge anyway 94` -- needs
a tool result, since the last user turn and the last push, carrying that
PR's stamp from scripts/check-preview-deployed.py (`PREVIEW DEPLOYED:` or
`PREVIEW EXEMPT: <repo>#N`) or its `<repo>#N is FULLY CLEAN` line, which runs
the same check. The stamp counts only as output of one of those two scripts,
and only for the repo it names when the merge line names one. The merge-line
deny repeats on every send, with no per-turn limit. A preview URL does not
count here: the sticky preview comment
keeps its URL across pushes, so it cannot show which head was deployed, and
no prose escape applies, since "this repo has no preview" is what the
script's EXEMPT stamp decides.

Text in code spans, quotes and blockquotes is skipped. Runs at PreToolUse on
the hearthbot reply tools and at Stop, like no-unfetched-pr-state-claim.py.
Fires at most once per distinct text and twice per user turn, and fails OPEN
on any parse trouble.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from tool_names import standard_lines  # ai-config#7004
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

try:
    from transcript_meta import is_real_user_turn as _is_user_turn
    from sibling import load_sibling

    _offer = load_sibling(__file__, "no-offer-to-file.py", "no_offer_to_file", required=True)
    last_assistant_text = _offer.last_assistant_text
    sentence_around = _offer.sentence_around
    strip_code = _offer.strip_code
    _typed = load_sibling(__file__, "no-unfenced-typed-line-ask.py",
                          "no_unfenced_typed_line_ask", required=True)
except Exception:
    sys.exit(0)

REPLY_TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message)$"
)
MAX_FIRES_PER_TURN = 2

_WHO = r"(your|ezra'?s|the user'?s|the|a|human|their)"
READY_RX = re.compile(
    r"\bready (for (" + _WHO + r" )?(review|merge|merge words?|sign-?off|look)"
    r"|for (you|ezra|the user) to (review|merge|look)"
    r"|to (be )?(reviewed|merged?))\b",
    re.I,
)
PR_CONTEXT_RX = re.compile(
    r"\b(PRs?|pull requests?|MRs?|merge requests?)\b|#\d+|/pull/\d+", re.I
)
REF_RX = re.compile(r"#(\d+)\b|/pull/(\d+)\b|\b(?:PR|pull request) (\d+)\b", re.I)
# A PR reference that names its repository, with its owner when it gives one:
# `lds#3130`, `Lacaedemon/sparta#2230` or `.../Morrison-Lab/lds/pull/3130`.
REPO_NUM_RX = re.compile(
    r"(?<![\w.-])((?:[A-Za-z][\w-]*/)?[A-Za-z][\w.-]*)(?:#|/pull/)(\d+)\b")
NEGATED_BEFORE_RX = re.compile(
    r"\b(not|isn'?t|aren'?t|wasn'?t|no longer|nothing|none|never)\b[^.!?,;:\n]{0,20}$",
    re.I,
)
# The PR a question or a plan names, right before "ready" (ai-config#6090).
_ONE_PR = (r"(?:it|this|that|(?:the |this )?(?:PR |pull request )?"
           r"(?:\[[^\]\n]*\]\([^)\s]*\)|[\w./-]*#\d+|\d+)|(?:the|this) (?:PR|pull request))")
# "Is #5 ready for review?" asks; "I'll mark #5 ready for review" plans.
QUESTION_BEFORE_RX = re.compile(r"(?:\A|[.!?:\n]\s*)[ \t*>-]*is " + _ONE_PR + r"\s+\Z", re.I)
QUESTION_AFTER_RX = re.compile(r"\A[^.!\n]{0,80}\?")
PLAN_BEFORE_RX = re.compile(
    r"\b(?:I'?ll|I will|will|to|before|then) mark(?:ing)? " + _ONE_PR + r"\s+(?:as )?\Z", re.I)
WAITS_ON_PREVIEW_RX = re.compile(
    r"\b(once|after|when|until|as soon as)\b[^.!?\n]{0,40}\bpreview", re.I
)
NO_PREVIEW_RX = re.compile(
    r"\b(no|without (a|any)) (PR )?previews?\b"
    r"|\b(has|have|publish(es)?|builds?|deploys?) no (PR )?previews?\b"
    r"|\b(doesn'?t|does not|don'?t|do not) (have|publish|build|deploy) (a |any )?(PR )?previews?\b",
    re.I,
)
QUOTED_RX = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d|^[ \t]*>.*$', re.M)

PREVIEW_URL_RX = re.compile(r"\bpr-?previews?/pr-?(\d+)\b|\bpreviews?/pr-?(\d+)\b", re.I)
# A status line, or curl's `%{http_code}` at the start of a line.
FETCHED_OK_RX = re.compile(r"\bHTTP/[\d.]+\s+200\b|^\s*200\b", re.M)
# At the start of a command, so `echo "curl ..."` fetches nothing.
CURL_RX = re.compile(r"(?:^|[;&|(])\s*(?:\w+=\S*\s+)*curl\s", re.M)
# The stamps scripts/check-preview-deployed.py and check-pr-fully-clean.py
# print; either is evidence for a merge line (ai-config#6603).
STAMP_RX = re.compile(
    r"\bPREVIEW (?:DEPLOYED|EXEMPT): (?P<r1>[\w.-]+(?:/[\w.-]+)?)#(?P<n1>\d+) head\b"
    r"|(?P<r2>[\w.-]+(?:/[\w.-]+)?)#(?P<n2>\d+) is FULLY CLEAN on HEAD\b")
# Only those two instruments' own output counts, never a file or comment
# that happens to quote a stamp.
STAMP_CMD_RX = re.compile(r"check-preview-deployed\.py|check-pr-fully-clean\.py")
# A merge line: a line that starts with a merge word or a per-PR grant
# (`merge mcs 275`, `merge gha 2152 d6004d3`, `merge lds 25, mcs 30`,
# `mwc lds 25`, `merge anyway 94`).
LINE_HEAD_RX = re.compile(r"^\s*(?:merge(?:\s+anyway)?|mwc)\b", re.I)
GRANT_RX = re.compile(
    r"\bmwc\s+(?:[\w./-]+(?:#|\s+))?#?\d+\b|\bmerge\s+anyway\s+(?:[\w./-]+(?:#|\s+))?#?\d+\b", re.I)
# A PR reference inside a merge line: an optional repo (`lds`, `csci201`,
# `Morrison-Lab/lds`) then the number. A number of seven digits or more, or
# one glued to hex letters, is a commit SHA rather than a PR.
PR_REF_RX = re.compile(
    r"(?<![\w./-])(?:(?P<repo>[A-Za-z][\w.-]*(?:/[\w.-]+)?)(?:#|\s+))?#?(?<![\w-])(?P<num>\d{1,6})\b(?![\w-])",
    re.I)
ALL_RX = re.compile(r"\s*(?:them\s+)?all\s*[.!]?\s*$", re.I)
NOT_REPO = {"and", "or", "all", "them", "at", "anyway", "merge", "mwc", "pr", "prs", "then"}
PUSH_CMD_RX = re.compile(r"\bgit\b[^|;&\n]*\bpush\b")
PUSH_TOOL_RX = re.compile(r"^mcp__github__(push_files|create_or_update_file|delete_file)$")


def _blocks(m):
    blocks = (m.get("message") or {}).get("content") or m.get("content")
    return blocks if isinstance(blocks, list) else []


def _result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            str(c.get("text") or "") for c in content if isinstance(c, dict)
        )
    return ""


def _is_push(block):
    name = str(block.get("name") or "")
    if PUSH_TOOL_RX.match(name):
        return True
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    cmd = inp.get("command")
    return isinstance(cmd, str) and bool(PUSH_CMD_RX.search(cmd))


def _preview_numbers(text):
    """The PR numbers whose preview URLs TEXT holds."""
    return {u.group(1) or u.group(2) for u in PREVIEW_URL_RX.finditer(text)}


def turn_state(path):
    """(preview-URL PR numbers, stamped PR numbers, whether a reply went
    through, the turn's index).

    Both sets come from successful tool results since the last user turn; a
    push since then clears every number seen before it.
    """
    deployed, stamped, replies, errored, pushes = set(), set(), set(), set(), set()
    stamp_calls, fetched = set(), {}
    turn = 0
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for idx, line in enumerate(standard_lines(fh)):
                try:
                    m = json.loads(line)
                except Exception:
                    continue
                if not isinstance(m, dict):
                    continue
                if _is_user_turn(m):
                    deployed, stamped, replies, errored, pushes = set(), set(), set(), set(), set()
                    turn = idx
                for b in _blocks(m):
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        if REPLY_TOOL_RX.match(str(b.get("name") or "")):
                            replies.add(b.get("id"))
                        elif _is_push(b):
                            pushes.add(b.get("id"))
                        else:
                            inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                            command = str(inp.get("command") or "")
                            if STAMP_CMD_RX.search(command):
                                stamp_calls.add(b.get("id"))
                            if CURL_RX.search(command):
                                fetched[b.get("id")] = _preview_numbers(command)
                    elif b.get("type") == "tool_result":
                        tid = b.get("tool_use_id")
                        if b.get("is_error"):
                            errored.add(tid)
                            continue
                        if tid in pushes:
                            deployed, stamped = set(), set()
                            continue
                        text = _result_text(b)
                        deployed |= _preview_numbers(text)
                        # One status cannot say which of two URLs answered.
                        if len(fetched.get(tid, ())) == 1 and FETCHED_OK_RX.search(text):
                            deployed |= fetched[tid]
                        if tid not in stamp_calls:
                            continue
                        for u in STAMP_RX.finditer(text):
                            repo = (u.group("r1") or u.group("r2")).lower()
                            stamped.add((repo, u.group("n1") or u.group("n2")))
    except Exception:
        pass
    replied = any(r not in errored for r in replies)
    return deployed, stamped, replied, turn


def find_merge_line(text, stamped, verify=None):
    """(line, missing numbers) for the first merge line without a stamp, or None.

    Fenced lines count as offered; outside fences, a merge word counts where
    the typed-line hook would read it as an ask. `verify(repo, number)`, when
    given, checks a PR the stamps do not cover; a bare number is never
    verified, since the line does not say which repo it means. Every PR the
    message offers is started before the first result is read, so they share
    the budget side by side (ai-config#6668).
    """
    candidates = []
    for f in _typed.FENCE.finditer(text):
        # A fenced line counts when it names a PR or "all", so a code line
        # such as `merge(a, b)` is not read as a merge line.
        candidates += [line for line in f.group(2).splitlines()
                       if LINE_HEAD_RX.match(line)
                       and (pr_refs(LINE_HEAD_RX.sub("", line, count=1))
                            or ALL_RX.match(LINE_HEAD_RX.sub("", line, count=1)))]
    prose, _ = _typed.split_fences(text)
    for s in _typed.SENT.split(prose):
        if _typed.NEGATED.search(s) or _typed.MERGE_ACK.search(s):
            continue
        hits = [m for m in _typed.QUOTED_MERGE.finditer(s)
                if _typed.ASK.search(s) or _typed.COLON_BEFORE.search(s[:m.start()])]
        hits += list(_typed.PLAIN_MERGE.finditer(s))
        for m in hits:
            before = s[:m.start()]
            if _typed.MERGE_REPORTED.search(before) or _typed.SPEAKER.search(before):
                continue
            if _typed.MERGE_STATEMENT.match(s, m.end()):
                continue
            candidates.append(m.group("m"))
        # A per-PR grant (`mwc lds 25`) asked for inline.
        if _typed.ASK.search(s) and not _typed.REPORTED.search(s):
            candidates += [m.group(0) for m in GRANT_RX.finditer(s)]
    offered = [(line, pr_refs(LINE_HEAD_RX.sub("", line, count=1))) for line in candidates]
    if verify:
        for repo, n in (ref for _, refs in offered for ref in refs):
            if repo and not _covered(repo, n, stamped):
                verify.start(repo, n)
    for line, refs in offered:
        missing = sorted({n for repo, n in refs if not _covered(repo, n, stamped)
                          and not (verify and repo and verify(repo, n))}, key=int)
        if missing or (not refs and not stamped):
            return line.strip(), missing
    return None


LIVE_OWNER = "Morrison-Lab"
OTHER_OWNERS = {"sparta": "Lacaedemon"}  # a bare name that is not in LIVE_OWNER
FORMER_OWNERS = {"d-morrison"}  # an old link names one; the repositories moved to LIVE_OWNER
LIVE_BUDGET_S = 20.0  # the hook's timeout in hooks.json is 30 s


def full_name(repo):
    """`owner/name` for a repository a message names (ai-config#7273)."""
    owner, _, name = repo.rpartition("/")
    if owner and owner.lower() not in FORMER_OWNERS:
        return repo
    return f"{OTHER_OWNERS.get(name.lower(), LIVE_OWNER)}/{name}"


def live_verifier(check=None, budget=LIVE_BUDGET_S):
    """A verify(repo, number) that runs the preview check itself.

    A cloud project thread's transcript file can be stale (ai-config#6619),
    so the stamp a check printed may never be seen. Verifying the PR here
    keeps the gate as strict as the check: only DEPLOYED or EXEMPT passes,
    and an error, a timeout or a spent budget denies.

    `verify.start(repo, number)` begins a check without waiting for it. One
    check takes several seconds, so checks run one after another spent the
    budget by the fourth PR of a merge line and denied it (ai-config#6668).
    `verify.unfinished` holds the numbers whose check had not ended in time,
    so the refusal can say so (ai-config#7228).
    """
    import threading
    import time

    # Tests turn this off; off only makes the gate stricter (no live pass).
    if os.environ.get("AI_CONFIG_PREVIEW_LIVE") == "0":
        return None
    if check is None:
        try:
            import preview_deploy
        except Exception:
            return None
        check = preview_deploy.check
    deadline = time.monotonic() + budget
    workers, statuses, unfinished = {}, {}, set()

    def run(key):
        repo, number = key
        try:
            statuses[key] = check(repo, number).status
        except Exception:
            statuses[key] = "error"

    def start(repo, number):
        key = (full_name(repo), number)
        if key not in workers:
            # A daemon thread, so a slow read cannot hold the hook past its timeout.
            workers[key] = threading.Thread(target=run, args=(key,), daemon=True)
            workers[key].start()

    def verify(repo, number):
        start(repo, number)
        key = (full_name(repo), number)
        workers[key].join(max(0.0, deadline - time.monotonic()))
        if key not in statuses:
            unfinished.add(number)
        return statuses.get(key) in ("deployed", "exempt")

    verify.start = start
    verify.unfinished = unfinished
    return verify


def pr_refs(rest):
    """(repo or None, number) for each PR a merge line names, with the owner if given.

    A bare number after a named one inherits its repo (`merge lds 25 and 26`).
    """
    refs, last = [], None
    for m in PR_REF_RX.finditer(rest):
        repo = m.group("repo")
        if repo and repo.lower() in NOT_REPO:
            repo = None
        repo = repo.lower() if repo else last
        last = repo
        refs.append((repo, m.group("num")))
    return refs


def _covered(repo, number, stamped):
    """Whether a stamp covers this PR.

    A merge line that names a repo needs that repo's stamp. A bare number
    (no repo anywhere earlier in the line) is covered by a stamp for that
    number in any repo, since the line alone cannot say which repo it means.
    Owners are compared too, so a stamp for one owner's repository does not
    cover another owner's repository of the same name.
    """
    if repo is None:
        return any(n == number for _, n in stamped)
    return any(n == number and full_name(r).lower() == full_name(repo).lower() for r, n in stamped)


MERGE_LINE_MESSAGE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "messages", "no-ready-before-preview-merge-line.md")
MERGE_LINE_FALLBACK = (
    "[hook: no-ready-before-preview] This message hands the user a merge line (\"{line}\"), "
    "and nothing shows the preview deployed for the current head of {which}. Run "
    "`python3 scripts/check-preview-deployed.py N -R OWNER/REPO` first (ai-config#6603).")


def merge_reason(line, missing, message=MERGE_LINE_MESSAGE):
    """The deny text, read from hooks/messages/ (shared/coding/prose-in-files.md)."""
    which = ", ".join("#" + n for n in missing) if missing else "the PRs it covers"
    try:
        with open(message, encoding="utf-8") as fh:
            paragraphs = [" ".join(p.split()) for p in fh.read().split("\n\n") if p.strip()]
        return "\n\n".join(paragraphs).format(line=line, which=which)
    except (OSError, KeyError, ValueError, IndexError):
        return MERGE_LINE_FALLBACK.format(line=line, which=which)


def _sentence_repos(sentence, number):
    """Repositories the sentence names for PR `number` (`lds#3130`, `.../lds/pull/3130`)."""
    return {m.group(1).lower() for m in REPO_NUM_RX.finditer(sentence)
            if m.group(2) == number and m.group(1).lower() not in NOT_REPO}


def find_claim(prose, deployed, verify=None):
    """(phrase, missing numbers) for the first unsupported readiness claim, or None.

    `verify(repo, number)`, when given, checks a named PR the transcript shows
    no preview for, when the sentence says which repository it is in
    (ai-config#6882: a cloud thread's payload can carry no transcript).
    """
    if NO_PREVIEW_RX.search(prose):
        return None
    for m in READY_RX.finditer(prose):
        if NEGATED_BEFORE_RX.search(prose[max(0, m.start() - 30):m.start()]):
            continue
        before = prose[max(0, m.start() - 300):m.start()]
        if PLAN_BEFORE_RX.search(before) or (
                QUESTION_BEFORE_RX.search(before) and QUESTION_AFTER_RX.match(prose[m.end():])):
            continue
        sentence = sentence_around(prose, m.start(), m.end())
        if not PR_CONTEXT_RX.search(sentence):
            continue
        if WAITS_ON_PREVIEW_RX.search(sentence):
            continue
        named = {next(g for g in r.groups() if g) for r in REF_RX.finditer(sentence)}
        if named:
            if verify:
                for n in named - deployed:
                    for r in _sentence_repos(sentence, n):
                        verify.start(r, n)
            missing = sorted((n for n in named if n not in deployed and not (
                verify and any(verify(r, n) for r in _sentence_repos(sentence, n)))), key=int)
            if not missing:
                continue
            return m.group(0), missing
        if deployed:
            continue
        return m.group(0), []
    return None


def reason_for(phrase, missing):
    which = ", ".join("#" + n for n in missing) if missing else "the PR it names"
    return (
        "[hook: no-ready-before-preview] This message says a PR is ready "
        f"(\"{phrase.strip()}\"), and nothing since the last user turn, or since "
        f"the last push, shows the deployed preview of {which}. Ezra, "
        "2026-11-23: \"don't tell me a PR is ready for review when its preview "
        "isn't finished deploying\".\n\n"
        "Read the PR's comments or its preview deploy run now. When the preview "
        "comment is there, link the preview in the reply. When the deploy is "
        "still running, say so and that the PR will be ready once the preview "
        "deploys, and set a wake to check it. If the repo publishes no preview, "
        "say that in the message. Name the PR with its repository "
        "(`lds#3130` or its URL): where the payload carries no transcript "
        "(ai-config#6882), the hook then checks that PR's preview itself."
    )


def late_note(verify, missing):
    """What to add to a refusal when the hook's own check ran out of time."""
    late = sorted(verify.unfinished & set(missing), key=int) if verify else []
    if not late:
        return ""
    return ("\n\nThe hook's own check of " + ", ".join("#" + n for n in late)
            + " ran out of time, so its preview may be deployed: send the message again.")


def _may_fire(text, path, turn):
    scope = hashlib.sha256(f"{path}\0{turn}".encode()).hexdigest()[:16]
    key = hashlib.sha256(text.encode()).hexdigest()[:16]
    ledger = os.path.join(tempfile.gettempdir(), f".claude-ready-preview-guard-{scope}")
    try:
        with open(ledger, encoding="utf-8") as fh:
            seen = fh.read().split()
    except Exception:
        seen = []
    if key in seen or len(seen) >= MAX_FIRES_PER_TURN:
        return False
    try:
        with open(ledger, "a", encoding="utf-8") as fh:
            fh.write(key + "\n")
    except Exception:
        pass
    return True


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    path = payload.get("transcript_path") or ""
    tool_name = payload.get("tool_name")

    if tool_name is not None:
        if not REPLY_TOOL_RX.match(str(tool_name)):
            return 0
        inp = payload.get("tool_input")
        text = inp.get("text") if isinstance(inp, dict) else None
        if not isinstance(text, str) or not text.strip():
            return 0
        deployed, stamped, _, turn = turn_state(path)
    else:
        text = last_assistant_text(path)
        if not text:
            return 0
        deployed, stamped, replied, turn = turn_state(path)
        if replied:
            return 0

    # One verifier serves both checks: two would each spend the whole budget,
    # past the hook's own timeout (ai-config#7228).
    verify = None
    merge_hit = find_merge_line(text, stamped)
    if merge_hit:
        verify = live_verifier()
        merge_hit = find_merge_line(text, stamped, verify)
    prose = QUOTED_RX.sub(" ", strip_code(text))
    hit = None if merge_hit else find_claim(prose, deployed)
    if hit and hit[1]:
        verify = verify or live_verifier()
        hit = find_claim(prose, deployed, verify)
    # A merge line is denied every time until a stamp is in view, so the
    # per-turn fire limit that tempers the readiness check does not apply.
    if not merge_hit and (not hit or not _may_fire(text, path, turn)):
        return 0
    reason = merge_reason(*merge_hit) if merge_hit else reason_for(*hit)
    reason += late_note(verify, (merge_hit or hit)[1])
    if tool_name is not None:
        out = {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}
    else:
        out = {"decision": "block", "reason": reason}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

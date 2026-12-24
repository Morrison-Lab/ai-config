#!/usr/bin/env python3
"""PreToolUse DENY: a PR merge with no `check-pr-fully-clean.py` pass for its head.

## The failure this exists for

On 2026-10-26 two thread sessions merged psw#354 (at 6ebf005) and gha#1239 (at
f450d6f) under a standing `mwc` without a `check-pr-fully-clean.py` run that
exited 0 on the head being merged. psw#354's only run had been made while
`build / build` was still pending. The rule was in project memory and
AGENTS.md, and both sessions knew it. It had happened before (ai-config#4399,
2026-10-08; ai-config#4538, 2026-10-15), and each time a hook "warned".

## Why the existing hooks did not stop it

* `no-unauthorized-merge.py` gates PERMISSION (the `mwc` grant), not
  cleanliness. A standing grant satisfied it.
* `enforce-mwc-review-gate.py` gates the live review state read from GitHub,
  not the instrument, and not the cloud case where it cannot run.
* `warn-merge-without-fully-clean.py` is the right idea and only WARNS (its
  docstring says it was "intended to be promoted to a deny once its
  false-positive rate is measured"). A warning arrives as context the session
  can read past. It also ties a run to the PR NUMBER, never to the HEAD SHA,
  so a run from before the last push, or one made while a check was pending,
  can pass; it credits only a Bash run in this transcript, which a cloud
  session can in fact produce (the checker builds a REST payload in a cloud
  container; before ai-config#4746 this was believed to need a Remote Control
  session, with the result relayed back as a message); and
  it lets a merge naming no PR number through.

## The condition (all must hold, or the merge is DENIED)

1. The merge names its PR (repo, number) and EXPECTED HEAD SHA (40 hex):
   `expectedHeadSha` on the MCP tool, `--match-head-commit` on `gh pr merge`,
   `-f sha=` on `gh api .../merge`, `"sha"` in a `curl` body. Pinning the sha
   is what lets GitHub itself refuse a merge if the head moved after the run.
2. The transcript holds the instrument's own line
   `<owner>/<repo>#<N> is FULLY CLEAN on HEAD <sha8>! [stale-base rule]` for that repo, that
   number, and a sha that is a prefix of the merge's sha. That line is printed
   only on exit 0, so it IS the exit status; it is tied to the head by
   construction, which makes "after the last push" a non-question: a push
   changes the head, and the old line no longer matches.
3. The line is in a RESULT, not in the model's own words. Accepted sources:
   * a Bash result whose command RAN the instrument (command word or an
     interpreter's first operand), with no `echo`/`printf`/`cat`/`tee` in the
     same command able to print it, and not a subagent's.
   A RELAYED line (user-role text, or the result of a message-reading tool
   such as `ReadNotifications` or `mcp__hearthbot__read_*`) is never credited
   (ai-config#6831): it carries no command whose flags the hook can read, and
   a peer session can write any text. A cloud session runs the checker
   itself (ai-config#4746). The assistant's own prose, and tool INPUTS,
   never count either.
4. A "NOT fully clean" line in the same Bash result vetoes it.
5. A Bash run whose arguments waive evidence is not credited
   (ai-config#5959; Ezra's card, 2026-12-16): never one with `--from-json` or
   a `--quorum` below 1, and one with `--reviewer-out-of-quota` only when the
   line before its FULLY CLEAN line is the checker's confirmation that a clean
   adversarial self-review of the full head SHA is posted on the PR.

No escape variable: a gate with a reflex escape stops being a gate
(`feedback-fix-wrong-gate-never-override`). A checker that looks wrong is
fixed or its input corrected, then re-run.

The one path past condition 2 is the USER'S OWN TYPED WORDS: an explicit
"merge it anyway" (or "override the merge check") in a user-role text block,
including a relayed `<cited author="user">` entry (Ezra, 2026-11-02, epi202#4).
A wake message that declares a trust other than `principal`, or a sender
other than `human`, is skipped; one that declares neither is read. A
decision-card tap is not typed words either, since the agent wrote the card.

A second path is a waiver he TAPS on a decision card (Ezra, 2026-11-19,
ai-config#5892: a repository with no workflows and no review bot can never
pass the checker, and his tapped waiver on quarto.test.book#7 and
test.quarto.website#3 was refused). The agent writes a card's text, so a tap
is held to more than typed words are: `tapped_waivers` lists the conditions,
and the waiver covers only the pull requests the card names.
A card reading "Waive OpenCode" is no such waiver: `opencode_waived` reads it,
and the typed "waive opencode", for `enforce-mwc-review-gate.py`, which then
excuses OpenCode runs that never finished (ai-config#7186).
The agent cannot supply it: the coordinator's `<note>`, a cited coordinator
entry, system reminders, tool results and the assistant's prose never count,
and a negated phrase does not. Condition 1 (PR, repo, 40-character sha pin)
still holds, and the merge is logged on stderr.

## The `mwr` grant (ai-config#3946)

Under the user's own typed `mwr` or `mwrs` (read by
`no-unauthorized-merge.py`'s `transcript_mwr_grant`, for this PR), the
checker's `--mwr` pass line
`<owner>/<repo>#<N> is MERGE-READY under mwr (review not evaluated) on HEAD <sha40>! [stale-base rule]`
stands in for the FULLY CLEAN line in condition 2. Conditions 1, 3 and 4
are unchanged: the same sha pin, repo, number, sources and veto. The line
is narrower still (round 5): it counts only as the last non-empty line of
a Bash run of `$CLAUDE_PLUGIN_ROOT/scripts/check-pr-fully-clean.py` alone,
never a checkout's copy, and only when it names the `-R` repository and
PR number of that same command. Without
the grant a MERGE-READY line satisfies nothing, and any error reading the
grant or the line counts as no grant (fails closed). An `echo` argument
holding "ready" is a possible forgery, as one holding "clean" is, and so
is any `echo` argument holding a backslash and any `echo -e`, on either
line, since escapes can spell either word.

A merge credited by the MERGE-READY line, not a FULLY CLEAN line, also
passes the live re-checks of `enforce-mwc-review-gate.py`
(`fetch_mwr_live`, `mwr_live_problem`; round 8), read in this hook call,
whatever the review gate decided: no DISMISSED, CHANGES_REQUESTED or
REJECTED review, nothing under `.github/` in the live base...head compare,
and a live head equal to the pinned sha. A problem or a failed read denies.

Under an mwr grant with no other user-given authority (`mwr_only_grant`,
round 9), a FULLY CLEAN line does not count at all: the merge needs the
MERGE-READY line and the live re-checks, whatever else the transcript holds.
The other authority (`other_merge_authority`, round 10) is what
`no-unauthorized-merge.py` reads: the user's typed `mwc`
(`transcript_merge_grant`, never the `.mwc` marker the agent can write), a
typed "merge ... PR N" naming the PR, the standing per-repository grant and
the standing infra-PR grant. `ALLOW_MERGE=1` never counts. An unreadable
grant counts as none, so the merge stays on the mwr path.

An mwr-only merge has one route (`mwr_route_problem`, round 12): the MCP
merge tool, with only the tool schema's keys, a digit `pullNumber` and an
`expectedHeadSha` of 40 lowercase hex characters. A gh, gh api or curl
merge is denied before any other check, since this hook reads such a
command differently from gh, curl and the server (ai-config#5959).
The same route is required of any merge the MERGE-READY line credits, under
a typed `mwc`, a named grant or any other authority as well (round 13). A
merge credited by a FULLY CLEAN line or the typed override keeps every
route. This check fails closed, so it is the backstop when
`no-unauthorized-merge.py` steps aside for `ALLOW_MERGE=1` or an
`allow_merge` input key.

## Recognised merge routes

`mcp__github__merge_pull_request`; `gh pr merge`; `gh api -X PUT
repos/o/r/pulls/N/merge`; `curl -X PUT .../repos/o/r/pulls/N/merge`; and a
`gh api graphql` call naming `mergePullRequest`, which cannot be tied to a
PR and is denied outright (use `gh pr merge`). Command position comes from
`scripts/lib/shellcmd.py`, so an echoed, grepped or heredoc-quoted merge is
inert.

LIMITS
------
* The typed path reads a wake's `<message>` elements as the harness wrote them.
  If a harness ever left a literal `</message>` unescaped inside a peer
  message's body, the text after it would read as a new element.
* A tap is told from typed words by its shape alone. A whole message the user
  types that opens with `Chose "`, holds `" on the decision card asking "`
  and ends with a quote mark is read as a tap and gives no override.
* The trust and sender checks read the whole `<message>` tag, so the user's
  own message is skipped if another attribute's value holds text such as
  `trust=peer`. Both limits refuse a merge and never allow one.
* A wake `<message>` with neither a `trust` nor a `from` attribute is read, as
  it was before those attributes were checked.
* `mcp__github__enable_pr_auto_merge` merges later with no sha and is not
  covered here; `no-unauthorized-merge.py` still gates it.
* GitHub web UI merges and merges by another session or the `@claude` agent
  are not seen.
* Fails OPEN when the payload or transcript is unreadable (some harnesses
  supply no transcript); a broken `shellcmd` import writes one STDERR line.
"""
import html
import json
import os
import re
import sys
import urllib.parse

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"block-merge-without-clean-checker: cannot load scripts/lib/sibling.py "
          f"({_exc}); using the raw JSONL reader", file=sys.stderr)
    load_sibling = None


# `records` normalizes Antigravity `PLANNER_RESPONSE` / `GENERIC` /
# `SYSTEM_MESSAGE` records into `_agy_blocks` (`tool_use` and `tool_result`);
# without the sibling the hook reads raw JSONL and still gates
# (scripts/lib/sibling.py).
_SIB_WMWFC = None
if load_sibling is not None:
    _SIB_WMWFC = load_sibling(__file__, "warn-merge-without-fully-clean.py", "_sib_wmwfc")


def _raw_records(path):
    """Yield each JSON object line of the transcript, skipping the rest."""
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if isinstance(rec, dict):
                yield rec


_records = getattr(_SIB_WMWFC, "records", None) or _raw_records
try:
    from shellcmd import simple_commands, strip_env, shell_c_expansions
except Exception as _exc:  # broken install: degrade, never block
    print(f"block-merge-without-clean-checker: cannot load "
          f"scripts/lib/shellcmd.py ({_exc}); no gate will run", file=sys.stderr)
    simple_commands = strip_env = shell_c_expansions = None
try:
    import card_answer
except Exception as _exc:  # no tap parser: a tapped waiver is never read
    print(f"block-merge-without-clean-checker: cannot load "
          f"scripts/lib/card_answer.py ({_exc}); tapped waivers are refused",
          file=sys.stderr)
    card_answer = None
try:
    import push_delete_approval
    import transcript_meta
except Exception as _exc:  # no reader of the user's words: no OpenCode waiver
    print(f"block-merge-without-clean-checker: cannot load the readers of the "
          f"user's own messages ({_exc}); OpenCode waivers are refused",
          file=sys.stderr)
    push_delete_approval = transcript_meta = None

SHELL_TOOLS = frozenset({"Bash", "bash", "PowerShell", "run_command",
                         "execute_command", "terminal", "shell"})
MCP_MERGE_TOOL = "mcp__github__merge_pull_request"
INSTRUMENT = "check-pr-fully-clean.py"
# The only Bash command whose output can supply the `--mwr` MERGE-READY line
# (ai-config#3946): the checker run alone, with plain arguments (no quotes,
# braces, expansions, globs, pipes or redirects but `2>&1`). A printer
# denylist cannot be completed (brace expansion, `python3 -c`, `awk`), so the
# MERGE-READY line uses this allowlist instead. No trailing `echo` is
# allowed, since only the run's last line is credited (round 5, finding 2).
# The FULLY CLEAN line uses the wider allowlist RX_FULLY_CLEAN_CMD below.
RX_INSTRUMENT_ALONE = re.compile(
    r"\A[ \t]*(?:(?:python3?|py)[ \t]+)?(?P<script>(?:[A-Za-z]:)?(?:[\w./-]*/)?check-pr-fully-clean\.py)"
    r"(?P<args>(?:[ \t]+[\w./:=,@+-][\w./#:=,@+-]*)*)(?:[ \t]+2>&1)?[ \t]*\n?\Z")
# The Bash commands whose output can supply the FULLY CLEAN line
# (ai-config#5959). A printer denylist cannot be completed (brace expansion,
# `python3 -c`, `awk` each printed a forged line beside a real run), so this
# is an allowlist of the shapes agents actually use: the checker with plain
# arguments, optionally after one `cd <path> &&`, optionally under a
# duration wrapper (`timeout 300`, `timeout -k 10 -s KILL 300`), optionally
# with `2>&1`, and optionally followed by the fixed status print
# `; echo "exit=$?"`. The script may be named through `$CLAUDE_PLUGIN_ROOT`
# (consumer repositories have no `scripts/` of their own) or by a Windows
# path. Nothing else may share the command: no pipe, since `| head -3` or
# `| tail -1` can make an agent-controlled NOTE line the last line and cut
# the "NOT fully clean" block the veto reads.
# The `cd` and the wrapper are stripped by `_fully_clean_core` first, so no
# pattern repeats an alternation (scripts/check_regex_patterns.py).
RX_FULLY_CLEAN_CD = re.compile(r"\A[ \t]*cd[ \t]+(?:-P[ \t]+)?[\w./~+-]+[ \t]*&&[ \t]*")
FULLY_CLEAN_WRAPPERS = frozenset({"timeout", "nice", "nohup", "stdbuf", "time", "command"})
# A wrapper option that takes the next token as its value.
WRAPPER_VALUE_OPTS = frozenset({"-k", "-s", "-n", "--kill-after", "--signal"})
RX_WRAPPER_ARG = re.compile(r"\A(?:--?[\w-]+(?:=\w+)?|\d+(?:\.\d+)?[smhd]?)\Z")
RX_FULLY_CLEAN_CMD = re.compile(
    r"\A(?:(?:python(?:3(?:\.\d+)?)?|py(?:[ \t]+-3(?:\.\d+)?)?)[ \t]+)?"
    r"(?P<script>(?:\"?\$\{?CLAUDE_PLUGIN_ROOT\}?\"?/|[A-Za-z]:)?"
    r"(?:[\w./~\\-]*[/\\])?check-pr-fully-clean\.py\"?)"
    r"(?P<args>(?:[ \t]+[\w./:=,@+-][\w./#:=,@+-]*)*)(?:[ \t]+2>&1)?"
    r"(?P<status>[ \t]*(?:;|&&|\|\|)[ \t]*echo[ \t]+(?P<q>[\"']?)exit[=:][ \t]?\$\?(?P=q))?"
    r"[ \t]*\n?\Z")
# The line `; echo "exit=$?"` prints after the checker's own last line; only
# a zero status is dropped, since the echo hides the checker's exit code.
RX_EXIT_LINE = re.compile(r"\Aexit[=:] ?(\d+)\Z")
RX_EVIDENCE = re.compile(
    r"([\w.-]+/[\w.-]+)#(\d+) is FULLY CLEAN on HEAD ([0-9a-f]{7,40})!? \[stale-base rule\]")
# The checker's pass line under `--mwr` (ai-config#3946): review verdicts and
# quorum were not evaluated, every other axis was. It stands in for the
# FULLY CLEAN line only under the user's typed `mwr`/`mwrs` grant.
# The sha is the full 40 hex characters (round 6), and `mwr_clears` requires
# it to equal the merge's pinned sha. A checker older than round 6 printed an
# 8-hex prefix there; that line no longer matches, so until the plugin root's
# copy updates, an mwr merge is refused (fails closed).
RX_MWR_EVIDENCE = re.compile(
    r"([\w.-]+/[\w.-]+)#(\d+) is MERGE-READY under mwr \(review not evaluated\) "
    r"on HEAD ([0-9a-f]{40})! \[stale-base rule\]")
# The same line as the run's whole last line, opening with the checker's
# success marker (U+2705) or its cp1252 replacement `?` when a piped stdout
# degraded U+2705 (ai-config#6724), as `check-pr-fully-clean.py --mwr`
# prints it last (round 5, finding 2).
RX_MWR_LAST_LINE = re.compile(rf"(?:{chr(0x2705)}|\?) " + RX_MWR_EVIDENCE.pattern)
# The FULLY CLEAN line as the checker prints it, last (ai-config#5959, #6724).
RX_FULLY_CLEAN_LAST_LINE = re.compile(rf"(?:{chr(0x2705)}|\?) " + RX_EVIDENCE.pattern)
# The checker's confirmation, printed just before its FULLY CLEAN line, that a
# run with `--reviewer-out-of-quota` found a clean adversarial self-review of
# the full head SHA posted on the PR (ai-config#5959; Ezra's card,
# 2026-12-16). A piped stdout can degrade U+2713 to `?` as it does U+2705.
RX_WAIVER_CONFIRM_LINE = re.compile(
    rf"(?:{chr(0x2713)}|\?) out-of-quota waiver: clean adversarial self-review of "
    r"([\w.-]+/[\w.-]+)#(\d+) HEAD ([0-9a-f]{40}) is posted on the PR \(ai-config#5959\)")
# The checker's confirmation, printed just before its FULLY CLEAN line, that
# the PR's CI OpenCode review is clean on the full head SHA (gha#2294). That
# review is the non-Claude read, so `warn-merge-without-cross-harness-review.py`
# credits a merge whose pinned head carries it (`ci_read_clears`).
RX_CI_READ_LINE = re.compile(
    rf"(?:{chr(0x2713)}|\?) non-Claude read: OpenCode CI review is CLEAN on "
    r"([\w.-]+/[\w.-]+)#(\d+) HEAD ([0-9a-f]{40}) \(gha#2294\)")
# The checker's options that waive or replace evidence (ai-config#5959;
# Ezra's card, 2026-12-16). A run with `--from-json` scores a payload the agent
# supplied, and a `--quorum` below 1 asks to waive the clean review, so neither
# run's FULLY CLEAN line ever counts. The current checker fails closed on such
# a quorum and prints a non-matching pass line under `--from-json`; refusing
# the flags here also covers an older checker copy. argparse accepts any
# unambiguous prefix and `--flag=VALUE`, so an option token is matched as a
# prefix of the full name. The payload flag is MWR_PAYLOAD_FLAGS, shared with
# the mwr path.
WAIVER_QUORUM_FLAG = "--quorum"
WAIVER_OUT_OF_QUOTA_FLAG = "--reviewer-out-of-quota"
RX_POSITIVE_INT = re.compile(r"\A[1-9]\d*\Z")
RX_NOT_CLEAN = re.compile(r"NOT fully clean", re.IGNORECASE)
RX_SHA40 = re.compile(r"^[0-9a-fA-F]{40}$")
RX_API_MERGE = re.compile(
    r"repos/([^/\s]+/[^/\s]+)/pulls/(\d+)/merge/?(?:\?.*)?$")
# gh api options that take a value, so the endpoint is the first token that
# is neither an option nor one of these options' values.
GH_API_VALUE_OPTS = frozenset({
    "-X", "--method", "-F", "--field", "-f", "--raw-field", "-H", "--header",
    "--input", "-q", "--jq", "-t", "--template", "--hostname", "--cache",
    "-p", "--preview"})
RX_LOOSE_MERGE = re.compile(r"pulls/\S*/merge")
RX_BODY_SHA = re.compile(r"""["']?sha["']?\s*[:=]\s*["']?([0-9a-fA-F]{7,40})""")

DENY_TEXT = (
    "BLOCKED: merging {target} needs {need}.\n\n"
    "{why}\n\n"
    "What to do:\n"
    "1. Get the head SHA: the PR's `head.sha` (40 hex).\n"
    "2. Run `python3 scripts/{inst} {num} -R {repo}` (local or Bash), and see "
    "exit 0 with the line `{repo}#{num} is FULLY CLEAN on HEAD <sha8>! [stale-base rule]`.\n"
    "   The same command works in a cloud session: with CLAUDE_CODE_REMOTE=true "
    "and a GITHUB_TOKEN or GH_TOKEN set, `-R` makes the checker build its own REST "
    "payload (an older checkout lacks this: update it, since a `--from-json` run "
    "is not credited). Run it in THIS session so its line is in this "
    "transcript; a line relayed by message is never credited "
    "(ai-config#6831).\n"
    "   Run the checker on its own with literal arguments: only a command "
    "that is the checker alone is credited, optionally after one `cd <path> &&`, "
    "under `timeout <secs>`, with `2>&1`, or followed by `; echo \"exit=$?\"`. "
    "Outside ai-config, name the plugin's copy: "
    "`python3 \"$CLAUDE_PLUGIN_ROOT/scripts/{inst}\" ...`. "
    "Anything else in the command (a pipe, `$(...)` such as "
    "`--annotations-read $(cat ids.txt)`, a second command) is not credited, "
    "and only the run's last line, naming the command's own PR, counts.\n"
    "   A run with `--from-json` or `--quorum 0` is never credited. A run with "
    "`--reviewer-out-of-quota` is credited only when a clean adversarial "
    "self-review of the full head SHA is posted on the PR and the checker "
    "prints its `out-of-quota waiver` confirmation just before the FULLY CLEAN "
    "line (ai-config#5959).\n"
    "3. Retry the merge with the full head SHA pinned "
    "(`expectedHeadSha` / `--match-head-commit`). A run made while a check "
    "was pending, or before the last push, names the wrong state and does "
    "not match.\n"
    "Do not infer a pass from an earlier or near-final run, and do not merge "
    "over a checker that looks wrong: fix the checker or its input, then "
    "re-run (psw#354 and gha#1239, 2026-10-26)."
)


def _basename(tok):
    return os.path.basename(tok.strip("'\"").replace("\\", "/"))


def _flag_value(args, names):
    for i, tok in enumerate(args):
        for name in names:
            if tok == name and i + 1 < len(args):
                return args[i + 1]
            if tok.startswith(name + "="):
                return tok[len(name) + 1:]
    return None


def _known_repo(value):
    return None if not value or "{" in value else value


def _is_put(args):
    """True when *args* set the method to PUT as `-X PUT`, `-XPUT`, `-X=PUT`,
    `--method=PUT`, or `-X` inside a short-flag cluster such as `-iXPUT` or
    `-iX PUT` (ai-config#5959). curl's `-T` upload, also a PUT, is read by
    the curl branch of `_argv_merge`."""
    for i, tok in enumerate(args):
        nxt = args[i + 1] if i + 1 < len(args) else ""
        name, eq, val = tok.partition("=")
        # curl takes a unique prefix of a long option (`--upload-fi` is one;
        # `--req` is ambiguous with `--request-target` and curl refuses it),
        # so any prefix is read as the option, which only adds denies.
        if name.startswith("--"):
            if len(name) >= 5 and ("--request".startswith(name)
                                   or "--method".startswith(name)):
                if (val if eq else nxt).upper() == "PUT":
                    return True
        elif tok == "-X":
            if nxt.upper() == "PUT":
                return True
        elif tok.startswith("-") and "X" in tok:
            value = tok[tok.index("X") + 1:].lstrip("=") or nxt
            if value.upper() == "PUT":
                return True
    return False


def _is_upload(tok):
    """True for curl's `--upload-file` (or an abbreviation curl accepts, such
    as `--upload-fi`), and for a short cluster holding `T` before any option
    that takes a value (`-T`, `-sT`, `-4T`, `-#T`, `-Tbody.json`): curl sends
    that as a PUT. `-HAuthorization: Token x` and `-o/tmp/OUT.TXT` are not
    uploads: the `T` is inside the value (#5959 review)."""
    name = tok.split("=", 1)[0]
    if name.startswith("--"):
        return len(name) >= 5 and "--upload-file".startswith(name)
    if not tok.startswith("-"):
        return False
    for ch in tok[1:]:
        if ch == "T":
            return True
        if ch in CURL_SHORT_VALUE_OPTS:
            return False
    return False


# curl short options that take a value: the rest of a cluster is that value.
# Checked against `curl --help all` (8.5.0); `-a` (--append) is boolean.
CURL_SHORT_VALUE_OPTS = frozenset("AbcCdDeEFhHKmoPQrtuUwxXyYz")


def _api_target(args):
    """(num, repo) of the `.../pulls/N/merge` URL in *args*, else None.

    Two tokens naming different merges, such as a decoy URL in a `-f` field
    beside the real endpoint, leave the target unknown, `(None, None)`, so
    the merge is denied rather than credited to the decoy (ai-config#5959).
    """
    hits, unread = [], False
    for raw in args:
        # Percent-decoded, so `%6Derge` or `pull%73` is still read as a merge.
        tok = urllib.parse.unquote(raw)
        m = RX_API_MERGE.search(tok.strip("'\""))
        if m:
            hits.append((int(m.group(2)), _known_repo(m.group(1))))
        elif RX_LOOSE_MERGE.search(tok):
            # A merge URL the strict pattern cannot read (a `#fragment`, a
            # curl glob `[355-355]`) may still be sent (#5959 review).
            unread = True
    if not hits:
        return (None, None) if unread else None
    return hits[0] if len(set(hits)) == 1 and not unread else (None, None)


def _gh_api_target(args):
    """(num, repo) when gh api's endpoint, its first positional argument, is
    a `pulls/N/merge` URL; (None, None) when a merge URL appears elsewhere
    (a field value) and so cannot be tied to the endpoint; else None."""
    i, positional, field = 0, [], []
    while i < len(args):
        tok = args[i]
        # A value-taking option, alone or ending a short cluster (`-iX PUT`),
        # takes the next token as its value.
        takes_value = tok in GH_API_VALUE_OPTS or (
            tok.startswith("-") and not tok.startswith("--") and len(tok) > 2
            and tok[1:].isalpha() and "-" + tok[-1] in GH_API_VALUE_OPTS)
        if takes_value:
            field.append(tok)
            if i + 1 < len(args):
                field.append(args[i + 1])
            i += 2
            continue
        (field if tok.startswith("-") else positional).append(tok)
        i += 1
    endpoint = positional[0] if positional else None
    # Strict merge URLs anywhere (a decoy field included) must agree with
    # the endpoint; an unreadable one counts only outside field values, so a
    # commit message that mentions a merge URL is not a second merge.
    hits = [h for h in (_api_target([t]) for t in positional + field
                        if RX_API_MERGE.search(t.strip("'\""))) if h]
    loose = _api_target(positional)
    if not hits and loose is None:
        return None
    own = _api_target([endpoint]) if endpoint else None
    agree = own is not None and own[0] is not None and all(h == own for h in hits)
    return own if agree and loose == own else (None, None)


def _flag_values(args, names):
    """Every value given to any of *names* in *args*, in order.

    A token that is itself the value of a preceding value-taking option
    (`-b -Rx/y`, `-t -sRx/y`) is that option's text, not a flag, so it is
    skipped (#5959 review).  A short cluster is read as pflag reads it: in
    `-bRx/y`, `-b` takes `Rx/y` as its value, so it gives no repo."""
    out, skip = [], False
    for i, tok in enumerate(args):
        if skip:
            skip = False
            continue
        skip = _takes_value(tok)
        for name in names:
            if tok == name and i + 1 < len(args):
                out.append(args[i + 1])
            elif tok.startswith(name + "="):
                out.append(tok[len(name) + 1:])
            elif (len(name) == 2 and tok.startswith(name)
                  and len(tok) > 2):
                # pflag's attached shorthand, `-Rowner/repo` (#5959 review).
                out.append(tok[2:])
            elif (len(name) == 2 and tok.startswith("-")
                  and not tok.startswith("--") and name[1] in tok[2:]):
                # A cluster such as `-sR x/y` or `-sRx/y`: the shorthand
                # counts only as the cluster's first value-taking letter.
                at = _cluster_value_at(tok)
                if at is not None and tok[at] == name[1]:
                    out.append(tok[at + 1:] or
                               (args[i + 1] if i + 1 < len(args) else ""))
    return out


# Host-agnostic, as gh's own URL parser is: any scheme case, host, or port.
RX_PR_URL_REPO = re.compile(r"(?i)^['\"]?https?://[^/\s]+/([^/\s]+/[^/\s]+)/pull/\d+")
# gh pr merge options that take a value, so their values are not selectors.
GH_PR_MERGE_VALUE_OPTS = ("-R", "--repo", "-t", "--subject", "-b", "--body",
                          "-F", "--body-file", "--match-head-commit", "-A",
                          "--author-email")
# gh pr merge's boolean shorthands: --delete-branch, --merge, --rebase,
# --squash, and cobra's --help.
GH_PR_MERGE_BOOL_SHORT = frozenset("dmrsh")


def _cluster_value_at(tok):
    """Index in short cluster *tok* of its first letter that is not a boolean
    shorthand of gh pr merge, as pflag walks it, or None.  pflag gives that
    letter the rest of the cluster, or the next token when it is last."""
    if not tok.startswith("-") or tok.startswith("--"):
        return None
    for at, ch in enumerate(tok[1:], 1):
        if ch not in GH_PR_MERGE_BOOL_SHORT:
            return at
    return None


def _gh_pr_url_repos(args):
    """owner/repo of every PR URL selector in *args*: gh merges in the URL's
    repository whatever `-R` says, so it joins the repos compared. Option
    values (a `--body` that mentions a PR URL) are skipped."""
    out, skip = [], False
    for tok in args:
        if skip:
            skip = False
            continue
        if _takes_value(tok):
            skip = True
            continue
        m = None if tok.startswith("-") else RX_PR_URL_REPO.search(tok)
        if m:
            out.append(m.group(1))
    return out


def _field_sha(args):
    """sha from `-f sha=X`, `-F sha=X`, `--field sha=X`, or a JSON body.

    gh keeps the LAST value of a repeated field, so the last sha is the pin;
    two different shas leave it unknown (None), which the caller refuses.
    Attached forms (`-fsha=X`, `--field=sha=X`) are read too (#5959 review).
    """
    found = []
    for i, tok in enumerate(args):
        cand, body = None, False
        if tok in ("-f", "-F", "--field", "--raw-field") and i + 1 < len(args):
            cand = args[i + 1]
        elif tok in ("-d", "--data", "--data-raw", "--json") and i + 1 < len(args):
            cand, body = args[i + 1], True
        elif tok.startswith(("--field=", "--raw-field=")):
            cand = tok.split("=", 1)[1]
        elif tok.startswith(("--data=", "--data-raw=")):
            cand, body = tok.split("=", 1)[1], True
        elif tok.startswith(("-f", "-F")) and len(tok) > 2:
            cand = tok[2:]
        elif tok.startswith("-d") and len(tok) > 2:
            cand, body = tok[2:], True
        elif tok.startswith("sha="):
            cand = tok
        if cand:
            # gh sends a field literally, so only a body is decoded as JSON.
            if body and "\\" in cand:
                # A JSON escape can spell a hidden `sha` key or value that
                # the server decodes and the pattern does not (#5959 review).
                return None
            # Every sha in the candidate: a JSON body with a duplicate key
            # keeps the last, so two different values leave the pin unknown.
            found.extend(RX_BODY_SHA.findall(cand))
    if not found or len(set(found)) > 1:
        return None
    return found[-1]


def _takes_value(tok):
    """True when gh pr merge reads the next token as *tok*'s value: a
    value-taking option, or a short cluster ending in one (`-sb 9`)."""
    if tok in GH_PR_MERGE_VALUE_OPTS:
        return True
    if len(tok) < 3:
        return False
    # The cluster's first value letter takes the next token only when it is
    # the last letter (`-bt` is `--body t`, #5959 review).  An unknown letter
    # makes gh refuse the command, so nothing is consumed.
    at = _cluster_value_at(tok)
    return (at == len(tok) - 1 and "-" + tok[at] in GH_PR_MERGE_VALUE_OPTS)


def _gh_pr_number(args):
    skip = False
    for tok in args:
        if skip:
            skip = False
            continue
        if _takes_value(tok):
            skip = True
            continue
        if tok.startswith("-"):
            continue
        if tok.isdigit():
            return int(tok)
        # Only a URL with a scheme is a PR URL to gh; `github.com/o/r/pull/9`
        # without one is a branch name (#5959 review).
        # Anchored like gh's pullURLRE: the FIRST `/o/r/pull/N` of the path,
        # so a second `/pull/N` later in the URL is never the number.  This
        # reads the raw token; gh decodes the path first, so an encoded `%2F`
        # can split the readings (the repo then reads as garbage and fails
        # closed).
        m = re.search(r"(?i)^['\"]?https?://[^/\s]+/[^/\s]+/[^/\s]+/pull/(\d+)", tok)
        if m:
            return int(m.group(1))
    return None


def _argv_merge(rest):
    """(num|None, repo|None, sha|None) when argv *rest* merges a PR, else None.

    num None means the merge cannot be tied to a PR; "graphql" in the third
    slot of the returned tuple's num marks a GraphQL merge.

    This reads argv, not gh's own parsing. Where the two could disagree in
    the ways found so far, the merge is left untied and denied: a merge URL
    anywhere but gh api's endpoint, two different or unreadable merge URLs,
    two different repositories among `-R`/`--repo` (attached `-RX` too) and
    a PR URL selector, two different `sha` values or `--match-head-commit`
    pins, and a curl `-T` upload's unreadable body (ai-config#5959).
    Merge URLs are percent-decoded before they are read.
    Known gap: a sha in a field the server ignores is read as a pin.
    An mwr-only merge no longer takes this route (round 12); ordinary and
    mwc merges still do.
    """
    if not rest:
        return None
    head = _basename(rest[0])
    if head == "gh":
        i = 1
        while i < len(rest) and rest[i].startswith("-"):
            i += 2 if rest[i] in ("-R", "--repo") else 1
        sub = rest[i:i + 2]
        if sub == ["pr", "merge"]:
            args = rest[i + 2:]
            repos = (_flag_values(rest[1:i], ("-R", "--repo"))
                     + _flag_values(args, ("-R", "--repo"))
                     + _gh_pr_url_repos(args))
            if len({r.lower() for r in repos}) > 1:
                # gh merges in one of them; which one is gh's parsing, not
                # ours, so the merge cannot be tied to a repo (#5959).
                return (None, None, None)
            repo = repos[-1] if repos else None
            # pflag keeps the last of a repeated flag; two different pins
            # leave the pin unknown, which the caller refuses.
            pins = _flag_values(args, ("--match-head-commit",))
            pin = pins[-1] if len(set(pins)) == 1 else None
            return (_gh_pr_number(args), _known_repo(repo), pin)
        if rest[i:i + 1] == ["api"]:
            args = rest[i + 1:]
            # enqueuePullRequest adds the PR to a merge queue, which merges it
            # once checks pass, so it is a merge too (ai-config#6803).
            if "graphql" in args and any(
                    m in t for t in args
                    for m in ("mergePullRequest", "enqueuePullRequest")):
                return (None, None, None)
            if _is_put(args):
                hit = _gh_api_target(args)
                if hit:
                    return hit[0], hit[1], _field_sha(args)
    elif head == "curl":
        args = rest[1:]
        hit = _api_target(args)
        # `-T`/`--upload-file` sends a PUT whose body this cannot read, so
        # the merge is gated with its pin unknown (#5959 review).
        upload = any(_is_upload(t) for t in args)
        if hit and upload:
            return hit[0], hit[1], None
        if hit and _is_put(args):
            return hit[0], hit[1], _field_sha(args)
    return None


def _shell_command(tool_input):
    if not isinstance(tool_input, dict):
        return None
    cmd = (tool_input.get("command") or tool_input.get("CommandLine")
           or tool_input.get("cmd") or tool_input.get("script"))
    return cmd if isinstance(cmd, str) and cmd.strip() else None


def merge_targets(tool, tool_input):
    """[(num|None, repo|None, sha|None)] for every merge this call performs."""
    if tool == MCP_MERGE_TOOL:
        # The server merges `pullNumber` and ignores unknown keys, so
        # conflicting PR-number keys leave num None and the hook denies
        # (no-unauthorized-merge.py's mcp_pull_number holds the same logic).
        present = [tool_input[k] for k in ("pullNumber", "pull_number", "number")
                   if k in tool_input and tool_input[k] is not None]
        if len({str(v).strip() for v in present}) > 1:
            num = None
        else:
            num = present[0] if present else None
        owner, name = tool_input.get("owner"), tool_input.get("repo")
        repo = f"{owner}/{name}" if owner and name else None
        sha = (tool_input.get("expectedHeadSha")
               or tool_input.get("expected_head_sha"))
        try:
            num = int(num)
        except (TypeError, ValueError):
            num = None
        return [(num, repo, sha)]
    command = _shell_command(tool_input)
    if command is None:
        return []
    out = []
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            hit = _argv_merge(strip_env(argv)[1])
            if hit:
                out.append(hit)
    return out


def _blocks(rec):
    if isinstance(rec.get("_agy_blocks"), list):
        return rec["_agy_blocks"]
    content = (rec.get("message") or {}).get("content") or rec.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


# The checker's flags that make it score a payload instead of fetching live
# state (scripts/check-pr-fully-clean.py, parse_args). argparse accepts any
# unambiguous prefix ("--from", "--f") and "--flag=VALUE", so every option
# token that is a prefix of one of these is refused (round 4, finding 2).
MWR_PAYLOAD_FLAGS = ("--from-json",)


def _plugin_root_checker():
    """The real path of `$CLAUDE_PLUGIN_ROOT/scripts/<checker>`, or None when unset."""
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if not root:
        return None
    return os.path.realpath(os.path.join(root, "scripts", INSTRUMENT))


def _checker_to_type():
    """The plugin root's checker as a shell command can name it.

    Unquoted, a backslash of a native Windows path is an escape to the shell.
    """
    checker = _plugin_root_checker() or f"$CLAUDE_PLUGIN_ROOT/scripts/{INSTRUMENT}"
    return checker.replace(os.sep, "/")


def _payload_flag(cmd):
    """Whether `cmd` passes the checker a flag that makes it score a payload."""
    for token in cmd.split():
        name = token.split("=", 1)[0]
        if len(name) > 2 and name.startswith("--") and any(
                flag.startswith(name) for flag in MWR_PAYLOAD_FLAGS):
            return True
    return False


def _root_is_checkout(real):
    """Whether the root above checker `real` (`<root>/scripts/<checker>`) is a git checkout.

    Read from the file system (a `.git` entry at the root), so a git command
    that fails cannot pass a checkout off as a plain copy. A plugin cache
    nested in some other repository (a dotfiles home) is still a plain copy.
    """
    return os.path.lexists(os.path.join(os.path.dirname(os.path.dirname(real)), ".git"))


def trusted_mwr_checker(cmd, cwd):
    """Whether Bash command `cmd`, run in `cwd`, is the checker run alone from
    the plugin root's own copy, on live state (round 5, finding 1).

    The command must match RX_INSTRUMENT_ALONE and pass no payload flag
    (MWR_PAYLOAD_FLAGS), and its script must resolve to
    `$CLAUDE_PLUGIN_ROOT/scripts/check-pr-fully-clean.py`. The checker
    imports `scripts/lib/*.py` and loads `scripts/build-pr-payload.py` from
    its own directory, so hashing the checker file alone vouches for nothing
    a checkout holds: no checkout's copy is ever trusted, and a plugin root
    that is itself a git checkout is refused too. A relative script needs
    the record's `cwd`. Anything else, an unset CLAUDE_PLUGIN_ROOT, or any
    error is untrusted.

    Residual: an agent with shell access can still edit the plugin cache, or
    put a fake `gh` on PATH. That is tracked in ai-config#5959.
    """
    try:
        match = RX_INSTRUMENT_ALONE.match(cmd or "")
        if not match or _payload_flag(cmd):
            return False
        trusted = _plugin_root_checker()
        if trusted is None or not os.path.isfile(trusted) or _root_is_checkout(trusted):
            return False
        script = match.group("script")
        if not os.path.isabs(script):
            if not isinstance(cwd, str) or not os.path.isdir(cwd):
                return False
            script = os.path.join(cwd, script)
        return os.path.realpath(script) == trusted
    except Exception as exc:
        print(f"block-merge-without-clean-checker: checker trust check failed ({exc}); "
              "not credited", file=sys.stderr)
        return False


def _result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def mwr_command_target(cmd):
    """(repo_lower, num) that checker command `cmd` names with `-R` and its PR number, or None.

    Fails toward None: the repository must come from exactly one `-R OWNER/NAME`
    pair, with no `--repo` spelling (argparse accepts `--r`, `--re`, `--rep`)
    and no `-RVALUE` form beside it. Every option but `--mwr` is read as
    taking a value, so a misread flag can only swallow the number, never
    supply one. Exactly one positional, all digits, is the number.
    """
    match = RX_INSTRUMENT_ALONE.match(cmd or "")
    if not match:
        return None
    target = _args_target(match.group("args"))
    if target is None or target[0] is None:
        return None
    return target


def _args_target(args):
    """(repo_lower or None, num) from the checker's argument string, or None.

    The rules of `mwr_command_target`, except that `-R` may be absent (the
    checker then reads the current checkout's repository)."""
    tokens = args.split()
    repo, positional = None, []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        name = tok.split("=", 1)[0]
        if tok == "-R":
            if repo is not None or i + 1 >= len(tokens):
                return None
            repo = tokens[i + 1]
            i += 2
            continue
        if tok.startswith("-R") or (len(name) > 2 and "--repo".startswith(name)):
            return None
        if tok == "--mwr" or (tok.startswith("-") and "=" in tok):
            i += 1
            continue
        if tok.startswith("-"):
            i += 2
            continue
        positional.append(tok)
        i += 1
    if len(positional) != 1 or not positional[0].isdigit():
        return None
    return (repo.lower() if repo else None), int(positional[0])


def _fully_clean_core(cmd):
    """`cmd` without one leading `cd <path> &&` and one duration wrapper.

    The wrapper's own options and duration are consumed token by token
    (`timeout -k 10 -s KILL 300`); what follows is the command it runs."""
    cmd = RX_FULLY_CLEAN_CD.sub("", cmd or "", count=1).lstrip(" \t")
    tokens = cmd.split(None, 1)
    if not tokens or tokens[0] not in FULLY_CLEAN_WRAPPERS:
        return cmd
    rest = tokens[1] if len(tokens) > 1 else ""
    while True:
        parts = rest.split(None, 1)
        if not parts or not RX_WRAPPER_ARG.match(parts[0]):
            return rest
        rest = parts[1] if len(parts) > 1 else ""
        if parts[0] in WRAPPER_VALUE_OPTS:
            value = rest.split(None, 1)
            rest = value[1] if len(value) > 1 else ""


def _fully_clean_match(cmd):
    return RX_FULLY_CLEAN_CMD.match(_fully_clean_core(cmd))


def fully_clean_command_target(cmd):
    """(repo_lower or None, num) when Bash command `cmd` is an allowed checker
    run (RX_FULLY_CLEAN_CMD), else None (ai-config#5959)."""
    match = _fully_clean_match(cmd)
    if not match:
        return None
    return _args_target(match.group("args"))


def checker_waivers(args):
    """(refusal, out_of_quota) for the checker's argument string `args`.

    `refusal` names the option when the run can never supply merge evidence:
    `--from-json`, or a `--quorum` whose value is not a plain positive
    integer (`0`, a missing value, anything this parser cannot read). It is
    None otherwise. `out_of_quota` is True when the run passes
    `--reviewer-out-of-quota`, so its line counts only beside the checker's
    self-review confirmation (ai-config#5959). Every `--` token is read as an
    option, as argparse reads it; `--r` and `--re` also abbreviate `--repo`,
    and `_args_target` refuses those runs already.
    """
    tokens = args.split()
    refusal, out_of_quota = None, False
    for i, tok in enumerate(tokens):
        name, eq, value = tok.partition("=")
        if len(name) <= 2 or not name.startswith("--"):
            continue
        payload = [flag for flag in MWR_PAYLOAD_FLAGS if flag.startswith(name)]
        if payload:
            refusal = payload[0]
        elif WAIVER_QUORUM_FLAG.startswith(name):
            if not eq:
                value = tokens[i + 1] if i + 1 < len(tokens) else ""
            if not RX_POSITIVE_INT.match(value):
                refusal = f"{WAIVER_QUORUM_FLAG} {value}".rstrip()
        elif WAIVER_OUT_OF_QUOTA_FLAG.startswith(name):
            out_of_quota = True
    return refusal, out_of_quota


def _fully_clean_last_line(text, cmd, ci_read=False):
    """{(repo_lower, num, sha)} from the run's last line, or an empty set.

    With `ci_read`, the line before the FULLY CLEAN line must also be the
    checker's RX_CI_READ_LINE for the same PR and head, and the returned sha
    is that line's full 40-hex head (gha#2294).

    The last non-empty line must be the checker's whole FULLY CLEAN line,
    success marker first, naming the command's own PR number and, when the
    command passes `-R`, its repository (ai-config#5959). When the command
    ends in the `echo "exit=$?"` status print, the last line must be
    `exit=0` and the line before it is read. Earlier lines are never read,
    and RX_FULLY_CLEAN_CMD admits no pipe that could reorder or drop lines,
    so text the agent controls that the checker echoes in a NOTE cannot
    carry a line.

    A run with `--from-json` or `--quorum 0` is never credited, and a run
    with `--reviewer-out-of-quota` only when the line before the FULLY CLEAN
    line is the checker's self-review confirmation for the same PR and head
    (`checker_waivers`, RX_WAIVER_CONFIRM_LINE; ai-config#5959).
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    match = _fully_clean_match(cmd)
    target = fully_clean_command_target(cmd)
    if not lines or target is None:
        return set()
    refusal, out_of_quota = checker_waivers(match.group("args"))
    if refusal is not None:
        return set()
    if match.group("status"):
        status = RX_EXIT_LINE.match(lines[-1])
        if not status or status.group(1) != "0":
            return set()
        lines.pop()
        if not lines:
            return set()
    m = RX_FULLY_CLEAN_LAST_LINE.fullmatch(lines[-1])
    if not m or int(m.group(2)) != target[1]:
        return set()
    if target[0] is not None and m.group(1).lower() != target[0]:
        return set()
    if out_of_quota:
        w = RX_WAIVER_CONFIRM_LINE.fullmatch(lines[-2]) if len(lines) > 1 else None
        if (not w or w.group(1).lower() != m.group(1).lower()
                or int(w.group(2)) != target[1]
                or not w.group(3).startswith(m.group(3).lower())):
            return set()
    if ci_read:
        c = RX_CI_READ_LINE.fullmatch(lines[-2]) if len(lines) > 1 else None
        if (not c or c.group(1).lower() != m.group(1).lower()
                or int(c.group(2)) != target[1]
                or not c.group(3).startswith(m.group(3).lower())):
            return set()
        return {(m.group(1).lower(), target[1], c.group(3).lower())}
    return {(m.group(1).lower(), target[1], m.group(3).lower())}


def _mwr_last_line(text, cmd):
    """{(repo_lower, num, sha)} from the run's last non-empty line, or an empty set.

    The line must be the checker's whole MERGE-READY line, success marker
    first, and name the `-R` repository and PR number of `cmd` itself
    (round 5, finding 2). Earlier lines are never read, so text the agent
    controls that the checker echoes (a review thread's path in a NOTE)
    cannot carry a line for another PR.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    target = mwr_command_target(cmd)
    if not lines or target is None:
        return set()
    m = RX_MWR_LAST_LINE.fullmatch(lines[-1])
    if not m or (m.group(1).lower(), int(m.group(2))) != target:
        return set()
    return {(target[0], target[1], m.group(3).lower())}


def evidence(path, alone=False, ci_read=False):
    """{(repo_lower, num, sha)} of the checker's pass lines, from this session's own Bash runs.

    By default the FULLY CLEAN line, read as the last line of a checker run
    (`_fully_clean_last_line`). With `alone` (the MERGE-READY line), only
    when the command is the checker run alone from the plugin root's copy
    (`trusted_mwr_checker`, read with the record's own `cwd`); only its last
    line is read (`_mwr_last_line`).
    """
    found = set()
    bash_ids = {}

    # A relayed line (a message-reading tool's result, or user-role text) is
    # never credited (ai-config#6831): it carries no command, so its flags
    # (`--quorum 0`, `--from-json`) cannot be read, and a peer session can
    # write any text. A cloud session runs the checker itself (ai-config#4746).
    for rec in _records(path):
        if rec.get("isSidechain"):
            continue
        for b in _blocks(rec):
            kind = b.get("type")
            if kind == "tool_use":
                name = b.get("name")
                if name in SHELL_TOOLS:
                    cmd = _shell_command(b.get("input") or {})
                    try:
                        # The FULLY CLEAN line still trusts any script named
                        # check-pr-fully-clean.py, checkout copies included;
                        # that residual is ai-config#5959. The MERGE-READY
                        # line does not.
                        if alone:
                            ok = trusted_mwr_checker(cmd, rec.get("cwd"))
                        else:
                            ok = fully_clean_command_target(cmd) is not None
                        if cmd and ok:
                            bash_ids[b.get("id")] = cmd
                    except Exception:
                        pass
            elif kind == "tool_result":
                tid = b.get("tool_use_id")
                # `take()` only adds positive evidence to `found`; skipping
                # `is_error` tool results ensures a failed or nonzero-exit
                # command (e.g., Antigravity `status="ERROR"` or nonzero exit
                # header) is never credited even if its output quotes a clean
                # line.
                if tid in bash_ids and not b.get("is_error"):
                    text = _result_text(b)
                    if RX_NOT_CLEAN.search(text):
                        pass
                    elif not alone:
                        found |= _fully_clean_last_line(text, bash_ids[tid], ci_read=ci_read)
                    else:
                        found |= _mwr_last_line(text, bash_ids[tid])
    return found


RX_OVERRIDE = re.compile(
    r"\b(?:merge|ship)\s+(?:it|this|that|them)?\s*anyway\b"
    r"|\boverride\s+(?:the\s+)?(?:merge\s+)?(?:hook|gate|checker|check)\b",
    re.IGNORECASE)
# A negation anywhere earlier in the same clause voids the phrase ("I don't
# think we should merge it anyway"); fail closed on any such word.
RX_NEGATED = re.compile(
    r"\b(?:don'?t|do\s+not|never|not|won'?t|shouldn'?t|wouldn'?t|can'?t|"
    r"cannot|couldn'?t|isn'?t|aren'?t|without)\b",
    re.IGNORECASE)
RX_CLAUSE_START = re.compile(r"[.!?;\n]")
RX_STRIP = re.compile(
    r"<system-reminder>.*?</system-reminder>"
    r"|<note>.*?</note>"
    r"|<cited\b[^>]*author=\"(?!user\")[^\"]*\"[^>]*>.*?</cited>"
    # A wake message that declares a trust other than the principal's (a peer
    # session's, a bot's), or a sender other than the human, is not the user's
    # words. One that declares neither is kept, as before this rule. The
    # attribute may be quoted either way or not at all, with spaces round its
    # `=`; `data-trust` is a different attribute and is not read.
    # ANY such declaration that is not exactly the allowed value drops the
    # message, so a second attribute or a look-alike inside another
    # attribute's value cannot rescue it.
    r"|<message\b(?=[^>]*(?<![\w-])trust\s*="
    r"(?!\s*[\"']?principal[\"']?(?=[\s/>])))[^>]*>.*?</message>"
    r"|<message\b(?=[^>]*(?<![\w-])from\s*="
    r"(?!\s*[\"']?human[\"']?(?=[\s/>])))[^>]*>.*?</message>",
    re.IGNORECASE | re.DOTALL)
# A decision-card tap arrives as a body that reads, in full, `Chose "<label>"
# on the decision card asking "<question>"`. The agent wrote the label and the
# question, so neither is the user's TYPED words: a body that is exactly a tap
# is dropped whole. A typed sentence that merely holds the word "chose" stays.
RX_TAP_BODY = re.compile(
    r'\A\s*Chose ".*?" on the decision card asking ".*"\s*\Z', re.DOTALL)
RX_ELEMENT = re.compile(
    r"(<(message|cited)\b[^>]*>)(.*?)(</\2>)", re.IGNORECASE | re.DOTALL)


def _is_tap(body):
    return bool(RX_TAP_BODY.match(html.unescape(body)))


def _typed_text(text):
    """*text* with everything the user did not type removed."""
    text = RX_STRIP.sub(" ", text)
    if _is_tap(text):
        return ""
    return RX_ELEMENT.sub(
        lambda m: " " if _is_tap(m.group(3)) else m.group(0), text)


# --- a waiver tapped on a decision card (Ezra, 2026-11-19, ai-config#5892) ---
# The tapped label is the waiver and nothing else: "Waive the check", with at
# most ", merge it" (or both, them, all) after it. A condition
# ("... only after CI is green"), a hold ("Hold; waive the check later") or a
# negation ("Do not waive the check") is not that label.
RX_WAIVE_LABEL = re.compile(
    r"\A\s*waive\s+the\s+check(?:\s*,\s*merge\s+(?:it|both|them|all))?[\s.]*\Z",
    re.IGNORECASE)
# The same card for lost OpenCode runs alone (ai-config#7186). It never waives
# the checker: `tapped_waivers` reads only RX_WAIVE_LABEL.
RX_WAIVE_OPENCODE_LABEL = re.compile(
    r"\A\s*waive\s+open\s?code(?:\s*,\s*merge\s+(?:it|both|them|all))?[\s.]*\Z",
    re.IGNORECASE)
# Another option must decline. Its label is one of a fixed few and nothing
# else ("Hold it", "Hold", "Hold both", "No", "Not now"), and its consequence
# names no way of going ahead, so "Skip the checker, land it now" and a
# "Hold it" whose consequence merges are both refused.
RX_DECLINE_LABEL = re.compile(
    r"\A\s*(?:hold(?:\s+(?:it|both))?|no|not\s+now)[\s.]*\Z",
    re.IGNORECASE)
RX_PROCEEDS = re.compile(
    r"\b(?:merg|waiv|ship|overrid|land|push|squash|rebas|proceed|go\s+ahead)",
    re.IGNORECASE)
# The tapped option's consequence is "I merge <ref>", with further refs joined
# by a comma or "and", and nothing else. A ref is `owner/repo#N` or a
# github.com pull URL. A fixed form leaves no room for a condition ("... once
# CI is green") or for a pull request named only to be left alone.
_REF = (r"(?:(?:https?://)?github\.com/[\w.-]+/[\w.-]+/pull/\d+"
        r"|[\w.-]+/[\w.-]+#\d+)")
RX_WAIVE_CONSEQUENCE = re.compile(
    r"\A\s*I\s+merge\s+" + _REF
    + r"(?:(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+)" + _REF + r")*\s*\.?\s*\Z",
    re.IGNORECASE)
RX_CARD_PR = re.compile(
    r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)\b"
    r"|(?<![\w/.-])([\w.-]+/[\w.-]+)#(\d+)\b",
    re.IGNORECASE)


def _declines(option):
    """True when a card *option* is a plain way to say no."""
    label = str(option.get("label") or "")
    consequence = str(option.get("consequence") or "")
    return bool(RX_DECLINE_LABEL.match(label)
                and not RX_PROCEEDS.search(consequence))


def _waived_by_option(opts, idx, label=RX_WAIVE_LABEL):
    """{(repo, number)} that tapping option *idx* of *opts* waives, by shape alone.

    `tapped_waivers` lists the conditions on the options. *label* is the
    waiver the tapped option must be.
    """
    if not isinstance(opts, list) or not all(isinstance(o, dict) for o in opts):
        return set()
    if not label.match(str(opts[idx].get("label") or "").strip()):
        return set()
    if not any(_declines(o) for i, o in enumerate(opts) if i != idx):
        return set()
    named = str(opts[idx].get("consequence") or "")
    if not RX_WAIVE_CONSEQUENCE.match(named):
        return set()
    return {((m.group(1) or m.group(3)).lower(), int(m.group(2) or m.group(4)))
            for m in RX_CARD_PR.finditer(named)}


def waiver_card_refs(card):
    """{(repo, number)} a decision card asks to waive the checker, or lost
    OpenCode runs, for.

    Empty unless one option is the waiver and every other option declines.
    no-mwc-ask-for-infra-pr.py lets exactly this card through (ai-config#7033),
    so the card this hook requires is one an agent can post.
    """
    opts = card.get("options") if isinstance(card, dict) else None
    if not isinstance(opts, list):
        return set()
    for idx in range(len(opts)):
        waived = (_waived_by_option(opts, idx)
                  or _waived_by_option(opts, idx, RX_WAIVE_OPENCODE_LABEL))
        if waived and all(_declines(o) for i, o in enumerate(opts) if i != idx):
            return waived
    return set()


def _tapped_options(prompt, cards):
    """Yield (options, index) for each verified tap in *prompt* on a card in *cards*."""
    for option, _question, did, idx in card_answer.answers_in_prompt(prompt):
        card = cards.get(did) if did else None
        opts = card.get("options") if isinstance(card, dict) else None
        if not isinstance(opts, list) or idx is None or idx >= len(opts):
            continue
        if isinstance(opts[idx], dict) and str(opts[idx].get("label") or "").strip() == option:
            yield opts, idx


def tapped_waivers(path):
    """{(repo, number)} the user waived the checker for by tapping a card.

    A tap counts only when ALL of these hold; anything else yields nothing:

    * `scripts/lib/card_answer.py` reads it as a verified tap (the top-level
      `decision-chosen` wake with the platform's note that the tap came from
      the member's own client). A relayed tap carries no card and is refused.
    * This transcript holds the `request_decision` call that posted the card,
      and the tapped label is that card's option at the tapped index.
    * The tapped label is the waiver and nothing else (`RX_WAIVE_LABEL`).
    * Another option on the card declines: its label is exactly "Hold it"
      (or "Hold", "Hold both", "No", "Not now"; `RX_DECLINE_LABEL`) and its
      consequence names no way of going ahead (`RX_PROCEEDS`), so the user
      had a way to say no. The agent writes every label, and a card whose
      options all merge proves nothing.
    * The tapped option's consequence is "I merge <ref>", with further refs
      joined by a comma or "and", and nothing else (`RX_WAIVE_CONSEQUENCE`).
      The waiver covers the pull requests named there and no other; the
      card's question, where one may be named only as background, is not read.

    LIMIT: the hook cannot judge prose. It checks that the card had this
    fixed shape; the user reading the card is what makes the tap a decision.
    """
    if card_answer is None:
        return set()
    pending, cards, waived = {}, {}, set()
    for rec in _records(path):
        if rec.get("isSidechain"):
            continue
        card_answer.track_cards(rec, pending, cards)
        role = rec.get("type") or (rec.get("message") or {}).get("role")
        if role not in ("user", "USER_INPUT"):
            continue
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        prompt = card_answer.prompt_text(msg.get("content"))
        for opts, idx in _tapped_options(prompt, cards):
            waived |= _waived_by_option(opts, idx)
    return waived


# --- the user's waiver of lost OpenCode runs (Ezra, 2026-12-24, ai-config#7186) ---
_OC_REF = (r"(?:(?:https?://)?github\.com/[\w.-]+/[\w.-]+/pull/\d+"
           r"|(?:[\w.-]+/)?[\w.-]*#\d+|(?:PR\s*)?\d+)")
# The whole message is the waiver, so a question, a condition, a quotation or a
# report around it means there is none.
RX_OC_WAIVER = re.compile(
    r"\s*(?:(?:ok|okay|yes|yeah|please|just|and|then|also|so)[\s,]+)*waive\s+(?:the\s+)?"
    r"open\s?code(?:'s)?(?:\s+(?:reviews?|checks?|runs?|gates?|failures?))?"
    r"(?:\s+(?:for|on)\s+(?P<refs>" + _OC_REF
    + r"(?:(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+)" + _OC_REF + r")*))?"
    r"(?:\s*,?\s*(?:and\s+|then\s+)?merge\s+(?:it|them|both|all))?[\s.!;]*",
    re.IGNORECASE)
RX_OC_REF = re.compile(
    r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)|((?:[\w.-]+/)?[\w.-]*)#(\d+)|(\d+)",
    re.IGNORECASE)
RX_WAIVE_STEM = re.compile(r"waiv", re.IGNORECASE)
RX_OC_MENTION = re.compile(r"waiv|open\s?code", re.IGNORECASE)
RX_NOT_TYPED = re.compile(
    r"<pasted_content\b.*?</pasted_content[^>]*>|^[ \t]*(```|~~~).*?(?:^[ \t]*\1[ \t]*$|\Z)",
    re.IGNORECASE | re.DOTALL | re.MULTILINE)
# What the harness puts before or after an envelope or a typed message.
RX_HARNESS_PART = re.compile(
    r"<(system-reminder|system-note|session-context|project-memory)\b[^>]*>.*?</\1\b[^>]*>",
    re.IGNORECASE | re.DOTALL)
# The harness's own words before an envelope, each matched whole: the line before a
# message that lands mid-turn, the introduction to a relay (which may come wrapped in
# a system-reminder, and names `<cited author="user">` itself), and a relay's own wake.
RX_LEAD = re.compile(
    r"A message arrived in the bound thread while you were working:"
    r"|(?:<system-reminder\b[^>]*>\s*)?A message from this project.s coordinator session\b"
    r"(?:(?!<coordinator-relay\b|<note\b).){0,1500}(?=<coordinator-relay\b)"
    r"|<wake\b[^>]*\breason=\"relay\"[^>]*>(?=\s*<coordinator-relay\b)", re.DOTALL)
RX_ENVELOPE = re.compile(
    r"<(wake|coordinator-relay)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
# A longer record is not parsed, so it can only end a waiver: the patterns here would
# take too long on it, and a hook that times out stops nothing.
MAX_WAIVER_RECORD = 100_000
# A record that opens this way is another agent's or a task's report.
RX_AGENT_REPORT = re.compile(
    r"\s*(?:<system-reminder\b[^>]*>\s*)?"
    r"(?:<(?:agent-message|task-notification)\b|Another Claude session sent a message\b)",
    re.IGNORECASE)
RX_TRIGGER_MESSAGE = re.compile(
    r"\A<message\b(?=[^>]*\strigger=\"true\")(?=[^>]*\strust=\"principal\")"
    r"(?=[^>]*\sfrom=\"human\")", re.IGNORECASE)
RX_CITED_USER = re.compile(r"\A<cited\b[^>]*\sauthor=\"user\"", re.IGNORECASE)


def _sender(rec):
    """Who may be speaking in user record *rec*: the one test for every OpenCode waiver source.

    * "user": the user's client sent it, so its text, wake or relay can waive.
    * "relay": a record the harness injected. Only a relay that opens it can waive.
    * "unsure": any source not listed here, such as a queued message that
      states no origin. It can end a waiver, never give one.
    * None: a tool result, another agent, a task report or a system notice. Ignored.
    """
    if rec.get("isSidechain") or rec.get("isCompactSummary") or rec.get("sourceToolUseID"):
        return None
    attachment = rec.get("attachment")
    queued = isinstance(attachment, dict)
    if queued:
        if attachment.get("type") != "queued_command":
            return None
    elif (rec.get("type") or (rec.get("message") or {}).get("role")) not in ("user", "USER_INPUT"):
        return None
    carrier = attachment if queued else rec
    origin = carrier.get("origin") if isinstance(carrier.get("origin"), dict) else {}
    if origin.get("subkind") == "projects-relay":
        return "relay"
    if (origin.get("kind") in ("peer", "task-notification")
            or carrier.get("commandMode") == "task-notification"
            or "system" in (rec.get("promptSource"), carrier.get("promptSource"))):
        return None
    if transcript_meta.is_harness_meta(rec) or (queued and carrier.get("isMeta")):
        return "relay"
    if queued:
        return "user" if origin.get("kind") == "human" else "unsure"
    return "user" if push_delete_approval.record_source(rec) is not None else "unsure"


def _record_text(rec):
    """The prompt text of user record *rec*; "" for one that holds a tool result."""
    if isinstance(rec.get("attachment"), dict):
        return card_answer.prompt_text(rec["attachment"].get("prompt"))
    blocks = _blocks(rec)
    if any(b.get("type") == "tool_result" for b in blocks):
        return ""
    return "\n".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text")


def _envelope_words(envelope, kind):
    """(source, body) for each message of the user's in a wake or a relay."""
    elements = [(m.start(), m.group(1), m.group(3)) for m in RX_ELEMENT.finditer(envelope)]
    if kind == "wake":
        bodies = push_delete_approval.principal_wake_bodies(envelope)
        if bodies:
            return [("direct", body) for body in bodies]
        return [("unsure", body) for _at, tag, body in elements if RX_TRIGGER_MESSAGE.match(tag)]
    # The server puts the citations before the coordinator's note, so one that
    # comes after a note began may be the coordinator's own text.
    note = envelope.lower().find("<note")
    return [("relay" if note < 0 or at < note else "unsure", body)
            for at, tag, body in elements if RX_CITED_USER.match(tag)]


def _own_words(rec):
    """([(source, text)], tap wake) of the user's in *rec*, narrower than `_typed_text`.

    `_sender` decides what the record may do. `direct` is typed in this session
    or this thread, `relay` is a coordinator relay's `<cited author="user">`,
    and `unsure` may end a waiver but not give one. The record counts as an
    envelope only when it opens with one, after nothing but the harness's own
    parts, and only its first envelope can waive. Pastes and fenced blocks
    become a marker, so no waiver matches a message that holds one. The tap
    wake is (envelope, whether it can waive), with "" for none.
    """
    sender, text = _sender(rec), _record_text(rec)
    if (sender is None or RX_AGENT_REPORT.match(text)
            or text.lstrip().startswith("This session is being continued")
            or transcript_meta.is_hook_feedback_text(text)):
        return [], ("", False)
    if len(text) > MAX_WAIVER_RECORD:
        return [("unsure", text)], ("", False)
    pos, plain = 0, "direct" if sender == "user" else "unsure"
    while True:
        pos += len(text[pos:]) - len(text[pos:].lstrip())
        part = RX_LEAD.match(text, pos) or RX_HARNESS_PART.match(text, pos)
        if not part:
            break
        if not part.group(0).lower().startswith("<system-reminder"):
            plain = "unsure"
        pos = part.end()
    found, tap = [], ("", False)
    envelope = RX_ENVELOPE.match(text, pos)
    if envelope:
        kind, pos, plain = envelope.group(1).lower(), envelope.end(), "unsure"
        can_waive = sender == "user" or (sender == "relay" and kind != "wake")
        if kind == "wake":
            tap = (envelope.group(0), can_waive)
        found = [(source if can_waive else "unsure", body)
                 for source, body in _envelope_words(envelope.group(0), kind)]
    rest = RX_HARNESS_PART.sub(" ", text[pos:])
    if sender != "relay" and rest.strip() and not transcript_meta.is_hook_feedback_text(rest):
        found.append((plain, rest))
    return [(source, RX_NOT_TYPED.sub("\0", html.unescape(body)))
            for source, body in found if not _is_tap(body)], tap


def _waiver_refs(message):
    """The refs of a typed OpenCode waiver ([] for the whole session), or None."""
    whole = RX_OC_WAIVER.fullmatch(message)
    if not whole:
        return None
    return [((m.group(1) or m.group(3) or "").lower(),
             int(m.group(2) or m.group(4) or m.group(5)))
            for m in RX_OC_REF.finditer(whole.group("refs") or "")]


def _ref_names(ref, repo, num):
    """True when *ref* is `repo`#`num`; a repo may be given by its short name or left out."""
    name, number = ref
    repo = repo.lower()
    return number == num and name in ("", repo, repo.rsplit("/", 1)[-1])


def opencode_waived(path, repo, num):
    """True when the user's own latest words or tap waive lost OpenCode runs on this PR.

    `enforce-mwc-review-gate.py` asks this and then excuses only the OpenCode
    checks that `scripts/lib/opencode_lost.py` finds lost. It supplies no
    checker evidence here: the merge still needs a FULLY CLEAN line, which
    `--reviewer-out-of-quota opencode` prints only over a clean adversarial
    self-review of the head.

    Two forms count, read in transcript order, the latest one governing:

    * Typed: a message that is "waive opencode" and nothing else, with at
      most a "for <PRs>" and a ", merge it". Named PRs bind it to those PRs;
      with none it covers the session, as "merge it anyway" does. The sources
      are `_own_words`.
    * Tapped: a card under every condition of `tapped_waivers`, whose option
      is "Waive OpenCode" and whose consequence is "I merge <refs>".

    Any other later message of the user's that mentions OpenCode or a waiver
    ends the waiver for every PR, and so does tapping another option of a
    "Waive OpenCode" card. The hook does not judge what such a message means:
    a harmless one costs a second waiver and never opens the gate. After that,
    a relay citing the user does not renew the waiver, since it can cite the
    old message again; the user's own message or tap in this session does.
    """
    if card_answer is None or push_delete_approval is None:
        return False
    pending, cards, waived, ended = {}, {}, False, False
    key = (repo.lower(), num)
    for rec in _records(path):
        if rec.get("isSidechain") or rec.get("isCompactSummary"):
            continue
        card_answer.track_cards(rec, pending, cards)
        words, (tap, can_waive) = _own_words(rec)
        for opts, idx in _tapped_options(tap, cards):
            if key in _waived_by_option(opts, idx, RX_WAIVE_OPENCODE_LABEL):
                if can_waive:
                    waived, ended = True, False
            elif not _offers_opencode_waiver(opts[idx]) and any(map(_offers_opencode_waiver, opts)):
                waived, ended = False, True
        for source, text in words:
            refs = _waiver_refs(text)
            if refs is None:
                if RX_OC_MENTION.search(text):
                    ended = ended or waived or bool(RX_WAIVE_STEM.search(text))
                    waived = False
            elif refs and not any(_ref_names(r, repo, num) for r in refs):
                continue
            elif source == "direct":
                waived, ended = True, False
            elif source == "relay" and not ended:
                waived = True
    return waived


def _offers_opencode_waiver(option):
    """True when a card *option* is labelled as the OpenCode waiver."""
    return isinstance(option, dict) and bool(
        RX_WAIVE_OPENCODE_LABEL.match(str(option.get("label") or "")))


def typed_override(path):
    """True when the user typed an explicit "merge it anyway" override.

    Only a user-role TEXT block counts: not a tool result, not the assistant's
    words, not a hook or system reminder, and not the coordinator's `<note>` or
    a `<cited author="coordinator">` entry. A relayed `<cited author="user">`
    entry counts, because the server copies the user's words into it. A negated
    phrase ("don't merge it anyway") does not. The override replaces only the
    checker-evidence condition; the PR, repo and 40-character sha pin are still
    required, so GitHub itself refuses a merge if the head moved.
    """
    for rec in _records(path):
        if rec.get("isSidechain"):
            continue
        role = rec.get("type") or (rec.get("message") or {}).get("role")
        if role not in ("user", "USER_INPUT"):
            continue
        for b in _blocks(rec):
            if b.get("type") != "text":
                continue
            text = _typed_text(b.get("text") or "")
            for m in RX_OVERRIDE.finditer(text):
                before = text[:m.start()]
                starts = [s.end() for s in RX_CLAUSE_START.finditer(before)]
                clause = before[starts[-1]:] if starts else before
                if not RX_NEGATED.search(clause):
                    return True
    return False


def mwr_granted(payload, repo, num):
    """Whether the user's typed `mwr`/`mwrs` covers `repo`#`num` (ai-config#3946).

    Reads `transcript_mwr_grant` from no-unauthorized-merge.py, the one copy
    of the rule. Fails closed: a sibling that cannot load, or any error, is
    no grant, so a MERGE-READY line then satisfies nothing.
    """
    try:
        if load_sibling is None:
            return False
        module = load_sibling(__file__, "no-unauthorized-merge.py", "_sib_nua_mwr")
        if module is None or not hasattr(module, "transcript_mwr_grant"):
            return False
        return bool(module.transcript_mwr_grant(payload, repo, num))
    except Exception as exc:
        print(f"block-merge-without-clean-checker: mwr grant read failed ({exc}); "
              "no mwr grant", file=sys.stderr)
        return False


def _nua_sibling():
    """no-unauthorized-merge.py, the one copy of every merge-grant rule, or
    None when it cannot load."""
    if load_sibling is None:
        return None
    return load_sibling(__file__, "no-unauthorized-merge.py", "_sib_nua_mwr")


def mwc_granted(payload):
    """Whether the user TYPED an `mwc` grant this session, read by
    `transcript_merge_grant` in no-unauthorized-merge.py (round 10).

    Never the `.mwc` marker that `check_mwc_active` also accepts: the agent
    can write that marker itself (`ai-session.sh enable-mwc`), so it must not
    lift an mwr-only merge onto the FULLY CLEAN path (the marker itself is
    ai-config#5959). Fails toward False: an unreadable grant leaves an
    mwr-granted merge on the mwr path.
    """
    try:
        module = _nua_sibling()
        if module is None or not hasattr(module, "transcript_merge_grant"):
            return False
        return bool(module.transcript_merge_grant(payload))
    except Exception as exc:
        print(f"block-merge-without-clean-checker: mwc grant read failed ({exc}); "
              "an mwr merge stays on the mwr path", file=sys.stderr)
        return False


def other_merge_authority(payload, repo, num, sha=None):
    """Whether user-given authority other than `mwr` covers `repo`#`num`
    (round 10), so the merge keeps the ordinary FULLY CLEAN path.

    The rules no-unauthorized-merge.py allows a merge on, each read from
    there: the typed `mwc` (`mwc_granted`), a typed "merge ... PR N" naming
    this PR (`transcript_named_grant`), the standing per-repository grant
    (`STANDING_MERGE_GRANT_REPOS`, the test `standing_grant_target` ends
    with) and the standing infra-PR grant (`infra_grant_applies`, which reads
    the PR's files from GitHub and needs the pinned `sha`). As there,
    neither the named nor the infra grant covers an auto-merge. `ALLOW_MERGE=1` never counts, since the agent can type it,
    and neither does the `.mwc` marker. Fails toward False, so a failed read,
    the infra grant's network read included, leaves the merge mwr-only.
    """
    try:
        if mwc_granted(payload):
            return True
        module = _nua_sibling()
        if module is None or not repo or num is None:
            return False
        target = repo.strip().lower()
        if target in getattr(module, "STANDING_MERGE_GRANT_REPOS", ()):
            return True
        if mwr_auto_merge(payload):
            return False
        if (hasattr(module, "transcript_named_grant")
                and module.transcript_named_grant(payload, target, num)):
            return True
        return bool(sha and hasattr(module, "infra_grant_applies")
                    and module.infra_grant_applies(target, num, sha))
    except Exception as exc:
        print(f"block-merge-without-clean-checker: merge-grant read failed ({exc}); "
              "an mwr merge stays on the mwr path", file=sys.stderr)
        return False


def mwr_only_grant(payload, repo, num, sha=None):
    """Whether `repo`#`num` is merged under an `mwr` grant and no other
    user-given authority (round 9; `other_merge_authority`, round 10). Then a
    FULLY CLEAN line does not count: the merge rests on the MERGE-READY line
    (`mwr_clears`) and the live re-checks (`mwr_live_check`). Without `sha`
    the infra-PR grant cannot be read, so it does not count.
    """
    return (mwr_granted(payload, repo, num)
            and not other_merge_authority(payload, repo, num, sha))


def mwr_route_problem(tool, tool_input):
    """Return "" when an mwr-only merge uses the one route mwr allows, else why not
    (round 12).

    The route is the MCP merge tool with a strict input, judged by
    `mwr_mcp_input_problem` in no-unauthorized-merge.py, the one copy of the
    rule; its text `MWR_MCP_ONLY_TEXT` says how to merge instead. Any shell
    route (gh, gh api, curl) is refused. Fails closed: a sibling that cannot
    load is a problem.
    """
    try:
        module = _nua_sibling()
        if module is None or not hasattr(module, "mwr_mcp_input_problem"):
            return "the strict-input rule in no-unauthorized-merge.py could not load."
        text = getattr(module, "MWR_MCP_ONLY_TEXT", "")
        if tool != MCP_MERGE_TOOL:
            return f"a shell merge is refused. {text}"
        problem = module.mwr_mcp_input_problem(tool_input)
        return f"{problem} {text}" if problem else ""
    except Exception as exc:
        return f"the strict-input rule could not run ({exc})."


# An auto-merge: `gh pr merge --auto`, the MCP auto-merge tools, a GraphQL
# `enablePullRequestAutoMerge`, or a REST `auto_merge` / `ccr/auto_merge`
# route. It merges whatever the PR holds when checks pass, so the mwr grant
# never skips review for it (round 3, finding 8).
RX_AUTO_MERGE = re.compile(r"(?:^|[\s=])--auto\b|auto[_-]?merge", re.IGNORECASE)
# Free text the merge tool takes, never a switch: a commit title such as
# "fix auto-merge bug" must not read as an auto-merge.
MCP_FREE_TEXT_KEYS = ("commit_title", "commit_message")
# `gh pr merge` flags whose value is free text (title, body, body file).
GH_MERGE_FREE_TEXT_FLAGS = ("-t", "--subject", "-b", "--body", "-F", "--body-file")
# Shells whose quoting `shellcmd` models. PowerShell's differs, so its
# command is read raw.
POSIX_SHELL_TOOLS = frozenset({"Bash", "bash"})
# Text the argv split cannot see into, so a command holding any of it is
# read raw: a heredoc body (blanked by the split), command and process
# substitution.
RX_OPAQUE_SHELL = re.compile(r"<<|\$\(|`|<\(|>\(")
# A free-text value is set aside only when it holds nothing the shell could
# expand or re-split differently from the parse: no expansion, escape,
# brace or glob character, no newline, and no leading dash (a value that
# looks like a flag is ambiguous).
RX_UNSAFE_VALUE = re.compile(r"[$`\\{}*?\[\]\n]|^-")


def _gh_merge_kept_tokens(argv):
    """The tokens of `argv` left once a `gh pr merge`'s free-text values go.

    Any other command keeps every token. A value is dropped only when it is
    safe (`RX_UNSAFE_VALUE`), so an ambiguous one stays and is tested.
    """
    rest = strip_env(argv)[1]
    if not rest or _basename(rest[0]) != "gh":
        return list(argv)
    i = 1
    while i < len(rest) and rest[i].startswith("-"):
        i += 2 if rest[i] in ("-R", "--repo") else 1
    if rest[i:i + 2] != ["pr", "merge"]:
        return list(argv)
    kept = list(argv[:len(argv) - len(rest)]) + rest[:i + 2]
    args = rest[i + 2:]
    j = 0
    while j < len(args):
        tok = args[j]
        name, eq, value = tok.partition("=")
        if eq and name in GH_MERGE_FREE_TEXT_FLAGS and name.startswith("--"):
            if RX_UNSAFE_VALUE.search(value):
                kept.append(tok)
            j += 1
            continue
        if tok in GH_MERGE_FREE_TEXT_FLAGS and j + 1 < len(args):
            kept.append(tok)
            if RX_UNSAFE_VALUE.search(args[j + 1]):
                kept.append(args[j + 1])
            j += 2
            continue
        kept.append(tok)
        j += 1
    return kept


def _shell_auto_merge(command):
    """Whether a POSIX shell `command` could arm an auto-merge, judged from
    its parsed argv with `gh pr merge` free-text values set aside. Anything
    the split cannot see into, or cannot parse, is read raw."""
    if not RX_AUTO_MERGE.search(command):
        return False
    if RX_OPAQUE_SHELL.search(command):
        return True
    argvs = simple_commands(command)
    if not argvs:
        return True
    return any(RX_AUTO_MERGE.search(tok)
               for argv in argvs for tok in _gh_merge_kept_tokens(argv))


def mwr_auto_merge(payload):
    """Whether this tool call is, or could be, an auto-merge. Fails toward True.

    The tool name decides first (the MCP auto-merge tools). Then the input:
    for the MCP route, every key but the free-text `commit_title` and
    `commit_message`; for a POSIX shell, the command's parsed argv with the
    free-text values of `gh pr merge` set aside (`_shell_auto_merge`), and
    every other input key but the harness's `description`. Any other tool's
    input is read whole.
    """
    try:
        tool = str((payload or {}).get("tool_name") or "")
        if RX_AUTO_MERGE.search(tool):
            return True
        tool_input = (payload or {}).get("tool_input")
        if not isinstance(tool_input, dict):
            return False
        if tool.startswith("mcp__"):
            rest = {k: v for k, v in tool_input.items() if k not in MCP_FREE_TEXT_KEYS}
            return bool(RX_AUTO_MERGE.search(json.dumps(rest)))
        if tool in POSIX_SHELL_TOOLS:
            command = tool_input.get("command")
            if not isinstance(command, str):
                return bool(RX_AUTO_MERGE.search(json.dumps(tool_input)))
            rest = {k: v for k, v in tool_input.items() if k not in ("command", "description")}
            return bool(RX_AUTO_MERGE.search(json.dumps(rest)) or _shell_auto_merge(command))
        return bool(RX_AUTO_MERGE.search(json.dumps(tool_input)))
    except Exception:
        return True


def mwr_clears(payload, repo, num, sha):
    """True only when an `mwr` grant covers `repo`#`num` AND an accepted
    MERGE-READY line names that repo, number and exactly `sha` (40 hex).

    The line's sources, the NOT-fully-clean veto and the sha tie are the
    FULLY CLEAN line's (`evidence`). Fails closed on any error.
    """
    try:
        path = (payload or {}).get("transcript_path") or ""
        if not repo or num is None or not sha or not path or not os.path.isfile(path):
            return False
        if mwr_auto_merge(payload):
            return False
        if not mwr_granted(payload, repo, num):
            return False
        sha = sha.lower()
        # Equality with the pinned sha, never a prefix match (round 6).
        return any(r == repo.lower() and n == num and sha == s
                   for r, n, s in evidence(path, alone=True))
    except Exception as exc:
        print(f"block-merge-without-clean-checker: MERGE-READY read failed ({exc}); "
              "not credited", file=sys.stderr)
        return False


def ci_read_clears(payload, repo, num, sha):
    """True only when this session ran the checker and its FULLY CLEAN run for
    `repo`#`num` printed the CI OpenCode non-Claude read line for exactly
    `sha` (40 hex) just before its last line (gha#2294).

    The line's sources and the NOT-fully-clean veto are the FULLY CLEAN
    line's (`evidence`). Equality with the pinned sha, never a prefix, so a
    push after the run leaves the merge uncredited. Fails closed on any error.
    """
    try:
        path = (payload or {}).get("transcript_path") or ""
        if not repo or num is None or not sha or not path or not os.path.isfile(path):
            return False
        sha = sha.lower()
        return any(r == repo.lower() and n == num and sha == s
                   for r, n, s in evidence(path, ci_read=True))
    except Exception as exc:
        print(f"block-merge-without-clean-checker: CI read line failed ({exc}); "
              "not credited", file=sys.stderr)
        return False


def fully_clean_on(found, repo, num, sha):
    """Whether `found` (from `evidence`) holds a FULLY CLEAN line for
    `repo`#`num` whose sha is a prefix of the pinned `sha`."""
    sha = (sha or "").lower()
    return bool(repo and sha) and any(
        r == repo.lower() and n == num and sha.startswith(s) for r, n, s in found)


def mwr_live_check(payload, repo, num, sha):
    """Return "" when the merge-time mwr re-checks pass on live data, else the reason.

    Runs `fetch_mwr_live` and `mwr_live_problem` from the sibling
    `enforce-mwc-review-gate.py`, the one copy of both (round 8). Fails
    closed: a sibling that cannot load or any error is a reason.
    """
    try:
        if load_sibling is None:
            return "scripts/lib/sibling.py could not be loaded."
        gate = load_sibling(__file__, "enforce-mwc-review-gate.py",
                            "_sib_enforce_mwr_live", required=True)
        pr_data = {"url": f"https://github.com/{repo}/pull/{num}", "headRefOid": sha}
        pr_data["mwrLive"] = gate.fetch_mwr_live(
            pr_data, (payload or {}).get("cwd") or os.getcwd())
        return gate.mwr_live_problem(pr_data)
    except Exception as exc:
        return f"the live re-checks could not run ({exc})."


def deny(reason):
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        },
    }


def _refuse(target, need, why, num, repo):
    return deny(DENY_TEXT.format(
        target=target, need=need, why=why, inst=INSTRUMENT,
        num=num if num is not None else "<N>", repo=repo or "<owner>/<repo>"))


def main() -> int:
    if simple_commands is None:
        return 0
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    tool = payload.get("tool_name") or payload.get("toolName") or ""
    if tool not in SHELL_TOOLS and tool != MCP_MERGE_TOOL:
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = payload.get("toolInput")
    if not isinstance(tool_input, dict):
        return 0
    try:
        targets = merge_targets(tool, tool_input)
    except Exception:
        return 0
    if not targets:
        return 0

    path = payload.get("transcript_path") or ""
    if not path or not os.path.isfile(path):
        print("block-merge-without-clean-checker: no transcript; not gating",
              file=sys.stderr)
        return 0
    try:
        found = evidence(path)
        overridden = typed_override(path)
        waived = tapped_waivers(path)
    except Exception:
        return 0

    for num, repo, sha in targets:
        target = (f"{repo}#{num}" if repo and num is not None
                  else f"PR #{num}" if num is not None
                  else "a PR that cannot be identified")
        if num is None or not repo:
            print(json.dumps(_refuse(
                target, "an explicit PR number and repository",
                "A merge that names no PR or no repository cannot be tied to "
                "a checker run. A GraphQL `mergePullRequest` call cannot be "
                "tied at all: use `gh pr merge N -R o/r --match-head-commit "
                "<sha>` or the MCP merge tool.", num, repo)))
            return 0
        # Under an mwr grant with no other authority, only the MCP merge
        # tool with a strict input may merge (round 12), checked before
        # anything else. A Bash route is read here differently from how gh,
        # curl or the server read it, so it is refused outright.
        pin = sha.lower() if isinstance(sha, str) and RX_SHA40.match(sha) else None
        mwr_only = mwr_only_grant(payload, repo, num, pin)
        if mwr_only:
            route_problem = mwr_route_problem(tool, tool_input)
            if route_problem:
                print(json.dumps(deny(f"BLOCKED: merging {target} under `mwr`: {route_problem}")))
                return 0
        if not sha or not RX_SHA40.match(sha):
            print(json.dumps(_refuse(
                target, "the full 40-character head SHA pinned",
                "Without `expectedHeadSha` (MCP) or `--match-head-commit` "
                "(`gh pr merge`) the merge cannot be tied to the head the "
                "checker measured, and GitHub cannot refuse it if the head "
                "moved after the run.", num, repo)))
            return 0
        sha = sha.lower()
        # Under an mwr grant with no mwc grant, a FULLY CLEAN line does not
        # count: only the MERGE-READY line and the live re-checks (round 9).
        # `mwr_only` was read above, with this same sha.
        ok = not mwr_only and fully_clean_on(found, repo, num, sha)
        mwr_problem = ""
        route_problem = ""
        if not ok and mwr_clears(payload, repo, num, sha):
            # Credited by the MERGE-READY line alone: the merge takes the
            # strict MCP route whatever other grant covers it (round 13), and
            # the live re-checks run here whatever the review gate decided
            # (round 8). An mwr-only merge was route-checked above.
            route_problem = "" if mwr_only else mwr_route_problem(tool, tool_input)
            if not route_problem:
                mwr_problem = mwr_live_check(payload, repo, num, sha)
            if not route_problem and not mwr_problem:
                print(f"block-merge-without-clean-checker: {target} merged under the "
                      "user's typed mwr grant on a MERGE-READY line; review not "
                      "evaluated", file=sys.stderr)
                ok = True
        if not ok and overridden:
            print(f"block-merge-without-clean-checker: {target} merged on the "
                  "user's typed override; no checker pass was required",
                  file=sys.stderr)
            ok = True
        if not ok and (repo.lower(), int(num)) in waived:
            print(f"block-merge-without-clean-checker: {target} merged on the "
                  "user's tapped waiver; no checker pass was required",
                  file=sys.stderr)
            ok = True
        if not ok and route_problem:
            print(json.dumps(deny(
                f"BLOCKED: merging {target} under `mwr`: {route_problem} "
                "A merge credited by the MERGE-READY line takes this route "
                "whatever other grant covers it; a merge credited by a FULLY "
                "CLEAN line keeps every route.")))
            return 0
        if not ok and mwr_problem:
            print(json.dumps(deny(
                f"{target}: the mwr merge-time check failed: {mwr_problem} "
                "Under mwr, the live PR state is read again at merge time.")))
            return 0
        if not ok and mwr_only:
            print(json.dumps(_refuse(
                target, f"a `{INSTRUMENT} --mwr` MERGE-READY line on head {sha}",
                "This merge is granted by the user's typed `mwr` or `mwrs`, and by no "
                "typed `mwc` and no named, standing or infra-PR grant, so a FULLY CLEAN "
                "line does not count. The merge needs the "
                f"`{repo}#{num} is MERGE-READY under mwr (review not evaluated) "
                f"on HEAD {sha}! [stale-base rule]` line, as the last line of a run of "
                f"`python3 {_checker_to_type()} "
                f"{num} -R {repo} --mwr`, alone in its command, and the live re-checks. "
                "If the PR needs the FULLY CLEAN path, ask the user to type `mwc`; "
                "do not create an mwc grant yourself.",
                num, repo)))
            return 0
        if not ok:
            print(json.dumps(_refuse(
                target, f"a `{INSTRUMENT}` pass on head {sha[:8]}",
                f"No `{repo}#{num} is FULLY CLEAN on HEAD {sha[:8]}! [stale-base rule]` line is "
                "in this session's own checker results. "
                "Under the user's typed `mwr` or `mwrs` grant, a `--mwr` run's "
                f"`{repo}#{num} is MERGE-READY under mwr (review not evaluated) "
                f"on HEAD {sha}! [stale-base rule]` line (the full head sha) serves instead, "
                "as the last line of a run of the plugin root's own copy, "
                f"`python3 {_checker_to_type()} "
                f"{num} -R {repo} --mwr`, alone in its command; a checkout's "
                "copy is never credited.",
                num, repo)))
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Test the remind-brief-premises hook.

Feeds the hook a PreToolUse payload for an `Agent` call and asserts it prints a
reminder for a brief that asserts corpus state without deriving it, and NOTHING
for everything else.

Three properties this suite exists to pin:

  1. It may only ADD context.
     It must never exit non-zero, never emit a `permissionDecision`, and never
     rewrite the prompt.
     A brief is right to send; only the underived premise inside it is the
     problem.
  2. Both real incidents fire, pasted in VERBATIM from the transcripts that
     produced them rather than retyped into a tidied form, per
     `shared/workflow/algorithmatize-checks.md`'s "Test the instrument against
     the incident that prompted it, verbatim".
     The odd backtick inside incident 2's quoted shell string is exactly the
     kind of thing a tidied fixture loses, and it defeated two earlier drafts
     of the matcher.
  3. Each clause of the ANDed fire condition is mutation-checked ALONE, against
     a case only that clause keeps correct.
     Reverting one clause otherwise still passes any case a sibling clause
     happens to decide.

Run:  python3 hooks/test-remind-brief-premises.py hooks/remind-brief-premises.py
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from findbash import native_bash  # noqa: E402
from shell_fixtures import sh_path, write_fake_exe  # noqa: E402

if len(sys.argv) < 2:
    sys.exit(f"Usage: python3 {sys.argv[0]} <path-to-hook>")
HOOK = os.path.realpath(sys.argv[1])

if not os.path.isfile(HOOK):
    sys.exit(
        f"FATAL: hook not found at {HOOK} -- a missing file would otherwise "
        "read as 'silent' on every case and print a perfect pass"
    )

spec = importlib.util.spec_from_file_location("hook_under_test", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

# --------------------------------------------------------------- the incidents
# Both pasted unaltered from the 2026-08-04 session transcripts.
#
# The source lines below pack more than one sentence, and are left that way on
# purpose. Re-wrapping them at sentence boundaries would preserve the string
# values but is exactly the tidying pass that loses a fixture's fidelity, and
# the corpus's own semantic-line-break check scopes to prose (`*.md`) rather
# than to string literals.

INCIDENT_1 = (
    "`shared/workflow/fully-clean.md` documents a reviewer-run result object "
    "with `total_cost_usd: 0` and `num_turns: 1` as the signature of a QUOTA "
    'stop. `CLAUDE.md` carries the same carve-out ("`total_cost` 0 at '
    '`num_turns` 1"). That signature is REAL but NOT UNIQUE to quota: an '
    "expired or invalid credential produces the identical shape, because in "
    "both cases the run dies at the model call having done no billable work."
)

INCIDENT_2 = (
    "I briefed a subagent asserting that `CLAUDE.md` carries a quota carve-out "
    'phrased as "`total_cost` 0 at `num_turns` 1". That was false, asserted '
    'from recollection. Verified since: `grep -n "total_cost\\|num_turns" '
    "CLAUDE.md` returns nothing, and `grep -rn 'total_cost` 0 at' "
    "--include='*.md' .` returns exactly one tracked hit, "
    "`shared/workflow/fully-clean.md:651`. `CLAUDE.md`'s five quota mentions "
    "all concern an explicit bot *comment* (`Claude review skipped --- API "
    "quota exhausted`), which is a stated signal rather than an inference from "
    "a zero cost. Re-run both greps yourself."
)

# --------------------------------------------------------------- transcripts


def tool(name, inp, tid="t1"):
    return {"type": "assistant", "isSidechain": False,
            "message": {"content": [
                {"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(out, tid="t1", is_error=False):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid,
         "content": out, "is_error": is_error}]}}


def transcript(recs):
    fd, p = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    return p


# `grep -n` LISTS lines; it does not COUNT them. This is the transcript state
# incident 2 was actually launched from, and the distinction is the reason it
# still fires.
GREP_N = [tool("Bash", {"command": 'grep -n "total_cost\\|num_turns" CLAUDE.md'}),
          result("927:...\n931:...\n932:...\n946:...")]
GREP_C = [tool("Bash", {"command": "grep -ci quota CLAUDE.md"}), result("6")]


# ai-config#3117: the five review rounds as they actually arrived, each an
# `Agent` result ending in the reviewer's own machine-readable count. The real
# total is 2+3+3+1+0 = 9 across five rounds; the brief said ten and five.
#
# An `Agent` result carries no pending command, so this is also what pins the
# ordering inside `transcript_derivations`: a scan placed after the `pending`
# lookup never sees any of these.
def review(n, tid):
    return [tool("Agent", {"prompt": "review the diff"}, tid),
            result(f"### Verdict\n**Needs work**\n\n[FINDINGS_COUNT: {n}]", tid)]


def review_payload(n):
    """A `review-data` payload with n findings."""
    found = [{"file": "a.py", "line": i, "category": "bug", "message": "m"}
             for i in range(n)]
    data = json.dumps({"schema_version": "1.0", "reviewer": "adversarial-reviewer",
                       "commit_sha": "a" * 40,
                       "verdict": "NOT_CLEAN" if n else "CLEAN", "findings": found})
    return f"<!-- review-data: {data} -->"


def payload_review(n, tid, as_list=False):
    """A review whose count is only in its JSON payload (ai-config#6850)."""
    text = "### Verdict\n**Needs work**\n\n" + review_payload(n)
    content = [{"type": "text", "text": text}] if as_list else text
    return [tool("Agent", {"prompt": "review the diff"}, tid), result(content, tid)]


ROUNDS = (review(2, "a1") + review(3, "a2") + review(3, "a3")
          + review(1, "a4") + review(0, "a5"))
PAYLOAD_ROUNDS = (payload_review(2, "p1") + payload_review(3, "p2", as_list=True)
                  + payload_review(0, "p3"))
# Both discharges NAME the counts, which is the whole of the rule: a command
# that counts something else counted something else. The first is the command
# the appended note actually prescribes, taken from the hook rather than
# retyped, so a note that stops discharging its own advice fails here.
ROUNDS_SUMMED = ROUNDS + [
    tool("Bash",
         {"command": hook.AGGREGATE_DERIVATION.replace("{t}", "t.jsonl")},
         "b9"),
    result("5 rounds, 9 findings", "b9"),
]
ROUNDS_COUNTED = ROUNDS + [
    tool("Bash", {"command": "grep -c FINDINGS_COUNT /tmp/rounds.txt"}, "b9"),
    result("5", "b9"),
]
# A deriving command that NAMES the token but ran when only the first two
# values existed, with three more rounds after it. It must NOT discharge: the
# total it printed is one that rounds 3, 4 and 5 had not yet contributed to.
# A five-round ARDI session deriving a running total mid-loop is the clause's
# own target population, so anchoring on the first value went silent there.
ROUNDS_DERIVED_EARLY = (
    review(2, "a1") + review(3, "a2")
    + [tool("Bash", {"command": "grep -c FINDINGS_COUNT /tmp/rounds.txt"}, "b7"),
       result("2", "b7")]
    + review(3, "a3") + review(1, "a4") + review(0, "a5")
)
# An unrelated counting command, run after the values, that counted something
# else entirely. It must NOT discharge: `wc -l` on a `find` is quoted verbatim
# in the hook's own PRECISION docstring, so it is what a real ARDI session runs
# constantly, and accepting it left the clause silent in exactly the population
# it was built for.
ROUNDS_UNRELATED = ROUNDS + [
    tool("Bash", {"command": "find . -name '*.jsonl' | wc -l"}, "b9"),
    result("77", "b9"),
]
# `[FINDINGS_COUNT: N]` also appears in PR review comment BODIES: the
# adversarial reviewer appends it to its review (`.claude/agents/
# adversarial-reviewer.md`) and `scripts/check-pr-fully-clean.py` matches it
# there as a not-clean marker. So reading another PR's comments must not arm a
# clause about THIS session's review history.
FOREIGN_PR = [
    tool("Bash", {"command": "gh pr view 4242 -R o/r --json comments"}, "g1"),
    result("**Claude finished**\n[FINDINGS_COUNT: 4]\n---\n[FINDINGS_COUNT: 3]",
           "g1"),
]
# One value is a number to quote, not an aggregate to compute.
ONE_ROUND = review(2, "a1")

# The brief that went out, and the commit message that followed it.
AGGREGATE_BRIEF = (
    "Measured on #3107: five adversarial rounds, ten findings, all addressed "
    "before the verdict came back clean."
)

# --------------------------------------------------------------- corpus cases

REMIND = [
    (INCIDENT_1, None, "incident 1, verbatim: CLAUDE.md carries a carve-out it does not"),
    (INCIDENT_2, GREP_N,
     "incident 2, verbatim: a COUNT claim, with only a line-listing grep behind it"),
    ("`shared/workflow/ardi.md` covers a fix that never reached the PR's head.",
     None, "a bare coverage assertion"),
    ("`memories/github.md` does not mention the rate-limit pool at all.", None,
     "a negative content assertion"),
    ("`shared/workflow/metacognitive-monitoring.md`'s four claim types are the frame.",
     None, "possessive cardinality"),
    ("There are three sites in `hooks/no-unreviewed-pr.py` that discharge.", None,
     "prepositional cardinality"),
    (INCIDENT_2, None, "incident 2 with no transcript at all"),

    # Round 1 review findings, each reproduced from the reviewer's own repro.
    # All four discharge-side ones are SILENT false negatives, which is the
    # dangerous direction: a guard that goes quiet looks exactly like a corpus
    # where nobody asserts anything.
    ("`skills/ardi/SKILL.md` carries a step requiring a claim comment first.\n"
     "Unrelated check: `grep -n paws skills/gip/SKILL.md`.\n", None,
     "R1: a same-BASENAME derivation must not discharge another file's claim"),
    ("`CLAUDE.md` carries the rule that a phrase grep returning nothing is "
     "not evidence.", None,
     "R1: the bare word 'grep' in PROSE is not a derivation"),
    ("`CLAUDE.md` carries a pointer to `shared/workflow/grep-is-not-coverage.md`.",
     None, "R1: a filename containing 'grep' is not a derivation"),
    ("Update the changelog, since `CLAUDE.md` carries a quota carve-out.", None,
     "R1: an imperative governing a DIFFERENT clause must not suppress"),
    ("Land the fix; `CLAUDE.md` carries a quota carve-out.", None,
     "R1: same, across a semicolon"),
    ("`CLAUDE.md` has 1200 lines of guidance.\n`grep -n quota CLAUDE.md`\n",
     None, "R1: a 4-digit count is still a COUNT, so a plain grep cannot clear it"),

    # Round 3 finding: the R2 fallback window skipped `;` along with `,`, so an
    # aside-interrupted imperative reached across an independent clause and
    # silently discharged a claim it had nothing to do with.
    ("Verify, before merging, that the branch is synced; "
     "`shared/workflow/ardi.md` covers the merged-PR case.", None,
     "R3: an aside must not reach across a semicolon"),
    ("Verify, before merging, that CI passes; "
     "`CLAUDE.md` carries a quota carve-out.", None,
     "R3: same, with the docstring's own wording"),
    ("Before merging, that the branch is synced; "
     "`shared/workflow/ardi.md` covers the merged-PR case.", None,
     "R3 control: no leading aside, so nothing could have governed it anyway"),

    # Round 4 finding: `imperative_governs`'s docstring named this as a
    # residual it still misses. It fires -- the verb reaches its object before
    # the comma, so the fallback correctly declines. Pinned as a case so the
    # docstring cannot drift from the behaviour again.
    ("Verify the changelog, before merging, since `CLAUDE.md` carries X.", None,
     "R4: an imperative with a COMPLETE object does not govern a later clause"),

    # ai-config#3117: clause C. The count names no file, so every clause above
    # it is silent; what makes it decidable is that the addends are sitting in
    # the transcript as the reviewer's own `FINDINGS_COUNT` values.
    (AGGREGATE_BRIEF, ROUNDS,
     "#3117 verbatim: an aggregate over FINDINGS_COUNT values nothing summed"),
    (AGGREGATE_BRIEF, PAYLOAD_ROUNDS,
     "#6850: the same aggregate, with the counts only in JSON payloads"),
    ("The PR took 5 rounds and closed 10 findings.", ROUNDS,
     "#3117: the same aggregate written in numerals"),
    # The discharge must name the token. Without this the whole clause went
    # silent after one unrelated counting command, which is the population it
    # was built for -- and the suite could not see it, because both discharge
    # cases named the review log and so passed under either rule.
    (AGGREGATE_BRIEF, ROUNDS_UNRELATED,
     "C: an unrelated counting command counted something else"),
    # Round 2 finding: the discharge latched on the FIRST value, so a running
    # total derived mid-loop answered for a total three rounds newer than it.
    (AGGREGATE_BRIEF, ROUNDS_DERIVED_EARLY,
     "C: a derivation overtaken by later rounds did not read those rounds"),
    # Round 2 finding: `enumerates` scanned the WHOLE brief for any two digits
    # equal to a printed value, and real values run 0 to 3, so an ordinary
    # numbered instruction list discharged the clause outright.
    (AGGREGATE_BRIEF + "\n\n1. Read the diff.\n2. Address each finding.\n3. Push.",
     ROUNDS, "C: a numbered instruction list is not the addends written out"),
    (AGGREGATE_BRIEF + " See PR 1 and PR 2.", ROUNDS,
     "C: forge references are not the addends written out"),
    # Round 2 finding, second half: scoping the scan to NEAR_LINES and naming
    # two forms left the rule "any two digits equal to a printed value", and
    # real values run 0 to 3, so any two ordinary small integers beside the
    # claim still silenced it. These four are the residual class, and each was
    # measured silent before the threshold moved to the WHOLE multiset.
    (AGGREGATE_BRIEF + "\nMeasured 2026-09-03 at 13:02 PDT.", ROUNDS,
     "C: a date and a clock time are not the addends written out"),
    (AGGREGATE_BRIEF + "\nRun markdownlint-cli2@0.23.1 before pushing.", ROUNDS,
     "C: a version string is not the addends written out"),
    (AGGREGATE_BRIEF + "\nSee hooks/remind-brief-premises.py:3 and README.md:1.",
     ROUNDS, "C: path:line references are not the addends written out"),
    (AGGREGATE_BRIEF + "\nSteps: 1) rebase 2) push 3) watch.", ROUNDS,
     "C: an INLINE step list is not the addends written out"),
    # Round 2 finding: a numeral directly after a forge marker is an item's
    # name, and the bogus claim it produced also consumed the sentence's real
    # one, since `finditer` resumes past the span it returned.
    ("Measured on #3107 the five rounds gave ten findings.", ROUNDS,
     "C: an issue number is not the claim's cardinality"),
    (AGGREGATE_BRIEF + "\n" * 20 + "The rounds returned 2, 3, 3, 1 and 0.",
     ROUNDS, "C: addends 20 lines away are not beside the claim"),
    # Clause A's own coverage, which widening IMPERATIVE with `sum`/`tally`
    # silently removed: those words head a noun phrase far more often than
    # they open a command, so clause C now carries its own verb list.
    ("Sum of the three sections in `shared/workflow/ardi.md` is wrong.", None,
     "clause A: `Sum of` is a noun phrase, not an imperative"),
    ("Tally `CLAUDE.md` has five quota mentions.", None,
     "clause A: a leading `Tally` must not suppress a path-anchored count"),
]

SILENT = [
    ("Read `CLAUDE.md` and follow it.", None, "a bare mention, no assertion"),
    ("Work in the ai-config repo and open a PR when the tests pass.", None,
     "no corpus path at all"),
    ("Three sites need fixing before this ships.", None,
     "a count with no path to attach it to"),
    ("Verify that `CLAUDE.md` carries the quota carve-out before using it.",
     None, "imperative: the brief already asks for the check"),
    ("Update `shared/workflow/ardi.md` so it covers the merged-PR case.", None,
     "imperative: an instruction to edit, not a claim about content"),
    ("(see `shared/workflow/challenge-redundant-content.md` and "
     "`shared/workflow/grep-is-not-coverage.md` -- and note that a phrase grep "
     "returning nothing is NOT evidence)", None,
     "a citation whose next verb belongs to the reader, not the file"),
    (INCIDENT_1, [tool("Bash", {"command": "grep -n carve-out CLAUDE.md "
                                "shared/workflow/fully-clean.md"}),
                  result("651: ... the quota case ...")],
     "content claims discharged by an in-session grep"),
    ("`CLAUDE.md`'s five quota mentions all concern a bot comment.", GREP_C,
     "a COUNT claim discharged by a COUNTING command"),
    ("`CLAUDE.md` carries the carve-out.\n"
     "Derived just now: `grep -n carve-out CLAUDE.md`.", None,
     "discharged by a command pasted beside the claim"),
    ("The `hooks/` directory holds the guards; `scripts/install-hooks.py` "
     "registers them.", None, "paths named with no assertion about contents"),

    # Controls for the round 1 findings: the same shapes where the discharge
    # SHOULD fire. Without these, the fixes above could have been "never
    # discharge anything", which passes every REMIND case and guards nothing.
    ("`skills/ardi/SKILL.md` carries a step requiring a claim comment.\n"
     "Derived: `grep -n paws skills/ardi/SKILL.md`.\n", None,
     "R1 control: the SAME file's derivation still discharges"),
    ("`CLAUDE.md` carries the carve-out.\nDerived: `grep -n carve-out CLAUDE.md`",
     None, "R1 control: a grep in a CODE span still discharges"),
    ("Update `shared/workflow/ardi.md` so it covers the merged-PR case.", None,
     "R1 control: an imperative on the claim's OWN object still suppresses"),
    ("context\n\n\n\n\n\n\n> a quoted requirement\n"
     "`CLAUDE.md` carries a quota carve-out.\n"
     "`grep -n quota CLAUDE.md`\n", None,
     "R1: blank lines before a blockquote must not drift the claim's line"),

    # Round 2 finding: the R1 comma fix clipped the imperative verb out of the
    # window whenever an aside interrupted it and its object, so a brief that
    # already asks for the check got reminded to ask for it.
    ("Verify, before merging, that `CLAUDE.md` carries the rule.", None,
     "R2: a comma-set-off aside must not defeat the imperative guard"),
    ("Check, if unsure, whether `CLAUDE.md` carries the rule.", None,
     "R2: same, with a different aside"),

    # The accepted residual, pinned deliberately rather than left to prose.
    # The fallback must skip commas to reach back over an aside at all, so it
    # cannot tell a comma-joined clause from the aside's own comma. A
    # semicolon there IS caught (see the R3 cases under REMIND). If this case
    # ever starts firing, that is a behaviour change to argue for, not a bug
    # fix to land quietly.
    ("Verify, before merging, that CI passes, and `CLAUDE.md` carries a "
     "quota carve-out.", None,
     "R4: accepted residual -- an aside cannot reach across a comma-joined clause"),

    # Clause C controls. The first four are what keep it from becoming the
    # pathless count matcher its own comment argues against: without a
    # transcript carrying the addends, a count of findings is ordinary prose.
    (AGGREGATE_BRIEF, None,
     "C: no transcript, so nothing pathless is being aggregated"),
    (AGGREGATE_BRIEF, ONE_ROUND,
     "C: one value is a number to quote, not an aggregate to compute"),
    ("CI came back 14 success, 1 skipped, 31 check runs.", ROUNDS,
     "C: ordinary status prose, whose nouns are not the token's"),
    ("Two agents are running and three PRs are open.", ROUNDS,
     "C: counts of things the transcript holds no values for"),
    (AGGREGATE_BRIEF, ROUNDS_SUMMED,
     "C: an arithmetic command ran after the values appeared"),
    (AGGREGATE_BRIEF, ROUNDS_COUNTED,
     "C: a counting command ran after the values appeared"),
    ("The PR closed ten findings.\n"
     "Derived just now: `grep -c FINDINGS_COUNT review-log.txt`\n", ROUNDS,
     "C: discharged by a command pasted beside the claim"),
    ("Count the ten findings yourself before writing the summary.", ROUNDS,
     "C: imperative -- the brief already asks for the derivation"),
    # The counting command sits BEFORE the values on purpose: after them it
    # would clear clause C wholesale, and the case would pass without ever
    # exercising the overlap rule it exists to pin.
    ("`shared/workflow/ardi.md`'s three findings are all addressed.",
     [tool("Bash", {"command": "grep -c Address shared/workflow/ardi.md"}, "b8"),
      result("3", "b8")] + ROUNDS,
     "C: a count clause A anchored stays clause A's, and its discharge holds"),

    # The gate is on the CLAIM, not on how many values the transcript holds.
    # These are the commonest sentences an ARDI orchestrator writes, and every
    # one of them fired once two rounds had run: the numeral was read straight
    # off a review rather than computed from several.
    ("Address the three findings from the last round.", ROUNDS,
     "C: a per-round figure quoted off a review is not an aggregate"),
    ("Round 5 came back clean with 0 findings.", ROUNDS,
     "C: a zero count that is one of the printed values"),
    ("The five rounds returned 2, 3, 3, 1 and 0 findings.", ROUNDS,
     "C: a brief that writes the addends out carries its own derivation"),

    # The noun alone does not scope a claim to this session's review history.
    ("I want two reviews of this before we merge.", ROUNDS,
     "C: an intention, not a count of anything that happened"),
    ("There are eleven reviews pending on the stack.", ROUNDS,
     "C: work not yet done, which no FINDINGS_COUNT value is about"),
    ("Address the eleven findings on that other PR.", FOREIGN_PR,
     "C: values read out of another PR's comments are not this session's"),
    # Round 2 finding: this session's own rounds arm the clause, so the
    # transcript-side scoping above cannot reach a claim about somebody
    # else's PR. AGG_FOREIGN is the claim-side half of that.
    ("sparta#1375 had 8 findings.", ROUNDS,
     "C: a count about another repo's PR is not this session's history"),
    ("PR 4242 came back with 8 findings.", ROUNDS,
     "C: same, in the explicit PR-number form"),
]

# ------------------------------------------------------------------- runner


def run(prompt, recs, sentinel_dir=None, tool_name="Agent", env=None):
    """Run the hook as a subprocess and return 'REMIND' or 'silent'.

    `env` overlays the child's environment, which is how the own-repo cases
    below pin what repository the session is working in without depending on
    the remote this checkout happens to point at.
    """
    tpath = transcript(recs) if recs else None
    own = sentinel_dir is None
    if own:
        sentinel_dir = tempfile.mkdtemp()
    if tool_name == "SendMessage":
        # Derived from the tool's own schema, not assumed to match `prompt`:
        # SendMessage carries its brief in `message`, beside a `to`.
        tool_input = {"to": "worker", "message": prompt}
    else:
        tool_input = {"prompt": prompt, "subagent_type": "general-purpose"}
    payload = {"tool_name": tool_name, "tool_input": tool_input}
    if tpath:
        payload["transcript_path"] = tpath
    try:
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                           capture_output=True, text=True,
                           env=dict(os.environ, TMPDIR=sentinel_dir,
                                    **(env or {})))
    finally:
        if tpath:
            os.unlink(tpath)
        if own:
            shutil.rmtree(sentinel_dir, ignore_errors=True)

    if p.returncode != 0:
        sys.exit(f"FATAL: hook exited {p.returncode}\n{p.stderr.strip()}")
    if not p.stdout.strip():
        return "silent"
    out = json.loads(p.stdout)
    if "permissionDecision" in json.dumps(out):
        sys.exit("FATAL: hook emitted a permissionDecision. It must only ever "
                 f"add context, never decide permission.\n{p.stdout}")
    ctx = out["hookSpecificOutput"]["additionalContext"]
    if prompt.strip() and prompt.strip()[:40] in json.dumps(out):
        sys.exit("FATAL: hook echoed the prompt back; it must never rewrite it.")
    assert ctx.strip(), "empty additionalContext"
    return "REMIND"


wrong = 0
print("should REMIND:")
for prompt, recs, desc in REMIND:
    v = run(prompt, recs)
    wrong += v != "REMIND"
    print(f"  {v:<7} {desc}")

print("\nshould stay SILENT:")
for prompt, recs, desc in SILENT:
    v = run(prompt, recs)
    wrong += v != "silent"
    print(f"  {v:<7} {desc}")

# ----------------------------------------------------------- contract checks
print("\ncontract:")
CONTRACT = [
    (run(INCIDENT_1, None, tool_name="Bash"), "silent", "not an Agent call"),
    (run("", None), "silent", "empty prompt"),
]
for got, want, desc in CONTRACT:
    wrong += got != want
    print(f"  {got:<7} {desc}")

# A malformed payload must fail OPEN and silent rather than break the launch.
p = subprocess.run([sys.executable, HOOK], input="not json at all",
                   capture_output=True, text=True)
ok = p.returncode == 0 and not p.stdout.strip()
wrong += not ok
print(f"  {'silent' if ok else 'BROKE':<7} malformed payload fails open")

# The clause-C addendum prescribes two commands. They have to be RUNNABLE: an
# earlier revision pointed both at `"$T"`, a variable no session sets, so each
# expanded to an empty filename and died. A prescribed derivation that cannot
# be pasted and run derives nothing, which is this hook's own complaint about
# a brief that asserts without deriving.
_nd = tempfile.mkdtemp()
_tp = transcript(ROUNDS)
try:
    _note = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"tool_name": "Agent", "transcript_path": _tp,
                          "tool_input": {"prompt": AGGREGATE_BRIEF}}),
        capture_output=True, text=True, env=dict(os.environ, TMPDIR=_nd))
    _ctx = json.loads(_note.stdout)["hookSpecificOutput"]["additionalContext"]
finally:
    os.unlink(_tp)
    shutil.rmtree(_nd, ignore_errors=True)
ok = _tp in _ctx and "$T" not in _ctx
wrong += not ok
print(f"  {'ok    ' if ok else 'WRONG '} the aggregate note names the real "
      "transcript, not an unset $T")
CONTRACT_EXTRA = 1

# The note must also prescribe a command that AGREES with the hook's own arming
# set. A bare `grep` over the transcript does not: it counts every
# `FINDINGS_COUNT` in the file, including values a `gh pr view` pasted in from
# another PR's review bodies, and including this note once the hook has fired.
# Running it would then discharge the clause on the wrong figure. So run BOTH
# commands on the fixture and print what each one says, rather than asserting
# either figure in a comment.
_BARE_GREP = (
    """grep -o 'FINDINGS_COUNT: [0-9]*' {t}"""
    """ | awk '{n++; s+=$2} END {print n" rounds, "s" findings"}'"""
)
_tp3 = transcript(ROUNDS + FOREIGN_PR)
try:
    _vals = hook.transcript_derivations(_tp3)[2][0]
    _want = f"{len(_vals)} rounds, {sum(_vals)} findings"
    _bare = subprocess.run([native_bash(), "-c", _BARE_GREP.replace("{t}", sh_path(_tp3))],
                           capture_output=True, text=True)
    ok = _bare.returncode == 0 and _bare.stdout.strip() != _want
    wrong += not ok
    print(f"  {'ok    ' if ok else 'WRONG '} the bare grep DISAGREES with "
          f"agg_vals (bare {_bare.stdout.strip()!r}, scoped {_want!r})")
    CONTRACT_EXTRA += 1
    _cmd = hook.AGGREGATE_DERIVATION.replace("{t}", sh_path(_tp3))
    _ran = subprocess.run([native_bash(), "-c", _cmd], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    ok = _ran.returncode == 0 and _ran.stdout.strip() == _want
    wrong += not ok
    print(f"  {'ok    ' if ok else 'WRONG '} the prescribed derivation "
          f"agrees with agg_vals (want {_want!r}, got "
          f"{_ran.stdout.strip()!r})")
    CONTRACT_EXTRA += 1
finally:
    os.unlink(_tp3)

# The payload decides the count when a review has one (ai-config#6850).
for _label, _recs, _want_vals in (
    ("a string result", PAYLOAD_ROUNDS[:2], [2]),
    ("a list result", payload_review(3, "p1", as_list=True), [3]),
    ("a clean payload", payload_review(0, "p1"), [0]),
    ("rounds in order", PAYLOAD_ROUNDS, [2, 3, 0]),
    ("a payload beside a disagreeing count line",
     [tool("Agent", {"prompt": "review"}, "p1"),
      result("[FINDINGS_COUNT: 7]\n\n" + review_payload(2), "p1")], [2]),
    ("a payload with no findings key, so the count line is read",
     [tool("Agent", {"prompt": "review"}, "p1"),
      result('[FINDINGS_COUNT: 4]\n\n<!-- review-data: {"verdict": "NOT_CLEAN"} -->',
             "p1")], [4]),
    ("a payload pasted from another PR by a Bash call",
     [tool("Bash", {"command": "gh pr view 4242 --json comments"}, "g1"),
      result(review_payload(4), "g1")], []),
):
    _p = transcript(_recs)
    try:
        _got = hook.transcript_derivations(_p)[2][0]
    finally:
        os.unlink(_p)
    ok = _got == _want_vals
    wrong += not ok
    CONTRACT_EXTRA += 1
    print(f"  {'ok    ' if ok else 'WRONG '} findings counts from {_label} "
          f"(want {_want_vals}, got {_got})")

_missing = subprocess.run(
    [sys.executable, hook.__file__, "--count-findings", "/nonexistent/t.jsonl"],
    capture_output=True, text=True, encoding="utf-8", errors="replace")
ok = _missing.returncode == 1 and "no transcript" in _missing.stderr
wrong += not ok
CONTRACT_EXTRA += 1
print(f"  {'ok    ' if ok else 'WRONG '} --count-findings names a missing transcript")

# Test Antigravity GENERIC tool result vs PLANNER_RESPONSE (ai-config#4635)
_tp_generic = transcript([
    {"source": "MODEL", "type": "GENERIC", "content": "git log output"},
])
try:
    _d = hook.transcript_derivations(_tp_generic)
    ok = len(_d[0]) == 0 and len(_d[1]) == 0
    wrong += not ok
    print(f"  {'ok    ' if ok else 'WRONG '} Antigravity GENERIC tool result is not assistant message")
    CONTRACT_EXTRA += 1
finally:
    os.unlink(_tp_generic)

# ------------------------------------------------------------- own-item scope
#
# AGG_FOREIGN subtracts a count about somebody else's forge item. This corpus
# names its own items qualified -- `README.md` and the hook's own docstring
# both write `ai-config#3117` -- so the qualifier alone cannot decide it, and
# reading it that way silenced the target case in its commonest phrasing. The
# repo alone cannot decide it either: this corpus's briefs name SIBLING items
# just as constantly, and reading only the repo made a count about
# `ai-config#4242` read as this session's own review history. Every source
# `own_items` reads is pinned by environment (`GITHUB_REPOSITORY`,
# `GITHUB_REF`, `GITHUB_HEAD_REF`, and a `gh` stub on `PATH`), so no row
# depends on the remote, the branch, or the PR this checkout happens to be on.
print("\nown-item scope (own repo AND own item, not either alone):")
SELF_REF = ("The five adversarial rounds on ai-config#3107 produced "
            "ten findings.")
SIBLING_REF = "Address the eleven findings on ai-config#4242."


def gh_stub(body):
    """A directory holding a `gh` that runs `body`, for prepending to `PATH`.

    `own_items` shells out to `gh` for the branch's PR number, so a row that
    left it unpinned would move with whatever a real `gh` reported.
    """
    d = tempfile.mkdtemp()
    write_fake_exe(d, "gh", "#!/bin/sh\n"
                   '[ "$*" = "pr view --json number" ] || exit 1\n'
                   + body + "\n")
    return d


_NO_PR = gh_stub("exit 1")
# `gh pr view --json number` prints a JSON object; the hook reads it through
# scripts/lib/pr_view.py (ai-config#4733), with no --jq.
_PR_3107 = gh_stub("echo '{\"number\": 3107}'")
MINE = {"GITHUB_REPOSITORY": "Morrison-Lab/ai-config",
        "GITHUB_REF": "refs/pull/3107/merge",
        "GITHUB_HEAD_REF": "chore/9901-unrelated",
        "PATH": _NO_PR + os.pathsep + os.environ["PATH"]}

# The configuration the deployed hook actually runs in: a Claude Code session
# sets no `GITHUB_REF` item, and the issue-first flow names the branch for the
# ISSUE while the brief names the PR, so `gh` is the only source that carries
# the number the brief uses.
LOCAL = {"GITHUB_REPOSITORY": "Morrison-Lab/ai-config",
         "GITHUB_REF": "refs/heads/fix/3117-brief-premises-cardinality",
         "GITHUB_HEAD_REF": "fix/3117-brief-premises-cardinality",
         "PATH": _PR_3107 + os.pathsep + os.environ["PATH"]}

# The branch alone: `GITHUB_REF` names no pull request and `gh` reports none.
BRANCH = {"GITHUB_REPOSITORY": "Morrison-Lab/ai-config",
          "GITHUB_REF": "refs/heads/fix/3117-brief-premises-cardinality",
          "GITHUB_HEAD_REF": "fix/3117-brief-premises-cardinality",
          "PATH": _NO_PR + os.pathsep + os.environ["PATH"]}
OWN_REPO = [
    (run(SELF_REF, ROUNDS, env=MINE),
     "REMIND", "the session's own repo AND item -- still its own history"),
    (run(SELF_REF, ROUNDS,
         env=dict(MINE, GITHUB_REPOSITORY="sparta-lab/sparta")),
     "silent", "the same sentence when the repo named is somebody else's"),
    (run(SIBLING_REF, ROUNDS, env=MINE),
     "silent", "the session's own repo but a SIBLING item -- not its history"),
    (run(SIBLING_REF.replace("ai-config#", "Morrison-Lab/ai-config#"),
         ROUNDS, env=MINE),
     "silent", "same sibling item, owner-qualified"),
    (run(SELF_REF, ROUNDS, env=LOCAL),
     "REMIND", "no `GITHUB_REF` item: `gh` names the PR the branch does not"),
    (run(SIBLING_REF, ROUNDS, env=LOCAL),
     "silent", "same configuration, a SIBLING item -- not this session's"),
    (run(SELF_REF.replace("3107", "3117"), ROUNDS, env=BRANCH),
     "REMIND", "no `GITHUB_REF` item and no PR: the branch names it"),
    (run(SELF_REF.replace("3107", "3117"), ROUNDS,
         env=dict(BRANCH, GITHUB_HEAD_REF="issue-3117-cardinality")),
     "REMIND", "the branch names it after the word issue"),
    (run(SELF_REF.replace("3107", "2026"), ROUNDS,
         env=dict(BRANCH, GITHUB_HEAD_REF="release-2026-cleanup")),
     "silent", "a year inside a branch name is not an item number (#3218)"),
    (run(SELF_REF.replace("3107", "2026"), ROUNDS,
         env=dict(BRANCH, GITHUB_HEAD_REF="docs/2026-plans/tidy-up")),
     "silent", "nor is a number in an earlier path segment"),
]
shutil.rmtree(_NO_PR, ignore_errors=True)
shutil.rmtree(_PR_3107, ignore_errors=True)
for got, want, desc in OWN_REPO:
    wrong += got != want
    print(f"  {got:<7} {desc}")

# ------------------------------------------------------------ sentinel scope
print("\nsentinel (one shared dir):")
shared = tempfile.mkdtemp()
try:
    seq = [
        (run(INCIDENT_1, None, shared), "REMIND", "first launch"),
        (run(INCIDENT_1, None, shared), "silent", "same claims again -- fires once"),
        (run("`shared/workflow/ardi.md` covers the merged-PR case.", None, shared),
         "REMIND", "a DIFFERENT claim is not suppressed by it"),
    ]
finally:
    shutil.rmtree(shared, ignore_errors=True)
for got, want, desc in seq:
    wrong += got != want
    print(f"  {got:<7} {desc}")

# ------------------------------------------------------------- SendMessage
#
# The channel the guard did not cover until 2026-08-20. A follow-up message to
# a running agent is where corrections and NEW premises land, so it is the
# higher-risk brief, and it was the unguarded one.
#
# The false-positive direction is weighted deliberately here. This hook only
# warns, so a miss costs one unverified premise, while a warn on every routine
# ping gets the whole guard tuned out -- which is why ordinary traffic
# outnumbers the firing cases below.
print("\nSendMessage (the follow-up-brief channel):")

# Text known to fire on its own; reused as the protocol dict's `reason` so
# that case can discriminate a stringifying mutant.
PROTOCOL_REASON = "`shared/workflow/ardi.md` covers the merged-PR case."

SM_REMIND = [
    (INCIDENT_1, "a corpus-state claim sent as a follow-up message"),
    ("Correction to my last message: `shared/workflow/fully-clean.md` "
     "already documents the three-valued exit status, so drop that half.",
     "a CORRECTION carrying a fresh underived premise"),
]

# Ordinary coordination traffic. None of it asserts corpus state, and the
# guard must stay silent on all of it.
SM_SILENT = [
    ("Status ping -- where are you on the PR?", "a status ping"),
    ("Stop what you are doing and report back.", "a stop-and-report"),
    ("Thanks, that is exactly what I needed.", "a thank-you"),
    ("Nice catch on the contradiction. Ship it.", "an acknowledgement"),
    ("Please also request Copilot on that PR when you get a chance.",
     "a plain instruction naming no file"),
    ("Two more things after this one: rerun the tests, then push.",
     "a queued-work note"),
    ("I ran `grep -c quota CLAUDE.md` and got 6, so use 6 not 5.",
     "a claim that PASTES its own deriving command"),
]

for prompt, desc in SM_REMIND:
    v = run(prompt, None, tool_name="SendMessage")
    wrong += v != "REMIND"
    print(f"  {v:<7} {desc}")
for prompt, desc in SM_SILENT:
    v = run(prompt, None, tool_name="SendMessage")
    wrong += v != "silent"
    print(f"  {v:<7} {desc}")

# Codex's `spawn_agent` (ai-config#3740): no BRIEF_TOOLS entry, so the brief
# comes from tool_names.subagent_brief. Before the fix the hook ignored it.
print("\nspawn_agent (Codex launch tool):")
for prompt, desc in SM_REMIND[:2]:
    v = run(prompt, None, tool_name="spawn_agent")
    wrong += v != "REMIND"
    print(f"  {v:<7} {desc}")
for prompt, desc in SM_SILENT[:2]:
    v = run(prompt, None, tool_name="spawn_agent")
    wrong += v != "silent"
    print(f"  {v:<7} {desc}")

# A protocol message is a dict, not prose, and must fail open and silent rather
# than reach `evaluate` as a stringified dict.
#
# Two things make this case discriminate, and it pinned NOTHING without both:
#   - `reason` carries text that genuinely fires as a plain string, so a mutant
#     that stringifies the dict has something to fire on.
#   - a FRESH TMPDIR. A nonexistent TMPDIR silently falls back to /tmp, where
#     the sentinel from an earlier identical claim suppresses the second run --
#     which reads as the mutant being caught when nothing ran.
_pd = tempfile.mkdtemp()
try:
    proto = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"tool_name": "SendMessage",
                          "tool_input": {"to": "lead", "message": {
                              "type": "shutdown_request",
                              "reason": PROTOCOL_REASON}}}),
        capture_output=True, text=True, env=dict(os.environ, TMPDIR=_pd))
finally:
    shutil.rmtree(_pd, ignore_errors=True)
ok = proto.returncode == 0 and not proto.stdout.strip()
wrong += not ok
print(f"  {'silent' if ok else 'BROKE':<7} a protocol dict message is not prose")
SM_EXTRA = 1

# Guard the guard: if PROTOCOL_REASON ever stops firing on its own, the case
# above passes for the wrong reason and silently stops testing anything.
_ctl = run(PROTOCOL_REASON, None, tool_name="SendMessage")
wrong += _ctl != "REMIND"
print(f"  {_ctl:<7} control: that same text DOES fire as a plain string")
SM_EXTRA += 1

# Registration is half the coverage: widening BRIEF_TOOLS without widening
# hooks.json's matcher would leave every case above unreachable in production.
# Assert the binding itself, so the suite cannot pass on a guard nothing calls.
# Resolved from THIS FILE, not from HOOK: a mutation run passes a temp copy as
# HOOK, and pathing off it crashed the suite for a reason unrelated to the
# mutant -- which reads as the mutant being caught when it is not.
_here = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_here), "scripts", "lib"))
from hook_list import read_hook_list  # noqa: E402
_hj = read_hook_list(os.path.join(_here, "hooks.json"))
_matchers = [e.get("matcher", "") for e in _hj["hooks"].get("PreToolUse", [])
             if any("remind-brief-premises" in json.dumps(h)
                    for h in e.get("hooks", []))]
# A matcher may name several tools, so compare the names in every matcher.
reg_ok = {t for m in _matchers for t in m.split("|")} >= {"Agent", "Task", "SendMessage"}
wrong += not reg_ok
print(f"  {'ok    ' if reg_ok else 'WRONG '} hooks.json matcher covers all of "
      f"BRIEF_TOOLS (got {_matchers})")
SM_EXTRA += 1

# --------------------------------------------------- clause-isolation mutants
#
# Each mutant reverts exactly ONE clause of the fire condition, and each is
# paired with a case that ONLY that clause decides. A mutant that changes
# nothing means its clause is untested, which is the failure
# `algorithmatize-checks` warns an ANDed condition hides.
print("\nmutation checks (each must flip its own isolating case):")


def fires(prompt, recs=None):
    tpath = transcript(recs) if recs else ""
    try:
        return bool(hook.evaluate(prompt, tpath))
    finally:
        if tpath:
            os.unlink(tpath)


def kinds(prompt):
    return [k for k, _ in hook.evaluate(prompt, "")]


# `own_repo` reads `GITHUB_REPOSITORY` or `git remote get-url origin`, and
# `own_items` unions `GITHUB_REF`, the checked-out branch, and the PR number
# `gh` reports, so an in-process probe would otherwise depend on which remote
# this checkout points at, which branch it is on, and which PR `gh` names.
# Both pinned here; the subprocess rows above exercise the real resolution.
hook._OWN_REPO = ("morrison-lab", "ai-config")
hook._OWN_ITEMS = frozenset({"3107"})


def _two_matching_digits(text, values, line):
    """Round 2's `enumerates`, kept as the mutant for the threshold it set.

    At least two digits within NEAR_LINES of the claim equal to a printed
    value. Real values run 0 to 3, so any two ordinary small integers beside
    the claim satisfied it.
    """
    pool = list(values)
    hits = 0
    for n, raw in enumerate(text.splitlines()):
        if abs(n - line) > hook.NEAR_LINES:
            continue
        for tok in re.findall(r"\b\d[\d,]*\b", raw):
            v = hook.numeral(tok)
            if v in pool:
                pool.remove(v)
                hits += 1
    return hits >= 2


MUTANTS = [
    ("clause A: the path matcher",
     "PATH", re.compile(r"(?<![\w./-])(zzz-never-matches)"),
     lambda: fires("`shared/workflow/ardi.md` covers the merged-PR case."),
     True, False),

    ("clause B: the content-verb matcher",
     "VERB", r"zzz-never-matches",
     lambda: fires("`shared/workflow/ardi.md` covers the merged-PR case."),
     True, False),

    ("clause B: the cardinality noun rule",
     "COUNT", r"zzz-never-matches",
     lambda: fires("There are three sites in `hooks/no-unreviewed-pr.py`."),
     True, False),

    ("the imperative guard",
     "IMPERATIVE", re.compile(r"zzz-never-matches"),
     lambda: fires("Verify that `CLAUDE.md` carries the quota carve-out."),
     False, True),

    # Both of incident 1's paths must be covered, or the surviving claim keeps
    # the case firing and the mutant flips nothing -- which would look like a
    # tested clause while testing none.
    ("discharge: content, from the transcript",
     "DERIVE_ANY", re.compile(r"zzz-never-matches"),
     lambda: fires(INCIDENT_1,
                   [tool("Bash", {"command": "grep -n carve-out CLAUDE.md "
                                  "shared/workflow/fully-clean.md"}),
                    result("651: ...")]),
     False, True),

    ("discharge: a COUNT needs a COUNTING command",
     "DERIVE_COUNT", re.compile(r"\bzzz\b"),
     lambda: fires("`CLAUDE.md`'s five quota mentions all concern a bot comment.",
                   GREP_C),
     False, True),

    ("discharge: proximity of an in-brief derivation",
     "NEAR_LINES", 10 ** 6,
     lambda: fires("`shared/workflow/ardi.md` covers the merged-PR case.\n"
                   + "\n" * 40
                   + "Unrelated: `grep -n foo shared/workflow/ardi.md`."),
     True, False),

    ("identifiers are not plural nouns (claim KIND, not fire/silent)",
     "NOT_A_NOUN", re.compile(r"zzz-never-matches"),
     lambda: kinds(INCIDENT_1) == ["cardinality", "cardinality"],
     False, True),

    ("discharge key is the full path, not the basename",
     "key_for", staticmethod(lambda p: __import__("os").path.basename(p)),
     lambda: fires("`skills/ardi/SKILL.md` carries a step requiring a claim.\n"
                   "Unrelated: `grep -n paws skills/gip/SKILL.md`.\n"),
     True, False),

    ("an in-brief derivation must sit in a CODE span, not prose",
     "code_segments",
     staticmethod(lambda prompt: enumerate(prompt.splitlines())),
     lambda: fires("`CLAUDE.md` carries the rule that a phrase grep returning "
                   "nothing is not evidence."),
     True, False),

    # The R2 fix must not silently undo the R1 one: reverting to the
    # clause-only window has to flip the aside case and ONLY that case, and
    # the R1 compound-sentence case is asserted above under `REMIND`.
    ("an aside between an imperative and its object still suppresses",
     "imperative_governs",
     staticmethod(lambda text, pos, upto, pattern=None: bool(
         hook.IMPERATIVE.match(text[hook.segment_start(text, pos):upto]))),
     lambda: fires("Verify, before merging, that `CLAUDE.md` carries the rule."),
     False, True),

    ("an aside must not reach across a semicolon",
     "SENTENCE_BOUNDS", r"(?:\n|(?<=[.!?:])\s)",
     lambda: fires("Verify, before merging, that CI passes; "
                   "`CLAUDE.md` carries a quota carve-out."),
     True, False),

    # Clause C, one mutant per half. The fire half must not be reachable
    # without the transcript token, and the discharge half must not be
    # "never discharge", which would pass every firing case and guard nothing.
    ("clause C: the FINDINGS_COUNT token gates the pathless count",
     "FINDINGS_VALUE", re.compile(r"zzz-never-matches"),
     lambda: fires(AGGREGATE_BRIEF, ROUNDS),
     True, False),

    ("clause C: the aggregate noun set",
     "AGGREGATE_NOUNS", {"zzz-never-matches"},
     lambda: fires(AGGREGATE_BRIEF, ROUNDS),
     True, False),

    ("clause C discharge: a command naming the token clears it",
     "DERIVE_AGGREGATE", re.compile(r"zzz-never-matches"),
     lambda: fires("The PR closed ten findings.", ROUNDS_SUMMED),
     False, True),

    # The discharge half, isolated in the other direction. Widening it back to
    # any counting command is what the suite could not see, because both
    # discharge cases above name the review log and so pass under either rule.
    ("clause C discharge: it must NAME the token, not merely count",
     "DERIVE_AGGREGATE", re.compile(r"FINDINGS_COUNT|wc|grep -c"),
     lambda: fires(AGGREGATE_BRIEF, ROUNDS_UNRELATED),
     True, False),

    # The claim-side gate, isolated. Accepting any count while two values
    # exist is what made every quoted per-round figure fire.
    ("clause C: the claim's numeral must not be one of the printed values",
     "numeral", staticmethod(lambda tok: None),
     lambda: fires("Address the three findings from the last round.", ROUNDS),
     False, True),

    ("clause C: a brief listing the addends carries its own derivation",
     "enumerates", staticmethod(lambda text, values, line: False),
     lambda: fires("The five rounds returned 2, 3, 3, 1 and 0 findings.",
                   ROUNDS),
     False, True),

    # The threshold itself, reverted to what round 2 shipped: at least two
    # digits near the claim equal to a printed value. An inline step list
    # supplies two such digits and nothing more, so it isolates the threshold
    # rather than any of the narrowings that used to sit beside it.
    ("clause C: the addends are the WHOLE multiset, not any two matching digits",
     "enumerates", staticmethod(_two_matching_digits),
     lambda: fires(AGGREGATE_BRIEF + "\nSteps: 1) rebase 2) push 3) watch.",
                   ROUNDS),
     True, False),

    # The mask, isolated on the parse it fixes rather than on fire/silent:
    # without it the sentence reports `3107 the five rounds` AND loses its
    # real claim to the consumed span.
    ("clause C: a forge reference is not the claim's cardinality",
     "REF_NUMBER", re.compile(r"(zzz-never-matches)(zzz)"),
     lambda: [q for _, q, _, _ in hook.aggregate_claims(
         "Measured on #3107 the five rounds gave ten findings.")]
     == ["five rounds", "ten findings"],
     True, False),

    # AGG_FOREIGN's own-repo carve-out. `own_repo` is pinned rather than
    # resolved from the checkout, so the case does not depend on which remote
    # this suite happens to run against.
    ("clause C: a qualified reference to the session's OWN repo is not foreign",
     "own_repo", staticmethod(lambda: (None, None)),
     lambda: bool(hook.aggregate_claims(SELF_REF)),
     True, False),

    # The other half of the same carve-out, mutation-checked alone: widening
    # `own_items` to every number is what made a SIBLING item in the same repo
    # read as this session's own review history.
    ("clause C: the carve-out needs the session's own ITEM, not just its repo",
     "own_items", staticmethod(lambda: frozenset({"3107", "4242"})),
     lambda: bool(hook.aggregate_claims(SIBLING_REF)),
     False, True),

    ("clause C: the addends must sit beside the claim",
     "NEAR_LINES", 10 ** 6,
     lambda: fires(AGGREGATE_BRIEF + "\n" * 20
                   + "The rounds returned 2, 3, 3, 1 and 0.", ROUNDS),
     True, False),

    ("clause C: a count about another forge item is not this session's",
     "AGG_FOREIGN", re.compile(r"zzz-never-matches"),
     lambda: fires("sparta#1375 had 8 findings.", ROUNDS),
     False, True),

    ("clause C: an intention is not a count of what happened",
     "AGG_INTENT", re.compile(r"zzz-never-matches"),
     lambda: fires("I want eleven reviews of this before we merge.", ROUNDS),
     False, True),

    ("clause C: only this session's own agent results arm it",
     "AGENT_TOOLS", frozenset({"agent", "task", "bash"}),
     lambda: fires("Address the eleven findings on that other PR.", FOREIGN_PR),
     False, True),

    ("clause C: a not-yet count is not a review-history count",
     "AGG_NOT_YET", re.compile(r"zzz-never-matches"),
     lambda: fires("There are eleven reviews pending on the stack.", ROUNDS),
     False, True),

    ("clause C imperative: its own verb list, not the general one",
     "AGG_IMPERATIVE", re.compile(r"zzz-never-matches"),
     lambda: fires("Count the eleven findings yourself before writing.",
                   ROUNDS),
     False, True),

    ("tool_result must carry output",
     "_none_", None,
     lambda: fires(INCIDENT_1,
                   [tool("Bash", {"command": "grep -n carve-out CLAUDE.md"}),
                    result("   ")]),
     True, True),
]

for desc, attr, mutant, probe, want_before, want_after in MUTANTS:
    before = probe()
    if attr == "_none_":
        after = before  # no mutant: this row asserts a standing property
    else:
        original = getattr(hook, attr)
        setattr(hook, attr, mutant)
        try:
            after = probe()
        finally:
            setattr(hook, attr, original)
    ok = before == want_before and after == want_after
    wrong += not ok
    flip = "" if attr == "_none_" else f" -> {after}"
    print(f"  {'ok   ' if ok else 'WRONG'}  {desc}: {before}{flip}")

# A property, not another example. Round 3's leak was one missing character in
# a regex, and no by-example suite is obliged to notice one -- so assert the
# invariant the two windows are supposed to hold instead of adding a case and
# hoping the next omission looks like this one.
print("\nsegment-boundary invariant:")
diff = set(hook.CLAUSE_BOUNDS) ^ set(hook.SENTENCE_BOUNDS)
ok = diff == {","}
wrong += not ok
print(f"  {'ok   ' if ok else 'WRONG'}  the two windows differ by exactly ',' (got {diff or 'nothing'})")

total = (1 + len(REMIND) + len(SILENT) + len(CONTRACT) + 1 + CONTRACT_EXTRA
         + len(OWN_REPO) + len(seq)
         + len(SM_REMIND) + len(SM_SILENT) + SM_EXTRA + len(MUTANTS)
         + len(SM_REMIND[:2]) + len(SM_SILENT[:2]))
print(f"\n{total - wrong}/{total} correct"
      + ("" if wrong == 0 else f"  ({wrong} WRONG)"))
sys.exit(1 if wrong else 0)

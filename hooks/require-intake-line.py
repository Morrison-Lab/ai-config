#!/usr/bin/env python3
"""PreToolUse deny: a thread start, or new work for an existing thread, records its intake.

Ezra, 2026-12-11 (ai-config#6677): "every issue I give to an agent gets handled
in the following step: 1. review for accuracy of concern 2. if a real concern,
file it as one or more issues 3. triage the new issue(s) relative to existing
issues 4. keep working through issues in priority order; only start the newly
presented issues if they are high priority". Rule:
shared/workflow/triage-new-asks.md.

Why a deny hook: routing an issue into work happens at one visible call, the
thread start (or the message that hands an existing thread new work). Whether
that call carries a written intake record is decidable from its text, so the
skipped pass is denied there rather than reminded (ai-config#4741). Whether the
recorded evidence is true is a judgment no regex can make; the line forces it
to be written where the user and the thread can both read it.

## What it decides

  - `mcp__hearthbot__start_thread`, or `mcp__hearthbot__message_thread` that
    assigns new work (it has no `No-new-work:` line) -> DENY unless the
    instructions hold one line of these forms:

        Intake: not an issue -- <what the ask is, at least 4 words>
        Intake: to intake -- <the ask, at least 4 words>
        Intake: backlog -- <existing issue link>, P1|P2|P3
        Intake: pr -- <existing PR's URL>, P1|P2|P3
        Intake: accurate -- <evidence>; Filed: <issue links>; Priority: P1|P2|P3[; Starts-now: ...]

    where, for the last form,
      1. the verdict is `accurate` or `partly accurate` (an inaccurate concern
         is answered with the evidence, never filed or worked);
      2. the evidence after `--` has at least MIN_WORDS words;
      3. `Filed:` names at least one issue (`#N` with N > 0, `repo#N`, or an
         `/issues/N` URL) and does not open with `none`; PR_REF removes a
         ref labelled `PR`, `PRs`, `pull`, `pull request` or `MR`, a `/pull/N`
         URL and a GitLab `!N` first, so a PR cannot pass as the issue;
      4. `Priority:` is P1, P2 or P3;
      5. a P2 or P3 item carries `Starts-now: nothing open outranks or ties
         it -- <evidence, at least MIN_WORDS words>`. Step 4 lets a non-P1
         item start only on an empty queue, so that is the only reason accepted.
    The `backlog` form needs an issue ref and a priority, and the same
    Starts-now field when the priority is P2 or P3.
    The `pr` form is for work on a PR that already exists and has no issue
    (#6906). It needs the PR's URL (`/pull/N` or `/merge_requests/N`), since a
    bare `repo#N` could name an issue, and the rest as `backlog` does.
    The `to intake` form (Ezra, 2026-12-13: intake and execution run in
    separate threads) is the coordinator's forward of a raw ask to the
    standing intake thread, which runs the pass itself; it needs only the ask.
    It is accepted on `message_thread` only: a thread start is denied with it,
    since a start runs work and work runs on a filed issue. For both short
    forms the `--` must follow the label directly, with no field before it.
    A leading `**` or `_` around the label (`**Intake:**`) is ignored.
    Any form may add `; Tier: 1|2|3` (#6774, a project that ranks work by
    core and side repos); a value other than 1, 2 or 3 is denied, and tier 3
    (side-repo work) needs `; Tier-1-clear: <evidence, at least MIN_WORDS
    words>` that no tier 1 item waits. A start that omits `Tier:` passes,
    since the hook cannot tell which project it belongs to; the adversarial
    reviewer's intake section checks that.
    A form that states a priority may add `; Repo-class: notes|infra` (#6784, a
    project that picks notes-repo issues before infra-repo issues of the same
    priority). Another value is denied, and `infra` needs `; Notes-first:` in
    one of two forms:
        no open, unowned notes-repo issue at Pn -- <the issue search you ran>
        unblocks <PR, issue or thread link> -- <what it holds up>
    where Pn is the item's own priority and the search names `is:issue`,
    `is:open`, `label:Pn` and at least one `repo:`. The hook sees neither the
    project nor its memory, so a start that omits `Repo-class:` passes, as one
    that omits `Tier:` does.
  - Everything else -> silent. Never emits `allow`.

The tool names are matched with `str.endswith` on the full
`mcp__hearthbot__...` name, as require-model-choice.py does, so a tool served
under another MCP server name is not matched. ALLOW_NO_INTAKE_LINE=1 overrides.

## Limits

A single agent that answers an issue by editing files in its own session makes
no launch, so nothing here sees it; the fragment and the skills that receive
asks (triage, st, gi, send-notes) carry the rule there. Nothing here can tell
whether an ask recorded as `not an issue` really raises no concern; the
adversarial reviewer's intake section checks that. The tool input names the
target thread only by id, so nothing here can tell a `to intake` forward sent
to the intake thread from one misrouted to an execution thread; the reviewer's
intake section checks that too. A subagent launch is
not checked: it runs inside work that has already been through intake, and
warn-agent-spawn-without-backlog-check.py covers its tracker half.

Run with `--dry-run '<payload json>'` to see the verdict without acting.
Fails open on parse trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_NO_INTAKE_LINE"
THREAD_SUFFIX = "mcp__hearthbot__start_thread"
MESSAGE_SUFFIX = "mcp__hearthbot__message_thread"
MIN_WORDS = 4
INTAKE_LINE = re.compile(r"^[ \t>*_-]*Intake:(.*)$", re.M | re.I)
NO_NEW_WORK = re.compile(r"^[ \t]*No-new-work:[ \t]*\S", re.M | re.I)
FIELD = re.compile(r";\s*(Filed|Priority|Starts-now|Tier-1-clear|Tier|Repo-class|Notes-first):", re.I)
TIER = re.compile(r"^\s*([123])\s*$")
REPO_CLASS = re.compile(r"^\s*(notes|infra)\s*$", re.I)
NO_NOTES = re.compile(r"^\s*no\s+open,?\s+unowned\s+notes-repo\s+issues?\s+at\s+P([123])\s*--", re.I)
UNBLOCKS = re.compile(r"^\s*unblocks\s+(.*?)\s--\s", re.I)
SEARCH_TERMS = (r'is:issue\b', r'is:open\b', r'label:"?P{level}\b', r'repo:"?[\w.-]+/\w')
BLOCKED_REF = re.compile(r"#0*[1-9]\d*\b|/(?:issues|pull)/0*[1-9]\d*\b|\bcmsg_\w+")
NOT_ISSUE = re.compile(r"^\s*not\s+an?\s+(?:issue|concern)\b", re.I)
TO_INTAKE = re.compile(r"^\s*to\s+intake\b", re.I)
VERDICT_OK = re.compile(r"^\s*(?:partly\s+|partially\s+)?accurate\s*$", re.I)
VERDICT_BAD = re.compile(r"^\s*(?:in|not\s+)accurate\b|^\s*mistaken\b|^\s*wrong\b", re.I)
BACKLOG = re.compile(r"^\s*backlog\b", re.I)
PR_FORM = re.compile(r"^\s*pr\b", re.I)
PR_URL = re.compile(r"https://\S+?/(?:pull|merge_requests)/0*[1-9]\d*\b")
ISSUE_REF = re.compile(r"(?:\b[\w.-]+/)?[\w.-]*#0*[1-9]\d*\b|/issues/0*[1-9]\d*\b")
# A PR named in Filed: is removed before ISSUE_REF looks, so it cannot pass as an issue.
# A label may head a list ("PRs #5, #6 and #8"), so every ref the list joins goes too.
_ONE_REF = r"(?:[\w.-]+/)?[\w.-]*#?\d+"
PR_REF = re.compile(r"\b(?:PRs?|pulls?|pull\s+requests?|MRs?)\b[\s:\[\]]*" + _ONE_REF
                    + r"(?:\s*(?:,|&|\band\b)\s*" + _ONE_REF + r")*"
                    r"|/pull/\d+\b|(?<![\w!])![0-9]+\b", re.I)
NONE = re.compile(r"^\s*(?:none|n/?a|nothing)\b", re.I)
PRIORITY = re.compile(r"^\s*P([123])\b", re.I)
ANY_PRIORITY = re.compile(r"\bP([123])\b")
EMPTY_QUEUE = re.compile(r"^\s*nothing\s+open\s+outranks\s+(?:or\s+ties\s+)?it\b", re.I)
STARTS = ("`Starts-now: nothing open outranks or ties it -- <the query you ran and what it "
          "showed>`")
TEMPLATE = ("`Intake: accurate -- <evidence you checked>; Filed: <issue links>; "
            "Priority: <P1|P2|P3>` and, for P2 or P3 only, `; " + STARTS[1:] + "\n"
            "or, to launch on an issue already filed and triaged:\n"
            "`Intake: backlog -- <issue link>, <P1|P2|P3>` (plus the same Starts-now "
            "field for P2 or P3)\n"
            "or, for work on an open PR that has no issue:\n"
            "`Intake: pr -- <PR URL>, <P1|P2|P3>` (plus the same Starts-now field)\n"
            "or, for an ask that raises no concern (a draft, a lookup):\n"
            "`Intake: not an issue -- <what the ask is>`")
FORWARD = ("\nor, in a message forwarding a raw ask to the standing intake thread only:\n"
           "`Intake: to intake -- <the ask>`")


def _payload():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    pos = [a for a in args if not a.startswith("-")]
    if dry and pos and pos[0].strip().startswith("{"):
        try:
            return json.loads(pos[0]), True
        except ValueError:
            return {}, True
    try:
        p = json.load(sys.stdin)
        return (p if isinstance(p, dict) else {}), dry
    except ValueError:
        return {}, dry


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _words(text):
    return len(re.findall(r"[A-Za-z0-9#']+", text or ""))


def parse(body):
    """{'verdict', 'why', 'filed', 'priority', 'starts-now'} from an Intake line's body."""
    cuts = list(FIELD.finditer(body))
    head = body[:cuts[0].start()] if cuts else body
    verdict, _, why = head.partition("--")
    fields = {"verdict": verdict.strip(), "why": why.strip()}
    for i, c in enumerate(cuts):
        end = cuts[i + 1].start() if i + 1 < len(cuts) else len(body)
        fields[c.group(1).lower()] = body[c.end():end].strip()
    return fields


def start_problem(level, starts):
    """Step 4: a P2 or P3 item starts only on a queue with nothing above or level with it."""
    if level == "1":
        return []
    if EMPTY_QUEUE.match(starts) and _words(starts.partition("--")[2]) >= MIN_WORDS:
        return []
    return [f"a P{level} item may start only when no work is in progress and nothing open "
            f"outranks or ties it: add {STARTS}, or file and queue it instead of starting it"]


def tier_problem(fields):
    """#6774: an optional Tier field is 1, 2 or 3, and tier 3 shows no tier 1 item waits."""
    if "tier" not in fields:
        return []
    tm = TIER.match(fields["tier"])
    if not tm:
        return [f"`Tier: {fields['tier']}` is not 1, 2 or 3"]
    if tm.group(1) == "3" and _words(fields.get("tier-1-clear", "")) < MIN_WORDS:
        return ["a tier 3 (side-repo) start needs `Tier-1-clear: <the open core PRs and "
                f"threads you checked>` (at least {MIN_WORDS} words): side-repo work starts "
                "only when no tier 1 item is waiting on a thread"]
    return []


def notes_first_problem(fields, level):
    """#6784: an infra-repo item shows no notes-repo item of its priority waits, or what it unblocks."""
    if "repo-class" not in fields:
        return []
    cm = REPO_CLASS.match(fields["repo-class"])
    if not cm:
        return [f"`Repo-class: {fields['repo-class']}` is not notes or infra"]
    if cm.group(1).lower() == "notes" or not level:
        return []
    value = fields.get("notes-first", "")
    evidence = value.partition("--")[2]
    none_open = NO_NOTES.match(value)
    if none_open and none_open.group(1) == level and all(
            re.search(r"(?<![\w-])" + term.replace("{level}", level), evidence, re.I)
            for term in SEARCH_TERMS):
        return []
    unblocks = UNBLOCKS.match(value)
    if unblocks and BLOCKED_REF.search(unblocks.group(1)) and _words(evidence) >= MIN_WORDS:
        return []
    return [f"an infra-repo item at P{level} waits for the notes-repo items at P{level}: add "
            f"`Notes-first: no open, unowned notes-repo issue at P{level} -- <the search you ran, "
            f"with is:issue is:open label:P{level} and each repo:>`, or "
            "`Notes-first: unblocks <PR, issue or thread link> -- <what it holds up>` "
            f"(at least {MIN_WORDS} words)"]


def stated_priority(body):
    """The item's own priority digit, or '' for a form that states none."""
    if NOT_ISSUE.match(body) or TO_INTAKE.match(body):
        return ""
    f = parse(body)
    pm = (ANY_PRIORITY.search(f["why"]) if BACKLOG.match(body) or PR_FORM.match(body)
          else PRIORITY.match(f.get("priority", "")))
    return pm.group(1) if pm else ""


def problems(text, forward=False):
    """Problems with the Intake line; `forward` allows the message-only `to intake` form."""
    m = INTAKE_LINE.search(text)
    if not m:
        return ["there is no `Intake:` line"]
    # `**Intake:** ...` leaves the closing bold marker at the start of the body.
    body = m.group(1).lstrip("*_ \t")
    fields = parse(body)
    return (_form_problems(body, forward) + tier_problem(fields)
            + notes_first_problem(fields, stated_priority(body)))


def _form_problems(body, forward):
    """Problems with the Intake line's form-specific fields."""
    if TO_INTAKE.match(body) and not forward:
        return ["`Intake: to intake` forwards a raw ask in a message to the standing intake "
                "thread; a thread start runs on a filed issue, so use another form"]
    for form, label in ((NOT_ISSUE, "not an issue"), (TO_INTAKE, "to intake")):
        if not form.match(body):
            continue
        head, sep, _ = body.partition("--")
        # Count only the reason, cut at the first field, so `; Tier: 1` adds no words.
        if not sep or FIELD.search(head) or _words(parse(body)["why"]) < MIN_WORDS:
            return [f"`Intake: {label}` needs `-- <what the ask is>` "
                    f"(at least {MIN_WORDS} words)"]
        return []
    if BACKLOG.match(body) or PR_FORM.match(body):
        f = parse(body)
        out = []
        form = "pr" if PR_FORM.match(body) else "backlog"
        if form == "pr" and not PR_URL.search(f["why"]):
            out.append("`Intake: pr` needs the PR's URL (`https://.../pull/N`)")
        if form == "backlog" and not ISSUE_REF.search(PR_REF.sub(" ", f["why"])):
            out.append("`Intake: backlog` needs the existing issue's link (`#N` or an issue URL)")
        pm = ANY_PRIORITY.search(f["why"])
        if not pm:
            out.append(f"`Intake: {form}` needs the item's priority (P1, P2 or P3)")
        else:
            out += start_problem(pm.group(1), f.get("starts-now", ""))
        return out
    f = parse(body)
    out = []
    if VERDICT_BAD.match(f["verdict"]):
        return ["the verdict says the concern is not accurate, so it is not filed or worked: "
                "reply to the user with the evidence instead of starting work"]
    if not VERDICT_OK.match(f["verdict"]):
        out.append(f"the verdict `{f['verdict']}` is not `accurate` or `partly accurate`")
    if _words(f["why"]) < MIN_WORDS:
        out.append("the verdict needs `-- <the evidence you checked>` "
                   f"(at least {MIN_WORDS} words)")
    filed = f.get("filed", "")
    if NONE.match(filed) or not ISSUE_REF.search(PR_REF.sub(" ", filed)):
        out.append("`Filed:` names no issue (`#N`, `repo#N` or an issue URL; a PR does not "
                   "count): file each real concern before working it")
    pm = PRIORITY.match(f.get("priority", ""))
    if not pm:
        out.append("`Priority:` is not P1, P2 or P3")
    else:
        out += start_problem(pm.group(1), f.get("starts-now", ""))
    return out


def decide(payload):
    if os.environ.get(OVERRIDE):
        return None
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input")
    if not isinstance(inp, dict):
        return None
    text = "\n".join(_strings(inp))
    if tool.endswith(MESSAGE_SUFFIX):
        if NO_NEW_WORK.search(text):
            return None
    elif not tool.endswith(THREAD_SUFFIX):
        return None
    forward = tool.endswith(MESSAGE_SUFFIX)
    found = problems(text, forward)
    if not found:
        return None
    return ("[hook: require-intake-line] Ezra, 2026-12-11 (ai-config#6677): every issue the "
            "user gives an agent is checked for accuracy, filed, triaged against the open "
            "issues, and worked in priority order; a new item starts now only if it is high "
            "priority. Record that intake in the instructions before routing work:\n\n"
            + TEMPLATE + (FORWARD if forward else "") + "\n\nProblems:\n- " + "\n- ".join(found)
            + "\n\nSee shared/workflow/triage-new-asks.md. " + OVERRIDE + "=1 overrides.")


def main():
    try:
        payload, dry = _payload()
        reason = decide(payload) if payload else None
    except Exception:
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}
    if reason:
        out["hookSpecificOutput"]["permissionDecision"] = "deny"
        out["hookSpecificOutput"]["permissionDecisionReason"] = reason
        print(json.dumps(out))
    elif dry:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

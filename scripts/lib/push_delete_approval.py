"""A typed approval for one exact lease-pinned branch-deleting push.

CC Safety Net's `git.push-delete` rule refuses every agent
`git push --delete`, and nothing said in chat lifted it (ai-config#6117).
`hooks/run-cc-safety-net.py` passes one such push only when all hold:

- The deny names `git.push-delete` as its only rule (`sole_push_delete_deny`).
- The command is `git push https://github.com/<o>/<r>
  --force-with-lease=refs/heads/<b>:<sha> ... --delete <b> ...` and nothing
  else: every deleted branch is leased to its 40-hex tip and every lease is
  deleted, so GitHub refuses a branch that moved (`leased_delete_push`).
- The user TYPED a line reading only `approve-push-delete <key>` within
  `WINDOW` seconds; `<key>` is the first `KEY_HEX` hex digits of the raw
  command's sha256 (`approval_key`), so one changed byte is another key.
  "Typed" is the merge hooks' `_typed_text`: reminders, coordinator notes,
  non-principal messages and card taps (whose label the agent wrote) are
  removed. Only a typed CLI record or a human-origin SDK wake counts
  (`record_source`). A line typed in a project thread arrives inside the
  wake's triggering principal `<message>` element, whose body alone is
  read (`principal_wake_bodies`, ai-config#6177).

The approval is not consumed: a push that failed on the network can be
retried within the window, and one that ran fails at GitHub, its leased
branches gone.

LIMIT, shared with every typed-words gate in ai-config: an agent that can
write to its own transcript file could forge a user record. The window
and the exact-command key narrow what a forged record could do to one
lease-pinned push the agent itself composed.
"""
from __future__ import annotations

import hashlib
import re
import shlex
from datetime import datetime, timezone

WINDOW = 1800
PREFIX = "approve-push-delete"
KEY_HEX = 32
# The whole line, so a sentence that only mentions the approval is not one.
RX_APPROVAL = re.compile(rf"^[ \t]*approve-push-delete[ \t]+([0-9a-f]{{{KEY_HEX}}})[ \t]*$",
                         re.IGNORECASE | re.MULTILINE)
RX_LEASE = re.compile(r"\A--force-with-lease=refs/heads/([A-Za-z0-9._/-]+):([0-9a-fA-F]{40})\Z")
RX_BRANCH = re.compile(r"\A[A-Za-z0-9._/-]+\Z")
# The full URL, never a remote name: `origin` resolves through local git
# config, so the key would not bind which repository loses the branches.
RX_REMOTE = re.compile(
    r"\Ahttps://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+?(?:\.git)?\Z")
RX_UNSAFE = re.compile(r"[;&|`$<>(){}\\\n\r\v\f'\"*?!~#]")
# A project-thread wake holds the user's message as one element on one line
# (`<message trigger="true" from="human" trust="principal" ...>approve-push-
# delete <key></message>`), so the line-anchored match needs that element's
# body by itself (ai-config#6177). The wake is parsed positively, from the
# raw record text: a body is taken only from the one message element that
# triggered the wake, whose ancestors are exactly wake, project and thread,
# in that order (`WAKE_PATH`), whose
# attributes name exactly one `trigger="true"`, `from="human"` and
# `trust="principal"`, and whose body holds no tag. Anything else, such as
# an element inside an event, a relay, a note or a citation, or an earlier
# message the wake repeats as history, gives nothing. The harness escapes
# `<` in every body, so markup that does not parse as well-formed tags
# means the record is not a plain wake, and it gives nothing.
WAKE_PATH = ("wake", "project", "thread")
# A whole tag, quoted attribute values included, so a close tag written
# inside a value is part of its tag.
RX_TAG = re.compile(r"<[^<>\"]*(?:\"[^\"]*\"[^<>\"]*)*>")
RX_TAG_PARTS = re.compile(r"\A<(/?)([\w-]+)((?:\s+[\w-]+=\"[^\"]*\")*)\s*(/?)>\Z")
RX_ATTR = re.compile(r"\s+([\w-]+)=\"([^\"]*)\"")
PRINCIPAL = {"trigger": "true", "from": "human", "trust": "principal"}


def _principal_attrs(attrs: str) -> bool:
    """Whether `attrs` name the triggering human principal, each exactly once."""
    pairs = [(name.lower(), value) for name, value in RX_ATTR.findall(attrs)]
    names = [name for name, _ in pairs]
    if any(names.count(name) != 1 for name in PRINCIPAL):
        return False
    values = dict(pairs)
    return all(values[name] == want for name, want in PRINCIPAL.items())


def principal_wake_bodies(raw: str) -> list[str]:
    """The bodies of the triggering principal messages of the wake in `raw`.

    Empty unless every `<` in `raw` begins a well-formed tag, every tag
    closes in order, and exactly one element says `trigger="true"`, so
    malformed or forged markup, or a second trigger, gives nothing.
    """
    raw = raw.strip()
    tags = list(RX_TAG.finditer(raw))
    # One wake is the whole record: it opens at the first character and
    # closes at the last, so prose, a fence or a sibling root gives nothing.
    if (not tags or tags[0].start() != 0 or tags[-1].end() != len(raw)
            or not re.match(r"<wake[\s>]", tags[0].group(0), re.IGNORECASE)):
        return []
    starts = {m.start() for m in tags}
    if any(c == "<" and i not in starts for i, c in enumerate(raw)):
        return []
    stack, bodies, triggers = [], [], 0
    for k, m in enumerate(tags):
        parts = RX_TAG_PARTS.match(m.group(0))
        if parts is None:
            return []
        closing, name, attrs, self_closing = parts.groups()
        name = name.lower()
        if closing:
            if not stack or stack[-1] != name or attrs:
                return []
            stack.pop()
            if not stack and k != len(tags) - 1:
                return []
            continue
        # Any element whose parsed attributes say trigger="true" counts, a
        # self-closing one included, so a second trigger anywhere refuses.
        if any(key.lower() == "trigger" and value.lower() == "true"
               for key, value in RX_ATTR.findall(attrs)):
            triggers += 1
        if self_closing:
            continue
        nxt = tags[k + 1] if k + 1 < len(tags) else None
        if (name == "message" and tuple(stack) == WAKE_PATH
                and _principal_attrs(attrs)
                and nxt is not None and nxt.group(0).lower().startswith("</message")):
            bodies.append(raw[m.end():nxt.start()])
        stack.append(name)
    return bodies if not stack and triggers == 1 and len(bodies) == 1 else []


RX_RULE = re.compile(r"\bRule:\s*([A-Za-z0-9._-]+)")
RX_REASON = re.compile(r"\bReason:")
LIFTED_RULE = "git.push-delete"


def sole_rule_deny(said: str, rule: str) -> bool:
    """Whether CC Safety Net's output names `rule` and no other rule.

    A decision can carry more than one reason. Lifting it because one of
    them is `rule` would drop the others too, so the lift needs exactly one
    `Rule:` line, naming `rule`, and at most one `Reason:` line.
    """
    return (RX_RULE.findall(said) == [rule]
            and len(RX_REASON.findall(said)) <= 1)


def sole_push_delete_deny(said: str) -> bool:
    """Whether CC Safety Net's output names git.push-delete and no other rule."""
    return sole_rule_deny(said, LIFTED_RULE)


def approval_key(command: str) -> str:
    """The KEY_HEX hex digits the user types to approve exactly `command`."""
    return hashlib.sha256(command.encode("utf-8")).hexdigest()[:KEY_HEX]


def leased_delete_push(command: str) -> bool:
    """Whether `command` is only a lease-pinned delete of remote branches."""
    text = command.strip()
    if not text or RX_UNSAFE.search(text):
        return False
    try:
        tokens = shlex.split(text)
    except ValueError:
        return False
    if tokens[:2] != ["git", "push"] or len(tokens) < 6:
        return False
    if not RX_REMOTE.match(tokens[2]):
        return False
    leases, i = {}, 3
    while i < len(tokens) and tokens[i].startswith("--force-with-lease="):
        m = RX_LEASE.match(tokens[i])
        if not m or m.group(1) in leases:
            return False
        leases[m.group(1)] = m.group(2)
        i += 1
    if not leases or i >= len(tokens) or tokens[i] != "--delete":
        return False
    deletes = tokens[i + 1:]
    if len(deletes) != len(set(deletes)):
        return False
    if not all(plain_branch(b) for b in deletes):
        return False
    return set(deletes) == set(leases)


def plain_branch(name: str) -> bool:
    """Whether `name` can only mean `refs/heads/<name>` on the remote.

    A delete of `refs/heads/main` under a lease on
    `refs/heads/refs/heads/main` would pass a plain set comparison while
    the lease pins a different ref, so a name that git could read as a full
    ref (`refs/...`, `HEAD`) is refused, as is one git refuses anyway.
    """
    if not RX_BRANCH.match(name) or name.startswith(("-", "/", "refs/")):
        return False
    if name == "HEAD" or name.endswith(("/", ".lock", ".")):
        return False
    return ".." not in name and "//" not in name


def _when(rec) -> float | None:
    stamp = rec.get("timestamp")
    if not isinstance(stamp, str):
        return None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def record_source(rec) -> str | None:
    """Which kind of user record may carry the approval: "typed", "sdk", or None.

    The allowlist `hooks/no-unauthorized-merge.py`'s `_mwr_grant_source`
    uses. "typed" is a typed CLI prompt, with no `promptSource` and no
    `origin`. "sdk" is a project-thread wake, `promptSource == "sdk"` with
    an `origin` whose `kind` is "human"; only it has a message opened. Any
    other record, such as a `promptSource` "system" notification, is None.
    """
    has_source = "promptSource" in rec
    has_origin = "origin" in rec
    if not has_source and not has_origin:
        return "typed"
    origin = rec.get("origin")
    if (rec.get("promptSource") == "sdk" and isinstance(origin, dict)
            and origin.get("kind") == "human"):
        return "sdk"
    return None


def typed_approval(records, blocks, typed_text, key: str, now: float) -> bool:
    """Whether a user record from the last WINDOW seconds types the approval.

    `records` is an iterable of transcript records, and `blocks` and
    `typed_text` are the merge hooks' readers, passed in so this module
    keeps one copy of the "typed" rule rather than its own.
    """
    for rec in records:
        # The exclusions `hooks/no-unauthorized-merge.py`'s `_prompt_text`
        # applies: none of these records is a prompt the user typed.
        if (rec.get("isSidechain") or rec.get("isMeta") or rec.get("isCompactSummary")
                or "toolUseResult" in rec):
            continue
        if any(block.get("type") == "tool_result" for block in blocks(rec)):
            continue
        source = record_source(rec)
        if source is None:
            continue
        role = rec.get("type") or (rec.get("message") or {}).get("role")
        if role not in ("user", "USER_INPUT"):
            continue
        when = _when(rec)
        if when is None or not 0 <= now - when <= WINDOW:
            continue
        for block in blocks(rec):
            if block.get("type") != "text":
                continue
            raw = block.get("text") or ""
            if source == "sdk":
                # Only the wake's own triggering principal message is the
                # user's; `typed_text` still drops a card tap's body.
                text = "\n".join(typed_text(body) for body in principal_wake_bodies(raw))
            else:
                text = typed_text(raw)
            if any(m.group(1).lower() == key for m in RX_APPROVAL.finditer(text)):
                return True
    return False

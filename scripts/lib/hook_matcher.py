"""Decide whether a hooks.json matcher fires on a tool call, as Claude Code does.

Shared by scripts/check-hook-catalog.py, which looks for double bindings, and
hooks/forward-renamed-github-mcp.py, which runs the hooks bound to a tool's
standard name.
"""
from __future__ import annotations

import re

# How the harness decides whether a matcher applies to a tool call, measured
# 2026-09-04 by extracting the matcher functions from the standalone native
# `claude` binary this container runs, version 2.1.260 per `claude --version`,
# and re-running them under node:
#
#     function dls(e, n, r) {
#       if (!(n ? /^[a-zA-Z0-9_|, -]+$/ : /^[a-zA-Z0-9_|]+$/).test(e)) return;
#       return e.split(n ? /[|,]/ : "|").map(d => d.trim())
#                .filter(Boolean).flatMap(d => sge(hu(d), r));
#     }
#     function mur(e, n, r, o, d, p) {
#       if (!n || n === "*") return true;
#       let y = dls(n, r, o), E = pur(e, d, p);
#       if (y !== undefined) return y.includes(e) || E.some(v => y.includes(v));
#       try {
#         let v = new RegExp(n);
#         if (v.test(e)) return true;
#         if (mls.test(n) && E.some(R => v.test(R))) return true;
#         for (let R of c8t(e)) if (v.test(R)) return true;
#         for (let R of J8(e, o)) if (v.test(R)) return true;
#         return false;
#       } catch {
#         return t(`Invalid regex pattern in hook matcher: ${n}`), false;
#       }
#     }
#
# So there are three branches, and the first two are NOT regex matching:
#
#   plain name        exact string equality. `Edit` does not match
#                     `NotebookEdit`, so three single-tool groups are three
#                     disjoint bindings rather than a triple invocation.
#   `A|B|C`           exact membership of the trimmed parts. An alternation is
#                     usable, not inert, and is one group rather than three.
#   anything else     an UNANCHORED JavaScript regex, which is why
#                     `mcp__github__.*` works and `mcp__github__*` does not.
#
# `mur`'s third argument is `fur.has(hook_event_name)`, so on the events in
# WIDE_MATCHER_EVENTS the fast-path class is `[A-Za-z0-9_|, -]` and the
# separator is `[|,]`: a comma-joined matcher is an alternation there, not a
# regex. Off those events the class is `[A-Za-z0-9_|]` and the separator is
# `|` alone.
WIDE_MATCHER_EVENTS = frozenset({
    "PreToolUse", "PostToolUse", "PostToolUseFailure", "PermissionRequest",
    "PermissionDenied", "UserPromptExpansion", "SessionStart", "SessionEnd",
    "Setup", "PreCompact", "PostCompact", "PreModelSwitch", "PostModelSwitch",
    "Notification", "SubagentStart", "SubagentStop", "Elicitation",
    "ElicitationResult", "ConfigChange", "InstructionsLoaded",
    "DirectoryAdded",
})
PLAIN_MATCHER = re.compile(r"^[A-Za-z0-9_|]+$")
WIDE_PLAIN_MATCHER = re.compile(r"^[A-Za-z0-9_|, -]+$")
SEPARATOR = re.compile(r"\|")
WIDE_SEPARATOR = re.compile(r"[|,]")

# A matcher that is absent, empty, or `*` applies to every tool.
CATCH_ALL = frozenset({"", "*"})


def _fast_path(event):
    """The (class, separator) pair the harness uses on `event`."""
    if event in WIDE_MATCHER_EVENTS:
        return WIDE_PLAIN_MATCHER, WIDE_SEPARATOR
    return PLAIN_MATCHER, SEPARATOR


def fast_path_names(matcher, event):
    """The fast path's names, or None when `matcher` is not on the fast path.

    `dls` returns undefined only when the class test fails, so a fast-path
    matcher naming nothing is an empty set here rather than a regex.
    """
    pattern, separator = _fast_path(event)
    if not pattern.match(matcher):
        return None
    return frozenset(
        part.strip() for part in separator.split(matcher) if part.strip())


def matcher_matches(tool, matcher, event):
    """Whether `matcher` fires on a call to `tool`, per the semantics above.

    Python's `re` is not JavaScript's, so a matcher exercising a dialect
    difference could be read differently here than by the harness. Every
    matcher this repo binds is a plain name, an alternation, or a prefix plus
    `.*`, all of which mean the same thing in both dialects.
    """
    if matcher in CATCH_ALL:
        return True
    names = fast_path_names(matcher, event)
    if names is not None:
        return tool in names
    try:
        return re.search(matcher, tool) is not None
    except re.error:
        return False

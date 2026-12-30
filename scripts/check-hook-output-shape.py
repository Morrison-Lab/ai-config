#!/usr/bin/env python3
"""Assert every hook warning reaches the agent, and that tests assert its shape.

A `Stop` hook's `reason` is read ONLY alongside `"decision": "block"`.
A warn-only `Stop` hook that emits `reason` by itself prints valid JSON that the
Claude Code harness silently discards (ai-config#1566, ai-config#1582). A detector
that fires silently is indistinguishable from one that never fires.

This checks two things:

  1. Hook source output shape:
     - For every hook in `hooks/hooks.json` (and `hooks/*.py`): if its source
       never emits `"decision"` (or `permissionDecision: deny`), it must not
       emit `"reason"` alone; every Stop hook must be able to emit
       `"decision": "block"` or `"additionalContext"`, and warn-only PreToolUse hooks must emit
       `"additionalContext"` (ai-config#3068, #4796). A `"systemMessage"` alone
       satisfies neither, because the user sees it and the agent never does.
       Importing `stop_notice` or `context_notice` from
       `scripts/lib/agent_notice.py` counts as emitting what that helper
       emits. "Warn-only" there means neither a
       blocking JSON decision nor an exit with status 2, which denies the tool
       call and has its stderr fed back to Claude.
  2. Test-side payload inspection:
     - For every test suite `hooks/test-*.py` of a warn-only hook: the test must
       inspect the emitted payload shape (e.g. asserting `systemMessage` or
       `additionalContext`) rather than merely testing `bool(out)` or non-empty output.

Hard-gating rather than advisory.

Run: python3 scripts/check-hook-output-shape.py
"""
from __future__ import annotations

import ast
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from hook_list import read_hook_list  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HOOKS_DIR = ROOT / "hooks"
HOOKS_JSON = HOOKS_DIR / "hooks.json"

SUCCESS_EXIT = 0
CHECK_FAIL_EXIT = 1
USAGE_EXIT = 2


def parse_string_constants(source_code: str) -> tuple[set[str], str | None]:
    """Extract all string literal constants from Python source code via AST.

    Returns (set of strings, error_message if syntax error else None).
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError as err:
        return set(), f"could not be parsed as Python ({err})"

    strings = set()
    for node in ast.walk(tree):
        # ast.Constant covers string literals on Python 3.8+.
        # ast.Str was deprecated in 3.8 and removed in 3.14; visiting it
        # emits DeprecationWarning on 3.12/3.13 (ai-config#2038).
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            strings.add(node.value)
    return strings, None


PERMISSION_DECISIONS = frozenset({"allow", "ask"})


# The keys each scripts/lib/agent_notice.py helper emits on a hook's behalf,
# so a hook that delegates its output is checked as if it wrote them itself.
NOTICE_HELPER_KEYS = {
    "stop_notice": {"decision", "block", "reason", "systemMessage"},
    "context_notice": {"hookSpecificOutput", "additionalContext", "systemMessage"},
}


def notice_helper_keys(source_code: str) -> set[str]:
    """The output keys implied by `from agent_notice import ...` in a hook."""
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return set()
    keys: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "agent_notice":
            for alias in node.names:
                keys |= NOTICE_HELPER_KEYS.get(alias.name, set())
    return keys


def _is_str(node, values) -> bool:
    return (isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value in values)


def decides_permission(source_code: str) -> bool:
    """True when the source assigns `permissionDecision` an `allow` or `ask`
    value and also sets a `permissionDecisionReason`.

    Both are read structurally -- a dict entry `"permissionDecision": "allow"`
    or a subscript assignment `x["permissionDecision"] = "allow"` -- so the
    word "allow" elsewhere in the file (a docstring, a message) does not count.
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return False
    decision = reason = False
    for node in ast.walk(tree):
        pairs = []
        if isinstance(node, ast.Dict):
            pairs = list(zip(node.keys, node.values))
        elif isinstance(node, ast.Assign):
            pairs = [(t.slice, node.value) for t in node.targets
                     if isinstance(t, ast.Subscript)]
        for key, value in pairs:
            if _is_str(key, {"permissionDecision"}) and _is_str(value, PERMISSION_DECISIONS):
                decision = True
            if _is_str(key, {"permissionDecisionReason"}):
                reason = True
    return decision and reason


def blocks_by_exit_2(source_code: str) -> bool:
    """True when the source can exit with status 2 outside an error handler.

    Exit code 2 is the documented blocking channel for a `PreToolUse` hook: it
    denies the tool call and feeds stderr back to Claude, so a hook using it
    already has a surfaced channel and needs no advisory one. Matches
    `sys.exit(2)` / `exit(2)` / `raise SystemExit(2)` and a bare `return 2`.

    Three narrowings, because what the exemption needs is the converse --- a
    hook that writes a non-zero status somewhere has not thereby shown that it
    blocks.

    Status 2 only, matching ai-config#3068's own derivation, which excluded
    `exit(2)` / `return 2` / `"deny"` / `permissionDecision` and nothing else.
    Every other non-zero status is a non-blocking error, so the near-universal
    "bail out on an unreadable payload" branch (`except json.JSONDecodeError:
    return 1`) would otherwise exempt a hook whose warning path still warns
    nobody.

    Outside `except` handlers, since a status raised there reports that the
    hook itself broke rather than that it denied a tool call.
    `hooks/flag-stale-adjacent-comment.py` is the registered instance: its
    `run_cli()` returns 2 when the diff it was pointed at cannot be read,
    while every hook path returns 0.

    Literals only. The near-universal `sys.exit(main())` idiom passes a
    computed status, so treating a non-literal argument as possibly blocking
    would exempt almost every hook in the repo and hollow out Rule 3.
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return False

    handled = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            handled.update(id(child) for child in ast.walk(node))

    def is_two(value) -> bool:
        return (
            isinstance(value, ast.Constant)
            and isinstance(value.value, int)
            and not isinstance(value.value, bool)
            and value.value == 2
        )

    def first_arg_is_two(args) -> bool:
        return bool(args) and is_two(args[0])

    for node in ast.walk(tree):
        if id(node) in handled:
            continue
        if isinstance(node, ast.Call):
            func = node.func
            name = getattr(func, "attr", None) or getattr(func, "id", None)
            if name in ("exit", "_exit") and first_arg_is_two(node.args):
                return True
        elif isinstance(node, ast.Raise):
            exc = node.exc
            if isinstance(exc, ast.Call) and getattr(exc.func, "id", None) == "SystemExit":
                if first_arg_is_two(exc.args):
                    return True
        elif isinstance(node, ast.Return):
            if is_two(node.value):
                return True
    return False


def load_registered_hooks(hooks_json_path: Path) -> dict[str, list[tuple[str, str]]]:
    """Map script_name -> [(event, matcher)]."""
    if not hooks_json_path.is_file():
        return {}
    try:
        data = read_hook_list(hooks_json_path)
    except (json.JSONDecodeError, OSError):
        return {}
    out: dict[str, list[tuple[str, str]]] = {}
    for event, groups in data.get("hooks", {}).items():
        for group in groups:
            matcher = group.get("matcher") or ""
            for entry in group.get("hooks", []):
                script = entry.get("script")
                if script:
                    out.setdefault(script, []).append((event, matcher))
    return out


def check_hook_sources(
    hooks_dir: Path,
    registered: dict[str, list[tuple[str, str]]]
) -> list[str]:
    """Check all hook sources in hooks_dir for correct output shape."""
    errors = []
    scripts = sorted(set(registered.keys()) | {p.name for p in hooks_dir.glob("*.py") if not p.name.startswith("test-")})

    for script in scripts:
        if not script.endswith(".py"):
            continue
        script_path = hooks_dir / script
        if not script_path.is_file():
            continue

        source = script_path.read_text(encoding="utf-8")
        constants, parse_err = parse_string_constants(source)
        if parse_err:
            errors.append(f"FAIL: {script} {parse_err}")
            continue
        constants |= notice_helper_keys(source)

        has_decision = "decision" in constants or "permissionDecision" in constants
        blocks_by_decision = has_decision and ("deny" in constants or "block" in constants)
        # A PreToolUse `permissionDecision` of `allow` or `ask` that carries a
        # `permissionDecisionReason` is a decision the harness acts on (it
        # skips or shows the permission prompt) and shows that reason to the
        # user, so it needs no additionalContext channel (ai-config#4374,
        # hooks/grant-personal-permissions.py). A bare `allow` with no reason
        # still does not exempt (#3068's "non-blocking 'allow'" case). The
        # test is structural; it cannot see whether OTHER branches of the
        # same hook warn silently, which stays a review question.
        decides = decides_permission(source)
        has_reason = "reason" in constants
        has_system_message = "systemMessage" in constants
        has_additional_context = "additionalContext" in constants
        blocks_by_exit = blocks_by_exit_2(source)

        events = [ev for ev, _ in registered.get(script, [])]

        # Rule 1: A hook that never emits decision must not emit reason
        if has_reason and not has_decision:
            errors.append(
                f"FAIL: {script} emits 'reason' without 'decision'. "
                "A warn-only hook's 'reason' is discarded by the harness unless "
                "paired with 'decision: block'. Emit 'systemMessage' instead."
            )

        # Rule 2: A Stop hook must reach the agent. Two channels do:
        # `decision: block` with a `reason`, and
        # `hookSpecificOutput.additionalContext` (no-unread-issue-claim.py
        # uses it, and its reminders reached the agent in the session that
        # found #4796). A `systemMessage` is shown to the user and never to
        # the model, so a Stop hook that only emits one cannot change what the
        # agent does next (ai-config#4796: require-stopping-point.py warned on
        # every closing reply of a lds session and the agent saw none of it).
        # Use scripts/lib/agent_notice.py's stop_notice, which blocks at most
        # once per turn and never while stop_hook_active is set.
        if "Stop" in events and not (has_decision or has_additional_context):
            channel = (
                "emits only 'systemMessage', which the user sees and the agent never does"
                if has_system_message else "emits nothing the harness surfaces"
            )
            errors.append(
                f"FAIL: {script} is registered as a Stop hook without a 'decision' "
                f"block emit, and {channel}. Emit through "
                "scripts/lib/agent_notice.py's stop_notice (ai-config#4796)."
            )

        # Rule 3: A PreToolUse hook that does not block is warn-only, so it
        # must emit additionalContext or systemMessage. On exit 0 stderr goes
        # to the debug log only, and for PreToolUse plain stdout is not
        # surfaced either -- so a hook with neither channel warns nobody while
        # looking exactly like one whose condition never fired
        # (ai-config#3068). UserPromptSubmit is deliberately out of scope: its
        # plain stdout IS added to the context, so the same shape is fine there.
        #
        # "Does not block" covers both documented channels, matching the
        # derivation in ai-config#3068: a JSON decision naming `deny` or
        # `block`, and an exit with status 2, whose stderr IS fed back to
        # Claude (memories/hooks.md,
        # "Blocking hooks deny execution (exit code 2)"). A hook that blocks
        # that way already has a surfaced channel and needs no advisory one.
        # Any OTHER non-zero status is a non-blocking error rather than a
        # block, so it does not exempt -- see blocks_by_exit_2 for why a
        # laxer scan would exempt nearly every hook that has an
        # unreadable-payload branch.
        # A 'systemMessage' alone no longer satisfies this rule: the user sees
        # it and the agent never does (ai-config#4796).
        exempt = blocks_by_decision or blocks_by_exit or decides
        if "PreToolUse" in events and not exempt:
            if not has_additional_context:
                errors.append(
                    f"FAIL: {script} is registered as a PreToolUse hook that "
                    "neither blocks (no blocking 'decision' emit and no exit 2) "
                    "nor emits 'additionalContext'. A warn-only PreToolUse hook "
                    "must emit 'hookSpecificOutput.additionalContext' on stdout, "
                    "for example through scripts/lib/agent_notice.py's "
                    "context_notice; a 'systemMessage' alone reaches the user "
                    "only, and stderr on exit 0 reaches the debug log only."
                )

    return errors


def resolve_test_constants(test_path: Path, hooks_dir: Path) -> tuple[set[str], str | None]:
    """Extract string constants from a test file and any locally imported modules.

    Traverses local imports (e.g. from hooks/ or scripts/lib/) so tests that
    delegate payload shape verification to modular test support helpers have
    their helpers' assertions recognized (ai-config#4308).
    """
    try:
        source = test_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except SyntaxError as err:
        return set(), f"{test_path.name} could not be parsed as Python ({err})"

    constants = set()
    queue = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            constants.add(node.value)
        elif isinstance(node, ast.ImportFrom) and node.module:
            queue.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                queue.append(alias.name)

    root = hooks_dir.parent
    scripts_lib = root / "scripts" / "lib"
    visited_paths = {test_path.resolve()}

    while queue:
        mod_name = queue.pop()
        mod_rel_path = Path(*mod_name.split(".")).with_suffix(".py")
        candidates = [
            hooks_dir / f"{mod_name}.py",
            scripts_lib / f"{mod_name}.py",
            root / mod_rel_path,
        ]
        for candidate in candidates:
            if candidate.is_file():
                resolved = candidate.resolve()
                if resolved not in visited_paths:
                    visited_paths.add(resolved)
                    try:
                        mod_source = candidate.read_text(encoding="utf-8")
                        mod_tree = ast.parse(mod_source)
                        for node in ast.walk(mod_tree):
                            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                                constants.add(node.value)
                            elif isinstance(node, ast.ImportFrom) and node.module:
                                queue.append(node.module)
                            elif isinstance(node, ast.Import):
                                for alias in node.names:
                                    queue.append(alias.name)
                    except Exception:
                        pass
                break

    return constants, None


def check_hook_tests(
    hooks_dir: Path,
    registered: dict[str, list[tuple[str, str]]]
) -> list[str]:
    """Check all warn-only hook test suites for payload shape inspection."""
    errors = []

    for test_path in sorted(hooks_dir.glob("test-*.py")):
        subject_name = test_path.name[len("test-"):]
        subject_path = hooks_dir / subject_name
        if not subject_path.is_file() or not subject_name.endswith(".py"):
            continue

        subject_source = subject_path.read_text(encoding="utf-8")
        subject_constants, subj_err = parse_string_constants(subject_source)
        if subj_err:
            errors.append(f"FAIL: {subject_name} {subj_err}")
            continue
        helper_keys = notice_helper_keys(subject_source)
        subject_constants |= helper_keys

        has_decision = "decision" in subject_constants or "permissionDecision" in subject_constants
        has_system_message = "systemMessage" in subject_constants
        has_additional_context = "additionalContext" in subject_constants

        events = [ev for ev, _ in registered.get(subject_name, [])]

        is_warn_only_stop = "Stop" in events and not has_decision
        is_warn_only_pretool = "PreToolUse" in events and not has_decision and (has_system_message or has_additional_context)

        test_constants, test_err = resolve_test_constants(test_path, hooks_dir)
        if test_err:
            errors.append(f"FAIL: {test_err}")
            continue

        if "Stop" in events and "decision" in helper_keys:
            if "decision" not in test_constants and "reason" not in test_constants:
                errors.append(
                    f"FAIL: {test_path.name} tests Stop hook {subject_name}, which "
                    "blocks through agent_notice.stop_notice, but never inspects "
                    "'decision' or 'reason' in its payload. Assert the block, "
                    "since the 'reason' is the only part the agent reads."
                )
        elif (("Stop" in events or "PreToolUse" in events)
              and has_additional_context and not has_decision):
            # Decided by what the hook emits, not by whether it uses the
            # helper: a hook that writes additionalContext directly is held to
            # the same bar as one that goes through context_notice.
            if "additionalContext" not in test_constants:
                errors.append(
                    f"FAIL: {test_path.name} tests warn-only hook {subject_name}, "
                    "which warns through 'additionalContext', but never "
                    "inspects 'additionalContext', the part the agent reads."
                )
        elif is_warn_only_stop:
            if "systemMessage" not in test_constants:
                errors.append(
                    f"FAIL: {test_path.name} tests warn-only Stop hook {subject_name}, "
                    "but never inspects 'systemMessage' in its payload. "
                    "A test asserting bool(out) cannot tell a surfaced warning from discarded output."
                )
        elif is_warn_only_pretool:
            if "additionalContext" not in test_constants and "systemMessage" not in test_constants:
                errors.append(
                    f"FAIL: {test_path.name} tests warn-only PreToolUse hook {subject_name}, "
                    "but never inspects 'additionalContext' or 'systemMessage'. "
                    "A test asserting bool(out) cannot tell a surfaced warning from discarded output."
                )

    return errors


def main() -> int:
    registered = load_registered_hooks(HOOKS_JSON)
    if not registered:
        print(f"FAIL: no hooks parsed from {HOOKS_JSON}")
        return USAGE_EXIT

    source_errors = check_hook_sources(HOOKS_DIR, registered)
    test_errors = check_hook_tests(HOOKS_DIR, registered)

    all_errors = source_errors + test_errors

    if all_errors:
        for err in all_errors:
            print(err)
        print(f"\n{len(all_errors)} output-shape check error(s) found.")
        return CHECK_FAIL_EXIT

    print(
        f"OK: Checked {len(registered)} registered hook(s) and their test suites: "
        "every Stop hook can block or add context, warn-only PreToolUse hooks emit "
        "'additionalContext', no warn-only hook emits 'reason' alone, and "
        "tests inspect payload shape."
    )
    return SUCCESS_EXIT


if __name__ == "__main__":
    sys.exit(main())

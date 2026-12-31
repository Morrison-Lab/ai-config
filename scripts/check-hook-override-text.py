#!/usr/bin/env python3
"""Fail a hook whose message offers the agent an override that only the user can set.

A hook that watches no shell tool, only messages, file edits or agent launches,
cannot be lifted by a prefix on the call: such a call carries no environment.
Its `ALLOW_<NAME>=1` works only in the environment the session starts with,
which the user sets. Telling the agent to set it names a way around the check
that the agent cannot take, and says nothing about how to fix the call.
On 2026-12-31, 23 such hooks did that (ai-config#5904).

Checked: every hook in hooks/hooks.json and hooks/run-all.json that no shell
tool call starts and that does not run at the end of a turn. (A Stop hook can
read an override off a command the agent ran earlier in the turn.)
Its message text is its files in hooks/messages/ plus its string literals of
MIN_WORDS words or more, docstrings excluded. A sentence of that text that holds
`ALLOW_<NAME>=1`, or a placeholder such as `{override}`, is a finding, unless it says
that the user or person sets or lifts it.

Not seen: an offer with no `=1`, a constant bound any other way
than `NAME = "..."` (unless its own name holds "override"), an override not named
`ALLOW_...`, and a hook that does watch a shell tool but reads its override only
from the environment. Reviewers cover those.
The rule: shared/workflow/hook-deny-default.md, "Name the fix, not the override".

Usage: check-hook-override-text.py [--root DIR]
Exit 0 clean, 1 on a finding, 2 when a file cannot be read or parsed, or no hook is found.
"""
import argparse
import ast
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from hook_list import read_hook_list  # noqa: E402

SHELL_TOOLS = ("Bash", "PowerShell", "Monitor")
TOOL_EVENTS = ("PreToolUse", "PostToolUse", "PostToolUseFailure", "PermissionRequest")
STOP_EVENTS = ("Stop", "SubagentStop")
MIN_WORDS = 3
USER_SETS = re.compile(r"\b(?:user|person)\s+(?:(?:can|may|must|to)\s+(?:set|lift)|sets|lifts)\b")
OFFER = re.compile(r"\bALLOW_[A-Z0-9_]+=1\b|\{\w*override\w*\}", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def shellless_hooks(listed: dict) -> list:
    """The scripts in LISTED that no shell call or end of a turn starts."""
    all_scripts, usable = set(), set()
    for event, groups in listed["hooks"].items():
        for group in groups:
            scripts = {hook.get("script") or "" for hook in group.get("hooks", [])}
            all_scripts |= scripts
            if event in STOP_EVENTS or (event in TOOL_EVENTS
                                        and watches_shell(group.get("matcher", ""))):
                usable |= scripts
    return sorted(name for name in all_scripts - usable if name.endswith(".py"))


def watches_shell(matcher: str) -> bool:
    """Whether MATCHER, from a tool event, matches a shell tool. An empty one matches every tool."""
    return matcher in ("", "*") or any(re.search(matcher, tool) for tool in SHELL_TOOLS)


def constants(tree: ast.Module) -> dict:
    """The module-level names bound to a string."""
    return {target.id: node.value.value for node in tree.body
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
            for target in node.targets if isinstance(target, ast.Name)}


def text_of(node: ast.AST, names: dict) -> str:
    """The text of a string literal, f-string, named constant or sum of these.

    A name with no known text stays as {name}, and any other expression as {}.
    """
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else "{}"
    if isinstance(node, ast.Name):
        return names.get(node.id, "{%s}" % node.id)
    if isinstance(node, ast.FormattedValue):
        return text_of(node.value, names)
    if isinstance(node, ast.JoinedStr):
        return "".join(text_of(part, names) for part in node.values)
    if is_sum(node):
        return text_of(node.left, names) + text_of(node.right, names)
    return "{}"


def is_sum(node: ast.AST) -> bool:
    """Whether NODE joins two values with +."""
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add)


def docstrings(tree: ast.Module) -> set:
    """The ids of the docstring nodes."""
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr)}


def message_texts(tree: ast.Module, names: dict) -> list:
    """The module's string literals of MIN_WORDS words or more, docstrings excluded."""
    skip = docstrings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            skip.update(id(part) for part in node.values)
        elif is_sum(node):
            skip.update((id(node.left), id(node.right)))
    texts = [text_of(node, names) for node in ast.walk(tree)
             if (isinstance(node, (ast.Constant, ast.JoinedStr)) or is_sum(node))
             and id(node) not in skip]
    return [text for text in texts if len(text.split()) >= MIN_WORDS]


def offers(text: str) -> list:
    """The sentences of TEXT that name an override and do not leave it to the user."""
    return [sentence for sentence in SENTENCE_END.split(" ".join(text.split()))
            if OFFER.search(sentence) and not USER_SETS.search(sentence)]


def message_files(hook: Path, source: str) -> list:
    """The files in hooks/messages/ that HOOK reads: named in its SOURCE, or after the hook.

    A file named after a longer hook name belongs to that hook.
    """
    return [path for path in sorted((hook.parent / "messages").glob("*.md"))
            if path.name in source or path.stem == hook.stem
            or (path.stem.startswith(hook.stem + "-")
                and not (hook.parent / (path.stem + ".py")).is_file())]


def check(hook: Path) -> list:
    """The sentences of HOOK's message that offer the agent an override."""
    source = hook.read_text(encoding="utf-8")
    tree = ast.parse(source)
    texts = message_texts(tree, constants(tree))
    texts += [path.read_text(encoding="utf-8") for path in message_files(hook, source)]
    return [sentence for text in texts for sentence in offers(text)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    hooks = parser.parse_args().root / "hooks"
    found = 0
    try:
        scripts = shellless_hooks(read_hook_list(hooks / "hooks.json"))
        if not scripts:
            raise ValueError("no hook to check, so the hook lists are empty or misread")
        for script in scripts:
            for sentence in check(hooks / script):
                found += 1
                print(f"hooks/{script}: offers the agent an override that only the user can set: {sentence[:160]}")
    except (OSError, ValueError, SyntaxError) as error:
        print(f"check-hook-override-text: {error}", file=sys.stderr)
        return 2
    print(f"Checked {len(scripts)} hook(s) that no shell call can lift: {found} finding(s).")
    if found:
        print("Say how to fix the call instead, and keep the override in the hook's docstring "
              "(shared/workflow/hook-deny-default.md).")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

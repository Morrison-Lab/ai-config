#!/usr/bin/env python3
"""Tests for hooks/inject-core-rules.py (ai-config#4206).

Copies the hook into a fake plugin root (`<root>/hooks/`, where it lives) and
runs it as a subprocess, so each case exercises the real stdin/stdout
contract:

  1. A consumer project: SessionStart additionalContext that names both files
     by absolute path, orders AGENTS.md read in full, lists its section
     headings, and does not inline section bodies.
  2. The project is an ai-config checkout whose AGENTS.md differs from the
     plugin's cached copy (a branch editing it): the checkout's copy is named
     and indexed, not the cache's.
  3. A subdirectory of an ai-config checkout: the same.
  4. Negative control: a project with its own AGENTS.md and a
     marketplace.json under another name -- the plugin's copy.
  5. No AGENTS.md in the plugin root: exit 0, stdout empty, stderr names it.
  6. A stray copy outside any plugin or checkout (the old ~/.claude/hooks
     install, beside a leftover AGENTS.md): exit 0, stdout empty, stderr
     says so.
  7. Garbage stdin, project from CLAUDE_PROJECT_DIR; no env and no payload
     cwd, project from the process cwd (the Cursor adapter's case).
  8. A CLAUDE_PLUGIN_ROOT pointing at a directory with no AGENTS.md is
     ignored, as when another plugin runs the hook.
  9. Under Cursor (CURSOR_PROJECT_DIR set) in an ai-config workspace: silent,
     since Cursor reads that AGENTS.md itself; elsewhere it still injects.
 10. This repository's real AGENTS.md under a long plugin-cache path stays
     within Claude Code's 10,000-character cap, so all of it reaches the
     model rather than a 2,000-character preview, and its index lists a
     composed section's rule names as bullet leads.
 11. On a made-up AGENTS.md, the index lists each top-level bold bullet lead
     under its heading, and leaves out a bullet before the first heading,
     Do/Don't bullets (straight or curly apostrophe), and nested bullets.
 12. A resumed session gets only the short note to continue its work
     (ai-config#2379), and a compacted one still gets the full text.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 else
            os.path.join(os.path.dirname(__file__), "inject-core-rules.py"))
REAL_AGENTS = Path(__file__).resolve().parent.parent / "AGENTS.md"
RULES = "# AGENTS.md\n\n## Rule one: verify\n\nBody text that is never inlined.\n"


def make_root(base, with_agents=True, plugin=True, agents=RULES):
    (base / "hooks").mkdir(parents=True)
    shutil.copy(HOOK, base / "hooks" / "inject-core-rules.py")
    (base / "hooks" / "messages").mkdir()
    shutil.copy(HOOK.resolve().parent / "messages" / "inject-core-rules-resume.md",
                base / "hooks" / "messages")
    if plugin:
        (base / ".claude-plugin").mkdir()
        (base / ".claude-plugin" / "plugin.json").write_text("{}", encoding="utf-8")
    if with_agents:
        (base / "AGENTS.md").write_text(agents, encoding="utf-8")
    (base / "CLAUDE.md").write_text("# CLAUDE.md\n", encoding="utf-8")
    return base


def make_ai_config(base, agents=RULES, name="Morrison-Lab"):
    (base / ".claude-plugin").mkdir(parents=True)
    (base / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"name": name}), encoding="utf-8")
    (base / "AGENTS.md").write_text(agents, encoding="utf-8")
    return base


def run(root, project, stdin=None, cwd=None, env_extra=None):
    env = {k: v for k, v in os.environ.items()
           if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "CURSOR_PROJECT_DIR")}
    if project is not None:
        env["CLAUDE_PROJECT_DIR"] = str(project)
    env.update(env_extra or {})
    if stdin is None:
        stdin = json.dumps({"hook_event_name": "SessionStart", "source": "startup"})
    return subprocess.run([sys.executable, str(root / "hooks" / "inject-core-rules.py")],
                          input=stdin, env=env, cwd=cwd, capture_output=True,
                          text=True, timeout=30)


def context(proc):
    assert proc.returncode == 0, proc.stderr
    hso = json.loads(proc.stdout)["hookSpecificOutput"]
    assert hso["hookEventName"] == "SessionStart", hso
    return hso["additionalContext"]


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    root = make_root(tmp / "plugin")
    consumer = tmp / "consumer"
    consumer.mkdir()

    # 1. Consumer project.
    ctx = context(run(root, consumer))
    assert str(root.resolve() / "AGENTS.md") in ctx, ctx
    assert str(root.resolve() / "CLAUDE.md") in ctx, ctx
    assert "read AGENTS.md in full" in ctx, ctx
    assert "do not load it whole" in ctx, ctx
    assert "- Rule one: verify" in ctx, ctx
    assert "Body text" not in ctx, ctx

    # 2. An ai-config checkout whose AGENTS.md differs from the plugin copy.
    selfrepo = make_ai_config(tmp / "ai-config", agents=RULES + "\n## New rule\n")
    ctx = context(run(root, selfrepo))
    assert "- New rule" in ctx and str(selfrepo.resolve() / "AGENTS.md") in ctx, ctx
    assert str(root.resolve()) not in ctx, ctx

    # 3. A subdirectory of it.
    sub = selfrepo / "skills" / "x"
    sub.mkdir(parents=True)
    assert "- New rule" in context(run(root, sub))

    # 4. Negative control: other repo, other marketplace name.
    other = make_ai_config(tmp / "other", name="someone-else")
    assert str(root.resolve()) in context(run(root, other))

    # 5. Broken install.
    empty = make_root(tmp / "empty-plugin", with_agents=False)
    proc = run(empty, consumer)
    assert proc.returncode == 0 and proc.stdout == "", proc.stdout
    assert "no AGENTS.md" in proc.stderr, proc.stderr

    # 6. Stray copy beside a leftover AGENTS.md.
    stray = make_root(tmp / "dot-claude", plugin=False)
    proc = run(stray, consumer)
    assert proc.returncode == 0 and proc.stdout == "", proc.stdout
    assert "stray" in proc.stderr, proc.stderr

    # 7. Garbage stdin; then project from the payload, then the process cwd.
    assert "- New rule" in context(run(root, selfrepo, stdin="not json"))
    ctx = context(run(root, consumer, stdin="not json"))
    assert "- Rule one" in ctx and "New rule" not in ctx, ctx
    assert "- New rule" in context(run(root, None, stdin="{}", cwd=selfrepo))
    assert "- New rule" in context(
        run(root, None, stdin=json.dumps({"cwd": str(selfrepo)}), cwd=consumer))

    # 8. CLAUDE_PLUGIN_ROOT elsewhere is ignored.
    assert "- Rule one" in context(
        run(root, consumer, env_extra={"CLAUDE_PLUGIN_ROOT": str(empty)}))

    # 9. Cursor in an ai-config workspace reads AGENTS.md itself: silent.
    proc = run(root, selfrepo, env_extra={"CURSOR_PROJECT_DIR": str(selfrepo)})
    assert proc.returncode == 0 and proc.stdout == "", proc.stdout
    assert "- Rule one" in context(
        run(root, consumer, env_extra={"CURSOR_PROJECT_DIR": str(consumer)}))

    # 10. The real AGENTS.md under a long cache path fits the cap.
    deep = make_root(tmp / ".claude" / "plugins" / "synced"
                     / "b5b13525-7253-4506-8dbd-37004bb96493_488ecef7-2d6b-47fc-b492-24a0c8e4c81a"
                     / "ai-config" / "cache" / "0123456789abcdef0123456789abcdef01234567",
                     agents=REAL_AGENTS.read_text(encoding="utf-8"))
    ctx = context(run(deep, consumer))
    assert len(ctx) < 10_000, len(ctx)
    assert "section index omitted" not in ctx, "index no longer fits the cap"
    # Composed sections keep each rule's name in the index as a bullet lead.
    assert "  - Put PRs in ready mode when they are ready for review\n" in ctx, ctx
    assert "  - Do\n" not in ctx and "  - Don't\n" not in ctx, ctx
    # The writer rules hooks catch most often ride in the header (ai-config#6555).
    for rule in ("never \"PR 226\"", "[title](#cmsg_...)", "python3 - <<EOF",
                 "Start each sentence on a new line", "Follow psw: lead with the subject",
                 "call `read_thread` on it and `list_prs`",
                 "`Intake: accurate -- <evidence>", "`Model-fit: <model> -- <why>", "`Why-not-new-thread: <reason>`"):
        assert rule in ctx, (rule, ctx)
    # The displayed Model-fit template gives the thread-start hook every field.
    spec = importlib.util.spec_from_file_location("model_choice", HOOK.resolve().parent / "require-model-choice.py")
    model_choice = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model_choice)
    template = re.search(r"`(Model-fit:[^`]*)`", ctx).group(1)
    fields = model_choice.parse_model_fit(template)
    assert all(fields.get(key) for key in ("model", "why", "alternative", "default-fit", "fable")), (template, fields)

    # 11. Index leads: a bullet before the first heading and Do/Don't
    #     bullets stay out; a lead that only starts with "Don't" stays in.
    curly = "Don" + chr(0x2019) + "t:"
    leads = make_root(tmp / "leads", agents=(
        "# AGENTS.md\n\n- **Preamble bullet** text\n\n"
        "## Composed\n\n- **Rule A:** text\n- **Do:** x\n- **Don't:** y\n"
        f"- **{curly}** z\n- **Don't call X** w\n  - **Nested** v\n"))
    ctx = context(run(leads, consumer))
    assert "- Composed\n  - Rule A\n  - Don't call X\n" in ctx, ctx
    for absent in ("Preamble", "Nested", "  - Do\n", "  - Don't\n", curly):
        assert absent not in ctx, (absent, ctx)

    # 12. A resumed session, against a compacted one.
    ctx = context(run(root, consumer, stdin=json.dumps({"source": "resume"})))
    assert "Work that was in flight is still wanted" in ctx, ctx
    assert "paused or stopped it" in ctx and "Rule one" not in ctx, ctx
    assert "Rule one" in context(run(root, consumer, stdin=json.dumps({"source": "compact"})))

    # 13. A copy missing the resume note still tells the session its rules.
    bare = make_root(tmp / "bare")
    (bare / "hooks" / "messages" / "inject-core-rules-resume.md").unlink()
    proc = run(bare, consumer, stdin=json.dumps({"source": "resume"}))
    assert "Rule one" in context(proc) and "cannot read" in proc.stderr, proc

print("ok: inject-core-rules.py, 13 cases")

#!/usr/bin/env python3
"""Tests for scripts/wire-user-config.py (ai-config#4206).

Each case points HOME (and CODEX_HOME, GEMINI_HOME, XDG_CONFIG_HOME) at a
fresh temp directory and clears CLAUDE_CODE_REMOTE, so nothing touches the
real user config and a remote test runner behaves like a local machine.
"""
import importlib.util
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("wire", HERE / "wire-user-config.py")
wire = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wire)
AGENTS = (wire.ROOT / "AGENTS.md").resolve()


def line(out, label):
    return next(row for row in out.splitlines() if row.startswith(label))


class WireUserConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"}
        env.update({"HOME": str(self.home), "CODEX_HOME": str(self.home / ".codex"),
                    "GEMINI_HOME": str(self.home / ".gemini"),
                    "XDG_CONFIG_HOME": str(self.home / ".config")})
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        which = mock.patch.object(wire.shutil, "which", return_value=None)
        which.start()
        self.addCleanup(which.stop)

    def run_main(self, *argv):
        out = StringIO()
        with redirect_stdout(out):
            code = wire.main(list(argv))
        return code, out.getvalue()

    def write_settings(self, data):
        path = self.home / ".claude/settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def settings(self):
        return json.loads((self.home / ".claude/settings.json").read_text(encoding="utf-8"))

    def test_auto_update_is_turned_on_for_a_registered_marketplace(self):
        source = {"source": "github", "repo": "Morrison-Lab/ai-config"}
        self.write_settings({"enabledPlugins": {"ai-config@Morrison-Lab": True},
                             "extraKnownMarketplaces": {"Morrison-Lab": {"source": source}}})
        code, out = self.run_main("--check")
        self.assertIn("todo", line(out, "Auto-update"), out)
        self.run_main()
        entry = self.settings()["extraKnownMarketplaces"]["Morrison-Lab"]
        self.assertEqual(entry, {"source": source, "autoUpdate": True})

    def test_auto_update_adds_entry_for_marketplace_known_on_disk(self):
        self.write_settings({"enabledPlugins": {"ai-config@Morrison-Lab": True}})
        known = self.home / ".claude/plugins/known_marketplaces.json"
        known.parent.mkdir(parents=True)
        known.write_text(json.dumps({"Morrison-Lab": {}}), encoding="utf-8")
        self.run_main()
        self.assertIs(self.settings()["extraKnownMarketplaces"]["Morrison-Lab"]["autoUpdate"],
                      True)

    def test_explicit_auto_update_false_is_kept(self):
        source = {"source": "github", "repo": "Morrison-Lab/ai-config"}
        self.write_settings({"enabledPlugins": {"ai-config@Morrison-Lab": True},
                             "extraKnownMarketplaces": {
                                 "Morrison-Lab": {"source": source, "autoUpdate": False}}})
        _, out = self.run_main()
        self.assertTrue(line(out, "Auto-update").split()[1] == "ok", out)
        self.assertIs(self.settings()["extraKnownMarketplaces"]["Morrison-Lab"]["autoUpdate"],
                      False)

    def test_fresh_machine_wires_everything_and_is_idempotent(self):
        code, out = self.run_main("--check")
        self.assertEqual(code, 1, out)
        self.assertFalse((self.home / ".claude").exists(), "--check wrote a file")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        s = self.settings()
        self.assertTrue(s["enabledPlugins"]["ai-config@Morrison-Lab"])
        self.assertEqual(s["extraKnownMarketplaces"]["Morrison-Lab"]["source"]["repo"],
                         "Morrison-Lab/ai-config")
        codex = self.home / ".codex/AGENTS.md"
        self.assertEqual(Path(os.path.realpath(codex)), AGENTS)
        gemini = (self.home / ".gemini/GEMINI.md").read_text(encoding="utf-8")
        self.assertIn(f"@./{wire.GEMINI_LINK}", gemini)
        self.assertEqual(Path(os.path.realpath(self.home / ".gemini" / wire.GEMINI_LINK)),
                         AGENTS)
        code, out = self.run_main("--check")
        self.assertEqual(code, 0, out)
        before = gemini
        self.run_main()
        self.assertEqual((self.home / ".gemini/GEMINI.md").read_text(encoding="utf-8"),
                         before)

    def test_existing_settings_are_preserved_including_non_ascii(self):
        self.write_settings({"model": "opus", "note": "café",
                             "enabledPlugins": {"x@y": True}})
        self.run_main()
        s = self.settings()
        self.assertEqual(s["model"], "opus")
        self.assertTrue(s["enabledPlugins"]["x@y"])
        self.assertTrue(s["enabledPlugins"]["ai-config@Morrison-Lab"])
        raw = (self.home / ".claude/settings.json").read_text(encoding="utf-8")
        self.assertIn("café", raw)

    def test_explicit_disable_is_respected(self):
        self.write_settings({"enabledPlugins": {"ai-config@Morrison-Lab": False}})
        _, out = self.run_main()
        self.assertIn("disables the plugin", line(out, "Claude Code"))
        self.assertFalse(self.settings()["enabledPlugins"]["ai-config@Morrison-Lab"])

    def test_mixed_explicit_entries_are_left_alone(self):
        original = {"enabledPlugins": {"ai-config@Morrison-Lab": False,
                                       "ai-config@ai-config": True}}
        self.write_settings(original)
        _, out = self.run_main()
        self.assertTrue(line(out, "Claude Code").split()[2] == "ok", out)
        self.assertEqual(self.settings()["enabledPlugins"], original["enabledPlugins"])
        self.assertNotIn("extraKnownMarketplaces", self.settings())

    def test_other_marketplace_copy_counts_as_enabled(self):
        self.write_settings({"enabledPlugins": {"ai-config@ai-config": True}})
        _, out = self.run_main()
        self.assertNotIn("ai-config@Morrison-Lab", self.settings()["enabledPlugins"])
        self.assertEqual(line(out, "Claude Code").split()[2], "ok", out)

    def test_remote_container_is_left_to_the_account_sync(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"}):
            _, out = self.run_main()
            self.assertIn("skip  remote container", line(out, "Claude Code"))
            self.assertFalse((self.home / ".claude/settings.json").exists())
            (self.home / ".claude/plugins/synced/org_x/ai-config").mkdir(parents=True)
            _, out = self.run_main()
        self.assertIn("ok    plugin already loads", line(out, "Claude Code"))

    def test_project_scoped_install_does_not_count(self):
        plugins = self.home / ".claude/plugins"
        plugins.mkdir(parents=True)
        (plugins / "installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": {
            "ai-config@Morrison-Lab": [{"scope": "project", "projectPath": "/x"}]}}),
            encoding="utf-8")
        self.run_main()
        self.assertTrue(self.settings()["enabledPlugins"]["ai-config@Morrison-Lab"])

    def test_malformed_settings_values_do_not_abort(self):
        self.write_settings({"enabledPlugins": ["x"], "hooks": ["y"]})
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("is not a JSON object", line(out, "Claude Code"))
        self.assertIn("Gemini CLI", out)

    def test_unterminated_gemini_block_is_reported_not_doubled(self):
        gemini = self.home / ".gemini/GEMINI.md"
        gemini.parent.mkdir(parents=True)
        broken = f"# mine\n{wire.GEMINI_BEGIN}\n"
        gemini.write_text(broken, encoding="utf-8")
        _, out = self.run_main()
        self.assertIn("skip  ValueError", line(out, "Gemini CLI"))
        self.assertEqual(gemini.read_text(encoding="utf-8"), broken)

    def test_synced_plugin_on_disk_is_not_doubled(self):
        (self.home / ".claude/plugins/synced/org_x/ai-config").mkdir(parents=True)
        _, out = self.run_main()
        self.assertIn("account plugin sync", line(out, "Claude Code"))
        self.assertNotIn("enabledPlugins", self.settings())

    def test_run_cancel_is_allowed_and_idempotent(self):
        self.run_main()
        s = self.settings()
        self.assertEqual(s["permissions"]["allow"], [wire.CANCEL_PERMISSION])
        self.assertEqual(s["autoMode"]["allow"],
                         ["$defaults", wire.CANCEL_AUTO_MODE_RULE,
                          wire.BRANCH_PUSH_AUTO_MODE_RULE,
                          *wire.APPROVAL_SCOPE_AUTO_MODE_RULES,
                          wire.TEXLIVE_AUTO_MODE_RULE])
        _, out = self.run_main("--check")
        self.assertIn("ok    ", line(out, "Run cancel"))
        self.assertIn("ok    ", line(out, "Branch push"))
        self.assertIn("ok    ", line(out, "Approvals"))
        self.assertIn("ok    ", line(out, "TeX Live"))
        self.run_main()
        self.assertEqual(self.settings(), s)

    def test_run_cancel_keeps_existing_rules(self):
        self.write_settings({"permissions": {"allow": ["Bash(ls)"]},
                             "autoMode": {"allow": ["mine"],
                                          "environment": ["env"]}})
        self.run_main()
        s = self.settings()
        self.assertEqual(s["permissions"]["allow"], ["Bash(ls)", wire.CANCEL_PERMISSION])
        # An array without "$defaults" is the user's choice; it gains no "$defaults".
        self.assertEqual(s["autoMode"]["allow"], ["mine", wire.CANCEL_AUTO_MODE_RULE,
                                                  wire.BRANCH_PUSH_AUTO_MODE_RULE,
                                                  *wire.APPROVAL_SCOPE_AUTO_MODE_RULES,
                                                  wire.TEXLIVE_AUTO_MODE_RULE])
        self.assertEqual(s["autoMode"]["environment"], ["env"])

    def test_texlive_rule_is_limited_to_ctan_mirrors_and_tlmgr(self):
        rule = wire.TEXLIVE_AUTO_MODE_RULE
        self.assertIn("official CTAN mirror", rule)
        self.assertIn("update-tlmgr-latest.sh", rule)
        excluded = rule.split("does not cover", 1)[1]
        for word in ("piping a download into a shell", "`sudo`",
                     "not a CTAN mirror"):
            self.assertIn(word, excluded)

    def test_branch_push_check_reports_todo_and_writes_nothing(self):
        self.write_settings({"autoMode": {"allow": ["$defaults"]}})
        _, out = self.run_main("--check")
        self.assertIn("todo  ", line(out, "Branch push"))
        self.assertEqual(self.settings()["autoMode"]["allow"], ["$defaults"])

    def test_branch_push_rule_excludes_force_default_branch_and_large_prs(self):
        rule = wire.BRANCH_PUSH_AUTO_MODE_RULE
        self.assertIn("`claude/`", rule)
        self.assertIn("every destination ref starts with `claude/`", rule)
        for excluded in ("`-f`", "--force", "--force-with-lease", "--force-if-includes",
                         "names no destination ref", "`main`", "`gh-pages`",
                         "`--all`", "`--mirror`", "`--prune`", "`--delete`",
                         "empty-source refspec", "deleting branches",
                         "pushing tags", "ALLOW_LARGE_PR=1"):
            self.assertIn(excluded, rule.split("does not cover", 1)[1])

    def test_branch_push_is_left_to_project_instructions_in_a_remote_container(self):
        os.environ["CLAUDE_CODE_REMOTE"] = "true"
        try:
            _, out = self.run_main()
        finally:
            del os.environ["CLAUDE_CODE_REMOTE"]
        self.assertIn("ok    remote container", line(out, "Branch push"))
        self.assertFalse((self.home / ".claude/settings.json").exists())

    def test_branch_push_non_object_automode_is_reported(self):
        self.write_settings({"autoMode": ["x"]})
        _, out = self.run_main()
        self.assertIn("`autoMode` is not a JSON object", line(out, "Branch push"))
        self.assertEqual(self.settings()["autoMode"], ["x"])

    def test_branch_push_malformed_allow_is_reported(self):
        self.write_settings({"autoMode": {"allow": "x"}})
        _, out = self.run_main()
        self.assertIn("is not a JSON array", line(out, "Branch push"))
        self.assertEqual(self.settings()["autoMode"], {"allow": "x"})

    def test_approvals_add_only_the_missing_rules(self):
        have = wire.VERDICT_POST_AUTO_MODE_RULE
        self.write_settings({"autoMode": {"allow": ["$defaults", have]}})
        _, out = self.run_main("--check")
        self.assertIn("todo  ", line(out, "Approvals"))
        self.run_main()
        allow = self.settings()["autoMode"]["allow"]
        self.assertEqual(allow[:2], ["$defaults", have])
        for rule in wire.APPROVAL_SCOPE_AUTO_MODE_RULES:
            self.assertEqual(allow.count(rule), 1)

    def test_reworded_rule_replaces_its_earlier_version(self):
        """ai-config#5853: an earlier wording of one of our rules is replaced
        in place, not kept beside the new text; other entries stay."""
        new = wire.VERDICT_POST_AUTO_MODE_RULE
        old = new[:wire.RULE_KEY_CHARS] + " an older ending."
        user = "Some rule the user wrote themselves."
        self.write_settings({"autoMode": {"allow": ["$defaults", old, user, old]}})
        _, out = self.run_main()
        self.assertIn("earlier version(s) replaced", line(out, "Approvals"))
        allow = self.settings()["autoMode"]["allow"]
        self.assertNotIn(old, allow)
        self.assertEqual(allow[:3], ["$defaults", new, user])
        self.assertEqual(allow.count(new), 1)
        _, out = self.run_main("--check")
        self.assertIn("ok    ", line(out, "Approvals"))

    def test_stale_copy_beside_the_current_rule_is_removed(self):
        """A machine that ran the old appending script holds the old and the
        new wording side by side; --check reports it and a write keeps one."""
        new = wire.VERDICT_POST_AUTO_MODE_RULE
        old = new[:wire.RULE_KEY_CHARS] + " an older ending."
        rest = [r for r in wire.APPROVAL_SCOPE_AUTO_MODE_RULES if r != new]
        self.write_settings({"autoMode": {"allow": ["$defaults", old, new, 5, None]
                                          + rest + [new]}})
        _, out = self.run_main("--check")
        self.assertIn("todo  ", line(out, "Approvals"))
        self.run_main()
        allow = self.settings()["autoMode"]["allow"]
        self.assertNotIn(old, allow)
        self.assertEqual(allow.count(new), 1)
        self.assertEqual(allow[:4], ["$defaults", new, 5, None])

    def test_reworded_cancel_rule_replaces_its_earlier_version(self):
        new = wire.CANCEL_AUTO_MODE_RULE
        old = new[:wire.RULE_KEY_CHARS] + " an older ending."
        self.write_settings({"autoMode": {"allow": ["$defaults", old]}})
        self.run_main()
        allow = self.settings()["autoMode"]["allow"]
        self.assertEqual(allow.count(new), 1)
        self.assertNotIn(old, allow)

    def test_rule_keys_are_unique(self):
        rules = [v for k, v in vars(wire).items()
                 if k.endswith("_AUTO_MODE_RULE") and isinstance(v, str)]
        rules += [r for r in wire.APPROVAL_SCOPE_AUTO_MODE_RULES if r not in rules]
        self.assertGreater(len(rules), 3)
        keys = [wire.rule_key(r) for r in rules]
        self.assertEqual(len(keys), len(set(keys)))

    def test_verdict_post_rule_names_the_merge_gate_use(self):
        rule = wire.VERDICT_POST_AUTO_MODE_RULE
        self.assertIn("merge gate", rule)
        self.assertIn("not self-approval", rule)

    def test_approvals_are_left_to_project_instructions_in_a_remote_container(self):
        os.environ["CLAUDE_CODE_REMOTE"] = "true"
        try:
            _, out = self.run_main()
        finally:
            del os.environ["CLAUDE_CODE_REMOTE"]
        self.assertIn("ok    remote container", line(out, "Approvals"))

    def test_verdict_post_rule_covers_new_comments_only(self):
        rule = wire.VERDICT_POST_AUTO_MODE_RULE
        self.assertIn("verbatim", rule)
        self.assertIn("names the reviewer and the model", rule)
        self.assertIn("agent-disclosure footer", rule)
        excluded = rule.split("does not cover", 1)[1]
        for word in ("editing", "deleting", "approving", "merging"):
            self.assertIn(word, excluded)

    def test_gate_comment_rule_names_the_headers_and_its_exclusions(self):
        rule = wire.GATE_COMMENT_AUTO_MODE_RULE
        self.assertIn("Morrison-Lab repository", rule)
        self.assertIn("`Annotation dispositions for head <sha>:`", rule)
        self.assertIn("Rebuttals for model `<model>` on head <sha>:", rule)
        self.assertIn("agent-disclosure marker", rule)
        excluded = rule.split("does not cover", 1)[1]
        for phrase in ("other owner's repository", "editing", "deleting",
                       "a review", "a merge", "approval", "consent", "waiver",
                       "speaks for anyone", "@-mentions", "slash command"):
            self.assertIn(phrase, excluded)

    def test_issue_filing_rule_names_owners_and_its_exclusions(self):
        rule = wire.ISSUE_FILING_AUTO_MODE_RULE
        self.assertIn(rule, wire.APPROVAL_SCOPE_AUTO_MODE_RULES)
        for owner in ("`Morrison-Lab`", "`UCD-SERG`", "`d-morrison`"):
            self.assertIn(owner, rule)
        excluded = rule.split("does not cover", 1)[1]
        for phrase in ("other owner's repository", "editing", "closing",
                       "transferring", "deleting", "@-mentioning", "approval",
                       "merge", "slash command"):
            self.assertIn(phrase, excluded)

    def test_change_set_rule_is_bounded_by_the_users_words(self):
        rule = wire.CHANGE_SET_AUTO_MODE_RULE
        self.assertIn("in their own words", rule)
        excluded = rule.split("does not cover", 1)[1]
        for phrase in ("outside that scope", "grades", "student records",
                       "who can access", "a merge", "force push",
                       "said not to do"):
            self.assertIn(phrase, excluded)

    def test_cited_user_rule_excludes_notes_paraphrases_and_quotes(self):
        rule = wire.CITED_USER_AUTO_MODE_RULE
        self.assertIn('`<cited author="user">`', rule)
        self.assertIn("copied into a relay", rule)
        excluded = rule.split("does not cover", 1)[1]
        for phrase in ("sender's own note", "paraphrase", "PR comment",
                       "tool result"):
            self.assertIn(phrase, excluded)

    def test_run_cancel_rule_covers_cancelling_only(self):
        rule = wire.CANCEL_AUTO_MODE_RULE
        self.assertIn("cancel", rule)
        self.assertIn("re-running, deleting runs or logs, and dispatching", rule)

    def test_run_cancel_malformed_allow_is_reported(self):
        self.write_settings({"autoMode": {"allow": "x"}})
        _, out = self.run_main()
        self.assertIn("is not a JSON array", line(out, "Run cancel"))
        self.assertEqual(self.settings()["autoMode"], {"allow": "x"})

    def test_non_plugin_hook_install_blocks_double_registration(self):
        self.write_settings({"hooks": {"UserPromptSubmit": [{"hooks": [
            {"type": "command",
             "command": "\"$HOME/.claude/hooks/inject-local-time.sh\""}]}]}})
        _, out = self.run_main()
        self.assertIn("fire every hook twice", line(out, "Claude Code"))
        self.assertNotIn("enabledPlugins", self.settings())

    def test_non_default_claude_home_hook_install_is_detected(self):
        self.write_settings({"hooks": {"Stop": [{"hooks": [
            {"type": "command", "command": "python3 /x/claude/hooks/no-placeholder-reply.py"}]}]}})
        _, out = self.run_main()
        self.assertIn("fire every hook twice", line(out, "Claude Code"))

    def test_backup_copy_of_a_hook_is_not_a_registration(self):
        for suffix in (".bak", "~"):
            self.assertFalse(wire.leftover_hook(
                {"command": f"python3 /x/claude/hooks/no-placeholder-reply.py{suffix}"}, {"no-placeholder-reply.py"}))

    def fake_codex(self, config="", fail=None):
        """Stand in for the codex CLI and its config.toml; return the calls it gets.

        CONFIG is spelled as codex-cli 0.180.0 wrote it on 2026-12-30.
        """
        calls = []

        def run(command, **options):
            calls.append(tuple(command[2:]))
            if fail == "timeout":
                raise wire.subprocess.TimeoutExpired(command, 600)
            bad = fail in command
            return wire.subprocess.CompletedProcess(command, int(bad), "", "boom" if bad else "")

        path = self.home / ".codex/config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(config, encoding="utf-8")
        for target, attr, value in (
                (wire.shutil, "which", lambda name: name if name == "codex" else None),
                (wire.subprocess, "run", run)):
            patcher = mock.patch.object(target, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return calls

    MARKET = ('[marketplaces.Morrison-Lab]\nsource_type = "git"\n'
              'source = "https://github.com/Morrison-Lab/ai-config.git"\n')
    ADD_MARKET = ("marketplace", "add", "Morrison-Lab/ai-config")
    ADD_PLUGIN = ("add", "ai-config@Morrison-Lab")
    UPGRADE = ("marketplace", "upgrade", "Morrison-Lab")

    @staticmethod
    def codex_plugin(enabled, market="Morrison-Lab"):
        return f'\n[plugins."ai-config@{market}"]\nenabled = {enabled}\n'

    def test_codex_plugin_needs_codex(self):
        _, out = self.run_main()
        self.assertIn("not installed", line(out, "Codex plugin"))

    def test_codex_plugin_is_installed_and_check_only_reports(self):
        calls = self.fake_codex('[plugins."other@Morrison-Lab"]\nenabled = true\n')
        _, out = self.run_main("--check")
        self.assertIn("todo", line(out, "Codex plugin"))
        self.assertEqual(calls, [])
        _, out = self.run_main()
        self.assertIn("write", line(out, "Codex plugin"))
        self.assertEqual(calls, [self.ADD_MARKET, self.ADD_PLUGIN])

    def test_configured_codex_marketplace_is_not_added_again(self):
        # Adding it again would drop a pinned ref or replace a local checkout.
        calls = self.fake_codex(self.MARKET + 'ref = "v-pinned"\n')
        self.run_main()
        self.assertEqual(calls, [self.ADD_PLUGIN])

    def test_enabled_codex_plugin_without_its_marketplace_is_installed(self):
        calls = self.fake_codex(self.codex_plugin("true"))
        _, out = self.run_main("--check")
        self.assertIn("todo", line(out, "Codex plugin"))
        self.run_main()
        self.assertEqual(calls, [self.ADD_MARKET, self.ADD_PLUGIN])

    def test_codex_config_of_the_wrong_shape_does_not_stop_the_later_steps(self):
        for config in ("plugins = 1\n", "marketplaces = []\n", "[plugins]\nai-config = true\n"):
            with self.subTest(config):
                calls = self.fake_codex(config)
                _, out = self.run_main()
                self.assertIn("skip", line(out, "Codex plugin"))
                self.assertTrue(line(out, "Gemini"))
                self.assertEqual(calls, [])

    def test_enabled_codex_plugin_is_updated(self):
        calls = self.fake_codex(self.MARKET + self.codex_plugin("true"))
        _, out = self.run_main("--check")
        self.assertIn("ok", line(out, "Codex plugin"))
        self.assertEqual(calls, [])
        _, out = self.run_main()
        self.assertIn("updated", line(out, "Codex plugin"))
        self.assertEqual(calls, [self.UPGRADE])

    def test_a_disabled_skill_is_not_a_disabled_plugin(self):
        # codex appends this block when the user turns off one skill.
        skill = '\n[[skills.config]]\npath = "/x/SKILL.md"\nenabled = false\n'
        calls = self.fake_codex(self.MARKET + self.codex_plugin("true") + skill)
        self.run_main()
        self.assertEqual(calls, [self.UPGRADE])

    def test_codex_plugin_needs_a_toml_parser(self):
        calls = self.fake_codex()
        with mock.patch.object(wire, "tomllib", None):
            _, out = self.run_main()
        self.assertIn("Python 3.11", line(out, "Codex plugin"))
        self.assertEqual(calls, [])

    def test_codex_timeout_does_not_stop_the_later_steps(self):
        self.fake_codex(fail="timeout")
        _, out = self.run_main()
        self.assertIn("skip", line(out, "Codex plugin"))
        self.assertTrue(line(out, "Gemini"))

    def test_other_codex_choices_are_left_alone(self):
        local = self.MARKET.replace('"git"', '"local"')
        for name, config, word in (
                ("disabled", self.MARKET + self.codex_plugin("false"), "disabled"),
                ("disabled, with a table under it", self.MARKET + self.codex_plugin("false")
                 + '[plugins."ai-config@Morrison-Lab".x]\na = 1\n', "disabled"),
                ("single quotes", "[ plugins.'ai-config@Morrison-Lab' ]\nenabled = false\n", "disabled"),
                ("inline table", '[plugins]\n"ai-config@Morrison-Lab" = { enabled = false }\n', "disabled"),
                ("not TOML", "[plugins\n", "skip"),
                ("own marketplace", self.MARKET + self.codex_plugin("true", "mine"), "ok"),
                ("local checkout", local + self.codex_plugin("true"), "ok")):
            with self.subTest(name):
                calls = self.fake_codex(config)
                _, out = self.run_main()
                self.assertIn(word, line(out, "Codex plugin"))
                self.assertEqual(calls, [])

    def test_codex_failures_are_reported(self):
        installed = self.MARKET + self.codex_plugin("true")
        for config, step in (("", "marketplace"), (self.MARKET, "add"), (installed, "upgrade")):
            with self.subTest(step=step):
                self.fake_codex(config, fail=step)
                _, out = self.run_main()
                self.assertIn("skip", line(out, "Codex plugin"))
                self.assertIn("boom", line(out, "Codex plugin"))

    def test_foreign_codex_file_is_left_alone(self):
        codex = self.home / ".codex/AGENTS.md"
        codex.parent.mkdir(parents=True)
        codex.write_text("my own rules\n", encoding="utf-8")
        _, out = self.run_main()
        self.assertIn("skip", line(out, "Codex"))
        self.assertEqual(codex.read_text(encoding="utf-8"), "my own rules\n")

    def test_dangling_codex_link_is_repointed(self):
        codex = self.home / ".codex/AGENTS.md"
        codex.parent.mkdir(parents=True)
        codex.symlink_to(self.home / "moved-away/AGENTS.md")
        _, out = self.run_main()
        self.assertIn("link", line(out, "Codex"))
        self.assertEqual(Path(os.path.realpath(codex)), AGENTS)

    def test_gemini_block_appends_after_user_content(self):
        gemini = self.home / ".gemini/GEMINI.md"
        gemini.parent.mkdir(parents=True)
        gemini.write_text("# mine\nkeep this\n", encoding="utf-8")
        self.run_main()
        text = gemini.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# mine\nkeep this\n"), text)
        self.assertEqual(text.count(wire.GEMINI_BEGIN), 1)

    def test_gemini_block_says_where_the_rules_are_when_the_import_fails(self):
        # An Antigravity cloud VM gets this file alone, unexpanded (#6569).
        self.run_main()
        text = (self.home / ".gemini/GEMINI.md").read_text(encoding="utf-8")
        self.assertIn("raw.githubusercontent.com/Morrison-Lab/ai-config/main/AGENTS.md",
                      text)
        # Gemini CLI reads an at-sign as an import, so only the real one has it.
        self.assertEqual(text.count("@"), 1, text)

    def test_gemini_block_without_the_fallback_is_replaced(self):
        gemini = self.home / ".gemini/GEMINI.md"
        gemini.parent.mkdir(parents=True)
        old = f"{wire.GEMINI_BEGIN}\n@./{wire.GEMINI_LINK}\n{wire.GEMINI_END}\n"
        gemini.write_text(f"# mine\n{old}after\n", encoding="utf-8")
        self.run_main()
        self.assertEqual(gemini.read_text(encoding="utf-8"),
                         f"# mine\n{wire.gemini_block()}after\n")

    def test_one_failing_step_does_not_stop_the_rest(self):
        failing = mock.Mock(side_effect=OSError("no symlinks"))
        steps = tuple((label, failing if label == "Codex" else step)
                      for label, step in wire.STEPS)
        with mock.patch.object(wire, "STEPS", steps):
            code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("OSError: no symlinks", line(out, "Codex"))
        self.assertTrue((self.home / ".gemini/GEMINI.md").exists())

    def test_opencode_only_when_installed(self):
        _, out = self.run_main()
        self.assertIn("not installed", line(out, "opencode"))
        self.assertFalse((self.home / ".config/opencode").exists())
        config_dir = self.home / ".config/opencode"
        config_dir.mkdir(parents=True)
        old = self.home / "old-checkout"
        (old / ".claude-plugin").mkdir(parents=True)
        (old / ".claude-plugin/marketplace.json").write_text(
            json.dumps({"name": "Morrison-Lab"}), encoding="utf-8")
        (old / "AGENTS.md").write_text("old\n", encoding="utf-8")
        gone = str(self.home / "unmounted-project/AGENTS.md")
        (config_dir / "opencode.json").write_text(
            json.dumps({"instructions": ["mine.md", str(old / "AGENTS.md"), gone]}),
            encoding="utf-8")
        self.run_main()
        config = json.loads((config_dir / "opencode.json").read_text(encoding="utf-8"))
        self.assertEqual(config["instructions"],
                         ["mine.md", gone, str(wire.ROOT / "AGENTS.md")])

    def test_opencode_jsonc_is_not_shadowed(self):
        config_dir = self.home / ".config/opencode"
        config_dir.mkdir(parents=True)
        (config_dir / "opencode.jsonc").write_text("{}\n", encoding="utf-8")
        _, out = self.run_main()
        self.assertIn("opencode.jsonc", line(out, "opencode"))
        self.assertFalse((config_dir / "opencode.json").exists())


if __name__ == "__main__":
    unittest.main()

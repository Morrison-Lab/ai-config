#!/usr/bin/env python3
"""Test suite for the Antigravity hook adapter (`plugins/ai-config/claude-hook-adapter.py`).

Tests the adapter in hermetic isolation by mocking `hooks/hooks.json` and subprocess calls.
Verifies event mapping (Bash, Agent, SendMessage, Task, generic/MCP tools), multi-subagent fanout,
regex & wildcard matchers, flat and grouped schema tolerance, Stop block-to-continue translation,
PreInvocation context injection, denial paths, and missing config fallback.
"""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))
from findbash import native_bash  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADAPTER_SCRIPT = os.path.join(ROOT, "plugins", "ai-config", "claude-hook-adapter.py")
PLUGIN_HOOKS_JSON = os.path.join(ROOT, "plugins", "ai-config", "hooks.json")

def load_adapter():
    if not os.path.isfile(ADAPTER_SCRIPT):
        raise FileNotFoundError(f"Adapter script not found at {ADAPTER_SCRIPT}")
    spec = importlib.util.spec_from_file_location("claude_hook_adapter", ADAPTER_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

MOCK_HOOKS_DEF = {
    "hooks": {
        "UserPromptSubmit": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-prompt1.py\"",
                        "timeout": 10
                    },
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-prompt2.py\"",
                        "timeout": 10
                    }
                ]
            }
        ],
        "PreToolUse": [
            {
                "matcher": "Bash",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-bash.py\"",
                        "timeout": "10"
                    }
                ]
            },
            {
                "matcher": "Agent",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-agent.py\"",
                        "timeout": 10
                    }
                ]
            },
            {
                "matcher": "SendMessage",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-send.py\"",
                        "timeout": 10
                    }
                ]
            },
            {
                "matcher": "Task",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-task.py\"",
                        "timeout": 10
                    }
                ]
            },
            {
                "matcher": "mcp__github__.*",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-mcp.py\"",
                        "timeout": 10
                    }
                ]
            },
            {
                "matcher": "Write",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-write.py\"",
                        "timeout": 10
                    }
                ]
            },
            {
                "matcher": "Edit",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-edit.py\"",
                        "timeout": 10
                    }
                ]
            },
            {
                "matcher": "*",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-wildcard.py\"",
                        "timeout": 10
                    }
                ]
            }
        ],
        "Stop": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-stop.py\"",
                        "timeout": 10
                    }
                ]
            }
        ]
    }
}

MOCK_FLAT_HOOKS_DEF = {
    "hooks": {
        "UserPromptSubmit": [
            {
                "type": "command",
                "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-flat-prompt.py\"",
                "timeout": 10
            }
        ],
        "Stop": [
            {
                "type": "command",
                "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/test-flat-stop.py\"",
                "timeout": 10
            }
        ]
    }
}

def copy_hook_list_module(repo):
    """Give the fake REPO the module that the adapter reads the hook list with."""
    lib = os.path.join(repo, "scripts", "lib")
    os.makedirs(lib)
    shutil.copy2(os.path.join(ROOT, "scripts", "lib", "hook_list.py"), lib)


class TestAgyHookAdapter(unittest.TestCase):
    def setUp(self):
        self.assertTrue(os.path.isfile(ADAPTER_SCRIPT), f"Adapter script missing at {ADAPTER_SCRIPT}")
        self.adapter = load_adapter()

    def test_plugins_hooks_json_valid_json(self):
        self.assertTrue(os.path.isfile(PLUGIN_HOOKS_JSON), f"Manifest missing at {PLUGIN_HOOKS_JSON}")
        with open(PLUGIN_HOOKS_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("enforce-merge-control", data)
        bundle = data["enforce-merge-control"]
        self.assertIn("PreToolUse", bundle)
        self.assertIn("Stop", bundle)
        self.assertIn("PreInvocation", bundle)

    def test_plugins_hooks_json_run_command_split_into_its_own_group(self):
        # De-risk regression guard: "run_command" must sit in its own
        # literal-matcher group, separate from the newer tool names.
        # Furthermore, each newer tool name must have its own discrete
        # single-tool matcher block to prevent silent fail-open if
        # Antigravity does not support regex alternation in matcher.
        with open(PLUGIN_HOOKS_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
        pre_tool_use = data["enforce-merge-control"]["PreToolUse"]
        matchers = [group.get("matcher") for group in pre_tool_use]
        self.assertIn("run_command", matchers, "run_command must have its own literal-matcher group")
        for tool in ["invoke_subagent", "send_message", "define_subagent", "call_mcp_tool", "write_to_file", "replace_file_content", "mcp__github__.*"]:
            self.assertIn(tool, matchers, f"{tool} must have its own discrete matcher group in hooks.json")
        run_command_group = next(g for g in pre_tool_use if g.get("matcher") == "run_command")
        run_command_commands = [h.get("command", "") for h in run_command_group.get("hooks", [])]
        self.assertTrue(
            any("enforce-mwc-review-gate.py" in c for c in run_command_commands),
            "run_command's group must still carry enforce-mwc-review-gate.py",
        )
        for matcher in matchers:
            self.assertNotIn(
                "|", matcher or "",
                f"matcher {matcher} must not use regex alternation (pipes)",
            )

    @patch('os.path.exists', return_value=False)
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_missing_hooks_json_fallback(self, mock_stderr, mock_stdout, mock_stdin, mock_exists):
        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}}}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_unknown_event_payload(self, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        payload = {"randomUnknownField": 1234}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_run_command_allow(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "git status", "Cwd": "/tmp"}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_name"], "Bash")
        self.assertEqual(call_input["tool_input"]["command"], "git status")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_run_command_deny(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "Unauthorized command"
            }
        }), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "rm -rf /"}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertEqual(out.get("reason"), "Unauthorized command")

    @patch('os.path.exists', return_value=True)
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_run_command_parallel_multiple_hooks_and_order(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_exists):
        multi_hooks_def = {
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "Bash",
                        "hooks": [
                            {"type": "command", "command": "python3 /fake/hook1.py", "timeout": 10},
                            {"type": "command", "command": "python3 /fake/hook2.py", "timeout": 10},
                            {"type": "command", "command": "python3 /fake/hook3.py", "timeout": 10}
                        ]
                    }
                ]
            }
        }

        def fake_run(cmd, *args, **kwargs):
            if "hook1.py" in cmd:
                return MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "Notice 1", "hookSpecificOutput": {}}), stderr="")
            elif "hook2.py" in cmd:
                return MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "Notice 2", "hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "Blocked by hook2"}}), stderr="")
            elif "hook3.py" in cmd:
                return MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "Notice 3", "hookSpecificOutput": {}}), stderr="")
            return MagicMock(returncode=0, stdout=json.dumps({}), stderr="")

        mock_run.side_effect = fake_run

        with patch('builtins.open', new_callable=mock_open, read_data=json.dumps(multi_hooks_def)):
            payload = {
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "git push origin main"}
                }
            }
            mock_stdin.write(json.dumps(payload))
            mock_stdin.seek(0)
            self.adapter.main()

            out = json.loads(mock_stdout.getvalue())
            self.assertEqual(out.get("decision"), "deny")
            self.assertIn("Blocked by hook2", out.get("reason"))
            self.assertIn("Notice 1", out.get("reason"))
            self.assertIn("Notice 2", out.get("reason"))
            self.assertEqual(mock_run.call_count, 3)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_send_message_allow_and_deny(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_deny = MagicMock(returncode=0, stdout=json.dumps({
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "Messaging not permitted"
            }
        }), stderr="")
        mock_run.return_value = mock_deny
        
        payload_send = {
            "toolCall": {
                "name": "send_message",
                "args": {"Recipient": "agent-123", "Message": "hello"}
            }
        }
        mock_stdin.write(json.dumps(payload_send))
        mock_stdin.seek(0)
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertEqual(out.get("reason"), "[send_message] Messaging not permitted")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_define_subagent_deny(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_deny = MagicMock(returncode=0, stdout=json.dumps({
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "Agent definition denied"
            }
        }), stderr="")
        mock_run.return_value = mock_deny
        
        payload_def = {
            "toolCall": {
                "name": "define_subagent",
                "args": {"name": "sub1", "description": "desc", "system_prompt": "prompt"}
            }
        }
        mock_stdin.write(json.dumps(payload_def))
        mock_stdin.seek(0)
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertEqual(out.get("reason"), "[define_subagent] Agent definition denied")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_call_mcp_tool_allow(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": "github",
                    "ToolName": "get_commit",
                    "Arguments": {"owner": "foo", "repo": "bar"}
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_name"], "mcp__github__get_commit")
        self.assertEqual(call_input["tool_input"], {"owner": "foo", "repo": "bar"})

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_call_mcp_tool_deny(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_deny = MagicMock(returncode=0, stdout=json.dumps({
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "Merge blocked by gate"
            }
        }), stderr="")
        mock_run.return_value = mock_deny

        payload = {
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": "github",
                    "ToolName": "merge_pull_request",
                    "Arguments": {"pull_number": 123}
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertEqual(out.get("reason"), "[call_mcp_tool (mcp__github__merge_pull_request)] Merge blocked by gate")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_call_mcp_tool_string_arguments(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": "github",
                    "ToolName": "get_commit",
                    "Arguments": json.dumps({"owner": "foo", "repo": "bar"})
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_name"], "mcp__github__get_commit")
        self.assertEqual(call_input["tool_input"], {"owner": "foo", "repo": "bar"})

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_call_mcp_tool_whitespace_stripping(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": "  github  ",
                    "ToolName": "  get_commit  ",
                    "Arguments": {"owner": "foo", "repo": "bar"}
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_name"], "mcp__github__get_commit")
        self.assertEqual(call_input["tool_input"], {"owner": "foo", "repo": "bar"})

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_write_to_file_allow_and_deny(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_allow = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_allow

        payload = {
            "toolCall": {
                "name": "write_to_file",
                "args": {
                    "TargetFile": "/tmp/test.py",
                    "CodeContent": "x = 42"
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_name"], "Write")
        self.assertEqual(call_input["tool_input"], {"file_path": "/tmp/test.py", "content": "x = 42"})

        # Deny branch
        mock_deny = MagicMock(returncode=0, stdout=json.dumps({
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "Stale issue write denied"
            }
        }), stderr="")
        mock_run.return_value = mock_deny
        mock_stdin.seek(0)
        mock_stdout.seek(0)
        mock_stdout.truncate(0)
        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertEqual(out.get("reason"), "[write_to_file] Stale issue write denied")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_replace_file_content_allow_and_deny(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_allow = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_allow

        payload = {
            "toolCall": {
                "name": "replace_file_content",
                "args": {
                    "TargetFile": "/tmp/test.py",
                    "TargetContent": "old_val",
                    "ReplacementContent": "new_val"
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_name"], "Edit")
        self.assertEqual(call_input["tool_input"], {
            "file_path": "/tmp/test.py",
            "old_string": "old_val",
            "new_string": "new_val"
        })

        # Deny branch
        mock_deny = MagicMock(returncode=0, stdout=json.dumps({
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "Stale edit denied"
            }
        }), stderr="")
        mock_run.return_value = mock_deny
        mock_stdin.seek(0)
        mock_stdout.seek(0)
        mock_stdout.truncate(0)
        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertEqual(out.get("reason"), "[replace_file_content] Stale edit denied")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_multi_message_steps(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        res1 = MagicMock(returncode=0, stdout="Message 1\n", stderr="")
        res2 = MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "Message 2"}), stderr="")
        # Key each result on the command, not the call order: the adapter runs
        # UserPromptSubmit hooks on a thread pool, so the order in which they
        # reach subprocess.run is nondeterministic (ai-config#5792).
        by_cmd = {"test-prompt1.py": res1, "test-prompt2.py": res2}
        mock_run.side_effect = lambda cmd, *a, **kw: next(
            res for key, res in by_cmd.items() if key in cmd
        )
        
        payload = {"invocationNum": 1, "transcriptPath": "/tmp/transcript.jsonl"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertIn("injectSteps", out)
        self.assertEqual(len(out["injectSteps"]), 2)
        self.assertEqual(out["injectSteps"][0]["ephemeralMessage"], "Message 1")
        self.assertEqual(out["injectSteps"][1]["ephemeralMessage"], "Message 2")
        self.assertEqual(mock_stderr.getvalue(), "")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_twenty_message_cap(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # 25 hooks returning distinct messages
        many_hooks = {
            "hooks": {
                "UserPromptSubmit": [
                    {"hooks": [{"command": f"cmd_{i}"} for i in range(25)]}
                ]
            }
        }
        mock_file.return_value.read.return_value = json.dumps(many_hooks)
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "test message"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {"invocationNum": 1, "prompt": "test"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        # Capped at exactly 20 injected steps
        self.assertEqual(len(out.get("injectSteps", [])), 20)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_mcp_github_tool_regex_matching(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "toolCall": {
                "name": "mcp__github__create_pull_request",
                "args": {"title": "New PR"}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        self.assertEqual(mock_run.call_count, 2)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_thirty_kb_exact_boundary(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # 4 hooks, each returning 10KB of text
        four_hooks = {
            "hooks": {
                "UserPromptSubmit": [
                    {"hooks": [{"command": f"cmd_{i}"} for i in range(4)]}
                ]
            }
        }
        mock_file.return_value.read.return_value = json.dumps(four_hooks)
        mock_result = MagicMock(returncode=0, stdout="B" * 10000, stderr="")
        mock_run.return_value = mock_result
        
        payload = {"invocationNum": 1, "prompt": "test"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        total_len = sum(len(step["ephemeralMessage"].encode("utf-8")) for step in out.get("injectSteps", []))
        self.assertEqual(total_len, 30000)
        self.assertEqual(len(out.get("injectSteps", [])), 3)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open)
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_multibyte_boundary_no_empty_ephemeral_messages(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # Regression guard: when the total byte cap lands mid a multi-byte
        # UTF-8 character, `errors="ignore"` yields an empty
        # trimmed_chunk. That must NOT be appended as another empty
        # ephemeralMessage step for every remaining hook (up to the
        # message cap) -- it must be dropped, and accumulation must stop
        # since no further hook output can fit either.
        #
        # Reproduces the reviewer's scenario: hooks consuming 29999 of
        # 30000 bytes, then hooks returning 2-byte UTF-8 characters
        # ("e" with an acute accent, U+00E9) that cannot fit in the
        # single remaining byte.
        # The adapter reads these caps from AGY_ADAPTER_* env vars at import;
        # this test depends on the defaults exactly, so pin them.
        for name, value in (
            ("PRE_INVOCATION_MSG_BYTE_CAP", 10000),
            ("PRE_INVOCATION_TOTAL_BYTE_CAP", 30000),
            ("PRE_INVOCATION_MSG_CAP", 20),
            ("MAX_WORKERS", 16),
        ):
            patcher = patch.object(self.adapter, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        five_hooks = {
            "hooks": {
                "UserPromptSubmit": [
                    {"hooks": [{"command": f"cmd_{i}"} for i in range(5)]}
                ]
            }
        }
        mock_file.return_value.read.return_value = json.dumps(five_hooks)

        multibyte_chunk = "é" * 10  # 10 chars, 20 bytes in UTF-8
        results = [
            MagicMock(returncode=0, stdout="A" * 9999, stderr=""),   # 9999 bytes
            MagicMock(returncode=0, stdout="B" * 10000, stderr=""),  # 10000 bytes (total 19999)
            MagicMock(returncode=0, stdout="C" * 10000, stderr=""),  # 10000 bytes (total 29999)
            MagicMock(returncode=0, stdout=multibyte_chunk, stderr=""),  # overflows by 1 byte mid-char
            MagicMock(returncode=0, stdout="Z", stderr=""),  # ASCII: fits the 1 leftover byte
        ]
        # Key each result on its command, not the call order: hooks run on a
        # thread pool, so they reach subprocess.run in a nondeterministic
        # order, and a positional side_effect list permuted the outputs
        # (ai-config#5792).
        by_cmd = {f"cmd_{i}": res for i, res in enumerate(results)}
        mock_run.side_effect = lambda cmd, *a, **kw: by_cmd[cmd]

        payload = {"invocationNum": 1, "prompt": "test"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        steps = out.get("injectSteps", [])
        messages = [step["ephemeralMessage"] for step in steps]

        # No empty ephemeralMessage entries, however many hooks the
        # boundary overflow would otherwise have visited.
        self.assertNotIn("", messages)
        # The fourth hook's content could not fit even one code point
        # (a boundary mid multi-byte UTF-8 character), so it is skipped
        # entirely rather than padded in as an empty step -- but the
        # loop keeps going, so the fifth hook's ASCII output fills the
        # single leftover byte.
        self.assertEqual(len(steps), 4)
        self.assertEqual(messages[-1], "Z")
        total_len = sum(len(m.encode("utf-8")) for m in messages)
        self.assertEqual(total_len, 30000)
        # All five hooks ran: an unfittable chunk skips itself, it does
        # not end accumulation for later hooks that might still fit.
        self.assertEqual(mock_run.call_count, 5)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_stop_event_unrecognized_decision_falls_through(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"decision": "abort"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {"terminationReason": "completed"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out, {})

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    @patch('os.getcwd', return_value='/tmp/mock-caller-project')
    def test_run_command_cwd_falls_back_to_process_cwd_not_repo_root(self, mock_getcwd, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # Regression guard: when Cwd is absent from the tool args, the hook
        # subprocess's cwd must be this process's own cwd (the caller's
        # real project), never ai-config's own repo root -- a guard hook
        # like hooks/no-clobbering-push.py inherits this cwd to evaluate
        # the user's project's own git state, and pointing it at
        # ai-config's checkout instead makes it evaluate the wrong repo.
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "ls"}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        actual_cwd = mock_run.call_args_list[0].kwargs['cwd']
        self.assertEqual(actual_cwd, '/tmp/mock-caller-project')
        self.assertNotEqual(actual_cwd, ROOT)
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input.get("cwd"), '/tmp/mock-caller-project')

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    @patch('os.getcwd', return_value='/tmp/mock-caller-project')
    def test_generic_tool_cwd_falls_back_to_process_cwd_not_repo_root(self, mock_getcwd, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # Same regression, on the generic/MCP-tool dispatch path (previously
        # hardcoded to repo_root regardless of the Cwd fallback).
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "mcp__github__create_pull_request",
                "args": {"title": "New PR"}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        for call in mock_run.call_args_list:
            self.assertEqual(call.kwargs['cwd'], '/tmp/mock-caller-project')
            self.assertNotEqual(call.kwargs['cwd'], ROOT)
            call_input = json.loads(call.kwargs['input'])
            self.assertEqual(call_input.get("cwd"), '/tmp/mock-caller-project')

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    @patch('os.getcwd', return_value='/tmp/mock-caller-project')
    def test_stop_hook_cwd_falls_back_to_process_cwd_not_repo_root(self, mock_getcwd, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({}), stderr="")
        mock_run.return_value = mock_result

        payload = {"terminationReason": "model_stop"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        self.assertEqual(mock_run.call_args_list[0].kwargs['cwd'], '/tmp/mock-caller-project')
        self.assertNotEqual(mock_run.call_args_list[0].kwargs['cwd'], ROOT)
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input.get("cwd"), '/tmp/mock-caller-project')

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_stop_hook_forwards_explicit_payload_cwd(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "terminationReason": "model_stop",
            "cwd": "/path/to/explicit-project"
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        self.assertEqual(mock_run.call_args_list[0].kwargs['cwd'], '/path/to/explicit-project')
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input.get("cwd"), '/path/to/explicit-project')

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_stop_hook_forwards_workspace_paths_cwd(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "terminationReason": "model_stop",
            "workspacePaths": ["file:///path/to/workspace-project"]
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        self.assertEqual(mock_run.call_args_list[0].kwargs['cwd'], '/path/to/workspace-project')
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input.get("cwd"), '/path/to/workspace-project')

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    @patch('os.getcwd', return_value='/tmp/mock-caller-project')
    def test_pre_invocation_hook_cwd_falls_back_to_process_cwd_not_repo_root(self, mock_getcwd, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({}), stderr="")
        mock_run.return_value = mock_result

        payload = {"invocationNum": 1, "prompt": "test"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        self.assertEqual(mock_run.call_args_list[0].kwargs['cwd'], '/tmp/mock-caller-project')
        self.assertNotEqual(mock_run.call_args_list[0].kwargs['cwd'], ROOT)
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input.get("cwd"), '/tmp/mock-caller-project')

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_hook_forwards_explicit_payload_cwd(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "invocationNum": 1,
            "prompt": "test",
            "cwd": "/path/to/explicit-inv-project"
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        self.assertEqual(mock_run.call_args_list[0].kwargs['cwd'], '/path/to/explicit-inv-project')
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input.get("cwd"), '/path/to/explicit-inv-project')

    def test_extract_cwd_helper(self):
        # 1. tool_args Cwd / cwd takes priority
        self.assertEqual(self.adapter.extract_cwd({}, {"Cwd": "/path/from/tool_args"}), "/path/from/tool_args")
        self.assertEqual(self.adapter.extract_cwd({}, {"cwd": "/path/from/tool_args_lower"}), "/path/from/tool_args_lower")
        self.assertEqual(self.adapter.extract_cwd({}, {"Cwd": "file:///path/from/tool_args_uri"}), "/path/from/tool_args_uri")
        self.assertEqual(self.adapter.extract_cwd({}, {"Cwd": "file:///path/with%20space/tool_args"}), "/path/with space/tool_args")

        # 2. payload direct cwd fields
        self.assertEqual(self.adapter.extract_cwd({"cwd": "/path/from/payload_cwd"}), "/path/from/payload_cwd")
        self.assertEqual(self.adapter.extract_cwd({"Cwd": "/path/from/payload_Cwd"}), "/path/from/payload_Cwd")
        self.assertEqual(self.adapter.extract_cwd({"workingDirectory": "/path/from/wd"}), "/path/from/wd")
        self.assertEqual(self.adapter.extract_cwd({"workspacePath": "/path/from/wspath"}), "/path/from/wspath")
        self.assertEqual(self.adapter.extract_cwd({"workspace": "file:///path/from/ws_uri"}), "/path/from/ws_uri")
        self.assertEqual(self.adapter.extract_cwd({"cwd": "file:///path/with%20space/payload"}), "/path/with space/payload")

        # 3. payload workspacePaths / workspaces list or string
        self.assertEqual(self.adapter.extract_cwd({"workspacePaths": "/single/ws/string"}), "/single/ws/string")
        self.assertEqual(self.adapter.extract_cwd({"workspacePaths": ["/first/ws/path", "/second/ws/path"]}), "/first/ws/path")
        self.assertEqual(self.adapter.extract_cwd({"workspacePaths": ["file:///uri/ws/path"]}), "/uri/ws/path")
        self.assertEqual(self.adapter.extract_cwd({"workspacePaths": ["file:///uri/with%20space/path"]}), "/uri/with space/path")
        self.assertEqual(self.adapter.extract_cwd({"workspaces": [{"path": "/dict/ws/path"}]}), "/dict/ws/path")
        self.assertEqual(self.adapter.extract_cwd({"workspaces": [{"uri": "file:///dict/uri/path"}]}), "/dict/uri/path")
        self.assertEqual(self.adapter.extract_cwd({"workspaces": [{"uri": "file:///dict/with%20space/path"}]}), "/dict/with space/path")

        # 4. Fallback to os.getcwd() on empty / whitespace / degenerate inputs
        with patch('os.getcwd', return_value='/tmp/fallback-process-cwd'):
            self.assertEqual(self.adapter.extract_cwd({}), "/tmp/fallback-process-cwd")
            self.assertEqual(self.adapter.extract_cwd({"workspacePaths": []}), "/tmp/fallback-process-cwd")
            self.assertEqual(self.adapter.extract_cwd({"cwd": "file://"}), "/tmp/fallback-process-cwd")
            self.assertEqual(self.adapter.extract_cwd({"cwd": "   "}), "/tmp/fallback-process-cwd")
            self.assertEqual(self.adapter.extract_cwd({"workspacePaths": ["file://", "  "]}), "/tmp/fallback-process-cwd")

    def test_extract_hook_list_supports_script_key(self):
        item = [{"script": "python3 /path/to/script.py"}]
        res = self.adapter.extract_hook_list(item)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["script"], "python3 /path/to/script.py")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_ambiguous_tool_call_and_invocation_num_payload(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "ls"}
            },
            "invocationNum": 1
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        # PreToolUse takes priority when toolCall is present
        self.assertEqual(out.get("decision"), "allow")
        self.assertNotIn("injectSteps", out)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_zero_invocation_num(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "Zero step"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {"invocationNum": 0, "prompt": "test prompt"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(len(out.get("injectSteps", [])), 2)
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["invocation_num"], 0)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_role_filtering(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "Injected context"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "invocationNum": 1,
            "messages": [
                {"role": "user", "content": "The real user prompt"},
                {"role": "assistant", "content": "The assistant response"}
            ]
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["prompt"], "The real user prompt")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_list_content_coercion(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout="A" * 15000, stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "invocationNum": 1,
            "messages": [
                {"role": "user", "content": [{"text": "part 1"}, "part 2"]}
            ]
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["prompt"], "part 1 part 2")
        # Injected step is capped at 10000 chars
        self.assertEqual(len(out["injectSteps"][0]["ephemeralMessage"]), 10000)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_messages_array_extraction(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "Injected context"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "invocationNum": 1,
            "messages": [
                {"role": "user", "content": "Hello world from messages"}
            ]
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(len(out.get("injectSteps", [])), 2)
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["prompt"], "Hello world from messages")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_FLAT_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_flat_schema_tolerance(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"decision": "block", "reason": "Flat stop block"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {"terminationReason": "model_stop"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "continue")
        self.assertEqual(out.get("reason"), "Flat stop block")
        mock_run.assert_called_once()

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_stop_event_block_returns_continue(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"decision": "block", "reason": "Uncommitted work detected"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {"terminationReason": "model_stop"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "continue")
        self.assertEqual(out.get("reason"), "Uncommitted work detected")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_multi_subagent_fanout_and_deny(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        def fake_run(cmd, *args, **kwargs):
            payload_str = kwargs.get("input", "{}")
            payload = json.loads(payload_str)
            if payload.get("tool_input", {}).get("subagent_type") == "agent2":
                return MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "Agent 2 not permitted"}}), stderr="")
            return MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")

        mock_run.side_effect = fake_run
        
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {
                    "Subagents": [
                        {"TypeName": "agent1", "Workspace": "share", "Prompt": "p1"},
                        {"TypeName": "agent2", "Workspace": "branch", "Prompt": "p2"}
                    ]
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertEqual(out.get("reason"), "[invoke_subagent (agent2)] Agent 2 not permitted")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_invoke_subagent_unrecognized_workspace_not_mapped_to_isolation(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # Regression guard: Antigravity's Workspace concept ("share",
        # "branch") is not the same enum as Claude Code's `isolation` mode
        # ("worktree"/"remote"). hooks/flag-unassigned-worktree.py gates its
        # warning on the truthiness of `isolation`, so a non-empty but
        # unrecognized Workspace value must NOT surface as a truthy
        # `isolation` -- that would silently suppress the warning for every
        # subagent launch.
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {
                    "Subagents": [
                        {"TypeName": "agent1", "Workspace": "share", "Prompt": "p1"}
                    ]
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertIsNone(call_input["tool_input"].get("isolation"))
        # The raw Workspace value must still be preserved somewhere, just
        # not under the `isolation` key.
        self.assertEqual(call_input["tool_input"].get("workspace"), "share")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_invoke_subagent_worktree_workspace_mapped_to_isolation(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # The positive case: a Workspace value that IS one of Claude Code's
        # recognized isolation modes must still map through.
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {
                    "Subagents": [
                        {"TypeName": "agent1", "Workspace": "worktree", "Prompt": "p1"}
                    ]
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_input"].get("isolation"), "worktree")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_invoke_subagent_json_string_subagents(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {
                    "Subagents": json.dumps([
                        {"TypeName": "agent1", "Workspace": "share", "Prompt": "p1"}
                    ])
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        self.assertEqual(mock_run.call_count, 2)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_invoke_subagent_fanout_cap_denial(self, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        subagents = [{"TypeName": f"agent{i}", "Workspace": "share", "Prompt": f"p{i}"} for i in range(55)]
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {"Subagents": subagents}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("exceeded maximum supported fanout limit of 50 subagents", out.get("reason", ""))

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_invoke_subagent_json_dict_string_evaluates_hook(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {
                    "Subagents": json.dumps({"TypeName": "agent1", "Workspace": "share", "Prompt": "p1"})
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        self.assertEqual(mock_run.call_count, 2)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_invoke_subagent_missing_subagents_denial(self, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("missing required 'Subagents' argument", out.get("reason", ""))

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_invoke_subagent_non_dict_item_denial(self, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {"Subagents": ["invalid-string-item"]}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("must be an object", out.get("reason", ""))

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_invoke_subagent_malformed_subagents_list(self, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {"Subagents": "not-a-json-list"}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("malformed JSON string", out.get("reason", ""))

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_wildcard_and_mcp_matching(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {
            "toolCall": {
                "name": "mcp__github__create_pull_request",
                "args": {"title": "Test PR"}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        self.assertEqual(mock_run.call_count, 2)
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_name"], "mcp__github__create_pull_request")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_null_args_in_tool_call(self, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        payload = {"toolCall": {"name": "run_command", "args": None}}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_null_tool_call_falls_through_to_termination_reason(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"decision": "block", "reason": "Stop blocked"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {"toolCall": None, "terminationReason": "model_stop"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "continue")
        self.assertEqual(out.get("reason"), "Stop blocked")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_stop_event_continue_decision(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"decision": "continue", "reason": "Proceed with exit"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {"terminationReason": "model_stop"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out, {})

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_stop_event_allow_returns_empty_dict(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"decision": "allow"}), stderr="")
        mock_run.return_value = mock_result
        
        payload = {"terminationReason": "model_stop"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)
        
        self.adapter.main()
        
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out, {})

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_stop_event_warn_only_system_message_surfaced(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # A warn-only Stop hook (no block/deny decision) must still surface
        # its systemMessage in the top-level response rather than dropping
        # it after only reaching stderr.
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "Unresolved obligations remain"}), stderr="")
        mock_run.return_value = mock_result

        payload = {"terminationReason": "model_stop"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("systemMessage"), "Unresolved obligations remain")
        self.assertNotIn("decision", out)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pretooluse_top_level_system_message_surfaced_on_allow(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({
            "systemMessage": "Remember: this directory is protected.",
            "hookSpecificOutput": {}
        }), stderr="")
        mock_run.return_value = mock_result

        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}}}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        self.assertNotIn("systemMessage", out)
        # The message should have been logged to stderr instead
        stderr_val = mock_stderr.getvalue()
        self.assertIn("claude-hook-adapter [allow]: Remember: this directory is protected.", stderr_val)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pretooluse_top_level_system_message_surfaced_on_deny(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({
            "systemMessage": "Writing to /etc is not allowed.",
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "Unauthorized command"
            }
        }), stderr="")
        mock_run.return_value = mock_result

        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rf /etc"}}}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertNotIn("systemMessage", out)
        self.assertIn("Writing to /etc is not allowed.", out.get("reason", ""))

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_assistant_only_messages_yield_empty_prompt(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # An assistant-only (or trailing-assistant) messages list must never
        # be substituted for the user's prompt: with no user/human-role
        # entry present, prompt_val stays empty rather than grabbing the
        # last entry regardless of role.
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "context"}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "invocationNum": 1,
            "messages": [
                {"role": "assistant", "content": "The assistant's own prior turn"}
            ]
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["prompt"], "")

    @patch('os.path.exists', return_value=True)
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_script_key_executes_in_stop(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_exists):
        # extract_hook_list's "script" key support (test_extract_hook_list_
        # supports_script_key) must also be honored by the Stop execution
        # loop, not just by the list-flattening step.
        script_hooks_def = {
            "hooks": {
                "Stop": [{"script": "python3 /path/to/stop-hook.py"}]
            }
        }
        with patch('builtins.open', mock_open(read_data=json.dumps(script_hooks_def))):
            mock_result = MagicMock(returncode=0, stdout=json.dumps({}), stderr="")
            mock_run.return_value = mock_result

            payload = {"terminationReason": "model_stop"}
            mock_stdin.write(json.dumps(payload))
            mock_stdin.seek(0)

            self.adapter.main()

        self.assertEqual(mock_run.call_count, 1)
        self.assertIn("stop-hook.py", mock_run.call_args_list[0].args[0])

    @patch('os.path.exists', return_value=True)
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_script_key_executes_in_pre_invocation(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_exists):
        # extract_hook_list's "script" key support (test_extract_hook_list_
        # supports_script_key) must also be honored by the PreInvocation
        # (UserPromptSubmit) execution loop, not just by the Stop loop
        # covered in test_script_key_executes_in_stop.
        ups_script_hooks_def = {
            "hooks": {
                "UserPromptSubmit": [{"script": "python3 /path/to/prompt-hook.py"}]
            }
        }
        with patch('builtins.open', mock_open(read_data=json.dumps(ups_script_hooks_def))):
            mock_result = MagicMock(returncode=0, stdout=json.dumps({"systemMessage": "context"}), stderr="")
            mock_run.return_value = mock_result

            payload = {"invocationNum": 1, "prompt": "hello"}
            mock_stdin.write(json.dumps(payload))
            mock_stdin.seek(0)

            self.adapter.main()

        self.assertEqual(mock_run.call_count, 1)
        self.assertIn("prompt-hook.py", mock_run.call_args_list[0].args[0])
        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("injectSteps"), [{"ephemeralMessage": "context"}])

    # -- Dual-case Subagents lookup ------------------------------------

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_invoke_subagent_lowercase_subagents_key_dispatches(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # Every sibling arg lookup in this file (Recipient/recipient,
        # name/Name, ...) is dual-case and fail-open; Subagents/subagents
        # must be too, rather than hard-denying a lowercase-only payload.
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {
                    "subagents": [{"typeName": "agent1", "workspace": "share", "prompt": "p1"}]
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        self.assertEqual(mock_run.call_count, 2)

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_invoke_subagent_empty_list_not_treated_as_missing(self, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # A present-but-falsy Subagents value (an empty list) must not be
        # treated as absent by the dual-case lookup -- it is a real,
        # explicit "run zero subagents", not a missing argument.
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {"Subagents": []}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_invoke_subagent_flat_args_dispatches(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # Antigravity's native invoke_subagent schema passes single-subagent
        # arguments flat in args ({TypeName, Role, Prompt, Model, Workspace})
        # with no wrapping Subagents list (ai-config#4795).
        mock_result = MagicMock(returncode=0, stdout=json.dumps({"hookSpecificOutput": {}}), stderr="")
        mock_run.return_value = mock_result

        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {
                    "TypeName": "research",
                    "Role": "Code Reviewer",
                    "Prompt": "Review HEAD commit",
                    "Model": "inherit",
                    "Workspace": "branch"
                }
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "allow")
        self.assertEqual(mock_run.call_count, 2)
        call_input = json.loads(mock_run.call_args_list[0].kwargs['input'])
        self.assertEqual(call_input["tool_name"], "Agent")
        self.assertEqual(call_input["tool_input"]["subagent_type"], "research")
        self.assertEqual(call_input["tool_input"]["isolation"], "worktree")
        self.assertEqual(call_input["tool_input"]["model"], "inherit")
        self.assertEqual(call_input["tool_input"]["workspace"], "branch")
        self.assertEqual(call_input["tool_input"]["prompt"], "Review HEAD commit")

    # -- matches_tool: invalid regex and empty/absent matcher ----------

    def test_matches_tool_invalid_regex_logs_diagnostic(self):
        buf = io.StringIO()
        with patch('sys.stderr', buf):
            result = self.adapter.matches_tool("[invalid(regex", "SomeTool")
        self.assertFalse(result)
        self.assertIn("invalid matcher pattern", buf.getvalue())
        self.assertIn("[invalid(regex", buf.getvalue())

    def test_matches_tool_empty_or_absent_matcher_matches_all(self):
        # Claude Code's documented PreToolUse semantics: a hook group with
        # no matcher applies to every tool call, the same as an explicit
        # "*" -- not "matches nothing".
        self.assertTrue(self.adapter.matches_tool("", "AnyTool"))
        self.assertTrue(self.adapter.matches_tool(None, "AnyTool"))

    # -- Nested hookSpecificOutput.additionalContext --------------------

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_stop_event_nested_additional_context_surfaced(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # The documented hook-output shape nests additionalContext under
        # hookSpecificOutput (as the PreToolUse branch reads it); the Stop
        # loop must read that nested form too, not only a top-level one.
        mock_result = MagicMock(returncode=0, stdout=json.dumps({
            "hookSpecificOutput": {"additionalContext": "Unresolved obligations (nested)"}
        }), stderr="")
        mock_run.return_value = mock_result

        payload = {"terminationReason": "model_stop"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("systemMessage"), "Unresolved obligations (nested)")

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_nested_additional_context_injected(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        mock_result = MagicMock(returncode=0, stdout=json.dumps({
            "hookSpecificOutput": {"additionalContext": "Nested context message"}
        }), stderr="")
        mock_run.return_value = mock_result

        payload = {"invocationNum": 1, "prompt": "test"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        # MOCK_HOOKS_DEF's UserPromptSubmit group runs two hooks, and both
        # are mocked to return the same nested-context payload.
        self.assertEqual(
            out.get("injectSteps"),
            [{"ephemeralMessage": "Nested context message"}] * 2,
        )

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_non_string_additional_context_does_not_crash(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # Regression guard: a hook returning a non-string
        # additionalContext (a dict here, but a list or a number is the
        # same shape of bug) must not crash the adapter with an uncaught
        # AttributeError from `.encode("utf-8")` on a non-str value.
        # PreInvocation must coerce it to a string, mirroring the
        # str(...) coercion the PreToolUse and Stop branches already
        # apply to their own systemMessage/additionalContext reads, and
        # must still emit valid JSON either way.
        mock_result = MagicMock(returncode=0, stdout=json.dumps({
            "additionalContext": {"nested": "object"}
        }), stderr="")
        mock_run.return_value = mock_result

        payload = {"invocationNum": 1, "prompt": "test"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertIn("injectSteps", out)
        # MOCK_HOOKS_DEF's UserPromptSubmit group runs two hooks, and both
        # are mocked to return the same non-string additionalContext.
        self.assertEqual(len(out["injectSteps"]), 2)
        for step in out["injectSteps"]:
            self.assertEqual(step["ephemeralMessage"], str({"nested": "object"}))

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    @patch('subprocess.run')
    def test_pre_invocation_raw_text_falls_back_quietly(self, mock_run, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        # Regression guard: several UserPromptSubmit hooks intentionally emit
        # raw text. It must become injected context without a stderr parse
        # diagnostic, because Antigravity treats that diagnostic as a hook
        # failure and retries the invocation.
        mock_result = MagicMock(returncode=0, stdout="not valid json {", stderr="")
        mock_run.return_value = mock_result

        payload = {"invocationNum": 1, "prompt": "test"}
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        self.adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertIn("injectSteps", out)
        # MOCK_HOOKS_DEF's UserPromptSubmit group runs two hooks, and both
        # are mocked to return the same non-JSON text.
        self.assertEqual(len(out["injectSteps"]), 2)
        for step in out["injectSteps"]:
            self.assertEqual(step["ephemeralMessage"], "not valid json {")
        self.assertEqual(mock_stderr.getvalue(), "")

    def test_default_timeout_applied_at_all_three_call_sites(self):
        # Regression guard for the resolve_cmd_and_timeout() extraction:
        # a hook entry with no "timeout" key must fall back to the same
        # 30-second default at PreToolUse, Stop, and PreInvocation alike,
        # since all three now share one helper.
        no_timeout_hooks_def = {
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [{"command": "cmd_pretooluse"}]}
                ],
                "Stop": [
                    {"hooks": [{"command": "cmd_stop"}]}
                ],
                "UserPromptSubmit": [
                    {"hooks": [{"command": "cmd_preinvocation"}]}
                ]
            }
        }
        mock_result = MagicMock(returncode=0, stdout=json.dumps({}), stderr="")

        with patch('os.path.exists', return_value=True), \
             patch('builtins.open', mock_open(read_data=json.dumps(no_timeout_hooks_def))), \
             patch('subprocess.run', return_value=mock_result) as mock_run, \
             patch('sys.stderr', new_callable=io.StringIO):

            with patch('sys.stdin', io.StringIO(json.dumps(
                    {"toolCall": {"name": "run_command", "args": {"CommandLine": "x"}}}))), \
                 patch('sys.stdout', new_callable=io.StringIO):
                self.adapter.main()
            self.assertEqual(mock_run.call_args_list[-1].kwargs['timeout'], 30.0)

            with patch('sys.stdin', io.StringIO(json.dumps(
                    {"terminationReason": "model_stop"}))), \
                 patch('sys.stdout', new_callable=io.StringIO):
                self.adapter.main()
            self.assertEqual(mock_run.call_args_list[-1].kwargs['timeout'], 30.0)

            with patch('sys.stdin', io.StringIO(json.dumps(
                    {"invocationNum": 1, "prompt": "test"}))), \
                 patch('sys.stdout', new_callable=io.StringIO):
                self.adapter.main()
            self.assertEqual(mock_run.call_args_list[-1].kwargs['timeout'], 30.0)

    # -- Configurable caps (env-var overrides) ---------------------------

    @patch('os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(MOCK_HOOKS_DEF))
    @patch('sys.stdin', new_callable=io.StringIO)
    @patch('sys.stdout', new_callable=io.StringIO)
    @patch('sys.stderr', new_callable=io.StringIO)
    def test_fanout_cap_overridable_via_env_var(self, mock_stderr, mock_stdout, mock_stdin, mock_file, mock_exists):
        with patch.dict(os.environ, {"AGY_ADAPTER_FANOUT_CAP": "2"}):
            adapter = load_adapter()
        self.assertEqual(adapter.SUBAGENT_FANOUT_CAP, 2)

        subagents = [{"TypeName": f"agent{i}", "Workspace": "share", "Prompt": f"p{i}"} for i in range(3)]
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {"Subagents": subagents}
            }
        }
        mock_stdin.write(json.dumps(payload))
        mock_stdin.seek(0)

        adapter.main()

        out = json.loads(mock_stdout.getvalue())
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("exceeded maximum supported fanout limit of 2 subagents", out.get("reason", ""))

    def test_int_env_malformed_value_falls_back_to_default_with_diagnostic(self):
        buf = io.StringIO()
        with patch.dict(os.environ, {"AGY_ADAPTER_FANOUT_CAP": "not-an-int"}):
            with patch('sys.stderr', buf):
                adapter = load_adapter()
        self.assertEqual(adapter.SUBAGENT_FANOUT_CAP, 50)
        self.assertIn("invalid AGY_ADAPTER_FANOUT_CAP", buf.getvalue())

    def test_int_env_missing_value_uses_default_silently(self):
        buf = io.StringIO()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AGY_ADAPTER_MSG_CAP", None)
            with patch('sys.stderr', buf):
                adapter = load_adapter()
        self.assertEqual(adapter.PRE_INVOCATION_MSG_CAP, 20)
        self.assertEqual(adapter.PRE_INVOCATION_MSG_BYTE_CAP, 10000)
        self.assertEqual(adapter.PRE_INVOCATION_TOTAL_BYTE_CAP, 30000)
        self.assertEqual(buf.getvalue(), "")

    def test_max_workers_non_positive_clamped_to_one(self):
        with patch.dict(os.environ, {"AGY_ADAPTER_MAX_WORKERS": "0"}):
            adapter = load_adapter()
            self.assertEqual(adapter.MAX_WORKERS, 1)

        with patch.dict(os.environ, {"AGY_ADAPTER_MAX_WORKERS": "-5"}):
            adapter = load_adapter()
            self.assertEqual(adapter.MAX_WORKERS, 1)

    # -- Symlink invocation & repo_root resolution (Issue #2681) ---------

    def test_symlink_invocation_resolves_repo_root_to_find_hooks_json(self):
        """Under ~/.gemini/config/plugins/ai-config/... invocation (symlink),
        __file__ must resolve via realpath so hooks/hooks.json is located in the
        real repo checkout, not in the config directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_repo = os.path.join(tmpdir, "repo")
            fake_config = os.path.join(tmpdir, "gemini_config")
            
            repo_plugins_dir = os.path.join(fake_repo, "plugins", "ai-config")
            repo_hooks_dir = os.path.join(fake_repo, "hooks")
            os.makedirs(repo_plugins_dir, exist_ok=True)
            os.makedirs(repo_hooks_dir, exist_ok=True)
            copy_hook_list_module(fake_repo)

            config_plugins_dir = os.path.join(fake_config, "plugins")
            os.makedirs(config_plugins_dir, exist_ok=True)

            # Copy actual adapter into fake_repo
            fake_adapter_path = os.path.join(repo_plugins_dir, "claude-hook-adapter.py")
            shutil.copy2(ADAPTER_SCRIPT, fake_adapter_path)

            # Create mock hook script that denies
            mock_deny_path = os.path.join(repo_hooks_dir, "mock-deny.py")
            with open(mock_deny_path, "w", encoding="utf-8") as f:
                f.write(
                    "import sys, json\n"
                    "print(json.dumps({'hookSpecificOutput': {'permissionDecision': 'deny', 'permissionDecisionReason': 'blocked by real repo hook'}}))\n"
                )

            # Create mock hook script for stop that blocks
            mock_stop_path = os.path.join(repo_hooks_dir, "mock-stop.py")
            with open(mock_stop_path, "w", encoding="utf-8") as f:
                f.write(
                    "import sys, json\n"
                    "print(json.dumps({'decision': 'block', 'reason': 'unresolved obligations'}))\n"
                )

            # Create mock hook script for preinvocation
            mock_preinv_path = os.path.join(repo_hooks_dir, "mock-preinv.py")
            with open(mock_preinv_path, "w", encoding="utf-8") as f:
                f.write(
                    "import sys, json\n"
                    "print(json.dumps({'systemMessage': 'injected context from hook'}))\n"
                )

            # Write hooks.json in fake_repo referencing ${CLAUDE_PLUGIN_ROOT}
            hooks_json_path = os.path.join(repo_hooks_dir, "hooks.json")
            with open(hooks_json_path, "w", encoding="utf-8") as f:
                json.dump({
                    "hooks": {
                        "PreToolUse": [
                            {
                                "matcher": "Bash",
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/mock-deny.py\""
                                    }
                                ]
                            }
                        ],
                        "Stop": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/mock-stop.py\""
                                    }
                                ]
                            }
                        ],
                        "UserPromptSubmit": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/mock-preinv.py\""
                                    }
                                ]
                            }
                        ]
                    }
                }, f)

            # Create symlink: fake_config/plugins/ai-config -> fake_repo/plugins/ai-config
            symlink_plugin_dir = os.path.join(config_plugins_dir, "ai-config")
            os.symlink(repo_plugins_dir, symlink_plugin_dir)

            symlink_adapter_path = os.path.join(symlink_plugin_dir, "claude-hook-adapter.py")

            # 1. PreToolUse via symlink
            payload_pretool = {
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "git push"}
                }
            }
            proc = subprocess.run(
                [sys.executable, symlink_adapter_path],
                input=json.dumps(payload_pretool),
                text=True,
                capture_output=True,
                check=False
            )
            self.assertEqual(proc.returncode, 0, f"Adapter PreToolUse failed: {proc.stderr}")
            self.assertNotIn("hooks.json not found", proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out.get("decision"), "deny")
            self.assertIn("blocked by real repo hook", out.get("reason", ""))

            # 2. Stop via symlink
            payload_stop = {
                "terminationReason": "model_stop"
            }
            proc_stop = subprocess.run(
                [sys.executable, symlink_adapter_path],
                input=json.dumps(payload_stop),
                text=True,
                capture_output=True,
                check=False
            )
            self.assertEqual(proc_stop.returncode, 0, f"Adapter Stop failed: {proc_stop.stderr}")
            self.assertNotIn("hooks.json not found", proc_stop.stderr)
            out_stop = json.loads(proc_stop.stdout)
            self.assertEqual(out_stop.get("decision"), "continue")
            self.assertIn("unresolved obligations", out_stop.get("reason", ""))

            # 3. PreInvocation via symlink
            payload_preinv = {
                "invocationNum": 1,
                "prompt": "hello"
            }
            proc_preinv = subprocess.run(
                [sys.executable, symlink_adapter_path],
                input=json.dumps(payload_preinv),
                text=True,
                capture_output=True,
                check=False
            )
            self.assertEqual(proc_preinv.returncode, 0, f"Adapter PreInvocation failed: {proc_preinv.stderr}")
            self.assertNotIn("hooks.json not found", proc_preinv.stderr)
            out_preinv = json.loads(proc_preinv.stdout)
            self.assertIn("injectSteps", out_preinv)
            self.assertTrue(any("injected context from hook" in step.get("ephemeralMessage", "") for step in out_preinv.get("injectSteps", [])))

    # -- Staging runtime layout & source cleanliness (Issue #2673) ------

    def test_find_repo_root_helper(self):
        """Verify find_repo_root resolution strategies across various layouts."""
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = os.path.realpath(os.path.join(tmpdir, "my_repo"))
            os.makedirs(os.path.join(repo_dir, "hooks"), exist_ok=True)
            with open(os.path.join(repo_dir, "hooks", "hooks.json"), "w", encoding="utf-8") as f:
                f.write("{}")

            # 1. Standard layout: repo_dir/plugins/ai-config/claude-hook-adapter.py
            plugin_dir = os.path.join(repo_dir, "plugins", "ai-config")
            os.makedirs(plugin_dir, exist_ok=True)
            adapter_path = os.path.join(plugin_dir, "claude-hook-adapter.py")
            with open(adapter_path, "w", encoding="utf-8") as f:
                f.write("# adapter")

            self.assertEqual(self.adapter.find_repo_root(adapter_path), repo_dir)

            # 2. Staged runtime layout: staging_dir has copied adapter and symlinked hooks/
            staging_dir = os.path.join(tmpdir, "gemini_config", "plugins", "ai-config")
            os.makedirs(staging_dir, exist_ok=True)
            staged_adapter = os.path.join(staging_dir, "claude-hook-adapter.py")
            shutil.copy2(adapter_path, staged_adapter)
            os.symlink(os.path.join(repo_dir, "hooks"), os.path.join(staging_dir, "hooks"))

            self.assertEqual(self.adapter.find_repo_root(staged_adapter), repo_dir)

            # 3. Staged layout with .repo symlink
            staging_dir2 = os.path.join(tmpdir, "gemini_config2", "plugins", "ai-config")
            os.makedirs(staging_dir2, exist_ok=True)
            staged_adapter2 = os.path.join(staging_dir2, "claude-hook-adapter.py")
            shutil.copy2(adapter_path, staged_adapter2)
            os.symlink(repo_dir, os.path.join(staging_dir2, ".repo"))

            self.assertEqual(self.adapter.find_repo_root(staged_adapter2), repo_dir)

            # 4. Environment override
            with patch.dict(os.environ, {"AI_CONFIG_ROOT": repo_dir}):
                self.assertEqual(self.adapter.find_repo_root("/nonexistent/path/adapter.py"), repo_dir)

            # 4b. Environment override through a SYMLINK carrying `..`, built
            # to the real shape: `.claude/skills` is a symlink to the
            # checkout's own `skills/`, and CLAUDE_PLUGIN_ROOT points inside
            # it, so the registration path climbs back out through `..`.
            # Walking it on the filesystem reaches the checkout; collapsing it
            # LEXICALLY eats the symlink component and lands somewhere else.
            #
            # The case above cannot discriminate -- it passes an already
            # realpath'd absolute path, on which abspath and realpath return
            # the identical string -- so branch 4's realpath was untested and
            # a one-word revert to abspath passed the whole suite (ai-config#2981).
            os.makedirs(os.path.join(repo_dir, "skills", "plug"), exist_ok=True)
            link_parent = os.path.join(tmpdir, "dotclaude")
            os.makedirs(link_parent, exist_ok=True)
            os.symlink(os.path.join(repo_dir, "skills"),
                       os.path.join(link_parent, "skills"))
            via_symlink = os.path.join(link_parent, "skills", "plug", "..", "..")
            if os.name == "nt":
                # Windows drops `..` from a path before it follows a link, so
                # no spelling there tells realpath from abspath. A link to the
                # repository itself still checks that branch 4 follows one.
                via_symlink = os.path.join(link_parent, "repo")
                os.symlink(repo_dir, via_symlink)
            # Negative control: the probe must reach hooks.json through the
            # filesystem, and must NOT reach it once collapsed lexically --
            # otherwise the case passes under either spelling and tests nothing.
            self.assertTrue(
                os.path.isfile(os.path.join(via_symlink, "hooks", "hooks.json")),
                "the probe must reach hooks.json through the filesystem")
            if os.name != "nt":
                self.assertFalse(
                    os.path.isfile(os.path.join(os.path.abspath(via_symlink),
                                                "hooks", "hooks.json")),
                    "the probe must NOT reach hooks.json once collapsed lexically")
            with patch.dict(os.environ, {"AI_CONFIG_ROOT": via_symlink}):
                returned = self.adapter.find_repo_root("/nonexistent/path/adapter.py")
            self.assertTrue(
                os.path.isfile(os.path.join(returned, "hooks", "hooks.json")),
                f"branch 4 returned {returned!r}, which does not contain the "
                f"hooks/hooks.json it just verified was there")
            self.assertEqual(os.path.realpath(returned), repo_dir)

    def test_staging_runtime_layout_with_copied_adapter_and_symlinked_hooks(self):
        """Under staging layout with copied adapter and symlinked hooks/,
        find_repo_root finds hooks/hooks.json and dispatches PreToolUse, Stop,
        and PreInvocation hooks without failing open."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_repo = os.path.join(tmpdir, "repo")
            fake_staging = os.path.join(tmpdir, "gemini_config", "plugins", "ai-config")

            repo_plugins_dir = os.path.join(fake_repo, "plugins", "ai-config")
            repo_hooks_dir = os.path.join(fake_repo, "hooks")
            repo_scripts_dir = os.path.join(fake_repo, "scripts")
            os.makedirs(repo_plugins_dir, exist_ok=True)
            os.makedirs(repo_hooks_dir, exist_ok=True)
            copy_hook_list_module(fake_repo)
            os.makedirs(repo_scripts_dir, exist_ok=True)
            os.makedirs(fake_staging, exist_ok=True)

            # Create mock hook scripts in fake_repo
            mock_deny_path = os.path.join(repo_hooks_dir, "mock-deny.py")
            with open(mock_deny_path, "w", encoding="utf-8") as f:
                f.write(
                    "import sys, json\n"
                    "print(json.dumps({'hookSpecificOutput': {'permissionDecision': 'deny', 'permissionDecisionReason': 'blocked by staged repo hook'}}))\n"
                )

            mock_stop_path = os.path.join(repo_hooks_dir, "mock-stop.py")
            with open(mock_stop_path, "w", encoding="utf-8") as f:
                f.write(
                    "import sys, json\n"
                    "print(json.dumps({'decision': 'block', 'reason': 'unresolved staging debt'}))\n"
                )

            mock_preinv_path = os.path.join(repo_hooks_dir, "mock-preinv.py")
            with open(mock_preinv_path, "w", encoding="utf-8") as f:
                f.write(
                    "import sys, json\n"
                    "print(json.dumps({'systemMessage': 'injected context from staging hook'}))\n"
                )

            # Write canonical hooks.json in fake_repo
            hooks_json_path = os.path.join(repo_hooks_dir, "hooks.json")
            with open(hooks_json_path, "w", encoding="utf-8") as f:
                json.dump({
                    "hooks": {
                        "PreToolUse": [
                            {
                                "matcher": "Bash",
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/mock-deny.py\""
                                    }
                                ]
                            }
                        ],
                        "Stop": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/mock-stop.py\""
                                    }
                                ]
                            }
                        ],
                        "UserPromptSubmit": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/mock-preinv.py\""
                                    }
                                ]
                            }
                        ]
                    }
                }, f)

            # Populate staging layout as created by bootstrap.sh
            # 1. Copied adapter (regular file)
            staged_adapter_path = os.path.join(fake_staging, "claude-hook-adapter.py")
            shutil.copy2(ADAPTER_SCRIPT, staged_adapter_path)

            # 2. Symlinks to repo directories
            os.symlink(repo_hooks_dir, os.path.join(fake_staging, "hooks"))
            os.symlink(repo_scripts_dir, os.path.join(fake_staging, "scripts"))

            # 1. PreToolUse via staged adapter
            payload_pretool = {
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "git push"}
                }
            }
            proc = subprocess.run(
                [sys.executable, staged_adapter_path],
                input=json.dumps(payload_pretool),
                text=True,
                capture_output=True,
                check=False
            )
            self.assertEqual(proc.returncode, 0, f"Adapter PreToolUse failed: {proc.stderr}")
            self.assertNotIn("hooks.json not found", proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out.get("decision"), "deny")
            self.assertIn("blocked by staged repo hook", out.get("reason", ""))

            # 2. Stop via staged adapter
            payload_stop = {
                "terminationReason": "model_stop"
            }
            proc_stop = subprocess.run(
                [sys.executable, staged_adapter_path],
                input=json.dumps(payload_stop),
                text=True,
                capture_output=True,
                check=False
            )
            self.assertEqual(proc_stop.returncode, 0, f"Adapter Stop failed: {proc_stop.stderr}")
            self.assertNotIn("hooks.json not found", proc_stop.stderr)
            out_stop = json.loads(proc_stop.stdout)
            self.assertEqual(out_stop.get("decision"), "continue")
            self.assertIn("unresolved staging debt", out_stop.get("reason", ""))

            # 3. PreInvocation via staged adapter
            payload_preinv = {
                "invocationNum": 1,
                "prompt": "hello"
            }
            proc_preinv = subprocess.run(
                [sys.executable, staged_adapter_path],
                input=json.dumps(payload_preinv),
                text=True,
                capture_output=True,
                check=False
            )
            self.assertEqual(proc_preinv.returncode, 0, f"Adapter PreInvocation failed: {proc_preinv.stderr}")
            self.assertNotIn("hooks.json not found", proc_preinv.stderr)
            out_preinv = json.loads(proc_preinv.stdout)
            self.assertIn("injectSteps", out_preinv)
            self.assertTrue(any("injected context from staging hook" in step.get("ephemeralMessage", "") for step in out_preinv.get("injectSteps", [])))

    def test_staging_runtime_layout_loader_rewrites_preserve_checkout_cleanliness(self):
        """Simulates Antigravity rewriting hooks.json in the staging runtime directory
        and verifies that canonical git source in the checkout remains completely clean."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_repo = os.path.join(tmpdir, "repo")
            fake_staging = os.path.join(tmpdir, "gemini_config", "plugins", "ai-config")

            repo_plugins_dir = os.path.join(fake_repo, "plugins", "ai-config")
            os.makedirs(repo_plugins_dir, exist_ok=True)
            os.makedirs(fake_staging, exist_ok=True)

            canonical_hooks_content = '{\n  "enforce-merge-control": {\n    "PreToolUse": [\n      {"matcher": "run_command", "hooks": [{"type": "command", "command": "python3 ${extensionPath}/claude-hook-adapter.py"}]}\n    ]\n  }\n}\n'
            canonical_hooks_path = os.path.join(repo_plugins_dir, "hooks.json")
            with open(canonical_hooks_path, "w", encoding="utf-8") as f:
                f.write(canonical_hooks_content)

            # Staging copy
            staged_hooks_path = os.path.join(fake_staging, "hooks.json")
            shutil.copy2(canonical_hooks_path, staged_hooks_path)

            # Live Antigravity loader rewrites staged hooks.json to absolute machine paths
            rewritten_content = canonical_hooks_content.replace(
                "${extensionPath}",
                "/Users/mockuser/.gemini/config/plugins/ai-config"
            )
            with open(staged_hooks_path, "w", encoding="utf-8") as f:
                f.write(rewritten_content)

            # Verify staged copy was rewritten
            with open(staged_hooks_path, "r", encoding="utf-8") as f:
                self.assertIn("/Users/mockuser/.gemini/config/plugins/ai-config", f.read())

            # Verify canonical checkout copy remains 100% pristine and unmodified
            with open(canonical_hooks_path, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), canonical_hooks_content)
                self.assertNotIn("/Users/mockuser", f.read())

    def test_bootstrap_establishes_staging_runtime_layout_and_migrates_plugins_json(self):
        """Verify bootstrap.sh creates a staged plugin layout and registers it in plugins.json."""
        bootstrap_script = os.path.join(ROOT, "bootstrap.sh")
        self.assertTrue(os.path.isfile(bootstrap_script), f"bootstrap.sh missing at {bootstrap_script}")

        with tempfile.TemporaryDirectory() as tmpdir:
            config_dir = os.path.join(tmpdir, "config")
            os.makedirs(config_dir, exist_ok=True)
            env = dict(os.environ, GEMINI_HOME=tmpdir, GEMINI_CONFIG_HOME=config_dir,
                       HOME=tmpdir, USERPROFILE=tmpdir, CODEX_HOME=os.path.join(tmpdir, ".codex"))
            # A plugin table keeps bootstrap from installing the Codex plugin over the network.
            os.makedirs(env["CODEX_HOME"])
            Path(env["CODEX_HOME"], "config.toml").write_text(
                '[plugins."ai-config@Morrison-Lab"]\nenabled = false\n', encoding="utf-8")

            # 1. Fresh bootstrap execution
            proc = subprocess.run([native_bash(), Path(bootstrap_script).as_posix()], env=env, capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, f"bootstrap.sh failed: {proc.stderr}\nOutput: {proc.stdout}")

            staging_dir = os.path.join(config_dir, "plugins", "ai-config")
            self.assertTrue(os.path.isdir(staging_dir))
            self.assertFalse(os.path.islink(staging_dir), "staging_dir must be a real directory, not a symlink")

            # Verify files and symlinks inside staging layout
            self.assertTrue(os.path.isfile(os.path.join(staging_dir, "plugin.json")))
            self.assertFalse(os.path.islink(os.path.join(staging_dir, "plugin.json")))

            self.assertTrue(os.path.isfile(os.path.join(staging_dir, "hooks.json")))
            self.assertFalse(os.path.islink(os.path.join(staging_dir, "hooks.json")))

            self.assertTrue(os.path.islink(os.path.join(staging_dir, "claude-hook-adapter.py")))
            self.assertTrue(os.path.islink(os.path.join(staging_dir, "enforce-mwc-review-gate.py")))
            self.assertTrue(os.path.islink(os.path.join(staging_dir, "hooks")))
            self.assertTrue(os.path.islink(os.path.join(staging_dir, "scripts")))
            self.assertTrue(os.path.islink(os.path.join(staging_dir, "skills")))
            self.assertTrue(os.path.islink(os.path.join(staging_dir, "shared")))
            self.assertTrue(os.path.islink(os.path.join(staging_dir, "rules")))

            plugins_json_path = os.path.join(config_dir, "plugins.json")
            self.assertTrue(os.path.isfile(plugins_json_path))
            with open(plugins_json_path, "r", encoding="utf-8") as f:
                plugins_data = json.load(f)
            registered_paths = [e.get("path") for e in plugins_data.get("entries", [])]
            self.assertIn(Path(staging_dir).as_posix(), registered_paths)

            # 2. Test migration from old checkout path
            old_path = Path(ROOT, "plugins", "ai-config").as_posix()
            with open(plugins_json_path, "w", encoding="utf-8") as f:
                json.dump({"entries": [{"path": old_path}]}, f)

            proc_migrate = subprocess.run([native_bash(), Path(bootstrap_script).as_posix()], env=env, capture_output=True, text=True, check=False)
            self.assertEqual(proc_migrate.returncode, 0, f"bootstrap.sh migration failed: {proc_migrate.stderr}")

            with open(plugins_json_path, "r", encoding="utf-8") as f:
                migrated_data = json.load(f)
            migrated_paths = [e.get("path") for e in migrated_data.get("entries", [])]
            self.assertIn(Path(staging_dir).as_posix(), migrated_paths)
            self.assertNotIn(old_path, migrated_paths)

    def test_windows_sh_hook_resolution_wraps_in_git_bash(self):
        adapter = load_adapter()
        hook = {
            "type": "command",
            "command": '"${CLAUDE_PLUGIN_ROOT}/hooks/inject-local-time.sh"',
            "timeout": 10,
        }
        with patch("os.name", "nt"), patch.object(adapter, "find_windows_bash", return_value=r"C:\Program Files\Git\bin\bash.exe"):
            cmd, timeout = adapter.resolve_cmd_and_timeout(hook, r"C:\fake\repo")
            self.assertEqual(cmd, r'"C:\Program Files\Git\bin\bash.exe" "C:\fake\repo/hooks/inject-local-time.sh"')
            self.assertEqual(timeout, 10.0)

    def test_windows_sh_hook_resolution_preserves_non_sh_command(self):
        adapter = load_adapter()
        hook = {
            "type": "command",
            "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/some-hook.py"',
            "timeout": 15,
        }
        with patch("os.name", "nt"):
            cmd, timeout = adapter.resolve_cmd_and_timeout(hook, r"C:\fake\repo")
            self.assertEqual(cmd, r'python3 "C:\fake\repo/hooks/some-hook.py"')
            self.assertEqual(timeout, 15.0)

    def test_run_hook_command_windows_sets_create_no_window(self):
        adapter = load_adapter()
        with patch("os.name", "nt"), patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout='{"decision": "allow"}', stderr="")
            adapter.run_hook_command("echo test", {}, os.getcwd(), 10.0)
            mock_run.assert_called_once()
            _, kwargs = mock_run.call_args
            self.assertEqual(kwargs.get("creationflags"), 0x08000000)

    def test_session_id_forwarded_to_pre_tool_use(self):
        adapter = load_adapter()
        payload = {
            "toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}},
            "transcriptPath": "/Users/fake/.gemini/antigravity/brain/12345678-1234-1234-1234-123456789abc/.system_generated/logs/transcript.jsonl",
        }
        with patch.object(adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout='{"decision": "allow"}', stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(payload))), patch("sys.stdout", new_callable=io.StringIO):
                adapter.main()
            self.assertTrue(mock_run.called)
            called_payload = mock_run.call_args[0][1]
            self.assertEqual(called_payload.get("session_id"), "12345678-1234-1234-1234-123456789abc")
            self.assertEqual(called_payload.get("transcript_path"), payload["transcriptPath"])

    def test_session_id_forwarded_to_stop_hook(self):
        adapter = load_adapter()
        payload = {
            "terminationReason": "user_cancelled",
            "conversation_id": "87654321-4321-4321-4321-cba987654321",
        }
        mock_hooks = {
            "hooks": {
                "Stop": [
                    {
                        "hooks": [
                            {"type": "command", "command": "python3 fake_stop.py", "timeout": 5}
                        ]
                    }
                ]
            }
        }
        with patch.object(adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(mock_hooks))), \
             patch("os.path.exists", return_value=True), \
             patch.object(adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout='{}', stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(payload))), patch("sys.stdout", new_callable=io.StringIO):
                adapter.main()
            self.assertTrue(mock_run.called)
            called_payload = mock_run.call_args[0][1]
            self.assertEqual(called_payload.get("session_id"), "87654321-4321-4321-4321-cba987654321")

    def test_session_id_forwarded_to_pre_invocation_hook(self):
        adapter = load_adapter()
        payload = {
            "invocationNum": 1,
            "sessionId": "abcdef01-2345-6789-abcd-ef0123456789",
            "messages": [{"role": "user", "content": "hello"}],
        }
        mock_hooks = {
            "hooks": {
                "UserPromptSubmit": [
                    {
                        "hooks": [
                            {"type": "command", "command": "python3 fake_ups.py", "timeout": 5}
                        ]
                    }
                ]
            }
        }
        with patch.object(adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(mock_hooks))), \
             patch("os.path.exists", return_value=True), \
             patch.object(adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout='{"systemMessage": "hi"}', stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(payload))), patch("sys.stdout", new_callable=io.StringIO):
                adapter.main()
            self.assertTrue(mock_run.called)
            called_payload = mock_run.call_args[0][1]
            self.assertEqual(called_payload.get("session_id"), "abcdef01-2345-6789-abcd-ef0123456789")

    def test_refresh_session_heartbeat_updates_existing_session_file(self):
        adapter = load_adapter()
        with tempfile.TemporaryDirectory() as td:
            reg_dir = os.path.join(td, ".git", "ai-sessions")
            os.makedirs(reg_dir)
            sess_path = os.path.join(reg_dir, "test.session-1.session")
            with open(sess_path, "w", encoding="utf-8") as fh:
                fh.write("started=1000\nheartbeat=1000\npid=\n")

            with patch("subprocess.check_output", return_value=os.path.join(td, ".git")):
                adapter.refresh_session_heartbeat("test.session-1", td)

            with open(sess_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn("started=1000", content)
            self.assertNotIn("heartbeat=1000", content)
            self.assertIn("heartbeat=", content)

    def test_session_id_sessionID_key_supported(self):
        adapter = load_adapter()
        payload = {
            "toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}},
            "sessionID": "custom-session-id.123",
        }
        with patch.object(adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout='{"decision": "allow"}', stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(payload))), patch("sys.stdout", new_callable=io.StringIO):
                adapter.main()
            self.assertTrue(mock_run.called)
            called_payload = mock_run.call_args[0][1]
            self.assertEqual(called_payload.get("session_id"), "custom-session-id.123")

    def test_invoke_subagent_forwards_model_field(self):
        adapter = load_adapter()
        payload = {
            "toolCall": {
                "name": "invoke_subagent",
                "args": {
                    "Subagents": [
                        {"TypeName": "reviewer", "Model": "flash", "Prompt": "check this"}
                    ]
                }
            }
        }
        with patch.object(adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout='{"decision": "allow"}', stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(payload))), patch("sys.stdout", new_callable=io.StringIO):
                adapter.main()
            self.assertTrue(mock_run.called)
            called_payload = mock_run.call_args[0][1]
            self.assertEqual(called_payload.get("tool_input", {}).get("model"), "flash")

class TestWarnOnlyPreToolUseSurfacing(unittest.TestCase):
    def setUp(self):
        self.adapter = load_adapter()
        self.test_dir = tempfile.mkdtemp(prefix="test-agy-warn-")
        self.patcher = patch.object(self.adapter, "_get_pending_warnings_dir", return_value=Path(self.test_dir))
        self.patcher.start()
        self.stderr_patcher = patch("sys.stderr", new_callable=io.StringIO)
        self.stderr_patcher.start()

    def tearDown(self):
        self.stderr_patcher.stop()
        self.patcher.stop()
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_pre_tool_use_warn_persists_and_pre_invocation_injects(self):
        sid = "test-session-warn-1"
        pre_tool_payload = {
            "conversationId": sid,
            "toolCall": {"name": "run_command", "args": {"CommandLine": "gh pr comment 12 --body 'test'"}},
        }
        warn_output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": "Forge comment lacks agent disclosure.",
            },
            "systemMessage": "Please append agent disclosure footer.",
        }
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=json.dumps(warn_output), stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_tool_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()
            res = json.loads(mock_stdout.getvalue())
            self.assertEqual(res.get("decision"), "allow")

        # Now trigger PreInvocation for the same session
        pre_inv_payload = {
            "conversationId": sid,
            "invocationNum": 2,
        }
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_inv_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()
            inv_res = json.loads(mock_stdout.getvalue())
            steps = inv_res.get("injectSteps", [])
            self.assertTrue(len(steps) > 0, "PreInvocation should have injected warning step")
            msg = steps[0].get("ephemeralMessage", "")
            self.assertIn("Forge comment lacks agent disclosure.", msg)
            self.assertIn("Please append agent disclosure footer.", msg)

        # Subsequent PreInvocation should have drained the warning
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_inv_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()
            inv_res2 = json.loads(mock_stdout.getvalue())
            self.assertEqual(inv_res2.get("injectSteps", []), [])

    def test_pre_tool_use_warn_surfaces_in_stop(self):
        sid = "test-session-warn-stop"
        pre_tool_payload = {
            "conversationId": sid,
            "toolCall": {"name": "run_command", "args": {"CommandLine": "gh pr comment 12"}},
        }
        warn_output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": "Notice: comment missing disclosure footer.",
            }
        }
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=json.dumps(warn_output), stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_tool_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()

        # Trigger Stop for the session
        stop_payload = {
            "conversationId": sid,
            "terminationReason": "model_stop",
        }
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(stop_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()
            stop_res = json.loads(mock_stdout.getvalue())
            sys_msg = stop_res.get("systemMessage", "")
            self.assertIn("Notice: comment missing disclosure footer.", sys_msg)

    def test_session_isolation_for_pending_warnings(self):
        sid_a = "session-AAA"
        sid_b = "session-BBB"
        pre_tool_payload = {
            "conversationId": sid_a,
            "toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}},
        }
        warn_output = {
            "hookSpecificOutput": {
                "additionalContext": "Specific warning for A",
            }
        }
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=json.dumps(warn_output), stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_tool_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO):
                self.adapter.main()

        # Session B checks PreInvocation
        pre_inv_b = {"conversationId": sid_b, "invocationNum": 1}
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_inv_b))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()
            b_res = json.loads(mock_stdout.getvalue())
            self.assertEqual(b_res.get("injectSteps", []), [])

        # Session A checks PreInvocation
        pre_inv_a = {"conversationId": sid_a, "invocationNum": 1}
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_inv_a))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()
            a_res = json.loads(mock_stdout.getvalue())
            self.assertGreaterEqual(len(a_res.get("injectSteps", [])), 1)
            self.assertIn("Specific warning for A", a_res["injectSteps"][0]["ephemeralMessage"])

    def test_get_pending_warnings_dir_unpatched(self):
        # Stop patcher to test real directory resolution and security permissions
        self.patcher.stop()
        try:
            real_dir = self.adapter._get_pending_warnings_dir()
            self.assertTrue(real_dir.is_dir())
            self.assertFalse(real_dir.is_symlink())
            if os.name != "nt":
                mode = real_dir.stat().st_mode & 0o777
                self.assertEqual(mode, 0o700)
        finally:
            self.patcher.start()

    def test_session_id_none_or_empty_does_not_persist(self):
        warns = [{"hook_id": "h1", "additionalContext": "test"}]
        self.adapter._record_pending_warnings(None, warns)
        self.adapter._record_pending_warnings("", warns)
        self.assertEqual(self.adapter._drain_pending_warnings(None), [])
        self.assertEqual(self.adapter._drain_pending_warnings(""), [])

    def test_warning_list_capping(self):
        sid = "capped-session"
        warns = [{"hook_id": f"h_{i}", "additionalContext": f"msg_{i}"} for i in range(60)]
        self.adapter._record_pending_warnings(sid, warns)
        drained = self.adapter._drain_pending_warnings(sid)
        self.assertEqual(len(drained), 50)
        self.assertEqual(drained[-1]["hook_id"], "h_59")

    def test_corrupted_json_handled_cleanly(self):
        sid = "corrupted-session"
        warn_file = self.adapter._get_pending_warnings_file(sid)
        warn_file.write_text("NOT_VALID_JSON{{{", encoding="utf-8")
        drained = self.adapter._drain_pending_warnings(sid)
        self.assertEqual(drained, [])
        self.assertFalse(warn_file.exists())

    def test_pre_tool_use_deny_does_not_persist_warnings(self):
        sid = "deny-session"
        pre_tool_payload = {
            "conversationId": sid,
            "toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rf /"}},
        }
        deny_output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "Blocked destructive command.",
                "additionalContext": "Advisory context that should not persist on deny.",
            }
        }
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=json.dumps(deny_output), stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_tool_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()
            res = json.loads(mock_stdout.getvalue())
            self.assertEqual(res.get("decision"), "deny")

        self.assertEqual(self.adapter._drain_pending_warnings(sid), [])

    def test_stop_retains_both_ctx_and_sys_msg_when_distinct(self):
        sid = "dual-msg-stop-session"
        pre_tool_payload = {
            "conversationId": sid,
            "toolCall": {"name": "run_command", "args": {"CommandLine": "gh pr comment 12"}},
        }
        warn_output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": "Specific warning reason.",
            },
            "systemMessage": "Actionable user remediation note.",
        }
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=json.dumps(warn_output), stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(pre_tool_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO):
                self.adapter.main()

        stop_payload = {
            "conversationId": sid,
            "terminationReason": "model_stop",
        }
        with patch.object(self.adapter, "find_repo_root", return_value=ROOT), \
             patch("builtins.open", mock_open(read_data=json.dumps(MOCK_HOOKS_DEF))), \
             patch("os.path.exists", return_value=True), \
             patch.object(self.adapter, "run_hook_command") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            with patch("sys.stdin", io.StringIO(json.dumps(stop_payload))), \
                 patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
                self.adapter.main()
            stop_res = json.loads(mock_stdout.getvalue())
            sys_msg = stop_res.get("systemMessage", "")
            self.assertIn("Specific warning reason.\n\nActionable user remediation note.", sys_msg)

    def test_format_warning_entry_helper(self):
        # Both distinct
        entry_both = {"hook_id": "hookA", "additionalContext": "ctx", "systemMessage": "sys"}
        self.assertEqual(
            self.adapter._format_warning_entry(entry_both, prefix_style="bracket"),
            "[hookA] ctx\n\nsys",
        )
        self.assertEqual(
            self.adapter._format_warning_entry(entry_both, prefix_style="label"),
            "Warning from hookA: ctx\n\nsys",
        )

        # Only ctx
        entry_ctx = {"hook_id": "hookB", "additionalContext": "only ctx"}
        self.assertEqual(
            self.adapter._format_warning_entry(entry_ctx, prefix_style="bracket"),
            "[hookB] only ctx",
        )
        self.assertEqual(
            self.adapter._format_warning_entry(entry_ctx, prefix_style="label"),
            "Warning from hookB: only ctx",
        )

        # Only sys_msg
        entry_sys = {"hook_id": "hookC", "systemMessage": "only sys"}
        self.assertEqual(
            self.adapter._format_warning_entry(entry_sys, prefix_style="bracket"),
            "[hookC] only sys",
        )
        self.assertEqual(
            self.adapter._format_warning_entry(entry_sys, prefix_style="label"),
            "Warning from hookC: only sys",
        )

        # Both identical
        entry_same = {"hook_id": "hookD", "additionalContext": "same", "systemMessage": "same"}
        self.assertEqual(
            self.adapter._format_warning_entry(entry_same, prefix_style="bracket"),
            "[hookD] same",
        )

        # Empty
        entry_empty = {"hook_id": "hookE"}
        self.assertEqual(self.adapter._format_warning_entry(entry_empty), "")

    def test_drain_acquires_advisory_lock(self):
        sid = "lock-check-session"
        warn_file = self.adapter._get_pending_warnings_file(sid)
        warn_file.write_text(json.dumps([{"hook_id": "h1", "additionalContext": "m1"}]), encoding="utf-8")
        
        lock_called = []
        orig_lock = self.adapter._advisory_warnings_lock

        import contextlib
        @contextlib.contextmanager
        def tracked_lock(f):
            lock_called.append(f)
            with orig_lock(f):
                yield

        with patch.object(self.adapter, "_advisory_warnings_lock", side_effect=tracked_lock):
            drained = self.adapter._drain_pending_warnings(sid)

        self.assertEqual(len(lock_called), 1)
        self.assertEqual(lock_called[0], warn_file)
        self.assertEqual(len(drained), 1)
        self.assertEqual(drained[0]["hook_id"], "h1")

    def test_concurrent_record_and_drain_no_duplicates_or_losses(self):
        import threading
        sid = "concurrent-race-session"
        total_items = 40
        all_drained = []
        drained_lock = threading.Lock()

        def recorder():
            for i in range(total_items):
                self.adapter._record_pending_warnings(sid, [{"hook_id": f"item_{i}", "additionalContext": f"val_{i}"}])
                time.sleep(0.002)

        def drainer():
            for _ in range(total_items * 2):
                items = self.adapter._drain_pending_warnings(sid)
                if items:
                    with drained_lock:
                        all_drained.extend(items)
                time.sleep(0.001)

        t_rec = threading.Thread(target=recorder)
        t_drain = threading.Thread(target=drainer)
        t_rec.start()
        t_drain.start()
        t_rec.join()
        t_drain.join()

        # Any final remaining
        final_items = self.adapter._drain_pending_warnings(sid)
        all_drained.extend(final_items)

        hook_ids = [item["hook_id"] for item in all_drained]
        self.assertEqual(len(hook_ids), total_items, f"Expected {total_items} items, got {len(hook_ids)}: {hook_ids}")
        self.assertEqual(len(set(hook_ids)), total_items, f"Duplicate items detected: {hook_ids}")
        expected_ids = {f"item_{i}" for i in range(total_items)}
        self.assertEqual(set(hook_ids), expected_ids)

    def test_cleanup_stale_warning_files_preserves_lock_files(self):
        warn_dir = Path(self.test_dir)
        json_file = warn_dir / "warnings-stale.json"
        lock_file = warn_dir / "warnings-stale.json.lock"
        tmp_file = warn_dir / "warnings-stale.json.1234.tmp"

        json_file.write_text("[]", encoding="utf-8")
        lock_file.write_text("", encoding="utf-8")
        tmp_file.write_text("[]", encoding="utf-8")

        past = time.time() - 90000  # 25 hours ago
        os.utime(str(json_file), (past, past))
        os.utime(str(lock_file), (past, past))
        os.utime(str(tmp_file), (past, past))

        self.adapter._cleanup_stale_warning_files(warn_dir, max_age_seconds=86400)

        self.assertFalse(json_file.exists(), "Stale json file should be cleaned up")
        self.assertFalse(tmp_file.exists(), "Stale tmp file should be cleaned up")
        self.assertTrue(lock_file.exists(), "Lock file must NEVER be unlinked by stale cleanup")

    def test_aged_lock_file_preserves_mutual_exclusion_during_cleanup(self):
        import threading
        sid = "aged-lock-session"
        warn_file = self.adapter._get_pending_warnings_file(sid)
        lock_file = warn_file.with_name(f"{warn_file.name}.lock")

        events = []
        holder_holding = threading.Event()
        cleanup_done = threading.Event()

        def holder():
            with self.adapter._advisory_warnings_lock(warn_file):
                events.append("holder:acquired")
                holder_holding.set()
                cleanup_done.wait(timeout=2.0)
                events.append("holder:releasing")
            events.append("holder:released")

        t_holder = threading.Thread(target=holder)
        t_holder.start()
        self.assertTrue(holder_holding.wait(timeout=2.0))

        # Age the lock file past 24h
        past = time.time() - 90000
        os.utime(str(lock_file), (past, past))

        # Run cleanup while holder is still holding lock
        self.adapter._cleanup_stale_warning_files(Path(self.test_dir), max_age_seconds=86400)
        self.assertTrue(lock_file.exists(), "Lock file must remain on disk")

        # Second thread attempts to acquire lock -- must block until holder releases!
        acquired_while_held = False
        def contender():
            nonlocal acquired_while_held
            with self.adapter._advisory_warnings_lock(warn_file):
                if "holder:releasing" not in events:
                    acquired_while_held = True
                events.append("contender:acquired")

        t_contender = threading.Thread(target=contender)
        t_contender.start()
        time.sleep(0.05)

        cleanup_done.set()
        t_holder.join(timeout=2.0)
        t_contender.join(timeout=2.0)

        self.assertFalse(acquired_while_held, "Contender must not acquire lock while holder holds it")
        self.assertIn("holder:released", events)
        self.assertIn("contender:acquired", events)
        self.assertLess(events.index("holder:releasing"), events.index("contender:acquired"))

class TestNoPositionalSubprocessMocks(unittest.TestCase):
    def test_mocks_do_not_use_positional_side_effect_sequences(self):
        # Scope: this file only. The adapter runs hooks on a thread pool, so
        # a positional `side_effect` sequence hands results to whichever
        # thread calls first and the test flakes under load (ai-config#5792).
        # The guard targets that positional-sequence pattern: a List or Tuple
        # literal, a list()/tuple()/sorted()/iter() call, or a `.copy()` of
        # a sequence, as the value of a `side_effect` attribute assignment
        # (plain or annotated) or a `side_effect=` keyword. A bare Name
        # value is flagged when an enclosing scope binds that name (plain or
        # annotated assignment) to such a sequence; a Name bound to a def, a
        # lambda or anything else is left alone. Direct sequences are
        # flagged at any depth (module, class, function). It does not check
        # single-hook paths specially: a one-element sequence is flagged too.
        #
        # It errs toward over-flagging, the safe direction: name resolution
        # walks nested functions too, and a module-level name is visible in
        # every function, so an unrelated same-named binding can flag a
        # `side_effect` that is not a sequence. Rename it or key on the
        # command.
        import ast
        tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
        factories = ("iter", "list", "tuple", "sorted")

        def literal(node, names):
            if isinstance(node, (ast.List, ast.Tuple)):
                return True
            if not isinstance(node, ast.Call):
                return False
            func = node.func
            if isinstance(func, ast.Name):
                return func.id in factories
            return (
                isinstance(func, ast.Attribute)
                and func.attr == "copy"
                and (
                    literal(func.value, names)
                    or (isinstance(func.value, ast.Name) and func.value.id in names)
                )
            )

        def assignments(nodes):
            # (targets, value) for every Assign and valued AnnAssign.
            for n in nodes:
                if isinstance(n, ast.Assign):
                    yield n.targets, n.value
                elif isinstance(n, ast.AnnAssign) and n.value is not None:
                    yield [n.target], n.value

        bad = set()
        # The module scope walks the whole tree, so the direct forms are
        # caught anywhere. Names are resolved against the module-level
        # assignments there, and per enclosing function in each function
        # scope.
        scopes = [(tree, tree.body)] + [
            (n, list(ast.walk(n)))
            for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        for scope, binding_nodes in scopes:
            seq_names = set()
            for _ in range(2):  # the second pass resolves `b = a.copy()`
                seq_names |= {
                    t.id
                    for targets, value in assignments(binding_nodes)
                    if literal(value, seq_names)
                    for t in targets
                    if isinstance(t, ast.Name)
                }

            def positional(node):
                return literal(node, seq_names) or (
                    isinstance(node, ast.Name) and node.id in seq_names
                )

            for node in ast.walk(scope):
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    if (
                        node.value is not None
                        and positional(node.value)
                        and any(
                            isinstance(t, ast.Attribute) and t.attr == "side_effect"
                            for t in targets
                        )
                    ):
                        bad.add(node.lineno)
                elif isinstance(node, ast.Call):
                    bad.update(
                        kw.value.lineno
                        for kw in node.keywords
                        if kw.arg == "side_effect" and positional(kw.value)
                    )
        self.assertEqual(
            sorted(bad), [],
            f"positional side_effect at lines {sorted(bad)}: use a command-keyed function",
        )

if __name__ == "__main__":
    unittest.main()

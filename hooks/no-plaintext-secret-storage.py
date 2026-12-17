#!/usr/bin/env python3
"""PreToolUse: keep secrets out of plain-text dotfiles by default.

Ezra, 2026-12-17, after a thread told him to put a Gemini API key in
~/.zshrc: "why didn't you give me a more secure way to save it". A secret
goes in the OS keychain (macOS `security add-generic-password`, Linux
`secret-tool store`, Windows Credential Manager) or a password manager, and
is read into the one command that needs it. Rule:
shared/workflow/store-secrets-in-keychain.md.

Denies

  * a user-visible message, decision card or GitHub comment, PR or issue
    body (the hearthbot reply tools and the GitHub MCP writers) that
    tells the user to put a secret (an API key, token, password or secret, or
    a variable named like one) in a plain-text shell or env file (~/.zshrc,
    ~/.bashrc, ~/.bash_profile, ~/.profile, ~/.zprofile, ~/.zshenv,
    config.fish, a .env file) and names no keychain or password manager; and
  * a Bash command that writes a secret-named assignment into one of those
    files, unless the value is read from a keychain at run time.

A sentence that warns against the file ("never", "not", "instead of",
"rather than") does not count. Override in Bash: ALLOW_PLAINTEXT_SECRET=1.
Fails open on parse trouble.
"""
import json
import os
import re
import sys

REPLY_TOOL = re.compile(
    r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|"
    r"message_thread|message_coordinator|request_decision|post_widget)$"
    r"|^mcp__github__(?:add_issue_comment|update_issue_comment|"
    r"add_reply_to_pull_request_comment|add_comment_to_pending_review|"
    r"pull_request_review_write|create_pull_request|update_pull_request|"
    r"issue_write)$")
BASH_TOOL = {"Bash", "bash", "run_command", "execute_command", "shell"}
OVERRIDE = "ALLOW_PLAINTEXT_SECRET=1"

RC_FILE = re.compile(
    r"(?:~|\$HOME|\$\{HOME\})?/?\.(?:zshrc|bashrc|bash_profile|profile|zprofile|"
    r"zshenv|zlogin|envrc)\b|config\.fish\b|(?<![\w.])\.env(?:\.local)?(?![\w.])",
    re.I)
SECRET_NAME = re.compile(
    r"\b(?:[A-Z0-9_]*(?:API_?KEY|ACCESS_KEY|TOKEN|SECRET|PASSWORD|PASSWD|"
    r"CREDENTIALS?)[A-Z0-9_]*|[A-Z0-9_]+_PAT)\b")
SECRET_WORD = re.compile(
    r"\b(?:(?:api|access|secret|private)[- ]?keys?|tokens?|secrets?|"
    r"passwords?|credentials?|passphrases?)\b", re.I)
SECRET_ASSIGN = re.compile(
    r"\b(?:export\s+|set\s+-gx\s+)?" + SECRET_NAME.pattern + r"\s*=")
# Case-sensitive on purpose: `tokenizer=1` is not a secret name.
STORE_VERB = re.compile(
    r"\b(?:put|add|save|store|paste|append|set|keep|write|place|export)\b", re.I)
SAFE_STORE = re.compile(
    r"keychain|security\s+(?:add|find)-generic-password|secret-tool|keyring|"
    r"password\s+manager|1password|\bop\s+(?:read|run|item)\b|bitwarden|"
    r"credential\s+manager|pass\s+(?:insert|show)\b|gopass", re.I)
NEGATION = re.compile(
    r"\b(?:never|not|don'?t|do\s+not|avoid|instead\s+of|rather\s+than|"
    r"no\s+longer)\b", re.I)
SENT = re.compile(r"(?<=[.!?])\s+|\n+")
WRITE_TO_RC = re.compile(
    r"(?:>>?|\btee\b(?:\s+-a)?|\b(?:sed|perl)\s+-\w*i[^|;&\n]*?\s)"
    r"\s*[\"']?(" + RC_FILE.pattern + r")", re.I)
HEREDOC = re.compile(r"<<-?\s*[\"']?\w+")

# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
REASON_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                           "messages", "no-plaintext-secret-storage.md")
REASON_FALLBACK = ("[hook: no-plaintext-secret-storage] {what}. Offer the OS "
                   "keychain or a password manager. "
                   "shared/workflow/store-secrets-in-keychain.md.")


def reason(what):
    """The deny text from REASON_FILE, or REASON_FALLBACK if unreadable."""
    try:
        with open(REASON_FILE, encoding="utf-8") as f:
            template = f.read().strip()
    except OSError:
        template = REASON_FALLBACK
    return template.replace("{what}", what)


def flatten(tool_input):
    parts = []
    for key in ("text", "question", "reason", "instructions", "message",
                "body"):
        v = tool_input.get(key)
        if isinstance(v, str):
            parts.append(v)
    for opt in tool_input.get("options") or []:
        if isinstance(opt, dict):
            parts.extend(str(opt.get(k, "")) for k in ("label", "consequence"))
    return "\n".join(parts)


def check_message(text):
    """Why `text` steers a secret into a plain-text file, or None."""
    if not RC_FILE.search(text) or SAFE_STORE.search(text):
        return None
    for line in text.splitlines():
        if (SECRET_ASSIGN.search(line) and RC_FILE.search(line)
                and not NEGATION.search(line)):
            return "This message writes a secret into a plain-text dotfile"
    has_assign = any(SECRET_ASSIGN.search(l) for l in text.splitlines())
    for sent in SENT.split(text):
        if not RC_FILE.search(sent) or NEGATION.search(sent):
            continue
        if STORE_VERB.search(sent) and (
                SECRET_WORD.search(sent) or SECRET_NAME.search(sent)
                or has_assign):
            return ("This message tells the user to keep a secret in a "
                    "plain-text dotfile and offers no keychain")
    return None


def check_bash(command):
    """Why `command` writes a secret into a plain-text dotfile, or None."""
    if OVERRIDE in command:
        return None
    for seg in re.split(r"&&|\|\||;|\n", command):
        if not WRITE_TO_RC.search(seg) or not SECRET_ASSIGN.search(seg):
            continue
        if SAFE_STORE.search(seg):
            continue  # value read from a keychain at run time
        return "This command writes a secret into a plain-text dotfile"
    # A heredoc into the file carries the assignment on later lines.
    for line_match in re.finditer(r"[^\n]*", command):
        line = line_match.group(0)
        if WRITE_TO_RC.search(line) and HEREDOC.search(line):
            body = command[line_match.end():]
            if SECRET_ASSIGN.search(body) and not SAFE_STORE.search(body):
                return "This command writes a secret into a plain-text dotfile"
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    tool = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    try:
        if REPLY_TOOL.search(tool):
            what = check_message(flatten(tool_input))
        elif tool in BASH_TOOL:
            what = check_bash(str(tool_input.get("command") or ""))
        else:
            what = None
    except Exception as exc:  # fail open, saying so
        print(f"no-plaintext-secret-storage: could not check ({exc})",
              file=sys.stderr)
        return 0
    if what:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason(what)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

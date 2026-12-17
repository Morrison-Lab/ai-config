#!/usr/bin/env python3
"""Tests for hooks/no-plaintext-secret-storage.py.

Run: python3 hooks/test-no-plaintext-secret-storage.py [hooks/no-plaintext-secret-storage.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-plaintext-secret-storage.py")
POST = "mcp__hearthbot__post_message"
DEC = "mcp__hearthbot__request_decision"
BASH = "Bash"

CASES = [
    # The 2026-12-17 shape: a key steered into ~/.zshrc.
    ("export line into zshrc", POST,
     {"text": "Put the key in your shell:\n```\necho 'export GEMINI_API_KEY=AIza...' >> ~/.zshrc\n```"}, True),
    ("prose: add the api key to zshrc", POST,
     {"text": "Add your API key to ~/.zshrc and restart the terminal."}, True),
    ("prose names var, then file", POST,
     {"text": "Set GEMINI_API_KEY in your ~/.bashrc so the script can read it."}, True),
    ("export block plus save in profile", POST,
     {"text": "Save this in ~/.profile:\n```\nexport OPENAI_API_KEY=sk-...\n```"}, True),
    ("token in a .env file", POST,
     {"text": "Paste the token into .env and commit nothing."}, True),
    ("decision card", DEC,
     {"question": "Where should the key go?",
      "options": [{"label": "zshrc", "consequence": "I add the API key to ~/.zshrc"},
                  {"label": "Skip", "consequence": "Nothing"}]}, True),
    ("fish config", POST,
     {"text": "Store the token in ~/.config/fish/config.fish with set -gx GH_TOKEN ..."}, True),
    # Offered a keychain: allowed.
    ("keychain offered", POST,
     {"text": "Store it in the Keychain: `security add-generic-password -a \"$USER\" -s GEMINI_API_KEY -w`. "
              "If you prefer, ~/.zshrc can read it with export GEMINI_API_KEY=\"$(security find-generic-password -s GEMINI_API_KEY -w)\"."}, False),
    ("secret-tool offered", POST,
     {"text": "Run `secret-tool store --label=key service gemini`, not ~/.bashrc."}, False),
    ("password manager offered", POST,
     {"text": "Keep the token in your password manager rather than adding it to ~/.zshrc."}, False),
    # Warnings and unrelated dotfile edits: allowed.
    ("warning against it", POST,
     {"text": "Never put an API key in ~/.zshrc."}, False),
    ("instead of", POST,
     {"text": "I read it at run time instead of saving the token in ~/.zshrc."}, False),
    ("PATH export", POST,
     {"text": "Add `export PATH=\"$HOME/bin:$PATH\"` to ~/.zshrc."}, False),
    ("key bindings", POST,
     {"text": "Add the key bindings to ~/.zshrc."}, False),
    ("no dotfile", POST,
     {"text": "The API key is set; scoring ran."}, False),
    # Bash writes.
    ("bash appends export", BASH,
     {"command": "echo 'export GEMINI_API_KEY=AIzaXYZ' >> ~/.zshrc"}, True),
    ("bash tee -a", BASH,
     {"command": "printf 'export GH_TOKEN=abc\\n' | tee -a ~/.bashrc"}, True),
    ("bash writes .env", BASH,
     {"command": "echo OPENAI_API_KEY=sk-1 > .env"}, True),
    ("bash heredoc into zshrc", BASH,
     {"command": "cat >> ~/.zshrc <<EOF\nexport GH_TOKEN=abc\nEOF"}, True),
    ("bash sed -i append", BASH,
     {"command": "sed -i '$a export GH_TOKEN=abc' ~/.zshrc"}, True),
    ("bash heredoc of PATH only", BASH,
     {"command": "cat >> ~/.zshrc <<'EOF'\nexport PATH=$HOME/bin:$PATH\nEOF"}, False),
    ("bash lowercase name is not a secret", BASH,
     {"command": "echo 'tokenizer=fast' >> ~/.zshrc"}, False),
    ("bash .env.example placeholder", BASH,
     {"command": "echo 'OPENAI_API_KEY=' > .env.example"}, False),
    ("bash keychain lookup line", BASH,
     {"command": "echo 'export GEMINI_API_KEY=\"$(security find-generic-password -s GEMINI_API_KEY -w)\"' >> ~/.zshrc"}, False),
    ("bash PATH", BASH,
     {"command": "echo 'export PATH=$HOME/bin:$PATH' >> ~/.zshrc"}, False),
    ("bash override", BASH,
     {"command": "ALLOW_PLAINTEXT_SECRET=1 echo 'export X_TOKEN=1' >> ~/.zshrc"}, False),
    ("bash reads zshrc", BASH,
     {"command": "grep GEMINI_API_KEY ~/.zshrc"}, False),
    ("github comment", "mcp__github__add_issue_comment",
     {"body": "Add your API key to ~/.zshrc before running evaluate.py."}, True),
    ("unrelated tool", "Read", {"file_path": "/home/u/.zshrc"}, False),
]


def run(tool, tool_input):
    payload = {"tool_name": tool, "tool_input": tool_input}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, text=True)
    return p.returncode, p.stdout


def main():
    fails = 0
    for name, tool, tool_input, deny in CASES:
        rc, out = run(tool, tool_input)
        denied = '"permissionDecision": "deny"' in out
        ok = rc == 0 and denied == deny
        print(("  ok      " if ok else "  FAIL    ") + name)
        fails += 0 if ok else 1
    p = subprocess.run([sys.executable, HOOK], input="not json",
                       capture_output=True, text=True)
    ok = p.returncode == 0 and not p.stdout
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    total = len(CASES) + 1
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

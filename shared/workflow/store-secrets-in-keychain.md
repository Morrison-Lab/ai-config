# Store secrets in a keychain, not a plain-text dotfile

When you tell anyone where to keep a secret, such as an API key, token or password, point them to the operating system's keychain or a password manager first.
Never steer a secret into a plain-text file such as `~/.zshrc`, `~/.bashrc`, `~/.profile` or a `.env` file by default.

Ezra, 2026-12-17, after a thread told him to put a free-tier Gemini key in `~/.zshrc`: "why didn't you give me a more secure way to save it".
A plain-text dotfile is readable by every process running as the user, ends up in backups and dotfile repositories, and is printed whenever anyone runs `cat` on it to debug a shell.

## The default

- macOS: `security add-generic-password -a "$USER" -s NAME -w` stores it in the login Keychain and prompts for the value, so it never reaches shell history.
- Linux: `secret-tool store --label=NAME service NAME` stores it in the Secret Service keyring.
- Windows: Credential Manager, or `cmdkey`.
- Any platform: a password manager's CLI, such as `op read`.

Read it into the one command that needs it, rather than exporting it to the whole shell:

```bash
NAME="$(security find-generic-password -s NAME -w)" python3 script.py
```

A dotfile line that reads the value from the keychain at run time (`export NAME="$(security find-generic-password -s NAME -w)"`) keeps no secret on disk, and is acceptable when the person wants the variable in every shell.

## Gate and audit

`hooks/no-plaintext-secret-storage.py` denies a message, decision card or GitHub comment that tells the user to keep a secret in a plain-text dotfile without naming a keychain or password manager.
It also denies a Bash command that writes a secret-named assignment into such a file, unless the value is read from a keychain.
Override in Bash: `ALLOW_PLAINTEXT_SECRET=1`.
The hook cannot check why the flag was set, so using it only when the person asked for the plain-text file after being offered the keychain is an honor rule.
It catches `>`, `>>`, `tee`, `sed -i`, `perl -i` and a heredoc into the file.
It misses wording it cannot parse, such as "your shell profile", a write through a variable holding the path, or a script that writes the file itself.
The [adversarial reviewer](../../.claude/agents/adversarial-reviewer.md#secret-steered-into-a-plain-text-file) checks for the miss in prose the hook cannot parse.

- **Do:** give the keychain command first, and the run-time read beside it.
- **Don't:** write "add `export KEY=...` to your `~/.zshrc`" as the setup step.

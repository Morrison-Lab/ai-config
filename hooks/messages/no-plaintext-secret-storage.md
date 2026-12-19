[hook: no-plaintext-secret-storage] {what}.
Ezra, 2026-12-17, after a thread steered a Gemini key into ~/.zshrc:
"why didn't you give me a more secure way to save it".
Store a secret in the OS keychain or a password manager.
On macOS: `security add-generic-password -a "$USER" -s NAME -w`.
On Linux: `secret-tool store --label=NAME service NAME`.
Read it into the one command that needs it,
as in `NAME="$(security find-generic-password -s NAME -w)" cmd`.
shared/workflow/store-secrets-in-keychain.md.

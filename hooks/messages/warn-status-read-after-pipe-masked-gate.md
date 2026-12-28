An `&&` follows a check that is piped into `tail` or `head`, and no `pipefail` is in force.

- Check: `{pipeline}`
- Runs next: `{read}`

The `&&` reads the status of `tail` or `head`, which succeeds whatever the check did.
So the next command runs even when the check fails (shared/coding/errexit-is-not-uniform.md, ai-config#3184).

Keep the check's own status, then trim:

```bash
check >/tmp/out.txt 2>&1; rc=$?; tail -2 /tmp/out.txt; [ "$rc" -eq 0 ] && next
```

This is a reminder, not a refusal.

[hook: no-ready-before-preview] This message hands the user a merge line ("{line}"),
and no tool result since the last user turn, or since the last push, shows the preview deployed for the current head of {which}.
Ezra, 2026-12-09: "don't give me merge lines when the up-to-date preview build isn't deployed" (ai-config#6603).

Run `python3 scripts/check-preview-deployed.py N -R OWNER/REPO` (or check-pr-fully-clean.py, which runs it) for each PR now.
PREVIEW DEPLOYED or PREVIEW EXEMPT clears it;
a preview URL alone does not, since the preview comment keeps its URL across pushes.
On PREVIEW NOT DEPLOYED, leave the merge line out, say the preview for this head is still deploying, and set a wake to re-check.

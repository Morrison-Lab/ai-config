[hook: no-ready-before-preview] This message hands the user a merge line ("{line}"),
and no tool result since the last user turn, or since the last push, shows the preview deployed for the current head of {which}.
Ezra, 2026-12-09: "don't give me merge lines when the up-to-date preview build isn't deployed" (ai-config#6603).

Run `python3 scripts/check-preview-deployed.py N -R OWNER/REPO` (or check-pr-fully-clean.py, which runs it) for each PR now.
PREVIEW DEPLOYED or PREVIEW EXEMPT clears it;
a preview URL alone does not, since the preview comment keeps its URL across pushes.
Where the hook payload carries no transcript (a cloud project thread can send an empty `transcript_path`, ai-config#6882), it cannot see that stamp, so it runs the same check itself for each PR the line names with its repository, as in `merge REPO N` or `merge OWNER/REPO N`.
A name with no owner is looked up in Morrison-Lab, except `sparta`, which is in Lacaedemon.
A bare `merge N` is never checked that way, since the line does not say which repository it means: name the repository in the line.
On PREVIEW NOT DEPLOYED, leave the merge line out, say the preview for this head is still deploying, and set a wake to re-check.

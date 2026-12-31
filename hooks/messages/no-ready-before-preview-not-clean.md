[hook: no-ready-before-preview] This message hands the user a merge line ("{line}"),
and the last `check-pr-fully-clean.py` run on {which} printed `NOT fully clean`, for more than base drift.
That line would not unlock the merge: `hooks/block-merge-without-clean-checker.py` refuses it until the check passes, so the user would have to type a second one (ai-config#6662).

Clear what the check lists, run it again in the foreground, and offer the line once it prints `FULLY CLEAN`.
When all that is left is a review finding you rebutted, offer the `mwr` line instead (shared/workflow/lab-operating-rules.md, "Asking for a merge word").
When only the user can settle what is left, say what the check found and ask for its waiver in words the gate reads:
put the line `override the merge check` in the same fence as the merge line, or post the "Waive the check" card that shared/workflow/strict-merge-policy.md describes.
In a project thread that merge gate reads no waiver, so there only a passing check unlocks the merge.

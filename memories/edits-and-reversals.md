# Edits and reversal notes

Two rules about a change that says more than it did.
Split from [`preferences.md`](preferences.md) at the 1250-line gate ([ai-config#1306](https://github.com/Morrison-Lab/ai-config/issues/1306)).

## A "how to restore this" note must not pin a copy of an upstream default

- **When disabling a third-party feature by overriding its config, document the reversal as "delete the override" --- never by writing down what the upstream defaults were.**
  A pinned copy is a second source of truth for a value you do not own, cannot verify locally, and do not control, so it rots silently.
  Deleting the overriding block instead lets whatever the product default *is at that time* apply.
  Quote today's values as context if that helps a reader, never as the instruction.
  Verify a third-party default against that vendor's own documentation before writing it down at all --- and prefer not writing it down.
  The pull-request description carries the same claim the files do, so fixing the config while leaving the description asserting the old values just relocates the stale copy to somewhere a reader still finds it.
  This is `shared/coding/avoid-hardcoding-external-data.md` applied to a reversal note: an upstream product default is data with an external source of truth, and the note is a hand-maintained prose copy of it.
  - **Do:** write the reversal as the deletion of your own override, so the product default applies whatever it has become by then.
  - **Do:** check a quoted third-party default against that vendor's own docs, and mark it as today's value rather than as the instruction.
  - **Don't:** transcribe upstream defaults into a comment, a README, or a pull-request description as the restore step.
  - **Don't:** answer a reviewer's correction by fixing only the number, since adopting the corrected value keeps the mechanism and re-arms the same trap for the next drift.
  (Learned on `Lacaedemon/sparta`#1214, 2026-08-06: the reversal note as first pushed claimed `pull_request_opened` defaults of `help: false, summary: true, code_review: true`, so the copy was already wrong in the commit that introduced it.
  Google's own Gemini Code Assist documentation gives `summary` as `false`, re-confirmed 2026-08-06 at a page that now 301-redirects from `developers.google.com/gemini-code-assist/docs/customize-gemini-behavior-github` to `docs.cloud.google.com/gemini/docs/code-review/customize-repo-review` --- the vendor moved the documentation out from under the citation too, which is the same not-yours-to-pin problem one level up.
  Review caught the value, and the reviewer's own `suggestion` block corrected it while leaving the pinned copy intact;
  the fix that shipped replaced the pinned copy with a delete-the-override instruction instead, which is why only the mechanism change reached `main`.)

## Re-attempt or explicitly track a failed edit before committing

- **When an Edit call fails (oldString not found) or is abandoned mid-task, the intended change does not exist --- re-attempt it against the real current text, or file it as an explicit tracked item, before committing anything else in the task.**
  A noticed failure is not a handled failure: the next steps proceed, the commit goes in without the change, and the summary then narrates work that never landed.
  The tell to watch for is writing a report line in the past tense about something whose only artifact was a tool error.
  - **Do:** after any failed edit, immediately re-derive the anchor from the live file (the failure usually means the premise --- a row, a section, a sibling change --- is not on this branch yet), and either land it or write down that it is deferred and why.
  - **Do:** make every summary claim match a diff you can name.
  - **Don't:** let a grep that "confirmed" the absence double as permission to skip the change;
    absence of the anchor is the reason the edit failed, not evidence it was unnecessary.
  (Learned on `Lacaedemon/sparta`#1375, 2026-08-24: the demo-catalog DEMOS-row edit failed because the branch predates main's fighting_withdrawal entry.
  I registered the failure via grep, committed anyway, and then told the reviewer the row existed.
  The next review round found the gap and the top-level reply needed a public correction.)

# Probe a changing condition live; never decide it from a note

A note records what was true when someone wrote it.
Quota, availability, runner state, outages, CI state and a PR's state change.
Decide such a condition from a live check, never from a memory entry, an instruction file or an earlier session's report.

Ezra, 2026-11-06: "agy is not exhausted, you cant rely on out of date notes", "cai: never rely on static notes to determine dynamic conditions" (ai-config#5018).
A thread waived the cross-harness review because a project-memory note said the agy and OpenCode quotas were exhausted.
Both were available.
This replaces the `AGENTS.md` text proposed in ai-config#5019.
It extends [`check-sources-over-recall`](check-sources-over-recall.md), which covers recalled facts.

- **Probe in the turn that decides.**
  For agy, make a real call through Remote Control, since agy is absent in cloud containers.
  For OpenCode, run `opencode run` or curl `https://opencode.ai/zen/go/v1/chat/completions`.
  A version flag proves installation, not quota, and an earlier probe is a note.
- **A note may order your checks, never settle them.**
- **Say what the probe returned,** with the error text and the time.
- **Date every note about a changing condition.**
  Write `expires YYYY-MM-DD` in the note.
  After that date it is a hint only, and a note with no date is treated as expired.
  Ezra, 2026-11-06: "notes on dynamic conditions must record their expiration dates".
- **Point at a constant; never copy its value.**
  A value a file defines (a cap, a threshold, a pinned sha, a count) changes when the file does, so a note names the file and the constant ("the cap is `MAX_FILES` in `hooks/no-oversized-pr-push.py`").
  A dated past-tense record ("on 2026-11-21 the cap was 10") is fine.
  On 2026-12-05 an lds note's copied "10 files" was quoted to Ezra while the hook said 40 (ai-config#6534).
  `scripts/check-copied-constants.py` (a `validate.yml` step) fails a memory note whose stated number differs from the named file's assignment;
  run it on another repo's notes with `--root <repo> <note>...`.
  The [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) checks copied values in words too, which the script cannot read.
  - **Do:** write "the cap is `MAX_FILES` in `hooks/no-oversized-pr-push.py`".
  - **Don't:** write "the hook caps a PR at 10 files".

Enforced by `hooks/no-waiver-without-live-probe.py`, which denies a reply or relay message that calls agy, OpenCode or a cross-harness reviewer exhausted, unavailable or waived when the transcript since the latest human turn shows no probe of each route the message names (a cross-harness claim names both).
Everything else rests on this rule.
`scripts/check-dynamic-note-expiry.py` (a `validate.yml` step) fails a PR that adds or edits a memory note stating a changing condition without `expires YYYY-MM-DD` or `<!-- dynamic-note: allow -->`.
It reads wording, not meaning: a sentence that opens with "While" or "Until" is flagged even when it is a conditional, and the allow marker clears it (ai-config#5035).
Deleting the line that holds the expiry date counts as editing the note.
When a wording heuristic keeps reopening its mirror case, document the limitation with a named test and an escape marker instead of adding another rule.

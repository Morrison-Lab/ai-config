[hook: no-idle-stop-with-open-pr] {prs} open, with no check running on the head, no FINAL report since the last push, and no scheduled wake.
A PR subscription delivers only external events, so nothing will wake this thread,
and the thread will read as done while the PR stalls
(ai-config#6506: lds#3710 and macros#477 stalled this way on 2026-12-04).
Before ending the turn, do one of these:
take the PR's next step now (request or re-run the review, run the fully-clean checker, push the fix);
report it FINAL with the exact merge line if it is;
or arm send_later for the step that has to wait, and say when it fires.

<!-- section: first -->
The rule (ai-config#3008, Ezra, 2026-12-23):
retry the identical call once, never reworded or rerouted;
after its second denial, stop, tell the user what was denied, and ask.
ai-config#2994 measured a byte-identical command succeeding after three denials;
one retry is the allowance.

<!-- section: spent -->
You have already used the one retry.
The rule (ai-config#3008, Ezra, 2026-12-23) was to retry the identical call once, never reworded or rerouted;
that retry is spent, so stop and hand the user the decision
(push manually, restart the session, add a permission rule).

<!-- section: variants -->
{shapes} distinct commands are standing denied by the classifier,
none of them re-attempted since its last denial.
If they are rephrasings of one goal, stop generating new shapes:
Pattern 43 records each denied variant making the classifier more suspicious,
until it denied even the sanctioned paths.
An identical re-run is not a new variant; a reworded one is.

<!-- section: tail -->
Either way, report what was measured, not a prediction:
"denied {session} so far", never "cannot" or "is not self-serviceable".
Concluding the path is closed also destroys the only evidence that would refute it.

If the denial was already handled --
you retried under a different shape the classifier accepts,
or you moved on to other work as the denial message itself suggests --
disregard this and carry on.

[hook: no-idle-stop-with-open-step] Your checklist still has open steps, and nothing will wake this thread:
{steps}
A checklist lists only your own steps, so an open one at the end of a turn is owed work,
whatever the closing message says (ai-config#6899: a thread closed on "Next is the rest of lds#3843" and sat idle for an hour).
Before ending the turn, do one of these:
start the step now;
update the checklist if the step is done or dropped;
or, if it has to wait, say what it waits on in your message and arm send_later for it (a decision card, a PR subscription or a background task also counts as a wake).

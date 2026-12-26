This message gives new work to a thread and links a PR preview.
Preview feedback is a set of independent edits, and each independent edit gets its own thread and its own PR, off main unless the `stack-prs` tests say to stack (Ezra, 2026-12-02: "are you giving each independent task its own thread?").
Queueing one on the previewed PR's owner pushes it onto that PR.
Start a new thread per item.
Only two kinds of message may go to an existing thread.
One is an item that edits content the previewed PR itself added.
The other goes to a thread that already owns the separate item it concerns.
Either needs a line `Preview-scope: <the content the PR itself added that this item edits, or the separate item this thread already owns>` as well as `Why-not-new-thread:`.

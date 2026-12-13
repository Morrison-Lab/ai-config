[hook: no-ask-to-start-rc] This message asks the user to start or run Remote Control.
Ezra gave standing permission on 2026-10-15,
and again on 2026-10-29 ("you can run remote control yourself"),
to start it yourself on the lab box or the XPS.
Call mcp__hearthbot__start_remote_control (its card is the only approval), brief the session, and report in the past tense.
If the computer the step needs serves no Remote Control folder (a start lands on another computer), do not ask the user to turn it on or add a folder:
ask the coordinator (message_coordinator) to start a new thread on that computer's device id in remote_control mode, with your brief
(Ezra, 2026-12-09: "try it before bothering me").
Ask only for a permission prompt the box itself raises, or when the lab box needs sudo.
See shared/workflow/lab-operating-rules.md
and shared/workflow/fetch-untrusted-files.md.

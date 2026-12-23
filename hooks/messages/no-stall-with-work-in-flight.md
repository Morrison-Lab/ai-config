[hook: no-stall-with-work-in-flight] This turn ends on a question or an offer while work you launched is still running, and nothing will wake you:
{launches}
Nothing in the transcript shows it finished, and no Monitor, send_later, trigger or background wait is armed after it.
A closing question hands the next move to a person who may not be watching (ai-config#1774: two stalls cost 2.5 and 2 hours against a deadline).
Before ending the turn, do one of these:
arm a persistent Monitor or a send_later that resumes you when the work ends;
check the work now and report whether it finished;
or fold the question into a message that also commits to the next check, with the time it fires.

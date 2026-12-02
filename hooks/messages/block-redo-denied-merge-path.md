For a merge, a standing grant does not clear a classifier denial (shared/workflow/ask-for-manual-approval.md), and the ask hooks allow one card while this denial is live (ai-config#6263).
First post a message that reports what was refused and what you tried, without asking.
Then post a decision card whose question is exactly "Can I merge {target}?", with exactly two options: "Merge it", whose consequence is "I merge {target}", and "Hold it", whose consequence is "Nothing changes."
Name the repository as owner/repo, and put no other PR in the card.
His tap on "Merge it" releases this deny.
Do not hand the merge to another thread.
In a project with a runner thread, an owner thread sends clean heads to the runner
and never calls the merge itself,
so only the runner is ever refused and asks.

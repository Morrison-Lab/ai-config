For a merge, a standing grant does not clear a classifier denial (shared/workflow/ask-for-manual-approval.md), and the ask hooks allow one card while this denial is live (ai-config#6263).
First post a message that reports what was refused and what you tried, without asking, such as "The squash merge was refused by the classifier.
The card below asks for your go-ahead."
Then post a decision card whose question is exactly "Can I merge {target}?", with exactly two options: "Merge it", whose consequence is "I merge {target}", and "Hold it", whose consequence is "Nothing changes."
Name the PR by its full pull URL, which the bare-reference hook accepts.
Besides the required recommended index, the card may have a reason, which holds no number, no PR word, no merge, push, squash, ship or land verb, and no word of scope such as all, every, any, also, too, rest, remaining or others.
His tap on "Merge it" releases this deny.
Do not hand the merge to another thread.
In a project with a runner thread, an owner thread sends clean heads to the runner and never calls the merge itself, so only the runner is ever refused and asks.

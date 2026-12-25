[hook: no-misfired-bot-command] This comment names {names} without calling it, and posting the name would wake that bot (ai-config#6421).

The bot's workflow looks for its name anywhere in the comment, so backticks, quotes and running text all start a run, and a run can push commits.

- To write about the bot, drop the at-sign: "the Claude reviewer", "the Jules bot".
- To quote a text that holds the name, write it without the at-sign in the quote too, and say you changed it.
- To call the bot, start a line with its name.

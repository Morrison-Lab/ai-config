# Quarto: every visible code chunk shows a result

End each code chunk that readers can see with a figure, a table or console output.
psw holds the rule: [Show a result from each visible chunk](https://morrison-lab.github.io/psw/chapters/teaching-code.html#show-a-result-from-each-visible-chunk).
Read that section for how to fix each kind of silent chunk, and for the chunks that are exempt.
This file holds only what an agent needs in addition.

## Finding silent chunks

Decide this with a parser, not by reading:
parse each visible chunk
and flag it when every top-level expression is an assignment,
a function definition, a loop,
or a call that returns invisibly
(`library()`, `set.seed()`, `options()`, `invisible()`).

gha's [check-silent-chunks](https://morrison-lab.github.io/gha/reference/check-silent-chunks.html)
does this on the chunks a pull request changes.
Fix what it reports before pushing,
and in review, ask for a result on each chunk it still flags.

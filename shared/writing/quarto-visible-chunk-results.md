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

## Never type, paste or fake output

Output on a page is what the code printed when the page was rendered.
The rule comes from [lds](https://github.com/Morrison-Lab/lds/blob/main/.github/copilot-instructions.md) and [rme](https://github.com/Morrison-Lab/rme/blob/main/.github/copilot-instructions.md#no-hard-coded-results-in-narrative-text), and applies in every repository with a computed document (Ezra asked for it here in [#4024](https://github.com/Morrison-Lab/ai-config/issues/4024)).

- **Do:** run code whose output a page shows as an executable chunk.
- **Do:** compute each number a sentence states in a chunk, and put it in the sentence with inline code.
- **Do:** read data from a file in the repository or from a released package, and name and cite its original source.
- **Do:** install whatever a chunk needs to run, rather than writing its result yourself.
- **Don't:** write a block of "output" by hand under a code fence, or a `# ->` comment in place of a printed value.
- **Don't:** paste output from another run, or from memory of what the code should print.

gha's [check-typed-output](https://morrison-lab.github.io/gha/reference/check-typed-output.html) finds typed output blocks and comments.
In review, ask where each number in the prose is computed, since that check does not read sentences.

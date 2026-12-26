# Rendered code shows output and nothing else

Code in the notes prints its output and no warning or non-output message (Ezra, 2026-10-26, [Morrison-Lab/lds#1440](https://github.com/Morrison-Lab/lds/issues/1440)).
psw holds the rule: [Show output without warnings or messages](https://morrison-lab.github.io/psw/chapters/teaching-code.html#show-output-without-warnings-or-messages).
Read that section for how to fix each cause, and for when a chunk option may hide a message or a warning.
This file holds only what an agent needs in addition.

## Details psw does not state

- `stat_smooth()` needs the same arguments as `geom_smooth()`, and `stat_bin()` the same as `geom_histogram()`.
- A message other than a package banner can also be unavoidable.
  Silence it with `#| message: false` on a chunk that holds only the call that prints it.
- `suppressMessages()` hides an unread message just as `suppressWarnings()` hides an unread warning.
  Never use it on a message you have not read.

## When the page quotes the warning

Repeat the call under `withCallingHandlers()` in the hidden chunk that checks the result:

1. Make the repeated call deterministic: for a random call, reset the seed to the value the visible chunk used before the repeat.
2. In the handler, append each warning text to a character vector, then muffle the warning with `invokeRestart("muffleWarning")`, which ends the handler, so the chunk prints none.
3. After the call, assert the vector's exact length and content with `stopifnot()`, so an extra or different warning fails the render.

## Mechanism

The gha check `check-code-messages` enforces the rule two ways ([Morrison-Lab/gha#1261](https://github.com/Morrison-Lab/gha/pull/1261);
the script is `check-code-messages/check-code-messages.py` in Morrison-Lab/gha):

- a source lint flags `geom_smooth()` or `stat_smooth()` missing `method` or `formula`, and `geom_histogram()` or `stat_bin()` with none of `bins`, `binwidth` or `breaks`, on lines a PR adds;
- a scan of the rendered site flags every Quarto `cell-output-stderr` block, where knitr, reticulate and Jupyter put every warning and message.

Add a function to the lint's rule table in that script when a render shows another message that a missing argument causes.

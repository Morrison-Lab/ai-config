"""Split a shell command's TEXT on its separators, leaving quoted ones alone.

For hooks that match regular expressions against one command at a time and so
need the text back with its quoting intact. To read a command's words, use
`shellcmd.simple_commands` instead.
"""

# A plain `re.split(r"[;&|\n]+", ...)` cuts a quoted multi-line body at every
# newline, which separates the body's end from the command that posts it. So
# quote state is tracked. This is not a shell parser: an unbalanced quote reads
# the rest of the text as quoted, which merges segments.
SEG_SEPARATORS = ";&|\n"


def split_segments(text):
    """Split on shell separators that are OUTSIDE quotes."""
    segments, current = [], []
    quote = None
    ansi_c = False
    escaped = False
    prev = ""
    for ch in text:
        prev_ch = prev
        prev = ch
        if escaped:
            current.append(ch)
            escaped = False
            continue
        # A plain '...' takes no escapes; ANSI-C $'...' does. Treating the
        # latter as the former read `$'don\'t'` as closed and split the rest of
        # the body on its newlines, cutting the marker off its own command.
        if ch == "\\" and (quote != "'" or ansi_c):
            current.append(ch)
            escaped = True
            continue
        if quote:
            current.append(ch)
            if ch == quote:
                quote = None
                ansi_c = False
            continue
        if ch in "\"'":
            quote = ch
            ansi_c = ch == "'" and prev_ch == "$"
            current.append(ch)
            continue
        if ch in SEG_SEPARATORS:
            segments.append("".join(current))
            current = []
            continue
        current.append(ch)
    segments.append("".join(current))
    return segments

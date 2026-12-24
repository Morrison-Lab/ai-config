"""Words a reply quotes rather than says, for the hooks that read promises and admissions.

"from now on, I'll ..." inside double or curly quotes, or on a blockquote line,
mentions a promise and makes none (ai-config#6159, #6162, #3287). Code spans and fences
are not covered here: each caller already strips them.
"""
import re

QUOTED_RX = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d|^[ \t]*>.*$', re.M)

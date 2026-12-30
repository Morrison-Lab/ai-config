"""Quarto's cross-reference prefixes, the one list that the scripts here read.

A copy in a second script would drift, and silently: a prefix missing from one
list is a kind of cross-reference that script never sees.
"""

XREF_PREFIXES = ("fig", "tbl", "lst", "sec", "eq", "thm", "def", "exm", "exr",
                 "lem", "cor", "prp", "rem", "sol", "cnj", "alg")

"""The lab's Quarto notes repositories, named once for every hook and script.

Four hand-written copies of this list drifted, and none held lads, vcods, dsc,
ifp or itds, so the notes rules did not run there (ai-config#7706; Ezra,
2026-12-27: "vcods is a notes repo; correct your understanding").

Add a new notes repository here, and to the registry in
`skills/send-notes/SKILL.md`. `scripts/test_notes_repos.py` fails when that
registry or `shared/writing/course-sequence.md` names one this list lacks.
"""

# Sites that teach course content.
COURSE_NOTES_REPOS = frozenset({
    "acc", "afl", "cie", "dds", "dsa", "dsc", "ifp", "itds", "lads", "lds",
    "mcs", "mds", "pds", "rme", "sds", "vcods", "wai", "win",
    "ccds", "cds",  # old names of acc
    "ids",  # old name of itds
})

# Sites whose rules every repository follows.
GUIDE_REPOS = frozenset({
    "pdv", "psc", "psw",
    "vds",  # old name of pdv
})

NOTES_REPOS = COURSE_NOTES_REPOS | GUIDE_REPOS

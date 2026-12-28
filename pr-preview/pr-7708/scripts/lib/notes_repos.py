"""The one list of the lab's notes repositories (ai-config#7706).

Hooks and checkers import it from here. Each used to hold its own copy, and
the copies missed lads and vcods, so their rules did not run there.

To add a notes repository, add it to COURSE_NOTES or GUIDES here and to the
registry in skills/send-notes/SKILL.md. scripts/test_notes_repos.py fails when
the registry or shared/writing/course-sequence.md names one this file lacks.

Standard library only, since hooks load it on every matching tool call.
"""

# Course and topic notes: pages that teach, with definitions and examples.
COURSE_NOTES = frozenset({
    "mcs", "mds", "lads", "vcods", "pds", "sds", "lds", "rme",
    "ids", "itds", "acc", "win", "cie", "dds", "dsc", "ifp",
    "afl", "dsa",
})

# Rule and practice guides, which are rendered sites too.
GUIDES = frozenset({"psw", "psc", "pdv", "wai"})

# Names a repository had before, which old checkouts and links still use.
OLD_NAMES = {"ccds": "acc", "cds": "acc", "vds": "pdv"}

# Every name of a course site, old names included.
COURSE_NAMES = COURSE_NOTES | {old for old, new in OLD_NAMES.items() if new in COURSE_NOTES}

# Every name of a rendered notes site, old names included.
NOTES_REPOS = COURSE_NOTES | GUIDES | frozenset(OLD_NAMES)

# Registered places to send notes that are left out on purpose, with the reason.
NOT_PUBLIC_SITES = {
    "araomm": "private repository whose pages are not public",
    "mlg": "private Pages site that carries answer keys",
}

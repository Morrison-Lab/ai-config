#!/usr/bin/env python3
"""Flag sentences carrying several referring expressions as ambiguous-reference candidates.

Morrison-Lab/ai-config, 2026-09-09, manuscript-review session.

psw's "Name the referent when a closer noun could take the pronoun" section
says to check the grammar instead of the sense: find the nearest noun phrase
before a pronoun and ask whether it is the intended referent.
`shared/writing/ambiguous-reference.md` links to it and adds that nothing
decides that mechanically, because "is the nearest antecedent the intended
one" has no decidable condition.  This script does not attempt that
judgment.  It narrows the search instead, per that same fragment's own
positional heuristic: risk concentrates where a sentence already carries
several referring expressions (`it`, `this`, `that`, `these`, `those`, a
comma-`which`), because each one adds a candidate antecedent for every
other one in the same sentence.

A single incident is what motivated it: a drafted sentence carried four
referring expressions -- "that probability", "its complement", "that
interval", and a bare "It is Equation (4)" -- and passed self-review
because each pronoun read fluently on its own.  Self-review reads a
sentence for meaning and stops once it resolves; it does not count how many
referring expressions the sentence is asking it to resolve at once.  A
mechanical count is the check self-review structurally cannot perform.

This is a CANDIDATE finder, not a decider.  It flags a sentence; a human
(or a further pass) still has to read each flagged pronoun against its
nearest antecedent and judge whether that antecedent is the intended one --
exactly the grammatical check the fragment describes.  Advisory only:
always exits 0, and is never run against the corpus in CI.  Its tests do
run there, pinning the measured incident; the checker itself is run by
hand after drafting prose, the way `scripts/check-user-quote.py` is.

A second list covers one shape the count cannot see (ai-config#3855): a bare
"the section above" whose only nearby link goes to ANOTHER file.  "Above"
cannot address another file, so the reader lands on this file's previous
section instead.  It is a prompt too: the phrase may well mean this file's own
previous section, and naming the section settles it either way.  Measured on
2026-12-26 over the repo's Markdown: 25 sentences, against about 540 with a bare
phrase of any kind, which is why only this shape is listed.

Usage:
  python3 scripts/check-ambiguous-referents.py <file> [<file> ...]
  python3 scripts/check-ambiguous-referents.py --threshold 3 <file>
  python3 scripts/check-ambiguous-referents.py --self-test
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Whole-word referring expressions this tool counts. Deliberately narrow:
# widening it (e.g. to "they") would need re-measuring the false-positive
# rate against real prose, which this script has not done.
_REFERENT_RE = re.compile(
    r"\b(it|its|this|that|these|those)\b|,\s*which\b", re.IGNORECASE
)

# A rough sentence splitter. Not CommonMark-aware and not abbreviation-aware
# -- this tool is advisory, so an over-split or under-split sentence costs a
# human a moment re-reading a candidate, never a missed defect elsewhere in
# the corpus. Splits on '.', '?', '!' followed by whitespace and a capital
# letter or end of string, which is enough to isolate the sentence a flagged
# referent lives in without needing a full parser.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z]|$)")

# Strip fenced and inline code, which quotes syntax rather than writing
# prose -- the same reasoning strip-non-invoking-markup.sh in Morrison-Lab/gha
# applies to a different matcher.
_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")


def strip_code(text: str) -> str:
    text = _FENCE_RE.sub("", text)
    text = _INLINE_CODE_RE.sub("", text)
    return text


def sentences(paragraph: str) -> list[str]:
    paragraph = " ".join(paragraph.split())
    if not paragraph:
        return []
    return [s for s in _SENTENCE_SPLIT_RE.split(paragraph) if s.strip()]


def find_candidates(text: str, threshold: int = 2) -> list[tuple[str, int]]:
    """Return (sentence, count) for each sentence at or above threshold."""
    text = strip_code(text)
    out: list[tuple[str, int]] = []
    for paragraph in text.split("\n\n"):
        for sent in sentences(paragraph):
            count = len(_REFERENT_RE.findall(sent))
            if count >= threshold:
                out.append((sent.strip(), count))
    return out


# "the section above", but not the named form ('the "Do" section above').
_POINTER_RE = re.compile(
    r"\b(?:the|this|that) (?:section|subsection|paragraph|rule|bullet|entry|table"
    r"|passage) (?:just |directly |immediately )?(?:above|below)\b", re.IGNORECASE
)
_LINK_TARGET_RE = re.compile(r"\]\(([^)\s]+)")
_BLOCK_SPLIT_RE = re.compile(r"\n\s*\n|\n(?=\s*(?:[-*+]|\d+\.) )")

# How many sentences before the phrase count as "nearby". The measured case had
# its link two sentences earlier.
_LINK_WINDOW = 2


def names_only_other_files(passage: str) -> bool:
    """True when the passage links to another Markdown file and to no anchor here."""
    targets = _LINK_TARGET_RE.findall(passage)
    if any(target.startswith("#") for target in targets):
        return False
    return any(".md" in target and "://" not in target for target in targets)


def find_pointers(text: str) -> list[str]:
    """Return each sentence whose bare "section above" may mean another file."""
    out: list[str] = []
    for block in _BLOCK_SPLIT_RE.split(strip_code(text)):
        sents = sentences(block)
        for i, sent in enumerate(sents):
            nearby = " ".join(sents[max(0, i - _LINK_WINDOW):i + 1])
            if _POINTER_RE.search(sent) and names_only_other_files(nearby):
                out.append(sent.strip())
    return out


def scan_file(path: Path, threshold: int) -> list[tuple[str, int]]:
    return find_candidates(path.read_text(encoding="utf-8", errors="ignore"), threshold)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument(
        "--threshold",
        type=int,
        default=2,
        help="minimum referring expressions in one sentence to flag (default 2)",
    )
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if not args.files:
        parser.print_usage()
        return 2

    total = 0
    pointers = 0
    for path in args.files:
        candidates = scan_file(path, args.threshold)
        for sent, count in candidates:
            total += 1
            print(f"{path}: {count} referring expressions in one sentence:")
            print(f"  {sent}")
        for sent in find_pointers(path.read_text(encoding="utf-8", errors="ignore")):
            pointers += 1
            print(f"{path}: 'above' or 'below' beside a link to another file "
                  "(name the section it means):")
            print(f"  {sent}")
    print(f"\n{total} candidate sentence(s) examined across {len(args.files)} file(s).")
    print(f"{pointers} bare 'section above' phrase(s) beside a link to another file.")
    print("Advisory only: read each flagged pronoun against its nearest "
          "antecedent (shared/writing/ambiguous-reference.md) before editing.")
    return 0


# --- self-test -------------------------------------------------------------

_KNOWN_BAD = (
    "Integrate over 0 <= t <= a to that probability and to its complement "
    "respectively, so the bracket is itself a probability density on that "
    "interval, and it is Equation (4)."
)

_KNOWN_GOOD_SINGLE = (
    "The log-likelihood is maximized at the same lambda, and it is easier "
    "to work with because the logarithm turns products into sums."
)

_KNOWN_GOOD_NO_REFERENT = (
    "The estimator converges to the true parameter value as sample size "
    "grows, which is the standard consistency result."
)


def run_self_test() -> int:
    failures = 0

    def check(name: str, cond: bool) -> None:
        nonlocal failures
        status = "PASS" if cond else "FAIL"
        print(f"{status}: {name}")
        if not cond:
            failures += 1

    # Positive: the actual measured incident sentence must be flagged at the
    # default threshold. This is the sentence containing "that probability",
    # "its complement", "that interval", and "It" -- four referents.
    bad_hits = find_candidates(_KNOWN_BAD, threshold=2)
    check(
        "known-bad sentence (4 referents) is flagged at threshold=2",
        len(bad_hits) == 1 and bad_hits[0][1] == 4,
    )

    # Mutation: raising the threshold above the sentence's own count must
    # stop it being flagged -- confirms the threshold is load-bearing rather
    # than a check that always fires.
    check(
        "known-bad sentence is NOT flagged once threshold exceeds its count",
        len(find_candidates(_KNOWN_BAD, threshold=5)) == 0,
    )

    # Negative control 1: a sentence with exactly one referring expression
    # (the "which" clause-referring case shared/writing/ambiguous-reference.md
    # says is normal here) must not be flagged at the default threshold.
    check(
        "single-referent sentence is not flagged at threshold=2",
        len(find_candidates(_KNOWN_GOOD_SINGLE, threshold=2)) == 0,
    )

    # Negative control 2: a sentence with one clause-referring "which" and no
    # other referent stays quiet too.
    check(
        "clause-referring 'which' alone is not flagged",
        len(find_candidates(_KNOWN_GOOD_NO_REFERENT, threshold=2)) == 0,
    )

    # Code spans and fences must not contribute referents -- a code sample
    # quoting "this that these" is not prose.
    fenced = "Some prose.\n\n```\nthis that these those\n```\n\nMore prose."
    check(
        "fenced code contributes no referents",
        len(find_candidates(fenced, threshold=2)) == 0,
    )

    # The measured miss (ai-config#3855): one referring phrase, pointing at a
    # section of the file linked two sentences earlier.
    cited = "[`verify`](../shared/workflow/verify-the-right-artifact.md) covers it.\n"
    phrase = "This section adds the range-form corollary the section above needs."
    other = "The second case is rarer.\n"
    pointer_cases = [
        ("the measured cross-file 'section above' is flagged",
         cited + other + phrase, 1),
        ("a phrase in the link's own sentence is flagged",
         "Unlike [x](y.md), the rule directly below is mechanical.", 1),
        ("the named form is quiet",
         cited + 'The "Picking the diff range" section above states it.', 0),
        ("a bare phrase with no link is quiet", phrase, 0),
        ("a link to this file's own heading is quiet",
         cited + "See [the range](#picking-the-diff-range). " + phrase, 0),
        ("a web link alone is quiet",
         "See [the docs](https://example.com/a.md). " + phrase, 0),
        ("a link three sentences back is quiet",
         cited + other + "So is the third.\n" + phrase, 0),
        ("a link in the previous list item is quiet",
         "- " + cited + "- " + phrase, 0),
        ("a phrase in a code span is quiet",
         cited + "Never write `the section above` alone.", 0),
    ]
    for name, sample, expected in pointer_cases:
        check(name, len(find_pointers(sample)) == expected)

    print(f"\n{failures} failure(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

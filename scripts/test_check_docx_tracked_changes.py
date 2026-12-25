#!/usr/bin/env python3
"""Regression tests for check-docx-tracked-changes.py.

Every fixture is a minimal .docx built in a tmpdir at run time rather than
committed.  That is this suite's own choice, not a rule quoted from
elsewhere: a committed binary fixture is invisible to review, it gets swept
into whatever content scans the repo runs, and a few lines of XML build one
anyway.

The load-bearing cases are the negative controls: a well-formed document
with legal markup produces zero findings (so a run isn't reporting "clean"
because it examined nothing -- the stats line is asserted non-zero too), and
the one legal exception (w:ins/w:del inside w:pPr's own w:rPr, i.e.
CT_ParaRPr) is confirmed NOT to fire the marker-in-rpr check.
"""
import importlib.util
import io
import contextlib
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

spec = importlib.util.spec_from_file_location(
    "cdtc", Path(__file__).parent / "check-docx-tracked-changes.py"
)
cdtc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cdtc)

passes = 0
failures = 0


def check(name, condition):
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"

DOC_HEADER = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{W}" xmlns:m="{M}">
<w:body>
"""
DOC_FOOTER = "</w:body></w:document>"

MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def make_docx(tmp_path, name, document_xml, extra_parts=None):
    """Build a minimal .docx-shaped zip with the given word/document.xml."""
    path = tmp_path / name
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", document_xml)
        for part_name, data in (extra_parts or {}).items():
            z.writestr(part_name, data)
    return path


def run_check(paths, reference=None):
    """Call main() and capture both its exit code and printed report."""
    argv = [str(p) for p in paths]
    if reference is not None:
        argv = ["--reference", str(reference)] + argv
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cdtc.main(argv)
    return rc, buf.getvalue()


# -- Fixture bodies --------------------------------------------------------

# A well-formed, Word-authored-shaped deletion: the marker WRAPS w:rPr + m:t.
VALID_OMATH_DEL = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:r><w:del w:id="9" w:author="A" w:date="2026-01-01T00:00:00Z">
    <w:rPr><w:rFonts w:ascii="Cambria Math"/></w:rPr><m:t>x</m:t>
  </w:del></m:r>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# The bug: w:ins as a CHILD of w:rPr, whose own parent (m:r) is not w:pPr.
INVALID_MARKER_IN_RPR = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:r><w:rPr><w:ins w:id="9301" w:author="A" w:date="2026-01-01T00:00:00Z"/>
    <w:rFonts w:ascii="Cambria Math"/></w:rPr><m:t>x</m:t></m:r>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# The one LEGAL place w:ins/w:del sits inside w:rPr: CT_ParaRPr, i.e. the
# w:rPr is itself a child of w:pPr (the inserted/deleted paragraph mark).
LEGAL_PARA_MARK_INS = (
    DOC_HEADER
    + f"""<w:p><w:pPr>
  <w:rPr><w:ins w:id="42" w:author="A" w:date="2026-01-01T00:00:00Z"/></w:rPr>
</w:pPr><w:r><w:t>hello</w:t></w:r></w:p>
"""
    + DOC_FOOTER
)

MALFORMED_XML = DOC_HEADER + "<w:p><w:r><w:t>unterminated</w:r></w:p>" + DOC_FOOTER

DUAL_RPR = (
    DOC_HEADER
    + """<w:p><w:r>
  <w:rPr><w:b/></w:rPr>
  <w:rPr><w:i/></w:rPr>
  <w:t>oops</w:t>
</w:r></w:p>
"""
    + DOC_FOOTER
)

DUPLICATE_ID = (
    DOC_HEADER
    + """<w:p>
  <w:del w:id="9" w:author="A" w:date="2026-01-01T00:00:00Z">
    <w:r><w:delText>one</w:delText></w:r>
  </w:del>
  <w:ins w:id="9" w:author="A" w:date="2026-01-01T00:00:00Z">
    <w:r><w:t>two</w:t></w:r>
  </w:ins>
</w:p>
"""
    + DOC_FOOTER
)

# The classic-markup mirror of the OMML bug: text marked <w:delText> that
# has no <w:del> wrapper, so nothing gates it out under accept.
ORPHAN_DELTEXT = (
    DOC_HEADER
    + """<w:p><w:r><w:delText>should have been wrapped in w:del</w:delText></w:r></w:p>
"""
    + DOC_FOOTER
)

# w:delText correctly wrapped -- must NOT be flagged.
WRAPPED_DELTEXT = (
    DOC_HEADER
    + """<w:p><w:del w:id="1" w:author="A" w:date="2026-01-01T00:00:00Z">
  <w:r><w:delText>correctly wrapped</w:delText></w:r>
</w:del></w:p>
"""
    + DOC_FOOTER
)

# mc:Ignorable names ten prefixes; only w14 is actually declared.  This is
# the second, independent defect: a part re-serialized by a generic XML
# library that dropped the other nine xmlns declarations while leaving the
# Ignorable attribute's text untouched.
UNDECLARED_IGNORABLE = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{W}" xmlns:mc="{MC}" xmlns:w14="urn:w14"
    mc:Ignorable="w14 w15 w16se w16cid w16 w16cex w16sdtdh w16sdtfl w16du wp14">
<w:body><w:p><w:r><w:t>hi</w:t></w:r></w:p></w:body>
</w:document>
"""

# Every named prefix is declared -- must NOT be flagged.
DECLARED_IGNORABLE = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{W}" xmlns:mc="{MC}" xmlns:w14="urn:w14" xmlns:w15="urn:w15"
    mc:Ignorable="w14 w15">
<w:body><w:p><w:r><w:t>hi</w:t></w:r></w:p></w:body>
</w:document>
"""

# Reference has no element other than w:rPr/m:t ever sitting directly under
# m:r; the edited copy below introduces a novel sibling the three named
# checks above have no rule for at all -- this is what the general
# reference-diff form is FOR.
REFERENCE_CLEAN = VALID_OMATH_DEL
NOVEL_STRUCTURE = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:r><w:rPr><w:rFonts w:ascii="Cambria Math"/></w:rPr>
    <w:bogusRevisionTag w:id="1"/>
    <m:t>x</m:t>
  </m:r>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)


# Same LOCAL names as REFERENCE_CLEAN throughout, different namespaces: a
# WordprocessingML run where the reference has an OMML one. Collapsing a tag
# to its local name makes this indistinguishable from the reference, which is
# the one confusion this checker exists to prevent.
NAMESPACE_ONLY_NOVELTY = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <w:r><w:del w:id="9" w:author="A" w:date="2026-01-01T00:00:00Z">
    <w:rPr><w:rFonts w:ascii="Cambria Math"/></w:rPr><w:t>x</w:t>
  </w:del></w:r>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)


# -- orphaned math structures (empty placeholder boxes) --------------------
#
# A math structure Word renders slot-by-slot (m:sSup's base m:e and
# exponent m:sup) whether or not a slot has content. Its own m:sSupPr/
# m:ctrlPr must carry the direction's mark for the whole structure to
# disappear along with its deleted/inserted text; otherwise it survives as
# an empty box. See check-docx-tracked-changes.py's module docstring.

# m:sSup whose base and exponent are entirely w:del'd, but whose own
# m:ctrlPr carries no w:del -- the defect, under ACCEPT.
ORPHANED_SSUP_ACCEPT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:sSup>
    <m:sSupPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:sSupPr>
    <m:e><m:r><w:del w:id="101" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>x</m:t></w:del></m:r></m:e>
    <m:sup><m:r><w:del w:id="102" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>2</m:t></w:del></m:r></m:sup>
  </m:sSup>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# Same shape, but the structure's own ctrlPr IS marked w:del -- Word deletes
# the whole box along with its text, so this must NOT be flagged.
CLEAN_SSUP_ACCEPT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:sSup>
    <m:sSupPr><m:ctrlPr><w:del w:id="100" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/></w:del></m:ctrlPr></m:sSupPr>
    <m:e><m:r><w:del w:id="101" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>x</m:t></w:del></m:r></m:e>
    <m:sup><m:r><w:del w:id="102" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>2</m:t></w:del></m:r></m:sup>
  </m:sSup>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# The mirror case: m:sSub built entirely from w:ins runs, ctrlPr not marked
# w:ins -- the defect, under REJECT (rejecting drops the w:ins'd text).
ORPHANED_SSUB_REJECT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:sSub>
    <m:sSubPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:sSubPr>
    <m:e><m:r><w:ins w:id="201" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>y</m:t></w:ins></m:r></m:e>
    <m:sub><m:r><w:ins w:id="202" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>i</m:t></w:ins></m:r></m:sub>
  </m:sSub>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# Same shape, ctrlPr correctly marked w:ins -- rejecting removes the whole
# box, so this must NOT be flagged.
CLEAN_SSUB_REJECT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:sSub>
    <m:sSubPr><m:ctrlPr><w:ins w:id="200" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/></w:ins></m:ctrlPr></m:sSubPr>
    <m:e><m:r><w:ins w:id="201" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>y</m:t></w:ins></m:r></m:e>
    <m:sub><m:r><w:ins w:id="202" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>i</m:t></w:ins></m:r></m:sub>
  </m:sSub>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# An m:sSup with no m:t anywhere in it -- a blank placeholder already in
# the source. Must be a NOTE, never a finding, under either direction.
BLANK_SSUP = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:sSup>
    <m:sSupPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:sSupPr>
    <m:e><m:r><w:rPr/></m:r></m:e>
    <m:sup><m:r><w:rPr/></m:r></m:sup>
  </m:sSup>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# m:sSup whose base is w:del'd but whose exponent is plain (undeleted)
# text -- SOME text survives accept, so this is not an empty box and must
# NOT be flagged even though the ctrlPr is unmarked.
PARTIAL_SURVIVAL_SSUP = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:sSup>
    <m:sSupPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:sSupPr>
    <m:e><m:r><w:del w:id="301" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>x</m:t></w:del></m:r></m:e>
    <m:sup><m:r><w:rPr/><m:t>2</m:t></m:r></m:sup>
  </m:sSup>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# An m:d wrapping an m:sSup, both entirely w:del'd. The OUTER structure's
# own ctrlPr IS marked w:del (correct); the INNER m:sSup's own ctrlPr is
# NOT (the defect). Pins that ctrl_marks_of() reads a structure's OWN
# m:<tag>Pr child rather than a descendant's -- the outer being marked
# must not excuse the inner, and vice versa.
NESTED_OUTER_MARKED_INNER_NOT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:d>
    <m:dPr><m:ctrlPr><w:del w:id="400" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/></w:del></m:ctrlPr></m:dPr>
    <m:e>
      <m:sSup>
        <m:sSupPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:sSupPr>
        <m:e><m:r><w:del w:id="401" w:author="A" w:date="2026-01-01T00:00:00Z">
          <w:rPr/><m:t>x</m:t></w:del></m:r></m:e>
        <m:sup><m:r><w:del w:id="402" w:author="A" w:date="2026-01-01T00:00:00Z">
          <w:rPr/><m:t>2</m:t></w:del></m:r></m:sup>
      </m:sSup>
    </m:e>
  </m:d>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# The mirror of NESTED_OUTER_MARKED_INNER_NOT: the INNER m:sSup's own
# ctrlPr IS marked w:del (correct), but the OUTER m:d's own ctrlPr is NOT.
# A ctrl-marks reader that searches descendants rather than only the
# structure's own Pr child would wrongly let the inner's mark excuse the
# outer -- this fixture is what catches that specific bug, which
# NESTED_OUTER_MARKED_INNER_NOT cannot (its inner mark set is empty, so a
# descendant-scanning bug there merges in nothing extra).
NESTED_INNER_MARKED_OUTER_NOT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:d>
    <m:dPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:dPr>
    <m:e>
      <m:sSup>
        <m:sSupPr><m:ctrlPr><w:del w:id="600" w:author="A" w:date="2026-01-01T00:00:00Z">
          <w:rPr/></w:del></m:ctrlPr></m:sSupPr>
        <m:e><m:r><w:del w:id="601" w:author="A" w:date="2026-01-01T00:00:00Z">
          <w:rPr/><m:t>x</m:t></w:del></m:r></m:e>
        <m:sup><m:r><w:del w:id="602" w:author="A" w:date="2026-01-01T00:00:00Z">
          <w:rPr/><m:t>2</m:t></w:del></m:r></m:sup>
      </m:sSup>
    </m:e>
  </m:d>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# m:m (matrix) -- a 1x1 matrix whose one cell is entirely w:del'd, ctrlPr
# unmarked -- the defect, under ACCEPT. Added after a review finding
# (Morrison-Lab/ai-config#3422 follow-up): the tag list initially omitted
# m:m even though m:mPr/m:ctrlPr follows the identical pattern as every
# other structure here.
ORPHANED_M_ACCEPT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:m>
    <m:mPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:mPr>
    <m:mr><m:e><m:r><w:del w:id="801" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>a</m:t></w:del></m:r></m:e></m:mr>
  </m:m>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# Same shape, mPr/ctrlPr correctly marked w:del -- must NOT be flagged.
CLEAN_M_ACCEPT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:m>
    <m:mPr><m:ctrlPr><w:del w:id="800" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/></w:del></m:ctrlPr></m:mPr>
    <m:mr><m:e><m:r><w:del w:id="801" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>a</m:t></w:del></m:r></m:e></m:mr>
  </m:m>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# The mirror case: matrix cell entirely w:ins'd, ctrlPr unmarked -- the
# defect, under REJECT.
ORPHANED_M_REJECT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:m>
    <m:mPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:mPr>
    <m:mr><m:e><m:r><w:ins w:id="811" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>b</m:t></w:ins></m:r></m:e></m:mr>
  </m:m>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# Same shape, mPr/ctrlPr correctly marked w:ins -- must NOT be flagged.
CLEAN_M_REJECT = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:m>
    <m:mPr><m:ctrlPr><w:ins w:id="810" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/></w:ins></m:ctrlPr></m:mPr>
    <m:mr><m:e><m:r><w:ins w:id="811" w:author="A" w:date="2026-01-01T00:00:00Z">
      <w:rPr/><m:t>b</m:t></w:ins></m:r></m:e></m:mr>
  </m:m>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)

# m:t gated out by an ANCESTOR w:del two levels up rather than its direct
# parent -- pins that text_survives() walks the whole parent chain rather
# than checking only the immediate wrapper. Not a claim about legal OOXML
# nesting, only about how far up the walk looks.
ANCESTOR_TWO_LEVELS_UP = (
    DOC_HEADER
    + f"""<w:p><m:oMath>
  <m:sSup>
    <m:sSupPr><m:ctrlPr><w:rPr/></m:ctrlPr></m:sSupPr>
    <m:e><w:del w:id="501" w:author="A" w:date="2026-01-01T00:00:00Z">
      <m:r><w:rPr/><m:t>x</m:t></m:r></w:del></m:e>
    <m:sup><w:del w:id="502" w:author="A" w:date="2026-01-01T00:00:00Z">
      <m:r><w:rPr/><m:t>2</m:t></m:r></w:del></m:sup>
  </m:sSup>
</m:oMath></w:p>
"""
    + DOC_FOOTER
)


with __import__("tempfile").TemporaryDirectory() as tmp:
    tmp_path = Path(tmp)

    # -- well-formedness ----------------------------------------------------
    good = make_docx(tmp_path, "good.docx", VALID_OMATH_DEL)
    rc, out = run_check([good])
    check("a well-formed, legally-nested document exits 0", rc == 0)
    check("clean report says so", "no findings" in out)
    check(
        "the run reports it actually examined something (not a vacuous pass)",
        "examined 1 part" in out and "element(s)" in out and "0 element(s)" not in out,
    )

    bad_xml = make_docx(tmp_path, "malformed.docx", MALFORMED_XML)
    rc, out = run_check([bad_xml])
    check("malformed XML is reported and fails the run", rc == 1)
    check("finding names the malformed-xml kind", "malformed-xml" in out)

    # -- marker-in-rpr --------------------------------------------------------
    bug = make_docx(tmp_path, "bug.docx", INVALID_MARKER_IN_RPR)
    rc, out = run_check([bug])
    check("w:ins as a non-pPr w:rPr child fails the run", rc == 1)
    check("finding names the marker-in-rpr kind", "marker-in-rpr" in out)

    legal = make_docx(tmp_path, "legal-para-mark.docx", LEGAL_PARA_MARK_INS)
    rc, out = run_check([legal])
    check(
        "w:ins inside w:pPr's own w:rPr (CT_ParaRPr) is NOT flagged",
        rc == 0 and "marker-in-rpr" not in out,
    )

    # -- duplicate ids --------------------------------------------------------
    dup = make_docx(tmp_path, "dup.docx", DUPLICATE_ID)
    rc, out = run_check([dup])
    check("a reused w:id across w:del/w:ins fails the run", rc == 1)
    check("finding names the duplicate-id kind", "duplicate-id" in out)

    unique_ids = make_docx(tmp_path, "unique.docx", VALID_OMATH_DEL)
    rc, out = run_check([unique_ids])
    check("a document with one revision id has no duplicate-id finding", "duplicate-id" not in out)

    # A range's two markers share one id (ai-config#5918).
    def ids_run(name, *markers):
        tags = "".join(f'<w:{tag} w:id="{wid}"/>' for tag, wid in markers)
        return run_check([make_docx(tmp_path, name, DOC_HEADER + f"<w:p>{tags}</w:p>" + DOC_FOOTER)])

    for kind in ("moveFrom", "moveTo", "customXmlIns", "customXmlDel"):
        rc, out = ids_run(f"range-{kind}.docx", (f"{kind}RangeStart", 7), (f"{kind}RangeEnd", 7))
        check(f"a {kind} range's end marker may repeat its start's id", rc == 0 and "] " not in out)
    for name, finding, *markers in (
        ("a second end marker", "duplicate-id",
         ("moveToRangeStart", 7), ("moveToRangeEnd", 7), ("moveToRangeEnd", 7)),
        ("an end marker of another kind", "duplicate-id", ("moveFromRangeStart", 7), ("moveToRangeEnd", 7)),
        ("a second range with a used id", "duplicate-id",
         ("moveToRangeStart", 7), ("moveToRangeEnd", 7), ("moveToRangeStart", 7)),
        ("another element with the range's id", "duplicate-id",
         ("moveToRangeStart", 7), ("ins", 7), ("moveToRangeEnd", 7)),
        ("an end marker with no start", "range-end-without-start", ("moveToRangeEnd", 7)),
    ):
        rc, out = ids_run("range-bad.docx", *markers)
        check(f"{name} is flagged once", rc == 1 and out.count("] ") == 1 and f"[{finding}]" in out)

    # -- dual w:rPr -------------------------------------------------------
    dual = make_docx(tmp_path, "dual.docx", DUAL_RPR)
    rc, out = run_check([dual])
    check("two sibling w:rPr children fails the run", rc == 1)
    check("finding names the dual-rpr kind", "dual-rpr" in out)

    single_rpr = make_docx(tmp_path, "single.docx", VALID_OMATH_DEL)
    rc, out = run_check([single_rpr])
    check("a single w:rPr child has no dual-rpr finding", "dual-rpr" not in out)

    # -- orphaned w:delText --------------------------------------------------
    orphan = make_docx(tmp_path, "orphan.docx", ORPHAN_DELTEXT)
    rc, out = run_check([orphan])
    check("a w:delText with no w:del ancestor fails the run", rc == 1)
    check("finding names the orphan-deltext kind", "orphan-deltext" in out)

    wrapped = make_docx(tmp_path, "wrapped.docx", WRAPPED_DELTEXT)
    rc, out = run_check([wrapped])
    check(
        "a w:delText correctly wrapped in w:del has no orphan-deltext finding",
        rc == 0 and "orphan-deltext" not in out,
    )

    # -- mc:Ignorable naming an undeclared prefix ----------------------------
    ignorable_bad = make_docx(tmp_path, "ignorable-bad.docx", UNDECLARED_IGNORABLE)
    rc, out = run_check([ignorable_bad])
    check("mc:Ignorable naming an undeclared prefix fails the run", rc == 1)
    check(
        "finding names the undeclared-ignorable-prefix kind",
        "undeclared-ignorable-prefix" in out,
    )
    check(
        "the finding names the actual missing prefixes, not just w14",
        "'w15'" in out and "'wp14'" in out,
    )

    ignorable_good = make_docx(tmp_path, "ignorable-good.docx", DECLARED_IGNORABLE)
    rc, out = run_check([ignorable_good])
    check(
        "mc:Ignorable whose prefixes are all declared has no finding",
        rc == 0 and "undeclared-ignorable-prefix" not in out,
    )

    # -- reference-based nesting-triple check --------------------------------
    reference = make_docx(tmp_path, "reference.docx", REFERENCE_CLEAN)
    novel = make_docx(tmp_path, "novel.docx", NOVEL_STRUCTURE)
    rc, out = run_check([novel], reference=reference)
    check(
        "a nesting shape absent from the reference fails the run "
        "even though no hard-coded check names it",
        rc == 1 and "novel-nesting" in out,
    )

    same_shape = make_docx(tmp_path, "same-shape.docx", VALID_OMATH_DEL)
    rc, out = run_check([same_shape], reference=reference)
    check(
        "identical structure to the reference produces no novel-nesting finding",
        "novel-nesting" not in out,
    )

    # -- multiple documents in one invocation --------------------------------
    rc, out = run_check([good, bug])
    check(
        "one bad document among several fails the whole run",
        rc == 1 and "marker-in-rpr" in out and out.count("==") >= 4,
    )

    # -- a missing/non-zip path is a hard error, not a silent pass -----------
    rc, out = run_check([tmp_path / "does-not-exist.docx"])
    check("a missing file is reported as an error and fails the run", rc == 1)
    check("the error names the problem rather than reporting clean", "ERROR" in out)

    # A directory raises IsADirectoryError, which is an OSError and not a
    # FileNotFoundError, so a narrower except clause lets it escape as a
    # traceback -- which reads as the checker being broken rather than as the
    # path being wrong.
    rc, out = run_check([tmp_path])
    check("a directory is reported as an error rather than raising", rc == 1)
    check("the directory error is the checker's own message", "ERROR" in out)

    # A zip with no XML parts is the vacuous pass the stats line exists to
    # expose: without this, "examined 0 parts ... no findings" exits 0, which
    # is what every caller actually consumes.
    hollow = tmp_path / "hollow.docx"
    with zipfile.ZipFile(hollow, "w") as z:
        z.writestr("word/media/image1.png", b"not xml")
    rc, out = run_check([hollow])
    check("a package with no XML parts is a finding, not a clean pass", rc == 1)
    check("the finding says nothing was examined", "nothing-examined" in out)

    # The same gap on the --reference side is worse than a silent pass: an
    # empty reference makes every triple in the document under test read as
    # absent from it, burying a real finding under false ones.
    rc, out = run_check([good], reference=hollow)
    check("an empty reference is refused rather than used as ground truth", rc == 1)
    check(
        "the empty-reference error says the reference is unusable",
        "not usable as ground truth" in out and "novel-nesting" not in out,
    )

    # -- the nesting diff compares namespaces, not just local names ----------
    ns_novel = make_docx(tmp_path, "ns-novel.docx", NAMESPACE_ONLY_NOVELTY)
    rc, out = run_check([ns_novel], reference=reference)
    check(
        "a shape differing from the reference only by namespace is novel",
        "novel-nesting" in out and rc == 1,
    )
    check(
        "the novel-nesting finding names the namespace prefix, not a bare local name",
        "<w:r>" in out or "<m:oMath>" in out,
    )

    # -- orphaned math structures ---------------------------------------------
    orphaned_ssup = make_docx(tmp_path, "orphaned-ssup.docx", ORPHANED_SSUP_ACCEPT)
    rc, out = run_check([orphaned_ssup])
    check(
        "an m:sSup fully w:del'd with an unmarked ctrlPr fails the run",
        rc == 1,
    )
    check(
        "finding names the orphaned-math kind and the sSup tag",
        "orphaned-math" in out and "m:sSup" in out,
    )
    check(
        "the finding names the accept direction, not reject",
        "under accept" in out and "under reject" not in out,
    )
    check(
        "the run reports math zones and structures examined",
        "1 math zone" in out and "1 math structure" in out,
    )

    clean_ssup = make_docx(tmp_path, "clean-ssup.docx", CLEAN_SSUP_ACCEPT)
    rc, out = run_check([clean_ssup])
    check(
        "an m:sSup fully w:del'd WITH a matching w:del ctrlPr is not flagged",
        rc == 0 and "orphaned-math" not in out,
    )

    orphaned_ssub = make_docx(tmp_path, "orphaned-ssub.docx", ORPHANED_SSUB_REJECT)
    rc, out = run_check([orphaned_ssub])
    check(
        "an m:sSub fully w:ins'd with an unmarked ctrlPr fails the run",
        rc == 1,
    )
    check(
        "finding names the orphaned-math kind and the sSub tag",
        "orphaned-math" in out and "m:sSub" in out,
    )
    check(
        "the finding names the reject direction, not accept",
        "under reject" in out and "under accept" not in out,
    )

    clean_ssub = make_docx(tmp_path, "clean-ssub.docx", CLEAN_SSUB_REJECT)
    rc, out = run_check([clean_ssub])
    check(
        "an m:sSub fully w:ins'd WITH a matching w:ins ctrlPr is not flagged",
        rc == 0 and "orphaned-math" not in out,
    )

    blank_ssup = make_docx(tmp_path, "blank-ssup.docx", BLANK_SSUP)
    rc, out = run_check([blank_ssup])
    check(
        "a structure with no m:t at all is clean (a blank placeholder, not a defect)",
        rc == 0 and "orphaned-math" not in out,
    )
    check(
        "the blank structure is still reported, as an informational note",
        "blank-math" in out and "m:sSup" in out,
    )

    partial = make_docx(tmp_path, "partial.docx", PARTIAL_SURVIVAL_SSUP)
    rc, out = run_check([partial])
    check(
        "a structure where SOME text survives accept is not flagged",
        rc == 0 and "orphaned-math" not in out,
    )

    nested = make_docx(tmp_path, "nested.docx", NESTED_OUTER_MARKED_INNER_NOT)
    rc, out = run_check([nested])
    check(
        "a nested structure's OWN unmarked ctrlPr is flagged even though "
        "its marked outer wrapper is not",
        rc == 1 and "orphaned-math" in out,
    )
    check(
        "the finding names the inner sSup, not the correctly-marked outer m:d",
        "m:sSup" in out,
    )
    # The outer m:d is correctly marked, so it alone must not produce a
    # second finding -- count the occurrences of the kind marker rather
    # than assuming "at least one" is "exactly the inner one".
    check(
        "only the inner structure is flagged, not the outer m:d as well",
        out.count("[orphaned-math]") == 1,
    )

    orphaned_m_accept = make_docx(tmp_path, "orphaned-m-accept.docx", ORPHANED_M_ACCEPT)
    rc, out = run_check([orphaned_m_accept])
    check(
        "an m:m (matrix) fully w:del'd with an unmarked ctrlPr fails the run",
        rc == 1 and "orphaned-math" in out and "m:m" in out,
    )
    check(
        "the matrix finding names the accept direction, not reject",
        "under accept" in out and "under reject" not in out,
    )

    clean_m_accept = make_docx(tmp_path, "clean-m-accept.docx", CLEAN_M_ACCEPT)
    rc, out = run_check([clean_m_accept])
    check(
        "an m:m fully w:del'd WITH a matching w:del ctrlPr is not flagged",
        rc == 0 and "orphaned-math" not in out,
    )

    orphaned_m_reject = make_docx(tmp_path, "orphaned-m-reject.docx", ORPHANED_M_REJECT)
    rc, out = run_check([orphaned_m_reject])
    check(
        "an m:m fully w:ins'd with an unmarked ctrlPr fails the run",
        rc == 1 and "orphaned-math" in out and "m:m" in out,
    )
    check(
        "the matrix finding names the reject direction, not accept",
        "under reject" in out and "under accept" not in out,
    )

    clean_m_reject = make_docx(tmp_path, "clean-m-reject.docx", CLEAN_M_REJECT)
    rc, out = run_check([clean_m_reject])
    check(
        "an m:m fully w:ins'd WITH a matching w:ins ctrlPr is not flagged",
        rc == 0 and "orphaned-math" not in out,
    )

    nested2 = make_docx(tmp_path, "nested2.docx", NESTED_INNER_MARKED_OUTER_NOT)
    rc, out = run_check([nested2])
    check(
        "an unmarked OUTER structure is flagged even though its marked "
        "inner descendant is not -- an inner mark must not excuse an "
        "outer structure that never carried its own",
        rc == 1 and "orphaned-math" in out,
    )
    check(
        "the finding names the outer m:d, not the correctly-marked inner sSup",
        "<m:d>" in out,
    )
    check(
        "only the outer structure is flagged, not the inner sSup as well",
        out.count("[orphaned-math]") == 1,
    )

    ancestor = make_docx(tmp_path, "ancestor.docx", ANCESTOR_TWO_LEVELS_UP)
    rc, out = run_check([ancestor])
    check(
        "text gated by a w:del two levels above m:t (not the direct parent) "
        "is still read as gone, so the unmarked ctrlPr is flagged",
        rc == 1 and "orphaned-math" in out,
    )


    # -- display equations missing their surrounding w:br (#3438) -------------
    # memories/office-open-xml.md: m:oMathPara alone does not put an equation
    # on its own line when prose shares its w:p. A w:r ending in <w:br/>
    # before it, and an m:r ending in <w:br/> closing its m:oMath, do.
    def para(inner):
        return DOC_HEADER + f"<w:p>{inner}</w:p>\n" + DOC_FOOTER

    PROSE_BEFORE = "<w:r><w:t>The model is</w:t></w:r>"
    PROSE_AFTER = "<w:r><w:t>where x is the input.</w:t></w:r>"
    BR_RUN = "<w:r><w:br/></w:r>"
    BODY = "<m:r><m:t>y=x</m:t></m:r>"
    CLOSE_BR = "<m:r><w:br/></m:r>"

    def omp(close_break=True):
        return f"<m:oMathPara><m:oMath>{BODY}{CLOSE_BR if close_break else ''}</m:oMath></m:oMathPara>"

    def breaks_run(name, inner):
        return run_check([make_docx(tmp_path, name, para(inner))])

    # Negative control first: both breaks missing, prose on both sides.
    rc, out = breaks_run("eq-no-breaks.docx", PROSE_BEFORE + omp(close_break=False) + PROSE_AFTER)
    check("display equation with neither break, prose on both sides, fails the run", rc == 1)
    check(
        "both sides are reported, as two findings for one equation",
        out.count("[display-equation-break]") == 2,
    )
    check(
        "the stats line counts equations and defective equations separately",
        "1 display equation(s) (1 missing a line break)" in out,
    )

    rc, out = breaks_run("eq-no-before.docx", PROSE_BEFORE + omp() + PROSE_AFTER)
    check(
        "missing only the break before is reported as the before side",
        rc == 1 and out.count("[display-equation-break]") == 1 and "content before it" in out,
    )

    rc, out = breaks_run("eq-no-after.docx", PROSE_BEFORE + BR_RUN + omp(close_break=False) + PROSE_AFTER)
    check(
        "missing only the closing break is reported as the after side",
        rc == 1 and out.count("[display-equation-break]") == 1 and "content after it" in out,
    )

    rc, out = breaks_run("eq-both-breaks.docx", PROSE_BEFORE + BR_RUN + omp() + PROSE_AFTER)
    check(
        "an equation with both breaks is clean",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run("eq-alone.docx", "<w:pPr/>" + omp(close_break=False))
    check(
        "an equation alone in its paragraph needs no break (Word's own layout)",
        rc == 0 and "display-equation-break" not in out,
    )
    check("the alone equation is still counted as examined", "1 display equation(s) (0 missing" in out)

    rc, out = breaks_run(
        "eq-prose-only-before.docx", PROSE_BEFORE + BR_RUN + omp(close_break=False)
    )
    check(
        "with no content after the equation, a missing closing break is not required",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-break-in-prose-run.docx",
        "<w:r><w:t>The model is</w:t><w:br/></w:r>" + omp(close_break=False),
    )
    check(
        "a prose run that itself ends in <w:br/> supplies the break before",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-commented.docx",
        PROSE_BEFORE
        + BR_RUN
        + '<w:commentRangeStart w:id="1"/><w:bookmarkStart w:id="2" w:name="eq"/>'
        + omp()
        + '<w:bookmarkEnd w:id="2"/><w:commentRangeEnd w:id="1"/>'
        + PROSE_AFTER,
    )
    check(
        "comment ranges and bookmarks between the break and the equation are transparent",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-tracked-break.docx",
        PROSE_BEFORE
        + '<w:ins w:id="5" w:author="A" w:date="2026-01-01T00:00:00Z">'
        + BR_RUN
        + "</w:ins>"
        + omp()
        + PROSE_AFTER,
    )
    check(
        "a break run inside a tracked insertion still counts as the break before",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-following-break.docx",
        PROSE_BEFORE + BR_RUN + omp(close_break=False) + "<w:r><w:br/><w:t>where</w:t></w:r>",
    )
    check(
        "a following run that starts with <w:br/> supplies the break after",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-empty-run-before.docx", PROSE_BEFORE + BR_RUN + "<w:r><w:rPr/></w:r>" + omp()
    )
    check(
        "an empty run (properties only) between the break and the equation is transparent",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-break-not-last.docx", "<w:r><w:br/><w:t>The model is</w:t></w:r>" + omp()
    )
    check(
        "a run whose break comes before its text does not supply the break before",
        rc == 1 and "content before it" in out,
    )

    INS = '<w:ins w:id="1" w:author="a" w:date="2026-01-01T00:00:00Z">{}</w:ins>'
    DEL = '<w:del w:id="2" w:author="a" w:date="2026-01-01T00:00:00Z">{}</w:del>'

    rc, out = breaks_run(
        "eq-inserted.docx", PROSE_BEFORE + INS.format(omp(close_break=False)) + PROSE_AFTER
    )
    check(
        "an equation inside a tracked insertion is checked",
        rc == 1 and "1 display equation(s) (1 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-inserted-broken.docx",
        PROSE_BEFORE + BR_RUN + INS.format(omp()) + PROSE_AFTER,
    )
    check(
        "an inserted equation with both breaks passes",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-deleted.docx", PROSE_BEFORE + DEL.format(omp(close_break=False)) + PROSE_AFTER
    )
    check(
        "an equation inside a deletion is not checked",
        rc == 0 and "0 display equation(s)" in out,
    )

    deleted_prose = DEL.format("<w:r><w:delText>The model is</w:delText></w:r>")
    rc, out = breaks_run("eq-deleted-prose.docx", deleted_prose + omp(close_break=False))
    check(
        "deleted prose beside an equation demands no break",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    deleted_break = DEL.format(BR_RUN)
    rc, out = breaks_run("eq-deleted-break.docx", PROSE_BEFORE + deleted_break + omp())
    check(
        "a deleted break does not supply the break before",
        rc == 1 and "content before it" in out,
    )

    sdt = "<w:sdt><w:sdtPr/><w:sdtContent>{}</w:sdtContent></w:sdt>"
    rc, out = breaks_run(
        "eq-sdt-break.docx",
        sdt.format("<w:r><w:t>The model is</w:t><w:br/></w:r>") + omp(),
    )
    check(
        "a break inside a content control supplies the break before",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-cr.docx", "<w:r><w:t>The model is</w:t><w:cr/></w:r>" + omp()
    )
    check(
        "a w:cr supplies the break before, as w:br does",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-hyperlink-break.docx",
        '<w:hyperlink w:anchor="eq"><w:r><w:t>The model is</w:t><w:br/></w:r></w:hyperlink>'
        + omp(),
    )
    check(
        "a break inside a hyperlink supplies the break before",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-fldsimple-break.docx",
        '<w:fldSimple w:instr="REF eq"><w:r><w:t>The model is</w:t><w:br/></w:r></w:fldSimple>'
        + omp(),
    )
    check(
        "a break inside a simple field's result supplies the break before",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-deleted-prose-after.docx",
        PROSE_BEFORE
        + BR_RUN
        + omp(close_break=False)
        + DEL.format("<w:r><w:delText>where x is the input.</w:delText></w:r>"),
    )
    check(
        "deleted prose after an equation demands no closing break",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-comment-anchor-after.docx",
        PROSE_BEFORE
        + BR_RUN
        + omp(close_break=False)
        + '<w:r><w:rPr/><w:commentReference w:id="1"/></w:r>'
        + "<w:r><w:lastRenderedPageBreak/></w:r>",
    )
    check(
        "a run holding only a comment anchor or a cached page break is not prose",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-customxml-range.docx",
        PROSE_BEFORE
        + BR_RUN
        + '<w:customXmlInsRangeStart w:id="7" w:author="a"/>'
        + '<w:customXmlInsRangeEnd w:id="7"/>'
        + omp(),
    )
    check(
        "custom-XML change-tracking range markers are transparent",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-two-equations.docx",
        PROSE_BEFORE + BR_RUN + omp() + omp() + PROSE_AFTER,
    )
    check(
        "a display equation that closes with a break starts the next on a new line",
        rc == 0 and "2 display equation(s) (0 missing a line break)" in out,
    )
    rc, out = breaks_run(
        "eq-two-equations-unbroken.docx",
        PROSE_BEFORE + BR_RUN + omp(close_break=False) + omp() + PROSE_AFTER,
    )
    check(
        "an earlier equation with no closing break leaves the next one unbroken",
        rc == 1 and "content before it" in out,
    )

    rc, out = breaks_run(
        "eq-container-props.docx",
        PROSE_BEFORE
        + BR_RUN
        + "<w:customXml><w:customXmlPr/></w:customXml>"
        + "<w:smartTag><w:smartTagPr/></w:smartTag>"
        + omp(),
    )
    check(
        "smart-tag and custom-XML properties are transparent",
        rc == 0 and "1 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-empty-omath.docx",
        PROSE_BEFORE + BR_RUN + "<m:oMathPara><m:oMath/></m:oMathPara>" + PROSE_AFTER,
    )
    check(
        "an empty m:oMath supplies no closing break",
        rc == 1 and "content after it" in out,
    )

    INS_OPEN = '<w:ins w:id="7" w:author="A" w:date="2026-01-01T00:00:00Z">'
    DEL_OPEN = '<w:del w:id="8" w:author="A" w:date="2026-01-01T00:00:00Z">'
    rc, out = breaks_run(
        "eq-closing-break-inserted.docx",
        PROSE_BEFORE + BR_RUN
        + f"<m:oMathPara><m:oMath>{BODY}{INS_OPEN}{CLOSE_BR}</w:ins></m:oMath></m:oMathPara>"
        + PROSE_AFTER,
    )
    check(
        "a closing break inside a tracked insertion in the m:oMath counts",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-closing-break-then-deleted.docx",
        PROSE_BEFORE + BR_RUN
        + f"<m:oMathPara><m:oMath>{BODY}{CLOSE_BR}{DEL_OPEN}<m:r><m:t>z</m:t></m:r></w:del>"
        + "</m:oMath></m:oMathPara>"
        + PROSE_AFTER,
    )
    check(
        "deleted math after the closing break does not hide the break",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-closing-break-deleted.docx",
        PROSE_BEFORE + BR_RUN
        + f"<m:oMathPara><m:oMath>{BODY}{DEL_OPEN}{CLOSE_BR}</w:del></m:oMath></m:oMathPara>"
        + PROSE_AFTER,
    )
    check(
        "a deleted closing break supplies no break",
        rc == 1 and "content after it" in out,
    )

    rc, out = breaks_run(
        "eq-empty-text-run-before.docx",
        PROSE_BEFORE + BR_RUN + "<w:r><w:t></w:t></w:r>" + omp() + PROSE_AFTER,
    )
    check(
        "a run holding only an empty w:t between the break and the equation is transparent",
        rc == 0 and "display-equation-break" not in out,
    )

    rc, out = breaks_run(
        "eq-after-closed-equation.docx",
        PROSE_BEFORE + BR_RUN + omp() + omp() + PROSE_AFTER,
    )
    check(
        "an earlier equation that closes with a break supplies the break before",
        rc == 0 and "2 display equation(s) (0 missing a line break)" in out,
    )

    rc, out = breaks_run(
        "eq-after-open-equation.docx",
        PROSE_BEFORE + BR_RUN + omp(close_break=False) + omp() + PROSE_AFTER,
    )
    check(
        "the before-side message names the earlier-equation form",
        rc == 1 and "earlier m:oMathPara that closes" in out,
    )

print(f"\n{passes} passed, {failures} failed")
sys.exit(0 if failures == 0 else 1)

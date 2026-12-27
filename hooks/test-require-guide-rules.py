#!/usr/bin/env python3
"""Tests for require-guide-rules.py (the psc and pdv read-before-edit gate)."""
import json
import os
import re
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "require-guide-rules.py")
PSC = [("Read", {"file_path": "/home/u/psc/chapters/coding-style/_naming.qmd"}),
       ("Read", {"file_path": "/home/u/psc/chapters/coding-practices/_testing.qmd"})]
PSC_STUBS = [("Read", {"file_path": "/home/u/psc/chapters/coding-style.qmd"}),
             ("Read", {"file_path": "/home/u/psc/chapters/coding-practices.qmd"})]
PSC_WINDOWS = [("Read", {"file_path": "C:\\Users\\u\\psc\\chapters\\" + name})
               for name in ("coding-style\\_naming.qmd", "coding-practices\\_testing.qmd")]
PDV = [("Read", {"file_path": "/home/u/pdv/chapters/colors.qmd"}),
       ("Read", {"file_path": "/home/u/pdv/chapters/interactive-figures.qmd"}),
       ("Read", {"file_path": "/home/u/pdv/chapters/legends.qmd"})]
fails = []


def subagent(reads, sidechain=True):
    """A parent transcript with no reads, and the reads in its subagent `a1`'s own file."""
    root = tempfile.mkdtemp()
    parent = os.path.join(root, "s1.jsonl")
    open(parent, "w", encoding="utf-8").close()
    os.makedirs(os.path.join(root, "s1", "subagents"))
    with open(os.path.join(root, "s1", "subagents", "agent-a1.jsonl"), "w", encoding="utf-8") as fh:
        for name, inp in reads:
            fh.write(json.dumps({"isSidechain": sidechain, "agentId": "a1", "message": {"content": [
                {"type": "tool_use", "name": name, "input": inp}]}}) + "\n")
    return parent


def run(payload, raw=None):
    proc = subprocess.run(
        [sys.executable, HOOK], input=raw if raw is not None else json.dumps(payload),
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def transcript(reads):
    f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    for name, inp in reads:
        f.write(json.dumps({"message": {"content": [
            {"type": "tool_use", "name": name, "input": inp}]}}) + "\n")
    f.close()
    return f.name


def edit(path, reads, text="", tool="Edit"):
    key = "content" if tool == "Write" else "new_string"
    return {"tool_name": tool, "tool_input": {"file_path": path, key: text},
            "transcript_path": transcript(reads)}


def reason(out):
    return out["hookSpecificOutput"]["permissionDecisionReason"] if out else ""


def check(label, cond):
    if not cond:
        fails.append(label)


R_CHUNK = "```{r}\nx <- 1\n```\n"
OJS_FIG = "::: {#fig-a}\n```{ojs}\nPlot.plot({})\n```\n:::\n"

# psc
check("R file denied with no reads", "psc/" in reason(run(edit("/repo/R/f.R", []))))
own = {**edit("/repo/R/f.R", []), "transcript_path": subagent(PSC)}
check("a subagent's own reads count for it (ai-config#6352)", run({**own, "agent_id": "a1"}) is None)
check("another agent's reads do not", run({**own, "agent_id": "a2"}) is not None)
check("a subagent's reads do not count for the main session", run(own) is not None)
check("py file denied", run(edit("/repo/tools/a.py", [])) is not None)
check("jl file denied", run(edit("/repo/src/a.jl", [])) is not None)
check("R file allowed after psc reads", run(edit("/repo/R/f.R", PSC)) is None)
check("R file allowed after psc reads by Windows paths", run(edit("/repo/R/f.R", PSC_WINDOWS)) is None)
stub_only = reason(run(edit("/repo/R/f.R", PSC_STUBS)))
check("reading only psc's include-line stubs is denied (ai-config#6825)",
      "psc/coding-style.qmd" in stub_only and "psc/coding-practices.qmd" in stub_only)
check("the deny reason says why a stub does not count", "holds only include lines" in stub_only)
check("a stub read beside its subfiles counts",
      run(edit("/repo/R/f.R", PSC_STUBS + PSC)) is None)
check("partial psc read names the missing chapter",
      "coding-practices" in reason(run(edit("/repo/R/f.R", PSC[:1]))))
check("qmd with an R chunk denied", "psc/" in reason(run(edit("/repo/chapters/a.qmd", [], R_CHUNK))))
check("qmd prose only ignored", run(edit("/repo/chapters/a.qmd", [], "Some prose.\n")) is None)
urls = [("WebFetch", {"url": "https://morrison-lab.github.io/psc/chapters/%s.html" % n})
        for n in ("coding-style", "coding-practices")]
check("WebFetch reads discharge", run(edit("/repo/R/f.R", urls)) is None)
bash = [("Bash", {"command": "cat /home/u/psc/chapters/%s/*.qmd" % n})
        for n in ("coding-style", "coding-practices")]
check("Bash cat reads discharge", run(edit("/repo/R/f.R", bash)) is None)
ls = [("Bash", {"command": "ls /home/u/psc/chapters/%s/" % n})
      for n in ("coding-style", "coding-practices")]
check("Bash ls does not discharge", run(edit("/repo/R/f.R", ls)) is not None)
RAW = " -H 'Accept: application/vnd.github.raw'"


def gh_api(tail):
    """A `gh api` call on each psc chapter's folder, ending in `tail` (ai-config#6595)."""
    return [("Bash", {"command": "gh api repos/Morrison-Lab/psc/contents/chapters/%s%s" % (n, tail)})
            for n in ("coding-style", "coding-practices")]


check("a gh api call that prints a chapter file discharges",
      run(edit("/repo/R/f.R", gh_api("/naming.qmd" + RAW))) is None)
check("its error output may be merged",
      run(edit("/repo/R/f.R", gh_api("/naming.qmd" + RAW + " 2>&1"))) is None)
check("its error output may be dropped, and the call may continue on a second line",
      run(edit("/repo/R/f.R", gh_api("/naming.qmd \\\n " + RAW + " 2>/dev/null"))) is None)
check("a gh api call with --silent does not discharge",
      run(edit("/repo/R/f.R", gh_api("/naming.qmd --silent" + RAW))) is not None)
check("a gh api call piped onward does not discharge",
      run(edit("/repo/R/f.R", gh_api("/naming.qmd" + RAW + " | wc -c"))) is not None)
captured = [("Bash", {"command": "x=$(" + call["command"] + ")"}) for _, call in gh_api("/naming.qmd" + RAW)]
check("a gh api call captured in a variable does not discharge",
      run(edit("/repo/R/f.R", captured)) is not None)
mixed = [("Bash", {"command": " && ".join(
    "gh api repos/Morrison-Lab/pdv/contents/chapters/%s.qmd%s" % pair for pair in (
        ("colors", RAW), ("legends", " --jq .sha"), ("interactive-figures", " --jq .sha")))})]
mixed_missing = reason(run(edit("/repo/chapters/a.qmd", mixed, OJS_FIG)))
check("only the chapter a gh api call prints counts, not others named beside it",
      "pdv/colors.qmd" not in mixed_missing and "pdv/legends.qmd" in mixed_missing)
check("a gh api listing does not discharge",
      run(edit("/repo/R/f.R", gh_api(" --jq '.[].name'"))) is not None)
check("a gh api call without the raw media type does not discharge",
      run(edit("/repo/R/f.R", gh_api("/naming.qmd --jq .sha"))) is not None)
check("a gh api call that saves the file does not discharge",
      run(edit("/repo/R/f.R", gh_api("/naming.qmd" + RAW + " > /tmp/x.qmd"))) is not None)
check("the deny reason gives the command that prints a psc file",
      "`gh api repos/Morrison-Lab/psc/contents/chapters/coding-style/<file>.qmd" + RAW + "`"
      in reason(run(edit("/repo/R/f.R", []))))
pdv_commands = [("Bash", {"command": c}) for c in re.findall(
    r"With no checkout: `([^`]+)`", reason(run(edit("/repo/chapters/a.qmd", [], OJS_FIG))))]
check("the pdv commands in the deny reason discharge the gate as written",
      len(pdv_commands) == 3 and run(edit("/repo/chapters/a.qmd", pdv_commands, OJS_FIG)) is None)
check("non-psc read does not count",
      run(edit("/repo/R/f.R", [("Read", {"file_path": "/x/coding-style/_a.qmd"}),
                               ("Read", {"file_path": "/x/coding-practices/_a.qmd"})])) is not None)

# pdv
check("fig-named qmd denied", "pdv/" in reason(run(edit("/repo/chapters/_subfiles/x/_fig-a.qmd", []))))
check("figure div with ojs denied", "pdv/" in reason(run(edit("/repo/chapters/a.qmd", [], OJS_FIG))))
check("figure allowed after pdv reads", run(edit("/repo/chapters/a.qmd", PDV, OJS_FIG)) is None)
check("ggplot in an R chunk needs both guides",
      all(g in reason(run(edit("/repo/chapters/a.qmd", [], "```{r}\nggplot(d)\n```\n")))
          for g in ("psc/", "pdv/")))
check("ggplot needs only psc after pdv reads",
      "pdv/" not in reason(run(edit("/repo/chapters/a.qmd", PDV, "```{r}\nggplot(d)\n```\n"))))
OLD_VDS = [("Read", {"file_path": p["file_path"].replace("/pdv/", "/vds/")}) for _, p in PDV]
check("reads under the old vds name still discharge",
      run(edit("/repo/chapters/a.qmd", OLD_VDS, OJS_FIG)) is None)
check("reads of the old vds site still discharge",
      run(edit("/repo/chapters/a.qmd",
               [("WebFetch", {"url": "https://morrison-lab.github.io/vds/chapters/" + c + ".html"})
                for c in ("colors", "interactive-figures", "legends")], OJS_FIG)) is None)
check("both read allows", run(edit("/repo/chapters/a.qmd", PSC + PDV, "```{r}\nggplot(d)\n```\n")) is None)

# exemptions and fail-open
check("memories/ exempt", run(edit("/repo/memories/a.py", [])) is None)
check("shared/ exempt", run(edit("/repo/shared/x/_fig-a.qmd", [])) is None)
check("hook test file exempt", run(edit("/repo/hooks/test-x.py", [])) is None)
check("Read tool ignored", run({"tool_name": "Read", "tool_input": {"file_path": "/repo/R/f.R"},
                                "transcript_path": transcript([])}) is None)
check("Write denied", run(edit("/repo/R/f.R", [], "x <- 1\n", "Write")) is not None)
check("missing transcript fails open",
      run({"tool_name": "Edit", "tool_input": {"file_path": "/repo/R/f.R"},
           "transcript_path": "/nonexistent"}) is None)
check("malformed payload fails open", run(None, raw="not json") is None)

if fails:
    print("FAIL:", *fails, sep="\n  ")
    sys.exit(1)
print("ok")

#!/usr/bin/env python3
"""Self-test for no-unlinked-ci-job-mention.py: each case pins one guard."""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

path = pathlib.Path(__file__).with_name("no-unlinked-ci-job-mention.py")
spec = importlib.util.spec_from_file_location("hook", path)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

RUN = "https://github.com/O/R/actions/runs/49732435470/job/153201475054"
CASES = [
    # The 2026-12-15 reply that prompted the rule.
    ("The PR is clean except for one `validate` job that is just finishing.", True),
    (f"The PR is clean except for [validate]({RUN}), which is just finishing.", False),
    (f"Waiting on the `validate` job: {RUN}", False),
    ("Two check runs are still in progress.", True),
    ("The workflow run failed on lint.", True),
    ("The `lint-markdown` check failed.", True),
    # A named job needs its own page, not the PR's list of checks.
    ("The `lint-markdown` check failed: https://github.com/O/R/pull/5/checks", True),
    ("The `lint-markdown` check failed: https://github.com/O/R/pull/5/checks?check_run_id=9", False),
    ("The lint-markdown check failed.", True),
    ("CI jobs are queued.", True),
    ("CI jobs are queued: https://github.com/O/R/pull/5/checks", False),
    ("All checks passed.", True),
    ("Two checks are pending; see https://github.com/O/R/commit/abc123/checks", False),
    ("The job is still running.", True),
    # Not a CI job.
    ("Nice job on that fix.", False),
    ("I started a background job to render.", False),
    ("The scheduled job fires at 08:22 PT.", False),
    ("`a` runs fine.", False),
    ("The next check is at 10:17 PM.", False),
    ("I did a quick check of the file.", False),
    ("Let me do a sanity check.", False),
    ("The type check passed.", False),
    ("One validate job is finishing.", True),
    # Only a github.com run or checks page counts.
    ("See https://example.com/runs/3: the job failed.", True),
    ("See https://example.com/actions/runs/3: the `build` job failed.", True),
    # A cluster batch job is not a CI job (ai-config#7782), unless a CI word is near.
    ("I raised the setup job's time limit to an hour, because setup on shiva took 24 minutes.", False),
    ("Slurm started the `fit` job.", False),
    ("I ran `sbatch fit.sh`, and the job is waiting.", False),
    ("The setup job failed in CI.", True),
    ("The setup job failed in CI on shiva.", True),
    ("The Slurm workflow's `setup` job failed.", True),
    ("I ran it on shiva.\n\nThe `validate` job failed.", True),
    ("I raised the setup job's time limit to an hour.", True),
    ("The setup job on Condor took 24 minutes.", False),
    # A link's address is not a CI word.
    ("The setup job on shiva took 24 minutes ([script](https://github.com/O/R/blob/main/s.sh)).", False),
    ("The checks ran on shiva and the setup job failed.", True),
    ("The setup job from Actions ran on shiva.", True),
    ("GitHub shows the setup job on shiva as red.", True),
    ("GitLab shows the setup job on shiva as red.", True),
    ("The setup job for my PR ran on shiva.", True),
    ("The setup job for my pull request ran on shiva.", True),
    # A PR link alone does not say which job.
    ("The `build` job on [#12](https://github.com/O/R/pull/12) is red.", True),
    # A link in another paragraph does not cover this one.
    (f"The `validate` job is running.\n\nSee [run]({RUN}).", True),
    # A list item is its own unit.
    (f"- [validate]({RUN}) passed\n- the `build` job failed", True),
    # Fenced code is ignored.
    ("```\nthe validate job\n```", False),
    # No CI mention at all.
    ("CI is green and the review is clean.", False),
    ("I ran the checker and it reports fully clean.", False),
    ("The check passed locally.", False),
    # ai-config#6913: a hook has no run to link.
    ("It tripped the Model-fit check.", False),
    ("It tripped the require-model-choice check.", False),
    ("It tripped the `require-model-choice.py` check.", False),
    ("The `no-such-hook` check is running.", True),
    ("The no-such-hook check is running.", True),
    ("The Model-fit check passed, but the lint-markdown check failed.", True),
    ("The Model-fit job failed.", True),
    ("I'll check the PR at 10:17 PM.", False),
]

failed = 0
for text, expect_block in CASES:
    got = hook.unlinked_mention(text) is not None
    if got != expect_block:
        failed += 1
        print(f"FAIL expect_block={expect_block}: {text!r}")


def run(payload, env=None):
    proc = subprocess.run([sys.executable, str(path)], input=json.dumps(payload),
                          capture_output=True, text=True,
                          env=dict(os.environ, **(env or {})))
    return proc.stdout


# End to end: a reply tool denies, another tool and the override pass.
BAD = {"tool_name": "mcp__hearthbot__post_message",
       "tool_input": {"text": "Waiting on one `validate` job."}}
checks = [
    ("reply tool denies", '"deny"' in run(BAD)),
    ("other tool passes", run({"tool_name": "Bash", "tool_input": {"command": "echo job"}}) == ""),
    ("override passes", run(BAD, {"ALLOW_UNLINKED_CI_MENTION": "1"}) == ""),
    ("bad json passes", subprocess.run([sys.executable, str(path)], input="{",
                                       capture_output=True, text=True).stdout == ""),
]
for name, ok in checks:
    if not ok:
        failed += 1
        print(f"FAIL {name}")

total = len(CASES) + len(checks)
print(f"{total - failed}/{total} passed")
sys.exit(1 if failed else 0)

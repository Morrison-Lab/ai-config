"""Set up the environment in which child processes run git.

Shared by scripts/run-local-validation.py, scripts/test_hooks.py and the
hooks/test-*.py suites that run git, so all of them hand over git config, and
withhold the caller's repository, one way.
"""
import os
import tempfile
from typing import Dict

GIT_LOCATION_VARS = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE", "GIT_PREFIX",
)
# What a caller's `git -c`, `git --literal-pathspecs` and the like hand down:
# they change what a fixture's git reads or matches, not which repository.
# GIT_CONFIG names the one file `git config` reads and writes.
GIT_BEHAVIOR_VARS = (
    "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_LITERAL_PATHSPECS",
    "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS",
)


def drop_caller_checkout(env: Dict[str, str], scratch: str) -> None:
    """Remove what would lead a child's git back to the caller's checkout.

    A test that really ran `cd - && git commit -am "fix"` went to the
    inherited OLDPWD, the caller's checkout, and committed its dirty tree
    there (ai-config#6556, #6363). OLDPWD points at scratch instead, and no
    git location or behavior variable is inherited. CDPATH goes too, since it
    can send a relative `cd` out of the fixture.
    """
    env["OLDPWD"] = scratch
    for name in GIT_LOCATION_VARS + GIT_BEHAVIOR_VARS + ("CDPATH",):
        env.pop(name, None)


def add_git_config(env: Dict[str, str], key: str, value: str) -> None:
    """Append one `-c key=value` to env through GIT_CONFIG_COUNT, keeping any pairs already set."""
    count = int(env.get("GIT_CONFIG_COUNT") or 0)
    env[f"GIT_CONFIG_KEY_{count}"] = key
    env[f"GIT_CONFIG_VALUE_{count}"] = value
    env["GIT_CONFIG_COUNT"] = str(count + 1)


def disable_signing(env: Dict[str, str]) -> None:
    """Pin commit and tag signing off for every git a child process runs.

    A cloud session's global gitconfig sets commit.gpgsign=true with a signing
    server that is intermittently unreachable, so a suite that commits in a
    temp fixture repo failed for a reason unrelated to the code under test
    (ai-config#5789). Test suites never assert on signatures, and a pair here
    outranks repo-local config. The pin reaches suites run through
    scripts/test_hooks.py or a scripts/run-local-validation.py step, and a
    suite run directly that calls isolate_test_process().
    """
    add_git_config(env, "commit.gpgsign", "false")
    add_git_config(env, "tag.gpgsign", "false")


def isolate_test_process() -> None:
    """Give this process, and so every git it starts, the git environment scripts/test_hooks.py gives a suite.

    A hooks/test-*.py suite that runs git calls this right after its imports,
    before any fixture, so git in `python3 hooks/test-x.py hooks/x.py` stays
    out of the caller's checkout (ai-config#6744). The runner's other settings,
    such as a fresh TMPDIR, are not copied, and HOME and the global git config
    stay the caller's in both. It edits os.environ, so it also
    covers a hook function called in-process. Under the runner TMPDIR is the
    suite's own scratch directory, so OLDPWD keeps the value the runner set.
    PWD stays: git ignores it unless it names the directory it runs in.
    """
    drop_caller_checkout(os.environ, tempfile.gettempdir())
    disable_signing(os.environ)

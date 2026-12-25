"""Set up the environment in which child processes run git.

Shared by scripts/run-local-validation.py and scripts/test_hooks.py so both
hand over git config, and withhold the caller's repository, one way.
"""
from typing import Dict

GIT_LOCATION_VARS = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE", "GIT_PREFIX",
)


def drop_caller_checkout(env: Dict[str, str], scratch: str) -> None:
    """Remove what would lead a child's git back to the caller's checkout.

    A test that really ran `cd - && git commit -am "fix"` went to the
    inherited OLDPWD, the caller's checkout, and committed its dirty tree
    there (ai-config#6556, #6363). OLDPWD points at scratch instead, and no
    git location variable is inherited.
    """
    env["OLDPWD"] = scratch
    for name in GIT_LOCATION_VARS:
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
    outranks repo-local config. The pin reaches only suites run through
    scripts/test_hooks.py or a scripts/run-local-validation.py step; a suite
    run directly still inherits the caller's global config.
    """
    add_git_config(env, "commit.gpgsign", "false")
    add_git_config(env, "tag.gpgsign", "false")

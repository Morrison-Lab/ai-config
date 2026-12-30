"""Read the full list of ai-config's hooks (ai-config#2406).

`hooks/hooks.json` is the file Claude Code loads, and it starts one process per
entry. The hooks that one entry for `hooks/_run_all.py` starts together stand
beside it, in `hooks/run-all.json`, in the same schema. Anything that asks which
hooks exist, on which tools, or with which timeout reads both through this
module. A copy of the plugin with no `run-all.json` lists every hook in
`hooks.json`: an older installed copy, or a test's fixture.
"""
import json
import os

RUNNER = "_run_all.py"


def read_hook_list(hooks_json):
    """The content of the file HOOKS_JSON, with each runner entry replaced by the hooks it starts.

    Raises OSError or ValueError when either file cannot be read or is no hook list.
    """
    with open(hooks_json, encoding="utf-8") as f:
        listed = json.load(f)
    together = os.path.join(os.path.dirname(os.fspath(hooks_json)), "run-all.json")
    if not os.path.isfile(together):
        return listed
    with open(together, encoding="utf-8") as f:
        started = json.load(f)
    try:
        return dict(listed, hooks={event: replace_runner(groups, event, started["hooks"])
                                   for event, groups in listed["hooks"].items()})
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f"{hooks_json} or {together} is no hook list: {exc!r}") from exc


def replace_runner(groups, event, started):
    """GROUPS of one EVENT, with the hooks STARTED for it in place of the runner's entry."""
    own = [group for group in groups
           if [hook.get("script") for hook in group.get("hooks", [])] != [RUNNER]]
    return groups if own == groups else started[event] + own

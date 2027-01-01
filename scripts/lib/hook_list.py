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
    listed = load(hooks_json)
    together = os.path.join(os.path.dirname(os.fspath(hooks_json)), "run-all.json")
    if not os.path.isfile(together):
        return listed
    started = load(together)["hooks"]
    return dict(listed, hooks={event: replace_runner(groups, event, started)
                               for event, groups in listed["hooks"].items()})


def load(path):
    """The content of the file PATH, once each event in it is known to hold groups of hooks.

    A group with no `hooks` passes: the Antigravity adapter also takes a hook in its place.
    """
    with open(path, encoding="utf-8") as f:
        listed = json.load(f)
    try:
        per_event = list(listed["hooks"].values())
        per_group = [group.get("hooks", []) for groups in per_event for group in groups]
        well_formed = (all(isinstance(value, list) for value in per_event + per_group)
                       and all(isinstance(hook, dict) for hooks in per_group for hook in hooks))
    except (AttributeError, KeyError, TypeError):
        well_formed = False
    if not well_formed:
        raise ValueError(f"{path} is no hook list")
    return listed


def replace_runner(groups, event, started):
    """GROUPS of one EVENT, with the hooks STARTED for it in place of the runner's entry."""
    replaced = []
    for group in groups:
        if [hook.get("script") for hook in group.get("hooks", [])] != [RUNNER]:
            replaced.append(group)
        elif event in started:
            replaced.extend(started[event])
        else:
            raise ValueError(f"run-all.json lists no {event} hooks for {RUNNER} to start")
    return replaced

"""The words in a prompt that the person typed, with everything else left out.

A project session's prompt can hold no word from the person: a GitHub event, a
settings notice, a task notification, or another session's message. A reminder
that matches the raw prompt then fires on the harness's own text (ai-config#6908).

`user_bodies()` in hooks/remind-plain-english-merge-word.py already reads a
`<wake>` and a coordinator's relay, so this loads it rather than repeating it.
"""
import importlib.util
import os

from transcript_meta import has_only_agent_text

_HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), os.pardir, os.pardir,
                     "hooks", "remind-plain-english-merge-word.py")
_module = None


def person_words(prompt):
    """What the person typed in `prompt`, or "" when they typed none of it."""
    global _module
    if not isinstance(prompt, str) or has_only_agent_text(prompt):
        return ""
    if _module is None:
        spec = importlib.util.spec_from_file_location("_person_words_bodies", _HOOK)
        _module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_module)
    return "\n".join(_module.user_bodies(prompt))

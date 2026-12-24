"""Find one thread's own row in the text of a `list_threads` result.

The tool returns JSON inside a wrapper sentence, on one line, with each row's
keys in alphabetical order. A row's `resolved` and `pull_requests` therefore
come before its `thread_id`, and a text window that starts at the id reads the
next row's flags instead (ai-config#6223). Parsing the JSON gives the row itself.
"""
import json

ID_KEYS = ("thread_id", "id")
# Each failed decode may rescan the rest of the text, so unparseable text is
# given up on. A listing that was cut off fails only at its few outer levels.
MAX_FAILED_DECODES = 20


def _dicts(value):
    """Every dict nested anywhere in a parsed JSON value."""
    stack = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            yield node
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def _json_objects(text):
    """Each outermost JSON object in text, which may hold prose around them.

    When an object is cut off, the complete objects inside it are still read.
    """
    decoder = json.JSONDecoder()
    failures = 0
    start = text.find("{")
    while start != -1 and failures < MAX_FAILED_DECODES:
        try:
            value, end = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            failures += 1
            end = start + 1
        else:
            yield value
        start = text.find("{", end)


def thread_rows(text, thread_id):
    """The rows whose id is thread_id; empty when the text holds no such JSON row."""
    return [
        row
        for value in _json_objects(text)
        for row in _dicts(value)
        if any(row.get(key) == thread_id for key in ID_KEYS)
    ]

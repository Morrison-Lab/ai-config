"""Find one thread's own row in the text of a `list_threads` result.

The tool returns JSON inside a wrapper sentence, on one line, with each row's
keys in alphabetical order. A row's `resolved` and `pull_requests` therefore
come before its `thread_id`, and a text window that starts at the id reads the
next row's flags instead (ai-config#6223). Parsing the JSON gives the row itself.
"""
from json_objects import json_objects

ID_KEYS = ("thread_id", "id")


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


def thread_rows(text, thread_id):
    """The rows whose id is thread_id; empty when the text holds no such JSON row."""
    return [
        row
        for value in json_objects(text)
        for row in _dicts(value)
        if any(row.get(key) == thread_id for key in ID_KEYS)
    ]

"""Read the JSON objects out of a text that may hold prose around them."""
import json

# Each failed decode may rescan the rest of the text, so unparseable text is
# given up on. A listing that was cut off fails only at its few outer levels.
MAX_FAILED_DECODES = 20


def json_objects(text):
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

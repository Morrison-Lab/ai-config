#!/usr/bin/env python3
"""Regression tests for no-report-unfixed-hook-test.py."""
import importlib.util
import json
import os
import sys
import tempfile

spec = importlib.util.spec_from_file_location("subject", sys.argv[1])
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)


def scan(blocks):
    handle, path = tempfile.mkstemp()
    with os.fdopen(handle, "w") as stream:
        for block in blocks:
            stream.write(json.dumps({"message": {"content": [block]}}) + "\n")
    try:
        return subject.scan(path)
    finally:
        os.unlink(path)


def missing(name):
    """The checker's line for hook `name`, built so that this file never holds it: a session
    that reads this file would otherwise be told to write a test for it (seen on ai-config#7227)."""
    return {"type": "tool_result", "content": "FAIL: hooks/" + name + ".py has no " + f"test (test-{name}.py); add one"}


failure = missing("example")
repair = {"type": "tool_use", "name": "Write", "input": {"file_path": "hooks/test-example.py"}}
assert scan([failure]) == {"test-example.py"}
assert not scan([failure, repair])
assert not scan([{"type": "tool_result", "content": "other failure"}])
assert not scan([missing("untested")])
assert scan([missing("my-untested")])
assert not scan([missing("tmp_mut_8vuq91v4")])
assert scan([missing("my-tmp_mut_x")])
print("PASS: a concrete missing hook test blocks status until that test is written")

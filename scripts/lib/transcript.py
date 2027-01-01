"""The one reader of a session transcript for the hooks (ai-config#5307)."""
import json
import sys

try:
    from tool_names import standard_line
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"transcript.py: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)

    def standard_line(line):
        return line


def transcript_records(path, strict=False):
    """Each record of the JSONL transcript at PATH once, with standard GitHub tool names.

    Skips a line that is no JSON object, and a record whose `uuid` was already
    given, since a compaction can write the earlier lines again (ai-config#4390).
    Leaves out a `message` that is no object, since the hooks read fields of it.
    Raises OSError when PATH cannot be read. With STRICT, also raises RecursionError at
    a line nested too deeply to parse, for a guard that must refuse what it cannot read.
    """
    seen = set()
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                record = json.loads(standard_line(line).strip())
            except ValueError:
                continue
            except RecursionError:
                if strict:
                    raise
                continue
            uuid = record.get("uuid") if isinstance(record, dict) else None
            if not isinstance(record, dict) or (isinstance(uuid, str) and uuid in seen):
                continue
            if isinstance(uuid, str) and uuid:
                seen.add(uuid)
            if not isinstance(record.get("message", {}), dict):
                del record["message"]
            yield record

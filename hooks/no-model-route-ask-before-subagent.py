#!/usr/bin/env python3
"""PreToolUse: try a Claude subagent before asking Ezra for an outside model route.

ai-config#6938. On 2026-12-19 a thread asked Ezra for an OpenRouter key, and then
for credit, to get a "big model" baseline. Ezra: "why not use claude as a big
model?" An `Agent` call with `model` set needs no key, credit or network change.
The rule is in shared/workflow/research-before-asking.md, "Count Claude among the
models you can run".

Denies a user-visible hearthbot message or decision card with a sentence that asks
the user to add, buy or allow a key, credit or route for a model provider, unless
- the session's transcript holds an `Agent` call with `model` set, or
- the message itself speaks of a subagent, as it must when it says why Claude
  cannot stand in (a small model under test, for one).

A report that a key was added is not an ask and passes. The provider and the ask
have to share a sentence: "We could use OpenRouter. Can you add the key?" passes,
since pairing words across sentences would deny posts about any other key. A session with no readable
transcript passes, since the call cannot be looked for.
ALLOW_MODEL_ROUTE_ASK=1 overrides. Fails open on any trouble, and says so on stderr.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

OVERRIDE = "ALLOW_MODEL_ROUTE_ASK"
# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGE = os.path.join(HERE, "messages", "no-model-route-ask-before-subagent.md")
PROVIDER = (r"(?:open\s?router|open\s?code(?:\s+zen)?|databricks|openai|gemini|mistral|groq|together\.ai"
            r"|(?:model|llm|inference)[ -](?:api|provider)s?)")
GOODS = r"(?:api\s+keys?|keys?|credits?|balance|tokens?|(?:spending|credit)\s+limit|routes?|account|access)"
ROUTE = re.compile(rf"\b{PROVIDER}\b.*\b{GOODS}\b|\b{GOODS}\b.*\b{PROVIDER}(?!\w)", re.I)
VERB = r"(?:add|get|obtain|grab|find|sign\s+up\s+for|buy|purchase|save|create|set\s+up|top\s+up|raise|allow|enable|give|provide|put|fund|send)"
ASK = re.compile(
    rf"^\W*(?:please\s+)?{VERB}\b"
    rf"|\b(?:please|(?:could|can|would|will)\s+you|you\s+(?:to|need\s+to|can|could|should)|if\s+you|once\s+you|until\s+you)"
    rf"\s+(?:\w+\s+)?{VERB}\b"
    r"|\b(?:I|we)\s+(?:still\s+)?need\b", re.I)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*[-*] )")


def route_ask(text, code):
    """The sentence that asks for an outside model route, or None."""
    for sentence in SENTENCE_END.split(code.sub(" ", text)):
        flat = " ".join(sentence.split())
        if ROUTE.search(flat) and ASK.search(flat):
            return flat
    return None


def ran_a_claude_model(path):
    """True when the transcript holds an `Agent` call that set `model`."""
    for record in transcript_records(path):
        content = (record.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if (isinstance(block, dict) and block.get("name") in ("Agent", "Task")
                    and (block.get("input") or {}).get("model")):
                return True
    return False


def denial(payload):
    from sibling import load_sibling
    stuck = load_sibling(__file__, "no-stuck-without-ai-config-search.py")
    if os.environ.get(OVERRIDE) or stuck is None or not stuck.TOOL.search(str(payload.get("tool_name") or "")):
        return None
    text = stuck.user_text(payload.get("tool_input") or {})
    sentence = route_ask(text, stuck.CODE)
    transcript = payload.get("transcript_path")
    if sentence is None or re.search(r"\bsub-?agents?\b", text, re.I) or not os.path.isfile(transcript or ""):
        return None
    if ran_a_claude_model(transcript):
        return None
    with open(MESSAGE, encoding="utf-8") as fh:
        return fh.read().rstrip("\n").replace("{sentence}", sentence[:200])


def main():
    try:
        reason = denial(json.load(sys.stdin))
    except Exception as exc:  # fail open
        print(f"no-model-route-ask-before-subagent: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

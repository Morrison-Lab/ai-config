#!/usr/bin/env python3
"""Stop-hook guard: ordinary pushes and PRs do not need another permission ask.

The standing grant in ``AGENTS.md`` and ``memories/preferences.md`` already
authorizes ordinary, non-force pushes and opening or updating PRs/MRs.  It did
not prevent a repeat authorization ask on 2026-09-22 after a redundant copy of
that grant was removed, so the composition-time boundary needs its own guard.

This is deliberately narrower than ``flag-cop-out-offer.py``.  That hook warns
on many offers because authorization cannot be inferred from prose.  Here the
action is decidable: ordinary ``git push`` and opening a pull or merge request
are covered by the standing grant.  Merge and force-push questions are excluded
because they need explicit authorization under the merge and push safeguards.
An explicit request remains permitted when the transcript says the membership
or access gate for an external repository is unverified: that gate is stricter
than the ordinary standing grant.
So does a request whose own sentence names a repository
`no-unnamed-repo-pr.py` refused a PR in, since asking the user is the only remedy that refusal offers (ai-config#6136).

The reader is imported from ``no-offer-to-file.py`` so project-thread reply
payloads, Antigravity transcripts, and code-fence stripping stay consistent.
"""
import hashlib
import json
import os
import re
import sys
import tempfile


HERE = os.path.dirname(os.path.realpath(__file__))


_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = None
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")


def _sibling(name):
    """Import a hyphenated sibling module, or None (scripts/lib/sibling.py)."""
    return load_sibling(__file__, name, "_sibling") if load_sibling else None


_offer = _sibling("no-offer-to-file.py")
last_assistant_text = getattr(_offer, "last_assistant_text", lambda path: "")
strip_code = getattr(_offer, "strip_code", lambda text: text)

# Ask shapes which specifically seek authorization for routine push/PR work.
# ``force-push`` is excluded below, and merge is never named here.
ACTION = r"(?:push(?:\s+(?:this|the|my|a)?\s*(?:branch|changes|commit))?|(?:create|open|update)\s+(?:a|the)?\s*(?:pull\s+request|merge\s+request|pr|mr))"
PATTERNS = [
    rf"\b(?:may|can|could|should|shall|would)\s+i\s+(?:go\s+ahead\s+and\s+)?{ACTION}\b[^?.!]*\?",
    rf"\b(?:do|would)\s+you\s+(?:want|like)\s+me\s+to\s+(?:go\s+ahead\s+and\s+)?{ACTION}\b",
    rf"\b(?:need|require|await|waiting\s+for)\s+(?:your\s+)?(?:approval|authorization|permission)\s+(?:to|before)\s+(?:i\s+)?{ACTION}\b",
]
RX = re.compile("|".join(PATTERNS), re.I)
FORCE_PUSH = re.compile(r"\bforce[-\s]?push\b", re.I)
UNVERIFIED_ACCESS = re.compile(
    r"\b(?:membership|access)\b[^.?!]{0,60}\b(?:unknown|unverified|not\s+verified)\b|"
    r"\b(?:unknown|unverified|not\s+verified)\b[^.?!]{0,60}\b(?:membership|access)\b",
    re.I,
)

SCOPE_DENY = "no PR in a repository the user never named"
DENIED_REPO = re.compile(r"`([\w.-]+/[\w.-]+)` \(")


def scope_denied_repos(path):
    """Repositories a failed tool call says `no-unnamed-repo-pr.py` refused, lower case."""
    repos = set()
    for record in transcript_records(path):
        content = (record.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            result = (json.dumps(block.get("content")) if isinstance(block, dict)
                      and block.get("type") == "tool_result" and block.get("is_error") else "")
            if SCOPE_DENY in result:
                targets = result.split(SCOPE_DENY)[-1].split("home repo:")[0]
                repos.update(name.lower() for name in DENIED_REPO.findall(targets))
    return repos


def asks_about_denied_repo(path, text):
    """True when every sentence that asks names a refused repository, by full or short name."""
    names = {repo.split("/")[1] for repo in scope_denied_repos(path)}
    asks = [ask for ask in re.split(r"[.?!]\s|\n", text) if RX.search(ask)]
    return bool(asks) and all(names & set(re.findall(r"[\w.-]*\w", ask.lower())) for ask in asks)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    path = payload.get("transcript_path") or ""
    text = last_assistant_text(path)
    if not text:
        return 0
    prose = strip_code(text)
    if FORCE_PUSH.search(prose) or UNVERIFIED_ACCESS.search(prose):
        return 0
    hit = RX.search(prose)
    if not hit or asks_about_denied_repo(path, text):
        return 0

    key = hashlib.sha256(text.encode()).hexdigest()[:16]
    sentinel = os.path.join(tempfile.gettempdir(), f".push-pr-auth-{key}")
    if os.path.exists(sentinel):
        return 0
    try:
        open(sentinel, "w", encoding="utf-8").close()
    except Exception:
        pass

    print(json.dumps({
        "decision": "block",
        "reason": (
            "Do not ask again for authorization to perform routine push or PR/MR work: "
            f"\"{hit.group(0).strip()}\". The standing grant covers ordinary, "
            "non-force pushes and opening/updating PRs or MRs. Perform the work, "
            "then report it in the past tense.\n\n"
            "This guard intentionally does not cover merges or force-pushes; those "
            "still require their separate authorization and safety checks. An "
            "unverified external-repository membership or access gate is also an "
            "intentional exception."
        ),
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())

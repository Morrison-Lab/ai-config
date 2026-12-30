"""Find the reviews of a pull request's head that are still being written.

ai-config#4850: two sessions acted on one merge grant. One merged canvas#8 on
its own clean review while the other session's review of the same head was
still running, and that review found two blockers two minutes after the merge.

A reviewing session posts a comment that carries a claim marker before it
starts, and a done marker with the review it posts:

    <!-- review-claim: id=1f2e3d4c head=<40-character sha> -->
    <!-- review-claim-done: id=1f2e3d4c -->

`scripts/review-claim.py` writes both. The merge checker holds while a claim on
the current head has no done marker. The hold does not ask whose claim it is:
a session clears its own by posting its review, and no login tells two
sessions of one account apart.

A claim ends on its own after CLAIM_TTL, so a session that died holds nothing
for long, and a push ends it, since the claim names a commit that is no longer
the head.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, NamedTuple, Optional

from bot_authors import is_bot_author
from fences import strip_fences

# The same two hours that end any claim (shared/workflow/claim-pr.md).
CLAIM_TTL = timedelta(hours=2)
_ID = r"[0-9a-f]{8}"
# At the start of a line and outside code fences (`_text`), so a quoted or example
# copy of a marker does nothing.
_CLAIM_RE = re.compile(
    rf"^<!-- review-claim: id=({_ID}) head=([0-9a-f]{{40}}) -->[ \t\r]*$", re.MULTILINE)
_DONE_RE = re.compile(rf"^<!-- review-claim-done: id=({_ID}) -->[ \t\r]*$", re.MULTILINE)
_MAINTAINERS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})


class Comment(NamedTuple):
    """The fields of one issue comment or formal review that decide a claim."""
    created_at: str
    body: str
    login: str
    association: str


class Claim(NamedTuple):
    """One review that is still running."""
    claim_id: str
    login: str
    created_at: str
    expires_at: datetime


def claim_marker(claim_id: str, head: str) -> str:
    """The line that claims a review of `head`."""
    return f"<!-- review-claim: id={claim_id} head={head} -->"


def done_marker(claim_id: str) -> str:
    """The line that ends that claim."""
    return f"<!-- review-claim-done: id={claim_id} -->"


def _trusted(comment: Comment) -> bool:
    """Whether the author may hold a merge: a maintainer or an app, not a passer-by."""
    return (comment.association or "").upper() in _MAINTAINERS or is_bot_author(comment.login)


def _text(comment: Comment) -> str:
    """The body without its fenced code blocks; an unclosed fence runs to the end, as on GitHub."""
    return strip_fences(comment.body or "", swallow_unclosed=True)


def _utc(stamp: str) -> datetime:
    """An API timestamp as an aware datetime; raises ValueError on any other text."""
    at = datetime.fromisoformat((stamp or "").replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def claim_ids(comments: List[Comment]) -> List[str]:
    """The id of every claim, on any head, finished or not."""
    return [claim_id for c in comments for claim_id, _ in _CLAIM_RE.findall(_text(c))]


def open_claims(comments: List[Comment], head: str, now: Optional[datetime] = None) -> List[Claim]:
    """The trusted, unfinished, unexpired claims on `head`, oldest first.

    An unreadable timestamp raises ValueError, since a gate that cannot tell a
    live claim from an old one has not checked it.
    """
    now = now or datetime.now(timezone.utc)
    trusted = [c for c in comments if _trusted(c)]
    done = {claim_id for c in trusted for claim_id in _DONE_RE.findall(_text(c))}
    claims: Dict[str, Claim] = {}
    for comment in trusted:
        for claim_id, sha in _CLAIM_RE.findall(_text(comment)):
            if sha != head or claim_id in done:
                continue
            expires = _utc(comment.created_at) + CLAIM_TTL
            if now < expires:
                claims[claim_id] = Claim(claim_id, comment.login, comment.created_at, expires)
    return sorted(claims.values(), key=lambda claim: claim.created_at)

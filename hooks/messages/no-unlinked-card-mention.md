[hook: no-unlinked-card-mention] This post names a decision card ("{phrase}") without linking it.
Ezra, 2026-12-24: "always reprint cards or link to them".
Do one of these:

- **Reprint it**: withdraw the old card with `close_decision`,
  then post it again with `request_decision` as the turn's last call.
- **Link it** in the same paragraph or list item:
  `[the label card](#cmsg_<thread id>/cmsg_<card id>)`.
  `request_decision` returned the card id.
  A link to the thread alone does not open the card.

`ALLOW_UNLINKED_CARD=1` overrides a false positive
(shared/workflow/lab-operating-rules.md).

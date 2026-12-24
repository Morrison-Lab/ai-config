[hook: no-uncited-merge-grant-relay] This message tells another session that the user granted a merge ("{claim}"),
and attaches none of his messages.
A paraphrase is not a merge grant, and the receiver cannot check it.
Find the message where the user gave the grant and read it:
an instruction such as "fix X" or "go ahead" that names no merge is not one.
If it is a grant, resend with its id (cmsg_...) in context_message_ids, so the server copies his own words.
If there is no such message, drop the claim.
See the relayed-grant bullet in skills/mwc/SKILL.md (ai-config#5208).

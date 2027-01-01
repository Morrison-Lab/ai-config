#!/usr/bin/env python3
"""PreToolUse and Stop: a hand-off ask must say why no other way works, and what was tried.

ai-config#6068. Ezra, 2026-11-21: "when you ask me to do something you were
supposed to do yourself, you must tell me why no other way would work", then
"and tell me all the ways you tried". The same evening the coordinator asked
him to press merge on ai-config#6066 because a safety classifier had blocked a
thread's merge step, and named neither the block nor the routes it had tried;
he answered "no fix the check".

Denies a user-visible hearthbot message (reply, post_message, update_message,
edit_message, request_decision) when one sentence, in the agent's own words
(fenced code, blockquotes and double-quoted spans removed), hands the user a
step that is the agent's own work (merge, press the merge button, run, push,
re-run, restart, install, delete and the like, asked with "please", "can you",
"you'll need to", "I need you to", "once you ...", "would you mind ...", or a
sentence naming the user as actor: "yourself", "it's on you", "your click")
and the message does not carry both

  * why no other way works ("no other way", "the only way", "why I can't"), and
  * the ways tried ("I tried", "What I tried:", "I retried").

A request_decision card is too short for both, so it passes when the
post_message, reply or edit calls earlier in the same turn carried them.
The why and the tries are matched as phrases, so a hollow "No other way.
I tried." passes; the reviewer rule in adversarial-reviewer.md covers that.
A sentence about a secret, token, password, sign-in or connector is exempt,
since those steps were never the agent's to do.
The Stop registration scans a plain final message (fenced blocks removed) and
blocks once per turn through stop_notice.

ai-config#6075. Ezra, 2026-11-22: "why not use tools to commit", then "dont bs
me", after the coordinator told him a thread "has no other way to commit" when
the GitHub API tools could commit. That message asked him for nothing, so the
hand-off check above never saw it. A second check now covers a claim that a
step cannot be done ("no other way to commit", "can't push", "unable to
merge"), in the same reply tools and in relays (message_coordinator,
message_thread), where a thread's claim reaches the coordinator first:

  * the message must name the alternatives it checked ("I tried", "checked",
    "ruled out"), and
  * a claim about committing or pushing must name the GitHub API tools
    (`mcp__github__push_files`, `create_or_update_file`, the contents API)
    among them, since those commit without local git.

A sentence that ties the step to the user's grant ("without your mwc") is a
statement of permission, not of impossibility, and is left alone.

The can't-do check has a sibling for computers (ai-config#4918): "I have no live
connection to a machine that can do it" or "the Mac is offline" is denied, in the
same tools, unless a tool call since the person's last turn looked at the
devices (list_devices, start_remote_control and the like). With no readable
transcript it stays quiet.

A third check follows Ezra's rule of the same night: "you must adversarially
check every claim that my input is needed". A message claims his input is
needed when a sentence says so ("needs your approval", "waiting on you",
"blocked on Ezra", "only you can"), when it hands him a step (the hand-off
check above), and always for a request_decision card. Such a message, from a
thread or from the coordinator relaying it, is denied unless a subagent
launched since the person's last turn, without error, was briefed to refute the
claim adversarially by finding a route without the user ("adversarially ...
a route without Ezra"). The brief is matched by words, so the hook proves that
a check was asked for, not that it was done well.
The fixed-form card asking to merge a PR whose merge the auto-mode classifier
refused in this session, with no release since, skips that third check
(ai-config#6263; block-redo-denied-write-via-other-tool.py's `card_ref` gives
the form): the retry guard already proves the user's word is the only route,
since a standing grant does not clear a classifier denial. A message gets no
such pass. The why-and-tries check still runs.

ai-config#6904: the hand-off check and the third check do not run on a menu the
person asked for: a list of at least two choices, or a request_decision card,
that quotes the request in one exact form, `You asked: "suggest up to three
things"`. The quote must be in the person's last turn and hold a word that asks
for choices. Guessing the request from their English let real hand-offs through
after "show me the options parser", so the message states it instead.
The claim that a step cannot be done is still checked.

ai-config#6370 (2026-12-02), three false refusals in a project coordinator:

  * A harness event (a wake, a coordinator relay) opens the person's turn only
    when it carries their words: a message from="human", or a relayed
    <cited author="user">. Before, every wake (a thread's reply, a subagent's
    handback) reset the turn, so a finished check was forgotten before its post.
    Any other typed record still opens a turn, so an unknown shape errs strict.
  * When the auto-mode classifier denied one adversarial brief twice (the step
    and its one unchanged retry) since that turn, and no check ran, the claim
    may go out if the message says the adversarial check was denied. Without
    this the hook demanded a check that could not run: a deadlock. One such
    pair covers every claim of that turn, and a brief written to trip the
    classifier would game it; the reviewer rule is the backstop for that.
  * In message_thread and message_coordinator, "you" is a peer Claude, so a
    hand-off sentence there ("You can rerun the checker") is not a claim of the
    user's input unless it names the user. Explicit claims ("needs Ezra's
    sign-off") still count.

ai-config#6755, #6760 (2026-12-15): a claude.ai project thread keeps no
transcript on disk, so the two checks that read the turn (an adversarial
subagent ran; an earlier message gave the why and the tries) saw an empty turn
and refused every card, however many checks had run. In a project thread
whose `transcript_path` names no readable file, those two checks let the call through with a notice
naming what they could not see (transcript_meta.missing_transcript_context).
The message check reads the thread's own record of its calls instead, where
there is one (scripts/lib/call_ledger.py, ai-config#6772). The subagent check
does not: the record holds Bash and MCP calls alone, so a subagent that ran
would look as if none had.
The text-only checks still run.

ai-config#7150 (2026-12-25): a session started from a project over Remote Control
posts to the user with `mcp__claude-code-remote__send_message` and `visibility:
posted_to_shared_channel`. That call is read as a post_message. Any other
visibility goes to another Claude, or says nothing about who reads it, and passes.

ALLOW_HANDOFF_WITHOUT_WHY=1 overrides. Fails open on parse trouble.
"""
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
BROKEN = ""
try:
    from agent_notice import stop_notice
    from transcript_meta import (is_real_user_turn, missing_transcript_context,
                                 strip_injected_text, transcript_readable)
    from tool_names import is_subagent_tool, subagent_brief
except Exception as _exc:  # broken install: fail open
    BROKEN = str(_exc)
    stop_notice = None
    is_real_user_turn = None
    missing_transcript_context = None
    transcript_readable = None
    strip_injected_text = None
    is_subagent_tool = None
    subagent_brief = None
try:
    from call_ledger import evidence_path
except Exception:
    evidence_path = None
try:
    from fences import strip_fences
except Exception:
    strip_fences = None

TOOL = re.compile(
    r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|request_decision)$")
EXPLAIN_TOOL = re.compile(r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message)$")
RELAY_TOOL = re.compile(r"^mcp__hearthbot__(?:message_coordinator|message_thread)$")
# Posts to the user when its `visibility` says so (ai-config#7150).
REMOTE_SEND_TOOL = re.compile(r"^mcp__claude[-_]code[-_]remote__send_message$", re.I)

# A claim that a step cannot be done at all: the impossibility words sit right
# before the step, so "I can't find the merge commit" is not one.
CLAIM_STEP = (
    r"(?:commit(?:s|ting|ted)?|push(?:es|ing|ed)?|merg(?:e|es|ing|ed)|re-?run|deploy|rebase|"
    r"open\s+(?:a|the)\s+PR|slide|dispatch|trigger)\b"
)
ADVERB = r"(?:(?:just|actually|really|directly|safely|also|even|yet|ever|currently|itself)\s+){0,2}"
IMPOSSIBLE = re.compile(
    r"\b(?:no\s+other\s+(?:way|route|option|path|means)|the\s+only\s+(?:way|route|option|path)|"
    r"(?:has|have|had)\s+no\s+(?:way|means|route)|no\s+way|(?:impossible|not\s+possible))\s+to\s+"
    + ADVERB + CLAIM_STEP
    + r"|\b(?:can't|cannot|can\s+not|couldn't|could\s+not|unable\s+to|not\s+able\s+to|"
    r"has\s+no\s+permission\s+to|have\s+no\s+permission\s+to)\s+" + ADVERB + CLAIM_STEP
    + r"|\b" + CLAIM_STEP + r"[^.\n]{0,40}\b(?:won't|will\s+not|can't|cannot)\s+work\b",
    re.I)
# A sentence reporting the route that did work, or a gate that lifts, claims nothing impossible.
CLAIM_CANCEL = re.compile(r"\binstead\b|\bworked\b|\bsucceeded\b|\buntil\b|\bunless\b", re.I)
GIT_WRITE = re.compile(r"\b(?:commit(?:s|ting|ted)?|push(?:es|ing|ed)?)\b", re.I)
# Tied to the user's grant or word: a statement of permission, not of impossibility.
PERMISSION = re.compile(
    r"\b(?:without|until|before|unless)\s+(?:your|you|Ezra)\b|\byour\s+(?:mwc|approval|grant|word|go-?ahead|yes)\b",
    re.I)
# "I have no live connection to a machine that can do the rebuild" (ai-config#4918): a
# thread parked work on this claim while list_devices showed a computer that could do it.
COMPUTER = r"(?:machine|device|computer|laptop|desktop|Mac|lab\s+box)"
NO_DEVICE = re.compile(
    r"\bno\s+(?:live\s+|working\s+|open\s+)?connection\s+to\s+(?:(?:a|an|any|the|your|his|Ezra's)\s+)?"
    + COMPUTER + r"\b"
    r"|\b(?:can't|cannot|can\s+not|couldn't|could\s+not|unable\s+to)\s+(?:reach|connect\s+to)\s+"
    r"(?:(?:a|an|any|the|your|his|Ezra's)\s+)?" + COMPUTER + r"\b"
    r"|\b" + COMPUTER + r"(?:,\s+which)?\s+(?:is\s+(?:currently\s+)?(?:unreachable|offline)|"
    r"(?:isn't|is\s+not)\s+(?:currently\s+)?(?:reachable|connected))\b",
    re.I)
DEVICE_TOOL = re.compile(
    r"^mcp__hearthbot__(?:list_devices|start_remote_control|connect_device|remote_control_status)$"
    r"|^mcp__remote-devices__")
CHECKED = re.compile(
    r"\b(?:I|we)\s+(?:have\s+|'ve\s+|also\s+)?(?:tried|attempted|retried|checked|ruled\s+out)\b"
    r"|\b(?:I|we)'ve\s+(?:tried|attempted|retried|checked|ruled\s+out)\b"
    r"|\b(?:what|ways?|routes?|everything|all)\s+(?:I|we)\s+(?:tried|checked)\b"
    r"|\b(?:tried|checked|ruled\s+out)\s*:|\battempts?\s*:|\balternatives?\s+checked\b",
    re.I)
# A claim that the user's input is needed (Ezra, 2026-11-22, ai-config#6075).
NEEDS_INPUT = re.compile(
    r"\b(?:needs?|needed|requires?|required|waiting\s+(?:on|for)|waits?\s+(?:on|for)|"
    r"blocked\s+on|awaiting|held\s+(?:on|for))\s+"
    r"(?:your|Ezra's|the\s+user's|the\s+owner's|you|Ezra|the\s+user|the\s+owner)\b"
    r"|\b(?:needs?|requires?)\s+(?:a\s+)?(?:human|manual\s+(?:step|action|approval))\b"
    r"|\bonly\s+(?:you|Ezra|the\s+user|the\s+owner|a\s+human)\s+can\b"
    r"|\b(?:you|Ezra|the\s+user|the\s+owner|a\s+human)\s+(?:has|have|need|needs|must)\s+to\s+"
    r"(?:approve|decide|confirm|choose|pick|answer|sign\s+off|review)\b"
    r"|\bon\s+hold\s+(?:until|till|for)\s+(?:you|Ezra|the\s+user)\b"
    r"|\b(?:it's|it\s+is)\s+(?:up\s+to\s+you|your\s+call)\b",
    re.I)
NOT_NEEDED = re.compile(
    r"\b(?:no|nothing|not|never|doesn't|does\s+not|don't|do\s+not|isn't|is\s+not|no\s+longer|without)\b",
    re.I)
# "My claim last turn that this needed your decision was wrong" withdraws a claim (ai-config#6671).
RETRACTED = re.compile(
    r"\bmy\s+(?:[\w-]+\s+){0,2}(?:claim|statement|report)\b[^.!?]*"
    r"\b(?:was|is)\s+(?:wrong|false|mistaken|refuted|withdrawn)\b", re.I)
# The brief of an adversarial check: it hunts for a route that needs no one.
ADVERSARIAL_BRIEF = re.compile(r"\badversarial(?:ly)?\b|\brefute\b|\bdisprove\b", re.I)
ROUTE_BRIEF = re.compile(
    r"\b(?:route|way|path|alternative)s?\b[^.\n]{0,80}\b(?:without|needs?\s+no|not\s+need)\b"
    r"|\bwithout\s+(?:Ezra|the\s+user|the\s+owner|human)\b",
    re.I)
# A harness event record in a project session (ai-config#6370): the harness
# delivered it (the record carries `promptSource` or `origin`, which a record
# typed in the CLI lacks), and its text opens with a wake or relay tag, or with
# the one known lead-in. It keeps the turn open only when it carries none of the
# person's words: no message from="human" that is not marked trigger="false" (a
# wake repeating an earlier message as context marks it so), and no relayed
# <cited author="user">. Anything else opens a turn, so a shape this misses, or
# a person pasting a wake into their own message, errs toward a stricter hook.
HARNESS_RECORD = re.compile(
    r"\A\s*(?:A\s+message\s+arrived\s+in\s+the\s+bound\s+thread[^<\n]{0,80}\n\s*)?"
    r"<(?:wake|coordinator-relay|relay|session-context|agent-message)\b", re.I)
HUMAN_WORDS = re.compile(
    r"<message\b(?![^>]*\btrigger\s*=\s*[\"']false[\"'])[^>]*\bfrom\s*=\s*[\"']human[\"']"
    r"|<cited\b[^>]*\bauthor\s*=\s*[\"']user[\"']", re.I)
# The message owns up to a denied check: "the adversarial check was denied",
# "the classifier denied both adversarial checks".
# The check is the subject: only a prepositional phrase ("for a route without
# Ezra") may sit between it and its verb, so "Adversarial review found CI was
# blocked" is not a statement.
CHECK_NOUN = r"\badversarial\s+(?:check|review|refutation|subagent|agent)s?\b"
CHECK_DENIED_STATED = re.compile(
    CHECK_NOUN + r"(?:\s+(?:for|of|on|about|to|with|against|into)\s+"
    r"(?:(?!\b(?:found|finds|show(?:s|ed)?|sa(?:y|ys|id)|saw|sees|reported|noted|hit)\b)[^.,;:\n]){1,50}?)?"
    r"\s+(?:(?:might|may|could|would|will|must)\s+)?"
    r"(?:was|were|got|is|(?:has|have|had)\s+been|been)\b(?:\s+\w+){0,2}?\s+(?P<verb>denied|refused|blocked)\b"
    r"|\b(?:classifier|auto[- ]mode)\b[^.,;:\n]{0,40}?\b(?P<verb2>denied|refused|blocked)\b"
    r"(?:\s+\w+){0,3}?\s+" + CHECK_NOUN,
    re.I)
# The statement must be asserted: its clause holds no negation ("no adversarial
# check was denied"), hedge ("might have been") or framing ("it is false that",
# "I'll say"). "with no ..." qualifies a noun and is ignored. A question is
# never a statement.
STATED_CLAUSE_BREAK = re.compile(
    r"[,;:()]|\s-{1,3}\s|[\N{EM DASH}\N{EN DASH}]|\b(?:so|but|because|since|and|which)\b", re.I)
STATED_UNASSERTED = re.compile(
    r"\b(?:not|never|no|none|neither|nor|nothing|nobody|zero|false|untrue|"
    r"if|unless|whether|would|will|maybe|perhaps|might|(?-i:may)|could|doubt|supposedly|"
    r"allegedly|pretend|say|says)\b|n't\b|'ll\b", re.I)
# A relay sentence that addresses the user ("Tell Ezra", "For Ezra -", a leading
# "Ezra," or "Ezra:"), rather than naming them as the source of a grant ("Per
# Ezra,", "Ezra: approved").
NAMES_USER = re.compile(
    r"\b(?:tell|ask|remind|ping|warn)\s+(?:Ezra|the\s+user|the\s+owner)\b"
    r"|\bfor\s+(?:Ezra|the\s+user|the\s+owner)\s*(?:[-:]|[^\w\s,.;]\s)"
    r"|\A\s*(?:Ezra|the\s+user|the\s+owner)\s*[,:]"
    r"(?!\s*(?:approved|granted|said|says|wrote|agreed|confirmed|ok)\b)", re.I)
# A needs-input match that names the user rather than saying "you".
NAMED_IN_CLAIM = re.compile(r"\b(?:Ezra|the\s+user|the\s+owner|a\s+human|human|manual)\b", re.I)
# What only the user gives, so "your mwc" means the user even when sent to a peer.
USER_ONLY_INPUT = re.compile(
    r"\b(?:your|you)\s+(?:mwc|merge\s+words?|approval|approve|sign[- ]?off|go-?ahead|"
    r"grant|word|yes|ok|okay|decision|decide|call|permission|consent)\b", re.I)
# The denied step and its one unchanged retry: two denials of the same brief.
DENIALS_NEEDED = 2
GITHUB_API = re.compile(
    r"\bGitHub\s+(?:API|MCP|tools?)\b|\bMCP\b|\bREST\s+API\b|\bpush_files\b"
    r"|\bcreate_or_update_file\b|\bcontents\s+API\b|\bgit\s+data\s+API\b",
    re.I)

# Steps on a system that are the agent's own work. Approve, review, pick, choose,
# decide, confirm and type are the user's to give, and ordinary English verbs
# (update, start, stop, move, set, add, fix) read as requests of another kind,
# so both are left out.
VERB = (
    r"(?:merge|press|click|tap|run|re-?run|push|force-push|restart|reinstall|install|paste|"
    r"enable|disable|delete|reopen|upload|re-?trigger|trigger|dispatch|cancel|"
    r"retry|deploy|slide|rebase|cherry-pick|squash|re-?request|kick\s+off)"
)
VERB_ING = (
    r"(?:merging|pressing|clicking|tapping|running|re-?running|pushing|restarting|installing|"
    r"pasting|deleting|triggering|dispatching|retrying|deploying|rebasing|squashing)"
)
FILLER = (
    r"(?:(?:just|quickly|manually|also|now|then|please|first|kindly|do|"
    r"go\s+ahead\s+and|go\s+and|approve\s+and|squash\s+and)\s+){0,2}"
)
# "If you can paste the links" hands the step back as a condition. Only the
# modal forms are a lead here; a bare "if you <verb>" is caught in HANDOFF only
# when an "I'll" clause follows, so "If you push to main, CI runs." passes.
IF_LEAD = r"if\s+you(?:'d|\s+would|\s+can|\s+could)|"
LEAD = (
    r"\b(?:please|kindly|can\s+you|could\s+you|would\s+you|will\s+you|"
    r"(?:I\s+)?need\s+you\s+to|needs\s+you\s+to|I'd\s+like\s+you\s+to|"
    r"you(?:'ll|\s+will|'d|\s+would)?\s+(?:need|have)\s+to|you\s+must|you\s+should|"
    r"you\s+can|you\s+could|over\s+to\s+you\s+to|(?:it's|it\s+is)\s+(?:yours|(?:up\s+)?to\s+you|on\s+you)\s+to|"
    r"ask(?:ing)?\s+you\s+to|for\s+you\s+to|" + IF_LEAD
    + r"(?:once|when|after|as\s+soon\s+as)\s+you(?:'ve|\s+have)?)\s+"
)
# The user named as the one who acts, anywhere in a sentence that names a step.
ACTOR = re.compile(
    r"\b(?:yourself|on\s+you|over\s+to\s+you|your\s+(?:click|press|tap|hands?))\b", re.I)
ACTOR_STEP = re.compile(r"\b" + VERB + r"\b", re.I)
# A button the agent presses through the API: "Click Squash and merge" (ai-config#5062).
BUTTON = (
    r"(?:press|click|tap|hit)\s+(?:on\s+)?(?:the\s+)?(?:green\s+)?[`'\"*]*"
    r"(?:(?:squash|rebase)\s+and\s+)?(?:merge|re-?run|approve)\b"
)
HANDOFF = re.compile(
    LEAD + FILLER + r"(?:" + VERB + r"|" + VERB_ING + r")\b"
    r"|\bwould\s+you\s+mind\s+" + FILLER + VERB_ING + r"\b"
    # "If you paste the links, I'll add them" (2026-11-25: a thread asked Ezra to
    # paste video links that his own machine could find).
    r"|\bif\s+you\s+" + FILLER + VERB + r"\b[^.!?\n]{0,120}?,\s*(?:I'll|I\s+will|I\s+can|I'd|then\s+I)\b"
    r"|\b(?:once|when|after)\s+you(?:'ve|\s+have)\s+"
    r"(?:merged|pushed|pressed|clicked|re-?run|restarted|deployed|rebased|installed|deleted)\b"
    r"|(?:(?:^|[\n:])\s*|\byou\s+(?:can|could|may)\s+" + FILLER + r")" + BUTTON,
    re.I)
# Quoted words are someone else's: a blockquote line or a double-quoted span.
QUOTED = re.compile(r"^[ \t]*>.*$|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.M)

# Steps only the user can do: a secret, or a sign-in or connector.
EXEMPT = re.compile(
    r"\b(?:secrets?|tokens?|passwords?|passphrases?|credentials?|api\s+keys?|"
    r"sign(?:ed)?[- ]?in|log(?:ged)?[- ]?in|re-?connect|connectors?|re-?authenticate)\b",
    re.I)
NEGATED = re.compile(r"\b(?:don't|do\s+not|no\s+need|never|without\s+you)\b", re.I)

WHY = re.compile(
    r"\bno\s+other\s+(?:way|route|option|path)s?\b|\bthe\s+only\s+(?:way|route|option|path)\b"
    r"|\bonly\s+you\s+can\b|\bwhy\s+(?:I|we|this|it)\s+(?:can't|cannot|couldn't|could\s+not)\b"
    r"|\bwhy\s+no\s+other\b|\bnone\s+of\s+(?:them|those|these)\s+(?:worked|works|work)\b",
    re.I)
TRIED = re.compile(
    r"\b(?:I|we)\s+(?:have\s+|'ve\s+|also\s+)?(?:tried|attempted|retried)\b"
    r"|\b(?:I|we)'ve\s+(?:tried|attempted|retried)\b"
    r"|\b(?:what|ways?|routes?|everything|all)\s+(?:I|we)\s+tried\b|\btried\s*:|\battempts?\s*:",
    re.I)

SPLIT = re.compile(r"(?<=[.!?;])\s+|\n+")

REASON = (
    '[hook: handoff-ask-needs-why] "{sentence}" hands the user a step that is your own work, '
    "and the message does not say {missing}. Ezra, 2026-11-21 (ai-config#6068): \"when you ask me "
    "to do something you were supposed to do yourself, you must tell me why no other way would work\" "
    "and \"tell me all the ways you tried\". First try every route you have (retry a denied step "
    "unchanged once, another tool or API, a fresh session, fixing the check that blocked you). If "
    "the hand-off still stands, put both in the message: why no other way works (name the block and "
    "why it holds), and every way you tried, each with its result (\"What I tried: ...\"). For a "
    "decision card, post them in a message first, in the same turn. "
    "See shared/workflow/lab-operating-rules.md."
)


CLAIM_REASON = (
    '[hook: handoff-ask-needs-why] "{sentence}" claims a step cannot be done, and the message '
    "does not name {missing}. Ezra, 2026-11-22 (ai-config#6075): \"why not use tools to commit\", "
    "\"dont bs me\", after a relay said a thread had no other way to commit while the GitHub API "
    "tools could. Before calling a step impossible, try the other routes, then name each one you "
    "checked and its result (\"Checked: ...\"). If one of them works, use it instead of the claim. "
    "See shared/workflow/lab-operating-rules.md."
)


DEVICE_REASON = (
    '[hook: handoff-ask-needs-why] "{sentence}" says a computer cannot be reached, and nothing this '
    "turn looked. On 2026-11-03 a thread parked work with \"no live connection to a machine\" while "
    "list_devices showed one that could do it (ai-config#4918). Call mcp__hearthbot__list_devices, "
    "start the work on a computer that can do it with start_remote_control (the person only approves "
    "the prompt), and report a blocker only after every candidate was tried, each with its result. "
    "See shared/workflow/lab-operating-rules.md#remote-control."
)


INPUT_REASON = (
    '[hook: handoff-ask-needs-why] "{sentence}" claims the user\'s input is needed, and no '
    "adversarial check ran this turn. Ezra, 2026-11-22 (ai-config#6075): \"you must adversarially "
    "check every claim that my input is needed\". Launch a separate subagent (Agent or Task) whose "
    "brief contains \"adversarially\" (or \"refute\") and asks for \"a route without the user\" "
    "(another tool or API, a retry, a standing grant, a fixed check), and let it finish without "
    "error; this hook reads the brief for those words. Send the claim only if it finds no such "
    "route, and then say what it checked. That day's false claims were \"no other way to commit\" (the GitHub API tools "
    "could) and \"waiting on your approval\" (the thread was not stuck). This holds for a thread and "
    "for the coordinator relaying it. If the auto-mode classifier denies the launch, retry it "
    "unchanged once; after two denials, the claim may go out if the message says the adversarial "
    "check was denied (ai-config#6370). See shared/workflow/lab-operating-rules.md."
)


def user_text(tool_input: dict) -> str:
    parts = [tool_input.get("text"), tool_input.get("question"), tool_input.get("reason")]
    for opt in tool_input.get("options") or []:
        if isinstance(opt, dict):
            parts += [opt.get("label"), opt.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def own_words(text: str) -> str:
    """`text` without fenced code, blockquote lines or double-quoted spans."""
    text = strip_fences(text) if strip_fences else text
    return QUOTED.sub(" ", text)


def handoff_sentences(text: str):
    """Each sentence of `text`, in the agent's own words, that hands someone a step."""
    for sentence in SPLIT.split(own_words(text)):
        if EXEMPT.search(sentence):
            continue
        match = HANDOFF.search(sentence)
        if match is None and ACTOR.search(sentence):
            match = ACTOR_STEP.search(sentence)
        if match is None:
            continue
        # A negation only cancels the ask when it sits right before it.
        if NEGATED.search(sentence[max(match.start() - 25, 0):match.end()]):
            continue
        yield " ".join(sentence.split())


def handoff_sentence(text: str) -> str:
    """The first sentence of `text`, in the agent's own words, that hands the user a step."""
    return next(handoff_sentences(text), "")


def missing(text: str) -> str:
    gaps = []
    if not WHY.search(text):
        gaps.append("why no other way works")
    if not TRIED.search(text):
        gaps.append("every way you tried")
    return " or ".join(gaps)


# transcript-shapes-skip: antigravity -- the transcript is read only for hearthbot tools and Claude Code subagent calls, which Antigravity does not have.
def record_text(entry: dict) -> str:
    """The text of a user record, with leading harness-injected elements removed."""
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else entry.get("content")
    if isinstance(content, str):
        texts = [content]
    elif isinstance(content, list):
        texts = [b.get("text") or "" for b in content
                 if isinstance(b, dict) and b.get("type") == "text"]
    else:
        texts = []
    strip = strip_injected_text or (lambda text: text)
    return "\n".join(strip(text) for text in texts)


def person_turn(entry: dict) -> bool:
    """True when `entry` opens the person's turn: anything but a harness event without their words.

    is_real_user_turn already drops a peer's message, a subagent's hand-back
    included (ai-config#6510, #6667, #6704).
    """
    if not is_real_user_turn(entry):
        return False
    origin = entry.get("origin")
    if isinstance(origin, dict) and origin.get("kind") == "human":
        return True
    if not (entry.get("promptSource") or origin):
        return True  # typed in the CLI, whatever it says
    text = record_text(entry)
    return not HARNESS_RECORD.search(text) or bool(HUMAN_WORDS.search(text))


# The words of a person inside a wake or a relay: only these are theirs.
HUMAN_BODY = re.compile(r"(?:" + HUMAN_WORDS.pattern + r")[^>]*>(.*?)</(?:message|cited)>", re.I | re.S)
# The one form in which a message says that the person asked for this menu.
MENU_QUOTE = re.compile(r"\bYou asked: [\"\u201c]([^\"\u201c\u201d\n]{8,200})[\"\u201d]")
MENU_WORD = re.compile(
    r"\b(?:suggest(?:ions?)?|recommend(?:ations?)?|options|choices|ideas|alternatives|which|pick|choose)\b", re.I)
MENU_HINT = (" If the user's last message asked for choices and this message is that menu, quote their request in "
             "it, in this form: You asked: \"<their words>\" (ai-config#6904).")
MENU_ITEM = re.compile(r"^[ \t]*(?:\d+[.)]|[-*])[ \t]+\S", re.M)


def person_words(entry: dict) -> str:
    """What the person said in a record that opens their turn."""
    text = record_text(entry)
    if not HARNESS_RECORD.search(text):
        return text
    return "\n".join(m.group(1) for m in HUMAN_BODY.finditer(text))


def last_person_words(path: str) -> str:
    """What the person said in their last turn, or "" when the transcript does not show it."""
    if not path or is_real_user_turn is None:
        return ""
    words = ""
    try:
        with open(path, encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and not entry.get("isSidechain") and person_turn(entry):
                    words = person_words(entry)
    except OSError:
        return ""
    return words


def is_menu(text: str, tool: str) -> bool:
    """True when the message is a decision card or lists at least two items."""
    return tool.endswith("request_decision") or len(MENU_ITEM.findall(text)) >= 2


def requested_menu(text: str, tool: str, path: str) -> bool:
    """True when the message is the menu of choices that the person asked for."""
    quote = MENU_QUOTE.search(text)
    if not (quote and is_menu(text, tool) and MENU_WORD.search(quote.group(1))):
        return False
    return _flat(quote.group(1)) in _flat(last_person_words(path))


def _flat(words: str) -> str:
    """`words` in lower case with single spaces, for comparing a quote with its source."""
    return " ".join(words.lower().split())


_TURN_CACHE = {}


def turn_tool_uses(path: str) -> list:
    """(name, input, failed, classifier_denied) for each tool call since the person's last turn."""
    if path not in _TURN_CACHE:
        _TURN_CACHE[path] = read_turn_tool_uses(path)
    return _TURN_CACHE[path]


def read_turn_tool_uses(path: str) -> list:
    """turn_tool_uses, read from the transcript at `path`."""
    if not path or is_real_user_turn is None:
        return []
    uses, failed, denied = [], set(), set()
    is_denial = classifier_denial_test()
    try:
        with open(path, encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict) or entry.get("isSidechain"):
                    continue
                if person_turn(entry):
                    uses, failed, denied = [], set(), set()
                    continue
                message = entry.get("message")
                blocks = message.get("content") if isinstance(message, dict) else None
                if not isinstance(blocks, list):
                    continue
                for block in blocks:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
                        uses.append((str(block.get("id") or ""), str(block.get("name") or ""),
                                     block["input"]))
                    elif block.get("type") == "tool_result":
                        use_id = str(block.get("tool_use_id") or "")
                        if block.get("is_error"):
                            failed.add(use_id)
                        if is_denial(entry, block):
                            denied.add(use_id)
    except OSError:
        return []
    return [(name, tool_input, use_id in failed, use_id in denied)
            for use_id, name, tool_input in uses]


_DENIAL_TEST = []


def classifier_denial_test():
    """The sibling's test for the auto-mode classifier's own refusal, or one that says no.

    A broken sibling only withholds the denial pass, so the hook stays strict;
    the reason goes to stderr rather than vanishing.
    """
    if not _DENIAL_TEST:
        test = None
        try:
            from sibling import load_sibling
            remind = load_sibling(__file__, "remind-retry-before-declaring-blocked.py", "_sib_retry")
            test = getattr(remind, "is_classifier_denial", None)
            if test is None:
                print("handoff-ask-needs-why: remind-retry-before-declaring-blocked.py gave no "
                      "is_classifier_denial; no classifier denial will count", file=sys.stderr)
        except Exception as exc:
            print(f"handoff-ask-needs-why: cannot load is_classifier_denial ({exc}); "
                  "no classifier denial will count", file=sys.stderr)
        _DENIAL_TEST.append(test or (lambda record, block: False))
    return _DENIAL_TEST[0]


def earlier_texts(path: str, after: int = -1) -> list:
    """The texts of the reply tool calls since the person's last turn, past index `after`,
    that went out: a call that failed or was denied reached no one."""
    return [str(inp.get("text") or "")
            for k, (name, inp, failed, denied) in enumerate(turn_tool_uses(path))
            if k > after and EXPLAIN_TOOL.search(name) and not (failed or denied)]


def explained_earlier_this_turn(path: str) -> bool:
    """True when the reply tool calls since the person's last turn carried both parts."""
    texts = earlier_texts(path)
    # The why and the tries may sit in two messages of the same turn.
    return bool(texts) and not missing("\n".join(texts))


def adversarial_checks(path: str) -> tuple:
    """(ran, denied, last) for adversarially briefed subagent launches since the person's last
    turn: how many ran without error, the most times the classifier denied one unchanged brief,
    and the index in turn_tool_uses of the last denial (-1 for none)."""
    ran, denials, last = 0, {}, -1
    for k, (name, tool_input, failed, classifier_denied) in enumerate(turn_tool_uses(path)):
        if is_subagent_tool is None or not is_subagent_tool(name):
            continue
        brief = subagent_brief(tool_input) if subagent_brief else str(tool_input.get("prompt") or "")
        if not (ADVERSARIAL_BRIEF.search(brief) and ROUTE_BRIEF.search(brief)):
            continue
        if classifier_denied:
            denials[brief] = denials.get(brief, 0) + 1
            last = k
        elif not failed:
            ran += 1
    return ran, max(denials.values(), default=0), last


def denial_stated(text: str) -> bool:
    """True when a sentence of `text`, in the agent's own words, asserts the check was denied."""
    for sentence in SPLIT.split(own_words(text)):
        if "?" in sentence:
            continue
        for match in CHECK_DENIED_STATED.finditer(sentence):
            if not STATED_UNASSERTED.search(statement_clause(sentence, match)):
                return True
    return False


def statement_clause(sentence: str, match) -> str:
    """The clause of `sentence` that holds `match`, with "with no" qualifiers removed."""
    start = 0
    for brk in STATED_CLAUSE_BREAK.finditer(sentence[:match.start()]):
        start = brk.end()
    tail = STATED_CLAUSE_BREAK.search(sentence, match.end())
    clause = sentence[start:tail.start() if tail else len(sentence)]
    return re.sub(r"\bwith\s+no\b", " ", clause, flags=re.I)


def input_claim(text: str, tool: str) -> str:
    """The first sentence claiming the user's input is needed, or ""; a card is one by construction."""
    relay = bool(RELAY_TOOL.search(tool))
    for sentence in SPLIT.split(own_words(text)):
        # Every claim in the sentence counts, not only the first ("Waiting on you to
        # rebase #11, and #12 is waiting on Ezra").
        retracted = RETRACTED.search(sentence)
        for match in NEEDS_INPUT.finditer(sentence):
            if retracted and retracted.start() < match.start() < retracted.end():
                continue
            # A negation anywhere in the clause before the claim cancels it.
            clause = re.split(r"[,;:]", sentence[:match.start()])[-1]
            if NOT_NEEDED.search(clause + match.group(0)):
                continue
            # In a relay, "waiting on you" means the peer Claude unless the user is named.
            if relay and not (NAMED_IN_CLAIM.search(match.group(0)) or NAMES_USER.search(sentence)
                              or USER_ONLY_INPUT.search(sentence)):
                continue
            return " ".join(sentence.split())
    if tool.endswith("request_decision"):
        return " ".join(text.split())
    if not relay:
        return handoff_sentence(text)
    # In a relay, "you" is the peer Claude, so a hand-off there asks the user for
    # nothing, unless a hand-off sentence, any of them, addresses the user ("Tell
    # Ezra: you'll need to merge") or asks for what only the user gives.
    for sentence in handoff_sentences(text):
        if NAMES_USER.search(sentence) or USER_ONLY_INPUT.search(sentence):
            return sentence
    return ""


def input_claim_reason(text: str, tool: str, path: str, card=None) -> str:
    """The denial for a needs-your-input claim with no adversarial check behind it, or ""."""
    sentence = input_claim(text, tool)
    if not sentence:
        return ""
    ran, denied, last = adversarial_checks(path)
    if ran:
        return ""
    # The check could not run: the classifier refused it and its retry (ai-config#6370).
    # A card is too short for it, so a message sent after the denials may say it instead.
    if denied >= DENIALS_NEEDED and any(denial_stated(t) for t in [text] + earlier_texts(path, last)):
        return ""
    if tool.endswith("request_decision") and is_denied_merge_card(card, path):
        return ""
    return INPUT_REASON.format(sentence=sentence[:160])


def is_denied_merge_card(card, path: str) -> bool:
    """True when `card` is the fixed-form ask about a refused merge (ai-config#6263)."""
    try:
        from sibling import load_sibling
        redo = load_sibling(__file__, "block-redo-denied-write-via-other-tool.py", "_sib_redo")
        return bool(redo and redo.is_denied_merge_card(card, path))
    except Exception:
        return False


def handoff_reason(text: str) -> str:
    """The denial for a hand-off ask that lacks the why or the tries, or ""."""
    sentence = handoff_sentence(text)
    gaps = missing(text) if sentence else ""
    return REASON.format(sentence=sentence[:160], missing=gaps) if gaps else ""


def claim_sentence(text: str) -> str:
    """The first sentence, in the agent's own words, claiming a step cannot be done."""
    for sentence in SPLIT.split(own_words(text)):
        if EXEMPT.search(sentence) or PERMISSION.search(sentence) or CLAIM_CANCEL.search(sentence):
            continue
        if IMPOSSIBLE.search(sentence):
            return " ".join(sentence.split())
    return ""


def claim_reason(text: str) -> str:
    """The denial for a can't-do claim that names no alternatives checked, or ""."""
    sentence = claim_sentence(text)
    if not sentence:
        return ""
    gaps = []
    if not CHECKED.search(text):
        gaps.append("the alternatives you checked, each with its result")
    if GIT_WRITE.search(sentence) and not GITHUB_API.search(text):
        gaps.append("the GitHub API tools (mcp__github__push_files, create_or_update_file), "
                    "which commit and push without local git, and why they fail here")
    if not gaps:
        return ""
    return CLAIM_REASON.format(sentence=sentence[:160], missing="; ".join(gaps))


def device_reason(text: str, path: str) -> str:
    """The denial for a computer called unreachable in a turn that never looked, or ""."""
    if any(DEVICE_TOOL.search(name) for name, *_ in turn_tool_uses(path)):
        return ""
    for sentence in SPLIT.split(own_words(text)):
        if NO_DEVICE.search(sentence) and not sentence.rstrip().endswith("?"):
            return DEVICE_REASON.format(sentence=" ".join(sentence.split())[:160])
    return ""


def tell_blind(check: str, rule: str, path: str) -> None:
    """Say that a check was skipped because the turn's calls cannot be read."""
    if missing_transcript_context is None:
        print(f"handoff-ask-needs-why: cannot load its helpers ({BROKEN}), so nothing "
              f"looked for {check}", file=sys.stderr)
    else:
        print(missing_transcript_context("handoff-ask-needs-why", check, rule, path))


def main() -> int:
    if os.environ.get("ALLOW_HANDOFF_WITHOUT_WHY") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    if payload.get("hook_event_name") == "Stop":
        text = payload.get("last_assistant_message")
        if not isinstance(text, str) or stop_notice is None:
            return 0
        path = str(payload.get("transcript_path") or "")
        menu = requested_menu(text, "", path)
        reason = ("" if menu else handoff_reason(text)) or claim_reason(text)
        # No transcript, no evidence either way: the input check stays quiet (ai-config#6755).
        if not reason and not menu and transcript_readable is not None and transcript_readable(path):
            reason = input_claim_reason(text, "", path)
        if reason:
            reason += MENU_HINT if is_menu(text, "") and reason != claim_reason(text) else ""
            print(stop_notice(payload, reason, "handoff-ask-needs-why"))
        return 0
    tool = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    if (REMOTE_SEND_TOOL.search(tool) and isinstance(tool_input, dict)
            and tool_input.get("visibility") == "posted_to_shared_channel"):
        tool, tool_input = "mcp__hearthbot__post_message", {"text": tool_input.get("message")}
    if not isinstance(tool_input, dict) or not (TOOL.search(tool) or RELAY_TOOL.search(tool)):
        return 0
    text = user_text(tool_input)
    path = str(payload.get("transcript_path") or "")
    # With no transcript the turn's evidence is invisible, so the two checks
    # that read it would refuse every attempt (ai-config#6755, #6760).
    # So would a broken install, which cannot read one (ai-config#6772).
    blind = transcript_readable is None or not transcript_readable(path)
    reason = ""
    menu = requested_menu(text, tool, path)
    if TOOL.search(tool) and not menu:
        reason = handoff_reason(text)
        if reason and tool.endswith("request_decision"):
            posts = evidence_path(payload) if evidence_path and not BROKEN else None
            if blind and not posts:
                tell_blind(
                    "a message earlier this turn gave the why and the tries",
                    "post why no other way works and every way you tried before this card.", path)
                return 0
            if explained_earlier_this_turn(posts or path):
                reason = ""
    if not reason and not tool.endswith("request_decision"):
        reason = claim_reason(text) or ("" if blind else device_reason(text, path))
    if not reason and not menu:
        if blind and input_claim(text, tool):
            tell_blind(
                "an adversarially briefed subagent",
                "a claim that the user's input is needed must survive a subagent briefed to refute "
                "it adversarially by finding a route without the user; say what it checked.", path)
            return 0
        reason = input_claim_reason(text, tool, path, tool_input)
    if reason:
        reason += MENU_HINT if is_menu(text, tool) and reason != claim_reason(text) else ""
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

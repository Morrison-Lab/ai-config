#!/usr/bin/env python3
"""PreToolUse and Stop: do not ask the user for hand work the agent can do itself.

ai-config#4698; shared/workflow/lab-operating-rules.md. Ezra, 2026-10-23:
"don't make me intervene manually to prompt threads to \"go\" if there's any
other way", and no merge buttons or manual steps. Blocks (deny) a user-visible
reply tool call (mcp__hearthbot__reply, post_message, update_message,
edit_message) whose text asks the user to

  * type "go" (or similar) into a Remote Control / RC session;
  * pass text on to a Remote Control / RC session ("paste this into the RC
    session"; ai-config#6864). start_remote_control delivers it;
  * click or press a Merge button, or merge a PR themselves;
  * paste, append, or hand-add text into a file or settings (Ezra, 2026-10-26:
    "never ask me to paste anything into a file; always give me a script-based
    command to run that does it for me");
  * say when to start the agent's own next step ("tell me when to re-check
    and I'll merge"; ai-config#4955). The agent schedules the step with
    send_later or a PR-activity subscription and reports the state instead;
  * prompt the next open item, such as by saying "next" (Ezra, 2026-12-22:
    "always be working on something");
  * type or run a shell command in their own terminal (Ezra, 2026-10-29,
    ai-config#4842: "don't make me do anything myself unless there's absolutely
    no other way; instead, ask me for permission to do it for me"). This
    replaces the earlier fallback of handing one script command. A message that
    names a secret, token, password or credential is exempt, because those
    steps cannot be done for him.

The denial points at the substitute: start a fresh session on an already
approved environment with the brief as its opening task, retry a denied step
once, for merges ask for the plain `mwc` word, and for a file edit write an
idempotent script, test it, ask permission, and run it yourself (ai-config#4842
replaced the earlier fallback of giving the user one command to run it).
Fails open on parse trouble.

Stop (ai-config#5797): a plain Claude Code final message is no tool call, so the
PreToolUse matcher never saw it. On 2026-11-17 a lds session told Ezra "merge them
in the GitHub UI" and "type `mwc all` in a local session". The Stop event scans
the final assistant message (fenced code blocks removed) with the same asks and
blocks the stop once per turn through `stop_notice`, so the agent reads the
reason and rewrites the message.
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
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")
from agent_notice import stop_notice  # noqa: E402 -- reaches the agent (ai-config#4796)

try:
    from fences import strip_fences
except Exception:  # broken install: scan the message unstripped
    strip_fences = None

REPLY_TOOL = re.compile(r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message)$")

FILE_ASK = "a paste or hand-edit of a file"
COMMAND_ASK = "a shell command for the user to type or run"
RELAY_ASK = ("text for the user to pass on to a Remote Control session (call "
             "start_remote_control again with it; it reaches the running session)")
TRIGGER_ASK = "the user's word to start the agent's own next step"
ADMIN_ASK = "a GitHub admin step (create a repository or ruleset) the user's own computer can do"

# A secret has to be entered by the user, so a message about one may hand over
# a command (ai-config#4842).
SECRET = re.compile(r"\b(?:secrets?|tokens?|passwords?|passphrases?|credentials?|api keys?)\b", re.I)

# Imperative lead-in: a sentence start, or a polite or modal lead-in.
LEAD = r"(?:(?:^|[.!?\n:]\s*)|\b(?:please|you can|you could|can you|could you|just|then|but|and|or|so)\s+)"
# Short words such as cd, gh and sh are ordinary English or product names, so they are
# left to the "in your terminal" form. git and brew need a subcommand after them, and
# curl a flag or URL, because curl and brew are also ordinary nouns.
SHELL_WORD = (
    r"(?:(?:ssh|bash|zsh|python3?|Rscript|sudo)"
    r"|git(?=\s+(?:push|pull|clone|fetch|checkout|merge|rebase|reset|commit|add|status|log|remote|config|submodule)\b)"
    r"|brew(?=\s+(?:install|update|upgrade|uninstall|tap|services|list|doctor)\b)"
    r"|curl(?=\s+(?:-|https?:|'|\")))")

# A sentence that hands over one command running a script is the substitute the
# rule asks for. It exempts a paste-like clause only in the same sentence; a script
# named in another sentence does not. A reply that pairs an ask with a script in
# separate sentences is denied and rewritten as the script alone, which is the point.
SCRIPT_COMMAND = re.compile(
    r"\b(?:run(?:s|ning)?|use|execute)\b[^.,;\n]{0,40}"
    r"\b(?:python3?|bash|sh|Rscript)\s+[~/.\w-]+\.(?:py|sh|R)\b",
    re.I)
# A sentence ends at ., ! or ? plus whitespace, but not after e.g., i.e., vs. or etc.
SENTENCE_BREAK = re.compile(
    r"(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bvs\.)(?<!\betc\.)(?<=[.!?])\s+|\n+",
    re.I)

# A file cue unambiguous enough that add, put and copy, which are ordinary code
# verbs, can rely on it, and that "config dict" or "settings object" do not trip.
FILE_CUE = (
    r"(?:\bfile\b|\.json\b|\.ya?ml\b|\.toml\b|~/"
    r"|\b(?:the|your) (?:settings|config)\s*(?:[.!?]|\n|$))"
)

# Filler inside one ask: stays within a sentence, so it never crosses ? or !, and
# passes a period only inside a name (settings.json) or after e.g., i.e., vs., etc.
ABBREV = r"\b(?:e\.g|i\.e|vs|etc)\."
FILL = r"(?:[^.,\n!?]|\.(?=\S)|" + ABBREV + r")"
PASTE_FILL = r"(?:[^.\n!?]|\.(?=\S)|" + ABBREV + r")"

TO_RC_SESSION = (
    r"\b(?:to|into|in|on)\s+(?:the|that|your|its|this)\s+(?:[\w-]+\s+){0,2}?"
    r"(?:remote control\b(?!\s+(?:plan|docs?|page|settings|guide|notes)\b)|RC\s+session\b)")

ASKS = (
    ("a manual 'go' in a Remote Control session", re.compile(
        r"\b(?:type|say|send|reply|enter|answer)\s+(?:with\s+)?[`'\"*]*go\b[`'\"*]*[^.\n]{0,60}"
        r"\b(?:remote control|RC|session|device)\b"
        r"|\b(?:remote control|RC)\b[^.\n]{0,80}\b(?:type|say|send|reply|enter)\b[^.\n]{0,40}[`'\"*]\bgo\b",
        re.I)),
    # The agent hands a running session new work itself (ai-config#6864).
    # Without a "please" or "you can", only a sentence that opens with "paste", or
    # with another hand-over verb plus "this" or "the following", is an ask:
    # "2. Send it to the RC session" may be the agent's own step, and "Type checks
    # pass in the RC session" is a report. A plain line break opens no sentence.
    (RELAY_ASK, re.compile(
        r"(?:\b(?:please|you can|you could|can you|could you|would you|will you"
        r"|you(?:'ll|\s+will)?\s+(?:need to|have to|must|should))\s+"
        r"(?:paste|relay|forward|type|enter|send|copy|pass)"
        r"|(?:^|(?<!\d)[.!?]\s|\n[ \t]*\n|\n(?=[ \t]*(?:[-*]|\d+\.)[ \t]))"
        r"[ \t]*(?:(?:[-*]|\d+\.)[ \t]+)?\*{0,2}"
        r"(?:paste|(?:relay|forward|type|enter|send|copy|pass)\s+(?:this|these|the following)))"
        r"\b[^.\n]{0,60}?" + TO_RC_SESSION, re.I)),
    # The agent's own next step must not wait on the user's word (Ezra via the
    # coordinator, 2026-11-04, ai-config#4955): schedule it with send_later or a
    # PR-activity subscription instead.
    (TRIGGER_ASK, re.compile(
        r"\b(?:tell|ping|message|notify|signal)\s+me\s+(?:when|if|to)\b[^.\n]{0,80}"
        r"\b(?:re-?check|check again|check back|merge|continue|proceed|resume|retry|go ahead)\b"
        r"|\blet\s+me\s+know\s+when\b[^.\n]{0,80}"
        r"\b(?:re-?check|check again|check back|merge|continue|proceed|resume|retry)\b"
        r"|\bsay\s+when\b[^.\n]{0,60}\bI(?:'ll| will)\b"
        r"|\b(?:I(?:'ll| will)|I am|I'm)\s+wait(?:ing)?\s+for\s+(?:you|Ezra)\s+to\s+(?:say|tell|ping|type|give)\b",
        re.I)),
    # The next open item never waits on the word "next" (Ezra, 2026-12-22:
    # "always be working on something"; keep-agent-on-backlog.md).
    (TRIGGER_ASK, re.compile(
        r"(?:" + LEAD + r")"
        r"(?:say|type|send|reply|write)(?:\s+with)?(?:\s*:\s*|\s+)"
        r"(?:[`'\"*]+next[`'\"*]+"
        # A bare next counts only as the whole object: what follows it directly is
        # fixed, so "write next chapter" is not this ask.
        r"|next(?=[.!,]?(?:\s*$|\s*\n)|[.!,]\s|\s+(?:and\s+I\b|to\s+(?:start|continue|begin)\b"
        r"|(?:when(?:ever)?|if)\s+you)))"
        # Only a question that opens a sentence, so "they want me to" passes.
        + r"|(?:^|[.!?\n:]\s*)(?:(?:(?:do\s+you\s+)?want|would\s+you\s+like)\s+me|(?:shall|should)\s+I)\s+(?:to\s+)?"
        r"(?:start|begin|take(?:\s+on)?|pick\s+up|move\s+(?:on\s+)?to|continue\s+(?:to|with))\s+"
        r"(?:on\s+)?the\s+next\b"
        r"|\bready\s+(?:for|to\s+start)\s+the\s+next\b[^.\n]{0,40}\bwhen(?:ever)?\s+you(?:['\u2019]re|\s+are)\b",
        re.I)),
    # "Tell me when you want the next batch started" (ai-config#7113). The
    # next item must be started, or end the sentence, so that "if you want
    # the exam moved to next week" stays an ordinary question.
    (TRIGGER_ASK, re.compile(
        r"\b(?:(?:tell|ping|message|notify|signal)\s+me|let\s+me\s+know)\s+(?:when|if|once|whether)\s+"
        r"(?:you(?:\s+want|\s+would\s+like|['\u2019]d\s+like)\s+"
        r"(?:me\s+to\s+(?:start|begin|launch|take(?:\s+on)?)\s+(?:on\s+)?the\s+next\b"
        r"|the\s+next\s+\w+(?:(?:\s+\w+)?\s+(?:started|begun|launched)\b|(?=\s*(?:[.!?]|$|\n))))"
        r"|you(?:['\u2019]re|\s+are)\s+ready\s+(?:for|to\s+start)\s+the\s+next\b"
        r"|(?:to|I\s+(?:should|can))\s+(?:start|begin|launch)\s+(?:on\s+)?the\s+next\b)",
        re.I)),
    # A purpose or timing clause before the verb: "To start them, send:
    # next" (ai-config#7113). Here next must end the sentence, so debugger
    # and loop prose ("to resume, type 'next' at the prompt") passes.
    (TRIGGER_ASK, re.compile(
        r"\b(?:to\s+(?:start|begin|continue|resume|launch|proceed)\b"
        r"|(?:when(?:ever)?|once|if)\s+you(?:['\u2019]re|\s+are)\s+ready\b)"
        r"[^.\n]{0,60}?,\s*(?:just\s+)?(?:say|send|reply)(?:\s+with)?(?:\s*:\s*|\s+)"
        r"(?:the\s+word\s+)?[`'\"*\u2018\u2019\u201c\u201d]*next[`'\"*\u2018\u2019\u201c\u201d]*"
        r"(?=[.!]?\s*(?:$|\n)|[.!]\s|\s+and\s+I\b)",
        re.I)),
    ("a merge button or manual merge", re.compile(
        r"\b(?:click|press|hit|tap)\b[^.\n]{0,30}\bmerge\b[^.\n]{0,20}\bbutton\b"
        r"|\bmerge (?:it|them|the PRs?) (?:yourself|manually|by hand)\b"
        # A merge sent to the GitHub UI (ai-config#5797), as an imperative or a
        # need-to ask. "I cannot merge ... in the UI" has no lead-in and passes.
        r"|(?:" + LEAD + r"|\byou(?:'ll|\s+will)?\s+(?:need to|have to|must|should)\s+)merge\b[^.\n]{0,60}"
        r"\b(?:in|via|through|from|on)\s+the\s+(?:GitHub\s+|GH\s+)?(?:web\s+)?(?:UI|interface|site|website|browser)\b"
        # The typed `mwc` word sent to a local session (ai-config#5797). A plain
        # "type `mwc`" ask is the substitute the rule asks for and passes.
        r"|\b(?:type|say|send|enter|reply)\b[^.\n]{0,15}\bmwc\b[^.\n]{0,40}"
        r"\b(?:locally|local\s+(?:session|terminal|Claude)|in\s+a\s+local)\b",
        re.I)),
    # A GitHub step a cloud thread gets a 403 on, such as creating an org
    # repository, goes to a Remote Control session on Ezra's computer, where gh
    # is signed in as him (Ezra, 2026-12-13: "why didn't you try using a local
    # session", after a thread asked him to create Morrison-Lab/data571).
    (ADMIN_ASK, re.compile(
        r"(?:" + LEAD + r"|\b(?:would you|will you|you(?:'ll|\s+will)?\s+(?:need to|have to|must|should))\s+)"
        r"(?:create|make|set\s+up|add)\b(?:(?!\b(?:for|in|on|of|from|with)\b)[^.\n!?]){0,40}?"
        r"(?:\b(?:repo(?:sitor(?:y|ies))?|repos|ruleset|branch protection)\b"
        r"|\b(?:Morrison-Lab|d-morrison|UCD-SERG|ucdavis)/[\w.-]+\b)",
        re.I)),
    (COMMAND_ASK, re.compile(
        LEAD + r"(?:type|run|paste|enter|execute)\b[^.\n]{0,60}"
        r"\b(?:in|into|on|at)\s+(?:your|the)\s+(?:\w+\s+)?(?:terminal|shell|command line|prompt)\b",
        re.I)),
    (COMMAND_ASK, re.compile(
        LEAD + r"(?:type|run|paste|enter|execute)\b[^.\n]{0,40}?[`'\"]*\b"
        + SHELL_WORD + r"\s+[~/.\w'\"-]",
        re.I)),
    # paste, append and insert are rarely anything but a hand-edit, so a bare
    # settings or config is cue enough after them.
    (FILE_ASK, re.compile(
        r"(?:(?:^|[.!?\n:]\s*)|\b(?:please|you can|you could|can you|could you|just)\s+)(?:paste|append|insert)"
        r"\b" + PASTE_FILL + r"{0,80}\b(?:into|to|in|onto)\b"
        + PASTE_FILL + r"{0,60}(?:" + FILE_CUE + r"|\b(?:settings|config)\s*(?:[.!?]|\n|$))",
        re.I)),
    # add, put and copy are ordinary code verbs, so after a polite lead-in they
    # need the strong file cue.
    (FILE_ASK, re.compile(
        r"\b(?:please|you can|you could|can you|could you|just)\s+(?:add|put|copy)"
        r"\b" + FILL + r"{0,60}?\b(?:into|to|in|onto)\b"
        + FILL + r"{0,40}?" + FILE_CUE,
        re.I)),
    # A bare "Add ... to settings.json" is the plainest hand-add ask. add, put and
    # copy are also ordinary code verbs, so this form needs a strong file cue.
    (FILE_ASK, re.compile(
        r"(?:^|[.!?\n:]\s*)(?:add|put|copy)\b" + FILL + r"{0,60}?\b(?:into|to|in|onto)\b"
        + FILL + r"{0,40}?" + FILE_CUE,
        re.I)),
)

# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
REASON_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages", "no-manual-step-ask.md")
REASON_FALLBACK = ("[hook: no-manual-step-ask] This message asks the user for hand work: {what}. "
                   "Do the step yourself after asking permission. shared/workflow/lab-operating-rules.md.")


def reason_template() -> str:
    """The deny text, read from REASON_FILE; REASON_FALLBACK if it cannot be read."""
    try:
        with open(REASON_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError as exc:
        print(f"no-manual-step-ask: cannot read {REASON_FILE} ({exc}); using the short message", file=sys.stderr)
        return REASON_FALLBACK


def sentence_of(text: str, match: re.Match) -> str:
    """The sentence holding the match's last visible character."""
    ask_end = max(len(text[:match.end()].rstrip()) - 1, 0)
    position = 0
    for piece in SENTENCE_BREAK.split(text):
        start = text.find(piece, position)
        position = start + len(piece)
        if start <= ask_end < position:
            return piece
    return ""


def scripted(text: str, match: re.Match) -> bool:
    """True when the sentence holding the ask's last visible character tells the user to run a script command."""
    return bool(SCRIPT_COMMAND.search(sentence_of(text, match)))


def find_ask(text: str) -> str:
    """The kind of hand work the text asks the user for, or "" when it asks for none."""
    for what, pattern in ASKS:
        for match in pattern.finditer(text):
            if what == FILE_ASK and scripted(text, match):
                continue
            if what == COMMAND_ASK and SECRET.search(sentence_of(text, match)):
                continue
            return what
    return ""


# transcript-shapes-skip: antigravity -- an Antigravity session runs no Claude Code Stop hook, and the Stop payload's last_assistant_message is read first.
def transcript_last_text(path: str) -> str:
    """The text blocks of the last assistant message in a JSONL transcript, or ""."""
    last = ""
    try:
        for event in transcript_records(path):
            if event.get("isSidechain"):
                continue
            message = event.get("message")
            blocks = message.get("content") if isinstance(message, dict) else None
            if event.get("type") != "assistant" or not isinstance(blocks, list):
                continue
            text = "".join(
                b.get("text", "") for b in blocks
                if isinstance(b, dict) and b.get("type") == "text")
            if text.strip():
                last = text
    except OSError:
        return ""
    return last


def stop_text(payload: dict) -> str:
    """The final assistant message of a Stop event, fenced code blocks removed."""
    text = payload.get("last_assistant_message")
    if not isinstance(text, str) or not text.strip():
        path = payload.get("transcript_path") or payload.get("transcriptPath")
        text = transcript_last_text(path) if isinstance(path, str) and path else ""
    return strip_fences(text) if strip_fences else text


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    if payload.get("hook_event_name") == "Stop":
        what = find_ask(stop_text(payload))
        if what:
            print(stop_notice(payload, reason_template().format(what=what), "no-manual-step-ask"))
        return 0
    if not REPLY_TOOL.search(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    text = tool_input.get("text") if isinstance(tool_input, dict) else None
    if not isinstance(text, str):
        return 0
    what = find_ask(text)
    if what:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason_template().format(what=what),
            }
        }))
    return 0


if __name__ == "__main__":
    sys.exit(main())

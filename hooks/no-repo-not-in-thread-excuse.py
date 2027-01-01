#!/usr/bin/env python3
"""PreToolUse: never say a repository isn't in this thread; attach it.

Ezra, 2026-11-12: "cai: never say a repo isn't in a thread; add it". Rule, scope and exemptions:
shared/workflow/no-cant-from-session-excuses.md and this hook's hooks.json "why". A deny because the
shape is lexical (ai-config#4741). `ALLOW_REPO_NOT_IN_THREAD=1` overrides. Fails open on parse trouble."""
import json
import os
import re
import sys

OVERRIDE, APOS = "ALLOW_REPO_NOT_IN_THREAD", r"(?:'|\u2019)"
TOOL = re.compile(r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|request_decision|message_coordinator|message_thread)$")

NEG = (rf"(?:isn{APOS}t|is\s+not|aren{APOS}t|are\s+not|wasn{APOS}t|was\s+not|don{APOS}t|doesn{APOS}t|didn{APOS}t|do\s+not|does\s+not|did\s+not|"
       rf"hasn{APOS}t|haven{APOS}t|has\s+not|have\s+not|can{APOS}t|cannot|can\s+not|couldn{APOS}t|no\s+longer|not)")
MODAL = rf"(?:can{APOS}t|cannot|can\s+not|couldn{APOS}t|unable\s+to|not\s+able\s+to)"
PLACE = rf"(?:the\s+current|this|the|my|our|that|current)\s+(?:project\s+)?(?:thread|session)"
# The place is the thread itself or its repo list: "lds is not in this thread's queue" and "the session log" pass.
TARGET = (rf"\s+(?:{PLACE}(?:{APOS}s\s+(?:github\s+)?(?:repos|repositories|repo\s+(?:scope|list|set)|list\s+of\s+repos|workspace))?"
          r"(?![\w'\u2019])(?!\s+(?!(?:yet|now|so|and|but|or|because|since|anymore|at|as|which|that|until|unless|when|while|for|"
          r"right|today|currently|either|even|i|we|it|you|is|was)\b)[a-z])|my\s+(?:repos|repositories)\b|the\s+(?:repos|repositories)\s+(?:attached|available|in|for)\b)")
SUBJ_NEG = re.compile(
    rf"(?:\b{NEG}\s+(?:(?:yet|currently|actually|even|already|really|been)\s+){{0,2}}(?:in|on|within|part\s+of|among|one\s+of|"
    rf"(?:attached|added|accessible|reachable|configured)(?:\s+(?:to|in|into|from|on|for))?)"
    rf"|\b(?:outside|missing\s+from|inaccessible\s+(?:from|in|to)|out\s+of\s+scope\s+(?:for|in))){TARGET}", re.I)  # not "available": "mlr is not available" may be the R package
LOC = re.compile(rf"\b{PLACE}\b|\bmy\s+(?:repos|repositories)\b", re.I)
REPO_LIST = re.compile(
    rf"\b{PLACE}{APOS}s\s+(?:github\s+)?(?:repos|repositories|repo\s+scope|repo\s+list)\b"
    r"(?![\w'\u2019])(?!\s+(?:checkout|clone|directory|folder|tree|root|branch|files?|of)\b)"
    r"|\bmy\s+(?:repos|repositories)\b(?!['\u2019])|\bthe\s+(?:repos|repositories)\s+(?:attached|available|in|on|for)\b", re.I)
# Not "ids", a plural; an owner/name needs a known owner, so "Quarto/pandoc" is no repository.
# mcsg was renamed csci201g on 2026-12-21; both stay, since older sessions and notes say mcsg.
LAB_REPOS = r"ai-config|gha|lds|mlg|mlr|mds|mcs|lads|vcods|pds|sds|rme|psw|psc|qwt|qnp|dds|vds|pdv|acc|ccds|cds|epi\d+|lds-site|mcsg|csci201g|stats-allowlist|teaching-tools"
NAMED = re.compile(rf"\b(?:Morrison-Lab|d-morrison|UCD-SERG|ucdavis)/[\w-]{{1,100}}\b(?![/.]\w)|(?-i:\b(?:{LAB_REPOS})\b)", re.I)  # "SDs" is no repo
REPO_NAME = re.compile(rf"\b(?:repo|repos|repository|repositories)\b|{NAMED.pattern}", re.I)
SUBJECT = re.compile(rf"(?:{REPO_NAME.pattern})[\s`'\"\u2019]*(?:(?:is|are|was|were)\s+)?$", re.I)
DET, TOK = r"(?:(?:the|a|an|that|this|any)\s+)?", r"`?([\w-]{1,39}(?:/[\w-]{1,100})?)`?"
# The object ends its phrase or a thread place: "I didn't see lds in this thread's PR list" passes.
END = (r"(?=(?:\s+(?:repo|repository|checkout|clone|copy|access|checked\s+out|cloned|attached))?"
       rf"(?:\s*[.,;:!?)](?=\s|$)|\s*$|\s+here\b|\s+(?:in|on|from|to|into|within){TARGET}))")
ACCESS = r"(?:read\s+)?access\s+to\s+"
OBJECT = re.compile(
    rf"\b{NEG}\s+(?:\w+\s+){{0,2}}?(?:have|has|include|includes|see)\s+(?:{ACCESS})?{DET}{TOK}{END}"
    rf"|\b{MODAL}\s+(?:\w+\s+)?(?:reach|access|clone|see)\s+(?:to\s+|into\s+)?{DET}{TOK}{END}"
    rf"|(?:\b(?:has|have)\s+no|\bthere(?:{APOS}s|\s+is|\s+are)\s+no)\s+"
    rf"(?:{ACCESS}{DET}{TOK}|(?:checkout|clone|copy)\s+of\s+{DET}{TOK}"
    rf"|{DET}{TOK}(?=\s+(?:checkout|clone|copy|access|repo|repository)\b)){END}"
    rf"|\black\w*\s+{ACCESS}{DET}{TOK}{END}", re.I)
LIST_NEG = re.compile(
    rf"\b{NEG}\s+(?:\w+\s+){{0,2}}?(?:see|find)\s+{DET}{TOK}\s+(?:in|among|on)\s+(?:{REPO_LIST.pattern})"
    rf"|(?:{REPO_LIST.pattern})\s+(?:{NEG})\s+(?:include|includes|have|has|list)\s+{DET}{TOK}", re.I)
# "I attached it", "I added it" and "ran add_repo" report the fix; "the attached patch", a request, a negation does not.
ATTACH_VERB = re.compile(rf"(?<!the\s)(?<!\ba\s)(?<!an\s)(?<!repos\s)(?<!repositories\s)\battach(?:ed|ing)\b"
    rf"(?=\s+(?:both\s+|the\s+)?(?:it|them|repo|repository|{NAMED.pattern})(?!\s+(?:is|was|would|will|should|needs?|requires?)\b)|(?:\s+both)?\s*(?:[.,;]|$)|\s+now\b)"
    rf"|\badded\s+[\w/-]{{1,140}}\s+to\s+{PLACE}|\b(?:added|cloned|(?:(?<=[Ii'\u2019]m\s)|(?<=[a'\u2019]re\s)|(?<=\bam\s))(?:adding|cloning))\s+(?:it|them|the\s+repo(?:sitory)?|{NAMED.pattern})\b(?!\s+(?:to|in)\s+(?!{PLACE}|/))"
    r"|\b(?:ran|called|used|invoked|tried|(?:(?<=[Ii'\u2019]m\s)|(?<=[a'\u2019]re\s)|(?<=\bam\s))(?:running|calling))\s+(?:the\s+)?add_repo\b|(?:^[-*+>\s]*|(?<=[,;:(-]\s)|(?<=\())(?:running|calling)\s+add_repo\s+now\b|\badd_repo\s+(?:(?!(?:would|could|might|may|will|should|not|never)\b)\S+\s+){0,3}?(?:attached|added|cloned|fixed|succeeded|worked)\b"
    r"|\b(?:fixed|attached|added|(?:(?<=[Ii'\u2019]m\s)|(?<=[a'\u2019]re\s)|(?<=\bam\s))adding)\s+(?:\w+\s+){0,3}?(?:with|via|using)\s+add_repo\b", re.I)
# "This thread can only reach lds" and "GitHub access is scoped to lds" call every other repo out of reach (Ezra, 2026-11-21:
# "that's still wrong; you can clone any repo", "never forget that again").
SCOPE_HOLDER = (rf"(?:{PLACE}|I|we|(?:my|our|its|the|{PLACE}{APOS}s)\s+(?:github\s+|git\s+|repo\s+|repository\s+)?(?:access|scope|token|permissions?)"
                r"|github\s+access)")
ONLY = re.compile(
    rf"\b{SCOPE_HOLDER}\s+(?:(?:can|could)\s+only|(?:can|could)\s+(?:reach|access|see|clone)\s+only|only\s+(?:has|have|had)\s+(?:access\s+to)?"
    rf"|(?:is|are|was|were)\s+(?:only\s+)?(?:limited|scoped|restricted|confined)\s+to)\s+"
    rf"(?:(?:reach|access|see|clone|work\s+(?:in|on))\s+)?{DET}{TOK}", re.I)  # push and write blockers stay allowed


def only_scope(sentence: str) -> bool:
    """A sentence that limits this thread or its access to one named repo ("the repo" alone names none)."""
    return any(NAMED.fullmatch(m.group(1)) for m in ONLY.finditer(sentence))
# "mlg, which I can't read" and "I can't read mlg" name no thread, but call a lab repo out of reach all the same
# (Ezra, 2027-01-01: "why can't you read mlg", "why do you keep forgetting that"). Reading verbs only.
READ = r"(?:read|open|access|see|reach|clone|look\s+(?:in|at|into)|check(?:\s+(?:in|against))?)"
CANT_READ = re.compile(
    rf"(?:{NAMED.pattern})(?:\s+(?:repo|repository))?,?\s+(?:which|that)\s+(?:I|we|this\s+(?:thread|session))\s+{MODAL}\s+{READ}"
    r"(?=\s*(?:[.,;:!?)]|$|from\s+here\b|here\b|so\b|and\b|but\b|yet\b))"
    rf"|\b(?:I|we|this\s+(?:thread|session))(?:\s+(?:am|are|is|was|were)|{APOS}m|{APOS}re)?\s+{MODAL}\s+{READ}\s+(?:the\s+)?(?:{NAMED.pattern})"
    r"(?:\s+(?:repo|repository))?(?=\s*(?:[.,;:!?)](?=\s|$)|$|from\s+here\b|here\b|so\b|and\b|but\b|yet\b))", re.I)
OUTAGE = re.compile(r"\b(?:down|outage|offline|proxy|network|disk|quota|rate.limit\w*|timed?\s*out|DNS|SSL|TLS|[45]\d\d|[45]\d\ds)\b", re.I)
OTHER_CAUSE = re.compile(rf"[^.;]{{0,200}}?\b(?:because|since|due\s+to|until|while)\b(?![^.;]{{0,300}}(?:\b(?:attach\w*|add_repo)\b"
                         rf"|\b{PLACE}\b))", re.I)  # "because it isn't in this thread's repos" is the excuse again
DONE = re.compile(r"\b(?:I|[Ww]e)\s+(?:(?:just|then|also|finally|now)\s+)?$")  # "until I attached it" is done
# The repo starts its clause: "The PR against lds isn't in this thread" and "Updating lds is not in" name lds as an object.
CLAUSE_START = re.compile(rf"(?:^[-*+>\s]*|[,;(]\s*|\b(?:but|so|because|since|yet|while|although|though)\s+"
                          r"|(?<!for\s)(?<!in\s)(?<!on\s)(?<!of\s)(?<!to\s)(?<!by\s)(?<!about\s)(?<!against\s)(?<!with\s)(?<!from\s)\bthat\s+)"
                          rf"(?:(?:the|our|my|this|that|both|and|either)\s+|(?:{REPO_NAME.pattern})[`'\"\s,]*(?:or\s+)?)*$", re.I)
NOT_YET = re.compile(rf"\b(?:{NEG}|never|nobody|nothing|no\s+one|once|when|until|unless|of|without|will|would|could|should|must|needs?|if|to|please|can|{APOS}ll)\s+(?:\w+\s+){{0,2}}$", re.I)
FAIL = r"(?:refused|denied|declined|failed|rejected|errored|blocked|pending|timed\s+out|asking\s+for\s+(?:your\s+)?approval|(?:needs|awaits|waiting\s+(?:on|for))\s+(?:your\s+)?approval|waiting\s+for\s+you|(?:returned|responded\s+with|came\s+back\s+with)\s+(?:an?\s+)?(?:error|[45]\d\d))"
TRIED = re.compile(
    r"\b(?:add_repo|attach|attaching)\b(?:\(\S{0,100}\))?(?:\s+(?!has\b|had\b|would\b|will\b|may\b|might\b|could\b)\S+){0,4}?"
    rf"\s+(?:was\s+|itself\s+)?{FAIL}\b|\b(?:attach|add_repo)\b[^.;]{{0,80}}?\b(?:(?:got|received)\s+[\"'\u2018\u201c]|(?:returned|responded|answered|said|replied)\b[^.;\"]{{0,40}}?[\"\u201c])"
    rf"|\b(?:tried|attempted)\s+(?:to\s+)?(?:attach|run\s+add_repo|add_repo)\b[^.;]{{0,80}}?\bbut\s+(?:it\s+|that\s+)?(?:was\s+)?{FAIL}", re.I)

REASON = (
    '[hook: no-repo-not-in-thread-excuse] "{sentence}" says a repository is not in this '
    "thread or session. Ezra, 2026-11-12: \"never say a repo isn't in a thread; add it\". Call "
    'mcp__claude-code-remote__add_repo (ToolSearch "select:mcp__claude-code-remote__add_repo"), clone it, '
    "do the work, and report it in the past tense. If add_repo refuses or is blocked, say so in that sentence or "
    "the next and give its reason, quoted where it returned text. shared/workflow/no-cant-from-session-excuses.md."
)


def message_text(tool_input: dict) -> str:
    parts = [tool_input.get(k) for k in ("text", "question", "reason")]
    for opt in tool_input.get("options") or []:
        if isinstance(opt, dict):
            parts += [opt.get("label"), opt.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def names_repo(sentence: str) -> bool:
    for m in SUBJ_NEG.finditer(sentence):
        subj = SUBJECT.search(sentence[max(0, m.start() - 200):m.start()])
        if subj and CLAUSE_START.search(subj.string[:subj.start()]):
            return True
    for rx in (OBJECT, LIST_NEG):
        obj = rx.search(sentence)
        if obj and any(g and REPO_NAME.search(g) for g in obj.groups()) and not (OTHER_CAUSE.match(sentence, obj.end()) or OUTAGE.search(sentence)):
            return True
    return False


def plain(sentence: str) -> str:
    """Read [text](url), **bold** and a one-word `code` as their text; drop a quoted `code phrase`."""
    sentence = re.sub(r"\[([^\]\[]{0,300})\]\([^)\s]{0,500}\)", r"\1", sentence)
    sentence = re.sub(r"`[^`\s]{1,200}`(?!`)", lambda m: m.group()[1:-1], sentence)
    return re.sub(r"https?://[^\s)]*|\*\*|`", "", re.sub(r"`[^`]{0,500}`", '"a quote"', sentence))  # a quote mark keeps a quoted refusal reason


def attaches(sentence: str) -> bool:
    return bool(TRIED.search(sentence) or any(  # an add_repo subject ("until add_repo attached it") reports a run
        "add_repo" in m.group().lower() or DONE.search(sentence[max(0, m.start() - 40):m.start()])
        or not NOT_YET.search(sentence[max(0, m.start() - 40):m.start()]) for m in ATTACH_VERB.finditer(sentence)))


def cant_read(sentence: str) -> bool:
    """A first-person "can't read <lab repo>", unless the sentence gives an outage or another cause."""
    m = CANT_READ.search(sentence)
    return bool(m) and not (OTHER_CAUSE.match(sentence, m.end()) or OUTAGE.search(sentence))


def is_excuse(sentence: str) -> bool:
    return (not attaches(sentence) and (only_scope(sentence) or cant_read(sentence) or (bool(LOC.search(sentence)) and names_repo(sentence)))  # R's attached package, ai-config's plugin
            and not re.search(r"\b(?:library|require)\(|\bR\s+session\b|\b(?:chunk|render\w*|knit\w*|package|plugin|marketplace)\b",
                              sentence, re.I))


def excuse(text: str):
    """The first sentence that calls a repo out of this thread's reach, or None."""
    sentences = [plain(x) for x in re.split(r"(?<=[.!?])\s+|\n+", text)]
    for i, sentence in enumerate(sentences):
        # "X wasn't in this thread's repos. I attached it." reports the fix in a neighbouring sentence.
        if is_excuse(sentence) and not any(attaches(sentences[j]) for j in (i - 1, i + 1) if 0 <= j < len(sentences)):
            return " ".join(sentence.split())
    return None


def denial(payload: dict):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if not TOOL.search(str(payload.get("tool_name") or "")) or not isinstance(payload.get("tool_input"), dict):
        return None
    sentence = excuse(message_text(payload["tool_input"]))
    return REASON.format(sentence=sentence[:160]) if sentence else None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    reason = denial(payload)
    if reason:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }))
    return 0


if __name__ == "__main__":
    sys.exit(main())

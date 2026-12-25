#!/usr/bin/env python3
"""PreToolUse guard: every launch of an agent, thread or session records a deliberate model choice.

User directive, 2026-11-16 (Ezra, "daytb" to the coordinator's recommendation):
whenever a coordinator or orchestrator starts a thread, session or subagent it
picks the best-fit model for the task, using the `select-model` and `recm`
criteria; and before giving new work to an EXISTING thread it stops and decides
whether a new thread (and which model) would fit better.

Tightened 2026-12-02 (ai-config#6328). Ezra asked "what can ensure you actually
choose explicitly and consciously each time?" after the coordinator kept
starting threads on the default model with a copied `Model-fit:` line, which
the earlier check (`model` set OR any `Model-fit: ...; Fable: ...` line)
passed. This hook is the prevention layer of several; see
`hooks/check-thread-launch-model.py` (detection, inside the thread) and the
`status` skill's audit step (review).

Why a deny hook: "default model" is the cheapest thing to type and nothing
reports that no choice was made. A running thread's model cannot be changed by
a message, so the choice only exists at launch. A reminder would be read past
(ai-config#4741); the omission is detectable from the call, so it is denied.

## What it decides

  - `Agent` / `Task` / `invoke_subagent` with no non-blank `model`  -> DENY.
    (`no-fable-subagent.py` separately denies a Fable launch that states no reason.)
  - `mcp__hearthbot__start_thread` -> DENY unless ALL of:
      1. `model` is set (non-blank);
      2. a line
         `Model-fit: <model> -- <why>; Alternative: <model> -- <why not>; Fable: <...>`
         is present, and its `<model>` is the same model as `model`;
      3. the Alternative names a different model, with a reason;
      4. when `model` is the project default (`AI_CONFIG_DEFAULT_THREAD_MODEL`,
         else `claude-opus-5-5`), a `Default-fit: <why the default suits this task>`
         field is present and differs from the Model-fit reason;
      5. every reason (the Model-fit why, the Alternative's why, Default-fit and
         Fable) has at least MIN_REASON_WORDS words, appears once in the line, and none was used
         verbatim by an earlier, different launch (a copied reason is not a
         choice). Reasons are remembered in a small JSON file
         (`AI_CONFIG_MODEL_FIT_HISTORY`, else
         `~/.cache/ai-config/model-fit-reasons.json`); an identical retry of
         the same launch is allowed. The PostToolUse registration writes that
         file, once a launch has run. PreToolUse only reads it: a launch that
         another hook or the user then denied never happened, so its corrected
         retry keeps its reasons (ai-config#6905). Gap: two launches sent
          side by side are both judged before either is written;
      6. when the pick is Fable, the Fable field reads `best fit because <why>`
         (under `AI_CONFIG_FABLE_ASK_FIRST=1` it records the user's yes instead).
  - `__create_session` -> the same checks, except that `model` may be absent
    (the tool may not expose it); the Model-fit line then records the choice.
  - `message_thread` with neither a `Why-not-new-thread: <reason>` line nor a
    `No-new-work: <what it carries>` line -> DENY.
  - `message_thread` that links a PR preview (`pr-preview/pr-N`), assigns new
    work, and has no `Preview-scope: <content the PR itself added>` line -> DENY:
    preview feedback is independent edits, one thread and one PR each
    (Ezra, 2026-12-02). Whether the item really edits the PR's own content is a
    judgment no hook can make, so the line forces the claim to be written.
  - Everything else -> silent. Never emits `allow`.

The thread tool names are matched by suffix so the hearthbot and
claude-code-remote prefixes both work.

Run with `--dry-run '<payload json>'` to see the verdict without acting.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from fable_choice import ask_first, says_best_fit  # noqa: E402
    BROKEN_INSTALL = ""
except Exception as exc:  # fail closed on Fable picks; every other check still runs
    BROKEN_INSTALL = (f"scripts/lib/fable_choice.py is missing ({exc}), so no Fable reason "
                      "can be accepted until the install is repaired")

    def ask_first():  # noqa: D103
        return os.environ.get("AI_CONFIG_FABLE_ASK_FIRST") == "1"

    def says_best_fit(field):  # noqa: D103
        return False

AGENT_TOOLS = ("Agent", "Task", "invoke_subagent")
THREAD_SUFFIX = "mcp__hearthbot__start_thread"
SESSION_SUFFIX = "__create_session"
MESSAGE_SUFFIX = "mcp__hearthbot__message_thread"
DEFAULT_MODEL = "claude-opus-5-5"
MIN_REASON_WORDS = 4
FAMILIES = ("fable", "opus", "sonnet", "haiku")
MODEL_FIT_LINE = re.compile(r"^[ \t]*Model-fit:(.*)$", re.M | re.I)
FIELD = re.compile(r";\s*(Alternative|Default-fit|Fable):", re.I)
WHY_NOT_NEW = re.compile(r"^[ \t]*(Why-not-new-thread|No-new-work):[ \t]*\S.*\S", re.M | re.I)
NO_NEW_WORK = re.compile(r"^[ \t]*No-new-work:[ \t]*\S.*\S", re.M | re.I)
PREVIEW_SCOPE_MESSAGE = (Path(__file__).resolve().parent / "messages"
                         / "require-model-choice-preview-scope.md")
PREVIEW_LINK =re.compile(r"pr-preview/pr-\d+", re.I)
PREVIEW_SCOPE = re.compile(r"^[ \t]*Preview-scope:[ \t]*\S.*\S", re.M | re.I)
TEMPLATE = ("`Model-fit: <model> -- <why it fits this task>; Alternative: <another model> -- "
            "<why it was rejected for this task>; Default-fit: <only when the pick is the "
            "default: why the default suits this task>; Fable: <best fit because ... | not the "
            "best fit because ...>`")


def _payload():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    pos = [a for a in args if not a.startswith("-")]
    if dry and pos and pos[0].strip().startswith("{"):
        try:
            return json.loads(pos[0]), True
        except ValueError:
            return {}, True
    try:
        p = json.load(sys.stdin)
        return (p if isinstance(p, dict) else {}), dry
    except ValueError:
        return {}, dry


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def model_key(name):
    """(family, version) for a model name; version is None when unstated.

    `claude-opus-5-5[1m]`, `opus`, `Opus 5.5` and `opus-5.5` all give `opus`;
    the first, third and fourth give version `5.5`. A name with no known
    family gives (lowercased name, None).
    """
    low = (name or "").strip().lower()
    m = re.search(r"\b(" + "|".join(FAMILIES) + r")\b(?:[\s-]*(\d+)(?:[.-](\d+))?)?", low)
    if not m:
        return low, None
    version = None
    if m.group(2):
        version = m.group(2) + ("." + m.group(3) if m.group(3) else "")
    return m.group(1), version


def same_model(a, b):
    fa, va = model_key(a)
    fb, vb = model_key(b)
    if fa != fb:
        return False
    return va is None or vb is None or va == vb


def parse_model_fit(text):
    """The fields of the first Model-fit line, or None when there is none."""
    m = MODEL_FIT_LINE.search(text)
    if not m:
        return None
    body = m.group(1)
    cuts = list(FIELD.finditer(body))
    head = body[:cuts[0].start()] if cuts else body
    fields = {"model": "", "why": ""}
    model, _, why = head.partition("--")
    fields["model"], fields["why"] = model.strip(), why.strip()
    for i, c in enumerate(cuts):
        end = cuts[i + 1].start() if i + 1 < len(cuts) else len(body)
        fields[c.group(1).lower()] = body[c.end():end].strip()
    return fields


def _norm(reason):
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", reason.lower()).split())


def _words(reason):
    return len(_norm(reason).split())


def history_path():
    env = os.environ.get("AI_CONFIG_MODEL_FIT_HISTORY")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "ai-config" / "model-fit-reasons.json"


def load_history():
    path = history_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        print(f"require-model-choice: cannot read {path} ({exc}); copied reasons go unchecked",
              file=sys.stderr)
        return {}
    try:
        data = json.loads(text) if text.strip() else {}
    except ValueError:
        data = None
    if isinstance(data, dict):
        return data
    # Visible, not silent: keep the bad file for inspection and start a new history.
    aside = path.with_name(path.name + ".corrupt")
    try:
        path.replace(aside)
    except OSError:
        pass
    print(f"require-model-choice: {path} was not a JSON object; moved it to {aside.name} and "
          "started a new history, so reasons used before now go unchecked", file=sys.stderr)
    return {}


def save_history(history, reasons, launch_id):
    for r in reasons:
        history[_norm(r)] = launch_id
    path = history_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(history, indent=0, sort_keys=True), encoding="utf-8")
    except OSError as exc:
        # Visible, not silent: the reuse check weakens for later launches.
        print(f"require-model-choice: could not record reasons ({exc})", file=sys.stderr)


def check_alternative(fields, chosen):
    alt = fields.get("alternative", "")
    alt_model, _, alt_why = alt.partition("--")
    if not alt_model.strip() or not alt_why.strip():
        return ["no `Alternative: <model> -- <why it was rejected>` field: name the model you "
                "weighed against your pick and why it lost for this task"]
    if same_model(alt_model, chosen):
        return [f"the Alternative (`{alt_model.strip()}`) is the model you picked; name a "
                "different one"]
    return []


def check_default(fields, chosen):
    default = os.environ.get("AI_CONFIG_DEFAULT_THREAD_MODEL") or DEFAULT_MODEL
    if not same_model(chosen, default):
        return []
    dfit = fields.get("default-fit", "")
    if not dfit:
        return [f"`{chosen}` is the default ({default}), so add `Default-fit: <why the "
                "default suits this task specifically>`: picking the default is the choice "
                "that is easiest to make without thinking"]
    if _norm(dfit) == _norm(fields.get("why", "")):
        return ["the Default-fit reason repeats the Model-fit reason; say what about this "
                "task makes the default right"]
    return []


def check_fable(fields, chosen):
    fable = fields.get("fable", "")
    if not fable:
        return ["no `Fable: <best fit because ... | not the best fit because ...>` field"]
    if model_key(chosen)[0] != "fable":
        return []
    if not ask_first():
        if says_best_fit(fable):
            return []
        if BROKEN_INSTALL:
            return [BROKEN_INSTALL]
        return ["the pick is Fable, so the Fable field must explain it: "
                "`Fable: best fit because <why, for this task>`; tell the user the reason too"]
    said_yes = re.search(r"\b(yes|approved|permission)\b", fable, re.I)
    negated = re.search(r"\b(not|never)\s+(yet\s+)?(given|granted|approved|asked)\b"
                        r"|\b(denied|declined|pending)\b|\bno\s+(yes|permission|approval)\b",
                        fable, re.I)
    if not said_yes or negated:
        return ["the pick is Fable, which launches only with the user's explicit yes for this "
                "launch while ask-first is on; record it (`Fable: asked, yes given <when>`)"]
    return []


def launch_reasons(fields):
    """Every free-text reason in a Model-fit line: why, Default-fit, the Alternative's why, Fable."""
    return [fields.get("why", ""), fields.get("default-fit", ""),
            fields.get("alternative", "").partition("--")[2], fields.get("fable", "")]


def reason_problems(fields, history, launch_id):
    out = []
    seen = set()
    for r in (r.strip() for r in launch_reasons(fields)):
        if not r:
            continue
        if _norm(r) in seen:
            out.append(f"the reason `{r}` appears twice in this line; each field needs its own")
            continue
        seen.add(_norm(r))
        # A reason that is mostly `<...>` slots is the template pasted unfilled; one that
        # merely mentions `<model>` among its own words is a real reason.
        unslotted = re.sub(r"<[^<>]*>", " ", r)
        if unslotted != r and _words(unslotted) < MIN_REASON_WORDS:
            out.append(f"the reason `{r}` still holds a template placeholder; write the reason")
        elif _words(r) < MIN_REASON_WORDS:
            out.append(f"the reason `{r}` is too short to say anything about this task "
                       f"(at least {MIN_REASON_WORDS} words)")
        elif history.get(_norm(r)) not in (None, launch_id):
            out.append(f"the reason `{r}` was used word for word by an earlier launch; a "
                       "copied reason records no choice, so write one about this task")
    return out


def check_launch(inp, text, need_model, record):
    """The problems with a thread or session start; `record` saves the reasons of a clean one."""
    model = inp.get("model")
    has_model = isinstance(model, str) and bool(model.strip())
    fields = parse_model_fit(text)
    problems = []
    if need_model and not has_model:
        problems.append("`model` is not set, so the thread runs on whatever the default is "
                        "without anyone choosing it; pass it")
    if fields is None:
        problems.append("there is no Model-fit line")
        return problems
    chosen = model.strip() if has_model else fields["model"]
    if not fields["model"] or not fields["why"]:
        problems.append("the Model-fit line needs `<model> -- <why>`")
    elif has_model and not same_model(fields["model"], model):
        problems.append(f"the Model-fit line names `{fields['model']}` but `model` is "
                        f"`{model.strip()}`; they must agree")
    problems += check_alternative(fields, chosen)
    problems += check_default(fields, chosen)
    problems += check_fable(fields, chosen)
    history = load_history()
    launch_id = hashlib.sha256(json.dumps(inp, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    problems += reason_problems(fields, history, launch_id)
    if record and not problems:
        save_history(history, [k for k in launch_reasons(fields) if k.strip()], launch_id)
    return problems


def decide(payload, record=False):
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input")
    if not isinstance(inp, dict):
        return None
    model = inp.get("model")
    has_model = isinstance(model, str) and bool(model.strip())
    text = "\n".join(_strings(inp))
    if tool in AGENT_TOOLS:
        if has_model:
            return None
        return ("This subagent launch names no `model`, so it inherits the "
                "conductor's model without anyone choosing it. Pick the best "
                "fit with the select-model / recm criteria and pass it: "
                "`sonnet` or `haiku` for bounded edits, lookups and "
                "mechanical work; `opus` for large content passes and hard "
                "reasoning. Consider Fable too: when it is the best fit, pass `fable` "
                "with a `Fable-reason: <why>` line and tell the user why.")
    if tool.endswith(THREAD_SUFFIX) or tool.endswith(SESSION_SUFFIX):
        problems = check_launch(inp, text, need_model=tool.endswith(THREAD_SUFFIX),
                                record=record)
        if not problems:
            return None
        return ("This thread/session start does not show a deliberate, task-specific "
                "model choice. A running thread's model cannot be changed, so choose "
                "now with the select-model / recm criteria, pass `model`, and put this "
                "line in the instructions:\n\n" + TEMPLATE + "\n\nProblems:\n- "
                + "\n- ".join(problems))
    if tool.endswith(MESSAGE_SUFFIX):
        if PREVIEW_LINK.search(text) and not NO_NEW_WORK.search(text):
            if not PREVIEW_SCOPE.search(text):
                return PREVIEW_SCOPE_MESSAGE.read_text(encoding="utf-8").strip()
        if WHY_NOT_NEW.search(text):
            return None
        return ("Before giving work to an existing thread, decide whether a "
                "new thread would be better (fresh context, a different "
                "model: a message cannot change a thread's model). Add a line "
                "`Why-not-new-thread: <reason>` to the message, for example "
                "`Why-not-new-thread: same PR and files, context is needed`. A "
                "message that assigns no new work (a relay, a sha) says "
                "`No-new-work: <what it carries>` instead.")
    return None


def main():
    payload, dry = _payload()
    if not payload:
        return 0
    if payload.get("hook_event_name") == "PostToolUse":
        # The launch ran, so its reasons are now used. Nothing to say either way.
        decide(payload, record=not dry)
        return 0
    reason = decide(payload)
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}
    if reason:
        out["hookSpecificOutput"]["permissionDecision"] = "deny"
        out["hookSpecificOutput"]["permissionDecisionReason"] = (
            "MECHANISTIC REQUIREMENT (Ezra, 2026-11-16; tightened 2026-12-02: \"what "
            "can ensure you actually choose explicitly and consciously each time?\"): "
            "choose the model deliberately.\n\n" + reason + "\n\nSee "
            "skills/select-model/SKILL.md (which model) and "
            "skills/choose-thread/SKILL.md (new thread or existing thread).")
        print(json.dumps(out))
    elif dry:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

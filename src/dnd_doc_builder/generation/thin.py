"""The thin-entry report (step 10d): the rules entries in a character's pack whose text is too thin to
ground advice on. It never blocks a call; `claude playbook` and `claude guide` print it before they
call, and `claude thin <slug | rules_id ...>` prints it alone (for private stubs, too).

An entry (a feature, option, feat, boon or spell) is listed with each reason that applies:
  - thin text: fewer than THIN_WORDS words of text (with its higher-level text) and no number or dice,
    unless its substance is elsewhere: structured (choices, granted cantrips, a "<X> Subclass" or "<X>
    Spells" feature) or in an entry it names in italics (a spell);
  - no action type: a feature triggered by someone else's act ("When an ally ..., you can") whose text
    names no action type (Action, Bonus Action, Reaction, Magic action, "no action required", "as part
    of"); a trigger on your own act ("When you hit ...") needs none, and spells are exempt (their
    casting time is structured);
  - no amount: its own effect heals ("regains ... Hit Points", "restores ... health", "heals") or deals
    typed damage ("takes 1d6 Fire damage"), and its text has no dice and no number anywhere; a leading
    "When ...," clause is the trigger, not the effect;
  - no recovery: it counts uses ("expended uses", "uses of this feature", "a number of times equal to")
    but has no structured uses and names no rest, turn or dawn;
  - scaling without numbers: higher-level text with no dice and no number.
Class, subclass, species and background summaries, items, languages, rules and conditions aren't
checked: their parts are.
"""
from __future__ import annotations

import re

import yaml

THIN_WORDS = 12
SKIP_KINDS = {"class", "subclass", "species", "background", "language", "weapon", "armour", "armor", "gear",
              "tool", "pack", "rule", "condition"}
CUE = re.compile(r"\b(?:When|Whenever|If)\s+(?!you\b|your\b)[^,.]*,\s*you can\b")
ACTION = re.compile(r"\bactions?\b|\bReaction\b|no action required|\bas part of\b", re.IGNORECASE)
AMOUNT_CUE = re.compile(r"\b(?:regains?|restores?)\b(?![^.]{0,30}\b(?:all|maximum)\b)[^.]{0,60}\b(?:Hit Points|health)\b"
                        r"|\bheals?\b|\btakes?\b[^.,]{0,40}\b[A-Z]\w+ damage\b")
COUNT_WORD = re.compile(r"\b(?:two|three|four|five|six|seven|eight|nine|ten|twice|half)\b", re.IGNORECASE)
TERM = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]+")         # a capitalized word that doesn't start a sentence
NUMBER = re.compile(r"\d|\bmodifier\b|\bProficiency Bonus\b|\blevel\b", re.IGNORECASE)
DICE = re.compile(r"\d*d\d+")
LIMIT = re.compile(r"\b(?:expended|all|its|these) uses\b|\buses of (?:this|it)\b|\bnumber of times (?:equal|shown)\b",
                   re.IGNORECASE)
REST = re.compile(r"\b(?:Short|Long) Rest\b|\b(?:per|each) turn\b|\bdawn\b")
ITALIC = re.compile(r"(?<!\*)\*[^*\n]+\*(?!\*)")
TRIGGER = re.compile(r"^(?:When|If|While|Whenever)\b[^,]*,")


def _text(v) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return " ".join(_text(x) for x in v)
    if isinstance(v, dict):                     # a table in the text: its cells
        return " ".join(_text(x) for x in v.values())
    return ""


def _effects(text: str) -> list[str]:
    """Each sentence's effect part (a leading "When ...," trigger clause dropped)."""
    return [TRIGGER.sub("", x.strip()) for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]


def _anchored(text: str) -> bool:
    """A short text is complete when it gives a number, a count, an italic entry name or a rules term
    ("Opportunity Attacks have Disadvantage against you")."""
    return bool(re.search(r"\d", text) or COUNT_WORD.search(text) or ITALIC.search(text) or TERM.search(text))


def _structured(e: dict) -> bool:
    g = e.get("grants") or {}
    return bool(e.get("choices") or g.get("cantrips") or re.search(r" (?:Subclass|Spells)$", e.get("name", "")))


def reasons(e: dict) -> list[str]:
    """Why one entry (as data) is thin; [] if it isn't, or isn't checked."""
    if e.get("kind") in SKIP_KINDS:
        return []
    spell = "casting_time" in e
    text, higher = _text(e.get("text")), _text(e.get("higher_level"))
    words = len((text + " " + higher).split())
    out = []
    if 0 < words < THIN_WORDS and not _structured(e) and not _anchored(text + " " + higher):
        out.append(f"thin text ({words} words)")
    if not spell and CUE.search(text) and not ACTION.search(text):
        out.append("no action type")
    if any(AMOUNT_CUE.search(x) for x in _effects(text)) and not DICE.search(text) and not NUMBER.search(text):
        out.append("no amount")
    if LIMIT.search(text) and not e.get("uses") and not REST.search(text) and not re.search(r"\bregain", text):
        out.append("no recovery")
    if higher and not DICE.search(higher) and not re.search(r"\d|slot[’']s level", higher):
        out.append("scaling without numbers")
    return out


def entries_of_pack(pack) -> list[dict]:
    """The character's rules entries as its pack holds them (the subject layer's entries chunk)."""
    text = pack.layer("subject")
    m = re.search(r"(?ms)^# Rules entries of this character[^\n]*\n(.*?)(?=^# |\Z)", text)
    if not m:
        return []
    return yaml.safe_load(m.group(1)) or []


def entries_of_ids(rules, rules_ids) -> list[dict]:
    """Rules entries by rules_id, with every feature, trait and option of a whole entry."""
    from ..rules.check import resolve_rules_id, rules_option
    out = []
    for rid in rules_ids:
        e, f = resolve_rules_id(rules, rid)
        o = rules_option(rules, rid)
        if o is not None or f is not None:
            out.append({"rules_id": rid, **(o or f).model_dump(by_alias=True, exclude_none=True, mode="json")})
            continue
        base = f"{e.source}:{e.kind}:{e.id}"
        if e.kind not in SKIP_KINDS:
            out.append({"rules_id": base, **e.model_dump(by_alias=True, exclude_none=True, mode="json")})
        for x in list(getattr(e, "features", []) or []) + list(getattr(e, "traits", []) or []):
            out.append({"rules_id": f"{base}/{x.id}", **x.model_dump(by_alias=True, exclude_none=True, mode="json")})
            for ch in x.choices:
                for op in ch.options:
                    out.append({"rules_id": f"{base}/{x.id}/{op.id}",
                                **op.model_dump(by_alias=True, exclude_none=True, mode="json")})
        for op in getattr(e, "options", []) or []:
            out.append({"rules_id": f"{base}/{op.list}/{op.id}",
                        **op.model_dump(by_alias=True, exclude_none=True, mode="json")})
    return out


def report(entries) -> list[tuple[str, str, list[str]]]:
    """(rules_id, name, reasons) of every thin entry, in the order given."""
    out, seen = [], set()
    for e in entries:
        rid = e.get("rules_id")
        if rid in seen:
            continue
        seen.add(rid)
        why = reasons(e)
        if why:
            out.append((rid, e.get("name", ""), why))
    return out


def lines(rep, what="the pack") -> list[str]:
    if not rep:
        return [f"thin entries in {what}: none"]
    return [f"thin entries in {what}: {len(rep)} (never blocks: their text gives too little to ground advice on)"] + \
        [f"  {rid} ({name}): {'; '.join(why)}" for rid, name, why in rep]

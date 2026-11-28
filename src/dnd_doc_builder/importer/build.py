"""The mapper: the form readers' values and the area replies -> an answers file -> 3a's `create` (as a
draft: open choices allowed) -> the candidate character.yaml, with a review row for every field.

Never a guess (D2, D18): a name resolves to a rules_id through the rules data or it's an `unresolved
id` row; a choice is answered only from what the documents state (a proficient skill, a stated pick),
else it stays an `open choice`; ability scores are the sheet's final numbers, their base worked back
from the stated increases, and how they were made is a pending ruling when the edition mix leaves it
to the DM (D21). Story and play_intent are `proposed` (D19).
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from ..characters.models import ABILITIES
from ..rules.loader import norm_name

FLAGS = ("conflict", "open choice", "unresolved id", "mixed edition", "pending ruling", "unverified quote",
         "low confidence", "text-only", "proposed pick", "proposed (D19)", "secret", "cross-check")


@dataclass
class Row:
    area: str                       # identity | build | abilities | choices | spells | equipment | story | intent | companion | rulings
    path: str                       # where it goes in character.yaml (or what it is)
    value: str
    source: str = ""                # "file p3 / field X" or "file p3"
    quote: str = ""                 # the quote check: verified | unverified | form field | -
    resolver: str = ""              # what the rules data / resolver says
    flags: list = field(default_factory=list)
    note: str = ""


def src_of(s) -> str:
    """'file p3 / field' for a Sourced or a forms.Value."""
    f, p, fld = s.file, s.page, s.field              # a forms.Value and every import schema value or row
    if not f:
        return ""
    return f"{f} p{p}" + (f" / {fld}" if fld else "")


def present(s) -> bool:
    return s is not None and str(getattr(s, "value", s)).strip() != ""


# ---------------------------------------------------------------- names -> rules_ids
ITEM_KINDS = ("weapon", "armour", "gear", "pack", "tool")


def _variants(name: str) -> list[str]:
    n = re.sub(r"\s*\((?:[^()]*)\)\s*$", "", name).strip()
    out = [name, n]
    n2 = re.sub(r"\barmour\b", "Armor", n, flags=re.IGNORECASE)
    out += [n2, f"{n2} Armor" if not n2.lower().endswith("armor") else n2]
    if n.lower().endswith("s") and not n.lower().endswith("ss"):
        out.append(n[:-1])
    m = re.match(r"^(.*?)['’]s clothes$", n, re.IGNORECASE) or re.match(r"^(\w+) clothes$", n, re.IGNORECASE)
    if m:
        out.append(f"Clothes, {m.group(1)}{'’s' if '’' in n or chr(39) in n else ''}")
    return list(dict.fromkeys(x for x in out if x))


def resolve_name(rules, kinds, name) -> str | None:
    """The rules_id of an entry of one of `kinds` the name names, or None."""
    for v in _variants(name):
        for k in kinds:
            e = rules.by_name(k, v)
            if e is not None:
                return f"{e.source}:{e.kind}:{e.id}"
    return None


def skill_id(name: str) -> str | None:
    from ..characters.resolve import SKILL_BY_NAME
    return SKILL_BY_NAME.get(norm_name(re.sub(r"\s*\(.*\)$", "", name)))


def language_id(rules, name: str) -> str | None:
    return resolve_name(rules, ("language",), name)


# ---------------------------------------------------------------- the choices from what's stated
def _pick_kind(ch) -> str:
    k = ch.key
    if ch.answered_by == "spellcasting":
        return "cantrips" if k.endswith("/cantrips") else "prepared"
    tail = k.split("/")[-1].split("@")[0]
    if tail == "skills" or tail.startswith("grant-skills"):
        return "skills"
    if tail == "expertise":
        return "expertise"
    if tail in ("languages",) or tail.startswith("grant-languages") or k.startswith("core/languages"):
        return "languages"
    if tail.startswith("grant-tools"):
        return "tools"
    if tail == "weapon-mastery":
        return "weapons"
    if tail.startswith("grant-cantrips"):
        return "cantrips"
    if any(":feat:" in a for a in ch.allowed):
        return "feats"
    return "options"


def bare(s: str) -> str:
    """A name for matching: lower case, letters, digits and single spaces only."""
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", norm_name(s)).split())


def _stated_first(ch, got, stated):
    """The picks a reply ties to this choice's feature ("Skillful: Investigation") first."""
    label = bare(ch.label)
    want = [bare(p) for f, ps in stated.items() if bare(f) and bare(f) in label for p in ps]
    # a value the documents tie to another feature is never this choice's ("Variant Human languages: Elvish"
    # isn't one of the 2024 creation languages): it stays for its own choice, or unplaced for the owner
    elsewhere = {bare(p) for f, ps in stated.items() if bare(f) and bare(f) not in label for p in ps} - set(want)
    name = lambda x: bare(x.split(":")[-1].replace("-", " "))   # noqa: E731
    got = [x for x in got if name(x) not in elsewhere]
    first = [x for x in got if name(x) in want]
    return first + [x for x in got if x not in first]


def answer_choices(ans, rules, pools, option_picks, log, stated=None):
    """Fill answers['choices'] from the pools of stated values, catalogue order, smallest choice first;
    iterate while picks bring new choices. Returns the choices left open."""
    from ..characters.create import plan
    ans.setdefault("choices", {})
    left = []
    for _ in range(10):
        d, r, missing, unknown, picks = plan(ans, rules)
        todo = [ch for ch in missing if ch.answered_by in ("choices", "spellcasting") and not ch.creation_only]
        changed = False
        for ch in sorted(todo, key=lambda c: (len(c.allowed) or 999, c.key)):
            kind = _pick_kind(ch)
            if ch.key in ans["choices"]:
                continue
            if kind == "options":
                got = [o for o in ch.allowed if norm_name(o) in option_picks or
                       norm_name(o.replace("-", " ")) in option_picks]
            else:
                pool = pools.get(kind, [])
                got = [x for x in pool if not ch.allowed or x in ch.allowed or x.split(":")[-1] in ch.allowed]
                got = _stated_first(ch, got, stated or {})
            need = ch.choose
            if ch.answered_by == "spellcasting":
                have = len(picks.get(ch.key, []))
                need = ch.choose - have
            if kind in ("skills", "languages", "tools", "weapons", "expertise", "feats", "cantrips", "prepared") \
                    and len(got) >= need > 0:
                take = got[:need]
                for x in take:
                    if x in pools.get(kind, []):
                        pools[kind].remove(x)
                ans["choices"][ch.key] = [x.split(":")[-1] if ch.allowed and x.split(":")[-1] in ch.allowed
                                          and x not in ch.allowed else x for x in take]
                log.append((ch, take))
                changed = True
            elif kind == "options" and len(got) >= need > 0:
                ans["choices"][ch.key] = got[:need]
                log.append((ch, got[:need]))
                changed = True
        if not changed:
            left = [ch for ch in todo if ch.key not in ans["choices"]]
            break
    return left


def draft(ans, rules):
    """3a's create, as a draft for an import: the character data even with open choices or conflicts
    (each becomes a review row), creation-only choices (starting equipment) dropped: the gear comes
    from the sheet. (data, final resolution)."""
    from ..characters.create import derive, ordered, plan
    from ..characters.models import CharacterFile
    from ..characters.resolve import resolve
    d, r, missing, unknown, picks = plan(ans, rules)
    for a in ("details", "story", "vars", "companions", "money", "equipment", "rulings", "play_intent", "secret", "notes"):
        if ans.get(a):
            d[a] = copy.deepcopy(ans[a])
    from ..characters.create import _ac
    out = ordered(derive(d, r, rules, picks, hp=ans.get("hp") if isinstance(ans.get("hp"), dict) else None))
    for a in ("equipment", "play_intent", "secret", "notes"):
        if ans.get(a):
            out[a] = copy.deepcopy(ans[a])
    if ans.get("equipment") is not None:               # the sheet's gear, not the starting picks: AC from it
        out["equipment"] = copy.deepcopy(ans["equipment"])
        out["ac"] = _ac(out["equipment"], rules, {k: out["abilities"][k] for k in ABILITIES}, r)
    c = CharacterFile.model_validate(out)
    return out, resolve(c, rules)

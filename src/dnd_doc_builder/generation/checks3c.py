"""Phase 3c, round 2 of the Elias benchmark: checks that turn the reviewer's notes into rules.

- Off your turn (style v3, now checked): a turn-plan step whose trigger is another creature's roll or
  turn (a d20 replaced on an enemy's attack roll, a Reaction to an enemy leaving reach) belongs in the
  "Off your turn" line, not the turn plan: a V4 error in guide.combat's lists, and in the playbook's
  healing_order (it belongs in off_turn).
- The combos table (guide.combat, required part `combos-table`): a table Combo / How it works / When,
  holding every party_play partner of the playbook and, when the pack has a next level, at least one
  combo marked "(level N)".
- Combat spells aren't between-fight spells (v2.concentration): a sentence that sends a combat
  Concentration spell (its rules text has attack rolls, damage, Armor Class or saving throws) to
  between fights fails.
- Concentration spells: what the playbook's concentration_plan must name (the default and the one
  worth swapping in), now and at the next level.
"""
from __future__ import annotations

import re

OFF_TURN = re.compile(
    r"\b(?:enem(?:y|ies)|creature|monster|foe|DM)(?:['’]s)?\b[^?:]*?\b(?:rolls?|rolled|attack rolls?|saving throws?|"
    r"leaves?|leaving|moves? (?:away|out)|turns?|hits?|attacks?|casts?)\b|\breaction\b|\boff your turn\b",
    re.IGNORECASE)
LEAD = re.compile(r"^\s*(?:\*\*(?P<bold>.+?)\*\*|(?P<plain>[^?:]+[?:]))")
COMBOS_HEADER = ["combo", "how it works", "when"]
BETWEEN = re.compile(r"\b(?:between fights|outside (?:of )?combat|out of combat|in downtime|during downtime)\b",
                     re.IGNORECASE)
COMBAT_TEXT = re.compile(r"\b(?:attack rolls?|spell attack|damage|armor class|AC|saving throws?)\b", re.IGNORECASE)
LEVEL_MARK = re.compile(r"\(level \d+\b", re.IGNORECASE)          # "(level 5)" or "(level 5: ...)"


def _plain(s: str) -> str:
    return " ".join(str(s).replace("’", "'").replace("*", "").split())


def lead(text: str) -> str:
    """A turn-plan step's trigger: its bold lead-in, else the text up to its first '?' or ':'."""
    m = LEAD.match(str(text))
    return (m["bold"] or m["plain"] or "") if m else ""


def off_turn_trigger(text: str) -> bool:
    ld = lead(text)
    if not ld or _plain(ld).lower().startswith("off your turn"):
        return False
    return bool(OFF_TURN.search(_plain(ld)))


# ---------------------------------------------------------------- the character's spells
def _spell(rules, name_or_id):
    if ":" in str(name_or_id):
        parts = name_or_id.split(":")
        return rules.get("spell", parts[2]) if len(parts) == 3 else None
    return rules.by_name("spell", name_or_id)


def concentration_spells(c, r, rules, nxt=None) -> list:
    """The character's Concentration spells now (prepared, always prepared, cantrips) and the next
    level's (its always-prepared spells and the prepared picks' options): [(name, entry)]."""
    names = []
    sc = c.spellcasting
    if sc is not None:
        names += [x.name for x in sc.spells] + [x.name for x in sc.cantrips]
    names += [f"x:spell:{x}" for x in r.always_prepared]
    for g in (nxt or {}).get("gains", []):
        if g["gain"].split(":")[1:2] == ["spell"]:
            names.append(g["gain"])
        names += [o["rules_id"] for o in g.get("options", [])]
    out, seen = [], set()
    for n in names:
        e = _spell(rules, n)
        if e is not None and e.duration.concentration and e.name not in seen:
            seen.add(e.name)
            out.append((e.name, e))
    return out


def is_combat_spell(e) -> bool:
    return bool(COMBAT_TEXT.search(" ".join(str(x) for x in (e.text or []))))


# ---------------------------------------------------------------- section checks (V4)
def _items(out):
    for i, b in enumerate(out.blocks):
        if b.kind in ("bullets", "numbered"):
            for j, x in enumerate(b.items):
                yield f"blocks[{i}].items[{j}]", x


def section_checks(ctx, out) -> list:
    from .validators import Message
    slot = getattr(ctx.pack, "slot", "")
    msgs = []
    if slot == "guide.combat":
        for loc, x in _items(out):
            if off_turn_trigger(x):
                msgs.append(Message("V4", loc, repr(_plain(lead(x))[:80]),
                                    "this step's trigger is another creature's roll or turn: it goes in the \"Off "
                                    "your turn\" line after the turn plan, not in the plan"))
        msgs += combos_checks(ctx, out)
        msgs += standalone_checks(ctx, out)
    if slot == "v2.concentration":
        msgs += between_fights_checks(ctx, out)
        msgs += every_concentration_spell(ctx, out)
    return msgs


def _all_text(out) -> str:
    return _plain(" ".join([b.text for b in out.blocks] + [x for b in out.blocks for x in b.items] +
                           [" ".join(r) for b in out.blocks for r in b.rows])).lower()


def every_concentration_spell(ctx, out) -> list:
    """v2.concentration is a reference: every Concentration spell the character has (prepared, always
    prepared, cantrips) is listed with its when."""
    from .validators import Message
    from . import pack as P
    if ctx.subject is None:
        return []
    *_, (d, c, rules, r, ch) = P.character_layer(ctx.subject, with_playbook=False)
    text = _all_text(out)
    missing = [n for n, _ in concentration_spells(c, r, rules) if n.lower() not in text]
    return [Message("V4", "blocks", f"leaves out {', '.join(missing)}", "list every Concentration spell the character "
                                                                       "has, each with when it's worth it")] if missing else []


# 4: turn-plan steps stand alone; a touch spell says the ally is next to you
BACK_REF = re.compile(r"\b(?:that|the same|this) (?:ally|enemy|creature|target|one|foe)\b", re.IGNORECASE)
NEAR = re.compile(r"\bnext to you\b|\bwithin 5 feet\b|\badjacent\b|\bbeside you\b", re.IGNORECASE)


def touch_spells(c, rules) -> list[str]:
    names = []
    sc = c.spellcasting
    for x in ([y.name for y in sc.spells] + [y.name for y in sc.cantrips]) if sc is not None else []:
        e = rules.by_name("spell", x)
        if e is not None and e.range.kind == "touch":
            names.append(e.name)
    return names


def standalone_checks(ctx, out) -> list:
    from .validators import Message
    from . import pack as P
    msgs = []
    touch = []
    if ctx.subject is not None:
        *_, (d, c, rules, r, ch) = P.character_layer(ctx.subject, with_playbook=False)
        touch = touch_spells(c, rules)
    for loc, x in _items(out):
        t = _plain(x)
        m = BACK_REF.search(t)
        if m:
            msgs.append(Message("V4", loc, repr(m.group(0)), "a turn-plan step stands alone: say who it is (\"an ally "
                                                             "at 0 Hit Points\"), not \"that ally\" from an earlier step"))
        named = [n for n in touch if re.search(rf"\b{re.escape(n)}\b", t, re.IGNORECASE)]
        if named and not NEAR.search(t):
            msgs.append(Message("V4", loc, ", ".join(named), "a touch spell: say the ally is next to you"))
    return msgs


def _combos_tables(out):
    return [(i, b) for i, b in enumerate(out.blocks) if b.kind == "table" and
            [_plain(h).lower() for h in b.header] == COMBOS_HEADER]


def combos_checks(ctx, out) -> list:
    from .validators import Message
    from . import pack as P
    tables = _combos_tables(out)
    if not tables or ctx.subject is None:
        return []                                       # a missing table is the required part's message
    i, t = tables[0]
    rows = " ".join(_plain(" ".join(r)).lower() for r in t.rows)
    msgs = []
    pb = P.playbook_body(ctx.subject) or {}
    for p in pb.get("party_play", []):
        w = p.get("with", "")
        if w and _plain(w).lower() not in rows:
            msgs.append(Message("V4", f"blocks[{i}]", w, "the combos table holds every party_play combo of the playbook: "
                                                        f"add the one with {w}"))
    *_, (d, c, rules, r, ch) = P.character_layer(ctx.subject, with_playbook=False)
    nxt = P.next_level(ctx.subject, d, rules, r)
    if nxt and not LEVEL_MARK.search(rows):
        msgs.append(Message("V4", f"blocks[{i}]", "no next-level combo", f"add a combo from the next level, its When "
                                                                       f"or Combo marked \"(level {nxt['level']})\""))
    return msgs


def between_fights_checks(ctx, out) -> list:
    from .validators import Message
    from . import pack as P
    if ctx.subject is None:
        return []
    *_, (d, c, rules, r, ch) = P.character_layer(ctx.subject, with_playbook=False)
    combat = [n for n, e in concentration_spells(c, r, rules) if is_combat_spell(e)]
    msgs = []
    for i, b in enumerate(out.blocks):
        texts = [b.text] + list(b.items) + [" ".join(row) for row in b.rows]
        for t in texts:
            for sent in re.split(r"(?<=[.!?;])\s+", _plain(t)):         # clauses: "X in fights; Y between fights"
                if BETWEEN.search(sent):
                    named = [n for n in combat if re.search(rf"\b{re.escape(n)}\b", sent, re.IGNORECASE)]
                    if named:
                        msgs.append(Message("V4", f"blocks[{i}]", f"{', '.join(named)}: {sent[:70]!r}",
                                            "a combat spell isn't a between-fights spell: say when it's worth "
                                            "Concentration in a fight instead"))
    return msgs


# ---------------------------------------------------------------- the combos table as a part
def has_combos_table(out) -> bool:
    return bool(_combos_tables(out))

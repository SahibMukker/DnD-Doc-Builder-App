"""The mapper: a generation output (schema.GenOutput) -> content the real loader reads.

Target-aware (the kinds and fields each target takes are in TARGETS; V4 fails anything else):
  guide          h3 para bullets numbered checklist table callout (a named slot's blocks)
  v2             para subhead bullets table callout (a named slot, or an own section with its bar)
  card           para and bullets become the card's `text` (a bullet is "• item"), one tip its `tip`
  library-guide  the guide kinds, under a section bar, as a library guide section file

Deterministic: the same output always maps to the same blocks. What isn't Claude's to write comes
from the rules data or the slot spec (D2): a card's name, rules_id, src, min_level and uses; a
section's bar and title; table widths (from how long each column's cells are).
"""
from __future__ import annotations

from .schema import GenOutput

TARGETS = {
    "guide": {"h3": {"text"}, "para": {"text"}, "bullets": {"items"}, "numbered": {"items"},
              "checklist": {"items"}, "table": {"header", "rows"}, "callout": {"text", "title"}},
    "v2": {"para": {"text"}, "subhead": {"text"}, "bullets": {"items"}, "table": {"header", "rows"},
           "callout": {"text"}},
    "card": {"para": {"text"}, "bullets": {"items"}, "tip": {"text"}},
}
TARGETS["library-guide"] = TARGETS["guide"]
TARGETS["playbook"] = {"para": {"text"}}             # D16: each field as a para (generation/playbook.as_output)
REQUIRED = {"h3": {"text"}, "para": {"text"}, "subhead": {"text"}, "bullets": {"items"}, "numbered": {"items"},
            "checklist": {"items"}, "table": {"header", "rows"}, "callout": {"text"}, "tip": {"text"}}


def target_of(spec: dict) -> str:
    """guide | v2 | card | library-guide, from a slots.yaml spec."""
    return spec["task"] if spec["task"] in ("card", "library-guide") else spec["doc"]


def form_problems(out: GenOutput, target: str) -> list[tuple[str, str, str]]:
    """(location, what, why) for every block that doesn't fit its target (V4's form check)."""
    kinds = TARGETS[target]
    probs = []
    if not out.blocks:
        probs.append(("blocks", "no blocks", "a section needs at least one block"))
    for i, b in enumerate(out.blocks):
        loc = f"blocks[{i}]"
        if b.kind not in kinds:
            probs.append((loc, f"kind {b.kind!r}", f"this target takes {', '.join(kinds)}"))
            continue
        extra = b.filled() - kinds[b.kind]
        if extra:
            probs.append((loc, f"{b.kind} fills {', '.join(sorted(extra))}",
                          f"a {b.kind} block uses only {', '.join(sorted(kinds[b.kind]))}; leave the rest empty"))
        missing = REQUIRED[b.kind] - b.filled()
        if missing:
            probs.append((loc, f"{b.kind} without {', '.join(sorted(missing))}", "an empty block prints nothing"))
        if b.kind == "table":
            for r, row in enumerate(b.rows):
                if len(row) != len(b.header):
                    probs.append((f"{loc}.rows[{r}]", f"{len(row)} cells", f"the header has {len(b.header)}"))
        for j, it in enumerate(b.items):
            if not it.strip():
                probs.append((f"{loc}.items[{j}]", "an empty item", "every item needs text"))
    if target == "card":
        if sum(b.kind == "tip" for b in out.blocks) > 1:
            probs.append(("blocks", "more than one tip", "a card has at most one tip"))
        if not any(b.kind in ("para", "bullets") for b in out.blocks):
            probs.append(("blocks", "no para or bullets", "a card needs text"))
    return probs


def widths(header: list[str], rows: list[list[str]]) -> list[float]:
    """Column widths (fractions of the text width) from the longest cell of each column, each
    between 6 and 60 characters' worth; two decimals, summing to 1."""
    n = len(header)
    if n == 0:
        return []
    w = [min(60, max(6, max(len(str(r[c])) for r in [header, *rows] if c < len(r)))) for c in range(n)]
    total = sum(w)
    out = [round(x / total, 2) for x in w]
    out[-1] = round(1 - sum(out[:-1]), 2)
    return out


def _block(b, target: str):
    k = b.kind
    if k in ("para", "h3", "subhead"):
        return {k: b.text}
    if k in ("bullets", "numbered", "checklist"):
        return {k: list(b.items)}
    if k == "table":
        return {"table": {"widths": widths(b.header, b.rows), "header": list(b.header),
                          "rows": [list(r) for r in b.rows]}}
    if k == "callout":
        if target == "v2" or not b.title:
            return {"callout": b.text}
        return {"callout": {"text": b.text, "title": b.title}}
    raise ValueError(f"{k} doesn't map onto {target}")


def to_blocks(out: GenOutput, target: str) -> list:
    """The content blocks of a guide / v2 piece (form_problems must be empty)."""
    return [_block(b, target) for b in out.blocks]


def to_section(out: GenOutput, spec: dict) -> list:
    """A slot's blocks; an own v2 section (a spec with a title) starts with its bar."""
    blocks = to_blocks(out, target_of(spec))
    if spec.get("title"):
        blocks = [{"bar": spec["title"]}] + blocks
    return blocks


# ---------------------------------------------------------------- cards and library guide sections
def _uses_text(u) -> str | None:
    if u is None:
        return None
    if u.from_table:
        t = f"{{{{col.{u.from_table}}}}}"
    elif isinstance(u.count, int):
        t = str(u.count)
    else:
        t = f"{{{{max({u.count.min}, mod.{u.count.ability_mod})}}}}"
    return f"{t} per {'Short' if u.recharge == 'short' else 'Long'} Rest"


def card_fields(rules, rules_id: str) -> dict:
    """The card fields that come from the rules data (D2): name, rules_id, src, min_level, uses."""
    from ..rules.check import resolve_rules_id, rules_option
    e, f = resolve_rules_id(rules, rules_id)
    if f is None and e.kind == "feat":                 # a whole feat (Phase 3c): features/feats.yaml
        return {"name": e.name, "rules_id": rules_id, "src": FEAT_SRC[e.category]}
    if f is None and e.kind == "boon":                 # a campaign boon (3c): its parts are named in its text
        return {"name": e.name, "rules_id": rules_id, "src": "Campaign boon"}
    if f is None:
        raise ValueError(f"{rules_id}: a card is for a feature, an option, a feat or a boon, not a whole {e.kind}")
    o = rules_option(rules, rules_id)
    levelled = e.kind in ("class", "subclass")
    out = {"name": (o or f).name, "rules_id": rules_id,
           "src": f"{e.name} {f.level}" if levelled else e.name}
    if levelled and f.level > 1:
        out["min_level"] = f.level
    uses = _uses_text(f.uses) if o is None else None
    if uses:
        out["uses"] = uses
    return out


def to_card(out: GenOutput, rules, rules_id: str) -> dict:
    """A library card (features/<file>.yaml `features:` item)."""
    text = []
    for b in out.blocks:
        if b.kind == "para":
            text.append(b.text)
        elif b.kind == "bullets":
            text += [f"• {x}" for x in b.items]
    card = card_fields(rules, rules_id)
    card["text"] = text[0] if len(text) == 1 else text
    tip = next((b.text for b in out.blocks if b.kind == "tip"), None)
    if tip:
        card["tip"] = tip
    return card


FEAT_SRC = {"origin": "Origin feat", "general": "General feat", "fighting_style": "Fighting Style feat",
            "epic_boon": "Epic Boon feat"}


# ---------------------------------------------------------------- spell cards (Phase 3c)
TIME = {"action": "Action", "bonus_action": "Bonus action", "reaction": "Reaction"}


def _plural(n, unit):
    return f"{n} {unit}{'s' if n != 1 else ''}"


def spell_card_fields(e) -> dict:
    """A spell card's mechanical fields from the rules entry (D2), in the library's display terms
    (library/spells*.yaml): check-library compares exactly these with the entry."""
    ct = e.casting_time
    r, d, c = e.range, e.duration, e.components
    if r.kind == "distance":
        rng = f"{r.feet} ft" if r.feet else _plural(r.miles, "mile")
    else:
        rng = r.kind.capitalize() + (f" ({r.area.size_ft}-foot {r.area.shape})" if r.area else "")
    if d.kind == "timed":
        dur = ("Up to " if d.concentration or d.up_to else "") + _plural(d.amount, d.unit)
    else:
        dur = {"instantaneous": "Instantaneous", "until_dispelled": "Until dispelled", "special": "Special"}[d.kind]
    comps = ", ".join(x for x, on in (("V", c.v), ("S", c.s), ("M", bool(c.m))) if on)
    out = {"name": e.name, "rules_id": f"{e.source}:spell:{e.id}", "level": e.level, "school": e.school,
           "casting_time": TIME.get(ct.unit) or _plural(ct.amount, ct.unit), "range": rng, "duration": dur,
           "components": comps}
    if d.concentration:
        out["concentration"] = True
    if e.ritual:
        out["ritual"] = True
    return out


def spell_has_higher(e) -> bool:
    return bool(e.higher_level)          # "Using a Higher-Level Spell Slot." or "Cantrip Upgrade."


def to_spell_card(out: GenOutput, rules, rules_id: str) -> dict:
    """A library spell card (spells*.yaml `spells:` item): the rules data's fields, Claude's `desc`
    (the text blocks, one paragraph) and `higher` (the tip block: how the spell scales)."""
    from ..rules.check import resolve_rules_id
    e, _ = resolve_rules_id(rules, rules_id)
    text = []
    for b in out.blocks:
        if b.kind == "para":
            text.append(b.text)
        elif b.kind == "bullets":
            text += list(b.items)
    card = spell_card_fields(e)
    card["desc"] = " ".join(t.strip() for t in text)
    tip = next((b.text for b in out.blocks if b.kind == "tip"), None)
    if tip:
        card["higher"] = tip
    return card


COLOURS = {"class": "class", "subclass": "subclass", "species": "species", "background": "class"}


def to_library_section(out: GenOutput, rules, rules_id: str) -> dict:
    """A library guide section file (blocks.LibrarySection) for a class, subclass or species."""
    from ..rules.check import resolve_rules_id
    e, f = resolve_rules_id(rules, rules_id)
    if f is not None or e.kind not in COLOURS:
        raise ValueError(f"{rules_id}: a library guide section is for a class, subclass, species or background")
    title = f"The {e.name} class" if e.kind == "class" else e.name            # "Draconic Sorcery", "Variant Human"
    bar = {"section": {"title": title, "sub": "for {{short}}", "colour": COLOURS[e.kind]}}
    return {"rules_id": rules_id, "slots": {}, "blocks": [bar] + to_blocks(out, "library-guide")}

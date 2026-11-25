"""The base layouts: generic v2 / guide / official layouts driven by the character's data, the
resolver and the library cards (package data in dnd_doc_builder/layouts/base/; no character text
and no book text).

A character uses them with `extends: base` in v2/_doc.yaml, guide/_doc.yaml or official.yaml, and
can add, replace or remove sections by name (DATA_FORMAT.md, "Base layouts"). The data-driven
blocks (blocks.V2_DATA_BLOCKS / GUIDE_DATA_BLOCKS) are expanded here into ordinary blocks, so
they render through the same block renderers as hand-written content.

Missing pieces: a feature without a library card ("card missing: <rules_id>"), a spell without a
spell card, a base guide section without a library guide section, an empty named slot. In a
--draft build each is a placeholder; a normal build fails and lists them all.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..common import ABIL_NAMES, SKILLS, _Attr, sgn
from ..content_yaml import ContentError, load
from ..paths import PACKAGE_DIR
from ..rules.models import ITEM_KINDS
from .models import CharacterFile
from .resolve import SKILL_IDS, resolve, rid

BASE = PACKAGE_DIR / "layouts" / "base"
DOC_FILE = "_doc.yaml"
SLOTS_DIR = "slots"
# features the base sheet has no card for: the choice of a subclass or a feat (the pick gets its
# own card), and Spellcasting (the spell pages)
NO_CARD = ("ability-score-improvement", "epic-boon", "spellcasting")
ORIGIN_ORDER = ("class", "subclass", "species", "background", "feat", "boon")


# ---------------------------------------------------------------- who uses the base
def extends_base(path: Path) -> bool:
    try:
        data = load(path).data if Path(path).exists() else None
    except ContentError:
        return False
    return isinstance(data, dict) and data.get("extends") == "base"


def uses_base(folder) -> bool:
    folder = Path(folder)
    return any(extends_base(p) for p in (folder / "v2" / DOC_FILE, folder / "guide" / DOC_FILE, folder / "official.yaml"))


# ---------------------------------------------------------------- the context
@dataclass
class LayoutContext:
    ch: object
    rules: object
    c: CharacterFile
    res: object
    res20: object
    draft: bool = False
    missing: list = field(default_factory=list)

    def gap(self, text, guide=False):
        """A missing piece: a placeholder block in a draft, else recorded (the build fails)."""
        if text not in self.missing:
            self.missing.append(text)
        if not self.draft:
            return []
        return [{"callout": {"text": f"**{text}** (draft placeholder)"}}] if not guide else \
            [{"callout": {"text": f"**{text}** (draft placeholder)", "strong": True}}]

    def check(self, what):
        """Raise if a normal build has missing pieces (called when a document's story is built)."""
        if self.missing and not self.draft:
            raise ContentError(f"{what}: missing from the base layout (build with --draft to see placeholders):\n  "
                               + "\n  ".join(self.missing))

    def entry(self, rules_id):
        if not rules_id:
            return None
        source, kind, id_ = rules_id.split("@")[0].split("/")[0].split(":")
        e = self.rules.get(kind, id_)
        return e if e is not None and e.source == source else None

    def item(self, rules_id):
        parts = str(rules_id).split(":")
        id_ = parts[-1]
        for kind in ([parts[1]] if len(parts) == 3 else ITEM_KINDS):
            e = self.rules.get(kind, id_)
            if e is not None:
                return e
        return None


def context_for(ch, rules, draft=False) -> LayoutContext:
    """Resolve the character, attach the context and the base layouts' template names to it."""
    c = CharacterFile.model_validate(ch.d)
    res = resolve(c, rules, check_fields=False)
    res20 = resolve(c, rules, level=20, check_fields=False)
    ctx = LayoutContext(ch, rules, c, res, res20, draft)
    ch.layout = ctx
    ch.extra_ns = names(ctx)
    return ctx


# ---------------------------------------------------------------- sections
def doc_paths(folder: Path, d, doc: str) -> list[Path]:
    """The section files of a content folder: its own (sections:), or the base layout's with the
    character's add / replace / remove."""
    from ..content_render import section_files
    folder = Path(folder)
    if d.extends is None:
        return section_files(folder, d.sections)
    base_folder = BASE / doc
    from .. import blocks as B
    base = B.parse_doc(load(base_folder / DOC_FILE).data, B.V2Doc if doc == "v2" else B.GuideDoc, str(base_folder))
    order = [Path(f).stem for f in base.sections]
    paths = {Path(f).stem: base_folder / f for f in base.sections}
    where = folder / DOC_FILE
    for n in d.remove:
        if n not in paths:
            raise ContentError(f"{where}: remove: no base section {n!r} (base sections: {', '.join(order)})")
        order.remove(n)
    used = []
    for n, f in d.replace.items():
        if n not in paths:
            raise ContentError(f"{where}: replace: no base section {n!r} (base sections: {', '.join(order)})")
        paths[n] = folder / f
        used.append(f)
    for a in d.add:
        name = f"own:{Path(a.file).stem}"
        if a.after in (None, "end"):
            order.append(name)
        elif a.after == "start":
            order.insert(0, name)
        elif a.after in order:
            order.insert(order.index(a.after) + 1, name)
        elif f"own:{a.after}" in order:                  # after one of the character's own sections, added above
            order.insert(order.index(f"own:{a.after}") + 1, name)
        else:
            raise ContentError(f"{where}: add {a.file}: no base section {a.after!r} (nor an own section added above) to put it after")
        paths[name] = folder / a.file
        used.append(a.file)
    present = {p.name for p in folder.glob("*.yaml") if p.name != DOC_FILE}
    missing = [f for f in used if f not in present]
    if missing:
        raise ContentError(f"{where}: listed but missing: {', '.join(missing)}")
    unlisted = sorted(present - set(used))
    if unlisted:
        raise ContentError(f"{where}: section files not used by add / replace: {', '.join(unlisted)}")
    return [paths[n] for n in order]


def guide_settings(folder: Path, d):
    """cover / title / author / footer: the character's, else the base guide's (templates)."""
    from .. import blocks as B
    if d.extends is None:
        return d
    base = B.parse_doc(load(BASE / "guide" / DOC_FILE).data, B.GuideDoc, str(BASE / "guide"))
    return B.GuideDoc.model_validate({"sections": base.sections, "cover": (d.cover or base.cover).model_dump(),
                                      "title": d.title or base.title, "author": d.author or base.author,
                                      "footer": d.footer or base.footer})


# ---------------------------------------------------------------- template names
def _uses_template(how):
    if how[0] == "column":
        return f"{{{{col.{how[1]}}}}}"
    if how[0] == "ability":
        return f"{{{{max({how[2]}, mod.{how[1]})}}}}"
    return str(how[1])


def names(ctx: LayoutContext) -> dict:
    """The base layouts' extra template names (Character.extra_ns)."""
    c, r = ctx.c, ctx.res
    k = ctx.entry(c.build.class_)
    sub = ctx.entry(c.build.subclass)
    sp, bg = ctx.entry(c.build.species), ctx.entry(c.build.background)
    story = {f: "" for f in ("traits", "ideals", "bonds", "flaws", "appearance", "allies", "treasure")}
    if c.story is not None:
        story.update({f: getattr(c.story, f) or "" for f in story})
    cols = {key: (v if isinstance(v, int) else 0) for key, v in r.columns.items()}
    return {
        "class_name": k.name, "subclass_name": sub.name if sub else "", "species_name": sp.name,
        "background_name": bg.name, "class_title": f"{sub.name} {k.name}" if sub else k.name,
        "rules_edition": c.rules, "hit_die": k.hit_die, "col": _Attr(cols), "story": _Attr(story),
        # the official sheet's font sets a curly apostrophe apart ("Keeper' s"): straight ones there
        "attacks_text": _straight(attacks_text(ctx)), "proficiencies_text": _straight(proficiencies_text(ctx)),
        "equipment_text": _straight(", ".join(_item_label(ctx, it) for it in c.equipment)),
        "features_text": _straight(features_text(ctx)),
        "backstory_text": "\n".join(f"{a}: {b}" for a, b in (c.story.backstory if c.story else [])),
    }


# ---------------------------------------------------------------- weapons and attacks
def _weapons(ctx):
    seen, out = set(), []
    for it in ctx.c.equipment:
        e = ctx.item(it.id)
        if e is not None and e.kind == "weapon" and e.id not in seen:
            seen.add(e.id)
            out.append((it, e))
    return out


def weapon_rows(ctx):
    """[{name, to_hit, damage, range, notes}] for the weapons in `equipment` (templates)."""
    r = ctx.res
    mastery = {p.split(":")[-1] for ch in r.choices if ch.key.split("/")[-1].split("@")[0] == "weapon-mastery"
               for p in (ch.answer or [])}
    rows = []
    for it, e in _weapons(ctx):
        a = ("max(mod.str, mod.dex)" if "Finesse" in e.properties else "mod.dex" if e.weapon_kind == "ranged"
             else "mod.str")
        prof = e.category in r.weapons or e.id in r.weapons
        to_hit = f"{{{{sgn(pb + {a})}}}}" if prof else f"{{{{sgn({a})}}}}"
        dmg = f"{e.damage.dice}{{{{sgn({a})}}}} {e.damage.type.lower()}"
        if e.versatile:
            dmg += f" ({e.versatile}{{{{sgn({a})}}}} two-handed)"
        rng = (f"{e.range.normal}/{e.range.long} ft" if e.range else
               "Melee, 10 ft" if "Reach" in e.properties else "Melee, 5 ft")
        notes = ", ".join(e.properties)
        if e.id in mastery:
            notes = (notes + "; " if notes else "") + f"mastery: {e.mastery}"
        if not prof:
            notes = (notes + "; " if notes else "") + "not proficient"
        rows.append({"name": it.name or e.name, "to_hit": to_hit, "damage": dmg, "range": rng, "notes": notes})
    # every character's Unarmed Strike (the 2024 rules: 1 + Str modifier; or Grapple / Shove)
    rows.append({"name": "Unarmed Strike", "to_hit": "{{sgn(pb + mod.str)}}", "damage": "{{max(1, 1 + mod.str)}} bludgeoning",
                 "range": "Melee, 5 ft", "notes": "or Grapple / Shove: the target saves (Str or Dex) against {{8 + pb + mod.str}}"})
    return rows


def attacks_text(ctx) -> str:
    ch = ctx.ch
    lines = []
    if ctx.c.spellcasting is not None and ch.dc is not None:
        lines.append(f"Spells: save DC {ch.dc}, spell attack {sgn(ch.atk)} ({ABIL_NAMES[ctx.c.spellcasting.ability]})")
    for w in weapon_rows(ctx):
        lines.append(f"{w['name']}: {ch.t(w['to_hit'])}, {ch.t(w['damage'])}; {w['range']}"
                     + (f"; {w['notes']}" if w["notes"] else ""))
    return "\n".join(lines)


def proficiencies_text(ctx) -> str:
    c, r = ctx.c, ctx.res
    p = c.proficiencies
    lines = []
    for label, v in (("Armour", p and p.armour), ("Weapons", p and p.weapons), ("Tools", p and p.tools),
                     ("Languages", p and p.languages)):
        if v:
            lines.append(f"{label}: {v}")
    lines.append("Saves: " + ", ".join(ABIL_NAMES[a] for a in c.save_proficiencies))
    by_src = {}
    for name, src in c.skill_proficiencies.items():
        by_src.setdefault(src, []).append(name)
    lines.append("Skills: " + "; ".join(f"{', '.join(v)} ({s})" for s, v in by_src.items()))
    if p and p.senses:
        lines.append(f"Senses: {p.senses}")
    return "\n".join(_plain(x) for x in lines)


def _straight(s):
    return str(s).replace("\u2019", "'").replace("\u2018", "'")


def _plain(s):
    return str(s).replace("**", "").replace("*", "")


def features_text(ctx) -> str:
    groups = {}
    for f in ctx.res.features:
        if f.rid.split("/")[-1] in NO_CARD or f.rid.endswith("-subclass"):
            continue
        owner = ctx.entry(f.rid)
        head = {"feat": "FEATS", "boon": "BOONS"}.get(f.origin, (owner.name if owner else f.origin).upper())
        groups.setdefault(head, []).append(f.name)
    return "\n".join(f"{h}: {', '.join(v)}" for h, v in groups.items())


def _item_label(ctx, it):
    e = ctx.item(it.id)
    name = it.name or (e.name if e is not None else it.id.split(":")[-1])
    return name + (f" ({it.count})" if it.count else "")


def _item_notes(ctx, it):
    e = ctx.item(it.id)
    parts = []
    if e is None:
        pass
    elif e.kind == "armour":
        parts.append(f"+{e.ac_bonus} AC" if e.category == "shield" else
                     f"{e.category.capitalize()} armour, base **{e.base_ac}**"
                     + ("" if e.dex_cap == 0 else " + Dex" if e.dex_cap is None else f" + Dex (max {e.dex_cap})"))
        if e.str_req:
            parts.append(f"needs Strength {e.str_req}")
        if e.stealth_disadvantage:
            parts.append("disadvantage on Stealth")
    elif e.kind == "weapon":
        parts.append(f"{e.category.capitalize()} {e.weapon_kind} weapon, **{e.damage.dice} {e.damage.type.lower()}**"
                     + (f" ({e.versatile} two-handed)" if e.versatile else ""))
        if e.properties:
            parts.append(", ".join(e.properties))
    elif e.kind == "tool":
        parts.append(f"Tool ({ABIL_NAMES[e.ability]})")
    if e is not None and getattr(e, "weight_lb", None) is not None:
        parts.append(f"{e.weight_lb:g} lb")
    if it.note:
        parts.append(it.note)
    return "; ".join(parts)


# ---------------------------------------------------------------- v2 blocks
def slot_blocks(ctx, doc, name, optional, guide=False):
    path = Path(ctx.ch.folder) / doc / SLOTS_DIR / f"{name}.yaml"
    if path.exists():
        from .sections import split
        data, _ = split(load(path).data, str(path))       # a list, or {generated, blocks}
        if data:
            return data
    if optional:
        return []
    return ctx.gap(f"slot empty: {doc}/{name}", guide)


def attacks_blocks(ctx, notes):
    rows = [[w["name"], w["to_hit"], w["damage"], w["range"], notes.get(w["name"], w["notes"]) or "-"]
            for w in weapon_rows(ctx)]
    if ctx.c.spellcasting is not None and ctx.ch.dc is not None:
        rows.append(["Spells", "{{sgn(atk)}} / DC {{dc}}", "by spell", "by spell",
                     notes.get("Spells", "Spell attack and save DC ({{cast_name}})")])
    if not rows:
        return [{"para": "No weapons in equipment."}]
    return [{"table": {"widths": [0.2, 0.13, 0.27, 0.13, 0.27], "header": ["Attack", "To hit / DC", "Damage", "Range", "Notes"],
                       "cols": ["cell/b", "cellc/b", "cell", "cell", "small"], "rows": rows}}]


def tracker_blocks(ctx):
    rows = []
    r = ctx.res
    sc = r.spellcasting
    if sc and sc["slots"]:
        rest = "Short rest" if sc["pact_magic"] else "Long rest"
        for lvl in sorted(sc["slots"]):
            rows.append([f"Level {lvl} spell slots", f"{{{{slots[{lvl}]}}}}",
                         {"boxes": f"{{{{slots[{lvl}]}}}}", "key": f"Slot{lvl}"}, rest, "Spend one to cast a spell of this level or lower"])
    for u in r.uses:
        if not u["count"]:
            continue
        t = _uses_template(r.uses_how[u["rid"]])
        key = "".join(w.capitalize() for w in u["rid"].split("/")[-1].split(":")[-1].split("-"))
        rest = {"short": "Short rest", "long": "Long rest"}[u["recharge"]]
        rows.append([u["name"], t, {"boxes": t, "key": key}, rest, _plain(u["regain"] or "")])
    rows.append(["Hit Dice (d{{hit_die}})", "{{level}}", {"boxes": "{{level}}", "key": "HitDice"}, "Long rest (all)",
                 "Short rest: spend any, roll each d{{hit_die}}{{sgn(mod.con)}}"])
    return [{"table": {"widths": [0.24, 0.07, 0.27, 0.15, 0.27], "header": ["Resource", "Max", "Used", "Recharges", "Notes"],
                       "cols": ["cell/b", "cellbc/b", "cell", "small", "small"], "rows": rows, "align_top": False}}]


def feature_card_blocks(ctx):
    """feature_cards groups (by origin) from the resolver, cards by rules_id; missing cards are
    placeholders (draft) or recorded."""
    lib = ctx.ch.features()
    by_rid = {}
    for name, card in lib.items():
        if card.get("rules_id"):
            by_rid.setdefault(card["rules_id"], name)
    groups, overrides = {}, {}
    for f in sorted(ctx.res.features, key=lambda f: ORIGIN_ORDER.index(f.origin)):
        if f.rid.split("/")[-1] in NO_CARD or f.rid.endswith("-subclass"):
            continue
        owner = ctx.entry(f.rid)
        head = {"feat": "Feats", "boon": "Boons", "background": f"{owner.name} background"}.get(f.origin, owner.name)
        name = by_rid.get(f.rid)
        if name is None:
            text = f"card missing: {f.rid}"
            if text not in ctx.missing:
                ctx.missing.append(text)
            if not ctx.draft:
                continue
            name = f"{f.name} (card missing)"
            overrides[name] = {"name": f.name, "src": f.rid, "text": f"**{text}** (draft placeholder)"}
        groups.setdefault(head, []).append(name)
    if not groups:
        return []
    return [{"feature_cards": {"groups": [{"heading": h, "features": v} for h, v in groups.items()],
                               **({"overrides": overrides} if overrides else {})}}]


def equipment_blocks(ctx):
    rows = [[_item_label(ctx, it), _item_notes(ctx, it) or "-"] for it in ctx.c.equipment]
    out = []
    if rows:
        out.append({"table": {"widths": [0.34, 0.66], "header": ["Item", "Rules & notes"], "rows": rows, "pad": 2.8}})
    else:
        out.append({"para": "No equipment recorded."})
    return out + [{"space": 5}, "coins"]


def companion_blocks(ctx):
    if not ctx.c.companions:
        return []
    out = ["page_break", {"bar": {"title": "Companions", "sub": "stat blocks; their numbers come from character.yaml"}}]
    for comp in ctx.c.companions:
        out.append({"subhead": comp.name + (f" ({comp.kind})" if comp.kind else "")})
        ab = comp.abilities
        speed = ", ".join(f"{k} {v} ft" for k, v in comp.speeds.items())
        out.append({"table": {"widths": [0.2, 0.8], "rows": [["AC", str(comp.ac)], ["HP", str(comp.hp)], ["Speed", speed],
                                                             ["From", comp.source]]}})
        out.append({"table": {"widths": [1 / 6] * 6, "header": ["Str", "Dex", "Con", "Int", "Wis", "Cha"],
                              "cols": ["cellc"] * 6,
                              "rows": [[f"{ab[a]} ({sgn((ab[a] - 10) // 2)})" for a in ("str", "dex", "con", "int", "wis", "cha")]]}})
        if comp.attacks:
            out.append({"table": {"widths": [0.25, 0.15, 0.3, 0.3], "header": ["Attack", "To hit", "Damage", "Notes"],
                                  "rows": [[x.name, x.to_hit or "-", x.damage or "-", x.notes or "-"] for x in comp.attacks]}})
        if comp.traits:
            out.append({"bullets": [f"**{t.name}.** {t.text}" for t in comp.traits]})
        out.append({"space": 6})
    return out


def story_blocks(ctx):
    s = ctx.c.story
    if s is None:
        return [{"bar": "Story"}, {"para": "No story yet (story: in character.yaml)."}]
    out = []
    if s.appearance:
        out += [{"bar": "Appearance"}, {"para": s.appearance}, {"space": 6}]
    left = [x for lbl, v in (("Personality traits", s.traits), ("Ideals", s.ideals)) if v
            for x in ({"subhead": lbl}, {"para": {"text": v, "style": "small"}})]
    right = [x for lbl, v in (("Bonds", s.bonds), ("Flaws", s.flaws)) if v
             for x in ({"subhead": lbl}, {"para": {"text": v, "style": "small"}})]
    if left or right:
        out += [{"bar": "Personality"}, {"two_cols": {"left": left or [{"space": 1}], "right": right or [{"space": 1}]}},
                {"space": 6}]
    if s.allies:
        out += [{"bar": "Allies & Organizations"}, {"para": s.allies}, {"space": 6}]
    if s.treasure:
        out += [{"bar": "Treasure & Keepsakes"}, {"para": s.treasure}, {"space": 6}]
    if s.backstory:
        out += [{"bar": "Backstory"}, {"stages": [list(x) for x in s.backstory]}]
    return out


def spellcasting_blocks(ctx):
    if ctx.c.spellcasting is None:
        return []
    return ["page_break", {"bar": {"title": "Spellcasting", "sub": "save DC {{dc}}  |  spell attack {{sgn(atk)}}  |  "
                                                                   "{{cast_name}} is your spellcasting ability"}},
            "spell_strip", {"space": 6}, "spell_cards"]


V2_EXPAND = {
    "attacks_auto": lambda ctx, m: attacks_blocks(ctx, m.notes),
    "resource_tracker": lambda ctx, m: tracker_blocks(ctx),
    "equipment_table": lambda ctx, m: equipment_blocks(ctx),
    "companions": lambda ctx, m: companion_blocks(ctx),
    "story_auto": lambda ctx, m: story_blocks(ctx),
    "spellcasting_auto": lambda ctx, m: spellcasting_blocks(ctx),
    "named_slot": lambda ctx, m: slot_blocks(ctx, "v2", m.name, m.optional),
}


# ---------------------------------------------------------------- guide blocks
def include_blocks(ctx, of, slots):
    field_ = {"class": "class_", "subclass": "subclass", "species": "species", "background": "background"}[of]
    rules_id = getattr(ctx.c.build, field_)
    if rules_id is None:
        return []
    for base in reversed(ctx.ch.library_folders()):
        for p in sorted((Path(base) / "guide").glob("*.yaml")):
            data = load(p).data
            if isinstance(data, dict) and data.get("rules_id") == rules_id:
                return ["page_break", {"include": {"name": p.stem, "slots": dict(slots)}}]
    return ["page_break"] + ctx.gap(f"guide section missing: {rules_id}", guide=True)


def guide_spells_blocks(ctx, colour):
    sc = ctx.c.spellcasting
    if sc is None:
        return []
    rows = []
    for x in sc.cantrips:
        rows.append([x.name, "Cantrip", _spell_note(ctx, x.name, x.source, False)])
    for x in sc.spells:
        rows.append([x.name, str(x.level), _spell_note(ctx, x.name, x.source, x.domain or x.always)])
    return ["page_break", {"section": {"title": "Spells", "sub": "Every spell {{short}} has ready", "colour": colour}},
            {"table": {"widths": [0.3, 0.12, 0.58], "header": ["Spell", "Level", "Notes"], "rows": rows}}]


def _spell_note(ctx, name, source, always):
    sp = ctx.rules.by_name("spell", name)
    bits = []
    if always:
        bits.append("always prepared")
    if source:
        bits.append(f"from {source}")
    if sp is not None:
        if sp.duration.concentration:
            bits.append("concentration")
        if sp.ritual:
            bits.append("ritual")
        bits.append(sp.school.lower())
    return ", ".join(bits) or "-"


def gear_blocks(ctx):
    rows = [[_item_label(ctx, it), _item_notes(ctx, it) or "-"] for it in ctx.c.equipment]
    if not rows:
        return [{"para": "No equipment recorded."}]
    return [{"table": {"widths": [0.35, 0.65], "header": ["Item", "What it is"], "rows": rows}}]


def feats_blocks(ctx):
    rows = []
    for frid, lv in sorted(ctx.res.feats, key=lambda x: x[1]):
        e = ctx.entry(frid)
        if e is not None:
            rows.append([e.name, str(lv), e.category.replace("_", " ")])
    if not rows:
        return [{"para": "No feats yet."}]
    return [{"table": {"widths": [0.4, 0.2, 0.4], "header": ["Feat", "Taken at level", "Kind"], "rows": rows}}]


def timeline_picks(ctx) -> dict:
    """{level: [names]}: every pick of a feature's option (inline, like a Divine Order, or from a
    class option list, like Metamagic) and every feat picked by a choice, at the level of its
    choice key. Skills, tools, languages, equipment, spells and ability increases aren't listed:
    the sheets show those."""
    from ..rules.check import rules_option
    out = {}
    for ch in ctx.res20.choices:
        if ch.answered_by != "choices" or ch.creation_only or not ch.answer:
            continue
        for p in ch.answer:
            name = None
            if ":feat:" in p:
                e = ctx.entry(p)
                name = e.name if e is not None else None
            elif ch.owner.count("/") == 1:                     # the owner is a feature: p may be its option
                try:
                    o = rules_option(ctx.rules, f"{ch.owner}/{p.split('/')[-1]}")
                except KeyError:
                    o = None
                name = o.name if o is not None else None
            if name:
                out.setdefault(ch.level, []).append(name)
    return out


def timeline_blocks(ctx, colour):
    """Levels 1-20: the title names the class and subclass features gained (three at most); the
    row's lines list every pick made at that level (timeline_picks), so no pick is cut off."""
    by_level = {}
    for f in ctx.res20.features:
        # a picked option-list option (rules_id <entry>/<feature>/<option>) is listed with the picks
        if f.origin in ("class", "subclass") and not f.rid.endswith("-subclass") and f.rid.count("/") < 2:
            by_level.setdefault(f.level, []).append(f.name)
    picks = timeline_picks(ctx)
    choice_levels = {ch.level for ch in ctx.res20.choices if not ch.creation_only and ch.answered_by != "spellcasting"}
    rows = []
    for lv in range(1, 21):
        names_ = by_level.get(lv, [])
        if not names_ and lv not in choice_levels:
            continue
        title = ", ".join(names_[:3]) + (" …" if len(names_) > 3 else "") or "A new choice"
        row = {"level": str(lv), "title": title, "choice": lv in choice_levels, "hot": lv == ctx.c.level}
        if picks.get(lv):
            row["lines"] = ["Picked: " + ", ".join(picks[lv])]
        rows.append(row)
    # a diagram doesn't split across pages: one of at most TIMELINE_ROWS rows each (20 rows overflow a page)
    return [{"level_timeline": {"colour": colour, "rows": rows[i:i + TIMELINE_ROWS]}}
            for i in range(0, len(rows), TIMELINE_ROWS)] or [{"level_timeline": {"colour": colour, "rows": []}}]


TIMELINE_ROWS = 10


GUIDE_EXPAND = {
    "named_slot": lambda ctx, m: slot_blocks(ctx, "guide", m.name, m.optional, guide=True),
    "include_rules": lambda ctx, m: include_blocks(ctx, m.of, m.slots),
    "spells_auto": lambda ctx, m: guide_spells_blocks(ctx, m.colour),
    "gear_auto": lambda ctx, m: gear_blocks(ctx),
    "feats_auto": lambda ctx, m: feats_blocks(ctx),
    "timeline_auto": lambda ctx, m: timeline_blocks(ctx, m.colour),
}


# ---------------------------------------------------------------- official.yaml
def official_values(ch, off: dict) -> dict:
    """official.yaml with `extends: base`: the base mapping, with the character's own fields /
    sizes on top. `weapon_rows: auto` takes the first three weapons (templates)."""
    ctx = ch.layout
    if ctx is None:
        raise ContentError(f"{ch.folder}/official.yaml: extends: base needs the rules data (build with the "
                           f"character's --private / campaign layers)")
    base = load(BASE / "official.yaml").data
    out = {"passive_skill": off.get("passive_skill", base.get("passive_skill", "Perception")),
           "sizes": {**base.get("sizes", {}), **(off.get("sizes") or {})},
           "fields": {**base.get("fields", {}), **(off.get("fields") or {})}}
    rows = off.get("weapon_rows", base.get("weapon_rows"))
    if rows == "auto":
        rows = [{"name": w["name"], "bonus": w["to_hit"], "damage": w["damage"].split(" (")[0]}
                for w in weapon_rows(ctx)[:3]]
    out["weapon_rows"] = rows or []
    return out


# ---------------------------------------------------------------- a new character's layout files
def write_base_layout_files(folder, data):
    """The layout files of a new character folder: v2/, guide/ and official.yaml extending the
    base layouts. Returns the files written."""
    from ..content_yaml import dump
    folder = Path(folder)
    out = []
    head = "# Uses the base layout (dnd_doc_builder/layouts/base/). Add, replace or remove sections by name:\n" \
           "# docs/DATA_FORMAT.md, \"Base layouts\". Named slots: <doc>/slots/<name>.yaml."
    for doc in ("v2", "guide"):
        (folder / doc).mkdir(parents=True, exist_ok=True)
        p = folder / doc / DOC_FILE
        p.write_bytes(dump({"extends": "base"}, head).encode("utf-8"))
        out.append(p)
    p = folder / "official.yaml"
    p.write_bytes(dump({"extends": "base"}, head.replace("Add, replace or remove sections by name", "Override "
                                                         "fields / sizes / weapon_rows by name")).encode("utf-8"))
    out.append(p)
    return out

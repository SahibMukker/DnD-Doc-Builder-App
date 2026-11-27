"""The form readers (no model): a filled character sheet's form fields as sourced values.

- The official 2014 5E sheet (a party member's; the fixture: Wren's rendered official sheet): its AcroForm
  fields, read back through the same field map the filler writes with (official_map.json and the
  names fill_official.build_values uses). A round-trip test (fill, then read) keeps the two in step.
- The D&D Beyond layout (step 4): widgets with no /AcroForm, read page by page.

Each value carries its source: the file, the page and the field name (D18's {file, page, field}).
Free-text boxes (features, equipment, attacks, proficiencies) are returned whole: they're the
evidence the area calls read (consent-scanned first), never parsed here.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..paths import OFFICIAL_MAP

MAP = json.loads(OFFICIAL_MAP.read_text(encoding="utf-8"))
ABILS = ("str", "dex", "con", "int", "wis", "cha")

# semantic key -> field name: the names fill_official.build_values writes (official sheet, 2014 layout)
OFFICIAL_SCALARS = {
    "name": "CharacterName", "class_level": "ClassLevel", "background": "Background", "player": "PlayerName",
    "species": "Race ", "alignment": "Alignment", "xp": "XP", "faction": "FactionName", "prof_bonus": "ProfBonus",
    "passive_perception": "Passive", "ac": "AC", "initiative": "Initiative", "speed": "Speed", "hp_max": "HPMax",
    "hit_dice": "HDTotal",
    "money.cp": "CP", "money.sp": "SP", "money.ep": "EP", "money.gp": "GP", "money.pp": "PP",
    "details.age": "Age", "details.height": "Height", "details.weight": "Weight", "details.eyes": "Eyes",
    "details.skin": "Skin", "details.hair": "Hair",
}
# the free-text boxes (official.yaml's `fields` in our layouts; the player's prose on an imported sheet)
OFFICIAL_TEXT = {
    "story.traits": "PersonalityTraits ", "story.ideals": "Ideals", "story.bonds": "Bonds", "story.flaws": "Flaws",
    "story.appearance": "Appearance", "story.allies": "Allies", "story.backstory": "Backstory",
    "story.treasure": "Treasure", "text.equipment": "Equipment", "text.features": "Features and Traits",
    "text.features_2": "Feat+Traits", "text.attacks": "AttacksSpellcasting", "text.proficiencies": "ProficienciesLang",
}


@dataclass
class Value:
    value: str
    file: str
    page: int
    field: str

    def source(self) -> dict:
        return {"file": self.file, "page": self.page, "field": self.field}


def _pages_of(reader) -> dict[str, int]:
    """Field name -> 1-based page its widget is on."""
    out = {}
    for i, p in enumerate(reader.pages, 1):
        for a in p.get("/Annots") or []:
            a = a.get_object()
            t = a.get("/T")
            if t is None and a.get("/Parent") is not None:
                t = a["/Parent"].get_object().get("/T")
            if t is not None:
                out.setdefault(str(t), i)
    return out


def _checked(v) -> bool:
    return v not in (None, "", "/Off", "Off")


def read_official(path) -> dict:
    """{key: Value} of a filled official sheet: the scalars, the six scores, save and skill proficiency
    (checkboxes: "yes" / "no"), the spells by level (spells.<level>: one Value per line, `prepared` in
    spells.<level>.prepared), the slots, and the free-text boxes."""
    from pypdf import PdfReader
    path = Path(path)
    r = PdfReader(str(path))
    fields = r.get_fields() or {}
    pages = _pages_of(r)

    def val(name):
        f = fields.get(name)
        v = None if f is None else f.get("/V")
        return "" if v in (None, "/Off") else str(v)

    def mk(name, v=None):
        return Value(val(name) if v is None else v, path.name, pages.get(name, 0), name)
    out: dict = {}
    for k, n in {**OFFICIAL_SCALARS, **OFFICIAL_TEXT}.items():
        out[k] = mk(n)
    for a, (big, oval) in MAP["abilities"].items():
        out[f"score.{a}"] = mk(big)
        out[f"mod.{a}"] = mk(oval)
    for a, (fld, box) in MAP["saves"].items():
        out[f"save.{a}"] = mk(fld)
        out[f"save_prof.{a}"] = mk(box, "yes" if _checked(fields.get(box, {}).get("/V")) else "no")
    for sk, (fld, box) in MAP["skills"].items():
        out[f"skill.{sk}"] = mk(fld)
        out[f"skill_prof.{sk}"] = mk(box, "yes" if _checked(fields.get(box, {}).get("/V")) else "no")
    for lvl, spec in MAP["spell_levels"].items():
        lines = []
        for line in spec["lines"]:
            v = val(line["field"])
            if v.strip():
                prepared = bool(line["box"]) and _checked(fields.get(line["box"], {}).get("/V"))
                lines.append((mk(line["field"]), prepared))
        out[f"spells.{lvl}"] = lines
        if spec["slots"]:
            out[f"slots.{lvl}"] = mk(spec["slots"])
    out["spellcasting.ability"] = mk("SpellcastingAbility 2")
    out["spellcasting.dc"] = mk("SpellSaveDC  2")
    out["spellcasting.attack"] = mk("SpellAtkBonus 2")
    return out


CLASS_LEVEL = re.compile(r"^\s*(?P<cls>[A-Za-z][A-Za-z' ]*?)\s+(?P<level>\d{1,2})\s*(?:\((?P<sub>[^)]+)\))?\s*$")


def class_level(text: str) -> tuple[str, int | None, str | None]:
    """'Ranger 4 (Drakewarden)' -> ('Ranger', 4, 'Drakewarden'); unparsed: (text, None, None)."""
    m = CLASS_LEVEL.match(text or "")
    if not m:
        return text, None, None
    return m["cls"].strip(), int(m["level"]), (m["sub"] or "").strip() or None


SPELL_NOTE = re.compile(r"\s*\(([^)]*)\)\s*$")


def spell_name(line: str) -> tuple[str, str]:
    """'Hunter's Mark (always; 2 free)' -> ("Hunter's Mark", 'always; 2 free'); 'Alarm (ritual)' ->
    ('Alarm', 'ritual')."""
    m = SPELL_NOTE.search(line or "")
    return ((line[:m.start()].strip(), m.group(1).strip()) if m else ((line or "").strip(), ""))

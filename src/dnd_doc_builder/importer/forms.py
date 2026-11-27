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


# ---------------------------------------------------------------- the D&D Beyond layout (orphan widgets, no /AcroForm)
DNDB_SCALARS = {
    "name": "CharacterName", "class_level": "CLASS  LEVEL", "player": "PLAYER NAME", "species": "RACE",
    "background": "BACKGROUND", "xp": "EXPERIENCE POINTS", "alignment": "ALIGNMENT", "ac": "AC", "hp_max": "MaxHP",
    "speed": "Speed", "initiative": "Init", "prof_bonus": "ProfBonus", "passive_perception": "Passive1",
    "spellcasting.ability": "spellCastingAbility0", "spellcasting.dc": "spellSaveDC0",
    "spellcasting.attack": "spellAtkBonus0",
    "money.cp": "CP", "money.sp": "SP", "money.ep": "EP", "money.gp": "GP", "money.pp": "PP",
    "details.age": "AGE", "details.height": "HEIGHT", "details.weight": "WEIGHT", "details.eyes": "EYES",
    "details.skin": "SKIN", "details.hair": "HAIR",
}
DNDB_TEXT = {
    "story.traits": "PersonalityTraits", "story.ideals": "Ideals", "story.bonds": "Bonds", "story.flaws": "Flaws",
    "story.appearance": "Appearance", "story.allies": "AlliesOrganizations", "story.backstory": "Backstory",
    "text.features": "FeaturesTraits1", "text.features_2": "FeaturesTraits2", "text.features_3": "FeaturesTraits3",
    "text.actions": "Actions1", "text.actions_2": "Actions2", "text.proficiencies": "ProficienciesLang",
    "text.defenses": "Defenses", "text.senses": "AdditionalSenses", "text.save_notes": "SaveModifiers",
    "text.notes": "AdditionalNotes1", "text.notes_2": "AdditionalNotes2",
}
DNDB_MODS = {"str": "STRmod", "dex": "DEXmod", "con": "CONmod", "int": "INTmod", "wis": "WISmod", "cha": "CHamod"}
DNDB_SAVES = {"str": "Strength", "dex": "Dexterity", "con": "Constitution", "int": "Intelligence", "wis": "Wisdom",
              "cha": "Charisma"}
SPELL_ROW = re.compile(r"^(?:spell)?(?:Name|name)(?P<i>BlankHeader\d+|\d+)$", re.IGNORECASE)


def widgets(path) -> list[tuple[int, str, str]]:
    """(page, field name, value) of every filled widget of a PDF, its own /AcroForm or not."""
    from pypdf import PdfReader
    from .gate import widget_values
    r = PdfReader(str(path))
    return [(i, n, v) for i, p in enumerate(r.pages, 1) for n, v in widget_values(p)]


def read_dndb(path) -> dict:
    """{key: Value} of a D&D Beyond-layout sheet, in read_official's keys; its spells as `spells.all`
    (level unknown here: the mapper takes it from the rules data), its equipment as `equipment.rows`."""
    path = Path(path)
    got = {}
    for page, name, value in widgets(path):
        got.setdefault(name.strip(), (page, name, value))

    def mk(name):
        page, real, value = got.get(name.strip(), (0, name, ""))
        return Value(str(value), path.name, page, real)
    out: dict = {k: mk(n) for k, n in {**DNDB_SCALARS, **DNDB_TEXT}.items()}
    for a in ABILS:
        out[f"score.{a}"] = mk(a.upper())
        out[f"mod.{a}"] = mk(DNDB_MODS[a])
        out[f"save.{a}"] = mk(f"ST {DNDB_SAVES[a]}")
        prof = got.get(f"{DNDB_SAVES[a][:3]}Prof") or got.get(f"{DNDB_SAVES[a][:3].capitalize()}Prof")
        out[f"save_prof.{a}"] = Value("yes" if prof and str(prof[2]).strip() else "no", path.name, prof[0] if prof else 0,
                                      prof[1] if prof else f"{DNDB_SAVES[a][:3]}Prof")
    for sk, (fld, _box) in MAP["skills"].items():
        base = fld.strip()
        out[f"skill.{sk}"] = mk(base)
        prof = got.get(f"{base}Prof")
        out[f"skill_prof.{sk}"] = Value("yes" if prof and str(prof[2]).strip() in ("P", "E", "•") else "no",
                                        path.name, prof[0] if prof else 0, prof[1] if prof else f"{base}Prof")
        if prof and str(prof[2]).strip() == "E":
            out[f"skill_expertise.{sk}"] = Value("yes", path.name, prof[0], prof[1])
    # the spell rows: name, prepared mark (O / A), source (Sorcerer (new), Draconic (always)), notes ((suggested))
    rows = []
    for name, (page, real, value) in got.items():
        m = SPELL_ROW.match(name)
        if not m or str(value).strip().startswith("==="):
            continue
        i = m["i"]

        def col(*names):
            for n in names:
                if n in got:
                    return str(got[n][2])
            return ""
        prep = col(f"spellPrepared{i}", f"Prepared{i}")
        source = col(f"spellSource{i}", f"SpellSource{i}")
        notes = col(f"spellNotes{i}", f"Notes{i}")
        marks = []
        if prep.strip() == "A" or "always" in source.lower():
            marks.append("always")
        if "suggested" in notes.lower() or "(new)" in source.lower():
            marks.append("suggested")
        text = str(value).strip() + (f" ({'; '.join(marks)})" if marks else "")
        rows.append((page, real, Value(text, path.name, page, real), prep.strip() in ("O", "A")))
    out["spells.all"] = [(v, prepared) for _, _, v, prepared in rows]
    eq = []
    for name, (page, real, value) in got.items():
        m = re.match(r"^Eq Name(\d+)$", name)
        if m and str(value).strip():
            q = got.get(f"Eq Qty{m.group(1)}")
            eq.append((int(m.group(1)), Value(str(value), path.name, page, real),
                       Value(str(q[2]) if q else "1", path.name, q[0] if q else page, q[1] if q else "")))
    out["equipment.rows"] = [(n, q) for _, n, q in sorted(eq, key=lambda x: x[0])]
    return out

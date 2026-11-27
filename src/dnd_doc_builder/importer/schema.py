"""D18, the import schemas: flat and strict, one per area (some areas in parts), for JSON structured output.

A single value is a `Sourced`: {where, value, quote, confidence}. A row of several values (a feat, a spell,
an item, an attack) has its own string fields and one source for the row. `where` is the evidence label's
location copied exactly: `<file> p<page>` for a page, `<file> p<page> / <field>` for a form field, `<file>
p0` for the notes; the mapper parses it into D18's {file, page, field}. `quote` is the shortest exact words
of that source that show the value: checked locally against pypdf's text of the page or the field's value,
never trusted. `""` and `[]` mean absent.

Why this shape (step 3, measured with tiny probe calls): the API refuses a strict schema whose compiled
grammar is too large (a 400), and the grammar grows with the fields of every object. A nested source
object per field failed every area; a flat {file, page, field, quote, confidence} per value still failed
four of five; one `where` string per value, with the larger areas in parts of at most about eight values
each, compiles. Every part is its own call over the same evidence; the parts' replies are merged into the
area's model.

Every key is required and additionalProperties is false throughout: 0 optional and 0 union-typed
parameters in every part.
"""
from __future__ import annotations

import copy
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ..generation.schema import _inline

Confidence = Literal["high", "medium", "low"]
Basis = Literal["DM", "RAW", "none"]
WHERE = re.compile(r"^\s*(?P<file>.+?)\s+p(?P<page>\d+)(?:\s*/\s*(?P<field>.*?))?\s*$")


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Src(_M):
    """The source fields every value and row carries; file / page / field parsed from `where`."""
    where: str
    quote: str
    confidence: Confidence

    @property
    def file(self) -> str:
        m = WHERE.match(self.where or "")
        return m["file"].strip() if m else ""

    @property
    def page(self) -> int:
        m = WHERE.match(self.where or "")
        return int(m["page"]) if m else 0

    @property
    def field(self) -> str:
        m = WHERE.match(self.where or "")
        return (m["field"] or "").strip() if m else ""


class Sourced(Src):
    value: str


class BSourced(Sourced):
    basis: Basis                              # the DM's stat block, the published rule (RAW), or none marked


# ---------------------------------------------------------------- area 1
class Increase(Src):
    granted_by: str                           # what grants it, as the sheet names it
    ability: str
    amount: str


class Area1(_M):
    name: Sourced
    short_name: Sourced
    player: Sourced
    class_name: Sourced
    subclass: Sourced
    level: Sourced
    species: Sourced
    background: Sourced
    alignment: Sourced
    xp: Sourced
    faction: Sourced
    edition_stated: Sourced
    str_score: Sourced
    dex_score: Sourced
    con_score: Sourced
    int_score: Sourced
    wis_score: Sourced
    cha_score: Sourced
    ability_method_stated: Sourced
    increases: list[Increase]
    hp_max: Sourced
    ac: Sourced
    speed: Sourced
    age: Sourced
    height: Sourced
    weight: Sourced
    eyes: Sourced
    hair: Sourced
    skin: Sourced
    notes: str


# ---------------------------------------------------------------- area 2
class FeatureOption(Src):
    feature: str                              # the feature or choice, as the sheet names it (Fighting Style)
    pick: str                                 # what was picked (Archery)


class Feat(Src):
    name: str
    level: str
    granted_by: str                           # what gave it: a species trait, a background, a class level's ASI


class Spell(Src):
    name: str
    level: str                                # 0 for a cantrip
    granted_by: str                           # the class, or the feature that grants or prepares it
    marked: Literal["chosen", "suggested", "always"]


class Area2(_M):
    skills: list[Sourced]
    saves: list[Sourced]
    expertise: list[Sourced]
    languages: list[Sourced]
    tools: list[Sourced]
    weapon_masteries: list[Sourced]
    fighting_style: Sourced
    feature_options: list[FeatureOption]
    feats: list[Feat]
    increases: list[Increase]
    spells: list[Spell]
    notes: str


# ---------------------------------------------------------------- area 3
class Item(Src):
    name: str
    count: str
    equipped: Literal["yes", "no"]
    note: str


class Area3(_M):
    items: list[Item]
    focus: Sourced
    cp: Sourced
    sp: Sourced
    ep: Sourced
    gp: Sourced
    pp: Sourced
    notes: str


# ---------------------------------------------------------------- area 4
class Stage(Src):
    stage: str
    text: str


class Area4(_M):
    traits: Sourced
    ideals: Sourced
    bonds: Sourced
    flaws: Sourced
    appearance: Sourced
    allies: Sourced
    treasure: Sourced
    backstory: list[Stage]
    play_intent_text: Sourced
    must_use: list[Sourced]                   # features, spells and feats the documents say the player leans on
    avoid: list[Sourced]
    notes: str


# ---------------------------------------------------------------- area 5
class Speed(Src):
    mode: str                                 # walk | fly | climb | swim | burrow
    feet: str
    basis: Basis


class Attack(Src):
    name: str
    to_hit: str
    damage: str
    notes: str
    basis: Basis


class Trait(Src):
    name: str
    text: str
    basis: Basis


class Area5(_M):
    name: BSourced
    kind: BSourced
    ac: BSourced
    hp: BSourced
    speeds: list[Speed]
    str_score: BSourced
    dex_score: BSourced
    con_score: BSourced
    int_score: BSourced
    wis_score: BSourced
    cha_score: BSourced
    attacks: list[Attack]
    traits: list[Trait]
    open_questions: list[Sourced]
    notes: str


AREAS = {1: Area1, 2: Area2, 3: Area3, 4: Area4, 5: Area5}
NAMES = {1: "identity, build and abilities", 2: "choices, spells and feats", 3: "equipment",
         4: "story and the play_intent proposal", 5: "the companion's stat block"}
# each part is one call (`notes` goes in every part; the parts' notes are joined)
PARTS = {
    1: [["name", "short_name", "player", "class_name", "subclass", "level", "species", "background"],
        ["alignment", "xp", "faction", "edition_stated", "ability_method_stated", "increases"],
        ["str_score", "dex_score", "con_score", "int_score", "wis_score", "cha_score"],
        ["hp_max", "ac", "speed", "age", "height", "weight", "eyes", "hair", "skin"]],
    2: [["skills", "saves", "expertise", "languages", "tools", "weapon_masteries", "fighting_style"],
        ["feature_options", "feats", "increases", "spells"]],
    3: [None],
    4: [None],
    5: [["name", "kind", "ac", "hp", "speeds", "attacks"],
        ["str_score", "dex_score", "con_score", "int_score", "wis_score", "cha_score"],
        ["traits", "open_questions"]],
}


def schema(area: int, part: int | None = None) -> dict:
    """The area's schema, or one part of it (PARTS: its fields and `notes`)."""
    full = _inline(AREAS[area].model_json_schema())
    keys = PARTS[area][part] if part is not None else None
    if keys is None:
        return full
    s = copy.deepcopy(full)
    keep = list(keys) + ["notes"]
    s["properties"] = {k: v for k, v in s["properties"].items() if k in keep}
    s["required"] = [k for k in s["required"] if k in keep]
    return s


def counts(sch) -> tuple[int, int]:
    """(optional parameters, union-typed parameters) of a JSON schema: both must be 0."""
    opt = uni = 0

    def walk(v):
        nonlocal opt, uni
        if isinstance(v, dict):
            if "anyOf" in v or "oneOf" in v:
                uni += 1
            if v.get("type") == "object":
                opt += len(set(v.get("properties", {})) - set(v.get("required", [])))
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(sch)
    return opt, uni


def merge(area: int, texts: list) -> tuple[object, str | None]:
    """The parts' replies (JSON texts, in PARTS order) as one area model, or (None, why)."""
    import json
    from pydantic import ValidationError
    data, notes = {}, []
    try:
        for t in texts:
            d = json.loads(t or "")
            notes.append(d.pop("notes", ""))
            data.update(d)
        data["notes"] = " ".join(n for n in notes if n)
        return AREAS[area].model_validate(data), None
    except (ValueError, ValidationError) as e:
        return None, f"{type(e).__name__}: {str(e)[:300]}"


def parse(area: int, text):
    return merge(area, [text])

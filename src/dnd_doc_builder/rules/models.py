"""The rules data format: one pydantic model per entry kind (docs/RULES_FORMAT.md).

Every entry has the common fields (Entry); each kind adds its own. Models are strict: unknown keys
are errors, numbers must be numbers, text must be text. Markdown-lite in `text` and the other text
fields is checked by the loader (it knows the file and line), not here.

Field names use Canadian spelling (`armour`); the SRD's own words inside text stay verbatim (US).
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

KEBAB = r"^[a-z0-9]+(-[a-z0-9]+)*$"
SNAKE = r"^[a-z][a-z0-9_]*$"
Id = Annotated[str, Field(pattern=KEBAB)]
Ability = Literal["str", "dex", "con", "int", "wis", "cha"]
Edition = Literal["2014", "2024"]
Number = Union[int, float]

KINDS = ("class", "subclass", "species", "background", "feat", "spell", "weapon", "armour", "gear",
         "tool", "pack", "condition", "monster")
SCHOOLS = ("Abjuration", "Conjuration", "Divination", "Enchantment", "Evocation", "Illusion",
           "Necromancy", "Transmutation")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=True)


# ---------------------------------------------------------------- text
class Table(Model):
    caption: str | None = None
    columns: list[str]
    rows: list[list[Union[str, int, None]]]

    @model_validator(mode="after")
    def _row_widths(self):
        for i, r in enumerate(self.rows):
            if len(r) != len(self.columns):
                raise ValueError(f"table row {i + 1} has {len(r)} cells, but there are {len(self.columns)} columns")
        return self


class TableBlock(Model):
    table: Table


# A text item: a string is one Markdown-lite paragraph; {table: ...} is a table.
TextItem = Union[str, TableBlock]


# ---------------------------------------------------------------- choices and grants
class Choose(Model):
    """`{choose: N, from: [...]}`: pick N of the listed options (names or ids)."""
    choose: int = Field(ge=1)
    from_: list[str] = Field(alias="from", min_length=1)

    @model_validator(mode="after")
    def _enough(self):
        if self.choose > len(self.from_):
            raise ValueError(f"choose {self.choose} from only {len(self.from_)} options")
        return self


StrOrChoose = Union[str, Choose]


class GrantedProficiencies(Model):
    armour: list[StrOrChoose] = []
    weapons: list[StrOrChoose] = []
    tools: list[StrOrChoose] = []
    skills: list[StrOrChoose] = []
    saves: list[Ability] = []


class AsiChoice(Model):
    """Ability score increases the player distributes: e.g. +2 / +1 among three abilities."""
    choose: int = Field(ge=1)
    from_: list[Ability] = Field(alias="from", min_length=1)
    amount: int = Field(ge=1)


class Grants(Model):
    """Simple, unconditional grants. Anything conditional stays text."""
    proficiencies: GrantedProficiencies | None = None
    languages: list[StrOrChoose] = []
    senses: dict[str, int] = {}                 # {darkvision: 60}
    speed: dict[str, int] = {}                  # {walk: 30, fly: 30}
    resistances: list[StrOrChoose] = []
    asi: dict[Ability, int] | list[AsiChoice] | None = None
    cantrips: list[StrOrChoose] = []            # spell ids


# ---------------------------------------------------------------- the common fields
class Entry(Model):
    id: Id
    kind: str
    name: str = Field(min_length=1)
    source: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    pages: list[Annotated[int, Field(ge=1)]] | None = None
    edition: Edition | None = None
    verified: Literal["memory", "book"] | None = None
    text: list[TextItem] = []
    replaces: str | None = Field(default=None, pattern=r"^[a-z0-9-]+:[a-z0-9]+(-[a-z0-9]+)*$")

    @model_validator(mode="after")
    def _one_page_field(self):
        if (self.page is None) == (self.pages is None):
            raise ValueError("give exactly one of page / pages (the PDF page index, 1-based)")
        if self.pages is not None:
            if len(self.pages) < 2 or self.pages != sorted(set(self.pages)):
                raise ValueError("pages: two or more page numbers, ascending, no repeats (one page: use page)")
        return self

    @property
    def page_list(self) -> list[int]:
        return [self.page] if self.page is not None else list(self.pages)

    @property
    def key(self) -> tuple[str, str]:
        return self.kind, self.id


# ---------------------------------------------------------------- spells
class CastingTime(Model):
    unit: Literal["action", "bonus_action", "reaction", "minute", "hour"]
    amount: int | None = Field(default=None, ge=1)    # minutes / hours
    trigger: str | None = None                       # reaction: "which you take when ..."

    @model_validator(mode="after")
    def _shape(self):
        if self.unit in ("minute", "hour") and self.amount is None:
            raise ValueError(f"casting_time: {self.unit} needs an amount")
        if self.unit not in ("minute", "hour") and self.amount is not None:
            raise ValueError(f"casting_time: {self.unit} takes no amount")
        if self.trigger is not None and self.unit != "reaction":
            raise ValueError("casting_time: only a reaction has a trigger")
        return self


class Area(Model):
    shape: Literal["cone", "cube", "cylinder", "emanation", "line", "sphere"]
    size_ft: int = Field(ge=1)


class Range(Model):
    kind: Literal["self", "touch", "distance", "sight", "unlimited", "special"]
    feet: int | None = Field(default=None, ge=1)
    miles: int | None = Field(default=None, ge=1)
    area: Area | None = None

    @model_validator(mode="after")
    def _shape(self):
        if self.kind == "distance" and (self.feet is None) == (self.miles is None):
            raise ValueError("range: a distance has exactly one of feet / miles")
        if self.kind != "distance" and (self.feet is not None or self.miles is not None):
            raise ValueError(f"range: {self.kind} has no feet / miles")
        if self.area is not None and self.kind != "self":
            raise ValueError("range: an area goes with kind self (e.g. Self (15-foot Cone))")
        return self


class Components(Model):
    v: bool
    s: bool
    m: str | None = None                  # the material text, verbatim
    m_cost_gp: Number | None = None
    m_consumed: bool | None = None

    @model_validator(mode="after")
    def _shape(self):
        if self.m is None and (self.m_cost_gp is not None or self.m_consumed is not None):
            raise ValueError("components: m_cost_gp / m_consumed need m")
        return self


class Duration(Model):
    kind: Literal["instantaneous", "timed", "until_dispelled", "special"]
    amount: int | None = Field(default=None, ge=1)
    unit: Literal["round", "minute", "hour", "day"] | None = None
    concentration: bool = False

    @model_validator(mode="after")
    def _shape(self):
        if (self.kind == "timed") != (self.amount is not None and self.unit is not None):
            raise ValueError("duration: timed needs amount and unit (and only timed has them)")
        return self


class Spell(Entry):
    kind: Literal["spell"]
    level: int = Field(ge=0, le=9)
    school: Literal[SCHOOLS]
    classes: list[Id] = Field(min_length=1)
    casting_time: CastingTime
    range: Range
    components: Components
    duration: Duration
    ritual: bool = False
    higher_level: str | None = None        # "Using a Higher-Level Spell Slot." / "Cantrip Upgrade." paragraph


# ---------------------------------------------------------------- classes and subclasses
class UsesCount(Model):
    ability_mod: Ability
    min: int = 1


class Uses(Model):
    count: int | UsesCount | None = None
    from_table: str | None = Field(default=None, pattern=SNAKE)   # a column of the class table
    recharge: Literal["short", "long"]
    regain: str | None = None                                    # text: e.g. one use on a Short Rest

    @model_validator(mode="after")
    def _one(self):
        if (self.count is None) == (self.from_table is None):
            raise ValueError("uses: give exactly one of count / from_table")
        return self


class Option(Model):
    id: Id
    name: str
    text: list[TextItem] = []
    grants: Grants | None = None


class FeatureChoice(Model):
    """A choice inside a feature, e.g. Divine Order: choose 1 of Protector / Thaumaturge."""
    id: Id
    choose: int = Field(ge=1)
    options: list[Option] = Field(min_length=1)


class Feature(Model):
    id: Id
    name: str
    level: int = Field(ge=1, le=20)
    text: list[TextItem] = []
    choices: list[FeatureChoice] = []
    uses: Uses | None = None
    grants: Grants | None = None


class ClassLevel(BaseModel):
    """One row of a class table: level, pb, features (ids of the class's features gained at this
    level; a feature gained again, like Ability Score Improvement, is listed again), whether a
    subclass feature comes at this level, slots, plus the class's own columns (snake_case keys:
    whole numbers, text or null)."""
    model_config = ConfigDict(extra="allow", strict=True)
    level: int = Field(ge=1, le=20)
    pb: int = Field(ge=2, le=6)
    features: list[Id] = []
    subclass_feature: bool = False                # the table says "Subclass feature" at this level
    slots: dict[int, int] | None = None

    @model_validator(mode="after")
    def _extras(self):
        import re
        for k, v in (self.model_extra or {}).items():
            if not re.fullmatch(SNAKE, k):
                raise ValueError(f"class table column {k!r} must be snake_case")
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, str))):
                raise ValueError(f"class table column {k}: a whole number, text or null")
        if self.slots is not None:
            for lvl, n in self.slots.items():
                if not 1 <= lvl <= 9 or n < 0:
                    raise ValueError("slots: {spell level 1-9: count}")
        return self


class TableColumn(Model):
    key: str = Field(pattern=SNAKE)
    label: str


class ClassProficiencies(Model):
    armour: list[str] = []
    weapons: list[str] = []
    tools: list[StrOrChoose] = []
    skills: Choose | list[str] = []


class EquipmentOption(Model):
    id: str = Field(pattern=r"^[A-Z]$")
    items: list[str] = []
    gp: int = 0


class Spellcasting(Model):
    ability: Ability
    list: Id                                     # the class whose spell list it uses
    focus: str | None = None                     # e.g. "Holy Symbol"
    prepares: Literal["long_rest", "level_up"]   # when the prepared list can change


class Class(Entry):
    kind: Literal["class"]
    hit_die: Literal[6, 8, 10, 12]
    primary_ability: list[Ability] = Field(min_length=1)
    saves: list[Ability] = Field(min_length=2, max_length=2)
    proficiencies: ClassProficiencies
    starting_equipment: list[EquipmentOption] = []
    spellcasting: Spellcasting | None = None
    subclass_level: int = Field(ge=1, le=20)
    table_columns: list[TableColumn] = []        # the class's own table columns, in print order
    table: list[ClassLevel] = Field(min_length=20, max_length=20)
    features: list[Feature] = []
    spell_list: dict[int, list[Id]] = {}         # spell level (0 = cantrips): spell ids

    @model_validator(mode="after")
    def _table(self):
        if [r.level for r in self.table] != list(range(1, 21)):
            raise ValueError("table: one row per level, 1 to 20 in order")
        ids = {f.id for f in self.features}
        for r in self.table:
            missing = [f for f in r.features if f not in ids]
            if missing:
                raise ValueError(f"table level {r.level}: features {missing} aren't in features")
        cols = {c.key for c in self.table_columns}
        for r in self.table:
            extra = set(r.model_extra or {}) - cols
            if extra:
                raise ValueError(f"table level {r.level}: columns {sorted(extra)} aren't in table_columns")
        return self


class Subclass(Entry):
    kind: Literal["subclass"]
    parent: Id
    features: list[Feature] = []
    always_prepared: dict[int, list[Id]] = {}   # class level: spell ids


# ---------------------------------------------------------------- species, backgrounds, feats
class Species(Entry):
    kind: Literal["species"]
    creature_type: str = "Humanoid"
    size: list[Literal["Tiny", "Small", "Medium", "Large"]] = Field(min_length=1)
    speed: int = Field(ge=0)
    traits: list[Feature] = []
    grants: Grants | None = None


class Background(Entry):
    kind: Literal["background"]
    abilities: list[Ability] = Field(min_length=3, max_length=3)
    feat: Id
    equipment: list[EquipmentOption] = []
    grants: Grants | None = None


class Feat(Entry):
    kind: Literal["feat"]
    category: Literal["origin", "general", "fighting_style", "epic_boon"]
    prerequisite: str | None = None
    repeatable: bool = False
    grants: Grants | None = None


# ---------------------------------------------------------------- equipment
class Armour(Entry):
    kind: Literal["armour"]
    category: Literal["light", "medium", "heavy", "shield"]
    base_ac: int | None = Field(default=None, ge=10)
    ac_bonus: int | None = Field(default=None, ge=1)
    dex_cap: int | None = Field(default=None, ge=0)   # null = full Dex; 0 = no Dex
    str_req: int | None = None
    stealth_disadvantage: bool = False
    weight_lb: Number
    cost_gp: Number
    don_doff: str                                 # "1 Minute to Don or Doff", verbatim

    @model_validator(mode="after")
    def _shape(self):
        if self.category == "shield":
            if self.ac_bonus is None or self.base_ac is not None or self.dex_cap is not None:
                raise ValueError("a shield has ac_bonus, and no base_ac / dex_cap")
        else:
            if self.base_ac is None or self.ac_bonus is not None:
                raise ValueError("armour has base_ac, and no ac_bonus")
            expected = {"light": None, "medium": 2, "heavy": 0}[self.category]
            if self.dex_cap != expected:
                raise ValueError(f"{self.category} armour: dex_cap must be {expected} (null = full Dex, 0 = no Dex)")
        return self


class Damage(Model):
    dice: str = Field(pattern=r"^(\d+d\d+|\d+)$")
    type: str


class WeaponRange(Model):
    normal: int = Field(ge=1)
    long: int = Field(ge=1)


class Weapon(Entry):
    kind: Literal["weapon"]
    category: Literal["simple", "martial"]
    weapon_kind: Literal["melee", "ranged"]
    damage: Damage
    versatile: str | None = Field(default=None, pattern=r"^\d+d\d+$")
    properties: list[str] = []
    range: WeaponRange | None = None
    ammunition: str | None = None
    mastery: str
    weight_lb: Number | None = None               # null: the table shows "—" (Sling)
    cost_gp: Number


class Gear(Entry):
    kind: Literal["gear"]
    cost_gp: Number | None = None
    weight_lb: Number | None = None


class Tool(Entry):
    kind: Literal["tool"]
    cost_gp: Number
    weight_lb: Number
    ability: Ability
    utilize: list[str] = []          # the Utilize uses, verbatim (with their DCs)
    craft: list[str] = []            # items it can craft (names)


class Pack(Entry):
    kind: Literal["pack"]
    cost_gp: Number
    weight_lb: Number
    contents: list[str] = []


class Condition(Entry):
    kind: Literal["condition"]


class Monster(Entry):
    """Reserved: monsters aren't converted in Phase 2 (common fields only)."""
    kind: Literal["monster"]


MODELS: dict[str, type[Entry]] = {
    "class": Class, "subclass": Subclass, "species": Species, "background": Background, "feat": Feat,
    "spell": Spell, "weapon": Weapon, "armour": Armour, "gear": Gear, "tool": Tool, "pack": Pack,
    "condition": Condition, "monster": Monster,
}
assert tuple(MODELS) == KINDS

AnyEntry = Annotated[Union[tuple(MODELS.values())], Field(discriminator="kind")]


# ---------------------------------------------------------------- registry and datasets
class Source(Model):
    key: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9.]+)*$")
    title: str
    edition: Edition | None
    publisher: str
    licence: str
    shippable: bool


class SourcesFile(Model):
    sources: list[Source] = Field(min_length=1)

    @field_validator("sources")
    @classmethod
    def _unique(cls, v):
        keys = [s.key for s in v]
        dup = sorted({k for k in keys if keys.count(k) > 1})
        if dup:
            raise ValueError(f"duplicate source keys: {dup}")
        return v


class Dataset(Model):
    """<dataset>/_dataset.yaml: where a built-in dataset came from."""
    source: str
    version: str
    attribution: str
    pdf: str                         # file name of the source PDF (read by path, never committed)
    pdf_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    pdf_pages: int = Field(ge=1)
    page_offset: int                 # printed page number = PDF page index - page_offset
    converter: str                   # the tool that wrote the data
    converter_commit: str            # git commit of the converter when the data was written

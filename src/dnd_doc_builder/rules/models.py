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
         "tool", "pack", "condition", "boon", "monster", "language", "rule")
ITEM_KINDS = ("weapon", "armour", "gear", "tool", "pack")      # what an item reference can name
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
    """`{choose: N, from: [...]}`: pick N of the listed options (names or ids). In
    grants.languages only, `default: <id>` ("you learn Draconic, or another language of your
    choice if you already know it"): the default is granted, unless the character already knows
    it, and then the choice is made."""
    choose: int = Field(ge=1)
    from_: list[str] = Field(alias="from", min_length=1)
    default: str | None = None

    @model_validator(mode="after")
    def _enough(self):
        if self.choose > len(self.from_):
            raise ValueError(f"choose {self.choose} from only {len(self.from_)} options")
        if self.default is not None and self.choose != 1:
            raise ValueError("default: only with choose: 1 (the one language you'd otherwise learn)")
        return self


StrOrChoose = Union[str, Choose]


class ItemCount(Model):
    """An item with a count or a note: `{id: handaxe, count: 4}`, `{id: book, note: prayers}`."""
    id: Id
    count: int | None = Field(default=None, ge=1)
    note: str | None = None

    @model_validator(mode="after")
    def _something(self):
        if self.count is None and self.note is None:
            raise ValueError("an item mapping has a count or a note (otherwise write the id alone)")
        return self


class ItemChoice(Model):
    """`{choose: 1, from: [ids]}`: e.g. "a Musical Instrument of your choice"."""
    choose: int = Field(ge=1)
    from_: list[Id] = Field(alias="from", min_length=1)
    count: int | None = Field(default=None, ge=1)
    note: str | None = None          # "chosen for the tool proficiency above"

    @model_validator(mode="after")
    def _enough(self):
        if self.choose > len(self.from_):
            raise ValueError(f"choose {self.choose} from only {len(self.from_)} items")
        return self


# An item reference (starting equipment, background equipment, pack contents): an item id, an id
# with a count / note, or a choice of items.
ItemRef = Union[Annotated[str, Field(pattern=KEBAB)], ItemCount, ItemChoice]


class GrantedProficiencies(Model):
    armour: list[StrOrChoose] = []
    weapons: list[StrOrChoose] = []
    tools: list[StrOrChoose] = []
    skills: list[StrOrChoose] = []
    saves: list[Ability] = []


class AsiChoice(Model):
    """`{choose: N, from: [abilities], amount: A}`: +A to each of N different abilities from the
    list ("Increase your Strength or Dexterity score by 1": choose 1, amount 1). `max_score`: the
    cap these increases respect (20; the Epic Boons' "to a maximum of 30")."""
    choose: int = Field(ge=1)
    from_: list[Ability] = Field(alias="from", min_length=1)
    amount: int = Field(ge=1)
    max_score: int = Field(default=20, ge=1, le=30)


class AsiPoints(Model):
    """`{points: P, max_each: M, from: [abilities]}`: P points spread over the listed abilities, at
    most M on any one. The 2024 background rule ("increase one by 2 and another by 1, or all three
    by 1": points 3, max_each 2) and the Ability Score Improvement feat ("one by 2, or two by 1":
    points 2, max_each 2) are this form."""
    points: int = Field(ge=1)
    max_each: int = Field(ge=1)
    from_: list[Ability] = Field(alias="from", min_length=1)
    max_score: int = Field(default=20, ge=1, le=30)

    @model_validator(mode="after")
    def _fits(self):
        if self.max_each > self.points:
            raise ValueError(f"max_each {self.max_each} is more than the {self.points} points")
        if self.points > self.max_each * len(self.from_):
            raise ValueError(f"{self.points} points can't be spread over {len(self.from_)} abilities at {self.max_each} each")
        return self


AsiGrant = Union[AsiChoice, AsiPoints]


class UnarmouredAc(Model):
    """3c: "While you aren't wearing armor, your base Armor Class equals 10 plus your <abilities> modifiers"
    (Draconic Resilience, Unarmored Defense). `shield`: whether a Shield still adds."""
    abilities: list[Ability]
    shield: bool = True


class Grants(Model):
    """Simple, unconditional grants. Anything conditional stays text."""
    proficiencies: GrantedProficiencies | None = None
    languages: list[StrOrChoose] = []           # language ids (kind language), or {choose, from: [ids]}
    senses: dict[str, int] = {}                 # {darkvision: 60}
    speed: dict[str, int] = {}                  # {walk: 30, fly: 30}
    resistances: list[StrOrChoose] = []
    asi: dict[Ability, int] | list[AsiGrant] | None = None
    cantrips: list[StrOrChoose] = []            # spell ids
    unarmoured_ac: UnarmouredAc | None = None    # 3c: a base AC without armour (None: not dumped, hashes as before)
    hp_per_level: int | None = None              # 3c: extra HP per character level (Dwarven Toughness, Draconic Resilience)
    always_prepared: list[Id] | None = None     # 3c: spell ids the feature keeps always prepared (Favored Enemy);
    #                                             None, not [], so entries without it dump (and hash) as before

    @model_validator(mode="after")
    def _defaults(self):
        p = self.proficiencies
        others = list(self.resistances) + list(self.cantrips) + (
            list(p.armour) + list(p.weapons) + list(p.tools) + list(p.skills) if p else [])
        if any(isinstance(x, Choose) and x.default is not None for x in others):
            raise ValueError("default: only in grants.languages")
        return self


# ---------------------------------------------------------------- the common fields
class Entry(Model):
    id: Id
    kind: str
    name: str = Field(min_length=1)
    source: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    pages: list[Annotated[int, Field(ge=1)]] | None = None
    edition: Edition | None = None
    verified: Literal["memory", "book", "document"] | None = None   # document (3c): an unpaged source checked
                                                                    # against the written document its `ref` names
    ref: str | None = Field(default=None, min_length=1)   # unpaged sources: where it's written down
    text: list[TextItem] = []
    replaces: str | None = Field(default=None, pattern=r"^[a-z0-9]+([-.][a-z0-9]+)*:[a-z0-9]+(-[a-z0-9]+)*$")

    @model_validator(mode="after")
    def _one_page_field(self):
        # whether a page is required depends on the source (sources.yaml `paged`): the loader checks
        if self.page is not None and self.pages is not None:
            raise ValueError("give exactly one of page / pages (the PDF page index, 1-based)")
        if self.pages is not None:
            if len(self.pages) < 2 or self.pages != sorted(set(self.pages)):
                raise ValueError("pages: two or more page numbers, ascending, no repeats (one page: use page)")
        return self

    @property
    def page_list(self) -> list[int]:
        if self.page is not None:
            return [self.page]
        return list(self.pages or [])

    @property
    def key(self) -> tuple[str, str]:
        return self.kind, self.id


# ---------------------------------------------------------------- spells
class CastingTime(Model):
    unit: Literal["action", "bonus_action", "reaction", "minute", "hour"]
    amount: int | None = Field(default=None, ge=1)    # minutes / hours
    trigger: str | None = None                       # reaction / bonus action: "which you take when ..."
    alternative: CastingTime | None = None           # a second casting time ("Action or 8 hours")
    label: str | None = None                         # what this casting time is for: "Action (Overgrowth)"

    @model_validator(mode="after")
    def _shape(self):
        if self.unit in ("minute", "hour") and self.amount is None:
            raise ValueError(f"casting_time: {self.unit} needs an amount")
        if self.unit not in ("minute", "hour") and self.amount is not None:
            raise ValueError(f"casting_time: {self.unit} takes no amount")
        if self.trigger is not None and self.unit not in ("reaction", "bonus_action"):
            raise ValueError("casting_time: only a reaction or a bonus action has a trigger")
        if self.alternative is not None and self.alternative.alternative is not None:
            raise ValueError("casting_time: one alternative at most")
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
    up_to: bool = False            # "Up to 8 hours" without concentration (concentration is always "up to")
    or_triggered: bool = False     # "Until dispelled or triggered"

    @model_validator(mode="after")
    def _shape(self):
        if (self.kind == "timed") != (self.amount is not None and self.unit is not None):
            raise ValueError("duration: timed needs amount and unit (and only timed has them)")
        if self.up_to and (self.kind != "timed" or self.concentration):
            raise ValueError("duration: up_to is for a timed duration without concentration "
                             "(a concentration duration is always 'up to')")
        if self.or_triggered and self.kind != "until_dispelled":
            raise ValueError("duration: or_triggered goes with kind until_dispelled")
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
    always_prepared: dict[int, list[Id]] = {}    # level: spell ids (e.g. a Circle of the Land land type)


class FeatsOfCategory(Model):
    """Feats to pick from: those of a category, or (no category) any feat. Either way the
    character must meet the feat's prerequisite ("another feat of your choice for which you
    qualify")."""
    category: Literal["origin", "general", "fighting_style", "epic_boon"] | None = None


class SpellFilter(Model):
    """`from_spells: {list, level}`: spells of one level from a class's spell list. `list:
    feat_choice` is the list the feat was taken for (Magic Initiate (Cleric): the background's
    feat_choice, or the feat's own `spell-list` pick)."""
    level: int = Field(ge=0, le=9)
    list: Union[Literal["feat_choice"], Id]


class WeaponFilter(Model):
    """`from_weapons`: kinds of weapons (weapon ids). Empty lists mean any; `proficient`: only
    weapons the character is proficient with ("weapons of your choice with which you have
    proficiency")."""
    category: list[Literal["simple", "martial"]] = []
    weapon_kind: list[Literal["melee", "ranged"]] = []
    proficient: bool = False


class FeatureChoice(Model):
    """A choice inside a feature or a feat: pick `choose` (or the class table's `choose_from_table`
    column) of the union of these sources:
      - the inline `options` (Divine Order: Protector / Thaumaturge);
      - a class `options` list (`from_options: metamagic`);
      - feats (`from_feats: {category: fighting_style}`, or `{}` for any feat);
      - skills (`from_skills: all | proficient`: Expertise picks skill proficiencies);
      - tools (`from_tools: all`), languages (`from_languages: all | standard | rare`), weapons
        (`from_weapons`), spells (`from_spells`).
    `per_use: true`: the choice is made each time the feature is used (Aasimar's Celestial
    Revelation form), so a character never records it and it's never an open choice."""
    id: Id
    choose: int | None = Field(default=None, ge=1)
    choose_from_table: str | None = Field(default=None, pattern=SNAKE)
    options: list[Option] = []
    from_options: Id | None = None
    from_feats: FeatsOfCategory | None = None
    from_skills: Literal["all", "proficient"] | None = None
    from_tools: Literal["all"] | None = None
    from_languages: Literal["all", "standard", "rare"] | None = None
    from_weapons: WeaponFilter | None = None
    from_spells: SpellFilter | None = None
    per_use: bool = False

    @model_validator(mode="after")
    def _shape(self):
        if (self.choose is None) == (self.choose_from_table is None):
            raise ValueError("choice: give exactly one of choose / choose_from_table")
        if not (self.options or self.from_options or self.from_feats is not None or self.from_skills
                or self.from_tools or self.from_languages or self.from_weapons is not None or self.from_spells):
            raise ValueError("choice: give options or a from_* source")
        return self


class ClassOption(Model):
    """One entry of a class's option list (an Eldritch Invocation, a Metamagic option)."""
    id: Id
    list: Id                                     # which list: metamagic, eldritch-invocations, ...
    name: str
    prerequisite: str | None = None              # the "Prerequisite:" line, verbatim
    cost: str | None = None                      # the "Cost:" line, verbatim ("1 Sorcery Point")
    repeatable: bool = False
    text: list[TextItem] = []
    grants: Grants | None = None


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
    notes: dict[str, str] = {}                    # printed after a feature's name: {action-surge: one use}
    slots: dict[int, int] | None = None

    @model_validator(mode="after")
    def _extras(self):
        import re
        for k, v in (self.model_extra or {}).items():
            if not re.fullmatch(SNAKE, k):
                raise ValueError(f"class table column {k!r} must be snake_case")
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, str))):
                raise ValueError(f"class table column {k}: a whole number, text or null")
        bad = [k for k in self.notes if k not in self.features]
        if bad:
            raise ValueError(f"notes {bad}: not features of this level")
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
    items: list[ItemRef] = []
    gp: int = 0


class Spellcasting(Model):
    ability: Ability
    list: Id                                     # the class whose spell list it uses
    focus: str | None = None                     # e.g. "Holy Symbol"
    # when the prepared list can change: any spells on a Long Rest (Cleric, Druid, Wizard), one
    # spell on a Long Rest (Paladin, Ranger), one spell on gaining a level (Bard, Sorcerer, Warlock)
    prepares: Literal["long_rest", "long_rest_one", "level_up"]
    pact_magic: bool = False                     # Warlock: the table's slots are Pact Magic slots (Short Rest)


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
    options: list[ClassOption] = []              # option lists picked by a feature's choices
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
        lists = {o.list for o in self.options}
        seen = set()
        for o in self.options:
            if (o.list, o.id) in seen:
                raise ValueError(f"options: duplicate id {o.id!r} in list {o.list}")
            seen.add((o.list, o.id))
        for f in self.features:
            for ch in f.choices:
                if ch.from_options and ch.from_options not in lists:
                    raise ValueError(f"feature {f.id}: choice {ch.id}: no options list {ch.from_options!r}")
                if ch.choose_from_table and ch.choose_from_table not in cols:
                    raise ValueError(f"feature {f.id}: choice {ch.id}: no table column {ch.choose_from_table!r}")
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
    height: dict[str, str] = {}                  # {Medium: "about 4–7 feet tall"}, verbatim
    size_note: str | None = None                 # "chosen when you select this species"
    speed: int = Field(ge=0)
    traits: list[Feature] = []
    grants: Grants | None = None


class Background(Entry):
    """A 2024 background has three Ability Scores and an origin feat (the loader checks: a 2014
    background has neither, and may have a feature, e.g. Outlander's Wanderer)."""
    kind: Literal["background"]
    abilities: list[Ability] = Field(default=[], max_length=3)
    feat: Id | None = None
    feat_choice: Id | None = None               # e.g. Magic Initiate (Cleric): one of the feat's choice_values
    equipment: list[EquipmentOption] = []
    grants: Grants | None = None
    features: list[Feature] = []                # 2014: the background's feature (Wanderer, Heart of Darkness)

    @model_validator(mode="after")
    def _shape(self):
        if self.abilities and len(self.abilities) != 3:
            raise ValueError("abilities: the three Ability Scores (or none, for a 2014 background)")
        if self.feat_choice and not self.feat:
            raise ValueError("feat_choice needs feat")
        return self


class Feat(Entry):
    kind: Literal["feat"]
    category: Literal["origin", "general", "fighting_style", "epic_boon"]
    prerequisite: str | None = None
    repeatable: bool = False
    choice_values: list[Id] = []                # what a background's feat_choice may be (Magic Initiate: cleric, ...)
    grants: Grants | None = None
    choices: list[FeatureChoice] = []           # plain choices only (Skilled's 3 proficiencies, Magic Initiate's spells)


class Language(Entry):
    """A row of the Standard Languages or Rare Languages table (Character Creation). `roll`: the
    standard table's 1d12 cell ("3–4"; null for Common's "—")."""
    kind: Literal["language"]
    rarity: Literal["standard", "rare"]
    roll: str | None = None

    @model_validator(mode="after")
    def _roll(self):
        if self.roll is not None and self.rarity != "standard":
            raise ValueError("roll: only standard languages have a 1d12 roll")
        return self


class Boon(Entry):
    """A benefit the DM or the campaign grants (homebrew, e.g. a campaign mark)."""
    kind: Literal["boon"]
    uses: Uses | None = None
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
    category: str | None = None      # a variant table's group: Ammunition, Arcane Focus, Druidic Focus, Holy Symbol
    cost_gp: Number | None = None    # null: "Varies" (a group row: Ammunition, Arcane Focus, ...)
    weight_lb: Number | None = None  # null: "—" or "Varies"
    weight_note: str | None = None   # "full" (Waterskin: "5 lb. (full)")
    amount: int | None = Field(default=None, ge=1)   # ammunition: how many for the cost (Arrows: 20)
    storage: str | None = None       # ammunition: what holds it (Quiver, Case, Pouch)


class CraftGroup(Model):
    """A Craft entry that names a group of items, verbatim: "Any Melee weapon (except Club, ...)"."""
    group: str


class Tool(Entry):
    kind: Literal["tool"]
    group: Literal["artisans_tools", "other"]
    variant_of: Id | None = None     # a variant (Dice, Lute) of a tool with variants (Gaming Set, Musical Instrument)
    cost_gp: Number | None = None    # null: "Varies"
    weight_lb: Number | None = None  # null: "—" or "Varies"
    ability: Ability
    utilize: list[str] = []          # the Utilize uses, verbatim (with their DCs)
    craft: list[Union[Id, CraftGroup]] = []   # item ids it can craft, or a group of items, in print order


class Pack(Entry):
    kind: Literal["pack"]
    cost_gp: Number
    weight_lb: Number
    contents: list[ItemRef] = []     # "10 Candles" -> {id: candle, count: 10}; "7 flasks of Oil" -> {id: oil, count: 7, note: flasks}


class Condition(Entry):
    kind: Literal["condition"]


class Rule(Entry):
    """A rule of play the documents explain (Phase 3b): a Rules Glossary entry ("Concentration",
    "Attack [Action]": `tag` is the bracketed word) or a headed section of a chapter ("One Spell with
    a Spell Slot per Turn"), verbatim. The grounding pack carries them, so generated text that
    explains a rule can cite it."""
    kind: Literal["rule"]
    tag: str | None = None


class Monster(Entry):
    """Reserved: monsters aren't converted in Phase 2 (common fields only)."""
    kind: Literal["monster"]


MODELS: dict[str, type[Entry]] = {
    "class": Class, "subclass": Subclass, "species": Species, "background": Background, "feat": Feat,
    "spell": Spell, "weapon": Weapon, "armour": Armour, "gear": Gear, "tool": Tool, "pack": Pack,
    "condition": Condition, "boon": Boon, "monster": Monster, "language": Language, "rule": Rule,
}
assert tuple(MODELS) == KINDS

AnyEntry = Annotated[Union[tuple(MODELS.values())], Field(discriminator="kind")]


# ---------------------------------------------------------------- registry and datasets
class Source(Model):
    key: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9.]+)*$")
    title: str
    edition: Edition | None
    licence: str
    shippable: bool
    paged: bool = True               # false: no page numbers (homebrew notes); entries give `ref` instead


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


class KnownInconsistency(Model):
    """A place where the source disagrees with itself, which the data keeps as printed: the
    cross-reference check reports it as known, not as an error (e.g. a spell whose level line
    names a class whose spell list table omits it)."""
    entry: str = Field(pattern=r"^[a-z]+:[a-z0-9]+(-[a-z0-9]+)*$")   # kind:id of the entry that refers
    ref: str                                                       # the id it refers to
    pages: list[int] = Field(min_length=1)
    reason: str


class PrivateDataset(Model):
    """<private layer>/<source>/_dataset.yaml: what a private source's `page` numbers count.
      page_basis: pdf_index  the PDF page index (1-based) of the copy named here; printed page =
                             index - page_offset. tools/check_private writes it (phb-2024: offset 3)
      page_basis: printed    the book's printed page numbers (no PDF copy here): its entries are
                             `verified: memory`, or `verified: book` once a person has checked them
                             against the printed book (`checked_by` and `checked_on` say who and when; 3c)"""
    source: str
    page_basis: Literal["pdf_index", "printed"]
    page_offset: int | None = None
    pdf: str | None = None
    pdf_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    pdf_pages: int | None = Field(default=None, ge=1)
    checked_by: str | None = Field(default=None, min_length=1)
    checked_on: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str | None = None

    @model_validator(mode="after")
    def _basis(self):
        if self.page_basis == "pdf_index" and self.page_offset is None:
            raise ValueError("page_basis: pdf_index needs page_offset (printed page = PDF index - page_offset)")
        if self.page_basis == "printed" and (self.page_offset is not None or self.pdf or self.pdf_pages):
            raise ValueError("page_basis: printed has no PDF: no page_offset, pdf or pdf_pages")
        if (self.checked_by is None) != (self.checked_on is None):
            raise ValueError("give checked_by and checked_on together (who checked the printed book, and when)")
        if self.checked_by is not None and self.page_basis != "printed":
            raise ValueError("checked_by / checked_on are for page_basis: printed (a PDF copy is checked by tools/check_private)")
        return self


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
    known_inconsistencies: list[KnownInconsistency] = []

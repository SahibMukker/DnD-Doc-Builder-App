"""The character.yaml format: one pydantic model (docs/DATA_FORMAT.md, "character.yaml").

character.yaml records the character's **choices and inputs**; everything else is derived (the
numbers by common.Character, the features and grants by characters/resolve.py). The display
fields the documents print (names, class_line, proficiency lines) stay, and the checks keep them in
agreement with the rules entries the `build` names.

The descriptions below are the tool schema Claude fills in when it imports a character (Phase
3c), so they say what goes in each field, not how the engine uses it.

Choice keys (`choices`): see CHOICE_KEY_RE and DATA_FORMAT.md.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
Ability = Literal["str", "dex", "con", "int", "wis", "cha"]

# <source>:<kind>:<id>[/<feature>[/<option>]] (rules/check.py RULES_ID_RE, without the option part
# here: a build names entries)
RULES_ID = r"^[a-z0-9]+(?:[-.][a-z0-9]+)*:[a-z]+:[a-z0-9]+(?:-[a-z0-9]+)*$"
RulesId = Annotated[str, Field(pattern=RULES_ID)]

# A choice key: <owner>/<choice id>[@<level>]
#   owner   a rules_id, optionally with a feature: srd-5.2.1:class:cleric/divine-order; or `core`
#           (the character-creation rules of the character's `rules:` edition: core/languages)
#   choice  the choice's id in the rules data, or a reserved id: skills, starting-equipment,
#           equipment, grant-<field>[-<n>], spellcasting/cantrips, spellcasting/prepared,
#           starting-equipment/<option>-<n> and equipment/<option>-<n> (the n-th item choice inside
#           the picked option, "a Musical Instrument of your choice": srd-5.2.1:class:bard/starting-equipment/a-1)
#   @level  the character level the pick was made at, when the same choice is made more than once
CHOICE_KEY_RE = re.compile(
    r"^(?P<owner>core|(?P<rid>[a-z0-9]+(?:[-.][a-z0-9]+)*:[a-z]+:[a-z0-9]+(?:-[a-z0-9]+)*)"
    r"(?:/(?P<feature>[a-z0-9]+(?:-[a-z0-9]+)*))?)"
    r"/(?P<choice>[a-z0-9]+(?:-[a-z0-9]+)*(?:/[a-z0-9]+(?:-[a-z0-9]+)*)?)"
    r"(?:@(?P<level>[1-9][0-9]?))?$")
# An increase's `from`: the owner of the ability increase, @level when it was a repeatable pick
INCREASE_FROM_RE = re.compile(r"^[a-z0-9]+(?:[-.][a-z0-9]+)*:[a-z]+:[a-z0-9]+(?:-[a-z0-9]+)*(?:@[1-9][0-9]?)?$")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=True)


Text = Annotated[str, Field(description="Text; may hold {{ }} templates")]


class ClassEntry(Model):
    class_: str = Field(alias="class", description="The class name as printed (Cleric). Must agree with build.class")
    subclass: str | None = Field(default=None, description="The subclass name as printed (Life Domain). Must agree with build.subclass")
    level: int = Field(ge=1, le=20, description="The character's level in this class (v1: the character's level)")
    hit_die: Literal[6, 8, 10, 12] = Field(description="The class's hit die (8 for d8). Must agree with the class entry")
    order: str | None = Field(default=None, description="The name of the class's level-1 order pick, if any "
                                                       "(Divine Order: Protector); must agree with that choice")


class Increase(Model):
    """One ability score increase, from the entry that grants it."""
    from_: str = Field(alias="from", description="Who grants it: the rules_id of the background, feat, species "
                                                  "or boon (phb-2024:background:hermit); a feat picked at a "
                                                  "level adds @<level> (phb-2024:feat:war-caster@4)")
    str_: int | None = Field(default=None, alias="str", ge=1)
    dex: int | None = Field(default=None, ge=1)
    con: int | None = Field(default=None, ge=1)
    int_: int | None = Field(default=None, alias="int", ge=1)
    wis: int | None = Field(default=None, ge=1)
    cha: int | None = Field(default=None, ge=1)

    @field_validator("from_")
    @classmethod
    def _from(cls, v):
        if not INCREASE_FROM_RE.match(v):
            raise ValueError(f"from {v!r}: a rules_id (<source>:<kind>:<id>), optionally @<level>")
        return v

    def amounts(self) -> dict[str, int]:
        return {a: getattr(self, a + ("_" if a in ("str", "int") else "")) for a in ABILITIES
                if getattr(self, a + ("_" if a in ("str", "int") else "")) is not None}

    @model_validator(mode="after")
    def _some(self):
        if not self.amounts():
            raise ValueError("an increase names at least one ability (wis: 2)")
        return self


class Abilities(Model):
    """The six final scores (what the sheets print), and how they were made."""
    str_: int = Field(alias="str", ge=1, le=30, description="Final Strength score")
    dex: int = Field(ge=1, le=30, description="Final Dexterity score")
    con: int = Field(ge=1, le=30, description="Final Constitution score")
    int_: int = Field(alias="int", ge=1, le=30, description="Final Intelligence score")
    wis: int = Field(ge=1, le=30, description="Final Wisdom score")
    cha: int = Field(ge=1, le=30, description="Final Charisma score")
    method: Literal["standard_array", "point_buy", "rolled", "manual"] | None = Field(
        default=None, description="How the base scores were made")
    base: dict[Ability, int] | None = Field(default=None, description="The six scores before any increase")
    increases: list[Increase] = Field(default=[], description="Every increase, from its source, in the order taken")

    def final(self) -> dict[str, int]:
        return {"str": self.str_, "dex": self.dex, "con": self.con, "int": self.int_, "wis": self.wis, "cha": self.cha}

    @model_validator(mode="after")
    def _base(self):
        if self.base is not None and set(self.base) != set(ABILITIES):
            raise ValueError("base: all six scores (str dex con int wis cha)")
        if self.increases and self.base is None:
            raise ValueError("increases need base")
        return self


class Build(Model):
    """What the character is built from, as rules_ids (<source>:<kind>:<id>). One class only in v1
    (multiclassing isn't supported)."""
    class_: RulesId = Field(alias="class", description="The class: srd-5.2.1:class:cleric")
    subclass: RulesId | None = Field(default=None, description="The subclass, once chosen: srd-5.2.1:subclass:life-domain")
    species: RulesId = Field(description="The species: phb-2024:species:aasimar")
    background: RulesId = Field(description="The background: phb-2024:background:hermit")
    boons: list[RulesId] = Field(default=[], description="Boons the DM or campaign granted: homebrew-sallow:boon:defender-mark")


class Answer(Model):
    pick: list[str] = Field(min_length=1, description="What was picked: option ids (protector, insight, B), or "
                                                      "rules_ids for entries (feats, languages, tools, weapons)")
    level: int = Field(ge=1, le=20, description="The character level the pick was made at")
    open: int | None = Field(default=None, ge=1, description="Picks still to make: a partial answer (3c), whose "
                                                              "rest stays an open choice (D21: draft builds only)")


class Ruling(Model):
    """A decision the rules data can't make (mixed-edition ability scores, a house rule): the DM's,
    the campaign's, or the player's own (by: player), which is recorded, not ruled."""
    about: str = Field(min_length=1, description="What it's about: a rules_id or a choice key")
    by: str = Field(min_length=1, description='Who decided: "dm", the campaign name (a house rule), or "player" '
                                               "(the player's own call, recorded so the resolver accepts it; it is "
                                               "not a DM ruling, and the resolver says so)")
    text: str = Field(min_length=1, description="The ruling, in the player's words")
    status: Literal["settled", "pending"] = Field(
        default="settled", description="pending: asked, not answered yet (D21: draft builds only until it is settled)")
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$",
                             description="When it was ruled (or asked, while pending): YYYY-MM-DD")
    blocks: Literal["playbook", "build"] = Field(
        default="playbook",
        description="While pending, what it holds back (D21, 3c): playbook (the default) holds the playbook, the "
                    "sections and the non-draft builds; build only the non-draft builds (a ruling that explains how "
                    "a stored value came about, or that changes a number the playbook doesn't plan on)")


class CompanionAttack(Model):
    name: str
    to_hit: Text | None = None
    damage: Text | None = None
    notes: Text | None = None


class CompanionTrait(Model):
    name: str
    text: Text


class Companion(Model):
    """A creature that travels with the character (a drake, a familiar): its stat block."""
    name: str = Field(description="The companion's name")
    source: str = Field(description="What grants it: a rules_id (ftod:subclass:drakewarden/drake-companion) or text")
    kind: str | None = Field(default=None, description="Size and type line (Small Dragon)")
    ac: Text | int = Field(description="Armour Class (a number, or a template)")
    hp: Text | int = Field(description="Hit points (a number, or a template such as {{5 * ranger_level}})")
    speeds: dict[str, int] = Field(description="Speeds in feet: {walk: 40, fly: 40}")
    abilities: dict[Ability, int] = Field(description="The six scores")
    attacks: list[CompanionAttack] = []
    traits: list[CompanionTrait] = []

    @model_validator(mode="after")
    def _six(self):
        if set(self.abilities) != set(ABILITIES):
            raise ValueError("abilities: all six scores")
        return self


class ExtraSkill(Model):
    name: str
    ability: Ability
    proficient: bool = False
    note: Text | None = None


class AcParts(Model):
    armor: int
    dex_cap: int | None = None
    shield: int = 0
    other: int = 0


class AcEquipped(Model):
    armour: str | None = None
    shield: str | None = None


class Ac(Model):
    value: int = Field(description="The AC the sheet shows")
    parts: AcParts | None = None
    equipped: AcEquipped | None = None
    modes: dict[str, int] = Field(default={}, description="Other ACs by snake_case name: {two_handed: 16}")
    sub: Text | None = None
    note: Text | None = None


class FeatLine(Model):
    """A feat as the sheets list it (display; the pick itself is in choices / the background)."""
    name: str
    type: str | None = None
    source: str | None = None
    level: int | None = None
    asi: str | None = None


class Cantrip(Model):
    name: str = Field(description="The cantrip's name as printed")
    source: Text | None = Field(default=None, description="Where it comes from, when not the class (Aasimar)")
    ability: Ability | None = None
    sheet_label: str | None = None
    new: bool = False


class SpellLine(Model):
    name: str = Field(description="The spell's name as printed")
    level: int = Field(ge=1, le=9)
    domain: bool = Field(default=False, description="Always prepared by the subclass")
    ritual: bool = False
    always: bool = Field(default=False, description="Always prepared by something other than the subclass")
    source: Text | None = Field(default=None, description="Where it comes from, when not the class (Magic Initiate)")
    sheet_label: str | None = None
    new: bool = False


class Spellcasting(Model):
    class_: str | None = Field(default=None, alias="class", description="The spellcasting class's name (Cleric)")
    subclass_label: str | None = None
    ability: Ability
    focus: str | None = None
    prepared_count: int | None = Field(default=None, ge=0)
    slots: dict[int, int] = {}
    cantrips: list[Cantrip] = Field(default=[], description="Every cantrip known, in sheet order")
    spells: list[SpellLine] = Field(default=[], description="Every prepared spell (always-prepared ones too), in sheet order")


class Proficiencies(Model):
    armour: Text | None = None
    weapons: Text | None = None
    tools: Text | None = None
    languages: Text | None = None
    languages_note: Text | None = None
    senses: Text | None = None


class Money(Model):
    cp: int = 0
    sp: int = 0
    ep: int = 0
    gp: int = 0
    pp: int = 0


class Details(Model):
    age: str | None = None
    height: str | None = None
    weight: str | None = None
    eyes: str | None = None
    hair: str | None = None
    skin: str | None = None


class Weapon(Model):
    """A weapon line as an older character records it (literal numbers)."""
    name: str
    attack: str | None = None
    damage: str | None = None
    versatile: str | None = None
    sheet_damage: str | None = None


class EquipmentItem(Model):
    id: str = Field(description="The item: a rules_id (srd-5.2.1:weapon:longsword) or a plain id (longsword)")
    count: int | None = Field(default=None, ge=1)
    note: str | None = None
    name: str | None = Field(default=None, description="How the sheets name it, when not the rules name")
    equipped: bool = False


class Story(Model):
    """The player's own text for the base layouts' story pages (personality, backstory)."""
    traits: Text | None = None
    ideals: Text | None = None
    bonds: Text | None = None
    flaws: Text | None = None
    appearance: Text | None = None
    allies: Text | None = None
    backstory: list[list[str]] = Field(default=[], description="[[stage, text], ...]: the backstory table")
    treasure: Text | None = None
    status: Literal["proposed", "approved"] = Field(
        default="approved", description="proposed: imported from documents the player didn't write (D19); the "
                                        "player confirms it before generation uses it")


# A must_use item: a rules_id (with a feature and an option when it names one), and, for an entry whose
# parts aren't entries of their own (a campaign boon's), the part's name in brackets:
#   srd-5.2.1:spell:healing-word · srd-5.2.1:class:sorcerer/metamagic/quickened-spell
#   fixture:boon:river-blessing (Calm Water)
MUST_USE_RE = re.compile(
    r"^(?P<rid>[a-z0-9]+(?:[-.][a-z0-9]+)*:[a-z]+:[a-z0-9]+(?:-[a-z0-9]+)*(?:/[a-z0-9]+(?:-[a-z0-9]+)*){0,2})"
    r"(?: \((?P<part>[^()]+)\))?$")


class PlayIntent(Model):
    """How the player wants the character played (3c, D19): the playbook's constraint. Its reasons
    quote it; a decision that contradicts it is regenerated once (generation/intent.py)."""
    text: str = Field(min_length=1, description="The player's intent in their own words: the role, the style, "
                                                "what to do first and what not to do")
    must_use: list[str] = Field(default=[], description="Features, options, spells and feats the player wants "
                                                        "planned: rules_ids; a boon's part as 'rules_id (Part name)'")
    avoid: list[str] = Field(default=[], description="What the player doesn't want the character to do, one item each")
    status: Literal["proposed", "approved"] = Field(
        default="proposed", description="proposed: imported or written for the player, not confirmed yet (D19); "
                                        "no playbook is generated from it until it's approved")

    @field_validator("must_use")
    @classmethod
    def _ids(cls, v):
        bad = [x for x in v if not MUST_USE_RE.match(x)]
        if bad:
            raise ValueError(f"must_use {bad[0]!r} isn't a rules_id (optionally followed by ' (Part name)')")
        return v


def must_use_parts(item: str) -> tuple[str, str | None]:
    """(rules_id, part name or None) of a must_use item."""
    m = MUST_USE_RE.match(item)
    return m["rid"], m["part"]


class SecretItem(Model):
    """A field the party doesn't know (3c, F14): left out of every grounding pack unless the owner opts
    in with `api: true`. `path` is the character.yaml path: a top-level field (faction), a field inside
    one (story.allies), or a list item (equipment[4])."""
    path: str = Field(min_length=1, description="The field's path in character.yaml: faction, story.allies, equipment[4]")
    note: str | None = Field(default=None, description="Why it's secret (the document's own words)")
    text: str | None = Field(default=None, description="A secret line with no field of its own (split out of one, as "
                                                       "the owner corrected it): kept here, never sent")
    api: bool = Field(default=False, description="The owner's opt-in: true sends it to the API like the rest")


class PlayerNote(Model):
    """A player's note about a rules item or a choice (3c): never resolved as rules. It goes in packs
    under the usual consent and secret rules, and the playbook's next_choices follows a note about a
    choice unless its reason says why not."""
    about: str = Field(min_length=1, description="What it's about: a rules_id or a choice key "
                                                 "(srd-5.2.1:subclass:draconic-sorcery/elemental-affinity/damage-type)")
    text: str = Field(min_length=1, description="The note, in the player's words")
    by: str = Field(min_length=1, description='Whose note it is: "player", or who recorded it')
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD")


class CharacterFile(Model):
    """character.yaml."""
    name: str = Field(description="The character's full name")
    short_name: str | None = Field(default=None, description="What the guide calls them (default: the first word of name)")
    player: str | None = None
    campaign: str | None = Field(default=None, description="The campaign folder name (sallow)")
    rules: Literal["2014", "2024"] = Field(default="2024", description="Which edition's rules the character uses")
    classes: list[ClassEntry] = Field(min_length=1, description="One entry (multiclassing isn't supported in v1)")
    species: str | None = Field(default=None, description="The species name as printed; must agree with build.species")
    background: str | None = Field(default=None, description="The background name as printed; must agree with build.background")
    alignment: str | None = None
    xp: str | None = None
    faction: str | None = None
    class_line: Text | None = None
    build: Build | None = Field(default=None, description="The rules entries the character is built from")
    abilities: Abilities
    ability_history: str | None = Field(default=None, description="Free text: how the scores came about")
    choices: dict[str, Answer] = Field(default={}, description="Every choice the build asks for: choice key -> answer")
    rulings: list[Ruling] = []
    save_proficiencies: list[Ability] = []
    skill_proficiencies: dict[str, Text] = Field(default={}, description="{Skill name: where it comes from}, in print order")
    expertise: list[str] = []
    extra_skills: list[ExtraSkill] = []
    skill_notes: dict[str, Text] = {}
    speed: int = 30
    ac: Ac
    hp_max: int | None = Field(default=None, description="Only if HP was rolled (otherwise fixed average)")
    hp_bonus_per_level: int | None = None
    initiative_bonus: int | None = None
    footer_class: str | None = None
    feats: list[FeatLine] = []
    spellcasting: Spellcasting | None = None
    proficiencies: Proficiencies | None = None
    money: Money | None = None
    details: Details | None = None
    weapons: list[Weapon] = []
    equipment: list[EquipmentItem] = Field(default=[], description="What the character carries, by item id")
    companions: list[Companion] = []
    story: Story | None = None
    play_intent: PlayIntent | None = Field(default=None, description="How the player wants the character played")
    secret: list[SecretItem] = Field(default=[], description="Fields left out of every pack (the party doesn't know them)")
    notes: list[PlayerNote] = Field(default=[], description="The player's notes about rules items and choices "
                                                            "(plans, not rules)")
    vars: dict[str, Union[int, float, str]] = {}

    @field_validator("classes")
    @classmethod
    def _one_class(cls, v):
        if len(v) > 1:
            raise ValueError("multiclassing isn't supported in v1: give one class")
        return v

    @field_validator("choices")
    @classmethod
    def _keys(cls, v):
        bad = [k for k in v if not CHOICE_KEY_RE.match(k)]
        if bad:
            raise ValueError(f"choice key {bad[0]!r} isn't <rules_id>[/<feature>]/<choice>[@<level>] (or core/<choice>)")
        return v

    @property
    def level(self) -> int:
        return self.classes[0].level


def parse_choice_key(key: str) -> dict:
    """{owner, rid, feature, choice, level} of a choice key (level: int or None)."""
    m = CHOICE_KEY_RE.match(key)
    if not m:
        raise ValueError(f"choice key {key!r} isn't <rules_id>[/<feature>]/<choice>[@<level>]")
    d = m.groupdict()
    d["level"] = int(d["level"]) if d["level"] else None
    return d

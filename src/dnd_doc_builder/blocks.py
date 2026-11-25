"""Schema of v2 / guide content: one pydantic model per block, plus the two _doc.yaml files.

A section file is a YAML list of blocks. A block is a mapping with exactly one type key
(`- table: {...}`, `- para: "..."`). Short forms:
  - a block whose one required field is given directly: `- para: "text"`, `- space: 4`,
    `- bullets: [a, b]`, `- cond_page_break: 3.2in`
  - a block with no fields, as a bare name: `- page_break`, `- spell_strip`, `- coins`

Field kinds:
  Text      Markdown-lite paragraph text (templates allowed)
  Plain     plain text drawn as is (section bars, diagrams, footer): templates only
  Length    points (a number), or "<n>cw" (fraction of the content width) or "<n>in" (inches)
  widths    table column widths: fractions of the content width
Colours are names only: SECTION_COLOURS keys (guide), gold / green (v2 callouts).

Values are strict: text must be a YAML string (quote '+4', 'No', '18'), numbers must be numbers.
"""
from __future__ import annotations

import re
from typing import Annotated, Any, ClassVar, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, ValidationError, model_validator

from .content_yaml import ContentError

Text = StrictStr
Plain = StrictStr
Number = Union[StrictInt, StrictFloat]
LENGTH_RE = re.compile(r"^(\d+(?:\.\d+)?)(cw|in)$")
Length = Union[StrictInt, StrictFloat, Annotated[StrictStr, Field(pattern=LENGTH_RE.pattern)]]

V2_STYLES = Literal["body", "small", "tiny", "muted", "cell", "cellb", "cellc", "cellbc", "th", "thc",
                    "h2", "h3", "label", "bigc", "midc", "bullet", "tinyc"]
GUIDE_STYLES = Literal["body", "small", "tiny", "cell", "cellb", "th", "bul", "num"]
SECTION_COLOUR = Literal["intro", "glance", "class", "subclass", "species", "combat", "outside", "spells", "gear",
                         "stats", "paths", "lore", "check", "tips", "summary", "cleric", "life", "aasimar"]
ABILITY = Literal["str", "dex", "con", "int", "wis", "cha"]
# table column / cell style code: a v2 style name, optionally "/b" or "/i" (wrapped in bold / italic)
COL_CODE = Annotated[StrictStr, Field(pattern=r"^(body|small|tiny|muted|cell|cellb|cellc|cellbc|th|thc|label|bigc|midc|tinyc)(/[bi])?$")]


class Block(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    short: ClassVar[str | None] = None     # the field a short form fills

    @model_validator(mode="before")
    @classmethod
    def _short_form(cls, v: Any):
        if v is None:
            return {}
        if cls.short is not None and not isinstance(v, dict):
            return {cls.short: v}
        return v


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


# ---------------------------------------------------------------- shared blocks
class PageBreakB(Block):
    pass


class CondPageBreakB(Block):
    short = "height"
    height: Length


SLOT_NAME = Annotated[StrictStr, Field(pattern=r"^[a-z][a-z0-9_]*$")]
# A condition: exactly one {{ }} template whose value is true or false ("{{pb == 2}}").
Condition = Annotated[StrictStr, Field(pattern=r"^\{\{[^{}]+\}\}$")]


class IncludeB(Block):
    """A library guide section (<library>/guide/<name>.yaml) with its slots filled in. Slots not
    given keep the section's defaults. See include.py."""
    short = "name"
    name: Annotated[StrictStr, Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")]
    slots: dict[SLOT_NAME, Any] = {}


# ---------------------------------------------------------------- v2 blocks
class TextCell(Part):
    text: Text
    style: COL_CODE


class BoxesCell(Part):
    boxes: Union[StrictInt, StrictStr]          # a count, or a template giving one ("{{slots[1]}}")
    key: StrictStr
    size: Number = 10                           # as in v2_lib.tracker()
    gap: Number = 3


class FieldCell(Part):
    field: StrictStr
    width: Length
    height: Number = 14
    value: Plain = ""
    size: Number = 10


Cell = Union[Text, TextCell, BoxesCell, FieldCell]


class BarB(Block):
    short = "title"
    title: Plain
    sub: Plain | None = None


class V2ParaB(Block):
    short = "text"
    text: Text
    style: V2_STYLES = "body"


class V2BulletsB(Block):
    short = "items"
    items: list[Text]


class SpaceB(Block):
    short = "height"
    height: Length


class SubheadB(Block):
    short = "text"
    text: Text


class V2CalloutB(Block):
    short = "text"
    text: Text | None = None
    content: list[Any] | None = None            # blocks: para, space, subhead, bullets
    colour: Literal["gold", "green"] = "gold"

    @model_validator(mode="after")
    def _one(self):
        if (self.text is None) == (self.content is None):
            raise ValueError("give either text or content")
        return self


class V2TableB(Block):
    widths: list[Number]
    header: list[Cell] | None = None
    rows: list[list[Cell]]
    cols: list[COL_CODE] | None = None          # default: cell/b, then cell
    pad: Number = 3.5
    zebra: StrictBool = True
    align_top: StrictBool = True

    @model_validator(mode="after")
    def _shape(self):
        n = len(self.widths)
        for i, r in enumerate(([self.header] if self.header else []) + self.rows):
            if len(r) != n:
                raise ValueError(f"row {i} has {len(r)} cells, widths has {n}")
        if self.cols is not None and len(self.cols) != n:
            raise ValueError(f"cols has {len(self.cols)} entries, widths has {n}")
        return self


class TwoColsB(Block):
    left: list[Any]
    right: list[Any]


class FieldSpec(Part):
    name: StrictStr
    width: Length
    value: Plain = ""


class FieldRowB(Block):
    text: Text
    fields: list[FieldSpec]
    label_frac: Number = 0.42


class PageOneB(Block):
    ability_notes: dict[ABILITY, Text] | None = None


class SpellStripB(Block):
    pass


class SpellCardsB(Block):
    notes: dict[StrictStr, Text] = {}
    order: list[StrictStr] | None = None


class FeatureGroup(Part):
    heading: Text | None = None
    features: list[StrictStr]


class FeatureOverride(Part):
    name: Text | None = None
    src: Text | None = None
    uses: Text | None = None
    text: Union[Text, list[Text], None] = None
    tip: Text | None = None


class FeatureCardsB(Block):
    groups: list[FeatureGroup] = []
    tips: dict[StrictStr, Text | None] = {}
    overrides: dict[StrictStr, FeatureOverride] = {}
    auto: StrictBool = False        # base layouts: every feature the resolver lists, by rules_id

    @model_validator(mode="after")
    def _groups(self):
        if not self.groups and not self.auto:
            raise ValueError("give groups (or auto: true in a base layout)")
        return self


class CoinsB(Block):
    pass


class GlossaryB(Block):
    short = "entries"
    entries: list[Annotated[list[Text], Field(min_length=2, max_length=2)]] | None = None


class StagesB(Block):
    short = "stages"
    stages: list[Annotated[list[Text], Field(min_length=2, max_length=2)]]


V2_BLOCKS: dict[str, type[Block]] = {
    "bar": BarB, "table": V2TableB, "callout": V2CalloutB, "para": V2ParaB, "bullets": V2BulletsB,
    "two_cols": TwoColsB, "field_row": FieldRowB, "space": SpaceB, "page_break": PageBreakB,
    "cond_page_break": CondPageBreakB, "page_one": PageOneB, "spell_strip": SpellStripB,
    "spell_cards": SpellCardsB, "feature_cards": FeatureCardsB, "coins": CoinsB, "glossary": GlossaryB,
    "subhead": SubheadB, "stages": StagesB,
}
V2_CALLOUT_ITEMS = {"para", "space", "subhead", "bullets"}
V2_COLUMN_ITEMS = {"para", "space", "subhead", "bullets", "callout", "table"}


# ---------------------------------------------------------------- guide blocks
class CoverB(Part):
    title: Text
    subtitle: Text
    line: Text
    colour: SECTION_COLOUR = "intro"


class SectionB(Block):
    number: StrictInt | None = None
    title: Plain
    sub: Plain | None = None
    colour: SECTION_COLOUR

    @model_validator(mode="after")
    def _toc_safe(self):
        if re.search(r"[<>&]", self.title):
            raise ValueError("a section title can't contain < > or & (it also goes into the contents list)")
        return self


class H3B(Block):
    short = "text"
    text: Text


class GuideParaB(Block):
    short = "text"
    text: Text
    style: GUIDE_STYLES = "body"


class GuideBulletsB(Block):
    short = "items"
    items: list[Text]
    style: GUIDE_STYLES | None = None


class NumberedB(Block):
    short = "items"
    items: list[Text]


class ChecklistB(Block):
    short = "items"
    items: list[Text]


class TableRow(Part):
    """A guide table row with conditions: `when` false leaves the row out; `highlight` true
    highlights it (as highlight_rows does, counted after rows left out)."""
    cells: list[Text]
    when: Condition | None = None
    highlight: Condition | None = None


class GuideTableB(Block):
    widths: list[Number]
    header: list[Text] | None = None
    rows: list[Union[list[Text], TableRow]]
    bold_first: StrictBool = True
    highlight_rows: list[StrictInt] = []        # table row indexes, as tbl(): the header is row 0

    @model_validator(mode="after")
    def _shape(self):
        n = len(self.widths)
        for i, r in enumerate(([self.header] if self.header else []) + self.rows):
            cells = r.cells if isinstance(r, TableRow) else r
            if len(cells) != n:
                raise ValueError(f"row {i} has {len(cells)} cells, widths has {n}")
        return self


class SpellTableB(Block):
    widths: list[Number] = [0.22, 0.15, 0.43, 0.20]
    header: list[Text]
    rows: list[list[Text]]                      # the last column is a rating (Core, Good, Niche, Skip, Free)


class GuideCalloutB(Block):
    short = "text"
    text: Text | None = None
    content: list[Any] | None = None            # blocks: para, bullets
    title: Text | None = None
    strong: StrictBool = False

    @model_validator(mode="after")
    def _one(self):
        if (self.text is None) == (self.content is None):
            raise ValueError("give either text or content")
        return self


class GapB(Block):
    short = "height"
    height: Length = 6


Triple = Annotated[list[Text], Field(min_length=3, max_length=3)]


class StatTilesB(Block):
    colour: SECTION_COLOUR
    tiles: list[Triple]                          # [label, big, sub]


class PathCardsB(Block):
    paths: list[Triple]                          # [name, tagline, description]
    best: Text | None = None


class SummaryRow(Part):
    label: Text
    colour: SECTION_COLOUR
    text: Text


class SummaryTableB(Block):
    short = "rows"
    rows: list[SummaryRow]


class TurnFlowB(Block):
    colour: SECTION_COLOUR
    questions: list[Annotated[list[Plain | None], Field(min_length=2, max_length=2)]]   # [question, sub or null]
    actions: list[Annotated[list[Plain], Field(min_length=2, max_length=2)]]            # [action, sub]
    otherwise: Annotated[list[Plain], Field(min_length=2, max_length=2)]                # [title, line]

    @model_validator(mode="after")
    def _pairs(self):
        if len(self.questions) != len(self.actions) or not self.questions:
            raise ValueError("questions and actions must be non-empty and the same length")
        if any(q[0] is None for q in self.questions):
            raise ValueError("a question can't be null (only its sub-line can)")
        return self


class TimelineRow(Part):
    level: Plain
    title: Plain
    lines: list[Plain] = []
    choice: Union[StrictBool, Plain] = False     # true: 'your choice' pill; text: that pill
    hot: StrictBool = False                      # 'biggest jump'


class LevelTimelineB(Block):
    colour: SECTION_COLOUR
    rows: list[TimelineRow]


GUIDE_BLOCKS: dict[str, type[Block]] = {
    "section": SectionB, "h3": H3B, "para": GuideParaB, "bullets": GuideBulletsB, "numbered": NumberedB,
    "checklist": ChecklistB, "table": GuideTableB, "callout": GuideCalloutB, "gap": GapB,
    "spell_table": SpellTableB, "stat_tiles": StatTilesB, "path_cards": PathCardsB,
    "summary_table": SummaryTableB, "turn_flow": TurnFlowB, "level_timeline": LevelTimelineB,
    "page_break": PageBreakB, "cond_page_break": CondPageBreakB, "include": IncludeB,
}
GUIDE_CALLOUT_ITEMS = {"para", "bullets"}


# ---------------------------------------------------------------- _doc.yaml
class AddSection(Part):
    """extends: base -- a character's own section file, after a base section (or at the start /
    end)."""
    file: StrictStr
    after: StrictStr | None = None      # a base section name, "start"; none: at the end


class _Extends(Part):
    sections: list[StrictStr] = []
    extends: Literal["base"] | None = None
    add: list[AddSection] = []
    replace: dict[StrictStr, StrictStr] = {}    # base section name -> the character's file
    remove: list[StrictStr] = []

    @model_validator(mode="after")
    def _shape(self):
        if self.extends is None:
            if not self.sections:
                raise ValueError("sections: the section files in order (or extends: base)")
            if self.add or self.replace or self.remove:
                raise ValueError("add / replace / remove need extends: base")
        elif self.sections:
            raise ValueError("with extends: base, the sections come from the base layout: use add / replace / remove")
        return self


class V2Doc(_Extends):
    pass


class GuideDoc(_Extends):
    cover: CoverB | None = None
    title: Plain | None = None
    author: Plain | None = None
    footer: Plain | None = None

    @model_validator(mode="after")
    def _settings(self):
        if self.extends is None and None in (self.cover, self.title, self.author, self.footer):
            raise ValueError("cover, title, author and footer are required (or extends: base, which has defaults)")
        return self


class LibrarySection(Part):
    """<library>/guide/<name>.yaml: a guide section other characters include.
    slots: name -> default value (null: no default; the slot is empty unless given).
    rules_id: the class / subclass / species / background it's about (metadata: the base guide
    finds its sections by it)."""
    slots: dict[SLOT_NAME, Any] = {}
    blocks: list[Any]
    rules_id: StrictStr | None = None
    verified: StrictStr | None = None             # Phase 3b: "generated" (written by `claude library-guide`)
    generated: dict[StrictStr, Any] | None = None # Phase 3b: the writer's stamp (sections.Generated); never printed


# ---------------------------------------------------------------- base layout blocks
# Data-driven blocks for the base layouts (characters/layouts.py builds them from the resolver and
# the rules data); a character's own sections may use them too.
SLOT_ID = Annotated[StrictStr, Field(pattern=r"^[a-z][a-z0-9-]*$")]


class NamedSlotB(Block):
    """A named slot: the character's <doc>/slots/<name>.yaml (a list of blocks) goes here. Empty:
    a placeholder in --draft builds; a normal build fails (unless optional)."""
    short = "name"
    name: SLOT_ID
    optional: StrictBool = False


class AttacksAutoB(Block):
    """The attacks table: every weapon in `equipment` (to hit, damage, range, properties, mastery
    from the rules weapon table, as templates), then the spell attack and save DC."""
    notes: dict[StrictStr, Text] = {}


class ResourceTrackerB(Block):
    """The limited-use tracker: spell slots, every feature / trait / boon with uses (count from the
    class table, an ability or a number), Hit Dice; tick boxes."""


class EquipmentTableB(Block):
    """`equipment` with what the rules data says about each item (no book text: the structured
    fields only)."""


class CompanionsB(Block):
    """A page per companion (only when `companions` isn't empty)."""


class StoryAutoB(Block):
    """Appearance, personality, allies, treasure and backstory from `story` (the player's text)."""


class SpellcastingAutoB(Block):
    """For a caster: the spellcasting bar, the spell strip and the spell cards; nothing otherwise."""


V2_DATA_BLOCKS: dict[str, type[Block]] = {
    "named_slot": NamedSlotB, "attacks_auto": AttacksAutoB, "resource_tracker": ResourceTrackerB,
    "equipment_table": EquipmentTableB, "companions": CompanionsB, "story_auto": StoryAutoB,
    "spellcasting_auto": SpellcastingAutoB,
}


class IncludeRulesB(Block):
    """The library guide section whose rules_id is the build's class / subclass / species /
    background (nothing if the build has none: a subclass before it's chosen)."""
    short = "of"
    of: Literal["class", "subclass", "species", "background"]
    slots: dict[SLOT_NAME, Any] = {}


class SpellsAutoB(Block):
    """For a caster: a Spells section with a table of the character's cantrips and spells."""
    colour: SECTION_COLOUR = "spells"


class GearAutoB(Block):
    """A table of `equipment` (guide)."""


class FeatsAutoB(Block):
    """A table of the feats the build takes."""


class TimelineAutoB(Block):
    """A level timeline (1-20) from the resolver: features and choices by level."""
    colour: SECTION_COLOUR = "check"


GUIDE_DATA_BLOCKS: dict[str, type[Block]] = {
    "named_slot": NamedSlotB, "include_rules": IncludeRulesB, "spells_auto": SpellsAutoB,
    "gear_auto": GearAutoB, "feats_auto": FeatsAutoB, "timeline_auto": TimelineAutoB,
}


# ---------------------------------------------------------------- parsing
def _fmt(e: ValidationError) -> str:
    parts = []
    for err in e.errors():
        loc = ".".join(str(x) for x in err["loc"])
        parts.append(f"{loc + ': ' if loc else ''}{err['msg']}")
    return "; ".join(parts)


def parse_block(item: Any, kinds: dict[str, type[Block]], where: str) -> tuple[str, Block]:
    """One list item -> (type name, validated model). ContentError names `where`."""
    if isinstance(item, str):
        name, body = item, None
        if name in kinds and kinds[name].model_fields and any(f.is_required() for f in kinds[name].model_fields.values()):
            raise ContentError(f"{where}: {name!r} needs fields (write `- {name}: ...`)")
    elif isinstance(item, dict) and len(item) == 1:
        name, body = next(iter(item.items()))
    else:
        raise ContentError(f"{where}: a block is a mapping with exactly one type key (e.g. `- para: ...`), got {_short(item)}")
    if name not in kinds:
        raise ContentError(f"{where}: unknown block type {name!r} (known: {', '.join(sorted(kinds))})")
    try:
        return name, kinds[name].model_validate(body)
    except ValidationError as e:
        raise ContentError(f"{where} ({name}): {_fmt(e)}") from None


def parse_doc(data: Any, model: type[Part], where: str) -> Part:
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise ContentError(f"{where}: {_fmt(e)}") from None


def _short(v: Any) -> str:
    s = repr(v)
    return s if len(s) < 80 else s[:77] + "..."


def length(v: Any, cw: float) -> float:
    """A Length -> points."""
    if isinstance(v, str):
        m = LENGTH_RE.match(v)
        n, unit = float(m.group(1)), m.group(2)
        return n * cw if unit == "cw" else n * 72.0
    return v

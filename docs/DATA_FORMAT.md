# Character data format

The engine builds three PDFs from a **character folder** of YAML: numbers in `character.yaml`, the
official sheet's text in `official.yaml`, and the v2 sheet and guide as **content folders** of
blocks. Nothing in a character folder is executed: text is Markdown-lite, numbers are `{{ }}`
templates evaluated by a small whitelist, and every file is loaded with a safe YAML loader.
(Before Phase 1b the v2 sheet and guide were Python scripts; git tag `pre-1b-python-removal` is
the last commit that ran them.)

Check a folder without building anything: `dnd-doc-builder validate <folder> --library ... --campaigns ...`.
The block schema as JSON Schema: [content.schema.json](content.schema.json) (`dnd-doc-builder schema`).

## Character folder

| File | Holds | Built into |
|---|---|---|
| `character.yaml` | Identity and every number the others are computed from (single source of truth) | all three |
| `official.yaml` | Text boxes, weapon rows and font sizes for the official sheet | official sheet |
| `v2/` | The readable sheet: `_doc.yaml` + section files of blocks | v2 sheet |
| `guide/` | The guide: `_doc.yaml` (sections, cover, title, author, footer) + section files | guide |
| `build_notes.md` | Decisions, corrections, DM rulings, open questions (not read by the engine) | - |
| `edited_sheet.pdf` | Optional: the player's hand-edited official sheet; filled on top of, so their edits survive | official sheet |
| `played_v2.pdf` | Optional: the v2 the player filled in at the table; its typed/ticked values carry over | v2 sheet |
| `library/` | Optional: the character's own spells / features / guide sections | v2, guide |

A document is built only if its source exists (`official.yaml`, `v2/`, `guide/`). The engine never
writes to the character folder. A `v2.py` / `guide.py` (or `guide_2.py`, ...) in the folder is an
error: that's the old Python format (convert it with `tools/convert_1b`, see its README).

Every file that goes into a Claude project should stay under **40 KB** (the build warns,
`CharacterFileSizeWarning`); split a long section into two section files. Any content file over
**256 KB** is refused.

## What the engine is given

`build_documents(folder, out_dir, docs=None, library_dirs=(), campaign_dirs=(), template=None,
carry_from=None, reset_play=False)`, or the CLI:

```bash
dnd-doc-builder render <folder> --out <dir> --library <dir> --campaigns <dir> [--template <pdf>]
dnd-doc-builder validate <folder> --library <dir> --campaigns <dir>
dnd-doc-builder check-math <folder> --library <dir> --campaigns <dir> --pdfs <dir>
dnd-doc-builder format <folder> [--check]
dnd-doc-builder schema --out docs/content.schema.json
```

- **Library folders** (in order, later wins), then the campaign's `library/`, then the character's
  own `library/`. A library folder holds `spells*.yaml`, `features/*.yaml` and `guide/*.yaml`
  (guide sections for include blocks). Library text is Markdown-lite with templates.
- **Campaign folders**: the first one holding `<campaign>/campaign.yaml`, where `<campaign>` is
  `campaign:` in `character.yaml`.
- **Template**: the official sheet to fill. Default: the folder's `edited_sheet.pdf`, else the blank
  sheet from the resources folder.

The engine's built-in rules data is SRD 5.2.1 ([RULES_FORMAT.md](RULES_FORMAT.md)): `validate`
resolves character.yaml's rules names against it (unresolved names are warnings) and
`check-library <folder>` compares a library's spell / feature cards with it. The library itself
still holds the printed card text.

## YAML files

Every user YAML file (character, official, content, library, campaign) is loaded with PyYAML's
safe loader, and on top of that:
- anchors (`&x`), aliases (`*x`), merge keys (`<<`) and duplicate keys are refused;
- files over 256 KB, and text that isn't UTF-8, are refused;
- errors name the file and line.

**Values are strict.** Text fields must be YAML strings: quote `'+4'`, `'18'`, `'No'`, `'2024'`
(unquoted, YAML would make them a number, drop the `+`, or turn `No` into false). Numbers must be
numbers.

**Canonical form** (`dnd-doc-builder format`, `content_yaml.dump`): one way to write a file, so
files the app writes and their diffs are stable.
- The leading block of `#` comment lines is kept; other comments are dropped.
- Mappings are written in block style, keys in their original order.
- Flow style (one line): a list inside a list (a table row, a pair), the lists under `widths`,
  `header`, `cols`, `cells`, `highlight_rows`, `order`, `features`, `otherwise`, any list of
  numbers, and a mapping inside such a row (`{text: x, style: cell}`).
- Quoting: a string is plain when YAML reads it back as the same string, otherwise single-quoted
  (`'+4'`, `'a: b'`, `'**bold**'`, `'{{dc}}'`); text with a line break is a `|-` block.
- No line wrapping; UTF-8, LF endings.

## character.yaml

- **Required**: `name`, `classes` (list of `{class, subclass?, level, hit_die, order?}`),
  `abilities` (`str dex con int wis cha`), `ac: {value, ...}`.
- **Usual**: `short_name`, `player`, `campaign`, `rules`, `species`, `background`, `alignment`, `xp`,
  `faction`, `class_line`, `save_proficiencies`, `skill_proficiencies` (`Skill: source`, in print
  order), `expertise`, `extra_skills` (`{name, ability, proficient, note}`), `skill_notes`, `speed`,
  `feats`, `proficiencies` (`armour weapons tools languages languages_note senses`), `money`
  (`cp sp ep gp pp`), `details` (`age height weight eyes hair skin`), `weapons`.
- **`ac`**: `value`, plus optionally
  - `parts: {armor, dex_cap, shield, other}`: must add up to `value`, with the Dex modifier capped at
    `dex_cap` (`0` = heavy armour, Dex not added at all; no `dex_cap` = the full modifier);
  - `equipped: {armour, shield}`: what the character wears, by name or rules id (`Chain Mail`,
    `chain-mail`). Optional; when given, `check-math` and `validate` look it up in the rules data
    (built-in SRD, plus the campaign's and the character's `rules/` folders) and check that
    `parts.armor` is the armour's base AC, `parts.dex_cap` matches its category (light: no
    `dex_cap`, medium: `2`, heavy: `0`) and `parts.shield` is the shield's bonus (0 or absent
    without a shield). Needs `parts`;
  - `modes: {snake_case_name: AC}`: the character's other ACs, e.g. `two_handed: 16`,
    `shield_of_faith: 20` (template names `ac_modes.<name>`);
  - `sub` (line under the AC box), `note`.
- **Overrides**: `hp_max` (only if HP was rolled; must be inside what the Hit Dice can roll),
  `hp_bonus_per_level`, `initiative_bonus`, `footer_class`, `vars` (extra names for templates).
- **`spellcasting`** (omit for non-casters): `class`, `subclass_label`, `ability`, `focus`,
  `prepared_count`, `slots` (`{level: count}`), `cantrips` and `spells` (lists of
  `{name, level, domain?, ritual?, always?, source?, sheet_label?, new?}`, in sheet order). Every
  listed spell must exist in a spell library.

**Derived, never typed**: modifiers, saves, skill bonuses, passives, proficiency bonus, spell DC
and attack, Hit Dice, fixed-average HP, initiative, carrying capacity (`common.Character`).
`check-math` and `validate` check AC parts (and `ac.equipped` against the rules data), a rolled
`hp_max` and the Hit Dice.

**Text that reaches the v2 sheet** follows one of two rules (`common.MARKDOWN_FIELDS` /
`PLAIN_FIELDS`):
- Markdown-lite (same strict rules as content): `class_line`, `ac.sub`, `skill_proficiencies`
  values, `skill_notes` values, `extra_skills[].note`, `proficiencies.*`, `spellcasting.cantrips[]`
  / `spells[].source`.
- Plain (templates only, no markup; escaped where it's printed): fields the official sheet also
  uses, and names: `name`, `short_name`, `player`, `species`, `background`, `alignment`, `xp`,
  `classes[].class`, `details.age/height/eyes/hair`, skill names, `extra_skills[].name`, spell and
  cantrip names.

`campaign.yaml` text never reaches a Paragraph (the documents don't print it).

## official.yaml

`weapon_rows` (up to three `{name, bonus, damage}`), `passive_skill`, `sizes` (font size per long
text box; text is pre-wrapped and a fit report flags OVERFLOW), and `fields` (sheet field name:
text). Plain text; any string can use `{{ }}` templates.

## Content folders (v2/, guide/)

```
v2/_doc.yaml           sections: [00-page-one.yaml, 01-attacks.yaml, ...]
v2/00-page-one.yaml    a YAML list of blocks
guide/_doc.yaml        sections: [...], cover: {title, subtitle, line, colour}, title, author, footer
```

Every `*.yaml` in the folder except `_doc.yaml` must be listed in `sections`, and every listed file
must exist (no `.yml`, no `.py`). Errors give `<folder>/<file>:<line>: block <n>`.

A block is a mapping with exactly one type key: `- table: {...}`. Short forms:
- the one main field given directly: `- para: "text"`, `- space: 4`, `- bullets: [a, b]`,
  `- cond_page_break: 3.2in`, `- include: aasimar`;
- a block with no fields, as a bare name: `- page_break`, `- spell_strip`, `- coins`, `- gap`.

Field kinds:
- **Text**: Markdown-lite paragraph text, templates allowed.
- **Plain**: drawn as is (section bars, diagrams, timeline, footer, PDF metadata); templates only.
- **Length**: points (a number), `"<n>cw"` (a fraction of the content width) or `"<n>in"` (inches;
  written so `3.2in` is exactly `3.2 * inch`).
- **widths**: table column widths as fractions of the content width.
- **Colours**: names only. Guide section colours: `intro glance class subclass species combat
  outside spells gear stats paths lore check tips summary cleric life aasimar`. v2 callouts:
  `gold` (default) or `green`.

### v2 blocks

| Block | Fields |
|---|---|
| `bar` | `title` (Plain), `sub?` (Plain): the green section bar |
| `para` | `text`, `style?` (`body` default; `small tiny muted cell cellb cellc cellbc th thc h2 h3 label bigc midc bullet tinyc`) |
| `bullets` | `items` |
| `subhead` | `text`: the heading-font line used inside callouts and columns |
| `space` | `height` (Length) |
| `callout` | `text` or `content` (blocks: `para space subhead bullets`), `colour?` |
| `table` | `widths`, `header?`, `rows`, `cols?` (a style code per column; default `cell/b`, then `cell`), `pad?` (3.5), `zebra?` (true), `align_top?` (true) |
| `two_cols` | `left`, `right`: blocks (`para space subhead bullets callout table`) |
| `field_row` | `text`, `fields: [{name, width (Length), value?}]`, `label_frac?` (0.42) |
| `page_one` | `ability_notes?: {abil: text}`: identity, stat strip, HP tracker, ability cards, skills, passives, proficiencies (all computed) |
| `spell_strip` | (none): ability, DC, attack, cantrips, slots |
| `spell_cards` | `notes?: {spell: text}`, `order?: [spell names]` |
| `feature_cards` | `groups: [{heading?, features: [names]}]`, `tips?: {name: text or null}`, `overrides?: {name: {name? src? uses? text? tip?}}` |
| `coins` | (none): the money row from `character.yaml` |
| `glossary` | `entries?: [[term, text], ...]` (default: the engine's short glossary) |
| `stages` | `[[stage, text], ...]`: the backstory table |
| `page_break`, `cond_page_break` | (none) / `height` (Length) |

**Table cells** (v2): a string (Text, in the column's style), or `{text, style}` (a style code for
this cell), or `{boxes: n or "{{template}}", key, size? (10), gap? (3)}` (tick boxes), or
`{field, width, height? (14), value?, size? (10)}` (a fillable text field). A style code is a style
name, optionally `/b` or `/i` (wrapped in bold / italic). Header cells default to `thc` in a
centred column, else `th`.

### Guide blocks

| Block | Fields |
|---|---|
| `section` | `number?`, `title` (Plain; no `<` `>` `&`, it also goes into the contents list), `sub?`, `colour`: a new coloured section (sets the colour of what follows) |
| `h3` | `text` |
| `para` | `text`, `style?` (`body small tiny cell cellb th bul num`) |
| `bullets`, `numbered`, `checklist` | `items` (`bullets` also `style?`) |
| `table` | `widths`, `header?`, `rows`, `bold_first?` (true), `highlight_rows?` (row indexes; the header is row 0) |
| `spell_table` | `widths?`, `header`, `rows`: the last column is a rating (`Core`, `Good`, `Niche`, `Skip`, `Free`, optionally `Good: why`) |
| `callout` | `text` or `content` (blocks: `para bullets`), `title?`, `strong?` |
| `gap` | `height?` (6) |
| `stat_tiles` | `colour`, `tiles: [[label, big, sub], ...]` |
| `path_cards` | `paths: [[name, tagline, description], ...]`, `best?` |
| `summary_table` | `[{label, colour, text}, ...]` |
| `turn_flow` | `colour`, `questions: [[question, sub or null]]`, `actions: [[action, sub]]`, `otherwise: [title, line]` (all Plain) |
| `level_timeline` | `colour`, `rows: [{level, title, lines?, choice? (true or text), hot?}]` (Plain) |
| `include` | `name`, `slots?`: a library guide section (below) |
| `page_break`, `cond_page_break` | (none) / `height` |

**Conditional table rows** (guide `table`): a row can be `{cells: [...], when?, highlight?}`.
`when` and `highlight` are conditions, exactly one `{{ }}` template that is true or false
(`'{{cleric_level >= 5}}'`). `when` false leaves the row out; `highlight` true highlights it (rows
are counted after those left out).

### Include blocks and library guide sections

`<library>/guide/<name>.yaml` (the last library folder that has it wins):

```yaml
slots:                         # every slot with its default (null: empty unless given)
  number: 4
  intro: Aasimar are ...
  ties: null
  extra: []
blocks:                        # guide blocks
- section: {number: {slot: number}, title: The Aasimar, sub: '... {{short}}', colour: species}
- para: {slot: intro}
- if_slot: ties                # only when the slot has a value (not null / empty)
  then:
  - h3: How being Aasimar ties into {{short}}
  - bullets: {slot: ties}
- slot: extra                  # a list of blocks, spliced in
```

Used as `- include: {name: aasimar, slots: {number: 4, ties: [...]}}` (or `- include: aasimar`
for the defaults). `{slot: x}` anywhere becomes the slot's value (the block schema then checks its
type); in a block list, `- slot: x` splices a list in, drops null, and inserts anything else as one
block; slot values are inserted as given, never searched for further `{slot: ...}`. A slot the
section doesn't declare is an error; an included section can't include another one. Blocks in an
`extra` slot are built in place, in the section's colour.

## Markdown-lite

The text format of content, library entries and the Markdown-lite character fields. Our own small
parser, not CommonMark:

| Write | Get |
|---|---|
| `**x**` | bold |
| `*x*` | italic |
| a line break (use a `\|-` block in YAML) | a line break |
| `\*`, `\\` | a literal `*` or `\` |
| `{{ expr }}` | a template; its result is escaped and never parsed |

`&`, `<` and `>` are always escaped: write `·`, `•`, `&`, `×` directly, never `&middot;` or a tag.
Strict: an unmatched or overlapping `*` / `**`, `***`, an unknown backslash escape, an unclosed
`{{`, and anything that looks like a leftover tag (`<b>`) or entity (`&middot;`) is an error.

Two allowlists guard what reaches a ReportLab Paragraph: content after conversion may only hold
`<b> <i> <br/>` and the subhead font tag; every Paragraph the layout kits build is checked
against the content tags plus the engine's own `<font>` tags and a few entities. Anything else
(`<img>`, `<a>`, `<link>`, `onDraw`, ...) is refused.

## `{{ }}` templates

Evaluated by `common.safe_eval` (never Python's `eval`). Allowed: numbers and text constants;
`+ - * /` and unary `-`; comparisons (`< <= > >= == !=`, chained) and `a if test else b`;
`name.attr` and `name[constant]` on the names below; calls to the helpers. Caps: 200 characters
per expression, 2,000 characters per text result, numbers up to 10^6.

Names: `pb`, `level`, `mod.*`, `score.*`, `save.*`, `dc`, `atk`, `cast_mod`, `cast_name`, `name`,
`short`, `player`, `hp`, `ac`, `ac_modes.*`, `hit_dice`, `initiative`, `speed`, `<class>_level`
(e.g. `cleric_level`), `order` (the first class's order, lower case), `slots[n]`, `prepared`,
`domain_spells_b` (bold domain spell names, already markup), `divine_spark_dice`, `species`, and
anything in `vars:`. Helpers: `sgn half max min floor ceil num skill('Name') skill_line('Name')`.
Examples: `DC {{8 + pb + mod.cha}}`, `{{sgn(skill('Insight'))}}`, `{{'(yours)' if order == 'protector' else ''}}`.

A templated number follows the character; a literal number doesn't. Write a current derived value
as a template; leave projections ("+3 at level 5") and history as text.

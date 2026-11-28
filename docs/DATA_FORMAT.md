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
| `rules/` | Optional: the character's own rules entries (the character rules layer) | resolver |
| `playbook.yaml` | Optional (Phase 3b, D16): the tactical decisions its generated guide and v2 sections follow (below) | the Claude layer |
| `.backup/<timestamp>/` | Written by `characters level-up --apply`: the character.yaml it replaced | - |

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
                       [--private <dir>] [--draft]        # base layouts: the rules layers; placeholders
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
- Mappings are written in block style, keys in their original order, except a `choices` mapping
  (character.yaml, answers files), whose keys are sorted: the same choices always give the same
  text, so a character levelled up to N is byte-identical to one created at N.
- Flow style (one line): a list inside a list (a table row, a pair), the lists under `widths`,
  `header`, `cols`, `cells`, `highlight_rows`, `order`, `features`, `otherwise`, any list of
  numbers, and a mapping inside such a row (`{text: x, style: cell}`).
- Quoting: a string is plain when YAML reads it back as the same string, otherwise single-quoted
  (`'+4'`, `'a: b'`, `'**bold**'`, `'{{dc}}'`); text with a line break is a `|-` block.
- No line wrapping; UTF-8, LF endings.

## character.yaml

character.yaml records the character's **choices and inputs**; everything else is derived (the
numbers by `common.Character`, the features and grants by the resolver). The model is
`characters/models.py`; its JSON Schema is [character.schema.json](character.schema.json)
(`dnd-doc-builder characters schema`; a test keeps it current), which is also the tool schema
Claude fills in when it imports a character (Phase 3c).

**One class only** in v1: a second `classes` entry is refused (multiclassing isn't supported).

| Field | What it holds |
|---|---|
| `name`, `short_name`, `player`, `campaign`, `alignment`, `xp`, `faction` | identity (plain text) |
| `rules` | `'2014'` or `'2024'` (default `'2024'`): the edition's rules the character uses |
| `classes` | `[{class, subclass?, level, hit_die, order?}]`: names as printed; `hit_die` and `order` (the level 1 order pick: Divine Order's Protector) must agree with the rules |
| `species`, `background` | names as printed; must agree with `build` |
| `class_line` | the v2 sheet's class line (Markdown-lite) |
| **`build`** | `{class, subclass?, species, background, boons?}` as rules_ids (`srd-5.2.1:class:cleric`, `phb-2024:species:aasimar`, `homebrew-sallow:boon:defender-mark`). Without it a character still loads and builds (the names-only form), with a warning per name; the resolver needs it |
| **`abilities`** | the six **final** scores (`str` ... `cha`: what the sheets print), plus `method` (`standard_array`, `point_buy`, `rolled`, `manual`), `base` (the six scores before any increase) and `increases` (`[{from: <rules_id>[@<level>], wis: 2, con: 1}]`, in the order taken). Checked: base + increases = the final scores; a standard array base is 8 10 12 13 14 15; point buy is 8-15 for 27 points at most; rolled is 3-18; no score over 20 unless an increase's rules entry allows more (the Epic Boons: 30) |
| `ability_history` | free text |
| **`choices`** | `{<choice key>: {pick: [ids], level: n, open?: n}}`: every choice the build asks for (below). `open: N` (3c) is a partial answer: the picks made so far, with N still to pick (the choice stays open; picks + open must equal what the rules ask) |
| **`rulings`** | `[{about, by, text, status?, date?, blocks?}]`: a DM decision the rules data can't make. `about` a choice key: the character's pick is accepted as it is (not checked against what's allowed), and unanswered it isn't open. `about` a rules_id: e.g. a 2014 background's ability scores under the 2024 rules. `by`: `dm`, the campaign (a house rule), or `player`: the player's own call, accepted the same way but never presented as a ruling (the resolver adds a note saying so). `status: pending` (3c, D21): asked, not answered; `date` when it was ruled or asked. While pending, `blocks` says what it holds: `playbook` (the default: the playbook, the sections and non-draft builds) or `build` (only non-draft builds: a ruling that explains how a stored value came about). Draft builds are always allowed |
| `notes` | `[{about, text, by, date?}]` (3c): the player's notes about a rules item or a choice key (a planned pick). Never resolved as rules; they go into packs under the consent and secret rules, and the playbook's `next_choices` follows a note about a choice unless its reason says why not |
| `secret` | `[{path, note?, text?, api?}]` (3c, F14): fields the party doesn't know (`faction`, `story.allies`, `equipment[6]`, `play_intent.avoid[4]`), left out of every pack unless the owner sets `api: true` on the item; `text` holds a secret line with no field of its own |
| `companions` | `[{name, source, kind?, ac, hp, speeds, abilities, attacks: [{name, to_hit, damage, notes}], traits: [{name, text}]}]`: stat blocks (the base v2 sheet gives each a page) |
| `save_proficiencies`, `skill_proficiencies` (`Skill: source`, print order), `expertise`, `extra_skills`, `skill_notes`, `speed` | as the sheets show them; the resolver checks them against the rules |
| `ac` | `value`, plus `parts`, `equipped`, `modes`, `sub`, `note` (below) |
| `hp_max`, `hp_bonus_per_level`, `initiative_bonus`, `footer_class`, `vars` | overrides (below) |
| `feats` | `[{name, type?, source?, level?, asi?}]`: the feats as the sheets list them; each must be a feat the build takes |
| `spellcasting` | below; its `cantrips` and `spells` lists answer the spell choices |
| `proficiencies` | `armour weapons tools languages languages_note senses`: the sheet's lines (Markdown-lite); the resolver compares them with the grants (parentheses ignored: `heavy (Protector)`) |
| `money`, `details` | `cp sp ep gp pp`; `age height weight eyes hair skin` |
| `weapons` | `[{name, attack, damage, versatile?, sheet_damage?}]`: older characters' literal weapon lines |
| `equipment` | `[{id, count?, note?, name?, equipped?}]`: items as rules_ids (`srd-5.2.1:weapon:longsword`); the base layouts' attacks, tracker and equipment pages read it |
| `story` | `{traits, ideals, bonds, flaws, appearance, allies, backstory: [[stage, text]], treasure, status?}`: the player's own text for the base layouts. `status: proposed` (3c, D19): imported from documents the player didn't write; no playbook is written from it until `approved` (the default) |
| `play_intent` | `{text, must_use, avoid, status}` (3c, D19): how the player wants the character played, the playbook's constraint. `status: proposed` (the default) until the player confirms it (`approved`) |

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
  listed spell must exist in a spell library. `domain: true` marks a spell the subclass always
  prepares; `source` one that comes from somewhere other than the class (a species, a feat).

**Derived, never typed**: modifiers, saves, skill bonuses, passives, proficiency bonus, spell DC
and attack, Hit Dice, fixed-average HP, initiative, carrying capacity (`common.Character`).
`check-math` and `validate` check AC parts (and `ac.equipped` against the rules data), a rolled
`hp_max` and the Hit Dice.

### Choice keys

```
key     := owner "/" choice [ "@" level ]
owner   := <rules_id>[/<feature id>]   the entry or feature the choice belongs to
           | core                      the character-creation rules of the `rules:` edition
choice  := the choice's id in the rules data (divine-order, feat, form, expertise ...)
           | skills | tools            a class's skill / tool proficiency pick
           | starting-equipment        a class's starting equipment (A / B)
           | equipment                 a background's equipment (A / B)
           | grant-<field>[-<n>]       a {choose} inside grants: grant-skills, grant-tools,
                                       grant-languages, grant-cantrips, grant-asi
           | <option id>/grant-<field> a {choose} inside a picked option's grants
           | spellcasting/cantrips | spellcasting/prepared
level   := the character level the pick was made at, present when the same choice is made more
           than once: the class table lists the feature at several levels (Ability Score
           Improvement, Expertise), or its count grows with a table column (Eldritch
           Invocations, Weapon Mastery: a key per level the count grows, for the new picks), or a
           feat picked by such a key (its own choices: srd-5.2.1:feat:ability-score-improvement/grant-asi@8)
           A pick from a feature's option list is itself a rules_id under the picking feature (Phase 3b):
           <class rules_id>/<feature id>/<option id>, e.g. srd-5.2.1:class:sorcerer/metamagic/quickened-spell
           (Metamagic, Eldritch Invocations, Ward Techniques); the resolver adds it as a feature, so it
           gets a library card. Inline options (a feature's own choices) stay on that feature's card.
```

Examples (Elias): `srd-5.2.1:class:cleric/skills`, `srd-5.2.1:class:cleric/divine-order/divine-order`,
`srd-5.2.1:class:cleric/ability-score-improvement/feat@4`, `core/languages`. A level-up adds keys
and never edits one. Picks are option ids (`protector`, `insight`, `A`) or, for entries, rules_ids
(`phb-2024:feat:war-caster`, `srd-5.2.1:language:elvish`).

Three kinds of choice are answered somewhere else, so nothing is written twice:
- **ability increases** (`grant-asi`, a background's ability scores) by `abilities.increases`,
  whose `from` is the key's owner entry (and `@level`): `phb-2024:background:hermit`,
  `phb-2024:feat:war-caster@4`;
- **spells** (`.../spellcasting/cantrips`, `/prepared`) by the `spellcasting` lists, by count:
  class cantrips are the ones with no `source`; prepared spells the ones with no `domain`,
  `always` or `source`;
- **the subclass** by `build.subclass`.

`core/languages` (2024 rules): Common, plus two Standard languages. Starting equipment is required
by `characters new` only; on any other character it's optional, and unanswered it isn't open.
A choice the rules mark `per_use` (Aasimar's Celestial Revelation) is made each time and never
recorded.

### The resolver

`dnd-doc-builder characters resolve <slug> [--private [DIR]] [--campaigns DIR] [--campaign NAME]
[--level N] [--format text|yaml]` (characters/resolve.py; deterministic, no effects engine)
works out, up to the character's level: the features gained by level (rules_ids, source,
edition); the grants applied (proficiencies, saves, skills, expertise, languages, senses, speed,
resistances, cantrips, feats); spellcasting (slots or Pact Magic slots, cantrips and prepared
counts, always-prepared spells) and the class table's columns; uses; the **open choices** (keys,
allowed picks, how many); the **conflicts** (character.yaml says one thing and the rules another:
saves, skills, expertise, armour / weapon / tool proficiencies, languages, senses, speed, slots,
prepared count, cantrips, always-prepared spells, a spell off the list or above the slots, a pick
that isn't allowed or the wrong number of them, a feat whose prerequisite isn't met, an ability
increase that doesn't fit its grant or comes from nowhere, the order, a feat line, a subclass
before its level); **rulings needed** (a 2014 background under the 2024 rules: its ability scores);
and **edition notes** (an option from another edition: information). `characters choices <slug>
[--level N]` lists the whole catalogue, answered and open. `validate` reports conflicts as errors
and open choices and rulings needed as warnings.

Feat prerequisites are read from their printed line (`Level 4+`, `Strength or Dexterity 13+`,
`Spellcasting or Pact Magic Feature`, `Fighting Style Feature`; the character's final scores); a
form it can't read is a note, never a silent pass. Feats a choice may take are listed only when
their prerequisite is met.

### Creating and levelling up

- `dnd-doc-builder characters new <slug> --answers <file> [--out DIR]`: an answers file (name,
  player text, rules, level, build, abilities, the catalogue's picks, starting equipment, HP
  average or rolled) to a character folder (characters/create.py's docstring has the format).
  Anything unanswered is listed and nothing is written. The folder's `v2/`, `guide/` and
  `official.yaml` extend the base layouts.
- `dnd-doc-builder characters level-up <slug> --to N [--answers <file>] [--apply] [--yes]`
  (characters/levelup.py): without --apply nothing is written; it prints the new features and
  choices, a unified diff of character.yaml and the sections the change makes stale: generated
  ones by their hashes; hand-written ones that mention the old level, a use whose count changes,
  spell slots, the old prepared count or proficiency bonus, or **hold a literal that equals a
  derived number the level-up changes** (`DC 15` for the spell save DC or any 8 + PB + modifier,
  `attack +7` for the spell attack or any PB + modifier, `HP 35`, `4d8 Hit Dice`; templates are
  left out, since they follow by themselves). A literal that only happens to equal one (a
  concentration save's "DC 10") is listed too: a person decides. --apply
  needs every new choice answered and no new conflict, asks first (unless --yes), and backs up
  character.yaml to `.backup/<timestamp>/`. A display field `characters new` derives is
  re-derived only when it still equals the old derivation; one edited by hand is kept and listed
  (spellcasting's slots, prepared count and new spells are updated in it all the same).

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

`extends: base`: the base mapping (`layouts/base/official.yaml`: the weapon rows from
`equipment`, every text box from data, numbers as templates), with the character's own `fields`,
`sizes`, `weapon_rows` or `passive_skill` on top. `weapon_rows: auto` is the first three weapons.

## Content folders (v2/, guide/)

```
v2/_doc.yaml           sections: [00-page-one.yaml, 01-attacks.yaml, ...]
v2/00-page-one.yaml    a YAML list of blocks
guide/_doc.yaml        sections: [...], cover: {title, subtitle, line, colour}, title, author, footer
```

Every `*.yaml` in the folder except `_doc.yaml` must be listed in `sections`, and every listed file
must exist (no `.yml`, no `.py`). Errors give `<folder>/<file>:<line>: block <n>`.

A section file is a YAML list of blocks, or `{generated: {...}, blocks: [...]}` (a generated
section: see "Generated sections").

### Base layouts

`layouts/base/` (package data; no character text, no book text) holds a generic v2 sheet, guide
and official mapping, driven by the character's data, the resolver and the library cards. A
character uses them with `extends: base`:

```yaml
# v2/_doc.yaml (or guide/_doc.yaml)
extends: base
add: [{file: my-notes.yaml, after: attacks}]     # after a base section, "start", or (no after) at the end
replace: {glossary: my-glossary.yaml}            # a base section -> the character's own file
remove: [resting]
# guide only, all optional (the base has templates): cover, title, author, footer
```

Every own `*.yaml` in the folder must be used by `add` or `replace`. Base sections (by name):
- **v2**: `page-one attacks tracker resting spellcasting features companions equipment story
  roleplay glossary`;
- **guide**: `introduction at-a-glance class subclass species combat outside-combat spells gear
  stats-and-feats build-paths checklist tips summary`.

**Named slots** hold what's specific to the character (3b's writer fills them): the block
`named_slot: <name>` takes `<doc>/slots/<name>.yaml` (a list of blocks, or a generated section).
Base slots: v2 `roleplay` (and optional `attacks`, `tracker`, `features`); guide `intro`,
`combat`, `outside-combat`, `build-paths`, `tips`, `summary` (and optional `glance`, `spells`,
`gear`, `stats`, `checklist`). An optional slot left empty prints nothing.

**Missing pieces**: a feature with no library card (found by its `rules_id`), a spell with no spell
card, a class / subclass / species with no library guide section (a guide section's `rules_id`),
a required slot left empty. `render --draft` prints a placeholder ("card missing: <rules_id>",
"slot empty: <doc>/<name>"); a normal build fails before writing anything and lists them all;
`validate` lists them as warnings. Feature cards skip Ability Score Improvement, Epic Boon and
Spellcasting (the picked feat and the spell pages cover them) and the "<Class> Subclass" feature.

The base layouts' blocks (any section may use them; they need the character's rules data):

| v2 block | |
|---|---|
| `attacks_auto` (`notes?`) | every weapon in `equipment` (to hit, damage, range, properties, mastery; templates), the Unarmed Strike, the spell attack and DC |
| `resource_tracker` | spell slots, every feature / trait / boon with uses (count from the class column, an ability or a number), Hit Dice: tick boxes |
| `feature_cards: {auto: true}` | every feature the resolver lists, grouped by class, subclass, species, background, feats, boons |
| `equipment_table` | `equipment` with the rules data's structured fields (armour, damage, weight), then the money row |
| `companions` | a page per companion (nothing without companions) |
| `story_auto` | appearance, personality, allies, treasure, backstory from `story` |
| `spellcasting_auto` | for a caster: the spellcasting bar, spell strip and spell cards |
| `named_slot` | `name`, `optional?` |

| Guide block | |
|---|---|
| `include_rules` | `of: class \| subclass \| species \| background`, `slots?`: the library guide section whose `rules_id` is the build's |
| `spells_auto` | `colour?`: for a caster, a Spells section with a table of the character's spells |
| `gear_auto`, `feats_auto` | tables of `equipment` and the feats taken |
| `timeline_auto` | `colour?`: levels 1-20 of the class: the features gained (up to three in the title) and, on a line of their own, every pick made at that level: a feature's option (inline, like a Divine Order, or from a class option list, like Metamagic) and every feat a choice picked. Skills, tools, languages, equipment, spells and ability increases aren't listed (the sheets show them) |
| `named_slot` | as v2 |

The base layouts' extra template names: `class_name subclass_name class_title species_name
background_name rules_edition hit_die col.<class column> story.<field>` and the official sheet's
text boxes (`attacks_text proficiencies_text equipment_text features_text backstory_text`).

### Generated sections

```yaml
generated:                      # never printed
  by: claude-<model> | test
  task: guide.combat            # characters/sections.py TASKS
  grounded_in: [rules_ids]      # the rules entries it was written from
  inputs_sha256: <hex>
  text_sha256: <hex>
  prompt_version: style-4+<hex> # Phase 3b: the prompts it was written with (drift is information only)
  review_notes:                 # Phase 3b: the reviewer's notes, oldest first (--note adds one)
  - {date: '2026-11-25', text: ...}
  request_sha256: <hex>         # Phase 3b: the accepted call's request, the key of its replay
blocks: [...]
```

- `text_sha256`: sha256 of `blocks` in canonical YAML (reformatting doesn't change it).
- `inputs_sha256`: sha256 of canonical JSON (sorted keys, no spaces) of `{task, character: the
  task's character.yaml fields as the file holds them, resolver: the task's resolver outputs
  (level, features, choices, spellcasting, uses, grants), rules: each grounded_in rules entry or
  feature as data}`, plus, for a `guide.*` or `v2.*` task in a folder with a `playbook.yaml`,
  `playbook`: its decisions (editing the playbook marks those sections stale). `TASKS` says what each task reads (a task it doesn't list reads build,
  classes, abilities, choices, rulings and the level, features and choices).

`dnd-doc-builder content status <slug>` gives each section and slot file's state:
**hand-written** (no `generated`), **generated-current**, **stale** (its inputs changed) or
**locked** (its text changed since it was written: a person edited it). Hand edits win: a locked or
hand-written section is never rewritten without `--force`. `--notes` shows each one's reviewer's notes.

### playbook.yaml (Phase 3b, D16)

```yaml
generated: {by, task: playbook, grounded_in, inputs_sha256, text_sha256, prompt_version, review_notes, request_sha256}
playbook:
  role: {decision, reason}
  position: {decision, reason}
  healing_order: [{step, reason}]                 # or the main resource order, for a non-healer
  slot_plan: [{slot_level, use, reason}]          # one per spell slot level the character has
  concentration_plan: {decision, reason}
  combat_mode: {default, switch_when, reason}
  off_turn: {decision, reason}                    # the reaction
  next_choices: [{level, choice, picks: [rules_id], reason}]   # the next two choice levels
```

Written by `claude playbook` (docs/GENERATION.md), read by the guide writer, which follows it. Its
state is a section's: hand-written (no `generated`: the player's own), generated-current, stale,
locked; a hand-written or locked playbook counts as current. Templates follow the sections' rules.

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

**Rule constants** (Phase 3b): `{{const(N)}}` prints N and marks it as a rule's own number, not a
derived value: `DC {{const(10)}}` for the Concentration save. The stale-literal check, check_math (each
build writes `<pdf>.consts.json`, and check_math skips exactly those occurrences) and the generation
validators all honour it; a generated text may use it only for a number its pack's rules text states.

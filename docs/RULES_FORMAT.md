# Rules data format

Phase 2 turned SRD 5.2.1 into structured, attributed rules data: the whole SRD in scope (12
classes, 12 subclasses, 9 species, 4 backgrounds, 17 feats, 339 spells, 15 conditions, 19
languages, and every row of the equipment tables: 38 weapons, 13 armour, 91 gear, 39 tools, 7
packs), plus a private layer in the same format for book content and homebrew. Phase 3a (step 0)
added what a character resolver needs: the choices of Ability Score Improvement, Epic Boon,
Expertise and Weapon Mastery, the SRD feats' plain grants and choices, the 2024 backgrounds'
ability increase, the language tables, and the format below (`asi` points, the `from_*` choice
sources, `per_use`, feat `choices`, kind `language`). Phase 3b added kind `rule`: 77 rules of play
from the Rules Glossary and the Spellcasting chapter, for the generated sections (the 24 the first
packs needed, then every other glossary term the generated texts or their packs use). The JSON Schema:
[rules.schema.json](rules.schema.json) (`dnd-doc-builder rules schema`; a test keeps it current).
The models: `src/dnd_doc_builder/rules/models.py`.

```bash
dnd-doc-builder rules validate [--private DIR] [--campaign DIR]   # load every layer, report every problem
dnd-doc-builder rules show <kind> <id> [--private DIR] [--campaign DIR]
dnd-doc-builder rules search <text> [--private DIR] [--campaign DIR]
dnd-doc-builder rules schema --out docs/rules.schema.json
dnd-doc-builder validate <character folder> ... [--private DIR]   # also resolves rules names
dnd-doc-builder check-library <library folder> [--private DIR] [--campaign DIR]
```

## Layout and layers

```
src/dnd_doc_builder/rules/data/
  sources.yaml                  the source registry
  srd-5.2.1/                    a built-in dataset (shippable sources only)
    _dataset.yaml               version, attribution, PDF sha256 and page count, page offset, converter
                                commit, known inconsistencies of the source
    classes/ subclasses/ species/ backgrounds/ feats/ spells/ conditions/   one entry per file (<id>.yaml)
    equipment/armour.yaml  weapons.yaml  gear.yaml  tools.yaml  packs.yaml  a list of entries per file
    languages/languages.yaml    the Standard and Rare Languages tables (a list)
    glossary/                   rules of play (kind `rule`), one entry per file
```

Files whose name starts with `_` are metadata, not entries (`_dataset.yaml`; a private layer's
`_confirmed.yaml`).

A layer is a folder of YAML files (anywhere below it); a file holds one entry (a mapping) or a
list of entries. Layers, later wins (as the library does):

1. **built-in**: `rules/data/<dataset>/`: SRD 5.2.1, shipped with the package.
2. **private**: folders passed with `--private`, e.g. `dnd-app-resources/private/rules/`: book
   content, never committed (see "The private layer").
3. **campaign**: `<campaign folder>/rules/` (`--campaign`; `validate` finds it from the character's
   campaign), e.g. the Sallow campaign's homebrew in `content-1b/campaigns/sallow/rules/`.
4. **character**: `<character folder>/rules/`.

An `id` is unique within its kind and layer. A later layer may use an earlier layer's id only with
`replaces: <source>:<id>` naming that entry, which it then replaces; without it the same id is
an error. Every file is loaded with the safe loader (`content_yaml`: no anchors / aliases /
merge keys / duplicate keys, 256 KB cap) and every problem names the file and line.

Rules enforced by `rules validate` (and every load):
- built-in data cites shippable sources only, has no `verified`, cites its dataset's source,
  and pages inside the PDF; a test also scans every committed YAML file for a non-shippable source;
- a private (non-shippable) entry says how it was checked: `verified: memory | book | document`
  (`document`, 3c: an unpaged source, such as campaign homebrew, checked against the written document
  its `ref` names; refused on a paged source or without a `ref`);
- text is strict Markdown-lite with no `{{ }}` templates;
- a paged source's entries give `page` / `pages`; an unpaged source's (`paged: false`) give
  neither, and may say where they're written down with `ref` (free text);
- **cross-references** (`rules/xref.py`, `rules validate` only, over the merged layers): every id
  an entry uses names an entry that exists. Spell `classes`; a class's `spellcasting.list` and
  `spell_list`, and for a class and a spell of the same source both directions agree (the spell
  names the class; the class lists the spell at the spell's level); a subclass's `parent`;
  always-prepared spells (subclasses, options); item ids in `starting_equipment`, background
  `equipment`, pack `contents` and tool `craft`; a background's `feat` (and its `feat_choice` is
  one of the feat's `choice_values`); spell ids in `grants.cantrips` (level 0); language ids in
  `grants.languages`; `from_feats` needs a feat of that category (none: any feat); a
  `from_spells` list names a class (or `feat_choice`). Each problem names the file and line, the entry and the id.

## The source registry (`sources.yaml`)

`key`, `title`, `edition` (`'2014'` | `'2024'` | null), `licence`, `shippable`, `paged` (default
true; false: no page numbers). No publisher field: the SRD's only attribution is the exact
statement in `_dataset.yaml`.

| key | edition | shippable | paged |
|---|---|---|---|
| `srd-5.2.1` | 2024 | yes (CC-BY-4.0) | yes |
| `phb-2024` | 2024 | no | yes |
| `phb-2014` | 2014 | no | yes |
| `vrgr` (Van Richten's Guide to Ravenloft) | 2014 | no | yes |
| `ftod` (Fizban's Treasury of Dragons) | 2014 | no | yes |
| `homebrew-sallow` | none | no | no |
| `fixture` ("Invented test fixture": `tests/fixtures/rules/`) | none | yes | no |

`_dataset.yaml` (built-in datasets): `source`, `version`, `attribution` (word for word as
`LICENSE-SRD`; a test compares them), `pdf`, `pdf_sha256`, `pdf_pages`, `page_offset` (printed
page = PDF index - offset; 0 for SRD 5.2.1, checked on all 364 pages by a test), `converter`,
`converter_commit`, `known_inconsistencies` (`[{entry: kind:id, ref, pages, reason}]`: where the
source disagrees with itself and the data keeps both as printed; the cross-reference check reports
these as known, not as errors, and a listed one that matches nothing is an error). SRD 5.2.1 has
four: Phantasmal Force names the Bard, Sorcerer and Wizard and Mind Spike the Sorcerer, but those
classes' Level 2 spell tables (pp. 33, 68, 80) don't list them.

## Common fields (every entry)

| Field | |
|---|---|
| `id` | kebab-case, unique within its kind |
| `kind` | `class subclass species background feat spell weapon armour gear tool pack condition boon monster language rule` (`monster`: reserved, common fields only) |
| `name` | as printed |
| `source` | a key in `sources.yaml` |
| `page` / `pages: [a, b]` | the PDF page index, 1-based, as a PDF viewer shows it (exactly one of the two; `pages` ascending); neither for an unpaged source |
| `ref` | unpaged sources only, optional: where it's written down ("Defender Buff handout") |
| `edition` | optional; defaults to the source's |
| `verified` | private entries only: `memory` or `book` |
| `text` | a list: a string is one Markdown-lite paragraph; `{table: {caption?, columns, rows}}` is a table (each row as long as `columns`) |
| `replaces` | optional: `<source>:<id>` of the earlier-layer entry this one replaces |

**Item references** (`starting_equipment` / background `equipment` items, pack `contents`): an
item id (`mace`), an id with a count or a note (`{id: handaxe, count: 4}`, `{id: book, note:
prayers}`), or a choice (`{choose: 1, from: [ids], count?}`, "a Musical Instrument of your
choice"). An item is a weapon, armour, gear, tool or pack entry.

**`rules_id`** (on library spell and feature cards; metadata, never rendered or printed):
`<source>:<kind>:<id>` names an entry, `…/<feature id>` one of its features (a class / subclass
feature or a species trait), `…/<feature id>/<option id>` one of that feature's choice options.
E.g. `srd-5.2.1:spell:bless`, `srd-5.2.1:subclass:life-domain/life-domain-spells`,
`srd-5.2.1:class:cleric/divine-order/protector`. `check-library` uses it before name matching.

**Text is the SRD's wording, verbatim** (CC-BY-4.0 allows it with the attribution), so it keeps
the SRD's US spelling ("armor", "colored"); field names use Canadian spelling (`armour`). In text:
bold and bold-italic runs are `**x**` (Markdown-lite has no bold italic), italic is `*x*`; a
heading inside an entry's text is a bold paragraph; bullets keep their `•`. A table with no header
row (the Core Traits table) has blank column labels.

**Choices and grants** (species, backgrounds, feats, features, options): `{choose: N, from: [...]}`
picks N of the listed names / ids. `grants: {proficiencies: {armour, weapons, tools, skills,
saves}, languages, senses: {darkvision: 60}, speed: {walk: 30}, resistances, asi, cantrips}`:
simple, unconditional grants only (no effects engine: anything conditional stays text, and
character.yaml keeps holding the numbers). `languages` are language ids (kind `language`) or
`{choose, from: [language ids]}`; `{choose: 1, from: [...], default: <id>}` is "you learn
Draconic, or another language of your choice if you already know it": the resolver grants the
default unless the character knows it from elsewhere (decided once every other language is
known), and then offers the choice (`default` only in `languages`, only with `choose: 1`; the id
is cross-referenced).

**Ability increases** (`asi`): a fixed `{wis: 1}`, or a list of the player's increases, each one of
- `{choose: N, from: [abilities], amount: A, max_score?: 20}`: +A to each of N different
  abilities from the list ("Increase your Strength or Dexterity score by 1": choose 1, amount 1;
  the Epic Boons' "to a maximum of 30": `max_score: 30`);
- `{points: P, max_each: M, from: [abilities], max_score?: 20}`: P points over the listed
  abilities, at most M on one. The 2024 background rule ("Increase one by 2 and another one by 1,
  or increase all three by 1", p. 83) is `{points: 3, max_each: 2, from: <the three Ability
  Scores>}` on every SRD background; the Ability Score Improvement feat ("one ability score … by
  2, or … two ability scores … by 1") is `{points: 2, max_each: 2, from: all six}`.

**Feature choices** (in a feature, a trait, or a feat's `choices`): `{id, choose: N |
choose_from_table: <class table column>, <sources>, per_use?}`. The options are the union of the
sources given (at least one):

| Source | Picks |
|---|---|
| `options: [{id, name, text, grants?, always_prepared?}]` | an inline option |
| `from_options: <list id>` | a class option list (`eldritch-invocations`: the class's `options` with that `list`) |
| `from_feats: {category?}` | a feat of that category; `{}`: any feat. Either way the character must meet its prerequisite |
| `from_skills: all` or `proficient` | a skill (`proficient`: one the character is proficient in, without Expertise yet) |
| `from_tools: all` | a tool |
| `from_languages: all`, `standard` or `rare` | a language |
| `from_weapons: {category?, weapon_kind?, proficient?}` | a kind of weapon (empty lists: any; `proficient`: only weapons the character is proficient with) |
| `from_spells: {level, list}` | a spell of that level from a class's spell list; `list: feat_choice` is the list the feat was taken for |

`per_use: true`: the choice is made each time the feature is used (Aasimar's Celestial
Revelation form), so a character never records it.

Where the SRD data has them (overlays, Phase 3a): Ability Score Improvement and Epic Boon (all 12
classes): `{id: feat, choose: 1, from_feats: {}}` ("the Ability Score Improvement feat … or
another feat of your choice for which you qualify"); Weapon Mastery: Barbarian `choose_from_table:
weapon_mastery` of Simple or Martial Melee weapons, Fighter the same of Simple or Martial weapons,
Paladin / Ranger / Rogue `choose: 2` of weapons they're proficient with; Expertise (Bard 2 and 9,
Rogue 1 and 6, Ranger 9) `choose: 2, from_skills: proficient`; Deft Explorer an expertise
(`choose: 1`) and two languages. A feature the class table lists at several levels (Expertise,
Ability Score Improvement) offers its choice again at each of them.

### boon

A benefit the DM or the campaign grants (homebrew, e.g. a campaign mark): the common fields plus
`uses` (as a feature's) and `grants`.

## Kinds

### spell

`level` (0 = cantrip), `school`, `classes` (ids), `casting_time` (`{unit: action | bonus_action |
reaction | minute | hour, amount?, trigger?, label?, alternative?}`: `trigger` for a reaction or a
bonus action ("which you take immediately after hitting a target …", the smite spells);
`alternative` is a second casting time and `label` what each is for: Plant Growth is
`{unit: action, label: Overgrowth, alternative: {unit: hour, amount: 8, label: Enrichment}}`),
`range` (`{kind: self | touch | distance | sight | unlimited | special, feet? | miles?, area?:
{shape, size_ft}}`; an area goes with `self`), `components` (`{v, s, m?: material text verbatim,
m_cost_gp?, m_consumed?}`; `m_cost_gp` is the first GP cost the material names: Astral
Projection, Clone, Legend Lore and Secret Chest name two, both in `m`), `duration` (`{kind:
instantaneous | timed | until_dispelled | special, amount?, unit?: round | minute | hour | day,
concentration, up_to?, or_triggered?}`: `up_to` is "Up to 8 hours" without concentration
(Etherealness, Prestidigitation, Thaumaturgy; refused with concentration, which is always "up
to"); `or_triggered` is "Until dispelled or triggered" (Glyph of Warding, Symbol)), `ritual`
(the SRD marks it as "or Ritual" in the casting time), `text`, `higher_level`: the "Using a
Higher-Level Spell Slot." paragraph, or for a cantrip the "Cantrip Upgrade." one, verbatim
without its run-in label (the label follows from `level`). Guidance, Light and Mending have
neither, so they have no `higher_level`.

**Stat blocks** (Animate Objects, Find Steed, Giant Insect, Summon Dragon) stay in `text`,
verbatim, as three tables and paragraphs (no monster fields; `monster` is reserved): a table
captioned with the creature's name (`['', <type line>]`, then `[AC, …]`, `[HP, …]`, `[Speed,
…]`), the ability table (columns `['', '', MOD, SAVE]`, rows `[Str, '16', '+3', '+3']` … `Cha`),
a table of the lines after it (`[Immunities, …]`, `[Senses, …]`, `[Languages, …]`, `[CR, …]`),
then `**Traits**` / `**Actions**` / `**Bonus Actions**` and their run-in paragraphs.

```yaml
id: bless
kind: spell
name: Bless
source: srd-5.2.1
page: 113
level: 1
school: Enchantment
classes:
- cleric
- paladin
casting_time:
  unit: action
range:
  kind: distance
  feet: 30
components:
  v: true
  s: true
  m: a Holy Symbol worth 5+ GP
  m_cost_gp: 5
duration:
  kind: timed
  amount: 1
  unit: minute
  concentration: true
text:
- You bless up to three creatures within range. Whenever a target makes an attack roll or a saving throw before the spell ends, the target adds 1d4 to the attack roll or save.
higher_level: You can target one additional creature for each spell slot level above 1.
```

### class

`hit_die`, `primary_ability`, `saves`, `proficiencies` (`armour`, `weapons`, `tools`, `skills` as
`{choose, from}`; "Choose any 3 skills" lists all 18), `starting_equipment` (options `{id: A,
items: [item references], gp}`), `spellcasting` (`{ability, list, focus, prepares, pact_magic?}`:
`prepares` is when the prepared list can change: `long_rest` (any spells: Cleric, Druid, Wizard),
`long_rest_one` (one spell: Paladin, Ranger), `level_up` (one spell: Bard, Sorcerer, Warlock);
`pact_magic: true` (Warlock): the table's slots are Pact Magic slots, regained on a Short Rest),
`subclass_level`, `text` (the traits table, the class's own text, its spell-list heading and any
sidebar box, e.g. "Breaking Your Oath"), `table_columns` (the class's own table columns, `{key,
label}`, in print order), `table` (exactly 20 rows: `level`, `pb`, `features` (ids of the class
features gained at that level; a feature gained again, like Ability Score Improvement, is listed
again), `notes` (`{feature id: text}`: what the table prints after a feature's name, "Action
Surge (one use)", "Mystic Arcanum (level 6 spell)"), `subclass_feature: true` where the table says
"Subclass feature", the `table_columns` keys (a whole number, text such as `1d6`, `D8`, `+2`,
`+10 ft.`, or null for "—"), `slots: {spell level: count}`: full casters 1-9, half casters 1-5,
Pact Magic one entry `{slot level: count}` from the Spell Slots / Slot Level columns), `features`,
`options` (a class's option lists), `spell_list` (`{spell level: [spell ids]}`, as the class's
tables print it).

Column keys: Barbarian `rages`, `rage_damage`, `weapon_mastery`; Bard `bardic_die`; Druid
`wild_shape`; Fighter `second_wind`, `weapon_mastery`; Monk `martial_arts`, `focus_points`,
`unarmored_movement`; Paladin `channel_divinity`; Ranger `favored_enemy`; Rogue `sneak_attack`;
Sorcerer `sorcery_points`; Warlock `invocations`; casters `cantrips`, `prepared`.

A **feature**: `id` (the name in kebab case; a second feature of the same name gets `-<level>`:
Barbarian's `improved-brutal-strike-17`), `name`, `level`, `text`, `choices` (see "Feature
choices": inline options are the feature's run-in paragraphs, moved from `text` into the options;
or options the overlay names, e.g. Elemental Affinity's five damage types with
`grants.resistances`; or one option per spells table, e.g. Circle of the Land's land types with
`always_prepared`, the tables staying in `text`), `uses` (`{count: N or {ability_mod, min} |
from_table: <column key>, recharge: short | long, regain?: text}`), `grants`.

**Class option lists** (`options`): `[{id, list, name, prerequisite?, cost?, repeatable?, text,
grants?}]`; `list` is the list's id (`eldritch-invocations`, `metamagic`), `prerequisite` /
`cost` the option's italic "Prerequisite:" / "Cost:" line verbatim, `repeatable` when its text
has a "Repeatable." paragraph. A feature picks from a list with a choice `{from_options: <list>,
choose: N | choose_from_table: <column>}` (Eldritch Invocations: `choose_from_table:
invocations`). Fighting styles are feats (category `fighting_style`): the Fighting Style feature
is `{choose: 1, from_feats: {category: fighting_style}}`, and Paladin / Ranger add their own
inline option (Blessed Warrior, Druidic Warrior: two cantrips from the Cleric / Druid list).

The Cleric (`classes/cleric.yaml`, 573 lines), cut to its first table rows and two features:

```yaml
id: cleric
kind: class
name: Cleric
source: srd-5.2.1
pages: [36, 37, 38, 39, 40]
hit_die: 8
primary_ability:
- wis
saves:
- wis
- cha
proficiencies:
  armour:
  - light
  - medium
  - shield
  weapons:
  - simple
  skills:
    choose: 2
    from:
    - history
    - insight
    - medicine
    - persuasion
    - religion
starting_equipment:
- id: A
  items:
  - chain-shirt
  - shield
  - mace
  - holy-symbol
  - priests-pack
  gp: 7
- id: B
  gp: 110
spellcasting:
  ability: wis
  list: cleric
  focus: Holy Symbol
  prepares: long_rest
subclass_level: 3
text:
- table:
    caption: Core Cleric Traits
    columns:
    - ''
    - ''
    rows:
    - [Primary Ability, Wisdom]
    - [Hit Point Die, D8 per Cleric level]
    - [Saving Throw Proficiencies, Wisdom and Charisma]
    - [Skill Proficiencies, 'Choose 2: History, Insight, Medicine, Persuasion, or Religion']
    - [Weapon Proficiencies, Simple weapons]
    - [Armor Training, Light and Medium armor and Shields]
    - [Starting Equipment, 'Choose A or B: (A) Chain Shirt, Shield, Mace, Holy Symbol, Priest’s Pack, and 7 GP; or (B) 110 GP']
- '**Becoming a Cleric …**'
- …
table_columns:
- key: channel_divinity
  label: Channel Divinity
- key: cantrips
  label: Cantrips
- key: prepared
  label: Prepared Spells
table:
- level: 1
  pb: 2
  features: [spellcasting, divine-order]
  channel_divinity: null
  cantrips: 3
  prepared: 4
  slots:
    1: 2
- level: 2
  pb: 2
  features: [channel-divinity]
  channel_divinity: 2
  cantrips: 3
  prepared: 5
  slots:
    1: 3
- level: 3
  pb: 2
  features: [cleric-subclass]
  channel_divinity: 2
  cantrips: 3
  prepared: 6
  slots:
    1: 4
    2: 2
- level: 4
  pb: 2
  features: [ability-score-improvement]
  channel_divinity: 2
  cantrips: 4
  prepared: 7
  slots:
    1: 4
    2: 3
- … (levels 5-20)
features:
- id: divine-order
  name: Divine Order
  level: 1
  text:
  - You have dedicated yourself to one of the following sacred roles of your choice.
  choices:
  - id: divine-order
    choose: 1
    options:
    - id: protector
      name: Protector
      text:
      - '**Protector.** Trained for battle, you gain proficiency with Martial weapons and training with Heavy armor.'
      grants:
        proficiencies:
          armour:
          - heavy
          weapons:
          - martial
    - id: thaumaturge
      name: Thaumaturge
      text:
      - '**Thaumaturge.** You know one extra cantrip from the Cleric spell list. In addition, your mystical connection to the divine gives you a bonus to your Intelligence (Arcana or Religion) checks. The bonus equals your Wisdom modifier (minimum of +1).'
      grants:
        cantrips:
        - choose: 1
          from:
          - guidance
          - light
          - mending
          - resistance
          - sacred-flame
          - spare-the-dying
          - thaumaturgy
- id: channel-divinity
  name: Channel Divinity
  level: 2
  text:
  - 'You can channel divine energy directly from the Outer Planes to fuel magical effects. You start with two such effects: Divine Spark and Turn Undead, each of which is described below. Each time you use this class’s Channel Divinity, choose which Channel Divinity effect from this class to create. You gain additional effect options at higher Cleric levels.'
  - You can use this class’s Channel Divinity twice. You regain one of its expended uses when you finish a Short Rest, and you regain all expended uses when you finish a Long Rest. You gain additional uses when you reach certain Cleric levels, as shown in the Channel Divinity column of the Cleric Features table.
  - If a Channel Divinity effect requires a saving throw, the DC equals the spell save DC from this class’s Spellcasting feature.
  - '**Divine Spark.** As a Magic action, you point your Holy Symbol at another creature you can see within 30 feet of yourself and focus divine energy at it. Roll 1d8 and add your Wisdom modifier. You either restore Hit Points to the creature equal to that total or force the creature to make a Constitution saving throw. On a failed save, the creature takes Necrotic or Radiant damage (your choice) equal to that total. On a successful save, the creature takes half as much damage (round down).'
  - You roll an additional d8 when you reach Cleric levels 7 (2d8), 13 (3d8), and 18 (4d8).
  - '**Turn Undead.** As a Magic action, you present your Holy Symbol and censure Undead creatures. Each Undead of your choice within 30 feet of you must make a Wisdom saving throw. If the creature fails its save, it has the Frightened and Incapacitated conditions for 1 minute. For that duration, it tries to move as far from you as it can on its turns. This effect ends early on the creature if it takes any damage, if you have the Incapacitated condition, or if you die.'
  uses:
    from_table: channel_divinity
    recharge: long
    regain: one expended use when you finish a Short Rest
- … (spellcasting, cleric-subclass, ability-score-improvement, sear-undead, blessed-strikes, divine-intervention, improved-blessed-strikes, epic-boon, greater-divine-intervention)
spell_list:
  0:
  - guidance
  - light
  - mending
  - resistance
  - sacred-flame
  - spare-the-dying
  - thaumaturgy
  1:
  - …
```

### subclass

`parent` (a class id), `text` (its tagline and introduction), `features` (same shape as a
class's), `always_prepared` (`{class level: [spell ids]}`, from its spells table; the table also
stays in the feature's text).

```yaml
id: life-domain
kind: subclass
name: Life Domain
source: srd-5.2.1
page: 40
parent: cleric
text:
- '*Soothe the Hurts of the World*'
- The Life Domain focuses on the positive energy that helps sustain all life in the multiverse. Clerics who tap into this domain are masters of healing, using that life force to cure many hurts.
- Existence itself relies on the positive energy associated with this domain, so a Cleric of almost any religious tradition might choose it. This domain is particularly associated with agricultural deities, gods of healing or endurance, and gods of home and community. Religious orders of healing also seek the magic of this domain.
features:
- id: disciple-of-life
  name: Disciple of Life
  level: 3
  text:
  - When a spell you cast with a spell slot restores Hit Points to a creature, that creature regains additional Hit Points on the turn you cast the spell. The additional Hit Points equal 2 plus the spell slot’s level.
- id: life-domain-spells
  name: Life Domain Spells
  level: 3
  text:
  - Your connection to this divine domain ensures you always have certain spells ready. When you reach a Cleric level specified in the Life Domain Spells table, you thereafter always have the listed spells prepared.
  - table:
      caption: Life Domain Spells
      columns:
      - Cleric Level
      - Prepared Spells
      rows:
      - ['3', 'Aid, Bless, Cure Wounds, Lesser Restoration']
      - ['5', 'Mass Healing Word, Revivify']
      - ['7', 'Aura of Life, Death Ward']
      - ['9', 'Greater Restoration, Mass Cure Wounds']
- id: preserve-life
  name: Preserve Life
  level: 3
  text:
  - As a Magic action, you present your Holy Symbol and expend a use of your Channel Divinity to evoke healing energy that can restore a number of Hit Points equal to five times your Cleric level. Choose Bloodied creatures within 30 feet of yourself (which can include you), and divide those Hit Points among them. This feature can restore a creature to no more than half its Hit Point maximum.
- id: blessed-healer
  name: Blessed Healer
  level: 6
  text:
  - The healing spells you cast on others heal you as well. Immediately after you cast a spell with a spell slot that restores Hit Points to one or more creatures other than yourself, you regain Hit Points equal to 2 plus the spell slot’s level.
- id: supreme-healing
  name: Supreme Healing
  level: 17
  text:
  - When you would normally roll one or more dice to restore Hit Points to a creature with a spell or Channel Divinity, don’t roll those dice for the healing; instead use the highest number possible for each die. For example, instead of restoring 2d6 Hit Points to a creature with a spell, you restore 12.
always_prepared:
  3:
  - aid
  - bless
  - cure-wounds
  - lesser-restoration
  5:
  - mass-healing-word
  - revivify
  7:
  - aura-of-life
  - death-ward
  9:
  - greater-restoration
  - mass-cure-wounds
```

### armour

`category` (`light | medium | heavy | shield`), `base_ac` (a shield: `ac_bonus` instead),
`dex_cap` (absent = the full Dex modifier, light; `2` medium; `0` heavy: Dex not added),
`str_req`, `stealth_disadvantage`, `weight_lb`, `cost_gp`, `don_doff` (the category row's words).
`equipment/armour.yaml` holds every row of the Armor table.

```yaml
id: chain-mail
kind: armour
name: Chain Mail
source: srd-5.2.1
page: 92
category: heavy
base_ac: 16
dex_cap: 0
str_req: 13
stealth_disadvantage: true
weight_lb: 55
cost_gp: 75
don_doff: 10 Minutes to Don and 5 Minutes to Doff
```

### weapon

`category` (`simple | martial`), `weapon_kind` (`melee | ranged`; not `kind`, which every entry
uses for its own kind), `damage: {dice, type}`, `versatile` (dice), `properties` (names, in
print order), `range: {normal, long}` (Thrown / Ammunition), `ammunition`, `mastery`,
`weight_lb` (null where the table shows "—"), `cost_gp` (SP and CP as fractions of a GP).
`equipment/weapons.yaml` holds every row of the Weapons table.

```yaml
id: longsword
kind: weapon
name: Longsword
source: srd-5.2.1
page: 91
category: martial
weapon_kind: melee
damage:
  dice: 1d8
  type: Slashing
versatile: 1d10
properties:
- Versatile
mastery: Sap
weight_lb: 3
cost_gp: 15
```

### gear and tool

Gear (`equipment/gear.yaml`: every row of the Adventuring Gear table and of the Ammunition,
Arcane Focuses, Druidic Focuses and Holy Symbols tables): `cost_gp`, `weight_lb` (null for "—"
or "Varies"; a group row like Arcane Focus has null cost and weight: "Varies"), `weight_note`
("full": Waterskin), `category` (a variant table's group: Ammunition, Arcane Focus, Druidic
Focus, Holy Symbol), `amount` and `storage` (ammunition), `text` (the item's description). A row
"X, Y" ("Lantern, Hooded") keeps its printed name and has the id of its natural order
(`hooded-lantern`), the form equipment lists and Craft lines use; a variant's id is prefixed
by its group (`arcane-focus-orb`, `holy-symbol-amulet`).

Tool (`equipment/tools.yaml`, every tool and every variant): `group` (`artisans_tools` |
`other`), `variant_of` (a variant, e.g. `lute` of `musical-instrument`, `dice` of `gaming-set`,
has its own cost and weight and the parent's ability and Utilize), `cost_gp`, `weight_lb`,
`ability`, `utilize` (the Utilize line, verbatim), `craft` (item ids, or `{group: text}` for a
group of items: "Any Melee weapon (except Club, Greatclub, Quarterstaff, and Whip)", in print
order).

Pack (`equipment/packs.yaml`): `cost_gp`, `weight_lb`, `contents` (item references, from "A
Burglar's Pack contains the following items: ...": "10 Candles" is `{id: candle, count: 10}`,
"7 flasks of Oil" `{id: oil, count: 7, note: flasks}`), `text`.

```yaml
id: healers-kit
kind: gear
name: Healer’s Kit
source: srd-5.2.1
pages: [95, 97]
cost_gp: 5
weight_lb: 3
text:
- A Healer’s Kit has ten uses. As a Utilize action, you can expend one of its uses to stabilize an Unconscious creature that has 0 Hit Points without needing to make a Wisdom (Medicine) check.
```

```yaml
id: herbalism-kit
kind: tool
name: Herbalism Kit
source: srd-5.2.1
page: 94
cost_gp: 5
weight_lb: 3
ability: int
utilize:
- Identify a plant (DC 10)
craft:
- antitoxin
- candle
- healers-kit
- potion-of-healing
```

### species

`creature_type`, `size` (`[Medium]` or `[Medium, Small]`), `height` (`{Medium: about 4–7 feet
tall}`, verbatim), `size_note` ("chosen when you select this species"), `speed`, `text` ("As a
Human, you have these special traits."), `traits` (features at level 1: a trait is a
bold-italic run-in paragraph and what follows it up to the next one: paragraphs, tables, bold
run-in options), `grants` (species-level: `senses: {darkvision: 60}`). A trait's choice is
options from its run-in paragraphs (Gnomish Lineage: Forest Gnome / Rock Gnome; Giant
Ancestry: the six giants) or from a table's rows (Draconic Ancestors: ten dragons, each
`grants.resistances: [its damage type]`; Elven Lineages / Fiendish Legacies: `always_prepared`
from the Level 3 / Level 5 columns, keyed by character level, and the level 1 benefit's
cantrip, resistance, darkvision or speed as `grants`). A table a trait chooses from belongs to
that trait's text, even where the PDF sets it next to another trait.

### background

`abilities` (the three Ability Scores), `feat` (a feat id) and `feat_choice` (Magic Initiate
(Cleric): `cleric`, one of the feat's `choice_values`), `grants.proficiencies.skills` and
`.tools` (an id, or `{choose: 1, from: [the Gaming Set variants]}`), `equipment` (options A /
B of item references, as a class's starting equipment), `grants.asi` (a 2024 background: the
points form over its three Ability Scores; the converter checks they're the Ability Scores
line), `text` (the description).

### feat

`category` (`origin | general | fighting_style | epic_boon`, from the italic line "General Feat
(Prerequisite: Level 4+)"), `prerequisite` (verbatim), `repeatable` (the feat has a
"Repeatable." paragraph), `choice_values` (what a background's `feat_choice` may name: Magic
Initiate's `cleric`, `druid`, `wizard`), `grants`, `choices` (feature choices), `text`. Plain
grants and choices only; anything conditional stays text. In the SRD: Ability Score Improvement
and Grappler (`asi`), the seven Epic Boons (`asi`, `max_score: 30`), Skilled (`{id:
proficiencies, choose: 3, from_skills: all, from_tools: all}`), Magic Initiate (`spell-list`:
one of its `choice_values`, which a background's `feat_choice` answers; two `cantrips` and a level
1 `spell` from that list; the spellcasting `ability`). The fighting style feats, Alert and Savage
Attacker have none.

### condition

The common fields: the Rules Glossary's "<Name> [Condition]" entries (15).

### language

The Standard Languages and Rare Languages tables (Character Creation, p. 20; 10 + 9 rows):
`rarity` (`standard | rare`), `roll` (the standard table's 1d12 cell, `3–4`; none for Common's
"—"), `text` (Primordial: the table's footnote about its dialects, without the `*`). Round trip:
each standard language's `[roll, name]` is a row of the PDF table, each rare language's name (with
`*` where it has the footnote) a cell of the rare table.

### rule

A rule of play the generated sections explain (Phase 3b): the common fields plus `tag`, the
bracketed word of a Rules Glossary heading ("Attack [Action]": name `Attack`, tag `Action`). 25
entries, verbatim: the glossary's Action, Bonus Action, Reaction, the twelve actions (Attack,
Dash, Disengage, Dodge, Help, Hide, Influence, Magic, Ready, Search, Study, Utilize), Opportunity
Attacks, Unarmed Strike, Concentration, Bloodied, Temporary Hit Points, Death Saving Throw, Hit
Point Dice, Short Rest and Long Rest (pp. 176-191), and the Spellcasting chapter's "One Spell with a
Spell Slot per Turn" (p. 105). Round trip: the name (with ` [tag]`) is a 12 pt heading on the
cited page. The grounding pack's static layer carries all of them, with the conditions.

### monster

Reserved: common fields only (summoned creatures' stat blocks stay in their spells' text).

## Where the data comes from, and how it is checked

`tools/convert_srd` converts the PDF (its README explains the column-aware extraction);
hand structure (choices, uses, grants, the spellcasting block, table column keys, option lists)
lives in its `overlays/` (one per class, subclass, species and feat that needs it), and the
converter reproduces the committed files exactly (`main --check`, a test). `tools/check_srd`:

- **verbatim**: every paragraph appears in the PDF text of its cited page(s), after normalising
  whitespace, end-of-line hyphens, closed-up em dashes, quotes and ligatures (a paragraph that
  runs on past a full-width table or a sidebar box is matched with those left out; a paragraph
  that is one bold run, a heading, ignores case: small capitals);
- **round trips**: rendered from the fields, these equal the PDF exactly: each spell's level line
  and stat lines; each class table (full casters, half casters, Pact Magic, the table's notes)
  and each class's starting equipment (from its item references); the language tables;
  always-prepared tables
  (subclasses and options, e.g. Circle of the Land's land types); background and species stat
  lines; feat category lines; every armour / weapon / gear / ammunition / focus / pack row; pack
  contents; tool lines (with their variants);
- **exceptions** (`tools/check_srd/exceptions.yaml`): each with a reason and its page(s); one
  exception can cover several entries (`entries: {kind:id: page}`) and excuse a label with
  `replace: [ours, pdf]`. Two: the "Component:" label in 12 spells, and Protection from Evil and
  Good's "Concentration up to" without the comma (p. 157);
- **table cells** in `text` (captions, column labels, cells) are verbatim too: each is a cell the
  extractor found in a table on its pages, or appears in their text;
- **oracles**: diffs against Open5e's `srd-2024` (`oracle.py`: spells and classes) and The DM's
  Toolkit's `/api/2024` (`oracle_dmstoolkit.py`: spells and classes, every class column by its
  label). Their data is only checked against, never copied; raw JSON is cached in
  `.cache/oracles/`. Every difference gets the PDF's line and a verdict: on all 339 spells and 12
  classes, the PDF agrees with ours each time;
- **spot check**: `spotcheck.py` draws 25 entries (fixed seed, every kind) with the fields to
  check against the PDF by hand. Phase 2's was done by Claude in the planning chat with an
  independent extractor (poppler's `pdftotext`): 25 / 25 pass ([spot-check-phase2.md](spot-check-phase2.md)).

## The private layer

`dnd-app-resources/private/rules/` (read by path, never committed, quoted in tests or docs, or
copied into entry text) holds stubs for the book content the party's characters use: structured
fields from the rules, `text` in Sahib's own words (no `{{ }}` templates: "your proficiency
bonus"), `verified: memory` until checked. One folder per source (`phb-2024/`, `phb-2014/`,
`vrgr/`, `ftod/`); a 2014 background has no ability scores or feat, and may have `features`.
Homebrew belongs to its campaign layer (source `homebrew-sallow`, unpaged: `ref` instead of a page).

**`verified: book`** is set by `tools/check_private` (local only), for the `phb-2024` stubs: it
finds each stub's entry in the 2024 Player's Handbook PDF (`private/books/`, read-only), compares
the structured fields only (spells: level, school, classes, casting time, range, components,
duration, concentration, ritual; species: creature type, size, speed, darkvision, resistances;
backgrounds: ability scores, feat, skills, tool, equipment; feats: category, prerequisite,
repeatable), and where every field matches sets `verified: book` and `page` (the PDF page index).
The book copy's text layer is OCR-like; a field it misreads can be checked on the page image and
recorded in the private `phb-2024/_confirmed.yaml` (entry, field, value, page, how), which the
report lists as "confirmed by eye". Differences are reported as field, our value, the book's value
and the page, never the book's words. The PHB's sha256 and page count are recorded in
`private/rules/phb-2024/_dataset.yaml` (private). 2014-source stubs have no book here and stay
`verified: memory`.

### Page basis

What a private source's `page` numbers count is set by `<private layer>/<source>/_dataset.yaml`
(`PrivateDataset` in models.py; private, never committed):

| `page_basis` | Pages are | Fields | Here |
|---|---|---|---|
| `pdf_index` | the PDF page index (1-based) of the copy named, like the SRD's | `page_offset` (required: printed page = index - offset), `pdf`, `pdf_sha256`, `pdf_pages` | `phb-2024`: offset 3 (tools/check_private writes the file) |
| `printed` | the book's printed page numbers (no PDF copy here) | none of the PDF fields; `checked_by` and `checked_on` (together) once a person has checked entries against the printed book | `phb-2014`; `vrgr`, `ftod`, `xge` (checked in print, 3c) |

`rules validate` (every load) enforces it: a `verified: book` entry needs its source's
`_dataset.yaml`, either `page_basis: pdf_index` (its pages inside `pdf_pages`) or `page_basis:
printed` with `checked_by` / `checked_on` (3c: the owner compared the entry with his printed copy;
the entries he didn't check stay `verified: memory`); a source on `printed` pages without
`checked_by` may only have `verified: memory` entries. `checked_by` is refused on `pdf_index` (a PDF
copy is checked by tools/check_private). A `_dataset.yaml` names a private source, once per layer.
A `verified: memory` entry from a source without a `_dataset.yaml` is accepted. A `verified: memory`
entry that a character's pack uses holds that character's playbook and sections (D21; GENERATION.md,
"The playbook gate").

## Name resolution

`validate` matches character.yaml names (`classes[].class`, `classes[].subclass`, `species`,
`background`, `feats[].name`, `spellcasting.cantrips[]` / `spells[].name`) to entries of that kind
by name, ignoring case and curly quotes. A name that matches nothing is a warning, not an error.
`check-library` matches each library card to an entry by its `rules_id` (see "Common fields"),
else by name (a feature card by its file's `source`: a class, subclass or species), and compares
spell cards (level, school, casting time, range, duration, components, concentration, ritual;
"30 ft" = 30 feet, "Bonus action" = bonus_action, "Up to 1 minute" = 1 minute) and class /
subclass feature cards (level); a card naming a whole entry (a feat, a background) has nothing
more to compare. It never changes the library.

# Character data format (Phase 1)

The engine builds three PDFs from a **character folder**. This is the format the claude.ai skill
already uses, kept as is for Phase 1. Phase 1b replaces the executable `v2.py` / `guide.py` with a
non-executable format (see `SCOPE.md`).

## Character folder

| File | Holds | Built into |
|---|---|---|
| `character.yaml` | Identity and every number the others are computed from (single source of truth) | all three |
| `official.yaml` | Text boxes, weapon rows and font sizes for the official sheet | official sheet |
| `v2.py` (+ `v2_2.py`, ...) | Content of the readable sheet: a Python script using `v2_lib` | v2 sheet |
| `guide.py` (+ `guide_2.py`, ...) | Content of the guide: a Python script using `guide_lib` | guide |
| `build_notes.md` | Decisions, corrections, DM rulings, open questions (not read by the engine) | - |
| `edited_sheet.pdf` | Optional: the player's hand-edited official sheet; filled on top of, so their edits survive | official sheet |
| `played_v2.pdf` | Optional: the v2 the player filled in at the table; its typed/ticked values carry over | v2 sheet |
| `library/` | Optional: the character's own spells / features / guide sections | v2, guide |

A document is built only if its source file exists (`official.yaml`, `v2.py`, `guide.py`).
The engine never writes to the character folder.

Every file that goes into a Claude project (everything above except the PDFs) should stay under
**40 KB**; the build warns (`CharacterFileSizeWarning`) when one isn't.

## What the engine is given

`build_documents(folder, out_dir, docs=None, library_dirs=(), campaign_dirs=(), template=None,
carry_from=None, reset_play=False)`, or the CLI equivalent:

```bash
dnd-doc-builder render <folder> --out <dir> --library <dir> --campaigns <dir> [--template <pdf>]
```

- **Library folders** (in order, later wins), then the campaign's `library/`, then the character's
  own `library/`. A library folder holds `spells*.yaml`, `features/*.yaml` and `guide/*.py`
  (guide section modules that content can `import` by name).
- **Campaign folders**: the first one holding `<campaign>/campaign.yaml`, where `<campaign>` is
  `campaign:` in `character.yaml`.
- **Template**: the official sheet to fill. Default: the folder's `edited_sheet.pdf`, else the blank
  sheet from the resources folder.

No rules content ships with the engine yet (SRD 5.2.1 data arrives in Phase 2).

## character.yaml

- **Required**: `name`, `classes` (list of `{class, subclass?, level, hit_die, order?}`),
  `abilities` (`str dex con int wis cha`), `save_proficiencies`, `ac: {value, sub?, note?}`.
- **Usual**: `short_name`, `player`, `campaign`, `rules`, `species`, `background`, `alignment`, `xp`,
  `faction`, `class_line`, `skill_proficiencies` (`Skill: source`, in print order), `expertise`,
  `extra_skills` (`{name, ability, proficient, note}`), `skill_notes`, `speed`, `feats`,
  `proficiencies`, `money` (`cp sp ep gp pp`), `details` (`age height weight eyes hair skin`),
  `weapons`.
- **Overrides**: `hp_max` (only if HP was rolled), `hp_bonus_per_level`, `initiative_bonus`,
  `footer_class`, `vars` (extra names for `{{ }}` templates).
- **`spellcasting`** (omit for non-casters): `class`, `subclass_label`, `ability`,
  `prepared_count`, `slots` (`{level: count}`), `cantrips` and `spells` (lists of
  `{name, level, domain?, ritual?, always?, source?, sheet_label?, new?}`, in sheet order). Every
  listed spell must exist in a spell library.

**Derived, never typed**: modifiers, saves, skill bonuses, passives, proficiency bonus, spell DC
and attack, Hit Dice, fixed-average HP, initiative, carrying capacity (see `common.Character`).

## official.yaml

`weapon_rows` (up to three `{name, bonus, damage}`), `passive_skill`, `sizes` (font size per long
text box; text is pre-wrapped and a fit report flags OVERFLOW), and `fields` (sheet field name:
text). Any string can use `{{ }}` templates.

## v2.py and guide.py

Plain Python run with two names defined: `ch` (the `Character`) and `OUT` (the output path).
`from v2_lib import *` / `from guide_lib import *` give the layout helpers; the script builds a
`story` list and ends with `build(ch, story, OUT)` / `build_guide(story, OUT, ...)`. Elias's files
are the reference.

**Multi-part files**: a guide or v2 too big for one file is split into `guide.py`, `guide_2.py`,
`guide_3.py`, ... The first file ends with a loader block that runs its parts, in order, in its own
namespace (copy it from the end of Elias's `guide.py`). The engine runs only the first file and
fails the build if a part next to it isn't named in it (`parts.MissingPartError`).

## `{{ }}` templates

Plain Python expressions over: `pb`, `level`, `mod.*`, `score.*`, `save.*`, `dc`, `atk`,
`cast_mod`, `cast_name`, `name`, `short`, `hp`, `<class>_level` (e.g. `cleric_level`),
`prepared`, `domain_spells_b`, `divine_spark_dice`, `species`, `skill('Name')`,
`skill_line('Name')`, the helpers `sgn half max min floor ceil`, and anything in `vars:`.
Example: `DC {{8 + pb + mod.cha}}`.

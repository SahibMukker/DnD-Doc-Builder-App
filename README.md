# dnd-doc-builder

Generates three documents for a 5E-compatible D&D character, and keeps them accurate as the
character levels up or changes gear, spells or buffs, without losing what the player typed in:

1. The filled official character sheet.
2. A readable "v2" sheet with fillable trackers.
3. A long, personalised "Playing <name>" guide.

Status: early development. Phases 1 (engine) and 1b (content format) are done: the
`dnd_doc_builder` package builds the reference character from YAML content, identical to his
approved documents, checked automatically, and never runs code from a character folder. Phase 2
(rules data: the whole SRD 5.2.1 as structured data, and a private layer for book content and
homebrew) is done. Phase 3a (characters from rules: a character schema, a resolver, creating
and levelling up characters with diff + confirm, generic base layouts, generated sections that
hand edits lock) is done; 3b (Claude-written text) is next. Scope and phases:
[docs/SCOPE.md](docs/SCOPE.md). Character folder format: [docs/DATA_FORMAT.md](docs/DATA_FORMAT.md).
Rules data format: [docs/RULES_FORMAT.md](docs/RULES_FORMAT.md).

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[test]"
.venv/Scripts/python.exe -m pytest                 # or: -m "not slow" for a quick run
.venv/Scripts/dnd-doc-builder validate <character folder> --library <dir> --campaigns <dir>
.venv/Scripts/dnd-doc-builder render <character folder> --out out --library <dir> --campaigns <dir>
```

## Characters from rules

character.yaml records a character's choices (`build` as rules_ids, ability score method and
increases, `choices` by key); the resolver works out the rest from the rules data. Format:
[docs/DATA_FORMAT.md](docs/DATA_FORMAT.md); schema: [docs/character.schema.json](docs/character.schema.json).

```bash
.venv/Scripts/dnd-doc-builder characters resolve <slug or folder> [--private [DIR]] [--campaigns DIR] [--level N] [--format yaml]
.venv/Scripts/dnd-doc-builder characters choices <slug or folder> [--level N]        # the whole choice catalogue
.venv/Scripts/dnd-doc-builder characters new <slug> --answers <file> [--out DIR]     # a folder on the base layouts
.venv/Scripts/dnd-doc-builder characters level-up <slug> --to N [--answers <file>] [--apply] [--yes]
.venv/Scripts/dnd-doc-builder characters schema --out docs/character.schema.json
.venv/Scripts/dnd-doc-builder content status <slug or folder>                        # hand-written / current / stale / locked
.venv/Scripts/dnd-doc-builder render <folder> --out out ... [--private DIR] [--draft]  # base layouts: placeholders with --draft
```

## Rules data

SRD 5.2.1 as structured YAML in `src/dnd_doc_builder/rules/data/srd-5.2.1/`, converted from the
PDF by `tools/convert_srd` and checked by `tools/check_srd`: every paragraph is verbatim from its
cited page (table cells included), and every stat line and table row round-trips exactly to
the PDF. Each entry carries its source, edition and page. The data: 12 classes and their 12
subclasses, 9 species, 4 backgrounds, 17 feats, 339 spells, 15 conditions, and every row of the
equipment tables in scope (38 weapons, 13 armour, 91 gear, 39 tools, 7 packs). `rules validate`
also checks every cross-reference (spell lists both ways, items, feats, parents). Two SRD
datasets (Open5e, The DM's Toolkit) are used only as oracles to check against; a 25-entry spot
check against the PDF passes ([docs/spot-check-phase2.md](docs/spot-check-phase2.md)). Book
content and homebrew go in a private layer in the same format (never committed).

```bash
.venv/Scripts/dnd-doc-builder rules validate [--private <dir>] [--campaign <dir>]
.venv/Scripts/dnd-doc-builder rules show spell bless
.venv/Scripts/dnd-doc-builder rules search "holy symbol"
.venv/Scripts/dnd-doc-builder check-library <library folder>      # library cards vs the rules data (rules_id, else name)
.venv/Scripts/python.exe -m pip install -e ".[tools]"             # the converter's dependency (pdfplumber)
.venv/Scripts/python.exe -m tools.convert_srd.main --check        # the converter reproduces the data
.venv/Scripts/python.exe -m tools.check_srd.run                   # verbatim check + round trips
.venv/Scripts/python.exe -m tools.check_srd.oracle_dmstoolkit     # oracle diffs (also: tools.check_srd.oracle)
```

## Claude-written texts

Library cards, library guide sections and each character's guide and v2 sections are written by
Claude at build time, grounded in the rules data, checked by seven validators, recorded and then
rendered offline like hand-written content. A character's **playbook** (its tactical decisions) is
written first, and every section follows it. Hand edits win: an edited text is locked. Details,
caps and the consent register: [docs/GENERATION.md](docs/GENERATION.md). The key goes in `.env`
(`ANTHROPIC_API_KEY`), which is never committed; the `claude` extra installs the SDK.

```bash
.venv/Scripts/python.exe -m pip install -e ".[claude]"
.venv/Scripts/dnd-doc-builder claude check                         # one tiny live call
.venv/Scripts/dnd-doc-builder claude card <rules_id> [--write] [--note TEXT]
.venv/Scripts/dnd-doc-builder claude library-guide <rules_id> [--write]
.venv/Scripts/dnd-doc-builder claude playbook <slug> [--write] [--note TEXT]
.venv/Scripts/dnd-doc-builder claude guide <slug> [--section SLOT] [--write] [--note TEXT]
.venv/Scripts/dnd-doc-builder claude guide <slug> --consistency    # V7: the sections against each other and the playbook
.venv/Scripts/dnd-doc-builder claude thin <slug | rules_id>        # entries too thin to ground advice on
.venv/Scripts/dnd-doc-builder claude pack <slug | rules_id>        # what a call would send (no call)
.venv/Scripts/dnd-doc-builder claude spend --by task               # the ledger
.venv/Scripts/dnd-doc-builder content status <slug> --notes        # current / stale / locked, and the notes
```

## Content and licensing

The only rules content built into this project is the System Reference Document 5.2.1. Book
content, homebrew and campaign material are added privately by each user and are never included
in this repository. See [LICENSE-SRD](LICENSE-SRD).

This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Fonts: Carlito and Caladea, licensed under the SIL Open Font License (licence files ship with the
fonts).

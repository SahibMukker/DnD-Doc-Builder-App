# dnd-doc-builder

Generates three documents for a 5E-compatible D&D character, and keeps them accurate as the
character levels up or changes gear, spells or buffs, without losing what the player typed in:

1. The filled official character sheet.
2. A readable "v2" sheet with fillable trackers.
3. A long, personalised "Playing <name>" guide.

Status: early development. Phases 1 (engine) and 1b (content format) are done: the
`dnd_doc_builder` package builds the reference character from YAML content, identical to his
approved documents, checked automatically, and never runs code from a character folder. Phase 2a
(rules data foundation) is done; 2b converts the rest of the SRD. Scope and phases:
[docs/SCOPE.md](docs/SCOPE.md). Character folder format: [docs/DATA_FORMAT.md](docs/DATA_FORMAT.md).
Rules data format: [docs/RULES_FORMAT.md](docs/RULES_FORMAT.md).

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[test]"
.venv/Scripts/python.exe -m pytest                 # or: -m "not slow" for a quick run
.venv/Scripts/dnd-doc-builder validate <character folder> --library <dir> --campaigns <dir>
.venv/Scripts/dnd-doc-builder render <character folder> --out out --library <dir> --campaigns <dir>
```

## Rules data

SRD 5.2.1 as structured YAML in `src/dnd_doc_builder/rules/data/srd-5.2.1/`, converted from the
PDF by `tools/convert_srd` and checked by `tools/check_srd`: every paragraph is verbatim from its
cited page, and every spell's stat lines and every table row round-trip exactly to the PDF. Each
entry carries its source, edition and page. So far: the Cleric, the Life Domain, 14 spells, every
row of the Armor and Weapons tables, and two items of gear; the rest of the SRD comes in Phase 2b.
Book content and homebrew go in a private layer in the same format (never committed).

```bash
.venv/Scripts/dnd-doc-builder rules validate [--private <dir>]
.venv/Scripts/dnd-doc-builder rules show spell bless
.venv/Scripts/dnd-doc-builder rules search "holy symbol"
.venv/Scripts/dnd-doc-builder check-library <library folder>      # library cards vs the SRD data
.venv/Scripts/python.exe -m pip install -e ".[tools]"             # the converter's dependency (pdfplumber)
.venv/Scripts/python.exe -m tools.check_srd.run                   # verbatim check + round trips
```

## Content and licensing

The only rules content built into this project is the System Reference Document 5.2.1. Book
content, homebrew and campaign material are added privately by each user and are never included
in this repository. See [LICENSE-SRD](LICENSE-SRD).

This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Fonts: Carlito and Caladea, licensed under the SIL Open Font License (licence files ship with the
fonts).

# dnd-doc-builder

Generates three documents for a 5E-compatible D&D character, and keeps them accurate as the
character levels up or changes gear, spells or buffs, without losing what the player typed in:

1. The filled official character sheet.
2. A readable "v2" sheet with fillable trackers.
3. A long, personalised "Playing <name>" guide.

Status: early development. Phases 1 (engine) and 1b (content format) are done: the
`dnd_doc_builder` package builds the reference character from YAML content, identical to his
approved documents, checked automatically, and never runs code from a character folder. Scope and
phases: [docs/SCOPE.md](docs/SCOPE.md). Character folder format: [docs/DATA_FORMAT.md](docs/DATA_FORMAT.md).

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[test]"
.venv/Scripts/python.exe -m pytest                 # or: -m "not slow" for a quick run
.venv/Scripts/dnd-doc-builder validate <character folder> --library <dir> --campaigns <dir>
.venv/Scripts/dnd-doc-builder render <character folder> --out out --library <dir> --campaigns <dir>
```

## Content and licensing

The only rules content built into this project is the System Reference Document 5.2.1. Book
content, homebrew and campaign material are added privately by each user and are never included
in this repository. See [LICENSE-SRD](LICENSE-SRD).

This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Fonts: Carlito and Caladea, licensed under the SIL Open Font License (licence files ship with the
fonts).

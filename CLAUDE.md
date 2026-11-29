# CLAUDE.md: dnd-doc-builder

## Project overview
Generates three documents for a D&D 5E character and keeps them accurate across updates while
preserving the player's own information:
1. The filled official 5E character sheet.
2. A readable "v2" sheet with fillable trackers.
3. A long "Playing <name>" how-to-play guide.

Built-in rules content is SRD 5.2.1 only (CC-BY-4.0, attributed). Book content, homebrew and
campaign lore are private, added by the user, never shipped or committed.
Full v1 scope and phases: `docs/SCOPE.md`. **Phase 1 (Engine)** (merged Nov 18 2026) and
**Phase 1b (Content format)** (merged Nov 19 2026) are done: Elias builds from YAML content,
identical to his approved PDFs, checked automatically, and the engine never runs code from a
character folder. **Phase 2 (Rules data)** is done (merged Nov 22 2026): 2a built the format,
the converter and its checks; 2b converted the whole SRD 5.2.1 (12 classes, 12
subclasses, 9 species, 4 backgrounds, 17 feats, 339 spells, 15 conditions, the equipment tables),
added cross-reference checks, `rules_id` on library cards, the fixture's rules layer and the
private layer (book stubs checked against the PHB by `tools/check_private`). Spot check: 25 / 25
(docs/spot-check-phase2.md).
**Phase 3b done; 3c (import the two other party characters) in progress.** Phase 3a (characters from
rules; merged Nov 23 2026, `d3d40dc`) built the
character.yaml model and schema (`build` as rules_ids, ability method / base / increases,
`choices` by key, `rulings`, `companions`), the resolver (features, grants, spellcasting, open
choices, conflicts, rulings needed, edition notes), `characters new` from an answers file, the
base layouts (`extends: base`, named slots, --draft placeholders), generated sections with hashes
and locks (`content status`), and `characters level-up` with diff + confirm. Elias and the fixture
are migrated (his documents unchanged). Step 0 added the resolver's rules data: ASI / Epic Boon /
Expertise / Weapon Mastery choices, SRD feat grants and choices, the language tables; step 8 the
page basis of private sources. Open: Elias's Celestial is recorded `by: player` until the DM rules.
Phase 3b (the Claude layer; branch `phase-3b-claude`, not merged until reviewed) added the
Claude API client (ledger, caps, consent guard, record / replay), the layered grounding pack,
validators V1-V7, the style guide (v4), 31 library cards and 6 library guide sections, the
playbook (D16) and the guide writer; Wren's playbook and twelve sections are generated and
committed, and Elias had a dry run. `docs/GENERATION.md` describes all of it. **Phase 3c** (in
progress, branch `phase-3c-import`): the importer for the two other party characters' PDFs
(`importer/`: form readers, the D17 page gate and its receipts, the D18 area schemas, the review
sheet, corrections and `--accept`), the write guard, player notes, partial choice answers, their
cards, and the playbook gate (D21: `generation/readiness.py`, `claude ready`). 3c finishes with one of
the two imported characters; the other moves to a follow-up once his player has settled his character
(his import and data stay as they are). Phase cap $25 (raised 2026-11-29), $2 per run, and a run that
would leave under $1 of the phase doesn't start.

## Repo layout
```
dnd-doc-builder/
  CLAUDE.md            this file
  README.md            overview + SRD 5.2.1 attribution
  LICENSE-SRD          CC-BY-4.0 attribution statement for the SRD content
  pyproject.toml       package metadata, pinned dependencies, `dnd-doc-builder` CLI, pytest markers
  docs/SCOPE.md        one-page v1 scope, phases, done-when tests
  docs/DATA_FORMAT.md  the character folder format (YAML, content blocks, Markdown-lite, templates)
  docs/content.schema.json  JSON Schema of the blocks (generated: `dnd-doc-builder schema`; a test keeps it current)
  docs/RULES_FORMAT.md the rules data format (sources, layers, every kind, the checks)
  docs/rules.schema.json    JSON Schema of the rules data (`dnd-doc-builder rules schema`; a test keeps it current)
  docs/character.schema.json JSON Schema of character.yaml (`dnd-doc-builder characters schema`; a test keeps it current)
  src/dnd_doc_builder/ the engine
    render.py          build_documents(): builds the three documents; refuses Python content
    common.py          Character: loads character.yaml, derives every number; safe {{ }} evaluator
    content_yaml.py    safe YAML loader (no anchors/aliases/merge/duplicates, 256 KB cap) + canonical writer
    blocks.py          pydantic schema of every v2 / guide block, _doc.yaml, library guide sections
    content_render.py  YAML blocks -> v2_lib / guide_lib calls (Story with block spans)
    include.py         include blocks: library guide sections with slots
    markdown_lite.py   Markdown-lite -> ReportLab markup; the two markup allowlists (GuardedParagraph)
    validate.py        `dnd-doc-builder validate`: every check, no PDF
    schema.py          the JSON Schema
    fill_official.py   fills the official sheet (pypdf), --diff against an edited sheet
    v2_lib.py          layout kit for the v2 sheet
    guide_lib.py       layout kit for the guide (story state per build: build_state())
    carry_over.py      copies play state from the player's filled-in v2
    check_math.py      derived numbers, AC / HP / Hit Dice checks, stale-number scan of the PDFs (pypdf)
    limits.py          40 KB warning for character data files
    paths.py           fonts, field map, resources folder, blank sheet
    cli.py             `dnd-doc-builder render | fill-official | carry-over | check-math | validate | schema | format | rules | check-library | characters | content | claude`
    characters/        Phase 3a: models.py (character.yaml, choice keys), check.py (build / abilities checks),
                       resolve.py (the resolver), create.py (`characters new`), layouts.py (base layouts,
                       data-driven blocks, missing pieces), sections.py (generated sections: hashes, locks,
                       status), levelup.py (`characters level-up`), cli.py
    layouts/base/      the base layouts (package data): v2/, guide/ (_doc.yaml + section files), official.yaml
    characters/playbook.py  Phase 3b: playbook.yaml (D16), the tactical decisions a character's sections follow
    generation/        Phase 3b, the Claude layer (docs/GENERATION.md): client.py (API, caps, ledger, replay),
                       config.py + generation.yaml (models, effort, prices, caps), consent.py (D13), pack.py
                       (the grounding pack's layers), schema.py + mapper.py (D10), validators.py (V1-V5),
                       claims.py (V6), consistency.py (V7), playbook.py, notes.py (review notes), thin.py,
                       cards.py (T1), guide.py (T2), run.py (the retry policy), style.md, slots.yaml, static/;
                       readiness.py (3c: the playbook gate, D21)
    importer/          Phase 3c: `characters import` (gate.py D17, forms.py, schema.py D18, areas.py, mapper.py /
                       build.py, review.py, run.py, accept.py, task-import.md)
    library/           Phase 3b: the committed SRD card library (features/, guide/), written by `claude card` /
                       `claude library-guide`; read by base-layout characters
    rules/             rules data (Phase 2): models.py (pydantic, every kind), loader.py (registry, layers,
                       replaces:), check.py (rules validate/show/search, name resolution, check-library),
                       xref.py (cross-reference checks)
      data/sources.yaml       the source registry (SRD shippable; books / homebrew private)
      data/srd-5.2.1/         _dataset.yaml (attribution, PDF sha256, page offset, converter commit,
                              known inconsistencies of the SRD), classes/ subclasses/ species/
                              backgrounds/ feats/ spells/ conditions/ (one entry per file), equipment/ (lists)
    official_map.json  field map of the official sheet
    assets/fonts/      Carlito / Caladea + their SIL OFL licence files
  tools/convert_1b/    one-off converter: Python content -> YAML (trusted-input dev tool; see its README)
  tools/convert_srd/   SRD PDF -> rules data: column-aware extraction (pdfplumber), per-kind parsers,
                       overlays/ for hand structure; README explains the column joining
  tools/check_srd/     verbatim check, stat-line / table round trips, exceptions.yaml, oracle diffs
                       (Open5e, The DM's Toolkit), the spot-check sheet (spotcheck.py)
  tools/check_private/ local only: the private phb-2024 stubs' fields against the PHB PDF
  .cache/              gitignored: SRD page text (srd-pages/), the PHB's lines (private-books/), fetched
                       oracle JSON (oracles/), reports/
  tests/               identical-rebuild, story snapshots, level shift, include, validate, canonical
                       writer, check_math, determinism, carry-over, no-code-execution scan, ...
    fixtures/          an invented character + library + campaign, its rules layer (rules/, source
                       `fixture`) and its story snapshots; answers/ (an invented Warden, Wren, at levels 1
                       and 5, and 1 -> 5) and wren-slots/ (her named slots) for the base layouts
  .gitignore
  .gitattributes       LF line endings for text; PDFs, fonts, PNGs binary
```
Run the tests: `.venv/Scripts/python.exe -m pytest` (Windows venv path); quick run without the full
PDF builds and renders (and the every-page SRD extraction): `-m "not slow"`. The SRD tools need the
`tools` extra (`python -m pip install -e .[tools]`: pdfplumber); their tests skip without it or the
PDF. Tests that need the resources folder skip without it (the fixture tests still run). `--update-snapshots` rewrites the story snapshots: only do it after
checking that a story change is intended.

## The resources folder
Input data lives in a sibling folder, **outside** this repo:
`..\dnd-app-resources\` (i.e. `9. DnD Document Generator App\dnd-app-resources\`).
Its own `PROJECT_STATUS.md` explains its contents.

Rules:
- Read resources **by path only**. Locate the folder via an env var (e.g. `DND_RESOURCES`) with
  `../dnd-app-resources` as the default; never hard-code an absolute user path.
- **Never copy** any of these into the repo, not even as test fixtures. Tests that need them read
  them by path and **skip** if they're missing:
  - `private/`
  - `03-other-characters/`
  - `04-campaign/`
  - `02-elias-golden/live-data/`: Elias's data contains the DM's campaign lore.
  - `content-1b/`: Elias's YAML content (from Phase 1b), the skill library and the Sallow campaign
    in YAML, Elias's story snapshots (`snapshots/`) and `level-shift-expected.yaml`. It holds the
    same private text.
  - The skill's `library/`, `characters/` and `campaigns/` folders (inside the skill zips).
    `library/` mixes SRD and non-SRD content (e.g. `aasimar.yaml`, `guide/aasimar.py`,
    `backgrounds.yaml` (Hermit), `feats.yaml` (Healer, War Caster), Toll the Dead and Word of
    Radiance in `spells.yaml`).
- From the skill, **only the engine code (`scripts/`) may be committed**. A `library/` entry enters
  the repo only after it is confirmed as SRD 5.2.1 and tagged with its source.
- Never create or modify anything inside `dnd-app-resources\`; it is read-only input. The
  exceptions:
  - `content-1b\`: Elias's YAML content lives there and is edited there, the snapshots are
    rewritten there (`--update-snapshots`), and `tools/convert_1b` (only at the tag
    `pre-1b-python-removal`) rewrites its `characters/`, `campaigns/`, `library/spells*.yaml` and
    `library/features/`. `library/guide/*.yaml` there was converted by hand. The Sallow campaign's
    homebrew rules entries live in `content-1b/campaigns/sallow/rules/` (the campaign layer).
  - Phase 3c: the imported characters' folders `content-1b/characters/<slug>/` are written by
    `characters import <slug> --accept` (only after the owner signs off; never over an existing
    character.yaml) and by the generators after it; `content-1b/mixed-edition-expected.yaml` holds
    their exact mixed-edition warnings (tests/test_mixed_edition.py). **The write guard**
    (`paths.guard_write`): anything written from a real character's data (replays, packs,
    candidates, generated text, builds) resolves under this repo's `.cache/` or under that
    character's own folder, or it is refused before writing. Tests' `tmp_path` is under
    `.cache/pytest-tmp/`.
  - `content-1b/characters/elias-lumeri/character.yaml` was migrated in Phase 3a (build, ability
    method / base / increases, choices, a ruling); the old one is in this repo's
    `.cache/elias-migration/` (gitignored).
  - `private/rules/` **may be written**: the private rules layer (book and homebrew stubs, with
    structured fields from the rules and `text` in Sahib's own words), plus
    `private/rules/phb-2024/_dataset.yaml` (the PHB's sha256 and page count, `page_basis:
    pdf_index`, `page_offset: 3`, from `tools/check_private`) and the 2014 sources'
    `_dataset.yaml` (`page_basis: printed`, with `checked_by` / `checked_on` once the owner has
    checked entries against his printed copy; RULES_FORMAT.md, "Page basis").
  - `private/consents.yaml` **may be written** (Phase 3b): the consent register (D13), which
    characters and campaigns may go to the Claude API (`generation/consent.py`).
  - `private/library/` **may be written** (Phase 3b): the private card library (`features/`,
    `guide/`), cards and library guide sections Claude wrote from the private rules stubs.
  - `private/books/` is **read-only**: the 2024 Player's Handbook PDF.
- **Nothing from `private/rules/` or `private/books/` may ever be committed, quoted in tests,
  snapshots or committed docs, or copied into entry text.** Tests that use them read them by
  path and skip without them; reports compare structured fields only (field, our value, the
  book's value, the page), never the book's wording.
- **The blank official 5E character sheet is Wizards' form, not covered by the SRD licence.** Read
  it by path from `01-skill/assets/official_sheet_blank.pdf`; never commit it.
- The **Carlito and Caladea fonts (SIL OFL)** may be committed, together with their licence files
  (`LICENSE_Carlito.txt`, `LICENSE_Caladea.txt`).

Key paths:
| What | Path in `dnd-app-resources\` |
|---|---|
| Skill (scripts, library, fonts) | `01-skill/dnd-character-docs-skill.zip` |
| Blank official sheet (Wizards' form, never commit) | `01-skill/assets/official_sheet_blank.pdf` |
| Elias live data (session 2, private; the old Python content) | `02-elias-golden/live-data/` |
| Elias YAML content, library, campaign, snapshots (private) | `content-1b/` |
| Elias approved PDFs (golden, level 4) | `02-elias-golden/approved-level4-session2/` |
| Elias edited sheet (player-typed values) | `02-elias-golden/edited_sheet.pdf` |
| Other test characters (private) | `03-other-characters/` |
| SRD 5.2.1 PDF + attribution + sources | `05-rules/` |

## Conventions
- Python 3.13, per-project `.venv`, install with `python -m pip`. Windows 10; shell commands must
  work in Git Bash and PowerShell.
- Pinned runtime dependencies (what the approved PDFs were built with):
  `reportlab==5.0.1`, `pypdf==6.17.0`, `PyYAML==6.0.3`; plus `pydantic==2.14.3` (the content schema).
- Pinned test-only dependencies: `pypdfium2==5.15.2` (page rendering; there is no `pdftoppm` or
  `pdftotext` on this machine) and `Pillow==13.0.0` (pixel comparison).
- Pinned dev-tool dependency (`tools` extra, not a runtime dependency): `pdfplumber==0.11.10`
  (resolves `pdfminer.six==20260107`), for tools/convert_srd.
- New builds use ReportLab **invariant mode** (`reportlab.rl_config.invariant = 1`) so that two
  builds of the same data are byte-identical.
- **Character data files stay under 40 KB.** The limit exists only because claude.ai projects
  can't save files over ~45 KB, so it applies to anything that goes into a Claude project:
  `character.yaml`, `official.yaml`, every v2 / guide section file, library files and build notes.
  Engine code and data (e.g. `official_map.json`) are not limited. The build warns (not fails) when
  a character data file is over 40 KB; split a long section into two section files.
- **No code from content.** Character folders are data: YAML (safe loader), Markdown-lite text and
  `{{ }}` templates (common.safe_eval). `src/` must not contain exec / eval / compile / dynamic
  imports / pickle / unsafe yaml.load / subprocess (tests/test_no_code_execution.py). A v2.py /
  guide.py in a character folder is an error.
- **Templated numbers**: a current derived value in content is a template (`{{ac}}`,
  `{{sgn(skill('Insight'))}}`), never a literal; projections and history stay as text. New content
  is checked by the level-shift idea: build at another level and see what moves.
- **YAML files are written in canonical form** (`dnd-doc-builder format`; content_yaml.dump):
  quote only when needed, single quotes, one table row per line.
- Canadian spelling in all generated text (colour, armour, defence, personalised, centre).
  **Exception: SRD text is verbatim**, so rules data `text` keeps the SRD's US spelling ("armor");
  our field names still use Canadian spelling (`armour`, `ac.equipped.armour`).
- Every built-in rules option carries a source and edition tag; anything not from SRD 5.2.1 is
  private content. Rules data: `docs/RULES_FORMAT.md`. The SRD data is written by
  `tools/convert_srd` (never edited by hand: fix the converter or its overlay and rerun it; a test
  checks the converter reproduces the committed files). Third-party SRD datasets (Open5e, The DM's
  Toolkit) are only oracles in `tools/check_srd/oracle.py`; their data never enters the repo.
- The 2024 Player's Handbook copy in `dnd-app-resources/private/books/` is for building the private
  layer (Phase 2b); nothing from it is ever committed.
- SRD attribution: exact wording in `LICENSE-SRD` / `README.md`. Don't add any other attribution
  to Wizards. "5E compatible" / "compatible with fifth edition" is allowed.
- **Private terms in unpushed commits** (standing rule): if a commit that hasn't been pushed contains
  a private term (a real name, campaign lore, any part of the key), you may rewrite it to remove the
  term before pushing. Report what you rewrote, with the old and new hashes. Never rewrite history
  that has already been pushed.

## The identical-rebuild test (Phase 1, kept green)
Rebuilding Elias must produce documents **identical** to the approved PDFs in
`02-elias-golden/approved-level4-session2/`:
- `Elias_Lumeri_Character_Sheet_Level4.pdf`
- `Elias_Lumeri_Character_Sheet_v2_Level4.pdf`
- `Playing_Elias_Life_Domain_Cleric_Guide_Level4.pdf`

Two builders must pass: the skill's unchanged scripts (`baseline_build`, from the skill zip and
`live-data/`) and the package from Elias's YAML content (`yaml_build`, from `content-1b/`).
"Identical" means all four of these pass for each document:
1. Same page count.
2. Same extracted text on every page (pypdf).
3. Same form field names and values (pypdf).
4. **Required:** a rendered-image comparison of every page (pypdfium2, fixed DPI). Initialise
   forms before rendering so filled fields are drawn. Pixel-exact by default; any tolerance must be
   explicit and justified in the test.

Byte-for-byte comparison against the approved PDFs is not the test: they embed creation dates and
document IDs. This test must stay green; it skips (not fails) if the resources folder is missing.

The approved PDFs were built on Nov 16 2026 (on Linux, in claude.ai) from exactly the skill zip's
`scripts/`. If a check fails when the unchanged scripts are run here, treat it as an environment
difference (Windows vs the Linux build machine): report it, don't change the code or loosen the
test to hide it.

Story-level checks (faster, and they say which YAML block differs): Elias's v2 and guide stories
must match `content-1b/snapshots/` at level 4 and level-shifted (tests/test_story.py,
test_level_shift.py); the include test guide matches its snapshots (test_include.py); the
fixture character matches `tests/fixtures/snapshots/` (test_fixture.py).

## Known issues to carry
- Elias's docs and `campaign.yaml` misspell another party character's name (a letter missing). Fix it
  at Elias's next update, not before (it would break the identical-rebuild test).
- Elias's own guide sections 2-4 (cleric, Life Domain, Aasimar) are hand-personalised copies of the
  library sections, with literal numbers in their tables (HP by level, healing averages, Revelation
  tiers). The include versions in `content-1b/library/guide/` template all of them; switching
  Elias to include blocks (with his text as slots) would remove the copies.
- `official.yaml` still has literal derived numbers (weapon rows, the unarmed strike / grapple
  line); templates work there too.

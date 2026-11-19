# CLAUDE.md: dnd-doc-builder

## Project overview
Generates three documents for a D&D 5E character and keeps them accurate across updates while
preserving the player's own information:
1. The filled official 5E character sheet.
2. A readable "v2" sheet with fillable trackers.
3. A long "Playing <name>" how-to-play guide.

Built-in rules content is SRD 5.2.1 only (CC-BY-4.0, attributed). Book content, homebrew and
campaign lore are private, added by the user, never shipped or committed.
Full v1 scope and phases: `docs/SCOPE.md`. **Phase 1 (Engine) is done** (merged into `main` on
Nov 18 2026): Elias rebuilds identical to his approved PDFs, checked automatically. Next:
**Phase 1b (Content format)**.

## Repo layout
```
dnd-doc-builder/
  CLAUDE.md            this file
  README.md            overview + SRD 5.2.1 attribution
  LICENSE-SRD          CC-BY-4.0 attribution statement for the SRD content
  pyproject.toml       package metadata, pinned dependencies, `dnd-doc-builder` CLI
  docs/SCOPE.md        one-page v1 scope, phases, done-when tests
  docs/DATA_FORMAT.md  the character folder format the engine reads
  src/dnd_doc_builder/ the engine (from the skill's scripts/)
    render.py          build_documents(): builds the three documents
    common.py          Character: loads character.yaml, derives every number, {{ }} templates
    fill_official.py   fills the official sheet (pypdf), --diff against an edited sheet
    v2_lib.py          layout kit for v2.py content
    guide_lib.py       layout kit for guide.py content
    carry_over.py      copies play state from the player's filled-in v2
    check_math.py      derived numbers + stale DC / spell attack mentions (pypdf)
    parts.py           multi-part guide / v2 validation
    limits.py          40 KB warning for character data files
    paths.py           fonts, field map, resources folder, blank sheet
    cli.py             `dnd-doc-builder render | fill-official | carry-over | check-math`
    official_map.json  field map of the official sheet
    assets/fonts/      Carlito / Caladea + their SIL OFL licence files
  tests/               identical-rebuild, comparator, parts, check_math, determinism, limits
  .gitignore
  .gitattributes       LF line endings for text; PDFs, fonts, PNGs binary
```
Run the tests: `.venv/Scripts/python.exe -m pytest` (Windows venv path). Tests that need the
resources folder skip without it.

Content scripts (`v2.py`, `guide.py`, library guide sections) still do `from v2_lib import *` /
`from guide_lib import *`: `render.content_environment` aliases those names to the package modules
while content runs. Don't rename them.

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
  - `content-1b/`: Phase 1b's converted YAML copy of Elias, the skill library and the Sallow
    campaign (written by `tools/convert_1b`; it holds the same private text).
  - The skill's `library/`, `characters/` and `campaigns/` folders (inside the skill zips).
    `library/` mixes SRD and non-SRD content (e.g. `aasimar.yaml`, `guide/aasimar.py`,
    `backgrounds.yaml` (Hermit), `feats.yaml` (Healer, War Caster), Toll the Dead and Word of
    Radiance in `spells.yaml`).
- From the skill, **only the engine code (`scripts/`) may be committed**. A `library/` entry enters
  the repo only after it is confirmed as SRD 5.2.1 and tagged with its source.
- Never create or modify anything inside `dnd-app-resources\`; it is read-only input. The one
  exception is `content-1b\`, which `tools/convert_1b` regenerates (delete and rewrite) on request.
- **The blank official 5E character sheet is Wizards' form, not covered by the SRD licence.** Read
  it by path from `01-skill/assets/official_sheet_blank.pdf`; never commit it.
- The **Carlito and Caladea fonts (SIL OFL)** may be committed, together with their licence files
  (`LICENSE_Carlito.txt`, `LICENSE_Caladea.txt`).

Key paths:
| What | Path in `dnd-app-resources\` |
|---|---|
| Skill (scripts, library, fonts) | `01-skill/dnd-character-docs-skill.zip` |
| Blank official sheet (Wizards' form, never commit) | `01-skill/assets/official_sheet_blank.pdf` |
| Elias live data (session 2, private) | `02-elias-golden/live-data/` |
| Elias approved PDFs (golden, level 4) | `02-elias-golden/approved-level4-session2/` |
| Elias edited sheet (player-typed values) | `02-elias-golden/edited_sheet.pdf` |
| Other test characters (private) | `03-other-characters/` |
| SRD 5.2.1 PDF + attribution + sources | `05-rules/` |

## Conventions
- Python 3.13, per-project `.venv`, install with `python -m pip`. Windows 10; shell commands must
  work in Git Bash and PowerShell.
- Pinned runtime dependencies (what the approved PDFs were built with):
  `reportlab==5.0.1`, `pypdf==6.17.0`, `PyYAML==6.0.3`.
- Pinned test-only dependencies: `pypdfium2==5.15.2` (page rendering; there is no `pdftoppm` or
  `pdftotext` on this machine) and `Pillow==13.0.0` (pixel comparison).
- New builds use ReportLab **invariant mode** (`reportlab.rl_config.invariant = 1`) so that two
  builds of the same data are byte-identical.
- **Character data files stay under 40 KB.** The limit exists only because claude.ai projects
  can't save files over ~45 KB, so it applies to anything that goes into a Claude project:
  `character.yaml`, `official.yaml`, `v2*.py`, `guide*.py` and build notes. Engine code and data
  (e.g. `official_map.json`) are not limited. The tests warn (not fail) when a character data file
  is over 40 KB.
- **Multi-part guides**: a character's guide can be split across `guide.py`, `guide_2.py`,
  `guide_3.py`, ... (each under 40 KB), producing the same output as one file would. Don't merge
  them. **v2 files work the same way** (`v2.py`, `v2_2.py`, ...). There is **one layout**: the first
  file (`guide.py` / `v2.py`) ends with a loader block that runs its own parts in order, in its own
  namespace (see the end of Elias's `guide.py`; the skill tells new characters to copy it). Keep
  these tails: the claude.ai skill still builds characters with its own `render.py`, which has no
  part support.
  - The engine runs **only the first file**, with `__file__` set to its real path so the tail finds
    its parts. It never runs part files itself.
  - Validation: if any `guide_N.py` / `v2_N.py` exists next to the first file, the first file must
    mention every part's filename; otherwise the build fails with an error naming the missing part.
- Canadian spelling in all generated text (colour, armour, defence, personalised, centre).
- Every built-in rules option carries a source and edition tag; anything not from SRD 5.2.1 is
  private content.
- SRD attribution: exact wording in `LICENSE-SRD` / `README.md`. Don't add any other attribution
  to Wizards. "5E compatible" / "compatible with fifth edition" is allowed.

## Phase 1 goal: the identical-rebuild test
Rebuilding Elias from `02-elias-golden/live-data/` must produce documents **identical** to the
approved PDFs in `02-elias-golden/approved-level4-session2/`:
- `Elias_Lumeri_Character_Sheet_Level4.pdf`
- `Elias_Lumeri_Character_Sheet_v2_Level4.pdf`
- `Playing_Elias_Life_Domain_Cleric_Guide_Level4.pdf`

"Identical" means all four of these pass for each document:
1. Same page count.
2. Same extracted text on every page (pypdf).
3. Same form field names and values (pypdf).
4. **Required:** a rendered-image comparison of every page (pypdfium2, fixed DPI). Initialise
   forms before rendering so filled fields are drawn. Pixel-exact by default; any tolerance must be
   explicit and justified in the test.

Byte-for-byte comparison against the approved PDFs is not the test: they embed creation dates and
document IDs. This test is automatic from day one and must stay green; it skips (not fails) if the
resources folder is missing.

The approved PDFs were built on Nov 16 2026 (on Linux, in claude.ai) from exactly the skill zip's
`scripts/`; the only change since is the guide split, which was pixel-verified identical. So if a
check fails when the unchanged scripts are run here, treat it as an environment difference
(Windows vs the Linux build machine): report it, don't change the code or loosen the test to hide it.

## Known issues to carry
- Elias's docs and `campaign.yaml` misspell a party character's name. Fix at Elias's next update,
  not before (it would break the identical-rebuild test).
- Elias's `live-data/v2.py` is ~46.6 KB, over the 40 KB limit. The engine must support multi-part
  v2 files the same way as guides. Sahib does the actual split of Elias's `v2.py` outside this repo
  (`dnd-app-resources` stays read-only), with a self-loading tail like `guide.py`'s. Until then,
  the single 46.6 KB file must still build.

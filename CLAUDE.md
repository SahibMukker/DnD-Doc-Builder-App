# CLAUDE.md: dnd-doc-builder

## Project overview
Generates three documents for a D&D 5E character and keeps them accurate across updates while
preserving the player's own information:
1. The filled official 5E character sheet.
2. A readable "v2" sheet with fillable trackers.
3. A long "Playing <name>" how-to-play guide.

Built-in rules content is SRD 5.2.1 only (CC-BY-4.0, attributed). Book content, homebrew and
campaign lore are private, added by the user, never shipped or committed.
Full v1 scope and phases: `docs/SCOPE.md`. Current phase: **Phase 1 (Engine)** is next.

## Repo layout
```
dnd-doc-builder/
  CLAUDE.md          this file
  README.md          overview + SRD 5.2.1 attribution
  LICENSE-SRD        CC-BY-4.0 attribution statement for the SRD content
  docs/SCOPE.md      one-page v1 scope, phases, done-when tests
  .gitignore
```
Planned from Phase 1 (not created yet): `src/dnd_doc_builder/` (the package), `tests/`,
`assets/fonts/` (Carlito/Caladea + their licence files), `pyproject.toml`.

## The resources folder
Input data lives in a sibling folder, **outside** this repo:
`..\dnd-app-resources\` (i.e. `9. DnD Document Generator App\dnd-app-resources\`).
Its own `PROJECT_STATUS.md` explains its contents.

Rules:
- Read resources **by path only**. Locate the folder via an env var (e.g. `DND_RESOURCES`) with
  `../dnd-app-resources` as the default; never hard-code an absolute user path.
- **Never copy** anything from `private/`, `03-other-characters/` or `04-campaign/` into the repo,
  not even as test fixtures. Tests that need them read them by path and **skip** if they're missing.
- Campaign files bundled inside the skill zip (`campaigns/sallow/...`) are campaign lore: same rule.
- Never create or modify anything inside `dnd-app-resources\`; it is read-only input.
- **The blank official 5E character sheet is Wizards' form, not covered by the SRD licence.** Load
  it from the resources folder by path; never commit it. It currently exists only inside
  `01-skill/dnd-character-docs-skill.zip` (`assets/official_sheet_blank.pdf`) and the original bundle
  zip. Phase 1 decides whether to read it from the zip directly or from an extracted copy kept
  outside the repo.
- The **Carlito and Caladea fonts (SIL OFL)** may be committed, together with their licence files
  (`LICENSE_Carlito.txt`, `LICENSE_Caladea.txt`).

Key paths:
| What | Path in `dnd-app-resources\` |
|---|---|
| Skill (scripts, library, fonts, blank sheet) | `01-skill/dnd-character-docs-skill.zip` |
| Elias live data (session 2) | `02-elias-golden/live-data/` |
| Elias approved PDFs (golden, level 4) | `02-elias-golden/approved-level4-session2/` |
| Elias edited sheet (player-typed values) | `02-elias-golden/edited_sheet.pdf` |
| Other test characters (private) | `03-other-characters/` |
| SRD 5.2.1 PDF + attribution + sources | `05-rules/` |

## Conventions
- Python 3.13, per-project `.venv`, install with `python -m pip`. Windows 10; shell commands must
  work in Git Bash and PowerShell.
- Pinned runtime dependencies (what the approved PDFs were built with):
  `reportlab==5.0.1`, `pypdf==6.17.0`, `PyYAML==6.0.3`.
- Pinned test-only dependency: `pypdfium2==5.15.2` (page rendering; there is no `pdftoppm` or
  `pdftotext` on this machine). Pin any image library the comparison needs (e.g. Pillow or numpy)
  as test-only too.
- New builds use ReportLab **invariant mode** (`reportlab.rl_config.invariant = 1`) so that two
  builds of the same data are byte-identical.
- **Every text file stays under 40 KB.** Split files rather than letting them grow.
- **Multi-part guides**: a character's guide can be split across `guide.py`, `guide_2.py`,
  `guide_3.py`, ... (each under 40 KB). The engine must load all parts in order and produce the same
  output as one file would. Don't merge them.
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

## Known issues to carry
- Elias's docs and `campaign.yaml` misspell a party character's name. Fix at Elias's next update,
  not before (it would break the identical-rebuild test).
- Elias's `live-data/v2.py` is ~46.6 KB, over the 40 KB limit. Phase 1 must split it (as was done
  for the guide) without changing the output.

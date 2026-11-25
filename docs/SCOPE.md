# D&D Document Builder: v1 scope

## What it is
An app that generates three documents for a D&D 5E character, and keeps them accurate as the
character changes:

1. **Official sheet**: the filled official 5E character sheet.
2. **v2 sheet**: a readable sheet with fillable trackers.
3. **Guide**: a long "Playing <name>" how-to-play guide written for that character.

## Who v1 is for
Sahib and friends (the Sallow campaign party). Publishing more widely is a maybe for later and does
not shape v1 decisions, except that the content rule below is followed from day one.

## The two differentiators
1. **Generated documents**: the v2 sheet and the personalised guide, not just a filled form.
2. **Accurate updates that keep the player's own information**: every update is shown as a diff and
   confirmed before it is applied, and whatever the player typed into their sheet carries over.

## In v1
- Create a character, render all three documents, download them as PDFs.
- Update a character (level-up, gear, spells, campaign buffs) with diff + confirm and carry-over.
- Built-in rules content: SRD 5.2.1 only (CC-BY-4.0, attributed), with a source/edition tag on
  every option.
- Private content added by the user (book options, homebrew, campaign lore), stored locally and
  never shipped or committed.
- "Upload your existing docs": start from a character's existing PDFs when there is no data file.
- Guide wording written by the Claude API, grounded in the rules entries sent with each request.

## Out of v1
- Shipping any non-SRD content (books, homebrew, campaign lore) in the repo or the app.
- Public hosting, user accounts, payments.
- Virtual tabletop or D&D Beyond integrations.
- Editions or systems other than 5E (2014 and 2024 options are tagged, not converted).

## Phases

Status: **Phase 3b done; next: 3c (import the two other party characters).** Phases 0, 1, 1b and 2 are done (1b
merged Nov 19 2026, Phase 2 Nov 22 2026): the whole SRD 5.2.1 as checked rules data, and the
private layer.
Phase 2's spot check (25 entries, every field against the PDF) was done by Claude in the
planning chat with an independent extractor (poppler's `pdftotext`), not re-checked by hand by
Sahib: 25 / 25 pass ([spot-check-phase2.md](spot-check-phase2.md)). Phase 2 merged Nov 22 2026.
Phase 3 comes in three parts: **3a (characters from rules) is done** (merged Nov 23 2026:
schema, resolver, create, base layouts, generated sections with locks, level-up with diff +
confirm); **3b (the Claude layer) is done** on its branch, awaiting review (the API client with
caps and a consent guard, the grounding pack, validators V1-V7, library cards, the playbook and
the guide writer; Wren generated, Elias dry-run); **next: 3c**, importing the two other party
characters from their PDFs.

| Phase | Build | Done when |
|---|---|---|
| 0. Setup | Repo, CLAUDE.md, this scope, README with SRD attribution | This scope fits on one page; first commit pushed |
| 1. Engine | Skill scripts become a Python package with a character data format and tests | Elias rebuilds identical to his approved level 4 PDFs, checked automatically (see below) |
| 1b. Content format | Move the text out of v2.py/guide.py into a non-executable format (YAML + Markdown-lite, `docs/DATA_FORMAT.md`). Required before Phase 3: the app must never run Python uploaded by users, and updates have to be reviewable as diffs. Also check_math: HP and AC checks | The identical-rebuild test passes on the new format (done: the Python content path is deleted) |
| 2. Rules data | SRD 5.2.1 as structured files (classes, subclasses, spells, feats, species, gear), attributed, source/edition tag on every option | Spot checks against the SRD pass (done: 25 / 25, checked by Claude with an independent PDF extractor) |
| 3. Backend | Create, update (diff + confirm), render, Claude-written text grounded in the rules data | The two other party characters' documents build from their data |
| 4. Frontend | Character builder, "upload your existing docs", preview and download | A friend uses it without Sahib's help |
| 5. Hermes | Discord bot for session logs and lookups, plus scheduled reminders | Session 3 gets logged from Discord |
| 6. Polish | Evals, README, architecture diagram, 2-minute demo video | Sahib can explain it in 90 seconds |

**"Identical" (Phase 1)**: for each of the three documents, the rebuild and the approved PDF have
the same page count, the same extracted text on every page, the same form field names and values
(pypdf), and a matching rendered image of every page (pypdfium2). All four checks are required.

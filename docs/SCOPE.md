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

Status: Phases 0, 1 and 1b are done (1b merged Nov 19 2026). Phase 2a (rules data foundation:
format, PDF converter, checks, Elias's SRD content) is done. **Next: Phase 2b (the rest of the
SRD, and the private layer).**

| Phase | Build | Done when |
|---|---|---|
| 0. Setup | Repo, CLAUDE.md, this scope, README with SRD attribution | This scope fits on one page; first commit pushed |
| 1. Engine | Skill scripts become a Python package with a character data format and tests | Elias rebuilds identical to his approved level 4 PDFs, checked automatically (see below) |
| 1b. Content format | Move the text out of v2.py/guide.py into a non-executable format (YAML + Markdown-lite, `docs/DATA_FORMAT.md`). Required before Phase 3: the app must never run Python uploaded by users, and updates have to be reviewable as diffs. Also check_math: HP and AC checks | The identical-rebuild test passes on the new format (done: the Python content path is deleted) |
| 2. Rules data | SRD 5.2.1 as structured files (classes, subclasses, spells, feats, species, gear), attributed, source/edition tag on every option | Spot checks against the SRD pass |
| 3. Backend | Create, update (diff + confirm), render, Claude-written text grounded in the rules data | The two other party characters' documents build from their data |
| 4. Frontend | Character builder, "upload your existing docs", preview and download | A friend uses it without Sahib's help |
| 5. Hermes | Discord bot for session logs and lookups, plus scheduled reminders | Session 3 gets logged from Discord |
| 6. Polish | Evals, README, architecture diagram, 2-minute demo video | Sahib can explain it in 90 seconds |

**"Identical" (Phase 1)**: for each of the three documents, the rebuild and the approved PDF have
the same page count, the same extracted text on every page, the same form field names and values
(pypdf), and a matching rendered image of every page (pypdfium2). All four checks are required.

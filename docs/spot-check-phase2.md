# Phase 2 spot check: SRD 5.2.1 rules data against the PDF

Phase 2's done-when test (SCOPE.md): "spot checks against the SRD pass". **Result: 25 / 25
entries pass, every field of every entry; no fixes needed.**

- **Sheet**: `python -m tools.check_srd.spotcheck` (seed 20261120) draws 25 entries, at least two of
  each of the 12 kinds (the rest spells), and lists the fields to check with our values,
  rendered the way the PDF prints them (`.cache/reports/spot-check.md`, not committed).
- **Checked by**: Claude, in the claude.ai planning chat (Nov 20 2026), field by field for all 25
  entries against `SRD_CC_v5.2.1.pdf`, reading the PDF with poppler's `pdftotext`. That is a
  different extractor from the converter's (pdfplumber, column-aware: `tools/convert_srd`), so
  the check is an independent reading of the PDF, not the converter checking itself. Sahib did
  not re-check by hand.
- Pages are the PDF page index, as a PDF viewer shows it (equal to the printed page in SRD 5.2.1).

| # | Kind | Id | Page(s) | Result | Notes |
|---|---|---|---|---|---|
| 1 | class | `ranger` | 57-60 | Pass | |
| 2 | class | `sorcerer` | 64-69 | Pass | |
| 3 | subclass | `oath-of-devotion` | 56, 57 | Pass | |
| 4 | subclass | `hunter` | 61 | Pass | |
| 5 | species | `goliath` | 85, 86 | Pass | No Darkvision is correct: the Darkvision trait on p. 86 is the Orc's |
| 6 | species | `gnome` | 85 | Pass | |
| 7 | background | `criminal` | 83 | Pass | SRD backgrounds have no description text; the sheet no longer has a "description starts" row for them |
| 8 | background | `soldier` | 83 | Pass | As #7 |
| 9 | feat | `boon-of-combat-prowess` | 88 | Pass | |
| 10 | feat | `magic-initiate` | 87 | Pass | |
| 11 | spell | `create-food-and-water` | 120 | Pass | A plain `pdftotext` dump puts Control Weather's stat lines under this heading (the two spells share the page's columns); our data has this spell's own (Action, 30 feet, V, S, Instantaneous): the converter's column joining handles a case a simpler extractor gets wrong |
| 12 | spell | `continual-flame` | 119 | Pass | |
| 13 | weapon | `longsword` | 91 | Pass | |
| 14 | weapon | `heavy-crossbow` | 91 | Pass | |
| 15 | armour | `plate-armor` | 92 | Pass | |
| 16 | armour | `leather-armor` | 92 | Pass | |
| 17 | gear | `healers-kit` | 95, 97 | Pass | |
| 18 | gear | `bolts` | 96 | Pass | |
| 19 | tool | `weavers-tools` | 94 | Pass | |
| 20 | tool | `tinkers-tools` | 94 | Pass | |
| 21 | pack | `dungeoneers-pack` | 95, 97 | Pass | |
| 22 | pack | `burglars-pack` | 95, 96 | Pass | |
| 23 | condition | `frightened` | 182 | Pass | The PDF heading carries a "[Condition]" tag; our name leaves it out, which is correct |
| 24 | condition | `blinded` | 177 | Pass | As #23 |
| 25 | spell | `conjure-minor-elementals` | 118 | Pass | |

Entries per kind: class 2, subclass 2, species 2, background 2, feat 2, spell 3, weapon 2,
armour 2, gear 2, tool 2, pack 2, condition 2.

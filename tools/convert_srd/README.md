# tools/convert_srd: SRD 5.2.1 PDF -> rules data

A dev tool (trusted input: Wizards' SRD 5.2.1 PDF, read by path from
`dnd-app-resources/05-rules/SRD_CC_v5.2.1.pdf`). It is not part of the package and isn't covered by
the no-code-execution scan; it writes `src/dnd_doc_builder/rules/data/srd-5.2.1/`.

Install its dependency once: `python -m pip install -e .[tools]` (pdfplumber, pinned).

```bash
python -m tools.convert_srd.extract            # cache every page's text (.cache/srd-pages/, ~90 s)
python -m tools.convert_srd.main               # write the rules data (--check: only report changes)
python -m tools.check_srd.run                  # verbatim check + round trips (tools/check_srd)
python -m tools.check_srd.oracle               # diff against Open5e srd-2024 (cached in .cache/oracles/)
```

The converter is meant to produce the committed data exactly (a test runs `main --check`). Hand
structure goes in `overlays/<id>.yaml` (choices, uses, grants, the spellcasting block), never into
the data files. `_dataset.yaml`'s `converter_commit` is the commit the converter ran at
(`-dirty` if `tools/convert_srd` had uncommitted changes).

## Files

| File | Does |
|---|---|
| `extract.py` | Column-aware text per page: baselines, footer, tables from row shading, full-width bands, reading order (see its docstring) |
| `stream.py` | Lines across pages; body lines -> Markdown-lite paragraphs (indents, bullets, taglines, font runs, end-of-line hyphens) and table blocks |
| `spells.py` | The Spell Descriptions chapter -> spells (level line, stat lines, body, `higher_level`) |
| `statblock.py` | A stat block inside a spell (summons) -> verbatim tables and paragraphs |
| `classes.py` | A class chapter -> the class (traits table, class table, features, spell list) and its subclasses |
| `overlays/` | What the PDF says only in prose: choices, uses, grants, spellcasting, table column keys |
| `main.py` | Writes `srd-5.2.1/` (what is converted is listed there) |
| `../check_srd/` | `verbatim.py`, `statlines.py` (round trips), `run.py`, `exceptions.yaml`, `oracle.py` |

## Known gaps

All 339 spells convert (Phase 2b step 2): summon stat blocks (`statblock.py`), "Up to" durations
without concentration, "Until dispelled or triggered", Bonus Action triggers wrapped with a broken
hyphen, Plant Growth's two labelled casting times, hanging-indent run-in options (Create or
Destroy Water), and em dashes at a line end (closed up). Classes other than the Cleric, species,
backgrounds, feats, conditions and the rest of the equipment: Phase 2b steps 4-5.

## How column joining works

1. **Baselines** come from each character's text matrix. pdfplumber's `top` is not usable: the
   bold-italic run-in headings ("Using a Higher-Level Spell Slot.") report a top about 22 pt above
   their line.
2. **Footer**: the line "113  System Reference Document 5.2.1" (baseline below 740 pt) is removed;
   its number is the page's printed number. It equals the PDF index on all 364 pages
   (`page_offset: 0`; a slow test checks every page).
3. **Tables**: the SRD shades alternate table rows. Shaded rectangles with the same outer edges
   form one table, also across a multi-line unshaded row, but not across a caption (10.5 pt). The
   table grows up to its header and caption and down by an unshaded last row. Its columns are all
   the inner boundaries seen (a merged cell, like an armour category row, has fewer). Cell text is
   split at gaps wider than cell padding and goes in the column where it starts.
4. **Full-width bands**: a table whose shading spans both halves of the page (the class tables,
   Armor, Weapons), plus any line with text inside the gutter (294-310 pt). Everything else is in
   the left or right column, split at x = 301.5.
5. **Reading order**: band by band from the top; in a two-column band the left column, then the
   right. An entry running from the bottom of the left column to the top of the right one reads in
   order (Bless, p. 113: heading, level and two stat lines at the bottom left, the other two stat
   lines and the description at the top right).

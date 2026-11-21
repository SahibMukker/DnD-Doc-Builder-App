# tools/convert_srd: SRD 5.2.1 PDF -> rules data

A dev tool (trusted input: Wizards' SRD 5.2.1 PDF, read by path from
`dnd-app-resources/05-rules/SRD_CC_v5.2.1.pdf`). It is not part of the package and isn't covered by
the no-code-execution scan; it writes `src/dnd_doc_builder/rules/data/srd-5.2.1/`.

Install its dependency once: `python -m pip install -e .[tools]` (pdfplumber, pinned).

```bash
python -m tools.convert_srd.extract            # cache every page's text (.cache/srd-pages/, ~90 s)
python -m tools.convert_srd.main               # write the rules data (step 3 onward)
python -m tools.check_srd.run                  # verbatim check + round trips (tools/check_srd)
```

## Files

| File | Does |
|---|---|
| `extract.py` | Column-aware text per page: baselines, footer, tables from row shading, full-width bands, reading order (see its docstring) |
| `stream.py` | Lines across pages; body lines -> Markdown-lite paragraphs (indents, bullets, font runs, end-of-line hyphens) |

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

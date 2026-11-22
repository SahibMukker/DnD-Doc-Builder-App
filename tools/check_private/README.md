# tools/check_private: the private stubs against the book (local only)

Checks the structured fields of the `phb-2024` stubs in `dnd-app-resources/private/rules/`
against the 2024 Player's Handbook PDF in `dnd-app-resources/private/books/`. Nothing it reads
or writes is committed: the page cache is `.cache/private-books/` (gitignored), the report
`.cache/reports/check_private.txt`, and `private/rules/phb-2024/_dataset.yaml` (sha256, page
count, page offset) stays in the private folder.

```bash
python -m tools.check_private.run            # report only
python -m tools.check_private.run --write    # also set verified: book and the PDF page where every field matches
```

- **Fields compared**: spells (level, school, classes, casting time, range, components,
  duration, concentration, ritual); species (creature type, size, speed, darkvision,
  resistances); backgrounds (ability scores, feat, skills, tool, equipment); feats (category,
  prerequisite, repeatable). Text is never compared or quoted: the report gives field, our
  value, the book's value and the page.
- **The copy's text layer is OCR-like** (one font, no bold or italic, misread letters; headings
  in small capitals come out garbled, e.g. "HnerBn" for Healer). Lines are rebuilt from word
  positions per column (`extract.py`). An entry is found by its structure (the lines its kind
  always has: a spell's level and stat lines, a feat's category line, a background's Ability
  Scores line) near its page, and its heading by first letter and length. Values are fixed
  for common misreads (I / l -> 1, O -> 0 in numbers, "nstantaneous") and matched to the rules'
  vocabulary (abilities, skills, item and feat names).
- **Confirmed by eye**: where the text layer is misread beyond that (Hermit's "16 GP"), the
  field can be read on the page image and recorded in `private/rules/phb-2024/_confirmed.yaml`
  (entry, field, our value, page, how). The report says "confirmed by eye", not "matches".
- **Pages**: a `memory` stub cites the printed page; `--write` sets the PDF page index (printed
  page = index - 3 in this copy). The 2014-source stubs have no book here and stay
  `verified: memory`.
- Tests (`tests/test_check_private.py`): the OCR helpers with invented strings; the book run
  (slow, skips without the PDF) asserts outcomes only.

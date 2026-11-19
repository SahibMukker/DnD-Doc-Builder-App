# tools/convert_1b: Python content -> YAML content (Phase 1b, one-off)

**A trusted-input developer tool.** It runs a character's `v2.py` / `guide.py` (with `exec`)
against recording stubs, so only use it on content you wrote yourself. The `dnd_doc_builder`
package and the app never import or call it, and it isn't installed with the package.

What it did: converted Elias's Python content (`02-elias-golden/live-data/`), the skill library and
the Sallow campaign into YAML in `dnd-app-resources/content-1b/`:

```
.venv/Scripts/python.exe -m tools.convert_1b.main --resources ../dnd-app-resources --out ../dnd-app-resources/content-1b
```

It rewrites `characters/`, `campaigns/`, `library/spells*.yaml` and `library/features/`, and
keeps everything else in content-1b: `library/guide/*.yaml` (the library guide sections, converted
by hand), `level-shift-expected.yaml` and `snapshots/`.

Every converted string is checked to parse to the same ReportLab fragments as the original; the
templated numbers (step 5 in `main.py`, step 8 in `step8.py`) are checked to render the same at
Elias's numbers. The whole-story proof was the test suite comparing the YAML build against the
Python build.

## Converting another `.py` character

The Python content path (the engine running `v2.py` / `guide.py`) was removed after the
conversion, so the converted YAML can no longer be compared against the Python build on `main`.
To convert another character, check out the tag taken just before the removal:

```
git checkout pre-1b-python-removal
```

There, convert (adapt `main.py`: `LIVE`, `SLUG`, and drop Elias's step-5 / step-8 rules), build
both ways and compare stories with `tests/story.py`, as `tests/test_story.py` does for Elias. Then
bring the YAML back to `main` and run `dnd-doc-builder validate` on it.

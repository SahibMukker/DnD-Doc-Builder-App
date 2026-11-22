"""Column-aware text extraction from the SRD 5.2.1 PDF, cached one JSON file per page.

    python -m tools.convert_srd.extract [--pages 36,113] [--force]

Output: .cache/srd-pages/NNN.json (NNN = PDF page index, 1-based), plus _meta.json (the PDF's
sha256 and the extractor version; a mismatch re-extracts). Each page:

  index, printed      PDF page index and the printed page number from the footer
  layout              "two_column" or "single" (no clear gutter, e.g. the legal page)
  bands               [{kind: cols | full, top, bottom}] from the top of the page down
  lines               in reading order: [{col: L | R | F, base, x0, x1, size, text, spans, table}]
                      spans: [[text, font, size]] (font without its subset prefix, e.g. Cambria-Italic)
                      table: index into tables, or null
  tables              [{col, top, bottom, columns: [x boundaries], rows: [{top, bottom, shaded,
                      cells: [text per column]}]}]

How it works:
  1. Baselines come from each character's text matrix (`top` is unreliable: the bold-italic
     run-in headings report a top ~22 pt above their line).
  2. The footer line ("113  System Reference Document 5.2.1") is removed; its number is `printed`.
  3. Tables: the SRD shades alternate table rows. Shaded rectangles with the same column
     boundaries form a table; unshaded rows are the gaps between shaded ones, plus one row height
     above (the header) and below (an unshaded last row) where text continues at table spacing.
  4. Full-width bands: tables whose shading spans both halves of the page, plus any line with
     text inside the gutter (a wide heading). Everything else is in the left or right column,
     split at the gutter's centre.
  5. Reading order: band by band from the top; in a two-column band, the left column, then the
     right. So an entry that runs from the bottom of the left column to the top of the right
     column (Bless, p. 113) reads in order.
  6. Lines: characters of one column grouped by baseline (1.5 pt tolerance), spaces from glyph
     gaps (over 0.15 x font size) or space glyphs.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import sys
from pathlib import Path

EXTRACTOR_VERSION = 14
REPO = Path(__file__).resolve().parents[2]
CACHE = REPO / ".cache" / "srd-pages"
SRD_PDF_IN_RESOURCES = Path("05-rules") / "SRD_CC_v5.2.1.pdf"

GUTTER = (294.0, 310.0)        # no column text in here (left column ends <= 292, right starts 313.5)
SPLIT_X = 301.5                # the gutter's centre
FOOTER_Y = 740.0               # baselines below this are the footer
LINE_TOL = 1.5
ROW_GAP = 17.0                 # table rows are ~15 pt apart
FOOTER_RE = re.compile(r"^(\d+)\s*System Reference Document 5\.2\.1$|^System Reference Document 5\.2\.1\s*(\d+)$")


def srd_pdf() -> Path:
    sys.path.insert(0, str(REPO / "src"))
    from dnd_doc_builder.paths import resources_dir
    return resources_dir() / SRD_PDF_IN_RESOURCES


@functools.lru_cache(maxsize=8)
def _sha256(path, mtime, size) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256(path) -> str:
    st = Path(path).stat()
    return _sha256(str(path), st.st_mtime_ns, st.st_size)


def font_name(c) -> str:
    return c["fontname"].split("+", 1)[-1]


# ---------------------------------------------------------------- characters -> lines
def _base(c, height):
    return round(height - c["matrix"][5], 2)


def _cluster(chars, tol=LINE_TOL):
    """Group characters (dicts with 'base') into lines by baseline."""
    lines = []
    for c in sorted(chars, key=lambda c: c["base"]):
        if lines and c["base"] - lines[-1][-1]["base"] <= tol:
            lines[-1].append(c)
        else:
            lines.append([c])
    return lines


def _line(chars, col):
    """One line: text with spaces from gaps, and font runs."""
    cs = sorted((c for c in chars if c["text"].strip()), key=lambda c: c["x0"])
    if not cs:
        return None
    text, spans, last = [], [], None
    spaced = {round(c["x0"], 1) for c in chars if not c["text"].strip()}
    for c in cs:
        sep = ""
        if last is not None:
            gap = c["x0"] - last["x1"]
            if gap > 0.15 * c["size"] or any(last["x1"] - 0.5 <= s <= c["x0"] + 0.5 for s in spaced):
                sep = " "
        f, s = font_name(c), round(c["size"], 1)
        if sep:
            text.append(sep)
            if spans:
                spans[-1][0] += sep
        text.append(c["text"])
        if spans and spans[-1][1] == f and spans[-1][2] == s:
            spans[-1][0] += c["text"]
        else:
            spans.append([c["text"], f, s])
        last = c
    base = round(sum(c["base"] for c in cs) / len(cs), 1)
    return {"col": col, "base": base, "x0": round(cs[0]["x0"], 1), "x1": round(cs[-1]["x1"], 1),
            "size": max(c["size"] for c in cs), "text": "".join(text), "spans": spans, "table": None}


def _words(chars):
    """Group a line's characters into words: (x_centre, text)."""
    cs = sorted((c for c in chars if c["text"].strip()), key=lambda c: c["x0"])
    out, cur = [], []
    for c in cs:
        if cur and c["x0"] - cur[-1]["x1"] > 0.15 * c["size"]:
            out.append(cur)
            cur = []
        cur.append(c)
    if cur:
        out.append(cur)
    return [((w[0]["x0"] + w[-1]["x1"]) / 2, "".join(c["text"] for c in w)) for w in out]


# ---------------------------------------------------------------- tables from shading
def _shaded_rows(page):
    """Shaded table rows: [(top, bottom, [x boundaries])], from the light grey rectangles. A row
    taller than 60 pt (a cell of many lines: the Fighter's Starting Equipment) counts only when two
    or more cells share it; a single tall rectangle is a sidebar box, not a table row."""
    rows = {}
    for r in page.rects:
        if r["width"] < 4 or r["height"] > 400:
            continue
        key = (round(r["top"], 1), round(r["bottom"], 1))
        rows.setdefault(key, []).append((round(r["x0"], 1), round(r["x1"], 1)))
    out = []
    for (top, bottom), xs in sorted(rows.items()):
        xs.sort()
        # rectangles at the same height in both columns are two tables: split at a gap across
        # the gutter (a table's own halves, like Reincarnate's two 1d10 columns, stay together)
        runs = [[xs[0]]]
        for x in xs[1:]:
            if x[0] - runs[-1][-1][1] > 10 and runs[-1][-1][1] < SPLIT_X < x[0]:
                runs.append([x])
            else:
                runs[-1].append(x)
        for run in runs:
            if bottom - top > 60 and len(run) < 2:
                continue
            out.append((top, bottom, [run[0][0]] + [x1 for _, x1 in run]))
    return out


def _side(x0, x1):
    if x0 < SPLIT_X - 10 and x1 > SPLIT_X + 10:
        return "F"
    return "L" if (x0 + x1) / 2 < SPLIT_X else "R"


def _tables(page, chars):
    """Tables from shaded rows: rows with the same outer edges (within 1.5 pt) and close together
    vertically form one table (inner boundaries differ where cells are merged: the table's columns
    are all of them); then the table grows by unshaded rows above and below."""
    def bridged(g, top):
        """Only table text between the last shaded row and this one (a multi-line unshaded row)."""
        gap_top = g["shaded"][-1][1]
        if top - gap_top <= ROW_GAP + 1:
            return True
        between = [c for c in chars if gap_top < c["base"] - 2 < top and g["x0"] - 2 <= c["x0"] <= g["x1"]]
        # a caption (10.5 pt) starts a new table
        new_table = any(c["size"] >= 10.4 for c in between)
        return top - gap_top <= 200 and _table_font(between) and not new_table

    groups = []
    for top, bottom, bounds in _shaded_rows(page):
        # the latest group with the same outer edges (the two columns' rows come interleaved)
        g = next((g for g in reversed(groups)
                  if abs(g["x0"] - bounds[0]) <= 1.5 and abs(g["x1"] - bounds[-1]) <= 1.5), None)
        if g and bridged(g, top):
            g["shaded"].append((top, bottom))
            g["bounds"] += bounds
        else:
            groups.append({"x0": bounds[0], "x1": bounds[-1], "bounds": list(bounds), "shaded": [(top, bottom)]})
    tables = []
    for gi, g in enumerate(groups):
        cols = []
        for b in sorted(g["bounds"]):
            if not cols or b - cols[-1] > 1.5:
                cols.append(b)
        side = _side(cols[0], cols[-1])
        x_lo, x_hi = cols[0] - 14, cols[-1] + 14
        inside = [c for c in chars if x_lo <= (c["x0"] + c["x1"]) / 2 <= x_hi]
        top, bottom = g["shaded"][0][0], g["shaded"][-1][1]
        others = [(o["shaded"][0][0], o["shaded"][-1][1]) for j, o in enumerate(groups) if j != gi
                  and o["x0"] < x_hi and o["x1"] > x_lo]
        bases = sorted({round(c["base"]) for c in inside})

        def at(b):
            return [c for c in inside if round(c["base"]) == b]

        def blocked(b):
            return any(a - 2 <= b - 2 <= z + 2 for a, z in others)

        # grow down: text continuing at table spacing (an unshaded last row), up to the next
        # table's caption
        while True:
            nxt = [b for b in bases if bottom < b <= bottom + ROW_GAP - 2]
            cs = [c for b in nxt for c in at(b)]
            if (not nxt or not _table_font(cs) or any(blocked(b) for b in nxt)
                    or any(c["size"] >= 10.4 for c in cs)):
                break
            bottom = max(nxt) + 4
        # grow up: header lines, then the caption (and stop there)
        while True:
            prv = [b for b in bases if top - ROW_GAP - 2 <= b < top]
            cs = [c for b in prv for c in at(b)]
            if not prv or not _table_font(cs) or any(blocked(b) for b in prv):
                break
            top = min(prv) - 9
            if any(c["size"] >= 10.4 for c in cs):
                break
        tables.append({"col": side, "top": round(top, 1), "bottom": round(bottom, 1), "columns": cols,
                       "shaded": g["shaded"], "caption": None, "rows": []})
    return tables


def _chunks(chars, gap=4.0):
    """A line's characters split at gaps wider than cell padding: [(x0, text)]."""
    cs = sorted((c for c in chars if c["text"].strip()), key=lambda c: c["x0"])
    out, cur = [], []
    for c in cs:
        if cur and c["x0"] - cur[-1]["x1"] > gap:
            out.append(cur)
            cur = []
        cur.append(c)
    if cur:
        out.append(cur)
    return [(w[0]["x0"], _line(w, "")["text"]) for w in out]


def _table_font(chars):
    """Table text: Gill Sans at table sizes (cells 9.2-9.5, captions 10.5), not body or headings."""
    return bool(chars) and all(font_name(c).startswith("GillSans") and c["size"] <= 10.6 for c in chars)


def _join_cell(parts):
    """A cell's lines: "Na-" + "ture" -> "Nature" (a lower-case continuation); else a space."""
    out = ""
    for p in parts:
        if re.search(r"[A-Za-z]-$", out) and p[:1].islower():
            out = out[:-1] + p
        else:
            out = f"{out} {p}" if out else p
    return out


def _fill_table(t, chars):
    """Rows (shaded, and the unshaded gaps between) with one text per column. A chunk of text
    (split at gaps wider than cell padding) goes in the column where it starts, so a merged cell
    (e.g. "Light Armor (1 Minute to Don or Doff)") stays in its first column. The caption (the
    10.5 pt line above the header) is split off."""
    edges = []
    prev = t["top"]
    for top, bottom in t["shaded"]:
        if top - prev > 3:
            edges.append((prev, top, False))
        edges.append((top, bottom, True))
        prev = bottom
    if t["bottom"] - prev > 3:
        edges.append((prev, t["bottom"], False))
    cols = t["columns"]
    for n, (top, bottom, shaded) in enumerate(edges):
        cells = [[] for _ in range(len(cols) - 1)]
        in_row = [c for c in chars if top <= c["base"] - 2 < bottom]
        lines = _cluster(in_row)
        if n == 0 and lines and t["caption"] is None and max(c["size"] for c in lines[0]) >= 10.4:
            t["caption"] = _line(lines[0], "")["text"]
            lines = lines[1:]
        for line in lines:
            for x0, text in _chunks(line):
                i = next((k for k in range(len(cells)) if x0 < cols[k + 1] - 1), len(cells) - 1)
                cells[i].append(text)
        if any(cells):
            t["rows"].append({"top": round(top, 1), "bottom": round(bottom, 1), "shaded": shaded,
                              "cells": [_join_cell(c) for c in cells]})
    del t["shaded"]


# ---------------------------------------------------------------- one page
def extract_page(page, index):
    h = page.height
    chars = [dict(c, base=_base(c, h)) for c in page.chars]
    body = [c for c in chars if c["base"] < FOOTER_Y]
    footer = [c for c in chars if c["base"] >= FOOTER_Y]
    printed = None
    for line in _cluster(footer, tol=3):
        ln = _line(line, "F")
        if ln:
            m = FOOTER_RE.match(ln["text"].strip())
            if m:
                printed = int(m.group(1) or m.group(2))
    visible = [c for c in body if c["text"].strip()]
    in_gutter = [c for c in visible if GUTTER[0] < (c["x0"] + c["x1"]) / 2 < GUTTER[1]]
    tables = _tables(page, visible)
    full = [(t["top"], t["bottom"]) for t in tables if t["col"] == "F"]
    table_spans = [(t["top"], t["bottom"]) for t in tables if t["col"] == "F"]
    # lines with text inside the gutter (outside full-width tables) are full width too
    stray = [c for c in in_gutter if not any(a <= c["base"] <= b for a, b in table_spans)]
    single = len(stray) > 40
    if single:
        full = [(0.0, FOOTER_Y)]
    else:
        for line in _cluster(stray):
            bs = [c["base"] for c in line]
            full.append((min(bs) - 3, max(bs) + 3))
    full = _merge(full)

    def band_of(c):
        return next((i for i, (a, b) in enumerate(full) if a <= c["base"] <= b), None)

    # assign characters: full-width band, else left / right column
    per_band = {}
    for c in body:
        b = band_of(c)
        if b is not None:
            key = ("F", b)
        else:
            col = "L" if (c["x0"] + c["x1"]) / 2 < SPLIT_X else "R"
            # the two-column region between full bands: which one?
            region = sum(1 for a, _ in full if a < c["base"])
            key = (col, region)
        per_band.setdefault(key, []).append(c)
    # reading order: regions from the top; region r (two-column) comes before full band r
    order = []
    for r in range(len(full) + 1):
        order += [("L", r), ("R", r)]
        if r < len(full):
            order.append(("F", r))
    lines = []
    for key in order:
        for group in _cluster(per_band.get(key, [])):
            ln = _line(group, key[0])
            if ln:
                lines.append(ln)
    for t in tables:
        tchars = [c for c in visible if t["top"] <= c["base"] - 2 < t["bottom"]
                  and t["columns"][0] - 14 <= (c["x0"] + c["x1"]) / 2 <= t["columns"][-1] + 14]
        _fill_table(t, tchars)
    for i, t in enumerate(tables):
        for ln in lines:
            if (t["top"] <= ln["base"] - 2 < t["bottom"] and (t["col"] == "F" or ln["col"] == t["col"])
                    and ln["x0"] >= t["columns"][0] - 14 and ln["x1"] <= t["columns"][-1] + 14):
                ln["table"] = i
    bands = []
    prev = 0.0
    for a, b in full:
        if a > prev:
            bands.append({"kind": "cols", "top": round(prev, 1), "bottom": round(a, 1)})
        bands.append({"kind": "full", "top": round(a, 1), "bottom": round(b, 1)})
        prev = b
    if prev < FOOTER_Y:
        bands.append({"kind": "cols", "top": round(prev, 1), "bottom": FOOTER_Y})
    return {"index": index, "printed": printed, "layout": "single" if single else "two_column",
            "bands": bands, "lines": lines, "tables": tables}


def _merge(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


# ---------------------------------------------------------------- cache
def _meta_ok(pdf):
    meta = CACHE / "_meta.json"
    if not meta.exists():
        return False
    m = json.loads(meta.read_text(encoding="utf-8"))
    return m.get("version") == EXTRACTOR_VERSION and m.get("sha256") == sha256(pdf)


def extract(pdf=None, pages=None, force=False, log=print):
    """Extract pages (default: all) into the cache; returns the page indexes written."""
    import pdfplumber
    pdf = Path(pdf or srd_pdf())
    CACHE.mkdir(parents=True, exist_ok=True)
    if force or not _meta_ok(pdf):
        for p in CACHE.glob("*.json"):
            p.unlink()
        (CACHE / "_meta.json").write_text(json.dumps({"version": EXTRACTOR_VERSION, "sha256": sha256(pdf),
                                                      "pdf": pdf.name}), encoding="utf-8")
    done = []
    with pdfplumber.open(pdf) as doc:
        want = range(1, len(doc.pages) + 1) if pages is None else pages
        for n in want:
            out = CACHE / f"{n:03d}.json"
            if out.exists():
                continue
            data = extract_page(doc.pages[n - 1], n)
            out.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
            done.append(n)
    if done:
        log(f"extracted {len(done)} page(s) into {CACHE}")
    return done


_OPEN = {}


@functools.lru_cache(maxsize=512)
def _cached(path, mtime):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def page(n, pdf=None):
    """One page's extraction (from the cache; extracted on first use)."""
    import pdfplumber
    pdf = Path(pdf or srd_pdf())
    path = CACHE / f"{n:03d}.json"
    if not _meta_ok(pdf):
        extract(pdf, pages=[], log=lambda *a: None)          # resets the cache
    if not path.exists():
        doc = _OPEN.get(pdf) or _OPEN.setdefault(pdf, pdfplumber.open(pdf))
        path.write_text(json.dumps(extract_page(doc.pages[n - 1], n), ensure_ascii=False, indent=0), encoding="utf-8")
    return _cached(str(path), path.stat().st_mtime_ns)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pages", help="comma-separated page indexes (default: all)")
    ap.add_argument("--force", action="store_true", help="re-extract even if the cache is current")
    ap.add_argument("--pdf", help="the SRD PDF (default: <resources>/05-rules/SRD_CC_v5.2.1.pdf)")
    a = ap.parse_args(argv)
    pages = [int(x) for x in a.pages.split(",")] if a.pages else None
    extract(a.pdf, pages=pages, force=a.force)


if __name__ == "__main__":
    main()

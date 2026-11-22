"""Text lines of a private book PDF (the 2024 Player's Handbook in dnd-app-resources/private/books/),
cached in .cache/private-books/<source>/ (gitignored). Local only: nothing here is committed.

The copy's text layer is OCR-like (every word "Helvetica", no bold / italic, some misread
letters), so lines are rebuilt from word positions: words with the same top (within 3 pt) in the
same column (split at the page's middle) form a line; a page reads left column, then right.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CACHE = REPO / ".cache" / "private-books"
VERSION = 1


def book_pdf(resources: Path) -> Path | None:
    books = sorted((resources / "private" / "books").glob("*Player*Handbook*.pdf"))
    return books[0] if books else None


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _lines(page) -> list[dict]:
    mid = page.width / 2
    words = page.extract_words(extra_attrs=["size"], keep_blank_chars=False, use_text_flow=False)
    cols = {"L": [], "R": []}
    for w in words:
        cols["L" if (w["x0"] + w["x1"]) / 2 < mid else "R"].append(w)
    out = []
    for col in ("L", "R"):
        ws = sorted(cols[col], key=lambda w: (round(w["top"]), w["x0"]))
        cur, top = [], None
        for w in ws:
            if top is not None and abs(w["top"] - top) > 3:
                out.append(_line(col, cur))
                cur = []
            if not cur:
                top = w["top"]
            cur.append(w)
        if cur:
            out.append(_line(col, cur))
    return out


def _line(col, ws):
    ws = sorted(ws, key=lambda w: w["x0"])
    return {"col": col, "top": round(min(w["top"] for w in ws), 1), "x0": round(ws[0]["x0"], 1),
            "size": round(max(w["size"] for w in ws), 1), "text": " ".join(w["text"] for w in ws)}


def extract(pdf: Path, source="phb-2024", log=print) -> Path:
    """Every page's lines into .cache/private-books/<source>/NNN.json (once per PDF sha256)."""
    import pdfplumber
    out = CACHE / source
    out.mkdir(parents=True, exist_ok=True)
    meta = out / "_meta.json"
    digest = sha256(pdf)
    if meta.exists():
        m = json.loads(meta.read_text(encoding="utf-8"))
        if m.get("sha256") == digest and m.get("version") == VERSION:
            return out
    for p in out.glob("*.json"):
        p.unlink()
    with pdfplumber.open(pdf) as doc:
        for i, page in enumerate(doc.pages, 1):
            (out / f"{i:03d}.json").write_text(json.dumps({"index": i, "lines": _lines(page)}, ensure_ascii=False),
                                              encoding="utf-8")
        n = len(doc.pages)
    meta.write_text(json.dumps({"sha256": digest, "pages": n, "version": VERSION}), encoding="utf-8")
    log(f"extracted {n} page(s) into {out}")
    return out


def pages(source="phb-2024") -> dict[int, list[dict]]:
    out = {}
    for p in sorted((CACHE / source).glob("[0-9]*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out[d["index"]] = d["lines"]
    return out


def meta(source="phb-2024") -> dict:
    return json.loads((CACHE / source / "_meta.json").read_text(encoding="utf-8"))

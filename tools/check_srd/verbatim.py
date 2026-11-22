"""Verbatim check: every text paragraph of every SRD entry appears in the PDF's text of its cited
page(s).

    python -m tools.check_srd.verbatim [--entry spell:bless] [--report]

For each entry, the haystack is the cached text (tools/convert_srd/extract.py) of its page(s), in
reading order, pages joined. Each paragraph (Markdown-lite markup removed) must be a substring of
it after normalising, on both sides:
  - whitespace (runs of spaces / line breaks -> one space)
  - curly quotes -> straight, ligatures (ﬁ ﬂ ﬀ ﬃ ﬄ) -> letters, no-break / soft hyphens
  - end-of-line hyphenation: the PDF side joins "Ne-" + "crotic" into "Necrotic"; a hyphen between
    two letters in the entry's text may then be missing in the PDF text (so "self-important",
    broken at a line end in the PDF, still matches). A hyphen the entry lacks is not forgiven.
Paragraphs are: `text` strings, `higher_level`, and the text of features, options and traits.
Table cells (captions, column labels, cells) are checked too: each equals a cell the extractor
found in a table on its pages, or appears in their text (a stat block's ability names: ignoring
case, since the PDF text layer has their small capitals in mixed case: "dex", "WiS").

Exceptions: tools/check_srd/exceptions.yaml (each with a reason and a page).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from dnd_doc_builder import markdown_lite  # noqa: E402
from tools.convert_srd import extract  # noqa: E402

LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}
QUOTES = {"’": "'", "‘": "'", "“": '"', "”": '"'}


def normalise(s: str) -> str:
    for a, b in {**LIGATURES, **QUOTES}.items():
        s = s.replace(a, b)
    s = s.replace("­", "").replace(" ", " ").replace(" ", " ")
    return " ".join(s.split())


def join_lines(texts) -> str:
    """Lines of the PDF joined: a line ending in letter + '-' followed by a letter is joined
    without the hyphen; a line ending in a closed-up em dash ('type—') joins without a space;
    otherwise with a space."""
    out = ""
    for t in texts:
        t = t.strip()
        if not t:
            continue
        if re.search(r"[A-Za-z]-$", out) and t[:1].isalpha():
            out = out[:-1] + t
        elif re.search(r"\S—$", out) and t[:1].isalnum():
            out = out + t
        else:
            out = f"{out} {t}" if out else t
    return out


def _prose(ln) -> bool:
    """Body text: not a table line, and not Gill Sans (sidebars, stat lines) below heading size."""
    return ln["table"] is None and not (ln["spans"][0][1].startswith("GillSans") and ln["size"] < 11.5)


def page_text(n: int, tables=True) -> str:
    """The page's text in reading order; tables=False keeps only body text (a paragraph that
    runs on past a full-width class table or a sidebar box is then contiguous)."""
    return join_lines(ln["text"] for ln in extract.page(n)["lines"] if tables or _prose(ln))


def haystack(pages, tables=True) -> str:
    return normalise(join_lines(page_text(n, tables) for n in pages))


def plain(md: str) -> str:
    """Markdown-lite text with the markup removed."""
    out = []
    for t in markdown_lite.tokens(md):
        if t[0] == "text":
            out.append(t[1])
        elif t[0] == "br":
            out.append(" ")
    return "".join(out)


def needle(md: str) -> re.Pattern:
    """A paragraph as a pattern. A paragraph that is one bold run (a heading inside an entry, e.g.
    a sidebar's small-capital title) matches ignoring case."""
    text = normalise(plain(md))
    pat = re.escape(text)
    pat = re.sub(r"(?<=[A-Za-z])\\-(?=[A-Za-z])", "-?", pat)
    heading = re.fullmatch(r"\*\*[^*]+\*\*", md.strip()) is not None
    return re.compile(pat, re.IGNORECASE if heading else 0)


def paragraphs(entry: dict):
    """(path, Markdown-lite paragraph) for every checked paragraph of an entry (a plain dict)."""
    def walk(v, path):
        if isinstance(v, dict):
            for k, x in v.items():
                if k == "text" and isinstance(x, list):
                    for i, item in enumerate(x):
                        if isinstance(item, str):
                            yield path + (k, i), item
                elif k == "higher_level" and isinstance(x, str):
                    yield path + (k,), x
                elif isinstance(x, (dict, list)):
                    yield from walk(x, path + (k,))
        elif isinstance(v, list):
            for i, x in enumerate(v):
                yield from walk(x, path + (i,))
    yield from walk(entry, ())


ABILITY_GRID = ["", "", "MOD", "SAVE"]          # a stat block's ability table (tools/convert_srd/statblock.py)


def table_cells(entry: dict):
    """(path, cell text, case-insensitive?) for every non-empty cell, caption and column label of
    every table in an entry's text (features, options and traits included)."""
    def walk(v, path):
        if isinstance(v, dict):
            if "table" in v and isinstance(v["table"], dict) and "rows" in v["table"]:
                t = v["table"]
                grid = t["columns"] == ABILITY_GRID
                if t.get("caption"):
                    yield path + ("caption",), t["caption"], False
                for j, c in enumerate(t["columns"]):
                    if c:
                        yield path + ("columns", j), c, False
                for i, row in enumerate(t["rows"]):
                    for j, c in enumerate(row):
                        if c not in (None, ""):
                            yield path + ("rows", i, j), str(c), grid and j == 0
                return
            for k, x in v.items():
                if k != "table":
                    yield from walk(x, path + (k,))
        elif isinstance(v, list):
            for i, x in enumerate(v):
                yield from walk(x, path + (i,))
    for k in ("text", "features", "traits", "options"):
        if k in entry:
            yield from walk(entry[k], (k,))


def pdf_cells(pages) -> set[str]:
    """Every cell, caption and header the extractor found in the tables of these pages, normalised."""
    out = set()
    for n in pages:
        for t in extract.page(n)["tables"]:
            if t.get("caption"):
                out.add(normalise(t["caption"]))
            for r in t["rows"]:
                out.update(normalise(c) for c in r["cells"] if c.strip())
    return out


def cell_found(text: str, hay: str, cells: set[str], case_insensitive=False) -> bool:
    """A table cell is verbatim if it is a cell of a PDF table on its pages, or is in their text."""
    t = normalise(plain(text))
    if case_insensitive:
        return t.lower() in hay.lower()
    return t in cells or bool(needle(text).search(hay))


def check_entry(entry: dict, pages) -> list[str]:
    """Problems (empty: every paragraph is in the PDF text of `pages`)."""
    hay = haystack(pages)
    out = []
    for path, md in paragraphs(entry):
        if not needle(md).search(hay):
            out.append(f"{entry['kind']}:{entry['id']}: {'.'.join(map(str, path))}: not found on page(s) "
                       f"{', '.join(map(str, pages))}: {plain(md)[:90]!r}")
    return out


def closest(md: str, pages, width=60) -> str:
    """Where the paragraph stops matching: the longest matching prefix, and what the PDF has next."""
    hay = haystack(pages)
    text = normalise(plain(md))
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if needle(text[:mid].replace("*", "\\*")).search(hay):
            lo = mid
        else:
            hi = mid - 1
    m = needle(text[:lo].replace("*", "\\*")).search(hay) if lo else None
    nxt = hay[m.end():m.end() + width] if m else hay[:width]
    return f"matches {lo}/{len(text)} chars; entry continues {text[lo:lo + width]!r}; PDF has {nxt!r}"


def main(argv=None):
    from tools.check_srd.run import run
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--entry", action="append", default=[], help="kind:id (repeatable; default: all)")
    a = ap.parse_args(argv)
    return run(only=a.entry, checks=("verbatim",))


if __name__ == "__main__":
    sys.exit(main())

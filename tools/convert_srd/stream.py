"""The converter's view of the extracted pages: one stream of lines across pages, and the rules
for turning body lines into Markdown-lite paragraphs.

Paragraphs (body text is Cambria):
  - a new paragraph starts at a first-line indent (8 pt), a bullet (•), after a heading, or after
    a tagline (a single all-italic line without closing punctuation, e.g. a subclass's motto)
  - a bullet's continuation lines are indented 11.5 pt
  - a paragraph continues across a column or page break when the next line isn't indented
  - font runs become markup: bold and bold italic -> **x**, italic -> *x*
  - end-of-line hyphens: "x-" + "y" is joined as "x-y" when that compound appears elsewhere in
    the SRD (mid-line), or when y starts with a capital; as "xy" otherwise
  - an em dash at a line end joins the next line without a space ("type—" + "Celestial"): the
    SRD sets em dashes closed up in prose
  - sidebars (boxed Gill Sans text, inset 9.2 pt: "Breaking Your Oath"): indents are measured from
    the box; the title (small capitals) is its own paragraph; its case comes from the letter sizes
    (full-size: capital), since the text layer has the glyphs in mixed case ("BrEakinG your oatH")
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass

from . import extract

COL_LEFT = {"L": 63.0, "R": 313.5, "F": 63.0}
BODY_FONTS = ("Cambria",)
WORD = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)+|[A-Za-z]+")


@dataclass
class Line:
    page: int
    col: str
    base: float
    x0: float
    x1: float
    size: float
    text: str
    spans: list
    table: int | None

    @property
    def font(self):
        return self.spans[0][1]

    @property
    def indent(self):
        return self.x0 - COL_LEFT[self.col]

    def is_body(self):
        return self.table is None and all(s[1].startswith(BODY_FONTS) for s in self.spans if s[0].strip())

    def heading(self, size=None):
        f = self.font
        ok = f.startswith("GillSans-SemiBold") and self.table is None
        return ok and (size is None or abs(self.size - size) < 0.3)

    def __repr__(self):
        return f"<p{self.page} {self.col} {self.base} {self.font} {self.size}: {self.text[:50]}>"


def lines(pages) -> list[Line]:
    out = []
    for n in pages:
        for ln in extract.page(n)["lines"]:
            out.append(Line(n, ln["col"], ln["base"], ln["x0"], ln["x1"], ln["size"], ln["text"], ln["spans"], ln["table"]))
    return out


def table(page, index):
    return extract.page(page)["tables"][index]


# ---------------------------------------------------------------- hyphenation
@functools.lru_cache(maxsize=1)
def vocabulary():
    """(compounds seen mid-line, e.g. 'self-important'; plain words seen) over the whole SRD."""
    # every page of the PDF (extracted if missing): a partial cache must not change the result
    from dnd_doc_builder.rules.loader import DATA_DIR, load_dataset
    compounds, words = set(), set()
    for n in range(1, load_dataset(DATA_DIR / "srd-5.2.1").pdf_pages + 1):
        for ln in extract.page(n)["lines"]:
            t = ln["text"].rstrip()
            if t.endswith("-"):
                t = t.rsplit(" ", 1)[0] if " " in t else ""
            for w in WORD.findall(t):
                (compounds if "-" in w else words).add(w.lower())
    return compounds, words


def join_hyphen(left: str, right: str) -> str:
    """'Ne-' + 'crotic' -> 'Necrotic'; 'self-' + 'important' -> 'self-important'."""
    a = re.search(r"([A-Za-z]+(?:-[A-Za-z]+)*)-$", left)
    b = re.match(r"[A-Za-z]+", right)
    if not a or not b:
        return left + right
    compounds, words = vocabulary()
    x, y = a.group(1), b.group(0)
    if f"{x}-{y}".lower() in compounds or y[0].isupper():
        return left + right
    return left[:-1] + right


# ---------------------------------------------------------------- runs -> Markdown-lite
def _style(font):
    if "Bold" in font:                    # Bold, BoldItalic, SemiBold: Markdown-lite has no bold italic
        return "b"
    if "Italic" in font:
        return "i"
    return ""


SIDEBAR_INSET = 9.2
SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of", "on", "or", "the", "to", "with"}


def small_caps(t: str) -> str:
    """Small-capital text as title case ("ExpandinG and rEplacinG a spEllBook" -> "Expanding and
    Replacing a Spellbook")."""
    words = t.split(" ")
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        out.append(lw if i and lw in SMALL_WORDS else lw[:1].upper() + lw[1:])
    return " ".join(out)


def _sc_case(span, ln) -> str:
    """A small-capital span's real case: full-size letters are capitals, smaller ones lower case
    (the text layer's case is unreliable: "BrEakinG your oatH")."""
    big = max(s[2] for s in ln.spans if "-SC" in s[1])
    return span[0].upper() if span[2] >= big - 0.5 else span[0].lower()


def is_sidebar(ln) -> bool:
    return ln.table is None and ln.font.startswith("GillSans") and not ln.heading()


def is_small_caps_title(ln) -> bool:
    return all("-SC" in s[1] for s in ln.spans if s[0].strip())


def _escape(t):
    return t.replace("\\", "\\\\").replace("*", "\\*")


def runs_of(line_list):
    """[(text, style)] for a list of lines, joined (hyphens resolved, spaces between lines)."""
    runs = []
    for ln in line_list:
        spans = [(_sc_case(s, ln) if "-SC" in s[1] else s[0], _style(s[1])) for s in ln.spans]
        if runs:
            prev_text = runs[-1][0]
            if re.search(r"[A-Za-z]-$", prev_text.rstrip()) and spans and spans[0][0][:1].isalpha():
                joined = join_hyphen(prev_text.rstrip(), spans[0][0])
                head_len = len(joined) - len(spans[0][0])
                runs[-1] = (joined[:head_len], runs[-1][1])
            elif re.search(r"\S—$", prev_text.rstrip()) and spans and spans[0][0][:1].isalnum():
                runs[-1] = (runs[-1][0].rstrip(), runs[-1][1])
            else:
                runs[-1] = (runs[-1][0].rstrip() + " ", runs[-1][1])
        runs.extend(spans)
    return runs


def markup(runs) -> str:
    """Runs -> Markdown-lite, with markers tight around the styled words."""
    merged = []
    for t, st in runs:
        if merged and (merged[-1][1] == st or not t.strip()):
            merged[-1] = (merged[-1][0] + t, merged[-1][1])
        else:
            merged.append((t, st))
    out = []
    for t, st in merged:
        if not st:
            out.append(_escape(t))
            continue
        lead = t[:len(t) - len(t.lstrip())]
        trail = t[len(t.rstrip()):]
        core = t.strip()
        if not core:
            out.append(t)
            continue
        mark = "**" if st == "b" else "*"
        out.append(f"{lead}{mark}{_escape(core)}{mark}{trail}")
    return " ".join("".join(out).split())


def run_in_label(ln) -> bool:
    """The line starts with a bold run-in label ending in a period ("Create Water. You ...")."""
    first = next((s for s in ln.spans if s[0].strip()), None)
    return bool(first and "Bold" in first[1] and re.match(r"^\s*[A-Z][^.]{0,60}\.", first[0]))


def paragraphs(body_lines) -> list[str]:
    """Body lines -> Markdown-lite paragraphs (see the module docstring). A hanging-indent option
    (a flush line starting with a bold run-in label, its continuation lines indented 8 pt, e.g.
    Create or Destroy Water's "Create Water.") is one paragraph."""
    paras, cur = [], []
    bullet = False
    hanging = False
    for ln in body_lines:
        ind = ln.indent - (SIDEBAR_INSET if is_sidebar(ln) else 0)
        title = is_small_caps_title(ln)
        after_title = bool(cur) and is_small_caps_title(cur[-1])
        starts = ln.text.lstrip().startswith("•")
        # a tagline: a one-line paragraph all in italic, without closing punctuation
        tagline = (len(cur) == 1 and all("Italic" in s[1] for s in cur[0].spans if s[0].strip())
                   and not cur[0].text.rstrip().endswith((".", ",", ";", ":")))
        flush_label = ind < 2 and run_in_label(ln)
        if cur and len(cur) == 1 and cur[0].indent < 2 and run_in_label(cur[0]) and 6 <= ind < 10.5 \
                and not run_in_label(ln) and cur[0].col == ln.col:
            hanging = True                             # the second line of a hanging-indent option
        new = (not cur or starts or tagline or title or after_title or 6 <= ind < 10.5
               or (ind >= 10.5 and not bullet))
        if hanging and 6 <= ind < 10.5 and not run_in_label(ln):
            new = False
        if flush_label and cur and not bullet:
            new = True
        if 10.5 <= ind < 14 and bullet:
            new = False
        if new and cur:
            paras.append(markup(runs_of(cur)))
            cur = []
        if new:
            bullet = starts
            hanging = False
        cur.append(ln)
    if cur:
        paras.append(markup(runs_of(cur)))
    return paras


# ---------------------------------------------------------------- blocks (paragraphs and tables)
class ConvertError(ValueError):
    pass


def table_block(t, header=True) -> dict | None:
    """An extracted table -> {table: {caption?, columns, rows}}. header=False: the table has no
    header row (e.g. Core Cleric Traits: label / value rows); its columns are left blank."""
    rows = [r["cells"] for r in t["rows"]]
    if not rows:
        return None
    if header:
        cols, body = rows[0], rows[1:]
    else:
        cols, body = [""] * len(rows[0]), rows
    tb = {"columns": cols, "rows": body}
    if t.get("caption"):
        tb = {"caption": t["caption"], **tb}
    return {"table": tb}


def blocks(body_lines, skip_tables=(), header=True) -> list:
    """Body lines -> text items: Markdown-lite paragraphs and {table: ...} blocks, in order.
    skip_tables: (page, table index) pairs to leave out (e.g. a class table stored elsewhere)."""
    items, para, seen = [], [], set(skip_tables)

    def flush():
        if para:
            items.extend(paragraphs(para))
            para.clear()

    from . import statblock
    body_lines = list(body_lines)
    i = 0
    while i < len(body_lines):
        ln = body_lines[i]
        i += 1
        if ln.table is not None:
            key = (ln.page, ln.table)
            if key not in seen:
                flush()
                seen.add(key)
                tb = table_block(table(ln.page, ln.table), header=header)
                if tb is None and statblock.is_title(ln):
                    # a stat block: its title bar is a caption-only table (statblock.py)
                    j = i
                    while j < len(body_lines) and statblock.is_part(body_lines[j]):
                        seen.add((body_lines[j].page, body_lines[j].table))
                        j += 1
                    items.extend(statblock.parse(ln, body_lines[i:j]))
                    i = j
                    continue
                if tb is None:
                    raise ConvertError(f"p. {ln.page}: an empty table at {ln.text[:40]!r}")
                items.append(tb)
            continue
        para.append(ln)
    flush()
    return items

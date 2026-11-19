"""Layout kit for the "Playing <name>" guide.

The block renderer (content_render.py) turns a character's guide/ YAML into calls to these
helpers, inside one `build_state()` per guide, then calls build_guide(...).
Look: US Letter, 0.6 in margins, Carlito / Caladea, a cover with a green band and gold rule,
clickable contents coloured per section, every numbered section on a new page in its own colour
(header bar, table headings, callouts, top page band); footer shows the section name and page.
"""
import contextlib
import contextvars
import math

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Table,
                                TableStyle, Flowable, KeepTogether, PageBreak, CondPageBreak)
from reportlab.platypus.tableofcontents import TableOfContents


from .common import register_fonts, sgn  # noqa: E402
# Every paragraph goes through the markup allowlist (markdown_lite.check_paragraph_markup).
from .markdown_lite import GuardedParagraph as Paragraph  # noqa: E402,F811

register_fonts()

INK = colors.HexColor("#23262B")
MUTED = colors.HexColor("#5F6470")
LINE = colors.HexColor("#D9D5CC")
PAPER = colors.HexColor("#FAF8F4")
WHITE = colors.white

PAGE_W, PAGE_H = letter
M = 0.6 * inch
CW = PAGE_W - 2 * M


def tint(c, t):
    """Blend colour c with white; t = 0 (white) .. 1 (colour)."""
    return colors.Color(1 - (1 - c.red) * t, 1 - (1 - c.green) * t, 1 - (1 - c.blue) * t)


class State:
    """What the story helpers carry from one call to the next while a guide is built: the
    current section's colour (h3, bullets, tables and callouts use it) and title."""

    def __init__(self):
        self.color = colors.HexColor("#2E5A4C")
        self.section = ""


_STATE: contextvars.ContextVar[State] = contextvars.ContextVar("guide_lib_state")


@contextlib.contextmanager
def build_state():
    """A fresh State for one guide build: every story helper call happens inside one (the block
    renderer opens it around a build), so no build can see another's section colour."""
    token = _STATE.set(State())
    try:
        yield _STATE.get()
    finally:
        _STATE.reset(token)


def _st() -> State:
    try:
        return _STATE.get()
    except LookupError:
        raise RuntimeError("guide_lib story helpers run inside `with guide_lib.build_state():` "
                           "(one per guide build)") from None


def S(name, **kw):
    base = dict(fontName="Body", fontSize=9.6, leading=13, textColor=INK)
    base.update(kw)
    return ParagraphStyle(name, **base)


body = S("body", spaceAfter=4)
small = S("small", fontSize=8.6, leading=11.2)
tiny = S("tiny", fontSize=7.6, leading=9.6, textColor=MUTED)
cell = S("cell", fontSize=8.6, leading=11)
cellb = S("cellb", fontName="Body-B", fontSize=8.6, leading=11)
th = S("th", fontName="Body-B", fontSize=8.4, leading=10.5, textColor=WHITE)
bul = S("bul", leftIndent=13, bulletIndent=2, spaceAfter=2.5)
num = S("num", leftIndent=15, bulletIndent=0, spaceAfter=2.5)


def P(t, st=body):
    return Paragraph(t, st)


# ---------- section bar ----------
class SectionBar(Flowable):
    def __init__(self, number, title, sub, color):
        super().__init__()
        self.number, self.title, self.sub, self.color = number, title, sub, color
        self.h = 46

    def wrap(self, aw, ah):
        self.width = aw
        return aw, self.h + 10

    def draw(self):
        c = self.canv
        c.setFillColor(self.color)
        c.roundRect(0, 10, self.width, self.h, 6, stroke=0, fill=1)
        if self.number:
            c.setFillColor(tint(self.color, 0.55))
            c.roundRect(10, 18, 30, 30, 5, stroke=0, fill=1)
            c.setFillColor(WHITE)
            c.setFont("Head", 15)
            c.drawCentredString(25, 28, str(self.number))
            x = 52
        else:
            x = 16
        c.setFillColor(WHITE)
        c.setFont("Head", 17)
        c.drawString(x, 32, self.title)
        if self.sub:
            c.setFont("Body-I", 9.5)
            c.setFillColor(tint(WHITE, 0.0) if False else colors.Color(1, 1, 1, 0.85))
            c.drawString(x, 18, self.sub)


def section(number, title, sub, color, toc_title=None):
    st = _st()
    st.color = color
    st.section = title
    bar = SectionBar(number, title, sub, color)
    bar.toc = (f"{number}. {title}" if number else title) if toc_title is None else toc_title
    bar.toc_color = color
    bar.sec_title = title
    return [bar, Spacer(1, 2)]


def h3(text):
    st = S("h3", fontName="Head", fontSize=12, leading=15, textColor=_st().color, spaceBefore=8, spaceAfter=4, keepWithNext=1)
    return P(text, st)


def para(t):
    return P(t, body)


def bullets(items, style=None):
    out = []
    for i in items:
        base = bul if style is None else style
        st = ParagraphStyle("b", parent=base, bulletColor=_st().color, leftIndent=13, bulletIndent=2, spaceAfter=2.5)
        out.append(Paragraph(i, st, bulletText="•"))
    return out


def numbered(items):
    out = []
    for n, i in enumerate(items, 1):
        st = ParagraphStyle("n", parent=num, bulletColor=_st().color, bulletFontName="Body-B")
        out.append(Paragraph(i, st, bulletText=f"{n}."))
    return out


class Box(Flowable):
    """A checklist tick box, outlined in the section colour current when it was made."""

    def __init__(self, size=8.5, color=None):
        super().__init__()
        self.size = size
        self._color = color if color is not None else _st().color

    def wrap(self, aw, ah):
        return self.size, self.size

    def draw(self):
        self.canv.setStrokeColor(self._color)
        self.canv.setLineWidth(0.9)
        self.canv.roundRect(0, 0, self.size, self.size, 1.5, stroke=1, fill=0)


def checklist(items):
    rows = []
    for i in items:
        rows.append([Box(), P(i, body)])
    t = Table(rows, colWidths=[16, CW - 16])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                           ("TOPPADDING", (0, 0), (0, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    return [t]


def _cellify(v, bold=False):
    if isinstance(v, Flowable):
        return v
    return P(f"<b>{v}</b>" if bold and v else v, cell)


def tbl(rows, widths, bold_first=True, header=True, highlight_rows=()):
    """rows: list of lists of strings; widths: fractions of CW."""
    color = _st().color
    data = []
    for r, row in enumerate(rows):
        if header and r == 0:
            data.append([P(c, th) for c in row])
        else:
            data.append([_cellify(c, bold_first and j == 0) for j, c in enumerate(row)])
    t = Table(data, colWidths=[w * CW for w in widths], repeatRows=1 if header else 0)
    st = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("BOX", (0, 0), (-1, -1), 0.6, tint(color, 0.35)),
    ]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), color)]
    start = 1 if header else 0
    for r in range(start, len(data)):
        if (r - start) % 2 == 1:
            st.append(("BACKGROUND", (0, r), (-1, r), tint(color, 0.07)))
    for r in highlight_rows:
        st.append(("BACKGROUND", (0, r), (-1, r), tint(color, 0.18)))
    t.setStyle(TableStyle(st))
    return [t, Spacer(1, 6)]


def callout(content, title=None, strong=False):
    color = _st().color
    parts = []
    if title:
        parts.append(P(f"<font name='Head' color='{color.hexval().replace('0x', '#')}'>{title}</font>", S("ct", fontSize=10.5, leading=13)))
    if isinstance(content, str):
        parts.append(P(content, small))
    else:
        parts += content
    t = Table([[parts]], colWidths=[CW])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), tint(color, 0.16 if strong else 0.09)),
        ("LINEBEFORE", (0, 0), (0, -1), 3, color),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return [t, Spacer(1, 7)]


def gap(h=6):
    return Spacer(1, h)


# ---------- document ----------
class GuideDoc(BaseDocTemplate):
    def __init__(self, fn, footer="", **kw):
        super().__init__(fn, pagesize=letter, leftMargin=M, rightMargin=M,
                         topMargin=0.62 * inch, bottomMargin=0.62 * inch, **kw)
        self.footer = footer
        frame = Frame(M, 0.62 * inch, CW, PAGE_H - 1.24 * inch, id="f",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.cur_color = colors.HexColor("#2E5A4C")
        self.cur_title = ""
        self.addPageTemplates([
            PageTemplate(id="cover", frames=[frame], onPage=self._cover_bg),
            PageTemplate(id="body", frames=[frame], onPageEnd=self._decor),
        ])

    def afterFlowable(self, fl):
        if isinstance(fl, SectionBar):
            self.cur_color = fl.toc_color
            self.cur_title = fl.sec_title
            key = f"sec{id(fl)}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(fl.toc, key, level=0)
            hexc = fl.toc_color.hexval().replace("0x", "#")
            self.notify("TOCEntry", (0, f"<font color='{hexc}'><b>{fl.toc}</b></font>", self.page, key))

    def _cover_bg(self, c, doc):
        c.saveState()
        g = colors.HexColor("#2E5A4C")
        c.setFillColor(g)
        c.rect(0, PAGE_H - 2.9 * inch, PAGE_W, 2.9 * inch, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#A88334"))
        c.rect(0, PAGE_H - 2.98 * inch, PAGE_W, 0.08 * inch, stroke=0, fill=1)
        c.restoreState()

    def _decor(self, c, doc):
        c.saveState()
        col = self.cur_color
        c.setFillColor(col)
        c.rect(0, PAGE_H - 7, PAGE_W, 7, stroke=0, fill=1)
        c.setFillColor(tint(col, 0.35))
        c.rect(0, PAGE_H - 9, PAGE_W, 2, stroke=0, fill=1)
        c.setFont("Body", 7.8)
        c.setFillColor(MUTED)
        c.drawString(M, 0.36 * inch, self.footer)
        c.setFillColor(col)
        c.setFont("Body-B", 7.8)
        c.drawRightString(PAGE_W - M - 34, 0.36 * inch, self.cur_title)
        c.setFillColor(MUTED)
        c.setFont("Body", 7.8)
        c.drawRightString(PAGE_W - M, 0.36 * inch, f"{doc.page}")
        c.restoreState()


def make_toc():
    toc = TableOfContents()
    toc.levelStyles = [S("toc0", fontName="Body", fontSize=11, leading=17, leftIndent=0, firstLineIndent=0)]
    toc.dotsMinLevel = 0
    return toc


# ---------- diagrams ----------
EDGE = colors.HexColor("#9AA0A6")



class _Diagram(Flowable):
    W = 760
    H = 500

    def __init__(self, color):
        super().__init__()
        self.color = color
        self.s = CW / self.W

    def wrap(self, aw, ah):
        return CW, self.H * self.s

    # helpers in design units, y measured from the top
    def Y(self, y):
        return self.H - y

    def rect(self, x, y, w, h, fill=WHITE, stroke=EDGE, sw=1.25, r=8):
        c = self.canv
        c.setFillColor(fill)
        c.setStrokeColor(stroke)
        c.setLineWidth(sw)
        c.roundRect(x, self.Y(y + h), w, h, r, stroke=1, fill=1)

    def text(self, x, y, t, size=13, bold=False, color=INK, anchor="middle"):
        c = self.canv
        c.setFillColor(color)
        c.setFont("Body-B" if bold else "Body", size)
        if anchor == "middle":
            c.drawCentredString(x, self.Y(y), t)
        elif anchor == "end":
            c.drawRightString(x, self.Y(y), t)
        else:
            c.drawString(x, self.Y(y), t)

    def arrow(self, x1, y1, x2, y2):
        c = self.canv
        c.setStrokeColor(EDGE)
        c.setFillColor(EDGE)
        c.setLineWidth(1.25)
        c.line(x1, self.Y(y1), x2, self.Y(y2))
        # head
        ang = math.atan2(self.Y(y2) - self.Y(y1), x2 - x1)
        L = 9
        p = c.beginPath()
        p.moveTo(x2, self.Y(y2))
        p.lineTo(x2 - L * math.cos(ang - 0.4), self.Y(y2) - L * math.sin(ang - 0.4))
        p.lineTo(x2 - L * math.cos(ang + 0.4), self.Y(y2) - L * math.sin(ang + 0.4))
        p.close()
        c.drawPath(p, stroke=0, fill=1)

    def draw(self):
        self.canv.saveState()
        self.canv.scale(self.s, self.s)
        self.paint()
        self.canv.restoreState()


class TurnFlow(_Diagram):
    """Turn-decision flowchart: each question, if yes, points to an action; the last row is the default.
    questions: [(question, sub-line or None)], actions: [(action, sub-line)], otherwise: (title, line)."""

    def __init__(self, color, questions, actions, otherwise):
        super().__init__(color)
        self.qs, self.acts, self.otherwise = questions, actions, otherwise
        n = len(questions)
        self.rows = [40 + 84 * i for i in range(n)]
        self.rf = self.rows[-1] + 98
        self.H = self.rf + 46

    def paint(self):
        col = self.color
        dx, ax, dw, aw, bh = 190, 560, 300, 340, 52
        rows, rf, qs, acts = self.rows, self.rf, self.qs, self.acts
        for i, y in enumerate(rows):
            # connectors
            self.arrow(dx + dw / 2, y + bh / 2, ax - aw / 2, y + bh / 2)
            self.text(365, y + bh / 2 - 8, "yes", 11.5, color=MUTED)
            nxt = rows[i + 1] if i + 1 < len(rows) else rf
            self.arrow(dx, y + bh, dx, nxt)
            self.text(dx + 10, y + bh + 20, "no", 11.5, color=MUTED, anchor="start")
            # decision box
            self.rect(dx - dw / 2, y, dw, bh)
            q, sub = qs[i]
            if sub:
                self.text(dx, y + 23, q, 13, True)
                self.text(dx, y + 40, sub, 11.5, color=MUTED)
            else:
                self.text(dx, y + 31, q, 13, True)
            # action box
            self.rect(ax - aw / 2, y, aw, bh, fill=tint(col, 0.12), stroke=tint(col, 0.55))
            a, sub = acts[i]
            self.text(ax, y + 23, a, 13, True)
            self.text(ax, y + 40, sub, 11.5, color=MUTED)
        # default
        self.rect(40, rf, 680, 44, fill=tint(col, 0.2), stroke=col, sw=2)
        self.text(380, rf + 18, self.otherwise[0], 13, True)
        self.text(380, rf + 35, self.otherwise[1], 11.5)


class LevelTimeline(_Diagram):
    """Level timeline. rows: [(level, title, [sub-lines], choice, hot)]
    choice: False, True ('your choice' pill) or a string for the pill; hot: True marks 'biggest jump'."""

    def __init__(self, color, rows):
        super().__init__(color)
        self.data = rows
        self.ys = [30 + 58 * i for i in range(len(rows))]
        self.ys[-1] += 6
        self.H = self.ys[-1] + 60

    def paint(self):
        col = self.color
        cx, tx = 46, 84
        rows, ys = self.data, self.ys
        c = self.canv
        # spine, drawn in segments so it doesn't cross the circles
        c.setStrokeColor(EDGE)
        c.setLineWidth(1.25)
        for a, b in zip(ys, ys[1:]):
            c.line(cx, self.Y(a + 18), cx, self.Y(b - 18))
        for (lvl, title, subs, choice, hot), y in zip(rows, ys):
            c.setLineWidth(2 if hot else 1.25)
            c.setStrokeColor(col if hot else EDGE)
            c.setFillColor(tint(col, 0.28) if hot else WHITE)
            c.circle(cx, self.Y(y), 18, stroke=1, fill=1)
            self.text(cx, y + 5, lvl, 13, True)
            self.text(tx, y - 3, title, 13.5, True, anchor="start")
            for k, sline in enumerate(subs):
                self.text(tx, y + 14 + 16 * k, sline, 11.5, color=MUTED, anchor="start")
            if choice:
                gold = colors.HexColor("#A88334")
                self.rect(612, y - 12, 108, 24, fill=tint(gold, 0.16), stroke=gold, r=12)
                self.text(666, y + 4, choice if isinstance(choice, str) else "your choice", 11.5)
            if hot:
                self.rect(612, y - 12, 108, 24, fill=tint(col, 0.16), stroke=col, r=12)
                self.text(666, y + 4, "biggest jump", 11.5, True)


# ---------- section colours (keep these keys; add new ones for new section types) ----------
SECTION_COLOURS = {
    "intro": colors.HexColor("#2E5A4C"),
    "glance": colors.HexColor("#2E5A4C"),
    "class": colors.HexColor("#2F4E73"),
    "subclass": colors.HexColor("#9A7429"),
    "species": colors.HexColor("#5B4A7A"),
    "combat": colors.HexColor("#8A3B32"),
    "outside": colors.HexColor("#56693A"),
    "spells": colors.HexColor("#3D4F8A"),
    "gear": colors.HexColor("#76523A"),
    "stats": colors.HexColor("#2D6A6A"),
    "paths": colors.HexColor("#7A3E5E"),
    "lore": colors.HexColor("#4B5260"),
    "check": colors.HexColor("#3F6B3A"),
    "tips": colors.HexColor("#A0582A"),
    "summary": colors.HexColor("#2E5A4C"),
}
# old names used in Elias's guide
SECTION_COLOURS["cleric"] = SECTION_COLOURS["class"]
SECTION_COLOURS["life"] = SECTION_COLOURS["subclass"]
SECTION_COLOURS["aasimar"] = SECTION_COLOURS["species"]


# ---------- blocks used by several sections ----------
def stat_tiles(items, color):
    """Row of big-number tiles: items = [(label, big, sub), ...]."""
    n = len(items)
    w = (CW - (n - 1) * 6) / n
    cells = []
    for lbl, big, sub in items:
        inner = Table([[P(lbl.upper(), S("tl", fontName="Body-B", fontSize=7, leading=8.5, textColor=MUTED, alignment=TA_CENTER))],
                       [P(big, S("tb", fontName="Head", fontSize=18, leading=21, alignment=TA_CENTER))],
                       [P(sub, S("ts", fontSize=7.2, leading=8.6, textColor=MUTED, alignment=TA_CENTER))]],
                      colWidths=[w], rowHeights=[12, 23, 12])
        inner.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.9, color), ("BACKGROUND", (0, 0), (-1, -1), tint(color, 0.06)),
                                   ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
        cells.append(inner)
    t = Table([cells], colWidths=[w + 6] * (n - 1) + [w])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-2, -1), 6), ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return [t, Spacer(1, 8)]


def rate(r):
    """Colour the first word of a spell rating: Core, Good, Niche, Skip, Free."""
    m = {"Core": "#2E7D4F", "Good": "#3D4F8A", "Niche": "#8A7A5A", "Skip": "#9A4A3A", "Free": "#2E7D4F"}
    head = r.split(":")[0].split(" ")[0]
    col = m.get(head, "#3D4F8A")
    rest = r[len(head):]
    return f"<font color='{col}'><b>{head}</b></font>{rest}"


def spell_tbl(rows, widths=(0.22, 0.15, 0.43, 0.20), cast=True):
    """Spell table whose last column is a rating (see rate())."""
    out = [rows[0]] + [r[:-1] + [rate(r[-1])] for r in rows[1:]]
    return tbl(out, list(widths))


def path_cards(data, best=None):
    """Build-path cards in a 2-column grid. data = [(name, tagline, description), ...];
    best = name of the recommended path (gets a BEST FIT tag)."""
    col = _st().color
    w = (CW - 8) / 2
    cards = []
    for name, tag, desc in data:
        rec = name == best
        inner = [P(f"<font name='Head' size='12.5' color='{col.hexval().replace('0x', '#')}'>{name}</font>" + ("  <font size='8' color='#A88334'><b>BEST FIT</b></font>" if rec else ""), body),
                 P(f"<i>{tag}</i>", S("tg", fontSize=9, leading=11, textColor=MUTED)), Spacer(1, 2), P(desc, small)]
        t = Table([[inner]], colWidths=[w])
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1.4 if rec else 0.7, col if rec else tint(col, 0.45)),
                               ("BACKGROUND", (0, 0), (-1, -1), tint(col, 0.12 if rec else 0.05)),
                               ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                               ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
        cards.append(t)
    grid = [cards[i:i + 2] + ([""] if len(cards[i:i + 2]) == 1 else []) for i in range(0, len(cards), 2)]
    g = Table(grid, colWidths=[w + 8, w])
    g.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (0, -1), 8), ("RIGHTPADDING", (1, 0), (1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return [g, Spacer(1, 4)]


def summary_table(items, colours=SECTION_COLOURS):
    """Quick-glance summary: items = [(label, colour key, text), ...], each row edged in its section colour."""
    rows, styles = [], []
    for i, (name, key, text) in enumerate(items):
        col = colours[key]
        rows.append([P(f"<font color='{col.hexval().replace('0x', '#')}'><b>{name}</b></font>", cell), P(text, cell)])
        styles.append(("LINEBEFORE", (0, i), (0, i), 3.5, col))
        styles.append(("BACKGROUND", (0, i), (0, i), tint(col, 0.10)))
    st_ = Table(rows, colWidths=[0.22 * CW, 0.78 * CW])
    st_.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
                             ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                             ("BOX", (0, 0), (-1, -1), 0.6, LINE)] + styles))
    return st_


def cover(title, subtitle, line, colour=None):
    """Cover page flowables up to and including the contents list. Follow with NextPageTemplate('body'), PageBreak()."""
    colour = colour or SECTION_COLOURS["intro"]
    cover_title = S("ct", fontName="Head", fontSize=34, leading=38, textColor=WHITE)
    cover_sub = S("cs", fontName="Body", fontSize=13, leading=17, textColor=colors.HexColor("#E6EFEA"))
    out = [Spacer(1, 18), P(title, cover_title),
           P(subtitle, S("ct2", fontName="Head-R", fontSize=20, leading=26, textColor=WHITE)),
           Spacer(1, 6), P(line, cover_sub), Spacer(1, 1.15 * inch),
           P("Contents", S("cth", fontName="Head", fontSize=15, leading=19, textColor=colour, spaceAfter=6)),
           make_toc(), Spacer(1, 10),
           P("Sections are colour-coded: the colour band at the top of each page and the name in the footer show where you are. "
             "Click any entry above (or use your PDF reader's bookmarks) to jump to it.", tiny)]
    return out


def build_guide(story, out, footer, title, author):
    doc = GuideDoc(out, footer=footer, title=title, author=author)
    doc.multiBuild(story)
    return out


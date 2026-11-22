"""Layout kit for the v2 ("easy to read") character sheet.

The block renderer (content_render.py) turns a character's v2/ YAML into calls to these helpers
and calls build(ch, story, out).
Computed blocks (page_one, spell_strip, spell_cards, feature_cards, coins) read the character's
numbers; everything else is the character's own text.

Look: US Letter, 0.5 in margins, Carlito body / Caladea headings, Lantern green + gold palette,
green section bars with a one-line "how to read this" subtitle.
"""
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)

from .common import ABIL_NAMES, ABILS, SKILLS, register_fonts, sgn  # noqa: E402
from .content_yaml import ContentError  # noqa: E402
# Every paragraph goes through the markup allowlist (markdown_lite.check_paragraph_markup).
from .markdown_lite import GuardedParagraph as Paragraph  # noqa: E402,F811

register_fonts()

# ---------- palette ----------
GREEN = colors.HexColor("#2E5A4C")
GREEN_L = colors.HexColor("#E3ECE7")
GOLD = colors.HexColor("#A88334")
GOLD_L = colors.HexColor("#F4ECDA")
INK = colors.HexColor("#22251F")
MUTED = colors.HexColor("#5E625A")
LINE = colors.HexColor("#CBC6B8")
PAPER = colors.HexColor("#FBFAF6")
WHITE = colors.white


# ---------- styles ----------
def S(name, **kw):
    base = dict(fontName="Body", fontSize=9, leading=11.5, textColor=INK)
    base.update(kw)
    return ParagraphStyle(name, **base)


body = S("body")
small = S("small", fontSize=8, leading=10)
tiny = S("tiny", fontSize=7, leading=8.5, textColor=MUTED)
muted = S("muted", fontSize=8.5, leading=10.5, textColor=MUTED)
cell = S("cell", fontSize=8.5, leading=10.5)
cellb = S("cellb", fontName="Body-B", fontSize=8.5, leading=10.5)
cellc = S("cellc", fontSize=8.5, leading=10.5, alignment=TA_CENTER)
cellbc = S("cellbc", fontName="Body-B", fontSize=8.5, leading=10.5, alignment=TA_CENTER)
th = S("th", fontName="Body-B", fontSize=8, leading=10, textColor=WHITE)
thc = S("thc", fontName="Body-B", fontSize=8, leading=10, textColor=WHITE, alignment=TA_CENTER)
h2 = S("h2", fontName="Head", fontSize=11, leading=13, textColor=GREEN, spaceBefore=6, spaceAfter=3, keepWithNext=1)
h3 = S("h3", fontName="Body-B", fontSize=9.5, leading=12, textColor=INK, spaceBefore=4, spaceAfter=1)
label = S("label", fontName="Body-B", fontSize=6.8, leading=8, textColor=MUTED, alignment=TA_CENTER)
bigc = S("bigc", fontName="Head", fontSize=17, leading=19, alignment=TA_CENTER, textColor=INK)
midc = S("midc", fontName="Body-B", fontSize=10, leading=12, alignment=TA_CENTER)
bullet = S("bullet", fontSize=9, leading=11.5, leftIndent=10, bulletIndent=1)
tinyc = S("tinyc", fontSize=7, leading=8.5, textColor=MUTED, alignment=TA_CENTER)

PAGE_W, PAGE_H = letter
M = 0.5 * inch
CW = PAGE_W - 2 * M  # content width
half = (CW - 10) / 2


# ---------- flowables ----------
class SectionBar(Flowable):
    def __init__(self, title, sub=None):
        super().__init__()
        self.title, self.sub = title, sub
        self.height = 20

    def wrap(self, aw, ah):
        self.width = aw
        return aw, self.height + 6

    def draw(self):
        c = self.canv
        c.setFillColor(GREEN)
        c.roundRect(0, 4, self.width, self.height, 3, stroke=0, fill=1)
        c.setFillColor(GOLD)
        c.rect(0, 4, 4, self.height, stroke=0, fill=1)
        c.setFillColor(WHITE)
        c.setFont("Head", 11.5)
        c.drawString(12, 10, self.title.upper())
        if self.sub:
            c.setFont("Body-I", 8.5)
            c.setFillColor(colors.HexColor("#D9E6DF"))
            c.drawRightString(self.width - 10, 10.5, self.sub)


class Boxes(Flowable):
    """Row of fillable checkboxes (so the PDF can be used to track play)."""
    def __init__(self, n, name, size=9, gap=3):
        super().__init__()
        self.n, self.name, self.size, self.gap = n, name, size, gap

    def wrap(self, aw, ah):
        return self.n * (self.size + self.gap), self.size + 1

    def draw(self):
        for i in range(self.n):
            self.canv.acroForm.checkbox(
                name=f"{self.name}_{i+1}", x=i * (self.size + self.gap), y=0.5,
                size=self.size, buttonStyle="cross", borderColor=GREEN, fillColor=WHITE,
                textColor=GREEN, borderWidth=0.8, forceBorder=True, relative=True,
                tooltip=f"{self.name} {i+1}")


class Field(Flowable):
    """Fillable text field."""
    def __init__(self, name, w, h=14, value="", fs=10, align="center"):
        super().__init__()
        self.name, self.w, self.h, self.value, self.fs = name, w, h, value, fs

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        self.canv.acroForm.textfield(
            name=self.name, x=0, y=0, width=self.w, height=self.h, value=self.value,
            fontName="Helvetica", fontSize=self.fs, borderColor=LINE, fillColor=WHITE,
            textColor=INK, borderWidth=0.6, forceBorder=True, relative=True, tooltip=self.name)


def P(t, st=body):
    return Paragraph(t, st)


def bar(title, sub=None):
    return SectionBar(title, sub)


def grid_table(rows, widths, header=True, zebra=True, align_top=True, pad=3.5, hdr_color=GREEN):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    st = [
        ("VALIGN", (0, 0), (-1, -1), "TOP" if align_top else "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), pad + 1),
        ("RIGHTPADDING", (0, 0), (-1, -1), pad + 1),
        ("TOPPADDING", (0, 0), (-1, -1), pad),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
    ]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), hdr_color), ("LINEBELOW", (0, 0), (-1, 0), 0, hdr_color)]
    if zebra:
        start = 1 if header else 0
        for r in range(start, len(rows)):
            if (r - start) % 2 == 1:
                st.append(("BACKGROUND", (0, r), (-1, r), PAPER))
    t.setStyle(TableStyle(st))
    return t


_COL = {"": cell, "b": cell, "c": cellc, "bc": cellbc, "s": small, "i": cell}


def T(header, rows, widths, cols=None, pad=3.5, **kw):
    """Quick table. header: list of titles (or None). rows: lists of strings.
    widths: fractions of the content width. cols: per-column style codes:
      'b' bold, 'c' centred, 'bc' bold centred, 's' small text, 'i' italic, '' plain.
    Default: first column bold, rest plain."""
    n = len(widths)
    cols = cols or (["b"] + [""] * (n - 1))
    data = []
    if header:
        data.append([P(h, thc if "c" in cols[j] else th) for j, h in enumerate(header)])
    for r in rows:
        line = []
        for j, v in enumerate(r):
            code = cols[j]
            txt = v if v is not None else ""
            if "b" in code and txt:
                txt = f"<b>{txt}</b>"
            if code == "i" and txt:
                txt = f"<i>{txt}</i>"
            line.append(P(txt, _COL[code]))
        data.append(line)
    return grid_table(data, [w * CW for w in widths], header=bool(header), pad=pad, **kw)


def callout(content, bg=GOLD_L, border=GOLD, width=CW):
    if isinstance(content, str):
        content = [P(content, small)]
    t = Table([[content]], colWidths=[width])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 2.5, border),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def green_callout(content):
    return callout(content, bg=GREEN_L, border=GREEN)


def blist(items):
    return [Paragraph(i, bullet, bulletText="•") for i in items]


def two_cols(left, right):
    t = Table([[left, right]], colWidths=[half + 10, half])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (0, 0), 10), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    return t


def stat_box_c(lbl, big, sub, w):
    rows = [[P(lbl.upper(), label)], [P(big, bigc)], [P(sub, tinyc)]]
    t = Table(rows, colWidths=[w], rowHeights=[11, 22, 11])
    t.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.8, GREEN), ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


def stat_strip(items):
    """items: [(label, big, sub), ...] -> one row of stat boxes across the page."""
    n = len(items)
    bw = (CW - (n - 1) * 4) / n
    st = Table([[stat_box_c(a, b, c, bw) for a, b, c in items]], colWidths=[bw + 4] * n)
    st.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return st


# =====================================================================
# PAGE 1 (computed from character.yaml)
# =====================================================================
def _class_save_sentence(ch):
    c = ch.classes[0]["class"]
    profs = [ABIL_NAMES[a] for a in ABILS if a in ch.save_prof]
    return f"{c}s are proficient in {' and '.join(profs)} saves."


def page_one(ch, ability_notes=None, highlight=None, strip=None, class_save_sentence=None):
    """Identity, core stat strip, live HP tracker, ability cards, skills, passives, proficiencies.
    ability_notes: {abil: 'what it is used for'} shown under each ability card.
    highlight: ability to highlight in gold (default: spellcasting ability).
    strip: override the 8 stat boxes as [(label, big, sub), ...]."""
    d = ch.d
    out = []
    title = S("title", fontName="Head", fontSize=26, leading=28, textColor=GREEN)
    subt = S("subt", fontName="Body", fontSize=10.5, leading=13, textColor=MUTED)
    md, pl = ch.field_md, ch.field_plain
    out.append(P(pl(ch.name, "name"), title))
    cls_line = md(d["class_line"], "class_line") if "class_line" in d else pl(ch.classes[0]["class"], "classes[].class")
    out.append(P(f"Level {ch.level} {cls_line}  &middot;  {pl(d.get('species', ''), 'species')}  &middot;  "
                 f"{pl(d.get('background', ''), 'background')} background  &middot;  {pl(d.get('alignment', ''), 'alignment')}", subt))
    out.append(Spacer(1, 6))
    det = d.get("details") or {}
    idrows = [
        [P("<b>Player</b>", small), P(pl(ch.player, "player"), small), P("<b>Experience</b>", small), P(pl(d.get("xp", ""), "xp"), small),
         P("<b>Age</b>", small), P(pl(det.get("age", ""), "details.age"), small), P("<b>Height</b>", small),
         P(pl(det.get("height", ""), "details.height"), small)],
        [P("<b>Eyes</b>", small), P(pl(det.get("eyes", ""), "details.eyes"), small), P("<b>Hair</b>", small),
         P(pl(det.get("hair", ""), "details.hair"), small),
         P("<b>Weight</b>", small), Field("Weight", 62, 12, det.get("weight", ""), fs=8),
         P("<b>Skin</b>", small), Field("Skin", 62, 12, det.get("skin", ""), fs=8)],
    ]
    idt = Table(idrows, colWidths=[52, 92, 62, 98, 40, 70, 44, CW - 458])
    idt.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (-1, -1), PAPER),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE), ("LINEBELOW", (0, 0), (-1, 0), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    out += [idt, Spacer(1, 8)]

    ac = d["ac"]
    if strip is None:
        strip = [("Armour Class", str(ac["value"]), md(ac.get("sub", ""), "ac.sub")),
                 ("Hit Points", str(ch.hp_max), "maximum"),
                 ("Initiative", sgn(ch.initiative), "Dex modifier"),
                 ("Speed", f"{d.get('speed', 30)} ft", "walking"),
                 ("Proficiency", sgn(ch.pb), "bonus"),
                 ("Hit Dice", ch.hit_dice, f"{sgn(ch.mod.con)} Con each")]
        if ch.spellcasting:
            strip += [("Spell Save DC", str(ch.dc), "targets roll vs this"), ("Spell Attack", sgn(ch.atk), "add to d20")]
        else:
            strip += [("Passive Perception", str(ch.passive("Perception")), "noticing threats"),
                      ("Passive Insight", str(ch.passive("Insight")), "reading people")]
    out += [stat_strip(strip), Spacer(1, 6)]

    trk = [[
        P("<b>Current HP</b>", small), Field("CurrentHP", 40, 16, str(ch.hp_max), 11),
        P("<b>Temp HP</b>", small), Field("TempHP", 36, 16, "", 11),
        P("<b>Death saves:</b> successes", small), Boxes(3, "DeathSuccess"),
        P("failures", small), Boxes(3, "DeathFail"),
        P("<b>Heroic Inspiration</b>", small), Boxes(1, "Inspiration", size=11),
    ]]
    tt = Table(trk, colWidths=[50, 48, 40, 44, 96, 40, 38, 40, 84, CW - 480])
    tt.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (-1, -1), GREEN_L),
        ("BOX", (0, 0), (-1, -1), 0.6, GREEN), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    out += [tt, Spacer(1, 4)]
    out.append(P("Heroic Inspiration is awarded by the DM. When you have it, tick the box; spend it to reroll any one die and use the new roll. "
                 "At 0 HP you fall unconscious and roll a death save (d20) each turn: 10+ is a success, 9 or lower a failure. Three successes = stable; three failures = death.", tiny))

    # --- ability cards
    out.append(Spacer(1, 4))
    out.append(SectionBar("Ability Scores & Saving Throws", "score  |  modifier (add this to rolls)  |  saving throw"))
    notes = ability_notes or {}
    hl = highlight or (ch.spellcasting or {}).get("ability")
    aw = (CW - 5 * 5) / 6
    cards = []
    for a in ABILS:
        name = ABIL_NAMES[a]
        is_hl = a == hl
        bg = GOLD_L if is_hl else WHITE
        prof = a in ch.save_prof
        profline = "<font color='#2E5A4C'><b>Proficient</b></font>" if prof else "not proficient"
        use = notes.get(a, "YOUR SPELLCASTING ABILITY" if (is_hl and ch.spellcasting) else "")
        inner = [
            [P(name.upper(), label)],
            [P(sgn(ch.mod[a]), S("m", fontName="Head", fontSize=22, leading=24, alignment=TA_CENTER))],
            [P(f"score <b>{ch.score[a]}</b>", cellc)],
            [P(f"Save <b>{sgn(ch.save[a])}</b>", cellc)],
            [P(profline, tinyc)],
            [P(use, tinyc)],
        ]
        t = Table(inner, colWidths=[aw], rowHeights=[11, 26, 12, 13, 10, 20])
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("BACKGROUND", (0, 0), (-1, -1), bg), ("BOX", (0, 0), (-1, -1), 1 if is_hl else 0.8, GOLD if is_hl else GREEN),
            ("LINEABOVE", (0, 3), (-1, 3), 0.4, LINE),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ]))
        cards.append(t)
    ct = Table([cards], colWidths=[aw + 5] * 6)
    ct.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    out += [ct, Spacer(1, 3)]
    out.append(P(f"Saving throw = d20 + modifier, plus your proficiency bonus ({sgn(ch.pb)}) when proficient. "
                 f"{class_save_sentence or _class_save_sentence(ch)}", tiny))

    # --- skills
    out.append(Spacer(1, 3))
    out.append(SectionBar("Skills", "proficient skills are highlighted"))
    snotes = d.get("skill_notes") or {}
    rows = []
    for sk, ab in SKILLS:
        prof = sk.lower() in ch.skill_prof
        note = md(ch.skill_prof.get(sk.lower(), ""), "skill_proficiencies.*") if prof else md(snotes.get(sk, ""), "skill_notes.*")
        rows.append((sk, ab.capitalize(), sgn(ch.skill_bonus(sk)), prof, note))
    for e in d.get("extra_skills") or []:
        rows.append((pl(e["name"], "extra_skills[].name"), e["ability"].capitalize(), sgn(ch.skill_bonus(e["name"])),
                     bool(e.get("proficient")), md(e.get("note", ""), "extra_skills[].note")))
    split = (len(rows) + 1) // 2
    skt = Table([[_skill_table(rows[:split], half), _skill_table(rows[split:], half)]], colWidths=[half + 10, half])
    skt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), 10),
                             ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    out += [skt, Spacer(1, 3)]
    out.append(P(f"Skill check = d20 + bonus shown. Proficient skills already include the {sgn(ch.pb)} proficiency bonus.", tiny))

    # --- passives + proficiencies
    out.append(Spacer(1, 4))
    pas = grid_table([
        [P("Passive score", th), P("Value", thc)],
        [P("<b>Passive Perception</b> (noticing threats)", cell), P(f"<b>{ch.passive('Perception')}</b>", cellbc)],
        [P("Passive Insight (reading people)", cell), P(str(ch.passive("Insight")), cellc)],
        [P("Passive Investigation", cell), P(str(ch.passive("Investigation")), cellc)],
        [P("<i>Passive = 10 + skill bonus. The DM uses these when you are not actively rolling.</i>", tiny), ""],
    ], [half * 0.78, half * 0.22], pad=2.5)
    pas.setStyle(TableStyle([("SPAN", (0, 4), (1, 4))]))
    pr = d.get("proficiencies") or {}
    prf = {k: md(v, f"proficiencies.{k}") for k, v in pr.items()
           if k in ("armour", "weapons", "tools", "languages", "languages_note", "senses")}
    langs = prf.get("languages", "") + (f"; {prf['languages_note']}" if prf.get("languages_note") else "")
    by_src = {}
    for sk, src in (d.get("skill_proficiencies") or {}).items():
        by_src.setdefault(md(src, "skill_proficiencies.*"), []).append(pl(sk, "skill_proficiencies (names)"))
    skills_line = "; ".join(f"{', '.join(v)} ({k})" for k, v in by_src.items())
    saves_line = ", ".join(ABIL_NAMES[a] for a in ABILS if a in ch.save_prof)
    senses = prf.get("senses")
    sense_line = (f"<b>Senses:</b> {senses}  &middot;  " if senses else "") + f"<b>Carrying capacity:</b> {ch.score.str * 15} lb"
    prof = grid_table([
        [P("Proficiencies, languages & senses", th)],
        [P(f"<b>Armour:</b> {prf.get('armour', 'none')}", cell)],
        [P(f"<b>Weapons:</b> {prf.get('weapons', '')}", cell)],
        [P(f"<b>Tools:</b> {prf.get('tools', 'none')}", cell)],
        [P(f"<b>Languages:</b> {langs}", cell)],
        [P(f"<b>Saves:</b> {saves_line}", cell)],
        [P(f"<b>Skills:</b> {skills_line}", cell)],
        [P(sense_line, cell)],
    ], [half], zebra=False, pad=2.2)
    row = Table([[pas, prof]], colWidths=[half + 10, half])
    row.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), 10),
                             ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    out += [row, PageBreak()]
    return out


def _skill_table(rows, w):
    data = [[P("Skill", th), P("Ability", thc), P("Bonus", thc), P("Note", th)]]
    style_extra = []
    for i, (n, a, b, prof, note) in enumerate(rows, start=1):
        nm = f"<b>{n}</b>" if prof else n
        nt = ("<font color='#2E5A4C'><b>Proficient</b></font> (" + note + ")") if prof else note
        data.append([P(nm, cell), P(a, cellc), P(f"<b>{b}</b>" if prof else b, cellc), P(nt, small)])
        if prof:
            style_extra.append(("BACKGROUND", (0, i), (-1, i), GREEN_L))
    t = grid_table(data, [w * 0.33, w * 0.16, w * 0.14, w * 0.37], pad=2)
    t.setStyle(TableStyle(style_extra))
    return t


# =====================================================================
# TRACKERS
# =====================================================================
def tracker(rows):
    """rows: (resource, max, field_key, recharges, what it is). Draws fillable tick boxes."""
    res = [[P("Resource", th), P("Max", thc), P("Used", th), P("Recharges", th), P("What it is", th)]]
    for name, mx, key, rech, what in rows:
        res.append([P(f"<b>{name}</b>", cell), P(f"<b>{mx}</b>", cellbc), Boxes(mx, key, size=10, gap=3), P(rech, small), P(what, small)])
    return grid_table(res, [0.20 * CW, 0.06 * CW, 0.24 * CW, 0.20 * CW, 0.30 * CW], align_top=False)


def field_row(text, fields, label_frac=0.42):
    """A label followed by fillable text fields: fields = [(name, width_pts, value), ...]."""
    cells = [P(text, small)] + [Field(n, w, 15 if w < 100 else 14, v, 10 if w < 100 else 9) for n, w, v in fields]
    used = sum(w for _, w, _ in fields)
    if len(fields) > 1:
        widths = [label_frac * CW] + [w + 10 for _, w, _ in fields]
        cells.append(P("", small))
        widths.append(CW - sum(widths))
    else:
        widths = [label_frac * CW, CW - label_frac * CW]
    t = Table([cells], colWidths=widths)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return t


def slot_rows(ch, desc=None):
    """Tracker rows for spell slots: desc = {level: 'what it fuels'}."""
    out = []
    names = {1: "1st", 2: "2nd", 3: "3rd"}
    for lvl, n in sorted((ch.spellcasting or {}).get("slots", {}).items()):
        lvl = int(lvl)
        nm = names.get(lvl, f"{lvl}th")
        out.append((f"{nm}-level spell slots", n, f"{nm}Slot", "Long rest", (desc or {}).get(lvl, f"Fuel for {nm}-level spells")))
    return out


# =====================================================================
# SPELLS
# =====================================================================
tagC = "<font color='#2E5A4C'><b>[Concentration]</b></font>"
tagR = "<font color='#A88334'><b>[Ritual]</b></font>"
tagD = "<font color='#A88334'><b>[Domain: always prepared]</b></font>"
LEVEL_NAMES = {0: "Cantrip", 1: "1st level", 2: "2nd level", 3: "3rd level"}


def spell(name, lvl, cast, rng, dur, comp, desc, higher=None, note=None, tags="", note_label="For you"):
    hdr = Table([[P(f"<font face='Head' size='10.5'>{name}</font>", S("sn", fontSize=10.5, leading=12, textColor=GREEN)),
                  P(f"{lvl}  {tags}", S("sl", fontSize=8, leading=10, alignment=2, textColor=MUTED))]],
                colWidths=[0.42 * CW, 0.58 * CW - 20])
    hdr.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                             ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
    meta = Table([[P(f"<b>Casting time</b><br/>{cast}", small), P(f"<b>Range</b><br/>{rng}", small),
                   P(f"<b>Duration</b><br/>{dur}", small), P(f"<b>Components</b><br/>{comp}", small)]],
                 colWidths=[(CW - 18) / 4] * 4)
    meta.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PAPER), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                              ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                              ("LINEAFTER", (0, 0), (2, 0), 0.4, LINE)]))
    parts = [hdr, Spacer(1, 2), meta, Spacer(1, 3), P(desc, body)]
    if higher:
        parts += [Spacer(1, 1), P(f"<b>Higher slot:</b> {higher}", small)]
    if note:
        parts += [Spacer(1, 2), P(f"<font color='#2E5A4C'><b>{note_label}:</b></font> {note}", small)]
    box = Table([[parts]], colWidths=[CW])
    box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("LINEBEFORE", (0, 0), (0, -1), 2.5, GREEN),
                             ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return [KeepTogether([box]), Spacer(1, 5)]


def spell_strip(ch, cantrip_sub=None):
    sc = ch.spellcasting
    ab = sc["ability"]
    slots = sorted((int(k), v) for k, v in sc.get("slots", {}).items())
    ncan = len(sc.get("cantrips", []))
    if cantrip_sub is None:
        extra = [ch.field_plain(c["name"], "spellcasting.cantrips[].name") for c in sc.get("cantrips", []) if c.get("source")]
        cantrip_sub = f"incl. {', '.join(extra)}" if extra else "at will"
    names = {1: "1st", 2: "2nd", 3: "3rd"}
    items = [("Ability", ab.capitalize(), f"{sgn(ch.mod[ab])} modifier"),
             ("Spell Save DC", str(ch.dc), f"8 + {ch.pb} + {ch.mod[ab]}"),
             ("Spell Attack", sgn(ch.atk), f"{ch.pb} + {ch.mod[ab]}"),
             ("Cantrips", str(ncan), cantrip_sub)]
    items += [(f"{names.get(l, f'{l}th')}-level slots", str(n), "per long rest") for l, n in slots]
    return stat_strip(items)


def spell_cards(ch, notes=None, note_label=None, order=None):
    """All of the character's spells as cards, grouped by level, from the spell library.
    notes: {spell name: 'how this character uses it'} (the 'For <name>' line).
    order: optional list of spell names to set the card order within each level
    (default: the order in character.yaml, which is also the official sheet's order)."""
    notes = notes or {}
    note_label = note_label or f"For {ch.field_plain(ch.short, 'short_name')}"
    lib = ch.spells()
    sc = ch.spellcasting
    out = []
    groups = {0: [dict(c, level=0) for c in sc.get("cantrips", [])]}
    for s in sc.get("spells", []):
        groups.setdefault(int(s["level"]), []).append(s)
    if order:
        pos = {n: i for i, n in enumerate(order)}
        for k in groups:
            groups[k].sort(key=lambda s: pos.get(s["name"], 999))
    names = {1: "1st", 2: "2nd", 3: "3rd"}
    for lvl in sorted(groups):
        if lvl == 0:
            out.append(P("Cantrips (at will, no slot needed)", h2))
        else:
            out.append(CondPageBreak(2 * inch))
            n = sc.get("slots", {}).get(lvl) or sc.get("slots", {}).get(str(lvl))
            out.append(P(f"{names.get(lvl, f'{lvl}th')}-level spells  &middot;  {n} slots", h2))
        for s in groups[lvl]:
            if s["name"] not in lib and getattr(ch, "layout", None) is not None:
                # base layouts (characters/layouts.py): recorded; a placeholder in a draft
                ctx = ch.layout
                sp = ctx.rules.by_name("spell", s["name"])
                label = f"card missing: {sp.source}:spell:{sp.id}" if sp is not None else f"card missing: spell {s['name']}"
                if label not in ctx.missing:
                    ctx.missing.append(label)
                if ctx.draft:
                    from .markdown_lite import escape
                    out.append(callout(f"<b>{escape(label)}</b> (draft placeholder)"))
                continue
            if s["name"] not in lib:
                raise ContentError(f"Spell '{s['name']}' is not in the library. Add it to library/spells.yaml "
                                 f"(or the character's library/spells_extra.yaml) first.")
            L = ch.tt(lib[s["name"]])
            lvl_label = f"{LEVEL_NAMES.get(lvl, f'{lvl}th level')}  &middot;  {L['school']}"
            kind = "cantrips" if lvl == 0 else "spells"
            if s.get("source"):
                lvl_label += f"  &middot;  {ch.field_md(s['source'], f'spellcasting.{kind}[].source')} trait"
            tags = []
            if s.get("domain"):
                tags.append(tagD)
            if L.get("ritual"):
                tags.append(tagR)
            if L.get("concentration"):
                tags.append(tagC)
            out += spell(ch.field_plain(s["name"], f"spellcasting.{kind}[].name"), lvl_label, L["casting_time"], L["range"], L["duration"], L["components"],
                         L["desc"], higher=L.get("higher"), note=ch.t(notes.get(s["name"])),
                         tags="  ".join(tags), note_label=note_label)
    return out


# =====================================================================
# FEATURES
# =====================================================================
def feature(name, src, uses, text, tip=None, tip_label="In play"):
    head = Table([[P(f"<font face='Head' size='10.5' color='#2E5A4C'>{name}</font>", body),
                   P(f"{src}" + (f"  &middot;  <b>{uses}</b>" if uses else ""), S("fs", fontSize=8, leading=10, alignment=2, textColor=MUTED))]],
                 colWidths=[0.5 * CW, 0.5 * CW - 16])
    head.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
    parts = [head]
    for t in (text if isinstance(text, list) else [text]):
        parts.append(P(t, body))
    if tip:
        parts.append(Spacer(1, 1))
        parts.append(P(f"<font color='#A88334'><b>{tip_label}:</b></font> {tip}", small))
    box = Table([[parts]], colWidths=[CW])
    box.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
                             ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return KeepTogether([box])


_MISSING = object()


def feature_cards(ch, groups, tips=None, overrides=None):
    """groups: [(heading or None, [feature names]), ...]. Cards come from the library
    (skill library, then campaign library, then the character's own library folder).
    tips: {name: text or None}; a name not in tips keeps the library's generic tip.
    overrides: {name: {field: value}} to change name/src/uses/text for this character."""
    lib = ch.features()
    tips = tips or {}
    overrides = overrides or {}
    out = []
    for heading, names in groups:
        if heading:
            out.append(P(heading, h2))
        for n in names:
            if n not in lib and n not in overrides:
                raise ContentError(f"Feature '{n}' is not in the library. Add it to library/features/*.yaml "
                                 f"(or the character's library/features/) first.")
            f = dict(lib.get(n, {}))
            f.update(overrides.get(n, {}))
            if f.get("min_level") and ch.level < f["min_level"]:
                continue
            f = ch.tt(f)
            tip = tips.get(n, _MISSING)
            tip = f.get("tip") if tip is _MISSING else ch.t(tip)
            out.append(feature(f.get("name", n), f.get("src", ""), f.get("uses"), f["text"], tip))
    return out


# =====================================================================
# EQUIPMENT / STORY HELPERS
# =====================================================================
def coins(ch):
    m = ch.d.get("money") or {}
    cells = [P("<b>Money</b>", small)]
    for k in ("cp", "sp", "ep", "gp", "pp"):
        cells += [P(k.upper(), label), Field(k.upper(), 36, 15, str(m.get(k, 0)))]
    t = Table([cells], colWidths=[60] + [22, 48] * 5)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (-1, -1), GOLD_L),
                           ("BOX", (0, 0), (-1, -1), 0.6, GOLD), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return [t, Spacer(1, 2), P("10 CP = 1 SP  &middot;  10 SP = 1 GP  &middot;  2 EP = 1 GP  &middot;  1 PP = 10 GP", tiny)]


def stage_table(stages):
    """Backstory as short stages: [(stage name, text), ...]."""
    bt = Table([[P(f"<b>{k}</b>", S("bk", fontName="Body-B", fontSize=9, leading=11.5, textColor=GREEN)), P(v, body)] for k, v in stages],
               colWidths=[0.15 * CW, 0.85 * CW])
    bt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), 0.4, LINE),
                            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                            ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
    return bt


GLOSSARY = [
    ("Advantage / disadvantage", "Roll two d20s and take the higher (advantage) or lower (disadvantage)."),
    ("Bloodied", "At or below half your hit point maximum."),
    ("Bonus action", "A quick extra action, only when a feature or spell says you can use one. One per turn."),
    ("Concentration", "Only one concentration spell at a time; damage forces a Con save to keep it."),
    ("Frightened", "Disadvantage on checks and attacks while the source is in sight; can't move closer to it."),
    ("Incapacitated", "Can't take actions, bonus actions or reactions."),
    ("Magic / Utilize action", "Magic = using a magical feature. Utilize = using an object (kit, shield)."),
    ("Ritual", "Cast with 10 extra minutes and no spell slot."),
    ("Saving throw", "d20 + modifier (+2 if proficient) against a DC set by the effect."),
]


def glossary(entries=None):
    return grid_table([[P(f"<b>{k}</b>", cell), P(v, cell)] for k, v in (entries or GLOSSARY)],
                      [0.25 * CW, 0.75 * CW], header=False, pad=2.5)


# =====================================================================
# DOCUMENT
# =====================================================================
def footer_text(ch):
    c = ch.classes[0]
    cls = ch.d.get("footer_class") or f"{c.get('subclass', '')} {c['class']}".strip()
    return f"{ch.name}  |  Level {ch.level} {cls}  |  D&D {ch.d.get('rules', '2024')} rules"


def build(ch, story, out):
    foot = footer_text(ch)

    def on_page(c, doc):
        c.saveState()
        c.setFillColor(GREEN)
        c.rect(0, PAGE_H - 6, PAGE_W, 6, stroke=0, fill=1)
        c.setFillColor(GOLD)
        c.rect(0, PAGE_H - 7.5, PAGE_W, 1.5, stroke=0, fill=1)
        c.setFont("Body", 7.5)
        c.setFillColor(MUTED)
        c.drawString(M, 0.32 * inch, foot)
        c.drawRightString(PAGE_W - M, 0.32 * inch, f"Page {doc.page}")
        c.restoreState()

    doc = BaseDocTemplate(out, pagesize=letter, leftMargin=M, rightMargin=M, topMargin=0.5 * inch, bottomMargin=0.55 * inch,
                          title=f"{ch.name} - Character Sheet", author=ch.player)
    frame = Frame(M, 0.55 * inch, CW, PAGE_H - 1.05 * inch, id="f", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=on_page)])
    doc.build(story)
    return out

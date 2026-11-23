"""Build v2 / the guide from YAML content (a character's v2/ and guide/ folders).

Each block is a declarative call to an existing v2_lib / guide_lib helper with the same
arguments; the layout code lives only in those kits. Text fields are rendered here (Markdown-lite
+ templates, or plain + templates) before the helper is called, and the Character is put in
Markdown mode (Character.markdown_text) so that library text is Markdown-lite too and the kits'
own t() / tt() calls pass the rendered text through.

Layout of a content folder:
  _doc.yaml       sections: [file, ...] in order, plus document settings (guide: cover, title,
                  author, footer); or `extends: base` with add / replace / remove (the base
                  layouts: characters/layouts.py)
  <section>.yaml  a YAML list of blocks (see blocks.py)
  slots/<name>.yaml  a named slot's blocks (base layouts)
A section file that isn't listed, or a listed file that is missing, fails the build.
"""
from __future__ import annotations

from pathlib import Path

from reportlab.platypus import CondPageBreak, NextPageTemplate, PageBreak, Spacer

from . import blocks as B
from . import guide_lib, include, v2_lib
from .content_yaml import ContentError, load

DOC_FILE = "_doc.yaml"


# ---------------------------------------------------------------- folder
def section_files(folder: Path, listed: list[str]) -> list[Path]:
    """The listed section files, after checking the folder holds exactly those."""
    folder = Path(folder)
    present = {p.name for p in folder.glob("*.yaml") if p.name != DOC_FILE}
    stray = sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix.lower() in (".yml", ".py"))
    if stray:
        raise ContentError(f"{folder}: not content files (section files end in .yaml): {', '.join(stray)}")
    dup = sorted({n for n in listed if listed.count(n) > 1})
    if dup:
        raise ContentError(f"{folder / DOC_FILE}: listed more than once: {', '.join(dup)}")
    missing = [n for n in listed if n not in present]
    if missing:
        raise ContentError(f"{folder / DOC_FILE}: listed but missing: {', '.join(missing)}")
    unlisted = sorted(present - set(listed))
    if unlisted:
        raise ContentError(f"{folder / DOC_FILE}: section files not listed in sections: {', '.join(unlisted)}")
    return [folder / n for n in listed]


def read_section(path: Path, kinds: dict) -> list[tuple[str, str, B.Block]]:
    """[(where, type name, model)] for every block in a section file."""
    from .characters.sections import split
    loaded = load(path)
    data, meta = split(loaded.data, str(path))        # a list, or {generated, blocks}
    out = []
    for i, item in enumerate(data):
        line = loaded.item_lines[i] if meta is None and isinstance(loaded.data, list) else loaded.line_of(["blocks", i])
        where = f"{path.parent.name}/{path.name}:{line}: block {i + 1}"
        name, model = B.parse_block(item, kinds, where)
        out.append((where, name, model))
    return out


def read_doc(folder: Path, model):
    p = Path(folder) / DOC_FILE
    if not p.exists():
        raise ContentError(f"{folder}: no {DOC_FILE} (it lists the section files in order)")
    return B.parse_doc(load(p).data, model, str(p)), p


# ---------------------------------------------------------------- shared renderer
class _Renderer:
    lib = None          # v2_lib or guide_lib
    kinds: dict = {}

    def __init__(self, ch):
        self.ch = ch

    def md(self, text, where):
        return None if text is None else self.ch.md(text, where)

    def plain(self, text, where):
        return None if text is None else self.ch.plain(text, where)

    def length(self, v):
        return B.length(v, self.lib.CW)

    def nested(self, items, allowed, where):
        out = []
        for j, item in enumerate(items):
            w = f"{where}.{j + 1}"
            name, model = B.parse_block(item, self.kinds, w)
            if name not in allowed:
                raise ContentError(f"{w}: {name!r} isn't allowed here (allowed: {', '.join(sorted(allowed))})")
            out += self.render(name, model, w)
        return out

    def render(self, name, model, where):
        if name in self.expand_kinds:
            return self.expand(name, model, where)
        return getattr(self, "b_" + name)(model, where)

    expand_kinds: dict = {}

    def expand(self, name, model, where):
        """A base layout block: its ordinary blocks (characters/layouts.py), rendered here."""
        ctx = self.ch.layout
        if ctx is None:
            raise ContentError(f"{where}: {name!r} is a base layout block; it needs the character's rules data "
                               f"(a build from a character folder with a build:)")
        out = []
        for j, item in enumerate(self.expand_kinds[name](ctx, model)):
            w = f"{where} > {name} {j + 1}"
            n, m = B.parse_block(item, self.kinds, w)
            out += self.render(n, m, w)
        return out

    def b_page_break(self, m, where):
        return [PageBreak()]

    def b_cond_page_break(self, m, where):
        return [CondPageBreak(self.length(m.height))]

    def cond(self, c, where):
        """A Condition ("{{pb == 2}}") -> True / False."""
        v = self.ch.eval_template(c[2:-2], where)
        if not isinstance(v, bool):
            raise ContentError(f"{where}: {c} must be true or false (a comparison), got {v!r}")
        return v


# ---------------------------------------------------------------- v2
class V2Renderer(_Renderer):
    lib = v2_lib
    kinds = {**B.V2_BLOCKS, **B.V2_DATA_BLOCKS}

    @property
    def expand_kinds(self):
        from .characters.layouts import V2_EXPAND
        return V2_EXPAND

    def style(self, code):
        name, _, wrap = code.partition("/")
        return getattr(v2_lib, name), wrap

    def cell(self, c, code, where):
        L = v2_lib
        if isinstance(c, str):
            st, wrap = self.style(code)
            txt = self.md(c, where)
            return L.P(f"<{wrap}>{txt}</{wrap}>" if wrap else txt, st)
        if isinstance(c, B.TextCell):
            return self.cell(c.text, c.style, where)
        if isinstance(c, B.BoxesCell):
            n = c.boxes
            if isinstance(n, str):
                n = self.plain(n, where)
                if not n.isdigit():
                    raise ContentError(f"{where}: boxes must be a whole number, got {n!r}")
                n = int(n)
            return L.Boxes(n, c.key, size=c.size, gap=c.gap)
        if isinstance(c, B.FieldCell):
            return L.Field(c.field, self.length(c.width), c.height, self.plain(c.value, where), fs=c.size)
        raise ContentError(f"{where}: unknown cell {c!r}")

    def b_bar(self, m, where):
        return [v2_lib.SectionBar(self.plain(m.title, where), self.plain(m.sub, where))]

    def b_para(self, m, where):
        return [v2_lib.P(self.md(m.text, where), getattr(v2_lib, m.style))]

    def b_bullets(self, m, where):
        return v2_lib.blist([self.md(t, f"{where} item {i + 1}") for i, t in enumerate(m.items)])

    def b_space(self, m, where):
        return [Spacer(1, self.length(m.height))]

    def b_subhead(self, m, where):
        from .markdown_lite import SUBHEAD_CLOSE, SUBHEAD_OPEN
        return [v2_lib.P(f"{SUBHEAD_OPEN}{self.md(m.text, where)}{SUBHEAD_CLOSE}", v2_lib.body)]

    def b_callout(self, m, where):
        content = self.md(m.text, where) if m.text is not None else self.nested(m.content, B.V2_CALLOUT_ITEMS, where)
        if m.colour == "green":
            return [v2_lib.callout(content, bg=v2_lib.GREEN_L, border=v2_lib.GREEN)]
        return [v2_lib.callout(content)]

    def b_table(self, m, where):
        n = len(m.widths)
        cols = m.cols or (["cell/b"] + ["cell"] * (n - 1))
        data = []
        if m.header:
            row = []
            for j, h in enumerate(m.header):
                centred = self.style(cols[j])[0].alignment == 1
                row.append(self.cell(h, "thc" if centred else "th", f"{where} header {j + 1}")
                           if isinstance(h, str) else self.cell(h, None, f"{where} header {j + 1}"))
            data.append(row)
        for r, cells in enumerate(m.rows):
            data.append([self.cell(c, cols[j], f"{where} row {r + 1} col {j + 1}") for j, c in enumerate(cells)])
        return [v2_lib.grid_table(data, [w * v2_lib.CW for w in m.widths], header=bool(m.header),
                                  zebra=m.zebra, align_top=m.align_top, pad=m.pad)]

    def b_two_cols(self, m, where):
        return [v2_lib.two_cols(self.nested(m.left, B.V2_COLUMN_ITEMS, f"{where} left"),
                                self.nested(m.right, B.V2_COLUMN_ITEMS, f"{where} right"))]

    def b_field_row(self, m, where):
        fields = [(f.name, self.length(f.width), self.plain(f.value, where)) for f in m.fields]
        return [v2_lib.field_row(self.md(m.text, where), fields, label_frac=m.label_frac)]

    def b_page_one(self, m, where):
        notes = None if m.ability_notes is None else {k: self.md(v, f"{where} {k}") for k, v in m.ability_notes.items()}
        return v2_lib.page_one(self.ch, ability_notes=notes)

    def b_spell_strip(self, m, where):
        return [v2_lib.spell_strip(self.ch)]

    def b_spell_cards(self, m, where):
        notes = {k: self.md(v, f"{where} note {k!r}") for k, v in m.notes.items()}
        return v2_lib.spell_cards(self.ch, notes, order=m.order)

    def b_feature_cards(self, m, where):
        if m.auto:
            from .characters.layouts import feature_card_blocks
            if self.ch.layout is None:
                raise ContentError(f"{where}: feature_cards auto: true needs the character's rules data")
            out = []
            for j, item in enumerate(feature_card_blocks(self.ch.layout)):
                n, mm = B.parse_block(item, self.kinds, f"{where} > auto {j + 1}")
                out += self.render(n, mm, f"{where} > auto {j + 1}")
            return out
        groups = [(self.md(g.heading, where), list(g.features)) for g in m.groups]
        tips = {k: self.md(v, f"{where} tip {k!r}") for k, v in m.tips.items()}
        overrides = {}
        for name, o in m.overrides.items():
            w = f"{where} override {name!r}"
            d = {}
            for field in ("name", "src", "uses", "tip"):
                v = getattr(o, field)
                if v is not None:
                    d[field] = self.md(v, f"{w}.{field}")
            if o.text is not None:
                d["text"] = (self.md(o.text, f"{w}.text") if isinstance(o.text, str)
                             else [self.md(t, f"{w}.text[{i}]") for i, t in enumerate(o.text)])
            overrides[name] = d
        return v2_lib.feature_cards(self.ch, groups, tips=tips, overrides=overrides)

    def b_coins(self, m, where):
        return v2_lib.coins(self.ch)

    def b_glossary(self, m, where):
        entries = None if m.entries is None else [(self.md(k, where), self.md(v, where)) for k, v in m.entries]
        return [v2_lib.glossary(entries)]

    def b_stages(self, m, where):
        return [v2_lib.stage_table([(self.md(k, where), self.md(v, where)) for k, v in m.stages])]


# ---------------------------------------------------------------- guide
class GuideRenderer(_Renderer):
    lib = guide_lib
    kinds = {**B.GUIDE_BLOCKS, **B.GUIDE_DATA_BLOCKS}

    @property
    def expand_kinds(self):
        from .characters.layouts import GUIDE_EXPAND
        return GUIDE_EXPAND

    @property
    def C(self):
        return guide_lib.SECTION_COLOURS

    def rows(self, rows, where):
        return [[self.md(c, f"{where} row {r + 1} col {j + 1}") for j, c in enumerate(row)] for r, row in enumerate(rows)]

    def b_section(self, m, where):
        return guide_lib.section(m.number, self.plain(m.title, where), self.plain(m.sub, where), self.C[m.colour])

    def b_h3(self, m, where):
        return [guide_lib.h3(self.md(m.text, where))]

    def b_para(self, m, where):
        return [guide_lib.P(self.md(m.text, where), getattr(guide_lib, m.style))]

    def b_bullets(self, m, where):
        style = None if m.style is None else getattr(guide_lib, m.style)
        return guide_lib.bullets([self.md(t, f"{where} item {i + 1}") for i, t in enumerate(m.items)], style=style)

    def b_numbered(self, m, where):
        return guide_lib.numbered([self.md(t, f"{where} item {i + 1}") for i, t in enumerate(m.items)])

    def b_checklist(self, m, where):
        return guide_lib.checklist([self.md(t, f"{where} item {i + 1}") for i, t in enumerate(m.items)])

    def b_table(self, m, where):
        kept, highlight = [], list(m.highlight_rows)
        first = 1 if m.header else 0
        for r, row in enumerate(m.rows):
            if isinstance(row, B.TableRow):
                w = f"{where} row {r + 1}"
                if row.when is not None and not self.cond(row.when, f"{w} when"):
                    continue
                if row.highlight is not None and self.cond(row.highlight, f"{w} highlight"):
                    highlight.append(first + len(kept))
                row = row.cells
            kept.append(row)
        rows = self.rows(([m.header] if m.header else []) + kept, where)
        return guide_lib.tbl(rows, list(m.widths), bold_first=m.bold_first, header=bool(m.header),
                             highlight_rows=tuple(highlight))

    def b_include(self, m, where):
        path, items = include.expand(self.ch, m, where)
        out = []
        for j, item in enumerate(items):
            w = f"{where} > guide/{path.name} block {j + 1}"
            name, model = B.parse_block(item, self.kinds, w)
            if name == "include":
                raise ContentError(f"{w}: an included section can't include another one")
            out += self.render(name, model, w)
        return out

    def b_spell_table(self, m, where):
        return guide_lib.spell_tbl(self.rows([m.header] + m.rows, where), widths=tuple(m.widths))

    def b_callout(self, m, where):
        content = self.md(m.text, where) if m.text is not None else self.nested(m.content, B.GUIDE_CALLOUT_ITEMS, where)
        return guide_lib.callout(content, title=self.md(m.title, f"{where} title"), strong=m.strong)

    def b_gap(self, m, where):
        return [guide_lib.gap(self.length(m.height))]

    def b_stat_tiles(self, m, where):
        return guide_lib.stat_tiles([tuple(r) for r in self.rows(m.tiles, where)], self.C[m.colour])

    def b_path_cards(self, m, where):
        return guide_lib.path_cards([tuple(r) for r in self.rows(m.paths, where)], best=self.md(m.best, where))

    def b_summary_table(self, m, where):
        items = [(self.md(r.label, where), r.colour, self.md(r.text, where)) for r in m.rows]
        return [guide_lib.summary_table(items, self.C)]

    def b_turn_flow(self, m, where):
        p = lambda s: self.plain(s, where)  # noqa: E731
        return [guide_lib.TurnFlow(self.C[m.colour],
                                   questions=[(p(q), p(s)) for q, s in m.questions],
                                   actions=[(p(a), p(s)) for a, s in m.actions],
                                   otherwise=(p(m.otherwise[0]), p(m.otherwise[1])))]

    def b_level_timeline(self, m, where):
        p = lambda s: self.plain(s, where)  # noqa: E731
        rows = [(p(r.level), p(r.title), [p(x) for x in r.lines],
                 p(r.choice) if isinstance(r.choice, str) else r.choice, r.hot) for r in m.rows]
        return [guide_lib.LevelTimeline(self.C[m.colour], rows)]


# ---------------------------------------------------------------- documents
class Story(list):
    """The flowables a content folder builds, plus .spans: one (start, end, spot) per top-level
    block, where story[start:end] came from that block and spot is "<folder>/<file> block <n>".
    Used by the tests to say which YAML block a story difference comes from."""

    def __init__(self):
        super().__init__()
        self.spans: list[tuple[int, int, str]] = []

    def add(self, items, spot):
        start = len(self)
        self.extend(items)
        self.spans.append((start, len(self), spot))


def doc_sections(folder, doc, kind):
    """The section files of a content folder (its own, or the base layout's: extends: base)."""
    from .characters.layouts import doc_paths
    return doc_paths(Path(folder), doc, kind)


def _story(renderer, paths, story=None):
    story = Story() if story is None else story
    for path in paths:
        for i, (where, name, model) in enumerate(read_section(path, renderer.kinds)):
            story.add(renderer.render(name, model, where), f"{path.parent.name}/{path.name} block {i + 1}")
    return story


def _base_check(ch, what):
    if ch.layout is not None:
        ch.layout.check(what)


def stories_only(ch, folder, doc):
    """Build a content folder's story without writing a PDF (the base layouts' preflight: every
    missing card and empty slot is known before anything is written)."""
    d, _ = read_doc(folder, B.V2Doc if doc == "v2" else B.GuideDoc)
    paths = doc_sections(folder, d, doc)
    with ch.markdown_text(), guide_lib.build_state():
        return _story(V2Renderer(ch) if doc == "v2" else GuideRenderer(ch), paths)


def build_v2(ch, folder, out):
    """v2 sheet from <character>/v2/."""
    doc, _ = read_doc(folder, B.V2Doc)
    if ch.layout is not None:
        ch.layout.missing = []
    with ch.markdown_text():
        story = _story(V2Renderer(ch), doc_sections(folder, doc, "v2"))
        _base_check(ch, f"{folder} (v2)")
        return v2_lib.build(ch, story, str(out))


def build_guide(ch, folder, out):
    """Guide from <character>/guide/. The cover (from _doc.yaml) comes first, then the body
    page template."""
    from .characters.layouts import guide_settings
    doc, p = read_doc(folder, B.GuideDoc)
    paths = doc_sections(folder, doc, "guide")
    doc = guide_settings(folder, doc)
    if ch.layout is not None:
        ch.layout.missing = []
    r = GuideRenderer(ch)
    w = f"{Path(folder).name}/{p.name}"
    with ch.markdown_text(), guide_lib.build_state():
        c = doc.cover
        story = Story()
        story.add(guide_lib.cover(r.md(c.title, f"{w} cover.title"), r.md(c.subtitle, f"{w} cover.subtitle"),
                                  r.md(c.line, f"{w} cover.line"), r.C[c.colour]) + [NextPageTemplate("body"), PageBreak()],
                  f"{w} cover")
        _story(r, paths, story)
        _base_check(ch, f"{folder} (guide)")
        return guide_lib.build_guide(story, str(out), footer=r.plain(doc.footer, f"{w} footer"),
                                     title=r.plain(doc.title, f"{w} title"), author=r.plain(doc.author, f"{w} author"))

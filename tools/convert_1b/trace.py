"""Run a character's v2.py / guide.py against recording stubs and turn what it builds into blocks.

The script runs with the names `from v2_lib import *` / `from guide_lib import *` would give it,
but every helper is a stub that records its call, and `ch` is a SymCharacter (sym.py), so numbers
read from the character come out as {{ }} templates. The recorded story is then mapped onto the
block types of blocks.py, one call -> one block, with the same arguments.

This runs the character's own Python file: a one-off tool for converting trusted content you
wrote, never part of the package.
"""
from __future__ import annotations

import builtins
import os
import re
from dataclasses import dataclass, field
from typing import Any

from dnd_doc_builder import guide_lib, v2_lib
from dnd_doc_builder.markdown_lite import SUBHEAD_CLOSE, SUBHEAD_OPEN

from .sym import Dim, Sym, SymCharacter, sgn
from .text import Checker, ConvertError


# ---------------------------------------------------------------- recorded calls
@dataclass
class StyleRef:
    name: str
    kw: dict = field(default_factory=dict)


@dataclass
class Call:
    fn: str
    args: tuple
    kw: dict


@dataclass
class PNode:
    text: Any
    style: StyleRef
    bullet: Any = None


class TableStub:
    def __init__(self, data, colWidths=None, rowHeights=None, **kw):
        self.data, self.colWidths, self.kw = data, colWidths, kw

    def setStyle(self, st):
        pass


def _recorder(name, returns_list=False):
    def f(*args, **kw):
        c = Call(name, args, kw)
        return [c] if returns_list else c
    f.__name__ = name
    return f


def _capture(ns, name):
    """The final build call: kept in ns['__captured__'][name]."""
    def f(*args, **kw):
        ns["__captured__"][name] = Call(name, args, kw)
    return f


def v2_namespace(symch):
    ns = {n: StyleRef(n) for n in ("body", "small", "tiny", "muted", "cell", "cellb", "cellc", "cellbc", "th", "thc",
                                   "h2", "h3", "label", "bigc", "midc", "bullet", "tinyc")}
    ns.update(
        P=lambda t, st=ns["body"]: PNode(t, st),
        Paragraph=lambda t, st, bulletText=None: PNode(t, st, bulletText),
        S=lambda name, **kw: StyleRef("S:" + name, kw),
        Table=TableStub, TableStyle=lambda *a, **k: None,
        CW=Dim("CW"), inch=Dim("inch"), half=Dim("half"),
        GREEN=StyleRef("colour:GREEN"), GREEN_L=StyleRef("colour:GREEN_L"), GOLD=StyleRef("colour:GOLD"),
        GOLD_L=StyleRef("colour:GOLD_L"), LINE=StyleRef("colour:LINE"),
        sgn=sgn, ch=symch, OUT="out.pdf",
    )
    for n in ("SectionBar", "grid_table", "Spacer", "callout", "green_callout", "PageBreak", "CondPageBreak",
              "Boxes", "Field", "field_row", "spell_strip", "two_cols", "stage_table", "glossary"):
        ns[n] = _recorder(n)
    for n in ("page_one", "spell_cards", "feature_cards", "coins", "blist"):
        ns[n] = _recorder(n, returns_list=True)
    ns["blist"] = lambda items: [PNode(i, ns["bullet"], "•") for i in items]
    ns["build"] = _capture(ns, "build")
    return ns


def guide_namespace(symch):
    ns = {n: StyleRef(n) for n in ("body", "small", "tiny", "cell", "cellb", "th", "bul", "num")}
    ns["SECTION_COLOURS"] = {k: StyleRef("colour:" + k) for k in guide_lib.SECTION_COLOURS}
    ns.update(P=lambda t, st=ns["body"]: PNode(t, st), CW=Dim("CW"), inch=Dim("inch"), sgn=sgn,
              ch=symch, OUT="out.pdf")
    for n in ("NextPageTemplate", "PageBreak", "CondPageBreak", "TurnFlow", "LevelTimeline", "summary_table"):
        ns[n] = _recorder(n)
    ns["build_guide"] = _capture(ns, "build_guide")
    for n in ("cover", "section", "callout", "tbl", "bullets", "numbered", "checklist", "spell_tbl", "stat_tiles",
              "path_cards"):
        ns[n] = _recorder(n, returns_list=True)
    ns["h3"] = lambda t: PNode(t, StyleRef("h3"))
    ns["para"] = lambda t: PNode(t, ns["body"])
    ns["gap"] = lambda h=6: Call("gap", (h,), {})
    return ns


def run(path, ns):
    """Run the content file with the stub namespace; returns the namespace afterwards."""
    src = open(path, encoding="utf-8").read()
    src = re.sub(r"^from (v2_lib|guide_lib) import \*.*$", "", src, flags=re.M)
    ns.update(__file__=os.path.abspath(path), __name__="__content__", __builtins__=builtins, __captured__={})
    exec(compile(src, path, "exec"), ns)   # the character's own, trusted content script
    return ns


# ---------------------------------------------------------------- calls -> blocks
def _one(c, name):
    if not (isinstance(c, Call) and c.fn == name):
        raise ConvertError(f"expected {name}, got {c!r}")
    return c


def _length(v):
    if isinstance(v, Dim):
        return v.length()
    if isinstance(v, (int, float)):
        return v
    raise ConvertError(f"not a length: {v!r}")


def _width_fracs(ws):
    out = []
    for w in ws:
        if not (isinstance(w, Dim) and w.unit == "CW" and w.off == 0):
            raise ConvertError(f"table width {w!r} isn't a fraction of CW")
        out.append(w.k)
    return out


def _textval(v):
    """A text value the script built: str, or a bare Sym / number used as text."""
    if isinstance(v, Sym):
        return str(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    if isinstance(v, str):
        return v
    raise ConvertError(f"not text: {v!r}")


def _wrap_of(rl):
    for tag in ("b", "i"):
        o, c = f"<{tag}>", f"</{tag}>"
        if rl.startswith(o) and rl.endswith(c):
            inner = rl[len(o):-len(c)]
            if o not in inner and c not in inner:
                return tag, inner
    return None, rl


class V2Converter:
    def __init__(self, checker: Checker):
        self.k = checker
        self.special = checker.special

    def md(self, t, where):
        return self.k.md(_textval(t), where)

    # a paragraph (in the story, or nested)
    def para(self, p: PNode, where):
        st = p.style.name
        if p.bullet is not None:
            raise ConvertError(f"{where}: bullet paragraph outside a list")
        text = _textval(p.text)
        if text.startswith(SUBHEAD_OPEN) and text.endswith(SUBHEAD_CLOSE) and st == "body":
            self.special.append(f"{where}: inline heading font tag -> subhead block")
            return {"subhead": self.md(text[len(SUBHEAD_OPEN):-len(SUBHEAD_CLOSE)], where)}
        md = self.md(text, where)
        return {"para": md} if st == "body" else {"para": {"text": md, "style": st}}

    def items(self, seq, where):
        """A list of story items -> blocks (consecutive bullet paragraphs -> one bullets block)."""
        out, in_list = [], False
        for i, it in enumerate(seq):
            w = f"{where}[{i}]"
            if isinstance(it, PNode) and it.bullet == "•" and it.style.name == "bullet":
                item = self.md(it.text, w)
                if in_list:
                    out[-1]["bullets"].append(item)
                else:
                    out.append({"bullets": [item]})
                    in_list = True
                continue
            in_list = False
            out.append(self.item(it, w))
        return out

    def item(self, it, where):
        if isinstance(it, PNode):
            return self.para(it, where)
        if isinstance(it, TableStub):
            return self.raw_table(it, where)
        if not isinstance(it, Call):
            raise ConvertError(f"{where}: unexpected {it!r}")
        return getattr(self, "c_" + it.fn)(it, where)

    def c_SectionBar(self, c, where):
        title, sub = (list(c.args) + [None])[:2]
        sub = c.kw.get("sub", sub)
        if sub is None:
            return {"bar": self.k.plain(_textval(title), where)}
        return {"bar": {"title": self.k.plain(_textval(title), where), "sub": self.k.plain(_textval(sub), where)}}

    def c_Spacer(self, c, where):
        assert c.args[0] == 1
        return {"space": _length(c.args[1])}

    def c_PageBreak(self, c, where):
        return "page_break"

    def c_CondPageBreak(self, c, where):
        return {"cond_page_break": _length(c.args[0])}

    def c_spell_strip(self, c, where):
        if len(c.args) > 1 or c.kw:
            raise ConvertError(f"{where}: spell_strip arguments")
        return "spell_strip"

    def c_coins(self, c, where):
        return "coins"

    def c_page_one(self, c, where):
        assert set(c.kw) <= {"ability_notes"} and len(c.args) == 1
        notes = c.kw.get("ability_notes")
        if notes is None:
            return "page_one"
        return {"page_one": {"ability_notes": {k: self.md(v, f"{where} {k}") for k, v in notes.items()}}}

    def c_spell_cards(self, c, where):
        args = list(c.args[1:])
        notes = c.kw.get("notes", args[0] if args else {})
        out = {"notes": {k: self.md(v, f"{where} note {k}") for k, v in notes.items()}}
        if c.kw.get("order"):
            out["order"] = list(c.kw["order"])
        if set(c.kw) - {"notes", "order"}:
            raise ConvertError(f"{where}: spell_cards arguments {c.kw}")
        return {"spell_cards": out}

    def c_feature_cards(self, c, where):
        groups = [{"heading": self.md(h, where), "features": list(names)} if h is not None else {"features": list(names)}
                  for h, names in c.args[1]]
        out = {"groups": groups}
        tips = c.kw.get("tips")
        if tips:
            out["tips"] = {k: (None if v is None else self.md(v, f"{where} tip {k}")) for k, v in tips.items()}
        ov = c.kw.get("overrides")
        if ov:
            out["overrides"] = {}
            for name, d in ov.items():
                o = {}
                for f, v in d.items():
                    w = f"{where} override {name}.{f}"
                    o[f] = [self.md(x, w) for x in v] if isinstance(v, list) else self.md(v, w)
                out["overrides"][name] = o
        return {"feature_cards": out}

    def c_callout(self, c, where):
        content = c.args[0]
        bg, border = c.kw.get("bg"), c.kw.get("border")
        colour = "gold"
        if bg is not None or border is not None:
            if (bg.name, border.name) != ("colour:GREEN_L", "colour:GREEN"):
                raise ConvertError(f"{where}: callout colours {bg}, {border}")
            colour = "green"
        if isinstance(content, str) or isinstance(content, Sym):
            md = self.md(content, where)
            return {"callout": md} if colour == "gold" else {"callout": {"text": md, "colour": colour}}
        blocks = self.items(content, where)
        out = {"content": blocks}
        if colour != "gold":
            out = {"colour": colour, **out}
        return {"callout": out}

    def c_field_row(self, c, where):
        text, fields = c.args[:2]
        out = {"text": self.md(text, where),
               "fields": [dict(name=n, width=_length(w), **({"value": v} if v else {})) for n, w, v in fields]}
        if "label_frac" in c.kw:
            out["label_frac"] = c.kw["label_frac"]
        return {"field_row": out}

    def cell(self, v, where):
        """-> (code or None, yaml cell)."""
        if isinstance(v, PNode):
            text = _textval(v.text)
            tag, inner = _wrap_of(text)
            code = v.style.name + (f"/{tag}" if tag else "")
            return code, self.md(inner if tag else text, where)
        if isinstance(v, Call) and v.fn == "Boxes":
            n, key = v.args[:2]
            size = v.kw.get("size", 9)
            gap = v.kw.get("gap", 3)
            cell = {"boxes": _textval(n) if isinstance(n, Sym) else n, "key": key}
            if size != 10:
                cell["size"] = size
            if gap != 3:
                cell["gap"] = gap
            return None, cell
        raise ConvertError(f"{where}: unsupported table cell {v!r}")

    def c_grid_table(self, c, where):
        rows, widths = c.args[:2]
        kw = dict(c.kw)
        header = kw.pop("header", True)
        if (not header and kw == {"pad": 2.5} and _width_fracs(widths) == [0.25, 0.75]
                and all(len(r) == 2 and r[0].style.name == r[1].style.name == "cell" for r in rows)):
            entries = []
            for r, (k, v) in enumerate(rows):
                tag, inner = _wrap_of(_textval(k.text))
                if tag != "b":
                    break
                entries.append([self.md(inner, f"{where} row {r}"), self.md(v.text, f"{where} row {r}")])
            else:
                self.special.append(f"{where}: hand-built glossary table -> glossary block with its own entries")
                return {"glossary": entries}
        out = {"widths": _width_fracs(widths)}
        n = len(widths)
        body = rows[1:] if header else rows
        coded = [[self.cell(v, f"{where} row {r} col {j}") for j, v in enumerate(row)] for r, row in enumerate(body)]
        # column codes: the most common code in each column
        cols = []
        for j in range(n):
            codes = [row[j][0] for row in coded if row[j][0] is not None]
            cols.append(max(set(codes), key=codes.count) if codes else "cell")
        default = ["cell/b"] + ["cell"] * (n - 1)
        if header:
            hdr = []
            for j, v in enumerate(rows[0]):
                code, md = self.cell(v, f"{where} header {j}")
                centred = getattr(v2_lib, cols[j].split("/")[0]).alignment == 1
                hdr.append(md if code == ("thc" if centred else "th") else {"text": md, "style": code})
            out["header"] = hdr
        if cols != default:
            out["cols"] = cols
        out["rows"] = [[md if (code is None or code == cols[j]) else {"text": md, "style": code}
                        for j, (code, md) in enumerate(row)] for row in coded]
        for k in ("pad", "zebra", "align_top"):
            if k in kw:
                out[k] = kw.pop(k)
        if kw:
            raise ConvertError(f"{where}: grid_table arguments {kw}")
        return {"table": out}

    def raw_table(self, t: TableStub, where):
        if t.colWidths == [Dim("half", 1.0, 10), Dim("half")] and len(t.data) == 1 and len(t.data[0]) == 2:
            left, right = t.data[0]
            return {"two_cols": {"left": self.items(left, f"{where} left"), "right": self.items(right, f"{where} right")}}
        if t.colWidths == [0.15 * Dim("CW"), 0.85 * Dim("CW")] and all(
                isinstance(r[0], PNode) and r[0].style.name == "S:bk" for r in t.data):
            stages = []
            for r in t.data:
                tag, inner = _wrap_of(_textval(r[0].text))
                assert tag == "b" and r[1].style.name == "body"
                stages.append([self.md(inner, where), self.md(r[1].text, where)])
            self.special.append(f"{where}: hand-built backstory Table -> stages block (v2_lib.stage_table)")
            return {"stages": stages}
        raise ConvertError(f"{where}: a raw Table that matches no block: {t.colWidths}")


class GuideConverter:
    def __init__(self, checker: Checker):
        self.k = checker
        self.special = checker.special

    def md(self, t, where):
        return None if t is None else self.k.md(_textval(t), where)

    def colour(self, c):
        assert c.name.startswith("colour:"), c
        return c.name[len("colour:"):]

    def para(self, p: PNode, where):
        md = self.md(p.text, where)
        if p.style.name == "h3":
            return {"h3": md}
        return {"para": md} if p.style.name == "body" else {"para": {"text": md, "style": p.style.name}}

    def item(self, it, where):
        if isinstance(it, PNode):
            return self.para(it, where)
        return getattr(self, "c_" + it.fn)(it, where)

    def rows(self, rows, where):
        return [[self.md(c, f"{where} row {r} col {j}") for j, c in enumerate(row)] for r, row in enumerate(rows)]

    def c_PageBreak(self, c, where):
        return "page_break"

    def c_CondPageBreak(self, c, where):
        return {"cond_page_break": _length(c.args[0])}

    def c_gap(self, c, where):
        return {"gap": c.args[0]} if c.args[0] != 6 else "gap"

    def c_section(self, c, where):
        number, title, sub, colour = c.args
        out = {}
        if number is not None:
            out["number"] = number
        out.update(title=self.k.plain(title, where), sub=self.k.plain(sub, where), colour=self.colour(colour))
        return {"section": out}

    def c_tbl(self, c, where):
        rows, widths = c.args[:2]
        kw = dict(c.kw)
        header = kw.pop("header", True)
        out = {"widths": list(widths)}
        conv = self.rows(rows, where)
        if header:
            out["header"], conv = conv[0], conv[1:]
        out["rows"] = conv
        if "bold_first" in kw:
            out["bold_first"] = kw.pop("bold_first")
        if "highlight_rows" in kw:
            out["highlight_rows"] = list(kw.pop("highlight_rows"))
        if kw:
            raise ConvertError(f"{where}: tbl arguments {kw}")
        return {"table": out}

    def c_spell_tbl(self, c, where):
        rows = c.args[0]
        conv = self.rows(rows, where)
        out = {}
        widths = c.kw.get("widths", (0.22, 0.15, 0.43, 0.20))
        if tuple(widths) != (0.22, 0.15, 0.43, 0.20):
            out["widths"] = list(widths)
        out.update(header=conv[0], rows=conv[1:])
        return {"spell_table": out}

    def c_bullets(self, c, where):
        items = [self.md(x, f"{where} item {i}") for i, x in enumerate(c.args[0])]
        st = c.kw.get("style")
        return {"bullets": items} if st is None else {"bullets": {"items": items, "style": st.name}}

    def c_numbered(self, c, where):
        return {"numbered": [self.md(x, f"{where} item {i}") for i, x in enumerate(c.args[0])]}

    def c_checklist(self, c, where):
        return {"checklist": [self.md(x, f"{where} item {i}") for i, x in enumerate(c.args[0])]}

    def c_callout(self, c, where):
        content = c.args[0]
        out = {}
        if isinstance(content, (str, Sym)):
            out["text"] = self.md(content, where)
        else:
            out["content"] = [self.item(x, f"{where}[{i}]") for i, x in enumerate(content)]
        if c.kw.get("title"):
            out["title"] = self.md(c.kw["title"], f"{where} title")
        if c.kw.get("strong"):
            out["strong"] = True
        if set(out) == {"text"}:
            return {"callout": out["text"]}
        return {"callout": out}

    def c_stat_tiles(self, c, where):
        items, colour = c.args
        return {"stat_tiles": {"colour": self.colour(colour), "tiles": self.rows(items, where)}}

    def c_path_cards(self, c, where):
        out = {"paths": self.rows(c.args[0], where)}
        if c.kw.get("best"):
            out["best"] = self.md(c.kw["best"], where)
        return {"path_cards": out}

    def c_summary_table(self, c, where):
        items = c.args[0]
        assert c.args[1] is not None
        return {"summary_table": [{"label": self.md(a, where), "colour": key, "text": self.md(t, where)}
                                  for a, key, t in items]}

    def c_TurnFlow(self, c, where):
        p = lambda s: None if s is None else self.k.plain(s, where)  # noqa: E731
        return {"turn_flow": {"colour": self.colour(c.args[0]),
                              "questions": [[p(q), p(s)] for q, s in c.kw["questions"]],
                              "actions": [[p(a), p(s)] for a, s in c.kw["actions"]],
                              "otherwise": [p(x) for x in c.kw["otherwise"]]}}

    def c_LevelTimeline(self, c, where):
        p = lambda s: self.k.plain(s, where)  # noqa: E731
        rows = []
        for lvl, title, subs, choice, hot in c.args[1]:
            r = {"level": p(lvl), "title": p(title)}
            if subs:
                r["lines"] = [p(s) for s in subs]
            if choice:
                r["choice"] = p(choice) if isinstance(choice, str) else True
            if hot:
                r["hot"] = True
            rows.append(r)
        return {"level_timeline": {"colour": self.colour(c.args[0]), "rows": rows}}

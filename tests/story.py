"""Story recorder: what a v2 / guide build hands to ReportLab, as plain JSON, and a readable diff.

The recorder hooks v2_lib.build and guide_lib.build_guide, so it captures the story list right
before the document is built, whichever path made it (a Python content script or the YAML
block renderer). Per flowable it keeps:

  Paragraph   type, the full effective style, the text as ReportLab's parser fragments
              (adjacent fragments with the same attributes merged, so `&middot;` and `·`
              record the same), bulletText
  Table       column widths, row heights, repeatRows, every cell (recursively), the style
              commands (background, line, span, nosplit) and the effective cell styles
  others      Spacer, PageBreak, CondPageBreak, NextPageTemplate, KeepTogether, TableOfContents,
              and the simple attributes of custom flowables (SectionBar, Boxes, Field, TurnFlow,
              LevelTimeline, Box, ...)

Two recordings of the same output compare equal; `diff()` lists where two recordings differ, by
path (e.g. `story[12].cells[3][1].frags[0].text`).

Elias's text is private, so recordings are never committed: the tests rebuild the oracle (the
Python content path) in every run.
"""
from __future__ import annotations

import contextlib
import json
from typing import Any

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (CondPageBreak, Flowable, KeepTogether, NextPageTemplate, PageBreak,
                                Paragraph, Spacer, Table)
from reportlab.platypus.tableofcontents import TableOfContents

from dnd_doc_builder import guide_lib, v2_lib

# Fragment attributes that don't change what is drawn.
_FRAG_IGNORE = {"text", "__tag__", "us_lines"}
# Effective CellStyle attributes (reportlab.platypus.tables.CellStyle).
_CELL_ATTRS = ("fontname", "fontsize", "leading", "leftPadding", "rightPadding", "topPadding",
               "bottomPadding", "firstLineIndent", "color", "alignment", "background", "valign",
               "href", "destination")
_STYLE_ATTRS = tuple(sorted(ParagraphStyle.defaults))


# ---------------------------------------------------------------- values
def value(v: Any) -> Any:
    """A JSON-safe copy of a simple value: colours become [r, g, b, a], tuples become lists."""
    if isinstance(v, colors.Color):
        return {"colour": [v.red, v.green, v.blue, v.alpha]}
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, (list, tuple)):
        return [value(x) for x in v]
    if isinstance(v, dict):
        return {str(k): value(x) for k, x in v.items()}
    if isinstance(v, Flowable):
        return flowable(v)
    if isinstance(v, ParagraphStyle):
        return style(v)
    return {"repr": type(v).__name__}


def style(st: ParagraphStyle) -> dict:
    out = {"name": st.name}
    for a in _STYLE_ATTRS:
        out[a] = value(getattr(st, a, None))
    return out


def frags(p: Paragraph) -> list[dict]:
    """The paragraph's parser fragments, adjacent ones with equal attributes merged."""
    out: list[dict] = []
    for f in getattr(p, "frags", []):
        attrs = {k: value(v) for k, v in sorted(vars(f).items()) if k not in _FRAG_IGNORE}
        text = getattr(f, "text", "")
        if out and not attrs.get("lineBreak") and not out[-1]["attrs"].get("lineBreak") and out[-1]["attrs"] == attrs:
            out[-1]["text"] += text
        else:
            out.append({"text": text, "attrs": attrs})
    return [f for f in out if f["text"] or f["attrs"].get("lineBreak")]


def cell(v: Any) -> Any:
    if isinstance(v, str):
        return {"str": v}
    if isinstance(v, (list, tuple)):
        return [cell(x) for x in v]
    return value(v)


def flowable(f: Flowable) -> dict:
    kind = type(f).__name__
    if isinstance(f, Paragraph):
        return {"type": kind, "style": style(f.style), "frags": frags(f),
                "bulletText": value(getattr(f, "bulletText", None))}
    if isinstance(f, Table):
        rows = len(f._cellvalues)
        return {
            "type": kind,
            "colWidths": value(f._argW), "rowHeights": value(f._argH), "repeatRows": value(f.repeatRows),
            "cells": [[cell(c) for c in row] for row in f._cellvalues],
            "background": value(f._bkgrndcmds), "lines": value(f._linecmds),
            "spans": value(f._spanCmds), "nosplit": value(f._nosplitCmds),
            "cellStyles": [[{a: value(getattr(cs, a, None)) for a in _CELL_ATTRS} for cs in f._cellStyles[r]]
                           for r in range(rows)],
        }
    if isinstance(f, KeepTogether):
        return {"type": kind, "content": [flowable(x) for x in f._content]}
    if isinstance(f, TableOfContents):
        return {"type": kind, "levelStyles": [style(s) for s in f.levelStyles], "dotsMinLevel": f.dotsMinLevel}
    if isinstance(f, CondPageBreak):
        return {"type": kind, "height": f.height}
    if isinstance(f, NextPageTemplate):
        return {"type": kind, "action": value(f.action)}
    if type(f) in (PageBreak, Spacer):
        return {"type": kind, "width": value(getattr(f, "width", None)), "height": value(getattr(f, "height", None))}
    # custom flowables: their simple public attributes
    out = {"type": kind}
    for k, v in sorted(vars(f).items()):
        if k.startswith("_") or k in ("canv", "encoding", "hAlign", "vAlign"):
            continue
        out[k] = value(v)
    if isinstance(f, guide_lib.Box):
        out["snapshot_colour"] = value(guide_lib.ST_color_snapshot.get(id(f)))
    return out


def story(items: list) -> list[dict]:
    return [flowable(f) for f in items]


# ---------------------------------------------------------------- capture
class Recording(dict):
    """{doc: {"settings", "story"}}, plus .spans: {doc: [[start, end, spot], ...]} for YAML builds."""

    def __init__(self):
        super().__init__()
        self.spans: dict[str, list] = {}

@contextlib.contextmanager
def recording(build: bool = True):
    """Record every v2 / guide story built inside the block: {"v2": {...}, "guide": {...}}.
    A story built from YAML content also leaves its block spans in rec.spans[doc] (see
    content_render.Story), for locate().

    build=False skips writing the PDF (faster, for story-only comparisons)."""
    rec = Recording()
    orig_v2, orig_guide = v2_lib.build, guide_lib.build_guide

    def spans(doc, items):
        if getattr(items, "spans", None) is not None:
            rec.spans[doc] = [list(s) for s in items.spans]

    def v2_build(ch, items, out):
        rec["v2"] = {"settings": {"name": ch.name, "player": ch.player}, "story": story(items)}
        spans("v2", items)
        return orig_v2(ch, items, out) if build else out

    def guide_build(items, out, footer, title, author):
        rec["guide"] = {"settings": {"footer": footer, "title": title, "author": author}, "story": story(items)}
        spans("guide", items)
        return orig_guide(items, out, footer=footer, title=title, author=author) if build else out

    v2_lib.build, guide_lib.build_guide = v2_build, guide_build
    try:
        yield rec
    finally:
        v2_lib.build, guide_lib.build_guide = orig_v2, orig_guide


def dumps(recording_: dict) -> str:
    return json.dumps(recording_, indent=1, ensure_ascii=False, sort_keys=True)


# ---------------------------------------------------------------- diff
def diff(a: Any, b: Any, path: str = "", limit: int = 30) -> list[str]:
    """Where two recordings differ: ["story[3].frags[0].text: 'DC 15' != 'DC 16'", ...]."""
    out: list[str] = []
    _diff(a, b, path, out, limit)
    if len(out) >= limit:
        out.append(f"... (stopped after {limit} differences)")
    return out


def _short(v: Any) -> str:
    s = json.dumps(v, ensure_ascii=False, sort_keys=True)
    return s if len(s) <= 160 else s[:157] + "..."


def _label(v: Any) -> str:
    if isinstance(v, dict) and "type" in v:
        t = v["type"]
        if t.endswith("Paragraph") or t == "Paragraph":
            return f"{t} {''.join(f['text'] for f in v.get('frags', []))[:50]!r}"
        return t
    return _short(v)


def _diff(a, b, path, out, limit):
    if len(out) >= limit:
        return
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        out.append(f"{path or '<root>'}: {_short(a)} != {_short(b)}")
        return
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append(f"{path}.{k}: missing on the left")
            elif k not in b:
                out.append(f"{path}.{k}: missing on the right")
            else:
                _diff(a[k], b[k], f"{path}.{k}" if path else k, out, limit)
            if len(out) >= limit:
                return
    elif isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            _diff(x, y, f"{path}[{i}]", out, limit)
            if len(out) >= limit:
                return
        if len(a) != len(b):
            n = min(len(a), len(b))
            extra = a[n:] if len(a) > n else b[n:]
            side = "left" if len(a) > n else "right"
            out.append(f"{path}: length {len(a)} != {len(b)}; first extra on the {side}: {_label(extra[0])}")
    elif a != b:
        out.append(f"{path or '<root>'}: {_short(a)} != {_short(b)}")


# ---------------------------------------------------------------- where a difference comes from
def locate(path: str, spans: list | None) -> str:
    """A diff path in a YAML-built story -> the block it came from:
    "story[12].cells[1][2].frags[0].text" -> "v2/01-attacks.yaml block 3: [0].cells[1][2].frags[0].text"
    (the index inside the block's flowables, then the rest of the path). Other paths are kept."""
    import re
    m = re.match(r"^story\[(\d+)\](.*)$", path)
    if not m or not spans:
        return path
    n = int(m.group(1))
    for start, end, spot in spans:
        if start <= n < end:
            return f"{spot}: [{n - start}]{m.group(2)}"
    return path


def diff_spots(a: dict, b: dict, spans: list | None, limit: int = 10_000) -> list[str]:
    """Every place two recordings of one document differ, located by block, without the text."""
    out = []
    for line in diff(a, b, limit=limit):
        path = line.split(": ", 1)[0] if not line.startswith("...") else line
        out.append(locate(path, spans))
    return out

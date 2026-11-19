"""ReportLab markup (as the Python content wrote it) -> Markdown-lite, with an equivalence check.

  <b>x</b> -> **x**   <i>x</i> -> *x*   <br/> -> newline   &middot; -> ·   * -> \\*   \\ -> \\\\
  {{ templates }} pass through untouched

The check: ReportLab's parser must give the same fragments for md_to_rl(new) as for the original
string (templates filled with the character's values: raw in the original, as the old eval did;
escaped in the new, as Markdown-lite does). Anything else in the markup (other tags) is an error
to hand-fix.
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from reportlab.platypus import Paragraph  # noqa: E402

from dnd_doc_builder import v2_lib  # noqa: E402
from dnd_doc_builder.common import TEMPLATE_RE  # noqa: E402
from dnd_doc_builder.markdown_lite import md_to_rl  # noqa: E402
from story import frags  # noqa: E402  (tests/story.py: the same fragment normalisation as the story test)

_TOKEN = re.compile(r"\{\{.*?\}\}|</?b>|</?i>|<br\s*/?>|&#?\w+;|[*\\]|<[^>]*>")


class ConvertError(ValueError):
    pass


def rl_to_md(rl: str) -> str:
    # adjacent same-style runs merge in ReportLab anyway; empty ones vanish
    rl = rl.replace("</b><b>", "").replace("</i><i>", "").replace("<b></b>", "").replace("<i></i>", "")
    out, pos = [], 0
    for m in _TOKEN.finditer(rl):
        out.append(rl[pos:m.start()])
        t = m.group(0)
        if t.startswith("{{"):
            out.append(t)
        elif t in ("<b>", "</b>"):
            out.append("**")
        elif t in ("<i>", "</i>"):
            out.append("*")
        elif t.startswith("<br"):
            out.append("\n")
        elif t.startswith("&"):
            ch = html.unescape(t)
            if ch == t:
                raise ConvertError(f"unknown entity {t} in {rl!r}")
            out.append(ch.replace("\\", "\\\\").replace("*", "\\*"))
        elif t == "*":
            out.append("\\*")
        elif t == "\\":
            out.append("\\\\")
        else:
            raise ConvertError(f"markup {t!r} has no Markdown-lite form: {rl!r}")
        pos = m.end()
    out.append(rl[pos:])
    return "".join(out)


class Checker:
    """Converts and checks strings against one character; counts what it did."""

    def __init__(self, ch):
        self.ch = ch
        self.ns = ch.ns()
        self.count = 0
        self.special: list[str] = []

    def legacy(self, rl):
        return TEMPLATE_RE.sub(lambda m: str(self.ch.eval_template(m.group(1), ns=self.ns)), rl)

    def new(self, md):
        return md_to_rl(md, fill=lambda e: self.ch.eval_template(e, ns=self.ns))

    def md(self, rl, where=""):
        """Convert one paragraph string and prove it parses the same."""
        if rl is None:
            return None
        md = rl_to_md(rl)
        try:
            new = self.new(md)
        except Exception as e:
            raise ConvertError(f"{where}: {e}\n  original: {rl!r}\n  converted: {md!r}") from None
        a = frags(Paragraph(self.legacy(rl), v2_lib.body))
        b = frags(Paragraph(new, v2_lib.body))
        if a != b:
            raise ConvertError(f"{where}: fragments differ\n  original: {rl!r}\n  converted: {md!r}")
        self.count += 1
        if "\\" in md:
            self.special.append(f"{where}: escape in {md!r}")
        return md

    def plain(self, s, where=""):
        """A plain-text field: kept as is (it was drawn as is)."""
        if s is None:
            return None
        if not isinstance(s, str):
            raise ConvertError(f"{where}: expected text, got {s!r}")
        from dnd_doc_builder.markdown_lite import plain
        plain(s)            # no leftover markup
        return s

"""Stat blocks inside spells (Animate Objects, Find Steed, Giant Insect, Summon Dragon) -> text items.

A stat block in the PDF: a shaded title bar (15 pt Gill Sans SemiBold, extracted as a table with a
caption and no rows), an italic type line, label lines (Optima Bold label, Optima value; a value
may wrap onto indented lines), a six-ability grid (a 6 pt "MOD SAVE" header and two shaded rows),
more label lines, then sections ("Traits", "Actions", "Bonus Actions": 12 pt Gill Sans) of
run-in paragraphs (Optima Bold Italic name). Paragraphs are separated by a larger line gap.

Stored verbatim, as text items (no monster fields: `monster` is reserved):
  {table: {caption: <name>, columns: ['', ''], rows: [['', <type line>], [AC, ...], [HP, ...], [Speed, ...]]}}
  {table: {columns: ['', '', MOD, SAVE], rows: [[Str, '16', '+3', '+3'], ... six rows]}}
  {table: {columns: ['', ''], rows: [[Immunities, ...], [Senses, ...], [Languages, ...], [CR, ...]]}}
  '**Traits**', '**Life Bond.** When you regain ...', '**Actions**', ...
The ability names are written as the PDF prints them (small capitals: Str, Dex, Con, Int, Wis,
Cha); the PDF's text layer has their small-capital glyphs in mixed case ("dex", "WiS").
"""
from __future__ import annotations

import re

from . import stream
from .stream import ConvertError, Line

ABILITY_ROW = re.compile(r"(\w{3}) ?(\d+) ([+−-]\d+) ([+−-]\d+)")
ABILITIES = ("Str", "Dex", "Con", "Int", "Wis", "Cha")
PARA_GAP = 14.0                 # baseline gap that starts a new paragraph (12 inside one)


def is_title(ln: Line) -> bool:
    return ln.font.startswith("GillSans-SemiBold") and abs(ln.size - 15) < 0.3


def is_part(ln: Line) -> bool:
    """A line that belongs to a stat block (after its title)."""
    if ln.font.startswith("Optima"):
        return True
    if ln.font == "GillSans" and (abs(ln.size - 6) < 0.3 or abs(ln.size - 12) < 0.3):
        return True                                   # the MOD SAVE header, a section heading
    return ln.font.startswith("GillSans-SemiBold-SC")  # the ability grid


def _plain(line_list) -> str:
    """Lines joined as plain text (hyphens resolved, no markup): a table cell."""
    return " ".join("".join(t for t, _ in stream.runs_of(line_list)).split())


def _label_rows(groups):
    rows = []
    for g in groups:
        first = g[0]
        label = first.spans[0][0].strip()
        rest = Line(first.page, first.col, first.base, first.x0, first.x1, first.size,
                    first.text[len(first.spans[0][0]):], first.spans[1:], None)
        rows.append([label, _plain([rest] + g[1:])])
    return rows


def parse(title: Line, lines: list[Line]) -> list:
    """The text items of one stat block (`lines`: everything after the title line)."""
    i = 0
    if not lines or not lines[0].font.startswith("Optima-Italic"):
        raise ConvertError(f"p. {title.page}: stat block {title.text!r}: no type line")
    head = [["", _plain([lines[0]])]]
    i = 1
    before, after, grid, cur = [], [], [], None
    target = before
    while i < len(lines) and not (lines[i].font == "GillSans" and abs(lines[i].size - 12) < 0.3):
        ln = lines[i]
        if ln.font.startswith("GillSans-SemiBold-SC"):
            grid.append(ln)
            target = after
        elif ln.font == "GillSans":                    # MOD SAVE header
            pass
        elif ln.font.startswith("Optima-Bold") and not ln.font.startswith("Optima-BoldItalic"):
            cur = [ln]
            target.append(cur)
        elif cur is not None and ln.font.startswith("Optima"):
            cur.append(ln)                             # a wrapped value
        else:
            raise ConvertError(f"p. {ln.page}: stat block {title.text!r}: unexpected line {ln.text[:40]!r}")
        i += 1
    abilities = []
    for ln in grid:
        found = ABILITY_ROW.findall(ln.text)
        if len(found) != 3:
            raise ConvertError(f"p. {ln.page}: stat block {title.text!r}: ability row {ln.text!r}")
        for name, score, mod, save in found:
            abilities.append([name.capitalize(), score, mod, save])
    if [a[0] for a in abilities] != list(ABILITIES):
        raise ConvertError(f"p. {title.page}: stat block {title.text!r}: abilities {[a[0] for a in abilities]}")
    items = [{"table": {"caption": title.text.strip(), "columns": ["", ""], "rows": head + _label_rows(before)}},
             {"table": {"columns": ["", "", "MOD", "SAVE"], "rows": abilities}},
             {"table": {"columns": ["", ""], "rows": _label_rows(after)}}]
    para: list[Line] = []

    def flush():
        if para:
            items.append(stream.markup(stream.runs_of(para)))
            para.clear()

    for ln in lines[i:]:
        if ln.font == "GillSans" and abs(ln.size - 12) < 0.3:
            flush()
            items.append(f"**{ln.text.strip()}**")
            continue
        if para and (ln.col != para[-1].col or ln.page != para[-1].page or ln.base - para[-1].base > PARA_GAP):
            flush()
        para.append(ln)
    flush()
    return items

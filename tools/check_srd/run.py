"""Run the SRD checks over the committed rules data.

    python -m tools.check_srd.run [--entry spell:bless] [--check verbatim|statline|table]

Checks (see verbatim.py and statlines.py):
  verbatim   every paragraph is in the PDF text of the entry's page(s)
  statline   spells: the level line and the four stat lines, rendered from the fields, equal the PDF
  table      armour / weapon rows, the class table and the language tables, rendered from the fields,
             equal the PDF rows
Exceptions (tools/check_srd/exceptions.yaml) excuse a known difference; an exception that no longer
matches anything is itself an error. The report goes to .cache/reports/check_srd.txt.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from dnd_doc_builder.content_yaml import load  # noqa: E402
from dnd_doc_builder.rules.loader import builtin_layers, load_layer, load_sources  # noqa: E402
from tools.check_srd import statlines, verbatim  # noqa: E402

EXCEPTIONS = Path(__file__).with_name("exceptions.yaml")
REPORT = REPO / ".cache" / "reports" / "check_srd.txt"
CHECKS = ("verbatim", "statline", "table")


@dataclass
class Problem:
    entry: str        # kind:id
    check: str
    where: str        # a paragraph path, a stat line number, a table row
    ours: str
    pdf: str
    page: str

    def line(self):
        return f"{self.entry} [{self.check}] {self.where} (p. {self.page}):\n    ours: {self.ours}\n    pdf:  {self.pdf}"


def srd_entries():
    """(entry dict, pages) for every committed SRD entry."""
    out = []
    problems = []
    for layer in builtin_layers():
        for x in load_layer(layer, load_sources(), problems):
            out.append((x.entry.model_dump(by_alias=True, exclude_none=True), x.entry.page_list))
    if problems:
        raise SystemExit("the rules data doesn't load:\n" + "\n".join(problems))
    return out


def check(entry: dict, pages, checks=CHECKS) -> list[Problem]:
    key = f"{entry['kind']}:{entry['id']}"
    pg = ", ".join(map(str, pages))
    out = []
    if "verbatim" in checks:
        hay = verbatim.haystack(pages)
        prose = verbatim.haystack(pages, tables=False)
        for path, md in verbatim.paragraphs(entry):
            if not (verbatim.needle(md).search(prose) or verbatim.needle(md).search(hay)):
                out.append(Problem(key, "verbatim", ".".join(map(str, path)), verbatim.plain(md)[:200],
                                   verbatim.closest(md, pages), pg))
        cells = verbatim.pdf_cells(pages)
        for path, cell, ci in verbatim.table_cells(entry):
            if not verbatim.cell_found(cell, hay, cells, ci):
                out.append(Problem(key, "verbatim", ".".join(map(str, path)), cell[:200],
                                   "(not a table cell or text on these pages)", pg))
    if "statline" in checks and entry["kind"] == "spell":
        ours = statlines.spell_lines(entry)
        pdf = statlines.pdf_spell_lines(entry["name"], pages)
        if pdf is None:
            out.append(Problem(key, "statline", "heading", entry["name"], "(no heading with this name)", pg))
        else:
            for i, (a, b) in enumerate(zip(ours, pdf + [""] * 5)):
                if a != b:
                    out.append(Problem(key, "statline", f"line {i + 1}", a, b, pg))
    if "table" in checks:
        if entry["kind"] == "armour":
            pdf = statlines.pdf_row(entry["name"], pages, ncols=6)
            ours = statlines.armour_row(entry)
            if pdf != ours:
                out.append(Problem(key, "table", "row", " | ".join(ours), " | ".join(pdf or ["(no row)"]), pg))
            cat = statlines.pdf_armour_category(entry, pages)
            if cat != statlines.armour_category_row(entry):
                out.append(Problem(key, "table", "category row", statlines.armour_category_row(entry), str(cat), pg))
        elif entry["kind"] == "weapon":
            pdf = statlines.pdf_row(entry["name"], pages, ncols=6)
            ours = statlines.weapon_row(entry)
            if pdf != ours:
                out.append(Problem(key, "table", "row", " | ".join(ours), " | ".join(pdf or ["(no row)"]), pg))
        elif entry["kind"] in ("gear", "pack"):
            ours = statlines.gear_row(entry)
            pdf = statlines.pdf_row(entry["name"], pages, ncols=len(ours))
            if pdf != ours:
                out.append(Problem(key, "table", "row", " | ".join(ours), " | ".join(pdf or ["(no row)"]), pg))
            if entry["kind"] == "pack":
                names = _item_names()
                ours = statlines.pack_contents_line(entry, names)
                para = next((verbatim.plain(t) for t in entry["text"] if isinstance(t, str)
                             and "contains the following items:" in t), "")
                listed = para.split("contains the following items: ", 1)[-1].rstrip(".")
                if listed != ours:
                    out.append(Problem(key, "statline", "contents", ours, listed, pg))
        elif entry["kind"] == "tool" and not entry.get("variant_of"):
            pdf = statlines.pdf_tool_lines(entry, pages)
            ours = statlines.tool_lines({**entry, "_variants": _variants_of(entry["id"])})
            for i, (a, b) in enumerate(zip(ours, (pdf or []) + [""] * len(ours))):
                if a != b and not _craft_matches(a, b):
                    out.append(Problem(key, "statline", f"line {i + 1}", a, b, pg))
        elif entry["kind"] == "language":
            ours = statlines.language_cells(entry)
            cap = "Standard Languages" if entry["rarity"] == "standard" else "Rare Languages"
            rows = statlines.pdf_caption_rows(cap, pages) or []
            found = ours in rows if len(ours) == 2 else any(ours[0] in r for r in rows[1:])
            if not found:
                out.append(Problem(key, "table", cap, " | ".join(ours), "(no such row / cell)", pg))
        if entry["kind"] == "background":
            labels = ("Ability Scores", "Feat", "Skill Proficiencies", "Tool Proficiency", "Equipment")
            ours = statlines.background_lines(entry, _items(), _feats())
            pdf = statlines.pdf_labelled_lines(entry["name"], pages, labels) or []
            for i, (a, b) in enumerate(zip(ours, pdf + [""] * len(ours))):
                if a != b:
                    out.append(Problem(key, "statline", f"line {i + 1}", a, b, pg))
        elif entry["kind"] == "species":
            ours = statlines.species_lines(entry)
            pdf = statlines.pdf_labelled_lines(entry["name"], pages, ("Creature Type", "Size", "Speed")) or []
            for i, (a, b) in enumerate(zip(ours, pdf + [""] * len(ours))):
                if a != b:
                    out.append(Problem(key, "statline", f"line {i + 1}", a, b, pg))
        elif entry["kind"] == "feat":
            ours, pdf = statlines.feat_line(entry), statlines.pdf_feat_line(entry["name"], pages)
            if ours != pdf:
                out.append(Problem(key, "statline", "category line", ours, str(pdf), pg))
        elif entry["kind"] == "rule":
            # name + tag round-trip to the printed heading (Rules Glossary or a chapter section)
            ours = statlines.rule_heading(entry)
            if not any(statlines.pdf_has_heading(ours, pages, size) for size in (12, 14)):
                out.append(Problem(key, "statline", "heading", ours, "(no 12 or 14 pt heading reads so)", pg))
        if entry["kind"] == "subclass":
            for f in entry.get("features", []):
                for ch in f.get("choices", []):
                    for opt in ch.get("options", []):
                        if opt.get("always_prepared"):
                            ours = statlines.option_prepared_rows(opt)
                            pdf = statlines.pdf_table_rows(opt["name"], pages)
                            if pdf != ours:
                                out.append(Problem(key, "table", f"{f['id']} option {opt['id']}", str(ours), str(pdf), pg))
        if entry["kind"] == "subclass" and entry.get("always_prepared"):
            pdf = statlines.pdf_always_prepared(entry, pages)
            ours = statlines.always_prepared_rows(entry)
            if pdf != ours:
                out.append(Problem(key, "table", "always-prepared spells", str(ours), str(pdf), pg))
        elif entry["kind"] == "class":
            pdf = statlines.pdf_class_rows(entry, pages)
            ours = statlines.class_rows(entry)
            if pdf is None:
                out.append(Problem(key, "table", "class table", "20 rows", "(no 20-row class table)", pg))
            else:
                for a, b in zip(ours, pdf):
                    if a != b:
                        out.append(Problem(key, "table", f"level {a[0]}", " | ".join(a), " | ".join(b), pg))
            # the starting equipment, rendered from its item references, vs the traits table's cell
            ours = statlines.equipment_line(entry["starting_equipment"], _items(), last_and=True)
            traits = entry["text"][0]["table"]["rows"] if entry.get("text") and isinstance(entry["text"][0], dict) else []
            cell = next((r[1] for r in traits if r[0] == "Starting Equipment"), None)
            pdf_cell = statlines.pdf_row("Starting Equipment", pages, ncols=2)
            if ours != cell or (pdf_cell and pdf_cell[1] != cell):
                out.append(Problem(key, "statline", "starting equipment", ours, str(pdf_cell[1] if pdf_cell else cell), pg))
    return out


_NAMES = {}


def _item_names() -> dict:
    """{item id: name} for every weapon, armour, gear, tool and pack in the SRD data."""
    if not _NAMES:
        for e, _ in srd_entries():
            if e["kind"] in ("weapon", "armour", "gear", "tool", "pack"):
                _NAMES[e["id"]] = e["name"]
    return _NAMES


_ITEMS, _FEATS = {}, {}


def _items() -> dict:
    """{item id: entry dict} for every weapon, armour, gear, tool and pack."""
    if not _ITEMS:
        for e, _ in srd_entries():
            if e["kind"] in ("weapon", "armour", "gear", "tool", "pack"):
                _ITEMS[e["id"]] = e
    return _ITEMS


def _feats() -> dict:
    if not _FEATS:
        _FEATS.update({e["id"]: e for e, _ in srd_entries() if e["kind"] == "feat"})
    return _FEATS


_VARIANTS = {}


def _variants_of(tool_id) -> list[dict]:
    if not _VARIANTS:
        _VARIANTS[None] = []
        for e, _ in srd_entries():
            if e["kind"] == "tool" and e.get("variant_of"):
                _VARIANTS.setdefault(e["variant_of"], []).append(e)
    return _VARIANTS.get(tool_id, [])


def _craft_matches(ours, pdf):
    """The Craft line holds item ids (craft: [antitoxin, healers-kit]); the PDF has their names."""
    if not (ours.startswith("Craft: ") and pdf.startswith("Craft: ")):
        return False
    from tools.convert_srd.spells import kebab
    from tools.convert_srd.gear import natural_id
    from tools.convert_srd.items import split_items
    def norm(x):
        return x if " " in x or "(" in x else x       # an id, or a group's text
    pdf_items = [natural_id(x) for x in split_items(pdf[len("Craft: "):])]
    ours_items = split_items(ours[len("Craft: "):])
    return len(pdf_items) == len(ours_items) and all(
        a == b or kebab(a) == b or natural_id(a) == b for a, b in zip(ours_items, pdf_items))


def load_exceptions():
    data = load(EXCEPTIONS).data or {}
    return data.get("exceptions") or []


def exception_entries(ex) -> dict:
    """{kind:id: page} that an exception covers: `entry` + `page`, or `entries: {kind:id: page}`
    (one difference that several entries share, e.g. the "Component:" label)."""
    return dict(ex["entries"]) if "entries" in ex else {ex["entry"]: ex["page"]}


def excused(p: Problem, exceptions) -> dict | None:
    """The exception that excuses this problem: same entry, check and place; and either the
    exact `ours` / `pdf` text, or `replace: [a, b]`: the PDF has ours with a replaced by b."""
    for ex in exceptions:
        if p.entry not in exception_entries(ex) or ex["check"] != p.check or ex.get("where", p.where) != p.where:
            continue
        if "replace" in ex:
            a, b = ex["replace"]
            if a in p.ours and p.ours.replace(a, b) == p.pdf:
                return ex
        elif ex.get("ours", p.ours) == p.ours and ex.get("pdf", p.pdf) == p.pdf:
            return ex
    return None


def run(only=(), checks=CHECKS, log=print, write_report=True):
    exceptions = load_exceptions()
    used = set()
    errors, excused_lines = [], []
    entries = srd_entries()
    n = 0
    for entry, pages in entries:
        key = f"{entry['kind']}:{entry['id']}"
        if only and key not in only:
            continue
        n += 1
        for p in check(entry, pages, checks):
            ex = excused(p, exceptions)
            if ex:
                used.add((id(ex), p.entry))
                excused_lines.append(f"excused: {p.entry} [{p.check}] {p.where}: {ex['reason']}")
            else:
                errors.append(p.line())
    if not only and set(checks) == set(CHECKS):
        for ex in exceptions:
            for key in exception_entries(ex):
                if (id(ex), key) not in used:
                    errors.append(f"stale exception (matches nothing): {key} [{ex['check']}] {ex.get('where', '')}")
    lines = [f"checked {n} entr{'y' if n == 1 else 'ies'} ({', '.join(checks)})"] + excused_lines + errors
    lines.append(f"{len(errors)} problem(s), {len(excused_lines)} excused")
    if write_report:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log("\n".join(lines))
    return 0 if not errors else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--entry", action="append", default=[], help="kind:id (repeatable; default: all)")
    ap.add_argument("--check", action="append", choices=CHECKS, help="default: all")
    a = ap.parse_args(argv)
    return run(only=a.entry, checks=tuple(a.check or CHECKS))


if __name__ == "__main__":
    sys.exit(main())

"""The Phase 2 spot-check sheet: 25 SRD entries drawn with a fixed seed, spread across every kind,
with the fields to check against the PDF by hand.

    python -m tools.check_srd.spotcheck [--seed N] [--count 25]

Writes .cache/reports/spot-check.md (our values, to compare with the PDF page; a Pass / Fail
column per field). Every one of the 12 kinds gets at least two entries; the rest are spells
(the largest kind). The results are recorded in docs/spot-check-phase2.md (ids, pages, pass /
fail, notes; no SRD text).
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from dnd_doc_builder.rules.loader import load_rules  # noqa: E402
from tools.check_srd import statlines  # noqa: E402

OUT = REPO / ".cache" / "reports" / "spot-check.md"
SEED = 20261120
KINDS = ("class", "subclass", "species", "background", "feat", "spell", "weapon", "armour", "gear", "tool",
         "pack", "condition")


def draw(rules, seed=SEED, count=25):
    rng = random.Random(seed)
    by_kind = {k: sorted(rules.all(k), key=lambda e: e.id) for k in KINDS}
    picked = []
    for k in KINDS:
        picked += rng.sample(by_kind[k], 2)
    rest = [e for e in by_kind["spell"] if e not in picked]
    picked += rng.sample(rest, count - len(picked))
    return picked


def _items(rules):
    return {e.id: e.model_dump(by_alias=True, exclude_none=True)
            for k in ("weapon", "armour", "gear", "tool", "pack") for e in rules.all(k)}


def fields(e, rules) -> list[tuple[str, str]]:
    d = e.model_dump(by_alias=True, exclude_none=True)
    first = next((t for t in d.get("text", []) if isinstance(t, str)), "")
    lead = (first[:90] + "…") if len(first) > 90 else first
    k = e.kind
    if k == "spell":
        lines = statlines.spell_lines(d)
        out = [("level / school / classes line", lines[0])] + [(ln.split(":")[0], ln.split(": ", 1)[1]) for ln in lines[1:]]
        if d.get("higher_level"):
            out.append(("higher-level / cantrip-upgrade paragraph starts", d["higher_level"][:70] + "…"))
        return out + [("description starts", lead)]
    if k == "class":
        r = rules.get("class", e.id).table
        row = rng_row = r[len(r) // 2]
        rows = statlines.class_rows(d)
        out = [("hit die", f"d{e.hit_die}"), ("saves", ", ".join(e.saves)), ("primary ability", ", ".join(e.primary_ability)),
               ("subclass level", str(e.subclass_level)),
               ("starting equipment", statlines.equipment_line(d["starting_equipment"], _items(rules), last_and=True)),
               (f"class table row, level {rng_row.level}", " | ".join(rows[row.level - 1])),
               ("class table row, level 20", " | ".join(rows[19]))]
        if e.spellcasting:
            out.append(("spellcasting", f"{e.spellcasting.ability}, focus {e.spellcasting.focus}"))
        return out
    if k == "subclass":
        out = [("parent", e.parent), ("features (level: name)", "; ".join(f"{f.level}: {f.name}" for f in e.features))]
        if e.always_prepared:
            out.append(("always-prepared table", "; ".join(f"{lvl}: {', '.join(ids)}" for lvl, ids in e.always_prepared.items())))
        return out + [("tagline / first paragraph", lead)]
    if k == "species":
        lines = statlines.species_lines(d)
        return [(ln.split(":")[0], ln.split(": ", 1)[1]) for ln in lines] + [
            ("traits", ", ".join(t.name for t in e.traits)),
            ("darkvision (grants)", str((e.grants.senses if e.grants else {}).get("darkvision", "none")))]
    if k == "background":
        feats = {f.id: f.model_dump(by_alias=True, exclude_none=True) for f in rules.all("feat")}
        lines = statlines.background_lines(d, _items(rules), feats)
        return [(ln.split(":")[0], ln.split(": ", 1)[1]) for ln in lines]      # SRD backgrounds have no description
    if k == "feat":
        return [("category line", statlines.feat_line(d)), ("repeatable", "yes" if e.repeatable else "no"),
                ("text starts", lead)]
    if k == "weapon":
        return [("row", " | ".join(statlines.weapon_row(d))), ("category", f"{e.category} {e.weapon_kind}")]
    if k == "armour":
        return [("row", " | ".join(statlines.armour_row(d))), ("category row", statlines.armour_category_row(d))]
    if k in ("gear", "pack"):
        out = [("table row", " | ".join(statlines.gear_row(d)))]
        if k == "pack":
            names = {i: x["name"] for i, x in _items(rules).items()}
            out.append(("contents", statlines.pack_contents_line(d, names)))
        if lead:
            out.append(("description starts", lead))
        return out
    if k == "tool":
        variants = [v.model_dump(by_alias=True, exclude_none=True) for v in rules.all("tool") if v.variant_of == e.id]
        if e.variant_of:
            return [("variant of", e.variant_of), ("cost / weight", f"{statlines.coins(e.cost_gp)}, {statlines.pounds(e.weight_lb)}")]
        return [(ln.split(":")[0], ln.split(": ", 1)[1]) for ln in statlines.tool_lines({**d, "_variants": variants})] + [
            ("heading cost", statlines.coins(e.cost_gp) if e.cost_gp is not None else "Varies")]
    if k == "condition":
        return [("name", e.name), ("first paragraph starts", lead)]
    return []


def sheet(rules, seed=SEED, count=25) -> str:
    picked = draw(rules, seed, count)
    out = [f"# Phase 2 spot check: {count} SRD 5.2.1 entries (seed {seed})", "",
           "Open each entry's page(s) in `SRD_CC_v5.2.1.pdf` (the PDF page index, as a viewer shows it) and mark each",
           "field **Pass** or **Fail**. A value here is our data, rendered the way the PDF prints it.", ""]
    for n, e in enumerate(picked, 1):
        pages = ", ".join(map(str, e.page_list))
        out += [f"## {n}. {e.kind} `{e.id}`: {e.name} (p. {pages})", "", "| Field | Our value | Pass / Fail |",
                "|---|---|---|"]
        for f, v in fields(e, rules):
            out.append(f"| {f} | {str(v).replace('|', '/')} | |")
        out += ["", "Notes:", ""]
    kinds = {}
    for e in picked:
        kinds[e.kind] = kinds.get(e.kind, 0) + 1
    out.append("Entries per kind: " + ", ".join(f"{k} {kinds[k]}" for k in KINDS))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--count", type=int, default=25)
    a = ap.parse_args(argv)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(sheet(load_rules(), a.seed, a.count), encoding="utf-8")
    print(f"wrote {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

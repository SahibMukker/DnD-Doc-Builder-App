"""Adventuring gear, packs and tools (the "Equipment" chapter, pp. 93-99).

  Adventuring Gear table (p. 95, two halves)   Item / Weight / Cost: one entry per row. A row
        "X, Y" ("Lantern, Hooded") keeps its printed name and gets the id of its natural order
        (hooded-lantern), the form equipment lists and Craft lines use ("Hooded Lantern").
  descriptions (pp. 94-99)    a 12 pt "Name (cost)" heading and its paragraphs -> the row's text.
        Spell Scroll's heading covers both rows ("Spell Scroll (Cantrip, 30 GP; Level 1, 50 GP)").
  variant tables              Ammunition (Type / Amount / Storage / Weight / Cost), Arcane Focuses,
        Druidic Focuses, Holy Symbols (Focus / Weight / Cost): one entry per row with `category`
        (the row's group, e.g. "Arcane Focus") and an id prefixed by it (arcane-focus-orb);
        ammunition rows have `amount` and `storage`.
  packs                       rows ending in "Pack": kind pack, `contents` parsed from "A
        Burglar's Pack contains the following items: Backpack, ..., 10 Candles, ..., 7 flasks of
        Oil, ..." as item references.
  tools (pp. 93-94)           a "Name (cost)" heading, then Ability / Weight, Utilize, Craft and
        Variants lines. A variant ("Dice (1 SP)") is its own tool entry with `variant_of` (and the
        parent's ability / utilize).
Mounts, vehicles, services, lifestyle and magic items are out of scope.
"""
from __future__ import annotations

import re

from . import extract, stream
from .spells import kebab
from .stream import ConvertError

TABLE_PAGE = 95
CHAPTER = (94, 100)            # "Adventuring Gear" (p. 94 right) to "Mounts and Vehicles" (p. 100)
TOOL_PAGES = (93, 94)
VARIANT_TABLES = {"Ammunition": ("Ammunition", 96), "Arcane Focuses": ("Arcane Focus", 96),
                  "Druidic Focuses": ("Druidic Focus", 97), "Holy Symbols": ("Holy Symbol", 97)}
ABILITIES = {"Strength": "str", "Dexterity": "dex", "Constitution": "con", "Intelligence": "int",
             "Wisdom": "wis", "Charisma": "cha"}


def natural(name: str) -> str:
    """'Lantern, Hooded' -> 'Hooded Lantern' (the order equipment lists use)."""
    if ", " in name:
        a, b = name.split(", ", 1)
        return f"{b} {a}"
    return name


def natural_id(name: str) -> str:
    return kebab(natural(name))


def coins(text):
    from .equipment import coins as c
    return None if text.strip() == "Varies" else c(text)


def pounds(text):
    from .equipment import pounds as p
    t = text.strip()
    if t == "Varies":
        return None
    m = re.fullmatch(r"(.+) lb\. \(full\)", t)            # Waterskin: "5 lb. (full)"
    if m:
        t = m.group(1) + " lb."
    hm = re.fullmatch(r"(\d*)½ lb\.", t)                    # "58½ lb.", "1½ lb."
    if hm:
        return int(hm.group(1) or 0) + 0.5
    return p(t)


def _rows(page, caption=None, first=None):
    out = []
    for t in extract.page(page)["tables"]:
        cells = [[c.strip() for c in r["cells"]] for r in t["rows"]]
        if caption is not None and t.get("caption") != caption:
            continue
        if first is not None and (not cells or cells[0][0] != first):
            continue
        out += cells[1:]
    return out


def descriptions() -> dict[str, tuple]:
    """{table name: (page, [body lines])} from the chapter's "Name (cost)" headings."""
    lines = []
    started = False
    for ln in stream.lines(range(CHAPTER[0], CHAPTER[1] + 1)):
        if ln.heading() and ln.size > 17:
            if started:
                break
            started = ln.text.strip() == "Adventuring Gear"
            continue
        if started:
            lines.append(ln)
    out, cur = {}, None
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.heading(12) and ln.table is None:
            t = ln.text.strip()
            if t.endswith(";") and i + 1 < len(lines) and lines[i + 1].heading(12):
                t = f"{t} {lines[i + 1].text.strip()}"          # Spell Scroll's two-line heading
                i += 1
            m = re.fullmatch(r"(.+?) \((.+)\)", t)
            if not m:
                raise ConvertError(f"p. {ln.page}: gear heading {t!r}")
            cur = (ln.page, [])
            sm = re.fullmatch(r"(Cantrip), (.+); (Level 1), (.+)", m.group(2))
            if sm:
                out[f"{m.group(1)} ({sm.group(1)})"] = cur
                out[f"{m.group(1)} ({sm.group(3)})"] = cur
            else:
                out[m.group(1)] = cur
        elif cur is not None:
            cur[1].append(ln)
        i += 1
    return out


PACK_RE = re.compile(r"contains the following items: (.+)\.$")


def pack_contents(text: str, known: set[str]):
    from .items import item_ref, split_items
    m = PACK_RE.search(text)
    if not m:
        raise ConvertError(f"pack contents: {text[:60]!r}")
    out = []
    for item in split_items(m.group(1)):
        um = re.fullmatch(r"(\d+) (flasks|days|sheets|feet) of (.+)", item)
        if um:
            ref = item_ref(um.group(3), known)
            out.append({"id": ref if isinstance(ref, str) else ref["id"], "count": int(um.group(1)),
                        "note": um.group(2)})
        else:
            out.append(item_ref(item, known))
    return out


def gear_and_packs(known_extra=()):
    desc = descriptions()
    rows = _rows(TABLE_PAGE, caption=None, first="Item")
    variant_rows = {}
    for caption, (cat, page) in VARIANT_TABLES.items():
        variant_rows[cat] = (page, _rows(page, caption=caption))
    gear, packs = [], []
    for name, weight, cost in rows:
        if name not in desc:
            raise ConvertError(f"{name}: no description heading")
        dpage, body = desc[name]
        e = {"id": natural_id(name), "kind": "pack" if name.endswith("Pack") else "gear", "name": name,
             "source": "srd-5.2.1"}
        pages = sorted({TABLE_PAGE, dpage} | {ln.page for ln in body})
        e.update({"page": pages[0]} if len(pages) == 1 else {"pages": pages})
        e["cost_gp"], e["weight_lb"] = coins(cost), pounds(weight)
        if weight.endswith("(full)"):
            e["weight_note"] = "full"
        e["text"] = stream.blocks(body)
        (packs if e["kind"] == "pack" else gear).append(e)
    variants = []
    for cat, (page, vrows) in variant_rows.items():
        for r in vrows:
            if cat == "Ammunition":
                name, amount, storage, weight, cost = r
                e = {"id": natural_id(name), "kind": "gear", "name": name, "source": "srd-5.2.1", "page": page,
                     "category": cat, "amount": int(amount), "storage": storage}
            else:
                name, weight, cost = r
                base = re.sub(r" \(.+\)$", "", name)
                e = {"id": f"{kebab(cat)}-{kebab(base)}", "kind": "gear", "name": name, "source": "srd-5.2.1",
                     "page": page, "category": cat}
            e["cost_gp"], e["weight_lb"] = coins(cost), pounds(weight)
            variants.append(e)
    known = {e["id"] for e in gear + packs + variants} | set(known_extra)
    for p in packs:
        para = next(t for t in p["text"] if isinstance(t, str) and "contains the following items" in t)
        p["contents"] = pack_contents(stream_plain(para), known)
    return gear + variants, packs


def stream_plain(md: str) -> str:
    return md.replace("**", "").replace("*", "")


# ---------------------------------------------------------------- tools
def tool_sections():
    """[(heading line, body lines, group)] for every "Name (cost)" tool heading; group is the 14 pt
    section it is in ("Artisan's Tools" / "Other Tools")."""
    out, group, cur = [], None, None
    for ln in stream.lines(range(TOOL_PAGES[0], TOOL_PAGES[1] + 1)):
        if ln.heading() and ln.size > 17 and ln.text.strip() == "Adventuring Gear":
            break
        if ln.heading(14):
            group = ln.text.strip()
            cur = None
            continue
        if ln.heading(12) and group in ("Artisan’s Tools", "Other Tools"):
            cur = (ln, [], group)
            out.append(cur)
        elif cur is not None:
            cur[1].append(ln)
    return out


VARIANT_RE = re.compile(r"([^,(]+?) \(([^)]+)\)")


def tools():
    from .spells import join_wrapped
    out = []
    for head, body, group in tool_sections():
        m = re.fullmatch(r"(.+?) \((.+)\)", head.text.strip())
        name, cost = m.group(1), m.group(2)
        stats, last = {}, None
        used = [head]
        for ln in body:
            t = ln.text.strip()
            lm = re.match(r"(Ability|Utilize|Craft|Variants): ", t)
            if lm:
                if lm.group(1) == "Ability":
                    am = re.fullmatch(r"Ability: (\w+) Weight: (.+)", t)
                    stats["ability"], stats["weight"] = am.group(1), am.group(2)
                    last = None
                else:
                    last = lm.group(1)
                    stats[last] = t[lm.end():]
            elif last and ln.font.startswith("GillSans"):
                stats[last] = join_wrapped(stats[last], t)
            else:
                break
            used.append(ln)
        pages = sorted({ln.page for ln in used})
        e = {"id": kebab(name), "kind": "tool", "name": name, "source": "srd-5.2.1",
             **({"page": pages[0]} if len(pages) == 1 else {"pages": pages}),
             "group": group.replace("’", "'").replace("Artisan's Tools", "artisans_tools").replace("Other Tools", "other"),
             "cost_gp": coins(cost), "weight_lb": None if stats["weight"] in ("—", "Varies") else pounds(stats["weight"]),
             "ability": ABILITIES[stats["ability"]], "utilize": [stats["Utilize"]]}
        if stats.get("Craft"):
            from .items import split_items
            e["craft"] = split_items(stats["Craft"])        # names: resolved by resolve_craft()
        out.append(e)
        for vname, vstats in VARIANT_RE.findall(stats.get("Variants", "")):
            parts = [x.strip() for x in vstats.split(",")]
            v = {"id": kebab(vname.strip()), "kind": "tool", "name": vname.strip()[:1].upper() + vname.strip()[1:],
                 "source": "srd-5.2.1", **{k: e[k] for k in ("page", "pages") if k in e}, "group": e["group"],
                 "variant_of": e["id"],
                 "cost_gp": coins(parts[0]),
                 "weight_lb": pounds(parts[1]) if len(parts) > 1 else e["weight_lb"],
                 "ability": e["ability"], "utilize": e["utilize"]}
            out.append(v)
    return out


def resolve_craft(tool_entries, known: set[str]):
    """Craft names -> item ids (natural order: "Portable Ram" -> portable-ram); a name that isn't
    an item is a group of items, kept verbatim: {group: "Any Melee weapon (except Club, ...)"}."""
    for t in tool_entries:
        if "craft" in t:
            t["craft"] = [natural_id(x) if natural_id(x) in known else {"group": x} for x in t["craft"]]


def groups(tool_entries) -> dict[str, list[str]]:
    """{group name: [item ids]} for "a <group> of your choice"."""
    by_parent = {}
    for t in tool_entries:
        if t.get("variant_of"):
            by_parent.setdefault(t["variant_of"], []).append(t["id"])
    out = {"Artisan’s Tools": [t["id"] for t in tool_entries if t["group"] == "artisans_tools"]}
    for t in tool_entries:
        if t["id"] in by_parent:
            out[t["name"]] = by_parent[t["id"]]
    return out

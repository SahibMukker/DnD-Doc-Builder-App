"""Equipment: the Armor and Weapons tables (every row), and single gear / tool entries.

  Armor table (p. 92)     category rows ("Heavy Armor (10 Minutes to Don and 5 Minutes to Doff)")
                          then armour rows: name, AC, Strength, Stealth, weight, cost
  Weapons table (p. 91)   category rows ("Simple Melee Weapons") then weapon rows: name, damage,
                          properties (with Thrown / Ammunition ranges, Versatile dice), mastery,
                          weight, cost
  gear                    a "<Name> (<cost>)" heading and its paragraphs, plus its row in the
                          Adventuring Gear table (weight, cost)
  tools                   a "<Name> (<cost>)" heading, then Ability / Weight, Utilize, Craft lines
Phase 2a converts the gear and tools Elias carries (GEAR, TOOLS below).
"""
from __future__ import annotations

import re
from fractions import Fraction

from . import extract, stream
from .spells import kebab
from .stream import ConvertError

ARMOR_PAGE, WEAPONS_PAGE = 92, 91
GEAR = [("Healer’s Kit", 97)]            # (name, page of its description)
TOOLS = [("Herbalism Kit", 94)]
GEAR_TABLE_PAGE = 95
ABILITIES = {"Strength": "str", "Dexterity": "dex", "Constitution": "con", "Intelligence": "int",
             "Wisdom": "wis", "Charisma": "cha"}


def coins(text) -> float | int:
    m = re.fullmatch(r"([\d,]+) (GP|SP|CP)", text.strip())
    if not m:
        raise ConvertError(f"cost {text!r}")
    n = int(m.group(1).replace(",", ""))
    v = {"GP": n, "SP": n / 10, "CP": n / 100}[m.group(2)]
    return int(v) if v == int(v) else round(v, 2)


def pounds(text):
    t = text.strip()
    if t == "—":
        return None
    m = re.fullmatch(r"([\d/]+) lb\.", t)
    if not m:
        raise ConvertError(f"weight {text!r}")
    v = float(Fraction(m.group(1)))
    return int(v) if v == int(v) else v


def _table(page, caption):
    t = next((t for t in extract.page(page)["tables"] if t.get("caption") == caption), None)
    if t is None:
        raise ConvertError(f"no {caption!r} table on p. {page}")
    return [[c.strip() for c in r["cells"]] for r in t["rows"]][1:]


def armour():
    out, cat, don = [], None, None
    for r in _table(ARMOR_PAGE, "Armor"):
        if r[0] and not any(r[1:]):
            m = re.fullmatch(r"(Light Armor|Medium Armor|Heavy Armor|Shield) \((.+)\)", r[0])
            if not m:
                raise ConvertError(f"armour category row {r[0]!r}")
            cat = {"Light Armor": "light", "Medium Armor": "medium", "Heavy Armor": "heavy", "Shield": "shield"}[m.group(1)]
            don = m.group(2)
            continue
        name, ac, strength, stealth, weight, cost = r
        e = {"id": kebab(name), "kind": "armour", "name": name, "source": "srd-5.2.1", "page": ARMOR_PAGE,
             "category": cat}
        if cat == "shield":
            e["ac_bonus"] = int(ac.lstrip("+"))
        else:
            m = re.fullmatch(r"(\d+)(?: \+ Dex modifier(?: \(max (\d+)\))?)?", ac)
            if not m:
                raise ConvertError(f"{name}: AC {ac!r}")
            e["base_ac"] = int(m.group(1))
            e["dex_cap"] = int(m.group(2)) if m.group(2) else (None if "Dex" in ac else 0)
        if strength != "—":
            e["str_req"] = int(strength.split()[1])
        if stealth == "Disadvantage":
            e["stealth_disadvantage"] = True
        e.update({"weight_lb": pounds(weight), "cost_gp": coins(cost), "don_doff": don})
        out.append(e)
    return out


def _properties(text):
    """'Ammunition (Range 80/320; Bolt), Loading, Two-Handed' -> (names, range, ammunition, versatile)."""
    if text == "—":
        return [], None, None, None
    names, rng, ammo, vers = [], None, None, None
    for p in re.split(r", (?![^()]*\))", text):
        m = re.fullmatch(r"(Thrown|Ammunition) \(Range (\d+)/(\d+)(?:; (\w+))?\)", p)
        if m:
            names.append(m.group(1))
            rng = {"normal": int(m.group(2)), "long": int(m.group(3))}
            ammo = m.group(4) or ammo
            continue
        m = re.fullmatch(r"Versatile \((\d+d\d+)\)", p)
        if m:
            names.append("Versatile")
            vers = m.group(1)
            continue
        names.append(p)
    return names, rng, ammo, vers


def weapons():
    out, cat, kind = [], None, None
    for r in _table(WEAPONS_PAGE, "Weapons"):
        if r[0] and not any(r[1:]):
            m = re.fullmatch(r"(Simple|Martial) (Melee|Ranged) Weapons", r[0])
            if not m:
                raise ConvertError(f"weapon category row {r[0]!r}")
            cat, kind = m.group(1).lower(), m.group(2).lower()
            continue
        name, damage, props, mastery, weight, cost = r
        dm = re.fullmatch(r"(\d+d\d+|\d+) (\w+)", damage)
        if not dm:
            raise ConvertError(f"{name}: damage {damage!r}")
        names, rng, ammo, vers = _properties(props)
        e = {"id": kebab(name), "kind": "weapon", "name": name, "source": "srd-5.2.1", "page": WEAPONS_PAGE,
             "category": cat, "weapon_kind": kind, "damage": {"dice": dm.group(1), "type": dm.group(2)}}
        if vers:
            e["versatile"] = vers
        e["properties"] = names
        if rng:
            e["range"] = rng
        if ammo:
            e["ammunition"] = ammo
        e.update({"mastery": mastery, "weight_lb": pounds(weight), "cost_gp": coins(cost)})
        out.append(e)
    return out


def _heading(name, page):
    lines = stream.lines([page])
    for i, ln in enumerate(lines):
        if ln.heading(12) and re.fullmatch(rf"{re.escape(name)} \((.+)\)", ln.text.strip()):
            body = []
            for x in lines[i + 1:]:
                if x.heading() and x.size >= 11.8:
                    break
                body.append(x)
            return ln, body
    raise ConvertError(f"no heading {name!r} on p. {page}")


def gear():
    rows = {r[0]: r for t in extract.page(GEAR_TABLE_PAGE)["tables"] for r in
            ([c.strip() for c in row["cells"]] for row in t["rows"])}
    out = []
    for name, page in GEAR:
        head, body = _heading(name, page)
        row = rows.get(name)
        if row is None:
            raise ConvertError(f"{name}: no row in the Adventuring Gear table (p. {GEAR_TABLE_PAGE})")
        cost_in_heading = re.search(r"\((.+)\)$", head.text.strip()).group(1)
        if coins(cost_in_heading) != coins(row[2]):
            raise ConvertError(f"{name}: heading cost {cost_in_heading} != table cost {row[2]}")
        out.append({"id": kebab(name), "kind": "gear", "name": name, "source": "srd-5.2.1",
                    "pages": sorted({GEAR_TABLE_PAGE, page}), "cost_gp": coins(row[2]), "weight_lb": pounds(row[1]),
                    "text": stream.blocks(body)})
    return out


def tools():
    out = []
    for name, page in TOOLS:
        head, body = _heading(name, page)
        stats = {}
        last = None
        for ln in body:
            t = ln.text.strip()
            m = re.match(r"(Ability|Utilize|Craft): ", t)
            if m:
                if m.group(1) == "Ability":
                    am = re.fullmatch(r"Ability: (\w+) Weight: (.+)", t)
                    stats["ability"], stats["weight"] = am.group(1), am.group(2)
                    last = None
                else:
                    last = m.group(1)
                    stats[last] = t[m.end():]
            elif last and ln.font.startswith("GillSans"):
                stats[last] += " " + t
            else:
                break
        cost = re.search(r"\((.+)\)$", head.text.strip()).group(1)
        out.append({"id": kebab(name), "kind": "tool", "name": name, "source": "srd-5.2.1", "page": page,
                    "cost_gp": coins(cost), "weight_lb": pounds(stats["weight"]),
                    "ability": ABILITIES[stats["ability"]],
                    "utilize": [stats["Utilize"]],
                    "craft": [kebab(x) for x in re.split(r", (?:and )?|, or | or ", stats.get("Craft", "")) if x]})
    return out


def files():
    """Every equipment file: the Armor and Weapons tables, all adventuring gear, packs and tools
    (gear.py)."""
    from . import gear as g
    arm, wpn = armour(), weapons()
    tls = g.tools()
    gr, packs = g.gear_and_packs({e["id"] for e in arm + wpn + tls})
    g.resolve_craft(tls, {e["id"] for e in arm + wpn + tls + gr + packs})
    return {"armour.yaml": arm, "weapons.yaml": wpn, "gear.yaml": gr, "packs.yaml": packs, "tools.yaml": tls}


def groups() -> dict[str, list[str]]:
    """{group name: [item ids]} for "a <group> of your choice" (Musical Instrument, Gaming Set,
    Artisan's Tools)."""
    from . import gear as g
    return g.groups(g.tools())

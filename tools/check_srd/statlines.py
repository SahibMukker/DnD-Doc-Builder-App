"""Round trips: render an entry's structured fields back into the SRD's own lines and compare them,
exactly, with the PDF.

  spells    the level line and the four stat lines, from the lines under the spell's heading
            ("Level 1 Enchantment (Cleric, Paladin)", "Casting Time: Action", "Range: 30 feet",
            "Components: V, S, M (...)", "Duration: Concentration, up to 1 minute")
  armour    its row of the Armor table (name, AC, Strength, Stealth, weight, cost) and the
            category row above it ("Heavy Armor (10 Minutes to Don and 5 Minutes to Doff)")
  weapons   its row of the Weapons table (name, damage, properties, mastery, weight, cost)
  classes   every row of the class table (level, PB, features, the class's columns, slots)

The PDF side is found independently of the converter: the heading line with the entry's name,
or the table row whose first cell is the name, in the cached page text.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from tools.convert_srd import extract  # noqa: E402
from tools.convert_srd.spells import join_wrapped  # noqa: E402

LABELS = ("Casting Time:", "Range:", "Components:", "Component:", "Duration:")


def _norm(s):
    return " ".join(s.replace("’", "'").split())


# ---------------------------------------------------------------- formatting helpers
def plural(n, unit):
    return f"{n} {unit}{'' if n == 1 else 's'}"


def title_id(i):
    return " ".join(w.capitalize() for w in i.split("-"))


def coins(gp) -> str:
    """5 -> '5 GP', 0.5 -> '5 SP', 0.02 -> '2 CP', 1500 -> '1,500 GP'."""
    for mult, unit in ((1, "GP"), (10, "SP"), (100, "CP")):
        v = round(gp * mult, 6)
        if abs(v - round(v)) < 1e-9:
            return f"{int(round(v)):,} {unit}"
    raise ValueError(f"cost {gp} GP isn't a whole number of GP, SP or CP")


def pounds(lb) -> str:
    """3 -> '3 lb.', 0.25 -> '1/4 lb.', 1.5 -> '1½ lb.', None -> '—' (the tables' own forms: a
    fraction under 1 lb. is written 1/2, a half pound above it ½)."""
    if lb is None:
        return "—"
    if lb == int(lb):
        return f"{int(lb)} lb."
    if lb > 1 and lb * 2 == int(lb * 2):
        return f"{int(lb)}½ lb."
    from fractions import Fraction
    return f"{Fraction(lb).limit_denominator(16)} lb."


# ---------------------------------------------------------------- spells
def spell_lines(e: dict) -> list[str]:
    classes = ", ".join(title_id(c) for c in e["classes"])
    level = (f"{e['school']} Cantrip ({classes})" if e["level"] == 0
             else f"Level {e['level']} {e['school']} ({classes})")
    def one_time(ct):
        unit = ct["unit"]
        cast = {"action": "Action", "bonus_action": "Bonus Action", "reaction": "Reaction"}.get(unit)
        if cast is None:
            cast = plural(ct["amount"], unit)
        if ct.get("trigger"):
            cast += f", {ct['trigger']}"
        if ct.get("label"):
            cast += f" ({ct['label']})"
        return cast

    ct = e["casting_time"]
    cast = one_time(ct)
    if ct.get("alternative"):
        cast += " or " + one_time(ct["alternative"])
    if e.get("ritual"):
        cast += " or Ritual"
    r = e["range"]
    if r["kind"] == "distance":
        rng = f"{r['feet']} {'foot' if r['feet'] == 1 else 'feet'}" if r.get("feet") else plural(r["miles"], "mile")
    else:
        rng = r["kind"].capitalize()
        if r.get("area"):
            a = r["area"]
            rng += f" ({a['size_ft']}-foot {a['shape'].capitalize()})"
    c = e["components"]
    comps = [x for x, on in (("V", c["v"]), ("S", c["s"])) if on]
    if c.get("m"):
        comps.append(f"M ({c['m']})")
    d = e["duration"]
    if d["kind"] == "timed":
        dur = plural(d["amount"], d["unit"])
        if d.get("concentration"):
            dur = f"Concentration, up to {dur}"
        elif d.get("up_to"):
            dur = f"Up to {dur}"
    else:
        dur = {"instantaneous": "Instantaneous", "until_dispelled": "Until dispelled", "special": "Special"}[d["kind"]]
        if d.get("or_triggered"):
            dur += " or triggered"
    return [level, f"Casting Time: {cast}", f"Range: {rng}", f"Components: {', '.join(comps)}", f"Duration: {dur}"]


def pdf_spell_lines(name: str, pages) -> list[str] | None:
    """The level line and four stat lines under the heading `name` (12 pt Gill Sans SemiBold),
    wrapped lines joined; None if the heading isn't on those pages."""
    lines = [ln for n in pages for ln in extract.page(n)["lines"]]
    for i, ln in enumerate(lines):
        # ignoring case: a small-capital heading's text layer is in mixed case ("Acid SplASh")
        if (ln["text"].strip().lower() == name.lower() and ln["spans"][0][1].startswith("GillSans-SemiBold")
                and abs(ln["size"] - 12) < 0.3):
            out, j = [], i + 1
            # the level line: italic, possibly wrapped
            parts = []
            while j < len(lines) and lines[j]["spans"][0][1].startswith("Cambria-Italic"):
                parts.append(lines[j]["text"].strip())
                j += 1
            out.append(" ".join(parts))
            while j < len(lines) and len(out) < 5:
                t = lines[j]["text"].strip()
                if t.startswith(LABELS):
                    out.append(t)
                elif out and lines[j]["spans"][0][1].startswith("GillSans") and len(out) > 1:
                    out[-1] = join_wrapped(out[-1], t)          # a wrapped stat value
                else:
                    break
                j += 1
            # a wrapped last stat line (Duration) continues in Gill Sans
            while j < len(lines) and lines[j]["spans"][0][1] == "GillSans":
                out[-1] = join_wrapped(out[-1], lines[j]["text"].strip())
                j += 1
            return out
    return None


# ---------------------------------------------------------------- table rows
def table_rows(pages):
    for n in pages:
        for t in extract.page(n)["tables"]:
            for r in t["rows"]:
                yield n, t, r


def pdf_row(first_cell: str, pages, ncols=None) -> list[str] | None:
    for _, t, r in table_rows(pages):
        if _norm(r["cells"][0]) == _norm(first_cell) and (ncols is None or len(r["cells"]) == ncols):
            return [c.strip() for c in r["cells"]]
    return None


def pdf_caption_rows(caption: str, pages) -> list[list[str]] | None:
    """Every row (header included) of the PDF table with this caption."""
    for n in pages:
        for t in extract.page(n)["tables"]:
            if (t.get("caption") or "") == caption:
                return [[c.strip() for c in r["cells"]] for r in t["rows"]]
    return None


def language_cells(e: dict) -> list[str]:
    """A language as the Character Creation tables print it: a Standard Languages row
    ([1d12 roll or "—", name]), or a Rare Languages cell (the name, with "*" when the table has a
    footnote for it)."""
    if e["rarity"] == "standard":
        return [e.get("roll") or "—", e["name"]]
    return [e["name"] + ("*" if e.get("text") else "")]


def armour_row(e: dict) -> list[str]:
    if e["category"] == "shield":
        ac = f"+{e['ac_bonus']}"
    else:
        ac = str(e["base_ac"]) if e.get("dex_cap") == 0 else (
            f"{e['base_ac']} + Dex modifier" + (f" (max {e['dex_cap']})" if e.get("dex_cap") else ""))
    return [e["name"], ac, f"Str {e['str_req']}" if e.get("str_req") else "—",
            "Disadvantage" if e.get("stealth_disadvantage") else "—", pounds(e.get("weight_lb")), coins(e["cost_gp"])]


def armour_category_row(e: dict) -> str:
    cat = {"light": "Light Armor", "medium": "Medium Armor", "heavy": "Heavy Armor", "shield": "Shield"}[e["category"]]
    return f"{cat} ({e['don_doff']})"


def pdf_armour_category(e: dict, pages) -> str | None:
    """The category row above the armour's row in the Armor table."""
    last = None
    for _, t, r in table_rows(pages):
        cells = [c.strip() for c in r["cells"]]
        if cells[0] and not any(cells[1:]):
            last = cells[0]
        elif _norm(cells[0]) == _norm(e["name"]):
            return last
    return None


def weapon_row(e: dict) -> list[str]:
    dmg = f"{e['damage']['dice']} {e['damage']['type']}"
    props = []
    for p in e.get("properties", []):
        if p == "Versatile" and e.get("versatile"):
            props.append(f"Versatile ({e['versatile']})")
        elif p in ("Thrown", "Ammunition") and e.get("range"):
            rng = f"Range {e['range']['normal']}/{e['range']['long']}"
            props.append(f"{p} ({rng}{'; ' + e['ammunition'] if p == 'Ammunition' and e.get('ammunition') else ''})")
        else:
            props.append(p)
    return [e["name"], dmg, ", ".join(props) or "—", e["mastery"], pounds(e.get("weight_lb")), coins(e["cost_gp"])]


def class_rows(e: dict) -> list[list[str]]:
    names = {f["id"]: f["name"] for f in e["features"]}
    out = []
    pact = bool((e.get("spellcasting") or {}).get("pact_magic"))
    top = max((k for x in e["table"] for k in (x.get("slots") or {})), default=0)
    for r in e["table"]:
        notes = r.get("notes") or {}
        feats = [names[f] + (f" ({notes[f]})" if f in notes else "") for f in r.get("features", [])]
        feats += ["Subclass feature"] if r.get("subclass_feature") else []
        row = [str(r["level"]), f"+{r['pb']}", ", ".join(feats) or "—"]
        for col in e.get("table_columns", []):
            v = r.get(col["key"])
            row.append("—" if v is None else str(v))
        slots = r.get("slots") or {}
        if pact:                                    # Pact Magic: Spell Slots, Slot Level
            (lvl, n), = slots.items()
            row += [str(n), str(lvl)]
        elif top:                                   # full casters 9 columns, half casters 5
            row += [str(slots[k]) if slots.get(k) else "—" for k in range(1, top + 1)]
        out.append(row)
    return out


def pdf_class_rows(e: dict, pages) -> list[list[str]] | None:
    """The class table's 20 level rows (first cell 1..20, PB in the second)."""
    for n in pages:
        for t in extract.page(n)["tables"]:
            rows = [[c.strip() for c in r["cells"]] for r in t["rows"]]
            body = [r for r in rows if r[0].isdigit() and r[1].startswith("+")]
            if len(body) == 20 and [int(r[0]) for r in body] == list(range(1, 21)):
                return body
    return None


def always_prepared_rows(e: dict) -> list[list[str]]:
    """The subclass's always-prepared table rows: [class level, "Aid, Bless, ..."]; spell names
    are the spell entries' names (the committed SRD data)."""
    from dnd_doc_builder.rules.loader import load_rules
    rules = load_rules(strict=False)

    def name(i):
        sp = rules.get("spell", i)
        if sp is None:
            raise KeyError(f"always_prepared: no spell {i!r}")
        return sp.name
    return [[str(lvl), ", ".join(name(s) for s in ids)] for lvl, ids in sorted(e["always_prepared"].items())]


def option_prepared_rows(opt: dict) -> list[list[str]]:
    """An option's always-prepared spells as its table's rows (Circle of the Land's land types)."""
    return always_prepared_rows({"always_prepared": opt["always_prepared"]})


def pdf_table_rows(caption: str, pages) -> list[list[str]] | None:
    """The rows (header excluded) of the PDF table with this caption."""
    for n in pages:
        for t in extract.page(n)["tables"]:
            if (t.get("caption") or "") == caption:
                return [[c.strip() for c in r["cells"]] for r in t["rows"] if r["cells"][0].strip().isdigit()]
    return None


def pdf_always_prepared(e: dict, pages) -> list[list[str]] | None:
    """The PDF table with the caption of the entry's own spells table ("Life Domain Spells",
    "Fiend Spells")."""
    caps = [x["table"]["caption"] for f in e.get("features", []) for x in f.get("text", [])
            if isinstance(x, dict) and "Spells" in (x["table"].get("caption") or "")]
    want = caps[0] if caps else f"{e['name']} Spells"
    for n in pages:
        for t in extract.page(n)["tables"]:
            if (t.get("caption") or "") == want:
                return [[c.strip() for c in r["cells"]] for r in t["rows"] if r["cells"][0].strip().isdigit()]
    return None


def gear_row(e: dict) -> list[str]:
    """The entry's row in its table: Item / Weight / Cost (Adventuring Gear, the focus tables), or
    Type / Amount / Storage / Weight / Cost (Ammunition). A group row (cost null) is "Varies"."""
    if e.get("cost_gp") is None:
        return [e["name"], "Varies", "Varies"]
    w = pounds(e.get("weight_lb")) + (f" ({e['weight_note']})" if e.get("weight_note") else "")
    if e.get("category") == "Ammunition":
        return [e["name"], str(e["amount"]), e["storage"], w, coins(e["cost_gp"])]
    return [e["name"], w, coins(e["cost_gp"])]


def _natural(n):
    if ", " in n:
        a, b = n.split(", ", 1)
        return f"{b} {a}"
    return n


def _plural(n):
    if n.endswith("s"):
        return n
    return n + ("es" if n.endswith(("ch", "sh", "x")) else "s")


def item_text(ref, items: dict) -> str:
    """An item reference as an equipment line prints it: "Robe", "2 Daggers", "Book (prayers)",
    "Arcane Focus (orb)" (a variant entry), "Traveler’s Clothes" (natural order)."""
    if isinstance(ref, str):
        ref = {"id": ref}
    if "from" in ref:
        # a choice of a group: the variants of one tool ("Musical Instrument of your choice"), or
        # the artisan's tools and instruments ("Artisan’s Tools or Musical Instrument chosen ...")
        groups = []
        for i in ref["from"]:
            t = items[i]
            g = items[t["variant_of"]]["name"] if t.get("variant_of") else (
                "Artisan’s Tools" if t.get("group") == "artisans_tools" else t["name"])
            if g not in groups:
                groups.append(g)
        text = " or ".join(groups)
        return f"{text} {ref['note']}" if ref.get("note") else f"{text} of your choice"
    if ref["id"] not in items:       # an item the SRD names without an entry (_dataset known_inconsistencies)
        e = {"kind": "gear", "name": " ".join(w.capitalize() for w in ref["id"].split("-"))}
    else:
        e = items[ref["id"]]
    name = _natural(e["name"])
    if e["kind"] == "gear" and e.get("category") and e["category"] != "Ammunition":
        name = f"{e['category']} ({re.sub(r' [(].+[)]$', '', e['name']).lower()})"
    if ref.get("count"):
        name = f"{ref['count']} {_plural(name)}"
    if ref.get("note"):
        name = f"{name} ({ref['note']})"
    return name


def equipment_line(options, items: dict, last_and=False) -> str:
    """'Choose A or B: (A) ..., 8 GP; or (B) 50 GP' (classes write "and 7 GP": last_and)."""
    parts = []
    for o in options:
        things = [item_text(r, items) for r in o.get("items", [])]
        if o.get("gp"):
            things.append(f"{o['gp']:,} GP")
        if last_and and len(things) > 1:
            things[-1] = "and " + things[-1]
        parts.append(f"({o['id']}) " + ", ".join(things))
    letters = [o["id"] for o in options]
    head = "Choose " + (", ".join(letters[:-1]) + (", or " if len(letters) > 2 else " or ") + letters[-1])
    return f"{head}: " + "; ".join(parts[:-1]) + "; or " + parts[-1]


SKILL_NAMES = {"acrobatics": "Acrobatics", "animal-handling": "Animal Handling", "arcana": "Arcana",
               "athletics": "Athletics", "deception": "Deception", "history": "History", "insight": "Insight",
               "intimidation": "Intimidation", "investigation": "Investigation", "medicine": "Medicine",
               "nature": "Nature", "perception": "Perception", "performance": "Performance",
               "persuasion": "Persuasion", "religion": "Religion", "sleight-of-hand": "Sleight of Hand",
               "stealth": "Stealth", "survival": "Survival"}
ABILITY_NAMES = {"str": "Strength", "dex": "Dexterity", "con": "Constitution", "int": "Intelligence",
                 "wis": "Wisdom", "cha": "Charisma"}


def background_lines(e: dict, items: dict, feats: dict) -> list[str]:
    feat = feats[e["feat"]]["name"] + (f" ({e['feat_choice'].capitalize()})" if e.get("feat_choice") else "")
    prof = e["grants"]["proficiencies"]
    tool = prof["tools"][0]
    if isinstance(tool, dict):
        parent = items[items[tool["from"][0]]["variant_of"]]["name"]
        tool_text = f"Choose one kind of {parent} (see “Equipment”)"
    else:
        tool_text = items[tool]["name"]
    return [f"Ability Scores: {', '.join(ABILITY_NAMES[a] for a in e['abilities'])}",
            f"Feat: {feat} (see “Feats”)",
            f"Skill Proficiencies: {' and '.join(SKILL_NAMES[s] for s in prof['skills'])}",
            f"Tool Proficiency: {tool_text}",
            f"Equipment: {equipment_line(e['equipment'], items)}"]


def species_lines(e: dict) -> list[str]:
    size = " or ".join(f"{s} ({e['height'][s]})" for s in e["size"])
    if e.get("size_note"):
        size += f", {e['size_note']}"
    return [f"Creature Type: {e['creature_type']}", f"Size: {size}", f"Speed: {e['speed']} feet"]


def feat_line(e: dict) -> str:
    cat = {"origin": "Origin Feat", "general": "General Feat", "fighting_style": "Fighting Style Feat",
           "epic_boon": "Epic Boon Feat"}[e["category"]]
    return cat + (f" (Prerequisite: {e['prerequisite']})" if e.get("prerequisite") else "")


def pdf_labelled_lines(name: str, pages, labels) -> list[str] | None:
    """The "Label: value" lines under a 12 pt heading `name` (wrapped values joined)."""
    lines = [ln for n in pages for ln in extract.page(n)["lines"]]
    for i, ln in enumerate(lines):
        if ln["text"].strip() == name and abs(ln["size"] - 12) < 0.3 and ln["spans"][0][1].startswith("GillSans-SemiBold"):
            out = []
            for x in lines[i + 1:]:
                t = x["text"].strip()
                if t.startswith(tuple(f"{lb}:" for lb in labels)):
                    out.append(t)
                elif out and x["spans"][0][1] == "GillSans":
                    out[-1] = join_wrapped(out[-1], t)
                else:
                    break
            return out
    return None


def pdf_feat_line(name: str, pages) -> str | None:
    lines = [ln for n in pages for ln in extract.page(n)["lines"]]
    for i, ln in enumerate(lines):
        if ln["text"].strip() == name and abs(ln["size"] - 12) < 0.3:
            out = ""
            for x in lines[i + 1:]:
                if not x["spans"][0][1].startswith("Cambria-Italic"):
                    break
                out = f"{out} {x['text'].strip()}".strip()
                if out.count("(") <= out.count(")"):
                    break
            return out
    return None


def rule_heading(e: dict) -> str:
    """A rule as its heading prints: "Concentration", "Attack [Action]"."""
    return f"{e['name']} [{e['tag']}]" if e.get("tag") else e["name"]


def pdf_has_heading(text: str, pages, size=12) -> bool:
    """Whether a `size` pt heading line reads exactly `text` on the pages."""
    return any(ln["text"].strip() == text and abs(ln["size"] - size) < 0.3
               for n in pages for ln in extract.page(n)["lines"])


def pack_contents_line(e: dict, names: dict) -> str:
    """The pack's "contains the following items: ..." list, from its contents and the items'
    names (natural order: "Hooded Lantern"; a count: "10 Candles", "7 flasks of Oil")."""
    def natural(n):
        if ", " in n:
            a, b = n.split(", ", 1)
            return f"{b} {a}"
        return n

    def plural(n):
        if n.endswith("s"):
            return n
        return n + ("es" if n.endswith(("ch", "sh", "x")) else "s")

    parts = []
    for ref in e["contents"]:
        if isinstance(ref, str):
            parts.append(natural(names[ref]))
        elif ref.get("note"):
            parts.append(f"{ref['count']} {ref['note']} of {natural(names[ref['id']])}")
        else:
            parts.append(f"{ref['count']} {plural(natural(names[ref['id']]))}")
    return ", ".join(parts[:-1]) + ", and " + parts[-1]


def tool_lines(e: dict) -> list[str]:
    """'Ability: Intelligence Weight: 3 lb.', 'Utilize: ...', 'Craft: ...' (craft names from ids;
    an item named in the SRD with an apostrophe is matched with the quotes normalised)."""
    abil = {"str": "Strength", "dex": "Dexterity", "con": "Constitution", "int": "Intelligence",
            "wis": "Wisdom", "cha": "Charisma"}[e["ability"]]
    weight = "Varies" if e.get("cost_gp") is None and e.get("_variants") and any(
        v.get("weight_lb") for v in e["_variants"]) else pounds(e.get("weight_lb"))
    lines = [f"Ability: {abil} Weight: {weight}"] + [f"Utilize: {u}" for u in e["utilize"]]
    if e.get("craft"):
        lines.append("Craft: " + ", ".join(c if isinstance(c, str) else c["group"] for c in e["craft"]))
    if e.get("_variants"):
        parts = []
        for i, v in enumerate(e["_variants"]):
            n = v["name"] if i == 0 else v["name"][:1].lower() + v["name"][1:]
            stats = coins(v["cost_gp"]) + (f", {pounds(v['weight_lb'])}" if v.get("weight_lb") is not None else "")
            parts.append(f"{n} ({stats})")
        lines.append("Variants: " + ", ".join(parts))
    return lines


def pdf_tool_lines(e: dict, pages) -> list[str] | None:
    lines = [ln for n in pages for ln in extract.page(n)["lines"]]
    for i, ln in enumerate(lines):
        if ln["text"].strip().startswith(e["name"] + " (") and abs(ln["size"] - 12) < 0.3:
            out = []
            for x in lines[i + 1:]:
                t = x["text"].strip()
                if t.startswith(("Ability:", "Utilize:", "Craft:", "Variants:")):
                    out.append(t)
                elif out and x["spans"][0][1].startswith("GillSans") and x["size"] < 10:
                    out[-1] = join_wrapped(out[-1], t)
                else:
                    break
            return out
    return None

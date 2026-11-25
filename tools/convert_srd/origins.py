"""Character origins (backgrounds, species), feats and conditions.

  backgrounds  "Background Descriptions" (p. 83): a 12 pt name heading, five stat lines (Ability
               Scores, Feat, Skill Proficiencies, Tool Proficiency, Equipment; a value may wrap),
               then the description
  species      "Species Descriptions" (pp. 84-86): a 12 pt name heading, three stat lines
               (Creature Type, Size, Speed), "As a <Species>, you have these special traits.", then
               the traits: a bold-italic run-in paragraph starts a trait, which runs on (paragraphs,
               tables, bold run-in options) until the next one
  feats        "Feat Descriptions" (pp. 87-88): a 12 pt name heading, the italic category line
               ("General Feat (Prerequisite: Level 4+)", possibly wrapped), the text
  conditions   the Rules Glossary's "<Name> [Condition]" entries (pp. 176-191)
  languages    the Standard Languages and Rare Languages tables (Character Creation, p. 20)
What the PDF says only in prose (grants, choices, Magic Initiate's spell lists) comes from the
overlay overlays/<id>.yaml.
"""
from __future__ import annotations

import re

from dnd_doc_builder.content_yaml import load

from . import items as item_refs
from . import stream
from .classes import ABILITIES, OVERLAYS, SKILLS, _equipment
from .spells import kebab
from .stream import ConvertError, Line

SKILL_NAMES = {kebab(n): n for n in (
    "Acrobatics", "Animal Handling", "Arcana", "Athletics", "Deception", "History", "Insight", "Intimidation",
    "Investigation", "Medicine", "Nature", "Perception", "Performance", "Persuasion", "Religion",
    "Sleight of Hand", "Stealth", "Survival")}


def overlay(entry_id):
    p = OVERLAYS / f"{entry_id}.yaml"
    return (load(p).data or {}) if p.exists() else {}


def section(pages, start, stop_size=17.5):
    """Lines after the heading `start` up to the next heading of stop_size or larger."""
    out, on = [], False
    for ln in stream.lines(pages):
        if ln.heading() and ln.text.strip() == start:
            on = True
            continue
        if on and ln.heading() and ln.size >= stop_size:
            break
        if on:
            out.append(ln)
    if not on:
        raise ConvertError(f"no heading {start!r} on pp. {pages[0]}-{pages[-1]}")
    return out


def entries(lines, size=12):
    """[(heading line, body lines)] at the 12 pt headings."""
    out = []
    for ln in lines:
        if ln.heading(size) and ln.table is None:
            out.append((ln, []))
        elif out:
            out[-1][1].append(ln)
    return out


def stat_lines(body, labels):
    """({label: value}, rest): the leading "Label: value" lines (Gill Sans; a value may wrap)."""
    from .spells import join_wrapped
    stats, last, i = {}, None, 0
    while i < len(body):
        ln = body[i]
        t = ln.text.strip()
        m = re.match(rf"({'|'.join(map(re.escape, labels))}): (.*)$", t)
        if m and ln.font.startswith("GillSans-SemiBold"):
            last = m.group(1)
            stats[last] = m.group(2)
        elif last and ln.font.startswith("GillSans") and not ln.heading():
            stats[last] = join_wrapped(stats[last], t)
        else:
            break
        i += 1
    return stats, body[i:]


def _pages(lines):
    pages = sorted({ln.page for ln in lines})
    return {"page": pages[0]} if len(pages) == 1 else {"pages": pages}


def _skills(text):
    return [kebab(s) for s in re.split(r", (?:and )?| and ", text)]


# ---------------------------------------------------------------- backgrounds
BG_LABELS = ("Ability Scores", "Feat", "Skill Proficiencies", "Tool Proficiency", "Equipment")


def backgrounds(tool_groups):
    out = []
    for head, body in entries(section(range(83, 84), "Background Descriptions", 13.5)):
        name = head.text.strip()
        stats, rest = stat_lines(body, BG_LABELS)
        missing = [x for x in BG_LABELS if x not in stats]
        if missing:
            raise ConvertError(f"background {name}: no {missing} line")
        fm = re.fullmatch(r"(.+?)(?: \((\w+)\))? \(see “Feats”\)", stats["Feat"])
        if not fm:
            raise ConvertError(f"background {name}: feat line {stats['Feat']!r}")
        e = {"id": kebab(name), "kind": "background", "name": name, "source": "srd-5.2.1", **_pages([head] + body),
             "abilities": [ABILITIES[a.strip()] for a in stats["Ability Scores"].split(",")],
             "feat": kebab(fm.group(1))}
        if fm.group(2):
            e["feat_choice"] = kebab(fm.group(2))
        e["equipment"] = _equipment(stats["Equipment"])
        tool = stats["Tool Proficiency"]
        tm = re.fullmatch(r"Choose one kind of (.+?) \(see “Equipment”\)", tool)
        tools = [{"choose": 1, "from": list(tool_groups[tm.group(1)])}] if tm else [item_refs.resolve(tool, item_refs_known())]
        e["grants"] = {"proficiencies": {"skills": _skills(stats["Skill Proficiencies"]), "tools": tools}}
        over = overlay(e["id"])                 # the ability increase (the 2024 background rule)
        e["grants"].update((over.get("grants") or {}))
        if [a for x in e["grants"].get("asi", []) for a in x["from"]] not in ([], e["abilities"]):
            raise ConvertError(f"background {name}: the overlay's asi abilities aren't the Ability Scores line")
        e["text"] = stream.blocks(rest)
        out.append(e)
    return out


def item_refs_known():
    from .classes import KNOWN_ITEMS
    return KNOWN_ITEMS


# ---------------------------------------------------------------- species
SPECIES_LABELS = ("Creature Type", "Size", "Speed")


def _size(text):
    """'Medium (about 4–7 feet tall) or Small (about 2–4 feet tall), chosen when you select this
    species' -> (sizes, heights, note)."""
    note = None
    m = re.fullmatch(r"(.+?), (chosen when .+)", text)
    if m:
        text, note = m.group(1), m.group(2)
    sizes, heights = [], {}
    for part in text.split(" or "):
        pm = re.fullmatch(r"(Tiny|Small|Medium|Large) \((.+)\)", part)
        if not pm:
            raise ConvertError(f"size {part!r}")
        sizes.append(pm.group(1))
        heights[pm.group(1)] = pm.group(2)
    return sizes, heights, note


def _is_trait_start(item):
    return isinstance(item, str) and re.match(r"^\*\*(.+?)\.\*\* ", item) is not None


def _trait_lines(lines):
    """Body lines -> [(trait name, lines)] at the bold-italic run-in labels (the text before the
    first trait is (None, lines))."""
    out = [(None, [])]
    for ln in lines:
        first = next((s for s in ln.spans if s[0].strip()), None)
        if first and "BoldItalic" in first[1] and ln.table is None:
            m = re.match(r"^\s*(.+?)\.\s", first[0] + " ")
            out.append((m.group(1) if m else first[0].strip().rstrip("."), [ln]))
        else:
            out[-1][1].append(ln)
    return out


def table_options(table, extras):
    """Options from a table's rows (Draconic Ancestors: two Dragon / Damage Type pairs per row;
    Elven Lineages / Fiendish Legacies: Level 1 / Level 3 / Level 5 columns)."""
    cols, rows = table["columns"], table["rows"]
    opts = []
    if cols[:2] == ["Dragon", "Damage Type"]:
        for r in rows:
            for name, dtype in zip(r[0::2], r[1::2]):
                opts.append({"id": kebab(name), "name": name, "grants": {"resistances": [dtype]}})
    else:
        for r in rows:
            o = {"id": kebab(r[0]), "name": r[0]}
            prepared = {int(c.split()[1]): [kebab(r[i])] for i, c in enumerate(cols) if c in ("Level 3", "Level 5")}
            if prepared:
                o["always_prepared"] = prepared
            opts.append(o)
    for o in opts:
        o.update(extras.get(o["id"]) or {})
    missing = set(extras) - {o["id"] for o in opts}
    if missing:
        raise ConvertError(f"table {table.get('caption')}: no rows {sorted(missing)}")
    return opts


def trait(name, lines, over):
    tid = kebab(name)
    t = {"id": tid, "name": name, "level": 1, "text": stream.blocks(lines)}
    o = (over.get("traits") or {}).get(tid) or {}
    ch = o.get("choices")
    if ch:
        choice = {"id": ch.get("id", tid), "choose": ch["choose"]} if "choose" in ch else {"id": ch.get("id", tid)}
        if ch.get("from_table"):
            table = next(x["table"] for x in t["text"] if isinstance(x, dict) and x["table"].get("caption") == ch["from_table"])
            choice["options"] = table_options(table, ch.get("options") or {})
        elif ch.get("options"):
            opts, rest = [], []
            for item in t["text"]:
                hm = re.match(r"^\*\*(.+?)\.\*\* ", item) if isinstance(item, str) else None
                if hm and kebab(hm.group(1)) in ch["options"] and item is not t["text"][0]:
                    oid = kebab(hm.group(1))
                    opts.append({"id": oid, "name": hm.group(1), "text": [item], **(ch["options"][oid] or {})})
                else:
                    rest.append(item)
            missing = set(ch["options"]) - {x["id"] for x in opts}
            if missing:
                raise ConvertError(f"trait {name}: options {sorted(missing)} not found as run-in paragraphs")
            t["text"] = rest
            choice["options"] = opts
        if ch.get("from_feats"):
            choice["from_feats"] = ch["from_feats"]
        t["choices"] = [choice]
    for k in ("uses", "grants"):
        if o.get(k):
            t[k] = o[k]
    return t


def species():
    out = []
    for head, body in entries(section(range(84, 87), "Species Descriptions", 13.5)):
        name = head.text.strip()
        stats, rest = stat_lines(body, SPECIES_LABELS)
        sizes, heights, note = _size(stats["Size"])
        sm = re.fullmatch(r"(\d+) feet", stats["Speed"])
        over = overlay(kebab(name))
        e = {"id": kebab(name), "kind": "species", "name": name, "source": "srd-5.2.1", **_pages([head] + body),
             "creature_type": stats["Creature Type"], "size": sizes, "height": heights}
        if note:
            e["size_note"] = note
        e["speed"] = int(sm.group(1))
        parts = _trait_lines(rest)
        # a table a trait chooses from (Draconic Ancestors) may sit in another trait's column
        # position: it belongs to the trait whose overlay names it
        wanted = {((over.get("traits") or {}).get(kebab(n)) or {}).get("choices", {}).get("from_table"): n
                  for n, _ in parts[1:]}
        moved = {}
        for n, ls in parts:
            for ln in list(ls):
                if ln.table is not None:
                    cap = stream.table(ln.page, ln.table).get("caption")
                    if cap in wanted and wanted[cap] != n:
                        ls.remove(ln)
                        moved.setdefault(wanted[cap], []).append(ln)
        parts = [(n, ls + moved.get(n, [])) for n, ls in parts]
        e["text"] = stream.blocks(parts[0][1])
        e["traits"] = [trait(n, ls, over) for n, ls in parts[1:]]
        if over.get("grants"):
            e["grants"] = over["grants"]
        unknown = set(over.get("traits") or {}) - {t["id"] for t in e["traits"]}
        if unknown:
            raise ConvertError(f"species {name}: overlay traits {sorted(unknown)} aren't traits")
        out.append(e)
    return out


# ---------------------------------------------------------------- feats
CATEGORY = {"Origin Feat": "origin", "General Feat": "general", "Fighting Style Feat": "fighting_style",
            "Epic Boon Feat": "epic_boon"}


def feats():
    out = []
    for head, body in entries(section(range(87, 89), "Feat Descriptions")):
        name = head.text.strip()
        i, line = 0, ""
        while i < len(body) and body[i].font.startswith("Cambria-Italic") and body[i].table is None:
            line = f"{line} {body[i].text.strip()}".strip()
            i += 1
            if not line.count("(") > line.count(")"):
                break
        m = re.fullmatch(r"(Origin Feat|General Feat|Fighting Style Feat|Epic Boon Feat)(?: \(Prerequisite: (.+)\))?", line)
        if not m:
            continue                       # not a feat (e.g. a "Parts of a Feat" sub-heading)
        e = {"id": kebab(name), "kind": "feat", "name": name, "source": "srd-5.2.1", **_pages([head] + body),
             "category": CATEGORY[m.group(1)]}
        if m.group(2):
            e["prerequisite"] = m.group(2)
        e["text"] = stream.blocks(body[i:])
        if any(isinstance(t, str) and t.startswith("**Repeatable.**") for t in e["text"]):
            e["repeatable"] = True
        over = overlay(e["id"])
        for k in ("choice_values", "grants", "choices"):
            if over.get(k):
                e[k] = over[k]
        out.append(e)
    return out


# ---------------------------------------------------------------- conditions
def conditions():
    lines = stream.lines(range(176, 192))
    out = []
    for head, body in entries(lines):
        m = re.fullmatch(r"(.+) \[Condition\]", head.text.strip())
        if not m:
            continue
        name = m.group(1)
        out.append({"id": kebab(name), "kind": "condition", "name": name, "source": "srd-5.2.1",
                    **_pages([head] + body), "text": stream.blocks(body)})
    return out


# ---------------------------------------------------------------- rules of play (Phase 3b)
# The Rules Glossary entries the documents explain (a turn, concentration, resting, healing, and
# every term the generated texts use), by their printed heading, and the chapter rules they need
# that aren't glossary entries (one spell slot per turn; the spell components and the hands they use).
RULE_HEADINGS = (
    "Action", "Bonus Action", "Reaction",
    "Attack [Action]", "Dash [Action]", "Disengage [Action]", "Dodge [Action]", "Help [Action]", "Hide [Action]",
    "Influence [Action]", "Magic [Action]", "Ready [Action]", "Search [Action]", "Study [Action]",
    "Utilize [Action]",
    "Opportunity Attacks", "Unarmed Strike", "Concentration", "Bloodied", "Temporary Hit Points",
    "Death Saving Throw", "Hit Point Dice", "Short Rest", "Long Rest",
    # the glossary sweep (step 5): every other glossary term the accepted texts or their packs' rules text use
    "Ability Check", "Advantage", "Armor Class", "Armor Training", "Attack Roll", "Blindsight", "Bright Light",
    "Burning [Hazard]", "Cantrip", "Climb Speed", "Cone [Area of Effect]", "Cover", "Creature", "Critical Hit",
    "Cube [Area of Effect]", "D20 Test", "Damage", "Damage Types", "Darkness", "Darkvision", "Dead", "Dim Light",
    "Disadvantage", "Enemy", "Expertise", "Fly Speed", "Friendly [Attitude]", "Grappling", "Healing",
    "Heavily Obscured", "Heroic Inspiration", "Hit Points", "Hostile [Attitude]", "Illusions", "Immunity",
    "Indifferent [Attitude]", "Initiative", "Monster", "Passive Perception", "Proficiency", "Resistance",
    "Ritual", "Save", "Saving Throw", "Skill", "Speed", "Spell", "Spellcasting Focus", "Stable", "Surprise",
    "Swim Speed", "Weapon",
)
# (heading, PDF pages, heading size): the Spells chapter. A section's text runs to the next heading of any
# size, so "Components" is its own paragraph and "Material (M)" stops at "Duration" on p. 106.
RULE_SECTIONS = (("One Spell with a Spell Slot per Turn", (105,), 12), ("Components", (105,), 14),
                 ("Verbal (V)", (105,), 12), ("Somatic (S)", (105,), 12), ("Material (M)", (105, 106), 12))


def _rule(head, body, name, tag=None):
    return {"id": kebab(name), "kind": "rule", "name": name, "source": "srd-5.2.1", **({"tag": tag} if tag else {}),
            **_pages([head] + body), "text": stream.blocks(body)}


def rules():
    got = {}
    for head, body in entries(stream.lines(range(176, 192))):
        t = head.text.strip()
        if t in RULE_HEADINGS:
            m = re.fullmatch(r"(.+) \[([\w ]+)\]", t)        # "Cone [Area of Effect]"
            got[t] = _rule(head, body, *(m.groups() if m else (t,)))
    missing = [h for h in RULE_HEADINGS if h not in got]
    if missing:
        raise ConvertError(f"Rules Glossary: no entry {missing}")
    out = [got[h] for h in RULE_HEADINGS]
    for heading, pages, size in RULE_SECTIONS:
        hit = [(h, b) for h, b in entries(stream.lines(list(pages)), size) if h.text.strip() == heading]
        if len(hit) != 1:
            raise ConvertError(f"pp. {pages}: {len(hit)} headings {heading!r}")
        head, body = hit[0]
        stop = next((i for i, ln in enumerate(body) if ln.heading()), len(body))
        out.append(_rule(head, body[:stop], heading))
    return out


# ---------------------------------------------------------------- languages
LANGUAGES_PAGE = 20


def languages():
    """The Standard Languages table (1d12, Language; Common's roll is "—") and the Rare Languages
    table (two columns of names, read down the first column then the second, and a footnote row
    for Primordial's dialects), in print order."""
    from . import extract
    tables = {t.get("caption"): [[c.strip() for c in r["cells"]] for r in t["rows"]]
              for t in extract.page(LANGUAGES_PAGE)["tables"]}
    for cap in ("Standard Languages", "Rare Languages"):
        if cap not in tables:
            raise ConvertError(f"no {cap!r} table on p. {LANGUAGES_PAGE}")
    out = []
    head, *rows = tables["Standard Languages"]
    if head != ["1d12", "Language"]:
        raise ConvertError(f"Standard Languages header {head}")
    for roll, name in rows:
        e = {"id": kebab(name), "kind": "language", "name": name, "source": "srd-5.2.1", "page": LANGUAGES_PAGE,
             "rarity": "standard"}
        if roll != "—":
            e["roll"] = roll
        out.append(e)
    head, *rows = tables["Rare Languages"]
    notes = [r[0] for r in rows if r[0].startswith("*")]
    names = [r[0] for r in rows if not r[0].startswith("*")] + [r[1] for r in rows if r[1] and not r[0].startswith("*")]
    for name in names:
        clean = name.rstrip("*")
        e = {"id": kebab(clean), "kind": "language", "name": clean, "source": "srd-5.2.1", "page": LANGUAGES_PAGE,
             "rarity": "rare"}
        if name.endswith("*"):
            note = next((n for n in notes if n.startswith(f"*{clean} ")), None)
            if note is None:
                raise ConvertError(f"rare language {clean}: no footnote")
            e["text"] = [note[1:]]                  # the footnote, without its marker
        out.append(e)
    return out

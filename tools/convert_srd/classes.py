"""Classes and subclasses: a class chapter -> one class entry and its subclass entries.

A class chapter runs from the class's 18 pt heading to the next 18 pt heading:
  - the "Core <Class> Traits" table: hit die, primary ability, saves, proficiencies, equipment
  - "Becoming a <Class> …" and "<Class> Class Features": the class's own text
  - the class table (20 level rows, full width): pb, features, the class's columns, slots
  - "Level N: Name" headings: features (text until the next heading)
  - "<Class> Spell List": its tables -> spell_list (level: spell ids)
  - "<Class> Subclass: <Name>": a subclass (its tagline, text, "Level N: Name" features, and an
    always-prepared spell table if it has one)
What the PDF only says in prose (choices, uses, grants, the spellcasting block) comes from the
overlay, tools/convert_srd/overlays/<class>.yaml (see its header).
"""
from __future__ import annotations

import re
from pathlib import Path

from dnd_doc_builder.content_yaml import load

from . import stream
from .spells import kebab
from .stream import ConvertError

OVERLAYS = Path(__file__).with_name("overlays")
FEATURE_RE = re.compile(r"^Level (\d+): (.+)$")
ABILITIES = {"Strength": "str", "Dexterity": "dex", "Constitution": "con", "Intelligence": "int",
             "Wisdom": "wis", "Charisma": "cha"}


def overlay(class_id):
    return load(OVERLAYS / f"{class_id}.yaml").data


def chapter(name, first_page, last_page):
    """Lines of the class chapter (from its 18 pt heading to the next one)."""
    out, started = [], False
    for ln in stream.lines(range(first_page, last_page + 1)):
        if ln.heading() and ln.size >= 17.5:
            if started:
                break
            if ln.text.strip() == name:
                started = True
                out.append(ln)
                continue
        if started:
            out.append(ln)
    if not out:
        raise ConvertError(f"no chapter heading {name!r} on pp. {first_page}-{last_page}")
    return out


# ---------------------------------------------------------------- the traits table
def _abilities(text):
    return [ABILITIES[w] for w in re.findall(r"[A-Z][a-z]+", text) if w in ABILITIES]


def _armour(text):
    out = []
    for word, key in (("Light", "light"), ("Medium", "medium"), ("Heavy", "heavy"), ("Shields", "shield")):
        if word in text:
            out.append(key)
    return out


def _weapons(text):
    m = re.fullmatch(r"(Simple)(?: and (Martial))? weapons", text)
    return [w.lower() for w in m.groups() if w] if m else [text]


def _equipment(text):
    """'Choose A or B: (A) Chain Shirt, ..., and 7 GP; or (B) 110 GP' -> options."""
    out = []
    for letter, body in re.findall(r"\(([A-Z])\) (.+?)(?:; or |$)", text):
        items = [x.strip() for x in re.split(r", (?:and )?| and ", body)]
        gp = 0
        if items and re.fullmatch(r"[\d,]+ GP", items[-1]):
            gp = int(items.pop().split()[0].replace(",", ""))
        opt = {"id": letter, "items": [kebab(i) for i in items], "gp": gp}
        out.append({k: v for k, v in opt.items() if v != []})
    if not out:
        raise ConvertError(f"starting equipment {text!r}")
    return out


def traits(t):
    rows = {r["cells"][0].strip(): r["cells"][1].strip() for r in t["rows"]}
    m = re.match(r"D(\d+) per", rows["Hit Point Die"])
    skills = rows["Skill Proficiencies"]
    sm = re.fullmatch(r"Choose (\d+): (.+)", skills)
    if not sm:
        raise ConvertError(f"skill proficiencies {skills!r}")
    options = [kebab(s) for s in re.split(r", (?:or )?", sm.group(2))]
    prof = {"armour": _armour(rows.get("Armor Training", "")),
            "weapons": _weapons(rows["Weapon Proficiencies"]),
            "skills": {"choose": int(sm.group(1)), "from": options}}
    if rows.get("Tool Proficiencies"):
        prof["tools"] = [rows["Tool Proficiencies"]]
    return {"hit_die": int(m.group(1)), "primary_ability": _abilities(rows["Primary Ability"]),
            "saves": _abilities(rows["Saving Throw Proficiencies"]), "proficiencies": prof,
            "starting_equipment": _equipment(rows["Starting Equipment"])}


# ---------------------------------------------------------------- the class table
def class_table(t, features_by_name, columns):
    """The 20 level rows -> table rows. columns: {header label: key} for the class's columns."""
    rows = [r["cells"] for r in t["rows"]]
    header = rows[0]
    body = [r for r in rows if r[0].strip().isdigit() and r[1].startswith("+")]
    if len(body) != 20:
        raise ConvertError(f"class table: {len(body)} level rows")
    keys = []
    for i, label in enumerate(header):
        label = label.strip()
        if i < 3:
            keys.append(("level", "pb", "features")[i])
        elif "Spell Slots" in label or (label.isdigit() and keys and keys[-1].startswith("slot")):
            keys.append(f"slot{len([k for k in keys if k.startswith('slot')]) + 1}")
        elif label in columns:
            keys.append(columns[label])
        else:
            raise ConvertError(f"class table column {label!r} isn't in the overlay's table_columns")
    out = []
    for r in body:
        row = {"level": int(r[0]), "pb": int(r[1].lstrip("+")), "features": []}
        feats = r[2].strip()
        if feats != "—":
            for name in feats.split(", "):
                if name == "Subclass feature":
                    row["subclass_feature"] = True
                elif name in features_by_name:
                    row["features"].append(features_by_name[name])
                else:
                    raise ConvertError(f"class table level {r[0]}: no feature named {name!r}")
        slots = {}
        for k, cell in zip(keys[3:], r[3:]):
            v = None if cell.strip() == "—" else int(cell)
            if k.startswith("slot"):
                if v:
                    slots[int(k[4:])] = v
            else:
                row[k] = v
        if slots:
            row["slots"] = slots
        out.append(row)
    return out


# ---------------------------------------------------------------- sections
def _is_section(ln):
    return ln.table is None and ln.heading() and ln.size >= 11.8


def sections(lines):
    """[(heading line or None, body lines)] split at 12 / 14 pt headings."""
    out = [(None, [])]
    for ln in lines:
        if _is_section(ln):
            out.append((ln, []))
        else:
            out[-1][1].append(ln)
    return out


def _bold(text):
    return f"**{stream._escape(text)}**"


def feature(heading, body, skip, over):
    m = FEATURE_RE.match(heading.text.strip())
    name = m.group(2)
    fid = kebab(name)
    f = {"id": fid, "name": name, "level": int(m.group(1))}
    text = stream.blocks(body, skip_tables=skip)
    o = (over.get("features") or {}).get(fid, {})
    if o.get("choices"):
        ch = o["choices"]
        opts, rest = [], []
        for item in text:
            hm = re.match(r"^\*\*(.+?)\.\*\* ", item) if isinstance(item, str) else None
            if hm and kebab(hm.group(1)) in ch["options"]:
                opts.append({"id": kebab(hm.group(1)), "name": hm.group(1), "text": [item]})
            elif opts and isinstance(item, str) and not hm and ch.get("option_paragraphs_follow"):
                opts[-1]["text"].append(item)
            else:
                rest.append(item)
        missing = set(ch["options"]) - {o_["id"] for o_ in opts}
        if missing:
            raise ConvertError(f"{name}: options {sorted(missing)} not found as run-in paragraphs")
        for opt in opts:
            extra = ch["options"][opt["id"]] or {}
            if extra.get("grants"):
                opt["grants"] = extra["grants"]
        text = rest
        f["text"] = text
        f["choices"] = [{"id": ch.get("id", fid), "choose": ch["choose"], "options": opts}]
    else:
        f["text"] = text
    for k in ("uses", "grants"):
        if o.get(k):
            f[k] = o[k]
    return f


def convert(name, first_page, last_page):
    """(class entry, [subclass entries]) for one class chapter."""
    cid = kebab(name)
    over = overlay(cid)
    lines = chapter(name, first_page, last_page)
    tables = {}
    for ln in lines:
        if ln.table is not None:
            tables.setdefault((ln.page, ln.table), stream.table(ln.page, ln.table))
    traits_key = next(k for k, t in tables.items() if (t.get("caption") or "").startswith("Core "))
    class_key = next(k for k, t in tables.items()
                     if sum(1 for r in t["rows"] if r["cells"][0].strip().isdigit()) == 20)
    skip = {traits_key, class_key}
    cls = {"id": cid, "kind": "class", "name": name, "source": "srd-5.2.1"}
    cls.update(traits(tables[traits_key]))
    cls_text = [stream.table_block(tables[traits_key], header=False)]
    features, subclasses, spell_list = [], [], {}
    current = None            # None: the class; a dict: the current subclass
    in_spell_list = False
    for heading, body in sections(lines[1:]):
        if heading is None:
            cls_text += stream.blocks(body, skip_tables=skip)
            continue
        title = heading.text.strip()
        fm = FEATURE_RE.match(title)
        sm = re.match(rf"^{re.escape(name)} Subclass: (.+)$", title)
        if sm:
            in_spell_list = False
            current = {"id": kebab(sm.group(1)), "kind": "subclass", "name": sm.group(1), "source": "srd-5.2.1",
                       "_lines": [heading] + body, "parent": cid, "features": []}
            text = []
            for item in stream.blocks(body):
                text.append(item)
            # the tagline (one italic line) is its own paragraph
            current["text"] = text
            subclasses.append(current)
        elif fm:
            in_spell_list = False
            target = current if current is not None else None
            f = feature(heading, body, skip, overlay(current["id"]) if current is not None else over)
            if target is None:
                features.append(f)
            else:
                target["features"].append(f)
                target["_lines"] += [heading] + body
                for item in f["text"]:
                    if isinstance(item, dict) and "Spells" in (item["table"].get("caption") or ""):
                        target["always_prepared"] = {
                            int(r[0]): [kebab(s) for s in r[1].split(", ")] for r in item["table"]["rows"]}
        elif title == f"{name} Spell List":
            in_spell_list = True
            cls_text.append(_bold(title))
            for item in stream.blocks(body, skip_tables=skip):
                if isinstance(item, dict):
                    cap = item["table"].get("caption") or ""
                    lm = re.match(r"(?:Cantrips \(Level 0|Level (\d))", cap)
                    if lm:
                        level = int(lm.group(1) or 0)
                        spell_list[level] = [kebab(r[0]) for r in item["table"]["rows"]]
                    elif spell_list:                      # a table continued from the last page
                        spell_list[max(spell_list)] += [kebab(r[0]) for r in item["table"]["rows"]
                                                        if r[0] != "Spell"]
                elif current is None:
                    cls_text.append(item)
        elif current is None and not in_spell_list:
            cls_text.append(_bold(title))
            cls_text += stream.blocks(body, skip_tables=skip)
        else:
            raise ConvertError(f"{name}: unexpected heading {title!r} on p. {heading.page}")
    by_name = {f["name"]: f["id"] for f in features}
    cls["spellcasting"] = over.get("spellcasting")
    cls["subclass_level"] = over["subclass_level"]
    cols = over.get("table_columns") or {}
    cls["table_columns"] = [{"key": k, "label": label} for label, k in cols.items()]
    cls["table"] = class_table(tables[class_key], by_name, cols)
    cls["features"] = features
    if spell_list:
        cls["spell_list"] = spell_list
    for f in features:
        _resolve(f, spell_list)
    cls_lines = [ln for ln in lines if not any(ln in s["_lines"] for s in subclasses)]
    _pages(cls, cls_lines)
    cls["text"] = cls_text
    cls = _order(cls, ["id", "kind", "name", "source", "page", "pages", "hit_die", "primary_ability", "saves",
                       "proficiencies", "starting_equipment", "spellcasting", "subclass_level", "text",
                       "table_columns", "table", "features", "spell_list"])
    subs = []
    for s in subclasses:
        _pages(s, s.pop("_lines"))
        subs.append(_order(s, ["id", "kind", "name", "source", "page", "pages", "parent", "text", "features",
                               "always_prepared"]))
    return cls, subs


def _resolve(f, spell_list):
    """`from: spell_list:<level>` in a grant -> the class's spells of that level."""
    def walk(v):
        if isinstance(v, dict):
            for k, x in list(v.items()):
                if k == "from" and isinstance(x, str) and x.startswith("spell_list:"):
                    v[k] = list(spell_list[int(x.split(":")[1])])
                else:
                    walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(f)


def _pages(e, lines):
    pages = sorted({ln.page for ln in lines})
    e.pop("page", None)
    e.pop("pages", None)
    e.update({"page": pages[0]} if len(pages) == 1 else {"pages": pages})


def _order(d, keys):
    out = {k: d[k] for k in keys if k in d and d[k] is not None}
    out.update({k: v for k, v in d.items() if k not in out and v is not None})
    return out

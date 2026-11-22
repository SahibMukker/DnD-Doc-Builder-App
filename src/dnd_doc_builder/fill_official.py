"""Fill the official 5E fillable character sheet (2014 layout) for a character folder.

CLI: dnd-doc-builder fill-official <character_folder> [--out FILE] [--template FILE] [--diff]

Template: the player's own edited sheet (character_folder/edited_sheet.pdf) if it exists,
otherwise the blank sheet from the resources folder (paths.blank_sheet()). Filling on top of the
edited sheet keeps anything the player added by hand (images, drawings, their own layout).

--diff   don't write anything; list every field where the template's current value differs
         from what this would write. Run it first when an edited sheet exists, so the
         player's hand edits can be copied into character.yaml / official.yaml before filling.
"""
import json
import os

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject,
                           StreamObject, TextStringObject)
from reportlab.pdfbase.pdfmetrics import stringWidth

from .common import ABILS, ABIL_NAMES, SKILLS, load_yaml, sgn  # noqa: F401
from .paths import OFFICIAL_MAP, blank_sheet


class OfficialSheetError(ValueError):
    """The character's data doesn't fit the official sheet (e.g. more spells than its lines)."""

MAP = json.loads(OFFICIAL_MAP.read_text(encoding="utf-8"))
WEAPON_FIELDS = [("Wpn Name", "Wpn1 AtkBonus", "Wpn1 Damage"),
                 ("Wpn Name 2", "Wpn2 AtkBonus ", "Wpn2 Damage "),
                 ("Wpn Name 3", "Wpn3 AtkBonus  ", "Wpn3 Damage ")]
# Field names on the sheet that have stray trailing spaces
FIELD_ALIASES = {"PersonalityTraits": "PersonalityTraits "}


def wrap(text, width, size):
    """Pre-wrap text with real Helvetica widths so it looks the same in every PDF viewer."""
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            t = (cur + " " + word).strip() if cur else word
            if stringWidth(t, "Helvetica", size) <= width:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def build_values(ch, off):
    """Return (text_values, checkbox_states, sizes, report)."""
    d = ch.d
    V, C = {}, {}
    cls = d["classes"]
    V["CharacterName"] = ch.name
    V["CharacterName 2"] = ch.name
    V["ClassLevel"] = " / ".join(f"{c['class']} {c['level']}" + (f" ({c['subclass']})" if c.get("subclass") else "") for c in cls)
    V["Background"] = d.get("background", "")
    V["PlayerName"] = ch.player
    V["Race "] = d.get("species", "")          # 2024 'species' goes in the old 'Race' box
    V["Alignment"] = d.get("alignment", "")
    V["XP"] = d.get("xp", "")
    V["FactionName"] = d.get("faction", "")
    for a in ABILS:
        big, oval = MAP["abilities"][a]
        V[big] = str(ch.score[a])               # player's layout: big box = score
        V[oval] = sgn(ch.mod[a])                # small oval = modifier
    V["ProfBonus"] = sgn(ch.pb)
    for a, (fld, box) in MAP["saves"].items():
        V[fld] = sgn(ch.save[a])
        C[box] = a in ch.save_prof
    for sk, (fld, box) in MAP["skills"].items():
        V[fld] = sgn(ch.skill_bonus(sk))
        C[box] = sk.lower() in ch.skill_prof
    V["Passive"] = str(ch.passive(off.get("passive_skill", "Perception")))
    V["AC"] = str(d["ac"]["value"])
    V["Initiative"] = sgn(ch.initiative)
    V["Speed"] = f"{d.get('speed', 30)} ft"
    V["HPMax"] = str(ch.hp_max)
    V["HPCurrent"] = str(ch.hp_max)
    V["HDTotal"] = ch.hit_dice
    V["HD"] = ch.hit_dice
    for k, v in (d.get("money") or {}).items():
        V[k.upper()] = str(v)
    det = d.get("details") or {}
    for k in ("age", "height", "weight", "eyes", "skin", "hair"):
        if k in det:
            V[k.capitalize()] = str(det[k])
    rows = off.get("weapon_rows") or []
    for i, (n, b, dmg) in enumerate(WEAPON_FIELDS):
        r = rows[i] if i < len(rows) else {}
        V[n] = ch.t(r.get("name", ""))
        V[b] = ch.t(r.get("bonus", ""))
        V[dmg] = ch.t(r.get("damage", ""))

    # free-text boxes
    for k, v in (off.get("fields") or {}).items():
        V[FIELD_ALIASES.get(k, k)] = ch.t(v).strip()

    # spell page
    sc = d.get("spellcasting")
    for lvl, spec in MAP["spell_levels"].items():
        for line in spec["lines"]:
            V[line["field"]] = ""
            if line["box"]:
                C[line["box"]] = False
        if spec["slots"]:
            V[spec["slots"]] = ""
    if sc:
        V["Spellcasting Class 2"] = sc.get("subclass_label", sc.get("class", ""))
        V["SpellcastingAbility 2"] = ABIL_NAMES[sc["ability"]]
        V["SpellSaveDC  2"] = str(ch.dc)
        V["SpellAtkBonus 2"] = sgn(ch.atk)
        by_level = {0: [c.get("sheet_label", c["name"]) for c in sc.get("cantrips", [])]}
        for s in sc.get("spells", []):
            label = s.get("sheet_label") or (s["name"] + (" (domain)" if s.get("domain") else "")
                                             + (" (ritual)" if s.get("ritual") and not s.get("domain") else ""))
            by_level.setdefault(int(s["level"]), []).append(label)
        for lvl, names in by_level.items():
            spec = MAP["spell_levels"][str(lvl)]
            if len(names) > len(spec["lines"]):
                raise OfficialSheetError(f"Too many level {lvl} spells for the sheet ({len(names)} > {len(spec['lines'])})")
            for line, nm in zip(spec["lines"], names):
                V[line["field"]] = nm
                if line["box"]:
                    C[line["box"]] = True   # prepared
        for lvl, n in (sc.get("slots") or {}).items():
            V[MAP["spell_levels"][str(lvl)]["slots"]] = str(n)
    else:
        for k in ("Spellcasting Class 2", "SpellcastingAbility 2", "SpellSaveDC  2", "SpellAtkBonus 2"):
            V[k] = ""

    # sizes + pre-wrap
    sizes = dict(off.get("sizes") or {})
    report = []
    for k, size in sizes.items():
        k2 = FIELD_ALIASES.get(k, k)
        if k2 not in V or not V[k2]:
            continue
        r = MAP["fields"][k2]["rect"] if k2 in MAP["fields"] else MAP["appearance_field"]["rect"]
        w, h = r[2] - r[0] - 8, r[3] - r[1] - 4
        lines = wrap(V[k2], w, size)
        need = len(lines) * size * 1.16
        report.append((k2, len(lines), round(need), round(h), "OK" if need <= h else "OVERFLOW"))
        V[k2] = "\n".join(lines)
    return V, C, sizes, report


def current_values(reader):
    out = {}
    for k, v in (reader.get_fields() or {}).items():
        val = v.get("/V")
        out[k] = "" if val is None else str(val)
    return out


def ensure_appearance_field(w):
    for p in w.pages:
        for a in p.get("/Annots", []):
            if a.get_object().get("/T") == "Appearance":
                return
    page = w.pages[1]
    r = MAP["appearance_field"]["rect"]
    f = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject("Appearance"),
        NameObject("/Rect"): ArrayObject([FloatObject(x) for x in r]),
        NameObject("/Ff"): NumberObject(4096), NameObject("/F"): NumberObject(4),
        NameObject("/DA"): TextStringObject("/Helv 7.5 Tf 0 g"), NameObject("/P"): page.indirect_reference})
    ref = w._add_object(f)
    page[NameObject("/Annots")].append(ref)
    w._root_object["/AcroForm"]["/Fields"].append(ref)


def dot_stream(w, wd, ht):
    cx, cy, rad = wd / 2, ht / 2, min(wd, ht) / 2 - 0.6
    k = 0.5523 * rad
    path = (f"0 g {cx+rad:.2f} {cy:.2f} m {cx+rad:.2f} {cy+k:.2f} {cx+k:.2f} {cy+rad:.2f} {cx:.2f} {cy+rad:.2f} c "
            f"{cx-k:.2f} {cy+rad:.2f} {cx-rad:.2f} {cy+k:.2f} {cx-rad:.2f} {cy:.2f} c "
            f"{cx-rad:.2f} {cy-k:.2f} {cx-k:.2f} {cy-rad:.2f} {cx:.2f} {cy-rad:.2f} c "
            f"{cx+k:.2f} {cy-rad:.2f} {cx+rad:.2f} {cy-k:.2f} {cx+rad:.2f} {cy:.2f} c f")
    s = StreamObject()
    s.set_data(path.encode())
    s.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
              NameObject("/BBox"): ArrayObject([FloatObject(0), FloatObject(0), FloatObject(wd), FloatObject(ht)])})
    return w._add_object(s)


def fill(template, V, C, sizes, out):
    w = PdfWriter(clone_from=PdfReader(template))
    ensure_appearance_field(w)
    weapon = {f for row in WEAPON_FIELDS for f in row}
    by_page = {}
    for i, p in enumerate(w.pages):
        for a in p.get("/Annots", []):
            o = a.get_object()
            t = o.get("/T")
            if t in sizes or t in weapon:
                o[NameObject("/DA")] = TextStringObject("/Helv %s Tf 0 g" % (sizes.get(t, 8)))
            if t in V:
                by_page.setdefault(i, {})[t] = V[t]
    for i, vals in by_page.items():
        w.update_page_form_field_values(w.pages[i], vals, auto_regenerate=False)
    # checkboxes: set state explicitly and draw a solid dot so they show in every viewer
    for p in w.pages:
        for a in p.get("/Annots", []):
            o = a.get_object()
            t = o.get("/T")
            if t not in C:
                continue
            if C[t]:
                r = [float(x) for x in o["/Rect"]]
                if "/AP" in o and "/N" in o["/AP"]:
                    o["/AP"]["/N"][NameObject("/Yes")] = dot_stream(w, r[2] - r[0], r[3] - r[1])
                o[NameObject("/AS")] = NameObject("/Yes")
                o[NameObject("/V")] = NameObject("/Yes")
            else:
                o[NameObject("/AS")] = NameObject("/Off")
                o[NameObject("/V")] = NameObject("/Off")
    w.set_need_appearances_writer(True)
    with open(out, "wb") as f:
        w.write(f)


def default_template(ch):
    """The player's edited sheet in the character folder if there is one, else the blank sheet."""
    edited = os.path.join(ch.folder, "edited_sheet.pdf")
    return edited if os.path.exists(edited) else str(blank_sheet())


def official_name(ch):
    return f"{ch.name.replace(' ', '_')}_Character_Sheet_Level{ch.level}.pdf"


def official_data(ch):
    """official.yaml, or with `extends: base` the base mapping with the character's overrides."""
    off = load_yaml(os.path.join(ch.folder, "official.yaml"))
    if off.get("extends") == "base":
        from .characters.layouts import official_values
        off = official_values(ch, off)
    return off


def fill_official(ch, out, template=None, log=print):
    """Fill the sheet for `ch` on top of `template` and write it to `out`. Returns the fit report."""
    tpl = str(template or default_template(ch))
    off = official_data(ch)
    V, C, sizes, report = build_values(ch, off)
    fill(tpl, V, C, sizes, str(out))
    log(f"template: {os.path.basename(tpl)}")
    for r in report:
        log(f"  fit: {r}")
    if any(r[-1] == "OVERFLOW" for r in report):
        log("WARNING: some boxes overflow; lower their size in official.yaml or shorten the text")
    log(f"wrote {out}")
    return report


def diff_official(ch, template=None):
    """Every field where the template's current value differs from what fill_official would write.
    Returns (template path, list of difference descriptions)."""
    tpl = str(template or default_template(ch))
    off = official_data(ch)
    V, C, sizes, report = build_values(ch, off)
    cur = current_values(PdfReader(tpl))
    norm = lambda s: " ".join(str(s).split())  # noqa: E731
    out = []
    for k, v in V.items():
        if k in cur and norm(cur[k]) != norm(v):
            out.append(f"--- {k!r}\n  sheet: {norm(cur[k])[:300]}\n  data:  {norm(v)[:300]}")
    for k, on in C.items():
        if k in cur and (cur[k] == "/Yes") != on:
            out.append(f"--- {k!r} checkbox: sheet={'on' if cur[k] == '/Yes' else 'off'} data={'on' if on else 'off'}")
    return tpl, out

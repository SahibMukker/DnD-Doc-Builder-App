"""Carry what the player typed or ticked in their v2 sheet into a freshly built one.

The v2 sheet is used during play: current HP, temp HP, death saves, Heroic Inspiration, used
spell slots and resources, Touch of Destiny rolls, money, weight, skin, notes fields. A rebuild
starts blank, so this copies every fillable field with the same name from the old PDF.

CLI:
  dnd-doc-builder carry-over NEW_V2.pdf OLD_V2.pdf [--reset] [--character FOLDER] [--out FILE]

--reset      the character has had a long rest (always use it for a level-up): clear current/temp
             HP (current HP goes back to the new maximum), death saves, used slots and resources
             that come back on a long rest, Aid targets, and Touch of Destiny rolls (they expire
             on a long rest). Kept: money, weight, skin, Heroic Inspiration, healer's kit uses and
             any other consumables (fields listed in KEEP_ON_RESET).
--character  also compare money / weight / skin against character.yaml and list differences, so
             the player's changes can be copied into the data (and the official sheet).
"""
import os
import re

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

from .common import Character

# Reset on a long rest. Anything not matched here is kept.
RESET_PATTERNS = [r"^CurrentHP$", r"^TempHP$", r"^Death(Success|Fail)_\d+$", r"^\d+(st|nd|rd|th)Slot_\d+$",
                  r"^ChannelDivinity_\d+$", r"^HitDice_\d+$", r"^Destiny\d$", r"^AidTargets$",
                  r"^(HealingHands|CelestialRevelation|TouchOfDestiny)_\d+$"]
# Never reset, even if a pattern above would match (consumables that a rest doesn't restore).
KEEP_ON_RESET = [r"^HealersKit_\d+$", r"^Inspiration_\d+$"]
DATA_FIELDS = {"CP": ("money", "cp"), "SP": ("money", "sp"), "EP": ("money", "ep"), "GP": ("money", "gp"),
               "PP": ("money", "pp"), "Weight": ("details", "weight"), "Skin": ("details", "skin")}


def is_reset(name, extra_reset=()):
    if any(re.match(p, name) for p in KEEP_ON_RESET):
        return False
    return any(re.match(p, name) for p in list(RESET_PATTERNS) + list(extra_reset))


def values(reader):
    out = {}
    for k, f in (reader.get_fields() or {}).items():
        v = f.get("/V")
        out[k] = ("" if v is None else str(v), f.get("/FT"))
    return out


def carry_over(new_pdf, old_pdf, reset=False, character=None, out=None, log=print):
    """Copy what the player typed / ticked in old_pdf into new_pdf, written to `out` (default:
    new_pdf, in place). `character` (a character folder) also lists money / weight / skin values
    the player changed, so they can go into character.yaml. Returns the path written."""
    old = values(PdfReader(old_pdf))
    new_r = PdfReader(new_pdf)
    new = values(new_r)
    w = PdfWriter(clone_from=new_r)

    carried, was_reset, missing = [], [], []
    text_vals, box_vals = {}, {}
    for name, (val, ft) in old.items():
        if name not in new:
            if val not in ("", "/Off"):
                missing.append(f"{name}={val}")
            continue
        if reset and is_reset(name):
            if val not in ("", "/Off"):
                was_reset.append(name)
            continue
        if val == new[name][0]:
            continue
        if ft == "/Btn":
            box_vals[name] = val == "/Yes" or (val not in ("", "/Off"))
        else:
            text_vals[name] = val
        carried.append(f"{name}: {new[name][0] or '(blank)'} -> {val or '(blank)'}")

    for p in w.pages:
        page_text = {}
        for annot in p.get("/Annots", []):
            o = annot.get_object()
            t = o.get("/T")
            if t in text_vals:
                page_text[t] = text_vals[t]
            if t in box_vals:
                on = box_vals[t]
                o[NameObject("/V")] = NameObject("/Yes" if on else "/Off")
                o[NameObject("/AS")] = NameObject("/Yes" if on else "/Off")
        if page_text:
            w.update_page_form_field_values(p, page_text, auto_regenerate=False)
    w.set_need_appearances_writer(True)
    out = out or new_pdf
    with open(out, "wb") as f:
        w.write(f)

    log(f"carried {len(carried)} field(s) from {os.path.basename(old_pdf)}")
    for c in carried:
        log("  " + c)
    if was_reset:
        log(f"reset for a long rest / level-up: {', '.join(sorted(was_reset))}")
    if missing:
        log(f"not on the new sheet (had values; check whether they still matter): {', '.join(missing)}")

    if character:
        ch = Character(character)
        diffs = []
        for fld, (sec, key) in DATA_FIELDS.items():
            if fld in old and fld in new:
                typed = old[fld][0]
                data = str((ch.d.get(sec) or {}).get(key, ""))
                if typed != "" and typed != data:
                    diffs.append(f"  {sec}.{key}: character.yaml has {data or '(blank)'}, the player's sheet has {typed}")
        if diffs:
            log("player's changes to copy into character.yaml (so the official sheet matches):")
            log("\n".join(diffs))
    log(f"wrote {out}")
    return out

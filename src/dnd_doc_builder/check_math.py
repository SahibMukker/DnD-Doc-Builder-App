"""Math check for a character: lists every derived number, then scans the rendered PDFs for spell
save DCs and spell attack bonuses that don't match the character's current numbers.

CLI: dnd-doc-builder check-math <character_folder> [--pdfs DIR]

Read the "Mentions to review" list: each line is a DC / spell attack mention that differs from
the character's current number. Many are fine (Necrotic Shroud DC, grapple DC, a level-5
projection); the point is to catch a stale number left over from an earlier level.

Text comes from pypdf: each page's text plus the values of its form fields (the official sheet's
numbers and text boxes are form fields, not page text). Whitespace, line breaks included, is
collapsed before matching, so "DC" and its number still match when a line wraps between them.
"""
import glob
import os
import re
from dataclasses import dataclass

from pypdf import PdfReader

from .common import ABIL_NAMES, ABILS, SKILLS, sgn

CONTEXT_BEFORE, CONTEXT_AFTER = 60, 40


@dataclass(frozen=True)
class Mention:
    label: str      # "DC" or "spell attack"
    value: str      # the number as printed, e.g. "13" or "+5"
    context: str    # surrounding text


def derived_numbers(ch):
    """Every derived number, as report lines."""
    d = ch.d
    out = [f"== {ch.name}, level {ch.level} ({', '.join(c['class'] + ' ' + str(c['level']) for c in ch.classes)})",
           f"Proficiency bonus {sgn(ch.pb)}   HP {ch.hp_max} (fixed average{'; override in character.yaml' if d.get('hp_max') else ''})   Hit Dice {ch.hit_dice}",
           f"Initiative {sgn(ch.initiative)}   Speed {d.get('speed', 30)} ft   AC {d['ac']['value']} (stated; check armour + shield + Dex)"]
    for ab in ABILS:
        out.append(f"  {ABIL_NAMES[ab]:<13} {ch.score[ab]:>2}  mod {sgn(ch.mod[ab]):>3}  save {sgn(ch.save[ab]):>3}{'  (proficient)' if ab in ch.save_prof else ''}")
    profs = [s for s, _ in SKILLS if s.lower() in ch.skill_prof]
    out.append("  Proficient skills: " + ", ".join(f"{s} {sgn(ch.skill_bonus(s))}" for s in profs))
    for e in d.get("extra_skills") or []:
        out.append(f"  Extra skill: {e['name']} {sgn(ch.skill_bonus(e['name']))}")
    out.append(f"  Passive Perception {ch.passive('Perception')}, Insight {ch.passive('Insight')}, Investigation {ch.passive('Investigation')}")
    out.append(f"  Carrying capacity {ch.score.str * 15} lb")
    sc = ch.spellcasting
    if sc:
        out.append(f"Spellcasting ({ABIL_NAMES[sc['ability']]}): DC {ch.dc} = 8 + {ch.pb} + {ch.cast_mod};  attack {sgn(ch.atk)}")
        out.append(f"  Slots {sc.get('slots')}  Prepared {sc.get('prepared_count')} (+ always-prepared)  Cantrips {len(sc.get('cantrips', []))}")
        n_prep = len([s for s in sc.get("spells", []) if not s.get("domain") and not s.get("always")])
        if sc.get("prepared_count") and n_prep != sc["prepared_count"]:
            out.append(f"  !! {n_prep} non-domain spells listed but prepared_count is {sc['prepared_count']}")
        lib = ch.spells()
        missing = [s["name"] for s in sc.get("cantrips", []) + sc.get("spells", []) if s["name"] not in lib]
        if missing:
            out.append(f"  !! not in the spell library yet: {', '.join(missing)}")
    return out


def find_pdfs(ch, pdf_dir):
    """The character's rendered PDFs for their current level in pdf_dir."""
    return sorted(glob.glob(os.path.join(pdf_dir, f"*{ch.name.replace(' ', '_')}*Level{ch.level}.pdf")) +
                  glob.glob(os.path.join(pdf_dir, f"Playing_{ch.short}_*Level{ch.level}.pdf")))


def pdf_text(path):
    """All the text a reader sees: page text, then form field values, whitespace collapsed."""
    r = PdfReader(path)
    parts = [p.extract_text() or "" for p in r.pages]
    for f in (r.get_fields() or {}).values():
        v = f.get("/V")
        if v is not None and f.get("/FT") == "/Tx":
            parts.append(str(v))
    return re.sub(r"\s+", " ", " ".join(parts))


def mentions_to_review(ch, text):
    """DC / spell attack mentions in text that differ from the character's current numbers."""
    pats = [
        (r"\bDC (\d+)", lambda n: ch.dc is None or int(n) == ch.dc, "DC"),
        (r"[Ss]pell attack ([+-]\d+)", lambda n: ch.atk is not None and int(n) == ch.atk, "spell attack"),
    ]
    hits = []
    for pat, ok, label in pats:
        for m in re.finditer(pat, text):
            if not ok(m.group(1)):
                s = max(0, m.start() - CONTEXT_BEFORE)
                hits.append(Mention(label, m.group(1), text[s:m.end() + CONTEXT_AFTER]))
    return hits


def check_math(ch, pdf_dir):
    """Returns (derived-number lines, {pdf filename: [Mention, ...]})."""
    return derived_numbers(ch), {os.path.basename(p): mentions_to_review(ch, pdf_text(p)) for p in find_pdfs(ch, pdf_dir)}


def report(ch, pdf_dir):
    """The full report as lines, the way the CLI prints it."""
    lines, scanned = check_math(ch, pdf_dir)
    if not scanned:
        return lines + [f"\n(no rendered PDFs for level {ch.level} found in {pdf_dir}; render first to scan them)"]
    lines.append("\n== Mentions to review (differ from the current numbers)")
    for name, hits in scanned.items():
        lines.append(f"-- {name}: {len(hits)}")
        lines += [f"  {h.label} {h.value}: ...{h.context}..." for h in hits]
    return lines

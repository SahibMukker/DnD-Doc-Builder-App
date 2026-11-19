"""Math check for a character: lists every derived number, then scans the rendered PDFs for spell
save DCs and spell attack bonuses that don't match the character's current numbers.

CLI: dnd-doc-builder check-math <character_folder> [--pdfs DIR]

Read the "Mentions to review" list: each line is a DC / spell attack / AC / HP / Hit Dice mention
that differs from the character's current numbers. Many are fine (Necrotic Shroud DC, grapple DC,
a level-5 projection, the AC of armour you don't wear); the point is to catch a stale number left
over from an earlier level. Allowed values: DC = the spell save DC; spell attack = the spell
attack; AC = ac.value or any ac.modes value; HP = hp_max; Hit Dice = the current Hit Dice.

Data checks (problems are listed with "!!"):
  - AC: ac.parts (armor, dex_cap, shield, other) add up to ac.value, with the Dex modifier capped
    at dex_cap (0 = heavy armour: Dex doesn't count; no dex_cap = the full modifier)
  - ac.modes: snake_case names, whole numbers
  - HP: the fixed average, or a rolled hp_max inside the range the Hit Dice allow
  - Hit Dice: the dice add up to the character's level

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
           f"Initiative {sgn(ch.initiative)}   Speed {d.get('speed', 30)} ft   AC {d['ac']['value']}"]
    for ab in ABILS:
        out.append(f"  {ABIL_NAMES[ab]:<13} {ch.score[ab]:>2}  mod {sgn(ch.mod[ab]):>3}  save {sgn(ch.save[ab]):>3}{'  (proficient)' if ab in ch.save_prof else ''}")
    profs = [s for s, _ in SKILLS if s.lower() in ch.skill_prof]
    out.append("  Proficient skills: " + ", ".join(f"{s} {sgn(ch.skill_bonus(s))}" for s in profs))
    for e in d.get("extra_skills") or []:
        out.append(f"  Extra skill: {e['name']} {sgn(ch.skill_bonus(e['name']))}")
    out.append(f"  Passive Perception {ch.passive('Perception')}, Insight {ch.passive('Insight')}, Investigation {ch.passive('Investigation')}")
    out += ac_lines(ch)
    out += [f"  !! {p}" for p in check_hp(ch) + check_hit_dice(ch)]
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


# ---------------------------------------------------------------- AC / HP / Hit Dice data checks
AC_PARTS = ("armor", "dex_cap", "shield", "other")


def _bad_parts(parts):
    """Parts that aren't whole numbers (null is allowed: dex_cap null = no cap)."""
    return [k for k, v in parts.items() if v is not None and (isinstance(v, bool) or not isinstance(v, int))]


def ac_from_parts(ch):
    """(AC the parts add up to, Dex added), or None without usable ac.parts."""
    parts = (ch.d.get("ac") or {}).get("parts")
    if not isinstance(parts, dict) or not parts or _bad_parts(parts):
        return None
    cap = parts.get("dex_cap")
    dex = ch.mod.dex if cap is None else (0 if cap == 0 else min(ch.mod.dex, cap))
    return parts.get("armor", 10) + dex + parts.get("shield", 0) + parts.get("other", 0), dex


def check_ac(ch):
    """Problems with ac.parts / ac.modes (empty list: fine)."""
    ac = ch.d.get("ac") or {}
    out = []
    parts = ac.get("parts")
    if parts is not None:
        if not isinstance(parts, dict):
            return ["ac.parts must be a mapping (armor, dex_cap, shield, other)"]
        unknown = sorted(set(parts) - set(AC_PARTS))
        if unknown:
            out.append(f"ac.parts: unknown part(s) {', '.join(unknown)} (allowed: {', '.join(AC_PARTS)})")
        bad = _bad_parts(parts)
        if bad:
            return out + [f"ac.parts: {', '.join(bad)} must be whole numbers"]
        if parts.get("dex_cap") is not None and parts["dex_cap"] < 0:
            out.append("ac.parts.dex_cap can't be negative")
        total, dex = ac_from_parts(ch)
        if total != ac.get("value"):
            out.append(f"ac.parts add up to {total} (armor {parts.get('armor', 10)} + Dex {sgn(dex)} + shield "
                       f"{parts.get('shield', 0)} + other {parts.get('other', 0)}), but ac.value is {ac.get('value')}")
    for k, v in (ac.get("modes") or {}).items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(k)):
            out.append(f"ac.modes: {k!r} must be snake_case (it is a template name: ac_modes.{k})")
        if isinstance(v, bool) or not isinstance(v, int):
            out.append(f"ac.modes.{k} must be a whole number")
    return out


def ac_lines(ch):
    ac = ch.d.get("ac") or {}
    lines = []
    got = ac_from_parts(ch)
    if got:
        p = ac["parts"]
        cap = p.get("dex_cap")
        lines.append(f"  AC {ac.get('value')} = armor {p.get('armor', 10)} + Dex {sgn(got[1])}"
                     f"{' (heavy armour: Dex not added)' if cap == 0 else f' (cap {cap})' if cap is not None else ''}"
                     f" + shield {p.get('shield', 0)} + other {p.get('other', 0)}")
    else:
        lines.append(f"  AC {ac.get('value')} (no ac.parts: not checked)")
    if ac.get("modes"):
        lines.append("  AC modes: " + ", ".join(f"{k} {v}" for k, v in ac["modes"].items()))
    return lines + [f"  !! {p}" for p in check_ac(ch)]


def check_hp(ch):
    """A stated (rolled) hp_max must be possible with the character's Hit Dice."""
    if not ch.d.get("hp_max"):
        return []
    lo, hi = ch.hp_range()
    if not lo <= ch.hp_max <= hi:
        return [f"hp_max {ch.hp_max} is outside what {ch.hit_dice} can roll ({lo}-{hi} with Con {sgn(ch.mod.con)})"]
    return []


def check_hit_dice(ch):
    n = sum(int(m.group(1)) for m in re.finditer(r"(\d+)d\d+", ch.hit_dice))
    return [] if n == ch.level else [f"Hit Dice {ch.hit_dice} add up to {n}, but the character is level {ch.level}"]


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


def _allowed_ac(ch):
    ac = getattr(ch, "d", {}).get("ac") or {}
    return {ac.get("value")} | set(getattr(ch, "ac_modes", {}).values())


def mentions_to_review(ch, text):
    """DC / spell attack / AC / HP / Hit Dice mentions in text that differ from the character's
    current numbers. AC / HP / Hit Dice are only scanned when `ch` has them (a real Character).

    HP: only phrasings that state the HP total ("Hit Points 35", "HP 35", "35 HP max"); most
    "N HP" in the documents are healing amounts. AC: "AC 18", "18 AC", "Armour Class 18", not a
    bonus ("+2 AC"). Hit Dice: "4d8 Hit Dice", "Hit Dice 4d8", "Hit Dice (d8) 4"."""
    pats = [
        (r"\bDC (\d+)", lambda n: ch.dc is None or int(n) == ch.dc, "DC"),
        (r"[Ss]pell attack ([+-]\d+)", lambda n: ch.atk is not None and int(n) == ch.atk, "spell attack"),
    ]
    if hasattr(ch, "d"):
        allowed_ac = _allowed_ac(ch)
        hd = ch.hit_dice
        pats += [
            (r"(?<![+\d])\b(?:AC|Armou?r Class|ARMOU?R CLASS) (\d+)\b", lambda n: int(n) in allowed_ac, "AC"),
            (r"(?<![+\-\d])\b(\d+) AC\b", lambda n: int(n) in allowed_ac, "AC"),
            (r"\b(?:[Hh]it [Pp]oints|HIT POINTS|HP):? (\d+)\b", lambda n: int(n) == ch.hp_max, "HP"),
            (r"\b(\d+) HP (?:max|maximum)\b", lambda n: int(n) == ch.hp_max, "HP"),
            (r"\b(\d+d\d+(?: \+ \d+d\d+)*) Hit Dice\b", lambda v: v == hd, "Hit Dice"),
            (r"\bHit Dice:? (\d+d\d+(?: \+ \d+d\d+)*)", lambda v: v == hd, "Hit Dice"),
            (r"\bHit Dice \((d\d+)\) (\d+)\b", None, "Hit Dice"),
        ]
    hits = []
    for pat, ok, label in pats:
        for m in re.finditer(pat, text):
            if ok is None:                                    # "Hit Dice (d8) 4"
                value = f"{m.group(2)}{m.group(1)}"
                good = value == ch.hit_dice
            else:
                value = m.group(1)
                good = ok(value)
            if not good:
                s = max(0, m.start() - CONTEXT_BEFORE)
                hits.append(Mention(label, value, text[s:m.end() + CONTEXT_AFTER]))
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

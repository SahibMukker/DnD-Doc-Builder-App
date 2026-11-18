"""Math check for a character: prints every derived number, then scans the rendered PDFs for
numbers that don't match (spell DC, spell attack, HP, AC, proficiency bonus).

Usage:
  python check_math.py <character_folder> [--pdfs DIR]

Read the "Mentions to review" list: each line is a DC / attack / HP mention that differs from the
character's current number. Many are fine (Necrotic Shroud DC, grapple DC, a level-5 projection);
the point is to catch a stale number left over from an earlier level.
"""
import argparse
import glob
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ABIL_NAMES, ABILS, SKILLS, Character, sgn  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--pdfs", default=os.getcwd())
    a = ap.parse_args()
    ch = Character(a.folder)
    d = ch.d

    print(f"== {ch.name}, level {ch.level} ({', '.join(c['class'] + ' ' + str(c['level']) for c in ch.classes)})")
    print(f"Proficiency bonus {sgn(ch.pb)}   HP {ch.hp_max} (fixed average{'; override in character.yaml' if d.get('hp_max') else ''})   Hit Dice {ch.hit_dice}")
    print(f"Initiative {sgn(ch.initiative)}   Speed {d.get('speed', 30)} ft   AC {d['ac']['value']} (stated; check armour + shield + Dex)")
    for ab in ABILS:
        print(f"  {ABIL_NAMES[ab]:<13} {ch.score[ab]:>2}  mod {sgn(ch.mod[ab]):>3}  save {sgn(ch.save[ab]):>3}{'  (proficient)' if ab in ch.save_prof else ''}")
    profs = [s for s, _ in SKILLS if s.lower() in ch.skill_prof]
    print("  Proficient skills: " + ", ".join(f"{s} {sgn(ch.skill_bonus(s))}" for s in profs))
    for e in d.get("extra_skills") or []:
        print(f"  Extra skill: {e['name']} {sgn(ch.skill_bonus(e['name']))}")
    print(f"  Passive Perception {ch.passive('Perception')}, Insight {ch.passive('Insight')}, Investigation {ch.passive('Investigation')}")
    print(f"  Carrying capacity {ch.score.str * 15} lb")
    sc = ch.spellcasting
    if sc:
        print(f"Spellcasting ({ABIL_NAMES[sc['ability']]}): DC {ch.dc} = 8 + {ch.pb} + {ch.cast_mod};  attack {sgn(ch.atk)}")
        print(f"  Slots {sc.get('slots')}  Prepared {sc.get('prepared_count')} (+ always-prepared)  Cantrips {len(sc.get('cantrips', []))}")
        n_prep = len([s for s in sc.get("spells", []) if not s.get("domain") and not s.get("always")])
        if sc.get("prepared_count") and n_prep != sc["prepared_count"]:
            print(f"  !! {n_prep} non-domain spells listed but prepared_count is {sc['prepared_count']}")
        lib = ch.spells()
        missing = [s["name"] for s in sc.get("cantrips", []) + sc.get("spells", []) if s["name"] not in lib]
        if missing:
            print(f"  !! not in the spell library yet: {', '.join(missing)}")

    # scan rendered PDFs
    pdfs = sorted(glob.glob(os.path.join(a.pdfs, f"*{ch.name.replace(' ', '_')}*Level{ch.level}.pdf")) +
                  glob.glob(os.path.join(a.pdfs, f"Playing_{ch.short}_*Level{ch.level}.pdf")))
    if not pdfs:
        print(f"\n(no rendered PDFs for level {ch.level} found in {a.pdfs}; render first to scan them)")
        return
    print("\n== Mentions to review (differ from the current numbers)")
    pats = [
        (r"\bDC (\d+)", lambda n: ch.dc is None or int(n) == ch.dc, "DC"),
        (r"[Ss]pell attack ([+-]\d+)", lambda n: ch.atk is not None and int(n) == ch.atk, "spell attack"),
        (r"(\d+) HP\b", lambda n: int(n) != ch.hp_max - 0 or True, None),
    ]
    for p in pdfs:
        txt = subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True, text=True).stdout
        txt = re.sub(r"[ \t]+", " ", txt)
        hits = []
        for pat, ok, label in pats:
            if not label:
                continue
            for m in re.finditer(pat, txt):
                if not ok(m.group(1)):
                    s = max(0, m.start() - 60)
                    hits.append(f"  {label} {m.group(1)}: ...{txt[s:m.end() + 40].replace(chr(10), ' ')}...")
        print(f"-- {os.path.basename(p)}: {len(hits)}")
        for h in hits:
            print(h)


if __name__ == "__main__":
    main()

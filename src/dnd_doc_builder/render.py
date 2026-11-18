"""Build a character's documents.

Usage:
  python render.py <character_folder> [--docs official,v2,guide] [--out DIR]

  official  the official 5E fillable sheet (fill_official.py + official.yaml)
  v2        the readable sheet (the character's v2.py)
  guide     the "Playing <name>" guide (the character's guide.py)

Default: every document whose source file exists in the folder.

v2 play state: if the folder has played_v2.pdf (the player's latest filled-in v2 sheet), or
--carry-from names one, everything they typed or ticked is copied into the new v2 (carry_over.py).
Add --reset-play after a long rest or for a level-up: used slots / HP / death saves / Touch of
Destiny rolls are cleared, money and consumables are kept.
Output names: <Name>_Character_Sheet_Level<N>.pdf, <Name>_Character_Sheet_v2_Level<N>.pdf,
Playing_<Short>_<Subclass>_<Class>_Guide_Level<N>.pdf
"""
import argparse
import os
import runpy
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import Character  # noqa: E402


def names(ch):
    base = ch.name.replace(" ", "_")
    c = ch.classes[0]
    sub = (c.get("subclass") or "").replace(" ", "_")
    return {
        "official": f"{base}_Character_Sheet_Level{ch.level}.pdf",
        "v2": f"{base}_Character_Sheet_v2_Level{ch.level}.pdf",
        "guide": f"Playing_{ch.short}_{sub + '_' if sub else ''}{c['class']}_Guide_Level{ch.level}.pdf",
    }


def run_content(script, ch, out):
    """Run a character's v2.py / guide.py with `ch` and `OUT` defined.
    Guide section modules can be imported by name (e.g. `import cleric`) from library/guide,
    the campaign's library/guide or the character's own library/guide (later wins)."""
    old = sys.path[:]
    sys.path.insert(0, HERE)
    for base in ch.library_folders():
        g = os.path.join(base, "guide")
        if os.path.isdir(g):
            sys.path.insert(0, g)
    sys.path.insert(0, os.path.dirname(script))
    try:
        runpy.run_path(script, init_globals={"ch": ch, "OUT": out}, run_name="__content__")
    finally:
        sys.path[:] = old


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--docs", default="")
    ap.add_argument("--out", default=os.getcwd())
    ap.add_argument("--carry-from", help="the player's filled-in v2 PDF (default: <folder>/played_v2.pdf)")
    ap.add_argument("--reset-play", action="store_true", help="long rest / level-up: clear used resources")
    a = ap.parse_args()
    ch = Character(a.folder)
    os.makedirs(a.out, exist_ok=True)
    nm = names(ch)
    have = {"official": os.path.exists(os.path.join(ch.folder, "official.yaml")),
            "v2": os.path.exists(os.path.join(ch.folder, "v2.py")),
            "guide": os.path.exists(os.path.join(ch.folder, "guide.py"))}
    docs = [d for d in (a.docs.split(",") if a.docs else ["official", "v2", "guide"]) if d]
    for d in docs:
        if not have.get(d):
            print(f"skip {d}: no source file in {ch.folder}")
            continue
        out = os.path.join(a.out, nm[d])
        if d == "official":
            subprocess.run([sys.executable, os.path.join(HERE, "fill_official.py"), ch.folder, "--out", out], check=True)
        else:
            run_content(os.path.join(ch.folder, f"{d}.py"), ch, out)
            print("wrote", out)
            played = a.carry_from or os.path.join(ch.folder, "played_v2.pdf")
            if d == "v2" and os.path.exists(played):
                cmd = [sys.executable, os.path.join(HERE, "carry_over.py"), out, played, "--character", ch.folder]
                if a.reset_play:
                    cmd.append("--reset")
                subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()

"""Write the SRD 5.2.1 rules data from the PDF.

    python -m tools.convert_srd.main [--check]

Writes src/dnd_doc_builder/rules/data/srd-5.2.1/ (canonical YAML, content_yaml.write):
  classes/<id>.yaml, subclasses/<id>.yaml, spells/<id>.yaml, equipment/armour.yaml,
  weapons.yaml, gear.yaml, tools.yaml, packs.yaml, languages/languages.yaml, glossary/<id>.yaml (the
  rules of play, kind `rule`: Phase 3b), and _dataset.yaml's
  converter_commit.
What gets converted is listed below (Phase 2a: Elias's SRD content; 2b: everything).
--check: write nothing; exit 1 if any file would change (the committed data is reproducible).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from dnd_doc_builder.content_yaml import dump, load  # noqa: E402
from dnd_doc_builder.rules.loader import DATA_DIR  # noqa: E402
from tools.convert_srd import classes, spells  # noqa: E402

OUT = DATA_DIR / "srd-5.2.1"
HEADER = ("# SRD 5.2.1 (CC-BY-4.0; attribution in _dataset.yaml). Written by tools/convert_srd from the PDF:\n"
          "# don't edit by hand (fix the converter or its overlay, then rerun it).")

# (chapter heading, first page, last page): the 12 classes and their SRD subclasses
CLASSES = [("Barbarian", 28, 31), ("Bard", 31, 36), ("Cleric", 36, 41), ("Druid", 41, 47), ("Fighter", 47, 49),
           ("Monk", 49, 53), ("Paladin", 53, 57), ("Ranger", 57, 61), ("Rogue", 61, 64), ("Sorcerer", 64, 70),
           ("Warlock", 70, 77), ("Wizard", 77, 83)]
SPELL_COUNT = 339                 # every spell in the Spell Descriptions chapter


def clean(v):
    """Drop values that equal the model defaults the converter spells out (False flags, empty lists)."""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if k in ("concentration", "ritual", "m_consumed", "subclass_feature", "up_to", "or_triggered",
                     "repeatable", "pact_magic") and x is False:
                continue
            out[k] = clean(x)
        return out
    if isinstance(v, list):
        return [clean(x) for x in v]
    return v


def files() -> dict[Path, object]:
    """{path: data} for every file the converter writes (except _dataset.yaml)."""
    from tools.convert_srd import equipment
    out = {}
    eq = equipment.files()
    for fname, entries in eq.items():
        out[OUT / "equipment" / fname] = clean(entries)
    # equipment lines in classes / backgrounds name these items (tools/convert_srd/items.py)
    classes.KNOWN_ITEMS.clear()
    classes.KNOWN_ITEMS.update(e["id"] for entries in eq.values() for e in entries)
    classes.ITEM_GROUPS.clear()
    classes.ITEM_GROUPS.update(equipment.groups())
    converted = []
    for name, first, last in CLASSES:
        cls, subs = classes.convert(name, first, last)
        converted.append((cls, subs))
    lists = {cls["id"]: cls.get("spell_list", {}) for cls, _ in converted}
    for cls, subs in converted:
        for e in [cls] + subs:
            class_lists(e, lists)
        out[OUT / "classes" / f"{cls['id']}.yaml"] = clean(cls)
        for s in subs:
            out[OUT / "subclasses" / f"{s['id']}.yaml"] = clean(s)
    from tools.convert_srd import origins
    for kind, folder, entries in (("background", "backgrounds", origins.backgrounds(equipment.groups())),
                                  ("species", "species", origins.species()), ("feat", "feats", origins.feats()),
                                  ("condition", "conditions", origins.conditions()),
                                  ("rule", "glossary", origins.rules())):
        for e in entries:
            out[OUT / folder / f"{e['id']}.yaml"] = clean(e)
    out[OUT / "languages" / "languages.yaml"] = clean(origins.languages())
    parsed, problems = spells.all_spells()
    if problems or len(parsed) != SPELL_COUNT:
        raise SystemExit(f"{len(parsed)} of {SPELL_COUNT} spells parsed\n" + "\n".join(problems))
    for s in parsed:
        out[OUT / "spells" / f"{s['id']}.yaml"] = clean(s)
    return out


def class_lists(v, lists):
    """`from: class_list:<class>:<level>` in an overlay grant -> that class's spells of that level
    (Paladin's Blessed Warrior: two Cleric cantrips)."""
    if isinstance(v, dict):
        for k, x in list(v.items()):
            if k == "from" and isinstance(x, str) and x.startswith("class_list:"):
                _, cid, lvl = x.split(":")
                v[k] = list(lists[cid][int(lvl)])
            else:
                class_lists(x, lists)
    elif isinstance(v, list):
        for x in v:
            class_lists(x, lists)


def git_commit() -> str:
    """The converter's commit: HEAD, with '-dirty' if tools/convert_srd has uncommitted changes."""
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "tools/convert_srd"], cwd=REPO,
                           capture_output=True, text=True).stdout.strip()
    return head + ("-dirty" if dirty else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if any file would change")
    a = ap.parse_args(argv)
    want = {p: dump(d, HEADER) for p, d in files().items()}
    existing = {p for p in OUT.rglob("*.yaml") if p.name != "_dataset.yaml"}
    changed = [p for p, text in want.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    stale = sorted(existing - set(want))
    if a.check:
        for p in changed:
            print(f"would change: {p.relative_to(REPO)}")
        for p in stale:
            print(f"not written by the converter: {p.relative_to(REPO)}")
        return 1 if changed or stale else 0
    for p, text in want.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        if p in changed:
            p.write_bytes(text.encode("utf-8"))
    for p in stale:
        p.unlink()
    ds_path = OUT / "_dataset.yaml"
    ds_text = ds_path.read_text(encoding="utf-8")
    ds = load(ds_path).data
    recorded = ds.get("converter_commit", "")
    if changed or stale or recorded == "none yet" or recorded.endswith("-dirty"):
        ds["converter_commit"] = git_commit()
        from dnd_doc_builder.content_yaml import header_of
        ds_path.write_bytes(dump(ds, header_of(ds_text)).encode("utf-8"))
    print(f"{len(want)} file(s); {len(changed)} written, {len(stale)} removed; converter {ds['converter_commit']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

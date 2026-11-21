"""Write the SRD 5.2.1 rules data from the PDF.

    python -m tools.convert_srd.main [--check]

Writes src/dnd_doc_builder/rules/data/srd-5.2.1/ (canonical YAML, content_yaml.write):
  classes/<id>.yaml, subclasses/<id>.yaml, spells/<id>.yaml, equipment/armour.yaml,
  weapons.yaml, gear.yaml, tools.yaml, and _dataset.yaml's converter_commit.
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

# Phase 2a: what Elias's documents use.
CLASSES = [("Cleric", 36, 41)]
SPELLS = ["Guidance", "Light", "Mending", "Bless", "Cure Wounds", "Healing Word", "Guiding Bolt", "Shield of Faith",
          "Detect Poison and Disease", "Sanctuary", "Aid", "Lesser Restoration", "Spiritual Weapon", "Prayer of Healing"]


def clean(v):
    """Drop values that equal the model defaults the converter spells out (False flags, empty lists)."""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if k in ("concentration", "ritual", "m_consumed", "subclass_feature") and x is False:
                continue
            out[k] = clean(x)
        return out
    if isinstance(v, list):
        return [clean(x) for x in v]
    return v


def files() -> dict[Path, object]:
    """{path: data} for every file the converter writes (except _dataset.yaml)."""
    out = {}
    for name, first, last in CLASSES:
        cls, subs = classes.convert(name, first, last)
        out[OUT / "classes" / f"{cls['id']}.yaml"] = clean(cls)
        for s in subs:
            out[OUT / "subclasses" / f"{s['id']}.yaml"] = clean(s)
    parsed, problems = spells.all_spells()
    by_name = {s["name"]: s for s in parsed}
    missing = [n for n in SPELLS if n not in by_name]
    if missing:
        raise SystemExit(f"spells not parsed: {missing}\n" + "\n".join(problems))
    for n in SPELLS:
        s = by_name[n]
        out[OUT / "spells" / f"{s['id']}.yaml"] = clean(s)
    try:
        from tools.convert_srd import equipment
    except ImportError:
        equipment = None
    if equipment is not None:
        for fname, entries in equipment.files().items():
            out[OUT / "equipment" / fname] = clean(entries)
    return out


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

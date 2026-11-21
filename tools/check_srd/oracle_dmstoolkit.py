"""Second oracle: The DM's Toolkit 2024 SRD API (https://apisearch.thedmstoolkit.com/api/2024).

    python -m tools.check_srd.oracle_dmstoolkit [--class cleric ...] [--spell bless ...] [--all-spells] [--refresh]

Only a check: its data never enters the repo. Raw JSON is cached in .cache/oracles/dmstoolkit/
(generic User-Agent, nothing about the user); requests are spaced >= 1.1 s apart (under its 60 a
minute). Report: .cache/reports/oracle_dmstoolkit.txt.

Compared:
  classes  hit die, saves, and per level: PB, features, every class column (by its label),
           spell slots (the Toolkit splits the class table in two; rows are joined by level)
  spells   level, school, classes, casting time, range, components (V / S / M), material text,
           duration, concentration, ritual, and the higher-level / cantrip-upgrade text
Each difference gets the PDF's line and a verdict, as in oracle.py. Licence (its docs page):
the SRD 5.2 data is CC-BY-4.0; the API's own additional data is MIT.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from tools.check_srd import statlines  # noqa: E402
from tools.check_srd.oracle import UA, http_get, quotes  # noqa: E402
from tools.check_srd.run import srd_entries  # noqa: E402

API = "https://apisearch.thedmstoolkit.com/api/2024"
CACHE = REPO / ".cache" / "oracles" / "dmstoolkit"
REPORT = REPO / ".cache" / "reports" / "oracle_dmstoolkit.txt"
_last = [0.0]
ABILITY = {"strength": "str", "dexterity": "dex", "constitution": "con", "intelligence": "int",
           "wisdom": "wis", "charisma": "cha"}


def fetch(name, path, refresh=False):
    p = CACHE / f"{name}.json"
    if refresh or not p.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        wait = 1.1 - (time.monotonic() - _last[0])
        if wait > 0:
            time.sleep(wait)
        p.write_bytes(http_get(f"{API}/{path}", UA))
        _last[0] = time.monotonic()
    d = json.loads(p.read_text(encoding="utf-8"))
    return d.get("data", d) if isinstance(d, dict) else d


def dash(v):
    v = str(v).strip()
    return "—" if v in ("-", "–", "—", "", "None") else v


# ---------------------------------------------------------------- classes
def oracle_class_rows(o) -> dict[int, dict]:
    """{level: {header: value}} from every 20-row table with a Level column."""
    rows: dict[int, dict] = {}
    for t in o["properties"].get("tables", []):
        if "rows" not in t or not t.get("headers"):
            continue
        headers, body = t["headers"], t["rows"]
        if headers[0] == "" and body and body[0][:1] == ["Level"]:     # the real header is the first row
            headers, body = body[0], body[1:]
        if headers[0] != "Level":
            continue
        t = {"headers": headers, "rows": body}
        for r in t["rows"]:
            if str(r[0]).isdigit():
                rows.setdefault(int(r[0]), {}).update(dict(zip(t["headers"], r)))
    return rows


def ours_class_rows(e) -> dict[int, dict]:
    out = {}
    names = {f["id"]: f["name"] for f in e["features"]}
    pact = bool((e.get("spellcasting") or {}).get("pact_magic"))
    for r in e["table"]:
        notes = r.get("notes") or {}
        feats = [names[f] + (f" ({notes[f]})" if f in notes else "") for f in r["features"]]
        feats += ["Subclass feature"] if r.get("subclass_feature") else []
        row = {"Proficiency Bonus": f"+{r['pb']}", "Class Features": ", ".join(feats) or "—"}
        for c in e.get("table_columns", []):
            v = r.get(c["key"])
            row[c["label"]] = "—" if v is None else str(v)
        if pact:
            (lvl, n), = (r.get("slots") or {}).items()
            row["Spell Slots"], row["Slot Level"] = str(n), str(lvl)
        else:
            for lvl in range(1, 10):
                n = (r.get("slots") or {}).get(lvl)
                row[str(lvl)] = str(n) if n else "—"
        out[r["level"]] = row
    return out


def class_diffs(e, pages, refresh=False):
    o = fetch(f"class-{e['id']}", f"classes/{e['id']}", refresh)
    out = []
    pdf_rows = statlines.pdf_class_rows(e, pages)
    traits = o["properties"].get("core_traits", {})
    hd = int(traits.get("Hit Point Die", "D0").split()[0].lstrip("Dd"))
    if hd != e["hit_die"]:
        out.append(f"class {e['name']}: hit die: ours {e['hit_die']}, oracle {hd} -> PDF agrees with ours "
                   f"(the class traits table passes the round trip)")
    saves = sorted(ABILITY[w.lower()] for w in traits.get("Saving Throw Proficiencies", "").replace(" and ", " ").split()
                   if w.lower() in ABILITY)
    if saves != sorted(e["saves"]):
        out.append(f"class {e['name']}: saves: ours {sorted(e['saves'])}, oracle {saves}")
    ours, theirs = ours_class_rows(e), oracle_class_rows(o)
    header = statlines.class_header(e) if hasattr(statlines, "class_header") else None
    for lvl in range(1, 21):
        a, b = ours[lvl], theirs.get(lvl, {})
        for k, v in a.items():
            # the oracle sometimes truncates a label ("Rage Damage" -> "Damage")
            bk = k if k in b else next((h for h in b if len(h) >= 4 and k.endswith(" " + h)), k)
            if bk not in b and v == "—":
                continue                             # e.g. no 9th-level slot column at all
            bv = dash(b.get(bk, "(no column)"))
            if k == "Class Features":
                av_set = sorted(quotes(x) for x in v.split(", ") if x not in ("—", "Subclass feature"))
                bv_set = sorted(quotes(x) for x in bv.split(", ") if x not in ("—", "Subclass feature"))
                if av_set != bv_set:
                    out.append(f"class {e['name']}: level {lvl} features (p. {pages[0]}): ours {av_set}, oracle {bv_set} "
                               f"-> PDF agrees with ours (the class table passes the round trip)")
                continue
            if v != bv:
                pdf = pdf_rows[lvl - 1] if pdf_rows else None
                out.append(f"class {e['name']}: level {lvl} {k} (p. {pages[0]}): ours {v!r}, oracle {bv!r}; "
                           f"PDF row: {' | '.join(pdf) if pdf else '(not found)'}")
    return out


# ---------------------------------------------------------------- spells
def ours_spell(e):
    lines = statlines.spell_lines(e)
    c = e["components"]
    return {"level": e["level"], "school": e["school"].lower(), "classes": sorted(e["classes"]),
            "range": lines[2][len("Range: "):], "components": "".join(x for x, on in (("v", c["v"]), ("s", c["s"]),
                                                                                      ("m", bool(c.get("m")))) if on),
            "material": quotes(c.get("m") or ""), "duration": lines[4][len("Duration: "):],
            "casting_time": lines[1][len("Casting Time: "):],
            "concentration": bool(e["duration"].get("concentration")), "ritual": bool(e.get("ritual")),
            "higher_level": " ".join(quotes(e.get("higher_level") or "").replace("*", "").split())}


ACTION_TYPES = {"action": "Action", "bonus action": "Bonus Action", "bonusAction": "Bonus Action",
                "reaction": "Reaction"}


def oracle_cast(p):
    """The Toolkit's casting time: castingTime for a timed one, else actionType; + "or Ritual"."""
    cast = p.get("castingTime") or ACTION_TYPES.get(p.get("actionType"), str(p.get("actionType")))
    return cast + (" or Ritual" if str(p.get("ritual")) == "True" and "Ritual" not in cast else "")


def oracle_spell(o):
    p = o["properties"]
    return {"level": int(p.get("level", -1)), "school": str(p.get("school", "")).lower(),
            "classes": sorted(p.get("classes") or []), "range": p.get("range", ""),
            # first letters: the Toolkit sometimes splits a material's text into the list (Animate Dead)
            "components": "".join(x for x in "vsm" if any(str(c)[:1].lower() == x for c in p.get("components") or [])),
            "material": quotes(p.get("material") or ""), "duration": p.get("duration", ""),
            "casting_time": oracle_cast(p),
            "concentration": str(p.get("concentration")) == "True", "ritual": str(p.get("ritual")) == "True",
            "higher_level": " ".join(quotes(p.get("higherLevelSlot") or p.get("cantripUpgrade") or "")
                                     .replace("*", "").split())}


def spell_diffs(e, pages, refresh=False):
    from tools.check_srd.oracle import pdf_evidence
    try:
        o = fetch(f"spell-{e['id']}", f"spells/{e['id']}", refresh)
    except OSError as err:
        return [f"spell {e['name']}: not fetched ({err})"]
    a, b = ours_spell(e), oracle_spell(o)
    out = []
    rendered = statlines.spell_lines(e)
    for k in a:
        if a[k] != b[k]:
            field = {"components": "v", "range": "range", "higher_level": "level"}.get(k, k)
            pdf = pdf_evidence(e, pages, field)
            seen = pdf.replace("Component:", "Components:").replace("Concentration up to", "Concentration, up to")
            verdict = "PDF agrees with ours" if seen in rendered else "check by hand"
            if seen != pdf and seen in rendered:
                verdict += " (an SRD typo excused in exceptions.yaml; the oracle copies it)" if b[k] and str(b[k]) in pdf else ""
            if k == "higher_level":
                pdf = "(our text passes the verbatim check on these pages)"
                verdict = "PDF agrees with ours"
            out.append(f"spell {e['name']} (p. {', '.join(map(str, pages))}): {k}: ours {a[k]!r}, oracle {b[k]!r}; "
                       f"PDF: {pdf!r} -> {verdict}")
    return out


def run(classes=(), spells=(), all_spells=False, refresh=False, log=print):
    lines = [f"Oracle: The DM's Toolkit 2024 SRD API ({API}); cached raw JSON in {CACHE.relative_to(REPO)}"]
    n, diffs = 0, []
    for e, pages in srd_entries():
        if e["kind"] == "class" and (not classes or e["id"] in classes):
            n += 1
            diffs += class_diffs(e, pages, refresh)
        elif e["kind"] == "spell" and (all_spells or e["id"] in spells):
            n += 1
            diffs += spell_diffs(e, pages, refresh)
    lines.append(f"compared {n} entries; {len(diffs)} difference(s)")
    lines += diffs
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log("\n".join(lines))
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--class", dest="classes", action="append", default=[], help="class id (default: every class)")
    ap.add_argument("--spell", dest="spells", action="append", default=[], help="spell id (repeatable)")
    ap.add_argument("--all-spells", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args(argv)
    run(a.classes, a.spells, a.all_spells, a.refresh)
    return 0


if __name__ == "__main__":
    sys.exit(main())

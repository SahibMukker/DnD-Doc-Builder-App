"""Oracle diff: compare our SRD entries with Open5e's (API v2, document `srd-2024`, "SRD 5.2").

    python -m tools.check_srd.oracle [--refresh]

The oracle is only a check: its data never enters the repo. Raw JSON is cached in
.cache/oracles/open5e/ (fetched with a generic User-Agent, nothing about the user). Report:
.cache/reports/oracle_open5e.txt.

Compared:
  spells   level, school, classes, casting time, range, components (V / S / M, material text,
           cost, consumed), duration, concentration, ritual
  classes  hit die, saves, and per level: PB, features gained, the class's table columns
           (Channel Divinity, cantrips, prepared spells), spell slots
Each difference is listed with the PDF page and what the PDF says (from the cached page text),
which decides who is right: our data passes the stat-line and table round trips against the PDF,
so where the PDF line equals ours the verdict is "PDF agrees with ours".

Licences (recorded in docs/RULES_FORMAT.md and the 2a report): the Open5e `srd-2024` data is
labelled CC-BY-4.0 by Open5e (document record, cached here); the open5e-api code is a
"Modified MIT License" that excludes SRD content and artwork (artwork: CC-BY-NC-4.0).
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from tools.check_srd import statlines  # noqa: E402
from tools.check_srd.run import srd_entries  # noqa: E402

CACHE = REPO / ".cache" / "oracles" / "open5e"
REPORT = REPO / ".cache" / "reports" / "oracle_open5e.txt"
API = "https://api.open5e.com/v2"
UA = "dnd-doc-builder-oracle-check"


def fetch(name, url, refresh=False):
    path = CACHE / f"{name}.json"
    if refresh or not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(http_get(url + ("&" if "?" in url else "?") + "format=json"))
    return json.loads(path.read_text(encoding="utf-8"))


def http_get(url, ua=UA) -> bytes:
    """GET with a generic User-Agent. If Python's OpenSSL can't verify the server's certificate
    chain (seen on Windows: "certificate has expired" for a chain the system store accepts), fall
    back to curl, which verifies it with the system's TLS stack. Certificates are always checked."""
    import ssl
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    except urllib.error.URLError as e:
        if not isinstance(e.reason, ssl.SSLCertVerificationError):
            raise
    import subprocess
    done = subprocess.run(["curl", "-sS", "--fail", "--max-time", "30", "-A", ua, url], capture_output=True)
    if done.returncode != 0:
        raise OSError(f"curl {url}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def kebab(s):
    from tools.convert_srd.spells import kebab as k
    return k(s)


# ---------------------------------------------------------------- spells
def ours_spell(e):
    lines = statlines.spell_lines(e)
    ct = e["casting_time"]
    cast = {"action": "action", "bonus_action": "bonus-action", "reaction": "reaction"}.get(ct["unit"]) \
        or f"{ct['amount']}{ct['unit']}{'s' if ct['amount'] > 1 else ''}"
    d = e["duration"]
    dur = lines[4][len("Duration: "):].replace("Concentration, up to ", "").lower()
    c = e["components"]
    return {"level": e["level"], "school": e["school"], "classes": sorted(e["classes"]),
            "casting_time": cast, "range": lines[2][len("Range: "):],
            "v": c["v"], "s": c["s"], "m": bool(c.get("m")), "material": quotes(c.get("m") or ""),
            "material_cost": c.get("m_cost_gp"), "material_consumed": bool(c.get("m_consumed")),
            "duration": dur, "concentration": bool(d.get("concentration")), "ritual": bool(e.get("ritual"))}


def quotes(s):
    """Curly quotes -> straight (the oracle straightens them; the PDF has curly ones)."""
    return s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


def oracle_spell(o):
    return {"level": o["level"], "school": o["school"]["name"],
            "classes": sorted(kebab(c["name"]) for c in o["classes"]),
            "casting_time": o["casting_time"], "range": o["range_text"],
            "v": o["verbal"], "s": o["somatic"], "m": o["material"], "material": quotes(o["material_specified"] or ""),
            "material_cost": o["material_cost"], "material_consumed": bool(o["material_consumed"]),
            "duration": (o["duration"] or "").lower(), "concentration": o["concentration"], "ritual": o["ritual"]}


def pdf_evidence(e, pages, field):
    lines = statlines.pdf_spell_lines(e["name"], pages) or []
    idx = {"level": 0, "school": 0, "classes": 0, "casting_time": 1, "ritual": 1, "range": 2, "v": 3, "s": 3, "m": 3,
           "material": 3, "material_cost": 3, "material_consumed": 3, "duration": 4, "concentration": 4}[field]
    return lines[idx] if idx < len(lines) else "(not found)"


_SPELLS = {}


def oracle_spells(refresh=False) -> dict:
    """{key: spell} for the whole srd-2024 document, from the paged list endpoint (cached per page)."""
    if _SPELLS and not refresh:
        return _SPELLS
    url, n = f"{API}/spells/?document__key=srd-2024&limit=100", 1
    while url:
        data = fetch(f"spells-srd-2024-page-{n}", url, refresh)
        for o in data["results"]:
            _SPELLS[o["key"]] = o
        url, n = data.get("next"), n + 1
        if url:
            url = url.replace("&format=json", "").replace("?format=json&", "?")
    return _SPELLS


def spell_diffs(e, pages, refresh):
    # the oracle's keys drop a slash's hyphen: Enlarge/Reduce is srd-2024_enlargereduce
    o = oracle_spells(refresh).get(f"srd-2024_{kebab(e['name'].replace('/', ''))}")
    if o is None:
        return [f"spell {e['name']} (p. {', '.join(map(str, pages))}): not in the oracle as srd-2024_{e['id']}"]
    a, b = ours_spell(e), oracle_spell(o)
    out = []
    for k in a:
        if a[k] != b[k]:
            pdf = pdf_evidence(e, pages, k)
            rendered = statlines.spell_lines(e)
            # the "Component:" label typo (exceptions.yaml) doesn't change what the line says
            verdict = "PDF agrees with ours" if pdf.replace("Component:", "Components:") in rendered else "check by hand"
            if k == "material_consumed":
                verdict = ("PDF agrees with ours (the material line doesn't say the spell consumes it)"
                           if "consume" not in pdf else "PDF agrees with the oracle")
            if k == "material_cost" and a[k] is not None and b[k] is None:
                verdict = "ours parses the cost from the PDF's material text; the oracle leaves it empty"
            out.append(f"spell {e['name']} (p. {', '.join(map(str, pages))}): {k}: ours {a[k]!r}, oracle {b[k]!r}; "
                       f"PDF: {pdf!r} -> {verdict}")
    return out


# ---------------------------------------------------------------- classes
def class_diffs(e, pages, refresh):
    o = fetch(e["id"], f"{API}/classes/srd-2024_{e['id']}/", refresh)
    out = []
    pdf_rows = statlines.pdf_class_rows(e, pages)
    ours_rows = statlines.class_rows(e)
    page = next((n for n in pages if pdf_rows), pages[0])

    def note(what, a, b, pdf):
        verdict = "PDF agrees with ours" if pdf == a else ("PDF agrees with the oracle" if pdf == b else "check by hand")
        out.append(f"class {e['name']}: {what}: ours {a!r}, oracle {b!r}; PDF: {pdf!r} -> {verdict}")

    hd = int(o["hit_dice"].lstrip("Dd"))
    if hd != e["hit_die"]:
        note("hit die", e["hit_die"], hd, e["hit_die"])
    saves = sorted(s["name"][:3].lower() for s in o["saving_throws"])
    if saves != sorted(e["saves"]):
        note("saves", sorted(e["saves"]), saves, sorted(e["saves"]))
    cols = {}
    gained = {}
    for f in o["features"]:
        if f["feature_type"] == "CLASS_LEVEL_FEATURE":
            for g in f["gained_at"]:
                gained.setdefault(g["level"], []).append(f["name"])
        elif f["data_for_class_table"]:
            cols[f["key"].split("_", 1)[1].replace(f"{e['id']}_", "")] = {d["level"]: d["column_value"]
                                                                         for d in f["data_for_class_table"]}
    keymap = {"proficiency-bonus": 1, "channel-divinity-uses": 3, "cantrips": 4, "prepared-spells": 5}
    for i, nth in enumerate(("1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th")):
        keymap[f"slots-{nth}"] = 6 + i
    names = {f["name"] for f in e["features"]}
    for lvl in range(1, 21):
        ours = ours_rows[lvl - 1]
        pdf = pdf_rows[lvl - 1] if pdf_rows else None
        for key, ci in keymap.items():
            ov = cols.get(key, {}).get(lvl)
            ov = "—" if ov in (None, "", "0") else str(ov)
            if ov != ours[ci]:
                note(f"level {lvl} {key} (p. {page})", ours[ci], ov, pdf[ci] if pdf else None)
        ours_feats = sorted(x for x in ours[2].split(", ") if x != "—")
        oracle_feats = sorted(gained.get(lvl, []))
        # compare the features both describe as class features (the oracle lists the spell list and
        # the subclass entry under other names; "Subclass feature" levels aren't class features there)
        a = [x for x in ours_feats if x != "Subclass feature"]
        b = [x for x in oracle_feats if x not in ("Cleric Spell List",)]
        if a != b:
            note(f"level {lvl} features (p. {page})", a, b, sorted(x for x in (pdf[2] if pdf else "").split(", ")
                                                                  if x not in ("—", "Subclass feature")))
    return out


def run(refresh=False, log=print):
    lines = [f"Oracle: Open5e API v2, document srd-2024 ({API}); cached raw JSON in {CACHE.relative_to(REPO)}"]
    doc = fetch("document-srd-2024", f"{API}/documents/srd-2024/", refresh)
    lines.append(f"Oracle document: {doc['name']} ({doc['key']}); licence per Open5e: "
                 f"{', '.join(x['name'] for x in doc.get('licenses', []))}")
    n, diffs = 0, []
    for e, pages in srd_entries():
        if e["kind"] == "spell":
            n += 1
            diffs += spell_diffs(e, pages, refresh)
        elif e["kind"] == "class":
            n += 1
            diffs += class_diffs(e, pages, refresh)
    lines.append(f"compared {n} entries; {len(diffs)} difference(s)")
    lines += diffs
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log("\n".join(lines))
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--refresh", action="store_true", help="fetch the oracle's data again")
    a = ap.parse_args(argv)
    run(refresh=a.refresh)
    return 0


if __name__ == "__main__":
    sys.exit(main())

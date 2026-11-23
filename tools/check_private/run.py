"""Check the private phb-2024 stubs' structured fields against the 2024 Player's Handbook PDF.

    python -m tools.check_private.run [--resources DIR] [--write]

Local only (needs dnd-app-resources/private/books/ and private/rules/); nothing here is
committed. Steps:
  1. record the PDF's sha256 and page count in private/rules/phb-2024/_dataset.yaml (private);
  2. extract its pages' lines into .cache/private-books/phb-2024/ (tools/check_private/extract.py);
  3. for each phb-2024 stub, find its entry in the book (a heading line close to the name, then
     the lines its kind always has), read the structured fields only, and compare them:
       spell       level, school, classes, casting time, range, components, duration,
                   concentration, ritual
       species     creature type, size, speed, darkvision, resistances
       background  ability scores, feat, skills, tool, equipment
       feat        category, prerequisite, repeatable
  4. --write: a stub whose fields all match gets `verified: book` and `page:` (the PDF page index).
The report (.cache/reports/check_private.txt) lists each difference as field, our value, the
book's value and the page: structured values only, never the book's wording.
The copy's text layer is OCR-like: values go through a few fixes (I / l -> 1, O -> 0 in numbers,
a dropped leading "I" in "nstantaneous") and are matched to the rules' vocabulary (abilities,
skills, item and feat names) before they are compared. Where the text layer itself is misread,
a field read by eye on the page image can be confirmed in private/rules/phb-2024/_confirmed.yaml
(entry, field, our value, page, how); the report lists it as "confirmed by eye", not as a match.
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from dnd_doc_builder.content_yaml import dump, header_of, load  # noqa: E402
from tools.check_private import extract  # noqa: E402

REPORT = REPO / ".cache" / "reports" / "check_private.txt"
SOURCE = "phb-2024"
ABILITIES = {"strength": "str", "dexterity": "dex", "constitution": "con", "intelligence": "int",
             "wisdom": "wis", "charisma": "cha"}
SCHOOLS = ("Abjuration", "Conjuration", "Divination", "Enchantment", "Evocation", "Illusion", "Necromancy",
           "Transmutation")


# ---------------------------------------------------------------- OCR-tolerant reading
def ocr_number(s: str) -> str:
    """Digits misread as letters in a number: 'l0' -> '10', 'I' -> '1', '2O' -> '20'."""
    return re.sub(r"(?<![A-Za-z])[IlO0-9]+(?![A-Za-z])",
                  lambda m: m.group(0).replace("I", "1").replace("l", "1").replace("O", "0"), s)


def norm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'")
    s = re.sub(r"\bnstantaneous\b", "Instantaneous", s)
    s = re.sub(r":(?=\S)", ": ", s)
    return " ".join(ocr_number(s).split())


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def heading_score(heading: str, name: str) -> float:
    """How likely an OCR'd small-capital heading is `name`: the OCR keeps the first letter and
    roughly the length ("HnerBn" for Healer, "Lucrv" for Lucky), not the other letters."""
    h = re.sub(r"[^A-Za-z]", "", heading).lower()
    n = re.sub(r"[^A-Za-z]", "", name).lower()
    if not h or not n:
        return 0.0
    first = 1.0 if h[0] == n[0] else 0.0
    length = 1.0 - min(1.0, abs(len(h) - len(n)) / len(n))
    return 0.4 * first + 0.3 * length + 0.3 * difflib.SequenceMatcher(None, h, n).ratio()


def canon(value: str, vocab: dict[str, str], cutoff=0.75):
    """An OCR'd value -> the closest vocabulary entry's key (spaces and case ignored), else the value."""
    k = re.sub(r"[^a-z0-9]", "", value.lower())
    hit = difflib.get_close_matches(k, list(vocab), n=1, cutoff=cutoff)
    return vocab[hit[0]] if hit else value.strip()


def vocab(names) -> dict[str, str]:
    """{normalised name: id} for canon()."""
    return {re.sub(r"[^a-z0-9]", "", n.lower()): i for n, i in names}


def labelled(lines, i, labels, stop=None):
    """{label: value} for the "Label: value" lines from line i (wrapped values joined), and the
    index after them. Labels match loosely (OCR: 'Component V' for 'Components: V')."""
    out, last, x0 = {}, None, None
    while i < len(lines):
        t = norm(lines[i]["text"])
        # a label, its colon optional, maybe one stray OCR character ("Proficiencyz")
        hit = next((lb for lb in labels if re.match(rf"^{lb}s?\S?\s", t + " ", re.I)), None)
        if hit:
            last, x0, size = hit, lines[i].get("x0"), lines[i]["size"]
            out[hit] = re.sub(rf"^{hit}s?\S?\s*", "", t, flags=re.I)
        elif last and not (stop and stop(lines[i])) and lines[i]["size"] < 12 and (
                out[last].endswith(("-", ",", "(")) or t[:1].islower() or t.startswith("(")
                or out[last].count("(") > out[last].count(")")
                or (x0 is not None and lines[i].get("x0", 0) > x0 + 4 and abs(lines[i]["size"] - size) <= 0.6)):
            # (an indented line in the stat lines' size: a wrapped value; body text is larger)
            prev = out[last]
            out[last] = prev[:-1] + t if prev.endswith("-") else f"{prev} {t}"
        else:
            break
        i += 1
    return out, i


def heading_text(lines, i):
    """The heading at line i, with a short line just above it joined ("'W'en" + "Cesrnn")."""
    t = lines[i]["text"].strip()
    if i and lines[i - 1]["col"] == lines[i]["col"] and 0 < lines[i]["top"] - lines[i - 1]["top"] < 8 \
            and len(lines[i - 1]["text"]) <= 6:
        t = f"{lines[i - 1]['text'].strip()} {t}"
    return t


def find(book, name, check, pages=None):
    """(page, line index) of the heading most likely to be `name` (heading_score) for which
    check(lines, i) holds (the lines after it look like that kind's entry), within `pages`."""
    best = None
    for n, lines in book.items():
        if pages and n not in pages:
            continue
        for i, ln in enumerate(lines):
            if ln["size"] < 11.5 or not check(lines, i):
                continue
            r = heading_score(heading_text(lines, i), name)
            if best is None or r > best[0]:
                best = (r, n, i)
    return (best[1], best[2]) if best and best[0] >= 0.55 else (None, None)


# ---------------------------------------------------------------- per kind
LEVEL_RE = re.compile(r"^(?:Level (\d) (\w+)|(\w+) Cantrip) \((.+)\)$")


def spell_check(lines, i):
    nxt = " ".join(norm(l["text"]) for l in lines[i + 1:i + 4])
    return bool(re.search(r"(Cantrip|Level \d)", nxt)) and "Casting Time" in nxt


def read_spell(lines, i):
    j, level_line = i + 1, ""
    while j < len(lines) and not norm(lines[j]["text"]).startswith("Casting"):
        level_line = f"{level_line} {norm(lines[j]['text'])}".strip()
        j += 1
    m = LEVEL_RE.match(level_line)
    stats, _ = labelled(lines, j, ["Casting Time", "Range", "Component", "Duration"])
    if not m:
        return {"level line": level_line}
    level = int(m.group(1)) if m.group(1) else 0
    school = (m.group(2) or m.group(3)).capitalize()
    classes = sorted(c.strip().lower() for c in m.group(4).split(","))
    cast = stats.get("Casting Time", "")
    dur = stats.get("Duration", "")
    comps = stats.get("Component", "")
    return {"level": level, "school": school, "classes": classes,
            "casting_time": cast.replace(" or Ritual", ""), "ritual": cast.endswith("or Ritual"),
            "range": stats.get("Range", ""),
            "components": "".join(x for x in "VSM" if re.search(rf"\b{x}\b", comps.split("(")[0])),
            "duration": dur.replace("Concentration, up to ", "").replace("Concentration up to ", ""),
            "concentration": dur.startswith("Concentration")}


def ours_spell(e):
    sys.path.insert(0, str(REPO))
    from tools.check_srd.statlines import spell_lines
    lines = spell_lines(e)
    c = e["components"]
    return {"level": e["level"], "school": e["school"], "classes": sorted(e["classes"]),
            "casting_time": lines[1][len("Casting Time: "):].replace(" or Ritual", ""), "ritual": bool(e.get("ritual")),
            "range": lines[2][len("Range: "):],
            "components": "".join(x for x, on in (("V", c["v"]), ("S", c["s"]), ("M", bool(c.get("m")))) if on),
            "duration": lines[4][len("Duration: "):].replace("Concentration, up to ", ""),
            "concentration": bool(e["duration"].get("concentration"))}


FEAT_LINE = re.compile(r"^(Origin|General|Fighting ?Style|Epic ?Boon) ?Feat")


def feat_check(lines, i):
    return i + 1 < len(lines) and FEAT_LINE.match(norm(lines[i + 1]["text"]))


def read_feat(lines, i):
    line, j = "", i + 1
    while j < len(lines):
        line = f"{line} {norm(lines[j]['text'])}".strip()
        j += 1
        if line.count("(") <= line.count(")"):
            break
    m = re.match(r"^(Origin|General|Fighting ?Style|Epic ?Boon) ?Feat(?: \(Prerequisite: (.+)\))?", line)
    body = []
    while j < len(lines) and lines[j]["size"] < 11.5:
        body.append(norm(lines[j]["text"]))
        j += 1
    prereq = re.sub(r"(\d)\*", r"\1+", m.group(2)).replace(";", ",") if m and m.group(2) else None
    return {"category": {"Origin": "origin", "General": "general", "FightingStyle": "fighting_style",
                         "EpicBoon": "epic_boon"}[m.group(1).replace(" ", "")] if m else line,
            "prerequisite": prereq,
            "repeatable": any(t.startswith("Repeatable.") for t in body)}


def ours_feat(e):
    return {"category": e["category"], "prerequisite": e.get("prerequisite"), "repeatable": bool(e.get("repeatable"))}


def species_check(lines, i):
    return any(norm(l["text"]).startswith("Creature Type") for l in lines[i + 1:i + 3])


def species_named(book, name):
    """A species heading is OCR'd beyond recognition ("Aaslrraen Tnerrs" = "<Name> Traits"); the
    entry is the "Creature Type:" line whose page mentions the species by name the most."""
    best = None
    for n, lines in book.items():
        for i, ln in enumerate(lines):
            if norm(ln["text"]).startswith("Creature Type"):
                hits = sum(name.lower() in norm(l["text"]).lower() for l in lines)
                if hits and (best is None or hits > best[0]):
                    best = (hits, n, i - 1)
    return (best[1], best[2]) if best else (None, None)


def read_species(lines, i):
    stats, j = labelled(lines, i + 1, ["Creature Type", "Size", "Speed"])
    stats["Creature Type"] = canon(stats.get("Creature Type", ""), {"humanoid": "Humanoid"})
    sizes = re.findall(r"\b(Tiny|Small|Medium|Large)\b", stats.get("Size", ""))
    speed = re.search(r"(\d+) feet", stats.get("Speed", ""))
    rest = re.sub(r"(\w)- (\w)", r"\1\2", " ".join(norm(l["text"]) for l in lines[j:j + 80]))
    dark = re.search(r"Darkvision with a range of (\d+) feet", rest)
    res = re.search(r"Resistance to (\w+) damage and (\w+) damage", rest)
    return {"creature_type": stats.get("Creature Type"), "size": sizes,
            "speed": int(speed.group(1)) if speed else None,
            "darkvision": int(dark.group(1)) if dark else None,
            "resistances": sorted(res.groups()) if res else None}


def ours_species(e):
    traits = e.get("traits", [])
    res = [r for t in traits for r in ((t.get("grants") or {}).get("resistances") or [])]
    dark = next(((t.get("grants") or {}).get("senses", {}).get("darkvision") for t in traits
                 if (t.get("grants") or {}).get("senses")), None)
    return {"creature_type": e.get("creature_type", "Humanoid"), "size": e["size"], "speed": e["speed"],
            "darkvision": dark, "resistances": sorted(res) or None}


def background_check(lines, i):
    return any(norm(l["text"]).startswith("Ability Scores") for l in lines[i + 1:i + 3])


VOCAB = {}


def read_background(lines, i):
    rest = lines[:i + 1] + [{**l, "text": re.sub(r"\s+I$", "", l["text"])} for l in lines[i + 1:] if l["size"] > 5]
    stats, _ = labelled(rest, i + 1,
                        ["Ability Scores", "Feat", "Skill Proficiencies", "Tool Proficiency", "Equipment"])
    feat = re.sub(r"\s*\(see .+\)$", "", stats.get("Feat", ""))
    abil = vocab((n.capitalize(), k) for n, k in ABILITIES.items())
    return {"abilities": [canon(a, abil) for a in stats.get("Ability Scores", "").split(",")],
            "feat": canon(feat, VOCAB["feat"]),
            "skills": sorted(canon(s, VOCAB["skill"]) for s in re.split(r" and |, ", stats.get("Skill Proficiencies", ""))),
            "tool": canon(stats.get("Tool Proficiency", ""), VOCAB["item"]),
            "equipment": _equipment_ids(stats.get("Equipment", ""))}


def _equipment_ids(text):
    """[(option letter, sorted item keys)]: each item matched to an item name (count / note
    dropped), and "N GP"."""
    from tools.convert_srd.items import split_items
    out = []
    for m in re.finditer(r"\(([A-Z])\) (.+?)(?:;\s*or |$)", text):
        keys = []
        for x in split_items(m.group(2)):
            x = re.sub(r"\s*\(.+?\)", "", x).strip()
            gm = re.fullmatch(r"(\d+) GP", ocr_number(x))
            if gm:
                keys.append(f"{gm.group(1)}-gp")
                continue
            x = re.sub(r"^\d+ ", "", x)
            k = canon(x, VOCAB["item"])
            if k not in VOCAB["item"].values():
                # a comma lost in the OCR ("Quarterstafl Herbalism Kit"): two items that both match
                words = x.split()
                for cut in range(1, len(words)):
                    a, b = canon(" ".join(words[:cut]), VOCAB["item"]), canon(" ".join(words[cut:]), VOCAB["item"])
                    if a in VOCAB["item"].values() and b in VOCAB["item"].values():
                        keys += [a, b]
                        break
                else:
                    keys.append(k)
                continue
            keys.append(k)
        out.append((m.group(1), sorted(keys)))
    return out


def ours_background(e, names):
    prof = e["grants"]["proficiencies"]
    eq = []
    for o in e["equipment"]:
        items = [r if isinstance(r, str) else r["id"] for r in o.get("items", [])]
        if o.get("gp"):
            items.append(f"{o['gp']}-gp")
        eq.append((o["id"], sorted(items)))
    return {"abilities": e["abilities"], "feat": e["feat"], "skills": sorted(prof["skills"]),
            "tool": prof["tools"][0] if isinstance(prof["tools"][0], str) else str(prof["tools"][0]),
            "equipment": eq}


KINDS = {"spell": (spell_check, read_spell), "feat": (feat_check, read_feat),
         "species": (species_check, read_species), "background": (background_check, read_background)}


def compare(e, book, names):
    check, read = KINDS[e["kind"]]
    # a memory stub cites the printed page (PDF index = page + 3); a checked one the PDF index
    base = e["page"] + (0 if e.get("verified") == "book" else 3)
    near = set(range(base - 4, base + 5))
    if e["kind"] == "species":
        page, i = species_named(book, e["name"])
    else:
        page, i = find(book, e["name"], check, near)
    if page is None:
        return None, [("entry", e["name"], "(not found in the book)")]
    theirs = read(book[page], i)
    ours = {"spell": ours_spell, "feat": ours_feat, "species": ours_species}.get(e["kind"])
    ours = ours(e) if ours else ours_background(e, names)
    diffs = [(k, ours[k], theirs.get(k)) for k in ours if ours[k] != theirs.get(k)]
    return page, diffs


def run(resources: Path, write=False, log=print) -> int:
    pdf = extract.book_pdf(resources)
    stubs_dir = resources / "private" / "rules" / SOURCE
    if pdf is None or not stubs_dir.is_dir():
        log("no 2024 Player's Handbook in private/books/ or no private/rules/phb-2024/: nothing to check")
        return 0
    extract.extract(pdf, SOURCE, log)
    meta = extract.meta(SOURCE)
    ds_path = stubs_dir / "_dataset.yaml"
    ds = {"source": SOURCE, "pdf": pdf.name, "pdf_sha256": meta["sha256"], "pdf_pages": meta["pages"],
          "page_basis": "pdf_index", "page_offset": 3,
          "note": "private: never committed. page_offset: printed page = PDF index - 3 (the footers)."}
    ds_path.write_bytes(dump(ds, "# The 2024 Player's Handbook copy the phb-2024 stubs are checked against (tools/check_private).")
                        .encode("utf-8"))
    book = extract.pages(SOURCE)
    from dnd_doc_builder.rules.loader import load_rules
    rules = load_rules(strict=False)
    names = {k[1]: x.entry.name for k, x in rules.entries.items() if k[0] in ("weapon", "armour", "gear", "tool", "pack")}

    def natural(n):
        if ", " in n:
            a, b = n.split(", ", 1)
            return f"{b} {a}"
        return n
    VOCAB["item"] = vocab((natural(n), i) for i, n in names.items())
    VOCAB["skill"] = vocab((n, n.lower().replace(" ", "-")) for n in (
        "Acrobatics", "Animal Handling", "Arcana", "Athletics", "Deception", "History", "Insight", "Intimidation",
        "Investigation", "Medicine", "Nature", "Perception", "Performance", "Persuasion", "Religion",
        "Sleight of Hand", "Stealth", "Survival"))
    priv = load_rules(private=[stubs_dir.parent], strict=False)
    VOCAB["feat"] = vocab((x.entry.name, k[1]) for k, x in priv.entries.items() if k[0] == "feat")
    lines = [f"check_private: {pdf.name} ({meta['pages']} pages, sha256 {meta['sha256'][:12]}...)"]
    conf_path = stubs_dir / "_confirmed.yaml"
    confirmed = {}
    if conf_path.exists():
        for c in load(conf_path).data or []:
            confirmed[(c["entry"], c["field"], str(c["value"]))] = c
    failed = 0
    for path in sorted(stubs_dir.rglob("*.yaml")):
        if path.name.startswith("_"):
            continue
        text = path.read_text(encoding="utf-8")
        e = load(path).data
        if e["kind"] not in KINDS:
            lines.append(f"{e['kind']} {e['id']}: kind not checked")
            continue
        page, diffs = compare(e, book, names)
        eyed = [d for d in diffs if (f"{e['kind']}:{e['id']}", d[0], str(d[1])) in confirmed]
        diffs = [d for d in diffs if d not in eyed]
        for field, ours, _ in eyed:
            c = confirmed[(f"{e['kind']}:{e['id']}", field, str(ours))]
            lines.append(f"{e['kind']} {e['id']}: {field} confirmed by eye on PDF p. {c['page']} ({c['how']})")
        if not diffs:
            lines.append(f"{e['kind']} {e['id']}: every field matches (PDF p. {page}) -> verified: book")
            if write:
                e = {**e, "page": page, "verified": "book"}
                path.write_bytes(dump(e, header_of(text)).encode("utf-8"))
        else:
            failed += 1
            lines.append(f"{e['kind']} {e['id']} (PDF p. {page}): {len(diffs)} difference(s); stays verified: {e['verified']}")
            for field, ours, theirs in diffs:
                lines.append(f"    {field}: ours {ours!r}, book {theirs!r}")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log("\n".join(lines))
    return failed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--resources", default=str(REPO.parent / "dnd-app-resources"))
    ap.add_argument("--write", action="store_true", help="set verified: book and the page where every field matches")
    a = ap.parse_args(argv)
    run(Path(a.resources), a.write)
    return 0


if __name__ == "__main__":
    sys.exit(main())

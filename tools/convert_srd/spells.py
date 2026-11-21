"""Spells: the "Spell Descriptions" chapter -> spell entries.

A spell starts at a 12 pt Gill Sans SemiBold heading followed by an italic level line
("Level 1 Enchantment (Cleric, Paladin)" / "Divination Cantrip (Cleric, Druid)", possibly wrapped),
then the four stat lines (Casting Time, Range, Components, Duration; a value may wrap), then the
body: paragraphs and tables until the next spell. The "Using a Higher-Level Spell Slot." /
"Cantrip Upgrade." paragraph becomes `higher_level` (without its run-in label).
"""
from __future__ import annotations

import re

from . import stream
from .stream import Line

CHAPTER_START = 107          # "Spell Descriptions"
LABELS = ("Casting Time:", "Range:", "Components:", "Component:", "Duration:")
HIGHER = ("Using a Higher-Level Spell Slot.", "Cantrip Upgrade.")
LEVEL_RE = re.compile(r"^Level (\d) (\w+) \((.+)\)$")
CANTRIP_RE = re.compile(r"^(\w+) Cantrip \((.+)\)$")


class SpellError(ValueError):
    pass


def kebab(name: str) -> str:
    s = name.lower().replace("’", "").replace("'", "").replace("/", " ")
    return "-".join(re.findall(r"[a-z0-9]+", s))


def chapter_lines(end_page=None) -> list[Line]:
    """Lines from "Spell Descriptions" to the next chapter heading (18 pt or larger)."""
    out = []
    n = CHAPTER_START
    started = False
    while True:
        try:
            page_lines = stream.lines([n])
        except (IndexError, FileNotFoundError):
            break
        for ln in page_lines:
            if ln.heading() and ln.size >= 17.5:
                if started:
                    return out
                if ln.text.strip() == "Spell Descriptions":
                    started = True
                    continue
            if started:
                out.append(ln)
        n += 1
        if end_page and n > end_page:
            break
    return out


def is_heading(lines, i):
    ln = lines[i]
    return (ln.heading(12) and i + 1 < len(lines) and lines[i + 1].font.startswith("Cambria-Italic")
            and (LEVEL_RE.match(lines[i + 1].text.strip()) or CANTRIP_RE.match(lines[i + 1].text.strip())
                 or lines[i + 1].text.strip().startswith(("Level ",)) or " Cantrip (" in lines[i + 1].text))


def split(lines) -> list[list[Line]]:
    starts = [i for i in range(len(lines)) if is_heading(lines, i)]
    return [lines[a:b] for a, b in zip(starts, starts[1:] + [len(lines)])]


def parse_casting_time(v):
    ritual = v.endswith(" or Ritual")
    if ritual:
        v = v[: -len(" or Ritual")]
    # two casting times, each with its use: "Action (Overgrowth) or 8 hours (Enrichment)"
    m = re.fullmatch(r"(.+?) \((\w+)\) or (.+?) \((\w+)\)", v)
    if m:
        first, _ = parse_casting_time(m.group(1))
        second, _ = parse_casting_time(m.group(3))
        first["label"], second["label"] = m.group(2), m.group(4)
        first["alternative"] = second
        return first, ritual
    if v == "Action":
        ct = {"unit": "action"}
    elif v == "Bonus Action":
        ct = {"unit": "bonus_action"}
    elif v.startswith("Bonus Action, "):
        ct = {"unit": "bonus_action", "trigger": v[len("Bonus Action, "):]}
    elif v.startswith("Reaction"):
        ct = {"unit": "reaction"}
        rest = v[len("Reaction"):]
        if rest:
            if not rest.startswith(", "):
                raise SpellError(f"casting time {v!r}")
            ct["trigger"] = rest[2:]
    else:
        m = re.fullmatch(r"(\d+) (minute|hour)s?", v)
        if not m:
            raise SpellError(f"casting time {v!r}")
        ct = {"unit": m.group(2), "amount": int(m.group(1))}
    return ct, ritual


def parse_range(v):
    m = re.fullmatch(r"([\d,]+) (feet|foot|miles?)", v)
    if m:
        n = int(m.group(1).replace(",", ""))
        return {"kind": "distance", "feet": n} if m.group(2) in ("feet", "foot") else {"kind": "distance", "miles": n}
    m = re.fullmatch(r"Self \((\d+)-foot (\w+)\)", v)
    if m:
        return {"kind": "self", "area": {"shape": m.group(2).lower(), "size_ft": int(m.group(1))}}
    kinds = {"Self": "self", "Touch": "touch", "Sight": "sight", "Unlimited": "unlimited", "Special": "special"}
    if v in kinds:
        return {"kind": kinds[v]}
    raise SpellError(f"range {v!r}")


def parse_components(v):
    m = re.fullmatch(r"((?:[VSM](?:, )?)+?)(?: \((.+)\))?", v)
    if not m:
        raise SpellError(f"components {v!r}")
    letters = [x.strip() for x in m.group(1).split(",")]
    out = {"v": "V" in letters, "s": "S" in letters}
    if "M" in letters:
        if not m.group(2):
            raise SpellError(f"components {v!r}: M without its material")
        out["m"] = m.group(2)
        cost = re.search(r"worth ([\d,]+)\+? GP", m.group(2))
        if cost:
            out["m_cost_gp"] = int(cost.group(1).replace(",", ""))
        if "consumes" in m.group(2):
            out["m_consumed"] = True
    return out


def parse_duration(v):
    """'Concentration, up to 1 minute' / 'Up to 8 hours' (no concentration: up_to) / '1 hour' /
    'Until dispelled or triggered' / ... The PDF's 'Concentration up to 10 minutes' (no comma,
    Protection from Evil and Good) reads as concentration; the round trip excuses the comma
    (tools/check_srd/exceptions.yaml)."""
    m = re.fullmatch(r"(Concentration,? up to |Up to )?(\d+) (round|minute|hour|day)s?", v)
    if m:
        d = {"kind": "timed", "amount": int(m.group(2)), "unit": m.group(3),
             "concentration": bool(m.group(1)) and m.group(1).startswith("Concentration")}
        if m.group(1) == "Up to ":
            d["up_to"] = True
        return d
    kinds = {"Instantaneous": "instantaneous", "Until dispelled": "until_dispelled", "Special": "special"}
    if v in kinds:
        return {"kind": kinds[v]}
    if v == "Until dispelled or triggered":
        return {"kind": "until_dispelled", "or_triggered": True}
    raise SpellError(f"duration {v!r}")


def join_wrapped(left: str, right: str) -> str:
    """A stat value wrapped onto the next line: 'immedi-' + 'ately' -> 'immediately' (the
    stream's end-of-line hyphen rule); otherwise joined with a space."""
    if left.endswith("-") and left[-2:-1].isalpha() and right[:1].isalpha():
        return stream.join_hyphen(left, right)
    return f"{left} {right}"


def body_blocks(lines) -> list:
    return stream.blocks(lines)


def heading_text(ln: Line) -> str:
    """A heading's text; small-capital runs (Acid Splash's heading) get their case from the letter sizes."""
    return "".join(stream._sc_case(sp, ln) if "-SC" in sp[1] else sp[0] for sp in ln.spans).strip()


def parse(block: list[Line]) -> dict:
    name = heading_text(block[0])
    i = 1
    level_parts = []
    while i < len(block) and block[i].font.startswith("Cambria-Italic"):
        level_parts.append(block[i].text.strip())
        i += 1
    level_line = " ".join(level_parts)
    m = LEVEL_RE.match(level_line)
    if m:
        level, school, classes = int(m.group(1)), m.group(2), m.group(3)
    else:
        m = CANTRIP_RE.match(level_line)
        if not m:
            raise SpellError(f"{name}: level line {level_line!r}")
        level, school, classes = 0, m.group(1), m.group(2)
    stats = {}
    last = None
    while i < len(block):
        t = block[i].text.strip()
        if t.startswith(LABELS):
            label, _, value = t.partition(":")
            last = label.rstrip("s") if label == "Component" else label
            stats[last] = value.strip()
        elif last and block[i].font == "GillSans":
            stats[last] = join_wrapped(stats[last], t)
        else:
            break
        i += 1
    missing = [x for x in ("Casting Time", "Range", "Components", "Duration") if x not in stats]
    if "Component" in stats:
        stats["Components"] = stats.pop("Component")
        missing = [x for x in missing if x != "Components"]
    if missing:
        raise SpellError(f"{name}: no {', '.join(missing)} line")
    ct, ritual = parse_casting_time(stats["Casting Time"])
    text = body_blocks(block[i:])
    higher = None
    for j, item in enumerate(text):
        if isinstance(item, str):
            for label in HIGHER:
                if item.startswith(f"**{label}**"):
                    higher = item[len(label) + 4:].strip()
                    text = text[:j] + text[j + 1:]
                    break
        if higher is not None:
            break
    pages = sorted({ln.page for ln in block})
    e = {"id": kebab(name), "kind": "spell", "name": name, "source": "srd-5.2.1"}
    e.update({"page": pages[0]} if len(pages) == 1 else {"pages": pages})
    e.update({"level": level, "school": school,
              "classes": [kebab(c) for c in classes.split(", ")],
              "casting_time": ct, "range": parse_range(stats["Range"]),
              "components": parse_components(stats["Components"]),
              "duration": parse_duration(stats["Duration"])})
    if ritual:
        e["ritual"] = True
    e["text"] = text
    if higher is not None:
        e["higher_level"] = higher
    return e


def all_spells() -> tuple[list[dict], list[str]]:
    """(parsed spells, problems) for the whole chapter."""
    out, problems = [], []
    for block in split(chapter_lines()):
        try:
            out.append(parse(block))
        except (SpellError, stream.ConvertError) as e:
            problems.append(f"{block[0].text.strip()} (p. {block[0].page}): {e}")
    return out, problems

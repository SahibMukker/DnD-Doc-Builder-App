"""Item references in equipment lines -> item ids (docs/RULES_FORMAT.md, "Item references").

  "Chain Mail"                 -> chain-mail
  "8 Javelins"                 -> {id: javelin, count: 8}
  "20 Arrows"                  -> {id: arrows, count: 20}          (ammunition: the table's own name)
  "Arcane Focus (orb)"         -> arcane-focus-orb                 (a variant entry, when there is one)
  "Book (prayers)"             -> {id: book, note: prayers}
  "Parchment (10 sheets)"      -> {id: parchment, note: 10 sheets}
  "Musical Instrument of your choice" -> {choose: 1, from: [the instruments' ids]}
A name is matched against the item ids the converter knows (weapons, armour, gear, tools, packs):
first as printed, then singular. An unknown name is kept as its kebab-case id; the cross-reference
check (rules/xref.py) reports it.
"""
from __future__ import annotations

import re

from .spells import kebab

COUNT_RE = re.compile(r"^(\d+) (.+)$")
NOTE_RE = re.compile(r"^(.+?) \((.+)\)$")


def singular(word_id: str) -> str:
    if word_id.endswith("ches") or word_id.endswith("shes"):
        return word_id[:-2]
    if word_id.endswith("s") and not word_id.endswith("ss"):
        return word_id[:-1]
    return word_id


def resolve(name: str, known: set[str]) -> str:
    k = kebab(name)
    for cand in (k, singular(k)):
        if cand in known:
            return cand
    return singular(k) if singular(k) in known or not known else k


def item_ref(text: str, known: set[str], groups: dict[str, list[str]] | None = None):
    """One item of an equipment list -> an item reference (id, {id, count?, note?} or a choice).
    groups: {group name: [ids]} for "<group> of your choice" (Musical Instrument, Gaming Set, ...)."""
    t = text.strip()
    # "Artisan’s Tools or Musical Instrument chosen for the tool proficiency above" (Monk)
    m = re.fullmatch(r"(.+?) or (.+?) (chosen for .+)", t)
    if m and groups:
        ids = []
        for part in (m.group(1), m.group(2)):
            g = next((v for k, v in groups.items() if singular(kebab(k)) == singular(kebab(part))), None)
            if g is None:
                break
            ids += g
        else:
            return {"choose": 1, "from": ids, "note": m.group(3)}
    count = None
    m = COUNT_RE.match(t)
    if m:
        count, t = int(m.group(1)), m.group(2)
    m = re.match(r"^(?:an? |one )?(.+?) of your choice$", t, re.I)
    if m and groups:
        g = next((ids for name, ids in groups.items() if kebab(name) in (kebab(m.group(1)), singular(kebab(m.group(1))))), None)
        if g:
            out = {"choose": 1, "from": list(g)}
            if count:
                out["count"] = count
            return out
    note = None
    m = NOTE_RE.match(t)
    if m:
        base, note = m.group(1), m.group(2)
        variant = f"{kebab(base)}-{kebab(note)}"
        if variant in known:
            return variant if count is None else {"id": variant, "count": count}
        t = base
    iid = resolve(t, known)
    if count is None and note is None:
        return iid
    out = {"id": iid}
    if count is not None:
        out["count"] = count
    if note is not None:
        out["note"] = note
    return out


def split_items(body: str) -> list[str]:
    """'Chain Shirt, Shield, Mace, and 7 GP' -> ['Chain Shirt', 'Shield', 'Mace', '7 GP'] (commas
    inside parentheses don't split)."""
    out, depth, cur = [], 0, ""
    for ch in body:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    items = []
    for x in out:
        x = re.sub(r"^\s*and\s+", "", x.strip())
        if " and " in x and "(" not in x and not re.search(r"\d+ GP$", x):
            items += [y.strip() for y in x.split(" and ")]
        elif x:
            items.append(x)
    return items

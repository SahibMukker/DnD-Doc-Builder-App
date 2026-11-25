"""Checks and lookups over the rules data.

  validate_rules   `rules validate`: load every layer (built-in + --private folders), report problems
  show_lines       `rules show`: one entry as canonical YAML, with its source, edition, layer, file
  search_lines     `rules search`: entries whose name / id / text contains a string
  resolve_names    character.yaml names (class, subclass, species, background, feats, spells) -> ids
  check_library    `check-library`: library spell / feature cards vs the rules entries they name
                   (by `rules_id`, else by name)
"""
from __future__ import annotations

import re
from pathlib import Path

from ..content_yaml import ContentError, dump, load
from .loader import RulesError, load_rules, norm_name
from .models import KINDS


class Report:
    def __init__(self):
        self.errors, self.warnings, self.info = [], [], []

    @property
    def ok(self):
        return not self.errors

    def lines(self):
        out = list(self.info) + [f"error: {e}" for e in self.errors] + [f"warning: {w}" for w in self.warnings]
        out.append(f"{len(self.errors)} error(s), {len(self.warnings)} warning(s)")
        return out


def validate_rules(private=(), campaign=None, character=None) -> Report:
    """Load every layer and report every problem, including the cross-references (xref.py)."""
    from .xref import cross_references, split_known
    rep = Report()
    try:
        rules = load_rules(private=private, campaign=campaign, character=character, strict=False)
    except (RulesError, ContentError) as e:
        rep.errors += getattr(e, "problems", [str(e)])
        return rep
    rep.errors += rules.problems
    kept, known, stale = split_known(rules, cross_references(rules))
    rep.errors += [str(p) for p in kept]
    for p, k in known:
        rep.info.append(f"known inconsistency in the source (p. {', '.join(map(str, k.pages))}): {p.owner}: "
                        f"{p.what}: {p.ref}: {k.reason}")
    rep.errors += [f"known_inconsistencies: {k.entry} -> {k.ref} matches no problem (remove it)" for k in stale]
    for layer in rules.layers:
        counts = {}
        for x in rules.entries.values():
            if x.layer is layer:
                counts[x.entry.kind] = counts.get(x.entry.kind, 0) + 1
        what = ", ".join(f"{counts[k]} {k}" for k in KINDS if k in counts) or "no entries"
        rep.info.append(f"layer {layer.name} ({layer.path}): {what}")
    for x in rules.replaced:
        rep.info.append(f"replaced: {x.entry.source}:{x.entry.id} ({x.entry.kind})")
    return rep


def where_in_source(e) -> str:
    """'p. 113' / 'pp. 36, 37' / the `ref` of an entry from an unpaged source."""
    if e.page_list:
        return ("pp. " if len(e.page_list) > 1 else "p. ") + ", ".join(map(str, e.page_list))
    return e.ref or "no page"


def show_lines(kind, id_, private=(), campaign=None) -> list[str]:
    rules = load_rules(private=private, campaign=campaign)
    x = rules.located(kind, id_)
    if x is None:
        near = [e.id for e in rules.all(kind) if id_ in e.id or e.id in id_][:10]
        raise KeyError(f"no {kind} with id {id_!r}" + (f" (did you mean: {', '.join(near)})" if near else ""))
    e = x.entry
    head = [f"# {e.name} ({e.kind}): {e.source}, edition {rules.edition(e) or 'none'}, "
            f"{where_in_source(e)}; layer {x.layer.name}; {x.where}"]
    return head + dump(e.model_dump(by_alias=True, exclude_defaults=True)).rstrip("\n").split("\n")


def search_lines(text, private=(), campaign=None) -> list[str]:
    rules = load_rules(private=private, campaign=campaign)
    hits = rules.search(text)
    out = [f"{e.kind:<10} {e.id:<32} {e.name}  ({e.source} {where_in_source(e)})" for e in hits]
    return out + [f"{len(hits)} match(es)"]


# ---------------------------------------------------------------- character.yaml names
def name_refs(d: dict):
    """(kind, name, keys) for every rules name in character.yaml data."""
    out = []
    for i, c in enumerate(d.get("classes") or []):
        if isinstance(c, dict):
            if c.get("class"):
                out.append(("class", c["class"], ["classes", i, "class"]))
            if c.get("subclass"):
                out.append(("subclass", c["subclass"], ["classes", i, "subclass"]))
    for kind in ("species", "background"):
        if isinstance(d.get(kind), str) and d[kind].strip():
            out.append((kind, d[kind], [kind]))
    for i, f in enumerate(d.get("feats") or []):
        if isinstance(f, dict) and f.get("name"):
            out.append(("feat", f["name"], ["feats", i, "name"]))
    sc = d.get("spellcasting") or {}
    for key in ("cantrips", "spells"):
        for i, sp in enumerate(sc.get(key) or []):
            if isinstance(sp, dict) and sp.get("name"):
                out.append(("spell", sp["name"], ["spellcasting", key, i, "name"]))
    return out


def resolve_names(d: dict, rules):
    """[(kind, name, keys, entry or None)]: each character.yaml name matched to a rules entry
    of its kind by name (case and curly quotes ignored)."""
    return [(kind, name, keys, rules.by_name(kind, name)) for kind, name, keys in name_refs(d)]


# ---------------------------------------------------------------- check-library
def _norm_range(v):
    v = re.sub(r"(\d+)[ -]?ft\.?", r"\1 feet", str(v))
    return " ".join(v.lower().split())


def _norm_time(v):
    v = " ".join(str(v).lower().split())
    return v.replace("bonus action", "bonus_action")


def _ours_spell(e):
    """The SRD spell's mechanical fields, in the library's display terms (lower case)."""
    ct = e.casting_time
    cast = {"action": "action", "bonus_action": "bonus_action", "reaction": "reaction"}.get(ct.unit) or \
        f"{ct.amount} {ct.unit}{'s' if ct.amount != 1 else ''}"
    r = e.range
    if r.kind == "distance":
        rng = f"{r.feet} feet" if r.feet else f"{r.miles} mile{'s' if r.miles != 1 else ''}"
    else:
        rng = r.kind + (f" ({r.area.size_ft}-foot {r.area.shape})" if r.area else "")
    d = e.duration
    dur = {"instantaneous": "instantaneous", "until_dispelled": "until dispelled", "special": "special"}.get(d.kind) \
        or f"{d.amount} {d.unit}{'s' if d.amount != 1 else ''}"
    c = e.components
    comps = "".join(x for x, on in (("v", c.v), ("s", c.s), ("m", bool(c.m))) if on)
    return {"level": e.level, "school": e.school.lower(), "casting_time": cast, "range": rng, "duration": dur,
            "components": comps, "concentration": d.concentration, "ritual": e.ritual}


def _card_spell(card):
    """A library spell card's fields, normalised: "30 ft" = 30 feet, "Bonus action" = bonus_action,
    "Up to 1 minute" = 1 minute (concentration is its own field)."""
    dur = " ".join(str(card.get("duration", "")).lower().split())
    dur = re.sub(r"^(concentration, )?up to ", "", dur)
    comps = "".join(x.lower() for x in re.findall(r"\b([VSM])\b", str(card.get("components", ""))))
    return {"level": card.get("level"), "school": str(card.get("school", "")).lower(),
            "casting_time": _norm_time(card.get("casting_time", "")).replace(" or ritual", ""),
            "range": _norm_range(card.get("range", "")), "duration": dur, "components": comps,
            "concentration": bool(card.get("concentration")),
            "ritual": bool(card.get("ritual")) or "ritual" in str(card.get("casting_time", "")).lower()}


RULES_ID_RE = re.compile(r"^(?P<source>[a-z0-9]+(?:[-.][a-z0-9]+)*):(?P<kind>[a-z]+):(?P<id>[a-z0-9]+(?:-[a-z0-9]+)*)"
                         r"(?:/(?P<feature>[a-z0-9]+(?:-[a-z0-9]+)*)(?:/(?P<option>[a-z0-9]+(?:-[a-z0-9]+)*))?)?$")


def resolve_rules_id(rules, rid):
    """`<source>:<kind>:<id>[/<feature id>[/<option id>]]` -> (entry, feature or None), or raise
    KeyError saying what's missing. A feature is a class / subclass feature or a species trait;
    an option is one of the feature's choice options, inline or from the class option list the
    choice picks from (its level is the feature's)."""
    m = RULES_ID_RE.match(str(rid))
    if not m:
        raise KeyError(f"rules_id {rid!r} isn't <source>:<kind>:<id>[/<feature>[/<option>]]")
    e = rules.get(m["kind"], m["id"])
    if e is None or e.source != m["source"]:
        raise KeyError(f"rules_id {rid!r}: no {m['kind']} {m['id']!r} from {m['source']} in the rules data")
    if not m["feature"]:
        return e, None
    feats = list(getattr(e, "features", []) or []) + list(getattr(e, "traits", []) or [])
    f = next((f for f in feats if f.id == m["feature"]), None)
    if f is None:
        raise KeyError(f"rules_id {rid!r}: {e.kind} {e.id} has no feature {m['feature']!r}")
    if m["option"] and _option_of(e, f, m["option"]) is None:
        raise KeyError(f"rules_id {rid!r}: feature {f.id} has no option {m['option']!r}")
    return e, f


def _option_of(e, f, option_id):
    """The option `option_id` of feature `f`: one of its choices' inline options, or an entry of
    the class option list a choice picks from (`from_options: metamagic`: the class's `options`
    with that `list`; rules_id `<class rid>/metamagic/quickened-spell`)."""
    for ch in f.choices:
        for o in ch.options:
            if o.id == option_id:
                return o
        if ch.from_options:
            for o in getattr(e, "options", []) or []:
                if o.list == ch.from_options and o.id == option_id:
                    return o
    return None


def rules_option(rules, rid):
    """The option a `…/<feature>/<option>` rules_id names (an inline Option or a ClassOption), or
    None when the rules_id has no option part. Raises KeyError like resolve_rules_id."""
    e, f = resolve_rules_id(rules, rid)
    m = RULES_ID_RE.match(str(rid))
    return _option_of(e, f, m["option"]) if m["option"] else None


def _features_of(rules, owner_name):
    """{normalised feature / option name: (feature, owner entry)} of the class or subclass named."""
    out = {}
    for kind in ("class", "subclass", "species"):
        e = rules.by_name(kind, owner_name)
        if e is None:
            continue
        for f in (e.traits if kind == "species" else e.features):
            out[norm_name(f.name)] = (f, e)
            for ch in f.choices:
                for o in ch.options:
                    out[norm_name(f"{f.name}: {o.name}")] = (f, e)
    return out


def check_library(folder, private=(), campaign=None) -> list[str]:
    """Report lines: each library spell / feature card matched to a rules entry (its `rules_id`,
    else its name), and every mechanical difference. The library isn't changed. Feature cards: the
    level of a class / subclass feature (src "Cleric 5", min_level); their uses are display text
    and aren't compared. A card whose rules_id names a whole entry (a feat, a background) has
    nothing more to compare."""
    rules = load_rules(private=private, campaign=campaign)
    folder = Path(folder)
    out, n_diff, n_checked = [], 0, 0
    for path in sorted(folder.glob("spells*.yaml")):
        for card in (load(path).data or {}).get("spells") or []:
            where = f"{path.name}: spell {card.get('name')!r}"
            if card.get("rules_id"):
                try:
                    e, _ = resolve_rules_id(rules, card["rules_id"])
                except KeyError as err:
                    out.append(f"{where}: {err.args[0]}; not checked")
                    continue
                if e.kind != "spell":
                    out.append(f"{where}: rules_id {card['rules_id']!r} isn't a spell; not checked")
                    continue
            else:
                e = rules.by_name("spell", card.get("name", ""))
            if e is None:
                out.append(f"{where}: no spell with this name in the rules data; not checked")
                continue
            n_checked += 1
            a, b = _ours_spell(e), _card_spell(card)
            diffs = [f"{k}: library {b[k]!r}, {e.source} {a[k]!r}" for k in a if a[k] != b[k]]
            n_diff += len(diffs)
            out.append(f"{where} -> {e.source}:{e.id} ({where_in_source(e)}): " + ("matches" if not diffs else "; ".join(diffs)))
    for path in sorted((folder / "features").glob("*.yaml")):
        data = load(path).data or {}
        owner = str(data.get("source", ""))
        feats = _features_of(rules, owner)
        for card in data.get("features") or []:
            name = card.get("name", "")
            where = f"features/{path.name}: feature {name!r}"
            if card.get("rules_id"):
                try:
                    e, f = resolve_rules_id(rules, card["rules_id"])
                except KeyError as err:
                    out.append(f"{where}: {err.args[0]}; not checked")
                    continue
                if f is None:
                    n_checked += 1
                    out.append(f"{where} -> {e.source}:{e.kind} {e.id} ({where_in_source(e)}): matches (rules_id)")
                    continue
                hit = (f, e)
            else:
                hit = feats.get(norm_name(name))
            if hit is None:
                out.append(f"{where}: no feature with this name in {owner or '(no source)'} in the rules data; not checked")
                continue
            n_checked += 1
            f, owner_e = hit
            diffs = []
            m = re.search(r"(\d+)\s*$", str(card.get("src", "")))
            levelled = owner_e.kind in ("class", "subclass")
            if levelled and m and int(m.group(1)) != f.level:
                diffs.append(f"level: library {int(m.group(1))} (src {card.get('src')!r}), {owner_e.source} {f.level}")
            if levelled and card.get("min_level") is not None and card["min_level"] != f.level:
                diffs.append(f"min_level: library {card['min_level']}, {owner_e.source} level {f.level}")
            n_diff += len(diffs)
            lvl = f" (level {f.level})" if levelled else ""
            via = " (rules_id)" if card.get("rules_id") else ""
            out.append(f"{where} -> {owner_e.source}:{owner_e.kind} {owner_e.id}, feature {f.id}{lvl}: "
                       + ("matches" + via if not diffs else "; ".join(diffs)))
    out.append(f"{n_checked} card(s) checked against the rules data, {n_diff} difference(s); the library is not "
               f"changed (card text is printed: fixes go into the character's next update)")
    return out

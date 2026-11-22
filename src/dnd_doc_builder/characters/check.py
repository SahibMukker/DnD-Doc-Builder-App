"""Checks on character.yaml that need no resolver: the schema, the build's rules_ids and the
names that must agree with them, and the ability scores' arithmetic.

check_file(folder, rules) -> (errors, warnings), every message starting "character.yaml:<line>:".
"""
from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from ..content_yaml import load
from ..rules.loader import norm_name
from .models import ABILITIES, CharacterFile

STANDARD_ARRAY = [8, 10, 12, 13, 14, 15]
POINT_BUY_COST = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
POINT_BUY_BUDGET = 27
BUILD_KINDS = {"class_": "class", "subclass": "subclass", "species": "species", "background": "background"}


def rid_parts(rid: str):
    """'phb-2024:feat:war-caster@4' -> ('phb-2024', 'feat', 'war-caster', 4)."""
    base, _, lvl = rid.partition("@")
    source, kind, id_ = base.split("/")[0].split(":")
    return source, kind, id_, int(lvl) if lvl else None


def entry_of(rules, rid: str, kind: str | None = None):
    """The rules entry a rules_id names (its source must match), or None."""
    try:
        source, k, id_, _ = rid_parts(rid)
    except ValueError:
        return None
    if kind is not None and k != kind:
        return None
    e = rules.get(k, id_)
    return e if e is not None and e.source == source else None


def load_model(folder: Path):
    """(CharacterFile or None, loaded file, [errors])."""
    path = Path(folder) / "character.yaml"
    loaded = load(path)
    try:
        return CharacterFile.model_validate(loaded.data or {}), loaded, []
    except ValidationError as e:
        out = []
        for err in e.errors():
            loc = [x for x in err["loc"] if not (isinstance(x, str) and x[:1].isupper())]
            out.append(f"character.yaml:{loaded.line_of(list(loc))}: {'.'.join(map(str, loc)) or '(file)'}: {err['msg']}")
        return None, loaded, out


def check_file(folder, rules):
    folder = Path(folder)
    c, loaded, errors = load_model(folder)
    warnings: list[str] = []
    if c is None:
        return errors, warnings

    def at(*keys):
        return f"character.yaml:{loaded.line_of(list(keys))}"

    cls = c.classes[0]
    names = {"class_": (cls.class_, ("classes", 0, "class")), "subclass": (cls.subclass, ("classes", 0, "subclass")),
             "species": (c.species, ("species",)), "background": (c.background, ("background",))}
    if c.build is None:
        for fld, (name, keys) in names.items():
            if name:
                warnings.append(f"{at(*keys)}: {BUILD_KINDS[fld]} {name!r} has no rules_id: add build.{fld.rstrip('_')} "
                                f"(the names-only form still builds; the resolver needs build)")
    else:
        found = {}
        for fld, kind in BUILD_KINDS.items():
            rid = getattr(c.build, fld)
            if rid is None:
                continue
            key = fld.rstrip("_")
            e = entry_of(rules, rid, kind)
            if e is None:
                # like an unresolved name: a book option may not be in a private layer yet
                warnings.append(f"{at('build', key)}: build.{key} {rid!r} isn't in the rules data: unresolved")
                continue
            found[fld] = e
            name, keys = names[fld]
            if name is None:
                if fld != "subclass":
                    warnings.append(f"{at('build', key)}: build.{key} is {e.name}, but character.yaml has no {key} name")
            elif norm_name(name) != norm_name(e.name):
                errors.append(f"{at(*keys)}: {key} {name!r} doesn't agree with build.{key} {rid} ({e.name})")
        if cls.subclass and c.build.subclass is None:
            errors.append(f"{at('classes', 0, 'subclass')}: subclass {cls.subclass!r} but no build.subclass")
        for i, rid in enumerate(c.build.boons):
            if entry_of(rules, rid, "boon") is None:
                warnings.append(f"{at('build', 'boons', i)}: build.boons {rid!r} isn't in the rules data: unresolved")
        k = found.get("class_")
        if k is not None and cls.hit_die != k.hit_die:
            errors.append(f"{at('classes', 0, 'hit_die')}: hit_die {cls.hit_die} but {k.name}'s hit die is {k.hit_die}")
        sub = found.get("subclass")
        if k is not None and sub is not None and sub.parent != k.id:
            errors.append(f"{at('build', 'subclass')}: {sub.name} is a {sub.parent} subclass, not {k.id}")
    errors += check_abilities(c, rules, at)
    return errors, warnings


def check_abilities(c: CharacterFile, rules, at) -> list[str]:
    ab = c.abilities
    out = []
    final = ab.final()
    if ab.base is not None:
        base = ab.base
        if ab.method == "standard_array" and sorted(base.values()) != STANDARD_ARRAY:
            out.append(f"{at('abilities', 'base')}: base {sorted(base.values())} isn't the standard array {STANDARD_ARRAY}")
        elif ab.method == "point_buy":
            bad = [a for a in ABILITIES if base[a] not in POINT_BUY_COST]
            if bad:
                out.append(f"{at('abilities', 'base')}: point buy scores are 8-15 ({', '.join(bad)} isn't)")
            else:
                cost = sum(POINT_BUY_COST[base[a]] for a in ABILITIES)
                if cost > POINT_BUY_BUDGET:
                    out.append(f"{at('abilities', 'base')}: point buy costs {cost} points, over {POINT_BUY_BUDGET}")
        elif ab.method == "rolled":
            bad = [a for a in ABILITIES if not 3 <= base[a] <= 18]
            if bad:
                out.append(f"{at('abilities', 'base')}: rolled scores are 3-18 ({', '.join(bad)} isn't)")
        total = dict(base)
        for i, inc in enumerate(ab.increases):
            if entry_of(rules, inc.from_) is None and rules.sources.get(inc.from_.split(":")[0]) is None:
                out.append(f"{at('abilities', 'increases', i, 'from')}: from {inc.from_!r}: no such source")
            for a, n in inc.amounts().items():
                total[a] += n
        for a in ABILITIES:
            if total[a] != final[a]:
                out.append(f"{at('abilities', a)}: {a} is {final[a]}, but base {base[a]} + increases = {total[a]}")
    cap = 20
    for inc in ab.increases:
        e = entry_of(rules, inc.from_)
        for g in _asi_grants(e):
            cap = max(cap, getattr(g, "max_score", 20))
    for a in ABILITIES:
        if final[a] > cap:
            out.append(f"{at('abilities', a)}: {a} {final[a]} is over {cap}, and no increase's rules entry allows more")
    return out


def _asi_grants(e):
    """The list-form ability increases an entry grants (its own grants, its traits' / features')."""
    if e is None:
        return []
    out = []
    for g in [getattr(e, "grants", None)] + [f.grants for f in list(getattr(e, "features", []) or [])
                                             + list(getattr(e, "traits", []) or [])]:
        if g is not None and isinstance(g.asi, list):
            out += g.asi
    return out

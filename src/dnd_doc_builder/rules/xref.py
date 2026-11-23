"""Cross-reference checks over the merged rules data (`rules validate`, every layer).

Every id one entry uses must name an entry that exists (after layering and `replaces:`):
  - spell `classes`; a class's `spellcasting.list` and `spell_list`; and, for a class and a spell
    of the same source, the two agree both ways (the spell names the class, the class lists the
    spell at the spell's level)
  - a subclass's `parent`; always-prepared spells (subclass, option)
  - item ids in `starting_equipment`, background `equipment`, pack `contents`, tool `craft`
  - a background's `feat`, and its `feat_choice` among the feat's `choice_values`
  - spell ids in `grants.cantrips` (cantrips: level 0); `from_feats` names a category with feats
Each problem names the file (and line), the entry and the missing id.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .models import ITEM_KINDS, Choose, ItemChoice, ItemCount


@dataclass(frozen=True)
class XrefProblem:
    where: str          # file:line of the entry that refers
    owner: str          # "class cleric"
    what: str           # "starting_equipment A"
    kind: str           # the kind the id should be
    ref: str            # the id that's missing (or the problem's subject)
    detail: str = ""    # set for problems other than "doesn't exist"

    def __str__(self):
        if self.detail:
            return f"{self.where}: {self.owner}: {self.what}: {self.detail}"
        return f"{self.where}: {self.owner}: {self.what}: no {self.kind} {self.ref!r}"


def split_known(rules, problems):
    """(problems, known): the problems a built-in dataset lists as a known inconsistency of its
    source (_dataset.yaml known_inconsistencies), and the rest. Also returns the listed ones that
    match nothing (stale), as a third list."""
    listed = [(layer, k) for layer in rules.layers if layer.dataset for k in layer.dataset.known_inconsistencies]
    used, kept, known = set(), [], []
    for p in problems:
        kind, id_ = p.owner.split(" ", 1)
        hit = next(((layer, k) for layer, k in listed if k.entry == f"{kind}:{id_}" and k.ref == p.ref
                    and layer.path in Path(p.where.rsplit(":", 1)[0]).parents), None)
        if hit:
            used.add(id(hit[1]))
            known.append((p, hit[1]))
        else:
            kept.append(p)
    stale = [k for _, k in listed if id(k) not in used]
    return kept, known, stale


def _item_ids(refs):
    for r in refs:
        if isinstance(r, str):
            yield r
        elif isinstance(r, ItemCount):
            yield r.id
        elif isinstance(r, ItemChoice):
            yield from r.from_


def _choice_ids(values):
    for v in values:
        if isinstance(v, str):
            yield v
        elif isinstance(v, Choose):
            yield from v.from_


def cross_references(rules) -> list[XrefProblem]:
    out: list[XrefProblem] = []
    entries = rules.entries
    items = {id_ for (k, id_) in entries if k in ITEM_KINDS}
    feat_categories = {x.entry.category for (k, _), x in entries.items() if k == "feat"}

    for (kind, id_), x in sorted(entries.items()):
        e = x.entry
        owner = f"{kind} {id_}"

        def need(what, k, ref):
            if (k, ref) not in entries:
                out.append(XrefProblem(x.where, owner, what, k, ref))

        def need_item(what, ref):
            if ref not in items:
                out.append(XrefProblem(x.where, owner, what, "item", ref))

        def grants(what, g):
            if g is None:
                return
            for sid in _choice_ids(g.cantrips):
                need(f"{what} grants.cantrips", "spell", sid)
                sp = rules.get("spell", sid)
                if sp is not None and sp.level != 0:
                    out.append(XrefProblem(x.where, owner, f"{what} grants.cantrips", "spell", sid,
                                           f"spell {sid!r} is level {sp.level}, not a cantrip"))
            for lid in _choice_ids(g.languages):
                need(f"{what} grants.languages", "language", lid)
            for lang in g.languages:
                if isinstance(lang, Choose) and lang.default is not None:
                    need(f"{what} grants.languages default", "language", lang.default)

        def prepared(what, table):
            for lvl, ids in table.items():
                for sid in ids:
                    need(f"{what} always_prepared {lvl}", "spell", sid)

        def choices(label, chs):
            for ch in chs:
                cat = ch.from_feats.category if ch.from_feats is not None else None
                if cat is not None and cat not in feat_categories:
                    out.append(XrefProblem(x.where, owner, f"{label} choice {ch.id} from_feats", "feat",
                                           f"category:{cat}", f"no feat of category {cat}"))
                if ch.from_spells is not None and ch.from_spells.list != "feat_choice":
                    need(f"{label} choice {ch.id} from_spells", "class", ch.from_spells.list)
                for o in ch.options:
                    grants(f"{label} option {o.id}", o.grants)
                    prepared(f"{label} option {o.id}", o.always_prepared)

        def features(feats, label="feature"):
            for f in feats:
                grants(f"{label} {f.id}", f.grants)
                choices(f"{label} {f.id}", f.choices)

        if kind == "spell":
            for c in e.classes:
                need("classes", "class", c)
                cls = rules.get("class", c)
                if cls is not None and cls.source == e.source and cls.spell_list:
                    if e.id not in cls.spell_list.get(e.level, []):
                        out.append(XrefProblem(x.where, owner, "classes", "class", c,
                                               f"names class {c!r}, whose spell list doesn't have it at level {e.level}"))
        elif kind == "class":
            if e.spellcasting is not None:
                need("spellcasting.list", "class", e.spellcasting.list)
            for lvl, ids in e.spell_list.items():
                for sid in ids:
                    need(f"spell_list {lvl}", "spell", sid)
                    sp = rules.get("spell", sid)
                    if sp is None or sp.source != e.source:
                        continue
                    if sp.level != lvl:
                        out.append(XrefProblem(x.where, owner, f"spell_list {lvl}", "spell", sid,
                                               f"spell {sid!r} is level {sp.level}"))
                    if e.id not in sp.classes:
                        out.append(XrefProblem(x.where, owner, f"spell_list {lvl}", "spell", sid,
                                               f"spell {sid!r} doesn't name class {e.id!r} in its classes"))
            for opt in e.starting_equipment:
                for ref in _item_ids(opt.items):
                    need_item(f"starting_equipment {opt.id}", ref)
            features(e.features)
            for o in e.options:
                grants(f"option {o.list}/{o.id}", o.grants)
        elif kind == "subclass":
            need("parent", "class", e.parent)
            prepared("subclass", e.always_prepared)
            features(e.features)
        elif kind == "species":
            features(e.traits, "trait")
            grants("species", e.grants)
        elif kind == "background":
            if e.feat:
                need("feat", "feat", e.feat)
            ft = rules.get("feat", e.feat) if e.feat else None
            if ft is not None:
                if e.feat_choice is not None and e.feat_choice not in ft.choice_values:
                    out.append(XrefProblem(x.where, owner, "feat_choice", "feat", e.feat,
                                           f"feat_choice {e.feat_choice!r} isn't one of feat {e.feat}'s "
                                           f"choice_values {ft.choice_values}"))
                if e.feat_choice is None and ft.choice_values:
                    out.append(XrefProblem(x.where, owner, "feat_choice", "feat", e.feat,
                                           f"feat {e.feat} needs a feat_choice (one of {ft.choice_values})"))
            for opt in e.equipment:
                for ref in _item_ids(opt.items):
                    need_item(f"equipment {opt.id}", ref)
            grants("background", e.grants)
            features(e.features)
        elif kind in ("feat", "boon"):
            grants(kind, e.grants)
            if kind == "feat":
                choices("feat", e.choices)
        elif kind == "tool":
            for ref in e.craft:
                if isinstance(ref, str):
                    need_item("craft", ref)
        elif kind == "pack":
            for ref in _item_ids(e.contents):
                need_item("contents", ref)
    return out

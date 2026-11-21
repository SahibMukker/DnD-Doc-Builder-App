"""Checks and lookups over the rules data: `dnd-doc-builder rules validate | show | search`.

  validate_rules   load every layer (built-in + --private folders) and report every problem
  show_lines       one entry as canonical YAML, with its source, edition, layer and file
  search_lines     entries whose name / id / text contains a string
"""
from __future__ import annotations

from ..content_yaml import ContentError, dump
from .loader import RulesError, load_rules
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


def validate_rules(private=()) -> Report:
    rep = Report()
    try:
        rules = load_rules(private=private, strict=False)
    except (RulesError, ContentError) as e:
        rep.errors += getattr(e, "problems", [str(e)])
        return rep
    rep.errors += rules.problems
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


def show_lines(kind, id_, private=()) -> list[str]:
    rules = load_rules(private=private)
    x = rules.located(kind, id_)
    if x is None:
        near = [e.id for e in rules.all(kind) if id_ in e.id or e.id in id_][:10]
        raise KeyError(f"no {kind} with id {id_!r}" + (f" (did you mean: {', '.join(near)})" if near else ""))
    e = x.entry
    head = [f"# {e.name} ({e.kind}): {e.source}, edition {rules.edition(e) or 'none'}, "
            f"page{'s' if e.pages else ''} {', '.join(map(str, e.page_list))}; layer {x.layer.name}; {x.where}"]
    return head + dump(e.model_dump(by_alias=True, exclude_defaults=True)).rstrip("\n").split("\n")


def search_lines(text, private=()) -> list[str]:
    rules = load_rules(private=private)
    hits = rules.search(text)
    out = [f"{e.kind:<10} {e.id:<32} {e.name}  ({e.source} p. {', '.join(map(str, e.page_list))})" for e in hits]
    return out + [f"{len(hits)} match(es)"]

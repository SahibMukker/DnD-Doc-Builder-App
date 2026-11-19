"""Include blocks: a guide section from the rules library, with its slots filled in.

A library guide section is <library>/guide/<name>.yaml (the last library folder that has it
wins, as for spells and features):

    slots:                       # every slot, with its default (null: empty unless given)
      number: 4
      intro: "Aasimar are ..."
      ties: null
      extra: []
    blocks:                      # guide blocks, as in a character's guide/ section files
    - section: {number: {slot: number}, title: The Aasimar, sub: ..., colour: species}
    - para: {slot: intro}
    - if_slot: ties              # these blocks only when the slot has a value (not null / empty)
      then:
      - h3: How being Aasimar ties into {{short}}
      - bullets: {slot: ties}
    - slot: extra                # a list of blocks, spliced in here

A character's guide uses it with `- include: {name: aasimar, slots: {number: 4, ties: [...]}}`.

Substitution, before the blocks are checked against the schema:
  - `{slot: name}` anywhere becomes the slot's value (the block schema then checks its type);
  - in the section's block list (and in an if_slot's `then`), a `- slot: name` item is spliced
    in when its value is a list, dropped when it is null, and inserted as one block otherwise;
  - slot values are inserted as given, never searched for further `{slot: ...}`.
An included section can't include another one. A slot the section doesn't declare is an error.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from . import blocks as B
from .content_yaml import ContentError, load


def find_section(ch, name: str) -> Path:
    for base in reversed(ch.library_folders()):
        p = Path(base) / "guide" / f"{name}.yaml"
        if p.exists():
            return p
    raise ContentError(f"no library guide section {name!r} (looked for guide/{name}.yaml in "
                       f"{', '.join(str(b) for b in ch.library_folders())})")


def _is_slot_ref(v: Any) -> bool:
    return isinstance(v, dict) and set(v) == {"slot"}


def _is_if_slot(v: Any) -> bool:
    return isinstance(v, dict) and set(v) == {"if_slot", "then"}


def _empty(v: Any) -> bool:
    return v is None or v == [] or v == "" or v == {}


class _Fill:
    def __init__(self, values: dict, where: str):
        self.values, self.where = values, where

    def get(self, name):
        if not isinstance(name, str) or name not in self.values:
            raise ContentError(f"{self.where}: unknown slot {name!r} (declared: {', '.join(sorted(self.values))})")
        return copy.deepcopy(self.values[name])

    def value(self, v: Any) -> Any:
        if _is_slot_ref(v):
            return self.get(v["slot"])
        if _is_if_slot(v):
            raise ContentError(f"{self.where}: if_slot is only allowed in a list of blocks")
        if isinstance(v, dict):
            return {k: self.value(x) for k, x in v.items()}
        if isinstance(v, list):
            return [self.value(x) for x in v]
        return v

    def block_list(self, items: Any) -> list:
        if not isinstance(items, list):
            raise ContentError(f"{self.where}: expected a list of blocks, got {type(items).__name__}")
        out = []
        for item in items:
            if _is_slot_ref(item):
                v = self.get(item["slot"])
                if v is None:
                    continue
                out += v if isinstance(v, list) else [v]
            elif _is_if_slot(item):
                if not _empty(self.get(item["if_slot"])):
                    out += self.block_list(item["then"])
            else:
                out.append(self.value(item))
        return out


def expand(ch, model: B.IncludeB, where: str) -> tuple[Path, list]:
    """(the section file, its blocks with the slots filled in), not yet parsed."""
    path = find_section(ch, model.name)
    sec = B.parse_doc(load(path).data, B.LibrarySection, str(path))
    w = f"{where} (include {model.name}: {path})"
    unknown = sorted(set(model.slots) - set(sec.slots))
    if unknown:
        raise ContentError(f"{w}: {model.name} has no slot(s) {', '.join(unknown)} "
                           f"(its slots: {', '.join(sorted(sec.slots)) or 'none'})")
    values = {**sec.slots, **model.slots}
    return path, _Fill(values, w).block_list(sec.blocks)
